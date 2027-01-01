# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""插件故障经验：归类、持久化、相似历史匹配与启动扫描快照。

浏览器插件只上报“出了什么错”（阶段、错误码、消息、状态码、宿主名），
本模块统一生成故障指纹与脱敏证据，绝不接收页面正文 / HTML / 查询参数。
历史记录中只有白名单 `action` 才会被返回为可自动执行的方法；自由文本的
`steps` 只作为人工排障提示，不能变成可执行指令。
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from services.fault_store import clip, now_iso, summarize


SAFE_HEAL_ACTIONS = {"retry_once", "prefetch_on_sniff", "use_prefetch_cache", "browser_refetch"}
SCAN_MAX_ITEMS = 50

ASSET_CODE_LABELS = {
    "asset_expired_signature": "图片链接签名已过期",
    "asset_http_403": "图片被拒绝访问（HTTP 403）",
    "asset_http_404": "图片不存在（HTTP 404）",
    "asset_http_error": "图片下载返回错误",
    "asset_timeout": "图片下载超时",
    "asset_too_large": "图片超过体积上限",
    "asset_not_image": "返回内容不是图片",
    "asset_max_images": "图片数量超过单页上限",
    "asset_fetch_failed": "图片下载失败",
    "asset_incomplete": "采集完成仍有图片未本地化",
}

ASSET_STEPS = {
    "asset_expired_signature": [
        "图片 CDN 使用带有效期的签名 URL（响应头常见 X-Tengine-Error: denied by req auth: expired timestamp）",
        "刷新原网页让图片重新签名，等待嗅探预取把图片写入 临时/预取缓存（prefetch_on_sniff）",
        "对条目执行「重试本地化」优先复用预取缓存（use_prefetch_cache）；仍缺图时由插件从浏览器当前页补采（browser_refetch）",
        "补采成功后可把本条记录标记 resolved，后续同域名故障按此经验处理",
    ],
    "asset_incomplete": [
        "查看抓取信息.json → images.failed 定位失败原因与域名",
        "刷新原网页触发嗅探预取，或打开插件弹窗触发预取后再点采集",
        "对条目执行「重试本地化」；仍失败则用插件「从浏览器补采」",
    ],
}

STAGE_LABELS = {
    "asset": "素材本地化",
    "auto-learn": "自动学习",
    "capture": "网页采集",
    "capture-document": "文档采集",
    "precheck": "页面预检",
    "status": "连接检测",
    "pair": "设备配对",
    "rules": "站点规则",
    "popup": "插件弹窗",
    "background": "后台任务",
    "content": "页面脚本",
    "api": "接口请求",
    "unknown": "其他",
}


def _code(v, fallback="unknown"):
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(v or "").strip().lower()).strip("_")
    return s[:64] or fallback


def _stage(v):
    s = str(v or "unknown").strip().lower()
    return s if s in STAGE_LABELS else "api"


def _status(v):
    try:
        n = int(v or 0)
        return n if 0 < n < 1000 else 0
    except (TypeError, ValueError):
        return 0


def _host(url):
    try:
        h = (urlsplit(str(url or "")).hostname or "").strip().lower()
    except Exception:
        h = ""
    return clip(h, 120)


def _category(code, status):
    if code.startswith("asset_"):
        return "plugin_asset"
    if code in ("network", "local_service_unavailable", "timeout", "not_guixu") or code.startswith("http_timeout"):
        return "plugin_connection"
    if code in ("plugin_unauthorized", "unauthorized", "extract_failed", "page_not_allowed"):
        return "plugin_permission"
    if status >= 400 and status < 500:
        return "plugin_data"
    if status >= 500 or code.startswith("http_"):
        return "plugin_runtime"
    if code in ("bad_response", "bad_request", "invalid_base", "invalid_response"):
        return "plugin_data"
    return "plugin_runtime"


