# -*- coding: utf-8 -*-
"""v0.37 回归：连点只开一个「提取问答」插件 / 读窗口不再弹黑窗 / 长会话读取放宽与还原窗口。

验证：
  A 服务端并发启动：多个 launch 同时进来只 Popen 一次；重复 launch 返回 reused 同一个 pid；
    启动即登记（settle 空窗期不再被并发穿透）；启动秒退时清掉登记
  B 认领 / 清理桌面上的「提取问答」窗口：服务重启过或手动打开过的窗口，launch 会复用同一个 pid；
    close-all 会把没被跟踪的残留窗口也按「先优雅关闭、超时强杀」处理
  C 插件端静态契约：单实例锁（requestSingleInstanceLock + second-instance 提前台）；
    读取超时 16s → 60s；helper 隐藏子进程（CREATE_NO_WINDOW + SW_HIDE）；读前还原最小化窗口；
    uia_worker MTA；前端「提取问答」入口连点防重（v0.40.0 起启动不隐藏主界面，qaAwaiting 与旧桌面端提示已移除）
  D helper 行为：_hidden_worker_kwargs 带 CREATE_NO_WINDOW 与 SW_HIDE；_pid_alive 对真实进程判断正确

运行：app/.venv/Scripts/python.exe app/tests/test_v037_fixes.py
"""
import io
import os
import sys
import tempfile
import shutil
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core, ApiError             # noqa: E402
from services import skills as SK           # noqa: E402

PLUGIN_DIR = os.path.join(ROOT, "plugins", "qa-extract")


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
    def __init__(self, pid, rc=None):
        self.pid = pid
        self.rc = rc

    def poll(self):
        return self.rc


def _fake_subprocess(procs, delay=0.0):
    state = {"calls": []}
    lock = threading.Lock()

    def _popen(*a, **kw):
        with lock:
            state["calls"].append((a, kw))
        if delay:
            time.sleep(delay)
        with lock:
            return procs.pop(0)

    fake = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2, Popen=mock.MagicMock(side_effect=_popen), state=state)
    return fake


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-v037-")
        SK._LAUNCH_STATE.clear()
        SK._SCAN_WINDOWS = False
        self.core = Core(self.tmp)
        self.app = create_app(self.core, RuntimeConfig())
        self.launch_env = mock.patch.dict(os.environ, {"GX_QA_LAUNCH_DRY": ""})
        self.launch_env.start()

    def tearDown(self):
        self.launch_env.stop()
        SK._LAUNCH_STATE.clear()
        SK._SCAN_WINDOWS = True
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)


class LaunchConcurrencyTests(Base):
    def test_concurrent_launch_only_one_popen(self):
        proc = _FakeProc(7001)
        fake = _fake_subprocess([proc])
        results = []
        errors = []

        def _call():
            try:
                results.append(SK.launch_skill(self.core, "qa_extract"))
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        with mock.patch.object(SK, "subprocess", fake), mock.patch.object(SK, "LAUNCH_SETTLE_S", 0.4):
            ts = [threading.Thread(target=_call) for _ in range(3)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 3, results)
        self.assertEqual(fake.Popen.call_count, 1, "连点 3 次只应启动 1 个插件进程")
        pids = {r["pid"] for r in results}
        self.assertEqual(pids, {7001})
        reused = [r for r in results if r.get("reused")]
        self.assertGreaterEqual(len(reused), 2, results)

    def test_sequential_reuse(self):
        proc = _FakeProc(7002)
        fake = _fake_subprocess([proc])
        with mock.patch.object(SK, "subprocess", fake), mock.patch.object(SK, "LAUNCH_SETTLE_S", 0.05):
            r1 = SK.launch_skill(self.core, "qa_extract")
            r2 = SK.launch_skill(self.core, "qa_extract")
            r3 = SK.launch_skill(self.core, "qa_extract")
        self.assertEqual(fake.Popen.call_count, 1)
        self.assertEqual([r1["pid"], r2["pid"], r3["pid"]], [7002, 7002, 7002])
        self.assertTrue(r2.get("reused") and r3.get("reused"))

    def test_failed_settle_clears_state(self):
        proc = _FakeProc(7003, rc=5)
        fake = _fake_subprocess([proc])
        with mock.patch.object(SK, "subprocess", fake), mock.patch.object(SK, "LAUNCH_SETTLE_S", 0.05):
            with self.assertRaises(ApiError):
                SK.launch_skill(self.core, "qa_extract")
        self.assertEqual(SK._LAUNCH_STATE.get("qa_extract"), None)
        st = SK.launch_status(self.core, "qa_extract")
        self.assertEqual(st["state"], "idle")


