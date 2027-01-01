# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
import os

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import HTMLResponse

from core import ApiError, Core
from deps import get_core
from services import presentation as pres, xiao_a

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


@router.get("/items/{item_id}/summary/preview", response_class=HTMLResponse)
def get_summary_preview(item_id: str, core: Core = Depends(get_core)):
    """XIAO-A 图文笔记 HTML 内嵌预览（总结页签「图文版」用）。

    只读条目附件里的 XIAO-A-图文笔记.html；响应头带 CSP sandbox，页面脚本运行在独立源里
    （拿不到同源接口与 Cookie），仅允许脚本、弹窗与外链；图片全部是内嵌 data URI。
    """
    with core.lock:
        folder = core._path_of(item_id)
    p = xiao_a.html_file(folder)
    if not os.path.isfile(p):
        raise ApiError("not_found", "该条目还没有可预览的图文笔记 HTML，请先点「图文总结（精读）」生成", 404)
    with open(p, encoding="utf-8") as f:
        html = f.read()
    return HTMLResponse(content=html, headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox",
    })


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
