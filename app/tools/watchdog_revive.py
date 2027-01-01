# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""看门狗的「复活助手」：等卡死的旧服务进程退出后，把归墟服务重新拉起来。

由 services/watchdog.py 在触发自动重启时以独立进程（脱离进程组）拉起：
    python app/tools/watchdog_revive.py --parent <旧服务 pid> --port 8765

流程：
  1. 等旧进程退出（最多 --parent-wait 秒；超时仍在则尝试 taskkill 强杀兜底）；
  2. 等端口健康检查变「不可达」（确认端口释放）；
  3. 依次尝试：
     a) 任务计划程序（start_service_task.ensure_service，与 启动服务 一致，脱离会话进程树）；
     b) 直接以独立进程拉起 app/server/main.py（脱离进程组）；
  4. 结果追加写入 <数据目录>/日志/看门狗重启.log（同时打印）。
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))            # 归墟 根目录
SERVER = os.path.join(ROOT, "app", "server")

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
DETACHED_PROCESS = 0x00000008 if os.name == "nt" else 0
CREATE_NEW_PROCESS_GROUP = 0x00000200 if os.name == "nt" else 0
WAIT_OBJECT_0 = 0x00000000

if HERE not in sys.path:
    sys.path.insert(0, HERE)
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)


def _log_path(data_dir=None):
    d = data_dir or os.path.join(ROOT, "data")
    return os.path.join(d, "日志", "看门狗重启.log")


def log(msg, data_dir=None):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        path = _log_path(data_dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass
    try:
        print(line, flush=True)
    except Exception:  # noqa: BLE001
        pass
    return line


def wait_pid_gone(pid, timeout=20.0):
    """等进程 pid 退出；已不存在或在 timeout 秒内退出返回 True，否则 False。"""
    pid = int(pid)
    if pid <= 0:
        return True
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000
            h = k32.OpenProcess(SYNCHRONIZE, False, pid)
            if not h:
                return True                              # 进程不存在
            try:
                r = k32.WaitForSingleObject(h, int(max(0.0, timeout) * 1000))
                return r == WAIT_OBJECT_0
            finally:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001
            pass
    # 兜底：轮询（非 Windows 或 ctypes 不可用）
    deadline = time.time() + max(0.0, timeout)
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.25)
    return False


def wait_port_down(port, timeout=15.0):
    """等健康检查不可达（端口已释放）。返回是否已不可达。"""
    import http.client
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=1.5)
            c.request("GET", "/api/v1/health")
            r = c.getresponse()
            r.read()
            c.close()
        except Exception:  # noqa: BLE001
            return True
        time.sleep(0.5)
    return False


def spawn_direct(port, data_dir=None):
    """直接以独立进程启动服务（不依赖任务计划程序）。返回 pid。"""
    py = sys.executable
    # v0.58.1：优先 pythonw.exe（无控制台窗口），避免复活时弹出黑窗
    for name in ("pythonw.exe", "python.exe"):
        venv_py = os.path.join(ROOT, "app", ".venv", "Scripts", name)
        if os.path.isfile(venv_py):
            py = venv_py
            break
    env = os.environ.copy()
    env["GX_HIDDEN_LAUNCH"] = "1"
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env.pop("NODE_PATH", None)
    kw = dict(cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              close_fds=True)
    if os.name == "nt":
        kw["creationflags"] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    args = [py, os.path.join("app", "server", "main.py"), "--port", str(int(port))]
    if data_dir:
        args += ["--data", os.path.abspath(data_dir)]
    p = subprocess.Popen(args, **kw)
    return p.pid


def revive(parent_pid=0, port=8765, parent_wait=20.0, timeout=90.0, data_dir=None, kill_stuck=True):
    """复活主流程。返回 True 表示服务已恢复。"""
    log("看门狗复活助手启动：等待旧进程 pid=%s 退出（最多 %.0f 秒）…" % (parent_pid, parent_wait), data_dir)
    if parent_pid:
        gone = wait_pid_gone(parent_pid, parent_wait)
        if not gone and kill_stuck and os.name == "nt":
            log("旧进程 %.0f 秒内未退出，尝试强制结束 pid=%s" % (parent_wait, parent_pid), data_dir)
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(int(parent_pid))], capture_output=True,
                               timeout=10, creationflags=CREATE_NO_WINDOW)
            except Exception as e:  # noqa: BLE001
                log("强制结束失败：%s" % e, data_dir)
            gone = wait_pid_gone(parent_pid, 5.0)
        if not gone:
            # 旧实例仍存活时再拉起会形成双写/端口冲突，比暂不重启更危险。
            log("旧进程 pid=%s 仍存活，放弃拉起以免双实例写入；请人工检查" % parent_pid, data_dir)
            return False
    wait_port_down(port, 15.0)
    time.sleep(0.8)                                       # 给端口释放留一点余量

    default_data = os.path.normcase(os.path.abspath(os.path.join(ROOT, "data")))
    custom_target = int(port) != 8765 or (
        data_dir is not None and os.path.normcase(os.path.abspath(data_dir)) != default_data)

    # a) 任务计划程序只适用于默认端口/默认数据目录的正式实例；隔离或自定义实例直接按原参数拉起。
    if not custom_target:
        try:
            import start_service_task as SST
            ok, msg = SST.ensure_service(port, timeout=timeout)
            if ok:
                log("已重新拉起服务（任务计划程序）：%s" % msg, data_dir)
                return True
            log("任务计划程序拉起未成功：%s；改用直接方式" % msg, data_dir)
        except Exception as e:  # noqa: BLE001
            log("任务计划程序方式异常：%s: %s；改用直接方式" % (type(e).__name__, e), data_dir)
    else:
        log("非默认实例（端口 %s）：跳过任务计划程序，直接恢复原数据目录" % port, data_dir)

    # b) 直接独立进程
    try:
        pid = spawn_direct(port, data_dir)
        log("已直接拉起服务进程 pid=%s，等待就绪（最多 %.0f 秒）…" % (pid, timeout), data_dir)
    except Exception as e:  # noqa: BLE001
        log("直接拉起服务失败：%s: %s" % (type(e).__name__, e), data_dir)
        return False
    try:
        import start_service_task as SST
        h = SST.wait_health(port, timeout=timeout)
    except Exception:  # noqa: BLE001
        h = None
    if h:
        log("服务已恢复（直接方式）：http://127.0.0.1:%d/ 版本 %s" % (int(port), h.get("version", "?")), data_dir)
        return True
    log("服务仍未就绪，请手动双击 启动归墟.bat 或查看 data\\日志\\服务启动.log", data_dir)
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="看门狗复活助手：旧服务退出后重新拉起归墟服务")
    ap.add_argument("--parent", type=int, default=0, help="旧服务进程 pid")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--parent-wait", type=float, default=20.0)
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--data-dir", default="")
    ap.add_argument("--no-kill", action="store_true", help="旧进程超时未退出时不要强杀")
    ap.add_argument("--status", action="store_true", help="只看服务是否在跑")
    a = ap.parse_args(argv)
    if a.status:
        import start_service_task as SST
        h = SST.service_health(a.port)
        print("运行中（版本 %s）" % h.get("version", "?") if h else "未响应")
        return 0 if h else 2
    ok = revive(parent_pid=a.parent, port=a.port, parent_wait=a.parent_wait, timeout=a.timeout,
                data_dir=(a.data_dir or None), kill_stuck=not a.no_kill)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
