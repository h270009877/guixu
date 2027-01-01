# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""受限 MCP Client、Agent Hub 调度与结果回归。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone

from .gateway import Gateway, MCPError, _bad, _idem_key, _strict_int, _text
from .store import json_dump, json_load, now_iso, now_ts


AGENT_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")
TASK_TYPE_RE = re.compile(r"^[a-z][a-z0-9_.-]{1,63}$")
TOOL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,96}$")
TERMINAL = {"ingested", "rejected", "failed", "cancelled", "timed_out", "outcome_unknown", "ingest_failed"}


def _agent_public(cfg, admin=False):
    keep = ("agent_id", "display_name", "description", "enabled", "transport", "task_types", "allowed_tools", "tool_name",
            "timeout_seconds", "max_retries", "result_library_id", "input_library_ids")
    out = {k: cfg.get(k) for k in keep if k in cfg}
    if admin:
        out["command"] = cfg.get("command")
        out["args"] = cfg.get("args")
        out["cwd"] = cfg.get("cwd")
        out["url"] = cfg.get("url")
        out["environment_keys"] = sorted((cfg.get("env") or {}).keys())
        out["headers_keys"] = sorted((cfg.get("headers") or {}).keys())
    return out


def _validate_agent(payload, gateway):
    if not isinstance(payload, dict):
        _bad("请求体必须是对象")
    allowed = {"agent_id", "display_name", "description", "enabled", "transport", "command", "args", "cwd", "env",
               "url", "headers", "task_types", "allowed_tools", "tool_name", "timeout_seconds", "max_retries",
               "result_library_id", "input_library_ids", "parameters_schema"}
    if set(payload) - allowed:
        _bad("包含不支持的 agent 配置字段")
    aid = payload.get("agent_id")
    if not isinstance(aid, str) or not AGENT_ID_RE.fullmatch(aid):
        _bad("agent_id 必须是 3–64 位小写字母开头标识")
    name = _text(payload.get("display_name"), "display_name", 1, 80).strip()
    desc = _text(payload.get("description"), "description", 0, 500, required=False, default="")
    enabled = payload.get("enabled", True)
    if not isinstance(enabled, bool):
        _bad("enabled 必须是布尔值")
    transport = payload.get("transport")
    if transport not in ("stdio", "streamable_http"):
        _bad("transport 只能是 stdio 或 streamable_http")
    cfg = {"agent_id": aid, "display_name": name, "description": desc, "enabled": enabled, "transport": transport}
    if transport == "stdio":
        command = _text(payload.get("command"), "command", 1, 500).strip()
        args = payload.get("args", [])
        if not isinstance(args, list) or len(args) > 50 or any(not isinstance(x, str) or len(x) > 1000 or "\x00" in x for x in args):
            _bad("args 必须是最多 50 个字符串")
        cwd = payload.get("cwd")
        if cwd is not None:
            cwd = _text(cwd, "cwd", 1, 500)
            if not os.path.isabs(cwd) or not os.path.isdir(cwd):
                _bad("cwd 必须是已存在的绝对目录")
        env = payload.get("env", {})
        if not isinstance(env, dict) or len(env) > 30 or any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) or not isinstance(v, str) or len(v) > 2000 for k, v in env.items()):
            _bad("env 必须是最多 30 项字符串映射")
        cfg.update(command=command, args=args, cwd=cwd, env=env)
    else:
        url = _text(payload.get("url"), "url", 8, 2000).strip()
        from urllib.parse import urlparse
        u = urlparse(url)
        if u.username or u.password or not u.hostname or u.scheme not in ("https", "http"):
            _bad("url 必须是有效的 HTTPS 地址且不得内嵌凭据")
        if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
            _bad("仅 HTTPS 远程智能体允许非回环地址")
        headers = payload.get("headers", {})
        if not isinstance(headers, dict) or len(headers) > 20 or any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,80}", k) or not isinstance(v, str) or len(v) > 4000 or any(c in x for x in (k, v) for c in "\r\n") for k, v in headers.items()):
            _bad("headers 必须是最多 20 项合法头部映射")
        cfg.update(url=url, headers=headers)
    types = payload.get("task_types")
    if not isinstance(types, list) or not types or len(types) > 30 or any(not isinstance(t, str) or not TASK_TYPE_RE.fullmatch(t) for t in types):
        _bad("task_types 必须是非空任务类型数组")
    cfg["task_types"] = list(dict.fromkeys(types))
    tools = payload.get("allowed_tools")
    if not isinstance(tools, list) or not tools or len(tools) > 30 or any(not isinstance(t, str) or not TOOL_RE.fullmatch(t) for t in tools):
        _bad("allowed_tools 必须是非空工具名数组")
    cfg["allowed_tools"] = list(dict.fromkeys(tools))
    tool_name = payload.get("tool_name") or tools[0]
    if tool_name not in tools:
        _bad("tool_name 必须在 allowed_tools 中")
    cfg["tool_name"] = tool_name
    cfg["timeout_seconds"] = _strict_int(payload.get("timeout_seconds"), "timeout_seconds", 1, 300, default=60)
    cfg["max_retries"] = _strict_int(payload.get("max_retries"), "max_retries", 0, 3, default=1)
    result_lib = payload.get("result_library_id")
    libs = gateway._libraries()
    if result_lib not in libs or gateway.core.effective_egress(result_lib)["mode"] != "standard":
        _bad("result_library_id 必须是现有的普通知识库")
    cfg["result_library_id"] = result_lib
    input_libs = payload.get("input_library_ids") or [result_lib]
    if not isinstance(input_libs, list) or not input_libs or any(x not in libs for x in input_libs):
        _bad("input_library_ids 必须是现有知识库数组")
    cfg["input_library_ids"] = list(dict.fromkeys(input_libs))
    schema = payload.get("parameters_schema")
    if schema is not None and (not isinstance(schema, dict) or len(json_dump(schema)) > 20000):
        _bad("parameters_schema 必须是对象且不能过大")
    if schema:
        try:
            import jsonschema
            jsonschema.Draft202012Validator.check_schema(schema)
        except Exception:
            _bad("parameters_schema 不是合法的 JSON Schema")
    cfg["parameters_schema"] = schema
    return cfg


