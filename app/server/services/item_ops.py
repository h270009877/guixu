# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""条目快捷操作（v0.9.1）：锁定 / 复制 / 移入回收站 / 附件清单。

设计要点：
  · 不新增持久化字段到 正文.md（保持 frontmatter 与 content_hash 不变），锁定状态写在 清单.json 的
    locked / locked_at 两个可选字段上；条目操作日志追加 lock / unlock / delete 事件（哈希链延续）。
  · 锁定后：禁止编辑（PATCH）、禁止移入回收站；复制、导出不受影响（导出仍受白名单 / 敏感库约束）。
  · 移入回收站 = 整夹移动到 <库>/99_回收站/<原文件夹名>__deleted_<时间戳>/，并立刻从索引移除；
    core.reindex 已跳过 99_回收站，不会把已删除条目重新索引进列表。
  · 重复条目：按原条目的标题 / 正文 / 分类 / 主题 / 标签 / 类型新建一份（标题加「（副本）」），
    同时复制 附件/ 目录（正文里的本地图片 / 视频仍可显示）；元素拆分（elements）不复制。
"""
import os
import shutil
from datetime import datetime

from core import now_iso, read_json, write_json_atomic
from errors import ApiError

TRASH_DIR = "99_回收站"


# ---------- 锁定 ----------
def lock_info(core, item_id, manifest=None):
    """manifest（清单.json 已读内容）可由调用方传入，避免同一请求里重复定位目录、重复读清单。"""
    if isinstance(manifest, dict):
        mf = manifest
    else:
        folder = core._path_of(item_id)
        mf = read_json(os.path.join(folder, "清单.json"), {})
        if not isinstance(mf, dict):
            mf = {}
    return {"locked": bool(mf.get("locked")), "locked_at": mf.get("locked_at") if mf.get("locked") else None}


def attach_lock(core, item, manifest=None):
    """给 get_item / list_items 的返回项补上 locked / locked_at。"""
    if isinstance(item, dict) and item.get("id"):
        try:
            item.update(lock_info(core, item["id"], manifest=manifest))
        except (ApiError, OSError):
            item.setdefault("locked", False)
            item.setdefault("locked_at", None)
    return item


def is_locked(core, item_id):
    return bool(lock_info(core, item_id).get("locked"))


def ensure_unlocked(core, item_id, action="编辑"):
    info = lock_info(core, item_id)
    if info.get("locked"):
        raise ApiError("item_locked", f"条目已锁定：请先解锁后再{action}", 409)
    return info


def set_locked(core, item_id, locked):
    """锁定 / 解锁条目；返回带 locked 字段的完整条目。"""
    if not isinstance(locked, bool):
        raise ApiError("bad_request", "locked 必须为布尔值 true/false", 400)
    folder = core._path_of(item_id)
    fm, body, manifest = core._read_item(folder)
    if not isinstance(manifest, dict):
        manifest = {}
    want = locked
    cur = bool(manifest.get("locked"))
    if cur != want:
        manifest["locked"] = want
        manifest["locked_at"] = now_iso() if want else None
        ev = core._item_event(folder, "lock" if want else "unlock", {"locked": want})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        title = fm.get("title", item_id)
        core.log("item_lock" if want else "item_unlock",
                 ("锁定条目" if want else "解锁条目") + f"：「{title}」",
                 {"item_id": item_id, "locked": want})
    return attach_lock(core, core.get_item(item_id))


# ---------- 复制 ----------
def _copy_title(title):
    base = str(title or "").strip() or "未命名"
    suffix = "（副本）"
    return (base[: max(1, 120 - len(suffix))] + suffix)


def duplicate_item(core, item_id):
    """复制条目为新条目（同库；保留类型 / 分类 / 主题 / 标签 / 附件；不复制元素拆分与锁定状态）。"""
    src = core.get_item(item_id)
    src_folder = core._path_of(item_id)
    lib_id = src.get("library_id")
    if not lib_id:
        raise ApiError("library_not_found", "知识库不存在", 404)
    level = src.get("security_level") or "public"
    # 白名单是内容级保护，复制正文 / 附件不能让同一份内容变成“未受保护”的新副本。
    # 源条目无论 active / stale / pending 都按受保护处理；副本使用新的 mark_id 重新绑定。
    src_protected = bool(src.get("protected")) or (src.get("whitelist") or {}).get("state") != "unmarked"
    new = core.create_item(
        lib_id, _copy_title(src.get("title")), src.get("body") or "",
        category=src.get("category") or "", topic=src.get("topic") or "通用",
        tags=src.get("tags") or [], type=src.get("type") or "note", source=None,
        security_level=level if level != "public" else None,
        confirm_sensitive=(level in ("private", "confidential")),
        event_action="duplicate", event_detail={"from": item_id},
    )
    # 复制 附件/（正文里的本地图片 / 视频仍可离线显示）
    src_att = os.path.join(src_folder, "附件")
    if os.path.isdir(src_att):
        dst_folder = core._path_of(new["id"])
        dst_att = os.path.join(dst_folder, "附件")
        try:
            shutil.copytree(src_att, dst_att, dirs_exist_ok=True)
        except OSError:
            pass
        # 旧独立办公文件：清单里的 office 指针一并复制（副本沿用原附件文件名，仍可正常打开 / 保存）
        try:
            src_mf = read_json(os.path.join(src_folder, "清单.json"), {}) or {}
            dst_mf_path = os.path.join(dst_folder, "清单.json")
            nm = read_json(dst_mf_path, {}) or {}
            changed = False
            src_office = src_mf.get("office")
            if isinstance(src_office, dict) and src_office.get("file"):
                rel = str(src_office["file"]).replace("\\", "/")
                if os.path.isfile(os.path.join(dst_folder, *rel.split("/"))):
                    nm["office"] = dict(src_office)
                    changed = True
            # v0.11.0：正文内办公块（body 里的 <!--office-block:…--> 标记随正文复制，块清单与原件一并复制）
            src_blocks = src_mf.get("office_blocks")
            if isinstance(src_blocks, list) and src_blocks:
                nm["office_blocks"] = [dict(b) for b in src_blocks if isinstance(b, dict)]
                changed = True
            if changed:
                write_json_atomic(dst_mf_path, nm)
        except (OSError, ValueError, ApiError):
            pass
    copied = core.get_item(new["id"])
    if src_protected and not copied.get("protected"):
        core.mark_whitelist(new["id"], reason="复制自受保护条目，自动保持保护", auto=True)
    core.log("item_duplicate", f"复制条目：「{src.get('title', item_id)}」→「{new.get('title', '')}」",
             {"item_id": new["id"], "from": item_id, "library_id": lib_id})
    return attach_lock(core, core.get_item(new["id"]))


# ---------- 移入回收站 ----------
def delete_item(core, item_id):
    """移入回收站（整夹移动 + 摘索引 + 条目事件 + 软件日志）。锁定条目拒绝删除。"""
    ensure_unlocked(core, item_id, "删除")
    folder = core._path_of(item_id)
    fm, _body, _manifest = core._read_item(folder)
    lib_id, _lib_name = core._lib_of_path(folder)
    trash = os.path.join(core.lib_root(lib_id), TRASH_DIR)
    os.makedirs(trash, exist_ok=True)
    title = fm.get("title", item_id)
    old_name = os.path.basename(folder)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = os.path.join(trash, f"{old_name}__deleted_{stamp}")
    n = 1
    while os.path.exists(target):
        n += 1
        target = os.path.join(trash, f"{old_name}__deleted_{stamp}_{n}")
    core._item_event(folder, "delete", {"trashed": os.path.relpath(target, core.root).replace("\\", "/")})
    core._index_drop(item_id)
    shutil.move(folder, target)
    # 清理变空的 主题 / 类别 目录（仅空目录，失败忽略）
    parent = os.path.dirname(folder)
    lib_dir = os.path.normcase(os.path.abspath(core.lib_root(lib_id)))
    for _ in range(2):
        try:
            if (os.path.isdir(parent) and not os.listdir(parent)
                    and os.path.normcase(os.path.abspath(parent)) != lib_dir):
                os.rmdir(parent)
                parent = os.path.dirname(parent)
            else:
                break
        except OSError:
            break
    rel_to = os.path.relpath(target, core.root).replace("\\", "/")
    core.log("item_delete", f"移入回收站：「{title}」", {"item_id": item_id, "trashed_to": rel_to, "library_id": lib_id})
    return {"item_id": item_id, "title": title, "trashed_to": rel_to}


# ---------- 附件清单（详情页右侧「附件」模块 / 窄屏正文底部下载条） ----------
# 附件后缀 → 下载 Content-Type 的唯一共享映射（附件清单与 routers/items.py 的下载白名单共用）。
# 可执行脚本类只允许下载保存：统一 application/octet-stream，并由 /file/open 禁止默认程序启动。
ATTACHMENT_OPEN_BLOCKED = frozenset({".bat", ".cmd", ".ps1", ".sh"})
ATTACHMENT_MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".json": "application/json",
    ".xmind": "application/vnd.xmind.workbook",
    ".drawio": "application/xml; charset=utf-8",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pdf": "application/pdf", ".zip": "application/zip",
    ".rar": "application/vnd.rar", ".7z": "application/x-7z-compressed",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".epub": "application/epub+zip",
    ".bat": "application/octet-stream", ".cmd": "application/octet-stream",
    ".ps1": "application/octet-stream", ".sh": "application/octet-stream",
    ".log": "text/plain; charset=utf-8", ".xml": "application/xml; charset=utf-8",
    ".yaml": "text/plain; charset=utf-8", ".yml": "text/plain; charset=utf-8",
    ".ini": "text/plain; charset=utf-8", ".sql": "text/plain; charset=utf-8",
}
_FILE_SUFFIXES = tuple(ATTACHMENT_MIME.keys())


def attachments_of(core, item_id, folder=None):
    """列出条目 附件/ 下可直接下载的文件（排除 附件/assets/ 里的正文媒体缓存）。"""
    folder = folder or core._path_of(item_id)
    att = os.path.join(folder, "附件")
    if not os.path.isdir(att):
        return []
    out = []
    for name in sorted(os.listdir(att)):
        p = os.path.join(att, name)
        if not os.path.isfile(p):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext not in _FILE_SUFFIXES:
            continue
        try:
            size = os.path.getsize(p)
        except OSError:
            continue
        out.append({"name": name, "rel": "附件/" + name, "size": size, "ext": ext.lstrip(".")})
    return out


def attach_files(core, item, folder=None):
    if isinstance(item, dict) and item.get("id"):
        try:
            item["attachments"] = attachments_of(core, item["id"], folder=folder)
        except (ApiError, OSError):
            item["attachments"] = []
    return item
