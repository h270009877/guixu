# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 素材预取缓存（嗅探命中时先下载图片，采集时直接复用）。

背景：部分图片 CDN（如站酷 img.zcool.cn）使用带有效期的签名 URL；页面打开一段时间后签名过期，
等用户点“采集”时服务端再下载会得到 403（X-Tengine-Error: denied by req auth: expired timestamp）。
本模块在插件嗅探 / 自动学习被触发时（页面刚打开、签名仍新鲜）预先把正文图片下载到：

    归墟/data/临时/预取缓存/
        索引.json       # 归一化键 -> 文件、mime、大小、来源页、到期时间、命中次数
        <sha16>.<ext>   # 内容寻址的数据文件；与 附件/assets 命名一致，天然去重

采集时 localize_markdown_images 会优先查这里：命中就直接写入条目 附件/assets，不再联网。
缓存键做“去签名归一化”：域名 + 路径 + 稳定查询参数（去掉 k / t / token / sign / expires 等易变参数），
因此重新签名后的同一张图片仍能命中。

安全与资源边界：
  · 仅 http/https、走 web_capture 的 SSRF 地址校验与下载器（每次跳转都校验目标 IP）；
  · 仅图片（IMAGE_MIME_EXT），不预取视频 / 音频；单张上限 web_capture.image_limit_for（普通图片 800 MB、GIF 2000 MB，v0.20.9）；
  · 默认 TTL 24 小时、总容量上限 8000 MB（LRU 淘汰）、单页最多 2000 张；
  · 默认仅在“出站总开关已开启 + 当前知识库不是敏感库”时工作（与采集闸门一致）；
  · 测试进程默认关闭后台预取（GX_PREFETCH=1 可强制开启）；设置文件 设置/预取设置.json 可写 {"enabled": false}。
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from core import ApiError, now_iso, read_json, write_json_atomic
from services import page_modules

CACHE_SUBDIR = ("临时", "预取缓存")
INDEX_NAME = "索引.json"
TTL_HOURS = 24
MAX_CACHE_BYTES = 8000 * 1024 * 1024         # 8000MB（v0.20.9；原 500MB）
MAX_PREFETCH_IMAGES = 2000                   # 单页最多预取张数（与采集上限 web_capture.MAX_IMAGES 一致）
MAX_WORKERS = 4                              # 预取并发
MAX_ACTIVE_PAGES = 2                         # 同时执行的预取任务（其余立即返回 busy）
MAX_INFLIGHT_PER_PAGE = max(1, MAX_WORKERS // MAX_ACTIVE_PAGES)  # 每页最多保留的下载 Future
RETRY_ATTEMPTS = 2                           # 网络类失败最多尝试 2 次

_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_INDEX_LOCK = threading.RLock()
_INFLIGHT = set()
_INFLIGHT_LOCK = threading.Lock()
_JOB_SLOTS = threading.BoundedSemaphore(MAX_ACTIVE_PAGES)
# 任务的提交量由 _JOB_SLOTS 限制；下载的提交量由每页窗口限制，worker 总数固定为 MAX_WORKERS。
_JOB_POOL = ThreadPoolExecutor(max_workers=MAX_ACTIVE_PAGES, thread_name_prefix="gx-prefetch-job")
_DOWNLOAD_POOL = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="gx-prefetch-dl")

# 去掉会随时间/会话变化的签名参数（小写比较）
_VOLATILE_PARAMS = {
    "k", "t", "token", "sign", "signature", "sig", "expires", "expire", "expires_at", "exp",
    "policy", "key-pair-id", "auth_key", "authorization", "timestamp", "_",
    "x-oss-signature", "x-oss-expires", "x-oss-date", "x-oss-credential", "x-oss-security-token",
    "x-amz-signature", "x-amz-expires", "x-amz-date", "x-amz-credential", "x-amz-security-token",
    "x-goog-signature", "x-goog-expires", "x-goog-date", "x-goog-credential",
}


# ---------------- 配置与闸门 ----------------

def _settings_path(core):
    return os.path.join(core.root, "设置", "预取设置.json")


