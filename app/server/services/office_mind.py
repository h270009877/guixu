# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""思维导图（.xmind）模型读写（v0.12.0；v0.18.0 起支持节点附加信息）。

只用 Python 标准库（zipfile / json / xml.etree），零新增依赖。
原件是标准 XMind 思维导图文件（.xmind，ZIP 容器），同时写入两套内容以兼容新旧软件：
  · XMind 2020+ / XMind Zen：content.json + metadata.json + manifest.json（JSON 树）
  · XMind 8：content.xml + meta.xml + META-INF/manifest.xml（urn:xmind:xmap:xmlns:content:2.0）
读取时优先 content.json，失败或不存在再读 content.xml —— 外部思维导图软件改过再保存，也能读回最新内容。

内部模型（前端 simple-mind-map 画布共用）：
  {
    "title": "中心主题",                    # 与根主题一致；也是办公块标题
    "layout": "mindMap",                   # mindMap / logicalStructure / logicalStructureLeft /
                                           # organizationStructure / timeline / fishbone
    "theme": "default",                    # default（松墨）/ amber（暖棕）/ indigo（靛蓝）
    "root": {"id": "n_xxx", "title": "中心主题", "children": [
        {"id": "n_yyy", "title": "分支主题 1", "children": [],
         # ↓ 以下均为可选（v0.18.0 节点附加信息；无内容时不写出，旧模型完全兼容）
         "link": "https://…",              # 节点链接（只允许 http / https）
         "note": "备注文字",                # 节点备注（纯文本，可多行）
         "markers": ["priority_1", …],      # 标记 / 图标（simple-mind-map 内置图标键）
         "style": {"fillColor": "#fff", "color": "#333", "borderColor": "#ccc",
                   "borderWidth": 1, "borderDasharray": "none", "shape": "roundedRectangle",
                   "lineColor": "#7E9A92", "lineDasharray": "none", "fontWeight": "bold",
                   "fontStyle": "italic", "textDecoration": "none", "fontSize": 14},
         "summaries": [{"id": "g_xxx", "title": "概要", "range": [0, 1]}]  # 概要：有 range = 覆盖本节点第 a..b 个子节点（多节点概要）；无 range = 本节点自己的概要
        }
    ]}
  }
