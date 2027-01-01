# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""知识文档正文内的办公块（v0.11.0）。

概念：知识文档是「圈」，办公内容（文档 / 表格 / 画图 / 数据表 / PPT）只长在圈的正文里。
  · 每一块在所属知识文档的 正文.md 里占一行标记：<!--office-block:blk_xxxxxxxx-->
    卡片位置 = 标记在正文里的顺序；条目本身仍是普通知识文档（不新建条目、不改条目类型、不替换圈）。
  · 块的清单记在条目 清单.json 的 office_blocks 数组（id / kind / title / file / version / preview …），
    原件是标准 OOXML（.docx / .xlsx / .pptx），放这篇知识文档自己的 附件/ 目录，WPS / Microsoft Office 可直接打开。
  · 接口（routers/items.py）：
      POST   /items/{item_id}/office-blocks {kind, title}                 在正文末尾插入一块
      GET    /items/{item_id}/office-blocks/{block_id}                    打开（解析原件）
      PUT    /items/{item_id}/office-blocks/{block_id} {model, expected_version, file_sig, expected_item_version?}  保存（重建原件）
      expected_item_version 可选：仅当正文条目仍处于调用方保存前拿到的版本时才写入，
      避免“块保存把条目版本推进后，再用旧正文覆盖另一个窗口刚保存的新版本”。
      DELETE /items/{item_id}/office-blocks/{block_id}                    删除（移出正文 + 删原件）
