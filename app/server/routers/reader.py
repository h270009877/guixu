# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.27 阅读室接口：/api/v1/reader（上传 / 书架 / 草稿审阅 / 重生成 / 确认入库 / 原文 / 跨书对照）。"""
import json
import os

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from core import ApiError, Core
from deps import get_core
from services import reader as reader_svc
from services import reader_parse as RP

router = APIRouter(prefix="/api/v1/reader", tags=["reader"])


@router.get("/status")
def reader_status(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    """阅读室可用性：引擎、读者画像、支持的格式与深度（只读配置）。"""
    with core.lock:
        return reader_svc.status(core, library_id)


@router.get("/profile")
def reader_profile(core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.get_profile(core)


@router.get("/models")
def reader_models(library_id: str | None = Query(default=None), core: Core = Depends(get_core)):
    """阅读室顶部「阅读模型」可选列表：主程序已连接的全部大模型（云端文字模型 / 管家模型 / 本机 Ollama 已装模型）。"""
    with core.lock:
        return reader_svc.list_models(core, library_id)


@router.post("/model")
def reader_model_set(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """切换阅读室阅读模型（立即生效；保存到 阅读室/模型选择.json）。"""
    with core.lock:
        b = payload or {}
        return reader_svc.set_model(core, b, b.get("library_id"))


@router.patch("/profile")
def reader_profile_set(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.set_profile(core, payload or {})


@router.get("/books")
def reader_books(status: str | None = Query(default=None), core: Core = Depends(get_core)):
    with core.lock:
        data = reader_svc.list_books(core, status or None)
        data["badge"] = reader_svc.badge_counts(core)
        return data


@router.post("/books", status_code=201)
async def reader_upload(file: UploadFile = File(...), meta: str = Form("{}"), core: Core = Depends(get_core)):
    """上传原书（multipart 表单：file + meta JSON 字符串）。立即返回草稿记录，后台线程开始读。"""
    try:
        m = json.loads(meta or "{}")
    except Exception:  # noqa: BLE001
        raise ApiError("bad_request", "meta 必须是 JSON 字符串", 400) from None
    if not isinstance(m, dict):
        raise ApiError("bad_request", "meta 必须是 JSON 对象", 400)
    data = await file.read(RP.MAX_FILE_BYTES + 1)
    if len(data) > RP.MAX_FILE_BYTES:
        raise ApiError("file_too_large", "文件超过 %d MB 上限，请压缩或拆分后再上传" % (RP.MAX_FILE_BYTES // (1024 * 1024)), 400)
    with core.lock:
        res = reader_svc.upload_book(core, file.filename or "未命名", data, m)
    if res.get("started") and not m.get("inline"):
        reader_svc.start_book(core, res["book"]["id"])
    return res


@router.get("/books/{book_id}")
def reader_book(book_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.get_book(core, book_id, full=True)


@router.patch("/books/{book_id}")
def reader_book_update(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.update_book(core, book_id, payload or {})


@router.delete("/books/{book_id}")
def reader_book_delete(book_id: str, core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.discard_book(core, book_id)


@router.get("/books/{book_id}/annotations")
def reader_annotations(book_id: str, core: Core = Depends(get_core)):
    """读后稿正文批注列表。"""
    with core.lock:
        return reader_svc.list_annotations(core, book_id)


@router.post("/books/{book_id}/annotations", status_code=201)
def reader_annotation_add(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """在正文选中的文字旁添加一条批注（显示在正文右侧空白区域，黄底黑字）。"""
    with core.lock:
        return reader_svc.add_annotation(core, book_id, payload or {})


@router.patch("/books/{book_id}/annotations/{ann_id}")
def reader_annotation_update(book_id: str, ann_id: str, payload: dict | None = Body(default=None),
                             core: Core = Depends(get_core)):
    """修改批注内容。"""
    with core.lock:
        return reader_svc.update_annotation(core, book_id, ann_id, payload or {})


@router.delete("/books/{book_id}/annotations/{ann_id}")
def reader_annotation_delete(book_id: str, ann_id: str, core: Core = Depends(get_core)):
    """删除批注（选中文字的黄色高亮随之取消）。"""
    with core.lock:
        return reader_svc.delete_annotation(core, book_id, ann_id)


@router.post("/books/{book_id}/stop")
def reader_book_stop(book_id: str, core: Core = Depends(get_core)):
    """强行停止：中断正在跑的解析 / OCR / 模型调用，保留已解析与已读缓存（之后可「继续读」或删除）。"""
    with core.lock:
        return reader_svc.stop_book(core, book_id)


@router.post("/books/{book_id}/run")
def reader_book_run(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """失败后继续读 / 改参数后重读（复用已缓存的解析与章节卡）。"""
    with core.lock:
        res = reader_svc.restart_book(core, book_id, payload or {})
    reader_svc.start_book(core, book_id)
    return res


@router.put("/books/{book_id}/draft")
def reader_draft_save(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    with core.lock:
        return reader_svc.save_draft(core, book_id, payload or {})


@router.post("/books/{book_id}/regenerate")
def reader_regen(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """逐段重生成某个二级段落（如 points / insights / actions）。"""
    with core.lock:
        return reader_svc.regenerate_section(core, book_id, payload or {})


@router.post("/books/{book_id}/confirm")
def reader_confirm(book_id: str, payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """确认入库：读后文档写入知识库「阅读心得」分类（附原书 / 全文 / 阅读记录 / 图文读书卡）。"""
    with core.lock:
        return reader_svc.confirm_book(core, book_id, payload or {})


@router.get("/books/{book_id}/text")
def reader_text(book_id: str, chapter: int | None = Query(default=None), core: Core = Depends(get_core)):
    """审阅台原文对照：按章节取清洗后的原文。"""
    with core.lock:
        return reader_svc.book_text(core, book_id, chapter)


@router.get("/books/{book_id}/card")
def reader_card(book_id: str, core: Core = Depends(get_core)):
    """草稿阶段预览图文读书卡（自包含 HTML）。"""
    with core.lock:
        reader_svc.get_book(core, book_id, full=False)
        ddir = reader_svc._draft_dir(core, book_id)
    path = os.path.join(ddir, "card.html")
    if not os.path.isfile(path):
        raise ApiError("card_not_found", "这张读书卡还没生成好（草稿完成或重生成后才有）", 404)
    return FileResponse(path, media_type="text/html; charset=utf-8")


@router.get("/books/{book_id}/pack")
def reader_pack(book_id: str, core: Core = Depends(get_core)):
    """插件引擎 books-kb 的知识包预览：文件清单 + SKILL.md 正文 + 各章章节文件正文（只读草稿目录里的文件）。"""
    with core.lock:
        return reader_svc.get_pack(core, book_id)


@router.get("/books/{book_id}/cover")
def reader_cover(book_id: str, core: Core = Depends(get_core)):
    """书籍封面（主题书架用）：PDF 首页 / EPUB 封面图；没有可用图源时 404，前端用文字封面兜底。"""
    with core.lock:
        path = reader_svc.ensure_cover(core, book_id)
    if not path:
        raise ApiError("cover_not_found", "这本书没有可用的封面图（原书类型不支持，或原书文件已不在）", 404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/shelf")
def reader_shelf(core: Core = Depends(get_core)):
    """主题书架：已入库的读后笔记按主题分组。"""
    with core.lock:
        return reader_svc.shelf(core)


@router.post("/compare")
def reader_compare(payload: dict | None = Body(default=None), core: Core = Depends(get_core)):
    """跨书对照：选 2–4 篇读后笔记 → 共识 / 分歧 / 互补 / 建议（不自动入库，前端可另存为新条目）。"""
    with core.lock:
        return reader_svc.compare_books(core, payload or {})
