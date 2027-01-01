# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core

router = APIRouter(prefix="/api/v1", tags=["egress"])


@router.post("/egress/check")
def egress_check(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        res = core.check_egress(b.get("library_id"), b.get("item_ids"), b.get("purpose", "ai_analysis"))
        return res
