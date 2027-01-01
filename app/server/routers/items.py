# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
import os
import re
import subprocess
import sys
import tempfile
import zipfile

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from config import RuntimeConfig
from core import ApiError, Core
from deps import get_cfg, get_core
from services import asset_repair, item_ops, notes, office_blocks, office_create, office_service, versions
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

# 「附件文件」下载白名单（新建的办公文件 + 常见文档 / 媒体 / 压缩包）：只按附件下载，不在浏览器内联渲染。
# 后缀 → Content-Type 唯一来源是 services/item_ops.ATTACHMENT_MIME（附件清单与下载共用，避免两处漂移）。
# 兼容旧版静态白名单核查（读取 .xmind 键值字面量）：".xmind": "application/vnd.xmind.workbook"
_FILE_MIME = item_ops.ATTACHMENT_MIME


def _bool_field(payload, name, default=False):
    """严格布尔入参：缺省用 default；显式传入则必须是 JSON true/false（不接受 "false"/1/0）。"""
    if name not in payload:
        return default
    val = payload.get(name)
    if not isinstance(val, bool):
        raise ApiError("bad_request", f"{name} 必须为布尔值 true/false", 400)
    return val


def _resolve_item_asset(core, item_id, rel_path, mime_map):
    """把 rel_path 解析为条目 附件/ 下的真实文件（读附件与内联媒体共用）：
    逐段校验路径 + realpath 前缀校验，拒绝目录穿越；后缀不在 mime_map 白名单则 404。"""
    rel = (rel_path or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p]
    if (not parts or parts[0] != "附件" or len(parts) < 2 or "\x00" in rel or ":" in rel
            or any(p in (".", "..") for p in parts)):
        raise ApiError("not_found", "文件不存在", 404)
    ctype = mime_map.get(os.path.splitext(parts[-1])[1].lower())
    if not ctype:
        raise ApiError("not_found", "文件不存在", 404)
    with core.lock:
        folder = core._path_of(item_id)
    folder_root = os.path.realpath(folder)
    base = os.path.realpath(os.path.join(folder_root, "附件"))
    full = os.path.realpath(os.path.join(base, *parts[1:]))
    # 同时收敛到条目根目录：若「附件」整个目录是符号链接，只比较 base 会被绕过。
    if (not full.startswith(base + os.sep) or not full.startswith(folder_root + os.sep)
            or not os.path.isfile(full)):
        raise ApiError("not_found", "文件不存在", 404)
    return full, ctype, parts[-1]


def _safe_attachment(core, item_id, rel_path):
    """附件下载 / 默认程序打开：只认 附件/ 下的白名单文件（后缀见 _FILE_MIME）。"""
    return _resolve_item_asset(core, item_id, rel_path, _FILE_MIME)


def _safe_open_attachment(core, item_id, rel_path):
    """默认程序打开前的守卫：可执行脚本类附件只允许下载，禁用 /file/open。"""
    full, ctype, name = _safe_attachment(core, item_id, rel_path)
    if os.path.splitext(name)[1].lower() in item_ops.ATTACHMENT_OPEN_BLOCKED:
        raise ApiError("open_blocked", "出于安全考虑，该类型附件不支持用默认程序打开，请下载后查看", 403)
    return full, ctype, name


_EXT_IMG_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)")


