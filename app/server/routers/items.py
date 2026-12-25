# -*- coding: utf-8 -*-
import os
import subprocess
import sys

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import FileResponse

from core import ApiError, Core
from deps import get_core
from services import item_ops, notes, office_blocks, office_create, office_service, versions
from services.office_common import KINDS, LEGACY_KINDS

router = APIRouter(prefix="/api/v1/items", tags=["items"])

# 条目附件中可在线预览的媒体类型（图片 / 视频 / 音频）；其它类型（HTML/SVG/脚本等）一律不通过本接口返回，
# 避免同源存储型 XSS；白名单之外的文件只留在条目目录里，不对外提供。
_ASSET_MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".bmp": "image/bmp", ".avif": "image/avif",
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/mp4",
    ".ogv": "video/ogg", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
    ".wav": "audio/wav", ".ogg": "audio/ogg", ".flac": "audio/flac",
}

# 「附件文件」下载白名单（新建的办公文件 + 常见文档 / 媒体 / 压缩包）：只按附件下载，不在浏览器内联渲染
# 必须与 services/item_ops._FILE_SUFFIXES 保持一致（清单里列出的文件都能下载）。
_FILE_MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".json": "application/json",
    ".xmind": "application/vnd.xmind.workbook",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pdf": "application/pdf", ".zip": "application/zip",
    ".rar": "application/vnd.rar", ".7z": "application/x-7z-compressed",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
}


def _safe_attachment(core, item_id, rel_path):
    """把 rel_path 解析为 附件/ 下的真实文件；拒绝目录穿越与非白名单后缀。"""
    rel = (rel_path or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p]
    if (not parts or parts[0] != "附件" or len(parts) < 2 or "\x00" in rel or ":" in rel
            or any(p in (".", "..") for p in parts)):
        raise ApiError("not_found", "文件不存在", 404)
    ctype = _FILE_MIME.get(os.path.splitext(parts[-1])[1].lower())
    if not ctype:
        raise ApiError("not_found", "文件不存在", 404)
    with core.lock:
        folder = core._path_of(item_id)
    base = os.path.realpath(os.path.join(folder, "附件"))
    full = os.path.realpath(os.path.join(base, *parts[1:]))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        raise ApiError("not_found", "文件不存在", 404)
    return full, ctype, parts[-1]


def _enrich(core, it):
    """统一补齐锁定状态 / 附件清单 / 旧独立办公条目摘要 / 正文内办公块清单（v0.11.0）。"""
    item_ops.attach_lock(core, it)
    item_ops.attach_files(core, it)
    office_service.attach_office(core, it)
    office_blocks.attach_blocks(core, it)
    return it


