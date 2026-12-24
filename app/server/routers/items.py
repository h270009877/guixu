# -*- coding: utf-8 -*-
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core

router = APIRouter(prefix="/api/v1/items", tags=["items"])


@router.get("")
def list_items(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return {"items": core.list_items(library_id), "current_library_id": core.current_library()}


@router.post("", status_code=201)
def create_item(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        lib_id = b.get("library_id") or core.current_library()
        it = core.create_item(lib_id, b.get("title", ""), b.get("body", ""), b.get("category", ""),
                              b.get("topic", ""), b.get("tags"), type=b.get("type"), source=b.get("source"))
        return {"ok": True, "item": it}


@router.get("/{item_id}")
def get_item(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return {"item": core.get_item(item_id)}


@router.patch("/{item_id}")
def update_item(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        it = core.update_item(item_id, b, b.get("expected_version"))
        return {"ok": True, "item": it}


@router.post("/{item_id}/whitelist")
def mark_whitelist(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return {"ok": True, "item": core.mark_whitelist(item_id, b.get("scopes"), b.get("reason", ""))}


@router.delete("/{item_id}/whitelist")
def clear_whitelist(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return {"ok": True, "item": core.clear_whitelist(item_id)}
