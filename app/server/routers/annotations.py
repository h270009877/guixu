# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""阅读批注接口：/api/v1/items/{item_id}/annotations?scope=body|summary。"""
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core
from services import reading_annotations as svc

router = APIRouter(prefix="/api/v1/items", tags=["annotations"])


@router.get("/{item_id}/annotations")
def annotations_list(item_id: str, scope: str | None = None, core: Core = Depends(get_core)):
    with core.lock:
        return svc.list_annotations(core, item_id, scope)


@router.post("/{item_id}/annotations", status_code=201)
def annotations_add(item_id: str, payload: dict | None = Body(default=None),
                    core: Core = Depends(get_core)):
    with core.lock:
        return svc.add_annotation(core, item_id, payload or {})


@router.patch("/{item_id}/annotations/{annotation_id}")
def annotations_update(item_id: str, annotation_id: str,
                       payload: dict | None = Body(default=None),
                       scope: str | None = None,
                       core: Core = Depends(get_core)):
    with core.lock:
        return svc.update_annotation(core, item_id, annotation_id, payload or {}, scope)


@router.delete("/{item_id}/annotations/{annotation_id}")
def annotations_delete(item_id: str, annotation_id: str, scope: str | None = None,
                       core: Core = Depends(get_core)):
    with core.lock:
        return svc.delete_annotation(core, item_id, annotation_id, scope)
