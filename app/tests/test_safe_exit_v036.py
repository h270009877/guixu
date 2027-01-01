# -*- coding: utf-8 -*-
"""v0.36 回归：无黑窗启动 / 托盘退出安全退出整套软件 / 主程序退出时插件技能安全退出。

验证：
  A 启动器：归墟根目录有「启动归墟（无黑窗）.vbs」，启动归墟.bat 双击时转交它隐藏运行（不再常驻黑窗），
    隐藏模式下不 pause；CRLF 换行；日志写到 data/日志/服务启动.log（可用 GX_LAUNCH_LOG 覆盖）
  B 插件关闭：launch_skill 复用已运行插件（不重复开第二个）；close_skill_plugin 先优雅关闭（WM_CLOSE/SIGTERM），
    超时才强杀并记 skill_close_forced；close-all 幂等；POST /api/v1/skills/{id}/close 与 /plugins/close-all
  C 服务安全退出：POST /api/v1/system/shutdown 先关插件、记 system_shutdown、稍后把 uvicorn Server.should_exit 置真；
    main.py 用显式 uvicorn.Server 并在 finally 兜底关插件 + 记 app_stop
  D 桌面端：退出前依次调 close-all → system/shutdown → 等待服务进程退出（超时才兜底强杀）；before-quit 统一拦截
  E 插件自保：心跳检查 /api/v1/health 与桌面 running.json，连续 3 次失败自动安全退出；before-quit 停心跳

运行：app/.venv/Scripts/python.exe app/tests/test_safe_exit_v036.py
"""
import json
import os
import sys
import tempfile
import shutil
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from services import skills as SK           # noqa: E402

PLUGIN_DIR = os.path.join(ROOT, "plugins", "qa-extract")
DESK_DIR = os.path.join(ROOT, "归墟桌面端")


def _gx_ensure_electron_shim():
    """CI 没有 node_modules/electron：用占位文件满足「运行时存在」检查（真实拉起一律 mock Popen）。"""
    if SK.qa_plugin_electron():
        return
    import atexit
    d = tempfile.mkdtemp(prefix="gx_electron_")
    exe = os.path.join(d, "electron.exe" if os.name == "nt" else "electron")
    with open(exe, "wb") as f:
        f.write(b"MZ")
    os.environ["GX_QA_ELECTRON"] = exe
    atexit.register(shutil.rmtree, d, True)


_gx_ensure_electron_shim()


class _FakeProc:
    """可控制退出码的假插件进程。"""

    def __init__(self, pid, rc=None):
        self.pid = pid
        self.rc = rc

    def poll(self):
        return self.rc


def _fake_subprocess(procs):
    state = {"calls": []}

    def _popen(*a, **kw):
        p = procs.pop(0)
        state["calls"].append((a, kw))
        return p

    fake = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2, Popen=mock.MagicMock(side_effect=_popen), state=state)
    return fake


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-safeexit-")
        SK._LAUNCH_STATE.clear()
        SK._SCAN_WINDOWS = False      # v0.37.0：单测不扫描桌面上真实的「提取问答」窗口
        self.core = Core(self.tmp)
        self.app = create_app(self.core, RuntimeConfig())
        self.cli = TestClient(self.app, base_url="http://127.0.0.1")

    def tearDown(self):
        SK._LAUNCH_STATE.clear()
        SK._SCAN_WINDOWS = True
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _logs(self):
        logs = self.core.logs(limit=40)
        return logs.get("logs") if isinstance(logs, dict) else (logs or [])


class LauncherTests(unittest.TestCase):
    def test_hidden_launcher_vbs(self):
        p = os.path.join(ROOT, "启动归墟（无黑窗）.vbs")
        self.assertTrue(os.path.isfile(p), p)
        with open(p, "rb") as f:
            raw = f.read()
        self.assertTrue(raw[:2] in (b"\xff\xfe", b"\xfe\xff"), "VBS 必须是 UTF-16（含 BOM），中文才不乱码")
        js = raw.decode("utf-16")
        for key in ("GX_HIDDEN_LAUNCH", "启动归墟.bat", "服务启动.log", "GX_LAUNCH_LOG", ", 0, False"):
            self.assertIn(key, js)
        self.assertIn("Scripting.FileSystemObject", js)
        self.assertNotIn("MsgBox \"没找到启动脚本", js)  # 精简版：找不到 bat 时由隐藏 cmd 报错进日志

    def test_bat_delegates_to_hidden_launcher(self):
        p = os.path.join(ROOT, "启动归墟.bat")
        raw = open(p, "rb").read()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), "bat 必须是 CRLF 换行（LF-only 会被 cmd 拆错行）")
        text = raw.decode("gbk")
        self.assertIn("if not defined GX_HIDDEN_LAUNCH (", text)
        self.assertIn("启动归墟（无黑窗）.vbs", text)
        self.assertIn(("ws" + "cript.exe"), text)
        self.assertIn(":maybe_pause", text)
        self.assertIn("if not defined GX_HIDDEN_LAUNCH pause", text)
        # 只有 :maybe_pause 子过程里的「if not defined ... pause」允许出现裸 pause；其余交互暂停全部改成 call :maybe_pause
        pauses = [ln.strip() for ln in text.splitlines() if ln.strip().lower() == "pause"]
        self.assertEqual(pauses, [], pauses)
        self.assertGreaterEqual(text.count("call :maybe_pause"), 5)
        # 参数透传保留
        self.assertIn("%PY% %APP_ENTRY% %*", text)


