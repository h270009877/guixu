# -*- coding: utf-8 -*-
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import presentation as pres

router = APIRouter(prefix="/api/v1", tags=["presentation"])


@router.get("/items/{item_id}/summary")
def get_summary(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return pres.summary_get(core, item_id)


@router.post("/items/{item_id}/summary")
def post_summary(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """总结页动作：generate（生成/重新生成，E0 规则抽取）/ confirm / unconfirm / toggle_action / remove。"""
    b = payload or {}
    with core.lock:
        return pres.summary_action(core, item_id, b.get("action", "generate"), b)


@router.delete("/items/{item_id}/summary")
def delete_summary(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return pres.summary_action(core, item_id, "remove", {})


@router.get("/tags")
def get_tags(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return pres.tags_index(core, library_id)


@router.get("/graph")
def get_graph(library_id: str | None = Query(default=None), limit: int = Query(default=40),
              keyword: str | None = Query(default=None), scope: str = Query(default="all"),
              cap: int = Query(default=24), core: Core = Depends(get_core)):
    with core.lock:
        if keyword is not None and str(keyword).strip():
            return pres.keyword_relations(core, library_id, keyword, scope, cap)
        return pres.keyword_graph(core, library_id, limit)


@router.get("/items/{item_id}/similar")
def get_similar(item_id: str, limit: int = Query(default=5), core: Core = Depends(get_core)):
    with core.lock:
        return pres.similar_items(core, item_id, limit)


@router.get("/workbench")
def get_workbench(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return pres.workbench(core, library_id)
