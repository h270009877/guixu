# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""新建办公文件（v0.9.1）：零依赖生成可用的 Word（.docx）/ Excel（.xlsx，含简单柱状图）/ CSV 数据表 / PNG 图表。

全部用标准库实现（zipfile + struct + zlib），不引入第三方包：
  · build_docx(title, paragraphs)  → 最小 OOXML 文档：标题 + 正文段落（Word / WPS 可直接打开编辑）
  · build_xlsx(title, headers, rows, chart=True) → 工作表（首行加粗、列宽）+ 内嵌 PNG 柱状图
  · build_csv(headers, rows) → UTF-8 BOM 的 CSV（Excel 双击不乱码）
  · png_bar_chart(labels, values) → 纯 Python 绘制的柱状图 PNG（无文字，配色与界面一致）
  · create_office_item(core, payload) → 生成附件写入条目 附件/，并把预览写进正文 Markdown
生成的文件只落在条目 附件/ 下，由 /api/v1/items/{id}/file/附件/<文件名> 下载（后缀白名单）。
"""
import csv
import io
import struct
import zipfile
import zlib
from xml.sax.saxutils import escape as _xesc

from core import clean_title
from errors import ApiError

KIND_LABEL = {"docx": "Word 图文文档", "xlsx": "Excel 表格", "csv": "CSV 数据表", "chart": "图表"}
KIND_EXT = {"docx": ".docx", "xlsx": ".xlsx", "csv": ".csv", "chart": ".png"}
KIND_TYPE = {"docx": "doc", "xlsx": "xlsx", "csv": "csv", "chart": "chart"}

DEFAULT_TABLE = ("月份,曝光,点击",
                 "1月,1200,86\n2月,1850,132\n3月,1600,118\n4月,2400,205")

# 图表配色（与界面主色一致：深青绿柱 + 浅灰网格 + 米白底）
_C_BG = (255, 255, 255)
_C_GRID = (236, 238, 244)
_C_AXIS = (207, 207, 201)
_C_BAR = (46, 70, 66)
_C_BAR_TOP = (200, 162, 90)


def _esc(s):
    return _xesc(str(s if s is not None else ""))


def _zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if isinstance(data, str):
                data = data.encode("utf-8")
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return buf.getvalue()


# ---------------- PNG 绘制 ----------------
def _png(width, height, pixels):
    """pixels: bytearray，长度 width*height*3（RGB）→ PNG 字节。"""
    raw = bytearray()
    row = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * row:(y + 1) * row])

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def _fill_rect(px, W, H, x0, y0, x1, y1, color):
    x0, x1 = max(0, int(x0)), min(W, int(x1))
    y0, y1 = max(0, int(y0)), min(H, int(y1))
    if x1 <= x0 or y1 <= y0:
        return
    seg = bytes(color) * (x1 - x0)
    for y in range(y0, y1):
        off = (y * W + x0) * 3
        px[off:off + len(seg)] = seg


def png_bar_chart(labels, values, width=640, height=360):
    """极简柱状图（无文字标签，仅柱体 / 网格 / 坐标轴）。labels 可为空；values 为非负数列表。"""
    vals = []
    for v in values or []:
        try:
            vals.append(max(0.0, float(v)))
        except (TypeError, ValueError):
            vals.append(0.0)
    if not vals:
        vals = [0.0]
    W, H = int(width), int(height)
    px = bytearray(bytes(_C_BG) * (W * H))
    left, right, top, bottom = 44, 24, 26, 34
    pw, ph = W - left - right, H - top - bottom
    _fill_rect(px, W, H, left, top, left + pw, top + ph + 1, _C_GRID)
    _fill_rect(px, W, H, left + 1, top, left + pw - 1, top + ph, _C_BG)
    vmax = max(vals) if max(vals) > 0 else 1.0
    # 取整刻度（1 / 2 / 5 × 10^n）
    import math
    exp = 10 ** max(0, int(math.floor(math.log10(vmax))) - 1)
    step = vmax / 5.0
    step = max(exp, (int(step / exp) + (1 if step % exp else 0)) * exp)
    axis_max = step * 5
    if axis_max < vmax:
        axis_max = step * 6
    for i in range(6):
        y = top + ph - int(round(ph * (i * step) / axis_max))
        _fill_rect(px, W, H, left, y, left + pw, y + 1, _C_GRID if i else _C_AXIS)
    n = len(vals)
    slot = pw / float(n)
    bw = max(6, int(slot * 0.56))
    for i, v in enumerate(vals):
        bx0 = left + slot * i + (slot - bw) / 2.0
        bh = int(round(ph * v / axis_max))
        y1 = top + ph
        y0 = y1 - bh
        _fill_rect(px, W, H, bx0, y0, bx0 + bw, y1, _C_BAR)
        cap = min(bh, max(3, int(bh * 0.18)))
        if cap:
            _fill_rect(px, W, H, bx0, y0, bx0 + bw, y0 + cap, _C_BAR_TOP)
    _fill_rect(px, W, H, left, top + ph, left + pw, top + ph + 1, _C_AXIS)
    _fill_rect(px, W, H, left, top, left + 1, top + ph + 1, _C_AXIS)
    return _png(W, H, px)


# ---------------- Word（.docx） ----------------
_DOCX_CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""
_DOCX_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
_DOCX_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""
_DOCX_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="140" w:line="320" w:lineRule="auto"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:spacing w:after="240"/></w:pPr><w:rPr><w:b/><w:sz w:val="40"/><w:color w:val="1B1B19"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="30"/><w:color w:val="2E4642"/></w:rPr></w:style>
</w:styles>"""


