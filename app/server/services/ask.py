# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.24「问归墟」服务（B01）：本地检索 → 拼上下文 → 云端或本地模型作答 → 带引用回答 + 一键入库辅助。

流程：
  1) 本地检索：当前库（或指定条目）内做 TF-IDF 相似度 + 关键词命中的组合打分，取 Top 8 条摘录（不联网）
  2) 选引擎：auto（有可用云端 DeepSeek 就用，否则本机 Ollama）/ cloud / local
     · 云端引擎要求：AI 已启用、出站总开关开启、有密钥、当前库为通用库（敏感库不出网）
     · 私密 / 机密 / 受保护白名单条目不发送给云端模型（只在 withheld 里说明「命中了但因密级未外发」）
     · 本地 Ollama 走回环地址，可以使用全部命中条目
  3) 回答要求模型用 [1] [2] 标注引用；返回 citations 将编号映射回条目 id，前端可点引用跳回原条目
  4) 云端问答写入 AI 台账（哈希链）与软件日志；本地问答只写软件日志
  5) 配套两个动作：append_answer（追加到某条正文，复用 core.update_item 生成新版本）；存为新条目由前端复用 /capture/note
"""
import hashlib
import re
import time
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from core import ApiError, canon, now_iso
from services import ai_gateway as gw
from services import presentation as pres
from services import xiao_a as xa

MAX_QUESTION = 2000
TOP_K = 8
MAX_EXCERPT = 520
MAX_HISTORY_MSGS = 6
ASK_SYSTEM = (
    "你是「归墟」本地知识库的问答助手。请只依据用户提供的资料回答，不要编造资料里没有的事实；"
    "如果资料没有提到，就明确说「资料里没有提到」。回答用简体中文，条理清晰、简明扼要（尽量不超过 400 字）。"
    "引用资料时在句末用 [编号] 标注（对应【资料 编号】），例如 [1] 或 [1][3]。"
)
_NO_CTX_ANSWER = ("我在当前范围里没有检索到与这个问题相关的资料，所以没法依据库内内容回答。"
                  "可以换个说法、放宽检索范围，或者先导入 / 新建相关条目再问。")


# ---------------- 引擎可用性 ----------------

def availability(core, library_id=None):
    """回答引擎是否可用（只读配置，不发网络请求）。"""
    ai = core.get_ai_config()
    vc = core.get_vision_config()
    reg = core._registry()
    lib_id = library_id or reg.get("current_library_id")
    try:
        eff = core.effective_egress(lib_id, reg)
        mode = eff.get("mode")
    except Exception:  # noqa: BLE001
        mode = "standard"
    cloud_why = ""
    if not ai.get("ai_enabled"):
        cloud_why = "AI 服务未启用"
    elif not ai.get("outbound_enabled"):
        cloud_why = "出站网络请求总开关未开启"
    elif ai.get("ai_provider") not in ("deepseek", "openai_compatible"):
        cloud_why = "当前 AI 服务商不是云端文字模型（deepseek / openai_compatible）"
    elif not ai.get("ai_api_key"):
        cloud_why = "未填写 API 密钥"
    elif not str(ai.get("ai_base_url") or "").startswith(("http://", "https://")):
        cloud_why = "云端接口地址无效"
    elif mode != "standard":
        cloud_why = "当前知识库是敏感库（禁止出网）"
    cloud_ready = not cloud_why
    local_why = ""
    if not vc.get("vision_enabled"):
        local_why = "本机 Ollama 视觉模型未启用"
    elif not str(vc.get("vision_base_url") or "").startswith(("http://", "https://")):
        local_why = "本机 Ollama 地址无效"
    elif not str(vc.get("vision_model") or "").strip():
        local_why = "未选择本机模型"
    local_ready = not local_why
    return {
        "ok": True, "library_id": lib_id, "library_mode": mode,
        "cloud_ready": cloud_ready,
        "cloud_label": ("%s 文字模型 %s" % (ai.get("ai_provider"), ai.get("ai_model"))) if cloud_ready else "",
        "cloud_reason": cloud_why,
        "local_ready": local_ready,
        "local_label": ("Ollama 本地模型 %s" % vc.get("vision_model")) if local_ready else "",
        "local_reason": local_why,
        "default_engine": "cloud" if cloud_ready else ("local" if local_ready else ""),
        "hint": ("有可用回答引擎" if (cloud_ready or local_ready) else
                 "没有可用的回答引擎：请到设置启用 AI 服务（DeepSeek，需密钥与出站总开关），或启用本机 Ollama 模型；无密钥时建议改用本地模型"),
    }


def _pick_engine(core, lib_id, requested):
    req = str(requested or "auto").strip().lower()
    if req not in ("auto", "cloud", "local"):
        raise ApiError("bad_request", "engine 只能是 auto / cloud / local", 400)
    av = availability(core, lib_id)
    if req == "cloud":
        if not av["cloud_ready"]:
            raise ApiError("ask_cloud_unavailable", "云端回答引擎未就绪：" + av["cloud_reason"] + "；可改用本地模型（engine=local）", 409)
        return "cloud", av
    if req == "local":
        if not av["local_ready"]:
            raise ApiError("ask_local_unavailable", "本地回答引擎未就绪：" + av["local_reason"], 409)
        return "local", av
    if av["cloud_ready"]:
        return "cloud", av
    if av["local_ready"]:
        return "local", av
    raise ApiError("ask_no_engine",
                   "没有可用的回答引擎：云端不可用（" + av["cloud_reason"] + "），本地不可用（" + av["local_reason"] + "）。"
                   "请到设置启用 AI 服务（DeepSeek，需密钥与出站总开关），或启用本机 Ollama 模型；无密钥时建议改用本地模型", 409)


# ---------------- 本地检索 ----------------

def _clean_excerpt(body, terms):
    b = re.sub(r"<!--.*?-->", " ", body or "", flags=re.S)
    b = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", b)
    b = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", b)
    b = re.sub(r"[#>*`|_-]{2,}", " ", b)
    b = re.sub(r"\s+", " ", b).strip()
    low = b.lower()
    pos = -1
    for t in terms:
        i = low.find(t)
        if i >= 0 and (pos < 0 or i < pos):
            pos = i
    start = max(0, pos - 120) if pos >= 0 else 0
    ex = b[start:start + MAX_EXCERPT]
    if start > 0:
        ex = "…" + ex
    if start + MAX_EXCERPT < len(b):
        ex = ex + "…"
    return ex


def retrieve(core, lib_id, question, limit=TOP_K, item_ids=None):
    """本地检索：TF-IDF 相似度（复用相似推荐算法）+ 问题关键词命中加权；返回带摘录的候选条目。"""
    ctx = {"reg": core._registry()}
    docs = []
    if item_ids:
        for iid in item_ids:
            try:
                it = core.get_item(iid, ctx=ctx)
            except Exception:  # noqa: BLE001
                continue
            if it.get("library_id") == lib_id:
                docs.append(it)
    else:
        ids = [r[0] for r in core.db.execute(
            "SELECT id FROM docs WHERE library_id=? ORDER BY updated DESC LIMIT 800", (lib_id,)).fetchall()]
        for iid in ids:
            try:
                docs.append(core.get_item(iid, ctx=ctx))
            except Exception:  # noqa: BLE001
                continue
    if not docs:
        return []
    target = {"id": "__ask__", "title": question, "tags": [], "category": "", "topic": "", "body": ""}
    ranked = pres._tfidf_rank(target, docs)
    qterms = list(dict.fromkeys(pres._tokens(question)))[:24]
    scored = []
    for sim, it in ranked:
        title = (it.get("title") or "").lower()
        tags = " ".join(it.get("tags") or []).lower()
        cat = ((it.get("category") or "") + " " + (it.get("topic") or "")).lower()
        boost = 0.0
        for t in qterms:
            if t in title:
                boost += 0.12
            elif t in tags:
                boost += 0.06
            elif t in cat:
                boost += 0.03
        score = round(float(sim) + min(boost, 0.6), 4)
        if score <= 0.02 and not item_ids:
            continue
        if score <= 0 and item_ids:
            score = 0.01
        scored.append((score, it))
    scored.sort(key=lambda x: (-x[0], x[1].get("id") or ""))
    out = []
    for score, it in scored[:limit]:
        out.append({"item_id": it["id"], "title": it.get("title") or "", "category": it.get("category") or "",
                    "topic": it.get("topic") or "", "tags": it.get("tags") or [],
                    "security_level": it.get("security_level") or "public",
                    "protected": bool(it.get("protected")), "score": score,
                    "excerpt": _clean_excerpt(it.get("body") or "", qterms)})
    return out


# ---------------- 模型调用（测试可单独 monkeypatch _chat_cloud / _chat_local） ----------------

def _chat_cloud(ai_cfg, question, prompt, history, max_tokens=1400):
    base = str(ai_cfg.get("base_url") or "").rstrip("/")
    msgs = [{"role": "system", "content": ASK_SYSTEM}]
    for h in history:
        role = "assistant" if h.get("role") == "assistant" else "user"
        msgs.append({"role": role, "content": str(h.get("content") or "")[:1200]})
    msgs.append({"role": "user", "content": prompt})
    payload = {"model": ai_cfg.get("model") or "deepseek-chat", "messages": msgs, "temperature": 0.25,
               "max_tokens": int(max_tokens), "stream": False}
    try:
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=8.0), trust_env=False) as cli:
            r = cli.post(base + "/chat/completions",
                         headers={"Authorization": "Bearer " + str(ai_cfg.get("api_key") or ""),
                                  "Content-Type": "application/json"}, json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("连不上文字模型接口（%s）：%s" % (base, e)) from None
    if r.status_code != 200:
        raise RuntimeError("文字模型返回 HTTP %d：%s" % (r.status_code, r.text[:160]))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise RuntimeError("文字模型返回的不是 JSON") from None
    ch0 = (data.get("choices") or [{}])[0] or {}
    content = ((ch0.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("文字模型没有返回内容")
    if (ch0.get("finish_reason") or "") == "length":
        raise RuntimeError("文字模型输出被截断（达到 max_tokens=%d 上限）" % int(max_tokens))
    return content


def _chat_local(vc, question, prompt):
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    model = str(vc.get("vision_model") or "")
    payload = {"model": model, "messages": [{"role": "user", "content": ASK_SYSTEM + "\n\n" + prompt}],
               "stream": False, "options": {"temperature": 0.25, "num_ctx": 8192, "num_predict": 1200}}
    if "qwen3" in model.lower():
        payload["think"] = False
    timeout = float(vc.get("vision_timeout") or 300)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as cli:
            r = cli.post(base + "/api/chat", json=payload)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("连不上本地 Ollama（%s）：%s" % (base, e)) from None
    if r.status_code != 200:
        raise RuntimeError("Ollama 返回 HTTP %d：%s" % (r.status_code, r.text[:160]))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise RuntimeError("Ollama 返回的不是 JSON") from None
    content = ((data.get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("本地模型没有返回内容（可能被 num_ctx 截断）")
    return xa._strip_thinking(content)


def _norm_history(history):
    if not isinstance(history, list):
        return []
    out = []
    for h in history[-MAX_HISTORY_MSGS:]:
        if not isinstance(h, dict):
            continue
        role = "assistant" if h.get("role") == "assistant" else "user"
        c = str(h.get("content") or "").strip()
        if c:
            out.append({"role": role, "content": c[:1200]})
    return out


def _build_prompt(question, items, history):
    lines = []
    if history:
        lines.append("【之前的对话（仅供理解上下文，不要当作资料引用）】")
        for h in history:
            lines.append(("用户：" if h["role"] == "user" else "助手：") + h["content"])
        lines.append("")
    lines.append("【资料】")
    for i, it in enumerate(items, 1):
        tags = "、".join(it.get("tags") or []) or "无"
        lines.append("【资料 %d】条目 ID：%s ｜ 标题：%s ｜ 分类：%s ｜ 标签：%s" % (
            i, it["item_id"], it["title"], it.get("category") or "未分类", tags))
        lines.append("摘录：" + (it.get("excerpt") or "（无正文摘录）"))
        lines.append("")
    lines.append("【问题】" + question)
    lines.append("请只依据上面的资料回答；引用时用 [编号] 标注；资料不足就直说「资料里没有提到」。")
    return "\n".join(lines)


def _ledger(core, fields):
    try:
        led = gw._ledger_append(core, {"kind": "ask_request", **fields})
        return led.get("event_hash") or ""
    except Exception:  # noqa: BLE001
        return ""


def ask(core, payload=None):
    from services import skills as skills_svc
    if skills_svc.is_disabled(core, "ask"):
        raise ApiError("skill_disabled", "技能「问归墟」已停用，请到技能中心启用", 409)
    b = payload if isinstance(payload, dict) else {}
    question = str(b.get("question") or b.get("q") or "").strip()
    if not question:
        raise ApiError("question_required", "请输入要问的问题", 400)
    if len(question) > MAX_QUESTION:
        raise ApiError("bad_request", "问题过长（最多 %d 字）" % MAX_QUESTION, 400)
    reg = core._registry()
    lib_id = str(b.get("library_id") or "").strip() or reg.get("current_library_id")
    if not any(e.get("library_id") == lib_id for e in reg.get("libraries", [])):
        raise ApiError("library_not_found", "知识库不存在", 404)
    scope = str(b.get("scope") or "").strip().lower()
    item_ids = core._norm_ids(b.get("item_ids")) if b.get("item_ids") is not None else []
    if scope not in ("library", "items"):
        scope = "items" if item_ids else "library"
    if scope == "items" and not item_ids:
        raise ApiError("bad_request", "scope=items 时需要提供 item_ids", 400)
    if len(item_ids) > 50:
        raise ApiError("bad_request", "指定条目最多 50 条", 400)
    engine_kind, av = _pick_engine(core, lib_id, b.get("engine"))
    history = _norm_history(b.get("history"))
    t0 = time.time()

    hits = retrieve(core, lib_id, question, TOP_K, item_ids if scope == "items" else None)
    sent, withheld = [], []
    for h in hits:
        if engine_kind == "cloud" and (h.get("protected") or h.get("security_level") in ("private", "confidential")):
            withheld.append({"item_id": h["item_id"], "title": h["title"],
                             "reason": "受保护白名单" if h.get("protected") else "私密 / 机密条目，不外发云端模型"})
        else:
            sent.append(h)

    base = {"ok": True, "question": question, "scope": scope, "library_id": lib_id,
            "item_ids": item_ids if scope == "items" else [], "engine_requested": str(b.get("engine") or "auto"),
            "withheld": withheld, "context_count": len(sent)}

    if not sent:
        ans = _NO_CTX_ANSWER
        if withheld:
            ans += "（另有 %d 条命中属于私密 / 机密或受保护条目，默认不发送给云端模型；可改用本地模型再问。）" % len(withheld)
        core.log("ask_query", "问归墟：未检索到可发送给模型的资料", {"library_id": lib_id, "hits": len(hits),
                                                              "withheld": len(withheld), "engine": engine_kind})
        return {**base, "answer": ans, "citations": [], "used_citations": [],
                "engine": {"kind": "retrieval", "label": "仅本地检索", "provider": "", "model": "", "fallback_from": ""},
                "sent_items": [], "elapsed_ms": int(round((time.time() - t0) * 1000)), "at": now_iso(),
                "notice": "本地检索命中 %d 条，未调用模型" % len(hits), "ledger": ""}

    citations = [{"no": i, "item_id": it["item_id"], "title": it["title"], "category": it.get("category") or "",
                  "security_level": it.get("security_level") or "public", "score": it.get("score"),
                  "excerpt": it.get("excerpt") or ""} for i, it in enumerate(sent, 1)]
    prompt = _build_prompt(question, sent, history)
    fallback_from = ""
    answer = ""
    usage_engine = engine_kind
    if engine_kind == "cloud":
        ai = core.get_ai_config()
        wcfg = {"base_url": ai.get("ai_base_url"), "model": ai.get("ai_model"), "api_key": ai.get("ai_api_key")}
        try:
            answer = _chat_cloud(wcfg, question, prompt, history)
        except Exception as e:  # noqa: BLE001
            if str(b.get("engine") or "auto").lower() == "auto" and av.get("local_ready"):
                fallback_from = "cloud"
                usage_engine = "local"
                answer = _chat_local(core.get_vision_config(), question, prompt)
            else:
                _ledger(core, {"status": "failed", "library_id": lib_id, "item_ids": [x["item_id"] for x in sent],
                               "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
                               "base_url_host": urlsplit(ai.get("ai_base_url") or "").hostname or "",
                               "error": str(e)[:200], "question_chars": len(question)})
                raise ApiError("ask_cloud_failed", "云端回答失败：" + str(e)[:200], 502) from None
    if usage_engine == "local":
        vc = core.get_vision_config()
        try:
            answer = _chat_local(vc, question, prompt)
        except Exception as e:  # noqa: BLE001
            raise ApiError("ask_local_failed", "本地回答失败：" + str(e)[:200], 502) from None
    answer = _normalize_answer(answer)
    used = sorted({int(n) for n in re.findall(r"\[(\d{1,2})\]", answer) if 1 <= int(n) <= len(citations)})
    elapsed = int(round((time.time() - t0) * 1000))
    ledger_hash = ""
    if usage_engine == "cloud":
        ai = core.get_ai_config()
        ledger_hash = _ledger(core, {
            "status": "ok", "channel": "ask", "library_id": lib_id, "item_ids": [x["item_id"] for x in sent],
            "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
            "base_url_host": urlsplit(ai.get("ai_base_url") or "").hostname or "",
            "question_chars": len(question), "context_chars": sum(len(x.get("excerpt") or "") for x in sent),
            "context_sha256": "sha256:" + hashlib.sha256(canon(sent).encode("utf-8")).hexdigest(),
            "elapsed_ms": elapsed, "response_chars": len(answer)})
    label = (av.get("cloud_label") if usage_engine == "cloud" else av.get("local_label")) or ""
    eng = {"kind": usage_engine, "label": label,
           "provider": (core.get_ai_config().get("ai_provider") if usage_engine == "cloud" else "ollama"),
           "model": (core.get_ai_config().get("ai_model") if usage_engine == "cloud" else core.get_vision_config().get("vision_model")),
           "fallback_from": fallback_from}
    sent_items = [{"item_id": x["item_id"], "title": x["title"], "security_level": x.get("security_level") or "public"} for x in sent]
    notice = "本地检索命中 %d 条 · 发送给模型 %d 条%s · 模型 %s%s" % (
        len(hits), len(sent), ("（未外发 %d 条密级 / 受保护条目）" % len(withheld)) if withheld else "",
        label, ("（云端失败已回退本地）" if fallback_from else ""))
    core.log("ask_query", "问归墟问答：命中 %d 条，引用 %d 条（%s）" % (len(hits), len(used), label),
             {"library_id": lib_id, "hits": len(hits), "sent": len(sent), "withheld": len(withheld),
              "engine": usage_engine, "citation_count": len(used), "elapsed_ms": elapsed})
    return {**base, "answer": answer, "citations": citations, "used_citations": used,
            "engine": eng, "sent_items": sent_items, "elapsed_ms": elapsed, "at": now_iso(),
            "notice": notice, "ledger": ledger_hash}


def _normalize_answer(s):
    s = str(s or "").strip()
    s = re.sub(r"【(\d{1,2})】", r"[\1]", s)
    # 去掉整段被 ``` 包起来的无语言围栏（模型偶尔把整篇回答包进代码块）
    if s.startswith("```") and s.count("```") == 2 and s.endswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    return s


# ---------------- 追加到条目 ----------------

def append_answer(core, payload=None):
    """把一段问归墟回答追加到指定条目的正文末尾（新版本；锁定条目 409）。"""
    from services import item_ops
    b = payload if isinstance(payload, dict) else {}
    item_id = str(b.get("item_id") or "").strip()
    if not item_id:
        raise ApiError("bad_request", "item_id 必填", 400)
    answer = str(b.get("answer") or b.get("text") or "").strip()
    if not answer:
        raise ApiError("bad_request", "追加内容不能为空", 400)
    if len(answer) > 60000:
        raise ApiError("bad_request", "追加内容过长（上限 6 万字）", 400)
    question = str(b.get("question") or "").strip()[:500]
    sources = b.get("sources") if isinstance(b.get("sources"), list) else []
    item_ops.ensure_unlocked(core, item_id, "追加内容")
    it = core.get_item(item_id)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    block = "\n\n---\n\n## 问归墟补充 · %s\n\n" % ts
    if question:
        block += "> 问题：%s\n\n" % question
    block += answer
    if sources:
        lines = ["", "", "**参考条目：**"]
        for s in sources[:8]:
            if isinstance(s, dict) and s.get("item_id"):
                lines.append("- 《%s》（%s）" % (str(s.get("title") or "")[:80], s.get("item_id")))
        if len(lines) > 2:
            block += "\n".join(lines)
    new_body = (it.get("body") or "").rstrip() + block + "\n"
    updated = core.update_item(item_id, {"body": new_body}, expected_version=it.get("version"))
    core.log("ask_append", "问归墟回答已追加到条目「%s」" % updated.get("title"), {"item_id": item_id, "chars": len(answer)})
    return {"ok": True, "item": updated, "item_id": item_id, "item_title": updated.get("title"),
            "version": updated.get("version")}