def admin_upsert_agent(self, payload):
    cfg = _validate_agent(payload, self)
    now = now_iso()
    with self.lock:
        old = self.store.one("SELECT * FROM agents WHERE agent_id=?", (cfg["agent_id"],))
        if old:
            self.store.run("UPDATE agents SET config_json=?, enabled=?, updated_at=? WHERE agent_id=?",
                           (json_dump(cfg), 1 if cfg["enabled"] else 0, now, cfg["agent_id"]))
        else:
            self.store.run("INSERT INTO agents(agent_id,config_json,enabled,created_at,updated_at) VALUES(?,?,?,?,?)",
                           (cfg["agent_id"], json_dump(cfg), 1 if cfg["enabled"] else 0, now, now))
    return {"agent": _agent_public(cfg, admin=True), "updated": bool(old)}


def admin_list_agents(self):
    rows = self.store.query("SELECT * FROM agents ORDER BY agent_id")
    return {"agents": [_agent_public(json_load(r["config_json"], {}), admin=True) for r in rows]}


def _profile_by_id(gw, pid):
    row = gw.store.one("SELECT * FROM profiles WHERE id=?", (pid,))
    if not row or not row["enabled"] or (row.get("expires_at") and int(row["expires_at"]) <= now_ts()):
        return None
    row = dict(row)
    row["scopes"] = json_load(row["scopes_json"], []) or []
    row["library_ids"] = json_load(row["library_ids_json"], []) or []
    return row


