# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""设置页 MCP 小白向导：只在本机归墟页面内管理 WorkBuddy 的 stdio 接入。

这里不保存明文令牌。只有用户点击连接时才随机生成 gxm_ Profile 凭据，并把它
直接写入 WorkBuddy 自己的 mcp.json；读取状态时绝不返回令牌或其他服务配置。
"""
from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

from .gateway import MCP_SCOPES, MCPError


PROFILE_NAME = "归墟设置 · WorkBuddy"
ENTRY_NAME = "guixu"
PRESETS = (
    {"id": "query", "label": "仅查询（最安全）", "scopes": ["knowledge.read"],
     "description": "只能搜索和阅读授权知识，不会新建或修改入库内容。"},
    {"id": "collect", "label": "查询 + 收集 AI 分析（推荐）", "scopes": ["knowledge.read", "analysis.ingest"],
     "description": "可搜索、阅读，并把 AI 分析作为待人工核验的新条目收集入库，不覆盖旧知识。"},
    {"id": "curate", "label": "查询 + 收集 + 整理知识",
     "scopes": ["knowledge.read", "analysis.ingest", "knowledge.write", "knowledge.archive"],
     "description": "另可新建、增补或替换正文，并软归档或恢复知识条目（保留历史版本）。"},
    {"id": "agent", "label": "全部能力（含智能体任务）", "scopes": list(MCP_SCOPES),
     "description": "在整理能力上，还可查看、派发和取消归墟已配置的智能体任务。"},
)
SECURITY_OPTIONS = (
    {"id": "public", "label": "仅公开级资料（更严格）"},
    {"id": "internal", "label": "公开 + 内部普通资料（推荐）"},
)


def _bad(message, code="invalid_argument"):
    raise MCPError(code, message, 400)


def _preset(preset_id):
    if not isinstance(preset_id, str):
        _bad("请选择允许 WorkBuddy 使用的功能范围")
    for item in PRESETS:
        if item["id"] == preset_id:
            return item
    _bad("功能范围选项无效，请从页面重新选择")


def workbuddy_path():
    """可在隔离测试用 GUIXU_WORKBUDDY_CONFIG 指向临时文件。"""
    override = os.environ.get("GUIXU_WORKBUDDY_CONFIG", "").strip()
    return Path(override).expanduser() if override else Path.home() / ".workbuddy" / "mcp.json"


def _read_config(path):
    """返回 (根对象, 原字节)；只解析，不修改。配置异常时不覆盖用户文件。"""
    if path.is_symlink():
        raise MCPError("workbuddy_config_unsafe", "WorkBuddy 配置文件是符号链接，为保护原文件未作修改", 409)
    if not path.exists():
        return {"mcpServers": {}}, None
    if not path.is_file():
        raise MCPError("workbuddy_config_invalid", "WorkBuddy 配置位置不是普通文件，未作修改", 409)
    try:
        if path.stat().st_size > 2_000_000:
            raise ValueError("too large")
        original = path.read_bytes()
        root = json.loads(original.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise MCPError("workbuddy_config_invalid", "WorkBuddy 配置文件不是可识别的 JSON，已保持原样；请先备份并检查该文件", 409)
    if not isinstance(root, dict):
        raise MCPError("workbuddy_config_invalid", "WorkBuddy 配置的顶层格式不支持，已保持原样", 409)
    servers = root.get("mcpServers")
    if servers is None:
        servers = root["mcpServers"] = {}
    if not isinstance(servers, dict):
        raise MCPError("workbuddy_config_invalid", "WorkBuddy 配置里的 mcpServers 格式不支持，已保持原样", 409)
    return root, original


def _backup(path, original):
    if original is None:
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(path.name + ".before-guixu-" + stamp)
    suffix = 1
    while backup.exists():
        backup = path.with_name(path.name + ".before-guixu-" + stamp + "-" + str(suffix))
        suffix += 1
    try:
        with open(backup, "xb") as fp:
            fp.write(original)
            fp.flush()
            os.fsync(fp.fileno())
        try:
            os.chmod(backup, stat.S_IMODE(path.stat().st_mode))
        except OSError:
            pass
    except OSError:
        raise MCPError("workbuddy_backup_failed", "无法备份 WorkBuddy 配置，为安全起见未作修改", 409)
    return str(backup)


def _write_config(path, root, original):
    """同目录临时文件 + fsync + 原子替换；保留原有其他服务与环境变量。"""
    backup = _backup(path, original)
    tmp = path.with_name("." + path.name + ".guixu-" + str(os.getpid()) + "-" + str(time.time_ns()) + ".tmp")
    try:
        data = (json.dumps(root, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with open(tmp, "xb") as fp:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        if original is not None:
            try:
                os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
            except OSError:
                pass
        os.replace(tmp, path)
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise MCPError("workbuddy_config_write_failed", "无法写入 WorkBuddy 配置，原配置保持不变；请检查文件是否被占用或有无写入权限", 409)
    return backup


def _bridge_layout():
    here = Path(__file__).resolve()
    return {
        "command": os.path.abspath(sys.executable),
        "args": ["-B", str(here.with_name("bridge.py"))],
        "cwd": str(here.parent.parent),
    }


def _same_path(left, right):
    try:
        return os.path.normcase(os.path.abspath(str(left))) == os.path.normcase(os.path.abspath(str(right)))
    except (TypeError, ValueError, OSError):
        return False


def _entry_matches(entry, base_url):
    layout = _bridge_layout()
    args = entry.get("args")
    env = entry.get("env")
    return (
        isinstance(entry, dict)
        and _same_path(entry.get("command"), layout["command"])
        and isinstance(args, list)
        and any(isinstance(x, str) and _same_path(x, layout["args"][1]) for x in args)
        and _same_path(entry.get("cwd"), layout["cwd"])
        and isinstance(env, dict)
        and env.get("GUIXU_MCP_URL") == base_url.rstrip("/")
        and isinstance(env.get("GUIXU_MCP_TOKEN"), str)
    )


def workbuddy_state(gw, path=None, base_url=None):
    """给设置页的非敏感摘要：不返回令牌、其他服务条目或环境变量内容。"""
    path = Path(path) if path is not None else workbuddy_path()
    out = {"available": path.parent.is_dir(), "config_exists": path.is_file(), "path": str(path),
           "entry_name": ENTRY_NAME, "state": "not_detected", "connected": False, "needs_repair": False,
           "configured": False, "profile": None,
           "message": "未检测到 WorkBuddy 配置目录"}
    if not path.parent.is_dir():
        return out
    try:
        root, _ = _read_config(path)
    except MCPError as exc:
        out.update(state="error", message=exc.message)
        return out
    entry = root["mcpServers"].get(ENTRY_NAME)
    if entry is None:
        out.update(state="not_connected", message="还没有连接，选择下方参数后点一次「连接 WorkBuddy」即可")
        return out
    out["configured"] = True
    env = entry.get("env") if isinstance(entry, dict) else None
    token = env.get("GUIXU_MCP_TOKEN") if isinstance(env, dict) else ""
    try:
        profile = gw.authenticate(token)
    except MCPError:
        profile = None
    if profile is not None:
        public = gw._profile_public(profile)
        out["profile"] = public
        if _entry_matches(entry, base_url or ""):
            out.update(state="connected", connected=True, message="已连接归墟。请从任务栏托盘彻底退出并重新打开 WorkBuddy，再新建对话。")
        else:
            out.update(state="needs_repair", needs_repair=True, message="发现旧的连接配置，点「更新连接」即可自动修复")
    else:
        out.update(state="needs_repair", needs_repair=True, message="连接凭据已失效或被撤销，点「重新连接」即可恢复正常")
    return out


def _normalize_connect_payload(gw, payload):
    if not isinstance(payload, dict):
        _bad("请求内容必须是对象")
    if set(payload) - {"preset", "library_ids", "max_security"}:
        _bad("包含不支持的选项，请从设置页重新选择")
    preset = _preset(payload.get("preset"))
    library_ids = payload.get("library_ids")
    if not isinstance(library_ids, list) or not library_ids or len(library_ids) > 50:
        _bad("请至少选择一个允许访问的知识库")
    if any(not isinstance(x, str) or not x for x in library_ids):
        _bad("知识库选项格式不正确")
    library_ids = list(dict.fromkeys(library_ids))
    libraries = {e["library_id"]: e for e in gw.core.libraries()}
    for library_id in library_ids:
        if library_id not in libraries:
            _bad("所选知识库不存在，请刷新页面后重试")
        if gw.core.effective_egress(library_id).get("mode") != "standard":
            raise MCPError("library_not_allowed", "敏感知识库不通过此快捷设置授权，请改选通用知识库", 403)
    max_security = payload.get("max_security", "internal")
    if max_security not in ("public", "internal"):
        _bad("资料范围仅支持「仅公开级」或「公开 + 内部普通资料」")
    return preset, library_ids, max_security


def _active_auto_ids(gw):
    return [r["id"] for r in gw.store.query("SELECT id FROM profiles WHERE enabled=1 AND name=?", (PROFILE_NAME,))]


def _profile_from_token(gw, token):
    if not isinstance(token, str) or not token:
        return None
    try:
        return gw.authenticate(token)
    except MCPError:
        return None


def connect_workbuddy(gw, payload, base_url, path=None):
    """自动创建/轮换 Profile 并合并 WorkBuddy 配置；绝不返回明文令牌。"""
    preset, library_ids, max_security = _normalize_connect_payload(gw, payload)
    path = Path(path) if path is not None else workbuddy_path()
    if not path.parent.is_dir():
        raise MCPError("workbuddy_not_detected", "未检测到 WorkBuddy，请先安装并打开一次 WorkBuddy，再回到这里连接", 409)
    root, original = _read_config(path)
    old_entry = root["mcpServers"].get(ENTRY_NAME)
    if old_entry is not None and not isinstance(old_entry, dict):
        raise MCPError("workbuddy_config_invalid", "WorkBuddy 中已有的 guixu 项格式异常，为保护原配置未作修改", 409)
    old_entry = old_entry or {}
    old_env = old_entry.get("env") if isinstance(old_entry.get("env"), dict) else {}
    old_profile = _profile_from_token(gw, old_env.get("GUIXU_MCP_TOKEN"))
    minted = gw.admin_create_profile({
        "name": PROFILE_NAME, "scopes": list(preset["scopes"]), "library_ids": library_ids,
        "default_library_id": library_ids[0], "max_security": max_security, "rate_limit": 120,
    })
    new_id = minted["profile"]["id"]
    layout = _bridge_layout()
    env = dict(old_env)
    env.update({"GUIXU_MCP_URL": base_url.rstrip("/"), "GUIXU_MCP_TOKEN": minted["token"]})
    entry = dict(old_entry)
    entry.update(layout)
    entry["env"] = env
    if "disabled" in entry:
        entry["disabled"] = False
    if "enabled" in entry:
        entry["enabled"] = True
    root["mcpServers"][ENTRY_NAME] = entry
    try:
        backup = _write_config(path, root, original)
    except Exception:
        try:
            gw.admin_revoke_profile(new_id)
        except Exception:
            pass
        raise
    # 新配置写入成功后，才撤销旧 WorkBuddy 凭据与之前失败重试遗留的自动管理 Profile。
    old_ids = set(_active_auto_ids(gw))
    if old_profile is not None:
        old_ids.add(old_profile["id"])
    old_ids.discard(new_id)
    for profile_id in sorted(old_ids):
        try:
            gw.admin_revoke_profile(profile_id)
        except MCPError:
            pass
    state = workbuddy_state(gw, path, base_url)
    return {"connected": True, "message": "WorkBuddy 已连接。只关窗口不够：请从任务栏托盘彻底退出并重新打开 WorkBuddy，再新建对话。",
            "backup_created": bool(backup), "profile": minted["profile"], "workbuddy": state}


def disconnect_workbuddy(gw, base_url, path=None):
    """只移除 mcpServers.guixu 并撤销它使用的自动管理凭据，保留其他服务。"""
    path = Path(path) if path is not None else workbuddy_path()
    ids = set(_active_auto_ids(gw))
    config_changed = False
    old_profile = None
    if path.parent.is_dir():
        root, original = _read_config(path)
        entry = root["mcpServers"].get(ENTRY_NAME)
        if entry is not None:
            if not isinstance(entry, dict):
                raise MCPError("workbuddy_config_invalid", "WorkBuddy 中已有的 guixu 项格式异常，未修改配置", 409)
            env = entry.get("env") if isinstance(entry.get("env"), dict) else {}
            old_profile = _profile_from_token(gw, env.get("GUIXU_MCP_TOKEN"))
            root["mcpServers"].pop(ENTRY_NAME, None)
            _write_config(path, root, original)
            config_changed = True
    if old_profile is not None:
        ids.add(old_profile["id"])
    revoked = 0
    for profile_id in sorted(ids):
        try:
            gw.admin_revoke_profile(profile_id)
            revoked += 1
        except MCPError:
            pass
    state = workbuddy_state(gw, path, base_url)
    return {"connected": False, "changed": bool(config_changed or revoked), "revoked": revoked,
            "message": "已断开 WorkBuddy 并撤销归墟侧凭据；其他 MCP 服务未改动。",
            "workbuddy": state}


def revoke_profile(gw, profile_id):
    if not isinstance(profile_id, str) or not profile_id:
        _bad("缺少要撤销的 MCP 配置")
    row = gw.store.one("SELECT id,enabled FROM profiles WHERE id=?", (profile_id,))
    if not row:
        raise MCPError("not_found", "MCP 配置不存在", 404)
    if not row["enabled"]:
        return {"id": profile_id, "changed": False}
    gw.admin_revoke_profile(profile_id)
    return {"id": profile_id, "changed": True}
