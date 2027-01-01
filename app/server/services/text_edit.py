# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.51：阅读区右键「AI 编辑」——对选中的一小段文字按指令改写 / 润色 / 精简等。

要点：
  - 复用「问归墟」的引擎选择与出站闸门：云端文字模型要求 AI 已启用、出站总开关开启、有密钥、
    当前知识库不是敏感库；本地 Ollama 只走本机回环地址；敏感库自动只能用本地模型。
  - 不直接改正文：只返回改写后的文字，由前端替换选中片段后再走条目 PATCH / 总结保存（保留版本与撤销链）。
  - 云端调用写入 AI 台账（哈希链）与软件日志；不落库、不写资料。
"""
import hashlib
import time
from urllib.parse import urlsplit

import httpx

from core import ApiError, canon, now_iso
from services import ask as ask_svc
from services import xiao_a as xa

MAX_TEXT = 6000
MAX_INSTRUCTION = 600
DEFAULT_INSTRUCTION = "润色这段文字，使其更通顺、清晰，保持原意与 Markdown 标记不变"
EDIT_SYSTEM = (
    "你是「归墟」的正文编辑助手。用户会给你一段选中的文字和一条编辑指令。"
    "请只对这段文字按指令修改，直接输出修改后的文字本身：不要解释、不要加引号、不要输出前后缀说明，"
    "尽量保持原有 Markdown 行内标记（加粗、斜体、行内代码等）与语言不变。"
)


def availability(core, library_id=None):
    """只读配置探测（与问归墟同一套判定，不发网络请求）。"""
    return ask_svc.availability(core, library_id)


def _chat_cloud_edit(ai_cfg, instruction, text, max_tokens=1600):
    base = str(ai_cfg.get("base_url") or "").rstrip("/")
    msgs = [{"role": "system", "content": EDIT_SYSTEM},
            {"role": "user", "content": "【编辑指令】" + instruction + "\n\n【选中的文字】\n" + text}]
    payload = {"model": ai_cfg.get("model") or "deepseek-chat", "messages": msgs,
               "temperature": 0.3, "max_tokens": int(max_tokens), "stream": False}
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


def _chat_local_edit(vc, instruction, text):
    base = str(vc.get("vision_base_url") or "").rstrip("/")
    model = str(vc.get("vision_model") or "")
    payload = {"model": model,
               "messages": [{"role": "system", "content": EDIT_SYSTEM},
                            {"role": "user", "content": "【编辑指令】" + instruction + "\n\n【选中的文字】\n" + text}],
               "stream": False, "options": {"temperature": 0.3, "num_ctx": 4096, "num_predict": 1200}}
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


def edit_text(core, payload=None):
    """POST /api/v1/ai/edit-text：对选中文字按指令改写，返回 {text, engine}。"""
    b = payload if isinstance(payload, dict) else {}
    text = str(b.get("text") or "").strip()
    if not text:
        raise ApiError("bad_request", "请先选择要编辑的文字", 400)
    if len(text) > MAX_TEXT:
        raise ApiError("bad_request", "选中的文字过长（上限 %d 字），请缩小选区" % MAX_TEXT, 400)
    instruction = str(b.get("instruction") or "").strip() or DEFAULT_INSTRUCTION
    if len(instruction) > MAX_INSTRUCTION:
        raise ApiError("bad_request", "编辑指令过长（上限 %d 字）" % MAX_INSTRUCTION, 400)
    reg = core._registry()
    lib_id = str(b.get("library_id") or "").strip() or reg.get("current_library_id")
    if not any(e.get("library_id") == lib_id for e in reg.get("libraries", [])):
        raise ApiError("library_not_found", "知识库不存在", 404)
    engine_kind, av = ask_svc._pick_engine(core, lib_id, b.get("engine"))
    t0 = time.time()
    fallback_from = ""
    out_text = ""
    if engine_kind == "cloud":
        ai = core.get_ai_config()
        wcfg = {"base_url": ai.get("ai_base_url"), "model": ai.get("ai_model"), "api_key": ai.get("ai_api_key")}
        try:
            out_text = _chat_cloud_edit(wcfg, instruction, text)
        except Exception as e:  # noqa: BLE001
            if str(b.get("engine") or "auto").lower() == "auto" and av.get("local_ready"):
                fallback_from = "cloud"
                engine_kind = "local"
            else:
                ask_svc._ledger(core, {"status": "failed", "channel": "text_edit", "library_id": lib_id, "item_ids": [],
                                       "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
                                       "base_url_host": urlsplit(ai.get("ai_base_url") or "").hostname or "",
                                       "error": str(e)[:200], "question_chars": len(text)})
                raise ApiError("edit_cloud_failed", "云端 AI 编辑失败：" + str(e)[:200], 502) from None
    if engine_kind == "local":
        try:
            out_text = _chat_local_edit(core.get_vision_config(), instruction, text)
        except Exception as e:  # noqa: BLE001
            raise ApiError("edit_local_failed", "本地 AI 编辑失败：" + str(e)[:200], 502) from None
    out_text = ask_svc._normalize_answer(out_text)
    if not out_text:
        raise ApiError("edit_empty", "AI 没有返回可用的改写结果，请换个指令再试", 502)
    elapsed = int(round((time.time() - t0) * 1000))
    if engine_kind == "cloud":
        ai = core.get_ai_config()
        ask_svc._ledger(core, {
            "status": "ok", "channel": "text_edit", "library_id": lib_id, "item_ids": [],
            "provider": ai.get("ai_provider"), "model": ai.get("ai_model"),
            "base_url_host": urlsplit(ai.get("ai_base_url") or "").hostname or "",
            "question_chars": len(text), "context_chars": len(text),
            "context_sha256": "sha256:" + hashlib.sha256(canon(text).encode("utf-8")).hexdigest(),
            "elapsed_ms": elapsed, "response_chars": len(out_text)})
    label = (av.get("cloud_label") if engine_kind == "cloud" else av.get("local_label")) or ""
    core.log("text_edit", "AI 编辑选中文字：%d 字 → %d 字（%s）" % (len(text), len(out_text), label or engine_kind),
             {"library_id": lib_id, "engine": engine_kind, "input_chars": len(text), "output_chars": len(out_text),
              "elapsed_ms": elapsed, "fallback_from": fallback_from})
    eng = {"kind": engine_kind, "label": label, "fallback_from": fallback_from,
           "provider": (core.get_ai_config().get("ai_provider") if engine_kind == "cloud" else "ollama"),
           "model": (core.get_ai_config().get("ai_model") if engine_kind == "cloud" else core.get_vision_config().get("vision_model"))}
    return {"ok": True, "text": out_text, "instruction": instruction, "engine": eng,
            "elapsed_ms": elapsed, "at": now_iso()}
