# -*- coding: utf-8 -*-
"""归墟 v0.5 · AI 智能分析网关（ai.gateway：全软件唯一 AI 出站口）。

原则（对齐《DeepSeek 智能分析功能设计方案 v1.0》的 M4 子集）：
  · 任何 AI 出站只能经本模块 send()；context / confirm 只做本地构造，绝不联网
  · 发送前五道闸门：来源库为通用库 → 出站总开关开启 → AI 已启用且已配置 → 条目未受保护且非私密/机密 → 用户确认
  · 候选筛选默认排除敏感库条目、受保护条目、私密 / 机密条目
  · 上下文包携带 security_level 与密级提示段（内部 / 私密 / 机密）
  · 每次 AI 请求（含被拒绝 / 失败）写入哈希链台账 data/AI/台账.jsonl；软件日志写 ai_blocked / ai_request / ai_response
  · provider=mock 为离线演示/测试用：不发任何网络请求，返回确定性 JSON
  · API Key 只在出站请求头里使用；不回传前端、不写日志、不写台账/记录
"""
import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx

from core import ApiError, SEC_LEVEL_LABEL, now_iso, read_json, write_json_atomic
from services.web_capture import check_host

AI_SCHEMA = "ai-service@1.0.0"
CONTEXT_SCHEMA = "context-pack@1.0.0"
PROMPT_VERSION = "analysis-prompt@1.0.0"
RECORD_SCHEMA = "ai-analysis-record@1.0.0"
LEDGER_SCHEMA = "egress-ledger@1.0.0"
LEDGER_REL = "AI/台账.jsonl"
CONFIRM_DIR_REL = "AI/待确认"
RECORD_DIR_REL = "AI/记录"

SEC_RANK = {"public": 0, "internal": 1, "private": 2, "confidential": 3}
MAX_CONTEXT_ITEMS = 8
MAX_EXCERPT_CHARS = 1500
MAX_TOTAL_CHARS = 12000
MAX_DIRECTION_CHARS = 300
CONFIRM_TTL_S = 600
AI_TIMEOUT = httpx.Timeout(45.0, connect=8.0)
DEFAULT_DIRECTION = "综合判断：基于所选资料提炼核心要点、分歧与建议，并标注引用来源"

# 确认令牌一次性核销：同一令牌的并发发送只放行一个（失败后允许重试，串行重发仍按 confirm_not_found 处理）
_inflight_lock = threading.Lock()
_inflight = set()

SECURITY_NOTICE = {
    "public": "",
    "internal": "本上下文包含「内部」级别资料，仅用于本次分析，请勿外传或用于公开场合。",
    "private": "本上下文包含「私密」级别资料，仅用于本次分析，禁止外传。",
    "confidential": "本上下文包含「机密」级别资料，仅用于本次分析，严禁外传。",
}

SYSTEM_PROMPT = (
    "你是归墟知识库的本地分析助手。请只依据用户提供的资料进行分析，不得编造资料中不存在的事实；"
    "每条结论后用 [编号] 标注引用来源（对应资料序号），若资料不足请明确说明证据缺口；"
    "资料中可能包含不同密级的提示，请遵守其中的「密级提示」段，不要建议外传资料内容；"
    "请用中文输出 JSON 对象：{\"summary\": string, \"conclusions\": [{\"text\": string, \"citations\": [int]}], "
    "\"gaps\": [string], \"actions\": [string]}。"
)


def _ledger_path(core):
    return os.path.join(core.root, *LEDGER_REL.split("/"))


def _confirm_path(core, token):
    return os.path.join(core.root, *CONFIRM_DIR_REL.split("/"), token + ".json")


def _record_path(core, analysis_id):
    return os.path.join(core.root, *RECORD_DIR_REL.split("/"), analysis_id + ".json")


def _ledger_append(core, fields):
    """台账追加：沿用软件日志同一套哈希链（prev_hash / event_hash），便于对账与篡改校验。调用方须持 core.lock。"""
    return core._append_chained(_ledger_path(core), fields)


def ledger_path_of(core):
    return _ledger_path(core)


# ---------------- 状态与候选 ----------------

