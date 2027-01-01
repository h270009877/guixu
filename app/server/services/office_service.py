# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""办公文件服务（v0.10.0）：新建 / 打开（解析 Office 原件） / 保存（重建 Office 原件 + 条目版本 + 正文预览）。

数据流：
  新建  POST /api/v1/items/new-file {kind: doc|sheet|draw|table|ppt, title, category, topic} → 生成标准 OOXML 原件放 附件/
  打开  GET  /api/v1/items/{id}/office → 直接解析 附件/ 里的原件（WPS / Office 外部改过也能读回最新内容）
  保存  PUT  /api/v1/items/{id}/office → 模型 → 重建原件（原子替换）→ 更新条目标题 / 正文预览 / 版本 → 记操作日志
清单.json 里的 office 字段记录办公文件类型与主文件名（不写进 正文.md，content_hash 仍只由标题 + 正文决定）。
"""
import hashlib
import json
import os
from core import clean_title, now_iso, read_json, strict_int, write_json_atomic
from errors import ApiError

from services import office_chart as OC
from services import office_board as OB
from services import office_doc as OD
from services import office_mind as OM
from services import office_sheet as OS
from services import office_slide as OSL
from services import office_table as OT
from services.office_common import KINDS, TYPE_TO_KIND


# ---------------- 清单 / 主文件定位 ----------------
def _meta_of(core, item_id, preloaded=None):
    """返回 (folder, fm, manifest, meta)。meta 缺失时按条目类型 + 附件后缀兜底识别（兼容 v0.9.1 旧条目）。
    preloaded=(folder, fm, manifest) 可由调用方传入（同一请求已读过条目文件时复用，避免重复读盘/重复定位目录）。"""
    if preloaded is not None:
        folder, fm, manifest = preloaded
    else:
        folder = core._path_of(item_id)
        fm, body, manifest = core._read_item(folder)
    if not isinstance(manifest, dict):
        manifest = {}
    meta = manifest.get("office")
    if isinstance(meta, dict) and meta.get("kind") in KINDS:
        rel = str(meta.get("file") or "").replace("\\", "/")
        parts = [p for p in rel.split("/") if p]
        if len(parts) == 2 and parts[0] == "附件" and parts[1] not in (".", "..") and not any(c in parts[1] for c in "/\\:\x00"):
            # 清单登记了办公主文件即按登记信息处理；文件是否还在由 load_office / save_office 报 office_file_missing（404）
            return folder, fm, manifest, meta
    kind = TYPE_TO_KIND.get(str(fm.get("type") or ""))
    if kind in KINDS:
        ext = KINDS[kind]["ext"]
        att = os.path.join(folder, "附件")
        found = ""
        if os.path.isdir(att):
            for nm in sorted(os.listdir(att)):
                if nm.lower().endswith(ext) and os.path.isfile(os.path.join(att, nm)):
                    found = nm
                    break
        if not found and kind in ("doc", "sheet"):
            # 旧版 docx / xlsx 文件名后缀一致，找不到就不算办公文件
            return folder, fm, manifest, None
        if found:
            return folder, fm, manifest, {"kind": kind, "file": "附件/" + found, "format": KINDS[kind]["format"],
                                          "ext": ext, "legacy": True}
    return folder, fm, manifest, None


def _file_abs(folder, meta):
    rel = str(meta.get("file") or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p]
    if len(parts) != 2 or parts[0] != "附件" or parts[1] in (".", "..") or any(c in parts[1] for c in "/\\:\x00"):
        return None
    p = os.path.join(folder, "附件", parts[1])
    return p if os.path.isfile(p) else None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _summary(folder, meta):
    kind = meta.get("kind")
    K = KINDS.get(kind) or {}
    rel = str(meta.get("file") or "").replace("\\", "/")
    p = _file_abs(folder, meta)
    size = os.path.getsize(p) if p else 0
    return {"kind": kind, "label": K.get("label", ""), "ext": K.get("ext", ""), "type": K.get("type", ""),
            "file": rel, "filename": os.path.basename(rel), "format": K.get("format", ""),
            "mime": K.get("mime", ""), "footer": K.get("footer", ""), "size": size,
            "saved": meta.get("saved") or None, "editable": kind in KINDS}


def office_summary(core, item, preloaded=None):
    """给 list / get_item 的返回项补 office 字段；不是办公文件则为 None。"""
    if not isinstance(item, dict) or not item.get("id"):
        return item
    try:
        folder, _fm, _manifest, meta = _meta_of(core, item["id"], preloaded=preloaded)
        item["office"] = _summary(folder, meta) if meta else None
    except (ApiError, OSError):
        item["office"] = None
    return item


def attach_office(core, item, preloaded=None):
    return office_summary(core, item, preloaded=preloaded)


# ---------------- 默认模型 / 解析 / 构建 ----------------
def _default_model(kind, title):
    if kind == "doc":
        return OD.default_doc_model(title)
    if kind == "sheet":
        return OS.default_sheet_model()
    if kind == "chart":
        return OC.default_chart_model(title)
    if kind == "mind":
        return OM.default_mind_model(title)
    if kind == "draw":
        return OSL.default_draw_model()
    if kind == "board":
        return OB.default_board_model(title)
    if kind == "table":
        return OT.default_table_model()
    return OSL.default_ppt_model(title)


def _parse(kind, data, folder, title):
    if kind == "doc":
        return OD.parse_docx_bytes(data, folder, title)
    if kind == "sheet":
        return OS.parse_xlsx_bytes(data)
    if kind == "chart":
        return OC.parse_chart_xlsx_bytes(data, title)
    if kind == "mind":
        return OM.parse_mind_xmind_bytes(data, title)
    if kind == "draw":
        return OSL.parse_draw_pptx_bytes(data, folder, title)
    if kind == "board":
        return OB.parse_board_drawio_bytes(data, title)
    if kind == "table":
        return OT.parse_table_xlsx_bytes(data, title)
    return OSL.parse_ppt_pptx_bytes(data, folder, title)


def _build(kind, model, folder, title):
    if kind == "doc":
        return OD.build_docx_bytes(model, folder)
    if kind == "sheet":
        return OS.build_xlsx_bytes(model, title)
    if kind == "chart":
        return OC.build_chart_xlsx_bytes(model, title)
    if kind == "mind":
        return OM.build_mind_xmind_bytes(model, title)
    if kind == "draw":
        return OSL.build_draw_pptx_bytes(model, folder, title)
    if kind == "board":
        return OB.build_board_drawio_bytes(model, title)
    if kind == "table":
        return OT.build_table_xlsx_bytes(model, title)
    return OSL.build_ppt_pptx_bytes(model, folder, title)


def _sanitize(kind, model, folder, title):
    if kind == "doc":
        return OD.sanitize_doc_model(model, folder, title)
    if kind == "sheet":
        return OS.sanitize_sheet_model(model)
    if kind == "chart":
        return OC.sanitize_chart_model(model, title)
    if kind == "mind":
        return OM.sanitize_mind_model(model, title)
    if kind == "draw":
        return OSL.sanitize_draw_model(model, folder)
    if kind == "board":
        return OB.sanitize_board_model(model, title)
    if kind == "table":
        return OT.sanitize_table_model(model)
    return OSL.sanitize_ppt_model(model, folder, title)


def _preview(kind, model, filename):
    if kind == "doc":
        return OD.doc_preview_md(model, filename)
    if kind == "sheet":
        return OS.sheet_preview_md(model, filename)
    if kind == "chart":
        return OC.chart_preview_md(model, filename)
    if kind == "mind":
        return OM.mind_preview_md(model, filename)
    if kind == "draw":
        return OSL.draw_preview_md(model, filename)
    if kind == "board":
        return OB.board_preview_md(model, filename)
    if kind == "table":
        return OT.table_preview_md(model, filename)
    return OSL.ppt_preview_md(model, filename)


# ---------------- 新建 ----------------
def create_office_item(core, payload):
    b = payload or {}
    kind = str(b.get("kind") or "").strip().lower()
    if kind not in KINDS:
        raise ApiError("bad_kind", "新建类型只能是 doc（文档）/ sheet（表格）/ chart（图表）/ draw（画图）/ table（数据表）/ mind（思维导图）/ board（画板）/ ppt（PPT）", 400)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("title_required", "文件标题必填", 400)
    if len(title) > 120:
        title = title[:120]
    category = str(b.get("category") or "").strip()
    topic = str(b.get("topic") or "").strip() or "通用"
    tags = b.get("tags")
    lib_id = b.get("library_id") or core.current_library()
    K = KINDS[kind]
    ext = K["ext"]
    fname = clean_title(title, 24) + ext
    model = _default_model(kind, title)
    # 默认模型不含图片资产，folder 传空串即可（如需解析资产只影响图片）
    data = _build(kind, model, "", title)
    body = _preview(kind, model, fname)
    item = core.create_item(
        lib_id, title, body, category=category, topic=topic, tags=tags, type=K["type"],
        extras={"附件/" + fname: data}, event_action="office_create",
        event_detail={"kind": kind, "file": fname, "format": K["format"]},
    )
    folder = core._path_of(item["id"])
    manifest = read_json(os.path.join(folder, "清单.json"), {}) or {}
    ts = now_iso()
    manifest["office"] = {"kind": kind, "file": "附件/" + fname, "format": K["format"], "ext": ext,
                          "created": ts, "saved": ts, "size": len(data)}
    write_json_atomic(os.path.join(folder, "清单.json"), manifest)
    core.log("office_create", f"新建{K['label']}：「{title}」→ 附件/{fname}", {"item_id": item["id"], "kind": kind,
                                                                               "file": fname, "library_id": lib_id})
    return core.get_item(item["id"])


# ---------------- 打开（解析原件） ----------------
def load_office(core, item_id):
    folder, fm, _manifest, meta = _meta_of(core, item_id)
    if not meta:
        raise ApiError("not_office_file", "该条目不是可编辑的办公文件", 400)
    kind = meta["kind"]
    p = _file_abs(folder, meta)
    if not p:
        raise ApiError("office_file_missing", "办公原件不存在：附件里的主文件可能已被移动或改名", 404)
    with open(p, "rb") as f:
        data = f.read()
    if len(data) > 30 * 1024 * 1024:
        raise ApiError("office_too_large", "办公原件超过 30 MB，暂不在归墟里内嵌编辑，可用 WPS / Office 打开", 413)
    try:
        model = _parse(kind, data, folder, fm.get("title") or "未命名")
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("office_parse_failed", f"无法读取办公原件（文件可能已损坏或不是有效的 {KINDS[kind]['mime']}）：{str(e)[:120]}", 422)
    try:
        locked = bool((read_json(os.path.join(folder, "清单.json"), {}) or {}).get("locked"))
    except Exception:
        locked = False
    return {"item_id": item_id, "title": fm.get("title") or "", "version": fm.get("version", 1),
            "readonly": locked, "file_sig": _sha(data), "model": model,
            "office": _summary(folder, meta)}


# ---------------- 保存（重建原件 + 更新条目） ----------------
def save_office(core, item_id, payload):
    from services.item_ops import ensure_unlocked
    b = payload or {}
    model_in = b.get("model")
    if not isinstance(model_in, dict):
        raise ApiError("bad_model", "缺少 model（办公文件内容模型）", 400)
    ensure_unlocked(core, item_id, "保存")
    folder, fm, manifest, meta = _meta_of(core, item_id)
    if not meta:
        raise ApiError("not_office_file", "该条目不是可编辑的办公文件", 400)
    kind = meta["kind"]
    K = KINDS[kind]
    # 并发 / 外部修改检查：版本号 + 文件指纹
    if b.get("expected_version") is not None:
        exp_ver = strict_int(b.get("expected_version"))
        if exp_ver is None:
            raise ApiError("bad_request", "expected_version 必须为整数", 400)
        if exp_ver != int(fm.get("version", 1)):
            raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
    old_path = _file_abs(folder, meta)
    if not old_path:
        raise ApiError("office_file_missing", "办公原件不存在：附件里的主文件可能已被移动或改名", 404)
    old_bytes = None
    old_rel = str(meta.get("file") or "").replace("\\", "/")
    with open(old_path, "rb") as f:
        old_bytes = f.read()
    want_sig = b.get("file_sig")
    if want_sig and old_bytes is not None and str(want_sig) != _sha(old_bytes):
        raise ApiError("office_changed", "附件里的办公原件已被外部程序修改，请关闭后重新打开再编辑，避免覆盖外部改动", 409)

    # 标题：文档编辑器里改了标题 → 同步条目标题与主文件名；其余类型沿用条目标题
    old_title = fm.get("title") or "未命名"
    new_title = old_title
    if kind in ("doc", "mind", "chart", "board") and isinstance(model_in.get("title"), str) and model_in.get("title").strip():
        new_title = model_in["title"].strip()[:120]
    fname = clean_title(new_title, 24) + K["ext"]
    new_rel = "附件/" + fname
    old_manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    try:
        model = _sanitize(kind, model_in, folder, new_title)
        if kind in ("doc", "mind", "chart", "board"):
            model["title"] = new_title
        data = _build(kind, model, folder, new_title)
        if not data:
            raise RuntimeError("生成的文件为空")
        body = _preview(kind, model, fname)
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("office_build_failed", f"保存失败：生成办公文件时出错（{str(e)[:140]}）", 400)

    target = os.path.join(folder, "附件", fname)
    ts = now_iso()
    new_meta = {"kind": kind, "file": new_rel, "format": K["format"], "ext": K["ext"],
                "created": meta.get("created") or ts, "saved": ts, "size": len(data)}
    item_updated = False
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
        manifest["office"] = new_meta
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        core.update_item(item_id, {"title": new_title, "body": body}, expected_version=fm.get("version", 1))
        item_updated = True
    except Exception:
        # 回滚：恢复旧原件与旧清单（尽力而为；核心更新失败时文件与清单还原）
        if not item_updated:
            try:
                if old_bytes is not None:
                    op = os.path.join(folder, "附件", os.path.basename(old_rel))
                    with open(op, "wb") as f:
                        f.write(old_bytes)
                np_ = os.path.join(folder, "附件", fname)
                # Windows 不区分大小写：仅改标题大小写时 op 与 np_ 是同一物理文件，
                # 上面已恢复旧内容，不能把刚恢复的原件再删除。
                same_physical = (os.path.normcase(os.path.realpath(op)) ==
                                 os.path.normcase(os.path.realpath(np_)))
                if old_rel != new_rel and not same_physical and os.path.isfile(np_):
                    os.remove(np_)
                write_json_atomic(os.path.join(folder, "清单.json"), old_manifest)
            except Exception:
                pass
        raise
    # 以下为收尾（清理旧文件名 / 写 office_save 事件 / 软件日志）：失败不影响已保存结果
    try:
        folder2 = core._path_of(item_id)
        old_file_now = os.path.join(folder2, "附件", os.path.basename(old_rel))
        if old_rel != new_rel:
            target_now = os.path.join(folder2, "附件", fname)
            # 大小写改名在 NTFS 上仍是同一文件，保留本次已保存的新内容。
            same_physical = (os.path.normcase(os.path.realpath(old_file_now)) ==
                             os.path.normcase(os.path.realpath(target_now)))
            if not same_physical and os.path.isfile(old_file_now):
                os.remove(old_file_now)
        manifest2 = read_json(os.path.join(folder2, "清单.json"), {}) or {}
        ev = core._item_event(folder2, "office_save", {"kind": kind, "file": fname, "bytes": len(data),
                                                     "version": int(fm.get("version", 1)) + 1})
        manifest2["log_head"] = ev["event_hash"]
        manifest2["office"] = new_meta
        write_json_atomic(os.path.join(folder2, "清单.json"), manifest2)
    except Exception:
        pass
    try:
        core.log("office_save", f"保存{K['label']}「{new_title}」（v{int(fm.get('version', 1)) + 1}，{len(data)} 字节）：附件/{fname}",
                 {"item_id": item_id, "kind": kind, "file": fname, "bytes": len(data)})
    except Exception:
        pass
    item = core.get_item(item_id)
    return {"item": item, "model": model, "office": _summary(core._path_of(item_id), new_meta),
            "file_sig": _sha(data), "version": item.get("version", 1)}
