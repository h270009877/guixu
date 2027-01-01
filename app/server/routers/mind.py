# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""活知识 API：/api/v1/mind/*。只做参数校验、调用服务、统一转成归墟错误格式。"""
from fastapi import APIRouter, Body, Depends, Query, Request

from errors import ApiError
from mind.gateway import GatewayError
from mind.service import MindService
from services import automation as automation_svc

router = APIRouter(prefix="/api/v1/mind", tags=["mind"])


def attach_mind(app, core, start_worker=False):
    svc = getattr(app.state, "mind", None)
    if svc is None:
        svc = MindService(core, start_worker=start_worker)
        app.state.mind = svc
    return svc


def get_mind(request: Request) -> MindService:
    svc = getattr(request.app.state, "mind", None)
    if svc is None:
        try:
            svc = attach_mind(request.app, request.app.state.core, start_worker=False)
        except Exception:
            raise ApiError("MIND_UNAVAILABLE", "活知识服务未初始化", 503)
    return svc


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except GatewayError as e:
        raise ApiError(e.code, e.message, e.status)


@router.get("/status")
def status(mind: MindService = Depends(get_mind)):
    return mind.overview()


@router.get("/overview")
def overview(mind: MindService = Depends(get_mind)):
    return mind.overview()


@router.get("/settings")
def get_settings(mind: MindService = Depends(get_mind)):
    return {"settings": mind.settings(), "consent": mind.consent(), "ai": mind.gateway.status()}


