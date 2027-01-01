# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""画图（单页 .pptx 画布）与 PPT（多页 .pptx）模型读写：python-pptx（MIT 许可证，可免费商用）。

画布坐标系：960 × 540（16:9，单位 pt，1pt = 12700 EMU）→ 13.333in × 7.5in 的幻灯片，WPS 演示 / PowerPoint 直接打开。
元素类型（按数组顺序即图层顺序，后面的在上层）：
  rect / roundRect / ellipse / diamond / text / line / arrow / free / image
通用字段：id,type,x,y,w,h,text,fill,stroke,sw,dash,color,fs,bold,italic,underline,align,valign,flipH,flipV,startArrow,points,src
"""
import io
import re

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL, MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from services.office_common import (asset_abs, clean_hex, clean_image_ext, clip_text, hex6, new_id,
                                    normalize_asset_src, store_image_bytes, to_int, to_number)

CANVAS_W, CANVAS_H = 960, 540
EMU_PER_PT = 12700
SHAPE_TYPES = ("rect", "roundRect", "ellipse", "diamond", "text", "line", "arrow", "free", "image")
_TEXT_TYPES = ("rect", "roundRect", "ellipse", "diamond", "text")
_MSO_SHAPES = {"rect": MSO_SHAPE.RECTANGLE, "roundRect": MSO_SHAPE.ROUNDED_RECTANGLE,
               "ellipse": MSO_SHAPE.OVAL, "diamond": MSO_SHAPE.DIAMOND}
_ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
_ANCHOR = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}
DEFAULT_FILL, DEFAULT_STROKE, DEFAULT_TEXT = "#E8F0EC", "#2E4642", "#1F2933"


def _clampf(v, lo, hi, default=0.0):
    n = to_number(v)
    if n is None:
        n = default
    return max(lo, min(hi, float(n)))


def default_draw_model():
    return {"width": CANVAS_W, "height": CANVAS_H, "background": "#FFFFFF", "elements": []}


def _title_slide(title):
    return {"id": new_id("s"), "background": "#FFFFFF", "notes": "", "elements": [
        {"id": new_id("e"), "type": "text", "x": 150, "y": 190, "w": 660, "h": 84, "text": title or "单击输入标题",
         "fill": "none", "stroke": "none", "sw": 1.5, "dash": False, "color": "#1F2933", "fs": 44, "bold": True,
         "italic": False, "underline": False, "align": "center", "valign": "middle", "flipH": False, "flipV": False},
        {"id": new_id("e"), "type": "text", "x": 210, "y": 292, "w": 540, "h": 44, "text": "单击输入副标题",
         "fill": "none", "stroke": "none", "sw": 1.5, "dash": False, "color": "#6B7280", "fs": 20, "bold": False,
         "italic": False, "underline": False, "align": "center", "valign": "middle", "flipH": False, "flipV": False},
    ]}


def default_ppt_model(title="未命名演示"):
    return {"width": CANVAS_W, "height": CANVAS_H, "slides": [_title_slide(title)], "active": 0}


# ---------------- 元素清洗 ----------------
def _clean_points(points):
    out = []
    if isinstance(points, list):
        for p in points[:2000]:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                nx, ny = to_number(p[0]), to_number(p[1])
                if nx is None or ny is None:
                    continue
                out.append([round(max(-0.2, min(1.2, nx)), 4), round(max(-0.2, min(1.2, ny)), 4)])
    if len(out) < 2:
        out = [[0.0, 0.5], [0.33, 0.2], [0.66, 0.8], [1.0, 0.5]]
    return out


def clean_element(e, folder, used_ids, allow_image=True):
    if not isinstance(e, dict):
        return None
    t = str(e.get("type") or "").strip()
    if t not in SHAPE_TYPES:
        return None
    eid = re.sub(r"[^A-Za-z0-9_]", "", str(e.get("id") or ""))[:40] or new_id("e")
    while eid in used_ids:
        eid = new_id("e")
    used_ids.add(eid)
    w = _clampf(e.get("w"), 1, 1400, 120)
    h = _clampf(e.get("h"), 1, 1000, 80)
    if t in ("line", "arrow"):
        w = _clampf(e.get("w"), 0.5, 1400, 160)
        h = _clampf(e.get("h"), 0.5, 1000, 0.5)
    x = _clampf(e.get("x"), -300, CANVAS_W + 200, 60)
    y = _clampf(e.get("y"), -300, CANVAS_H + 200, 60)
    fill = "none" if str(e.get("fill", "")).lower() in ("none", "transparent", "") else clean_hex(e.get("fill"), None)
    stroke = "none" if str(e.get("stroke", "")).lower() in ("none", "transparent", "") else clean_hex(e.get("stroke"), None)
    if t == "text":
        fill, stroke = "none", "none"
    if fill is None:
        fill = "none" if t in ("line", "arrow", "free", "text") else DEFAULT_FILL
    if stroke is None:
        stroke = "none" if t in ("text",) else DEFAULT_STROKE
    if t in ("line", "arrow", "free") and stroke == "none":
        stroke = DEFAULT_STROKE
    end_arrow = t == "arrow" or bool(e.get("endArrow"))
    out = {
        "id": eid, "type": "arrow" if (t in ("line", "arrow") and end_arrow) else ("line" if t in ("line", "arrow") else t),
        "x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2),
        "fill": fill, "stroke": stroke, "sw": round(_clampf(e.get("sw"), 0.25, 20, 1.5), 2),
        "dash": bool(e.get("dash")), "flipH": bool(e.get("flipH")), "flipV": bool(e.get("flipV")),
    }
    if t in _TEXT_TYPES:
        out.update({"text": clip_text(e.get("text") or "", 2000), "color": clean_hex(e.get("color"), DEFAULT_TEXT),
                    "fs": round(_clampf(e.get("fs"), 6, 200, 20), 1), "bold": bool(e.get("bold")),
                    "italic": bool(e.get("italic")), "underline": bool(e.get("underline")),
                    "align": e.get("align") if e.get("align") in ("left", "center", "right") else ("center" if t != "text" else "left"),
                    "valign": e.get("valign") if e.get("valign") in ("top", "middle", "bottom") else ("middle" if t != "text" else "top")})
    if t in ("line", "arrow") and e.get("startArrow"):
        out["startArrow"] = True
    if t == "free":
        out["points"] = _clean_points(e.get("points"))
    if t == "image":
        if not allow_image:
            return None
        src = normalize_asset_src(folder, e.get("src"))
        if not src:
            return None
        out["src"] = src
    return out


def _clean_elements(elements, folder, allow_image=True):
    used, out = set(), []
    for e in (elements if isinstance(elements, list) else [])[:400]:
        c = clean_element(e, folder, used, allow_image)
        if c:
            out.append(c)
    return out


def sanitize_draw_model(model, folder):
    if not isinstance(model, dict):
        model = {}
    return {"width": CANVAS_W, "height": CANVAS_H, "background": clean_hex(model.get("background"), "#FFFFFF"),
            "elements": _clean_elements(model.get("elements"), folder)}


def sanitize_ppt_model(model, folder, title="未命名演示"):
    if not isinstance(model, dict):
        model = {}
    slides_in = model.get("slides") if isinstance(model.get("slides"), list) else []
    slides = []
    for s in slides_in[:80]:
        if not isinstance(s, dict):
            continue
        slides.append({"id": new_id("s") if not re.fullmatch(r"[A-Za-z0-9_]{1,40}", str(s.get("id") or "")) else s["id"],
                       "background": clean_hex(s.get("background"), "#FFFFFF"),
                       "notes": clip_text(s.get("notes") or "", 3000),
                       "elements": _clean_elements(s.get("elements"), folder)})
    if not slides:
        slides = [_title_slide(title)]
    used, uniq = set(), []
    for s in slides:
        sid = s["id"]
        while sid in used:
            sid = new_id("s")
        used.add(sid)
        s["id"] = sid
        uniq.append(s)
    return {"width": CANVAS_W, "height": CANVAS_H, "slides": uniq, "active": to_int(model.get("active"), 0, 0, len(uniq) - 1)}


# ---------------- 生成 .pptx ----------------
def _pt(v):
    return Emu(int(round(float(v) * EMU_PER_PT)))


def _strip_style(shape):
    sp = shape._element
    st = sp.find(qn("p:style"))
    if st is not None:
        sp.remove(st)
    try:
        shape.shadow.inherit = False
    except Exception:
        pass


def _set_line(shape, el, default_dash=False):
    stroke = el.get("stroke") or "none"
    if stroke == "none":
        try:
            shape.line.fill.background()
        except Exception:
            pass
        return
    shape.line.color.rgb = RGBColor.from_string(hex6(stroke))
    shape.line.width = Pt(float(el.get("sw") or 1.5))
    if el.get("dash"):
        try:
            shape.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        except Exception:
            pass


def _set_fill(shape, color):
    if not color or color == "none":
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(hex6(color))


def _write_text(shape, el):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = _ANCHOR.get(el.get("valign") or "middle", MSO_ANCHOR.MIDDLE)
    txt = str(el.get("text") or "")
    lines = txt.split("\n") if txt else [""]
    # 清掉默认段落，按行写入
    tf.clear()
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = _ALIGN.get(el.get("align") or "left", PP_ALIGN.LEFT)
        p.space_before = Pt(0)
        p.space_after = Pt(0)
        if not line:
            continue
        r = p.add_run()
        r.text = line
        f = r.font
        f.name = "Microsoft YaHei"
        f.size = Pt(float(el.get("fs") or 20))
        f.bold = bool(el.get("bold"))
        f.italic = bool(el.get("italic"))
        f.underline = bool(el.get("underline"))
        f.color.rgb = RGBColor.from_string(hex6(el.get("color") or DEFAULT_TEXT))
        # 中文字体（东亚）也指定为微软雅黑，避免 WPS / PowerPoint 回退到宋体
        rPr = r._r.get_or_add_rPr()
        ea = rPr.find(qn("a:ea"))
        if ea is None:
            ea = rPr.makeelement(qn("a:ea"), {})
            rPr.append(ea)
        ea.set("typeface", "Microsoft YaHei")


def _line_ends(el):
    x, y, w, h = float(el["x"]), float(el["y"]), float(el["w"]), float(el["h"])
    x1, x2 = (x + w, x) if el.get("flipH") else (x, x + w)
    y1, y2 = (y + h, y) if el.get("flipV") else (y, y + h)
    return x1, y1, x2, y2


def _add_arrowheads(conn, el):
    ln = conn.line._get_or_add_ln()
    if el.get("type") == "arrow":
        tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
        ln.append(tail)
    if el.get("startArrow"):
        head = ln.makeelement(qn("a:headEnd"), {"type": "triangle", "w": "med", "len": "med"})
        ln.append(head)


def _add_element(slide, el, folder):
    t, x, y, w, h = el["type"], float(el["x"]), float(el["y"]), float(el["w"]), float(el["h"])
    if t in _MSO_SHAPES:
        sh = slide.shapes.add_shape(_MSO_SHAPES[t], _pt(x), _pt(y), _pt(w), _pt(h))
        _strip_style(sh)
        _set_fill(sh, el.get("fill"))
        _set_line(sh, el)
        _write_text(sh, el)
    elif t == "text":
        sh = slide.shapes.add_textbox(_pt(x), _pt(y), _pt(w), _pt(h))
        _write_text(sh, el)
    elif t in ("line", "arrow"):
        x1, y1, x2, y2 = _line_ends(el)
        sh = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, _pt(x1), _pt(y1), _pt(x2), _pt(y2))
        _strip_style(sh)
        _set_line(sh, el)
        _add_arrowheads(sh, el)
    elif t == "free":
        pts = el.get("points") or [[0, 0.5], [1, 0.5]]
        sx, sy = x + pts[0][0] * w, y + pts[0][1] * h
        fb = slide.shapes.build_freeform(_pt(sx), _pt(sy), scale=1.0)
        fb.add_line_segments([(_pt(x + p[0] * w), _pt(y + p[1] * h)) for p in pts[1:]], close=False)
        sh = fb.convert_to_shape()
        _strip_style(sh)
        sh.fill.background()
        _set_line(sh, el)
    elif t == "image":
        p = asset_abs(folder, el.get("src"))
        if not p:
            return None
        sh = slide.shapes.add_picture(p, _pt(x), _pt(y), _pt(w), _pt(h))
    else:
        return None
    sh.name = f"gx-{t}-{el['id']}"
    return sh


def _new_prs(title):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(CANVAS_W * EMU_PER_PT), Emu(CANVAS_H * EMU_PER_PT)
    prs.core_properties.title = title or "未命名演示"
    prs.core_properties.author = "归墟"
    return prs


def _add_slide(prs, bg, elements, folder, notes=""):
    s = prs.slides.add_slide(prs.slide_layouts[6])  # Blank
    try:
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor.from_string(hex6(bg or "#FFFFFF"))
    except Exception:
        pass
    for el in elements or []:
        try:
            _add_element(s, el, folder)
        except Exception:
            # 单个元素写入失败不阻断整份文件（如损坏的图片）
            continue
    if notes:
        try:
            s.notes_slide.notes_text_frame.text = notes
        except Exception:
            pass
    return s


def build_draw_pptx_bytes(model, folder, title="未命名画图"):
    model = sanitize_draw_model(model, folder)
    prs = _new_prs(title)
    _add_slide(prs, model["background"], model["elements"], folder)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_ppt_pptx_bytes(model, folder, title="未命名演示"):
    model = sanitize_ppt_model(model, folder, title)
    prs = _new_prs(title)
    for s in model["slides"]:
        _add_slide(prs, s["background"], s["elements"], folder, s.get("notes") or "")
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---------------- 解析 .pptx → 模型 ----------------
def _shape_text(shape):
    try:
        if not shape.has_text_frame:
            return ""
        return str(shape.text_frame.text or "").replace("\x0b", "\n")
    except Exception:
        return ""


def _shape_text_style(shape):
    st = {"fs": 20, "bold": False, "italic": False, "underline": False, "color": DEFAULT_TEXT,
          "align": "left", "valign": "top"}
    try:
        tf = shape.text_frame
        va = tf.vertical_anchor
        if va == MSO_ANCHOR.MIDDLE:
            st["valign"] = "middle"
        elif va == MSO_ANCHOR.BOTTOM:
            st["valign"] = "bottom"
        for p in tf.paragraphs:
            al = p.alignment
            if al == PP_ALIGN.CENTER:
                st["align"] = "center"
            elif al == PP_ALIGN.RIGHT:
                st["align"] = "right"
            found = False
            for r in p.runs:
                f = r.font
                if f.size is not None:
                    st["fs"] = round(float(f.size.pt), 1)
                st["bold"] = bool(f.bold)
                st["italic"] = bool(f.italic)
                st["underline"] = bool(f.underline)
                try:
                    if f.color is not None and f.color.type is not None and f.color.rgb is not None:
                        st["color"] = "#" + str(f.color.rgb).upper()
                except Exception:
                    pass
                found = True
                break
            if found:
                break
    except Exception:
        pass
    return st


def _fill_hex(fill):
    try:
        if fill.type == MSO_FILL.SOLID:
            c = fill.fore_color
            if c.type is not None and c.rgb is not None:
                return "#" + str(c.rgb).upper()
    except Exception:
        pass
    return None


def _line_props(shape):
    """返回 (stroke, sw, dash, startArrow, endArrow)。"""
    try:
        ln = shape._element.spPr.find(qn("a:ln"))
        if ln is None:
            return "none", 1.5, False, False, False
        nofill = ln.find(qn("a:noFill"))
        color = None
        sf = ln.find(qn("a:solidFill"))
        if sf is not None:
            clr = sf.find(qn("a:srgbClr"))
            if clr is not None and clr.get("val"):
                color = "#" + clr.get("val").upper()
        if nofill is not None or color is None:
            # 可能是主题色 / 样式引用（外部文件），尝试 python-pptx 接口
            try:
                c = shape.line.color
                if c.type is not None and c.rgb is not None:
                    color = "#" + str(c.rgb).upper()
            except Exception:
                color = None
        if color is None:
            return "none", 1.5, False, False, False
        w = 1.5
        try:
            if ln.get("w"):
                w = round(int(ln.get("w")) / 12700.0, 2)
            elif shape.line.width:
                w = round(float(shape.line.width.pt), 2)
        except Exception:
            pass
        dash = ln.find(qn("a:prstDash")) is not None and (ln.find(qn("a:prstDash")).get("val") or "solid") != "solid"
        def end(tag):
            e = ln.find(qn(tag))
            return e is not None and (e.get("type") or "none") != "none"
        return color, max(0.25, min(20, w)), bool(dash), end("a:headEnd"), end("a:tailEnd")
    except Exception:
        return "none", 1.5, False, False, False


def _custgeom_points(shape):
    try:
        paths = shape._element.xpath(".//a:custGeom/a:pathLst/a:path")
        if not paths:
            return None
        path = paths[0]
        pw = float(path.get("w") or 0) or float(shape.width or 1)
        ph = float(path.get("h") or 0) or float(shape.height or 1)
        pts = []
        for node in path:
            tag = node.tag.split("}")[-1]
            if tag in ("moveTo", "lnTo"):
                pt = node.find(qn("a:pt"))
                if pt is not None:
                    pts.append([round(int(pt.get("x")) / pw, 4), round(int(pt.get("y")) / ph, 4)])
            elif tag == "cubicBezTo":
                pt = node.findall(qn("a:pt"))
                if pt:
                    last = pt[-1]
                    pts.append([round(int(last.get("x")) / pw, 4), round(int(last.get("y")) / ph, 4)])
        return pts if len(pts) >= 2 else None
    except Exception:
        return None


def _parse_shape(shape, folder, used):
    name = str(getattr(shape, "name", "") or "")
    pref = None
    if name.startswith("gx-"):
        parts = name.split("-", 2)
        if len(parts) == 3:
            pref, eid = parts[1], re.sub(r"[^A-Za-z0-9_]", "", parts[2])[:40]
            if not eid or eid in used:
                pref, eid = None, None
    if not pref:
        eid = new_id("e")
    if eid in used:
        eid = new_id("e")
    used.add(eid)
    left = float(shape.left or 0) / EMU_PER_PT
    top = float(shape.top or 0) / EMU_PER_PT
    aw = float(shape.width or 0) / EMU_PER_PT
    ah = float(shape.height or 0) / EMU_PER_PT
    base = {"id": eid, "x": round(left, 2), "y": round(top, 2), "w": round(max(aw, 0.5), 2), "h": round(max(ah, 0.5), 2)}
    try:
        stype = shape.shape_type
    except Exception:
        stype = None
    txt = _shape_text(shape)
    # 图片
    if stype == MSO_SHAPE_TYPE.PICTURE or pref == "image":
        try:
            img = shape.image
            src = store_image_bytes(folder, img.blob, clean_image_ext(img.content_type, getattr(img, "filename", "")), "of")
            if src:
                return {"id": eid, "type": "image", "x": base["x"], "y": base["y"], "w": base["w"], "h": base["h"],
                        "fill": "none", "stroke": "none", "sw": 1.5, "dash": False, "flipH": False, "flipV": False, "src": src}
        except Exception:
            return None
    # 连接线 / 直线
    if stype == MSO_SHAPE_TYPE.LINE or pref in ("line", "arrow"):
        stroke, sw, dash, head, tail = _line_props(shape)
        flipH = flipV = False
        try:
            xfrm = shape._element.spPr.find(qn("a:xfrm"))
            if xfrm is not None:
                flipH = str(xfrm.get("flipH") or "").lower() in ("1", "true")
                flipV = str(xfrm.get("flipV") or "").lower() in ("1", "true")
        except Exception:
            pass
        el = {"id": eid, "type": "arrow" if (tail or pref == "arrow") else "line", "x": base["x"], "y": base["y"],
              "w": base["w"], "h": base["h"], "fill": "none", "stroke": stroke if stroke != "none" else DEFAULT_STROKE,
              "sw": sw, "dash": dash, "flipH": flipH, "flipV": flipV}
        if head:
            el["startArrow"] = True
        return el
    # 任意多边形（自由画笔）
    if stype == MSO_SHAPE_TYPE.FREEFORM or pref == "free":
        pts = _custgeom_points(shape) or [[0.0, 0.5], [1.0, 0.5]]
        stroke, sw, dash, _h, _t = _line_props(shape)
        return {"id": eid, "type": "free", "x": base["x"], "y": base["y"], "w": base["w"], "h": base["h"],
                "fill": "none", "stroke": stroke if stroke != "none" else DEFAULT_STROKE, "sw": sw, "dash": dash,
                "flipH": False, "flipV": False, "points": pts}
    # 自动图形（矩形 / 圆角矩形 / 椭圆 / 菱形；其它按矩形处理）
    if stype == MSO_SHAPE_TYPE.AUTO_SHAPE:
        kind = "rect"
        try:
            ast = shape.auto_shape_type
            for k, v in ((MSO_SHAPE.RECTANGLE, "rect"), (MSO_SHAPE.ROUNDED_RECTANGLE, "roundRect"),
                         (MSO_SHAPE.OVAL, "ellipse"), (MSO_SHAPE.DIAMOND, "diamond")):
                if ast == v:
                    kind = k
                    break
        except Exception:
            pass
        if pref in ("rect", "roundRect", "ellipse", "diamond"):
            kind = pref
        fill = _fill_hex(shape.fill) or "none"
        stroke, sw, dash, _h, _t = _line_props(shape)
        el = dict(base, type=kind, fill=fill, stroke=stroke, sw=sw, dash=dash, flipH=False, flipV=False)
        el.update(_shape_text_style(shape) if txt else {"fs": 20, "color": DEFAULT_TEXT, "align": "center", "valign": "middle", "bold": False, "italic": False, "underline": False})
        if not txt:
            el["align"], el["valign"] = "center", "middle"
        el["text"] = txt
        return el
    # 占位符 / 文本框 / 其它带文字的图形 → 统一当文本框保留内容
    if stype == MSO_SHAPE_TYPE.TEXT_BOX or pref == "text" or stype == MSO_SHAPE_TYPE.PLACEHOLDER:
        if not txt:
            return None
        el = dict(base, type="text", text=txt, fill="none", stroke="none", sw=1.5, dash=False, flipH=False, flipV=False)
        el.update(_shape_text_style(shape))
        if stype == MSO_SHAPE_TYPE.PLACEHOLDER and el.get("align") == "left":
            pass
        return el
    # 表格：把每行拼成文字保留（不丢内容）
    try:
        if getattr(shape, "has_table", False) and shape.has_table:
            rows = []
            for row in shape.table.rows:
                rows.append(" | ".join(str(c.text or "").replace("\n", " ").strip() for c in row.cells))
            txt = "\n".join(rows)
    except Exception:
        pass
    if txt.strip():
        fill = _fill_hex(shape.fill) if hasattr(shape, "fill") else None
        el = dict(base, type="text", text=txt, fill="none", stroke="none", sw=1.5, dash=False, flipH=False, flipV=False)
        el.update(_shape_text_style(shape))
        if fill:
            el["fill"] = fill
        return el
    return None


def _parse_slide(slide, folder):
    used = set()
    els = []
    for sh in slide.shapes:
        try:
            el = _parse_shape(sh, folder, used)
        except Exception:
            el = None
        if el:
            els.append(el)
    bg = _fill_hex(slide.background.fill) or "#FFFFFF"
    notes = ""
    try:
        if slide.has_notes_slide:
            notes = str(slide.notes_slide.notes_text_frame.text or "").strip()
            if notes:
                notes = clip_text(notes, 3000)
    except Exception:
        notes = ""
    return {"id": new_id("s"), "background": bg, "notes": notes, "elements": els}


def _open_pptx(data):
    return Presentation(io.BytesIO(data))


def parse_draw_pptx_bytes(data, folder, fallback_title="未命名画图"):
    prs = _open_pptx(data)
    if len(prs.slides) == 0:
        m = default_draw_model()
    else:
        page = _parse_slide(prs.slides[0], folder)
        m = {"width": CANVAS_W, "height": CANVAS_H, "background": page["background"], "elements": page["elements"]}
    return sanitize_draw_model(m, folder)


def parse_ppt_pptx_bytes(data, folder, fallback_title="未命名演示"):
    prs = _open_pptx(data)
    slides = [_parse_slide(s, folder) for s in prs.slides]
    if not slides:
        slides = [_title_slide(fallback_title)]
    return sanitize_ppt_model({"width": CANVAS_W, "height": CANVAS_H, "slides": slides, "active": 0}, folder, fallback_title)


# ---------------- 正文预览 Markdown ----------------
def _el_summary(el, limit=60):
    t = el.get("type")
    if t in _TEXT_TYPES and (el.get("text") or "").strip():
        s = str(el.get("text") or "").replace("\n", " ").strip()
        return s[:limit] + ("…" if len(s) > limit else "")
    if t == "image":
        return "（图片）"
    return ""


def draw_preview_md(model, filename, limit=20):
    els = model.get("elements") or []
    out = [f"> 画图原件：`附件/{filename}`（单页 PowerPoint `.pptx` 画布，可用 WPS 演示 / Microsoft PowerPoint 打开继续编辑）", "",
           f"**画布**：{CANVAS_W} × {CANVAS_H}（16:9）· {len(els)} 个图形元素", ""]
    lines = [f"- {_el_summary(e)}" for e in els if _el_summary(e)][:limit]
    if lines:
        out += ["**图形里的文字**：", ""] + lines
    elif not els:
        out.append("（空白画布，打开编辑器开始绘制）")
    return "\n".join(out).strip() + "\n"


def ppt_preview_md(model, filename, limit=12):
    slides = model.get("slides") or []
    out = [f"> 演示文稿原件：`附件/{filename}`（PowerPoint `.pptx`，可用 WPS 演示 / Microsoft PowerPoint 打开继续编辑）", "",
           f"**共 {len(slides)} 页**（16:9 · 960 × 540 pt）", ""]
    for i, s in enumerate(slides[:limit], 1):
        texts = [_el_summary(e, 30) for e in (s.get("elements") or []) if _el_summary(e, 30)]
        title = texts[0] if texts else "（无文字）"
        out.append(f"{i}. {title}" + (f"（另有 {len(s.get('elements') or [])} 个元素）" if len(s.get("elements") or []) else ""))
    if len(slides) > limit:
        out.append(f"\n> 仅预览前 {limit} 页，完整内容见原件。")
    return "\n".join(out).strip() + "\n"
