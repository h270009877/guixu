# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""“外部协助”本机页面的领域服务。

只做三件事：列出真正可由归墟调用的 MCP 智能体；用系统内部身份派发/查询任务；
把 WorkBuddy 桌面接力的回答保存为待核验知识。路由层负责仅本机访问。
"""
from __future__ import annotations

import hashlib
import re
import secrets

from .gateway import MCPError, _bad, _text
from .agenthub import _task_data
from .store import json_dump, json_load, now_iso


ASSIST_PROFILE_ID = "sys_external_assist"
_ASSIST_SCOPES = ["agents.read", "agents.dispatch", "agents.cancel", "knowledge.write"]
_TERMINAL = {"ingested", "rejected", "failed", "outcome_unknown", "cancelled", "ingest_failed"}
_TITLE_STRIP = re.compile(r"[\r\n\t#*`>\[\]|_]+")


def _standard_libraries(gw):
    out = []
    for entry in gw.core.libraries():
        lid = entry.get("library_id") if isinstance(entry, dict) else None
        if lid and gw.core.effective_egress(lid).get("mode") == "standard":
            out.append(lid)
    return out


def _assist_profile(gw):
    """内部页面专用主体：随机丢弃口令，不可经网络认证；仅为复用队列/审计而持久化。"""
    with gw.lock:
        libs = _standard_libraries(gw)
        if not libs:
            raise MCPError("no_standard_library", "没有可用的通用知识库，无法使用外部协助", 409)
        now = now_iso()
        row = gw.store.one("SELECT id FROM profiles WHERE id=?", (ASSIST_PROFILE_ID,))
        if row:
            gw.store.run(
                "UPDATE profiles SET enabled=1, scopes_json=?, library_ids_json=?, default_library_id=?,"
                " max_security='internal', expires_at=NULL WHERE id=?",
                (json_dump(_ASSIST_SCOPES), json_dump(libs), libs[0], ASSIST_PROFILE_ID),
            )
        else:
            gw.store.run(
                "INSERT INTO profiles(id,name,token_hash,scopes_json,library_ids_json,default_library_id,"
                " max_security,enabled,expires_at,rate_limit,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (ASSIST_PROFILE_ID, "归墟·外部协助（内部页面）",
                 hashlib.sha256(("unusable:" + secrets.token_hex(32)).encode()).hexdigest(),
                 json_dump(_ASSIST_SCOPES), json_dump(libs), libs[0], "internal", 1, None, 120, now),
            )
        row = gw.store.one("SELECT * FROM profiles WHERE id=?", (ASSIST_PROFILE_ID,))
        row = dict(row)
        row["scopes"] = json_load(row["scopes_json"], []) or []
        row["library_ids"] = json_load(row["library_ids_json"], []) or []
        return row


def _default_task_type(cfg):
    types = [x for x in (cfg.get("task_types") or []) if isinstance(x, str) and x]
    for wanted in ("assist", "chat", "general", "analysis", "review"):
        if wanted in types:
            return wanted
    return types[0] if types else ""


def engines(gw, workbuddy=None):
    """只投影可调用入口，不返回 command/args/env/url/headers/token。"""
    wb = workbuddy or {}
    connected = bool(wb.get("connected"))
    out = [{
        "id": "workbuddy", "kind": "relay", "name": "WorkBuddy", "available": True,
        "connected": connected, "badge": "已连接 · 桌面接力" if connected else "桌面接力",
        "description": "WorkBuddy 桌面接力：自动复制任务并尝试打开 WorkBuddy；粘贴发送后，把回答带回这里即可生成知识文件。",
    }]
    for row in gw.store.query("SELECT config_json FROM agents WHERE enabled=1 ORDER BY agent_id"):
        cfg = json_load(row.get("config_json"), {}) or {}
        if not cfg.get("enabled"):
            continue
        task_type = _default_task_type(cfg)
        if not task_type:
            continue
        name = str(cfg.get("display_name") or cfg.get("agent_id") or "MCP 智能体")[:80]
        out.append({
            "id": "mcp:" + cfg["agent_id"], "kind": "mcp", "name": name, "available": True,
            "connected": True, "badge": "自动调用",
            "description": str(cfg.get("description") or "由归墟后台调用已配置的 MCP 智能体；结果会自动保存为待核验知识。")[:240],
            "task_type": task_type,
        })
    return out


def save_library(gw):
    """外部协助的默认归档位置：优先当前通用库，否则第一个通用库。"""
    libs = [lib for lib in gw.core.libraries()
            if isinstance(lib, dict) and lib.get("library_id") in _standard_libraries(gw)]
    if not libs:
        return None
    cur = gw.core.current_library()
    picked = next((lib for lib in libs if lib.get("library_id") == cur), libs[0])
    return {"id": picked["library_id"], "name": picked.get("name") or picked["library_id"]}


def dispatch(gw, payload):
    if not isinstance(payload, dict):
        _bad("请求体必须是对象")
    if set(payload) - {"engine_id", "prompt", "idempotency_key"}:
        _bad("包含不支持的字段")
    engine_id = payload.get("engine_id")
    if not isinstance(engine_id, str):
        _bad("请选择一个协助引擎")
    if engine_id == "workbuddy":
        raise MCPError("relay_required", "WorkBuddy 桌面版需在本机接力：请用页面上的「发送给 WorkBuddy」并带回回答", 400)
    if not engine_id.startswith("mcp:") or len(engine_id) > 100:
        raise MCPError("engine_not_found", "该协助引擎不存在或已停用", 404)
    aid = engine_id[4:]
    prompt = _text(payload.get("prompt"), "prompt", 1, 8000).strip()
    if not prompt:
        _bad("输入内容不能为空白")
    key = _text(payload.get("idempotency_key"), "idempotency_key", 8, 128).strip()
    cfg_row = gw.store.one("SELECT config_json FROM agents WHERE agent_id=? AND enabled=1", (aid,))
    cfg = json_load(cfg_row.get("config_json"), {}) if cfg_row else {}
    if not cfg or not cfg.get("enabled"):
        raise MCPError("engine_not_found", "该协助引擎不存在或已停用", 404)
    task_type = _default_task_type(cfg)
    if not task_type:
        raise MCPError("engine_unavailable", "该智能体没有可用的任务类型", 409)
    profile = _assist_profile(gw)
    result = gw.dispatch_agent_task(profile, {
        "idempotency_key": key, "agent_id": aid, "task_type": task_type,
        "objective": prompt, "input_item_ids": [], "parameters": {},
    })
    data = result["data"]
    fresh = gw.store.one("SELECT * FROM agent_tasks WHERE id=? AND profile_id=?", (data["task_id"], ASSIST_PROFILE_ID))
    if not fresh:
        raise MCPError("internal_error", "协助任务已提交但读取失败，请刷新后重试", 500)
    out = _project(gw, fresh)
    out["duplicate"] = bool((result.get("meta") or {}).get("duplicate"))
    return out


def _project(gw, row):
    data = _task_data(row)
    data["engine_id"] = "mcp:" + data.pop("agent_id")
    data["kind"] = "mcp"
    data["terminal"] = data["status"] in _TERMINAL
    if data["status"] in _TERMINAL and data["status"] != "ingested":
        # WorkBuddy 之外的错误允许页面原样解释；只提供稳定业务字段，不泄露堆栈。
        data.setdefault("error", None)
    rr = gw.store.one("SELECT result_json FROM agent_results WHERE task_id=?", (row["id"],))
    if rr:
        result = json_load(rr.get("result_json"), {}) or {}
        if isinstance(result.get("content"), str):
            data["reply"] = result["content"]
        if isinstance(result.get("title"), str):
            data["reply_title"] = result["title"]
    ids = data.get("result_item_ids") or []
    if ids:
        try:
            it = gw.core.get_item(ids[0])
            data["item"] = {k: it.get(k) for k in ("id", "title", "version", "library_id", "library_name", "category")}
        except Exception:
            data["item"] = {"id": ids[0]}
    return data


def task(gw, task_id):
    if not isinstance(task_id, str) or not task_id.startswith("agt_") or len(task_id) > 80:
        raise MCPError("task_not_found", "协助任务不存在", 404)
    row = gw.store.one("SELECT * FROM agent_tasks WHERE id=? AND profile_id=?", (task_id, ASSIST_PROFILE_ID))
    if not row:
        raise MCPError("task_not_found", "协助任务不存在", 404)
    return _project(gw, row)


def cancel(gw, task_id):
    profile = _assist_profile(gw)
    result = gw.cancel_agent_task(profile, {"task_id": task_id})
    return result["data"]


def _relay_title(prompt):
    one = _TITLE_STRIP.sub(" ", prompt).strip()
    one = " ".join(one.split()) or "与外部助手的对话"
    return ("【外部协助】" + one)[:120]


def save_relay(gw, payload):
    """人工带回的 WorkBuddy 回复：不联网、不冒充自动回传，按幂等键存为内部待核验条目。"""
    if not isinstance(payload, dict):
        _bad("请求体必须是对象")
    if set(payload) - {"prompt", "reply", "library_id", "idempotency_key"}:
        _bad("包含不支持的字段")
    prompt = _text(payload.get("prompt"), "prompt", 1, 8000).strip()
    reply = _text(payload.get("reply"), "reply", 1, 200000).strip()
    if not prompt or not reply:
        _bad("任务和回答都不能为空")
    lib = payload.get("library_id")
    if lib is not None and not isinstance(lib, str):
        _bad("library_id 必须是字符串")
    key = _text(payload.get("idempotency_key"), "idempotency_key", 8, 128).strip()
    profile = _assist_profile(gw)
    content = reply + "\n\n---\n\n## 原始任务\n\n" + prompt
    if len(content) > 500000:
        raise MCPError("content_too_large", "回答与任务合计过长，请精简后重试", 413)
    args = {
        "idempotency_key": key, "title": _relay_title(prompt), "content": content,
        "library_id": lib or gw.core.current_library(), "category": "外部协助", "topic": "待归类",
        "tags": ["外部协助", "WorkBuddy", "待核验"],
    }
    result = gw.create_knowledge(profile, args)
    data = result["data"]
    item = dict(data["item"]) if isinstance(data.get("item"), dict) else dict(data)
    out = {k: item.get(k) for k in ("id", "title", "version", "library_id", "library_name", "category", "security_level") if k in item}
    if (result.get("meta") or {}).get("duplicate"):
        out["duplicate"] = True
    return out
