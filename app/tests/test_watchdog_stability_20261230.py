# -*- coding: utf-8 -*-
"""归墟 · 稳定性优化与防卡死机制回归测试（2026-12-30）。

覆盖：
  A 静态契约：watchdog.py / watchdog_revive.py / main.py 接线 / system 路由接口 / health 锁超时 /
    scheduler·automation 不再静默吞异常 / core 日志链加锁与 SQLite 超时 / 前端 fetch 超时与资源版本号
  B 看门狗状态机（假时钟）：卡顿 → 转储 → 恢复；关自动重启只转储；卡死 → 触发重启（退出码 75 + 拉起复活助手）；
    重启预算耗尽 → 不再重启只记账；超窗预算自动作废；手动转储；真实心跳线程 + 事件循环打点
  C 健康检查防卡死：正常返回 busy=false；core 锁被占用时 0.3 秒内返回 busy=true；看门狗状态/转储接口
  D core 日志并发写入：多线程写哈希链日志后链完整、事件数不少
  E 后台循环错误节流日志
  F 全局异常钩子：后台线程未捕获异常记 thread_crash
  G 复活助手纯函数：进程等待 / 日志写入 / 端口探测

运行：app/.venv/Scripts/python.exe app/tests/test_watchdog_stability_20261230.py
"""
import asyncio
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(ROOT, "app", "tools")
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from seed import seed_if_empty  # noqa: E402
from services import watchdog as WD  # noqa: E402
from app import create_app  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:360]) if (extra and not cond) else ""))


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


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    wd_py = open(os.path.join(SERVER, "services", "watchdog.py"), encoding="utf-8").read()
    main_py = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
    sys_py = open(os.path.join(SERVER, "routers", "system.py"), encoding="utf-8").read()
    health_py = open(os.path.join(SERVER, "routers", "health.py"), encoding="utf-8").read()
    sched_py = open(os.path.join(SERVER, "services", "scheduler.py"), encoding="utf-8").read()
    auto_py = open(os.path.join(SERVER, "services", "automation.py"), encoding="utf-8").read()
    core_py = open(os.path.join(SERVER, "core.py"), encoding="utf-8").read()

    # ------------------------------------------------------------ A 静态契约
    check("A1 看门狗模块：心跳/转储/自动重启/退出码/预算/异常钩子/后台错误日志齐全",
          all(k in wd_py for k in ("class Watchdog", "def beat(", "def check_once(", "def dump_stacks(",
                                   "RESTART_EXIT_CODE = 75", "def attach_watchdog(", "def install_failure_hooks(",
                                   "def log_worker_error(", "faulthandler", "watchdog_revive.py")))
    check("A2 main.py 已接线：崩溃钩子 + 看门狗 + 优雅停机超时 + 退出前停看门狗",
          "WD.install_failure_hooks(core)" in main_py and "WD.attach_watchdog(app, core, args.port)" in main_py
          and "timeout_graceful_shutdown" in main_py and "_wd.stop()" in main_py)
    check("A3 system 路由提供 /watchdog 状态与 /watchdog/dump 手动转储",
          '@router.get("/watchdog")' in sys_py and '@router.post("/watchdog/dump")' in sys_py
          and "request_dump(tag)" in sys_py)
    check("A4 health 接口改成带超时拿锁，拿不到就标 busy 立即返回",
          "core.lock.acquire(timeout=_lock_wait())" in health_py and '"busy": busy' in health_py
          and "GX_HEALTH_LOCK_WAIT" in health_py)
    check("A5 后台循环异常不再静默吞掉（scheduler / automation 调 log_worker_error）",
          'log_worker_error(self.core, "scheduler", e)' in sched_py
          and 'log_worker_error(getattr(self.svc, "core", None), "automation", e)' in auto_py)
    check("A6 core：哈希链日志加并发锁 + SQLite busy timeout 放宽到 15 秒",
          "_LOG_CHAIN_LOCK = threading.RLock()" in core_py and "with _LOG_CHAIN_LOCK:" in core_py
          and "timeout=15.0, check_same_thread=False" in core_py)
    ann_js = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()
    menu_js = open(os.path.join(WEB, "reading-menu.js"), encoding="utf-8").read()
    index_html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    check("A6b 前端裸 fetch 加超时：批注 15 秒、AI 改写 60 秒，资源版本号已升",
          "AbortController" in ann_js and "15000" in ann_js and "AbortController" in menu_js and "60000" in menu_js
          and "/reading-annotations.js?v=1.2.1" in index_html and "/reading-menu.js?v=1.0.1" in index_html)
    revive_path = os.path.join(TOOLS, "watchdog_revive.py")
    sst_path = os.path.join(TOOLS, "start_service_task.py")
    check("A7 复活助手脚本存在且与启动工具（wait_health）对接",
          os.path.isfile(revive_path)
          and os.path.isfile(sst_path)
          and subprocess.run([sys.executable, "-m", "py_compile", revive_path, os.path.join(SERVER, "services", "watchdog.py"),
                              sst_path], capture_output=True).returncode == 0
          and hasattr(_load(sst_path, "sst_for_test"), "wait_health"))
    node = shutil.which("node")
    if node:
        ok = all(subprocess.run([node, "--check", os.path.join(WEB, f)], capture_output=True).returncode == 0
                 for f in ("reading-annotations.js", "reading-menu.js"))
        check("A8 node --check 前端改动的两个脚本语法正确", ok, None)
    else:
        check("A8 node --check（跳过：未安装 node）", True)

    # ------------------------------------------------------------ B 看门狗状态机
    tmp = tempfile.mkdtemp(prefix="gx_wd_")
    try:
        WALL0 = 1_700_000_000.0
        clk = FakeClock()
        fc = FakeCore(tmp)
        exits, spawns = [], []
        wd = WD.Watchdog(core=fc, port=8799, root=tmp, clock=clk, wall=lambda: WALL0 + clk.t,
                         spawn_fn=lambda: (spawns.append(1), 4242)[1], exit_fn=lambda c: exits.append(c),
                         lag_warn=5.0, lag_restart=12.0, restart_budget=2, budget_window=100.0,
                         auto_restart=True, cooldown=30.0, tick=0.5)
        wd.beat()
        clk.t = 4.9
        r = wd.check_once()
        log_dir0 = os.path.join(tmp, "日志")
        check("B1 心跳正常（停摆 4.9 秒 < 告警 5 秒）：不转储、不记日志",
              r["action"] == "ok" and wd.state == "ok" and not fc.logs and not os.path.isdir(log_dir0), r)
        clk.t = 6.0
        r = wd.check_once()
        dumps = [n for n in os.listdir(wd.log_dir) if n.startswith("卡死转储_")]
        content = open(os.path.join(wd.log_dir, dumps[0]), encoding="utf-8").read() if dumps else ""
        check("B2 停摆 6 秒 ≥ 告警 5 秒：记 watchdog_lag + 落堆栈转储（含全部线程堆栈/心跳停摆说明）",
              r["action"] == "dump" and wd.state == "lagging" and len(dumps) == 1
              and any(a == "watchdog_lag" for a, _s, _d in fc.logs)
              and "全部线程堆栈" in content and "事件循环心跳停摆：6.0 秒" in content,
              (r, dumps, content[:120]))
        wd.beat()
        clk.t = 8.0
        r = wd.check_once()
        rec = [x for x in fc.logs if x[0] == "watchdog_recovered"]
        check("B3 心跳恢复：状态回 ok，记 watchdog_recovered 且持续时长正确（≈6 秒）",
              r["action"] == "recovered" and wd.state == "ok" and len(rec) == 1
              and wd.last_recovered and wd.last_recovered["duration_sec"] >= 5.5,
              (r, rec, wd.last_recovered))

        # 自动重启
        clk2 = FakeClock(); fc2 = FakeCore(tmp); exits2, spawns2 = [], []
        wd2 = WD.Watchdog(core=fc2, port=8799, root=tmp, clock=clk2, wall=lambda: WALL0 + clk2.t,
                          spawn_fn=lambda: (spawns2.append(1), 5151)[1], exit_fn=lambda c: exits2.append(c),
                          lag_warn=5.0, lag_restart=12.0, restart_budget=2, budget_window=100.0,
                          auto_restart=True)
        wd2.beat(); clk2.t = 13.0
        r = wd2.check_once()
        check("B4 停摆 13 秒 ≥ 重启 12 秒：拉起复活助手 + 以退出码 75 退出 + 记 watchdog_restart 与重启次数",
              r["action"] == "restart" and spawns2 == [1] and exits2 == [75] and wd2.state == "restarting"
              and any(a == "watchdog_restart" for a, _s, _d in fc2.logs) and len(wd2.restarts) == 1
              and os.path.isfile(wd2.state_path),
              (r, exits2, spawns2))
        check("B5 退出前已写 restart 转储文件", any("restart" in n for n in os.listdir(wd2.log_dir)),
              os.listdir(wd2.log_dir))

        # 关自动重启：只转储
        clk3 = FakeClock(); fc3 = FakeCore(tmp); exits3 = []
        wd3 = WD.Watchdog(core=fc3, port=8799, root=tmp, clock=clk3, wall=lambda: WALL0 + clk3.t,
                          spawn_fn=lambda: 1, exit_fn=lambda c: exits3.append(c), lag_warn=5.0, lag_restart=12.0,
                          auto_restart=False)
        wd3.beat(); clk3.t = 13.0
        r = wd3.check_once()
        check("B6 关闭自动重启：卡死只转储 + 记 watchdog_hang，不退出、不拉复活助手",
              r["action"] == "hang" and exits3 == [] and wd3.state == "hang"
              and any(a == "watchdog_hang" for a, _s, _d in fc3.logs)
              and not any(a == "watchdog_restart" for a, _s, _d in fc3.logs), (r, exits3, wd3.state))

        # 预算耗尽：状态文件里已有 2 次（预算 2）
        fc4 = FakeCore(tmp); exits4, spawns4 = [], []
        import json as _json
        with open(os.path.join(tmp, "日志", "看门狗状态.json"), "w", encoding="utf-8") as f:
            _json.dump({"restarts": [WALL0 + 10, WALL0 + 20]}, f)
        clk4 = FakeClock()
        wd4 = WD.Watchdog(core=fc4, port=8799, root=tmp, clock=clk4, wall=lambda: WALL0 + clk4.t,
                          spawn_fn=lambda: (spawns4.append(1), 1)[1], exit_fn=lambda c: exits4.append(c),
                          lag_warn=5.0, lag_restart=12.0, restart_budget=2, budget_window=100.0, auto_restart=True)
        wd4.beat(); clk4.t = 13.0
        r = wd4.check_once()
        check("B7 重启预算（2 次/100 秒）已用完：不再重启（不退出、不拉助手），记 watchdog_restart_blocked",
              r["action"] == "blocked" and exits4 == [] and spawns4 == [] and wd4.state == "hang_no_restart"
              and any(a == "watchdog_restart_blocked" for a, _s, _d in fc4.logs), (r, exits4, wd4.state))

        # 预算超窗自动作废
        with open(os.path.join(tmp, "日志", "看门狗状态.json"), "w", encoding="utf-8") as f:
            _json.dump({"restarts": [WALL0 - 5000.0, WALL0 - 4000.0]}, f)
        clk5 = FakeClock(); fc5 = FakeCore(tmp); exits5 = []
        wd5 = WD.Watchdog(core=fc5, port=8799, root=tmp, clock=clk5, wall=lambda: WALL0 + clk5.t,
                          spawn_fn=lambda: 1, exit_fn=lambda c: exits5.append(c), lag_warn=5.0, lag_restart=12.0,
                          restart_budget=2, budget_window=100.0, auto_restart=True)
        wd5.beat(); clk5.t = 13.0
        r = wd5.check_once()
        check("B8 超出时间窗的旧重启记录自动作废：仍可触发重启",
              r["action"] == "restart" and exits5 == [75] and len(wd5.restarts) == 1, (r, exits5, wd5.restarts))

        # 手动转储
        p = wd2.request_dump("manual")
        check("B9 手动转储 request_dump：生成 manual 文件并记 watchdog_dump",
              bool(p) and os.path.isfile(p) and "manual" in os.path.basename(p)
              and any(a == "watchdog_dump" for a, _s, _d in fc2.logs)
              and "全部线程堆栈" in open(p, encoding="utf-8").read(), p)

        snap = wd2.snapshot()
        check("B10 snapshot 字段齐全", all(k in snap for k in ("enabled", "state", "loop_age_sec", "max_lag_sec",
                                                              "lag_warn_sec", "lag_restart_sec", "auto_restart",
                                                              "restart_budget", "restarts_recent", "last_dump",
                                                              "thread_alive", "pid", "port", "at")), snap)

        # 真实心跳线程 + 事件循环
        tmp2 = tempfile.mkdtemp(prefix="gx_wd_rt_")
        try:
            fc6 = FakeCore(tmp2)
            wd6 = WD.Watchdog(core=fc6, port=0, root=tmp2, tick=0.05, lag_warn=0.5, lag_restart=30.0,
                              check_every=0.05, auto_restart=False)

            async def _run_heartbeat():
                wd6.start_thread()
                wd6.attach_loop(asyncio.get_running_loop())
                await asyncio.sleep(0.6)
                mid = (wd6.beats, wd6.state, wd6._thread.is_alive())
                wd6.stop()
                return mid

            beats, st, alive = asyncio.run(_run_heartbeat())
            check("B11 真实心跳：事件循环每 0.05 秒打点，0.6 秒内 ≥5 次且不误报卡顿；stop() 后线程停止、状态 stopped",
                  beats >= 5 and st == "ok" and alive is True and wd6.state == "stopped"
                  and not (wd6._thread and wd6._thread.is_alive()), (beats, st, alive, wd6.state))
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------ C 健康检查 / 看门狗接口
    data = tempfile.mkdtemp(prefix="gx_wd_api_")
    core = None
    old_wait = os.environ.get("GX_HEALTH_LOCK_WAIT")
    try:
        core = Core(data)
        seed_if_empty(core)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        h = c.get("/api/v1/health")
        j = h.json()
        check("C1 正常 /health：200、ok=true、busy=false、stats 含 log_chain",
              h.status_code == 200 and j.get("ok") is True and j.get("busy") is False
              and (j.get("stats") or {}).get("log_chain", {}).get("ok") is True, j)
        check("C2 未挂看门狗时 /health 不带 watchdog 字段；/system/watchdog 报未启用",
              "watchdog" not in j and c.get("/api/v1/system/watchdog").json().get("enabled") is False,
              c.get("/api/v1/system/watchdog").json())
        # 锁被占用
        os.environ["GX_HEALTH_LOCK_WAIT"] = "0.25"
        core.lock.acquire()
        try:
            t0 = time.time()
            h2 = c.get("/api/v1/health")
            dt = time.time() - t0
            j2 = h2.json()
        finally:
            core.lock.release()
        check("C3 core 锁被长任务占用时：/health %.2f 秒内返回（≤2 秒）、ok=true、busy=true、仍带 stats 快照" % dt,
              h2.status_code == 200 and dt <= 2.0 and j2.get("ok") is True and j2.get("busy") is True
              and isinstance(j2.get("stats"), dict) and "log_chain" in j2["stats"], (dt, j2))
        # 挂上看门狗后：状态 + 手动转储
        wd_api = WD.Watchdog(core=core, port=8765, root=data, auto_restart=False)
        app.state.watchdog = wd_api
        sw = c.get("/api/v1/system/watchdog").json()
        h3 = c.get("/api/v1/health").json()
        dp = c.post("/api/v1/system/watchdog/dump", json={"tag": "manual"}).json()
        check("C4 挂看门狗后：/system/watchdog 返回完整状态；/health 带 watchdog 摘要；/watchdog/dump 生成转储文件",
              sw.get("ok") is True and sw.get("state") == "ok" and sw.get("lag_warn_sec") == 15.0
              and isinstance(h3.get("watchdog"), dict) and h3["watchdog"].get("state") == "ok"
              and dp.get("ok") is True and os.path.isfile(dp.get("file", ""))
              and "全部线程堆栈" in open(dp["file"], encoding="utf-8").read(), (sw, h3.get("watchdog"), dp))
    finally:
        if old_wait is None:
            os.environ.pop("GX_HEALTH_LOCK_WAIT", None)
        else:
            os.environ["GX_HEALTH_LOCK_WAIT"] = old_wait
        if core is not None:
            try:
                core.close()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(data, ignore_errors=True)

    # ------------------------------------------------------------ D 日志并发
    data = tempfile.mkdtemp(prefix="gx_wd_log_")
    core = None
    try:
        core = Core(data)
        errs = []

        def w(i):
            try:
                for k in range(25):
                    core.log("conc_test", "线程 %d 第 %d 条" % (i, k), {"i": i, "k": k})
            except Exception as e:  # noqa: BLE001
                errs.append("%s: %s" % (type(e).__name__, e))

        ths = [threading.Thread(target=w, args=(i,)) for i in range(6)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(timeout=60)
        res = Core.verify_chain(core.log_path)
        check("D1 6 线程并发写 150 条哈希链日志：无异常、链完整、事件数 150",
              not errs and res.get("ok") is True and res.get("events") == 150, (errs[:3], res))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(data, ignore_errors=True)

    # ------------------------------------------------------------ E 后台错误节流
    tmp3 = tempfile.mkdtemp(prefix="gx_wd_wk_")
    try:
        fc7 = FakeCore(tmp3)
        WD._WORKER_ERR.clear()
        r1 = WD.log_worker_error(fc7, "scheduler", ValueError("tick 坏了"))
        r2 = WD.log_worker_error(fc7, "scheduler", ValueError("又坏了"))
        WD._WORKER_ERR["scheduler"] -= 400.0
        r3 = WD.log_worker_error(fc7, "scheduler", ValueError("过了 5 分钟"))
        check("E1 后台循环错误节流：首次记、5 分钟内重复不再记、过窗再记；core 为空安全返回 False",
              r1 is True and r2 is False and r3 is True and len(fc7.logs) == 2
              and all(a == "worker_error" and "scheduler" in d.get("worker", "") for a, _s, d in fc7.logs)
              and WD.log_worker_error(None, "x", ValueError("y")) is False, fc7.logs)
    finally:
        shutil.rmtree(tmp3, ignore_errors=True)

    # ------------------------------------------------------------ F 全局异常钩子
    tmp4 = tempfile.mkdtemp(prefix="gx_wd_hook_")
    orig_t, orig_s = threading.excepthook, sys.excepthook
    try:
        fc8 = FakeCore(tmp4)
        crash_log = WD.install_failure_hooks(fc8, root=tmp4)
        t = threading.Thread(target=lambda: (_ for _ in ()).throw(RuntimeError("后台炸了")), name="t-boom")
        t.start(); t.join(timeout=5)
        hit = [x for x in fc8.logs if x[0] == "thread_crash"]
        check("F1 全局钩子：后台线程未捕获异常记 thread_crash（线程名 + 异常信息 + 堆栈）",
              crash_log.endswith("崩溃转储.log") and os.path.isfile(crash_log) and len(hit) == 1
              and "t-boom" in hit[0][1] and "RuntimeError" in hit[0][1] and "RuntimeError" in (hit[0][2] or {}).get("trace", ""),
              (crash_log, hit[:1]))
    finally:
        threading.excepthook, sys.excepthook = orig_t, orig_s
        try:
            import faulthandler
            faulthandler.disable()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp4, ignore_errors=True)

    # ------------------------------------------------------------ G 复活助手
    tmp5 = tempfile.mkdtemp(prefix="gx_wd_rv_")
    try:
        rv = _load(revive_path, "watchdog_revive_test")
        line = rv.log("测试日志一行", tmp5)
        lp = os.path.join(tmp5, "日志", "看门狗重启.log")
        check("G1 复活助手：根目录定位正确、日志写入 data/日志/看门狗重启.log",
              os.path.normcase(rv.ROOT) == os.path.normcase(ROOT) and os.path.isfile(lp)
              and "测试日志一行" in open(lp, encoding="utf-8").read() and "[" in line, lp)
        check("G2 等进程退出：不存在的 pid 立即返回 True（最多 0.5 秒）",
              rv.wait_pid_gone(999999, 0.5) is True)
        t0 = time.time()
        down = rv.wait_port_down(1, 2.0)
        check("G3 端口探测：未监听的端口 1 判定为不可达（Windows 回环拒绝约 1~2 秒内返回）",
              down is True and time.time() - t0 < 4.0, round(time.time() - t0, 2))
    finally:
        shutil.rmtree(tmp5, ignore_errors=True)

    print("=" * 60)
    print("合计 %d 项：通过 %d，失败 %d" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