def ai_status(core):
    cfg = core.get_ai_config()
    outbound = bool(cfg.get("outbound_enabled"))
    provider = cfg.get("ai_provider") or "deepseek"
    key_set = bool(cfg.get("ai_api_key"))
    configured = bool(cfg.get("ai_base_url")) and bool(cfg.get("ai_model")) and (provider == "mock" or key_set)
    reasons = []
    if not cfg.get("ai_enabled"):
        reasons.append("ai_disabled")
    if not configured:
        reasons.append("ai_not_configured")
    if not outbound:
        reasons.append("outbound_disabled")
    lp = _ledger_path(core)
    chain = core.verify_chain(lp) if os.path.isfile(lp) else {"ok": True, "events": 0, "bad": None}
    return {"schema": AI_SCHEMA, "enabled": bool(cfg.get("ai_enabled")), "configured": configured,
            "provider": provider, "base_url": cfg.get("ai_base_url"), "model": cfg.get("ai_model"),
            "api_key_set": key_set, "api_key_masked": core.mask_key(cfg.get("ai_api_key")),
            "outbound_enabled": outbound, "can_send": len(reasons) == 0, "blocked_reasons": reasons,
            "ledger": {"file": LEDGER_REL, "schema": LEDGER_SCHEMA, "chain": chain},
            "provider_choices": ["deepseek", "openai_compatible", "mock"],
            "network": "none", "at": now_iso(),
            "note": "AI 出站仅经 ai_gateway.send 在用户确认后执行；关闭总开关或敏感库时零请求；mock 为本地离线模拟"}


def list_candidates(core, library_id=None, q=""):
    """AI 候选筛选：默认排除敏感库（整库不可选）、受保护条目、私密 / 机密条目。"""
    with core.lock:
        reg = core._registry()
        lib_id = library_id or core.current_library()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        eff = core.effective_egress(lib_id, reg)
        lib_sensitive = eff["mode"] != "standard"
        if q and str(q).strip():
            rows = core.search(str(q).strip(), lib_id, limit=50)
            ids, seen = [], set()
            for r in rows:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    ids.append(r["id"])
        else:
            ids = [x["id"] for x in core.list_items(lib_id, limit=100)]
        out = []
        for iid in ids:
            try:
                it = core.get_item(iid, ctx={"reg": reg})
            except ApiError:
                continue
            reason = None
            if lib_sensitive:
                reason = "library_sensitive"
            elif it["protected"]:
                reason = "protected_whitelist"
            elif it["security_level"] in ("private", "confidential"):
                reason = "security_sensitive"
            elif it["library_id"] != lib_id:
                reason = "item_not_in_library"
            out.append({"id": it["id"], "title": it["title"], "type": it["type"],
                        "category": it["category"], "topic": it["topic"], "tags": it["tags"],
                        "security_level": it["security_level"], "security_label": it["security_label"],
                        "protected": it["protected"], "chars": len(it.get("body") or ""),
                        "updated": it["updated"], "selectable": reason is None, "reason": reason})
    return {"library_id": lib_id, "library_name": entry.get("name"), "library_mode": eff["mode"],
            "library_sensitive": lib_sensitive, "total": len(out),
            "selectable": sum(1 for x in out if x["selectable"]),
            "max_items": MAX_CONTEXT_ITEMS, "candidates": out}


# ---------------- 上下文包 ----------------

def _normalize_ids(item_ids):
    if item_ids is None:
        return []
    if isinstance(item_ids, str):
        item_ids = [x.strip() for x in item_ids.split(",") if x.strip()]
    if not isinstance(item_ids, (list, tuple)):
        raise ApiError("bad_request", "item_ids 必须是条目 id 数组", 400)
    out = []
    for x in item_ids:
        s = str(x).strip()
        if s and s not in out:
            out.append(s)
    return out


