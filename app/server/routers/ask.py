# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.24「问归墟」接口（B01）：/api/v1/ask。"""
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import ask as ask_svc

router = APIRouter(prefix="/api/v1", tags=["ask"])


@router.get("/ask/status")
def ask_status(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    """问归墟可用引擎探测（只读配置，不发网络请求、不写台账）。"""
    with core.lock:
        return ask_svc.availability(core, library_id)


@router.post("/ask")
def ask_question(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """问归墟：本地检索 → 拼上下文 → 云端 DeepSeek 或本机 Ollama 作答 → 带引用返回。"""
    with core.lock:
        return ask_svc.ask(core, payload or {})


@router.post("/ask/append")
def ask_append(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """把一段问归墟回答追加到指定条目正文末尾（生成新版本；锁定条目 409）。"""
    with core.lock:
        return ask_svc.append_answer(core, payload or {})
