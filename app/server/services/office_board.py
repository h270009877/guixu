# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""画板（.drawio）模型读写（v0.20.0）：架构图 / 流程图 / 自由布局。

只用 Python 标准库（base64 / html / re / time / zlib / xml.etree），零新增依赖。
原件是标准 draw.io / diagrams.net 文件（.drawio，归墟写出未压缩 XML；读取同时兼容压缩与 <object> 包装），
可用 draw.io / diagrams.net 打开继续编辑；归墟内也可导出 SVG / PNG 分享。

内部模型（前端 office-board.js 画布共用）：
  {
    "title": "订单系统架构图",
    "mode": "arch",                       # arch 架构图 / flow 流程图 / free 自由布局
    "canvas": {"w": 1280, "h": 800, "bg": "#FFFFFF", "grid": true},
    "nodes": [
      {"id": "n_ab12cd34",
       "kind": "rect",                    # rect / roundRect / ellipse / diamond / parallelogram / cylinder / document / hexagon / note / text / group
       "text": "API 网关",
       "x": 120, "y": 80, "w": 140, "h": 64,
       "style": {"fill": "#E8F0EC", "stroke": "#2E4642", "strokeWidth": 1.5, "dash": false,
                 "color": "#1F2933", "fontSize": 14, "bold": false, "italic": false, "align": "center"}}
    ],
    "edges": [
      {"id": "e_ab12cd34",
       "from": {"node": "n_a", "port": "r"},     # 或 {"x": 120, "y": 40} 自由端点；port: t/r/b/l 或 ""（自动选边）
       "to":   {"node": "n_b", "port": "l"},
       "text": "是",
       "curve": "orthogonal",                    # orthogonal 折线 / straight 直线 / curved 曲线
       "style": {"stroke": "#2E4642", "strokeWidth": 1.5, "dash": false, "arrowStart": false, "arrowEnd": true},
       "waypoints": [[x, y]]}                    # 可选折点（外部 .drawio 带入）
    ]
  }
