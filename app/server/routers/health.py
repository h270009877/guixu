# -*- coding: utf-8 -*-
from fastapi import APIRouter, Depends

from config import APP_NAME, APP_VERSION
from core import Core, now_iso
from deps import get_core

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health")
def health(core: Core = Depends(get_core)):
    with core.lock:
        stats = core.stats()
    return {"ok": True, "name": APP_NAME, "version": APP_VERSION, "stats": stats, "at": now_iso()}
