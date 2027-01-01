# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""v0.15.0 · 条目历史版本（只读列表 / 单版本读取 / 恢复为新版本）。

数据来源：条目目录下的 `版本/vNNNN.md`（每次保存时由 core.update_item / 创建时写下的完整快照，YAML 头 + 正文）。
设计要点：
  · 列表与读取只读扫描 `版本/`，不改任何文件；缺当前版本快照时用 `正文.md` 兜底补上「当前版本」一条。
  · 恢复 = 把旧快照的「正文」当作新修改交给 core.update_item：版本号 +1、写新快照 v(N+1)、写 清单.json / 索引 / 日志，
    旧快照一份都不删；标题 / 分类 / 主题 / 标签等元数据保持当前值不变（只恢复正文）。
  · 恢复前校验：锁定条目拒绝（409 item_locked）；expected_version 与当前版本不一致拒绝（409 version_conflict），与 PATCH 口径一致。
  · 恢复成功追加条目事件 `version_restore`（记录 restored_from / version / via），与哈希链日志并存。
"""
import hashlib
import os
import re
from datetime import datetime

from core import parse_md, strict_int, read_json, write_json_atomic
from errors import ApiError
from services import item_ops

_VER_FILE_RE = re.compile(r"^v(\d{4,})\.md$")


def _versions_dir(folder):
    return os.path.join(folder, "版本")


def _plain_chars(body):
    """与前端详情「N 字」一致：去掉所有空白后的字符数。"""
    return len(re.sub(r"\s+", "", body or ""))


def _read_text(full):
    with open(full, "r", encoding="utf-8") as f:
        return f.read()


def _sha256_text(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mtime_iso(full):
    ts = os.path.getmtime(full)
    try:
        return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _parse_snapshot(full):
    """解析一个快照文件 → (fm, body, raw)。解析失败按坏快照处理（调用方决定跳过或报错）。"""
    raw = _read_text(full)
    fm, body = parse_md(raw)
    return fm, body, raw


def _current_version(fm):
    try:
        return int(fm.get("version", 1) or 1)
    except (TypeError, ValueError):
        return 1


def list_versions(core, item_id):
    """历史版本列表（倒序，含当前版本）。只读；坏快照跳过不阻断列表。"""
    folder = core._path_of(item_id)
    fm, body, _manifest = core._read_item(folder)
    cur_ver = _current_version(fm)
    vdir = _versions_dir(folder)
    rows = {}
    if os.path.isdir(vdir):
        for name in os.listdir(vdir):
            m = _VER_FILE_RE.match(name)
            if not m:
                continue
            n = int(m.group(1))
            full = os.path.join(vdir, name)
            if not os.path.isfile(full):
                continue
            try:
                vfm, vbody, raw = _parse_snapshot(full)
            except (ApiError, OSError, UnicodeDecodeError):
                continue
            rows[n] = {
                "version": n,
                "title": vfm.get("title") or fm.get("title") or "",
                "updated_at": vfm.get("updated") or _mtime_iso(full),
                "chars": _plain_chars(vbody),
                "sha256": _sha256_text(raw),
                "current": n == cur_ver,
            }
    if cur_ver not in rows:
        # 兜底：当前版本的快照文件缺失 / 被手工删除时，用 正文.md 补出「当前版本」一条，保证列表永远能看到当前版
        full = os.path.join(folder, "正文.md")
        try:
            raw = _read_text(full)
        except OSError:
            raw = ""
        rows[cur_ver] = {
            "version": cur_ver,
            "title": fm.get("title") or "",
            "updated_at": fm.get("updated") or _mtime_iso(full),
            "chars": _plain_chars(body),
            "sha256": _sha256_text(raw),
            "current": True,
        }
    versions = [rows[k] for k in sorted(rows.keys(), reverse=True)]
    return {"ok": True, "item_id": item_id, "current_version": cur_ver, "count": len(versions), "versions": versions}


def _snapshot_path(core, item_id, version):
    """版本号 → 快照文件路径；非法 / 不存在一律 404 version_not_found。"""
    try:
        n = int(str(version).strip())
    except (TypeError, ValueError):
        raise ApiError("version_not_found", "历史版本不存在", 404)
    if n < 1:
        raise ApiError("version_not_found", "历史版本不存在", 404)
    folder = core._path_of(item_id)
    full = os.path.join(_versions_dir(folder), f"v{n:04d}.md")
    return folder, n, full


def get_version(core, item_id, version):
    """读取某一个版本的正文（markdown 为不含 YAML 头的正文；另附 updated_at / chars / sha256 / current）。"""
    folder, n, full = _snapshot_path(core, item_id, version)
    fm, _body, _manifest = core._read_item(folder)
    cur_ver = _current_version(fm)
    if not os.path.isfile(full):
        if n == cur_ver:
            full = os.path.join(folder, "正文.md")
        else:
            raise ApiError("version_not_found", "历史版本不存在", 404)
    try:
        vfm, vbody, raw = _parse_snapshot(full)
    except (ApiError, UnicodeDecodeError, OSError):
        raise ApiError("version_corrupt", f"v{n} 的版本快照已损坏，无法读取", 500)
    return {"ok": True, "item_id": item_id, "version": n, "current": n == cur_ver,
            "title": vfm.get("title") or fm.get("title") or "",
            "updated_at": vfm.get("updated") or _mtime_iso(full),
            "chars": _plain_chars(vbody), "sha256": _sha256_text(raw), "markdown": vbody}


def restore_version(core, item_id, version, expected_version=None):
    """把历史版本 v{version} 的正文恢复为新版本 v(N+1)：旧快照全部保留，元数据不变，记 version_restore 事件。"""
    item_ops.ensure_unlocked(core, item_id, "恢复历史版本")
    folder = core._path_of(item_id)
    fm, _body, _manifest = core._read_item(folder)
    cur_ver = _current_version(fm)
    if expected_version is None:
        raise ApiError("bad_request", "缺少 expected_version（当前条目版本号）", 400)
    exp = strict_int(expected_version)
    if exp is None:
        raise ApiError("bad_request", "expected_version 必须为整数", 400)
    if exp != cur_ver:
        raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
    _folder, n, full = _snapshot_path(core, item_id, version)
    if n == cur_ver:
        raise ApiError("same_version", "该版本就是当前版本，无需恢复", 400)
    if not os.path.isfile(full):
        raise ApiError("version_not_found", "历史版本不存在", 404)
    try:
        _vfm, vbody, _raw = _parse_snapshot(full)
    except (ApiError, UnicodeDecodeError, OSError):
        raise ApiError("version_corrupt", f"v{n} 的版本快照已损坏，无法恢复", 500)
    it = core.update_item(item_id, {"body": vbody}, expected_version=cur_ver)
    new_ver = int(it.get("version") or (cur_ver + 1))
    # 追加版本恢复事件（与 update_item 写入的 edit 事件并存，事件链继续延长）
    folder2 = core._path_of(item_id)
    ev = core._item_event(folder2, "version_restore", {"version": new_ver, "restored_from": n, "via": "version"})
    manifest2 = read_json(os.path.join(folder2, "清单.json"), {})
    if isinstance(manifest2, dict):
        manifest2["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder2, "清单.json"), manifest2)
    core.log("item_restore", f"从历史版本 v{n} 恢复条目「{it.get('title', item_id)}」为 v{new_ver}",
             {"item_id": item_id, "library_id": it.get("library_id"), "restored_from": n, "version": new_ver})
    return {"ok": True, "item": it, "restored_from": n, "version": new_ver}