def _task_data(row):
    return {"task_id": row["id"], "agent_id": row["agent_id"], "task_type": row["task_type"], "status": row["status"],
            "attempt": row.get("attempt", 0), "max_retries": row.get("max_retries", 0),
            "idempotency_key": row.get("idempotency_key"), "result_item_ids": json_load(row.get("result_item_ids_json"), []) or [],
            "trace_id": row.get("trace_id"), "cancel_requested": bool(row.get("cancel_requested")),
            "error": ({"code": row.get("error_code"), "message": row.get("error_message"), "retryable": bool(row.get("retryable"))} if row.get("error_code") else None),
            "created_at": row.get("created_at"), "updated_at": row.get("updated_at"), "started_at": row.get("started_at"),
            "finished_at": row.get("finished_at"), "next_attempt_at": row.get("next_attempt_at")}


def list_agents(self, profile, args=None, request_id=""):
    self.require_scope(profile, "agents.read")
    out = []
    for row in self.store.query("SELECT * FROM agents ORDER BY agent_id"):
        cfg = json_load(row["config_json"], {})
        if not row["enabled"] or not cfg.get("enabled"):
            continue
        out.append({"agent_id": cfg["agent_id"], "display_name": cfg["display_name"], "description": cfg.get("description", ""),
                    "task_types": cfg.get("task_types", []), "capabilities": {"tools": cfg.get("allowed_tools", [])},
                    "timeout_seconds": cfg.get("timeout_seconds")})
    return self._ok({"agents": out}, request_id)


def _check_agent_payload(cfg, parameters):
    if not isinstance(parameters, dict):
        _bad("parameters 必须是 JSON 对象")
    schema = cfg.get("parameters_schema")
    if schema:
        try:
            import jsonschema
            jsonschema.validate(parameters, schema)
        except Exception:
            _bad("parameters 不符合该智能体的参数 Schema")


def dispatch_agent_task(self, profile, args, request_id=""):
    self.require_scope(profile, "agents.dispatch")
    allowed = {"idempotency_key", "agent_id", "task_type", "objective", "input_item_ids", "parameters"}
    if set(args) - allowed:
        _bad("包含不支持的字段")
    key = _idem_key(args.get("idempotency_key"))
    aid, task_type = args.get("agent_id"), args.get("task_type")
    if not isinstance(aid, str) or not isinstance(task_type, str):
        _bad("agent_id 与 task_type 必填")
    objective = _text(args.get("objective"), "objective", 1, 8000).strip()
    if not objective:
        _bad("objective 不能为空白")
    params = args.get("parameters")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        _bad("parameters 必须是 JSON 对象")
    if len(json_dump(params)) > 32000:
        _bad("parameters 过大")
    ids = args.get("input_item_ids") or []
    if (not isinstance(ids, list) or len(ids) > 20 or any(not isinstance(x, str) for x in ids)
            or len(set(ids)) != len(ids)):
        _bad("input_item_ids 必须是最多 20 个不重复 ID 的数组")
    rh = self._request_hash("dispatch_agent_task", {"agent_id": aid, "task_type": task_type, "objective": objective,
                                                   "input_item_ids": ids, "parameters": params})
    with self.lock:
        old = self._idem_get(profile, key, "dispatch_agent_task", rh)
        if old is not None:
            return self._idem_replay(old, request_id)
        row = self.store.one("SELECT * FROM agents WHERE agent_id=?", (aid,))
        cfg = json_load(row["config_json"], {}) if row else {}
        if not row or not row["enabled"] or not cfg.get("enabled"):
            self._fail("agent_unavailable", "智能体不存在或尚未启用", 404)
        if task_type not in cfg.get("task_types", []):
            self._fail("task_type_not_allowed", "该智能体不允许此任务类型", 403)
        if cfg.get("result_library_id") not in profile["library_ids"] or cfg.get("result_library_id") not in cfg.get("input_library_ids", []):
            self._fail("result_library_not_allowed", "当前 MCP 配置未获授权向该智能体的结果库写入", 403)
        _check_agent_payload(cfg, params)
        items = []
        for iid in ids:
            it = self._item_for_read(profile, iid)
            if it.get("archived"):
                self._fail("knowledge_not_found", "知识条目不存在或不在授权范围内", 404)
            if it["library_id"] not in cfg.get("input_library_ids", []):
                self._fail("input_library_not_allowed", "该条目的知识库不允许发送给此智能体", 403)
            try:
                egress = self.core.check_egress(it["library_id"], [iid], "ai_analysis", dry=True)
            except Exception:
                egress = {"allowed": False}
            allowed_flag = bool(egress.get("allowed") or egress.get("ok")) if isinstance(egress, dict) else bool(egress)
            if not allowed_flag:
                self._fail("egress_blocked", "出站策略未允许发送所引用条目；请由管理员在本机设置中检查授权与开关", 403)
            items.append(it)
        if sum(len(x.get("body") or "") for x in items) > 100000:
            self._fail("input_too_large", "引用条目正文总量超过 100000 字符，请缩小范围", 400)
        now = now_iso()
        tid = "agt_" + os.urandom(10).hex()
        self._idem_begin(profile, key, "dispatch_agent_task", rh)
        try:
            self.store.run("INSERT INTO agent_tasks(id,profile_id,agent_id,task_type,idempotency_key,request_hash,objective,input_item_ids_json,parameters_json,status,attempt,max_retries,trace_id,retryable,created_at,updated_at,next_attempt_at)"
                           " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (tid, profile["id"], aid, task_type, key, rh, objective, json_dump(ids), json_dump(params), "queued", 0,
                            cfg.get("max_retries", 1), "trace_" + os.urandom(8).hex(), 0, now, now, now))
        except Exception:
            self._idem_abort(profile, key)
            self._fail("request_in_progress", "相同幂等请求正在处理，请稍后使用同一键重试", 409, True)
        result = self._ok(_task_data(self.store.one("SELECT * FROM agent_tasks WHERE id=?", (tid,))), request_id)
        self._idem_finish(profile, key, result)
        self.wake()
        return result