def _asset_sig(code, host):
    raw = f"{code}_{host}" if host else str(code)
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw.strip().lower())
    s = re.sub(r"_+", "_", s).strip("_")
    return s[:48] or "asset_incomplete"


def _title(category, code, status):
    if category == "plugin_asset":
        label = ASSET_CODE_LABELS.get(code, "图片素材未能本地化")
        return "网页采集插件：" + label
    stage_text = {
        "plugin_connection": "无法连接本机归墟服务",
        "plugin_permission": "没有读写权限或页面受限",
        "plugin_data": "请求或响应数据异常",
        "plugin_runtime": "插件运行异常",
    }.get(category, "插件运行异常")
    if code == "timeout":
        return "网页采集插件：" + stage_text + "（请求超时）"
    if code == "not_guixu":
        return "网页采集插件：本机端口返回的不是归墟服务（HTTP 404）"
    if status >= 500:
        return f"网页采集插件：{stage_text}（HTTP {status}）"
    return "网页采集插件：" + stage_text


def _default_message(category, code, stage, status):
    if category == "plugin_asset":
        if code == "asset_expired_signature":
            return "图片链接签名已过期（HTTP 403，CDN 返回 expired timestamp），采集时未能本地化。"
        if code == "asset_http_403":
            return "图片地址拒绝访问（HTTP 403，可能有防盗链 / 需要登录态），采集时未能本地化。"
        if code == "asset_timeout":
            return "图片下载超时，采集时未能本地化。"
        if code == "asset_too_large":
            return "图片超过体积上限，未下载到本地。"
        if code == "asset_not_image":
            return "图片地址返回的不是图片内容，未写入 附件/assets。"
        if code == "asset_max_images":
            return "图片数量超过单页本地化上限，超出部分保留外链。"
        return "采集完成仍有图片未能本地化，正文保留了外链地址。"
    if code == "timeout":
        return f"{STAGE_LABELS.get(stage, stage)}请求超时，本机归墟没有在限定时间内返回。"
    if code == "network":
        return f"{STAGE_LABELS.get(stage, stage)}时无法连接本机归墟服务。"
    if code == "not_guixu":
        return "目标端口返回 HTTP 404，可能是旧版归墟或端口被其他程序占用。"
    if status:
        return f"{STAGE_LABELS.get(stage, stage)}请求失败（HTTP {status}）。"
    return f"{STAGE_LABELS.get(stage, stage)}时出现插件错误（{code}）。"


