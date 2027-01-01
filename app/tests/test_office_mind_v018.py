# -*- coding: utf-8 -*-
"""归墟 v0.18.0 · 思维导图节点附加信息 + 正文彩色文本框 集成测试。

覆盖：
  1) 前端静态断言：节点操作条 / 五个属性面板（备注、链接、标记图标、概要、样式）/ Markdown 大纲复制导出 /
     彩色文本框 gx-box（app.js 读渲染、body-edit.js 编辑与保存、app.css 样式）/ 正文插入入口（box / mind）
  2) 后端净化：链接只收 http(s)、备注去控制字符保换行限 4000、标记只收内置 61 键去重限 12、
     样式白名单（hex / transparent / 数值夹取 / shape / 粗细线型 / 文字装饰）、概要 range 越界丢弃、非法 id 补发
  3) .xmind 往返：写标准字段（href / notes / markers / style / summaries）+ metadata.json 的 guxuMind.ext 保真；
     content.xml 的 xlink:href 与 notes/plain；解析后全部附加信息还原
  4) 外部兼容：删掉 metadata.json 只靠 content.json 标准字段也能读回链接 / 备注 / 优先级标记 / 样式；
     删掉 content.json 只靠 content.xml 也能读回链接 / 备注；ext 里的非法值（javascript: 链接等）被丢弃
  5) HTTP 接口：新建思维导图块 → 保存附加信息 → 读回一致 → 磁盘原件检查 → 外部改写后读回
  6) Node 单测：tests/test_mind_outline.js（Markdown 大纲函数）

运行：app/.venv/Scripts/python app/tests/test_office_mind_v018.py
"""
import glob
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import office_mind as OM                 # noqa: E402

PASS, FAIL = [], []



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def rd_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def find_node():
    n = shutil.which("node")
    if n:
        return n
    cands = sorted(glob.glob(os.path.expanduser("~/.workbuddy/binaries/node/versions/*/node.exe")))
    return cands[-1] if cands else ""


def zip_read(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name)


def rewrite_zip(data, replace=None, drop=None):
    replace = replace or {}
    drop = set(drop or [])
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            if n in drop:
                continue
            v = replace.get(n, zin.read(n))
            if isinstance(v, str):
                v = v.encode("utf-8")
            zout.writestr(n, v)
    return buf.getvalue()


def zen_find(topic, nid):
    """在 content.json 的 rootTopic 树里按 id 找节点（含概要子主题）。"""
    if not isinstance(topic, dict):
        return None
    if topic.get("id") == nid:
        return topic
    ch = topic.get("children") or {}
    pool = list(ch.get("attached") or []) + list(ch.get("summary") or [])
    for c in pool:
        hit = zen_find(c, nid)
        if hit is not None:
            return hit
    return None


def node_of(root, title):
    """在归墟内部模型树里按标题找节点。"""
    if root.get("title") == title:
        return root
    for c in root.get("children") or []:
        hit = node_of(c, title)
        if hit is not None:
            return hit
    return None


