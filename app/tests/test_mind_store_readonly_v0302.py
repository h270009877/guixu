# -*- coding: utf-8 -*-
"""v0.30.2 回归：活知识库 SQLite 写连接「只读锁存」自愈。

背景：2026-12-28 16:08 三条线上故障（FR-20261228-160841-9e38 / 160848-2558 / 160904-e0c0）
都是 sqlite3.OperationalError: attempt to write a readonly database：
外部进程瞬态占用数据库文件时，SQLite 会把该连接的 pager 锁存为只读，之后所有写入
（POST /mind/consent、PATCH /mind/settings、POST /mind/guide）都失败，直到重开连接。

修复（mind/store.py）：
  * run()：单条自动提交写遇到 readonly → 重开连接（_reopen）后重试一次；
  * transaction()：BEGIN IMMEDIATE 遇到 readonly → 重开连接后重试一次；
  * 事务进行中不重开（避免把事务拆到两条连接上），原样抛给调用方回滚；
  * 其它 OperationalError（如 no such table）不触发重开；
  * 自愈时写软件日志 mind_store_reopen。

运行：app/.venv/Scripts/python.exe app/tests/test_mind_store_readonly_v0302.py
"""
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core          # noqa: E402
from mind.service import MindService  # noqa: E402


class ReadonlyProxy:
    """包在真实连接外：命中 fail_on 的语句第一次执行时抛 readonly 错误，之后放行。"""

    def __init__(self, conn, fail_on):
        self._conn = conn
        self._fail_on = fail_on
        self.failed = False

    @property
    def in_transaction(self):
        return self._conn.in_transaction

    def close(self):
        return self._conn.close()

    def execute(self, sql, *args, **kwargs):
        if not self.failed and self._fail_on(sql):
            self.failed = True
            raise sqlite3.OperationalError("attempt to write a readonly database")
        return self._conn.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)


class StoreReadonlyHealTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mind-ro-")
        self.core = Core(self.tmp)
        self.svc = MindService(self.core)
        self.store = self.svc.store

    def tearDown(self):
        try:
            self.svc.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _wrap(self, fail_on):
        proxy = ReadonlyProxy(self.store.conn, fail_on)
        self.store.conn = proxy
        return proxy

    def _log_text(self):
        p = getattr(self.core, "log_path", None) or os.path.join(self.tmp, "日志", "软件日志.jsonl")
        if not os.path.isfile(p):
            return ""
        with io.open(p, encoding="utf-8") as f:
            return f.read()

    def test_run_heals_on_readonly_consent(self):
        """POST /mind/consent 的写入路径：kv 写入被只读锁存挡住一次 → 自动重连并写成功。"""
        proxy = self._wrap(lambda sql: "INSERT" in sql.upper())
        st = self.svc.update_consent({"enabled": True})
        self.assertTrue(st.get("enabled"))
        self.assertTrue(proxy.failed, "应当先触发过一次 readonly 错")
        self.assertIsNot(self.store.conn, proxy, "连接应已重开")
        row = self.store.one("SELECT value FROM kv WHERE key='consent'")
        self.assertEqual(json.loads(row["value"])["enabled"], True)
        # 新连接可正常继续写
        self.svc.update_consent({"enabled": False})
        self.assertEqual(self.svc.consent()["enabled"], False)
        self.assertIn("mind_store_reopen", self._log_text())

    def test_run_heals_on_readonly_settings(self):
        """PATCH /mind/settings 的写入路径：daily_budget 写入同样自愈。"""
        proxy = self._wrap(lambda sql: "INSERT INTO kv" in sql)
        out = self.svc.update_settings({"daily_budget": 43210})
        self.assertEqual(out["daily_budget"], 43210)
        self.assertTrue(proxy.failed)
        self.assertIsNot(self.store.conn, proxy)
        self.assertEqual(self.store.one("SELECT value FROM kv WHERE key='daily_budget'")["value"], "43210")

    def test_transaction_heals_on_readonly_begin(self):
        """事务入口 BEGIN IMMEDIATE 遇到 readonly → 重开连接后重试，事务照常提交。"""
        proxy = self._wrap(lambda sql: sql.strip().upper().startswith("BEGIN"))
        with self.store.transaction():
            self.store.run("INSERT INTO kv(key,value,updated_at) VALUES(?,?,?)", ("ro_tx_probe", "ok", "2026-12-28T00:00:00Z"))
        self.assertTrue(proxy.failed)
        self.assertIsNot(self.store.conn, proxy)
        self.assertEqual(self.store.one("SELECT value FROM kv WHERE key='ro_tx_probe'")["value"], "ok")

    def test_readonly_inside_transaction_is_not_swallowed(self):
        """事务进行中遇到 readonly：不重开（避免拆事务），原样抛出并回滚。"""
        proxy = self._wrap(lambda sql: "INSERT" in sql.upper())
        with self.assertRaises(sqlite3.OperationalError):
            with self.store.transaction():
                self.store.run("INSERT INTO kv(key,value,updated_at) VALUES(?,?,?)", ("ro_tx_fail", "x", "2026-12-28T00:00:00Z"))
        self.assertTrue(proxy.failed)
        self.assertIs(self.store.conn, proxy, "事务内不应重开连接")
        self.assertIsNone(self.store.one("SELECT value FROM kv WHERE key='ro_tx_fail'"))
        # 事务已回滚，连接仍可继续正常写入
        self.store.run("INSERT INTO kv(key,value,updated_at) VALUES(?,?,?)", ("ro_tx_after", "y", "2026-12-28T00:00:00Z"))
        self.assertEqual(self.store.one("SELECT value FROM kv WHERE key='ro_tx_after'")["value"], "y")

    def test_other_operational_error_not_retried(self):
        """非 readonly 的 OperationalError 不做重开、不吞掉。"""
        proxy = self._wrap(lambda sql: "INTO KV" in sql.upper())
        with self.assertRaises(sqlite3.OperationalError) as ctx:
            self.store.run("INSERT INTO table_not_exists_xyz(a) VALUES(1)")
        self.assertNotIn("readonly", str(ctx.exception).lower())
        self.assertIs(self.store.conn, proxy)
        self.assertFalse(proxy.failed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