def normalize_plugin_report(payload, device=None):
    """把插件的精简故障事件转换成 FaultStore.record 所需字段（不含 HTML）。"""
    b = payload if isinstance(payload, dict) else {}
    stage = _stage(b.get("stage"))
    status = _status(b.get("http_status") or b.get("status"))
    code = _code(b.get("code") or (f"http_{status}" if status else "unknown"))
    category = _category(code, status)
    stage_label = STAGE_LABELS.get(stage, stage)
    message = clip(str(b.get("message") or b.get("symptom") or _default_message(category, code, stage, status)), 1000)
    title = _title(category, code, status)
    symptom = f"{stage_label}：{message}"
    error_log = str(b.get("error_log") or b.get("stack") or message or "")
    if b.get("stack") and b.get("message") and str(b.get("stack")) != str(b.get("message")):
        error_log = f"{message}\n{str(b.get('stack'))}"
    host = _host(b.get("url") or b.get("page_url"))
    evidence = {
        "stage": stage,
        "code": code,
        "http_status": status or None,
        "host": host,
        "plugin_version": clip(str(b.get("plugin_version") or ""), 40),
        "browser": clip(str(b.get("browser") or ""), 80),
        "client_at": clip(str(b.get("client_at") or ""), 40),
        "client_event_id": clip(str(b.get("client_event_id") or ""), 80),
        "device_id": clip(str((device or {}).get("device_id") or ""), 64),
        "device_name": clip(str((device or {}).get("name") or ""), 120),
        "allow_heal": bool(b.get("allow_heal", True)),
    }
    asset = b.get("asset") if isinstance(b.get("asset"), dict) else None
    if asset:
        # 只接收计数 / 原因码 / 条目编号，绝不接收图片地址的签名参数或页面内容
        for k, v in (("asset_total", asset.get("total")), ("asset_localized", asset.get("localized")),
                     ("asset_failed", asset.get("failed")), ("item_id", asset.get("item_id")),
                     ("via", asset.get("via"))):
            if v not in (None, ""):
                evidence[k] = v
        reasons = asset.get("reasons")
        if isinstance(reasons, list):
            evidence["asset_reasons"] = [clip(str(x), 48) for x in reasons if str(x or "").strip()][:8]
    # 不把任意顶层结构写进 evidence，避免页面内容 / 凭据混入；仅保留白名单字段。
    evidence = {k: v for k, v in evidence.items() if v not in (None, "")}
    if category == "plugin_asset":
        signature = _asset_sig(code, host)
        res = {"type": "auto", "action": "", "steps": list(ASSET_STEPS.get(code) or ASSET_STEPS["asset_incomplete"]),
               "result": "pending", "notes": ""}
    else:
        signature = f"plugin_{stage}_{code}"
        res = None
    out = {
        "source": "plugin", "category": category,
        "signature": signature, "code": code, "stage": stage,
        "title": title, "symptom": symptom, "error_log": error_log,
        "evidence": evidence,
        "tags": ["插件", "自动上报", category, stage, code],
    }
    if res is not None:
        out["resolution"] = res
    return out


def _history_plan(store, category, signature, text, error_log):
    """只认白名单动作；精确指纹优先，同类别且文本相似时也可命中。"""
    try:
        matches = store.search(text=text, category=category, signature=signature,
                               error_log=error_log, limit=10)
    except Exception:
        return {"available": False, "reason": "检索历史故障记录失败"}
    for m in matches:
        rec = m.get("record") or {}
        res = rec.get("resolution") or {}
        action = str(res.get("action") or "")
        exact = rec.get("signature") == signature
        if rec.get("status") != "resolved" or res.get("result") != "ok":
            continue
        if action not in SAFE_HEAL_ACTIONS:
            continue
        if not exact and float(m.get("score") or 0) < 0.34:
            continue
        return {
            "available": True, "action": action, "history_id": rec.get("id") or "",
            "history_title": rec.get("title") or "", "score": m.get("score", 0),
            "steps": list(res.get("steps") or []), "reason": "命中已解决历史故障",
            "instruction": "按历史成功做法自动重试一次；仍失败则保留未解决记录",
        }
    return {"available": False, "reason": "暂无相似且已成功的可自动处理历史"}


def report_plugin_fault(store, payload, device=None):
    """记录一条插件故障并给出是否可自动自愈（历史学习结果）。"""
    norm = normalize_plugin_report(payload, device)
    plan = _history_plan(store, norm["category"], norm["signature"],
                         norm["title"] + " " + norm["symptom"], norm["error_log"])
    rec = store.record(source=norm["source"], category=norm["category"],
                       signature=norm["signature"], title=norm["title"],
                       symptom=norm["symptom"], error_log=norm["error_log"],
                       evidence=norm["evidence"], tags=norm["tags"],
                       resolution=norm.get("resolution"), dedupe=True)
    allow = bool((payload or {}).get("allow_heal", True)) if isinstance(payload, dict) else True
    if not allow:
        plan = {"available": False, "reason": "补报历史队列中的故障，不触发自动重试"}
    return {"ok": True, "record": rec, "summary": summarize(rec), "auto_heal": plan}