def _docx_para(text, style=None):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    runs = []
    for i, piece in enumerate(str(text).split("\n")):
        if i:
            runs.append("<w:r><w:br/></w:r>")
        runs.append(f'<w:r><w:t xml:space="preserve">{_esc(piece)}</w:t></w:r>')
    return f"<w:p>{ppr}{''.join(runs)}</w:p>"


def build_docx(title, paragraphs=None):
    """最小可用 .docx：标题（Title 样式）+ 若干段落；以 # 开头的行按 Heading1 排版。"""
    body = [_docx_para(title or "未命名文档", "Title")]
    lines = paragraphs or []
    for ln in lines:
        s = str(ln or "").rstrip()
        if not s.strip():
            continue
        if s.lstrip().startswith("#"):
            body.append(_docx_para(s.lstrip().lstrip("#").strip() or "章节", "Heading1"))
        else:
            body.append(_docx_para(s))
    if len(body) == 1:
        body.append(_docx_para("在这里开始写正文…"))
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="851" w:footer="992" w:gutter="0"/></w:sectPr>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + sect + "</w:body></w:document>")
    return _zip_bytes({
        "[Content_Types].xml": _DOCX_CT, "_rels/.rels": _DOCX_RELS,
        "word/document.xml": doc, "word/_rels/document.xml.rels": _DOCX_DOC_RELS,
        "word/styles.xml": _DOCX_STYLES,
    })


# ---------------- Excel（.xlsx，内嵌 PNG 图表） ----------------
_XL_CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>
</Types>"""
_XL_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
_XL_WB = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>"""
_XL_WB_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""
_XL_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>
</styleSheet>"""
_XL_SHEET_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing1.xml"/>
</Relationships>"""
_XL_DRAW_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image1.png"/>
</Relationships>"""
_XL_DRAWING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<xdr:twoCellAnchor editAs="oneCell">
<xdr:from><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
<xdr:to><xdr:col>12</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>17</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="2" name="Chart 1"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>
<xdr:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>
<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="5486400" cy="3200400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>
</xdr:pic><xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>"""


def _col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _xlsx_cell(ref, val, header=False):
    style = ' s="1"' if header else ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f'<c r="{ref}"{style}><v>{val}</v></c>'
    s = str(val if val is not None else "")
    if s.lstrip("-").replace(".", "", 1).isdigit() and not header:
        return f'<c r="{ref}"{style}><v>{s}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{_esc(s)}</t></is></c>'


