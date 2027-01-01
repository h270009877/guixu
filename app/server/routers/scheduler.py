# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.26 定时巡检接口（B03）：/api/v1/cron。"""
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import scheduler as sch

router = APIRouter(prefix="/api/v1/cron", tags=["cron"])


@router.get("/jobs")
def list_jobs(core: Core = Depends(get_core)):
    with core.lock:
        return sch.jobs_overview(core)


@router.post("/jobs", status_code=201)
def create_job(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return sch.create_job(core, payload or {})


@router.patch("/jobs/{job_id}")
def update_job(job_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return sch.update_job(core, job_id, payload or {})


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return sch.delete_job(core, job_id)


@router.post("/jobs/{job_id}/run")
def run_job_now(job_id: str, core: Core = Depends(get_core)):
    """立即运行一次（手动触发；与调度线程互斥，不会重入）。"""
    from core import ApiError
    from services import skills as skills_svc
    if skills_svc.is_disabled(core, "scheduler"):
        raise ApiError("skill_disabled", "技能「定时巡检」已停用，请到技能中心启用", 409)
    if not sch._TICK_LOCK.acquire(timeout=30):
        raise ApiError("cron_busy", "定时巡检正在执行另一个任务，请稍后再试", 409)
    try:
        with core.lock:
            return sch.run_job(core, job_id, trigger="manual")
    finally:
        sch._TICK_LOCK.release()


@router.get("/runs")
def list_runs(limit: int = Query(default=30), job_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        rows = sch.read_runs(core, limit=limit, job_id=job_id)
    return {"ok": True, "runs": rows, "count": len(rows)}
