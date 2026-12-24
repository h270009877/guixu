# -*- coding: utf-8 -*-
from fastapi import APIRouter, Body, Depends, Query

from config import RuntimeConfig
from core import Core
from deps import get_cfg, get_core
from services import ai_gateway as gw

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


@router.get("/status")
def ai_status(core: Core = Depends(get_core)):
    with core.lock:
        return gw.ai_status(core)


@router.get("/candidates")
def ai_candidates(library_id: str | None = Query(default=None), q: str = Query(default=""),
                  core: Core = Depends(get_core)):
    with core.lock:
        return gw.list_candidates(core, library_id, q)


@router.post("/context")
def ai_context(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """本地构造上下文包（含 security_level 与密级提示段）；不联网、不写台账。"""
    b = payload or {}
    with core.lock:
        return {"ok": True, "context": gw.build_context(core, b.get("library_id"), b.get("item_ids"), b.get("direction", ""))}


@router.post("/confirm")
def ai_confirm(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """生成发送前确认卡 + 确认令牌（本地；不联网）。"""
    b = payload or {}
    with core.lock:
        return gw.prepare_confirm(core, b.get("library_id"), b.get("item_ids"), b.get("direction", ""))


@router.post("/send")
def ai_send(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
            cfg: RuntimeConfig = Depends(get_cfg)):
    """唯一 AI 出站口：凭确认令牌发送（confirm=true）；其余闸门在发送前再次核验。"""
    b = payload or {}
    return gw.send(core, cfg, b.get("confirm_token"), confirm=bool(b.get("confirm")))


@router.get("/ledger")
def ai_ledger(limit: int = Query(default=50), core: Core = Depends(get_core)):
    with core.lock:
        return gw.read_ledger(core, limit)