def get_agent_task(self, profile, args, request_id=""):
    self.require_scope(profile, "agents.read")
    tid = args.get("task_id")
    row = self.store.one("SELECT * FROM agent_tasks WHERE id=? AND profile_id=?", (tid, profile["id"])) if isinstance(tid, str) else None
    if not row:
        self._fail("task_not_found", "智能体任务不存在或不属于当前 MCP 配置", 404)
    return self._ok(_task_data(row), request_id)


def list_agent_tasks(self, profile, args, request_id=""):
    self.require_scope(profile, "agents.read")
    limit = _strict_int(args.get("limit"), "limit", 1, 50, default=20)
    status = args.get("status")
    query, params = "SELECT * FROM agent_tasks WHERE profile_id=?", [profile["id"]]
    if status is not None:
        if status not in TERMINAL | {"queued", "running", "retry_wait", "result_received", "validating", "ingesting", "cancel_requested"}:
            _bad("status 非法")
        query += " AND status=?"; params.append(status)
    query += " ORDER BY created_at DESC LIMIT ?"; params.append(limit)
    rows = self.store.query(query, tuple(params))
    return self._ok({"tasks": [_task_data(r) for r in rows], "count": len(rows)}, request_id)


def cancel_agent_task(self, profile, args, request_id=""):
    self.require_scope(profile, "agents.cancel")
    tid = args.get("task_id")
    with self.lock:
        row = self.store.one("SELECT * FROM agent_tasks WHERE id=? AND profile_id=?", (tid, profile["id"])) if isinstance(tid, str) else None
        if not row:
            self._fail("task_not_found", "智能体任务不存在或不属于当前 MCP 配置", 404)
        if row["status"] in TERMINAL:
            return self._ok({**_task_data(row), "cancelled": False, "note": "任务已结束，未改变结果"}, request_id)
        now = now_iso()
        if row["status"] == "running":
            self.store.run("UPDATE agent_tasks SET cancel_requested=1, updated_at=? WHERE id=?", (now, tid))
        else:
            self.store.run("UPDATE agent_tasks SET cancel_requested=1, status='cancelled', finished_at=?, updated_at=? WHERE id=? AND status IN ('queued','retry_wait')",
                           (now, now, tid))
        fresh = self.store.one("SELECT * FROM agent_tasks WHERE id=?", (tid,))
        return self._ok({**_task_data(fresh), "cancelled": fresh["status"] == "cancelled", "cooperative": True}, request_id)


