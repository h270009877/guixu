# -*- coding: utf-8 -*-
from fastapi import APIRouter, Body, Depends

from config import RuntimeConfig
from core import Core
from deps import get_cfg, get_core
from services.web_capture import capture_web

router = APIRouter(prefix="/api/v1/capture", tags=["capture"])


@router.post("/web", status_code=201)
def capture_web_endpoint(payload: dict | None = Body(default=None),
                         core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """M1：真实抓取一个网页 → 抽取正文转 Markdown → 入库（含原始快照与抓取信息）。"""
    b = payload or {}
    return capture_web(
        core, cfg,
        url=b.get("url"),
        library_id=b.get("library_id") or None,
        category=b.get("category"),
        topic=b.get("topic"),
        tags=b.get("tags"),
    )
