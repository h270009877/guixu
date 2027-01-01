# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.9.0 · 浏览器采集插件本机服务（预检 / 按渲染后 HTML 入库 / 站点规则）。

设计要点：
  · 插件只负责「入口 + 眼睛」：读取浏览器当前标签页**已渲染**的 HTML（动态内容、懒加载、
    展开的评论都能拿到），拿到后交给本机归墟；归墟不重新访问目标网站（不重复请求、不易限流）。
  · 出站闸门与网页端一致：敏感库禁止；「出站网络请求」总开关关闭禁止（插件不会自动开启）。
  · 预检（precheck）只读：解析模块清单 + 查启用中的站点规则 + 判断库 / 总开关 / 重复链接。
  · 采集（capture）在渲染后的 HTML 上按勾选模块抽取 Markdown → 图片本地化 / 附件下载（受总开关约束）
    → 入库（快照 扩展/原始页面.html、抓取信息.json、日志）；可选把本次勾选保存 / 更新为站点规则。
  · 文档直采：当前标签页是 PDF / Office / TXT 时直接走既有 capture_web（由本机下载文档）。
"""
import hashlib
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from config import APP_NAME, APP_VERSION
from core import ApiError, now_iso
from services import page_modules, prefetch_cache, sniff_rules, sniffer
from services import web_capture as wc
from services.html_extract_utils import url_host as _host

MAX_PLUGIN_HTML_BYTES = 6 * 1024 * 1024     # 浏览器渲染 HTML 上限（超过请改用网页端导入）

# 同一 URL 的采集串行执行：防止前端超时自动重试 / 连续点击并发抓取同一页面导致重复入库
_CAPTURE_LOCK_GUARD = threading.Lock()
_CAPTURE_LOCKS: dict = {}


@contextmanager
def _capture_url_lock(key):
    """返回共享的 URL 锁；按正在使用/等待的调用数回收，不因表满退化成不共享。"""
    with _CAPTURE_LOCK_GUARD:
        entry = _CAPTURE_LOCKS.get(key)
        if entry is None:
            entry = {"lock": threading.Lock(), "users": 0}
            _CAPTURE_LOCKS[key] = entry
        entry["users"] += 1
    lk = entry["lock"]
    lk.acquire()
    try:
        yield
    finally:
        lk.release()
        with _CAPTURE_LOCK_GUARD:
            entry["users"] -= 1
            if entry["users"] <= 0 and _CAPTURE_LOCKS.get(key) is entry:
                _CAPTURE_LOCKS.pop(key, None)


def _norm_html(html):
    if not isinstance(html, str) or not html.strip():
        raise ApiError("extract_failed", "当前页面没有可读取的 HTML 内容（可能尚未加载完成或为受限页面）", 422)
    raw = html.encode("utf-8", "ignore")
    if len(raw) > MAX_PLUGIN_HTML_BYTES:
        raise ApiError("page_too_large",
                       f"当前页面 HTML 过大（约 {len(raw) / 1024 / 1024:.1f} MB，上限 {MAX_PLUGIN_HTML_BYTES // 1024 // 1024} MB）；"
                       "请改用归墟网页端「导入网页」直接抓取", 413)
    return raw


def _rendered_page(norm, html, raw):
    return wc.FetchedPage(
        url=norm, final_url=norm, status=200, content_type="text/html; charset=utf-8",
        encoding="utf-8", html=html, raw_bytes=len(raw),
        html_sha256=hashlib.sha256(raw).hexdigest(), elapsed_ms=0, redirects=[],
        fetched_at=now_iso(), kind="html", raw=b"", filename="",
    )


def _library_gates(core, library_id):
    """读取目标库与出站闸门（调用方需持有 core.lock）。返回 (lib_id, info, sensitive)。"""
    lib_id = library_id or core.current_library()
    reg = core._registry()
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    if not entry:
        raise ApiError("library_not_found", "知识库不存在", 404)
    eff = core.effective_egress(lib_id)
    settings = core.get_settings()
    sensitive = eff["mode"] != "standard"
    info = {"library_id": lib_id, "name": entry.get("name") or "", "mode": eff["mode"],
            "sensitive": sensitive, "verified": bool(eff.get("verified")),
            "outbound_enabled": bool(settings.get("outbound_enabled"))}
    return lib_id, info, sensitive


def _duplicate_info(hits):
    items = []
    for h in hits or []:
        it = {"id": h.get("id"), "title": h.get("title") or h.get("id")}
        if it["id"] not in [x["id"] for x in items]:
            items.append(it)
    return {"exists": bool(items), "items": items}


# ---------------- 状态（配对后插件读取） ----------------

def plugin_status(core):
    with core.lock:
        libs = core.libraries()
        settings = core.get_settings()
        rules_count = len(sniff_rules.list_rules(core))
        cur = core.current_library()
    return {
        "ok": True,
        "server": {"name": APP_NAME, "version": APP_VERSION},
        "libraries": [{"library_id": l["library_id"], "name": l["name"], "mode": l["mode"],
                       "item_count": l.get("item_count", 0), "current": bool(l.get("current"))} for l in libs],
        "current_library_id": cur,
        "settings": {"outbound_enabled": bool(settings.get("outbound_enabled"))},
        "rules_count": rules_count,
    }


# ---------------- 预检（只读） ----------------

def plugin_precheck(core, url, html, library_id=None, cfg=None):
    """解析浏览器当前页 HTML → 模块清单 + 规则命中 + 闸门 / 重复提示（不写库、不落嗅探文件）。
    若通过闸门，后台按默认 / 规则勾选模块预取正文图片到 临时/预取缓存（不阻塞预检返回）。"""
    norm = wc.normalize_url(url)
    raw = _norm_html(html)
    host = _host(norm)
    res = sniffer.analyze_html(html, norm)
    mod_pub = res.get("modules") or {}
    rule_info = sniffer._apply_rule(core, mod_pub, norm, norm)
    with core.lock:
        lib_id, lib, sensitive = _library_gates(core, library_id)
        try:
            hits = core.find_by_url(norm)
        except Exception:
            hits = []
        rules_count = len(sniff_rules.list_rules(core))
    outbound = bool(lib.get("outbound_enabled"))
    rule_info["rules_count"] = rules_count
    out = {
        "ok": True,
        "server": {"name": APP_NAME, "version": APP_VERSION},
        "url": norm,
        "host": host,
        "library": {"library_id": lib["library_id"], "name": lib["name"],
                    "mode": lib["mode"], "sensitive": sensitive},
        "gates": {"outbound_enabled": outbound, "library_sensitive": sensitive,
                  "can_capture": bool(outbound and not sensitive)},
        "page": {
            "url": norm,
            "host": host,
            "title": res.get("title") or host or "未命名页面",
            "site": mod_pub.get("site") or "",
            "site_name": mod_pub.get("site_name") or "",
            "site_label": mod_pub.get("site_label") or host or "",
            "structure_key": mod_pub.get("structure_key") or "",
            "page_type": {"key": (res.get("page_type") or {}).get("key"),
                          "label": (res.get("page_type") or {}).get("label")},
        },
        "modules": mod_pub,
        "rule": rule_info,
        "duplicate": _duplicate_info(hits),
        "rules_count": rules_count,
        "html_bytes": len(raw),
    }
    # 预取：只在闸门允许且当前默认 / 规则勾选里确实有图片模块时，后台线程执行（不阻塞、不改变返回）
    try:
        if out["gates"]["can_capture"]:
            items = mod_pub.get("items") or []
            sel_ids = [it.get("id") for it in items if it.get("keep")]
            has_img = any(int(it.get("images") or 0) > 0 for it in items if it.get("id") in sel_ids)
            if sel_ids and has_img:
                prefetch_cache.schedule_prefetch(
                    core, url=norm, html=html, module_ids=sel_ids, source="precheck",
                    allow_private=bool(getattr(cfg, "allow_private_fetch", False)))
                out["prefetch"] = {"scheduled": True}
    except Exception:
        pass
    return out


# ---------------- 采集（按渲染后 HTML 入库） ----------------

def _err_log(core, host, norm, e, elapsed):
    with core.lock:
        core.log("web_fetch_done", f"抓取失败：{host}（{e.code}）",
                 {"url_host": host, "url": norm, "ok": False, "error": e.code,
                  "elapsed_ms": elapsed, "via": "browser_plugin", "render_mode": "browser_rendered"})


def _duplicate_skip_result(core, norm, host, raw, hits):
    """抽取/本地化期间另一采集先入库时，返回与入口去重一致的 skipped 回执。"""
    ex = hits[0]
    with core.lock:
        core.log("web_fetch_done",
                 f"跳过重复链接：{host}（已入库「{ex.get('title') or ex.get('id')}」）",
                 {"url_host": host, "url": norm, "ok": True, "skipped": True, "reason": "duplicate",
                  "existing_id": ex.get("id"), "bytes": len(raw), "elapsed_ms": 0,
                  "via": "browser_plugin", "render_mode": "browser_rendered"})
    return {"ok": True, "status": "skipped", "skipped": True, "existing": ex,
            "duplicates": hits, "via": "browser_plugin"}


def plugin_capture(core, cfg, *, url, html, module_ids=None, library_id=None, category=None,
                   topic=None, tags=None, on_duplicate="skip", localize_images=True,
                   split_sections=False, save_rule=False, rule_name=None, device=None, fault_store=None):
    """对外入口：同一 URL 的采集串行执行（超时重试 / 连点不会并发重复入库）。"""
    try:
        key = wc.normalize_url(url)
    except Exception:
        key = str(url or "")
    with _capture_url_lock(key):
        return _plugin_capture_locked(
            core, cfg, url=url, html=html, module_ids=module_ids, library_id=library_id,
            category=category, topic=topic, tags=tags, on_duplicate=on_duplicate,
            localize_images=localize_images, split_sections=split_sections, save_rule=save_rule,
            rule_name=rule_name, device=device, fault_store=fault_store)


def _plugin_capture_locked(core, cfg, *, url, html, module_ids=None, library_id=None, category=None,
                           topic=None, tags=None, on_duplicate="skip", localize_images=True,
                           split_sections=False, save_rule=False, rule_name=None, device=None,
                           fault_store=None):
    """按浏览器已渲染 HTML 采集入库。可选 module_ids（省略则按命中规则 / 默认勾选）。

    返回与 capture_web 结构一致，并附带 rule：{matched, rule_id, name, used, used_count,
    saved, replaced, saved_rule}；重复链接（skip）返回 status=skipped（此时不保存规则）。"""
    allow_private = bool(getattr(cfg, "allow_private_fetch", False))
    if on_duplicate not in ("skip", "new"):
        raise ApiError("bad_request", "on_duplicate 只能是 skip（跳过重复）或 new（仍然新建）", 400)
    norm = wc.normalize_url(url)
    host = _host(norm)
    raw = _norm_html(html)

    # ① 出站策略（敏感库 / 总开关关闭一律禁止；插件不会自动开启总开关）
    with core.lock:
        lib_id, lib, sensitive = _library_gates(core, library_id)
        if sensitive:
            core.log("egress_blocked", f"拒绝出站采集（浏览器插件）：敏感库「{lib['name']}」· 目标主机 {host}（未采集）",
                     {"library_id": lib_id, "purpose": "plugin_capture", "code": "library_sensitive", "url_host": host})
            raise ApiError("library_sensitive",
                           f"敏感库「{lib['name']}」禁止出网采集，无法把当前页面采集进该库；请切换到通用库，或改用复制正文后「文本入库」", 403)
        if not lib.get("outbound_enabled"):
            core.log("egress_blocked", f"拒绝出站采集（浏览器插件）：出站网络请求总开关未开启 · 目标主机 {host}（未采集）",
                     {"library_id": lib_id, "purpose": "plugin_capture", "code": "outbound_disabled", "url_host": host})
            raise ApiError("outbound_disabled",
                           "「出站网络请求」总开关当前为关闭状态，未采集当前页面；请先在归墟「设置 → 出站网络请求」中开启（插件不会自动开启）", 403)

    # ② 地址安全校验（与静态抓取一致；图片 / 附件下载也受此保护）
    u0 = urlsplit(norm)
    wc.check_host(host, u0.port or (443 if u0.scheme == "https" else 80), allow_private)

    # ③ 同 URL 去重（本地查询，不联网）
    if on_duplicate == "skip":
        with core.lock:
            hits = core.find_by_url(norm)
            if hits:
                ex = hits[0]
                core.log("web_fetch_done",
                         f"跳过重复链接：{host}（已入库「{ex.get('title') or ex.get('id')}」）",
                         {"url_host": host, "url": norm, "ok": True, "skipped": True, "reason": "duplicate",
                          "existing_id": ex.get("id"), "bytes": len(raw), "elapsed_ms": 0,
                          "via": "browser_plugin", "render_mode": "browser_rendered"})
                return {"ok": True, "status": "skipped", "skipped": True, "existing": ex,
                        "duplicates": hits, "via": "browser_plugin"}

    with core.lock:
        core.log("web_fetch_start", f"开始采集当前页面（浏览器插件）：{host}",
                 {"url_host": host, "url": norm, "library_id": lib_id, "via": "browser_plugin",
                  "render_mode": "browser_rendered"})

    t0 = time.monotonic()
    page = _rendered_page(norm, html, raw)
    try:
        pm = page_modules.collect(page.html, page.final_url)
        items = pm.public().get("items") or []
        ids = [it["id"] for it in items]
        id_set = set(ids)
        rule = sniff_rules.find_rule(core, pm.site_key, pm.structure_key)
        rule_adopted = [i for i in ((rule or {}).get("adopted") or []) if i in id_set] if rule else []

        if module_ids is not None:
            if not isinstance(module_ids, (list, tuple)):
                raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
            cleaned = []
            for x in module_ids:
                if not isinstance(x, str):
                    raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
                s = x.strip()
                if s and s not in cleaned:
                    cleaned.append(s)
            if not cleaned:
                raise ApiError("bad_request", "请至少勾选一个页面模块后再抓取", 400)
            if len(cleaned) > page_modules.MAX_MODULES + 4:
                raise ApiError("bad_request", "勾选的模块数量超过上限", 400)
            unknown = [x for x in cleaned if x not in id_set]
            if unknown:
                raise ApiError("modules_mismatch",
                               f"所选模块与当前页面结构不一致（未知编号：{'、'.join(unknown[:3])}）；页面可能已更新，请重新检查后再抓取", 409)
            selected_ids = cleaned
        elif rule_adopted:
            selected_ids = rule_adopted
        else:
            selected_ids = [it["id"] for it in items if it.get("default_keep") or it.get("keep")]
            if not selected_ids:
                raise ApiError("extract_failed", "当前页面没有可采集的默认模块；请手动勾选后再试", 422)
        article, module_report = wc._extract_by_modules(page, selected_ids, allow_private=allow_private)
    except ApiError as e:
        _err_log(core, host, norm, e, int((time.monotonic() - t0) * 1000))
        raise

    # 同 URL 锁只覆盖插件入口；其他采集路径可能在抽取/本地化期间先提交，保存规则前再查一次。
    if on_duplicate == "skip":
        with core.lock:
            hits = core.find_by_url(norm)
        if hits:
            return _duplicate_skip_result(core, norm, host, raw, hits)

    # ④ 可选：把本次勾选保存 / 更新为站点规则（与网页端共用规则库）
    saved = None
    if save_rule:
        if rule_name is not None and not isinstance(rule_name, str):
            raise ApiError("bad_request", "规则名称必须是字符串", 400)
        sel_set = set(selected_ids)
        preview_items = [dict(it, keep=(it["id"] in sel_set)) for it in items]
        auto_name = page_modules.suggest_rule_name(preview_items, pm.meta.get("site_label") or pm.site_key)
        final_name = " ".join(str(rule_name or "").split())[:sniff_rules.MAX_NAME_LEN] or auto_name
        excluded_ = [i for i in ids if i not in sel_set]
        r, replaced, total = sniff_rules.upsert_rule(
            core, name=final_name, site=pm.site_key, site_name=pm.meta.get("site_name") or "",
            host=host or pm.site_key, structure_key=pm.structure_key,
            page_type={"key": "other", "label": "网页"},
            adopted=selected_ids, excluded=excluded_, module_count=len(ids),
            example_url=pm.final_url or norm, key_version=page_modules.STRUCTURE_KEY_VERSION,
            source="manual")
        saved = {"saved": True, "replaced": replaced, "rules_count": total,
                 "rule": {"rule_id": r.get("rule_id"), "name": r.get("name"), "site": r.get("site"),
                          "structure_key": r.get("structure_key"), "adopted_count": len(selected_ids),
                          "excluded_count": len(excluded_), "module_count": len(ids),
                          "key_version": r.get("key_version"), "enabled": True}}

    used_rule = bool(rule and rule_adopted and set(selected_ids) == set(rule_adopted) and not save_rule)
    rule_info = {
        "matched": bool(rule and rule_adopted),
        "rule_id": (rule or {}).get("rule_id"),
        "name": (rule or {}).get("name"),
        "used": used_rule,
        "used_count": int((rule or {}).get("used_count") or 0),
        "saved": bool(saved),
        "replaced": bool((saved or {}).get("replaced")),
        "saved_rule": (saved or {}).get("rule"),
        "rules_count": len(sniff_rules.list_rules(core)),
    }
    extra_capture = {
        "rule": {k: rule_info[k] for k in ("matched", "rule_id", "name", "used", "used_count", "saved", "replaced")},
        "plugin_device_id": (device or {}).get("device_id") or "",
        "plugin_device_name": (device or {}).get("name") or "",
    }
    # 复检后到真正提交之间仍可能有并发写入；提交前再查一次，避免再建同 URL 条目。
    if on_duplicate == "skip":
        with core.lock:
            hits = core.find_by_url(norm)
        if hits:
            return _duplicate_skip_result(core, norm, host, raw, hits)
    res = wc._commit_web_capture(
        core, page, article, module_report, lib_id=lib_id, category=category, topic=topic, tags=tags,
        on_duplicate=on_duplicate, localize_images=localize_images, split_sections=split_sections,
        sniff_ref=None, allow_private=allow_private, render_mode="browser_rendered",
        source_via="browser_plugin", extra_capture=extra_capture, device=device, fault_store=fault_store)
    if used_rule and rule:
        updated = sniff_rules.mark_rule_used(core, rule.get("rule_id"))
        if updated:
            rule_info["used_count"] = int(updated.get("used_count") or 0)
    rule_info["rules_count"] = len(sniff_rules.list_rules(core))
    with core.lock:
        core.log("plugin_capture",
                 f"浏览器插件采集入库：{host}（{len(selected_ids)} 个模块"
                 f"{' · 已保存规则「' + rule_info['saved_rule']['name'] + '」' if saved else (' · 命中规则「' + (rule_info.get('name') or '') + '」' if rule_info['matched'] else '')}）",
                 {"device_id": extra_capture["plugin_device_id"], "device_name": extra_capture["plugin_device_name"],
                  "item_id": res["item"]["id"], "library_id": lib_id, "url": norm, "url_host": host,
                  "modules_selected": len(selected_ids), "modules_total": len(ids),
                  "structure_key": pm.structure_key, "rule_saved": bool(saved),
                  "rule_replaced": bool(rule_info["replaced"]), "rule_used": used_rule,
                  "rule_id": rule_info["rule_id"] if rule_info["matched"] or saved else None,
                  "saved_rule_id": (rule_info["saved_rule"] or {}).get("rule_id") if saved else None})
    res["rule"] = rule_info
    res["via"] = "browser_plugin"
    return res


# ---------------- 只保存站点规则（不抓取、不建条目） ----------------

def plugin_save_rule(core, *, url, html, module_ids, rule_name=None, device=None):
    """把本次勾选的模块存为站点规则（同 site + 同结构指纹覆盖原规则），不抓取、不入库。

    校验与采集一致：module_ids 必填且必须是当前页面结构里的模块编号；返回结构与
    采集回执里的 rule 段一致（含 rule / replaced / rules_count），方便插件复用回执样式。"""
    norm = wc.normalize_url(url)
    raw = _norm_html(html)
    host = _host(norm)
    page = _rendered_page(norm, html, raw)
    pm = page_modules.collect(page.html, page.final_url)
    items = pm.public().get("items") or []
    ids = [it["id"] for it in items]
    id_set = set(ids)
    if not isinstance(module_ids, (list, tuple)):
        raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
    cleaned = []
    for x in module_ids:
        if not isinstance(x, str):
            raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
        s = x.strip()
        if s and s not in cleaned:
            cleaned.append(s)
    if not cleaned:
        raise ApiError("bad_request", "请至少勾选一个页面模块再保存规则", 400)
    if len(cleaned) > page_modules.MAX_MODULES + 4:
        raise ApiError("bad_request", "勾选的模块数量超过上限", 400)
    unknown = [x for x in cleaned if x not in id_set]
    if unknown:
        raise ApiError("modules_mismatch",
                       f"所选模块与当前页面结构不一致（未知编号：{'、'.join(unknown[:3])}）；页面可能已更新，请重新检查后再保存", 409)
    if rule_name is not None and not isinstance(rule_name, str):
        raise ApiError("bad_request", "规则名称必须是字符串", 400)
    sel_set = set(cleaned)
    preview_items = [dict(it, keep=(it["id"] in sel_set)) for it in items]
    auto_name = page_modules.suggest_rule_name(preview_items, pm.meta.get("site_label") or pm.site_key)
    final_name = " ".join(str(rule_name or "").split())[:sniff_rules.MAX_NAME_LEN] or auto_name
    excluded_ = [i for i in ids if i not in sel_set]
    r, replaced, total = sniff_rules.upsert_rule(
        core, name=final_name, site=pm.site_key, site_name=pm.meta.get("site_name") or "",
        host=host or pm.site_key, structure_key=pm.structure_key,
        page_type={"key": "other", "label": "网页"},
        adopted=cleaned, excluded=excluded_, module_count=len(ids),
        example_url=pm.final_url or norm, key_version=page_modules.STRUCTURE_KEY_VERSION,
        source="manual")
    rule = {"rule_id": r.get("rule_id"), "name": r.get("name"), "site": r.get("site"),
            "structure_key": r.get("structure_key"), "adopted_count": len(cleaned),
            "excluded_count": len(excluded_), "module_count": len(ids),
            "key_version": r.get("key_version"), "enabled": True,
            "source": r.get("source") or "manual"}
    with core.lock:
        core.log("plugin_save_rule",
                 f"浏览器插件只保存站点规则：{host}（采用 {len(cleaned)} 个 / 排除 {len(excluded_)} 个"
                 f"{' · 覆盖原规则' if replaced else ''}，未抓取入库）",
                 {"device_id": (device or {}).get("device_id") or "", "device_name": (device or {}).get("name") or "",
                  "via": "browser_plugin", "url": norm, "url_host": host, "structure_key": pm.structure_key,
                  "rule_id": rule["rule_id"], "rule_replaced": bool(replaced),
                  "modules_selected": len(cleaned), "modules_total": len(ids)})
    return {"ok": True, "status": "rule_saved", "replaced": bool(replaced), "rule": rule,
            "saved_rule": rule, "rules_count": total if total else len(sniff_rules.list_rules(core)),
            "selected_count": len(cleaned), "excluded_count": len(excluded_), "module_count": len(ids),
            "via": "browser_plugin"}


# ---------------- 浏览器后台自动学习页面结构（只分析并保存规则，不抓取素材） ----------------

def _auto_rule_brief(rule, adopted_count=None, excluded_count=None, module_count=None):
    """自动学习回执里的规则摘要（不把整份规则/HTML 返回给扩展）。"""
    if not rule:
        return None
    adopted = rule.get("adopted") if isinstance(rule.get("adopted"), list) else []
    excluded = rule.get("excluded") if isinstance(rule.get("excluded"), list) else []
    return {
        "rule_id": rule.get("rule_id"), "name": rule.get("name"), "site": rule.get("site"),
        "structure_key": rule.get("structure_key"),
        "adopted_count": len(adopted) if adopted_count is None else adopted_count,
        "excluded_count": len(excluded) if excluded_count is None else excluded_count,
        "module_count": int(rule.get("module_count") or 0) if module_count is None else module_count,
        "key_version": rule.get("key_version"), "enabled": rule.get("enabled") is not False,
        "source": rule.get("source") or "manual",
        "used_count": int(rule.get("used_count") or 0),
        "updated_count": int(rule.get("updated_count") or 0),
    }


def plugin_auto_learn(core, *, url, html, device=None, cfg=None):
    """后台自动学习当前网页的结构：不抓取、不建条目、不下载素材（仅结构规则库）。

    规则优先级：已有启用规则（含旧版/手工）→ 沿用，不重复写；同结构规则被用户停用 → 尊重停用；
    否则按 page_modules 的默认采用 / 排除偏好生成规则（source=auto）并保存。
    与手动采集不同，本接口不读取知识库与出站开关，也不检查重复链接；它只写结构规则库。
    命中 / 学到规则且所选模块含图片时，若出站闸门允许，会异步把正文图片预取到 临时/预取缓存
    （防止带有效期的图片签名在用户点采集前过期；见 prefetch_cache）。
    """
    norm = wc.normalize_url(url)
    _norm_html(html)  # 仅校验空内容 / 体积上限，自动学习不保存原始 HTML
    host = _host(norm)
    res = sniffer.analyze_html(html, norm)
    mod_pub = res.get("modules") or {}
    items = mod_pub.get("items") or []
    ids = [str(it.get("id") or "") for it in items]
    site = str(mod_pub.get("site") or "").strip().lower()
    sk = str(mod_pub.get("structure_key") or "").strip()
    device_meta = {"device_id": (device or {}).get("device_id") or "",
                   "device_name": (device or {}).get("name") or ""}

    def _result(status, *, saved=False, rule=None, total=0, reason="", replaced=False,
                adopted_count=0, excluded_count=0, module_count=None, pruned=None):
        out = {
            "ok": True, "status": status, "saved": bool(saved), "replaced": bool(replaced),
            "reason": reason, "rule": rule, "saved_rule": rule if saved else None,
            "rules_count": total, "selected_count": adopted_count, "excluded_count": excluded_count,
            "module_count": len(ids) if module_count is None else module_count,
            "via": "browser_plugin", "content_captured": False,
        }
        if pruned:
            out["auto_evicted"] = pruned
        return out

    def _trigger_prefetch(selected):
        try:
            sel = {str(x) for x in (selected or []) if str(x or "").strip()}
            if not sel:
                return False
            if not any(int(it.get("images") or 0) > 0 for it in items if str(it.get("id") or "") in sel):
                return False
            return prefetch_cache.schedule_prefetch(
                core, url=norm, html=html, module_ids=sorted(sel), source="auto-learn",
                allow_private=bool(getattr(cfg, "allow_private_fetch", False)), device=device)
        except Exception:
            return False

    rule_info = sniffer._apply_rule(core, mod_pub, norm, norm)
    if rule_info.get("matched"):
        with core.lock:
            current = sniff_rules.get_rule(core, rule_info.get("rule_id"))
            total = len(sniff_rules.list_rules(core))
        rule = _auto_rule_brief(current or {}, module_count=len(ids))
        keep = set(rule_info.get("adopted") or []) & set(ids)
        if current is not None:
            rule["adopted_count"] = len(keep)
            rule["excluded_count"] = len(ids) - len(keep)
        _trigger_prefetch(keep)
        return _result("matched", rule=rule, total=total,
                       adopted_count=(rule or {}).get("adopted_count") or 0,
                       excluded_count=(rule or {}).get("excluded_count") or 0)

    with core.lock:
        rules = sniff_rules.list_rules(core)
        # 在锁内再查一次，避免并发手动保存 / 自动学习产生重复写入。
        active = sniff_rules.find_rule(core, site, sk, rules=rules) if site and sk else None
        if active:
            keep = {str(x) for x in (active.get("adopted") or [])} & set(ids)
            brief = _auto_rule_brief(active, adopted_count=len(keep),
                                     excluded_count=len(ids) - len(keep), module_count=len(ids))
            _trigger_prefetch(keep)
            return _result("matched", rule=brief, total=len(rules),
                           adopted_count=len(keep), excluded_count=len(ids) - len(keep))
        same_key = [r for r in rules
                    if str(r.get("site") or "").lower() == site
                    and str(r.get("structure_key") or "") == sk]
        disabled = next((r for r in same_key
                         if r.get("enabled") is False
                         and sniff_rules._key_version(r) == sniff_rules.CURRENT_KEY_VERSION), None)
        if disabled is not None:
            return _result("skipped", reason="rule_disabled", rule=_auto_rule_brief(disabled),
                           total=len(rules), adopted_count=0,
                           excluded_count=len(ids), module_count=len(ids))
        adopted = [it.get("id") for it in items if it.get("keep", it.get("default_keep"))]
        if not adopted:
            return _result("skipped", reason="no_adopted_modules", total=len(rules),
                           excluded_count=len(ids), module_count=len(ids))
        adopted_set = set(adopted)
        excluded = [i for i in ids if i not in adopted_set]

        # 自动学习绝不挤掉人工规则；容量已满时只回收最旧的自动规则。
        pruned = None
        if len(rules) >= sniff_rules.MAX_RULES and not same_key:
            auto_rows = [r for r in rules if r.get("source") == "auto"]
            if not auto_rows:
                return _result("skipped", reason="rule_limit", total=len(rules),
                               adopted_count=len(adopted), excluded_count=len(excluded))
            victim = min(auto_rows, key=lambda r: (r.get("updated_at") or "", r.get("created_at") or ""))
            sniff_rules.delete_rule(core, victim.get("rule_id"))
            pruned = {"rule_id": victim.get("rule_id"), "name": victim.get("name")}
            rules = sniff_rules.list_rules(core)

        preview_items = [dict(it, keep=(it.get("id") in adopted_set)) for it in items]
        auto_name = page_modules.suggest_rule_name(
            preview_items, mod_pub.get("site_label") or site or host)
        final_name = " ".join(str(auto_name or "").split())[:sniff_rules.MAX_NAME_LEN]
        if not final_name:
            final_name = (host or site or "自动学习规则")[:sniff_rules.MAX_NAME_LEN]
        pt = res.get("page_type") or {}
        r, replaced, total = sniff_rules.upsert_rule(
            core, name=final_name, site=site, site_name=mod_pub.get("site_name") or "",
            host=host or site, structure_key=sk,
            page_type={"key": pt.get("key") or "other", "label": pt.get("label") or "网页"},
            adopted=adopted, excluded=excluded, module_count=len(ids),
            example_url=norm, key_version=page_modules.STRUCTURE_KEY_VERSION, source="auto")
        brief = _auto_rule_brief(r, adopted_count=len(adopted), excluded_count=len(excluded),
                                 module_count=len(ids))
        core.log("plugin_auto_learn",
                 f"浏览器插件后台自动学习：{host or site}（采用 {len(adopted)} / 排除 {len(excluded)} 个"
                 f" · 已保存规则「{final_name}」，未抓取内容）",
                 dict(device_meta, via="browser_plugin", mode="auto", url=norm,
                      url_host=host or site, structure_key=sk, rule_id=brief["rule_id"],
                      rule_name=final_name, rule_replaced=bool(replaced), source="auto",
                      modules_selected=len(adopted), modules_total=len(ids),
                      rules_count=total, content_captured=False,
                      auto_evicted=(pruned or {}).get("rule_id") or ""))
        _trigger_prefetch(adopted)
        return _result("learned", saved=True, replaced=replaced, rule=brief, total=total,
                       adopted_count=len(adopted), excluded_count=len(excluded),
                       module_count=len(ids), pruned=pruned)


# ---------------- 当前页是文档（PDF / Office / TXT）时直接按文档采集 ----------------

def plugin_capture_document(core, cfg, *, url, library_id=None, category=None, topic=None, tags=None,
                            on_duplicate="skip", device=None):
    """当前标签页为文档（非 HTML）时复用现有静态抓取：由本机下载文档并抽取入库。"""
    r = wc.capture_web(core, cfg, url=url, library_id=library_id, category=category, topic=topic,
                       tags=tags, on_duplicate=on_duplicate, localize_images=True, split_sections=False)
    with core.lock:
        core.log("plugin_capture",
                 f"浏览器插件采集文档：{_host(url)}" + ("（已存在，跳过）" if r.get("status") == "skipped" else "（已入库）"),
                 {"device_id": (device or {}).get("device_id") or "", "device_name": (device or {}).get("name") or "",
                  "via": "browser_plugin_document", "url": url, "url_host": _host(url),
                  "status": r.get("status"), "item_id": ((r.get("item") or {}).get("id") or
                                                         (r.get("existing") or {}).get("id"))})
    r["via"] = "browser_plugin_document"
    r["rule"] = {"matched": False, "used": False, "saved": False, "saved_rule": None, "replaced": False,
                 "rules_count": len(sniff_rules.list_rules(core))}
    return r
