# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""卷灵桌面管家联动 API（v0.28）：``/api/v1/pet/state``、``/api/v1/pet/ping``。

只读内存态桥接器（``app.state.pet``，见 services/pet.py），不写库、不联网。
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from services import pet_launch
from services.pet import PetBridge

router = APIRouter(prefix="/api/v1/pet", tags=["pet"])

_CST = timezone(timedelta(hours=8))


def _bridge(request):
    b = getattr(request.app.state, "pet", None)
    if b is None:
        b = PetBridge(request.app.state.core, request.app)
        b.install(request.app)
        request.app.state.pet = b
    return b


@router.get("/ping")
def ping():
    return {"ok": True, "name": "卷灵", "at": datetime.now(_CST).isoformat(timespec="seconds")}


@router.get("/state")
def state(request: Request, since: int = Query(default=0, ge=0, le=1000000000),
          hello: int = Query(default=0, ge=0, le=1)):
    """桌面管家轮询入口。

    - ``hello=1``：首次连接，返回快照但不带事件（避免重放历史事件），客户端用返回的 ``seq`` 作为游标；
    - 之后带 ``since=<seq>``：只返回 ``seq`` 之后的新事件；服务重启导致 ``since`` 大于服务端 ``seq`` 时自然返回空事件。
    """
    return _bridge(request).snapshot(int(since), hello=bool(hello))


@router.post("/launch")
def launch():
    """唤起 / 重启卷灵桌面管家（主程序网页左上角 LOGO 被点击时调用）。

    卷灵已开着：Electron 单实例机制会把新进程让位给已有实例并把它唤到最前打招呼；
    卷灵被关掉了：这里新拉起一个。服务就绪自动启动见 main.py → services/pet_launch.py。
    """
    res = pet_launch.launch_pet()
    if not res.get("ok"):
        return JSONResponse(status_code=500, content={
            "ok": False,
            "error": {"code": "pet_launch_failed", "message": res.get("reason") or "卷灵启动失败"},
        })
    return {"ok": True, "pid": res.get("pid")}
