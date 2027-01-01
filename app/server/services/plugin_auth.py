# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.9.0 · 浏览器插件配对与设备令牌（仅本机）。

为什么需要配对：归墟服务端只接受同源网页的写请求（Origin 校验）；浏览器扩展页面的
Origin 是 chrome-extension://<扩展ID>，与网页不同源，因此不能直接复用网页端会话。
方案：
  1. 用户在归墟网页端「设置 → 浏览器插件」点「生成配对码」→ 6 位数字，5 分钟有效、一次有效；
  2. 插件提交配对码 → 本服务签发长期设备令牌（只返回一次，插件存在 chrome.storage.local）；
  3. 插件之后用 X-Guixu-Token 请求头调用 /api/v1/plugin/*；服务端只保存令牌的 sha256 摘要；
  4. 用户可在网页端查看已配对设备并随时撤销（删除设备记录即失效）。

存储：`设置/插件令牌.json`（随备份一起备份；不含明文令牌）。配对码只存内存，不落盘。
"""
import hashlib
import os
import secrets
import threading
import time
from datetime import datetime, timedelta

from core import ApiError, now_iso, read_json, write_json_atomic

TOKENS_SCHEMA = "guixu.plugin.tokens/1.0"
TOKENS_FILE_NAME = "插件令牌.json"
PAIR_CODE_TTL = 300           # 配对码有效期 5 分钟
MAX_PAIR_ATTEMPTS = 5         # 同一配对码最多输错 5 次（之后作废，需重新生成）
MAX_DEVICES = 20
TOUCH_MIN_INTERVAL = 15.0     # last_seen_at 落盘节流（秒）
TOKEN_PREFIX = "gxp_"

_tokens_io_lock = threading.RLock()
_pair_lock = threading.RLock()
_pending = {"root": "", "code": "", "expires_ts": 0.0, "expires_at": "", "attempts": 0, "created_at": ""}


def tokens_path(core):
    return os.path.join(core.root, "设置", TOKENS_FILE_NAME)


def _default():
    return {"schema": TOKENS_SCHEMA, "updated_at": "", "devices": []}


def _load(core):
    data = read_json(tokens_path(core), None)
    if not isinstance(data, dict) or data.get("schema") != TOKENS_SCHEMA or not isinstance(data.get("devices"), list):
        return _default()
    rows = []
    for d in data["devices"]:
        if not isinstance(d, dict):
            continue
        if not (isinstance(d.get("device_id"), str) and isinstance(d.get("token_sha256"), str)):
            continue
        rows.append(d)
    return {"schema": TOKENS_SCHEMA, "updated_at": data.get("updated_at") or "", "devices": rows[:MAX_DEVICES]}


def _save(core, data):
    write_json_atomic(tokens_path(core), data)


def _hash_token(token):
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _public_device(d):
    return {
        "device_id": d.get("device_id"),
        "name": d.get("name") or "浏览器插件",
        "token_hint": d.get("token_hint") or "",
        "created_at": d.get("created_at") or "",
        "last_seen_at": d.get("last_seen_at") or "",
    }


def _norm_device_name(name):
    s = " ".join(str(name or "").replace("\r", " ").replace("\n", " ").split())
    return s[:40] or "浏览器插件"


# ---------------- 配对码（内存态，5 分钟、一次有效） ----------------

def generate_pair_code(core):
    """生成 6 位配对码（覆盖旧码；不落盘、不写日志明文）。"""
    code = f"{secrets.randbelow(1000000):06d}"
    now = time.time()
    exp = datetime.now().astimezone() + timedelta(seconds=PAIR_CODE_TTL)
    with _pair_lock:
        _pending.update({
            "root": core.root, "code": code, "expires_ts": now + PAIR_CODE_TTL,
            "expires_at": exp.replace(microsecond=0).isoformat(), "attempts": 0,
            "created_at": now_iso(),
        })
    with core.lock:
        core.log("plugin_pair_code", "生成浏览器插件配对码（6 位数字，5 分钟内有效，一次有效）",
                 {"ttl_s": PAIR_CODE_TTL, "expires_at": exp.replace(microsecond=0).isoformat()})
    return {"ok": True, "code": code, "ttl_s": PAIR_CODE_TTL,
            "expires_at": exp.replace(microsecond=0).isoformat()}


def pair_device(core, code, device_name=""):
    """用配对码换取长期设备令牌。成功返回 {token, device, ...}；配对码随即作废。"""
    c = "".join(str(code or "").split())
    if not c or len(c) != 6 or not c.isdigit():
        raise ApiError("pair_code_invalid", "配对码格式不正确（应为 6 位数字）", 400)
    now = time.time()
    with _pair_lock:
        if not _pending.get("code") or _pending.get("root") != core.root:
            raise ApiError("pair_code_invalid", "尚未生成配对码，或配对码已失效；请在归墟「设置 → 浏览器插件」重新生成", 400)
        if now > float(_pending.get("expires_ts") or 0):
            _pending.update({"code": "", "expires_ts": 0.0})
            raise ApiError("pair_code_expired", "配对码已过期（5 分钟有效）；请在归墟「设置 → 浏览器插件」重新生成", 400)
        if c != _pending["code"]:
            _pending["attempts"] = int(_pending.get("attempts") or 0) + 1
            left = MAX_PAIR_ATTEMPTS - _pending["attempts"]
            if left <= 0:
                _pending.update({"code": "", "expires_ts": 0.0})
                raise ApiError("pair_code_invalid", "配对码错误次数过多，已作废；请重新生成配对码", 400)
            raise ApiError("pair_code_invalid", f"配对码不正确（还可尝试 {left} 次）", 400)
        _pending.update({"code": "", "expires_ts": 0.0})   # 一次有效

    device_name_ = _norm_device_name(device_name)
    token = TOKEN_PREFIX + secrets.token_urlsafe(24)
    ts = now_iso()
    device = {
        "device_id": "dev_" + secrets.token_hex(4),
        "name": device_name_, "token_sha256": _hash_token(token),
        "token_hint": token[:8] + "…",
        "created_at": ts, "last_seen_at": ts, "_seen_ts": now,
    }
    with core.lock:
        with _tokens_io_lock:
            d = _load(core)
            if len(d["devices"]) >= MAX_DEVICES:
                # 超出上限：淘汰最久未使用的设备
                d["devices"].sort(key=lambda x: (x.get("last_seen_at") or x.get("created_at") or ""))
                d["devices"] = d["devices"][1:]
            # 同一 token_sha 不可能重复（随机），但同设备名允许多个（不同浏览器 Profile）
            d["devices"].append(device)
            d["updated_at"] = ts
            _save(core, d)
        core.log("plugin_pair", f"浏览器插件配对成功：{device_name_}",
                 {"device_id": device["device_id"], "device_name": device_name_,
                  "token_hint": device["token_hint"], "devices_count": len(d["devices"])})
    return {"ok": True, "token": token, "device": _public_device(device)}


def verify_token(core, token):
    """校验令牌：有效返回设备信息（不含摘要）；无效 / 已撤销返回 None。会节流更新 last_seen_at。"""
    t = str(token or "").strip()
    if not t or not t.startswith(TOKEN_PREFIX):
        return None
    digest = _hash_token(t)
    now = time.time()
    with core.lock:
        with _tokens_io_lock:
            d = _load(core)
            hit = next((x for x in d["devices"] if x.get("token_sha256") == digest), None)
            if hit is None:
                return None
            if now - float(hit.get("_seen_ts") or 0) >= TOUCH_MIN_INTERVAL:
                hit["last_seen_at"] = now_iso()
                hit["_seen_ts"] = now
                d["updated_at"] = hit["last_seen_at"]
                _save(core, d)
            return _public_device(hit)


def list_devices(core):
    """已配对设备列表（不含令牌摘要）。"""
    with core.lock:
        with _tokens_io_lock:
            d = _load(core)
            rows = [_public_device(x) for x in d["devices"]]
    rows.sort(key=lambda x: (x.get("created_at") or ""), reverse=True)
    return rows


def revoke_device(core, device_id):
    """撤销一个已配对设备（删除记录后其令牌立即失效）。"""
    did = str(device_id or "").strip()
    with core.lock:
        with _tokens_io_lock:
            d = _load(core)
            hit = next((x for x in d["devices"] if x.get("device_id") == did), None)
            if hit is None:
                raise ApiError("device_not_found", "已配对设备不存在（可能已撤销）", 404)
            d["devices"] = [x for x in d["devices"] if x.get("device_id") != did]
            d["updated_at"] = now_iso()
            _save(core, d)
        core.log("plugin_revoke", f"撤销浏览器插件配对：{hit.get('name') or did}",
                 {"device_id": did, "device_name": hit.get("name") or "", "devices_count": len(d["devices"])})
    return {"ok": True, "revoked": True, "device_id": did, "devices_count": len(d["devices"])}

