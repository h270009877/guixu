# -*- coding: utf-8 -*-
"""“外部协助”领域回归：隔离临时库，不访问网络，不启动真实 WorkBuddy。

运行：app/.venv/Scripts/python -B app/tests/test_assist_page_20261230.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from mcp_runtime.gateway import Gateway, MCPError  # noqa: E402
from mcp_runtime import assist  # noqa: E402


class AssistPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="guixu-assist-tests-")
        cls.core = Core(cls.tmp)
        cls.gw = Gateway(cls.core, start_workers=False)
        cls.lib = cls.core.create_library("外部协助回归库", "通用测试库")["library_id"]
        cls.agent = {"agent_id": "assist_echo", "display_name": "回声测试助手", "enabled": True,
                     "transport": "stdio", "command": sys.executable,
                     "args": [os.path.join(APP, "mcp_examples", "echo_agent.py")], "cwd": APP,
                     "timeout_seconds": 25, "max_retries": 0, "task_types": ["review"],
                     "allowed_tools": ["echo"], "result_library_id": cls.lib}
        cls.gw.admin_upsert_agent(cls.agent)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.gw.close()
        finally:
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def _err(self, code, fn, *args, **kwargs):
        with self.assertRaises(MCPError) as cm:
            fn(*args, **kwargs)
        self.assertEqual(cm.exception.code, code, cm.exception.payload())
        return cm.exception

    def test_01_engines_are_honest_and_do_not_leak_configuration(self):
        engines = assist.engines(self.gw, {"connected": True})
        self.assertEqual([e["id"] for e in engines], ["workbuddy", "mcp:assist_echo"])
        self.assertEqual((engines[0]["kind"], engines[0]["badge"]), ("relay", "已连接 · 桌面接力"))
        self.assertIn("桌面接力", engines[0]["description"])
        self.gw.admin_upsert_agent(dict(self.agent, env={"ASSIST_TEST_SECRET": "must-not-leak"}))
        shown = assist.engines(self.gw, {"connected": False})
        self.assertEqual([e["id"] for e in shown], ["workbuddy", "mcp:assist_echo"])
        self.assertEqual((shown[1]["kind"], shown[1]["badge"], shown[1]["task_type"]), ("mcp", "自动调用", "review"))
        text = json.dumps(shown, ensure_ascii=False)
        self.assertNotIn("must-not-leak", text)
        self.assertNotIn("echo_agent.py", text)
        lib = assist.save_library(self.gw)
        self.assertEqual(lib["id"], self.lib)
        self.assertEqual(lib["name"], "外部协助回归库")

    def test_02_dispatch_validation_and_relay_is_not_faked_as_remote(self):
        self._err("relay_required", assist.dispatch, self.gw, {"engine_id": "workbuddy", "prompt": "帮我核对条款", "idempotency_key": "assist-relay-0001"})
        self._err("engine_not_found", assist.dispatch, self.gw, {"engine_id": "mcp:not-installed", "prompt": "x", "idempotency_key": "assist-missing-0001"})
        self._err("invalid_argument", assist.dispatch, self.gw, {"engine_id": "workbuddy", "prompt": " x ", "idempotency_key": "assist-blank-0001", "extra": 1})
        self._err("task_not_found", assist.task, self.gw, "agt_missing")
        self._err("task_not_found", assist.task, self.gw, "../../etc")
        self._err("task_not_found", assist.cancel, self.gw, "agt_missing")

    def test_03_relay_save_creates_reviewable_knowledge_and_is_idempotent(self):
        payload = {"prompt": "帮我分析网站结构，并把结论整理成知识文件。", "reply": "一、首页结构\n二、搜索解析原理\n\n请以原始资料为准。",
                   "library_id": self.lib, "idempotency_key": "assist-save-00001"}
        first = assist.save_relay(self.gw, payload)
        self.assertTrue(first["id"].startswith("kb_"))
        self.assertTrue(first["title"].startswith("【外部协助】"))
        self.assertEqual((first["category"], first["security_level"], first["version"]), ("外部协助", "internal", 1))
        item = self.core.get_item(first["id"])
        self.assertIn("搜索解析原理", item["body"])
        self.assertIn("原始任务", item["body"])
        self.assertIn("帮我分析网站结构", item["body"])
        self.assertTrue({"外部协助", "WorkBuddy", "待核验"}.issubset(set(item["tags"])))
        # 同一幂等键不得重复建知识；同键改回答必须冲突。
        again = assist.save_relay(self.gw, payload)
        self.assertEqual(again["id"], first["id"])
        self.assertTrue(again.get("duplicate"))
        self._err("idempotency_conflict", assist.save_relay, self.gw, dict(payload, reply="被改写的新回答"))
        self.assertEqual(len([x for x in self.core.list_items(self.lib) if x["id"] == first["id"]]), 1)
        self._err("invalid_argument", assist.save_relay, self.gw, dict(payload, idempotency_key="assist-save-blank", reply="   "))
        self._err("invalid_argument", assist.save_relay, self.gw, dict(payload, idempotency_key="assist-save-extra", unexpected=True))

    def test_04_only_enabled_outbound_agents_are_offered(self):
        before = [e["id"] for e in assist.engines(self.gw, {"connected": True})]
        self.assertIn("mcp:assist_echo", before)
        cfgrow = self.gw.store.one("SELECT config_json FROM agents WHERE agent_id=?", ("assist_echo",))
        cfg = json.loads(cfgrow["config_json"]); cfg["enabled"] = False
        self.gw.store.run("UPDATE agents SET config_json=? WHERE agent_id=?", (json.dumps(cfg, ensure_ascii=False), "assist_echo"))
        self.assertEqual([e["id"] for e in assist.engines(self.gw, {"connected": True})], ["workbuddy"])
        self._err("engine_not_found", assist.dispatch, self.gw, {"engine_id": "mcp:assist_echo", "prompt": "不应发出", "idempotency_key": "assist-disabled-001"})
        cfg["enabled"] = True
        self.gw.store.run("UPDATE agents SET config_json=? WHERE agent_id=?", (json.dumps(cfg, ensure_ascii=False), "assist_echo"))

    def test_05_auto_mcp_worker_reply_is_terminal_projected_and_persisted(self):
        args = {"engine_id": "mcp:assist_echo", "prompt": "外部协助自动入库闭环", "idempotency_key": "assist-auto-00001"}
        # Worker 尚未启动：先验证排队幂等与立即取消。
        queued = assist.dispatch(self.gw, args)
        self.assertEqual((queued["kind"], queued["status"], queued["engine_id"]), ("mcp", "queued", "mcp:assist_echo"))
        self.assertEqual(assist.dispatch(self.gw, args)["duplicate"], True)
        self._err("idempotency_conflict", assist.dispatch, self.gw, dict(args, prompt="同键不同任务"))
        stopped = assist.cancel(self.gw, queued["task_id"])
        self.assertEqual(stopped["status"], "cancelled")
        self.assertEqual(assist.task(self.gw, queued["task_id"])["terminal"], True)
        self.gw._start_workers()
        live = assist.dispatch(self.gw, dict(args, idempotency_key="assist-auto-00002"))
        deadline = time.time() + 25
        state = assist.task(self.gw, live["task_id"])
        while state["status"] not in ("ingested", "failed", "rejected", "cancelled", "ingest_failed", "outcome_unknown") and time.time() < deadline:
            time.sleep(0.2); state = assist.task(self.gw, live["task_id"])
        self.assertEqual(state["status"], "ingested", state)
        self.assertTrue(state["terminal"])
        self.assertIn("外部协助自动入库闭环", state.get("reply", ""))
        self.assertTrue(state.get("item", {}).get("id", "").startswith("kb_"))
        kb = self.core.get_item(state["item"]["id"])
        self.assertEqual(kb["category"], "智能体产出")
        self.assertIn("待核验", kb["tags"])
        self.assertIn("外部协助自动入库闭环", kb["body"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
