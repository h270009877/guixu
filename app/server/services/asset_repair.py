# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 条目图片补全（重试本地化 / 浏览器现场补采后落盘）。

两条入口：
  · retry_item_images(core, cfg, item_id)：对已入库条目正文里残留的 http(s) 外链图片重新本地化
    （优先 临时/预取缓存，其次在线下载），改写正文为 附件/assets/<hash>.<ext> 并升级版本；
  · apply_browser_assets(core, item_id, assets)：接收浏览器插件从当前页面现场取回的图片字节
    （base64），按去签名归一化键匹配正文里的外链图片并落盘替换（解决签名过期 / 防盗链等服务器取不到的场景）。

成功后会把该条目对应的未解决 plugin_asset 故障记录标记为 resolved（动作 use_prefetch_cache / browser_refetch）。
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
from html import unescape
from urllib.parse import urljoin

from core import ApiError, now_iso, read_json, write_json_atomic
from services import prefetch_cache, plugin_faults as PF

_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_SAFE_REL_RE = re.compile(r"^附件/assets/[0-9a-f]{16}\.(?:png|jpg|jpeg|gif|webp|bmp|avif)$", re.I)
MAX_BROWSER_ASSETS = 400                      # 单次补采最多 400 张图片（v0.20.10；原 40）
MAX_BROWSER_BYTES = 4000 * 1024 * 1024       # 单次补采总字节上限 4000 MB（v0.20.9；原 40 MB）


def _ext_for_mime(ctype):
    from services import web_capture as wc
    c = str(ctype or "").split(";")[0].strip().lower()
    if c in wc.IMAGE_MIME_EXT:
        return wc.IMAGE_MIME_EXT[c], c
    return "", ""


def sniff_image_mime(raw):
    """按文件头识别常见图片类型，返回 mime 或空串。"""
    if not raw or len(raw) < 12:
        return ""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:2] == b"BM":
        return "image/bmp"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return ""


def external_image_urls(body):
    """正文里仍指向 http(s) 的外链图片地址列表（按出现顺序去重）。"""
    out, seen = [], set()
    for m in _MD_IMG_RE.finditer(str(body or "")):
        src = m.group(2)
        if re.match(r"^https?://", src or "", re.I) and src not in seen:
            seen.add(src)
            out.append(src)
    return out


def _write_asset(folder, rel, raw):
    rel = str(rel or "")
    if not _SAFE_REL_RE.match(rel):
        raise ApiError("bad_asset_path", "附件相对路径不合法", 400)
    p = os.path.join(folder, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p) and os.path.getsize(p) == len(raw):
        return p
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return p


def _update_capture_meta(folder, *, offline_ready, images_report=None, extra=None):
    """同步 扩展/抓取信息.json 的离线状态与图片报告（文件不存在则跳过）。"""
    p = os.path.join(folder, "扩展", "抓取信息.json")
    meta = read_json(p, None)
    if not isinstance(meta, dict):
        return
    meta["offline_ready"] = bool(offline_ready)
    if isinstance(images_report, dict):
        imgs = meta.get("images") if isinstance(meta.get("images"), dict) else {}
        for k in ("total", "localized", "prefetched", "failed", "skipped", "files"):
            if k in images_report:
                imgs[k] = images_report[k]
        imgs["offline_ready"] = bool(offline_ready)
        meta["images"] = imgs
    if extra:
        meta.update(extra)
    try:
        write_json_atomic(p, meta)
    except OSError:
        pass


def _source_base(item):
    src = item.get("source") if isinstance(item.get("source"), dict) else {}
    u = str(src.get("url") or src.get("label") or "")
    return u if re.match(r"^https?://", u or "", re.I) else "https://local.invalid/"


def _match_key(src, base_url):
    from services import web_capture as wc
    try:
        absu = wc.normalize_url(urljoin(base_url, unescape(src)))
        return prefetch_cache.asset_key(absu)
    except Exception:
        return ""


def _rewrite_body(body, mapping, base_url):
    """把正文中 URL 键在 mapping 中的图片替换为相对路径；返回 (新正文, 替换张数)。"""
    replaced = [0]

    def repl(m):
        rel = mapping.get(_match_key(m.group(2), base_url))
        if not rel:
            return m.group(0)
        replaced[0] += 1
        return f"![{m.group(1)}]({rel})"

    new_body = _MD_IMG_RE.sub(repl, str(body or ""))
    return new_body, replaced[0]