class ClosePluginTests(Base):
    def _launch(self, procs):
        fake = _fake_subprocess(procs)
        with mock.patch.object(SK, "subprocess", fake), \
                mock.patch.dict(os.environ, {"GX_QA_LAUNCH_DRY": ""}):
            r = self.cli.post("/api/v1/skills/qa_extract/launch")
        return r, fake

    def test_launch_reuses_running_plugin(self):
        proc = _FakeProc(6101)
        r, fake = self._launch([proc])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["pid"], 6101)
        r2 = self.cli.post("/api/v1/skills/qa_extract/launch")
        self.assertEqual(r2.status_code, 200, r2.text)
        d2 = r2.json()
        self.assertTrue(d2.get("reused"))
        self.assertEqual(d2["pid"], 6101)
        self.assertIn("已经在运行", d2["message"])
        self.assertEqual(fake.Popen.call_count, 1)

    def test_close_graceful(self):
        proc = _FakeProc(6102)
        self._launch([proc])
        targeted = {"n": 0}

        def _fake_request(pid, with_taskkill_fallback=False):
            targeted["n"] += 1
            proc.rc = 0          # 模拟插件收到 WM_CLOSE 后正常退出（退出码 0）
            return 1

        with mock.patch.object(SK, "_request_graceful_close", side_effect=_fake_request):
            r = self.cli.post("/api/v1/skills/qa_extract/close")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"] and d["closed"])
        self.assertFalse(d["forced"])
        self.assertEqual(d["state"], "exited")
        self.assertEqual(d["exit_code"], 0)
        self.assertEqual(d["pid"], 6102)
        st = self.cli.get("/api/v1/skills/qa_extract/launch-status").json()
        self.assertEqual(st["state"], "exited")
        self.assertEqual(st["exit_code"], 0)
        acts = [x.get("action") for x in self._logs()]
        self.assertIn("skill_close", acts)
        self.assertNotIn("skill_close_forced", acts)

    def test_close_timeout_forces_kill(self):
        proc = _FakeProc(6103)
        self._launch([proc])
        killed = []

        def _fake_force(pid):
            killed.append(pid)
            proc.rc = -9
            return True

        with mock.patch.object(SK, "_request_graceful_close", return_value=1), \
                mock.patch.object(SK, "_force_kill_pid", side_effect=_fake_force), \
                mock.patch.object(SK, "CLOSE_TIMEOUT_S", 0.25), \
                mock.patch.object(SK, "CLOSE_FORCE_WAIT_S", 0.3):
            r = self.cli.post("/api/v1/skills/qa_extract/close")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"] and d["closed"] and d["forced"])
        self.assertEqual(killed, [6103])
        self.assertEqual(d["exit_code"], -9)
        acts = [x.get("action") for x in self._logs()]
        self.assertIn("skill_close_forced", acts)

    def test_close_idle_and_close_all(self):
        r = self.cli.post("/api/v1/skills/qa_extract/close")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["state"], "idle")
        self.assertFalse(d["closed"])
        r = self.cli.post("/api/v1/skills/plugins/close-all")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["closed"], 0)
        self.assertEqual(d["running"], 0)

    def test_close_all_closes_running(self):
        proc = _FakeProc(6104)
        self._launch([proc])

        def _fake_request(pid, with_taskkill_fallback=False):
            proc.rc = 0
            return 1

        with mock.patch.object(SK, "_request_graceful_close", side_effect=_fake_request):
            r = self.cli.post("/api/v1/skills/plugins/close-all")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["closed"], 1)
        self.assertEqual(d["results"][0]["pid"], 6104)
        # 幂等：再调一次不会假装关了第二个
        r2 = self.cli.post("/api/v1/skills/plugins/close-all").json()
        self.assertEqual(r2["closed"], 0)


