# -*- coding: utf-8 -*-
"""归墟 v0.59 稳定性加固回归：复活失败不退出、数据目录保真、看门狗自愈与轻量探活。

运行：app/.venv/Scripts/python.exe app/tests/test_stability_hardening_20261230.py
"""
import asyncio
import importlib.util
import inspect
import os
import shutil
import sys
import tempfile
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from app import create_app  # noqa: E402
from services import watchdog as WD  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeCore:
    def __init__(self, root):
        self.root = root
        self.logs = []

    def log(self, action, summary, detail=None):
        self.logs.append((action, summary, detail))


def _load_reviver():
    path = os.path.join(ROOT, "app", "tools", "watchdog_revive.py")
    spec = importlib.util.spec_from_file_location("watchdog_revive_hardening_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WatchdogHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx_wd_hard_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_invalid_thresholds_are_normalized(self):
        wd = WD.Watchdog(root=self.tmp, tick=0, check_every=-1, lag_warn=-5, lag_restart=-8,
                         restart_budget=-2, budget_window=0, cooldown=-3)
        self.assertGreaterEqual(wd.tick, 0.01)
        self.assertGreaterEqual(wd.check_every, 0.05)
        self.assertGreaterEqual(wd.lag_warn, 0.05)
        self.assertGreaterEqual(wd.lag_restart, wd.lag_warn)
        self.assertEqual(wd.restart_budget, 0)
        self.assertGreaterEqual(wd.budget_window, 1.0)
        self.assertGreaterEqual(wd.cooldown, 0.0)
        wd2 = WD.Watchdog(root=self.tmp, lag_warn=10, lag_restart=2)
        self.assertEqual(wd2.lag_restart, 10)

    def test_02_spawn_failure_keeps_process_alive_and_retries_without_budget_leak(self):
        clk = FakeClock()
        fc = FakeCore(self.tmp)
        exits, calls = [], []
        allow = {"ok": False}

        def spawn():
            calls.append(1)
            if not allow["ok"]:
                raise OSError("simulated reviver unavailable")
            return 4242

        wd = WD.Watchdog(core=fc, root=self.tmp, clock=clk, wall=lambda: 1_700_000_000 + clk.t,
                         spawn_fn=spawn, exit_fn=lambda c: exits.append(c),
                         lag_warn=1, lag_restart=2, cooldown=30, auto_restart=True)
        wd.beat()
        clk.t = 3.0
        r1 = wd.check_once()
        self.assertEqual(r1["action"], "restart_failed")
        self.assertEqual(wd.state, "restart_failed")
        self.assertEqual(exits, [])
        self.assertEqual(wd.restarts, [])
        self.assertEqual(wd.spawn_failures, 1)
        self.assertEqual(len(calls), 1)
        self.assertTrue(any(a == "watchdog_restart_spawn_failed" for a, _s, _d in fc.logs))
        self.assertFalse(any(a == "watchdog_restart" for a, _s, _d in fc.logs))
        self.assertTrue(os.path.isfile(wd.last_dump) and "restart_failed" in os.path.basename(wd.last_dump))
        snap = wd.snapshot()
        self.assertEqual(snap["spawn_failures"], 1)
        self.assertTrue(snap["restart_failed"])
        # 冷却期内只返回等待，不刷日志，也不反复尝试。
        clk.t = 10.0
        r2 = wd.check_once()
        self.assertEqual(r2["action"], "restart_failed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(wd.spawn_failures, 1)
        self.assertGreater(r2["retry_in_sec"], 0)
        # 冷却结束且复活助手能拉起：这时才退出、才消耗预算。
        allow["ok"] = True
        clk.t = 33.0
        r3 = wd.check_once()
        self.assertEqual(r3["action"], "restart")
        self.assertEqual(exits, [75])
        self.assertEqual(len(wd.restarts), 1)
        self.assertEqual(wd.state, "restarting")
        self.assertEqual(len(calls), 2)

    def test_03_spawn_returning_no_pid_is_failure_not_exit(self):
        clk = FakeClock()
        exits = []
        wd = WD.Watchdog(core=FakeCore(self.tmp), root=self.tmp, clock=clk, wall=lambda: 1_700_000_000 + clk.t,
                         spawn_fn=lambda: None, exit_fn=lambda c: exits.append(c),
                         lag_warn=1, lag_restart=2, cooldown=30, auto_restart=True)
        wd.beat()
        clk.t = 3.0
        r = wd.check_once()
        self.assertEqual(r["action"], "restart_failed")
        self.assertEqual(exits, [])
        self.assertEqual(wd.restarts, [])
        self.assertEqual(wd.spawn_failures, 1)

    def test_04_heartbeat_recovery_from_restart_failed(self):
        clk = FakeClock()
        wd = WD.Watchdog(core=FakeCore(self.tmp), root=self.tmp, clock=clk, wall=lambda: 1_700_000_000 + clk.t,
                         spawn_fn=lambda: 1 / 0, exit_fn=lambda c: self.fail("must not exit"),
                         lag_warn=1, lag_restart=2, cooldown=30, auto_restart=True)
        wd.beat()
        clk.t = 3.0
        self.assertEqual(wd.check_once()["action"], "restart_failed")
        clk.t = 3.25
        wd.beat()
        clk.t = 3.5
        r = wd.check_once()
        self.assertEqual(r["action"], "recovered")
        self.assertEqual(wd.state, "ok")
        self.assertEqual(wd.last_recovered["from"], "restart_failed")
        self.assertIsNone(wd._spawn_fail_at)

    def test_05_watchdog_internal_error_is_logged_and_loop_survives(self):
        wd = WD.Watchdog(core=FakeCore(self.tmp), root=self.tmp, tick=0.01, check_every=0.05,
                         auto_restart=False)
        calls = []

        def flaky_check():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("simulated observer bug")
            wd._stop.set()
            return {"action": "ok"}

        wd.check_once = flaky_check
        WD._WORKER_ERR.clear()
        wd.start_thread()
        wd._thread.join(timeout=2.0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(wd.error_count, 1)
        self.assertIn("RuntimeError", wd.last_error)
        self.assertTrue(wd.last_error_at)
        self.assertTrue(any(a == "worker_error" and d.get("worker") == "watchdog" for a, _s, d in wd.core.logs))
        wd.stop()

    def test_06_real_spawn_passes_custom_data_dir(self):
        captured = {}
        orig = WD.subprocess.Popen
        try:
            def fake_popen(args, **kw):
                captured["args"], captured["kw"] = list(args), kw
                return types.SimpleNamespace(pid=43210)
            WD.subprocess.Popen = fake_popen
            custom = os.path.join(self.tmp, "custom-data")
            wd = WD.Watchdog(root=custom, port=8899, auto_restart=False)
            self.assertEqual(wd._real_spawn(), 43210)
            self.assertEqual(captured["args"][-2:], ["--data-dir", os.path.abspath(custom)])
            self.assertIn("watchdog_revive.py", " ".join(captured["args"]))
        finally:
            WD.subprocess.Popen = orig


class ReviverHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx_rv_hard_")
        self.rv = _load_reviver()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_07_direct_spawn_passes_original_data_dir(self):
        captured = {}
        orig = self.rv.subprocess.Popen
        try:
            def fake_popen(args, **kw):
                captured["args"], captured["kw"] = list(args), kw
                return types.SimpleNamespace(pid=321)
            self.rv.subprocess.Popen = fake_popen
            custom = os.path.join(self.tmp, "custom data")
            self.assertEqual(self.rv.spawn_direct(8899, custom), 321)
            self.assertIn("--data", captured["args"])
            self.assertEqual(captured["args"][captured["args"].index("--data") + 1], os.path.abspath(custom))
            self.assertEqual(captured["args"][captured["args"].index("--port") + 1], "8899")
        finally:
            self.rv.subprocess.Popen = orig

    def test_08_custom_instance_skips_task_scheduler_and_keeps_params(self):
        seen = {}
        orig_spawn, orig_wait_port, orig_sleep = self.rv.spawn_direct, self.rv.wait_port_down, self.rv.time.sleep
        old_mod = sys.modules.get("start_service_task")
        try:
            def fake_sst():
                mod = types.ModuleType("start_service_task")

                def ensure_service(*a, **k):
                    raise AssertionError("task scheduler must not be used for a custom instance")

                def wait_health(port, timeout=90.0):
                    seen["health_port"] = port
                    return {"version": "test"}
                mod.ensure_service, mod.wait_health = ensure_service, wait_health
                return mod
            sys.modules["start_service_task"] = fake_sst()
            self.rv.wait_pid_gone = lambda pid, timeout: True
            self.rv.wait_port_down = lambda port, timeout: True
            self.rv.time.sleep = lambda _s: None
            self.rv.spawn_direct = lambda port, data_dir=None: (seen.update(port=port, data_dir=data_dir), 777)[1]
            ok = self.rv.revive(parent_pid=999999, port=8899, data_dir=self.tmp, timeout=2)
            self.assertTrue(ok)
            self.assertEqual(seen.get("port"), 8899)
            self.assertEqual(seen.get("data_dir"), self.tmp)
        finally:
            self.rv.spawn_direct, self.rv.wait_port_down, self.rv.time.sleep = orig_spawn, orig_wait_port, orig_sleep
            if old_mod is None:
                sys.modules.pop("start_service_task", None)
            else:
                sys.modules["start_service_task"] = old_mod

    def test_09_abort_when_old_process_still_alive(self):
        orig_wait, orig_spawn, orig_port = self.rv.wait_pid_gone, self.rv.spawn_direct, self.rv.wait_port_down
        called = []
        try:
            self.rv.wait_pid_gone = lambda pid, timeout: False
            self.rv.spawn_direct = lambda *a, **k: called.append("spawn")
            self.rv.wait_port_down = lambda *a, **k: called.append("port")
            r = self.rv.revive(parent_pid=os.getpid(), port=8899, parent_wait=0.01, timeout=1,
                               data_dir=self.tmp, kill_stuck=False)
            self.assertFalse(r)
            self.assertEqual(called, [])
        finally:
            self.rv.wait_pid_gone, self.rv.spawn_direct, self.rv.wait_port_down = orig_wait, orig_spawn, orig_port


class LiveProbeTests(unittest.TestCase):
    def test_10_live_probe_bypasses_core_lock_and_is_async(self):
        from routers import health as health_router
        self.assertTrue(inspect.iscoroutinefunction(health_router.health_live))
        tmp = tempfile.mkdtemp(prefix="gx_wd_live_")
        core = None
        try:
            core = Core(tmp)
            app = create_app(core, RuntimeConfig())
            c = TestClient(app, base_url="http://127.0.0.1")
            first = c.get("/api/v1/health/live")
            self.assertEqual(first.status_code, 200)
            self.assertIs(first.json().get("alive"), True)
            self.assertNotIn("stats", first.json())
            core.lock.acquire()
            try:
                t0 = time.perf_counter()
                r = c.get("/api/v1/health/live")
                elapsed = time.perf_counter() - t0
            finally:
                core.lock.release()
            self.assertEqual(r.status_code, 200)
            self.assertIs(r.json().get("alive"), True)
            self.assertLess(elapsed, 0.5, "live probe must not wait for the Core lock")
            wd = WD.Watchdog(core=core, root=tmp, auto_restart=False)
            app.state.watchdog = wd
            j = c.get("/api/v1/health/live").json()
            self.assertEqual(j["watchdog"]["state"], "ok")
            sw = c.get("/api/v1/system/watchdog").json()
            self.assertEqual(sw["errors"], 0)
            self.assertEqual(sw["spawn_failures"], 0)
            self.assertFalse(sw["restart_failed"])
        finally:
            if core is not None:
                core.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_11_real_event_loop_block_is_dumped_then_recovered(self):
        tmp = tempfile.mkdtemp(prefix="gx_wd_loop_")

        async def scenario():
            wd = WD.Watchdog(core=FakeCore(tmp), root=tmp, tick=0.03, check_every=0.05,
                             lag_warn=0.18, lag_restart=30, auto_restart=False)
            wd.attach_loop(asyncio.get_running_loop())
            wd.start_thread()
            try:
                await asyncio.sleep(0.08)
                self.assertEqual(wd.state, "ok")
                # 故障注入：同步调用阻塞真实事件循环，watcher 由独立线程继续观察。
                time.sleep(0.50)
                await asyncio.sleep(0.32)
                snap = wd.snapshot()
                self.assertEqual(snap["state"], "ok")
                self.assertGreaterEqual(snap["max_lag_sec"], 0.30)
                self.assertTrue(wd.last_dump and os.path.isfile(wd.last_dump))
                self.assertTrue(str(wd.last_dump).endswith(".txt"))
                self.assertIn("MainThread", open(wd.last_dump, encoding="utf-8", errors="replace").read())
                self.assertTrue(wd.last_recovered)
                self.assertEqual(wd.last_recovered["from"], "lagging")
                self.assertGreaterEqual(wd.last_recovered["duration_sec"], 0.30)
            finally:
                wd.stop()

        try:
            asyncio.run(scenario())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