附加信息同时写入 metadata.json 的 guxuMind.ext（按节点 id 索引）：content.json 里写标准字段
（href / notes / markers / style / summaries），外部 XMind 不认识的字段靠 guxuMind 往返保真。
"""
import html
import io
import json
import re
import time
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape

from services.office_common import clip_text, new_id

# 支持的结构（值 = simple-mind-map 的 layout 代码；structure = XMind 的 structure-class）
LAYOUTS = {
    "mindMap": {"label": "思维导图（左右发散）", "structure": "org.xmind.ui.map.unbalanced"},
    "logicalStructure": {"label": "逻辑图（向右）", "structure": "org.xmind.ui.logic.right"},
    "logicalStructureLeft": {"label": "逻辑图（向左）", "structure": "org.xmind.ui.logic.left"},
    "organizationStructure": {"label": "组织结构图（向下）", "structure": "org.xmind.ui.org-chart.down"},
    "timeline": {"label": "时间轴", "structure": "org.xmind.ui.timeline.horizontal"},
    "fishbone": {"label": "鱼骨图", "structure": "org.xmind.ui.fishbone.right"},
}
# 主题预设（只影响归墟内画布配色；.xmind 文件不存归墟主题，用 XMind 自带主题）
THEMES = {"default": "松墨", "amber": "暖棕", "indigo": "靛蓝"}

MAX_NODES = 400
MAX_DEPTH = 10
MAX_NODE_TITLE = 200
MAX_EXTERNAL_NODES = 2000          # 解析外部 .xmind 时最多读取的节点数（防超大文件卡顿）
MAX_LINK = 2048
MAX_NOTE = 4000
MAX_MARKERS = 12
MAX_SUMMARIES = 20
MAX_XMIND_ENTRY_BYTES = 8 * 1024 * 1024  # 单个 XMind 文本成员解压后的读取上限
_TAG_RE = re.compile(r"<[^>]{0,400}>")
_WS_RE = re.compile(r"\s+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_CTRL_NL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,48}$")
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
DASH_RE = re.compile(r"^(?:none|\d{1,2}(?: \d{1,2}){1,3})$")
LINK_RE = re.compile(r"^https?://[^\s<>\"]+$", re.I)
_NS_CONTENT = "urn:xmind:xmap:xmlns:content:2.0"
_XLINK_HREF = "{http://www.w3.org/1999/xlink}href"

# 标记 / 图标键（与 simple-mind-map 内置 iconList 的 type_name 一一对应）
MARKER_KEYS = set()
for _typ, _n in (("priority", 10), ("progress", 8), ("expression", 20), ("sign", 23)):
    for _i in range(1, _n + 1):
        MARKER_KEYS.add(f"{_typ}_{_i}")
# 节点 / 分支样式白名单：与 simple-mind-map 节点数据 key 一致
STYLE_COLOR_KEYS = ("fillColor", "color", "borderColor", "lineColor")
STYLE_NUM_KEYS = ("borderWidth", "lineWidth")
SHAPES = ("rectangle", "diamond", "parallelogram", "roundedRectangle", "octagonalRectangle",
          "outerTriangularRectangle", "innerTriangularRectangle", "ellipse", "circle")
SHAPES_SET = set(SHAPES)
# XMind 形状名映射（写 content.json 标准 style 用）
ZEN_SHAPE = {"rectangle": "rect", "roundedRectangle": "roundedRect", "ellipse": "ellipse",
             "circle": "ellipse", "diamond": "diamond", "parallelogram": "parallelogram",
             "octagonalRectangle": "octagon"}
ZEN_SHAPE_BACK = {"rect": "rectangle", "roundedRect": "roundedRectangle", "ellipse": "ellipse",
                  "diamond": "diamond", "parallelogram": "parallelogram", "octagon": "octagonalRectangle"}


def clean_node_title(v, default="分支主题"):
    """节点文字：去 HTML 标签、反转义实体、空白折叠为单空格、去控制字符，限 200 字。"""
    s = "" if v is None else str(v)
    # XMind 富文本可能是“真标签”或实体转义后的标签；先剥一次，再循环
    # 反转义+剥标签，防止 &lt;img ...&gt; 在反转义后残留为可执行标签。
    for _ in range(3):
        cleaned = _TAG_RE.sub("", html.unescape(s))
        if cleaned == s:
            break
        s = cleaned
    # 节点标题最终是纯文本，不保留可能被下游 Markdown/HTML 解释的尖括号。
    s = s.replace("<", "＜").replace(">", "＞")
    s = _CTRL_RE.sub("", s)
    s = _WS_RE.sub(" ", s).strip()
    if not s:
        s = default
    return clip_text(s, MAX_NODE_TITLE).strip() or default


def clean_mind_link(v):
    """节点链接：只接受 http / https，最长 2048，非合法链接丢弃（返回空串）。"""
    s = "" if v is None else str(v).strip()
    if not s or len(s) > MAX_LINK or not LINK_RE.match(s):
        return ""
    return s


def clean_mind_note(v):
    """节点备注：纯文本，保留换行，去控制字符，最长 4000 字。"""
    s = "" if v is None else str(v)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _CTRL_NL_RE.sub("", s)
    s = s.strip()
    if not s:
        return ""
    return s[:MAX_NOTE]


def _norm_hex(v):
    if not isinstance(v, str):
        return ""
    s = v.strip()
    if not HEX_RE.match(s):
        return ""
    if len(s) == 4:
        s = "#" + "".join(ch * 2 for ch in s[1:])
    return s.lower()


def sanitize_mind_style(v):
    """节点 / 分支样式：只保留白名单属性，非法值丢弃；没有任何有效属性返回 None。"""
    if not isinstance(v, dict):
        return None
    out = {}
    for k in STYLE_COLOR_KEYS:
        if k in v and isinstance(v[k], str):
            raw = v[k].strip().lower()
            if raw == "transparent" and k in ("fillColor", "borderColor"):
                out[k] = "transparent"
            else:
                h = _norm_hex(raw)
                if h:
                    out[k] = h
    for k in STYLE_NUM_KEYS:
        if k in v:
            try:
                n = float(v[k])
            except (TypeError, ValueError):
                continue
            if n != n:  # NaN
                continue
            n = max(0.0, min(12.0, n))
            out[k] = int(n) if n == int(n) else round(n, 1)
    for k in ("borderDasharray", "lineDasharray"):
        if k in v and isinstance(v[k], str) and DASH_RE.match(v[k].strip()):
            out[k] = v[k].strip()
    if v.get("shape") in SHAPES_SET:
        out["shape"] = v["shape"]
    if v.get("fontWeight") in ("normal", "bold"):
        out["fontWeight"] = v["fontWeight"]
    if v.get("fontStyle") in ("normal", "italic"):
        out["fontStyle"] = v["fontStyle"]
    if v.get("textDecoration") in ("none", "underline", "line-through"):
        out["textDecoration"] = v["textDecoration"]
    if "fontSize" in v:
        try:
            fs = int(float(v["fontSize"]))
        except (TypeError, ValueError):
            fs = 0
        if 10 <= fs <= 40:
            out["fontSize"] = fs
    return out or None


def sanitize_mind_markers(v):
    """标记 / 图标：只保留内置图标键，去重，最多 12 个。"""
    if not isinstance(v, list):
        return None
    out = []
    for x in v:
        if isinstance(x, str) and x in MARKER_KEYS and x not in out:
            out.append(x)
        if len(out) >= MAX_MARKERS:
            break
    return out or None


def sanitize_mind_summaries(v, kids_count=None):
    """概要：{id, title, range?: [a, b]}；range 必须落在本节点 children 下标范围内，非法则丢弃 range。"""
    if not isinstance(v, list):
        return None
    out = []
    seen = set()
    for it in v[:MAX_SUMMARIES]:
        if not isinstance(it, dict):
            continue
        sid = str(it.get("id") or "")
        if not ID_RE.match(sid) or sid in seen:
            sid = new_id("g")
            while sid in seen:
                sid = new_id("g")
        seen.add(sid)
        item = {"id": sid, "title": clean_node_title(it.get("title"), "概要")}
        rg = it.get("range")
        if isinstance(rg, (list, tuple)) and len(rg) == 2:
            try:
                a, b = int(rg[0]), int(rg[1])
            except (TypeError, ValueError):
                a, b = -1, -1
            if 0 <= a <= b and (kids_count is None or b < kids_count):
                item["range"] = [a, b]
        out.append(item)
    return out or None


def layout_from_structure(structure_class):
    """XMind structure-class → 归墟 layout 代码。"""
    s = str(structure_class or "")
    if "logic.left" in s:
        return "logicalStructureLeft"
    if "logic" in s:
        return "logicalStructure"
    if "org-chart" in s or "tree" in s or "spreadsheet" in s:
        return "organizationStructure"
    if "timeline" in s:
        return "timeline"
    if "fishbone" in s:
        return "fishbone"
    return "mindMap"


def default_mind_model(title="中心主题"):
    t = clean_node_title(title, "中心主题")
    return {"title": t, "layout": "mindMap", "theme": "default",
            "root": {"id": new_id("n"), "title": t, "children": [
                {"id": new_id("n"), "title": "分支主题 1", "children": []},
                {"id": new_id("n"), "title": "分支主题 2", "children": []},
                {"id": new_id("n"), "title": "分支主题 3", "children": []},
            ]}}


def sanitize_mind_model(model, title="未命名思维导图"):
    """校验并规范化前端提交的模型：限制节点数 / 层级 / 文字长度，补全 / 去重节点 ID；附加信息逐项净化。"""
    m = model if isinstance(model, dict) else {}
    layout = m.get("layout") if m.get("layout") in LAYOUTS else "mindMap"
    theme = m.get("theme") if m.get("theme") in THEMES else "default"
    root_in = m.get("root") if isinstance(m.get("root"), dict) else {"title": m.get("title") or title}
    used = set()
    count = [0]

    def walk(node, depth):
        if not isinstance(node, dict) or count[0] >= MAX_NODES:
            return None
        count[0] += 1
        nid = str(node.get("id") or "")
        if not ID_RE.match(nid) or nid in used:
            nid = new_id("n")
            while nid in used:
                nid = new_id("n")
        used.add(nid)
        ttl = clean_node_title(node.get("title"), "中心主题" if depth == 0 else "分支主题")
        out = {"id": nid, "title": ttl, "children": []}
        kids = node.get("children")
        if isinstance(kids, list) and depth < MAX_DEPTH:
            for ch in kids:
                c = walk(ch, depth + 1)
                if c:
                    out["children"].append(c)
        # v0.18.0 节点附加信息（无内容不写字段，保持旧模型完全兼容）
        link = clean_mind_link(node.get("link"))
        if link:
            out["link"] = link
        note = clean_mind_note(node.get("note"))
        if note:
            out["note"] = note
        markers = sanitize_mind_markers(node.get("markers"))
        if markers:
            out["markers"] = markers
        style = sanitize_mind_style(node.get("style"))
        if style:
            out["style"] = style
        summaries = sanitize_mind_summaries(node.get("summaries"), len(out["children"]))
        if summaries:
            out["summaries"] = summaries
        return out

    root = walk(root_in, 0)
    if not root:
        root = {"id": new_id("n"), "title": clean_node_title(title, "中心主题"), "children": []}
    return {"title": root["title"], "layout": layout, "theme": theme, "root": root}


# ---------------- 构建 .xmind ----------------
def _xmind_topic_zen(node):
    """XMind 2020+（content.json）的节点结构；附加信息写标准字段（链接 / 备注 / 标记 / 样式），概要另附。"""
    t = {"id": node["id"], "class": "topic", "title": node.get("title") or ""}
    if node.get("link"):
        t["href"] = node["link"]
    if node.get("note"):
        t["notes"] = {"plain": {"content": node["note"]}}
    xs = []
    for k in (node.get("markers") or []):
        typ, _, nm = str(k).partition("_")
        # 只写 XMind 标准优先级的标记；进度 / 表情 / 符号图标由 metadata.json 的 guxuMind 保真
        if typ == "priority" and nm.isdigit() and 1 <= int(nm) <= 9:
            xs.append({"markerId": "priority-" + nm})
    if xs:
        t["markers"] = xs
    st = node.get("style") or {}
    props = {}
    if st.get("fillColor") and st["fillColor"] != "transparent":
        props["svg:fill"] = st["fillColor"]
    if st.get("color"):
        props["fo:color"] = st["color"]
    if st.get("borderColor") and st["borderColor"] != "transparent":
        props["border-line-color"] = st["borderColor"]
    if "borderWidth" in st:
        props["border-line-width"] = f"{st['borderWidth']}pt"
    if st.get("shape"):
        props["shape-class"] = "org.xmind.topicShape." + ZEN_SHAPE.get(st["shape"], "rect")
    if props:
        t["style"] = {"id": new_id("s"), "properties": props}
    kids = node.get("children") or []
    ch = {}
    if kids:
        ch["attached"] = [_xmind_topic_zen(c) for c in kids]
    sums = [s for s in (node.get("summaries") or []) if isinstance(s.get("range"), list) and len(s["range"]) == 2]
    if sums:
        sm_topics = []
        entries = []
        for s in sums:
            tid = new_id("st")
            sm_topics.append({"id": tid, "class": "topic", "title": s.get("title") or "概要"})
            entries.append({"id": s["id"], "class": "summary",
                            "range": f"({s['range'][0]},{s['range'][1]})", "topicId": tid})
        ch["summary"] = sm_topics
        t["summaries"] = entries
    if ch:
        t["children"] = ch
    return t


def _ext_map(root):
    """附加信息按节点 id 汇总（写入 metadata.json 的 guxuMind.ext，往返保真用）。"""
    ext = {}

    def walk(n):
        e = {}
        for k in ("link", "note", "markers", "style", "summaries"):
            if n.get(k):
                e[k] = n[k]
        if e:
            ext[n["id"]] = e
        for c in (n.get("children") or []):
            walk(c)

    walk(root)
    return ext


def _xml_topic(node, ts, structure, is_root=False):
    """XMind 8（content.xml）的 <topic> 片段。"""
    q = {chr(34): "&quot;"}
    attrs = f'id="{_xml_escape(str(node["id"]), q)}" timestamp="{ts}"'
    if is_root:
        attrs += ' structure-class="' + _xml_escape(structure, q) + '"'
    if node.get("link"):
        attrs += ' xlink:href="' + _xml_escape(node["link"], q) + '"'
    out = [f"<topic {attrs}><title>{_xml_escape(node.get('title') or '')}</title>"]
    if node.get("note"):
        out.append("<notes><plain>" + _xml_escape(node["note"]) + "</plain></notes>")
    kids = node.get("children") or []
    if kids:
        out.append('<children><topics type="attached">')
        for c in kids:
            out.append(_xml_topic(c, ts, structure))
        out.append("</topics></children>")
    out.append("</topic>")
    return "".join(out)


def build_mind_xmind_bytes(model, title="未命名思维导图"):
    """模型 → .xmind（ZIP）：同时包含 XMind 2020+（JSON）与 XMind 8（XML）两套内容。"""
    m = sanitize_mind_model(model, title)
    root = m["root"]
    doc_title = clean_node_title(title, "未命名思维导图")
    structure = LAYOUTS[m["layout"]]["structure"]
    ts = int(time.time() * 1000)
    sheet_id = new_id("sheet")

    # 1) XMind 2020+ / Zen：content.json
    root_topic = _xmind_topic_zen(root)
    root_topic["structureClass"] = structure
    sheet = {"id": sheet_id, "class": "sheet", "title": doc_title, "rootTopic": root_topic,
             "topicPositioning": "fixed", "topicOverlapping": "overlap", "coreVersion": "2.100.0", "extensions": []}
    content_json = json.dumps([sheet], ensure_ascii=False, separators=(",", ":"))
    ext = _ext_map(root)
    meta_obj = {"modifier": "", "dataStructureVersion": "2",
                "creator": {"name": "归墟 GUXU", "version": "0.18.0"},
                "layoutEngineVersion": "3", "activeSheetId": sheet_id,
                # 归墟自定义字段（XMind 忽略未知字段）：让归墟画布配色与节点附加信息在「保存→重开」后保持
                "guxuTheme": m["theme"]}
    if ext:
        meta_obj["guxuMind"] = {"v": 1, "ext": ext}
    metadata_json = json.dumps(meta_obj, ensure_ascii=False, separators=(",", ":"))
    manifest_json = json.dumps({"file-entries": {
        "content.json": {}, "metadata.json": {}, "content.xml": {}, "meta.xml": {}, "META-INF/manifest.xml": {}}},
        ensure_ascii=False, separators=(",", ":"))

    # 2) XMind 8：content.xml + meta.xml + META-INF/manifest.xml
    content_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
                   f'<xmap-content xmlns="{_NS_CONTENT}" xmlns:fo="http://www.w3.org/1999/XSL/Format" '
                   'xmlns:svg="http://www.w3.org/2000/svg" xmlns:xhtml="http://www.w3.org/1999/xhtml" '
                   f'xmlns:xlink="http://www.w3.org/1999/xlink" version="2.0" timestamp="{ts}">'
                   f'<sheet id="{sheet_id}">' + _xml_topic(root, ts, structure, is_root=True) +
                   f"<title>{_xml_escape(doc_title)}</title></sheet></xmap-content>")
    meta_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
                '<meta xmlns="urn:xmind:xmap:xmlns:meta:2.0" version="2.0">'
                '<Creator><Name>归墟 GUXU</Name><Version>0.18.0</Version></Creator>'
                f'<ActiveSheetId>{_xml_escape(sheet_id)}</ActiveSheetId></meta>')
    manifest_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
                    '<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">'
                    '<file-entry full-path="content.xml" media-type="text/xml"/>'
                    '<file-entry full-path="META-INF/" media-type=""/>'
                    '<file-entry full-path="META-INF/manifest.xml" media-type="text/xml"/>'
                    '<file-entry full-path="meta.xml" media-type="text/xml"/>'
                    "</manifest>")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("content.json", content_json.encode("utf-8"))
        z.writestr("metadata.json", metadata_json.encode("utf-8"))
        z.writestr("manifest.json", manifest_json.encode("utf-8"))
        z.writestr("content.xml", content_xml.encode("utf-8"))
        z.writestr("meta.xml", meta_xml.encode("utf-8"))
        z.writestr("META-INF/manifest.xml", manifest_xml.encode("utf-8"))
    return buf.getvalue()


# ---------------- 解析 .xmind ----------------
def _local(tag):
    return str(tag or "").rsplit("}", 1)[-1]


def _zen_topic_style(node):
    """content.json 的 style.properties → 归墟节点样式键（尽力而为，非法值由 sanitize 过滤）。"""
    st = node.get("style") if isinstance(node, dict) else None
    props = st.get("properties") if isinstance(st, dict) else None
    if not isinstance(props, dict):
        return None
    out = {}
    if isinstance(props.get("svg:fill"), str):
        out["fillColor"] = props["svg:fill"]
    if isinstance(props.get("fo:color"), str):
        out["color"] = props["fo:color"]
    if isinstance(props.get("border-line-color"), str):
        out["borderColor"] = props["border-line-color"]
    if "border-line-width" in props:
        try:
            out["borderWidth"] = float(str(props["border-line-width"]).replace("pt", "").strip())
        except (TypeError, ValueError):
            pass
    sc = str(props.get("shape-class") or "")
    if sc.startswith("org.xmind.topicShape."):
        back = ZEN_SHAPE_BACK.get(sc.rsplit(".", 1)[-1])
        if back:
            out["shape"] = back
    return sanitize_mind_style(out)


def _parse_zen_node(node, depth, state):
    """content.json 节点 → 内部节点。state = {used, count}。"""
    if not isinstance(node, dict) or depth > MAX_DEPTH or state["count"] >= MAX_EXTERNAL_NODES:
        return None
    state["count"] += 1
    nid = str(node.get("id") or "")
    if not ID_RE.match(nid) or nid in state["used"]:
        nid = new_id("n")
        while nid in state["used"]:
            nid = new_id("n")
    state["used"].add(nid)
    title = node.get("title")
    if isinstance(title, (int, float)):
        title = str(title)
    if not isinstance(title, str):
        title = ""
    out = {"id": nid, "title": clean_node_title(title, "中心主题" if depth == 0 else "分支主题"), "children": []}
    ch = node.get("children")
    kids = []
    if isinstance(ch, dict):
        kids = ch.get("attached") if isinstance(ch.get("attached"), list) else []
    elif isinstance(ch, list):
        kids = ch
    if depth < MAX_DEPTH:
        for k in kids:
            c = _parse_zen_node(k, depth + 1, state)
            if c:
                out["children"].append(c)
    # 标准附加字段：链接 / 备注 / 标记 / 样式
    link = clean_mind_link(node.get("href"))
    if link:
        out["link"] = link
    notes = node.get("notes")
    if isinstance(notes, dict):
        plain = notes.get("plain")
        note = clean_mind_note(plain.get("content") if isinstance(plain, dict) else "")
        if note:
            out["note"] = note
    mks = node.get("markers")
    if isinstance(mks, list):
        ms = []
        for mk in mks:
            mid = mk.get("markerId") if isinstance(mk, dict) else None
            if isinstance(mid, str):
                cand = re.sub(r"^([a-z]+)-(\d+)$", r"\1_\2", mid.strip())
                if cand in MARKER_KEYS and cand not in ms:
                    ms.append(cand)
        ms = sanitize_mind_markers(ms)
        if ms:
            out["markers"] = ms
    st = _zen_topic_style(node)
    if st:
        out["style"] = st
    return out


def _parse_zen(content_json):
    try:
        j = json.loads(content_json)
    except ValueError as e:
        raise ValueError("content.json 不是合法 JSON：" + str(e)[:60])
    sheet = None
    if isinstance(j, list) and j:
        sheet = j[0]
    elif isinstance(j, dict):
        sheet = j.get("sheets")[0] if isinstance(j.get("sheets"), list) and j.get("sheets") else j
    if not isinstance(sheet, dict):
        raise ValueError("content.json 缺少画布（sheet）")
    rt = sheet.get("rootTopic")
    if not isinstance(rt, dict):
        raise ValueError("content.json 缺少根主题（rootTopic）")
    state = {"used": set(), "count": 0}
    root = _parse_zen_node(rt, 0, state)
    if not root:
        raise ValueError("content.json 根主题为空")
    structure = rt.get("structureClass") or sheet.get("structureClass") or ""
    return {"title": root["title"], "layout": layout_from_structure(structure), "theme": "default", "root": root}


def _parse_xml_topic(el, depth, state):
    if depth > MAX_DEPTH or state["count"] >= MAX_EXTERNAL_NODES:
        return None
    nid = str(el.get("id") or "")
    if not ID_RE.match(nid) or nid in state["used"]:
        nid = new_id("n")
        while nid in state["used"]:
            nid = new_id("n")
    state["used"].add(nid)
    state["count"] += 1
    title = ""
    for c in list(el):
        if _local(c.tag) == "title":
            title = "".join(c.itertext())
            break
    out = {"id": nid, "title": clean_node_title(title, "中心主题" if depth == 0 else "分支主题"), "children": []}
    if depth < MAX_DEPTH:
        for ch in list(el):
            if _local(ch.tag) != "children":
                continue
            for topics in list(ch):
                if _local(topics.tag) != "topics" or (topics.get("type") or "attached") != "attached":
                    continue
                for tp in list(topics):
                    if _local(tp.tag) == "topic":
                        c = _parse_xml_topic(tp, depth + 1, state)
                        if c:
                            out["children"].append(c)
    link = clean_mind_link(el.get(_XLINK_HREF))
    if link:
        out["link"] = link
    for ch in list(el):
        if _local(ch.tag) == "notes":
            txt = ""
            for sub in ch.iter():
                if _local(sub.tag) == "plain":
                    txt = "".join(sub.itertext())
                    break
            note = clean_mind_note(txt)
            if note:
                out["note"] = note
            break
    return out


def _parse_old_xml(content_xml):
    try:
        root_el = ET.fromstring(content_xml)
    except ET.ParseError as e:
        raise ValueError("content.xml 不是合法 XML：" + str(e)[:60])
    sheet = None
    for c in list(root_el):
        if _local(c.tag) == "sheet":
            sheet = c
            break
    if sheet is None:
        raise ValueError("content.xml 缺少画布（sheet）")
    topic = None
    for c in list(sheet):
        if _local(c.tag) == "topic":
            topic = c
            break
    if topic is None:
        raise ValueError("content.xml 缺少根主题（topic）")
    state = {"used": set(), "count": 0}
    root = _parse_xml_topic(topic, 0, state)
    if not root:
        raise ValueError("content.xml 根主题为空")
    return {"title": root["title"], "layout": layout_from_structure(topic.get("structure-class")), "theme": "default",
            "root": root}


def _apply_ext(root, ext):
    """把 metadata.json 的 guxuMind.ext（按节点 id）合回已解析的树：附加信息往返保真。"""
    if not isinstance(ext, dict):
        return

    def walk(n):
        e = ext.get(n.get("id"))
        if isinstance(e, dict):
            link = clean_mind_link(e.get("link"))
            if link:
                n["link"] = link
            note = clean_mind_note(e.get("note"))
            if note:
                n["note"] = note
            markers = sanitize_mind_markers(e.get("markers"))
            if markers:
                n["markers"] = markers
            style = sanitize_mind_style(e.get("style"))
            if style:
                n["style"] = style
        for c in (n.get("children") or []):
            walk(c)
        if isinstance(e, dict):
            summaries = sanitize_mind_summaries(e.get("summaries"), len(n.get("children") or []))
            if summaries:
                n["summaries"] = summaries

    walk(root)


def parse_mind_xmind_bytes(data, fallback_title="未命名思维导图"):
    """读取 .xmind → 内部模型；优先 XMind 2020+（content.json），其次 XMind 8（content.xml）。"""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("不是有效的 .xmind 文件（ZIP 结构损坏）")
    with zf:
        names = set(zf.namelist())
        errs = []
        theme = "default"
        ext = None

        def read_text(name):
            info = zf.getinfo(name)
            if info.file_size > MAX_XMIND_ENTRY_BYTES:
                raise ValueError(f"{name} 解压后超过 8MiB 上限")
            # 声明的 file_size 可能被伪造；限量读取，不能 zf.read(name) 全量展开。
            with zf.open(info) as member:
                raw = member.read(MAX_XMIND_ENTRY_BYTES + 1)
            if len(raw) > MAX_XMIND_ENTRY_BYTES:
                raise ValueError(f"{name} 解压后超过 8MiB 上限")
            return raw.decode("utf-8-sig", "replace")

        if "metadata.json" in names:
            try:
                md = json.loads(read_text("metadata.json"))
                if isinstance(md, dict) and md.get("guxuTheme") in THEMES:
                    theme = md["guxuTheme"]
                gm = md.get("guxuMind") if isinstance(md, dict) else None
                if isinstance(gm, dict) and isinstance(gm.get("ext"), dict):
                    ext = gm["ext"]
            except Exception:  # noqa: BLE001
                pass
        if "content.json" in names:
            try:
                raw = read_text("content.json")
                model = _parse_zen(raw)
                model["theme"] = theme
                _apply_ext(model["root"], ext)
                return model
            except Exception as e:  # noqa: BLE001 —— 单套内容失败时尝试另一套
                errs.append("content.json：" + str(e)[:80])
        if "content.xml" in names:
            try:
                raw = read_text("content.xml")
                model = _parse_old_xml(raw)
                model["theme"] = theme
                _apply_ext(model["root"], ext)
                return model
            except Exception as e:  # noqa: BLE001
                errs.append("content.xml：" + str(e)[:80])
        if not errs:
            raise ValueError("ZIP 里没有 content.json 或 content.xml，不像是 XMind 文件")
        raise ValueError("；".join(errs)[:160])


# ---------------- 预览文字（办公块卡片摘要用） ----------------
def mind_preview_md(model, filename="", limit=18):
    """正文预览（Markdown 片段）：根主题 + 缩进的分支，最多 limit 行。"""
    m = model if isinstance(model, dict) else {}
    root = m.get("root") if isinstance(m.get("root"), dict) else {}
    lines = ["# " + str(root.get("title") or m.get("title") or "思维导图")]

    def walk(node, depth):
        for ch in (node.get("children") or []):
            if len(lines) > limit:
                return
            lines.append("  " * depth + "· " + str(ch.get("title") or ""))
            walk(ch, depth + 1)

    walk(root, 0)
    if len(lines) > limit + 1:
        lines = lines[:limit + 1] + ["…"]
    return "\n".join(lines)
