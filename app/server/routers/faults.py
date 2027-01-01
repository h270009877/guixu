# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 故障记录接口（/api/v1/faults）：列表 / 详情 / 相似检索 / 只读诊断 / 人工登记 / 登记解决方法 /
智能处理（v0.29.0：发送给 DeepSeek 自动修复、生成 WorkBuddy 任务单、查询/取消处理任务）。"""
from fastapi import APIRouter, Body, Depends, Request

from config import RuntimeConfig
from core import Core
from deps import get_cfg, get_core
from errors import ApiError
from services import fault_ai as FA
from services import fault_heal as FH
from services import plugin_faults as PF

router = APIRouter(prefix="/api/v1/faults", tags=["faults"])


def _store(request: Request):
    return request.app.state.fault_store


@router.get("")
def list_faults(request: Request, limit: int = 100, status: str | None = None, category: str | None = None):
    store = _store(request)
    rows = store.list(limit=limit, status=status, category=category)
    return {"ok": True, "dir": store.base_dir, "stats": store.stats(), "records": rows}


@router.post("/search")
def search_faults(request: Request, payload: dict | None = Body(default=None)):
    b = payload or {}
    store = _store(request)
    ms = store.search(text=str(b.get("text") or ""), category=b.get("category") or None,
                      signature=b.get("signature") or None, error_log=str(b.get("error_log") or ""),
                      limit=b.get("limit") or 5)
    matches = []
    for m in ms:
        rec = m["record"]
        matches.append({"id": rec["id"], "score": m["score"], "matched_terms": m["matched_terms"],
                        "title": rec["title"], "status": rec["status"], "category": rec["category"],
                        "signature": rec["signature"], "resolution": rec["resolution"]})
    return {"ok": True, "matches": matches}


@router.get("/doctor")
def doctor_faults(request: Request, port: int = 8765):
    return {"ok": True, **FH.doctor(port, _store(request))}


@router.get("/scan")
def scan_faults(request: Request):
    """启动扫描 / 手动刷新：列出全部未解决故障的详情，供网页端弹窗提示。"""
    return PF.scan_unresolved(_store(request))


# ---- v0.29.0：故障智能处理（DeepSeek 自动修复 / WorkBuddy 任务单） ----

@router.post("/{fid}/ai-fix")
def start_ai_fix(request: Request, fid: str, payload: dict | None = Body(default=None),
                 core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """把故障发给智能体：provider=deepseek 后台自动修复并登记；provider=workbuddy 生成任务单（半自动）。"""
    b = payload or {}
    provider = str(b.get("provider") or "deepseek").strip().lower()
    job = FA.start_fix(core, cfg, _store(request), fid, provider)
    return {"ok": True, "job": job}


@router.get("/ai-fix/{job_id}")
def get_ai_fix_job(job_id: str):
    job = FA.get_job(job_id)
    if job is None:
        raise ApiError("not_found", "处理任务不存在或已过期", 404)
    return {"ok": True, "job": job}


@router.post("/ai-fix/{job_id}/cancel")
def cancel_ai_fix_job(job_id: str):
    job = FA.cancel_job(job_id)
    if job is None:
        raise ApiError("not_found", "处理任务不存在或已过期", 404)
    return {"ok": True, "job": job}


@router.post("")
def create_fault(request: Request, payload: dict | None = Body(default=None)):
    b = payload or {}
    title = str(b.get("title") or "").strip()
    symptom = str(b.get("symptom") or "").strip()
    if not title and not symptom:
        raise ApiError("bad_request", "title 与 symptom 至少填写一项", 400)
    store = _store(request)
    rec = store.record(source="manual", category=str(b.get("category") or "other"),
                       signature=str(b.get("signature") or ""), title=title or symptom[:48],
                       symptom=symptom, error_log=str(b.get("error_log") or ""),
                       evidence=b.get("evidence") if isinstance(b.get("evidence"), dict) else {},
                       resolution=b.get("resolution") if isinstance(b.get("resolution"), dict) else None,
                       tags=b.get("tags") if isinstance(b.get("tags"), list) else None,
                       dedupe=bool(b.get("dedupe", True)))
    return {"ok": True, "record": rec}


@router.get("/{fid}")
def get_fault(request: Request, fid: str):
    rec = _store(request).get(fid)
    if rec is None:
        raise ApiError("not_found", "故障记录不存在", 404)
    return {"ok": True, "record": rec}


@router.post("/{fid}/resolve")
def resolve_fault(request: Request, fid: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    store = _store(request)
    if store.get(fid) is None:
        raise ApiError("not_found", "故障记录不存在", 404)
    res = {"action": b.get("action") or "", "steps": b.get("steps") if isinstance(b.get("steps"), list) else [],
           "notes": b.get("notes") or "", "result": b.get("result") or "ok"}
    if b.get("type"):
        res["type"] = b.get("type")
    rec = store.update_resolution(fid, res)
    try:
        core.log("fault_resolved", "登记故障解决方法：" + rec["title"],
                 {"id": fid, "result": rec["resolution"]["result"], "action": rec["resolution"]["action"]})
    except Exception:
        pass
    return {"ok": True, "record": rec}
