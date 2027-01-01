# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""数据表（.xlsx）模型读写：openpyxl（MIT 许可证，可免费商用）。

数据表 = 带字段类型（文本 / 单选 / 数字 / 日期）的 Excel 工作表：
  · 可见工作表「数据表」：第 1 行表头（深绿底白字、冻结、自动筛选），单选列带下拉列表（数据有效性），日期列是真正的 Excel 日期（yyyy-mm-dd）。
  · 隐藏工作表「归墟字段」：保存字段 id / 类型 / 选项 / 视图配置，供归墟再次打开时无损还原；WPS / Excel 打开只看到「数据表」。
"""
import io
import re
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from services.office_common import clip_text, new_id, to_int, to_number

META_SHEET = "归墟字段"
DATA_SHEET = "数据表"
FIELD_TYPES = ("text", "select", "number", "date")
FTYPE_LABEL = {"text": "文本", "select": "单选", "number": "数字", "date": "日期"}
MAX_FIELDS, MAX_RECORDS = 40, 1000
_THIN = Side(style="thin", color="D0D5D2")
_BORDER_ALL = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEAD_FILL = PatternFill("solid", fgColor="FF2E4642")


def default_table_model():
    return {
        "name": "数据表",
        "fields": [
            {"id": "f_text", "name": "文本", "type": "text", "options": []},
            {"id": "f_select", "name": "单选", "type": "select", "options": ["选项1", "选项2", "选项3"]},
            {"id": "f_date", "name": "日期", "type": "date", "options": []},
        ],
        "records": [{"id": "r_1", "values": {}}, {"id": "r_2", "values": {}}, {"id": "r_3", "values": {}}],
        "views": [default_view("表格视图")],
        "activeView": 0,
    }


def default_view(name="表格视图"):
    return {"id": new_id("v"), "name": name, "search": "", "filter": {"field": "", "q": ""},
            "sort": {"field": "", "dir": "asc"}, "group": "", "rowHeight": "normal"}


def _clean_field(f, idx, used_names, used_ids):
    if not isinstance(f, dict):
        return None
    t = str(f.get("type") or "text").lower()
    if t not in FIELD_TYPES:
        t = "text"
    name = clip_text(f.get("name") or f"字段{idx + 1}", 60).replace("\n", " ").strip() or f"字段{idx + 1}"
    base, n = name, 2
    while name.lower() in used_names:
        name = f"{base[: 55]}_{n}"
        n += 1
    used_names.add(name.lower())
    fid = re.sub(r"[^A-Za-z0-9_]", "", str(f.get("id") or ""))[:40] or f"f_{idx + 1}"
    while fid in used_ids:
        fid = new_id("f")
    used_ids.add(fid)
    opts = []
    if t == "select":
        for o in (f.get("options") if isinstance(f.get("options"), list) else [])[:60]:
            s = clip_text(o, 100).replace("\n", " ").strip()
            if s and s not in opts:
                opts.append(s)
        if not opts:
            opts = ["选项1", "选项2", "选项3"]
    return {"id": fid, "name": name, "type": t, "options": opts}


def _clean_value(v, t):
    if v is None:
        return ""
    if t == "number":
        if v == "":
            return ""
        n = to_number(v)
        return n if n is not None else clip_text(v, 60)
    if t == "date":
        s = str(v).strip()
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if m:
            try:
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                return d.strftime("%Y-%m-%d")
            except ValueError:
                return ""
        return ""
    return clip_text(v, 2000)


def _clean_view(v, fields, idx):
    if not isinstance(v, dict):
        return default_view(f"表格视图{idx + 1}" if idx else "表格视图")
    fids = {f["id"] for f in fields}
    filt = v.get("filter") if isinstance(v.get("filter"), dict) else {}
    sort = v.get("sort") if isinstance(v.get("sort"), dict) else {}
    return {
        "id": re.sub(r"[^A-Za-z0-9_]", "", str(v.get("id") or ""))[:40] or new_id("v"),
        "name": clip_text(v.get("name") or f"表格视图{idx + 1}", 40).strip() or f"表格视图{idx + 1}",
        "search": clip_text(v.get("search") or "", 100),
        "filter": {"field": filt.get("field") if filt.get("field") in fids else "", "q": clip_text(filt.get("q") or "", 100)},
        "sort": {"field": sort.get("field") if sort.get("field") in fids else "",
                 "dir": "desc" if str(sort.get("dir")).lower() == "desc" else "asc"},
        "group": v.get("group") if v.get("group") in fids else "",
        "rowHeight": v.get("rowHeight") if v.get("rowHeight") in ("compact", "normal", "tall") else "normal",
    }


def sanitize_table_model(model):
    if not isinstance(model, dict):
        model = {}
    used_names, used_ids, fields = set(), set(), []
    for i, f in enumerate((model.get("fields") if isinstance(model.get("fields"), list) else [])[:MAX_FIELDS]):
        cf = _clean_field(f, i, used_names, used_ids)
        if cf:
            fields.append(cf)
    if not fields:
        return default_table_model()
    fmap = {f["id"]: f for f in fields}
    records, used_rids = [], set()
    for i, r in enumerate((model.get("records") if isinstance(model.get("records"), list) else [])[:MAX_RECORDS]):
        if not isinstance(r, dict):
            continue
        rid = re.sub(r"[^A-Za-z0-9_]", "", str(r.get("id") or ""))[:40] or f"r_{i + 1}"
        while rid in used_rids:
            rid = new_id("r")
        used_rids.add(rid)
        vals_in = r.get("values") if isinstance(r.get("values"), dict) else {}
        vals = {}
        for fid, f in fmap.items():
            if fid in vals_in:
                v = _clean_value(vals_in.get(fid), f["type"])
                if v != "":
                    vals[fid] = v
        records.append({"id": rid, "values": vals})
    views = []
    for i, v in enumerate((model.get("views") if isinstance(model.get("views"), list) else [])[:8]):
        views.append(_clean_view(v, fields, i))
    if not views:
        views = [default_view()]
    active = to_int(model.get("activeView"), 0, 0, len(views) - 1)
    return {"name": clip_text(model.get("name") or "数据表", 60).strip() or "数据表", "fields": fields,
            "records": records, "views": views, "activeView": active}


def _cell_for_xlsx(v, t):
    if v == "" or v is None:
        return None
    if t == "number":
        n = to_number(v)
        return n if n is not None else str(v)
    if t == "date":
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(v))
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                return None
        return None
    return str(v)


def _col_width(name, values, ftype):
    m = len(name) * 2 + 2
    for v in values[:80]:
        s = str(v if v is not None else "")
        w = sum(2 if ord(ch) > 127 else 1 for ch in s)
        m = max(m, w + 2)
    base = max(10, min(38, m + 2))
    if ftype == "date":
        base = max(base, 12)
    return base


def build_table_xlsx_bytes(model, title="未命名数据表"):
    model = sanitize_table_model(model)
    fields, records = model["fields"], model["records"]
    wb = Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    wb.properties.title = title or "未命名数据表"
    wb.properties.creator = "归墟"
    meta = wb.create_sheet(META_SHEET)

    head_font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFFFF")
    body_font = Font(name="Microsoft YaHei", size=11)
    head_align = Alignment(horizontal="left", vertical="center")
    body_align = Alignment(horizontal="left", vertical="center", wrap_text=False)
    # 表头
    for ci, f in enumerate(fields, 1):
        c = ws.cell(row=1, column=ci, value=f["name"])
        c.font, c.fill, c.alignment, c.border = head_font, _HEAD_FILL, head_align, _BORDER_ALL
    ws.row_dimensions[1].height = 24
    # 数据
    col_values = {f["id"]: [] for f in fields}
    for ri, rec in enumerate(records, 2):
        for ci, f in enumerate(fields, 1):
            raw = rec["values"].get(f["id"], "")
            if raw != "":
                col_values[f["id"]].append(raw)
            v = _cell_for_xlsx(raw, f["type"])
            c = ws.cell(row=ri, column=ci)
            c.font, c.alignment, c.border = body_font, body_align, _BORDER_ALL
            if v is not None:
                c.value = v
            if f["type"] == "date":
                c.number_format = "yyyy-mm-dd"
            elif f["type"] == "number":
                c.number_format = "General"
        ws.row_dimensions[ri].height = 22
    for ci, f in enumerate(fields, 1):
        ws.column_dimensions[get_column_letter(ci)].width = _col_width(f["name"], col_values[f["id"]], f["type"])
    last_row = max(1, len(records) + 1)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(fields))}{last_row}"

    # 下拉选项（数据有效性）：短列表直接内联，长列表引用隐藏工作表
    extra_col = 8  # H 列起放长选项
    for ci, f in enumerate(fields, 1):
        if f["type"] != "select" or not f["options"]:
            continue
        dv = DataValidation(type="list", allow_blank=True)
        inline = '"' + ",".join(f["options"]) + '"'
        if len(inline) <= 250 and all("\n" not in o and '"' not in o for o in f["options"]):
            dv.formula1 = inline
        else:
            col = extra_col
            extra_col += 1
            meta.cell(row=1, column=col, value=f["name"] + "_选项").font = Font(bold=True)
            for oi, opt in enumerate(f["options"], 2):
                meta.cell(row=oi, column=col, value=opt)
            dv.formula1 = f"'{META_SHEET}'!${get_column_letter(col)}$2:${get_column_letter(col)}${len(f['options']) + 1}"
        dv.add(f"{get_column_letter(ci)}2:{get_column_letter(ci)}{max(2, last_row)}")
        ws.add_data_validation(dv)

    # 隐藏字段说明页：A 序号 / B 字段id / C 字段名 / D 类型 / E 选项JSON / F 视图JSON（第 2 行）
    import json
    meta["A1"], meta["B1"], meta["C1"], meta["D1"], meta["E1"], meta["F1"] = (
        "__归墟数据表字段__", "id", "name", "type", "options", "views")
    for i, f in enumerate(fields, 2):
        meta.cell(row=i, column=1, value=i - 1)
        meta.cell(row=i, column=2, value=f["id"])
        meta.cell(row=i, column=3, value=f["name"])
        meta.cell(row=i, column=4, value=f["type"])
        meta.cell(row=i, column=5, value=json.dumps(f["options"], ensure_ascii=False))
    meta["F2"] = json.dumps({"views": model["views"], "activeView": model["activeView"],
                             "recordIds": [r["id"] for r in records]}, ensure_ascii=False)[:60000]
    meta.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _infer_type(values):
    vals = [v for v in values if v not in (None, "")]
    if not vals:
        return "text"
    if all(isinstance(v, (date, datetime)) or re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", str(v).strip()) for v in vals):
        return "date"
    if all(to_number(v) is not None for v in vals):
        return "number"
    return "text"


def parse_table_xlsx_bytes(data, fallback_title="未命名数据表"):
    import json
    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = None
    for w in wb.worksheets:
        if w.title != META_SHEET and w.sheet_state == "visible":
            ws = w
            break
    if ws is None:
        ws = wb.worksheets[0]
    meta_rows = []
    views, active_view, record_ids = None, 0, []
    if META_SHEET in wb.sheetnames:
        ms = wb[META_SHEET]
        for r in range(2, min(MAX_FIELDS + 2, ms.max_row + 1)):
            fid = ms.cell(row=r, column=2).value
            name = ms.cell(row=r, column=3).value
            ftype = ms.cell(row=r, column=4).value
            if not fid and not name:
                continue
            try:
                opts = json.loads(ms.cell(row=r, column=5).value or "[]")
            except Exception:
                opts = []
            meta_rows.append({"id": str(fid or ""), "name": str(name or ""), "type": str(ftype or "text"),
                              "options": opts if isinstance(opts, list) else []})
        raw_views = ms["F2"].value
        if raw_views:
            try:
                vv = json.loads(raw_views)
                if isinstance(vv, dict) and isinstance(vv.get("views"), list):
                    views, active_view = vv["views"], vv.get("activeView", 0)
                if isinstance(vv, dict) and isinstance(vv.get("recordIds"), list):
                    record_ids = [str(x) for x in vv["recordIds"][:MAX_RECORDS]]
            except Exception:
                views = None

    max_c = min(MAX_FIELDS, max(1, ws.max_column or 1))
    # 表头名
    headers = []
    for c in range(1, max_c + 1):
        v = ws.cell(row=1, column=c).value
        headers.append(clip_text(v, 60).replace("\n", " ").strip() if v is not None else "")
    # 去掉右侧全空列
    data_rows = []
    max_r = min(MAX_RECORDS + 1, max(1, ws.max_row or 1))
    for r in range(2, max_r + 1):
        vals = [ws.cell(row=r, column=c).value for c in range(1, max_c + 1)]
        if all(v is None or str(v).strip() == "" for v in vals):
            # 归墟写入过的空白记录（带字段样式、有 recordIds 记录）保留；Excel 里新加的全空行忽略
            if len(record_ids) >= r - 1:
                data_rows.append(vals)
            continue
        data_rows.append(vals)
    # 去掉表头与数据都完全为空的尾部列
    used_cols = []
    for ci in range(max_c):
        if headers[ci] or any(ci < len(row) and row[ci] not in (None, "") for row in data_rows):
            used_cols.append(ci)
    if not used_cols:
        return sanitize_table_model({"name": fallback_title, "fields": [meta_rows[0]] if meta_rows else None,
                                     "records": []})
    used_meta = set()
    fields, col_field = [], []
    for ci in used_cols:
        name = headers[ci] or f"字段{ci + 1}"
        m = next((x for k, x in enumerate(meta_rows) if k not in used_meta and x["name"] == name), None)
        if m is None and ci < len(meta_rows) and ci not in used_meta:
            m = meta_rows[ci]
        if m is not None:
            used_meta.add(meta_rows.index(m))
            ftype = m["type"] if m["type"] in FIELD_TYPES else "text"
            fid = m["id"] or new_id("f")
            opts = m.get("options") or []
        else:
            ftype = _infer_type([row[ci] for row in data_rows if ci < len(row)])
            fid = new_id("f")
            opts = []
        fields.append({"id": fid, "name": name, "type": ftype, "options": opts})
        col_field.append((ci, fields[-1]))
    # 字段重名 / id 去重统一交给 sanitize，这里保持列顺序映射：按位置重建避免重名后错位
    seen = {}
    clean_fields, mapping = [], []
    for ci, f in col_field:
        nm, n = f["name"], 2
        while nm.lower() in seen:
            nm = f"{f['name']}_{n}"
            n += 1
        seen[nm.lower()] = 1
        nf = dict(f, name=nm)
        clean_fields.append(nf)
        mapping.append((ci, nf))
    records = []
    for ri, row in enumerate(data_rows, 1):
        vals = {}
        for ci, f in mapping:
            raw = row[ci] if ci < len(row) else None
            if raw is None:
                continue
            if f["type"] == "date":
                if isinstance(raw, (datetime, date)):
                    v = raw.strftime("%Y-%m-%d")
                else:
                    v = _clean_value(raw, "date")
            elif f["type"] == "number":
                v = _clean_value(raw, "number")
            else:
                v = clip_text(raw, 2000).strip() if isinstance(raw, str) else str(raw)
                if f["type"] == "select" and v and v not in f["options"]:
                    f["options"] = list(f["options"]) + [v]
            if v != "":
                vals[f["id"]] = v
        records.append({"id": (record_ids[ri - 1] if ri - 1 < len(record_ids) else f"r_{ri}"), "values": vals})
    model = {"name": fallback_title, "fields": clean_fields, "records": records,
             "views": views if views else None, "activeView": active_view}
    return sanitize_table_model(model)


def _disp(v, ftype):
    if v is None or v == "":
        return ""
    return str(v).replace("|", "\\|").replace("\n", " ")


def table_preview_md(model, filename, limit=15):
    model = sanitize_table_model(model)
    fields, records = model["fields"], model["records"]
    out = [f"> 数据表原件：`附件/{filename}`（Excel `.xlsx`：单选列带下拉列表、日期列是真正的日期格式；可用 WPS 表格 / Microsoft Excel 打开）", ""]
    out.append("| " + " | ".join(str(f["name"]).replace("|", "\\|") for f in fields) + " |")
    out.append("| " + " | ".join("---" for _ in fields) + " |")
    for rec in records[:limit]:
        out.append("| " + " | ".join(_disp(rec["values"].get(f["id"], ""), f["type"]) for f in fields) + " |")
    if not records:
        out.append("| " + " | ".join(" " for _ in fields) + " |")
    out.append("")
    out.append(f"共 {len(records)} 条记录 · {len(fields)} 个字段" + (f"（仅预览前 {limit} 条，完整数据见原件）" if len(records) > limit else ""))
    return "\n".join(out).strip() + "\n"
