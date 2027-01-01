# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.36 系统接口：/api/v1/system —— 安全退出（供桌面端 / 卷灵退出整套软件时调用）。

POST /api/v1/system/shutdown：
  1. 先安全关闭所有由技能中心打开的插件窗口（提取问答等；先请求正常退出，超时兜底强杀）；
  2. 记 `system_shutdown` 日志；
  3. 0.35 秒后把 uvicorn 的 should_exit 置真 → 服务优雅停机 → main.py 的 finally 再兜底关一次插件、
     停自动化 / 定时 / 阅读线程、关闭数据库（SQLite）→ 进程退出。

只接受本机请求（全局 Host / Origin 防护同样生效）；桌面端退出时调用。
"""
import os
import threading
import time

from fastapi import APIRouter, Body, Depends, Request

from core import Core
from deps import get_core
from services import skills as sk

router = APIRouter(prefix="/api/v1/system", tags=["system"])


def _schedule_stop(srv, delay=0.35):
    def _stop():
        try:
            time.sleep(delay)
        except Exception:  # noqa: BLE001
            pass
        try:
            srv.should_exit = True
        except Exception:  # noqa: BLE001
            pass

    t = threading.Thread(target=_stop, name="guixu-shutdown", daemon=True)
    t.start()
    return t


@router.post("/shutdown")
def shutdown(request: Request, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """安全退出归墟本地服务（v0.36.0）。"""
    b = payload or {}
    reason = str(b.get("reason") or "shutdown")[:120]
    close_plugins = b.get("close_plugins", True) is not False
    plugins = None
    if close_plugins:
        plugins = sk.close_all_plugins(core)
    srv = getattr(getattr(request, "app", None), "state", None)
    srv = getattr(srv, "uvicorn_server", None)
    info = {"reason": reason, "pid": os.getpid(), "plugins_closed": (plugins or {}).get("closed", 0),
            "plugins_running": (plugins or {}).get("running", 0)}
    try:
        core.log("system_shutdown", "收到安全退出请求：%s" % reason, info)
    except Exception:  # noqa: BLE001
        pass
    if srv is not None:
        _schedule_stop(srv)
    return {"ok": True, "closing": True, "pid": os.getpid(), "stop_scheduled": srv is not None,
            "reason": reason, "plugins": plugins or {"closed": 0, "running": 0, "results": []},
            "message": "归墟服务正在安全退出"}


# ---------------------------------------------------------------- v0.58 看门狗 / 防卡死

@router.get("/watchdog")
def watchdog_status(request: Request):
    """查看防卡死看门狗状态：是否启用、当前状态、事件循环心跳停摆秒数、历史最大卡顿、窗口内重启次数等。"""
    wd = getattr(getattr(request, "app", None), "state", None)
    wd = getattr(wd, "watchdog", None)
    if wd is None:
        return {"ok": True, "enabled": False, "state": "disabled",
                "message": "看门狗未启用（GX_WATCHDOG=0 或非 main.py 启动）"}
    try:
        snap = wd.snapshot()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "enabled": False, "state": "error", "message": "读取看门狗状态失败：%s" % e}
    snap["ok"] = True
    return snap


@router.post("/watchdog/dump")
def watchdog_dump(request: Request, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """立即把所有线程堆栈转储到 data/日志/卡死转储_*_manual.txt（界面卡住时用来「抓现形」）。"""
    wd = getattr(getattr(request, "app", None), "state", None)
    wd = getattr(wd, "watchdog", None)
    if wd is None:
        return {"ok": False, "message": "看门狗未启用，无法转储"}
    tag = str((payload or {}).get("tag") or "manual")[:24]
    path = wd.request_dump(tag)
    return {"ok": bool(path), "file": path, "message": ("已生成堆栈转储：" + os.path.basename(path)) if path else "转储失败"}
