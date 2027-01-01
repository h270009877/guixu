# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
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
        return {"ok": True, "context": gw.build_context(core, b.get("library_id"), b.get("item_ids"),
                                                        b.get("direction", ""), b.get("attachments"))}


@router.post("/confirm")
def ai_confirm(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """生成发送前确认卡 + 确认令牌（本地；不联网）。"""
    b = payload or {}
    with core.lock:
        return gw.prepare_confirm(core, b.get("library_id"), b.get("item_ids"), b.get("direction", ""),
                                  b.get("attachments"))


@router.post("/send")
def ai_send(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
            cfg: RuntimeConfig = Depends(get_cfg)):
    """唯一 AI 出站口：凭确认令牌发送（confirm=true）；其余闸门在发送前再次核验。"""
    b = payload or {}
    return gw.send(core, cfg, b.get("confirm_token"), confirm=bool(b.get("confirm")))


@router.post("/test")
def ai_test(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
            cfg: RuntimeConfig = Depends(get_cfg)):
    """设置页「测试连接」：仅发一条 ping 验证当前配置可达（不带资料、不写台账；出站总开关关闭时零请求）。"""
    return gw.test_connection(core, cfg, payload or {})


@router.post("/models")
def ai_models(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
              cfg: RuntimeConfig = Depends(get_cfg)):
    """设置页「模型」下拉：按当前表单读 AI 服务的模型清单（只读；不发资料、不写台账；受出站闸门约束）。"""
    return gw.list_models(core, cfg, payload or {})


# ---- v0.30.1：智能管家 AI 大模型接入（独立一套配置；只读写 steward_ai_*，与上面主 AI 的路由互不共用） ----

@router.post("/steward/test")
def ai_steward_test(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
                    cfg: RuntimeConfig = Depends(get_cfg)):
    """设置页「智能管家 AI」测试连接：只发一条 ping 验证 steward_ai_* 这一套配置，不带资料、不写台账。"""
    return gw.test_steward_connection(core, cfg, payload or {})


@router.post("/steward/models")
def ai_steward_models(payload: dict | None = Body(default=None), core: Core = Depends(get_core),
                      cfg: RuntimeConfig = Depends(get_cfg)):
    """设置页「智能管家 AI」模型下拉：只读 steward_ai_* 配置的模型清单（不写台账、受出站闸门约束）。"""
    return gw.list_steward_models(core, cfg, payload or {})


@router.post("/edit-text")
def ai_edit_text(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """阅读区右键「AI 编辑」：对选中的一小段文字按指令改写/润色/精简。

    复用「问归墟」的引擎选择与出站闸门（敏感库只能本地模型）；只返回改写后的文字，不写库、不改正文。
    """
    with core.lock:
        from services import text_edit
        return text_edit.edit_text(core, payload or {})


@router.get("/ledger")
def ai_ledger(limit: int = Query(default=50), core: Core = Depends(get_core)):
    with core.lock:
        return gw.read_ledger(core, limit)


# ---- v0.21.0：本地视觉模型（Ollama）状态与连通性测试（只连本机回环地址，不出网、不写台账） ----

@router.get("/vision/status")
def ai_vision_status(core: Core = Depends(get_core)):
    """按已保存设置探测本地 Ollama：是否连通、配置的视觉模型是否已安装。"""
    from services import xiao_a
    return {"ok": True, "vision": xiao_a.vision_status(core)}


@router.post("/vision/test")
def ai_vision_test(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """设置页「测试连接」：用表单里的接口地址 / 模型名探测（未保存也能测；只读 /api/tags，不发送任何资料）。"""
    from services import xiao_a
    return {"ok": True, "vision": xiao_a.vision_status(core, patch=(payload or {}))}
