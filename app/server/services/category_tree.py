# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""目录层级（v0.20 增量）：把条目的分类变成可嵌套的目录树，类似语雀知识库目录。

- 目录用路径字符串表示，层级用 "/" 分隔，例如 "设计规范/包装规范"（最多 4 层，每段 1–20 字）。
- 目录清单持久化在 <知识库目录>/目录.json（空目录也能保留）；同时自动并入条目上已有的分类：
  即使 目录.json 丢失，也能从条目分类还原出全部目录层级。
- 条目的分类字段 category 存完整目录路径；未分类（"" / "未分类"）不出现在目录清单里。
- 改名 / 删除目录会同步移动其下（含子目录）的所有条目；目录内有已锁定条目时拒绝改动（409）。
"""
import os

from core import ApiError, now_iso, read_json, write_json_atomic
from services import item_ops

DIR_FILE = "目录.json"
MAX_DEPTH = 4
MAX_SEG = 20
MAX_PATH = 80
_BAD_CHARS = set('/\\:*?"<>|')
_RESERVED = {"未分类", ".", ".."}


def _seg(raw, label="目录名"):
    if raw is None:
        raise ApiError("bad_folder_name", f"{label}不能为空", 400)
    s = str(raw).strip()
    if not s or len(s) > MAX_SEG:
        raise ApiError("bad_folder_name", f"{label}长度需为 1–{MAX_SEG} 个字", 400)
    if s in _RESERVED:
        raise ApiError("bad_folder_name", f"{label}不能使用「{s}」", 400)
    if any(ch in _BAD_CHARS or ord(ch) < 32 for ch in s):
        raise ApiError("bad_folder_name", f"{label}不能包含 / \\ : * ? \" < > | 或控制字符", 400)
    if s != s.strip(" ."):
        raise ApiError("bad_folder_name", f"{label}不能以空格或点开头/结尾", 400)
    return s


def norm_path(path, label="目录名", allow_empty=False):
    """规范化目录路径（"/" 分隔）；非法返回 400。"""
    if path is None:
        path = ""
    s = str(path).strip()
    if not s:
        if allow_empty:
            return ""
        raise ApiError("bad_folder_name", f"{label}不能为空", 400)
    parts = [p for p in s.replace("\\", "/").split("/") if p.strip()]
    if not parts:
        if allow_empty:
            return ""
        raise ApiError("bad_folder_name", f"{label}不能为空", 400)
    if len(parts) > MAX_DEPTH:
        raise ApiError("bad_folder_name", f"目录最多 {MAX_DEPTH} 层", 400)
    out = "/".join(_seg(p, label) for p in parts)
    if len(out) > MAX_PATH:
        raise ApiError("bad_folder_name", f"目录路径过长（最多 {MAX_PATH} 字）", 400)
    return out


def _norm_cat(cat):
    """条目分类归一化：空 / 未分类 → ""；其它按路径规整（非法字符的旧值原样保留，仅去空白）。"""
    c = ("" if cat is None else str(cat)).strip()
    if c in ("", "未分类"):
        return ""
    try:
        return norm_path(c, "分类")
    except ApiError:
        return c


def _in_folder(cat, path):
    c = _norm_cat(cat)
    return c == path or c.startswith(path + "/")


def _lib_entry(core, library_id=None):
    reg = core._registry()
    lib_id = library_id or core.current_library()
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    if not entry:
        raise ApiError("library_not_found", "知识库不存在", 404)
    lib_dir = os.path.join(core.root, *entry["path"].split("/"))
    return lib_id, lib_dir


def _dir_file(lib_dir):
    return os.path.join(lib_dir, DIR_FILE)


def _stored(lib_dir):
    d = read_json(_dir_file(lib_dir), None)
    raw = d.get("folders") if isinstance(d, dict) else None
    out = []
    if isinstance(raw, list):
        for x in raw:
            try:
                p = norm_path(x)
            except ApiError:
                continue
            if p not in out:
                out.append(p)
    return out


def _with_prefixes(paths):
    out = []
    for p in paths:
        parts = p.split("/")
        for i in range(1, len(parts) + 1):
            q = "/".join(parts[:i])
            if q not in out:
                out.append(q)
    return out


def derived_folders(core, lib_id):
    """从条目分类推导目录（含各级父目录），保留条目里的出现顺序。"""
    paths = []
    for it in core.list_items(lib_id, limit=2000):
        c = _norm_cat(it.get("category"))
        if c:
            paths.append(c)
    return _with_prefixes(paths)


def all_folders(core, lib_id, lib_dir=None):
    if lib_dir is None:
        lib_id, lib_dir = _lib_entry(core, lib_id)
    out = _stored(lib_dir)
    for p in derived_folders(core, lib_id):
        if p not in out:
            out.append(p)
    return out


def _save(lib_dir, folders):
    write_json_atomic(_dir_file(lib_dir), {"version": 1, "updated_at": now_iso(), "folders": folders})


def _items_in(core, lib_id, path):
    out = []
    for it in core.list_items(lib_id, limit=2000):
        if _in_folder(it.get("category"), path):
            out.append(it)
    return out


def _locked_ids(core, items):
    out = []
    for it in items:
        try:
            if item_ops.lock_info(core, it["id"]).get("locked"):
                out.append(it["id"])
        except (ApiError, OSError):
            pass
    return out


def list_folders(core, library_id=None):
    lib_id, lib_dir = _lib_entry(core, library_id)
    return {"ok": True, "library_id": lib_id, "folders": all_folders(core, lib_id, lib_dir)}


def create_folder(core, payload):
    b = payload or {}
    lib_id, lib_dir = _lib_entry(core, b.get("library_id"))
    parent = norm_path(b.get("parent"), "上级目录", allow_empty=True)
    name = _seg(b.get("name"), "子目录名" if parent else "目录名")
    path = (parent + "/" + name) if parent else name
    if len(path) > MAX_PATH:
        raise ApiError("bad_folder_name", f"目录路径过长（最多 {MAX_PATH} 字）", 400)
    folders = all_folders(core, lib_id, lib_dir)
    if parent and parent not in folders:
        raise ApiError("folder_not_found", "上级目录不存在", 404)
    if path in folders:
        raise ApiError("folder_exists", f"目录「{path}」已存在", 409)
    folders.append(path)
    _save(lib_dir, folders)
    core.log("category_create", f"新建目录「{path}」", {"library_id": lib_id, "path": path})
    return {"ok": True, "path": path, "folders": folders}


def rename_folder(core, payload):
    b = payload or {}
    lib_id, lib_dir = _lib_entry(core, b.get("library_id"))
    path = norm_path(b.get("path"), "目录路径")
    new_name = _seg(b.get("new_name"), "新目录名")
    folders = all_folders(core, lib_id, lib_dir)
    if path not in folders:
        raise ApiError("folder_not_found", "目录不存在", 404)
    parent = path.rsplit("/", 1)[0] if "/" in path else ""
    new_path = (parent + "/" + new_name) if parent else new_name
    if new_path == path:
        return {"ok": True, "from": path, "to": path, "moved": 0, "folders": folders}
    if new_path in folders:
        raise ApiError("folder_exists", f"目录「{new_path}」已存在", 409)
    if any(f.startswith(new_path + "/") for f in folders):
        raise ApiError("folder_exists", f"目录「{new_path}」下已有子目录，请先改名或删除", 409)
    items = _items_in(core, lib_id, path)
    locked = _locked_ids(core, items)
    if locked:
        raise ApiError("folder_locked", f"目录内有 {len(locked)} 个已锁定条目，请先解锁后再重命名", 409)
    moved = 0
    for it in items:
        c = _norm_cat(it.get("category"))
        new_cat = new_path + c[len(path):]
        core.update_item(it["id"], {"category": new_cat})
        moved += 1
    nlist = []
    for f in folders:
        if f == path:
            nlist.append(new_path)
        elif f.startswith(path + "/"):
            nlist.append(new_path + f[len(path):])
        else:
            nlist.append(f)
    _save(lib_dir, nlist)
    core.log("category_rename", f"目录「{path}」改名为「{new_path}」（移动 {moved} 个条目）",
             {"library_id": lib_id, "from": path, "to": new_path, "moved": moved})
    return {"ok": True, "from": path, "to": new_path, "moved": moved, "folders": nlist}


def delete_folder(core, payload):
    b = payload or {}
    lib_id, lib_dir = _lib_entry(core, b.get("library_id"))
    path = norm_path(b.get("path"), "目录路径")
    folders = all_folders(core, lib_id, lib_dir)
    if path not in folders:
        raise ApiError("folder_not_found", "目录不存在", 404)
    items = _items_in(core, lib_id, path)
    locked = _locked_ids(core, items)
    if locked:
        raise ApiError("folder_locked", f"目录内有 {len(locked)} 个已锁定条目，请先解锁后再删除目录", 409)
    moved = 0
    for it in items:
        core.update_item(it["id"], {"category": ""})
        moved += 1
    nlist = [f for f in folders if not (f == path or f.startswith(path + "/"))]
    _save(lib_dir, nlist)
    core.log("category_delete", f"删除目录「{path}」（{moved} 个条目移到未分类）",
             {"library_id": lib_id, "path": path, "moved_to_uncat": moved})
    return {"ok": True, "path": path, "moved_to_uncat": moved, "folders": nlist}