映射：节点 → mxCell vertex（kind / 颜色 / 字号 / 加粗斜体 / 对齐 → draw.io 样式字符串）；
连线 → mxCell edge（source/target + exitX/exitY/entryX/entryY 端口 + edgeStyle 路由 + 箭头 / 虚线 / 标签 + 折点 Array）；
画板类型 mode 存在 diagram id（guxu-board-<mode>）里往返保真，外部 drawio 打开无影响。
"""
import base64
import html
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zlib

from services.office_common import clean_hex, new_id

SHAPES = ("rect", "roundRect", "ellipse", "diamond", "parallelogram", "cylinder",
          "document", "hexagon", "note", "text", "group")
MODES = {"arch": "架构图", "flow": "流程图", "free": "自由布局"}
CURVES = ("orthogonal", "straight", "curved")
PORTS = ("t", "r", "b", "l")
ALIGNS = ("left", "center", "right")
PORT_XY = {"t": (0.5, 0.0), "r": (1.0, 0.5), "b": (0.5, 1.0), "l": (0.0, 0.5)}

MAX_NODES = 300
MAX_EDGES = 600
MAX_NODE_TEXT = 2000
MAX_EDGE_TEXT = 200
MAX_WAYPOINTS = 12
MAX_EXTERNAL_CELLS = 3000
MAX_DIAGRAM_XML_BYTES = 16 * 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_WS_RE = re.compile(r"\s+")
_CTRL_NL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

DEF = {"fill": "#EEF4F1", "stroke": "#2E4642", "strokeWidth": 1.5, "dash": False,
       "color": "#1F2933", "fontSize": 14, "bold": False, "italic": False, "align": "center"}
DEF_EDGE = {"stroke": "#2E4642", "strokeWidth": 1.5, "dash": False, "arrowStart": False, "arrowEnd": True}


def rd(v, lo, hi, default):
    """数值夹取 + 保留 1 位小数。"""
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = float(default)
    if x != x:
        x = float(default)
    x = max(lo, min(hi, x))
    return round(x * 10) / 10


def _text(v, n):
    s = "" if v is None else str(v)
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    s = _CTRL_NL_RE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s[:n]


def _color(v, default, allow_none=False):
    if allow_none:
        if v is None:
            return default
        s = str(v).strip().lower()
        if not s or s in ("none", "transparent"):
            return ""
    return clean_hex(v, None) or default


def _num(v, default=0.0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return float(default)
    return float(default) if x != x else x


def _fmt(v):
    x = round(rd(v, -20000, 20000, 0), 1)
    return str(int(x)) if x == int(x) else ("%.1f" % x)


def _clean_node_style(raw):
    st = raw if isinstance(raw, dict) else {}
    align = str(st.get("align") or "center").strip().lower()
    return {
        "fill": _color(st.get("fill"), DEF["fill"], allow_none=True),
        "stroke": _color(st.get("stroke"), DEF["stroke"], allow_none=True),
        "strokeWidth": rd(st.get("strokeWidth"), 0.5, 12, DEF["strokeWidth"]),
        "dash": bool(st.get("dash")),
        "color": _color(st.get("color"), DEF["color"]),
        "fontSize": int(rd(st.get("fontSize"), 8, 48, DEF["fontSize"])),
        "bold": bool(st.get("bold")),
        "italic": bool(st.get("italic")),
        "align": align if align in ALIGNS else "center",
    }


def _node(raw):
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "").strip()
    if kind not in SHAPES:
        kind = "rect"
    return {"id": "", "kind": kind, "text": _text(raw.get("text"), MAX_NODE_TEXT),
            "x": rd(raw.get("x"), -20000, 20000, 0), "y": rd(raw.get("y"), -20000, 20000, 0),
            "w": rd(raw.get("w"), 20, 4000, 140), "h": rd(raw.get("h"), 20, 4000, 64),
            "style": _clean_node_style(raw.get("style"))}


def _endpoint(raw, idmap):
    if not isinstance(raw, dict):
        return None
    node = raw.get("node")
    if isinstance(node, str) and node.strip():
        nid = idmap.get(node.strip())
        if not nid:
            return None
        port = str(raw.get("port") or "").strip().lower()
        return {"node": nid, "port": port if port in PORTS else ""}
    if raw.get("x") is not None or raw.get("y") is not None:
        return {"x": rd(raw.get("x"), -20000, 20000, 0), "y": rd(raw.get("y"), -20000, 20000, 0)}
    return None


def _edge(raw, idmap):
    if not isinstance(raw, dict):
        return None
    a = _endpoint(raw.get("from"), idmap)
    b = _endpoint(raw.get("to"), idmap)
    if not a or not b:
        return None
    curve = str(raw.get("curve") or "").strip().lower()
    if curve not in CURVES:
        curve = "orthogonal"
    st = raw.get("style") if isinstance(raw.get("style"), dict) else {}
    style = {
        "stroke": _color(st.get("stroke"), DEF_EDGE["stroke"]) or DEF_EDGE["stroke"],
        "strokeWidth": rd(st.get("strokeWidth"), 0.5, 10, DEF_EDGE["strokeWidth"]),
        "dash": bool(st.get("dash")),
        "arrowStart": bool(st.get("arrowStart")),
        "arrowEnd": bool(st.get("arrowEnd", True)),
    }
    wps = []
    for p in (raw.get("waypoints") or [])[:MAX_WAYPOINTS]:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            wps.append([rd(p[0], -20000, 20000, 0), rd(p[1], -20000, 20000, 0)])
    return {"id": "", "from": a, "to": b, "text": _text(raw.get("text"), MAX_EDGE_TEXT),
            "curve": curve, "style": style, "waypoints": wps}


def default_board_model(title="未命名画板"):
    """新建画板的默认模型：空白自由画布（编辑器工具栏里有三套模板可一键插入）。"""
    return {"title": _text(title, 120) or "未命名画板", "mode": "free",
            "canvas": {"w": 1280, "h": 800, "bg": "#FFFFFF", "grid": True}, "nodes": [], "edges": []}


def sanitize_board_model(model, title="未命名画板"):
    """把任意输入清洗成合规画板模型（节点 / 连线上限、坐标夹取、样式白名单、断开连线的清理）。"""
    m = model if isinstance(model, dict) else {}
    mode = str(m.get("mode") or "").strip().lower()
    cv = m.get("canvas") if isinstance(m.get("canvas"), dict) else {}
    canvas = {"w": int(rd(cv.get("w"), 480, 6000, 1280)), "h": int(rd(cv.get("h"), 360, 4000, 800)),
              "bg": _color(cv.get("bg"), "#FFFFFF"), "grid": bool(cv.get("grid", True))}
    nodes, edges, idmap, used = [], [], {}, set()
    for raw in (m.get("nodes") or []):
        if not isinstance(raw, dict):
            continue
        n = _node(raw)
        if n is None:
            continue
        oid = str(raw.get("id") or "").strip()
        ok = bool(ID_RE.match(oid)) and oid.startswith("n_") and oid not in used
        nid = oid if ok else new_id("n")
        while nid in used:
            nid = new_id("n")
        if ID_RE.match(oid) and oid not in idmap:
            idmap[oid] = nid
        n["id"] = nid
        used.add(nid)
        nodes.append(n)
        if len(nodes) >= MAX_NODES:
            break
    used_e = set()
    for raw in (m.get("edges") or []):
        if not isinstance(raw, dict):
            continue
        e = _edge(raw, idmap)
        if e is None:
            continue
        oid = str(raw.get("id") or "").strip()
        ok = bool(ID_RE.match(oid)) and oid.startswith("e_") and oid not in used_e and oid not in used
        eid = oid if ok else new_id("e")
        while eid in used_e or eid in used:
            eid = new_id("e")
        e["id"] = eid
        used_e.add(eid)
        edges.append(e)
        if len(edges) >= MAX_EDGES:
            break
    return {"title": _text(m.get("title"), 120) or _text(title, 120) or "未命名画板",
            "mode": mode if mode in MODES else "free", "canvas": canvas, "nodes": nodes, "edges": edges}


def board_preview_md(model, filename="", limit=18):
    """正文预览（Markdown 片段）：画板类型 + 节点数 / 连线数 + 节点文字摘要。"""
    m = model if isinstance(model, dict) else {}
    nodes = m.get("nodes") or []
    edges = m.get("edges") or []
    mode = MODES.get(str(m.get("mode") or ""), "自由布局")
    out = [f"> 画板原件：`附件/{filename}`（draw.io `.drawio`，可用 draw.io / diagrams.net 打开继续编辑，也可在归墟导出 SVG / PNG）", "",
           f"**画板**：{mode} · {len(nodes)} 个节点 · {len(edges)} 条连线", ""]
    lines = []
    for n in nodes[:limit]:
        t = _WS_RE.sub(" ", str(n.get("text") or "")).strip()
        if t:
            lines.append(f"- {t[:36]}")
    if lines:
        out += ["**节点文字**：", ""] + lines
        if len(nodes) > limit:
            out.append(f"… 另有 {len(nodes) - limit} 个节点")
    elif not nodes:
        out.append("（空白画板：可插入三层架构 / 审批流程 / 自由便签模板，或自己拖形状与连线）")
    labels = [_WS_RE.sub(" ", str(e.get("text") or "")).strip() for e in edges]
    labels = [x for x in labels if x]
    if labels:
        out += ["", "**连线标签**：" + " / ".join(labels[:10]) + ("…" if len(labels) > 10 else "")]
    return "\n".join(out).strip() + "\n"


_BASE_STYLE = {
    "rect": "rounded=0;",
    "roundRect": "rounded=1;arcSize=12;",
    "ellipse": "ellipse;",
    "diamond": "rhombus;",
    "parallelogram": "shape=parallelogram;perimeter=parallelogramPerimeter;fixedSize=1;size=16;",
    "cylinder": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=10;",
    "document": "shape=document;boundedLbl=1;backgroundOutline=1;size=0.25;",
    "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;fixedSize=1;size=18;",
    "note": "shape=note;backgroundOutline=1;size=14;",
    "text": "text;strokeColor=none;fillColor=none;",
    "group": "swimlane;horizontal=1;startSize=30;container=0;collapsible=0;rounded=0;",
}


def _html_label(text):
    return html.escape(str(text or ""), quote=False).replace("\n", "<br>")


def _plain_label(v, n=MAX_NODE_TEXT):
    s = str(v or "")
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</div>\s*<div[^>]{0,120}>", "\n", s)
    s = re.sub(r"<[^>]{0,200}>", "", s)
    return _text(html.unescape(s), n)


def _node_style(kind, st):
    parts = [_BASE_STYLE.get(kind, "rounded=0;"), "whiteSpace=wrap;html=1;"]
    if kind == "text":
        pass
    elif kind == "group":
        parts.append("fillColor=" + (st["fill"] or "none") + ";")
        parts.append("swimlaneFillColor=" + (st["fill"] or "none") + ";")
        parts.append("strokeColor=" + (st["stroke"] or "none") + ";")
        if st["stroke"]:
            parts.append("strokeWidth=" + _fmt(st["strokeWidth"]) + ";")
    else:
        parts.append("fillColor=" + (st["fill"] or "none") + ";")
        parts.append("strokeColor=" + (st["stroke"] or "none") + ";")
        if st["stroke"]:
            parts.append("strokeWidth=" + _fmt(st["strokeWidth"]) + ";")
    if st["dash"]:
        parts.append("dashed=1;")
    parts.append("fontColor=" + st["color"] + ";fontSize=" + str(int(st["fontSize"])) + ";")
    parts.append("fontStyle=" + str((1 if st["bold"] else 0) + (2 if st["italic"] else 0)) + ";")
    if kind == "group":
        parts.append("align=left;verticalAlign=top;spacingLeft=10;spacingTop=5;")
    else:
        parts.append("align=" + st["align"] + ";verticalAlign=middle;")
    return "".join(parts)


def _edge_style(e):
    st = e["style"]
    if e["curve"] == "straight":
        parts = ["edgeStyle=none;"]
    elif e["curve"] == "curved":
        parts = ["edgeStyle=orthogonalEdgeStyle;curved=1;rounded=1;"]
    else:
        parts = ["edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"]
    parts.append("html=1;strokeColor=" + st["stroke"] + ";strokeWidth=" + _fmt(st["strokeWidth"]) + ";")
    if st["dash"]:
        parts.append("dashed=1;dashPattern=6 4;")
    parts.append("startArrow=" + ("classic;startFill=1;" if st["arrowStart"] else "none;"))
    parts.append("endArrow=" + ("classic;endFill=1;" if st["arrowEnd"] else "none;"))
    parts.append("fontSize=12;fontColor=#1F2933;labelBackgroundColor=#FFFFFF;")
    for ep, side in ((e["from"], "exit"), (e["to"], "entry")):
        port = ep.get("port") if ep.get("node") else ""
        if port in PORT_XY:
            x, y = PORT_XY[port]
            parts.append("%sX=%s;%sY=%s;" % (side, _fmt(x), side, _fmt(y)))
    return "".join(parts)


def build_board_drawio_bytes(model, title="", now=None):
    """画板模型 → 标准 draw.io 未压缩 XML（.drawio 字节）。"""
    m = model if isinstance(model, dict) else {}
    nodes = m.get("nodes") or []
    edges = m.get("edges") or []
    cv = m.get("canvas") if isinstance(m.get("canvas"), dict) else {}
    w, h = _fmt(cv.get("w") or 1280), _fmt(cv.get("h") or 800)
    t = _text(title or m.get("title") or "未命名画板", 120)
    mode = m.get("mode") if m.get("mode") in MODES else "free"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    mxfile = ET.Element("mxfile", {"host": "Guixu", "modified": ts, "agent": "Guixu 0.20.0",
                                   "etag": new_id("b"), "version": "24.0.0", "type": "device", "compressed": "false"})
    diagram = ET.SubElement(mxfile, "diagram", {"id": "guxu-board-" + mode, "name": t[:60] or "画板"})
    model_el = ET.SubElement(diagram, "mxGraphModel", {
        "dx": w, "dy": h, "grid": "1" if cv.get("grid", True) else "0", "gridSize": "10",
        "guides": "1", "tooltips": "1", "connect": "1", "arrows": "1", "fold": "1", "page": "1",
        "pageScale": "1", "pageWidth": w, "pageHeight": h, "math": "0", "shadow": "0",
        "background": _color(cv.get("bg"), "#FFFFFF")})
    root = ET.SubElement(model_el, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})
    for n in nodes:
        cell = ET.SubElement(root, "mxCell", {"id": n["id"], "value": _html_label(n.get("text")),
                                               "style": _node_style(n["kind"], n["style"]),
                                               "vertex": "1", "parent": "1"})
        ET.SubElement(cell, "mxGeometry", {"x": _fmt(n["x"]), "y": _fmt(n["y"]), "width": _fmt(n["w"]),
                                            "height": _fmt(n["h"]), "as": "geometry"})
    for e in edges:
        attrs = {"id": e["id"], "value": _html_label(e.get("text")), "style": _edge_style(e),
                 "edge": "1", "parent": "1"}
        a, b = e["from"], e["to"]
        if a.get("node"):
            attrs["source"] = a["node"]
        if b.get("node"):
            attrs["target"] = b["node"]
        cell = ET.SubElement(root, "mxCell", attrs)
        geo = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
        if not a.get("node"):
            ET.SubElement(geo, "mxPoint", {"x": _fmt(a.get("x")), "y": _fmt(a.get("y")), "as": "sourcePoint"})
        if not b.get("node"):
            ET.SubElement(geo, "mxPoint", {"x": _fmt(b.get("x")), "y": _fmt(b.get("y")), "as": "targetPoint"})
        if e.get("waypoints"):
            arr = ET.SubElement(geo, "Array", {"as": "points"})
            for p in e["waypoints"][:MAX_WAYPOINTS]:
                ET.SubElement(arr, "mxPoint", {"x": _fmt(p[0]), "y": _fmt(p[1])})
    try:
        ET.indent(mxfile, space="  ")
    except AttributeError:
        pass
    return ET.tostring(mxfile, encoding="utf-8", xml_declaration=True)


def _tokens(style):
    tok = {}
    for part in str(style or "").split(";"):
        p = part.strip()
        if not p:
            continue
        if "=" in p:
            k, v = p.split("=", 1)
            tok[k.strip()] = v.strip()
        else:
            tok[p] = "1"
    return tok


def _kind_of(tok):
    if "swimlane" in tok:
        return "group"
    shape = str(tok.get("shape") or "").lower()
    if "rhombus" in tok or shape == "rhombus":
        return "diamond"
    if "ellipse" in tok:
        return "ellipse"
    if shape == "parallelogram":
        return "parallelogram"
    if shape.startswith("cylinder"):
        return "cylinder"
    if shape == "document":
        return "document"
    if shape == "hexagon":
        return "hexagon"
    if shape == "note":
        return "note"
    if "text" in tok:
        return "text"
    if str(tok.get("rounded") or "") == "1":
        return "roundRect"
    return "rect"


def _pick_port(tok, side):
    try:
        x = float(tok.get(side + "X"))
        y = float(tok.get(side + "Y"))
    except (TypeError, ValueError):
        return ""
    best, bd = "", 9.0
    for p, (px, py) in PORT_XY.items():
        d = abs(px - x) + abs(py - y)
        if d < bd:
            best, bd = p, d
    return best if bd <= 0.3 else ""


def _parse_style(tok, kind):
    raw_fill = None
    if kind == "group" and tok.get("swimlaneFillColor") not in (None, ""):
        raw_fill = tok.get("swimlaneFillColor")
    elif tok.get("fillColor") is not None:
        raw_fill = tok.get("fillColor")
    fill = DEF["fill"]
    if raw_fill is not None:
        fill = "" if str(raw_fill).strip().lower() in ("none", "") else (clean_hex(raw_fill, None) or DEF["fill"])
    raw_stroke = tok.get("strokeColor")
    stroke = DEF["stroke"]
    if raw_stroke is not None:
        stroke = "" if str(raw_stroke).strip().lower() in ("none", "") else (clean_hex(raw_stroke, None) or DEF["stroke"])
    try:
        fs = int(float(tok.get("fontStyle") or 0))
    except (TypeError, ValueError):
        fs = 0
    align = str(tok.get("align") or "center").strip().lower()
    return {"fill": fill, "stroke": stroke, "strokeWidth": tok.get("strokeWidth") or DEF["strokeWidth"],
            "dash": str(tok.get("dashed") or "") == "1", "color": tok.get("fontColor") or DEF["color"],
            "fontSize": tok.get("fontSize") or DEF["fontSize"], "bold": bool(fs & 1), "italic": bool(fs & 2),
            "align": align if align in ALIGNS else "center"}


def _decompress_diagram(text):
    """draw.io 默认保存的压缩 diagram：base64(deflate_raw(urlencode(xml)))。"""
    try:
        raw = base64.b64decode(text)
        dec = zlib.decompressobj(-15)
        # 原 .drawio 大小上限挡不住 deflate 高膨胀比；最多解出 16MiB，
        # 给正常模型留足空间，同时避免单个请求把进程内存拉爆。
        out = dec.decompress(raw, MAX_DIAGRAM_XML_BYTES + 1)
        if len(out) > MAX_DIAGRAM_XML_BYTES:
            return None
        if dec.unconsumed_tail and dec.decompress(dec.unconsumed_tail, 1):
            return None
        out += dec.flush()
        if len(out) > MAX_DIAGRAM_XML_BYTES:
            return None
        xml = urllib.parse.unquote(out.decode("utf-8"))
        return ET.fromstring(xml)
    except Exception:
        return None


def _iter_cells(root_el):
    """遍历 root 下所有顶点 / 连线单元格，兼容 <object>/<UserObject> 包装。
    产出 (cell, label, wrapper)；普通 mxCell 的 wrapper 为 None。"""
    for ch in list(root_el):
        tag = ch.tag.split("}")[-1]
        if tag == "mxCell":
            yield ch, ch.get("value") or "", None
        elif tag in ("object", "UserObject"):
            cell = None
            for sub in list(ch):
                if sub.tag.split("}")[-1] == "mxCell":
                    cell = sub
                    break
            if cell is not None:
                yield cell, ch.get("label") or ch.get("value") or "", ch


def parse_board_drawio_bytes(data, title="未命名画板"):
    """标准 .drawio（未压缩 / 压缩 / <object> 包装 / 外部手写）→ 画板模型。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if not data or not data.strip():
        raise ValueError("画板文件为空")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError("不是有效的 .drawio 文件（XML 解析失败）：%s" % str(e)[:80])
    diagram = None
    if root.tag.split("}")[-1] == "mxGraphModel":
        model_el = root
    else:
        for d in root.iter():
            if d.tag.split("}")[-1] == "diagram":
                diagram = d
                break
        if diagram is None:
            raise ValueError("不是有效的 .drawio 文件（缺少 diagram）")
        model_el = None
        for ch in list(diagram):
            if ch.tag.split("}")[-1] == "mxGraphModel":
                model_el = ch
                break
        if model_el is None:
            model_el = _decompress_diagram((diagram.text or "").strip())
        if model_el is None:
            raise ValueError("无法读取 .drawio 内容（压缩数据损坏）")
    root_el = None
    for ch in list(model_el):
        if ch.tag.split("}")[-1] == "root":
            root_el = ch
            break
    if root_el is None:
        raise ValueError("不是有效的 .drawio 文件（缺少 root）")
    w = max(480.0, min(6000.0, _num(model_el.get("pageWidth"), 1280)))
    h = max(360.0, min(4000.0, _num(model_el.get("pageHeight"), 800)))
    canvas = {"w": int(w), "h": int(h), "bg": clean_hex(model_el.get("background"), "#FFFFFF"),
              "grid": str(model_el.get("grid") or "1") != "0"}
    mode = "free"
    if diagram is not None:
        did = str(diagram.get("id") or "")
        if did.startswith("guxu-board-") and did[len("guxu-board-"):] in MODES:
            mode = did[len("guxu-board-"):]
    nodes, edges, count = [], [], 0
    for cell, label, wrap in _iter_cells(root_el):
        count += 1
        if count > MAX_EXTERNAL_CELLS:
            break
        cid = str(cell.get("id") or (wrap.get("id") if wrap is not None else "") or "").strip()
        if not cid or cid in ("0", "1"):
            continue
        if str(cell.get("visible") or "1") == "0":
            continue
        if wrap is not None and str(wrap.get("visible") or "1") == "0":
            continue
        tok = _tokens(cell.get("style") or "")
        if str(cell.get("edge") or "") == "1":
            src = str(cell.get("source") or "").strip()
            tgt = str(cell.get("target") or "").strip()
            a = {"node": src} if src else None
            b = {"node": tgt} if tgt else None
            wps = []
            geo = None
            for ch in list(cell):
                if ch.tag.split("}")[-1] == "mxGeometry":
                    geo = ch
                    break
            if geo is not None:
                for pt in list(geo):
                    tag = pt.tag.split("}")[-1]
                    if tag == "mxPoint":
                        role = pt.get("as") or ""
                        if role == "sourcePoint" and a is None:
                            a = {"x": _num(pt.get("x")), "y": _num(pt.get("y"))}
                        elif role == "targetPoint" and b is None:
                            b = {"x": _num(pt.get("x")), "y": _num(pt.get("y"))}
                    elif tag == "Array" and (pt.get("as") or "") == "points":
                        for p in list(pt):
                            if p.tag.split("}")[-1] == "mxPoint":
                                wps.append([_num(p.get("x")), _num(p.get("y"))])
            if a is None or b is None:
                continue
            if a.get("node"):
                a = {"node": a["node"], "port": _pick_port(tok, "exit")}
            if b.get("node"):
                b = {"node": b["node"], "port": _pick_port(tok, "entry")}
            if str(tok.get("curved") or "") == "1":
                curve = "curved"
            elif str(tok.get("edgeStyle") or "").strip().lower() == "none":
                curve = "straight"
            else:
                curve = "orthogonal"
            sa = tok.get("startArrow")
            ea = tok.get("endArrow")
            edge_style = {"stroke": tok.get("strokeColor") or DEF_EDGE["stroke"],
                          "strokeWidth": tok.get("strokeWidth") or DEF_EDGE["strokeWidth"],
                          "dash": str(tok.get("dashed") or "") == "1",
                          "arrowStart": bool(sa and str(sa).strip().lower() != "none"),
                          "arrowEnd": True if ea is None else str(ea).strip().lower() != "none"}
            edges.append({"id": cid, "from": a, "to": b, "text": _plain_label(label, MAX_EDGE_TEXT),
                          "curve": curve, "style": edge_style, "waypoints": wps})
        elif str(cell.get("vertex") or "") == "1":
            x = y = 0.0
            nw, nh = 140.0, 60.0
            for ch in list(cell):
                if ch.tag.split("}")[-1] == "mxGeometry":
                    x, y = _num(ch.get("x")), _num(ch.get("y"))
                    nw = _num(ch.get("width"), 140) or 140.0
                    nh = _num(ch.get("height"), 60) or 60.0
                    break
            kind = _kind_of(tok)
            nodes.append({"id": cid, "kind": kind, "text": _plain_label(label),
                          "x": x, "y": y, "w": max(20.0, nw), "h": max(20.0, nh),
                          "style": _parse_style(tok, kind)})
    raw = {"title": _text(title, 120) or "未命名画板", "mode": mode, "canvas": canvas, "nodes": nodes, "edges": edges}
    return sanitize_board_model(raw, title)