class AdoptAndScanTests(Base):
    def test_adopt_existing_window(self):
        """服务重启过：桌面上已有「提取问答」窗口 → launch 复用同一个 pid，不新起进程。"""
        alive = {"v": True}
        fake = _fake_subprocess([])
        with mock.patch.object(SK, "_find_qa_plugin_pids", return_value=[8888]), \
                mock.patch.object(SK, "_pid_alive", side_effect=lambda pid: alive["v"] and int(pid) == 8888), \
                mock.patch.object(SK, "subprocess", fake):
            r = SK.launch_skill(self.core, "qa_extract")
            self.assertTrue(r.get("reused"))
            self.assertEqual(r["pid"], 8888)
            self.assertEqual(fake.Popen.call_count, 0)
            st = SK.launch_status(self.core, "qa_extract")
            self.assertTrue(st["running"])
            self.assertEqual(st["pid"], 8888)
            # close-all：按进程号把认领的窗口优雅关掉
            targeted = {"n": 0}

            def _grace(pid, with_taskkill_fallback=False):
                targeted["n"] += 1
                alive["v"] = False
                return 1

            with mock.patch.object(SK, "_request_graceful_close", side_effect=_grace):
                res = SK.close_all_plugins(self.core)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["closed"], 1)
        self.assertEqual(res["results"][0]["pid"], 8888)
        self.assertFalse(res["results"][0]["forced"])
        self.assertGreaterEqual(targeted["n"], 1)
        _lg = self.core.logs(limit=30)
        _items = _lg.get("logs") if isinstance(_lg, dict) else (_lg or [])
        acts = [x.get("action") for x in _items]
        self.assertIn("skill_close", acts)

    def test_close_all_scans_untracked_windows(self):
        """没有出现在 _LAUNCH_STATE 的残留「提取问答」窗口（手动启动 / 以前多开的）也要被关掉。"""
        state = {"pids": {9101: True, 9102: True}}
        with mock.patch.object(SK, "_find_qa_plugin_pids", return_value=[9101, 9102]), \
                mock.patch.object(SK, "_pid_alive", side_effect=lambda pid: state["pids"].get(int(pid), False)):
            def _grace(pid, with_taskkill_fallback=False):
                state["pids"][int(pid)] = False
                return 1

            with mock.patch.object(SK, "_request_graceful_close", side_effect=_grace):
                res = SK.close_all_plugins(self.core)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["closed"], 2, res)
        self.assertEqual(sorted(r["pid"] for r in res["results"]), [9101, 9102])

    def test_scan_env_off(self):
        with mock.patch.dict(os.environ, {"GX_NO_PLUGIN_SCAN": "1"}):
            SK._SCAN_WINDOWS = True
            self.assertEqual(SK._find_qa_plugin_pids(), [])

    def test_pid_alive_real(self):
        self.assertTrue(SK._pid_alive(os.getpid()))
        self.assertFalse(SK._pid_alive(999999))
        self.assertFalse(SK._pid_alive(0))


class PluginStaticTests(unittest.TestCase):
    def _read(self, rel):
        with io.open(os.path.join(PLUGIN_DIR, rel), encoding="utf-8") as f:
            return f.read()

    def test_main_single_instance_and_timeout(self):
        js = self._read("main.js")
        self.assertIn("app.requestSingleInstanceLock()", js)
        self.assertIn("HAS_SINGLE_LOCK", js)
        self.assertIn("app.on('second-instance'", js)
        self.assertIn("if (RUN_OVERLAY || !HAS_SINGLE_LOCK) return;", js)
        self.assertIn("timeout: 60 }, 80000", js)
        self.assertNotIn("timeout: 16 }, 25000", js)
        # v0.37.1：读取时助手可能把目标窗口临时带到前台，读完把插件窗口再拉回前面
        self.assertIn("const refocusMain = () =>", js)
        self.assertIn("refocusMain(); return r;", js)

    def test_helper_hidden_worker_and_restore(self):
        py = self._read(os.path.join("helper", "qa_helper.py"))
        self.assertIn("def _hidden_worker_kwargs(to):", py)
        self.assertIn("CREATE_NO_WINDOW", py)
        self.assertIn("STARTF_USESHOWWINDOW", py)
        self.assertIn("si.wShowWindow = 0", py)
        self.assertIn("**_hidden_worker_kwargs(to)", py)
        self.assertIn("def _ensure_not_iconic(hwnd):", py)
        self.assertIn("user32.IsIconic(h)", py)
        self.assertIn("user32.ShowWindow(h, SW_RESTORE)", py)
        self.assertIn("WORKER_TIMEOUT = 65.0", py)
        self.assertIn("restored = _ensure_not_iconic(hwnd)", py)

    def test_worker_mta(self):
        py = self._read(os.path.join("helper", "uia_worker.py"))
        self.assertIn("CoInitializeEx(None, 0)", py)

    def test_worker_com_route(self):
        """v0.37.1：读取器默认走 COM 的 FindAllBuildCache（缓存批量取回），.NET 路线只作兜底。"""
        py = self._read(os.path.join("helper", "uia_worker.py"))
        self.assertIn("sys.coinit_flags = 0", py)
        self.assertIn("def _com_extract(hwnd):", py)
        self.assertIn("FindAllBuildCache", py)
        self.assertIn("CachedControlType", py)
        self.assertIn("CachedBoundingRectangle", py)
        self.assertIn("cr.TreeScope = 7", py)
        self.assertIn("def _net_extract(hwnd):", py)
        self.assertIn("_net_extract(int(sys.argv[1], 0))", py)

    def test_helper_foreground_retry(self):
        py = self._read(os.path.join("helper", "qa_helper.py"))
        self.assertIn("def _bring_to_foreground(hwnd):", py)
        self.assertIn("user32.SetForegroundWindow(h)", py)
        self.assertIn("SwitchToThisWindow", py)
        self.assertIn("def _run_worker(hwnd, to):", py)
        self.assertIn("LOW_BLOCKS = 3", py)
        self.assertIn("ACTIVATE_WAIT_S = 0.9", py)
        self.assertIn("data[\"attempts\"] = 2", py)

    def test_frontend_guard_and_message(self):
        # v0.40.0 起：启动「提取问答」不再隐藏主界面 —— qaAwaiting 与 hideForExtract 报错翻译已移除；
        # 连点防重仍由 qaStarting 守住，完成事件 gx:qa-extract-done 不变。
        js = io.open(os.path.join(ROOT, "app", "web", "body-edit.js"), encoding="utf-8").read()
        self.assertIn("let qaStarting = false;", js)
        self.assertIn("if (qaStarting) return;", js)
        self.assertIn("gx:qa-extract-done", js)
        self.assertNotIn("qaAwaiting", js)
        self.assertNotIn("hideForExtract", js)
        self.assertNotIn("No handler registered", js)

    def test_renderer_loading_text(self):
        js = self._read(os.path.join("renderer", "app.js"))
        self.assertIn("长会话首次读取会慢一些", js)


class HelperBehaviorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helper_dir = os.path.join(PLUGIN_DIR, "helper")
        if helper_dir not in sys.path:
            sys.path.insert(0, helper_dir)
        import qa_helper
        cls.qh = qa_helper

    def test_hidden_worker_kwargs(self):
        if os.name != "nt":
            self.skipTest("Windows only")
        kw = self.qh._hidden_worker_kwargs(5)
        self.assertEqual(kw.get("timeout"), 5)
        self.assertTrue(kw.get("capture_output"))
        flags = kw.get("creationflags", 0)
        self.assertTrue(flags & 0x08000000, "必须带 CREATE_NO_WINDOW，否则读取时会弹黑色控制台窗口")
        si = kw.get("startupinfo")
        self.assertIsNotNone(si)
        self.assertTrue(si.dwFlags & 1)      # STARTF_USESHOWWINDOW
        self.assertEqual(si.wShowWindow, 0)  # SW_HIDE

    def test_worker_timeout_value(self):
        self.assertGreaterEqual(self.qh.WORKER_TIMEOUT, 60.0)

    def test_low_blocks_retries_after_foreground(self):
        """读到空壳（块数 < LOW_BLOCKS）→ 把目标窗口带到前台并再读一次；第二次块数多就用第二次的结果。"""
        calls = []

        def _fake_worker(hwnd, to):
            calls.append(int(hwnd))
            if len(calls) == 1:
                return {"ok": True, "blocks": [], "count": 0}
            return {"ok": True, "blocks": [{"t": "x"}] * 50, "count": 50}

        with mock.patch.object(self.qh, "_ensure_not_iconic", return_value=False), \
                mock.patch.object(self.qh, "_run_worker", side_effect=_fake_worker), \
                mock.patch.object(self.qh, "_bring_to_foreground", return_value=True) as _bf, \
                mock.patch.object(self.qh, "ACTIVATE_WAIT_S", 0.01):
            r = self.qh.extract(133166, 60)
        self.assertEqual(len(calls), 2)
        self.assertEqual(_bf.call_count, 1)
        self.assertEqual(r.get("attempts"), 2)
        self.assertTrue(r.get("activated"))
        self.assertEqual(r.get("count"), 50)
        self.assertTrue(r.get("ok"))

    def test_enough_blocks_no_retry(self):
        calls = []

        def _fake_worker(hwnd, to):
            calls.append(int(hwnd))
            return {"ok": True, "blocks": [{"t": "x"}] * 20, "count": 20}

        with mock.patch.object(self.qh, "_ensure_not_iconic", return_value=False), \
                mock.patch.object(self.qh, "_run_worker", side_effect=_fake_worker), \
                mock.patch.object(self.qh, "_bring_to_foreground", return_value=True) as _bf:
            r = self.qh.extract(133166, 60)
        self.assertEqual(len(calls), 1)
        self.assertEqual(_bf.call_count, 0)
        self.assertEqual(r.get("attempts"), 1)
        self.assertEqual(r.get("count"), 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