"""
import json
import os
import re

from core import clean_title, now_iso, read_json, strict_int, write_json_atomic
from errors import ApiError

from services import office_mind as OM
from services import office_service as OSVC
from services.office_common import KINDS, MAX_BLOCKS, new_id, to_int

BID_RE = re.compile(r"^blk_[a-z0-9]{4,32}$")
MARKER_LINE_RE = re.compile(r"^[ \t]*<!--\s*office-block:(blk_[a-z0-9]{4,32})\s*-->[ \t]*$")


def marker(bid):
    return f"<!--office-block:{bid}-->"


def _norm_body(body):
    return str(body or "").replace("\r\n", "\n").replace("\r", "\n")


def _blocks(manifest):
    """读清单里的办公块数组（过滤非法项）。"""
    out = []
    for b in (manifest or {}).get("office_blocks") or []:
        if (isinstance(b, dict) and isinstance(b.get("id"), str) and BID_RE.match(b["id"])
                and b.get("kind") in KINDS):
            out.append(b)
    return out


def _find(manifest, block_id):
    for b in _blocks(manifest):
        if b["id"] == block_id:
            return b
    return None


def _read(core, item_id):
    folder = core._path_of(item_id)
    fm, body, manifest = core._read_item(folder)
    if not isinstance(manifest, dict):
        manifest = {}
    return folder, fm, _norm_body(body), manifest


def _fname(title, bid, ext):
    """块原件文件名：块-<标题前16字>-<块ID后4位><后缀>，与知识文档标题无关，避免重名。"""
    return f"块-{clean_title(title, 16)}-{bid[-4:]}{ext}"


def _insert_marker(body, bid):
    b = _norm_body(body).rstrip()
    return (b + "\n\n" if b else "") + marker(bid) + "\n"


def _remove_marker(body, bid):
    text = _norm_body(body)
    text = re.sub(r"(?m)^[ \t]*<!--\s*office-block:" + re.escape(bid) + r"\s*-->[ \t]*\n?", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip("\n")
    return (text + "\n") if text else ""


def _preview_text(kind, model, fname):
    """块卡片上显示的纯文本摘要（≤260 字）：由预览 Markdown 去掉标记得到。"""
    try:
        md = OSVC._preview(kind, model, fname)
    except Exception:
        return ""
    lines = [ln for ln in str(md or "").splitlines() if ln.strip() and not ln.lstrip().startswith(">")
             and not re.fullmatch(r"[\s|:\-]+", ln)]
    txt = "\n".join(lines)
    txt = re.sub(r"!\[([^\]]*)\]\([^)]*\)", "", txt)
    txt = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", txt)
    txt = re.sub(r"`([^`]*)`", r"\1", txt)
    txt = re.sub(r"[#*_>|]+", " ", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", " / ", txt).strip()
    txt = re.sub(r"\n+", " / ", txt)
    return txt[:260] + ("…" if len(txt) > 260 else "")


def _summary(folder, b):
    s = OSVC._summary(folder, b)
    bv = to_int(b.get("version"), 1, 1)
    s.update({"id": b.get("id"), "title": b.get("title") or s.get("filename") or "",
              "version": bv, "block_version": bv, "preview": b.get("preview") or "",
              "created": b.get("created") or None})
    return s


def attach_blocks(core, item, preloaded=None):
    """给 get_item / list / create 返回项补 office_blocks（正文里挂着的办公块摘要数组）。
    preloaded=(folder, manifest) 可由调用方传入（同一请求已读过条目文件时复用）。"""
    if isinstance(item, dict) and item.get("id"):
        try:
            if preloaded is not None:
                folder, mf = preloaded
            else:
                folder = core._path_of(item["id"])
                mf = read_json(os.path.join(folder, "清单.json"), {}) or {}
            if not isinstance(mf, dict):
                mf = {}
            item["office_blocks"] = [_summary(folder, b) for b in _blocks(mf)]
        except (ApiError, OSError):
            item["office_blocks"] = []
    return item


def _new_bid(folder, blocks, title, ext):
    for _ in range(30):
        bid = new_id("blk")
        if not any(x["id"] == bid for x in blocks) and not os.path.exists(os.path.join(folder, "附件", _fname(title, bid, ext))):
            return bid
    raise ApiError("office_build_failed", "无法生成办公块标识，请重试", 500)


# ---------------- 创建（在正文末尾插入一块） ----------------
def create_block(core, item_id, payload):
    from services.item_ops import ensure_unlocked
    b = payload or {}
    kind = str(b.get("kind") or "").strip().lower()
    if kind not in KINDS:
        raise ApiError("bad_kind", "办公块类型只能是 doc（文档）/ sheet（表格）/ chart（图表）/ draw（画图）/ table（数据表）/ mind（思维导图）/ board（画板）/ ppt（PPT）", 400)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("title_required", "办公块标题必填", 400)
    title = title[:120]
    ensure_unlocked(core, item_id, "新建办公块")
    folder, fm, body, manifest = _read(core, item_id)
    blocks = _blocks(manifest)
    if len(blocks) >= MAX_BLOCKS:
        raise ApiError("too_many_blocks", f"这篇知识文档最多插入 {MAX_BLOCKS} 个办公块", 400)
    K = KINDS[kind]
    ext = K["ext"]
    bid = _new_bid(folder, blocks, title, ext)
    fname = _fname(title, bid, ext)
    model = OSVC._default_model(kind, title)
    # 默认模型不含图片资产，folder 传空串即可
    data = OSVC._build(kind, model, "", title)
    if not data:
        raise ApiError("office_build_failed", "生成办公原件失败", 500)
    ts = now_iso()
    meta = {"id": bid, "kind": kind, "title": title, "file": "附件/" + fname, "format": K["format"], "ext": ext,
            "version": 1, "created": ts, "saved": ts, "size": len(data),
            "preview": _preview_text(kind, model, fname)}
    target = os.path.join(folder, "附件", fname)
    old_manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    new_body = _insert_marker(body, bid)
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
        manifest["office_blocks"] = blocks + [meta]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        item = core.update_item(item_id, {"body": new_body}, expected_version=fm.get("version", 1))
    except Exception:
        # 回滚：删掉刚写的原件、恢复清单
        try:
            if os.path.isfile(target):
                os.remove(target)
            write_json_atomic(os.path.join(folder, "清单.json"), old_manifest)
        except OSError:
            pass
        raise
    # 收尾：条目事件 + 软件日志（失败不影响已创建结果）
    try:
        folder2 = core._path_of(item_id)
        mf2 = read_json(os.path.join(folder2, "清单.json"), {}) or {}
        ev = core._item_event(folder2, "office_block_create", {"block_id": bid, "kind": kind, "file": fname, "title": title})
        mf2["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder2, "清单.json"), mf2)
    except Exception:
        pass
    try:
        core.log("office_block_create",
                 f"知识文档「{fm.get('title', item_id)}」正文内新建{K['label']}块：「{title}」→ 附件/{fname}",
                 {"item_id": item_id, "block_id": bid, "kind": kind, "file": fname})
    except Exception:
        pass
    return {"item": item, "block": _summary(core._path_of(item_id), meta), "block_id": bid}


# ---------------- 打开（解析原件） ----------------
def load_block(core, item_id, block_id):
    folder, fm, _body, manifest = _read(core, item_id)
    meta = _find(manifest, block_id)
    if not meta:
        raise ApiError("office_block_missing", "办公块不存在：可能已从正文删除", 404)
    kind = meta["kind"]
    p = OSVC._file_abs(folder, meta)
    if not p:
        raise ApiError("office_file_missing", "办公原件不存在：附件里的块文件可能已被移动或改名", 404)
    with open(p, "rb") as f:
        data = f.read()
    if len(data) > 30 * 1024 * 1024:
        raise ApiError("office_too_large", "办公原件超过 30 MB，暂不在归墟里内嵌编辑，可用 WPS / Office 打开", 413)
    try:
        model = OSVC._parse(kind, data, folder, meta.get("title") or "未命名")
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("office_parse_failed",
                       f"无法读取办公原件（文件可能已损坏或不是有效的 {KINDS[kind]['mime']}）：{str(e)[:120]}", 422)
    locked = bool(manifest.get("locked"))
    return {"item_id": item_id, "block_id": block_id,
            "title": meta.get("title") or fm.get("title") or "", "owner_title": fm.get("title") or "",
            "version": to_int(meta.get("version"), 1, 1), "item_version": fm.get("version", 1),
            "readonly": locked, "file_sig": OSVC._sha(data), "model": model, "office": _summary(folder, meta)}


# ---------------- 保存（重建原件 + 知识文档版本 + 块摘要） ----------------
def save_block(core, item_id, block_id, payload):
    from services.item_ops import ensure_unlocked
    b = payload or {}
    model_in = b.get("model")
    if not isinstance(model_in, dict):
        raise ApiError("bad_model", "缺少 model（办公块内容模型）", 400)
    ensure_unlocked(core, item_id, "保存")
    folder, fm, body, manifest = _read(core, item_id)
    meta = _find(manifest, block_id)
    if not meta:
        raise ApiError("office_block_missing", "办公块不存在：可能已从正文删除", 404)
    # 内联保存会在正文 PATCH 之前先保存办公块。调用方传入开始保存时看到的
    # 条目版本；若别人已经改过正文，必须在任何文件写入之前拒绝，不能先 bump 版本再覆盖。
    if b.get("expected_item_version") is not None:
        want_item_ver = strict_int(b.get("expected_item_version"))
        if want_item_ver is None:
            raise ApiError("bad_request", "expected_item_version 必须为整数", 400)
        if want_item_ver != to_int(fm.get("version"), 1, 1):
            raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
    kind = meta["kind"]
    K = KINDS[kind]
    # 并发 / 外部修改检查：块版本号 + 块原件指纹
    if b.get("expected_version") is not None:
        exp_ver = strict_int(b.get("expected_version"))
        if exp_ver is None:
            raise ApiError("bad_request", "expected_version 必须为整数", 400)
        if exp_ver != to_int(meta.get("version"), 1, 1):
            raise ApiError("version_conflict", "办公块已被修改（版本不一致），请重新打开后再编辑", 409)
    old_path = OSVC._file_abs(folder, meta)
    if not old_path:
        raise ApiError("office_file_missing", "办公原件不存在：附件里的块文件可能已被移动或改名", 404)
    with open(old_path, "rb") as f:
        old_bytes = f.read()
    want_sig = b.get("file_sig")
    if want_sig and str(want_sig) != OSVC._sha(old_bytes):
        raise ApiError("office_changed", "附件里的办公原件已被外部程序修改，请关闭后重新打开再编辑，避免覆盖外部改动", 409)

    # 块标题：文档块的标题来自编辑器里改的文档标题；其余类型沿用块标题
    old_title = meta.get("title") or "未命名"
    new_title = old_title
    if kind == "mind":
        r_in = model_in.get("root")
        cand = r_in.get("title") if isinstance(r_in, dict) and isinstance(r_in.get("title"), str) else None
        cand = cand if (cand and cand.strip()) else (model_in.get("title") if isinstance(model_in.get("title"), str) else "")
        if cand and cand.strip():
            new_title = OM.clean_node_title(cand, old_title)[:120]
    elif kind in ("doc", "chart") and isinstance(model_in.get("title"), str) and model_in.get("title").strip():
        new_title = model_in["title"].strip()[:120]
    fname = _fname(new_title, block_id, K["ext"])
    new_rel = "附件/" + fname
    old_rel = str(meta.get("file") or "").replace("\\", "/")
    old_manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    try:
        model = OSVC._sanitize(kind, model_in, folder, new_title)
        if kind in ("doc", "mind", "chart"):
            model["title"] = new_title
        data = OSVC._build(kind, model, folder, new_title)
        if not data:
            raise RuntimeError("生成的文件为空")
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("office_build_failed", f"保存失败：生成办公文件时出错（{str(e)[:140]}）", 400)

    target = os.path.join(folder, "附件", fname)
    ts = now_iso()
    new_meta = dict(meta)
    new_meta.update({"title": new_title, "file": new_rel, "kind": kind, "format": K["format"], "ext": K["ext"],
                     "version": to_int(meta.get("version"), 1, 1) + 1, "saved": ts, "size": len(data),
                     "preview": _preview_text(kind, model, fname)})
    blocks = _blocks(manifest)
    new_manifest = dict(manifest)
    new_manifest["office_blocks"] = [new_meta if x["id"] == block_id else x for x in blocks]
    item_updated = False
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
        write_json_atomic(os.path.join(folder, "清单.json"), new_manifest)
        # 知识文档本身版本 +1（正文内容不变，只表示「这篇知识文档被更新」；版本快照照常写入）
        item = core.update_item(item_id, {"body": body}, expected_version=fm.get("version", 1))
        item_updated = True
    except Exception:
        # 回滚：恢复旧原件与旧清单（核心更新失败时文件与清单还原）
        if not item_updated:
            try:
                op = os.path.join(folder, "附件", os.path.basename(old_rel))
                with open(op, "wb") as f:
                    f.write(old_bytes)
                if old_rel != new_rel:
                    np_ = os.path.join(folder, "附件", fname)
                    if os.path.isfile(np_):
                        os.remove(np_)
                write_json_atomic(os.path.join(folder, "清单.json"), old_manifest)
            except Exception:
                pass
        raise
    # 以下收尾（清理旧文件名 / 块保存事件 / 软件日志）：失败不影响已保存结果
    try:
        folder2 = core._path_of(item_id)
        if old_rel != new_rel:
            oldp = os.path.join(folder2, "附件", os.path.basename(old_rel))
            if os.path.isfile(oldp):
                os.remove(oldp)
        mf2 = read_json(os.path.join(folder2, "清单.json"), {}) or {}
        ev = core._item_event(folder2, "office_block_save", {
            "block_id": block_id, "kind": kind, "file": fname, "bytes": len(data),
            "block_version": new_meta["version"], "version": int(fm.get("version", 1)) + 1})
        mf2["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder2, "清单.json"), mf2)
    except Exception:
        pass
    try:
        core.log("office_block_save",
                 f"保存知识文档「{fm.get('title', item_id)}」正文内{K['label']}块「{new_title}」（块 v{new_meta['version']}，{len(data)} 字节）：附件/{fname}",
                 {"item_id": item_id, "block_id": block_id, "kind": kind, "file": fname, "bytes": len(data)})
    except Exception:
        pass
    folder3 = core._path_of(item_id)
    blk = _summary(folder3, new_meta)
    return {"item": item, "block": blk, "office": blk, "model": model, "file_sig": OSVC._sha(data),
            "version": new_meta["version"], "title": new_title, "owner_title": fm.get("title") or "",
            "item_version": item.get("version", 1)}


# ---------------- 删除（移出正文 + 删原件 + 清单移除） ----------------
def delete_block(core, item_id, block_id):
    from services.item_ops import ensure_unlocked
    ensure_unlocked(core, item_id, "删除办公块")
    folder, fm, body, manifest = _read(core, item_id)
    meta = _find(manifest, block_id)
    if not meta:
        raise ApiError("office_block_missing", "办公块不存在：可能已从正文删除", 404)
    old_manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    new_body = _remove_marker(body, block_id)
    new_manifest = dict(manifest)
    new_manifest["office_blocks"] = [x for x in _blocks(manifest) if x["id"] != block_id]
    try:
        write_json_atomic(os.path.join(folder, "清单.json"), new_manifest)
        item = core.update_item(item_id, {"body": new_body}, expected_version=fm.get("version", 1))
    except Exception:
        try:
            write_json_atomic(os.path.join(folder, "清单.json"), old_manifest)
        except Exception:
            pass
        raise
    # 删除原件（失败不阻断：块已从正文与清单移除）
    try:
        p = OSVC._file_abs(folder, meta)
        if p and os.path.isfile(p):
            os.remove(p)
    except OSError:
        pass
    try:
        folder2 = core._path_of(item_id)
        mf2 = read_json(os.path.join(folder2, "清单.json"), {}) or {}
        ev = core._item_event(folder2, "office_block_delete", {
            "block_id": block_id, "kind": meta.get("kind"), "title": meta.get("title") or ""})
        mf2["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder2, "清单.json"), mf2)
    except Exception:
        pass
    try:
        kind = meta.get("kind")
        label = (KINDS.get(kind) or {}).get("label", "办公")
        core.log("office_block_delete",
                 f"删除知识文档「{fm.get('title', item_id)}」正文内{label}块：「{meta.get('title') or ''}」",
                 {"item_id": item_id, "block_id": block_id, "kind": kind})
    except Exception:
        pass
    return {"item": item, "block_id": block_id}
