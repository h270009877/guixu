# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core
from services import backup as bk

router = APIRouter(prefix="/api/v1/backup", tags=["backup"])


@router.post("/run", status_code=201)
def backup_run(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """M6：运行一次本地备份（自包含版本目录 + 清单 + 校验清单 + 已校验.ok）。"""
    with core.lock:
        return bk.run_backup(core, payload or {})


@router.post("/verify")
def backup_verify(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """M6：校验指定（或最新）备份版本：回读复算 sha256 / 清单指纹 / 校验清单。"""
    with core.lock:
        return bk.verify_backup(core, payload or {})


@router.get("/list")
def backup_list(core: Core = Depends(get_core)):
    """M6：列出所有备份版本（含最新标记与校验状态）。"""
    with core.lock:
        return bk.list_backups(core)
