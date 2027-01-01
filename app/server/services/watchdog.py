# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.58 防卡死看门狗 + 进程级稳定性保护（纯标准库）。

三层防护
--------
1. **事件循环心跳**（async 任务，每 0.5 秒打一次点）：
   主线程的事件循环被同步代码卡住（大文件/循环/阻塞 IO）时心跳停止。
2. **看门狗线程**（daemon，独立于事件循环，自身不会被事件循环拖住）：
   - 心跳停摆 ≥ lag_warn（默认 15 秒）→ 写堆栈转储（data/日志/卡死转储_*.txt，含全部线程堆栈）+ 记 `watchdog_lag` 日志；
   - 心跳停摆 ≥ lag_restart（默认 60 秒）且开启自动重启、重启预算未用完 →
     先拉起「复活助手」app/tools/watchdog_revive.py（脱离进程组独立运行），再 os._exit(75)；
     复活助手等本进程退出后，用计划任务/直接方式重新拉起服务，服务自动恢复；
   - 重启预算：budget_window（默认 30 分钟）内最多 restart_budget（默认 3）次，防止「启动即卡 → 无限重启」。
     预算记录持久化在 data/日志/看门狗状态.json。
   - 卡顿恢复（心跳重新跳动）→ 记 `watchdog_recovered`（含卡顿时长）。
3. **全局异常钩子**：
   - threading.excepthook → 后台线程异常退出时记 `thread_crash`（不再静默消失）；
   - sys.excepthook → 主线程未捕获异常记 `process_crash`；
   - faulthandler 常开 → 原生层崩溃（访问冲突等）把堆栈写进 data/日志/崩溃转储.log。