async def _call_agent(cfg, tool_name, arguments):
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    transport = cfg["transport"]
    if transport == "stdio":
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "PATH": os.environ.get("PATH", ""),
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "C:\\Windows"), "TEMP": os.environ.get("TEMP", tempfile.gettempdir()),
               "TMP": os.environ.get("TMP", tempfile.gettempdir())}
        env.update(cfg.get("env") or {})
        params = StdioServerParameters(command=cfg["command"], args=cfg.get("args") or [], env=env, cwd=cfg.get("cwd"))
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.call_tool(tool_name, arguments)
    from mcp.client.streamable_http import streamable_http_client, create_mcp_http_client
    async with create_mcp_http_client(headers=cfg.get("headers") or {}) as client:
        async with streamable_http_client(cfg["url"], http_client=client) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                return await session.call_tool(tool_name, arguments)


def _normalise_result(raw):
    def unpack(value, depth=0):
        """SDK v2 可能把根对象包成 {"result": ...} 或 JSON 字符串；只解协议包装，保留正文。"""
        if isinstance(value, str):
            text = value.strip()
            if depth < 3 and text[:1] in ("{", "["):
                try:
                    return unpack(json.loads(text), depth + 1)
                except ValueError:
                    pass
            return text, None
        if isinstance(value, dict):
            content = value.get("content") or value.get("summary") or value.get("report")
            title = value.get("title") if isinstance(value.get("title"), str) else None
            if isinstance(content, str) and content.strip():
                return content.strip(), title
            if depth < 3 and "result" in value and isinstance(value["result"], (dict, str, list)):
                nested, nested_title = unpack(value["result"], depth + 1)
                return nested, title or nested_title
            if value:
                return json.dumps(value, ensure_ascii=False, indent=2), title
        if isinstance(value, list) and value:
            return json.dumps(value, ensure_ascii=False, indent=2), None
        return "", None

    sc = getattr(raw, "structured_content", None)
    if sc is not None:
        content, title = unpack(sc)
        if content:
            return content, title
    texts = []
    for c in getattr(raw, "content", None) or []:
        t = getattr(c, "text", None)
        if isinstance(t, str):
            texts.append(t)
    # 部分 MCP Server 只把 JSON 结果放在文本块中；与 structuredContent 同规则解包装。
    return unpack("\n".join(texts).strip())


def _set_task(gw, tid, **fields):
    if not fields:
        return
    cols = ",".join(f"{k}=?" for k in fields)
    gw.store.run(f"UPDATE agent_tasks SET {cols} WHERE id=?", (*fields.values(), tid))


