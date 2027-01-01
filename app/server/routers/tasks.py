# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.25 任务看板接口（B02）：/api/v1/tasks。"""
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import skills as skills_svc
from services import tasks as tk

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("")
def list_tasks(status: str | None = Query(default=None), item_id: str | None = Query(default=None),
               q: str = Query(default=""), core: Core = Depends(get_core)):
    with core.lock:
        return tk.list_tasks(core, status=status, item_id=item_id, q=q)


@router.post("", status_code=201)
def create_task(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        if skills_svc.is_disabled(core, "tasks"):
            from core import ApiError
            raise ApiError("skill_disabled", "技能「任务看板」已停用，请到技能中心启用", 409)
        return tk.create_task(core, payload or {})


@router.get("/{task_id}")
def get_task(task_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return tk.get_task(core, task_id)


@router.patch("/{task_id}")
def update_task(task_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return tk.update_task(core, task_id, payload or {})


@router.post("/{task_id}/move")
def move_task(task_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return tk.move_task(core, task_id, b.get("status"), b.get("note") or "")


@router.post("/{task_id}/block")
def block_task(task_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return tk.set_blocked(core, task_id, bool(b.get("blocked", True)), b.get("reason") or "")


@router.post("/{task_id}/comments", status_code=201)
def add_comment(task_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return tk.add_comment(core, task_id, b.get("text"), b.get("by") or "owner")


@router.post("/{task_id}/checklist/{index}/toggle")
def toggle_check(task_id: str, index: int, core: Core = Depends(get_core)):
    with core.lock:
        return tk.toggle_checklist(core, task_id, index)


@router.delete("/{task_id}")
def delete_task(task_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return tk.delete_task(core, task_id)