def main():
    data_dir = tempfile.mkdtemp(prefix="gx_v018_test_")
    core = None
    try:
        # ================= 0) 前端静态断言 =================
        idx = rd_text(os.path.join(WEB, "index.html"))
        ocm = rd_text(os.path.join(WEB, "office-mind.js"))
        ocss = rd_text(os.path.join(WEB, "office.css"))
        appjs = _gx_web_js(WEB)
        appcss = rd_text(os.path.join(WEB, "app.css"))
        bejs = rd_text(os.path.join(WEB, "body-edit.js"))

        check("首页：版本 0.20.0（资源 v=0.20.0），不再残留 v=0.18.0",
              idx.count("0.20.0") >= 10 and "0.18.0" not in idx, idx.count("0.20.0"))
        check("office-mind.js：节点操作条 #mmNodeBar 两行按钮（子/同级/父/编辑/删除 + 备注/链接/标记/概要/样式）+ 计数",
              all(k in ocm for k in ('id="mmNodeBar"'.replace('id="mmNodeBar"', "nbar.id = 'mmNodeBar'"), 'data-ncmd="child"', 'data-ncmd="sibling"',
                                     'data-ncmd="parent"', 'data-ncmd="edit"', 'data-ncmd="del"', 'data-ncmd="note"',
                                     'data-ncmd="link"', 'data-ncmd="marker"', 'data-ncmd="summary"', 'data-ncmd="style"',
                                     "mmNodeCount", "mm-nbar-attr", "syncNodeBar", "positionNodeUI")), "")
        check("office-mind.js：根节点禁用 同级 / 父节点 / 删除；附加信息已存在时按钮带 has 绿点",
              'setDis(\'sibling\', isRoot); setDis(\'parent\', isRoot); setDis(\'del\', isRoot)' in ocm
              and "classList.toggle('has', !!on)" in ocm, "")
        check("office-mind.js：备注面板（#mmNoteIn）→ SET_NODE_NOTE；链接面板（#mmLinkIn）校验 http(s) → SET_NODE_HYPERLINK",
              all(k in ocm for k in ("#mmNoteIn", "SET_NODE_NOTE", "#mmLinkIn", "SET_NODE_HYPERLINK", "LINK_RE",
                                     "链接需以 http:// 或 https:// 开头")), "")
        check("office-mind.js：标记面板从内置 iconList 动态生成（#mmNodePop / data-mk / 同组互斥）→ SET_NODE_ICON",
              all(k in ocm for k in ("markerGroups", "SMM.iconList", "data-mk=", "data-mkg=", "SET_NODE_ICON",
                                     "toggleMarker", "clearMarkers", "mm-mk")), "")
        check("office-mind.js：概要面板（单节点 / Ctrl 多选同级 → range）→ ADD_GENERALIZATION / SET_NODE_DATA 改字与删除",
              all(k in ocm for k in ("summaryTarget", "getIndexInBrothers", "range: [a, b]", "ADD_GENERALIZATION",
                                     "SET_NODE_DATA", "updateSummary", "deleteSummary", "根节点不能加概要")), "")
        check("office-mind.js：样式面板（形状 / 填充+透明 / 文字色 / 边框色粗细线型 / 分支连线 / 粗斜下划线）→ SET_NODE_STYLES / REMOVE_CUSTOM_STYLES",
              all(k in ocm for k in ("openStylePop", "SET_NODE_STYLES", "REMOVE_CUSTOM_STYLES", "mmStShape", "mmStFill",
                                     "mmStColor", "mmStBorder", "mmStBw", "mmStBd", "mmStLine", "mmStLd", "st-fill-none",
                                     "data-tog=", "STYLE_KEYS", "SHAPE_PRESETS", "DASH_PRESETS", "SWATCHES")), "")
        check("office-mind.js：模型互转双向带 link / note / markers / style / summaries（canonToSmm 与 smmToCanon）",
              all(k in ocm for k in ("function canonToSmm", "function smmToCanon", "d.hyperlink = link", "d.note = note",
                                     "d.icon = mks", "d.generalization = n.summaries", "dta.generalization",
                                     "Object.keys(st).length")), "")
        check("office-mind.js：Markdown 大纲 复制 / 导出（outlineMd / mdOutlineText / outline-copy / outline-export）",
              all(k in ocm for k in ("function outlineMd", "function mdOutlineText", 'data-mcmd="outline-copy"',
                                     'data-mcmd="outline-export"', "复制大纲", "导出大纲", "-大纲.md", "text/markdown")), "")
        check("office-mind.js：只读模式不出现操作条（showNodeBar 判 ro；按钮 disabled 由 ro 控制）",
              "function showNodeBar() {" in ocm and "if (ro || !mm || destroyed) return;" in ocm, "")
        check("office.css：操作条 .mm-nbar / 面板 .mm-npop / 色块 .mm-sw / 图标 .mm-mk / 开关 .mm-tog / 小绿点 ::after",
              all(k in ocss for k in (".mm-nbar{", ".mm-nbar-row", ".mm-nbar-attr", "button.has::after", ".mm-npop{",
                                      ".mm-pop-ta", ".mm-pop-in", ".mm-mk{", ".mm-mk.on", ".mm-sw{", ".mm-sw.on",
                                      ".mm-tog.on", ".mm-pop-scroll")), "")
        check("app.js：彩色文本框读模式渲染（GX_BOX_OPEN_RE / GX_BOX_CLOSE_RE → div.gx-box[data-box-color]）",
              all(k in appjs for k in ("const GX_BOX_OPEN_RE", "const GX_BOX_CLOSE_RE", 'class="gx-box"', "data-box-color=",
                                       "style=\"background-color:' + bg + '\"")), "")
        check("body-edit.js：彩色文本框编辑（插入容器 / 浮条换色 / 删除 / 存回注释行）",
              all(k in bejs for k in ("key: 'box'", "彩色文本框", "const BOX_COLORS", "function insertBox", "function applyBoxColor",
                                      "function deleteBox", "beBoxBar", "box-bar", "data-bbox-c=", 'data-bbox="add"',
                                      'data-bbox="del"', "<!--gx-box ", "<!--/gx-box-->")), "")
        check("body-edit.js：插入中心新增思维导图，优先原位创建并保留 ctx.onInsert('mind') 回退；彩色文本框仍走同一命令",
              "key: 'mind'" in bejs and "officeKind: 'mind'" in bejs and "inst.ctx.onInsert(kind)" in bejs
              and "else if (key === 'box') { insertBox(); rememberInsert('box'); }" in bejs, "")
        check("app.css：.gx-box 文本框与 .box-bar 浮条样式",
              all(k in appcss for k in (".gx-box{", ".gx-box:hover", ".gx-box > :first-child", ".box-bar{", ".box-sw{",
                                        ".box-sw.on", ".box-clr")), "")

        # ================= 1) 后端净化 =================
        raw = {
            "title": "根 X", "layout": "orbit", "theme": "neon",
            "root": {"id": "n_root", "title": "根 X", "children": [
                {"id": "n_a", "title": "分支 A", "link": "javascript:alert(1)",
                 "note": "第一行\r\n第二行\x00\x07",
                 "markers": ["priority_1", "priority_1", "progress_3", "expression_99", "hack_1", "priority_10"],
                 "style": {"fillColor": "#fff", "borderColor": "transparent", "color": "red", "borderWidth": 99,
                           "borderDasharray": "5 4", "lineDasharray": "bad", "shape": "star",
                           "fontWeight": "heavy", "fontSize": 99}},
                {"id": "n_b", "title": "分支 B", "link": "https://example.com/a?b=1&c=2",
                 "style": {"lineColor": "#123456", "lineDasharray": "2 3", "lineWidth": -5, "shape": "diamond",
                           "fontWeight": "bold", "fontStyle": "italic", "textDecoration": "underline", "fontSize": 16}},
                {"id": "n_c", "title": "分支 C", "link": "ftp://x.test/a", "note": "   "},
                {"id": "n_d", "title": "分支 D", "link": "https://x.test/" + "a" * 2100,
                 "note": "长" * 4500, "markers": ["sign_%d" % i for i in range(1, 15)]},
            ]},
        }
        sm = OM.sanitize_mind_model(raw, "兜底")
        na = node_of(sm["root"], "分支 A")
        nb = node_of(sm["root"], "分支 B")
        nc = node_of(sm["root"], "分支 C")
        nd = node_of(sm["root"], "分支 D")
        check("净化：非法 layout / theme 兜底为 mindMap / default；标题取根主题",
              sm["layout"] == "mindMap" and sm["theme"] == "default" and sm["title"] == "根 X", (sm.get("layout"), sm.get("theme")))
        check("净化：javascript: 链接被丢弃（无 link 字段）；合法 https 链接保留（含 ? & 查询串）",
              "link" not in na and nb.get("link") == "https://example.com/a?b=1&c=2", nb.get("link"))
        check("净化：ftp:// 链接丢弃；空白备注丢弃（不写字段）",
              "link" not in nc and "note" not in nc, nc)
        check("净化：备注保留换行、去控制字符（\\r\\n → \\n）", na.get("note") == "第一行\n第二行", repr(na.get("note")))
        check("净化：标记只收内置键（61 个：priority 1-10 / progress 1-8 / expression 1-20 / sign 1-23），去重且保序",
              na.get("markers") == ["priority_1", "progress_3", "priority_10"], na.get("markers"))
        check("净化：标记上限 12 个", len(nd.get("markers") or []) == 12 and nd["markers"][0] == "sign_1", nd.get("markers"))
        check("净化：超长链接（>2048）丢弃；备注截断到 4000 字",
              "link" not in nd and len(nd.get("note") or "") == 4000, (len(nd.get("link") or ""), len(nd.get("note") or "")))
        check("净化：样式白名单——#fff 展开为 #ffffff、borderColor 允许 transparent；color:red / shape:star / fontWeight:heavy / fontSize:99 丢弃",
              na.get("style") == {"fillColor": "#ffffff", "borderColor": "transparent", "borderWidth": 12,
                                  "borderDasharray": "5 4"}, na.get("style"))
        check("净化：样式白名单——lineDasharray / shape / 粗斜下划线 / fontSize 合法值保留；lineWidth 负值夹到 0",
              nb.get("style") == {"lineColor": "#123456", "lineWidth": 0, "lineDasharray": "2 3", "shape": "diamond",
                                  "fontWeight": "bold", "fontStyle": "italic", "textDecoration": "underline",
                                  "fontSize": 16}, nb.get("style"))

        # 节点 id 去重 / 非法 id 补发
        dup = OM.sanitize_mind_model({"root": {"id": "n_root", "title": "R", "children": [
            {"id": "n_1", "title": "A"}, {"id": "n_1", "title": "B"}, {"id": "bad id!", "title": "C"}]}})
        ids = [c["id"] for c in dup["root"]["children"]]
        check("净化：重复 / 非法节点 id 自动补发，全部唯一且合规",
              dup["root"]["id"] == "n_root" and ids[0] == "n_1" and len(set(ids)) == 3 and all(OM.ID_RE.match(x) for x in ids) and ids.count("n_1") == 1, ids)

        # 概要
        summ = OM.sanitize_mind_model({"root": {"id": "n_root", "title": "R", "children": [
            {"id": "n_p", "title": "P", "summaries": [
                {"id": "g_m1", "title": "概要 <b>一</b>", "range": [0, 2]},
                {"id": "g_m2", "title": "越界概要", "range": [1, 5]},
                {"id": "bad id!", "title": "自身概要"},
                {"id": "g_m1", "title": "重复 id"},
            ], "children": [{"id": "n_p1", "title": "一"}, {"id": "n_p2", "title": "二"}, {"id": "n_p3", "title": "三"}]}]}})
        ns = node_of(summ["root"], "P")["summaries"]
        check("净化：概要——多节点概要 range 合法保留、标题去标签；越界 range 只丢 range 保留概要文字",
              ns[0]["id"] == "g_m1" and ns[0]["title"] == "概要 一" and ns[0].get("range") == [0, 2]
              and ns[1]["title"] == "越界概要" and "range" not in ns[1], ns)
        check("净化：概要——非法 / 重复 id 补发合规 id；无 range 的自身概要保留",
              len(ns) == 4 and len(set(x["id"] for x in ns)) == 4 and all(OM.ID_RE.match(x["id"]) for x in ns)
              and ns[2].get("id") == ns[2].get("id") and "range" not in ns[2] and "range" not in ns[3], [x.get("id") for x in ns])
        old = OM.sanitize_mind_model({"title": "旧导图", "root": {"id": "n_root", "title": "旧导图", "children": [
            {"id": "n_a", "title": "分支", "children": []}]}})
        check("净化：旧模型（只有 id / title / children）不写出任何附加字段，保持兼容",
              set(old["root"]["children"][0].keys()) == {"id", "title", "children"} and "summaries" not in old["root"]
              and "link" not in old["root"], old["root"]["children"][0])

        # ================= 2) .xmind 往返 =================
        rich = {"title": "中心主题", "layout": "logicalStructure", "theme": "amber", "root": {"id": "n_root", "title": "中心主题", "children": [
            {"id": "n_p", "title": "产品线", "children": [
                {"id": "n_p1", "title": "一", "children": []},
                {"id": "n_p2", "title": "二", "children": []},
                {"id": "n_p3", "title": "三", "children": []}],
             "summaries": [{"id": "g_m1", "title": "一二概要", "range": [0, 1]}]},
            {"id": "n_b", "title": "分支二", "link": "https://guxu.test/doc?a=1&b=2", "note": "备注第一行\n备注第二行",
             "markers": ["priority_2", "progress_5", "sign_3"],
             "style": {"fillColor": "#ffcc00", "color": "#112233", "borderColor": "#ff0000", "borderWidth": 2,
                       "borderDasharray": "5 4", "shape": "roundedRectangle", "lineColor": "#123456", "lineDasharray": "2 3",
                       "lineWidth": 2, "fontWeight": "bold", "fontStyle": "italic", "textDecoration": "underline", "fontSize": 16},
             "summaries": [{"id": "g_s2", "title": "自身概要"}]}]}}
        data = OM.build_mind_xmind_bytes(rich, "节点能力验收")
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
        cj = json.loads(zip_read(data, "content.json").decode("utf-8"))
        mdj = json.loads(zip_read(data, "metadata.json").decode("utf-8"))
        cx = zip_read(data, "content.xml").decode("utf-8")
        rt = cj[0]["rootTopic"]
        t_p = zen_find(rt, "n_p")
        t_b = zen_find(rt, "n_b")
        check("构建：.xmind 仍含六件套；布局 structureClass=logic.right；metadata 带 guxuTheme=amber 与 guxuMind.v=1",
              all(n in names for n in ("content.json", "metadata.json", "manifest.json", "content.xml", "meta.xml", "META-INF/manifest.xml"))
              and rt.get("structureClass") == "org.xmind.ui.logic.right" and mdj.get("guxuTheme") == "amber"
              and (mdj.get("guxuMind") or {}).get("v") == 1, rt.get("structureClass"))
        check("content.json：链接 → href；备注 → notes.plain.content（保留换行）",
              t_b.get("href") == "https://guxu.test/doc?a=1&b=2"
              and ((t_b.get("notes") or {}).get("plain") or {}).get("content") == "备注第一行\n备注第二行", t_b.get("notes"))
        check("content.json：标记 → markers（标准只写 priority-2；progress / sign 靠 guxuMind）",
              t_b.get("markers") == [{"markerId": "priority-2"}], t_b.get("markers"))
        props = (t_b.get("style") or {}).get("properties") or {}
        check("content.json：样式 → style.properties（svg:fill / fo:color / border-line-color / border-line-width=2pt / shape-class=roundedRect）",
              props.get("svg:fill") == "#ffcc00" and props.get("fo:color") == "#112233"
              and props.get("border-line-color") == "#ff0000" and props.get("border-line-width") == "2pt"
              and props.get("shape-class") == "org.xmind.topicShape.roundedRect", props)
        sums = t_p.get("summaries") or []
        sm_topics = ((t_p.get("children") or {}).get("summary") or [])
        check("content.json：多节点概要 → summaries[range=(0,1), topicId] + children.summary 主题；自身概要只进 guxuMind",
              len(sums) == 1 and sums[0].get("class") == "summary" and sums[0].get("range") == "(0,1)"
              and sums[0].get("id") == "g_m1" and len(sm_topics) == 1
              and sm_topics[0].get("id") == sums[0].get("topicId") and sm_topics[0].get("title") == "一二概要"
              and "summaries" not in t_b, (sums, sm_topics))
        ext = (mdj.get("guxuMind") or {}).get("ext") or {}
        e_b = ext.get("n_b") or {}
        check("metadata.json：guxuMind.ext 按节点 id 收录全部附加信息（progress / sign 标记、标准外样式、自身概要）",
              e_b.get("markers") == ["priority_2", "progress_5", "sign_3"]
              and (e_b.get("style") or {}).get("lineColor") == "#123456" and (e_b.get("style") or {}).get("lineWidth") == 2
              and (e_b.get("style") or {}).get("fontWeight") == "bold"
              and e_b.get("summaries") == [{"id": "g_s2", "title": "自身概要"}]
              and e_b.get("link") == "https://guxu.test/doc?a=1&b=2" and e_b.get("note") == "备注第一行\n备注第二行", e_b)
        check("content.xml（XMind 8）：xlink:href 与 <notes><plain> 写出，& 已转义为 &amp;",
              'xlink:href="https://guxu.test/doc?a=1&amp;b=2"' in cx
              and "<notes><plain>备注第一行\n备注第二行</plain></notes>" in cx, cx[:200])
        back = OM.parse_mind_xmind_bytes(data)
        b_b = node_of(back["root"], "分支二")
        b_p = node_of(back["root"], "产品线")
        check("往返：标题 / 布局 / 配色 / 树结构还原",
              back["title"] == "中心主题" and back["layout"] == "logicalStructure" and back["theme"] == "amber"
              and [c["title"] for c in b_p["children"]] == ["一", "二", "三"], (back["title"], back["layout"], back["theme"]))
        want_style = {"fillColor": "#ffcc00", "color": "#112233", "borderColor": "#ff0000", "borderWidth": 2,
                      "borderDasharray": "5 4", "shape": "roundedRectangle", "lineColor": "#123456",
                      "lineDasharray": "2 3", "lineWidth": 2, "fontWeight": "bold", "fontStyle": "italic",
                      "textDecoration": "underline", "fontSize": 16}
        check("往返：链接 / 备注 / 三种标记 / 全部样式字段 / 自身概要 原样读回",
              b_b.get("link") == "https://guxu.test/doc?a=1&b=2" and b_b.get("note") == "备注第一行\n备注第二行"
              and b_b.get("markers") == ["priority_2", "progress_5", "sign_3"] and b_b.get("style") == want_style
              and b_b.get("summaries") == [{"id": "g_s2", "title": "自身概要"}], (b_b.get("style"), b_b.get("summaries")))
        check("往返：多节点概要（range 0,1）读回",
              b_p.get("summaries") == [{"id": "g_m1", "title": "一二概要", "range": [0, 1]}], b_p.get("summaries"))

        # ---- 外部兼容：只有 content.json 标准字段（无 metadata.json） ----
        bare = rewrite_zip(data, drop=["metadata.json"])
        back2 = OM.parse_mind_xmind_bytes(bare)
        c_b = node_of(back2["root"], "分支二")
        check("外部兼容（无 metadata.json）：href / notes / priority 标记 / 标准样式仍能读回；依赖 ext 的字段缺省",
              c_b.get("link") == "https://guxu.test/doc?a=1&b=2" and c_b.get("note") == "备注第一行\n备注第二行"
              and c_b.get("markers") == ["priority_2"]
              and c_b.get("style") == {"fillColor": "#ffcc00", "color": "#112233", "borderColor": "#ff0000",
                                       "borderWidth": 2, "shape": "roundedRectangle"}
              and "summaries" not in c_b and back2["theme"] == "default", (c_b.get("style"), c_b.get("markers")))

        # ---- 外部兼容：只有 content.xml（XMind 8） ----
        xmlonly = rewrite_zip(data, drop=["content.json", "metadata.json"])
        back3 = OM.parse_mind_xmind_bytes(xmlonly)
        x_b = node_of(back3["root"], "分支二")
        check("外部兼容（仅 content.xml）：xlink:href 链接与 notes/plain 备注能读回，布局由 structure-class 还原",
              x_b.get("link") == "https://guxu.test/doc?a=1&b=2" and x_b.get("note") == "备注第一行\n备注第二行"
              and back3["layout"] == "logicalStructure" and x_b.get("markers") is None, (x_b.get("link"), x_b.get("note"), back3["layout"]))

        # ---- ext 里的非法值必须被丢弃 ----
        cj2 = json.loads(zip_read(data, "content.json").decode("utf-8"))
        t2 = zen_find(cj2[0]["rootTopic"], "n_b")
        for k in ("href", "notes", "markers", "style", "summaries"):
            t2.pop(k, None)
        evil_meta = json.dumps({"creator": {"name": "external"}, "guxuMind": {"v": 1, "ext": {"n_b": {
            "link": "javascript:alert(1)", "note": "   ", "markers": ["evil_1", "priority_2", "priority_2"],
            "style": {"shape": "star", "fillColor": "red", "borderWidth": 99},
            "summaries": [{"title": "坏概要", "range": [0, 9]}, {"title": "自身"}]}}}}, ensure_ascii=False)
        evil = rewrite_zip(data, replace={"content.json": json.dumps(cj2, ensure_ascii=False), "metadata.json": evil_meta})
        back4 = OM.parse_mind_xmind_bytes(evil)
        v_b = node_of(back4["root"], "分支二")
        check("外部改写：ext 里的 javascript: 链接 / 空白备注 / 未知标记 / 颜色名 / 非法 shape 被丢弃，borderWidth 夹到 12",
              "link" not in v_b and "note" not in v_b and v_b.get("markers") == ["priority_2"]
              and v_b.get("style") == {"borderWidth": 12}, (v_b.get("link"), v_b.get("markers"), v_b.get("style")))
        check("外部改写：ext 里的越界 range 只丢 range、无 range 的自身概要保留且补发合规 id",
              len(v_b.get("summaries") or []) == 2 and v_b["summaries"][0]["title"] == "坏概要" and "range" not in v_b["summaries"][0]
              and v_b["summaries"][1]["title"] == "自身" and all(OM.ID_RE.match(x["id"]) for x in v_b["summaries"]), v_b.get("summaries"))
        # ================= 3) HTTP 接口往返 =================
        core = Core(data_dir)
        lib_id = core.create_library("导图附加信息测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        r = c.post("/api/v1/items", json={"title": "节点能力", "body": "## 说明\n\n正文。", "topic": "通用", "category": "项目资料"})
        doc_id = ((r.json() or {}).get("item") or {}).get("id", "")
        r2 = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "mind", "title": "节点能力验收"})
        mb = ((r2.json() or {}).get("block") or {})
        bid = mb.get("id", "")
        check("HTTP：新建思维导图块 201", r2.status_code == 201 and bool(bid) and bool(doc_id), (r2.status_code, r2.text[:160]))
        d0 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        put = {"title": "节点能力验收", "layout": "mindMap", "theme": "amber", "root": {"id": "n_root", "title": "节点能力验收", "children": [
            {"id": "n_a", "title": "分支一", "link": "https://guxu.test/a?x=1&y=2", "note": "第一行\n第二行",
             "markers": ["priority_2", "progress_5", "sign_3"],
             "style": {"fillColor": "#FFCC00", "color": "#112233", "borderColor": "#FF0000", "borderWidth": 2,
                       "shape": "roundedRectangle", "lineColor": "#123456", "fontWeight": "bold", "fontStyle": "italic",
                       "textDecoration": "underline", "fontSize": 16},
             "children": [{"id": "n_a1", "title": "子一", "children": []}, {"id": "n_a2", "title": "子二", "children": []},
                          {"id": "n_a3", "title": "子三", "children": []}],
             "summaries": [{"id": "g_m1", "title": "子一子二概要", "range": [0, 1]}]},
            {"id": "n_b", "title": "分支二", "markers": ["expression_3"],
             "style": {"shape": "diamond", "textDecoration": "line-through"},
             "summaries": [{"id": "g_s2", "title": "自身概要"}]}]}}
        r3 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}",
                   json={"model": put, "expected_version": d0.get("version"), "file_sig": d0.get("file_sig")})
        d1 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        m1 = d1.get("model") or {}
        h_a = node_of(m1.get("root") or {}, "分支一")
        h_b = node_of(m1.get("root") or {}, "分支二")
        check("HTTP：PUT 保存附加信息 200，GET 读回主题 / 配色 / 链接 / 备注 / 标记",
              r3.status_code == 200 and d1.get("version", 0) > d0.get("version", 0) and m1.get("theme") == "amber"
              and h_a.get("link") == "https://guxu.test/a?x=1&y=2" and h_a.get("note") == "第一行\n第二行"
              and h_a.get("markers") == ["priority_2", "progress_5", "sign_3"]
              and h_b.get("markers") == ["expression_3"], (r3.status_code, r3.text[:160], h_a.get("markers")))
        check("HTTP：读回样式（颜色转小写）与概要（多节点 range / 自身无 range）",
              h_a.get("style") == {"fillColor": "#ffcc00", "color": "#112233", "borderColor": "#ff0000", "borderWidth": 2,
                                   "shape": "roundedRectangle", "lineColor": "#123456", "fontWeight": "bold",
                                   "fontStyle": "italic", "textDecoration": "underline", "fontSize": 16}
              and h_b.get("style") == {"shape": "diamond", "textDecoration": "line-through"}
              and h_a.get("summaries") == [{"id": "g_m1", "title": "子一子二概要", "range": [0, 1]}]
              and h_b.get("summaries") == [{"id": "g_s2", "title": "自身概要"}], (h_a.get("style"), h_a.get("summaries")))
        folder = core._path_of(doc_id)
        fpath = os.path.join(folder, "附件", mb.get("filename", ""))
        raw_bytes = open(fpath, "rb").read() if os.path.isfile(fpath) else b""
        cj = json.loads(zip_read(raw_bytes, "content.json").decode("utf-8")) if raw_bytes else []
        mdj = json.loads(zip_read(raw_bytes, "metadata.json").decode("utf-8")) if raw_bytes else {}
        rt = (cj[0] or {}).get("rootTopic", {}) if cj else {}
        z_a = zen_find(rt, "n_a")
        check("HTTP：磁盘原件 content.json 写出 href / notes / markers / style / summaries",
              bool(raw_bytes) and z_a is not None and z_a.get("href") == "https://guxu.test/a?x=1&y=2"
              and ((z_a.get("notes") or {}).get("plain") or {}).get("content") == "第一行\n第二行"
              and z_a.get("markers") == [{"markerId": "priority-2"}]
              and ((z_a.get("style") or {}).get("properties") or {}).get("svg:fill") == "#ffcc00"
              and len(z_a.get("summaries") or []) == 1, z_a)
        ext_a = ((mdj.get("guxuMind") or {}).get("ext") or {}).get("n_a") or {}
        e_sums = ext_a.get("summaries") or [{}]
        check("HTTP：磁盘原件 metadata.json 的 guxuMind.ext 收录 n_a 的全部标记 / 样式 / 概要",
              ext_a.get("markers") == ["priority_2", "progress_5", "sign_3"]
              and e_sums[0].get("id") == "g_m1" and (ext_a.get("style") or {}).get("lineColor") == "#123456", ext_a)
        cxml = zip_read(raw_bytes, "content.xml").decode("utf-8") if raw_bytes else ""
        check("HTTP：磁盘原件 content.xml 含 xlink:href（& 已转义）与备注 notes/plain",
              'xlink:href="https://guxu.test/a?x=1&amp;y=2"' in cxml
              and "<notes><plain>第一行\n第二行</plain></notes>" in cxml, cxml[:160])

        evil_put = {"title": "节点能力验收", "root": {"id": "n_root", "title": "节点能力验收", "children": [
            {"id": "n_x", "title": "坏数据", "link": "javascript:alert(1)", "note": "长" * 5000,
             "markers": ["evil_1"], "style": {"shape": "star"}, "children": []}]}}
        r4 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}",
                   json={"model": evil_put, "expected_version": d1.get("version"), "file_sig": d1.get("file_sig")})
        d2 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        h_x = node_of((d2.get("model") or {}).get("root") or {}, "坏数据")
        check("HTTP：恶意 / 超限负载（javascript: 链接、5000 字备注、未知标记、非法 shape）被清洗后保存",
              r4.status_code == 200 and "link" not in h_x and len(h_x.get("note") or "") == 4000
              and "markers" not in h_x and "style" not in h_x, (r4.status_code, r4.text[:160], h_x.get("style")))
        # ================= 4) Node 单测：Markdown 大纲 =================
        node = find_node()
        if node:
            p = subprocess.run([node, os.path.join(HERE, "test_mind_outline.js")], capture_output=True, text=True, timeout=60)
            last = (p.stdout.strip().splitlines() or [""])[-1]
            check("Node 单测 test_mind_outline.js（Markdown 大纲 10 项全过）",
                  p.returncode == 0 and last == "PASS=10 FAIL=0", (p.returncode, last, p.stderr[:200]))
        else:
            check("Node 单测 test_mind_outline.js（未找到 node）", False, "node not found")

        total = len(PASS) + len(FAIL)
        print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
        if FAIL:
            print("失败项：" + "；".join(FAIL))
            sys.exit(1)
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
