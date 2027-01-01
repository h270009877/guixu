# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core

router = APIRouter(prefix="/api/v1/libraries", tags=["libraries"])


@router.get("")
def list_libraries(core: Core = Depends(get_core)):
    with core.lock:
        return {"libraries": core.libraries(), "current_library_id": core.current_library()}


@router.post("", status_code=201)
def create_library(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        entry = core.create_library(b.get("name", ""), b.get("description", ""), b.get("mode", "standard"))
        return {"ok": True, "library": entry, "libraries": core.libraries()}


@router.post("/current")
def switch_current(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return {"ok": True, "libraries": core.switch_library(b.get("library_id", ""))}


@router.post("/{library_id}/egress")
def set_library_egress(library_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        libs = core.set_egress(library_id, b.get("mode", ""), b.get("reason", ""), b.get("confirm_name"))
        return {"ok": True, "libraries": libs}
