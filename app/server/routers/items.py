# -*- coding: utf-8 -*-
from fastapi import APIRouter, Body, Depends, Query

from core import Core
from deps import get_core
from services import notes

router = APIRouter(prefix="/api/v1/items", tags=["items"])


@router.get("")
def list_items(library_id: str | None = Query(default=None), tag: str | None = Query(default=None),
               security_level: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return {"items": core.list_items(library_id, tag=tag, security_level=security_level),
                "current_library_id": core.current_library()}


@router.post("", status_code=201)
def create_item(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        lib_id = b.get("library_id") or core.current_library()
        it = core.create_item(lib_id, b.get("title", ""), b.get("body", ""), b.get("category", ""),
                              b.get("topic", ""), b.get("tags"), type=b.get("type"), source=b.get("source"),
                              security_level=b.get("security_level"), confirm_sensitive=bool(b.get("confirm_sensitive")),
                              compliance_report=b.get("compliance_report"))
        return {"ok": True, "item": it}


@router.get("/{item_id}")
def get_item(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return {"item": core.get_item(item_id)}


@router.patch("/{item_id}")
def update_item(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        it = core.update_item(item_id, b, b.get("expected_version"))
        return {"ok": True, "item": it}


@router.post("/{item_id}/whitelist")
def mark_whitelist(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """加入白名单 = 受软件保护（禁止导出、不被外部 AI 引用/分析）。scopes 固定 protect。"""
    b = payload or {}
    with core.lock:
        return {"ok": True, "item": core.mark_whitelist(item_id, b.get("scopes"), b.get("reason", ""))}


@router.delete("/{item_id}/whitelist")
def clear_whitelist(item_id: str, new_security_level: str | None = Query(default=None),
                    move_to_library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    """移出白名单 = 解除保护：必须选择新的保密级别（默认 internal）；公开/内部自动转出敏感库。"""
    with core.lock:
        return {"ok": True, "item": core.clear_whitelist(item_id, new_security_level, move_to_library_id)}


@router.post("/{item_id}/security")
def set_security_level(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return {"ok": True, "item": core.set_security_level(item_id, b.get("level"), confirm=bool(b.get("confirm")))}


@router.get("/{item_id}/events")
def item_events(item_id: str, core: Core = Depends(get_core)):
    """条目自身的操作日志（哈希链事件，只读；前端详情「操作日志」页签）。"""
    with core.lock:
        return {"events": core.item_events(item_id)}


@router.get("/{item_id}/export")
def export_item(item_id: str, format: str = Query(default="md"), core: Core = Depends(get_core)):
    with core.lock:
        return core.export_item(item_id, format)


@router.get("/{item_id}/note")
def export_note(item_id: str, format: str = Query(default="html"), core: Core = Depends(get_core)):
    """M6：外链图文知识笔记导出（自包含单文件 HTML，图片本地化内嵌，不含脚本）。"""
    with core.lock:
        return notes.export_note(core, item_id, format)
