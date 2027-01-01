# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
import os

from fastapi import APIRouter, Depends

from core import Core
from deps import get_core, query_limit

router = APIRouter(prefix="/api/v1", tags=["logs"])


@router.get("/logs")
def list_logs(limit: int = Depends(query_limit), core: Core = Depends(get_core)):
    with core.lock:
        return {"logs": core.logs(limit)}


@router.get("/logs/verify")
def verify_logs(core: Core = Depends(get_core)):
    with core.lock:
        chain = core.verify_chain(core.log_path)
        bad_items = []
        for dp, _dns, fns in os.walk(os.path.join(core.root, "知识库")):
            if "操作日志.jsonl" in fns:
                r = core.verify_chain(os.path.join(dp, "操作日志.jsonl"))
                if not r.get("ok"):
                    bad_items.append({"path": os.path.relpath(dp, core.root).replace("\\", "/"), **r})
        return {"software_log": chain, "item_logs_bad": bad_items}
