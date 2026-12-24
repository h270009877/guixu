# -*- coding: utf-8 -*-
from fastapi import APIRouter, Depends, Query

from core import Core
from deps import get_core

router = APIRouter(prefix="/api/v1", tags=["search"])


@router.get("/search")
def search(q: str = Query(default=""), library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        rows = core.search(q or "", library_id)
        return {"q": q or "", "hits": len(rows), "results": rows}
