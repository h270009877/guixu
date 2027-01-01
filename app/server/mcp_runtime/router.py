# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""MCP 私有 HTTP 门面与本机管理 API（不直接充当对外 MCP 协议端点）。"""
from __future__ import annotations

import json
import sys
import threading
import time
import traceback
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .gateway import Gateway, MCPError
from .store import now_iso
from . import agenthub as _agenthub  # noqa: F401  注册 Agent Hub 方法
from . import ui_setup
from . import assist as _assist


router = APIRouter(prefix="/api/v1/mcp", tags=["mcp-private-gateway"])
_lock = threading.Lock()


def ensure_mcp(app):
    gw = getattr(app.state, "mcp_gateway", None)
    if gw is None:
        with _lock:
            gw = getattr(app.state, "mcp_gateway", None)
            if gw is None:
                gw = Gateway(app.state.core)
                app.state.mcp_gateway = gw
                original_lifespan = app.router.lifespan_context

                @asynccontextmanager
                async def close_gateway_with_app(app_):
                    try:
                        async with original_lifespan(app_) as state:
                            yield state
                    finally:
                        gw.close()

                app.router.lifespan_context = close_gateway_with_app
                from .remote import install_remote
                install_remote(app, gw)
    return gw


def _rid():
    return "req_" + uuid.uuid4().hex


def _json(status, obj):
    return JSONResponse(obj, status_code=status)


def _raw(request):
    try:
        return request.state.raw_body.decode("utf-8")
    except Exception:
        return ""


async def _body(request, limit=1_000_000):
    data = await request.body()
    if len(data) > limit:
        raise MCPError("payload_too_large", "请求体超过大小限制", 413)
    if not data:
        return {}
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise MCPError("invalid_json", "请求体不是合法 JSON", 400)
    if not isinstance(obj, dict):
        raise MCPError("invalid_argument", "请求体必须是 JSON 对象", 400)
    return obj


def _token(request):
    auth = request.headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def _detail(request):
    # 只记录操作名、参数键与状态，不把 token/正文/密钥写入审计。
    try:
        body = json.loads(_raw(request)) if _raw(request) else {}
        return {"keys": sorted(body) if isinstance(body, dict) else [], "query_keys": sorted(request.query_params.keys())}
    except Exception:
        return {}


def _error_response(e, rid, code_status=None):
    status = code_status or e.status
    return _json(status, e.payload(rid))


@router.get("/status")
def mcp_status(request: Request):
    # 非敏感能力发现，不要求认证；不返回任何 profile/token/agent 配置。
    tools = list(TOOLS)
    remote = bool(getattr(request.app.state, "mcp_remote", None))
    gw = getattr(request.app.state, "mcp_gateway", None)
    workers = {t.name: t.is_alive() for t in getattr(gw, "_workers", [])}
    enabled_agents, active_tasks = 0, 0
    if gw is not None:
        enabled_agents = gw.store.one("SELECT COUNT(*) AS n FROM agents WHERE enabled=1")["n"]
        active_tasks = gw.store.one(
            "SELECT COUNT(*) AS n FROM agent_tasks WHERE status IN "
            "('queued','retry_wait','running','result_received','validating','ingesting')")["n"]
    agent_state = "degraded" if not workers.get("mcp-agenthub") else ("active" if active_tasks else "idle")
    bridges = [
        {"id": "stdio", "name": "本地 stdio", "state": "ready" if gw is not None else "degraded", "tools": len(tools)},
        {"id": "remote", "name": "远程 HTTP", "state": "ready" if remote else "off"},
        {"id": "agent", "name": "智能体任务桥", "state": agent_state,
         "enabled_agents": int(enabled_agents), "active_tasks": int(active_tasks)},
    ]
    return {"ok": True, "data": {"service": "guixu-mcp-private-gateway", "version": "1.0.0", "auth": "bearer",
                                 "tools": tools, "remote": "installed" if remote else "not-mounted",
                                 "bridges": bridges}}


@router.get("/capabilities")
def mcp_capabilities(request: Request):
    """给已认证的 stdio 桥读取当前 Profile 可见工具；不含任何凭据或其他 Profile 数据。"""
    gw = ensure_mcp(request.app)
    try:
        profile = gw.authenticate(_token(request))
        allowed = gw.allowed_tool_names(profile)
        return {"ok": True, "data": {"allowed_tools": allowed, "count": len(allowed)}}
    except MCPError as e:
        return _json(e.status, e.payload())
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _json(500, MCPError("internal_error", "MCP 门面内部错误，请查看本机服务日志", 500).payload())