def _enrich(core, it, preloaded=None):
    """统一补齐锁定状态 / 附件清单 / 旧独立办公条目摘要 / 正文内办公块清单（v0.11.0）；
    以及离线完整状态：正文仍有 http(s) 外链图片时 offline_ready=false（可重试本地化 / 浏览器补采）。

    同一条目在一次补齐里只定位一次目录、读一遍 正文.md + 清单.json，再复用给各 attach_*；
    preloaded=(folder, fm, body, manifest) 可由列表接口直接传入（来自 core.list_items 的请求内缓存）。
    预读失败（条目损坏等）时退回各 helper 自带的逐个读取，返回字段与错误处理保持不变。"""
    if preloaded is None and isinstance(it, dict) and it.get("id"):
        try:
            folder = core._path_of(it["id"])
            fm, body, manifest = core._read_item(folder)
            preloaded = (folder, fm, body, manifest)
        except Exception:
            preloaded = None
    if preloaded is not None:
        folder, fm, body, manifest = preloaded
        if not isinstance(manifest, dict):
            manifest = {}
        item_ops.attach_lock(core, it, manifest=manifest)
        item_ops.attach_files(core, it, folder=folder)
        office_service.attach_office(core, it, preloaded=(folder, fm, manifest))
        office_blocks.attach_blocks(core, it, preloaded=(folder, manifest))
    else:
        item_ops.attach_lock(core, it)
        item_ops.attach_files(core, it)
        office_service.attach_office(core, it)
        office_blocks.attach_blocks(core, it)
        body = None
    try:
        body_txt = it.get("body") if isinstance(it.get("body"), str) else None
        if body_txt is None and body is not None:
            body_txt = body if isinstance(body, str) else ""
        if body_txt is None and it.get("id"):
            # 列表接口只返回摘要（不带 body）：离线状态需要读一次正文，避免把含外链图片的条目误报为 offline_ready
            try:
                _fm, _b, _man = core._read_item(core._path_of(it["id"]))
                body_txt = _b if isinstance(_b, str) else ""
            except Exception:
                body_txt = ""
        ext = len(set(_EXT_IMG_RE.findall(body_txt or ""))) if body_txt else 0
        it["unlocalized_images"] = ext
        it["offline_ready"] = (ext == 0)
    except Exception:
        it["unlocalized_images"] = 0
        it["offline_ready"] = True
    return it


@router.post("/{item_id}/localize-images")
def localize_item_images(item_id: str, request: Request, payload: dict | None = Body(default=None),
                         core: Core = Depends(get_core), cfg: RuntimeConfig = Depends(get_cfg)):
    """重试本地化：把条目正文里残留的外链图片（重新）下载到 附件/assets，优先复用 临时/预取缓存。"""
    with core.lock:
        from services import skills as _skills
        from core import ApiError
        if _skills.is_disabled(core, "image_localize"):
            raise ApiError("skill_disabled", "技能「图片本地化与补采」已停用，请到技能中心启用", 409)
        item_ops.ensure_unlocked(core, item_id, "重试本地化")
    return asset_repair.retry_item_images(core, cfg, item_id, store=request.app.state.fault_store)