def resolve_plugin_fault(store, fid, payload):
    """插件上报自动重试结果；ok→resolved，failed→仍 unresolved。"""
    rec = store.get(fid)
    if not rec or rec.get("source") != "plugin":
        return None
    b = payload if isinstance(payload, dict) else {}
    result = str(b.get("result") or "failed").strip().lower()
    if result not in ("ok", "failed"):
        result = "failed"
    old = rec.get("resolution") or {}
    action = str(b.get("action") or old.get("action") or "retry_once")
    steps = b.get("steps") if isinstance(b.get("steps"), list) else old.get("steps") or []
    notes = clip(str(b.get("notes") or ("自动重试成功" if result == "ok" else "自动重试后仍然失败")), 1000)
    res = {"type": "auto" if b.get("automatic", True) else "manual", "action": action,
           "steps": steps, "result": result, "notes": notes}
    if result == "ok":
        res["verified_at"] = now_iso()
    return store.update_resolution(fid, res)


# ---------------- 素材本地化失败（plugin_asset）：分类、落库、按条目标记已解决 ----------------

def _mask_asset_url(u):
    """只保留 协议://域名/路径，去掉查询串（签名 k / t 等绝不写入故障库）。"""
    try:
        p = urlsplit(str(u or ""))
        return (f"{p.scheme}://{p.netloc}{p.path}")[:220]
    except Exception:
        return ""


def classify_asset_failure(entry):
    """把单张图片的失败信息归到错误码。"""
    b = entry if isinstance(entry, dict) else {}
    if str(b.get("diag") or "") == "expired_signature":
        return "asset_expired_signature"
    reason = str(b.get("reason") or "")
    try:
        st = int(b.get("http_status") or 0)
    except (TypeError, ValueError):
        st = 0
    if reason == "fetch_timeout":
        return "asset_timeout"
    if reason == "asset_too_large":
        return "asset_too_large"
    if reason.startswith("not_image"):
        return "asset_not_image"
    if st == 404:
        return "asset_http_404"
    if st == 403:
        return "asset_http_403"
    if st >= 400:
        return "asset_http_error"
    if reason == "fetch_failed":
        return "asset_fetch_failed"
    return "asset_incomplete"


def asset_failure_payload(report, *, item_id="", via="browser_plugin", device=None):
    """由图片本地化报告生成一条插件故障上报载荷（阶段 asset，不含 HTML / 签名参数）。"""
    rep = report if isinstance(report, dict) else {}
    fails = [x for x in (rep.get("failed") or []) if isinstance(x, dict)]
    skipped = [x for x in (rep.get("skipped") or []) if isinstance(x, dict)]
    if not fails and not skipped:
        return None
    try:
        total = int(rep.get("total") or 0)
        localized = int(rep.get("localized") or 0)
    except (TypeError, ValueError):
        total, localized = 0, 0
    if fails:
        def _prio(f):
            if str(f.get("diag") or "") == "expired_signature":
                return 0
            try:
                return 1 if int(f.get("http_status") or 0) == 403 else 2
            except (TypeError, ValueError):
                return 2
        best = sorted(fails, key=_prio)[0]
        code = classify_asset_failure(best)
        sample = best
    else:
        code = "asset_max_images"
        sample = skipped[0]
    lines = [f"图片本地化结果：成功 {localized} / 共 {total} 张，失败 {len(fails)} 张，超出上限 {len(skipped)} 张"]
    for f in fails[:3]:
        part = f"- {_mask_asset_url(f.get('url'))} → {f.get('reason') or 'failed'}"
        if f.get("http_status"):
            part += f" · HTTP {f.get('http_status')}"
        if f.get("cdn_error"):
            part += f" · CDN: {clip(str(f.get('cdn_error')), 120)}"
        if f.get("diag"):
            part += f" · 诊断: {f.get('diag')}"
        lines.append(part)
    if skipped:
        lines.append(f"- 超出单页上限 {len(skipped)} 张（保留外链）；示例：{_mask_asset_url(skipped[0].get('url'))}")
    reasons = []
    for f in fails:
        c = classify_asset_failure(f)
        if c not in reasons:
            reasons.append(c)
    if skipped and "asset_max_images" not in reasons:
        reasons.append("asset_max_images")
    label = ASSET_CODE_LABELS.get(code, "图片素材未能本地化")
    message = (f"正文 {total} 张图片中 {len(fails) + len(skipped)} 张未能本地化（{label}），"
               f"正文保留外链；可重试本地化，或由插件从浏览器当前页补采")
    payload = {
        "stage": "asset", "code": code,
        "http_status": int(sample.get("http_status") or 0) or 0,
        "message": message, "error_log": "\n".join(lines),
        "url": _mask_asset_url(sample.get("url")),
        "asset": {"total": total, "localized": localized, "failed": len(fails),
                  "item_id": item_id, "via": via, "reasons": reasons},
    }
    if device:
        payload["device_id"] = device.get("device_id") or ""
    return payload