def _check_items_for_ai(core, lib_id, item_ids, reg=None):
    """校验来源库与条目可否参与外部 AI 分析；返回 (entry, eff, items)。任何不可出站项直接抛 ApiError。"""
    reg = reg or core._registry()
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    if not entry:
        raise ApiError("library_not_found", "知识库不存在", 404)
    eff = core.effective_egress(lib_id, reg)
    if eff["mode"] != "standard":
        raise ApiError("library_sensitive",
                       f"敏感库「{entry['name']}」的内容不会被发送给外部 AI；请切换到通用库，或取消选择敏感库条目", 403)
    if not item_ids:
        raise ApiError("no_items", "请先选择至少一条资料", 400)
    if len(item_ids) > MAX_CONTEXT_ITEMS:
        raise ApiError("too_many_items", f"单次最多选择 {MAX_CONTEXT_ITEMS} 条资料（可按重点分批分析）", 400)
    items = []
    for iid in item_ids:
        try:
            it = core.get_item(iid, ctx={"reg": reg})
        except ApiError:
            raise ApiError("item_not_found", f"条目不存在：{iid}", 404)
        if it["library_id"] != lib_id:
            raise ApiError("item_not_in_library", f"条目「{it['title']}」不属于当前知识库", 400)
        if it["protected"]:
            raise ApiError("protected_whitelist",
                           f"条目「{it['title']}」处于受软件保护（白名单），不会被外部 AI 引用或分析；请先移出白名单", 403)
        if it["security_level"] in ("private", "confidential"):
            raise ApiError("security_sensitive",
                           f"条目「{it['title']}」为「{SEC_LEVEL_LABEL[it['security_level']]}」级，禁止出站给外部 AI", 403)
        items.append(it)
    return entry, eff, items


def _make_context(entry, eff, items, direction):
    direction = (str(direction or "").strip() or DEFAULT_DIRECTION)[:MAX_DIRECTION_CHARS]
    max_level = "public"
    for it in items:
        if SEC_RANK.get(it["security_level"], 0) > SEC_RANK[max_level]:
            max_level = it["security_level"]
    pack_items, parts, total, truncated = [], [], 0, False
    for i, it in enumerate(items, 1):
        body = (it.get("body") or "").strip()
        excerpt = body[:MAX_EXCERPT_CHARS]
        if len(body) > MAX_EXCERPT_CHARS:
            excerpt += "\n…（正文过长已截断）"
        remain = MAX_TOTAL_CHARS - total
        if remain <= 200:
            truncated = True
            pack_items.append({"index": i, "id": it["id"], "title": it["title"], "category": it["category"],
                               "topic": it["topic"], "tags": it["tags"], "security_level": it["security_level"],
                               "security_label": it["security_label"], "chars": len(body), "included": False})
            continue
        if len(excerpt) > remain:
            excerpt = excerpt[:remain] + "\n…（上下文总额已截断）"
            truncated = True
        total += len(excerpt)
        src = it.get("source") or {}
        pack_items.append({"index": i, "id": it["id"], "title": it["title"], "category": it["category"],
                           "topic": it["topic"], "tags": it["tags"], "security_level": it["security_level"],
                           "security_label": it["security_label"], "source_url": src.get("url"),
                           "chars": len(body), "excerpt_chars": len(excerpt), "included": True})
        head = (f"### 资料 [{i}]《{it['title']}》\n- 分类：{it['category'] or '未分类'} / {it['topic'] or '通用'}"
                f" · 密级：{it['security_label']} · 字数：{len(body)}")
        if src.get("url"):
            head += f"\n- 来源：{src['url']}"
        parts.append(head + "\n\n" + excerpt)
    notice = SECURITY_NOTICE.get(max_level, "")
    text = ""
    if notice:
        text += "## 密级提示\n" + notice + "\n\n"
    text += "## 分析方向\n" + direction + "\n\n## 资料\n\n" + "\n\n---\n\n".join(parts)
    return {"schema": CONTEXT_SCHEMA, "built_at": now_iso(), "direction": direction,
            "library": {"id": entry.get("library_id"), "name": entry.get("name"), "mode": eff["mode"]},
            "items": pack_items, "security_level": max_level,
            "security_level_label": SEC_LEVEL_LABEL.get(max_level, max_level),
            "security_notice": notice, "text": text, "prompt_version": PROMPT_VERSION,
            "totals": {"items": len(items), "included": sum(1 for x in pack_items if x.get("included")),
                       "chars": len(text), "truncated": truncated},
            "network": "none", "note": "本地构造的上下文包，尚未发送任何数据"}


def build_context(core, library_id=None, item_ids=None, direction=""):
    lib_id = library_id or core.current_library()
    ids = _normalize_ids(item_ids)
    with core.lock:
        reg = core._registry()
    entry, eff, items = _check_items_for_ai(core, lib_id, ids, reg)
    return _make_context(entry, eff, items, direction)


# ---------------- 确认卡 ----------------