@router.get("")
def list_items(library_id: str | None = Query(default=None), tag: str | None = Query(default=None),
               security_level: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        ctx = {}
        rows = core.list_items(library_id, tag=tag, security_level=security_level, ctx=ctx)
        cached = ctx.get("_items") or {}
        for it in rows:
            _enrich(core, it, preloaded=cached.get(it.get("id")) if isinstance(it, dict) else None)
        return {"items": rows, "current_library_id": core.current_library()}


@router.post("", status_code=201)
def create_item(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    b = payload or {}
    with core.lock:
        lib_id = b.get("library_id") or core.current_library()
        it = core.create_item(lib_id, b.get("title", ""), b.get("body", ""), b.get("category", ""),
                              b.get("topic", ""), b.get("tags"), type=b.get("type"), source=b.get("source"),
                              security_level=b.get("security_level"), confirm_sensitive=_bool_field(b, "confirm_sensitive"),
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
        it = item_ops.set_locked(core, item_id, _bool_field(b, "locked"))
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
        return {"ok": True, "item": core.set_security_level(item_id, b.get("level"), confirm=_bool_field(b, "confirm"))}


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
    full, ctype, _name = _resolve_item_asset(core, item_id, rel_path, _ASSET_MIME)
    headers = {"Cache-Control": "private, max-age=86400", "Content-Disposition": "inline",
               "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}
    return FileResponse(full, media_type=ctype, headers=headers)


@router.get("/{item_id}/file/{rel_path:path}")
def get_item_file(item_id: str, rel_path: str, core: Core = Depends(get_core)):
    """下载条目 附件/ 下的文件（新建的 Word / Excel / CSV / 图表等，按附件下载）。"""
    full, ctype, name = _safe_attachment(core, item_id, rel_path)
    headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    return FileResponse(full, media_type=ctype, filename=name, headers=headers)


_BAD_FN_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


@router.get("/{item_id}/attachments.zip")
def download_all_attachments(item_id: str, core: Core = Depends(get_core)):
    """全部下载（v0.28.9）：把该条目 附件/ 下全部可下载文件打包成一个 ZIP 一次性下载。

    只打包 attachments_of 白名单里的顶层文件（不含 附件/assets/ 正文媒体缓存）；条目没有附件返回 404。"""
    with core.lock:
        it = core.get_item(item_id)
        folder = core._path_of(item_id)
        atts = item_ops.attachments_of(core, item_id, folder=folder)
    if not atts:
        raise ApiError("not_found", "这篇条目没有可下载的附件", 404)
    title = _BAD_FN_CHARS.sub("_", str(it.get("title") or "条目")).strip(" .") or "条目"
    zip_name = title[:60] + "_附件.zip"
    tmp = tempfile.NamedTemporaryFile(prefix="gx_atts_", suffix=".zip", delete=False)
    tmp_path = tmp.name
    tmp.close()
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as z:
            for a in atts:
                z.write(os.path.join(folder, "附件", a["name"]), arcname=a["name"])
    except Exception as e:  # noqa: BLE001 - 打包失败统一转成可读错误并清理临时文件
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise ApiError("zip_failed", f"打包附件失败：{e}", 500)

    def _cleanup(path=tmp_path):
        try:
            os.remove(path)
        except OSError:
            pass

    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    return FileResponse(tmp_path, media_type="application/zip", filename=zip_name, headers=headers,
                        background=BackgroundTask(_cleanup))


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
    full, _ctype, name = _safe_open_attachment(core, item_id, rel)
    try:
        _launch_default_app(full)
    except Exception as e:  # noqa: BLE001 - 没有关联程序 / 桌面不可用等，统一转成可读错误
        raise ApiError("open_failed", f"无法调用本机默认程序打开「{name}」：{e}", 500)
    return {"ok": True, "name": name, "rel": rel}


def _reveal_in_folder(full_path):
    """在系统文件管理器里定位并选中该文件（v0.41.0：附件右键「定位文件位置」）。

    Windows 走 explorer /select（资源管理器打开所在文件夹并选中文件）；macOS 走 open -R；Linux 打开所在目录。
    独立成函数便于自动化测试替换；GUXU_OPEN_NOOP=1 时不真正拉起资源管理器。"""
    if os.environ.get("GUXU_OPEN_NOOP") == "1":
        return
    norm = os.path.normpath(full_path)
    if sys.platform.startswith("win"):
        subprocess.Popen(f'explorer /select,"{norm}"')  # noqa: S602 - 仅定位本库 附件/ 白名单文件
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", norm], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(norm)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@router.post("/{item_id}/file/reveal")
def reveal_item_file(item_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """在系统文件管理器里定位 附件/ 下的文件（v0.41.0：附件右键「定位文件位置」）。"""
    rel = (payload or {}).get("rel") if isinstance(payload, dict) else None
    if not isinstance(rel, str) or not rel.strip():
        raise ApiError("bad_request", "缺少附件路径 rel", 400)
    full, _ctype, name = _safe_attachment(core, item_id, rel)
    try:
        _reveal_in_folder(full)
    except Exception as e:  # noqa: BLE001 - 资源管理器不可用等，统一转成可读错误
        raise ApiError("reveal_failed", f"无法定位文件「{name}」：{e}", 500)
    return {"ok": True, "name": name, "rel": rel}
