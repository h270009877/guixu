# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""回收站接口（v0.20.5）：GET /api/v1/trash + POST /restore / /purge / /empty。

名字放请求体（中文 / 时间戳文件夹名不做 URL 路径参数，避免转义差异）。
"""
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import trash as TR

router = APIRouter(prefix="/api/v1/trash", tags=["trash"])


@router.get("")
def list_trash(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return TR.list_trash(core, library_id)


@router.post("/restore")
def restore_trash(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return TR.restore_trash(core, payload or {})


@router.post("/purge")
def purge_trash(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return TR.purge_trash(core, payload or {})


@router.post("/empty")
def empty_trash(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return TR.empty_trash(core, payload or {})
