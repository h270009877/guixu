# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends, Request, Response

from config import RuntimeConfig
from core import Core
from deps import get_cfg, get_core
from services.notes import capture_note
from services.web_capture import capture_web, capture_web_batch

router = APIRouter(prefix="/api/v1/capture", tags=["capture"])


def _opts(b):
    return {
        "library_id": b.get("library_id") or None,
        "category": b.get("category"),
        "topic": b.get("topic"),
        "tags": b.get("tags"),
        "on_duplicate": b.get("on_duplicate") or "skip",
        "localize_images": True if b.get("localize_images") is None else bool(b.get("localize_images")),
        "split_sections": bool(b.get("split_sections")),
        "module_ids": b.get("module_ids") if "module_ids" in b else None,
    }


@router.post("/web")
def capture_web_endpoint(request: Request, response: Response, payload: dict | None = Body(default=None),
                         core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """M3：真实抓取一个地址（HTML / PDF / Office / TXT）→ 抽取转 Markdown → 入库。
    新建返回 201 created；同 URL 已入库且 on_duplicate=skip 返回 200 skipped（不联网）。"""
    from core import ApiError
    from services import skills as _skills
    if _skills.is_disabled(core, "web_capture"):
        raise ApiError("skill_disabled", "技能「网页 / 文档抓取入库」已停用，请到技能中心启用", 409)
    b = payload or {}
    r = capture_web(core, cfg, url=b.get("url"), sniff_id=b.get("sniff_id"),
                    fault_store=request.app.state.fault_store, **_opts(b))
    response.status_code = 201 if r.get("status") == "created" else 200
    return r


@router.post("/note", status_code=201)
def capture_note_endpoint(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """M6：剪贴板 / AI 问答文本入库（source.kind = clipboard | ai；可选按 H2 拆章节为元素）。"""
    with core.lock:
        return capture_note(core, payload or {})


@router.post("/web/batch")
def capture_web_batch_endpoint(request: Request, payload: dict | None = Body(default=None),
                               core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """M3：批量抓取队列（顺序执行，单条失败不影响其余；返回逐条结果与汇总计数）。"""
    b = payload or {}
    return capture_web_batch(core, cfg, urls=b.get("urls"),
                             fault_store=request.app.state.fault_store, **_opts(b))
