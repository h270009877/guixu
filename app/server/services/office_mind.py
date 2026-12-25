# -*- coding: utf-8 -*-
"""思维导图（.xmind）模型读写（v0.12.0）：只用 Python 标准库（zipfile / json / xml.etree），零新增依赖。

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
        {"id": "n_yyy", "title": "分支主题 1", "children": []}
    ]}
  }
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
_TAG_RE = re.compile(r"<[^>]{0,400}>")
_WS_RE = re.compile(r"\s+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,48}$")
_NS_CONTENT = "urn:xmind:xmap:xmlns:content:2.0"


def clean_node_title(v, default="分支主题"):
    """节点文字：去 HTML 标签、反转义实体、空白折叠为单空格、去控制字符，限 200 字。"""
    s = "" if v is None else str(v)
    s = _TAG_RE.sub("", s)
    s = html.unescape(s)
    s = _CTRL_RE.sub("", s)
    s = _WS_RE.sub(" ", s).strip()
    if not s:
        s = default
    return clip_text(s, MAX_NODE_TITLE).strip() or default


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
    """校验并规范化前端提交的模型：限制节点数 / 层级 / 文字长度，补全 / 去重节点 ID。"""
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
        return out

    root = walk(root_in, 0)
    if not root:
        root = {"id": new_id("n"), "title": clean_node_title(title, "中心主题"), "children": []}
    return {"title": root["title"], "layout": layout, "theme": theme, "root": root}


# ---------------- 构建 .xmind ----------------
def _xmind_topic_zen(node):
    """XMind 2020+（content.json）的节点结构。"""
    t = {"id": node["id"], "class": "topic", "title": node.get("title") or ""}
    kids = node.get("children") or []
    if kids:
        t["children"] = {"attached": [_xmind_topic_zen(c) for c in kids]}
    return t


def _xml_topic(node, ts, structure, is_root=False):
    """XMind 8（content.xml）的 <topic> 片段。"""
    q = {chr(34): "&quot;"}
    attrs = f'id="{_xml_escape(str(node["id"]), q)}" timestamp="{ts}"'
    if is_root:
        attrs += ' structure-class="' + _xml_escape(structure, q) + '"'
    out = [f"<topic {attrs}><title>{_xml_escape(node.get('title') or '')}</title>"]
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
    metadata_json = json.dumps({"modifier": "", "dataStructureVersion": "2",
                                "creator": {"name": "归墟 GUXU", "version": "0.12.0"},
                                "layoutEngineVersion": "3", "activeSheetId": sheet_id,
                                # 归墟自定义字段（XMind 忽略未知字段）：让归墟画布配色在「保存→重开」后保持
                                "guxuTheme": m["theme"]},
                               ensure_ascii=False, separators=(",", ":"))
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
                '<Creator><Name>归墟 GUXU</Name><Version>0.12.0</Version></Creator>'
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
        if "metadata.json" in names:
            try:
                md = json.loads(zf.read("metadata.json").decode("utf-8-sig", "replace"))
                if isinstance(md, dict) and md.get("guxuTheme") in THEMES:
                    theme = md["guxuTheme"]
            except Exception:  # noqa: BLE001
                pass
        if "content.json" in names:
            try:
                raw = zf.read("content.json").decode("utf-8-sig", "replace")
                model = _parse_zen(raw)
                model["theme"] = theme
                return model
            except Exception as e:  # noqa: BLE001 —— 单套内容失败时尝试另一套
                errs.append("content.json：" + str(e)[:80])
        if "content.xml" in names:
            try:
                raw = zf.read("content.xml").decode("utf-8-sig", "replace")
                model = _parse_old_xml(raw)
                model["theme"] = theme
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