环境变量（都可选）
------------------
GX_WATCHDOG=0                 关闭看门狗（默认开启）
GX_WATCHDOG_LAG_WARN=15       卡顿告警阈值（秒）
GX_WATCHDOG_LAG_RESTART=60    卡死自动重启阈值（秒）
GX_WATCHDOG_AUTO_RESTART=1    0 关闭自动重启（只转储 + 记日志）
GX_WATCHDOG_BUDGET=3          重启预算次数
GX_WATCHDOG_WINDOW=1800       重启预算窗口（秒）
GX_WATCHDOG_DUMP_KEEP=10      最多保留多少份转储文件
"""
import asyncio
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
import traceback

IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
DETACHED_PROCESS = 0x00000008 if IS_WIN else 0
CREATE_NEW_PROCESS_GROUP = 0x00000200 if IS_WIN else 0

DEFAULT_LAG_WARN = 15.0
DEFAULT_LAG_RESTART = 60.0
DEFAULT_TICK = 0.5
DEFAULT_CHECK_EVERY = 1.0
DUMP_COOLDOWN = 30.0          # 同一轮卡顿里，两次自动转储至少间隔这么久
RESTART_EXIT_CODE = 75

_WORKER_ERR_LOCK = threading.Lock()
_WORKER_ERR = {}              # 后台循环名 -> 上次记日志的 monotonic 时间
_CRASH_FH = None              # faulthandler 输出文件句柄（常开）


def _env_float(name, default):
    try:
        v = os.environ.get(name)
        return float(v) if v not in (None, "") else float(default)
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    try:
        v = os.environ.get(name)
        return int(float(v)) if v not in (None, "") else int(default)
    except (TypeError, ValueError):
        return int(default)


def _now_iso():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class Watchdog:
    """防卡死看门狗。线程循环只调用 check_once()；测试可直接驱动 check_once() 验证状态机。"""

    def __init__(self, core=None, port=8765, data_dir=None, *,
                 tick=DEFAULT_TICK, lag_warn=DEFAULT_LAG_WARN, lag_restart=DEFAULT_LAG_RESTART,
                 check_every=DEFAULT_CHECK_EVERY, auto_restart=True, restart_budget=3,
                 budget_window=1800.0, dump_keep=10, cooldown=DUMP_COOLDOWN,
                 clock=None, wall=None, spawn_fn=None, exit_fn=None, pid=None, root=None,
                 revive_script=None):
        self.core = core
        self.port = int(port)
        self.root = root or getattr(core, "root", None) or os.getcwd()
        self.log_dir = os.path.join(self.root, "日志")
        self.dump_keep = max(1, int(dump_keep))
        self.clock = clock or time.monotonic
        self.wall = wall or time.time
        # 防止误配成 0/负数导致空转、永远不检测或重启阈值先于告警阈值。
        self.tick = max(0.01, float(tick))
        self.check_every = max(0.05, float(check_every))
        self.lag_warn = max(0.05, float(lag_warn))
        self.lag_restart = max(self.lag_warn, float(lag_restart))
        self.auto_restart = bool(auto_restart)
        self.restart_budget = max(0, int(restart_budget))
        self.budget_window = max(1.0, float(budget_window))
        self.cooldown = max(0.0, float(cooldown))
        self.pid = int(pid if pid is not None else os.getpid())
        self.revive_script = revive_script or default_revive_script()
        self._spawn_fn = spawn_fn
        self._exit_fn = exit_fn
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._loop = None
        self._task = None

        self.started = self.clock()
        self.started_wall = self.wall()
        self._beat = self.started
        self._last_gap = 0.0               # 最近一次心跳与上一次心跳的间隔（用于还原真实卡顿时长）
        self.beats = 0
        self.max_lag = 0.0
        self.state = "ok"                  # ok / lagging / hang / hang_no_restart / restarting / stopped
        self.episode_start = None
        self.last_dump = ""
        self.last_dump_at = None
        self.last_recovered = None
        self.running = False
        self.spawn_failures = 0             # 复活助手未能拉起的次数（不退出、不消耗重启预算）
        self._spawn_fail_at = None          # 上次拉起失败的 monotonic；冷却后再试，避免刷屏
        self.error_count = 0                # 看门狗线程自身捕获的内部错误数
        self.last_error = ""
        self.last_error_at = None
        self.state_path = os.path.join(self.log_dir, "看门狗状态.json")
        self.restarts = self._load_restarts()

    # ---------------------------------------------------------------- 心跳
    def beat(self):
        """事件循环每次心跳调用一次。"""
        now = self.clock()
        self._last_gap = max(0.0, now - self._beat)
        self._beat = now
        self.beats += 1

    def loop_age(self):
        return max(0.0, self.clock() - self._beat)

    # ---------------------------------------------------------------- 重启预算
    def _load_restarts(self):
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            arr = d.get("restarts") if isinstance(d, dict) else None
            now = self.wall()
            return sorted(float(x) for x in (arr or []) if isinstance(x, (int, float)) and now - float(x) <= self.budget_window)
        except Exception:  # noqa: BLE001
            return []

    def _save_restarts(self):
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"restarts": self.restarts, "updated_at": _now_iso()}, f, ensure_ascii=False)
            os.replace(tmp, self.state_path)
        except Exception:  # noqa: BLE001
            pass

    def _budget_left(self):
        now = self.wall()
        self.restarts = [t for t in self.restarts if now - t <= self.budget_window]
        return self.restart_budget - len(self.restarts)

    # ---------------------------------------------------------------- 日志 / 转储
    def _log(self, action, summary, detail=None):
        core = self.core
        if core is None:
            return
        try:
            core.log(action, summary, detail)
        except Exception:  # noqa: BLE001
            pass

    def dump_stacks(self, tag="lag", age=None, force=True):
        """把当前所有线程堆栈写到 data/日志/卡死转储_*.txt，返回文件路径（未生成返回空串）。"""
        now_m = self.clock()
        if not force and self.last_dump_at is not None and (now_m - self.last_dump_at) < self.cooldown:
            return self.last_dump
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            path = os.path.join(self.log_dir, "卡死转储_%s_%s.txt" % (ts, tag))
            n = 1
            while os.path.exists(path):
                n += 1
                path = os.path.join(self.log_dir, "卡死转储_%s_%s_%d.txt" % (ts, tag, n))
            age_v = self.loop_age() if age is None else age
            with open(path, "w", encoding="utf-8") as f:
                f.write("归墟 · 卡死堆栈转储\n")
                f.write("时间：%s\n" % _now_iso())
                f.write("标签：%s\n" % tag)
                f.write("进程：pid=%s  端口=%s  运行 %.1f 秒\n" % (self.pid, self.port, self.clock() - self.started))
                f.write("事件循环心跳停摆：%.1f 秒（告警阈值 %.0f 秒 / 重启阈值 %.0f 秒）；历史最大停摆 %.1f 秒；心跳次数 %d\n"
                        % (age_v, self.lag_warn, self.lag_restart, self.max_lag, self.beats))
                f.write("状态：%s；自动重启=%s；窗口内已重启 %d/%d 次\n"
                        % (self.state, self.auto_restart, len(self.restarts), self.restart_budget))
                f.write("\n---- 全部线程堆栈（faulthandler）----\n")
                try:
                    faulthandler.dump_traceback(file=f, all_threads=True)
                except Exception:  # noqa: BLE001
                    f.write("(faulthandler 转储失败)\n" + traceback.format_exc())
                f.write("\n---- 线程列表 ----\n")
                for t in threading.enumerate():
                    try:
                        f.write("%-28s alive=%s daemon=%s ident=%s\n" % (t.name, t.is_alive(), t.daemon, t.ident))
                    except Exception:  # noqa: BLE001
                        pass
            self.last_dump = path
            self.last_dump_at = now_m
            self._prune_dumps()
            return path
        except Exception:  # noqa: BLE001
            return ""

    def _prune_dumps(self):
        try:
            names = sorted(n for n in os.listdir(self.log_dir) if n.startswith("卡死转储_") and n.endswith(".txt"))
            for n in names[:-self.dump_keep]:
                try:
                    os.remove(os.path.join(self.log_dir, n))
                except OSError:
                    pass
        except Exception:  # noqa: BLE001
            pass

    def request_dump(self, tag="manual"):
        """手动转储（供 POST /api/v1/system/watchdog/dump 立即抓现场）。"""
        path = self.dump_stacks(tag=tag, force=True)
        self._log("watchdog_dump", "看门狗：手动生成堆栈转储（%s）" % tag,
                  {"tag": tag, "file": path, "loop_age_sec": round(self.loop_age(), 2)})
        return path

    # ---------------------------------------------------------------- 状态机
    def check_once(self, now=None):
        """看门狗单次判定（线程循环每秒调一次；测试可直接调用）。返回本次动作摘要。"""
        if self.state == "stopped":
            return {"action": "stopped", "age": 0.0}
        t = self.clock() if now is None else now
        age = max(0.0, t - self._beat)
        if age > self.max_lag:
            self.max_lag = age
        if self.state == "restarting":          # 已触发自动重启（真实环境里进程即将退出）
            return {"action": "restarting", "age": age}

        if age >= self.lag_restart:
            return self._on_severe_hang(t, age)

        if age >= self.lag_warn:
            if self.state == "ok":
                self.state = "lagging"
                self.episode_start = t
                path = self.dump_stacks(tag="lag", age=age, force=True)
                self._log("watchdog_lag", "看门狗：主线程卡顿 %.1f 秒（告警阈值 %.0f 秒），已写堆栈转储" % (age, self.lag_warn),
                          {"loop_age_sec": round(age, 2), "file": path, "state": self.state})
                return {"action": "dump", "age": age, "file": path}
            if self.state == "lagging":
                path = self.dump_stacks(tag="lag", age=age, force=False)
                return {"action": "lagging", "age": age, "file": path}
            # 之前处于 hang / hang_no_restart，但仍未达到重启阈值（阈值被调大等情况）：维持并定期转储
            path = self.dump_stacks(tag=self.state, age=age, force=False)
            return {"action": self.state, "age": age, "file": path}

        # age < lag_warn：心跳已恢复
        if self.state in ("lagging", "hang", "hang_no_restart", "restart_failed"):
            # 卡顿时长：取「检测到卡顿 → 恢复」与「恢复心跳与上一次心跳的真实间隔」中的较大者，避免少算
            dur = max(0.0 if self.episode_start is None else max(0.0, t - self.episode_start), self._last_gap)
            self._last_gap = 0.0
            prev = self.state
            self.state = "ok"
            self.episode_start = None
            self._spawn_fail_at = None
            self.last_recovered = {"at": _now_iso(), "duration_sec": round(dur, 1), "from": prev}
            self._log("watchdog_recovered", "看门狗：主线程卡顿已恢复（持续约 %.1f 秒，原状态 %s）" % (dur, prev),
                      {"duration_sec": round(dur, 1), "from": prev, "max_lag_sec": round(self.max_lag, 2)})
            return {"action": "recovered", "age": age, "duration": dur}
        return {"action": "ok", "age": age}

    def _on_severe_hang(self, t, age):
        if not self.auto_restart:
            if self.state not in ("hang", "hang_no_restart", "restart_failed"):
                self.state = "hang"
                self.episode_start = t
                self.dump_stacks(tag="hang", age=age, force=True)
                self._log("watchdog_hang", "看门狗：主线程卡死 %.1f 秒（已关闭自动重启，仅转储与记录）" % age,
                          {"loop_age_sec": round(age, 2), "file": self.last_dump})
            else:
                self.dump_stacks(tag="hang", age=age, force=False)
            return {"action": "hang", "age": age, "file": self.last_dump}

        left = self._budget_left()
        if left <= 0:
            if self.state != "hang_no_restart":
                self.state = "hang_no_restart"
                self.episode_start = t
                self.dump_stacks(tag="hang", age=age, force=True)
                self._log("watchdog_restart_blocked",
                          "看门狗：主线程卡死 %.1f 秒，但 %.0f 秒内已自动重启 %d 次（预算用完），不再自动重启；请手动重启服务或查看转储" % (
                              age, self.budget_window, len(self.restarts)),
                          {"loop_age_sec": round(age, 2), "file": self.last_dump, "restarts": self.restarts})
            else:
                self.dump_stacks(tag="hang", age=age, force=False)
            return {"action": "blocked", "age": age, "file": self.last_dump}

        # 拉起失败后的冷却期内不重复尝试；主线程即便仍卡住，也保留进程供人工介入。
        if self.state == "restart_failed" and self._spawn_fail_at is not None:
            wait = self.cooldown - max(0.0, self.clock() - self._spawn_fail_at)
            if wait > 0:
                return {"action": "restart_failed", "age": age, "file": self.last_dump,
                        "retry_in_sec": round(wait, 1)}

        # 只有确认复活助手已成功创建，才记账并退出；否则会「旧进程退出 + 没有新进程」。
        spawned = None
        spawn_error = ""
        try:
            spawned = self._spawn()
        except Exception as e:  # noqa: BLE001
            spawn_error = "%s: %s" % (type(e).__name__, e)
        if not spawned:
            self.state = "restart_failed"
            if self.episode_start is None:
                self.episode_start = t
            self._spawn_fail_at = self.clock()
            self.spawn_failures += 1
            path = self.dump_stacks(tag="restart_failed", age=age, force=True)
            self._log("watchdog_restart_spawn_failed",
                      "看门狗：拉起复活助手失败，保持旧进程存活并在 %.0f 秒后重试：%s" % (
                          self.cooldown, spawn_error or "未返回子进程 pid"),
                      {"error": spawn_error or "spawn returned no pid", "file": path,
                       "spawn_failures": self.spawn_failures, "retry_after_sec": self.cooldown})
            return {"action": "restart_failed", "age": age, "file": path, "error": spawn_error}

        self.state = "restarting"
        self.episode_start = t
        self.restarts.append(self.wall())
        self._save_restarts()
        path = self.dump_stacks(tag="restart", age=age, force=True)
        self._log("watchdog_restart",
                  "看门狗：主线程卡死 %.1f 秒，触发自动重启（本窗口第 %d/%d 次）" % (age, len(self.restarts), self.restart_budget),
                  {"loop_age_sec": round(age, 2), "file": path, "restarts": self.restarts,
                   "exit_code": RESTART_EXIT_CODE, "pid": self.pid, "port": self.port})
        try:
            self._exit(RESTART_EXIT_CODE)
        except SystemExit:
            raise
        except Exception:  # noqa: BLE001
            pass
        return {"action": "restart", "age": age, "file": path, "spawned": spawned}

    # ---------------------------------------------------------------- 复活助手
    def _real_spawn(self):
        """拉起独立进程 watchdog_revive.py（等本进程退出 → 重新拉起服务）。"""
        script = self.revive_script
        args = [sys.executable, script, "--parent", str(self.pid), "--port", str(self.port)]
        # 必须把实际数据目录交给复活助手；否则自定义 --data 的实例会被错误地用默认库拉起。
        if self.root:
            args += ["--data-dir", os.path.abspath(self.root)]
        kw = dict(cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  close_fds=True)
        if IS_WIN:
            kw["creationflags"] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        p = subprocess.Popen(args, **kw)
        return p.pid

    def _spawn(self):
        return self._spawn_fn() if self._spawn_fn is not None else self._real_spawn()

    def _exit(self, code):
        fn = self._exit_fn or os._exit
        return fn(code)

    # ---------------------------------------------------------------- 线程 / 事件循环
    def start_thread(self):
        if self._thread and self._thread.is_alive():
            return self
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._run, name="gx-watchdog", daemon=True)
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.wait(self.check_every):
            try:
                self.check_once()
            except Exception as e:  # noqa: BLE001
                # 看门狗不能因一次内部异常静默退出；记录并继续下一轮。
                self._record_internal_error(e)

    def _record_internal_error(self, e):
        self.error_count += 1
        self.last_error = "%s: %s" % (type(e).__name__, str(e)[:300])
        self.last_error_at = _now_iso()
        log_worker_error(self.core, "watchdog", e)

    def attach_loop(self, loop):
        """在给定事件循环上启动心跳任务（由 startup 事件调用）。"""
        self._loop = loop
        if self._task is None or self._task.done():
            self._task = loop.create_task(self._beat_loop())
        return self._task

    async def _beat_loop(self):
        while not self._stop.is_set():
            self.beat()
            try:
                await asyncio.sleep(self.tick)
            except asyncio.CancelledError:
                break

    def stop(self):
        """停心跳与线程（正常退出时调用，避免把停服过程误判为卡死）。"""
        if self.state != "stopped":
            self.state = "stopped"
        self.running = False
        self._stop.set()
        task = self._task
        if task is not None and not task.done():
            try:
                task.cancel()
            except Exception:  # noqa: BLE001
                pass
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._thread = None

    def snapshot(self):
        return {
            "enabled": self.running,
            "pid": self.pid, "port": self.port, "state": self.state,
            "uptime_sec": round(max(0.0, self.clock() - self.started), 1),
            "loop_age_sec": round(self.loop_age(), 2), "beats": self.beats,
            "max_lag_sec": round(self.max_lag, 2),
            "lag_warn_sec": self.lag_warn, "lag_restart_sec": self.lag_restart,
            "auto_restart": self.auto_restart, "restart_budget": self.restart_budget,
            "budget_window_sec": self.budget_window,
            "restarts_recent": len(self.restarts),
            "last_dump": self.last_dump, "last_dump_at": self.last_dump_at,
            "last_recovered": self.last_recovered,
            "thread_alive": bool(self._thread and self._thread.is_alive()),
            "errors": self.error_count, "last_error": self.last_error, "last_error_at": self.last_error_at,
            "spawn_failures": self.spawn_failures, "restart_failed": self.state == "restart_failed",
            "at": _now_iso(),
        }


# ==================================================================== 接线 / 工具

def default_revive_script():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(root, "app", "tools", "watchdog_revive.py")


def attach_watchdog(app, core, port=8765):
    """把看门狗挂到 FastAPI app（main.py 调用）；GX_WATCHDOG=0 时不启用。"""
    if os.environ.get("GX_WATCHDOG", "1") == "0":
        app.state.watchdog = None
        return None
    wd = Watchdog(
        core=core, port=port,
        tick=_env_float("GX_WATCHDOG_TICK", DEFAULT_TICK),
        lag_warn=_env_float("GX_WATCHDOG_LAG_WARN", DEFAULT_LAG_WARN),
        lag_restart=_env_float("GX_WATCHDOG_LAG_RESTART", DEFAULT_LAG_RESTART),
        check_every=_env_float("GX_WATCHDOG_CHECK_EVERY", DEFAULT_CHECK_EVERY),
        auto_restart=os.environ.get("GX_WATCHDOG_AUTO_RESTART", "1") != "0",
        restart_budget=_env_int("GX_WATCHDOG_BUDGET", 3),
        budget_window=_env_float("GX_WATCHDOG_WINDOW", 1800.0),
        dump_keep=_env_int("GX_WATCHDOG_DUMP_KEEP", 10),
    )
    app.state.watchdog = wd

    @app.on_event("startup")
    async def _watchdog_startup():
        try:
            wd.attach_loop(asyncio.get_running_loop())
            wd.start_thread()
        except Exception as e:  # noqa: BLE001
            wd.running = False
            log_worker_error(core, "watchdog-startup", e)

    @app.on_event("shutdown")
    async def _watchdog_shutdown():
        try:
            wd.stop()
        except Exception:  # noqa: BLE001
            pass

    return wd


def install_failure_hooks(core, root=None):
    """装全局异常钩子 + faulthandler 崩溃转储（main.py 启动时调用一次）。返回崩溃转储文件路径。"""
    root = root or getattr(core, "root", None) or os.getcwd()
    log_dir = os.path.join(root, "日志")
    path = os.path.join(log_dir, "崩溃转储.log")
    global _CRASH_FH
    try:
        os.makedirs(log_dir, exist_ok=True)
        if _CRASH_FH is None:
            _CRASH_FH = open(path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_CRASH_FH, all_threads=True)
    except Exception:  # noqa: BLE001
        pass

    def _log(action, summary, detail):
        try:
            core.log(action, summary, detail)
        except Exception:  # noqa: BLE001
            pass

    def _thread_hook(args):
        try:
            name = getattr(getattr(args, "thread", None), "name", "?")
            exc = getattr(args, "exc_value", None)
            tb = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            _log("thread_crash", "后台线程「%s」异常退出：%s: %s" % (name, getattr(args.exc_type, "__name__", "?"), exc),
                 {"thread": name, "trace": tb[-2500:]})
        except Exception:  # noqa: BLE001
            pass

    def _sys_hook(exc_type, exc_value, tb):
        try:
            sys.__excepthook__(exc_type, exc_value, tb)
        except Exception:  # noqa: BLE001
            pass
        try:
            text = "".join(traceback.format_exception(exc_type, exc_value, tb))
            _log("process_crash", "主进程未捕获异常：%s: %s" % (getattr(exc_type, "__name__", "?"), exc_value),
                 {"trace": text[-2500:]})
        except Exception:  # noqa: BLE001
            pass

    threading.excepthook = _thread_hook
    sys.excepthook = _sys_hook
    return path


def log_worker_error(core, name, exc, throttle_sec=300.0):
    """后台循环异常时调用：同一循环名 5 分钟内只记一次，避免刷屏但不再静默吞掉。返回是否真的记了。"""
    if core is None:
        return False
    now = time.monotonic()
    with _WORKER_ERR_LOCK:
        last = _WORKER_ERR.get(name)
        if last is not None and (now - last) < throttle_sec:
            return False
        _WORKER_ERR[name] = now
    try:
        core.log("worker_error", "后台循环「%s」异常：%s: %s" % (name, type(exc).__name__, str(exc)[:160]),
                 {"worker": name, "error": "%s: %s" % (type(exc).__name__, str(exc)[:300]),
                  "trace": traceback.format_exc()[-1500:]})
    except Exception:  # noqa: BLE001
        pass
    return True
