# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""卷灵桌面管家启动器（v0.28.1）。

两处用到：
  - ``main.py`` 服务就绪后自动拉起卷灵（仅默认端口 8765，``GX_PET_AUTOSTART=0`` 可关闭）；
  - ``POST /api/v1/pet/launch``：主程序网页左上角 LOGO 被点击时唤起 / 重启卷灵。

Electron 桌面端本身带单实例锁：已经在跑时再拉起一个，新进程会立刻退出并把已有窗口唤到最前。
拉起时清掉 ``ELECTRON_RUN_AS_NODE`` / ``NODE_PATH``（否则 electron.exe 会被当成 node 跑），
并用独立进程组脱离父进程，关掉归墟服务也不会连带把卷灵带走。
"""
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

PET_DIR_NAME = "卷灵桌面管家"
DEFAULT_PORT = 8765


def pet_dir():
    """归墟/卷灵桌面管家 的绝对路径（本文件位于 归墟/app/server/services/）。"""
    root = Path(__file__).resolve().parents[3]
    return root / PET_DIR_NAME


def electron_exe():
    override = os.environ.get("GX_PET_ELECTRON")      # 测试/自定义安装位置可覆盖
    if override:
        return Path(override)
    d = pet_dir()
    if os.name == "nt":
        return d / "node_modules" / "electron" / "dist" / "electron.exe"
    return d / "node_modules" / "electron" / "dist" / "electron"


def launcher_status():
    """检查桌面端与 Electron 是否就位。返回 dict（ok / dir / exe / reason）。"""
    d = pet_dir()
    exe = electron_exe()
    has_main = (d / "main.js").is_file()
    ok = d.is_dir() and exe.is_file() and has_main
    reason = ""
    if not ok:
        if not d.is_dir():
            reason = "没找到桌面管家目录：%s" % d
        elif not exe.is_file():
            reason = "没找到 Electron 运行环境（%s），请先在 卷灵桌面管家 目录执行 npm install" % exe
        else:
            reason = "桌面管家缺少 main.js：%s" % d
    return {"ok": ok, "dir": str(d), "exe": str(exe), "reason": reason}


def launch_pet():
    """以独立进程拉起卷灵桌面管家。成功返回 ``{"ok": True, "pid": ...}``，失败给出原因。"""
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
        return {"ok": False, "reason": "启动卷灵失败：%s" % e}
    return {"ok": True, "pid": int(p.pid)}


def _ping_ok(port, timeout=0.8):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # 绕过系统代理
    try:
        with opener.open("http://127.0.0.1:%d/api/v1/pet/ping" % int(port), timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def autostart_after_ready(port=DEFAULT_PORT, wait_max=45.0):
    """等本地服务真正可访问（/api/v1/pet/ping 返回 200）后拉起卷灵。

    在 daemon 线程里等，不阻塞服务启动；返回线程对象（桌面端未就位时返回 None）。
    """
    st = launcher_status()
    if not st["ok"]:
        return None

    def _run():
        try:
            deadline = time.time() + float(wait_max)
            while time.time() < deadline:
                try:
                    if _ping_ok(port):
                        break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.35)
            else:
                return
            res = launch_pet()
            if res.get("ok"):
                print("[卷灵] 桌面管家已随归墟自动启动（pid %s）" % res.get("pid"), flush=True)
            else:
                print("[卷灵] 自动启动失败：%s" % res.get("reason"), flush=True)
        except Exception:  # noqa: BLE001
            pass

    t = threading.Thread(target=_run, name="pet-autostart", daemon=True)
    t.start()
    return t