@router.get("")
def list_items(library_id: str | None = Query(default=None), tag: str | None = Query(default=None),
               security_level: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        rows = core.list_items(library_id, tag=tag, security_level=security_level)
        for it in rows:
            _enrich(core, it)
        return {"items": rows, "current_library_id": core.current_library()}


@router.post("", status_code=201)
def create_item(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        lib_id = b.get("library_id") or core.current_library()
        it = core.create_item(lib_id, b.get("title", ""), b.get("body", ""), b.get("category", ""),
                              b.get("topic", ""), b.get("tags"), type=b.get("type"), source=b.get("source"),
                              security_level=b.get("security_level"), confirm_sensitive=bool(b.get("confirm_sensitive")),
                              compliance_report=b.get("compliance_report"))
        _enrich(core, it)
        return {"ok": True, "item": it}


@router.post("/new-file", status_code=201)
def new_office_file(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """新建办公文件条目（v0.10.0 五类，v0.12.0 增补图表 / 思维导图，均为标准原件，WPS / Microsoft Office / XMind 兼容）：

    doc（文档 .docx）/ sheet（表格 .xlsx）/ chart（图表 .xlsx 原生图表）/ mind（思维导图 .xmind）/
    draw（画图 单页 .pptx）/ table（数据表 .xlsx）/ ppt（PPT .pptx）。
    仍兼容 v0.9.1 的 docx / xlsx / csv / chart 四类旧参数：其中旧参数 chart 继续生成 PNG 柱状图条目（不抢占旧行为），
    新的 .xlsx 原生图表请用正文办公块接口（POST /items/{id}/office-blocks kind=chart），或前端「在正文中插入 → 图表」。
    """
    b = payload or {}
    kind = str(b.get("kind") or "").strip().lower()
    with core.lock:
        if kind in KINDS and kind not in LEGACY_KINDS:
            it = office_service.create_office_item(core, b)
        else:
            it = office_create.create_office_item(core, b)
        _enrich(core, it)
        return {"ok": True, "item": it}


@router.get("/{item_id}")
def get_item(item_id: str, core: Core = Depends(get_core)):
    with core.lock:
        it = core.get_item(item_id)
        _enrich(core, it)
        return {"item": it}


@router.patch("/{item_id}")
def update_item(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        item_ops.ensure_unlocked(core, item_id, "编辑")
        it = core.update_item(item_id, b, b.get("expected_version"))
        _enrich(core, it)
        return {"ok": True, "item": it}

@router.get("/{item_id}/office")
def get_office(item_id: str, core: Core = Depends(get_core)):
    """打开办公文件：解析 附件/ 里的 OOXML 原件，返回编辑器模型 + 文件指纹（file_sig）。"""
    with core.lock:
        out = office_service.load_office(core, item_id)
        return {"ok": True, **out}


@router.put("/{item_id}/office")
def save_office(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """保存办公文件：模型 → 重建 OOXML 原件（原子替换）→ 更新条目标题 / 正文预览 / 版本。锁定条目返回 409。"""
    with core.lock:
        out = office_service.save_office(core, item_id, payload or {})
        _enrich(core, out["item"])
        return {"ok": True, **out}


# ---------- v0.11.0：知识文档正文内的办公块（办公内容长在知识文档的正文里，不新建独立条目） ----------
@router.post("/{item_id}/office-blocks", status_code=201)
def create_office_block(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """在知识文档正文末尾插入一块办公内容（doc / sheet / draw / table / ppt）：生成 OOXML 原件放进本文 附件/。"""
    with core.lock:
        out = office_blocks.create_block(core, item_id, payload or {})
        _enrich(core, out["item"])
        return {"ok": True, **out}


@router.get("/{item_id}/office-blocks/{block_id}")
def get_office_block(item_id: str, block_id: str, core: Core = Depends(get_core)):
    """打开正文里的办公块：解析本文 附件/ 里该块的原件，返回编辑器模型 + 块版本 + 文件指纹。"""
    with core.lock:
        return {"ok": True, **office_blocks.load_block(core, item_id, block_id)}


@router.put("/{item_id}/office-blocks/{block_id}")
def save_office_block(item_id: str, block_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """保存正文里的办公块：模型 → 重建该块原件（原子替换）→ 更新块摘要与知识文档版本。锁定条目返回 409。"""
    with core.lock:
        out = office_blocks.save_block(core, item_id, block_id, payload or {})
        _enrich(core, out["item"])
        return {"ok": True, **out}


@router.delete("/{item_id}/office-blocks/{block_id}")
def delete_office_block(item_id: str, block_id: str, core: Core = Depends(get_core)):
    """删除正文里的办公块：从正文移除卡片标记、删除本文附件里的原件、清单移除；知识文档本身保留。"""
    with core.lock:
        out = office_blocks.delete_block(core, item_id, block_id)
        _enrich(core, out["item"])
        return {"ok": True, **out}


@router.post("/{item_id}/lock")
def lock_item(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """锁定 / 解锁条目（locked=true 锁定）：锁定后禁止编辑（PATCH）与移入回收站。"""
    b = payload or {}
    if "locked" not in b:
        raise ApiError("bad_request", "缺少 locked 字段（true 锁定 / false 解锁）", 400)
    with core.lock:
        it = item_ops.set_locked(core, item_id, b.get("locked"))
        _enrich(core, it)
        return {"ok": True, "item": it}


@router.post("/{item_id}/duplicate", status_code=201)
def duplicate_item(item_id: str, core: Core = Depends(get_core)):
    """复制条目：标题加「（副本）」，正文 / 分类 / 主题 / 标签 / 类型 / 附件一并复制（不复制锁定状态）。"""
    with core.lock:
        it = item_ops.duplicate_item(core, item_id)
        _enrich(core, it)
        return {"ok": True, "item": it}


@router.delete("/{item_id}")
def delete_item(item_id: str, core: Core = Depends(get_core)):
    """移入回收站：整夹移动到 <库>/99_回收站/，摘除索引；锁定条目拒绝删除（409 item_locked）。"""
    with core.lock:
        return {"ok": True, **item_ops.delete_item(core, item_id)}


@router.post("/{item_id}/whitelist")
def mark_whitelist(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """加入白名单 = 受软件保护（禁止导出、不被外部 AI 引用/分析）。scopes 固定 protect。"""
    b = payload or {}
    with core.lock:
        return {"ok": True, "item": core.mark_whitelist(item_id, b.get("scopes"), b.get("reason", ""))}


@router.delete("/{item_id}/whitelist")
def clear_whitelist(item_id: str, new_security_level: str | None = Query(default=None),
                    move_to_library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    """移出白名单 = 解除保护：必须选择新的保密级别（默认 internal）；公开/内部自动转出敏感库。"""
    with core.lock:
        return {"ok": True, "item": core.clear_whitelist(item_id, new_security_level, move_to_library_id)}


@router.post("/{item_id}/security")
def set_security_level(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        return {"ok": True, "item": core.set_security_level(item_id, b.get("level"), confirm=bool(b.get("confirm")))}


@router.get("/{item_id}/events")
def item_events(item_id: str, core: Core = Depends(get_core)):
    """条目自身的操作日志（哈希链事件，只读；前端详情「操作日志」页签）。"""
    with core.lock:
        return {"events": core.item_events(item_id)}


# ---------- v0.15.0：历史版本（只读列表 / 单版本读取 / 恢复为新版本） ----------
@router.get("/{item_id}/versions")
def list_item_versions(item_id: str, core: Core = Depends(get_core)):
    """历史版本列表（倒序；扫描 条目/版本/ 快照，只读；每条含 version / updated_at / chars / sha256 / current）。"""
    with core.lock:
        return versions.list_versions(core, item_id)


@router.get("/{item_id}/versions/{version}")
def get_item_version(item_id: str, version: str, core: Core = Depends(get_core)):
    """读取某一个版本的正文（markdown 不含 YAML 头；附 updated_at / chars / sha256 / current）。"""
    with core.lock:
        return versions.get_version(core, item_id, version)


@router.post("/{item_id}/versions/{version}/restore")
def restore_item_version(item_id: str, version: str, payload: dict | None = Body(default=None),
                         core: Core = Depends(get_core)):
    """把历史版本 v{version} 的正文恢复为新版本 v(N+1)：旧快照全部保留，标题 / 分类 / 标签不变，记 version_restore 事件。

    锁定条目 409 item_locked；body 缺少 expected_version 或非整数 400；与当前版本不一致 409 version_conflict。"""
    b = payload if isinstance(payload, dict) else {}
    with core.lock:
        out = versions.restore_version(core, item_id, version, b.get("expected_version"))
        _enrich(core, out["item"])
        return out


@router.get("/{item_id}/export")
def export_item(item_id: str, format: str = Query(default="md"), core: Core = Depends(get_core)):
    with core.lock:
        return core.export_item(item_id, format)


@router.get("/{item_id}/note")
def export_note(item_id: str, format: str = Query(default="html"), core: Core = Depends(get_core)):
    """M6：外链图文知识笔记导出（自包含单文件 HTML，图片本地化内嵌，不含脚本）。"""
    with core.lock:
        return notes.export_note(core, item_id, format)


@router.get("/{item_id}/asset/{rel_path:path}")
def get_item_asset(item_id: str, rel_path: str, core: Core = Depends(get_core)):
    """读取条目「附件/」内的图片 / 视频 / 音频（正文离线查看用）。支持 Range（视频拖动播放）。

    只允许 附件/ 下白名单媒体后缀；路径逐段校验 + realpath 前缀校验，拒绝目录穿越；其余类型 404。"""
    rel = (rel_path or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p]
    if (not parts or parts[0] != "附件" or len(parts) < 2 or "\x00" in rel or ":" in rel
            or any(p in (".", "..") for p in parts)):
        raise ApiError("not_found", "文件不存在", 404)
    ctype = _ASSET_MIME.get(os.path.splitext(parts[-1])[1].lower())
    if not ctype:
        raise ApiError("not_found", "文件不存在", 404)
    with core.lock:
        folder = core._path_of(item_id)
    base = os.path.realpath(os.path.join(folder, "附件"))
    full = os.path.realpath(os.path.join(base, *parts[1:]))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        raise ApiError("not_found", "文件不存在", 404)
    headers = {"Cache-Control": "private, max-age=86400", "Content-Disposition": "inline",
               "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}
    return FileResponse(full, media_type=ctype, headers=headers)


@router.get("/{item_id}/file/{rel_path:path}")
def get_item_file(item_id: str, rel_path: str, core: Core = Depends(get_core)):
    """下载条目 附件/ 下的文件（新建的 Word / Excel / CSV / 图表等，按附件下载）。"""
    full, ctype, name = _safe_attachment(core, item_id, rel_path)
    headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    return FileResponse(full, media_type=ctype, filename=name, headers=headers)


def _launch_default_app(full_path):
    """用本机默认关联程序打开文件（v0.11.1）：Windows 走 os.startfile，macOS 走 open，Linux 走 xdg-open。

    独立成函数便于自动化测试替换；设置环境变量 GUXU_OPEN_NOOP=1 时只校验不真正拉起程序（无桌面环境 / 界面实测用）。"""
    if os.environ.get("GUXU_OPEN_NOOP") == "1":
        return
    if sys.platform.startswith("win"):
        os.startfile(full_path)  # type: ignore[attr-defined]  # noqa: S606 - 仅打开本库 附件/ 白名单文件
    elif sys.platform == "darwin":
        subprocess.Popen(["open", full_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(["xdg-open", full_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@router.post("/{item_id}/file/open")
def open_item_file(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """用本机默认关联程序打开 附件/ 下的文件（v0.11.1：正文右侧「附件」点文件名时调用）。

    只允许 附件/ 顶层白名单后缀（与下载白名单一致，拒绝目录穿越）；服务只监听 127.0.0.1 且写接口拒绝跨站 Origin。
    通过独立窗口打开，不经过浏览器，所以 WPS / Office / 压缩包 / 播放器等都按系统默认程序打开。"""
    rel = (payload or {}).get("rel") if isinstance(payload, dict) else None
    if not isinstance(rel, str) or not rel.strip():
        raise ApiError("bad_request", "缺少附件路径 rel", 400)
    full, _ctype, name = _safe_attachment(core, item_id, rel)
    try:
        _launch_default_app(full)
    except Exception as e:  # noqa: BLE001 - 没有关联程序 / 桌面不可用等，统一转成可读错误
        raise ApiError("open_failed", f"无法调用本机默认程序打开「{name}」：{e}", 500)
    return {"ok": True, "name": name, "rel": rel}