def build_xlsx(title, headers, rows, chart=True):
    """最小可用 .xlsx：首行表头加粗、自动列宽、数值按数字写入；chart=True 时在第 1 行右侧嵌入柱状图 PNG。"""
    headers = list(headers or [])
    rows = [list(r) for r in (rows or [])]
    if not headers:
        headers = ["项目", "数值"]
    ncol = max([len(headers)] + [len(r) for r in rows]) if rows else len(headers)
    headers = headers + [""] * (ncol - len(headers))

    def pad(r):
        return list(r) + [""] * (ncol - len(r))

    table = [headers] + [pad(r) for r in rows]
    maxlen = [0] * ncol
    for r in table:
        for i, v in enumerate(r):
            maxlen[i] = max(maxlen[i], len(str(v)))
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(42, max(10, maxlen[i] + 3))}" customWidth="1"/>'
                   for i in range(ncol))
    xml_rows = []
    for ri, r in enumerate(table, 1):
        cells = "".join(_xlsx_cell(f"{_col_letter(ci)}{ri}", v, header=(ri == 1)) for ci, v in enumerate(r))
        xml_rows.append(f'<row r="{ri}">{cells}</row>')
    drawing = '<drawing r:id="rId1"/>' if chart else ""
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
             f'<cols>{cols}</cols><sheetData>{"".join(xml_rows)}</sheetData>{drawing}</worksheet>')
    files = {
        "[Content_Types].xml": _XL_CT, "_rels/.rels": _XL_RELS,
        "xl/workbook.xml": _XL_WB, "xl/_rels/workbook.xml.rels": _XL_WB_RELS,
        "xl/styles.xml": _XL_STYLES, "xl/worksheets/sheet1.xml": sheet,
    }
    if chart:
        labels, values = [], []
        for r in rows:
            if not r:
                continue
            labels.append(str(r[0]))
            num = 0.0
            for v in r[1:]:
                try:
                    num = float(v)
                    break
                except (TypeError, ValueError):
                    continue
            values.append(num)
        if not values:
            values, labels = [0.0], ["—"]
        files.update({
            "xl/worksheets/_rels/sheet1.xml.rels": _XL_SHEET_RELS,
            "xl/drawings/drawing1.xml": _XL_DRAWING,
            "xl/drawings/_rels/drawing1.xml.rels": _XL_DRAW_RELS,
            "xl/media/image1.png": png_bar_chart(labels, values),
        })
    return _zip_bytes(files)


# ---------------- CSV ----------------
def _csv_safe_cell(v):
    """电子表格公式注入防护：保留严格负数，文本型危险前缀以单引号强制按文本显示。"""
    if not isinstance(v, str) or not v:
        return v
    probe = v.lstrip(" \t\r\n")
    if not probe:
        return v
    if probe[0] in "=+@":
        return "'" + v
    if probe[0] == "-":
        try:
            float(probe)
        except ValueError:
            return "'" + v
    if v[0] in "\t\r\n":
        return "'" + v
    return v