def retry_item_images(core, cfg, item_id, *, store=None, action="use_prefetch_cache"):
    """对已入库条目重试图片本地化（缓存优先 → 在线下载兜底）。

    下载阶段不持锁；提交阶段在 core.lock 内重新读取当前条目，确认未锁定、版本未变（CAS），
    资产写入最新条目目录并用 expected_version 更新正文，避免写入锁定条目或覆盖并发编辑。
    """
    from services import item_ops
    from services import web_capture as wc
    with core.lock:
        item = core.get_item(item_id)
        item_ops.ensure_unlocked(core, item_id, "重试本地化")
        folder = core._path_of(item_id)
    body = item.get("body") or ""
    base_url = _source_base(item)
    allow_private = bool(getattr(cfg, "allow_private_fetch", False))
    before = external_image_urls(body)
    if not before:
        return {"ok": True, "item_id": item_id, "status": "noop", "total": 0, "localized": 0,
                "prefetched": 0, "remaining": 0, "failed": [], "faults_resolved": 0,
                "version": item.get("version"), "message": "正文没有外链图片，无需本地化"}
    new_body, extras, rep = wc.localize_markdown_images(
        body, base_url, allow_private=allow_private, cache_core=core)
    remaining = len(external_image_urls(new_body))
    updated_ver = item.get("version")
    with core.lock:
        cur = core.get_item(item_id)
        item_ops.ensure_unlocked(core, item_id, "重试本地化")
        if int(cur.get("version") or 1) != int(item.get("version") or 1):
            raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
        folder = core._path_of(item_id)
        for rel, raw in (extras or {}).items():
            _write_asset(folder, rel, raw)
        if new_body != body:
            upd = core.update_item(item_id, {"body": new_body}, expected_version=cur.get("version"))
            updated_ver = upd.get("version")
            core.log("asset_localize",
                     f"重试图片本地化：{cur.get('title') or item_id}（成功 {rep.get('localized', 0)} / 共 {rep.get('total', 0)}，"
                     f"缓存命中 {rep.get('prefetched', 0)}，剩余外链 {remaining}）",
                     {"item_id": item_id, "total": rep.get("total", 0), "localized": rep.get("localized", 0),
                      "prefetched": rep.get("prefetched", 0), "remaining": remaining,
                      "failed": len(rep.get("failed") or []), "action": action})
        _update_capture_meta(folder, offline_ready=(remaining == 0), images_report=rep,
                             extra={"last_localize_at": now_iso()})
    resolved = 0
    if remaining == 0:
        resolved = PF.resolve_asset_faults_for_item(
            store, item_id, action=action, result="ok",
            notes=("重试本地化成功：" + ("命中预取缓存" if rep.get("prefetched") else "在线下载")))
    return {"ok": True, "item_id": item_id, "status": "localized" if new_body != body else "unchanged",
            "total": rep.get("total", 0), "localized": rep.get("localized", 0),
            "prefetched": rep.get("prefetched", 0), "remaining": remaining,
            "failed": rep.get("failed") or [], "skipped": rep.get("skipped") or [],
            "version": updated_ver, "faults_resolved": resolved}