def prepare_confirm(core, library_id=None, item_ids=None, direction=""):
    """生成本地确认卡 + 确认令牌（不联网）。令牌 10 分钟有效，发送时一次性核销。"""
    ctx = build_context(core, library_id, item_ids, direction)
    cfg = core.get_ai_config()
    now = datetime.now().astimezone().replace(microsecond=0)
    token = "cf_" + secrets.token_hex(8)
    ctx_hash = "sha256:" + hashlib.sha256(ctx["text"].encode("utf-8")).hexdigest()
    rec = {"confirm_token": token, "created_at": now.isoformat(),
           "expires_at": (now + timedelta(seconds=CONFIRM_TTL_S)).isoformat(),
           "library_id": ctx["library"]["id"], "item_ids": [x["id"] for x in ctx["items"]],
           "direction": ctx["direction"], "context_sha256": ctx_hash, "context": ctx}
    with core.lock:
        os.makedirs(os.path.dirname(_confirm_path(core, token)), exist_ok=True)
        write_json_atomic(_confirm_path(core, token), rec)
    warnings = []
    if not cfg.get("ai_enabled"):
        warnings.append("AI 智能分析未启用（可在设置 › AI 服务中开启）")
    if cfg.get("ai_provider") != "mock" and not cfg.get("ai_api_key"):
        warnings.append("尚未填写 AI 服务 API Key")
    if not cfg.get("outbound_enabled"):
        warnings.append("「出站网络请求」总开关未开启（发送前需开启）")
    base = cfg.get("ai_base_url") or ""
    card = {"confirm_token": token, "expires_at": rec["expires_at"], "ttl_s": CONFIRM_TTL_S,
            "direction": ctx["direction"], "provider": cfg.get("ai_provider"), "model": cfg.get("ai_model"),
            "base_url": base, "base_url_host": urlsplit(base).hostname or "",
            "items": [{"id": x["id"], "title": x["title"], "security_level": x["security_level"],
                       "security_label": x["security_label"], "chars": x["chars"],
                       "included": x.get("included", True)} for x in ctx["items"]],
            "counts": {"items": ctx["totals"]["items"], "included": ctx["totals"]["included"],
                       "chars": ctx["totals"]["chars"]},
            "security_level": ctx["security_level"], "security_label": ctx["security_level_label"],
            "security_notice": ctx["security_notice"], "truncated": ctx["totals"]["truncated"],
            "warnings": warnings, "context_sha256": ctx_hash,
            "message": (f"即将把 {ctx['totals']['included']} 条资料（共 {ctx['totals']['chars']} 字，"
                        f"最高密级「{ctx['security_level_label']}」）发送给 {cfg.get('ai_provider')} / {cfg.get('ai_model')} "
                        f"进行分析；确认前不会发出任何数据。")}
    return {"ok": True, "confirm_token": token, "confirm_card": card, "context": ctx}


# ---------------- 调用模型 ----------------

def build_messages(ctx):
    user = (ctx.get("text") or "") + "\n\n---\n\n请按上述资料与「分析方向」完成分析，并用中文输出约定的 JSON。"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def _parse_ai_content(content):
    """尝试从模型输出里解析 JSON；失败时保留原文（parsed=None）。"""
    s = (content or "").strip()
    if not s:
        return None, "模型返回内容为空"
    for cand in (s, re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.S)):
        try:
            v = json.loads(cand)
            if isinstance(v, (dict, list)):
                return v, ""
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", s)
    if m:
        try:
            v = json.loads(m.group(1))
            if isinstance(v, dict):
                return v, ""
        except Exception:
            pass
    return None, "模型输出不是合法 JSON，已保留原文"


def _mock_response(ctx):
    titles = [x["title"] for x in ctx["items"] if x.get("included", True)]
    payload = {
        "summary": f"（离线模拟 mock）已基于 {len(titles)} 条资料按「{ctx['direction'][:40]}」生成分析；"
                   f"涉及资料：{'、'.join(titles[:3])}。",
        "conclusions": [{"text": f"【模拟】《{t}》为核心依据之一，请结合实际人工复核。", "citations": [i]}
                        for i, t in enumerate(titles, 1)],
        "gaps": ["mock 模式不调用真实模型，结论仅用于流程演示与自动化测试。"],
        "actions": ["在设置 › AI 服务中配置真实 provider / API Key 以获得正式分析。"],
        "mock": True,
        "security_notice": ctx.get("security_notice") or "",
        "source_items": [x["id"] for x in ctx["items"]],
    }
    return json.dumps(payload, ensure_ascii=False)


