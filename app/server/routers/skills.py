# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.26 技能中心接口（B04）：/api/v1/skills。"""
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core
from services import skills as sk

router = APIRouter(prefix="/api/v1/skills", tags=["skills"])


@router.get("")
def list_skills(core: Core = Depends(get_core)):
    with core.lock:
        return sk.list_skills(core)


@router.post("/learn", status_code=201)
def learn_skill(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    return sk.learn_skill(core, payload or {})


@router.post("/plugins/close-all")
def close_all_plugins(core: Core = Depends(get_core)):
    """安全关闭所有由技能中心打开的插件窗口（v0.36.0：主程序退出 / 服务退出前调用，幂等）。"""
    return sk.close_all_plugins(core)


@router.patch("/{skill_id}")
def patch_skill(skill_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        if "enabled" in b:
            return sk.set_enabled(core, skill_id, bool(b.get("enabled")))
        return {"ok": True, "skill_id": skill_id, "note": "没有可更新的字段（支持 enabled）"}


@router.post("/{skill_id}/trial")
def trial_skill(skill_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return sk.run_trial(core, skill_id)


@router.post("/{skill_id}/launch")
def launch_skill(skill_id: str, core: Core = Depends(get_core)):
    """打开功能插件窗口（v0.34：提取问答）。"""
    with core.lock:
        return sk.launch_skill(core, skill_id)


@router.post("/{skill_id}/close")
def close_skill(skill_id: str, core: Core = Depends(get_core)):
    """安全关闭由技能中心打开的这个插件窗口（v0.36.0：先请求正常退出，超时再兜底强杀）。"""
    return sk.close_skill_plugin(core, skill_id)


@router.get("/{skill_id}/launch-status")
def launch_status(skill_id: str, core: Core = Depends(get_core)):
    """最近一次打开的功能插件窗口是否还在运行（v0.35：隐藏主界面后判断提取是否完成）。"""
    return sk.launch_status(core, skill_id)


@router.post("/drafts/{draft_id}/trial")
def trial_draft(draft_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return sk.trial_draft(core, draft_id)


@router.post("/drafts/{draft_id}/approve")
def approve_draft(draft_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return sk.approve_draft(core, draft_id)


@router.delete("/drafts/{draft_id}")
def delete_draft(draft_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return sk.delete_draft(core, draft_id)
