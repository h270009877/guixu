# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core
from services import kbpack as kp

router = APIRouter(prefix="/api/v1/kbpack", tags=["kbpack"])


@router.post("/export")
def kbpack_export(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """M6：导出 .kbpack（zip 内 manifest + 条目 JSON；默认跳过敏感/受保护条目）。"""
    with core.lock:
        return kp.export_pack(core, payload or {})


@router.post("/import")
def kbpack_import(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """M6：导入 .kbpack（校验条目 sha256 与 items_root 链；conflict = skip/rename/overwrite；可 dry_run）。"""
    with core.lock:
        return kp.import_pack(core, payload or {})
