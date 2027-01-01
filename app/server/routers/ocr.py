# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
from fastapi import APIRouter, Body, Depends

from core import ApiError, Core
from deps import get_core
from services import ocr
from services import skills as skills_svc

router = APIRouter(prefix="/api/v1", tags=["ocr"])


@router.post("/ocr")
def ocr_recognize(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """识别图片里的文字（本地 RapidOCR 离线推理）。入参 {"image": "data:image/...;base64,..."}。"""
    with core.lock:
        if skills_svc.is_disabled(core, "ocr"):
            raise ApiError("skill_disabled", "技能「图片文字识别（OCR）」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    raw = ocr.decode_data_url(b.get("image"))
    return ocr.recognize(raw)