def _run_agent_task(gw, tid):
    with gw.lock:
        row = gw.store.one("SELECT * FROM agent_tasks WHERE id=?", (tid,))
        if not row or row["status"] not in ("queued", "retry_wait"):
            return
        agent_row = gw.store.one("SELECT * FROM agents WHERE agent_id=?", (row["agent_id"],))
        cfg = json_load(agent_row["config_json"], {}) if agent_row else {}
        profile = _profile_by_id(gw, row["profile_id"])
        if row.get("cancel_requested"):
            _set_task(gw, tid, status="cancelled", updated_at=now_iso(), finished_at=now_iso()); return
        if not agent_row or not agent_row["enabled"] or not cfg.get("enabled"):
            _set_task(gw, tid, status="rejected", error_code="agent_unavailable", error_message="智能体已停用", retryable=0, updated_at=now_iso(), finished_at=now_iso()); return
        if not profile or "agents.dispatch" not in profile["scopes"] or cfg.get("result_library_id") not in profile["library_ids"]:
            _set_task(gw, tid, status="rejected", error_code="authorization_revoked", error_message="MCP 配置已撤销或不再授权此任务", retryable=0, updated_at=now_iso(), finished_at=now_iso()); return
        attempt = int(row.get("attempt") or 0) + 1
        now = now_iso()
        lease = (datetime.now(timezone.utc) + timedelta(seconds=int(cfg.get("timeout_seconds", 60)) + 10)).isoformat()
        gw.store.run("UPDATE agent_tasks SET status='running', attempt=?, started_at=COALESCE(started_at,?), updated_at=?, lease_until=? WHERE id=? AND status IN ('queued','retry_wait')",
                     (attempt, now, now, lease, tid))
        ids = json_load(row.get("input_item_ids_json"), []) or []
        inputs = []
        try:
            for iid in ids:
                it = gw._item_for_read(profile, iid)
                if it.get("archived") or it["library_id"] not in cfg.get("input_library_ids", []):
                    raise MCPError("input_unavailable", "引用条目已归档或不再允许发送", 409)
                inputs.append({"id": it["id"], "title": it["title"], "version": it["version"], "content": it.get("body") or ""})
        except MCPError as e:
            _set_task(gw, tid, status="rejected", error_code=e.code, error_message=e.message, retryable=0, updated_at=now_iso(), finished_at=now_iso()); return
    args = {"objective": row["objective"], "task_id": tid, "trace_id": row["trace_id"], "inputs": inputs,
            "parameters": json_load(row.get("parameters_json"), {}) or {}}
    timeout = int(cfg.get("timeout_seconds", 60)) + 3
    try:
        raw = asyncio.run(asyncio.wait_for(_call_agent(cfg, cfg.get("tool_name") or cfg["allowed_tools"][0], args), timeout=timeout))
    except asyncio.TimeoutError:
        _set_task(gw, tid, status="outcome_unknown", error_code="agent_timeout", error_message="智能体调用超时，外部副作用未知；不自动盲重试", retryable=0, updated_at=now_iso(), finished_at=now_iso())
        return
    except Exception as e:
        retryable = isinstance(e, (ConnectionError, TimeoutError, OSError))
        if retryable and attempt <= int(cfg.get("max_retries", 1)) and not gw.store.one("SELECT cancel_requested FROM agent_tasks WHERE id=?", (tid,))["cancel_requested"]:
            delay = min(60, 2 ** min(attempt, 5))
            nxt = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()
            _set_task(gw, tid, status="retry_wait", error_code="agent_transport_error", error_message="连接智能体失败，将在退避后重试", retryable=1, updated_at=now_iso(), next_attempt_at=nxt)
        else:
            _set_task(gw, tid, status="failed", error_code="agent_transport_error", error_message=f"智能体调用失败：{type(e).__name__}", retryable=1 if retryable else 0, updated_at=now_iso(), finished_at=now_iso())
        return
    with gw.lock:
        fresh = gw.store.one("SELECT * FROM agent_tasks WHERE id=?", (tid,))
        if fresh.get("cancel_requested"):
            _set_task(gw, tid, status="cancelled", updated_at=now_iso(), finished_at=now_iso()); return
        if getattr(raw, "is_error", False):
            _set_task(gw, tid, status="rejected", error_code="agent_tool_error", error_message="外部工具返回 isError=true，结果未入库", retryable=0, updated_at=now_iso(), finished_at=now_iso()); return
        _set_task(gw, tid, status="result_received", updated_at=now_iso())
        try:
            content, title = _normalise_result(raw)
            if len(content) > 200000:
                raise MCPError("result_too_large", "外部结果超过 200000 字符上限", 413)
            if not content.strip():
                raise MCPError("result_empty", "外部结果没有可入库的正文", 422)
            result_obj = {"content": content, "title": title, "raw_type": type(raw).__name__}
            h = hashlib.sha256(content.encode("utf-8")).hexdigest()
            gw.store.run("INSERT INTO agent_results(id,task_id,agent_id,attempt,content_hash,result_json,created_at) VALUES(?,?,?,?,?,?,?)",
                         ("ar_" + os.urandom(8).hex(), tid, cfg["agent_id"], fresh.get("attempt"), h, json_dump(result_obj), now_iso()))
            _set_task(gw, tid, status="validating", updated_at=now_iso())
            if len(content) > 180000:
                raise MCPError("result_too_large", "外部结果不适合自动入库", 413)
            _set_task(gw, tid, status="ingesting", updated_at=now_iso())
            item_title = "【智能体】" + ((title or fresh["objective"] or cfg["display_name"]).strip()[:100])
            meta = {"origin": "agent_hub", "agent_id": cfg["agent_id"], "task_id": tid, "attempt": fresh.get("attempt"),
                    "tool": cfg["tool_name"], "result_hash": h, "input_item_ids": ids, "profile_id": profile["id"]}
            with gw.core.lock:
                it = gw._create_core_item(profile, cfg["result_library_id"], item_title, content, "智能体产出", "待归类",
                                          ["智能体产出", "待核验"], meta)
            gw.store.run("UPDATE agent_tasks SET status='ingested', result_item_ids_json=?, updated_at=?, finished_at=? WHERE id=?",
                         (json_dump([it["id"]]), now_iso(), now_iso(), tid))
            gw.core.log("agent_result", "智能体任务结果已自动入库（待人工复核）", {"task_id": tid, "item_id": it["id"], "agent_id": cfg["agent_id"]})
        except MCPError as e:
            _set_task(gw, tid, status="ingest_failed" if fresh.get("attempt") else "rejected", error_code=e.code, error_message=e.message, retryable=0, updated_at=now_iso(), finished_at=now_iso())
        except Exception as e:
            _set_task(gw, tid, status="ingest_failed", error_code="ingest_failed", error_message=f"结果验证或入库失败：{type(e).__name__}", retryable=0, updated_at=now_iso(), finished_at=now_iso())


