# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""阅读批注：独立保存在条目的「批注.json」，不改写正文、总结、版本或内容指纹。

批注按模块分 scope：正文（body，默认）与总结（summary）。旧批注没有 scope 时按正文处理。
每条批注同时保存选区原文与少量上下文。前端用它们重建高亮；正文/总结被编辑后，
按原文和上下文重新定位，找不到时仍保留批注卡，不让用户写下的想法丢失。
"""
import os

from core import ApiError, now_iso, rand_code, read_json, write_json_atomic

FILE_NAME = "批注.json"
MAX_ANNOTATIONS = 500
SCOPES = ("body", "summary")
SCOPE_LABEL = {"body": "正文", "summary": "总结"}


def _norm_scope(value, strict=True):
    """批注作用域：body（正文，默认）/ summary（总结）。"""
    if value is None or value == "":
        return "body"
    if not isinstance(value, str):
        if strict:
            raise ApiError("bad_annotation", "scope 必须是 body 或 summary", 400)
        return "body"
    s = value.strip().lower()
    if s in SCOPES:
        return s
    if strict:
        raise ApiError("bad_annotation", "scope 只能是 body 或 summary", 400)
    return "body"


def _scope_of(a):
    return _norm_scope(a.get("scope") if isinstance(a, dict) else None, strict=False)


def _folder(core, item_id):
    folder = core._path_of(item_id)
    if not os.path.isdir(folder):
        raise ApiError("item_not_found", "条目不存在", 404)
    return folder


def _read(folder, item_id):
    path = os.path.join(folder, FILE_NAME)
    if not os.path.exists(path):
        return {"version": 1, "item_id": item_id, "annotations": []}
    raw = read_json(path, None)
    if not isinstance(raw, dict) or not isinstance(raw.get("annotations"), list):
        raise ApiError("bad_annotations", "批注文件格式损坏，未覆盖原文件", 500)
    return raw


def _clean_annotation(a, fallback_id=""):
    if not isinstance(a, dict):
        return None
    aid = str(a.get("id") or fallback_id)
    quote = str(a.get("quote") or "")
    note = str(a.get("note") or "")
    if not aid or not quote.strip() or not note.strip():
        return None
    out = {
        "id": aid,
        "scope": _scope_of(a),
        "quote": quote,
        "note": note,
        "prefix": str(a.get("prefix") or "")[:160],
        "suffix": str(a.get("suffix") or "")[:160],
        "created_at": str(a.get("created_at") or ""),
        "updated_at": str(a.get("updated_at") or a.get("created_at") or ""),
    }
    for key in ("start", "end"):
        v = a.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            out[key] = v
    return out


def _query_scope(scope):
    """查询参数里的 scope：None 表示全部，非法值直接 400。"""
    return None if scope is None else _norm_scope(scope)


def _public(doc, item_id, scope=None):
    want = _query_scope(scope)
    anns = []
    for i, a in enumerate(doc.get("annotations") or []):
        c = _clean_annotation(a, "")
        if c and (want is None or c.get("scope") == want):
            anns.append(c)
    return {"item_id": item_id, "annotations": anns}


def list_annotations(core, item_id, scope=None):
    want = _query_scope(scope)
    folder = _folder(core, item_id)
    return _public(_read(folder, item_id), item_id, want)


def _note(value, field="note"):
    if not isinstance(value, str):
        raise ApiError("bad_annotation", f"{field} 必须是字符串", 400)
    text = value.strip()
    if not text:
        raise ApiError("bad_annotation", "批注内容不能为空", 400)
    if len(text) > 4000:
        raise ApiError("bad_annotation", "批注内容过长（最多 4000 字）", 400)
    return text


def _int_or_none(value, field):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ApiError("bad_annotation", f"{field} 必须是非负整数", 400)
    return value


def add_annotation(core, item_id, payload):
    if not isinstance(payload, dict):
        raise ApiError("bad_annotation", "请求体必须是批注对象", 400)
    item_scope = _norm_scope(payload.get("scope"))
    folder = _folder(core, item_id)
    doc = _read(folder, item_id)
    anns = doc.get("annotations") or []
    if sum(1 for a in anns if _scope_of(a) == item_scope) >= MAX_ANNOTATIONS:
        raise ApiError("too_many_annotations", f"单条{SCOPE_LABEL[item_scope]}最多保存 {MAX_ANNOTATIONS} 条批注", 400)
    quote = payload.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        raise ApiError("bad_annotation", "请先选中要批注的文字", 400)
    if len(quote) > 2000:
        raise ApiError("bad_annotation", "一次批注最多选择 2000 字", 400)
    note = _note(payload.get("note"))
    start = _int_or_none(payload.get("start"), "start")
    end = _int_or_none(payload.get("end"), "end")
    if (start is None) != (end is None) or (start is not None and end <= start):
        raise ApiError("bad_annotation", "选区位置无效", 400)
    ts = now_iso()
    aid = "ann_" + ts[:19].replace("-", "").replace(":", "").replace("T", "_") + "_" + rand_code(6)
    while any(isinstance(a, dict) and a.get("id") == aid for a in anns):
        aid = "ann_" + ts[:19].replace("-", "").replace(":", "").replace("T", "_") + "_" + rand_code(6)
    item = {"id": aid, "scope": item_scope, "quote": quote, "note": note,
            "prefix": str(payload.get("prefix") or "")[-160:],
            "suffix": str(payload.get("suffix") or "")[:160],
            "created_at": ts, "updated_at": ts}
    if start is not None:
        item.update({"start": start, "end": end})
    anns.append(item)
    doc.update({"version": 1, "item_id": item_id, "annotations": anns})
    write_json_atomic(os.path.join(folder, FILE_NAME), doc)
    return {"item_id": item_id, "annotation": _clean_annotation(item, aid),
            "annotations": _public(doc, item_id, item_scope)["annotations"]}


def update_annotation(core, item_id, annotation_id, payload, scope=None):
    want = _query_scope(scope)
    if not isinstance(payload, dict) or "note" not in payload:
        raise ApiError("bad_annotation", "请提供要修改的批注内容", 400)
    note = _note(payload.get("note"))
    folder = _folder(core, item_id)
    doc = _read(folder, item_id)
    hit = None
    for a in doc.get("annotations") or []:
        if isinstance(a, dict) and a.get("id") == annotation_id and (want is None or _scope_of(a) == want):
            hit = a
            break
    if hit is None:
        raise ApiError("annotation_not_found", "批注不存在", 404)
    hit["note"] = note
    hit["updated_at"] = now_iso()
    write_json_atomic(os.path.join(folder, FILE_NAME), doc)
    return {"item_id": item_id, "annotation": _clean_annotation(hit, annotation_id),
            "annotations": _public(doc, item_id, want)["annotations"]}


def delete_annotation(core, item_id, annotation_id, scope=None):
    want = _query_scope(scope)
    folder = _folder(core, item_id)
    doc = _read(folder, item_id)
    anns = doc.get("annotations") or []
    keep = [a for a in anns
            if not (isinstance(a, dict) and a.get("id") == annotation_id and (want is None or _scope_of(a) == want))]
    if len(keep) == len(anns):
        raise ApiError("annotation_not_found", "批注不存在", 404)
    doc.update({"version": 1, "item_id": item_id, "annotations": keep})
    write_json_atomic(os.path.join(folder, FILE_NAME), doc)
    return {"ok": True, "id": annotation_id, "item_id": item_id,
            "annotations": _public(doc, item_id, want)["annotations"]}
