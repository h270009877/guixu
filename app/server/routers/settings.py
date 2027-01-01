# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get("")
def get_settings(core: Core = Depends(get_core)):
    with core.lock:
        return {"settings": core.get_settings()}


@router.patch("")
def patch_settings(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return {"ok": True, "settings": core.update_settings(b)}