TOOLS = {
    "get_workspace_context": "get_workspace_context",
    "search_knowledge": "search_knowledge", "get_knowledge": "get_knowledge",
    "list_knowledge_versions": "list_knowledge_versions", "ingest_analysis": "ingest_analysis",
    "get_ingest_job": "get_ingest_job", "retry_ingest_job": "retry_ingest_job",
    "create_knowledge": "create_knowledge", "update_knowledge": "update_knowledge",
    "archive_knowledge": "archive_knowledge", "restore_knowledge": "restore_knowledge",
    "restore_knowledge_version": "restore_knowledge_version", "list_agents": "list_agents",
    "dispatch_agent_task": "dispatch_agent_task", "get_agent_task": "get_agent_task",
    "cancel_agent_task": "cancel_agent_task", "list_agent_tasks": "list_agent_tasks",
}


def _local_ui(request):
    """MCP 设置向导只服务本机页面；不靠可被反向代理追加的 Host 判断。"""
    client = getattr(request, "client", None)
    host = (getattr(client, "host", "") or "").lower()
    if host not in ("127.0.0.1", "::1", "localhost", "testclient", "::ffff:127.0.0.1"):
        raise MCPError("local_only", "模拟连接设置仅允许在本机归墟页面使用", 403)
    if any(request.headers.get(name) for name in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip")):
        raise MCPError("local_only", "模拟连接设置仅允许直接在本机访问，不能经反向代理修改", 403)


def _ui_base_url(request):
    return "http://127.0.0.1:%d" % (request.url.port or 80)


def _ui_error(exc, code="internal_error", status=500):
    return _json(status, {"ok": False, "error": {"code": getattr(exc, "code", code),
                                                  "message": getattr(exc, "message", "操作未完成，请查看本机服务日志")}})


def _ui_overview(request, gw):
    libraries = []
    for entry in gw.core.libraries():
        library_id = entry.get("library_id") if isinstance(entry, dict) else None
        if library_id and gw.core.effective_egress(library_id).get("mode") == "standard":
            libraries.append({"id": library_id, "name": entry.get("name") or library_id,
                              "description": entry.get("description") or ""})
    current = gw.core.current_library()
    profiles = [p for p in gw.admin_list_profiles()["profiles"]
                if p.get("enabled") and p.get("id") != _assist.ASSIST_PROFILE_ID]
    return {
        "bridges": mcp_status(request)["data"]["bridges"], "libraries": libraries,
        "current_library_id": current if any(x["id"] == current for x in libraries) else (libraries[0]["id"] if libraries else None),
        "workbuddy": ui_setup.workbuddy_state(gw, base_url=_ui_base_url(request)),
        "presets": [{"id": p["id"], "label": p["label"], "description": p["description"], "scopes": list(p["scopes"])} for p in ui_setup.PRESETS],
        "security_options": [dict(p) for p in ui_setup.SECURITY_OPTIONS], "profiles": profiles, "tools": list(TOOLS),
    }


@router.get("/ui/overview")
def ui_overview(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        return {"ok": True, "data": _ui_overview(request, gw)}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/workbuddy/connect")
async def ui_workbuddy_connect(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        result = ui_setup.connect_workbuddy(gw, await _body(request), _ui_base_url(request))
        return {"ok": True, "data": result}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/workbuddy/disconnect")
async def ui_workbuddy_disconnect(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        payload = await _body(request)
        if payload:
            raise MCPError("invalid_argument", "断开连接不需要参数", 400)
        return {"ok": True, "data": ui_setup.disconnect_workbuddy(gw, _ui_base_url(request))}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/profiles/{profile_id}/revoke")
def ui_revoke(profile_id: str, request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        return {"ok": True, "data": ui_setup.revoke_profile(gw, profile_id)}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.get("/ui/assist/engines")
def ui_assist_engines(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        wb = ui_setup.workbuddy_state(gw, base_url=_ui_base_url(request))
        return {"ok": True, "data": {"engines": _assist.engines(gw, wb), "workbuddy": wb,
                                      "save_library": _assist.save_library(gw)}}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/assist/dispatch")
async def ui_assist_dispatch(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        result = _assist.dispatch(gw, await _body(request, limit=100000))
        gw.record_audit(_rid(), _assist.ASSIST_PROFILE_ID, "ui_assist_dispatch",
                        json.dumps({"engine_id": result.get("engine_id"), "task_id": result.get("task_id")}), "ok", 200)
        return {"ok": True, "data": result}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.get("/ui/assist/tasks/{task_id}")
def ui_assist_task(task_id: str, request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        return {"ok": True, "data": _assist.task(gw, task_id)}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/assist/tasks/{task_id}/cancel")
async def ui_assist_cancel(task_id: str, request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        payload = await _body(request)
        if payload:
            raise MCPError("invalid_argument", "停止任务不需要参数", 400)
        return {"ok": True, "data": _assist.cancel(gw, task_id)}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/ui/assist/save")
async def ui_assist_save(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _local_ui(request)
        return {"ok": True, "data": _assist.save_relay(gw, await _body(request, limit=350000))}
    except MCPError as e:
        return _ui_error(e, e.code, e.status)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return _ui_error(Exception())


@router.post("/tools/{tool_name}")
async def mcp_tool(tool_name: str, request: Request):
    rid = _rid()
    start = time.monotonic()
    gw = ensure_mcp(request.app)
    profile = None
    args = {}
    try:
        if tool_name not in TOOLS:
            raise MCPError("tool_not_found", "未找到该 MCP 工具", 404)
        profile = gw.authenticate(_token(request))
        gw.rate_limit(profile)
        args = await _body(request)
        fn = getattr(gw, TOOLS[tool_name])
        if tool_name == "get_workspace_context":
            if args:
                raise MCPError("invalid_argument", "get_workspace_context 不接受参数", 400)
            result = fn(profile, rid)
        else:
            result = fn(profile, args, rid)
        if profile:
            gw.store.run("UPDATE profiles SET last_used_at=? WHERE id=?", (now_iso(), profile["id"]))
            gw.record_audit(rid, profile["id"], tool_name, json.dumps(_detail(request), ensure_ascii=False), "ok", 200,
                            int((time.monotonic() - start) * 1000))
        return _json(200, result)
    except MCPError as e:
        if profile:
            gw.record_audit(rid, profile["id"], tool_name, json.dumps(_detail(request), ensure_ascii=False), e.code, e.status,
                            int((time.monotonic() - start) * 1000))
        return _error_response(e, rid)
    except Exception:
        # 不把异常消息（可能含本地路径）返回给 MCP 宿主。
        code = "internal_error"
        print("[mcp-private] 工具执行异常：%s" % tool_name, file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        if profile:
            gw.record_audit(rid, profile["id"], tool_name, json.dumps(_detail(request), ensure_ascii=False), code, 500,
                            int((time.monotonic() - start) * 1000))
        return _json(500, MCPError(code, "MCP 门面内部错误，请查看本机服务日志", 500).payload(rid))


def _admin(request, gw):
    token = request.headers.get("x-mcp-admin", "") or _token(request)
    if not gw.store.verify_admin(token):
        raise MCPError("admin_unauthorized", "需要本机 MCP 管理员令牌", 401)


@router.post("/admin/profiles")
async def admin_create_profile(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        result = gw.admin_create_profile(await _body(request))
        return {"ok": True, "data": result}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})


@router.get("/admin/profiles")
def admin_profiles(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        return {"ok": True, "data": gw.admin_list_profiles()}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})


@router.post("/admin/profiles/{profile_id}/revoke")
def admin_revoke(profile_id: str, request: Request):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        return {"ok": True, "data": gw.admin_revoke_profile(profile_id)}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})


@router.post("/admin/agents")
async def admin_agent_upsert(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        return {"ok": True, "data": gw.admin_upsert_agent(await _body(request))}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})


@router.get("/admin/agents")
def admin_agents(request: Request):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        return {"ok": True, "data": gw.admin_list_agents()}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})


@router.get("/admin/audit")
def admin_audit(request: Request, limit: int = 100):
    gw = ensure_mcp(request.app)
    try:
        _admin(request, gw)
        limit = max(1, min(int(limit), 500))
        rows = gw.store.query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            item = dict(r)
            item["args_summary"] = json.loads(item.get("args_summary") or "{}")
            out.append(item)
        return {"ok": True, "data": {"events": out, "count": len(out)}}
    except MCPError as e:
        return _json(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})