def apply_browser_assets(core, item_id, assets, *, store=None, action="browser_refetch"):
    """接收浏览器现场取回的图片字节并替换正文外链。

    assets: [{url, mime?, data_b64 / base64 / data_url}]；按去签名归一化键匹配正文图片。
    """
    if not isinstance(assets, list) or not assets:
        raise ApiError("bad_request", "assets 必须是非空数组", 400)
    if len(assets) > MAX_BROWSER_ASSETS:
        raise ApiError("bad_request", f"单次最多补采 {MAX_BROWSER_ASSETS} 张图片", 400)
    from services import item_ops
    with core.lock:
        item = core.get_item(item_id)
        item_ops.ensure_unlocked(core, item_id, "浏览器补采图片")
        folder = core._path_of(item_id)
    body = item.get("body") or ""
    base_url = _source_base(item)
    before = len(external_image_urls(body))
    if before == 0:
        return {"ok": True, "item_id": item_id, "status": "noop", "received": 0, "replaced": 0,
                "remaining": 0, "version": item.get("version"), "faults_resolved": 0,
                "message": "正文没有外链图片，无需补采"}
    total_bytes = 0
    rejected = []
    pending = []                                   # (展示用 url, 归一化 key, 落盘 rel, b64 文本)；锁内再落盘
    for a in assets:
        if not isinstance(a, dict):
            rejected.append({"reason": "bad_item"})
            continue
        url = str(a.get("url") or "").strip()
        if not re.match(r"^https?://", url, re.I):
            rejected.append({"reason": "bad_url"})
            continue
        key = _match_key(url, base_url)
        if not key:
            rejected.append({"url": url[:120], "reason": "bad_url"})
            continue
        b64 = a.get("data_b64")
        if not b64 and a.get("data_url"):
            du = str(a.get("data_url") or "")
            b64 = du.split(",", 1)[1] if "," in du else ""
        if not b64 and a.get("base64"):
            b64 = a.get("base64")
        try:
            raw = base64.b64decode(str(b64 or ""), validate=False)
        except Exception:
            rejected.append({"url": url[:120], "reason": "bad_base64"})
            continue
        from services import web_capture as wc
        mime = str(a.get("mime") or "").split(";")[0].strip().lower()
        ext, ctype = _ext_for_mime(mime)
        if not ext:
            sniffed = sniff_image_mime(raw)
            ext, ctype = _ext_for_mime(sniffed)
        limit = wc.MAX_GIF_BYTES if ctype == "image/gif" else wc.image_limit_for(url, mime)
        if not raw or len(raw) > limit:
            rejected.append({"url": url[:120], "reason": "empty_or_too_large"})
            continue
        if not ext:
            rejected.append({"url": url[:120], "reason": "not_image"})
            continue
        total_bytes += len(raw)
        if total_bytes > MAX_BROWSER_BYTES:
            total_bytes -= len(raw)                # 超限的这张不计入已接收字节，后续较小图片仍可接受
            rejected.append({"url": url[:120], "reason": "batch_too_large"})
            continue
        digest = hashlib.sha256(raw).hexdigest()
        rel = f"附件/assets/{digest[:16]}.{ext}"
        pending.append((url[:120], key, rel, str(b64 or "")))
    mapping = {}
    accepted = 0
    with core.lock:
        cur = core.get_item(item_id)
        item_ops.ensure_unlocked(core, item_id, "浏览器补采图片")
        if int(cur.get("version") or 1) != int(item.get("version") or 1):
            raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
        folder = core._path_of(item_id)
        for u_display, key, rel, b64_text in pending:
            try:
                raw2 = base64.b64decode(b64_text, validate=False)
                _write_asset(folder, rel, raw2)
            except (ApiError, OSError):
                rejected.append({"url": u_display, "reason": "write_failed"})
                continue
            mapping[key] = rel
            accepted += 1
        new_body, replaced = _rewrite_body(body, mapping, base_url) if mapping else (body, 0)
        remaining = len(external_image_urls(new_body))
        updated_ver = cur.get("version")
        if replaced and new_body != body:
            upd = core.update_item(item_id, {"body": new_body}, expected_version=cur.get("version"))
            updated_ver = upd.get("version")
            core.log("asset_localize",
                     f"浏览器现场补采图片：{cur.get('title') or item_id}（收到 {accepted} 张，替换 {replaced} 处，剩余外链 {remaining}）",
                     {"item_id": item_id, "received": accepted, "replaced": replaced,
                      "remaining": remaining, "action": action})
        _update_capture_meta(folder, offline_ready=(remaining == 0), extra={"last_localize_at": now_iso()})
    resolved = 0
    if remaining == 0 and before > 0:
        resolved = PF.resolve_asset_faults_for_item(
            store, item_id, action=action, result="ok",
            notes=f"浏览器现场补采成功：{replaced} 处外链图片已本地化")
    return {"ok": True, "item_id": item_id, "status": "replaced" if replaced else "unchanged",
            "received": accepted, "replaced": replaced, "remaining": remaining,
            "rejected": rejected[:10], "version": updated_ver, "faults_resolved": resolved}
