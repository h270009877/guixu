# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""回收站（v0.20.5）：列出 / 还原 / 彻底删除 / 清空 各库的 99_回收站/。

条目「移入回收站」= 整夹移动到 <库>/99_回收站/<原文件夹名>__deleted_<时间戳>/（见 item_ops.delete_item），
本模块让用户能在界面里看到回收站入口并操作：
  · list_trash    列出本库回收站条目（标题 / 类型 / 原分类 / 主题 / 移入时间 / 占用大小）
  · restore_trash 还原：按 正文.md 头的分类 / 主题 / 创建日期 / 标题回到库目录（沿用 core._item_dir 规则），
                  重建索引、写条目事件 restore 与软件日志 trash_restore
  · purge_trash   彻底删除单个回收站条目（不可恢复）
  · empty_trash   清空本库回收站
名字只接受 99_回收站/ 下的一级目录名（禁止路径分隔符与 ..）。
"""
import os
import re
import shutil

from core import ApiError, now_iso, parse_md, read_json

TRASH_DIR = "99_回收站"
_STAMP_RE = re.compile(r"__deleted_(\d{8}_\d{6})(?:_(\d+))?$")


def _lib_entry(core, library_id=None):
    reg = core._registry()
    lib_id = library_id or core.current_library()
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    if not entry:
        raise ApiError("library_not_found", "知识库不存在", 404)
    return lib_id, entry.get("name") or "", os.path.join(core.root, *entry["path"].split("/"))


def _trash_dir(lib_dir):
    return os.path.join(lib_dir, TRASH_DIR)


def _clean_name(name):
    name = ("" if name is None else str(name)).strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or name != os.path.basename(name):
        raise ApiError("bad_trash_name", "回收站条目名不合法", 400)
    return name


def _dir_size(path):
    total = 0
    for dp, _dns, fns in os.walk(path):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return total


def _deleted_at(name):
    m = _STAMP_RE.search(name)
    if not m:
        return ""
    s = m.group(1)
    return f"{s[0:4]}-{s[4:6]}-{s[6:8]}T{s[9:11]}:{s[11:13]}:{s[13:15]}"


def _is_entry_dir(folder):
    return os.path.isdir(folder) and (
        os.path.isfile(os.path.join(folder, "正文.md")) or os.path.isfile(os.path.join(folder, "清单.json")))


def _read_entry(folder, name):
    fm, mf = {}, {}
    p = os.path.join(folder, "正文.md")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                fm, _body = parse_md(f.read())
        except Exception:  # noqa: BLE001 —— 正文头损坏仍尽量列出来，还原时再报 400
            fm = {}
    raw = read_json(os.path.join(folder, "清单.json"), {})
    if isinstance(raw, dict):
        mf = raw
    item_id = str(fm.get("id") or mf.get("id") or "")
    title = str(fm.get("title") or mf.get("title") or name)
    return {
        "name": name,
        "item_id": item_id,
        "title": title,
        "type": str(fm.get("type") or mf.get("type") or ""),
        "category": str(fm.get("category") or mf.get("category") or ""),
        "topic": str(fm.get("topic") or mf.get("topic") or ""),
        "security_level": str(fm.get("security_level") or mf.get("security_level") or "public"),
        "created": str(fm.get("created") or mf.get("created") or ""),
        "updated": str(fm.get("updated") or mf.get("updated") or ""),
        "deleted": _deleted_at(name),
        "size": _dir_size(folder),
        "has_body": bool(fm.get("id")),
    }


def _locate(core, lib_dir, name):
    nm = _clean_name(name)
    folder = os.path.join(_trash_dir(lib_dir), nm)
    if not os.path.isdir(folder):
        raise ApiError("trash_not_found", "回收站里没有这个条目（可能已还原或已彻底删除）", 404)
    return nm, folder


def list_trash(core, library_id=None):
    """列出当前（或指定）知识库回收站里的条目；按移入时间倒序。"""
    lib_id, _lib_name, lib_dir = _lib_entry(core, library_id)
    trash = _trash_dir(lib_dir)
    entries = []
    if os.path.isdir(trash):
        for name in os.listdir(trash):
            folder = os.path.join(trash, name)
            if _is_entry_dir(folder):
                entries.append(_read_entry(folder, name))
    entries.sort(key=lambda e: (e.get("deleted") or "", e.get("name") or ""), reverse=True)
    return {"ok": True, "library_id": lib_id, "count": len(entries), "entries": entries}


def restore_trash(core, payload=None):
    """还原回收站条目：按 正文.md 的分类 / 主题 / 创建日期 / 标题放回库目录，重建索引。"""
    b = payload or {}
    lib_id, lib_name, lib_dir = _lib_entry(core, b.get("library_id"))
    name, folder = _locate(core, lib_dir, b.get("name"))
    entry = _read_entry(folder, name)
    item_id = entry.get("item_id") or ""
    if not item_id:
        raise ApiError("bad_trash_entry", "回收站条目缺少 正文.md / 条目 ID，无法还原", 400)
    if core.db.execute("SELECT 1 FROM docs WHERE id=?", (item_id,)).fetchone():
        raise ApiError("item_exists", "同一条目 ID 已在知识库中，不能重复还原", 409)
    title = entry.get("title") or item_id
    fm = {"id": item_id, "title": title, "category": entry.get("category") or "",
          "topic": entry.get("topic") or "通用", "created": entry.get("created") or now_iso()}
    target = core._item_dir(lib_dir, lib_name, fm)
    if os.path.exists(target):
        n = 2
        while os.path.exists(f"{target}_r{n}"):
            n += 1
        target = f"{target}_r{n}"
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(folder, target)
    try:
        core._item_event(target, "restore", {"from_trash": name})
    except Exception:  # noqa: BLE001 —— 事件写入失败不影响还原结果
        pass
    core.reindex()
    rel = os.path.relpath(target, core.root).replace("\\", "/")
    core.log("trash_restore", f"从回收站还原：「{title}」",
             {"item_id": item_id, "from_trash": name, "restored_to": rel, "library_id": lib_id})
    return {"ok": True, "library_id": lib_id, "item_id": item_id, "title": title,
            "category": entry.get("category") or "", "restored_to": rel}


def purge_trash(core, payload=None):
    """彻底删除回收站里的单条（不可恢复）。"""
    b = payload or {}
    lib_id, _lib_name, lib_dir = _lib_entry(core, b.get("library_id"))
    name, folder = _locate(core, lib_dir, b.get("name"))
    entry = _read_entry(folder, name)
    try:
        shutil.rmtree(folder)
    except OSError as e:
        raise ApiError("trash_purge_failed", f"彻底删除失败：{e}", 500)
    core.log("trash_purge", f"彻底删除回收站条目：「{entry.get('title') or name}」",
             {"item_id": entry.get("item_id") or "", "name": name, "library_id": lib_id})
    return {"ok": True, "library_id": lib_id, "name": name, "title": entry.get("title") or name}


def empty_trash(core, payload=None):
    """清空本库回收站（不可恢复）。"""
    b = payload or {}
    lib_id, _lib_name, lib_dir = _lib_entry(core, b.get("library_id"))
    trash = _trash_dir(lib_dir)
    removed = 0
    if os.path.isdir(trash):
        for name in os.listdir(trash):
            folder = os.path.join(trash, name)
            if not _is_entry_dir(folder):
                continue
            try:
                shutil.rmtree(folder)
                removed += 1
            except OSError as e:
                core.log("trash_empty_failed", f"清空回收站时删除失败：{name}",
                         {"name": name, "error": str(e)[:200], "library_id": lib_id})
    core.log("trash_empty", f"清空回收站（{removed} 个条目）", {"removed": removed, "library_id": lib_id})
    return {"ok": True, "library_id": lib_id, "removed": removed}