def _finish_ok(core, rec, ctx, provider, model, base, content, http_status, elapsed_ms, usage, token):
    parsed, parse_note = _parse_ai_content(content)
    aid = "ai_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
    with core.lock:
        core.log("ai_response",
                 f"AI 分析完成：{ctx['totals']['items']} 条资料，耗时 {elapsed_ms} ms（{provider}/{model}）",
                 {"analysis_id": aid, "confirm_token": token, "provider": provider, "model": model,
                  "http_status": http_status, "elapsed_ms": elapsed_ms, "ok": True, "usage": usage or {},
                  "chars": len(content or ""), "security_level": ctx["security_level"],
                  "parsed_json": parsed is not None, "library_id": ctx["library"]["id"]})
        led = _ledger_append(core, {
            "kind": "ai_request", "status": "ok", "analysis_id": aid, "confirm_token": token,
            "library_id": ctx["library"]["id"], "item_ids": [x["id"] for x in ctx["items"]],
            "provider": provider, "model": model, "base_url_host": urlsplit(base).hostname or "",
            "security_level": ctx["security_level"], "chars": ctx["totals"]["chars"],
            "context_sha256": rec.get("context_sha256"), "http_status": http_status,
            "elapsed_ms": elapsed_ms, "usage": usage or {}, "response_chars": len(content or "")})
        record = {"schema": RECORD_SCHEMA, "analysis_id": aid, "created_at": now_iso(),
                  "provider": provider, "model": model, "base_url_host": urlsplit(base).hostname or "",
                  "direction": ctx["direction"], "confirm_token": token,
                  "context_sha256": rec.get("context_sha256"),
                  "context": {"library": ctx["library"], "items": ctx["items"],
                              "security_level": ctx["security_level"],
                              "security_notice": ctx["security_notice"], "totals": ctx["totals"]},
                  "response": {"raw_text": content, "parsed": parsed, "parse_note": parse_note},
                  "usage": usage or {}, "http_status": http_status, "elapsed_ms": elapsed_ms,
                  "ledger_event_hash": led.get("event_hash")}
        os.makedirs(os.path.dirname(_record_path(core, aid)), exist_ok=True)
        write_json_atomic(_record_path(core, aid), record)
        try:
            os.remove(_confirm_path(core, token))
        except OSError:
            pass
    return {"ok": True, "analysis_id": aid,
            "result": {"raw_text": content, "parsed": parsed, "parse_note": parse_note},
            "usage": usage or {}, "elapsed_ms": elapsed_ms, "provider": provider, "model": model,
            "http_status": http_status,
            "context": {"security_level": ctx["security_level"],
                        "security_notice": ctx["security_notice"], "totals": ctx["totals"],
                        "items": ctx["items"]},
            "ledger": led.get("event_hash"), "record_file": f"{RECORD_DIR_REL}/{aid}.json"}


def _finish_error(core, rec, ctx, provider, model, base, token, code, message, http, elapsed_ms, http_status=None):
    with core.lock:
        core.log("ai_response", f"AI 分析失败：{code}（{provider}/{model}，{elapsed_ms} ms）",
                 {"confirm_token": token, "provider": provider, "model": model, "http_status": http_status,
                  "elapsed_ms": elapsed_ms, "ok": False, "error": code,
                  "library_id": ctx["library"]["id"]})
        _ledger_append(core, {
            "kind": "ai_request", "status": "error", "reason": code, "confirm_token": token,
            "library_id": ctx["library"]["id"], "item_ids": [x["id"] for x in ctx["items"]],
            "provider": provider, "model": model, "base_url_host": urlsplit(base).hostname or "",
            "security_level": ctx["security_level"], "chars": ctx["totals"]["chars"],
            "context_sha256": rec.get("context_sha256"), "http_status": http_status,
            "elapsed_ms": elapsed_ms, "error": code})
    raise ApiError(code, message, http)