class SystemShutdownTests(Base):
    def test_shutdown_endpoint(self):
        srv = types.SimpleNamespace(should_exit=False)
        self.app.state.uvicorn_server = srv
        with mock.patch.object(SK, "close_all_plugins", return_value={"ok": True, "closed": 1, "running": 0,
                                                                       "results": [], "message": "已安全关闭 1 个插件窗口"}) as m:
            r = self.cli.post("/api/v1/system/shutdown", json={"reason": "unit-test", "close_plugins": True})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"] and d["closing"])
        self.assertTrue(d["stop_scheduled"])
        self.assertEqual(d["reason"], "unit-test")
        self.assertEqual(d["pid"], os.getpid())
        self.assertEqual(d["plugins"]["closed"], 1)
        m.assert_called_once()
        self.assertFalse(srv.should_exit)   # 稍微延后置真，保证响应先回到桌面端
        deadline = time.time() + 2.0
        while time.time() < deadline and not srv.should_exit:
            time.sleep(0.05)
        self.assertTrue(srv.should_exit)
        logs = self._logs()
        acts = [x.get("action") for x in logs]
        self.assertIn("system_shutdown", acts)

    def test_shutdown_without_server_still_ok(self):
        self.app.state.uvicorn_server = None
        r = self.cli.post("/api/v1/system/shutdown", json={"reason": "no-srv", "close_plugins": False})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"] and d["closing"])
        self.assertFalse(d["stop_scheduled"])

    def test_main_py_uses_explicit_uvicorn_server_and_closes_plugins(self):
        src = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
        for key in ("uvicorn.Config(", "uvicorn.Server(", "app.state.uvicorn_server = server",
                    "server.run()", "_sk.close_all_plugins(core)", "app_stop"):
            self.assertIn(key, src, key)
        # 显式 Server 才能在 /api/v1/system/shutdown 里设置 should_exit；不再用一行式 uvicorn.run
        self.assertNotIn("uvicorn.run(app", src)


class DesktopSafeExitTests(unittest.TestCase):
    def setUp(self):
        self.js = open(os.path.join(DESK_DIR, "main.js"), encoding="utf-8").read()

    def test_tray_quit_still_goes_through_quitByRequest(self):
        self.assertIn("click: () => quitByRequest()", self.js)
        self.assertIn("function quitByRequest() {", self.js)
        self.assertIn("quitting = true;\n  app.quit();", self.js)
        self.assertIn("{ label: '退出', role: 'quit' }", self.js)

    def test_graceful_shutdown_flow(self):
        for key in ("gracefulShutdown", "startGracefulShutdown", "waitServerExit", "httpJson",
                    "/api/v1/skills/plugins/close-all", "/api/v1/system/shutdown",
                    "close_plugins: true", "desktop_exit", "server_did_not_stop", ):
            if key == "server_did_not_stop":
                self.assertIn("server did not stop in time", self.js)
                continue
            self.assertIn(key, self.js, key)
        self.assertIn("app.on('before-quit', (event) => {", self.js)
        self.assertIn("if (!shutdownReady) {", self.js)
        self.assertIn("event.preventDefault();", self.js)
        self.assertIn("startGracefulShutdown();", self.js)
        # 退出前先关插件，再让本地服务停机，再等服务退出
        i1 = self.js.index("/api/v1/skills/plugins/close-all", self.js.index("async function gracefulShutdown"))
        i2 = self.js.index("/api/v1/system/shutdown", self.js.index("async function gracefulShutdown"))
        i3 = self.js.index("waitServerExit(", self.js.index("async function gracefulShutdown"))
        self.assertLess(i1, i2)
        self.assertLess(i2, i3)
        # 远程服务（非本机）不调用停机接口
        self.assertIn("isLocalBase()", self.js)
        # 仍然清理运行标记 / 销毁托盘
        self.assertIn("app.on('will-quit', clearRunningMarker);", self.js)
        self.assertIn("app.on('will-quit', destroyTray);", self.js)


class PluginHeartbeatTests(unittest.TestCase):
    def setUp(self):
        self.js = open(os.path.join(PLUGIN_DIR, "main.js"), encoding="utf-8").read()

    def test_heartbeat_contract(self):
        for key in ("startHeartbeat", "heartbeatTick", "autoQuitPlugin", "stopHeartbeat",
                    "HB_FAIL_MAX = 3", "/api/v1/health", "guixu-desktop", "running.json", "deskSeen"):
            self.assertIn(key, self.js, key)
        ready = self.js.index("app.whenReady().then(() => {")
        self.assertIn("startHeartbeat();", self.js[ready:ready + 400])
        bq = self.js.index("app.on('before-quit', () => {")
        self.assertIn("stopHeartbeat();", self.js[bq:bq + 220])
        # 自动退出走 app.quit()（触发 before-quit 清理读取助手），不是直接 process.exit
        qi = self.js.index("function autoQuitPlugin(why)")
        seg = self.js[qi:qi + 700]
        self.assertIn("app.quit();", seg)
        self.assertNotIn("process.exit", seg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
