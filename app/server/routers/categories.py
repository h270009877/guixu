# -*- coding: utf-8 -*-
"""目录层级接口（v0.20 增量）：GET / POST / PATCH / DELETE /api/v1/categories。"""
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import category_tree as CT

router = APIRouter(prefix="/api/v1/categories", tags=["categories"])


@router.get("")
def list_categories(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return CT.list_folders(core, library_id)


@router.post("", status_code=201)
def create_category(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return CT.create_folder(core, payload or {})


@router.patch("")
def rename_category(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return CT.rename_folder(core, payload or {})


@router.delete("")
def delete_category(path: str = Query(...), library_id: str | None = Query(default=None),
                    core: Core = Depends(get_core)):
    with core.lock:
        return CT.delete_folder(core, {"path": path, "library_id": library_id})