def build_csv(headers, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([_csv_safe_cell(v) for v in list(headers or [])])
    for r in rows or []:
        w.writerow([_csv_safe_cell(v) for v in list(r)])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ---------------- 输入解析 ----------------
def parse_delimited(text, default=DEFAULT_TABLE, max_rows=200, max_cols=26):
    """把多行「逗号 / Tab 分隔」文本解析成 (表头, 数据行)。空输入回退到默认示例数据。

    default 既支持多行字符串，也支持 (表头, 多行数据) 元组（模块常量 DEFAULT_TABLE 就是元组）。
    """
    raw = str(text or "").replace("\t", ",").replace("，", ",")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        if isinstance(default, (tuple, list)):
            raw = "\n".join(str(x) for x in default)
        else:
            raw = str(default or "")
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    rows = [[c.strip() for c in ln.split(",")][:max_cols] for ln in lines[:max_rows + 1]]
    header = rows[0] if rows else ["项目", "数值"]
    body = rows[1:]
    width = max([len(header)] + [len(r) for r in body]) if body else len(header)
    header = (header + [f"列{i + 1}" for i in range(width)])[:width]
    body = [(r + [""] * (width - len(r)))[:width] for r in body]
    return header, body


def _md_table(headers, rows, limit=60):
    def cell(v):
        return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(cell(h) for h in headers) + " |",
           "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows[:limit]:
        out.append("| " + " | ".join(cell(c) for c in r) + " |")
    if len(rows) > limit:
        out.append(f"\n> 仅预览前 {limit} 行，完整数据见附件文件。")
    return "\n".join(out)


def _chart_series(text):
    raw = str(text or "").replace("\t", ",").replace("，", ",")
    labels, values = [], []
    for ln in raw.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        parts = [c.strip() for c in ln.split(",")]
        if len(parts) < 2:
            continue
        try:
            v = float(parts[-1])
        except ValueError:
            continue
        labels.append(parts[0] or f"项{len(labels) + 1}")
        values.append(max(0.0, v))
    if not values:
        for ln in "1月,1200\n2月,1850\n3月,1600\n4月,2400".splitlines():
            a, b = ln.split(",")
            labels.append(a)
            values.append(float(b))
    return labels[:40], values[:40]


# ---------------- 条目创建 ----------------
def create_office_item(core, payload):
    """按前端「新建文件」弹窗的输入生成条目 + 附件文件，返回新建条目。"""
    b = payload or {}
    kind = str(b.get("kind") or "").strip().lower()
    if kind not in KIND_LABEL:
        raise ApiError("bad_kind", "新建类型只能是 docx / xlsx / csv / chart", 400)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("title_required", "文件标题必填", 400)
    if len(title) > 120:
        title = title[:120]
    category = str(b.get("category") or "").strip()
    topic = str(b.get("topic") or "").strip() or "通用"
    tags = b.get("tags")
    lib_id = b.get("library_id") or core.current_library()
    text = b.get("content")
    if isinstance(text, list):
        text = "\n".join(str(x) for x in text)

    ext = KIND_EXT[kind]
    fname = clean_title(title, 24) + ext
    label = KIND_LABEL[kind]
    if kind == "docx":
        lines = [ln for ln in str(text or "").splitlines()]
        data = build_docx(title, lines)
        body = f"# {title}\n\n> Word 图文文档：原件保存在 `附件/{fname}`，可点下方附件下载，用 Word / WPS 打开编辑。\n\n"
        if lines and any(ln.strip() for ln in lines):
            body += "## 文档内容\n\n" + "\n\n".join(ln.strip() for ln in lines if ln.strip()) + "\n"
        else:
            body += "（空白文档，已生成标题与占位段落）\n"
    elif kind == "xlsx":
        headers, rows = parse_delimited(text)
        use_chart = b.get("chart", True) not in (False, 0, "0", "false", "False")
        data = build_xlsx(title, headers, rows, chart=use_chart)
        body = (f"# {title}\n\n> Excel 表格（含简单柱状图）：原件保存在 `附件/{fname}`，可点下方附件下载，用 Excel / WPS 打开。\n\n"
                + _md_table(headers, rows))
    elif kind == "csv":
        headers, rows = parse_delimited(text)
        data = build_csv(headers, rows)
        body = (f"# {title}\n\n> CSV 数据表：原件保存在 `附件/{fname}`，可点下方附件下载，用 Excel / WPS 打开。\n\n"
                + _md_table(headers, rows))
    else:  # chart
        labels, values = _chart_series(text)
        data = png_bar_chart(labels, values)
        pairs = "\n".join(f"- {lb}：{('%.6g' % v)}" for lb, v in zip(labels, values, strict=True))
        body = (f"# {title}\n\n![{title}（柱状图）](附件/{fname})\n\n> 图表原件：`附件/{fname}`（PNG，可点下方附件下载）。\n\n"
                f"## 数据\n\n{pairs}\n")

    item = core.create_item(
        lib_id, title, body, category=category, topic=topic, tags=tags,
        type=KIND_TYPE[kind], extras={"附件/" + fname: data},
        event_action="office_create", event_detail={"kind": kind, "file": fname},
    )
    core.log("office_create", f"新建{label}：「{title}」", {"item_id": item["id"], "kind": kind, "file": fname, "library_id": lib_id})
    return item
