# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」插件服务端接口（v0.32.0）。

  GET  /api/v1/qa/targets   可归档知识库列表 + 默认库 / 默认分类 / 默认主题
  POST /api/v1/qa/check     重复预检（只读）
  POST /api/v1/qa/archive   批量归档（逐条结果 + 去重 + 失败可重试）

只监听本机 127.0.0.1；写请求走全站同源校验（桌面插件由主进程直连本机接口，不带 Origin）。
"""
from fastapi import APIRouter, Body, Depends

from core import Core
from deps import get_core
from services import qa_archive as QA

router = APIRouter(prefix="/api/v1/qa", tags=["qa"])


@router.get("/targets")
def qa_targets(core: Core = Depends(get_core)):
    with core.lock:
        return QA.targets(core)


@router.post("/check")
def qa_check(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return QA.check(core, payload or {})


@router.post("/archive")
def qa_archive(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return QA.archive(core, payload or {})