def agent_worker_loop(gw):
    # 启动恢复：外部调用或结果落盘可能已发生，不能盲重跑正在执行的任务。
    with gw.lock:
        now = now_iso()
        for row in gw.store.query("SELECT id,cancel_requested FROM agent_tasks WHERE status IN ('running','cancel_requested','result_received','validating','ingesting')"):
            if row.get("cancel_requested"):
                _set_task(gw, row["id"], status="cancelled", error_code="cancelled_after_restart", error_message="任务取消请求在服务重启后生效", retryable=0, updated_at=now, finished_at=now)
            else:
                _set_task(gw, row["id"], status="outcome_unknown", error_code="worker_interrupted", error_message="服务在执行中重启，外部结果未知；不自动重试", retryable=0, updated_at=now, finished_at=now)
    while not gw._stop.is_set():
        gw._wake.wait(0.4)
        gw._wake.clear()
        if gw._stop.is_set():
            break
        try:
            now = now_iso()
            rows = gw.store.query("SELECT id FROM agent_tasks WHERE status IN ('queued','retry_wait') AND (next_attempt_at IS NULL OR next_attempt_at<=?) ORDER BY created_at LIMIT 5", (now,))
            for r in rows:
                if gw._stop.is_set():
                    break
                try:
                    _run_agent_task(gw, r["id"])
                except Exception as e:
                    print(f"[mcp-agenthub] task error: {type(e).__name__}", flush=True)
        except Exception as e:
            print(f"[mcp-agenthub] worker error: {type(e).__name__}", flush=True)


for _name, _fn in {"admin_upsert_agent": admin_upsert_agent, "admin_list_agents": admin_list_agents, "list_agents": list_agents,
                   "dispatch_agent_task": dispatch_agent_task, "get_agent_task": get_agent_task, "list_agent_tasks": list_agent_tasks,
                   "cancel_agent_task": cancel_agent_task}.items():
    setattr(Gateway, _name, _fn)
