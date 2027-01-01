# -*- coding: utf-8 -*-
"""顶栏 MCP 桥接状态：只读投影、三桥状态计算与前端静态契约。

运行：app/.venv/Scripts/python -B app/tests/test_mcp_status_ui_20261230.py
隔离临时知识库，不接触真实数据，不启动网络端口或后台 Worker。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace
from pathlib import Path
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
WEB = os.path.join(APP, "web")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from mcp_runtime.gateway import Gateway, TOOL_NAMES  # noqa: E402
from mcp_runtime.router import mcp_status  # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)



class _Worker:
    def __init__(self, name="mcp-agenthub", alive=True):
        self.name = name
        self.alive = alive

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        return None


class BridgeProjectionTests(unittest.TestCase):
    def _status(self, gateway=None, remote=None):
        state = SimpleNamespace()
        if gateway is not None:
            state.mcp_gateway = gateway
        if remote is not None:
            state.mcp_remote = remote
        result = mcp_status(SimpleNamespace(app=SimpleNamespace(state=state)))
        self.assertTrue(result["ok"])
        return result["data"]

    def test_01_absent_gateway_is_reported_as_degraded_without_changing_discovery(self):
        data = self._status()
        self.assertEqual(data["tools"], list(TOOL_NAMES))
        self.assertEqual(len(data["tools"]), 17)
        self.assertEqual(data["remote"], "not-mounted")
        self.assertEqual([b["id"] for b in data["bridges"]], ["stdio", "remote", "agent"])
        self.assertEqual([b["state"] for b in data["bridges"]], ["degraded", "off", "degraded"])
        self.assertEqual(data["bridges"][0]["tools"], 17)
        self.assertEqual((data["bridges"][2]["enabled_agents"], data["bridges"][2]["active_tasks"]), (0, 0))

    def test_02_worker_liveness_and_real_ledger_counts(self):
        tmp = tempfile.mkdtemp(prefix="guixu-mcp-status-")
        gw = Gateway(Core(tmp), start_workers=False)
        try:
            with gw.store.transaction() as db:
                db.execute("INSERT INTO agents(agent_id,config_json,enabled,created_at,updated_at) VALUES(?,?,?,?,?)",
                           ("ui-disabled", "{}", 0, "2026-12-30T00:00:00+08:00", "2026-12-30T00:00:00+08:00"))
                db.execute("INSERT INTO agents(agent_id,config_json,enabled,created_at,updated_at) VALUES(?,?,?,?,?)",
                           ("ui-enabled", "{}", 1, "2026-12-30T00:00:00+08:00", "2026-12-30T00:00:00+08:00"))
                for tid, status in [("ui-q", "queued"), ("ui-r", "running"), ("ui-done", "ingested"), ("ui-failed", "failed"), ("ui-c", "cancelled")]:
                    db.execute("INSERT INTO agent_tasks(id,profile_id,agent_id,task_type,idempotency_key,request_hash,objective,status,trace_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (tid, "ui-profile", "ui-enabled", "demo", "key-" + tid, "hash-" + tid, "状态投影回归", status, "trace-" + tid, "2026-12-30T00:00:00+08:00", "2026-12-30T00:00:00+08:00"))
            # 真实账本：未启动 worker、远端关闭，但本地网关能力已加载。
            data = self._status(gw, False)
            self.assertEqual([b["state"] for b in data["bridges"]], ["ready", "off", "degraded"])
            self.assertEqual((data["bridges"][2]["enabled_agents"], data["bridges"][2]["active_tasks"]), (1, 2))
            # 无待处理任务且 worker 存活 → idle；有活跃任务 → active；死亡 → degraded。
            gw.store.run("UPDATE agent_tasks SET status='ingested' WHERE status IN ('queued','running')")
            gw._workers = [_Worker()]
            idle = self._status(gw, False)["bridges"][2]
            self.assertEqual((idle["state"], idle["enabled_agents"], idle["active_tasks"]), ("idle", 1, 0))
            gw.store.run("UPDATE agent_tasks SET status='queued' WHERE id='ui-q'")
            active = self._status(gw, True)
            self.assertEqual([b["state"] for b in active["bridges"]], ["ready", "ready", "active"])
            self.assertEqual((active["bridges"][2]["enabled_agents"], active["bridges"][2]["active_tasks"]), (1, 1))
            self.assertEqual((active["remote"], active["auth"]), ("installed", "bearer"))
            gw._workers = [_Worker(alive=False)]
            degraded = self._status(gw, True)["bridges"][2]
            self.assertEqual((degraded["state"], degraded["enabled_agents"], degraded["active_tasks"]), ("degraded", 1, 1))
        finally:
            gw.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_03_status_projection_stays_non_secret(self):
        tmp = tempfile.mkdtemp(prefix="guixu-mcp-status-secret-")
        gw = Gateway(Core(tmp), start_workers=False)
        try:
            lib_id = gw.core.create_library("投影回归库", "隔离")["library_id"]
            minted = gw.admin_create_profile({"name": "仅用于投影泄漏断言", "scopes": ["knowledge.read"], "library_ids": [lib_id]})
            text = json.dumps(self._status(gw, True), ensure_ascii=False)
            self.assertNotIn(minted["token"], text)
            for forbidden in ("token_hash", "password", "secret", "config_json", "command", "env"):
                self.assertNotIn(forbidden, text)
            data = self._status(gw, True)
            self.assertEqual(set(data), {"service", "version", "auth", "tools", "remote", "bridges"})
            for row in data["bridges"]:
                self.assertLessEqual(set(row), {"id", "name", "state", "tools", "enabled_agents", "active_tasks"})
        finally:
            gw.close()
            shutil.rmtree(tmp, ignore_errors=True)


class TopbarAssetTests(unittest.TestCase):
    def setUp(self):
        self.html = Path(WEB, "index.html").read_text(encoding="utf-8")
        self.js = _web_js()
        self.css = Path(WEB, "app.css").read_text(encoding="utf-8")

    def test_01_chip_sits_between_library_switch_and_local_mode(self):
        lib, chip, local = (self.html.index('id="libSwitch"'), self.html.index('id="mcpBridges"'), self.html.index('id="localChip"'))
        self.assertLess(lib, chip)
        self.assertLess(chip, local)
        self.assertIn('aria-controls="mcpPopover"', self.html)
        self.assertIn('id="mcpPopover" role="dialog" aria-label="MCP 桥接状态" hidden', self.html)
        self.assertEqual(self.html.count('data-bridge='), 3)
        self.assertIn('id="mcpRefresh"', self.html)

    def test_02_status_ui_only_consumes_redacted_readonly_projection(self):
        self.assertIn("api('/mcp/status', { timeout: 5000 })", self.js)
        self.assertNotIn('/mcp/admin', self.js)
        for name in ("renderMcpBridges", "renderMcpBridgeError", "loadMcpBridges", "setMcpBridgesOpen", "initMcpBridges"):
            self.assertIn("function " + name, self.js)
        self.assertIn("initMcpBridges();", self.js)
        # 白名单状态文案；未知/伪造状态回退为 unknown，不能作为 HTML 注入。
        for state in ("ready: '就绪'", "idle: '待命'", "active: '执行中'", "off: '未启用'", "degraded: '未运行'", "unknown: '状态未知'"):
            self.assertIn(state, self.js)
        self.assertIn("MCP_BRIDGE_STATE[raw.state] ? raw.state : 'unknown'", self.js)
        self.assertIn("esc(mcpBridgeDetail(b))", self.js)
        # 只约束只读状态组件：设置向导会用 esc(...) 渲染授权库/预设选项，不能误判为状态栏注入。
        status_ui = self.js[self.js.index("/* ═══ MCP 桥接状态"):self.js.index("(async function boot()")]
        self.assertNotIn("innerHTML = data", status_ui)

    def test_03_popover_accessibility_and_responsive_labels(self):
        for sel in (".mcp-bridges", ".mcp-chip", ".mcp-lights", ".mcp-pop", ".mcp-row", ".mcp-sum"):
            self.assertIn(sel, self.css)
        self.assertIn("max-width:1600px", self.css)
        self.assertIn("max-width:1366px", self.css)
        self.assertIn("visibilitychange", self.js)
        self.assertIn("if (e.key === 'Escape' && MCP_BRIDGE_UI.open)", self.js)
        self.assertIn("setInterval(() => { if (!document.hidden) loadMcpBridges(); }, 20000)", self.js)

    def test_04_dist_matches_current_readable_sources(self):
        manifest = json.loads(Path(WEB, "dist", "assets.json").read_text(encoding="utf-8"))
        bundle_js = Path(WEB, "dist", manifest["assets"]["app.js"]["output"]).read_text(encoding="utf-8")
        bundle_css = Path(WEB, "dist", manifest["assets"]["app.css"]["output"]).read_text(encoding="utf-8")
        page = Path(WEB, "dist", manifest["html"]["output"]).read_text(encoding="utf-8")
        self.assertIn("mcpBridges", page)
        self.assertIn("MCP_BRIDGE_UI", bundle_js)
        self.assertIn("/mcp/status", bundle_js)
        self.assertIn(".mcp-bridges", bundle_css)
        self.assertIn("max-width:1366px", bundle_css)


if __name__ == "__main__":
    unittest.main(verbosity=2)