def record_asset_failure(store, report, *, item_id="", via="browser_plugin", device=None):
    """把一次采集的图片本地化失败写入故障库并返回 {record_id, code, signature, auto_heal}；无失败返回 None。"""
    if store is None:
        return None
    payload = asset_failure_payload(report, item_id=item_id, via=via, device=device)
    if not payload:
        return None
    try:
        res = report_plugin_fault(store, payload, device)
    except Exception:
        return None
    rec = res.get("record") or {}
    return {"record_id": rec.get("id") or "", "code": payload["code"],
            "signature": rec.get("signature") or "", "auto_heal": res.get("auto_heal") or {}}


def resolve_asset_faults_for_item(store, item_id, *, action="use_prefetch_cache", notes="",
                                  steps=None, result="ok"):
    """条目补采 / 重试本地化后，把该条目对应的未解决 plugin_asset 故障标记为已解决。返回处理条数。"""
    if store is None or not item_id:
        return 0
    n = 0
    try:
        rows = store.list(limit=200, status="unresolved", category="plugin_asset")
    except Exception:
        return 0
    for s in rows:
        rec = store.get(s.get("id")) or {}
        ev = rec.get("evidence") or {}
        if str(ev.get("item_id") or "") != str(item_id):
            continue
        old = rec.get("resolution") or {}
        st = steps if isinstance(steps, list) and steps else (old.get("steps") or [])
        try:
            store.update_resolution(rec["id"], {
                "type": "auto", "action": action, "result": result if result in ("ok", "failed") else "ok",
                "steps": st, "notes": clip(notes or ("条目素材已补齐本地化" if result == "ok" else "仍然失败"), 1000),
            })
            n += 1
        except Exception:
            continue
    return n


def scan_unresolved(store, max_items=SCAN_MAX_ITEMS):
    """主程序启动 / 网页端调用：返回未解决故障的完整详情与统计。"""
    try:
        n = max(1, min(SCAN_MAX_ITEMS, int(max_items or SCAN_MAX_ITEMS)))
    except (TypeError, ValueError):
        n = SCAN_MAX_ITEMS
    rows = store.list(limit=500, status="unresolved")
    items = []
    for s in rows[:n]:
        rec = store.get(s.get("id")) or {}
        if not rec:
            continue
        items.append({
            "id": rec.get("id"), "at": rec.get("at"), "last_seen": rec.get("last_seen"),
            "source": rec.get("source"), "category": rec.get("category"),
            "signature": rec.get("signature"), "title": rec.get("title"),
            "symptom": rec.get("symptom"), "error_log": rec.get("error_log"),
            "occurrences": rec.get("occurrences", 1), "attempts": rec.get("attempts", 0),
            "tags": rec.get("tags") or [], "resolution": rec.get("resolution") or {},
            "related": rec.get("related") or [],
        })
    st = store.stats()
    return {"ok": True, "scanned_at": now_iso(), "count": len(rows), "returned": len(items),
            "items": items, "stats": st}

