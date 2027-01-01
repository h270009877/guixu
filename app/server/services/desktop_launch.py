# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟独立桌面窗口启动器（v0.28.2）。

主程序（默认端口 8765）服务就绪后自动弹出「归墟」独立窗口（Electron，见 归墟桌面端/）：
  - 不再用默认浏览器打开，浏览器完全可以照常使用；
  - 窗口由 Electron 独立进程承载（自带单实例锁）：关掉服务黑窗/浏览器都不影响它显示，
    服务没开或中途断开时窗口显示本地等待页，恢复后自动连上；
  - 环境变量 ``GX_DESKTOP_WINDOW=0`` 可关闭自动弹窗（自动化测试 / 只要后台服务时用）；
  - 桌面端或 Electron 运行时缺失时返回明确原因，不抛异常。
"""
import os
import subprocess
import threading
import time
from pathlib import Path

DESKTOP_DIR_NAME = "归墟桌面端"
DEFAULT_PORT = 8765


def desktop_dir():
    """归墟/归墟桌面端 的绝对路径（本文件位于 归墟/app/server/services/）。"""
    root = Path(__file__).resolve().parents[3]
    return root / DESKTOP_DIR_NAME


def electron_exe():
    d = desktop_dir()
    if os.name == "nt":
        return d / "node_modules" / "electron" / "dist" / "electron.exe"
    return d / "node_modules" / "electron" / "dist" / "electron"


def launcher_status():
    """检查桌面端与 Electron 是否就位。返回 dict（ok / dir / exe / reason）。"""
    d = desktop_dir()
    exe = electron_exe()
    ok = (d.is_dir() and exe.is_file() and (d / "main.js").is_file()
          and (d / "offline.html").is_file())
    reason = ""
    if not ok:
        if not d.is_dir():
            reason = "没找到桌面窗口目录：%s" % d
        elif not exe.is_file():
            reason = "没找到 Electron 运行环境（%s），请先在 归墟桌面端 目录执行 npm install" % exe
        else:
            reason = "桌面窗口缺少 main.js / offline.html：%s" % d
    return {"ok": ok, "dir": str(d), "exe": str(exe), "reason": reason}


def launch_desktop():
    """以独立进程弹出 / 唤起归墟桌面窗口。成功返回 ``{"ok": True, "pid": ...}``。"""
    st = launcher_status()
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"]}
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    kwargs = {
        "cwd": st["dir"],
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        kwargs["start_new_session"] = True
    try:
        p = subprocess.Popen([st["exe"], st["dir"]], **kwargs)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": "打开桌面窗口失败：%s" % e}
    return {"ok": True, "pid": int(p.pid)}


def health_ok(port, timeout=1.2):
    """只认真正的归墟服务（/api/v1/health 返回 ok 且 name=归墟）。"""
    try:
        from services import fault_heal as FH
        return bool(FH.fetch_health(port, timeout=timeout).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def open_window_after_ready(port=DEFAULT_PORT, wait_max=60.0, ping=health_ok):
    """等本地归墟服务真正就绪后自动弹出独立桌面窗口（daemon 线程，不阻塞启动）。

    返回线程对象；桌面端未就位时返回 None。
    """
    st = launcher_status()
    if not st["ok"]:
        try:
            print("[桌面窗口] 未自动打开：%s" % st["reason"], flush=True)
        except Exception:  # noqa: BLE001
            pass
        return None

    def _run():
        try:
            deadline = time.time() + float(wait_max)
            while time.time() < deadline:
                try:
                    if ping(port):
                        break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.35)
            else:
                return
            res = launch_desktop()
            if res.get("ok"):
                print("[桌面窗口] 已自动打开「归墟」独立窗口（pid %s）" % res.get("pid"), flush=True)
            else:
                print("[桌面窗口] 自动打开失败：%s" % res.get("reason"), flush=True)
        except Exception:  # noqa: BLE001
            pass

    t = threading.Thread(target=_run, name="desktop-window-autostart", daemon=True)
    t.start()
    return t