def prefetch_settings(core):
    raw = read_json(_settings_path(core), {}) if core is not None else {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "enabled": raw.get("enabled") is not False,
        "ttl_hours": float(raw.get("ttl_hours") or TTL_HOURS),
        "max_mb": int(raw.get("max_mb") or (MAX_CACHE_BYTES // 1024 // 1024)),
        "max_images": int(raw.get("max_images") or MAX_PREFETCH_IMAGES),
    }


def _in_test_process():
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    try:
        a0 = os.path.basename(sys.argv[0] or "").lower()
    except Exception:
        a0 = ""
    return a0.startswith(("test_", "pytest"))


def prefetch_enabled(core):
    """环境变量 GX_PREFETCH（1/0）优先；否则读设置文件；测试进程默认关闭。"""
    env = os.environ.get("GX_PREFETCH")
    if env is not None:
        return env.strip().lower() not in ("0", "false", "off", "no")
    if _in_test_process():
        return False
    return bool(prefetch_settings(core).get("enabled", True))


def egress_allowed(core):
    """与采集一致的出站闸门：总开关打开 且 当前知识库为通用库。返回 (ok, reason)。"""
    try:
        st = core.get_settings()
        if not st.get("outbound_enabled"):
            return False, "outbound_disabled"
        lib = core.current_library()
        eff = core.effective_egress(lib)
        if eff.get("mode") != "standard":
            return False, "library_sensitive"
        return True, ""
    except Exception:
        return False, "gate_error"


# ---------------- 缓存键与目录 ----------------

def cache_dir(core):
    return os.path.join(core.root, *CACHE_SUBDIR)


def _index_path(core):
    return os.path.join(cache_dir(core), INDEX_NAME)


def _ensure_dir(core):
    os.makedirs(cache_dir(core), exist_ok=True)


def asset_key(url):
    """去签名归一化键：域名 + 路径 + 稳定查询参数（排序）。同图不同签名得到同一键。"""
    try:
        u = urlsplit(str(url or "").strip())
    except Exception:
        return ""
    host = (u.hostname or "").lower()
    if not host or u.scheme.lower() not in ("http", "https"):
        return ""
    try:
        port = f":{u.port}" if u.port and u.port not in (80, 443) else ""
    except ValueError:
        return ""
    pairs = []
    for k, v in parse_qsl(u.query, keep_blank_values=True):
        if k.lower() in _VOLATILE_PARAMS:
            continue
        pairs.append((k, v))
    pairs.sort(key=lambda kv: (kv[0].lower(), kv[1]))
    norm = f"{u.scheme.lower()}://{host}{port}{u.path or '/'}"
    if pairs:
        norm += "?" + urlencode(pairs, doseq=True)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def _norm_for_index(url):
    try:
        u = urlsplit(str(url or ""))
        return f"{u.scheme}://{(u.hostname or '').lower()}{u.path or ''}"[:300]
    except Exception:
        return ""


def _load_index(core):
    idx = read_json(_index_path(core), None)
    if not isinstance(idx, dict) or not isinstance(idx.get("entries"), dict):
        idx = {"version": 1, "updated_at": now_iso(), "entries": {}}
    return idx


def _save_index(core, idx):
    idx["updated_at"] = now_iso()
    write_json_atomic(_index_path(core), idx)


def _parse_iso(s):
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(s))
    except Exception:
        return None


def _expired(entry, now_ts):
    exp = str(entry.get("expires_at") or "")
    dt = _parse_iso(exp)
    if dt is not None:
        try:
            return dt.timestamp() <= now_ts
        except Exception:
            return True
    return True


def _file_of(core, entry):
    name = os.path.basename(str(entry.get("file") or ""))
    if not name or name in (".", ".."):
        return ""
    return os.path.join(cache_dir(core), name)


def lookup(core, url, touch=True):
    """按 URL（去签名归一化）查缓存；命中且未过期返回索引条目副本，否则 None。"""
    key = asset_key(url)
    if not key or core is None:
        return None
    now_ts = time.time()
    with _INDEX_LOCK:
        idx = _load_index(core)
        ent = idx["entries"].get(key)
        if not isinstance(ent, dict):
            return None
        path = _file_of(core, ent)
        if not path or not os.path.isfile(path) or _expired(ent, now_ts):
            idx["entries"].pop(key, None)
            try:
                _save_index(core, idx)
            except OSError:
                pass
            return None
        try:
            if int(ent.get("bytes") or 0) > 0 and os.path.getsize(path) != int(ent.get("bytes") or 0):
                idx["entries"].pop(key, None)
                _save_index(core, idx)
                return None
        except OSError:
            return None
        out = dict(ent)
        if touch:
            out["hits"] = int(ent.get("hits") or 0) + 1
            out["last_used_at"] = now_iso()
            idx["entries"][key] = dict(ent, hits=out["hits"], last_used_at=out["last_used_at"])
            try:
                _save_index(core, idx)
            except OSError:
                pass
        return out


def lookup_bytes(core, url):
    """命中时返回 {"entry": 条目, "raw": 字节}；失败/过期返回 None。"""
    ent = lookup(core, url)
    if not ent:
        return None
    path = _file_of(core, ent)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    if not raw:
        return None
    return {"entry": ent, "raw": raw}


def put_bytes(core, url, raw, mime="", source_url=""):
    """写入 / 更新缓存条目（内容寻址文件名；按设置 TTL）。返回条目或 None。"""
    if core is None or not isinstance(raw, (bytes, bytearray)) or not raw:
        return None
    key = asset_key(url)
    if not key:
        return None
    try:
        from services import web_capture as wc
        ctype = str(mime or "").split(";")[0].strip().lower()
        ext = wc.IMAGE_MIME_EXT.get(ctype)
        if not ext:
            return None
        if len(raw) > wc.image_limit_for(url, ctype):
            return None
    except Exception:
        return None
    data = bytes(raw)
    digest = hashlib.sha256(data).hexdigest()
    fname = f"{digest[:16]}.{ext}"
    _ensure_dir(core)
    path = os.path.join(cache_dir(core), fname)
    if not os.path.isfile(path) or os.path.getsize(path) != len(data):
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            os.replace(tmp, path)
        except OSError:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            return None
    ttl_h = prefetch_settings(core).get("ttl_hours", TTL_HOURS)
    now_ts = time.time()
    from datetime import datetime
    exp = datetime.fromtimestamp(now_ts + float(ttl_h) * 3600).astimezone().replace(microsecond=0).isoformat()
    entry = {
        "key": key, "url": _norm_for_index(url), "file": fname, "mime": ctype, "ext": ext,
        "bytes": len(data), "sha256": "sha256:" + digest, "host": (urlsplit(str(url)).hostname or "").lower(),
        "source_url": str(source_url or "")[:300], "created_at": now_iso(), "last_used_at": now_iso(),
        "expires_at": exp, "hits": 0,
    }
    with _INDEX_LOCK:
        idx = _load_index(core)
        old = idx["entries"].get(key)
        if isinstance(old, dict):
            entry["hits"] = int(old.get("hits") or 0)
        idx["entries"][key] = entry
        try:
            _save_index(core, idx)
        except OSError:
            return None
    return entry


def cleanup(core, now_ts=None):
    """清理过期条目与超出容量的最久未用条目，并删除无引用文件。返回 {removed, kept, bytes, limit}。"""
    now_ts = time.time() if now_ts is None else float(now_ts)
    st = prefetch_settings(core)
    limit_bytes = max(1, int(st.get("max_mb") or 500)) * 1024 * 1024
    removed = 0
    with _INDEX_LOCK:
        idx = _load_index(core)
        entries = idx["entries"]
        for key in list(entries.keys()):
            ent = entries.get(key)
            if not isinstance(ent, dict):
                entries.pop(key, None)
                removed += 1
                continue
            path = _file_of(core, ent)
            if not path or not os.path.isfile(path) or _expired(ent, now_ts):
                entries.pop(key, None)
                removed += 1
        total = 0
        rows = []
        for key, ent in entries.items():
            path = _file_of(core, ent)
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            total += size
            rows.append((key, str(ent.get("last_used_at") or ent.get("created_at") or ""), size))
        if total > limit_bytes:
            rows.sort(key=lambda x: x[1])      # 最久未用优先淘汰
            for key, _ts, size in rows:
                if total <= limit_bytes:
                    break
                entries.pop(key, None)
                total -= size
                removed += 1
        referenced = {str(e.get("file") or "") for e in entries.values() if isinstance(e, dict)}
        try:
            for fn in os.listdir(cache_dir(core)):
                if fn == INDEX_NAME or fn in referenced or fn.endswith(".tmp"):
                    continue
                fp = os.path.join(cache_dir(core), fn)
                if os.path.isfile(fp):
                    try:
                        os.remove(fp)
                    except OSError:
                        pass
        except OSError:
            pass
        if removed:
            try:
                _save_index(core, idx)
            except OSError:
                pass
        return {"ok": True, "removed": removed, "kept": len(entries), "bytes": total, "limit_bytes": limit_bytes}


def stats(core):
    st = prefetch_settings(core)
    with _INDEX_LOCK:
        idx = _load_index(core)
        entries = idx["entries"]
        total = 0
        expired = 0
        now_ts = time.time()
        for ent in entries.values():
            if not isinstance(ent, dict):
                continue
            path = _file_of(core, ent)
            try:
                total += os.path.getsize(path) if path and os.path.isfile(path) else 0
            except OSError:
                pass
            if _expired(ent, now_ts):
                expired += 1
        return {"ok": True, "dir": cache_dir(core), "entries": len(entries), "expired": expired,
                "bytes": total, "limit_bytes": st["max_mb"] * 1024 * 1024, "ttl_hours": st["ttl_hours"],
                "max_images": st["max_images"], "enabled": st["enabled"]}


# ---------------- 页面预取 ----------------

def _image_urls_from_markdown(markdown, base_url, max_images):
    """从模块 Markdown 提取可下载的绝对图片 URL（去重、跳过 data:）。"""
    out, seen = [], set()
    for m in _MD_IMG_RE.finditer(markdown or ""):
        src = m.group(2)
        if not src or src.startswith("data:"):
            continue
        try:
            from services import web_capture as wc
            absu = wc.normalize_url(urljoin(base_url, unescape(src)))
        except Exception:
            continue
        key = asset_key(absu)
        if not key or key in seen:
            continue
        seen.add(key)
        if len(out) >= max_images:
            break
        out.append((absu, key))
    return out


def _default_fetcher(url, base_url="", allow_private=False):
    """用 web_capture 的下载器取一张图片并校验为图片类型；返回 (raw, mime)。"""
    from services import web_capture as wc
    last_err = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            final, _status, ctype, raw = wc._fetch_asset(
                url, allow_private=allow_private,
                timeout=wc.ASSET_TIMEOUT, referer=base_url)
            ctype = (ctype or "").split(";")[0].strip().lower()
            if not ctype:
                ctype = wc.IMG_EXT_MIME.get(os.path.splitext(urlsplit(final).path)[1].lower(), "")
            if ctype not in wc.IMAGE_MIME_EXT:
                raise ApiError("not_image", f"not_image:{ctype or 'unknown'}", 415)
            return raw, ctype
        except ApiError as e:
            last_err = e
            if e.code in ("fetch_timeout", "fetch_failed") and attempt + 1 < RETRY_ATTEMPTS:
                time.sleep(0.6)
                continue
            raise
    raise last_err or ApiError("fetch_failed", "图片下载失败", 502)


def _prefetch_page_locked(core, *, url, html, module_ids, source="auto-learn", allow_private=False,
                          fetcher=None, max_images=None):
    """执行已取得任务槽位的预取。返回报告；任何异常都转成 ok=False 不抛出。"""
    t0 = time.monotonic()
    report = {"ok": False, "source": source, "status": "skipped", "reason": "", "total": 0,
              "cached": 0, "downloaded": 0, "failed": 0, "bytes": 0, "errors": []}
    try:
        if not prefetch_enabled(core):
            report["reason"] = "disabled"
            return report
        ok_gate, gate_reason = egress_allowed(core)
        if not ok_gate:
            report["reason"] = gate_reason
            return report
        if not isinstance(html, str) or not html.strip():
            report["reason"] = "empty_html"
            return report
        from services import web_capture as wc
        try:
            norm = wc.normalize_url(url)
        except ApiError:
            report["reason"] = "bad_url"
            return report
        cfg = prefetch_settings(core)
        cap = max(1, int(max_images or cfg.get("max_images") or MAX_PREFETCH_IMAGES))
        try:
            pm = page_modules.collect(html, norm)
            sel, _unknown = pm.select([str(x) for x in (module_ids or [])])
        except Exception as e:
            report["reason"] = "collect_failed:" + e.__class__.__name__
            return report
        if not sel:
            report["reason"] = "no_modules"
            return report
        md = pm.markdown([m["id"] for m in sel])
        pairs = _image_urls_from_markdown(md, norm, cap)
        report["total"] = len(pairs)
        if not pairs:
            report["reason"] = "no_images"
            report["ok"] = True
            return report
        todo = []
        for absu, _key in pairs:
            hit = lookup(core, absu, touch=False)
            if hit:
                report["cached"] += 1
            else:
                todo.append(absu)
        if not todo:
            report["ok"] = True
            report["status"] = "cached"
            report["reason"] = "all_cached"
            report["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
            return report
        fetch = fetcher or _default_fetcher
        errs = []
        got_bytes = 0
        # 小批量提交并及时弹出已完成 Future：避免一次保留整页（最多 2000 张）下载结果；
        # 多页共享固定大小的 _DOWNLOAD_POOL，线程总数不会随并发预取调用增长。
        for start in range(0, len(todo), MAX_INFLIGHT_PER_PAGE):
            futs = {
                _DOWNLOAD_POOL.submit(fetch, absu, norm, allow_private): absu
                for absu in todo[start:start + MAX_INFLIGHT_PER_PAGE]
            }
            for fut in as_completed(futs):
                absu = futs.pop(fut)
                res = raw = mime = None
                try:
                    res = fut.result()
                    if isinstance(res, tuple) and len(res) == 2:
                        raw, mime = res
                    else:
                        raise ValueError("bad_fetcher_result")
                    ent = put_bytes(core, absu, raw, mime, source_url=norm)
                    if ent:
                        report["downloaded"] += 1
                        got_bytes += len(raw)
                    else:
                        report["failed"] += 1
                        errs.append({"url": absu[:160], "reason": "cache_reject"})
                except Exception as e:
                    report["failed"] += 1
                    code = getattr(e, "code", None) or e.__class__.__name__
                    errs.append({"url": absu[:160], "reason": str(code)[:40]})
                finally:
                    fut = res = raw = mime = None
        report["bytes"] = got_bytes
        report["errors"] = errs[:5]
        report["ok"] = True
        report["status"] = "prefetched" if report["downloaded"] else ("failed" if report["failed"] else "skipped")
        if report["downloaded"]:
            cleanup(core)
        report["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
        return report
    except Exception as e:                      # 预取是后台增强，绝不影响主流程
        report["reason"] = "error:" + e.__class__.__name__
        return report
    finally:
        if report.get("status") == "skipped" and report.get("ok") is False and not report.get("reason"):
            report["reason"] = "unknown"


def prefetch_page(core, *, url, html, module_ids, source="auto-learn", allow_private=False,
                  fetcher=None, max_images=None):
    """同步执行一次预取（供后台线程与测试调用）。返回报告；任何异常都转成 ok=False 不抛出。

    同时最多执行 MAX_ACTIVE_PAGES 个任务；槽位满时立即返回 busy，不创建线程、不排队积压。
    """
    t0 = time.monotonic()
    if not _JOB_SLOTS.acquire(blocking=False):
        return {"ok": False, "source": source, "status": "skipped", "reason": "busy", "total": 0,
                "cached": 0, "downloaded": 0, "failed": 0, "bytes": 0, "errors": [],
                "elapsed_ms": int((time.monotonic() - t0) * 1000)}
    try:
        return _prefetch_page_locked(core, url=url, html=html, module_ids=module_ids, source=source,
                                     allow_private=allow_private, fetcher=fetcher,
                                     max_images=max_images)
    finally:
        _JOB_SLOTS.release()


def schedule_prefetch(core, *, url, html, module_ids, source="auto-learn", allow_private=False,
                      device=None):
    """后台预取（不阻塞嗅探响应）。同一页面 + 同一模块选择同时只跑一个，全局任务数有上限。"""
    if not prefetch_enabled(core):
        return False
    if not isinstance(html, str) or not html.strip() or not module_ids:
        return False
    key = hashlib.sha256((str(url) + "|" + ",".join(str(x) for x in module_ids)).encode("utf-8")).hexdigest()[:24]
    with _INFLIGHT_LOCK:
        if key in _INFLIGHT:
            return False
        if not _JOB_SLOTS.acquire(blocking=False):
            return False
        _INFLIGHT.add(key)

    def _run():
        try:
            rep = _prefetch_page_locked(core, url=url, html=html, module_ids=module_ids,
                                        source=source, allow_private=allow_private)
            if rep.get("downloaded"):
                try:
                    core.log("asset_prefetch",
                             f"嗅探预取图片：成功 {rep['downloaded']} / 共 {rep['total']}（缓存命中 {rep['cached']}）",
                             {"url": str(url)[:200], "source": source, "total": rep["total"],
                              "downloaded": rep["downloaded"], "cached": rep["cached"],
                              "failed": rep.get("failed", 0), "bytes": rep.get("bytes", 0),
                              "device_id": (device or {}).get("device_id") or ""})
                except Exception:
                    pass
        finally:
            with _INFLIGHT_LOCK:
                _INFLIGHT.discard(key)
            _JOB_SLOTS.release()

    try:
        _JOB_POOL.submit(_run)
    except Exception:
        with _INFLIGHT_LOCK:
            _INFLIGHT.discard(key)
        _JOB_SLOTS.release()
        return False
    return True
