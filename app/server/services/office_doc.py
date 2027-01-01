# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""文档（.docx）模型读写：python-docx（MIT 许可证，可免费商用）。

模型：
  {"title": "...", "blocks": [
      {"id","type":"paragraph"|"heading"|"bullet"|"numbered"|"quote","html":"内联富文本","level":1..3,"align":"left|center|right"},
      {"id","type":"table","rows":[["A","B"],["1","2"]],"header":true},
      {"id","type":"image","src":"附件/assets/xxx.png","width":480},
      {"id","type":"divider"}
  ]}
内联富文本只允许 b/strong、i/em、u、s/strike/del、font/span 颜色、br；其余标签剥掉只留文字。
"""
import io
import re
from html.parser import HTMLParser

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

from services.office_common import (MAX_BLOCKS, MAX_TITLE, asset_abs, clean_hex, clip_text, hex6, new_id,
                                    normalize_asset_src, store_image_bytes, to_int)

_ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT}
_ALIGN_NAME = {"left": "left", "center": "center", "right": "right"}


# ---------------- 内联富文本 ----------------
def _blank_state():
    return {"b": False, "i": False, "u": False, "s": False, "color": None}


def _style_props(style_text):
    """解析内联 style 里的文字样式（浏览器 contenteditable 与 WPS / Word 导出的 HTML 常见写法）。

    例：font-weight: bold / 700 → 加粗；font-style: italic → 斜体；
        text-decoration: underline / line-through → 下划线 / 删除线；color: rgb(...) / #RRGGBB → 颜色。
    """
    st = str(style_text or "")
    out = {}
    m = re.search(r"(?:^|;)\s*color\s*:\s*([^;]+)", st, re.I)
    if m:
        v = m.group(1).strip().lower()
        m2 = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", v)
        out["color"] = ("#%02X%02X%02X" % tuple(min(255, int(x)) for x in m2.groups())) if m2 else clean_hex(v, None)
    m = re.search(r"font-weight\s*:\s*([^;]+)", st, re.I)
    if m:
        w = m.group(1).strip().lower()
        if w in ("bold", "bolder") or (w.isdigit() and int(w) >= 600):
            out["b"] = True
    m = re.search(r"font-style\s*:\s*([^;]+)", st, re.I)
    if m and m.group(1).strip().lower() in ("italic", "oblique"):
        out["i"] = True
    for m in re.finditer(r"text-decoration(?:-line)?\s*:\s*([^;]+)", st, re.I):
        v = m.group(1).strip().lower()
        if "underline" in v:
            out["u"] = True
        if "line-through" in v:
            out["s"] = True
    return out


class _InlineParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.runs = []
        self.stack = [("", _blank_state())]

    def _cur(self):
        return dict(self.stack[-1][1])

    def _push(self, run):
        if not run["t"]:
            return
        if self.runs:
            prev = self.runs[-1]
            if all(prev.get(k) == run.get(k) for k in ("b", "i", "u", "s", "color")):
                prev["t"] += run["t"]
                return
        self.runs.append(run)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        st = self._cur()
        if tag == "br":
            st["t"] = "\n"
            self._push(st)
            return
        ad = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("b", "strong"):
            st["b"] = True
        elif tag in ("i", "em"):
            st["i"] = True
        elif tag == "u":
            st["u"] = True
        elif tag in ("s", "strike", "del"):
            st["s"] = True
        elif tag == "font":
            c = clean_hex(ad.get("color"), None)
            if c:
                st["color"] = c
        elif tag == "span":
            pr = _style_props(ad.get("style", ""))
            for k in ("b", "i", "u", "s"):
                if pr.get(k):
                    st[k] = True
            if pr.get("color"):
                st["color"] = pr["color"]
        elif tag in ("div", "p"):
            if self.runs and not self.runs[-1]["t"].endswith("\n"):
                st["t"] = "\n"
                self._push(st)
            self.stack.append((tag, self._cur()))
            return
        if tag in ("b", "strong", "i", "em", "u", "s", "strike", "del", "font", "span"):
            self.stack.append((tag, st))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in ("br",):
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in ("div", "p") and self.runs and not self.runs[-1]["t"].endswith("\n"):
            st = self._cur()
            st["t"] = "\n"
            self._push(st)

    def handle_data(self, data):
        txt = str(data or "").replace("\xa0", " ").replace("\r", "")
        txt = "".join(ch for ch in txt if ch == "\n" or ch == "\t" or ord(ch) >= 32)
        if not txt:
            return
        st = self._cur()
        st["t"] = txt
        self._push(st)


def inline_to_runs(html, limit=4000):
    p = _InlineParser()
    try:
        p.feed(str(html or ""))
        p.close()
    except Exception:
        return [{"t": clip_text(re.sub(r"<[^>]+>", "", str(html or "")), limit), "b": False, "i": False, "u": False, "s": False, "color": None}]
    out, total = [], 0
    for r in p.runs:
        t = r.get("t", "")
        if total + len(t) > limit:
            t = t[: max(0, limit - total)]
        if not t:
            continue
        total += len(t)
        out.append({"t": t, "b": bool(r.get("b")), "i": bool(r.get("i")), "u": bool(r.get("u")),
                    "s": bool(r.get("s")), "color": clean_hex(r.get("color"), None)})
    # 去掉首尾多余换行
    while out and out[0]["t"].startswith("\n"):
        out[0]["t"] = out[0]["t"].lstrip("\n")
        if not out[0]["t"]:
            out.pop(0)
    while out and out[-1]["t"].endswith("\n"):
        out[-1]["t"] = out[-1]["t"].rstrip("\n")
        if not out[-1]["t"]:
            out.pop()
    return out


def _esc_html(s):
    return (str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def runs_to_html(runs):
    out = []
    for r in runs or []:
        t = _esc_html(r.get("t", "")).replace("\n", "<br>")
        if not t:
            continue
        if r.get("color"):
            t = f'<span style="color:{r["color"]}">{t}</span>'
        if r.get("s"):
            t = f"<s>{t}</s>"
        if r.get("u"):
            t = f"<u>{t}</u>"
        if r.get("i"):
            t = f"<i>{t}</i>"
        if r.get("b"):
            t = f"<b>{t}</b>"
        out.append(t)
    return "".join(out)


def inline_to_text(html):
    return "".join(r["t"] for r in inline_to_runs(html, limit=100000))


def _set_run_font(run, size_pt=None, color=None, bold=None, italic=None):
    run.font.name = "Calibri"
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), "Calibri")
    rfonts.set(qn("w:hAnsi"), "Calibri")
    rfonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if size_pt:
        run.font.size = Pt(size_pt)
    if color:
        run.font.color.rgb = RGBColor.from_string(hex6(color))
    if bold is not None:
        run.bold = True
    if italic is not None:
        run.italic = True


def _add_runs(paragraph, runs, base_bold=False, color=None):
    """把内联 runs 写入段落；\\n → 段内换行。"""
    for r in runs:
        parts = r["t"].split("\n")
        for i, piece in enumerate(parts):
            if i:
                paragraph.add_run().add_break(WD_BREAK.LINE)
            if not piece:
                continue
            run = paragraph.add_run(piece)
            _set_run_font(run)
            if r.get("b") or base_bold:
                run.bold = True
            if r.get("i"):
                run.italic = True
            if r.get("u"):
                run.underline = True
            if r.get("s"):
                run.font.strike = True
            c = r.get("color") or color
            if c:
                run.font.color.rgb = RGBColor.from_string(hex6(c))


def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _para_bottom_border(p):
    pPr = p._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "D8D5CC")
    pbdr.append(bottom)
    pPr.append(pbdr)


def default_doc_model(title):
    return {"title": title or "未命名文档", "blocks": []}


# ---------------- 模型清洗 ----------------
def sanitize_doc_model(model, folder, fallback_title="未命名文档"):
    if not isinstance(model, dict):
        model = {}
    title = clip_text(model.get("title") or fallback_title, MAX_TITLE).strip() or "未命名文档"
    blocks_in = model.get("blocks") if isinstance(model.get("blocks"), list) else []
    blocks = []
    for b in blocks_in[:MAX_BLOCKS]:
        if not isinstance(b, dict):
            continue
        t = str(b.get("type") or "paragraph").lower()
        if t == "heading":
            lvl = to_int(b.get("level"), 1, 1, 3)
            item = {"id": new_id("b"), "type": "heading", "level": lvl,
                    "html": runs_to_html(inline_to_runs(b.get("html") or b.get("text") or "", 3000))}
            al = b.get("align")
            if al in _ALIGN:
                item["align"] = al
            blocks.append(item)
        elif t in ("paragraph", "bullet", "numbered", "quote"):
            item = {"id": new_id("b"), "type": t, "html": runs_to_html(inline_to_runs(b.get("html") or b.get("text") or "", 3000))}
            al = b.get("align")
            if al in _ALIGN and t != "quote":
                item["align"] = al
            blocks.append(item)
        elif t == "table":
            rows_in = b.get("rows") if isinstance(b.get("rows"), list) else []
            rows = []
            for r in rows_in[:80]:
                if not isinstance(r, list):
                    continue
                rows.append([clip_text(inline_to_text(x) if "<" in str(x) else x, 300) for x in r[:12]])
            if not rows:
                rows = [["", ""], ["", ""]]
            width = max(len(r) for r in rows)
            rows = [r + [""] * (width - len(r)) for r in rows]
            blocks.append({"id": new_id("b"), "type": "table", "rows": rows, "header": b.get("header", True) is not False})
        elif t == "image":
            src = normalize_asset_src(folder, b.get("src"))
            if not src:
                continue
            blocks.append({"id": new_id("b"), "type": "image", "src": src, "width": to_int(b.get("width"), 480, 80, 900)})
        elif t == "divider":
            blocks.append({"id": new_id("b"), "type": "divider"})
    return {"title": title, "blocks": blocks}


# ---------------- 生成 .docx ----------------
def build_docx_bytes(model, folder):
    title = model.get("title") or "未命名文档"
    doc = Document()
    doc.core_properties.title = title
    doc.core_properties.author = "归墟"
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.left_margin = sec.right_margin = Cm(2.54)

    p_title = doc.add_paragraph(style="Title")
    _add_runs(p_title, [{"t": title, "b": False, "i": False, "u": False, "s": False, "color": None}])

    for b in model.get("blocks") or []:
        t = b.get("type")
        if t == "table":
            rows = b.get("rows") or []
            ncols = max((len(r) for r in rows), default=1)
            table = doc.add_table(rows=len(rows), cols=ncols)
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for ri, row in enumerate(rows):
                for ci in range(ncols):
                    cell = table.cell(ri, ci)
                    val = row[ci] if ci < len(row) else ""
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(0)
                    is_head = bool(b.get("header", True)) and ri == 0
                    _add_runs(p, inline_to_runs(val, 500), base_bold=is_head)
                    if is_head:
                        _shade(cell, "E8EFEA")
            doc.add_paragraph()
        elif t == "image":
            p = asset_abs(folder, b.get("src"))
            if p:
                wpx = to_int(b.get("width"), 480, 80, 900)
                doc.add_picture(p, width=Inches(wpx / 96.0))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif t == "divider":
            p = doc.add_paragraph()
            _para_bottom_border(p)
        elif t in ("paragraph", "heading", "bullet", "numbered", "quote"):
            style = None
            if t == "heading":
                style = f"Heading {to_int(b.get('level'), 1, 1, 3)}"
            elif t == "bullet":
                style = "List Bullet"
            elif t == "numbered":
                style = "List Number"
            elif t == "quote":
                style = "Quote"
            try:
                p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
            except KeyError:
                p = doc.add_paragraph()
            if b.get("align") in _ALIGN and t != "quote":
                p.alignment = _ALIGN[b["align"]]
            if t == "quote":
                p.paragraph_format.left_indent = Cm(0.6)
            _add_runs(p, inline_to_runs(b.get("html") or "", 4000))

    if not (model.get("blocks") or []):
        doc.add_paragraph()
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------- 解析 .docx → 模型 ----------------
def _para_list_kind(p, doc):
    try:
        name = (p.style.name or "").lower() if p.style is not None else ""
    except Exception:
        name = ""
    if "list bullet" in name or "项目符号" in name:
        return "bullet"
    if "list number" in name or "编号" in name:
        return "numbered"
    try:
        pPr = p._p.pPr
        if pPr is not None and pPr.numPr is not None and pPr.numPr.numId is not None:
            num_id = str(pPr.numPr.numId.val)
            numbering = doc.part.numbering_part.element
            for num in numbering.findall(qn("w:num")):
                if num.get(qn("w:numId")) == num_id:
                    abs_id = num.find(qn("w:abstractNumId")).get(qn("w:val"))
                    for an in numbering.findall(qn("w:abstractNum")):
                        if an.get(qn("w:abstractNumId")) == abs_id:
                            lvl = an.find(qn("w:lvl"))
                            fmt = lvl.find(qn("w:numFmt")) if lvl is not None else None
                            if fmt is not None and fmt.get(qn("w:val")) == "bullet":
                                return "bullet"
                            return "numbered"
    except Exception:
        pass
    return None


def _para_runs_html(p):
    runs = []
    for r in p.runs:
        txt = r.text or ""
        if txt == "":
            continue
        color = None
        try:
            c = r.font.color
            if c is not None and c.type is not None and c.rgb is not None:
                color = "#" + str(c.rgb).upper()
        except Exception:
            color = None
        u = r.underline
        runs.append({"t": txt, "b": bool(r.bold), "i": bool(r.italic),
                     "u": bool(u) and str(u) not in ("NONE", "False", "0"), "s": bool(r.font.strike), "color": color})
    return runs_to_html(runs)


def parse_docx_bytes(data, folder, fallback_title="未命名文档"):
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    title = ""
    blocks = []
    after_table = False
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
        if tag == "p":
            p = Paragraph(child, doc)
            try:
                sname = (p.style.name or "").lower() if p.style is not None else ""
            except Exception:
                sname = ""
            has_bdr = False
            try:
                has_bdr = bool(p._p.pPr is not None and p._p.pPr.find(qn("w:pBdr")) is not None)
            except Exception:
                has_bdr = False
            imgs = []
            try:
                for blip in child.xpath(".//a:blip"):
                    rid = blip.get(qn("r:embed"))
                    if not rid:
                        continue
                    part = doc.part.related_parts.get(rid)
                    if part is None or not hasattr(part, "blob"):
                        continue
                    ext = "png"
                    ct = str(getattr(part, "content_type", "") or "")
                    nm = str(getattr(part, "partname", "") or "")
                    for k in ("png", "jpeg", "jpg", "gif", "webp", "bmp"):
                        if k in ct or nm.lower().endswith("." + k):
                            ext = "jpg" if k == "jpeg" else k
                            break
                    src = store_image_bytes(folder, part.blob, ext)
                    if src:
                        wpx = 480
                        try:
                            extents = child.xpath(".//wp:extent")
                            if extents:
                                wpx = int(int(extents[0].get("cx")) / 9525)
                        except Exception:
                            pass
                        imgs.append({"id": new_id("b"), "type": "image", "src": src, "width": max(80, min(900, wpx))})
            except Exception:
                imgs = []
            html = _para_runs_html(p)
            plain = inline_to_text(html).strip()
            if has_bdr and not plain and not imgs:
                blocks.append({"id": new_id("b"), "type": "divider"})
                after_table = False
                continue
            if not plain and not imgs:
                if sname == "title" or after_table:
                    after_table = False
                    continue
                blocks.append({"id": new_id("b"), "type": "paragraph", "html": ""})
                continue
            if sname == "title" and not title:
                title = plain
                after_table = False
                continue
            if imgs and not plain:
                # 纯图片段落（Word / WPS 插入图片后的段落）只产出 image 块，不再补一个空段落
                blocks.extend(imgs)
                after_table = False
                continue
            list_kind = _para_list_kind(p, doc)
            if sname.startswith("heading"):
                m = re.search(r"(\d+)", sname)
                lvl = max(1, min(3, int(m.group(1)) if m else 1))
                blk = {"id": new_id("b"), "type": "heading", "level": lvl, "html": html}
            elif list_kind:
                blk = {"id": new_id("b"), "type": list_kind, "html": html}
            elif "quote" in sname:
                blk = {"id": new_id("b"), "type": "quote", "html": html}
            else:
                blk = {"id": new_id("b"), "type": "paragraph", "html": html}
                try:
                    al = p.alignment
                    if al is not None:
                        nm = str(al).lower()
                        for k in ("center", "right", "left"):
                            if k in nm:
                                blk["align"] = k
                                break
                except Exception:
                    pass
            if plain or blk["type"] in ("paragraph", "heading", "bullet", "numbered", "quote"):
                blocks.append(blk)
            blocks.extend(imgs)
            after_table = False
        elif tag == "tbl":
            table = Table(child, doc)
            rows = []
            for row in table.rows:
                vals = []
                for cell in row.cells:
                    vals.append(clip_text(cell.text.replace("\n", " "), 300))
                rows.append(vals)
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                blocks.append({"id": new_id("b"), "type": "table", "rows": rows[:80], "header": True})
                after_table = True
        if len(blocks) >= MAX_BLOCKS:
            break
    if not blocks:
        blocks.append({"id": new_id("b"), "type": "paragraph", "html": ""})
    return {"title": title or fallback_title, "blocks": blocks}


# ---------------- 正文预览 Markdown ----------------
def doc_preview_md(model, filename, limit=80):
    out = [f"> 文档原件：`附件/{filename}`（Word `.docx`，可用 WPS 文字 / Microsoft Word 打开继续编辑）", ""]
    n = 0
    for b in (model.get("blocks") or [])[:limit]:
        t = b.get("type")
        if t == "heading":
            out.append("#" * (to_int(b.get("level"), 1, 1, 3) + 1) + " " + inline_to_text(b.get("html") or ""))
        elif t == "paragraph":
            txt = inline_to_text(b.get("html") or "")
            if txt.strip():
                out.append(txt)
        elif t in ("bullet", "numbered"):
            txt = inline_to_text(b.get("html") or "")
            prefix = "- " if t == "bullet" else "1. "
            out.append(prefix + txt)
        elif t == "quote":
            out.append("> " + inline_to_text(b.get("html") or ""))
        elif t == "table":
            rows = b.get("rows") or []
            if rows:
                def c(v):
                    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ")
                out.append("| " + " | ".join(c(x) for x in rows[0]) + " |")
                out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
                for r in rows[1:20]:
                    out.append("| " + " | ".join(c(x) for x in r) + " |")
        elif t == "image":
            out.append(f"![文档图片]({b.get('src')})")
        elif t == "divider":
            out.append("---")
        n += 1
        out.append("")
    if not (model.get("blocks") or []):
        out.append("（空白文档，打开编辑器开始输入内容）")
    if len(model.get("blocks") or []) > limit:
        out.append(f"> 仅预览前 {limit} 个内容块，完整内容见原件。")
    return "\n".join(out).strip() + "\n"
