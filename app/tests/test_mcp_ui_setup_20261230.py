# -*- coding: utf-8 -*-
"""设置 › MCP 连接：一键 WorkBuddy 向导回归（不读写真实 WorkBuddy/知识库）。

运行：app/.venv/Scripts/python.exe -B app/tests/test_mcp_ui_setup_20261230.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from mcp_runtime import ui_setup  # noqa: E402
from mcp_runtime.gateway import Gateway, MCPError  # noqa: E402
from mcp_runtime.router import _local_ui  # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)



class WizardDomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mcp-wizard-")
        self.core = Core(os.path.join(self.tmp, "data"))
        self.gw = Gateway(self.core, start_workers=False)
        self.lib_a = self.core.create_library("向导测试普通库A", "设计资料", mode="standard")["library_id"]
        self.lib_b = self.core.create_library("向导测试普通库B", "项目方法", mode="standard")["library_id"]
        self.lib_s = self.core.create_library("向导测试敏感库", "合同不可授权", mode="sensitive")["library_id"]
        self.home = Path(self.tmp, "home", ".workbuddy")
        self.home.mkdir(parents=True)
        self.config = self.home / "mcp.json"
        self.saved_env = os.environ.get("GUIXU_WORKBUDDY_CONFIG")
        os.environ["GUIXU_WORKBUDDY_CONFIG"] = str(self.config)
        self.base = "http://127.0.0.1:8765"
        self.original = {"theme": "keep-me", "mcpServers": {
            "doubao": {"command": "doubao-host", "args": ["server.js"], "env": {"ARK_API_KEY": "existing-secret-do-not-change"}},
            "other": {"url": "https://example.invalid/mcp", "headers": {"X-Keep": "yes"}},
        }}
        self.config.write_text(json.dumps(self.original, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def tearDown(self):
        if self.saved_env is None:
            os.environ.pop("GUIXU_WORKBUDDY_CONFIG", None)
        else:
            os.environ["GUIXU_WORKBUDDY_CONFIG"] = self.saved_env
        try:
            self.gw.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _connect(self, preset="collect", libs=None, security="internal", path=None):
        return ui_setup.connect_workbuddy(
            self.gw, {"preset": preset, "library_ids": libs or [self.lib_a], "max_security": security},
            self.base, path=path or self.config)

    def _json(self):
        return json.loads(self.config.read_text(encoding="utf-8"))

    def _token(self):
        return self._json()["mcpServers"]["guixu"]["env"]["GUIXU_MCP_TOKEN"]

    def _backups(self):
        return sorted(self.home.glob("mcp.json.before-guixu-*"))

    def test_01_connect_is_one_click_and_preserves_other_services_and_top_level(self):
        original_bytes = self.config.read_bytes()
        result = self._connect()
        cfg = self._json()
        entry = cfg["mcpServers"]["guixu"]
        token = self._token()
        self.assertTrue(result["connected"] and result["workbuddy"]["connected"])
        self.assertNotIn(token, json.dumps(result, ensure_ascii=False))
        self.assertNotIn("gxm_", json.dumps(result, ensure_ascii=False))
        self.assertEqual(cfg["theme"], "keep-me")
        self.assertEqual(cfg["mcpServers"]["doubao"], self.original["mcpServers"]["doubao"])
        self.assertEqual(cfg["mcpServers"]["other"], self.original["mcpServers"]["other"])
        self.assertEqual(entry["command"], os.path.abspath(sys.executable))
        self.assertEqual(entry["args"], ["-B", str(Path(SERVER, "mcp_runtime", "bridge.py").resolve())])
        self.assertEqual(entry["env"], {"GUIXU_MCP_URL": self.base, "GUIXU_MCP_TOKEN": token})
        self.assertEqual(self._backups()[0].read_bytes(), original_bytes)
        # 普通用户完全不接触管理员令牌或 profile 明文；仍可直接通过官方 MCP 工具使用所选范围。
        profile = self.gw.authenticate(token)
        self.assertEqual(profile["scopes"], ["knowledge.read", "analysis.ingest"])
        self.assertEqual(profile["library_ids"], [self.lib_a])
        self.assertEqual(profile["max_security"], "internal")
        context = self.gw.get_workspace_context(profile, "wizard-test")
        self.assertTrue(context["ok"])
        self.assertEqual([x["library_id"] for x in context["data"]["libraries"]], [self.lib_a])
        raw_db = json.dumps(self.gw.store.query("SELECT * FROM profiles"), default=str)
        self.assertNotIn(token, raw_db)
        self.assertIn("token_hash", raw_db)  # 有记录，但只有落盘哈希，不存 gxm_ 明文。
        self.assertEqual(len(self.gw.admin_list_profiles()["profiles"]), 1)

    def test_02_update_keeps_manual_profile_and_rotates_auto_credentials(self):
        self._connect("query", [self.lib_a], "public")
        old_token = self._token()
        manual = self.gw.admin_create_profile({"name": "手动配置的其他助手", "scopes": ["knowledge.read"], "library_ids": [self.lib_b]})
        # 模型/宿主自己的扩展字段与额外环境变量要保留；更新只替换归墟必需项。
        cfg = self._json(); cfg["mcpServers"]["guixu"]["customOwnerField"] = {"keep": True}
        cfg["mcpServers"]["guixu"]["env"]["MY_EXTRA"] = "keep-extra"
        self.config.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        before_second = self.config.read_bytes()
        result = self._connect("collect", [self.lib_b], "public")
        updated = self._token()
        entry = self._json()["mcpServers"]["guixu"]
        self.assertNotEqual(old_token, updated)
        self.assertEqual(entry["env"]["MY_EXTRA"], "keep-extra")
        self.assertEqual(entry["customOwnerField"], {"keep": True})
        with self.assertRaises(MCPError):
            self.gw.authenticate(old_token)
        profile = self.gw.authenticate(updated)
        self.assertEqual((profile["scopes"], profile["library_ids"], profile["max_security"]),
                         (["knowledge.read", "analysis.ingest"], [self.lib_b], "public"))
        self.assertEqual(self.gw.authenticate(manual["token"])["id"], manual["profile"]["id"])
        self.assertEqual(len(self._backups()), 2)
        self.assertIn(before_second, [p.read_bytes() for p in self._backups()])
        enabled = [p for p in self.gw.admin_list_profiles()["profiles"] if p["enabled"]]
        self.assertEqual(len(enabled), 2)
        self.assertEqual(result["profile"]["id"], profile["id"])

    def test_03_disconnect_removes_only_guixu_and_is_idempotent(self):
        original_other = self.original["mcpServers"]
        self._connect()
        token = self._token()
        result = ui_setup.disconnect_workbuddy(self.gw, self.base, path=self.config)
        cfg = self._json()
        self.assertTrue(result["changed"])
        self.assertNotIn("guixu", cfg["mcpServers"])
        self.assertEqual(cfg["mcpServers"]["doubao"], original_other["doubao"])
        self.assertEqual(cfg["mcpServers"]["other"], original_other["other"])
        self.assertEqual(result["workbuddy"]["state"], "not_connected")
        with self.assertRaises(MCPError):
            self.gw.authenticate(token)
        self.assertFalse(any(p["enabled"] for p in self.gw.admin_list_profiles()["profiles"]))
        again = ui_setup.disconnect_workbuddy(self.gw, self.base, path=self.config)
        self.assertFalse(again["changed"])
        self.assertEqual(again["workbuddy"]["state"], "not_connected")

    def test_04_missing_file_is_created_and_parent_must_be_present(self):
        fresh_home = Path(self.tmp, "fresh", ".workbuddy"); fresh_home.mkdir(parents=True)
        fresh = fresh_home / "mcp.json"
        result = self._connect(path=fresh)
        self.assertTrue(result["connected"])
        self.assertTrue(fresh.is_file())
        self.assertFalse(result["backup_created"])
        self.assertEqual(list(fresh_home.glob("*.before-guixu-*")), [])
        missing = Path(self.tmp, "no-such-home", ".workbuddy", "mcp.json")
        with self.assertRaises(MCPError) as ctx:
            self._connect(path=missing)
        self.assertEqual(ctx.exception.code, "workbuddy_not_detected")
        self.assertFalse(missing.parent.exists())
        # missing 写盘失败发生在新 profile 创建之前；fresh 的连接不能被它破坏，也不能多出另一条授权。
        self.assertTrue(any(p["enabled"] for p in self.gw.admin_list_profiles()["profiles"] if p["id"] == result["profile"]["id"]))
        self.assertEqual(len(self.gw.admin_list_profiles()["profiles"]), 1)
        self.assertTrue(self.gw.authenticate(json.loads(fresh.read_text(encoding="utf-8"))["mcpServers"]["guixu"]["env"]["GUIXU_MCP_TOKEN"]))

    def test_05_rejects_invalid_or_sensitive_options_without_touching_files(self):
        before = self.config.read_bytes()
        cases = [
            ({"preset": "does-not-exist", "library_ids": [self.lib_a]}, "invalid_argument", 400),
            ({"preset": "collect", "library_ids": [], "max_security": "internal"}, "invalid_argument", 400),
            ({"preset": "collect", "library_ids": [self.lib_a], "max_security": "private"}, "invalid_argument", 400),
            ({"preset": "collect", "library_ids": [self.lib_a], "extra": "no"}, "invalid_argument", 400),
            ({"preset": "query", "library_ids": ["no_such_library"], "max_security": "internal"}, "invalid_argument", 400),
            ({"preset": "query", "library_ids": [self.lib_s], "max_security": "internal"}, "library_not_allowed", 403),
        ]
        for payload, code, status in cases:
            with self.subTest(payload=payload), self.assertRaises(MCPError) as ctx:
                ui_setup.connect_workbuddy(self.gw, payload, self.base, path=self.config)
            self.assertEqual((ctx.exception.code, ctx.exception.status), (code, status))
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(self._backups())
        self.assertFalse(self.gw.admin_list_profiles()["profiles"])

    def test_06_invalid_config_is_never_overwritten_and_creates_no_profile(self):
        for bad in (b"{not-json", b"[]", b'{"mcpServers": []}', b'{"mcpServers": {"guixu": "old-format"}}'):
            self.config.write_bytes(bad)
            with self.subTest(bad=bad), self.assertRaises(MCPError) as ctx:
                self._connect()
            self.assertEqual(ctx.exception.code, "workbuddy_config_invalid")
            self.assertEqual(self.config.read_bytes(), bad)
            self.assertFalse(self.gw.admin_list_profiles()["profiles"])

    def test_07_invalid_token_or_stale_connection_reports_repairable(self):
        self._connect()
        cfg = self._json(); cfg["mcpServers"]["guixu"]["env"]["GUIXU_MCP_TOKEN"] = "gxm_invalid"
        self.config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        state = ui_setup.workbuddy_state(self.gw, path=self.config, base_url=self.base)
        self.assertEqual((state["state"], state["needs_repair"], state["connected"]), ("needs_repair", True, False))
        fixed = self._connect()
        self.assertTrue(fixed["workbuddy"]["connected"])
        self.assertTrue(self.gw.authenticate(self._token()))
        # 只读状态永不含令牌、其他 mcpServers、环境变量、路径命令细节以外的秘密。
        text = json.dumps(fixed["workbuddy"], ensure_ascii=False)
        self.assertNotIn(self._token(), text)
        self.assertNotIn("existing-secret-do-not-change", text)
        self.assertNotIn("ARK_API_KEY", text)

    def test_08_missing_or_foreign_profile_id_cannot_use_revoke(self):
        with self.assertRaises(MCPError) as ctx:
            ui_setup.revoke_profile(self.gw, "not-exist")
        self.assertEqual(ctx.exception.status, 404)
        minted = self.gw.admin_create_profile({"name": "一键撤销测试", "scopes": ["knowledge.read"], "library_ids": [self.lib_a]})
        self.assertEqual(ui_setup.revoke_profile(self.gw, minted["profile"]["id"])["changed"], True)
        with self.assertRaises(MCPError):
            self.gw.authenticate(minted["token"])
        self.assertFalse(ui_setup.revoke_profile(self.gw, minted["profile"]["id"])["changed"])


class WizardHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mcp-wizard-http-")
        self.core = Core(os.path.join(self.tmp, "data"))
        self.lib_a = self.core.create_library("HTTP向导库A", "通用设计")["library_id"]
        self.lib_b = self.core.create_library("HTTP向导库B", "通用方法")["library_id"]
        self.lib_s = self.core.create_library("HTTP向导敏感库", "敏感", mode="sensitive")["library_id"]
        self.home = Path(self.tmp, "home", ".workbuddy"); self.home.mkdir(parents=True)
        self.config = self.home / "mcp.json"
        self.saved_env = os.environ.get("GUIXU_WORKBUDDY_CONFIG")
        os.environ["GUIXU_WORKBUDDY_CONFIG"] = str(self.config)
        self.config.write_text(json.dumps({"mcpServers": {"doubao": {"command": "keep", "env": {"KEEP_SECRET": "not-for-browser"}}}}), encoding="utf-8")
        from fastapi.testclient import TestClient
        from app import create_app
        from config import RuntimeConfig
        self.app = create_app(self.core, RuntimeConfig())
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8765")
        self.gw = self.app.state.mcp_gateway  # 旧 API 已加载网关，或由首个 UI 请求触发。
        self.assertIsNotNone(self.gw)

    def tearDown(self):
        if self.saved_env is None:
            os.environ.pop("GUIXU_WORKBUDDY_CONFIG", None)
        else:
            os.environ["GUIXU_WORKBUDDY_CONFIG"] = self.saved_env
        gw = getattr(self.app.state, "mcp_gateway", None)
        try:
            if gw is not None:
                gw.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _call(self, method, path, **kwargs):
        r = self.client.request(method, "/api/v1/mcp/ui" + path, **kwargs)
        return r.status_code, r.json(), r.text

    def test_01_overview_is_local_safe_and_lists_only_standard_libraries(self):
        status, body, raw = self._call("GET", "/overview")
        self.assertEqual(status, 200, raw)
        self.assertTrue(body["ok"])
        data = body["data"]
        self.assertEqual({x["id"] for x in data["libraries"]}, {self.lib_a, self.lib_b})
        self.assertNotIn(self.lib_s, raw)
        self.assertEqual([x["id"] for x in data["presets"]], ["query", "collect", "curate", "agent"])
        self.assertEqual([x["id"] for x in data["security_options"]], ["public", "internal"])
        self.assertEqual(data["workbuddy"]["state"], "not_connected")
        self.assertEqual(len(data["tools"]), 17)
        for forbidden in ("gxm_", "gxa_", "KEEP_SECRET", "not-for-browser", "token_hash", "GUIXU_MCP_TOKEN"):
            self.assertNotIn(forbidden, raw)
        self.assertNotIn("Authorization", raw)

    def test_02_browser_request_without_admin_token_connects_and_tool_works(self):
        payload = {"preset": "collect", "library_ids": [self.lib_a], "max_security": "internal"}
        status, body, raw = self._call("POST", "/workbuddy/connect", json=payload)
        self.assertEqual(status, 200, raw)
        self.assertTrue(body["ok"] and body["data"]["connected"])
        token = json.loads(self.config.read_text(encoding="utf-8"))["mcpServers"]["guixu"]["env"]["GUIXU_MCP_TOKEN"]
        self.assertNotIn(token, raw)
        self.assertNotIn("gxm_", raw)
        self.assertIn("not-for-browser", self.config.read_text(encoding="utf-8"))  # 原有服务配置确实保留
        status, overview, raw = self._call("GET", "/overview")
        self.assertEqual(overview["data"]["workbuddy"]["state"], "connected")
        self.assertEqual(len(overview["data"]["profiles"]), 1)
        self.assertEqual(overview["data"]["profiles"][0]["library_ids"], [self.lib_a])
        self.assertEqual(overview["data"]["profiles"][0]["scopes"], ["knowledge.read", "analysis.ingest"])
        for forbidden in (token, "not-for-browser", "KEEP_SECRET", "token_hash"):
            self.assertNotIn(forbidden, raw)
        # 生成的 Profile 立即能通过原私有工具入口使用，凭据无需管理员手工再配。
        r = self.client.post("/api/v1/mcp/tools/get_workspace_context", headers={"Authorization": "Bearer " + token}, json={})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["ok"])
        self.assertEqual([x["library_id"] for x in r.json()["data"]["libraries"]], [self.lib_a])

    def test_03_forwarded_and_non_loopback_requests_cannot_change_settings(self):
        payload = {"preset": "query", "library_ids": [self.lib_a], "max_security": "internal"}
        before = self.config.read_bytes()
        status, body, raw = self._call("POST", "/workbuddy/connect", headers={"X-Forwarded-For": "203.0.113.9"}, json=payload)
        self.assertEqual(status, 403, raw)
        self.assertEqual(body["error"]["code"], "local_only")
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(self.gw.admin_list_profiles()["profiles"])
        remote = SimpleNamespace(client=SimpleNamespace(host="203.0.113.7"), headers={})
        with self.assertRaises(MCPError) as ctx:
            _local_ui(remote)
        self.assertEqual(ctx.exception.status, 403)
        _local_ui(SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={}))
        _local_ui(SimpleNamespace(client=SimpleNamespace(host="::1"), headers={}))

    def test_04_disconnect_then_revoke_only_owned_credentials(self):
        payload = {"preset": "query", "library_ids": [self.lib_a], "max_security": "internal"}
        status, _, raw = self._call("POST", "/workbuddy/connect", json=payload); self.assertEqual(status, 200, raw)
        status, body, raw = self._call("POST", "/workbuddy/disconnect", json={}); self.assertEqual(status, 200, raw)
        self.assertTrue(body["data"]["changed"])
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["mcpServers"].keys(), {"doubao"})
        self.assertEqual(body["data"]["workbuddy"]["state"], "not_connected")
        # 不存在的 id 可预期 404，中文错误，不泄露堆栈/路径。
        status, body, raw = self._call("POST", "/profiles/mcp_missing/revoke", json={})
        self.assertEqual(status, 404)
        self.assertEqual(body["error"]["code"], "not_found")
        self.assertNotIn("Traceback", raw)

    def test_05_invalid_json_does_not_modify_config(self):
        before = self.config.read_bytes()
        r = self.client.post("/api/v1/mcp/ui/workbuddy/connect", content=b"{oops", headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "invalid_json")
        self.assertEqual(self.config.read_bytes(), before)


class WizardAssetTests(unittest.TestCase):
    def setUp(self):
        self.js = _web_js()
        self.css = Path(APP, "web", "app.css").read_text(encoding="utf-8")

    def test_01_settings_contains_simple_three_step_wizard(self):
        self.assertIn("id: 'mcp', label: 'MCP 连接'", self.js)
        for text in ("const paneMcp", "bindMcpSettings", "允许查看的知识库", "可以做什么", "能读取什么级别",
                     "自动生成凭据", "不用填写令牌", "mcpSetConnect", "mcpSetDisconnect", "已授权的 AI 连接"):
            self.assertIn(text, self.js)
        self.assertIn("bindMcpSettings();", self.js)
        self.assertIn("mcp: paneMcp", self.js)
        self.assertIn("else if (data.security_options.some(x => x.id === 'internal')) secSel.value = 'internal';", self.js)
        for selector in (".mcp-set", ".mcp-set-grid", ".mcp-set-actions", ".mcp-profile", ".mcp-set-state.ok"):
            self.assertIn(selector, self.css)

    def test_02_wizard_does_not_read_or_echo_any_manual_admin_token(self):
        block = self.js[self.js.index("function bindMcpSettings"):self.js.index("/* ---------- 备份中心", self.js.index("function bindMcpSettings"))]
        self.assertNotIn("gxa_", block)
        self.assertNotIn("GUIXU_MCP_TOKEN", block)
        self.assertNotIn("/admin", block)
        self.assertNotIn("localStorage", block)
        for call in ("'/mcp/ui/overview'", "'/mcp/ui/workbuddy/connect'", "'/mcp/ui/workbuddy/disconnect'", "'/mcp/ui/profiles/'"):
            self.assertIn(call, block)
        self.assertIn("JSON.stringify({ preset: presetSel.value, library_ids: [libSel.value], max_security: secSel.value })", block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
