# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""健康检查接口。

v0.58：读取统计需要拿 core 写锁；若此时有长任务正持有 core 锁，原来的实现会把 /health 一起堵住
（前端一直等、外部探活超时）。现在改为「等 0.8 秒拿不到锁就先返回」：
  - 正常：`busy=false`，stats 为实时统计（字段与旧版一致）；
  - 锁被长任务占用：`busy=true`，stats 用上一次成功的快照（没有快照时各计数为 null），接口本身立刻返回。
这样「服务还活着但正忙」与「服务真卡死」能区分开：前者 /health 照常秒回并标 busy，后者连 /health 都无响应，
看门狗（services/watchdog.py）据此判断卡死并转储/重启。

v0.59：/health/live 是不读库、不拿 Core 锁、不进线程池的 async 轻量探活；线程池被慢请求占满时仍能回答。
"""
import os
import time

from fastapi import APIRouter, Depends, Request

from config import APP_NAME, APP_VERSION
from core import Core, now_iso
from deps import get_core

router = APIRouter(prefix="/api/v1", tags=["health"])

DEFAULT_LOCK_WAIT = 0.8
_LAST = {"stats": None, "at": 0.0}


def _lock_wait():
    try:
        return max(0.05, float(os.environ.get("GX_HEALTH_LOCK_WAIT", DEFAULT_LOCK_WAIT)))
    except (TypeError, ValueError):
        return DEFAULT_LOCK_WAIT


def _minimal_stats():
    return {"libraries": None, "current_library_id": None, "items": None, "elements": None,
            "log_chain": {"ok": None, "events": None, "deferred": True}}


def _watchdog_brief(app):
    wd = getattr(getattr(app, "state", None), "watchdog", None)
    if wd is None:
        return None
    try:
        s = wd.snapshot()
        return {"enabled": s.get("enabled"), "state": s.get("state"), "loop_age_sec": s.get("loop_age_sec"),
                "max_lag_sec": s.get("max_lag_sec"), "restarts_recent": s.get("restarts_recent")}
    except Exception:  # noqa: BLE001
        return None


@router.get("/health")
def health(request: Request, core: Core = Depends(get_core)):
    busy = False
    stats = None
    got = False
    try:
        got = core.lock.acquire(timeout=_lock_wait())
    except Exception:  # noqa: BLE001
        got = False
    if got:
        try:
            stats = core.stats()
            _LAST["stats"] = stats
            _LAST["at"] = time.time()
        finally:
            try:
                core.lock.release()
            except Exception:  # noqa: BLE001
                pass
    else:
        busy = True
        stats = _LAST["stats"] if isinstance(_LAST["stats"], dict) else _minimal_stats()
    body = {"ok": True, "name": APP_NAME, "version": APP_VERSION, "stats": stats, "busy": busy, "at": now_iso()}
    if busy:
        body["stats_cached_at"] = _LAST["at"] or None
    wd = _watchdog_brief(request.app)
    if wd is not None:
        body["watchdog"] = wd
    return body


@router.get("/health/live")
async def health_live(request: Request):
    """事件循环级轻量探活：不访问库/锁/线程池；用于区分进程已退出与接口繁忙。"""
    body = {"ok": True, "alive": True, "name": APP_NAME, "version": APP_VERSION,
            "pid": os.getpid(), "at": now_iso()}
    wd = _watchdog_brief(request.app)
    if wd is not None:
        body["watchdog"] = wd
    return body