@router.patch("/settings")
def patch_settings(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return {"settings": mind.update_settings(payload or {}), "consent": mind.consent(), "ai": mind.gateway.status()}


@router.post("/consent")
def update_consent(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.update_consent, payload or {})


@router.post("/scan")
def scan(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.scan, "manual")


@router.get("/atoms")
def list_atoms(q: str = "", status: str = "active", kind: str = "", layer: str = "", limit: int = Query(100, ge=1, le=1000),
               offset: int = Query(0, ge=0), mind: MindService = Depends(get_mind)):
    return mind.list_atoms(q=q, status=status, kind=kind, layer=layer, limit=limit, offset=offset)


@router.get("/atoms/{atom_id}")
def get_atom(atom_id: str, mind: MindService = Depends(get_mind)):
    return _call(mind.get_atom, atom_id)


@router.patch("/atoms/{atom_id}")
def patch_atom(atom_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.update_atom, atom_id, payload or {})


@router.get("/candidates")
def list_candidates(status: str = "pending", kind: str = "", limit: int = Query(200, ge=1, le=1000), mind: MindService = Depends(get_mind)):
    return mind.list_candidates(status=status, kind=kind, limit=limit)


@router.post("/candidates/batch")
def batch_candidates(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """批量处理待复核候选：accept / dismiss / delete / steward（管家代管，AI 逐条建议后记账）。"""
    p = payload or {}
    action = str(p.get("action") or "").strip().lower()
    ids = p.get("ids")
    if action in ("accept", "dismiss"):
        return _call(mind.batch_decide, ids, action, str(p.get("reason") or ""), "human")
    if action == "delete":
        return _call(mind.batch_delete, ids)
    if action == "steward":
        return _call(mind.steward, ids, str(p.get("reason") or ""))
    raise ApiError("BAD_REQUEST", "action 只能是 accept / dismiss / delete / steward", 400)


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str, mind: MindService = Depends(get_mind)):
    return _call(mind.get_candidate, candidate_id)


@router.post("/candidates/{candidate_id}/accept")
def accept_candidate(candidate_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    p = payload or {}
    return _call(mind.decide, candidate_id, "accept", str(p.get("reason") or ""), "human")


@router.post("/candidates/{candidate_id}/dismiss")
def dismiss_candidate(candidate_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    p = payload or {}
    return _call(mind.decide, candidate_id, "dismiss", str(p.get("reason") or ""), "human")


@router.post("/candidates/{candidate_id}/decide")
def decide_candidate(candidate_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    p = payload or {}
    action = str(p.get("action") or "accept")
    if action not in ("accept", "dismiss"):
        raise ApiError("BAD_REQUEST", "action 只能是 accept 或 dismiss", 400)
    return _call(mind.decide, candidate_id, action, str(p.get("reason") or ""), "human")


@router.get("/decisions")
def list_decisions(limit: int = Query(100, ge=1, le=1000), candidate_id: str = "", mind: MindService = Depends(get_mind)):
    return mind.list_decisions(limit=limit, candidate_id=candidate_id)


@router.post("/decisions/{decision_id}/undo")
def undo_decision(decision_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    p = payload or {}
    return _call(mind.undo_decision, decision_id, "human", str(p.get("reason") or ""))


@router.get("/graph")
def graph(limit: int = Query(180, ge=1, le=2000), min_similarity: float = Query(0.32, ge=0.0, le=1.0), mind: MindService = Depends(get_mind)):
    return mind.graph(limit=limit, min_similarity=min_similarity)


@router.get("/sources")
def sources(limit: int = Query(200, ge=1, le=2000), mind: MindService = Depends(get_mind)):
    return mind.list_sources(limit=limit)


@router.get("/runs")
def runs(limit: int = Query(30, ge=1, le=500), mind: MindService = Depends(get_mind)):
    return mind.list_runs(limit=limit)


@router.post("/ask")
def ask(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.ask, payload or {})


@router.get("/asks")
def asks(limit: int = Query(30, ge=1, le=500), mind: MindService = Depends(get_mind)):
    return mind.list_asks(limit=limit)


@router.post("/asks/{ask_id}/feedback")
def feedback_ask(ask_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.feedback_ask, ask_id, payload or {})


@router.post("/asks/{ask_id}/save")
def save_ask(ask_id: str, mind: MindService = Depends(get_mind)):
    return _call(mind.save_ask, ask_id)


@router.get("/thoughts")
def thoughts(status: str = "all", limit: int = Query(100, ge=1, le=500), mind: MindService = Depends(get_mind)):
    return mind.list_thoughts(status=status, limit=limit)


@router.get("/thoughts/{thought_id}")
def thought(thought_id: str, mind: MindService = Depends(get_mind)):
    return _call(mind.get_thought, thought_id)


@router.patch("/thoughts/{thought_id}")
def patch_thought(thought_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.set_thought, thought_id, payload or {})


@router.post("/thoughts/dream")
def dream(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    return _call(mind.dream, payload or {})


# ---------------- v0.30：失据治理 / 首次引导 / 统一出口 / 阅读呼应 ----------------

@router.get("/orphans")
def orphans(limit: int = Query(5, ge=1, le=50), mind: MindService = Depends(get_mind)):
    """失据原子按来源原因聚合（来源已删除 / 来源改版后不再出现）。"""
    return mind.orphaned_overview(limit=limit)


@router.post("/orphans/archive")
def archive_orphans(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """批量归档失据原子：scope = removed / changed / all；写一条可整体撤销的决定。"""
    p = payload or {}
    scope = str(p.get("scope") or "removed").strip().lower()
    if scope not in ("removed", "changed", "all"):
        raise ApiError("BAD_REQUEST", "scope 只能是 removed / changed / all", 400)
    return _call(mind.archive_orphans, scope, str(p.get("reason") or ""), "human")


@router.post("/guide")
def set_guide(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """首次进入的三步开启引导：{done: true} 收起；{done: false} 重新显示。"""
    return _call(mind.set_guide, payload or {})


@router.post("/thoughts/save-answer")
def save_answer_thought(payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """统一问归墟出口：把任意一次问答回答直接存为思想卡。"""
    return _call(mind.save_answer_thought, payload or {})


@router.post("/thoughts/{thought_id}/save-item")
def save_thought_item(thought_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """思想卡 → 知识库条目（幂等）。"""
    return _call(mind.save_thought_as_item, thought_id, payload or {})


@router.post("/thoughts/{thought_id}/to-task")
def thought_to_task(thought_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """思想卡 → 任务看板草案（幂等）。"""
    return _call(mind.save_thought_as_task, thought_id, payload or {})


@router.post("/candidates/{candidate_id}/to-task")
def candidate_to_task(candidate_id: str, payload: dict | None = Body(default=None), mind: MindService = Depends(get_mind)):
    """待复核候选 → 任务看板草案（幂等）。"""
    return _call(mind.candidate_to_task, candidate_id, payload or {})


# ------------------------------------------------------------------ 自动化（v0.31）
# 活知识顶部「自动化」模块：每天到点让智能管家执行用户写的任务提示词。
# 任务表 / 运行记录存 <data>/自动化/，调度线程在 main.py 里挂载（attach_automation）。

def get_automation(request: Request):
    svc = getattr(request.app.state, "automation", None)
    if svc is None:
        svc = automation_svc.AutomationService(request.app.state.core, get_mind(request))
        request.app.state.automation = svc
    return svc


@router.get("/automations")
def automation_overview(request: Request):
    return get_automation(request).overview()


@router.post("/automations", status_code=201)
def automation_create(request: Request, payload: dict | None = Body(default=None)):
    return get_automation(request).create_task(payload or {})


@router.patch("/automations/{task_id}")
def automation_update(task_id: str, request: Request, payload: dict | None = Body(default=None)):
    return get_automation(request).update_task(task_id, payload or {})


@router.delete("/automations/{task_id}")
def automation_delete(task_id: str, request: Request):
    return get_automation(request).delete_task(task_id)


@router.post("/automations/{task_id}/run")
def automation_run(task_id: str, request: Request):
    """立即运行一次：接口立刻返回，任务在后台线程里跑；用 GET /mind/automations 轮询 running 状态。"""
    return get_automation(request).start_run(task_id, trigger="manual")


@router.get("/automations/runs/{run_id}")
def automation_run_detail(run_id: str, request: Request):
    return {"ok": True, "run": get_automation(request).get_run(run_id)}
