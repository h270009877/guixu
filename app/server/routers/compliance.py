# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""合规校验与重构接口（规则包 kb-rules@1.0.0，16 条；只对传入草案做本地检查，不读写条目）。"""
from fastapi import APIRouter, Body, Depends

from core import ApiError, Core
from deps import get_core
from services import compliance as C

router = APIRouter(prefix="/api/v1/compliance", tags=["compliance"])


def _draft(b, core):
    b = dict(b or {})
    if not isinstance(b.get("body"), str):
        raise ApiError("bad_request", "body 必须是字符串", 400)
    if not b.get("library_id"):
        b["library_id"] = core.current_library()
    return b


@router.get("/rules")
def list_rules():
    return {"ruleset": C.RULESET,
            "rules": [{"rule_id": i, "name": n} for i, n in C.RULE_NAMES]}


@router.post("/check")
def check(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        b = _draft(payload, core)
        rpt = C.analyze(core, b, filename=b.get("filename"))
        core.log("compliance_check", f"合规校验：{rpt['decision']}（pass {rpt['summary']['pass']} / warn {rpt['summary']['warn']} / fail {rpt['summary']['fail']}）",
                 {"report_id": rpt["report_id"], "decision": rpt["decision"], "summary": rpt["summary"]})
        return {"ok": True, "report": rpt}


@router.post("/refactor")
def refactor(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        b = _draft(payload, core)
        before = C.analyze(core, b, filename=b.get("filename"))
        res = C.refactor(core, b)
        core.log("compliance_refactor", f"自动重构 {len(res['changes'])} 项并复检：{res['report']['decision']}",
                 {"report_id": before["report_id"], "changes": res["changes"], "after_decision": res["report"]["decision"]})
        return {"ok": True, "before": before, "draft": res["draft"], "changes": res["changes"], "report": res["report"]}