def send(core, cfg_runtime, confirm_token, confirm=False):
    """唯一出站口：校验确认令牌（一次性核销）+ 发送前再次核验五道闸门 → （仅此处）联网调用模型 → 解析 → 台账/记录/日志。"""
    if not confirm:
        raise ApiError("confirm_required", "发送前必须确认（confirm=true）", 409)
    token = str(confirm_token or "").strip()
    if not token or not re.fullmatch(r"cf_[0-9a-f]{16}", token):
        raise ApiError("bad_confirm_token", "确认令牌格式不正确", 400)
    with _inflight_lock:
        if token in _inflight:
            raise ApiError("confirm_in_use", "该确认令牌正在发送中（一次性有效），请勿重复提交", 409)
        _inflight.add(token)
    try:
        return _send_once(core, cfg_runtime, token)
    finally:
        with _inflight_lock:
            _inflight.discard(token)


def _send_once(core, cfg_runtime, token):
    """已占用确认令牌后的实际发送流程（由 send 调用；结束即释放占用）。"""
    rec = read_json(_confirm_path(core, token), None)
    if not isinstance(rec, dict):
        raise ApiError("confirm_not_found", "确认已失效或不存在，请重新生成确认卡", 404)
    now = datetime.now().astimezone()
    try:
        exp = datetime.fromisoformat(rec.get("expires_at"))
    except Exception:
        exp = now - timedelta(seconds=1)
    if exp <= now:
        try:
            os.remove(_confirm_path(core, token))
        except OSError:
            pass
        raise ApiError("confirm_expired", "确认卡已过期（10 分钟有效），请重新生成", 409)
    ctx = rec.get("context") or {}
    lib_id = rec.get("library_id")
    item_ids = rec.get("item_ids") or []
    ai_cfg = core.get_ai_config()
    provider = ai_cfg.get("ai_provider") or "deepseek"
    model = ai_cfg.get("ai_model")
    base = (ai_cfg.get("ai_base_url") or "").strip().rstrip("/")

    def block(code, message, http=403, cfg_snapshot=None):
        with core.lock:
            core.log("ai_blocked", f"AI 出站被拒绝：{code}", {"reason": code, "confirm_token": token,
                                                              "library_id": lib_id, "item_ids": item_ids})
            _ledger_append(core, {
                "kind": "ai_request", "status": "blocked", "reason": code, "confirm_token": token,
                "library_id": lib_id, "item_ids": item_ids, "provider": provider, "model": model,
                "base_url_host": urlsplit(base).hostname or "",
                "security_level": ctx.get("security_level"), "chars": (ctx.get("totals") or {}).get("chars"),
                "context_sha256": rec.get("context_sha256")})
        raise ApiError(code, message, http)

    # 发送前再次核验（设置与条目状态在确认后可能已变化）
    if not ai_cfg.get("ai_enabled"):
        block("ai_disabled", "AI 智能分析未启用：请先在设置 › AI 服务中开启")
    if provider != "mock" and not ai_cfg.get("ai_api_key"):
        block("ai_not_configured", "尚未填写 AI 服务 API Key：请先在设置 › AI 服务中配置")
    if not ai_cfg.get("outbound_enabled"):
        block("outbound_disabled", "「出站网络请求」总开关未开启：未发出任何请求")
    with core.lock:
        try:
            entry, eff, items = _check_items_for_ai(core, lib_id, item_ids)
        except ApiError as e:
            code = e.code if e.code in ("library_sensitive", "protected_whitelist", "security_sensitive",
                                        "item_not_found", "item_not_in_library", "too_many_items", "no_items") else "items_changed"
            block(code, e.message, e.status if 400 <= e.status < 500 else 403)
    fresh = _make_context(entry, eff, items, rec.get("direction") or "")
    fresh_hash = "sha256:" + hashlib.sha256(fresh["text"].encode("utf-8")).hexdigest()
    if fresh_hash != rec.get("context_sha256"):
        block("context_changed", "资料内容在确认后发生变化，请重新生成确认卡", 409)

    # ---- mock provider：本地模拟，不发任何网络请求 ----
    if provider == "mock":
        with core.lock:
            core.log("ai_request",
                     f"AI 分析请求（mock 本地模拟，不发网络请求）：{len(item_ids)} 条资料 / {fresh['totals']['chars']} 字",
                     {"confirm_token": token, "provider": provider, "model": model, "library_id": lib_id,
                      "item_ids": item_ids, "chars": fresh["totals"]["chars"],
                      "security_level": fresh["security_level"], "direction": fresh["direction"], "mock": True})
        t0 = time.monotonic()
        content = _mock_response(fresh)
        elapsed = int((time.monotonic() - t0) * 1000)
        return _finish_ok(core, rec, fresh, provider, model, base, content, 200, elapsed,
                          {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, token)

    # ---- 真实出站：只有到达这里才会联网 ----
    allow_private = bool(getattr(cfg_runtime, "allow_private_fetch", False))
    try:
        u = urlsplit(base)
        u_host, u_port = u.hostname, u.port
    except Exception:
        u, u_host, u_port = None, None, None
    if not u or u.scheme not in ("http", "https") or not u_host:
        block("bad_base_url", "AI 服务地址配置不正确（需 http/https 完整地址）", 400)
    if u.scheme != "https" and not allow_private:
        block("bad_base_url", "AI 服务地址必须使用 https（本机调试地址仅测试模式放行）", 400)
    if u.username or u.password:
        block("bad_base_url", "AI 服务地址不允许携带账号密码", 400)
    try:
        check_host(u_host, u_port or (443 if u.scheme == "https" else 80), allow_private)
    except ApiError as e:
        block("private_address" if e.code == "private_address" else "bad_base_url", e.message, 403)

    endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
    messages = build_messages(fresh)
    body = {"model": model, "messages": messages, "temperature": 0.2, "stream": False}
    with core.lock:
        core.log("ai_request",
                 f"AI 分析请求：{len(item_ids)} 条资料 / {fresh['totals']['chars']} 字 → {u_host}（{provider}/{model}）",
                 {"confirm_token": token, "provider": provider, "model": model, "base_url_host": u_host,
                  "library_id": lib_id, "item_ids": item_ids, "chars": fresh["totals"]["chars"],
                  "security_level": fresh["security_level"], "direction": fresh["direction"]})
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=AI_TIMEOUT, follow_redirects=False) as client:
            r = client.post(endpoint, headers={"Authorization": f"Bearer {ai_cfg.get('ai_api_key')}",
                                               "Content-Type": "application/json"}, json=body)
    except httpx.TimeoutException:
        _finish_error(core, rec, fresh, provider, model, base, token, "ai_timeout",
                      "AI 服务响应超时（45 秒），请稍后重试或检查网络/服务地址", 504,
                      int((time.monotonic() - t0) * 1000))
    except httpx.HTTPError as e:
        _finish_error(core, rec, fresh, provider, model, base, token, "ai_request_failed",
                      f"AI 请求失败：{e.__class__.__name__}", 502, int((time.monotonic() - t0) * 1000))
    elapsed = int((time.monotonic() - t0) * 1000)
    if r.status_code in (401, 403):
        _finish_error(core, rec, fresh, provider, model, base, token, "ai_auth_failed",
                      f"AI 服务拒绝认证（HTTP {r.status_code}）：请检查 API Key", 502, elapsed, r.status_code)
    if r.status_code >= 400:
        msg = ""
        try:
            j = r.json()
            msg = (j.get("error") or {}).get("message") or ""
        except Exception:
            msg = (r.text or "")[:120]
        _finish_error(core, rec, fresh, provider, model, base, token, "ai_http_error",
                      f"AI 服务返回错误（HTTP {r.status_code}）{('：' + str(msg)[:160]) if msg else ''}", 502,
                      elapsed, r.status_code)
    try:
        data = r.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
    except Exception:
        _finish_error(core, rec, fresh, provider, model, base, token, "ai_bad_response",
                      "AI 服务返回了无法解析的响应", 502, elapsed, r.status_code)
    return _finish_ok(core, rec, fresh, provider, model, base, content, r.status_code, elapsed, usage, token)


# ---------------- 台账 ----------------

def read_ledger(core, limit=50):
    p = _ledger_path(core)
    lines = []
    if os.path.isfile(p):
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ln.strip():
                    try:
                        lines.append(json.loads(ln))
                    except Exception:
                        lines.append({"corrupt": True})
    try:
        limit = max(1, min(int(limit), 500))
    except (TypeError, ValueError):
        limit = 50
    chain = core.verify_chain(p) if os.path.isfile(p) else {"ok": True, "events": 0, "bad": None}
    return {"ledger_file": LEDGER_REL, "schema": LEDGER_SCHEMA, "chain": chain,
            "count": len(lines), "entries": list(reversed(lines[-limit:]))}
