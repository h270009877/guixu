# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""表格（.xlsx）模型读写：openpyxl（MIT 许可证，可免费商用）。

模型：
  {"sheets":[{"name":"Sheet1","rows":40,"cols":12,
      "cells":{"A1":{"v":"月份","s":{"b":true,"bg":"#E8EFEA","color":"#1F2933","fs":12,"ha":"center","nf":"general"}}},
      "colWidths":{"A":120},"rowHeights":{"1":28},"merges":["A1:B1"],"freeze":"A2"}],"active":0}
单元格值：字符串 / 数字 / 以 = 开头的公式；日期用 nf="date" + "YYYY-MM-DD" 字符串保存，写盘时转成真正的 Excel 日期。
"""
import io
import re
from datetime import date, datetime, time

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import column_index_from_string, get_column_letter

from services.office_common import MAX_CELLS, clean_hex, clip_text, hex6, to_int, to_number

DEFAULT_ROWS, DEFAULT_COLS = 40, 12
MAX_SHEETS, MAX_ROWS, MAX_COLS = 12, 200, 26
NF_LABEL = {"general": "常规", "number": "数值 0.00", "integer": "整数 1,234", "currency": "货币 ¥", "percent": "百分比", "date": "日期", "text": "文本"}
_NF = {"general": "General", "number": "#,##0.00", "integer": "#,##0", "currency": "¥#,##0.00",
       "percent": "0.00%", "date": "yyyy-mm-dd", "text": "@"}
_HAS = ("left", "center", "right", "justify")
_VAS = ("top", "center", "bottom")
_REF_RE = re.compile(r"^\$?([A-Z]{1,2})\$?([1-9][0-9]{0,2})$")
_THIN = Side(style="thin", color="D0D5D2")
_BORDER_ALL = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def parse_ref(ref):
    """'B3' → (row, col) 1 基；非法返回 None。"""
    m = _REF_RE.match(str(ref or "").strip().upper().replace("$", ""))
    if not m:
        return None
    c = column_index_from_string(m.group(1))
    return int(m.group(2)), c


def ref_of(r, c):
    return f"{get_column_letter(c)}{r}"


def default_sheet_model():
    return {"sheets": [{"name": "Sheet1", "rows": DEFAULT_ROWS, "cols": DEFAULT_COLS, "cells": {},
                        "colWidths": {}, "rowHeights": {}, "merges": [], "freeze": ""}], "active": 0}


def _clean_sheet_name(name, idx, used):
    raw = re.sub(r"[\[\]:*?/\\]", "", str(name or "")).strip()[:31] or f"Sheet{idx + 1}"
    base, n = raw, 2
    while raw.lower() in used:
        suffix = f"_{n}"
        raw = (base[: 31 - len(suffix)] + suffix)
        n += 1
    used.add(raw.lower())
    return raw


def _clean_style(s):
    if not isinstance(s, dict):
        return {}
    out = {}
    for k in ("b", "i", "u", "s", "wrap", "border"):
        if k in s and s.get(k):
            out[k] = True
    if s.get("fs") is not None:
        fs = to_number(s.get("fs"))
        if fs:
            out["fs"] = max(6, min(72, fs if isinstance(fs, float) else int(fs)))
    for k in ("color", "bg"):
        c = clean_hex(s.get(k), None)
        if c:
            out[k] = c
    if s.get("ha") in _HAS:
        out["ha"] = s["ha"]
    if s.get("va") in _VAS:
        out["va"] = s["va"]
    if s.get("nf") in _NF:
        out["nf"] = s["nf"]
    return out


def _clean_value(v, style, limit=2000):
    if v is None:
        return None
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
            return None
        return v
    s = str(v)
    if s == "":
        return None
    if s.startswith("=") and len(s) > 1:
        return s[:500]
    if style.get("nf") == "date":
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s.strip())
        if m:
            try:
                date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            except ValueError:
                pass
    if style.get("nf") in ("number", "integer", "currency", "percent"):
        n = to_number(s)
        if n is not None:
            return n
    return clip_text(s, limit)


def sanitize_sheet_model(model):
    if not isinstance(model, dict) or not isinstance(model.get("sheets"), list) or not model["sheets"]:
        return default_sheet_model()
    used, sheets = set(), []
    for si, sh in enumerate(model["sheets"][:MAX_SHEETS]):
        if not isinstance(sh, dict):
            continue
        name = _clean_sheet_name(sh.get("name"), si, used)
        rows = to_int(sh.get("rows"), DEFAULT_ROWS, 10, MAX_ROWS)
        cols = to_int(sh.get("cols"), DEFAULT_COLS, 4, MAX_COLS)
        cells = {}
        raw_cells = sh.get("cells") if isinstance(sh.get("cells"), dict) else {}
        for ref, cell in list(raw_cells.items())[:MAX_CELLS]:
            pos = parse_ref(ref)
            if not pos or not isinstance(cell, dict):
                continue
            r, c = pos
            if r > rows or c > cols:
                rows, cols = max(rows, min(MAX_ROWS, r)), max(cols, min(MAX_COLS, c))
                if r > rows or c > cols:
                    continue
            st = _clean_style(cell.get("s"))
            val = _clean_value(cell.get("v"), st)
            if val is None and not st:
                continue
            obj = {}
            if val is not None:
                obj["v"] = val
            if st:
                obj["s"] = st
            if obj:
                cells[f"{get_column_letter(c)}{r}"] = obj
        merges, covered = [], set()
        for mg in (sh.get("merges") if isinstance(sh.get("merges"), list) else [])[:200]:
            parts = str(mg or "").upper().split(":")
            if len(parts) != 2:
                continue
            a, b = parse_ref(parts[0]), parse_ref(parts[1])
            if not a or not b:
                continue
            r1, r2 = sorted((a[0], b[0]))
            c1, c2 = sorted((a[1], b[1]))
            if r1 == r2 and c1 == c2:
                continue
            if r2 > rows or c2 > cols:
                continue
            box = {(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}
            if box & covered:
                continue
            covered |= box
            merges.append(f"{ref_of(r1, c1)}:{ref_of(r2, c2)}")
        # 合并区域里除左上角外的值清空（与 Excel 行为一致）
        for mg in merges:
            a, b = [parse_ref(x) for x in mg.split(":")]
            for r in range(a[0], b[0] + 1):
                for c in range(a[1], b[1] + 1):
                    if (r, c) != (a[0], a[1]):
                        cells.pop(ref_of(r, c), None)
        cw = {}
        for k, v in (sh.get("colWidths") if isinstance(sh.get("colWidths"), dict) else {}).items():
            k = str(k).upper()
            if re.fullmatch(r"[A-Z]{1,2}", k) and column_index_from_string(k) <= cols:
                w = to_number(v)
                if w is not None:
                    cw[k] = max(30, min(500, int(round(w))))
        rh = {}
        for k, v in (sh.get("rowHeights") if isinstance(sh.get("rowHeights"), dict) else {}).items():
            try:
                r = int(k)
            except (TypeError, ValueError):
                continue
            if 1 <= r <= rows:
                h = to_number(v)
                if h is not None:
                    rh[str(r)] = max(14, min(300, int(round(h))))
        fz = str(sh.get("freeze") or "").upper().replace("$", "")
        if fz:
            p = parse_ref(fz)
            if not p or p == (1, 1) or p[0] > rows or p[1] > cols:
                fz = ""
        sheets.append({"name": name, "rows": rows, "cols": cols, "cells": cells, "colWidths": cw,
                       "rowHeights": rh, "merges": merges, "freeze": fz})
    if not sheets:
        return default_sheet_model()
    active = to_int(model.get("active"), 0, 0, len(sheets) - 1)
    return {"sheets": sheets, "active": active}


def _openpyxl_font(style):
    return Font(name="Microsoft YaHei", size=style.get("fs") or 11, bold=bool(style.get("b")),
                italic=bool(style.get("i")), underline="single" if style.get("u") else None,
                strike=bool(style.get("s")), color=("FF" + hex6(style["color"])) if style.get("color") else None)


def _apply_style(cell, s):
    if not s:
        return
    cell.font = _openpyxl_font(s)
    if s.get("bg"):
        cell.fill = PatternFill("solid", fgColor="FF" + hex6(s["bg"]))
    cell.alignment = Alignment(horizontal=s.get("ha") or None, vertical=s.get("va") or None, wrap_text=bool(s.get("wrap")))
    if s.get("border"):
        cell.border = _BORDER_ALL
    if s.get("nf"):
        cell.number_format = _NF.get(s["nf"], "General")


def _cell_payload(ref, cell):
    st = cell.get("s") or {}
    nf = st.get("nf", "general")
    v = cell.get("v")
    if v is None:
        return None
    if nf == "date":
        s = str(v)
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                return s
        return s
    if isinstance(v, str) and v.startswith("="):
        return v
    if nf in ("number", "integer", "currency", "percent"):
        n = to_number(v)
        return n if n is not None else v
    if isinstance(v, (int, float)):
        return v
    return str(v)


def build_xlsx_bytes(model, title="未命名表格"):
    model = sanitize_sheet_model(model)
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.title = title or "未命名表格"
    wb.properties.creator = "归墟"
    for sh in model["sheets"]:
        ws = wb.create_sheet(title=sh["name"])
        for ref, cell in sh["cells"].items():
            p = parse_ref(ref)
            if not p:
                continue
            v = _cell_payload(ref, cell)
            c = ws.cell(row=p[0], column=p[1])
            if v is not None:
                c.value = v
            _apply_style(c, cell.get("s") or {})
        for mg in sh["merges"]:
            try:
                ws.merge_cells(mg)
            except Exception:
                pass
        for k, w in sh["colWidths"].items():
            # 像素 → Excel 列宽字符数（约 7px 一字符）
            ws.column_dimensions[k].width = max(4.0, round((w - 5) / 7.0, 2))
        for k, h in sh["rowHeights"].items():
            ws.row_dimensions[int(k)].height = round(h * 72.0 / 96.0, 2)
        if sh["freeze"]:
            ws.freeze_panes = sh["freeze"]
        # 自动筛选：有数据时给首行加筛选（方便在 Excel / WPS 里直接筛）
        last_row = max([parse_ref(r)[0] for r in sh["cells"] if parse_ref(r)] or [0])
        last_col = max([parse_ref(r)[1] for r in sh["cells"] if parse_ref(r)] or [0])
        if last_row >= 1 and last_col >= 1:
            ws.auto_filter.ref = f"A1:{ref_of(last_row, last_col)}"
        ws.sheet_view.showGridLines = True
    active = min(model.get("active", 0), len(wb.sheetnames) - 1)
    wb.active = active
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------- 解析 ----------------
def _rgb(color):
    if color is None:
        return None
    try:
        if getattr(color, "type", None) == "rgb" and color.rgb:
            s = str(color.rgb)
            if len(s) == 8:
                s = s[2:]
            return clean_hex(s, None)
    except Exception:
        return None
    return None


def _nf_kind(fmt):
    f = str(fmt or "General").lower()
    if f in ("general", "", "g"):
        return "general"
    if "@" in f:
        return "text"
    if "%" in f:
        return "percent"
    if any(x in f for x in ("¥", "$", "€", "£")) or "currency" in f:
        return "currency"
    if any(x in f for x in ("yy", "mm-dd", "d-m", "m/d", "h:mm")):
        return "date"
    if any(x in f for x in ("#,##0", "0.00", "0.0", "0")):
        return "integer" if "." not in f and "#" in f else "number"
    return "general"


def _extract_style(cell):
    st = {}
    try:
        f = cell.font
        if f is not None:
            if f.bold:
                st["b"] = True
            if f.italic:
                st["i"] = True
            if f.underline and str(f.underline) not in ("None", "none"):
                st["u"] = True
            if f.strike:
                st["s"] = True
            if f.sz and abs(float(f.sz) - 11) > 0.01:
                fs = float(f.sz)
                st["fs"] = int(fs) if fs.is_integer() else fs
            c = _rgb(f.color)
            if c and c != "#000000":
                st["color"] = c
    except Exception:
        pass
    try:
        fill = cell.fill
        if fill is not None and getattr(fill, "fill_type", None) == "solid":
            c = _rgb(fill.start_color)
            if c and c != "#FFFFFF":
                st["bg"] = c
    except Exception:
        pass
    try:
        al = cell.alignment
        if al is not None:
            if al.horizontal in _HAS:
                st["ha"] = al.horizontal
            if al.vertical in ("top", "center", "bottom"):
                st["va"] = al.vertical
            if al.wrap_text:
                st["wrap"] = True
    except Exception:
        pass
    try:
        b = cell.border
        if b is not None and any(getattr(getattr(b, side), "style", None) for side in ("left", "right", "top", "bottom")):
            st["border"] = True
    except Exception:
        pass
    try:
        nf = _nf_kind(cell.number_format)
        if nf != "general":
            st["nf"] = nf
    except Exception:
        pass
    return st


def _extract_value(cell, st):
    v = cell.value
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, time):
        return v.strftime("%H:%M:%S")
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer() and st.get("nf") != "number":
        # 保留数字原样，展示层自行决定小数位
        return int(v) if abs(v) < 1e15 else v
    if isinstance(v, (int, float)):
        return v
    s = str(v)
    if s.startswith("="):
        return s[:500]
    return clip_text(s, 2000)


def parse_xlsx_bytes(data, sheet_limit=MAX_SHEETS):
    wb = load_workbook(io.BytesIO(data), data_only=False, read_only=False)
    sheets = []
    for ws in wb.worksheets[:sheet_limit]:
        max_r = min(MAX_ROWS, max(DEFAULT_ROWS, int(ws.max_row or 1) + 4))
        max_c = min(MAX_COLS, max(DEFAULT_COLS, int(ws.max_column or 1) + 2))
        cells = {}
        first_data_row, last_data_row, last_data_col = 1, 1, 1
        for row in ws.iter_rows(min_row=1, max_row=min(max_r, MAX_ROWS), max_col=min(max_c, MAX_COLS)):
            for cell in row:
                if cell.value is None and not cell.has_style:
                    continue
                st = _extract_style(cell)
                v = _extract_value(cell, st)
                if v is None and not st:
                    continue
                obj = {}
                if v is not None:
                    obj["v"] = v
                    first_data_row, last_data_row = min(first_data_row, cell.row), max(last_data_row, cell.row)
                    last_data_col = max(last_data_col, cell.column)
                if st:
                    obj["s"] = st
                if obj:
                    cells[cell.coordinate] = obj
                    if len(cells) >= MAX_CELLS:
                        break
            if len(cells) >= MAX_CELLS:
                break
        colw = {}
        for key, dim in ws.column_dimensions.items():
            if dim.width and dim.customWidth:
                try:
                    ci = column_index_from_string(key)
                except Exception:
                    continue
                if ci <= max_c:
                    colw[key] = max(30, min(500, int(round(dim.width * 7 + 5))))
        rowh = {}
        for key, dim in ws.row_dimensions.items():
            if dim.height and getattr(dim, "customHeight", False) and int(key) <= max_r:
                rowh[str(int(key))] = max(14, min(300, int(round(dim.height * 96 / 72))))
        merges = []
        for rng in ws.merged_cells.ranges:
            if rng.max_row <= max_r and rng.max_col <= max_c:
                merges.append(str(rng))
        fz = str(ws.freeze_panes or "").upper()
        if fz == "A1":
            fz = ""
        # 首行有数据时自动筛选会在保存时自动重设，这里不用读取
        sheets.append({"name": ws.title, "rows": max_r, "cols": max_c, "cells": cells, "colWidths": colw,
                       "rowHeights": rowh, "merges": merges, "freeze": fz})
    if not sheets:
        return default_sheet_model()
    active = 0
    try:
        active = wb.worksheets.index(wb.active)
    except Exception:
        pass
    return sanitize_sheet_model({"sheets": sheets, "active": active})


def _fmt_cell(v, s=None):
    if v is None or v == "":
        return ""
    s = s or {}
    nf = s.get("nf", "general")
    try:
        if nf == "percent" and isinstance(v, (int, float)):
            return f"{v * 100:.2f}".rstrip("0").rstrip(".") + "%"
        if nf == "currency" and isinstance(v, (int, float)):
            return f"¥{v:,.2f}"
        if nf == "number" and isinstance(v, (int, float)):
            return f"{v:,.2f}"
        if nf == "integer" and isinstance(v, (int, float)):
            return f"{v:,.0f}"
    except Exception:
        pass
    return str(v).replace("|", "\\|").replace("\n", " ")


def sheet_preview_md(model, filename, max_rows=18, max_cols=8):
    model = sanitize_sheet_model(model)
    out = [f"> 表格原件：`附件/{filename}`（Excel `.xlsx`，可用 WPS 表格 / Microsoft Excel 打开继续编辑）", ""]
    for sh in model["sheets"][:3]:
        cells = sh["cells"]
        last_r = max([parse_ref(r)[0] for r in cells] or [0])
        last_c = max([parse_ref(r)[1] for r in cells] or [0])
        if not last_r:
            out += [f"**{sh['name']}**：空白工作表（打开编辑器开始输入）", ""]
            continue
        c_lim = min(max_cols, max(last_c, 2))
        out += [f"**{sh['name']}**（{sh['rows']} 行 × {sh['cols']} 列）", ""]
        for r in range(1, min(last_r, max_rows) + 1):
            vals = [_fmt_cell(cells.get(ref_of(r, c), {}).get("v"), cells.get(ref_of(r, c), {}).get("s")) for c in range(1, c_lim + 1)]
            out.append("| " + " | ".join(vals) + " |")
            if r == 1:
                out.append("| " + " | ".join("---" for _ in range(c_lim)) + " |")
        if last_r > max_rows or last_c > c_lim:
            out.append(f"\n> 仅预览前 {max_rows} 行 × {c_lim} 列，完整内容见原件。")
        out.append("")
    return "\n".join(out).strip() + "\n"
