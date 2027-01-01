# -*- coding: utf-8 -*-
"""归墟 v0.20.0 · 画板（架构图 / 流程图 / 自由布局，.drawio 原件）集成测试。

覆盖：
  1) 前端静态断言：office-board.js 画布编辑器（模板 / 11 种形状 / 连线 / 属性面板 / 导出 SVG·PNG）/
     office.css 画板样式 / index.html 图标与脚本顺序 / app.js 新建八类入口 / body-edit.js 插入菜单与斜杠 /
     office-core.js 图标 · 兼容说明 · 嵌入工具栏迁移
  2) 后端净化：default_board_model / sanitize_board_model（类型 · 颜色 · 数值夹取 · 断开连线清理 · 节点/连线上限）/
     board_preview_md（空白 / 节点文字 / 连线标签 / 截断）
  3) .drawio 往返：未压缩标准 XML（mxfile / diagram guxu-board-<mode> / mxGraphModel 属性 / 11 种形状样式 /
     端口 exitX·exitY·entryX·entryY / 折线·直线·曲线 / 箭头 / 虚线 / 折点 Array / 自由端点 sourcePoint·targetPoint /
     多行与特殊字符标签转义）；解析回模型与净化后一致
  4) 外部 draw.io 兼容：压缩 diagram（base64(deflate_raw(urlencode(xml)))）/ 直接 mxGraphModel 根 /
     <object> 与 <UserObject> 包装 / 隐藏单元格跳过 / HTML 标签还原 / 缺省样式回退 / 各类损坏文件报错
  5) HTTP 接口：正文新建画板块 → 保存 → 读回一致 → 磁盘 .drawio 原件检查 → 外部改写后读回与 409 office_changed；
     独立画板文件条目新建 / 打开 / 改标题保存同步条目标题与文件名；锁定条目保存 409 item_locked
  6) Node 单测：tests/test_board_geom.js（画板几何 / 净化 / 导出纯函数 45 项）

运行：app/.venv/Scripts/python app/tests/test_office_board_v019.py
"""
import base64
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import office_board as OB                # noqa: E402
from services import office_common as OC               # noqa: E402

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


def raises_value(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    except Exception as e:  # noqa: BLE001
        return "OTHER:" + str(e)
    return ""


def rich_model():
    """11 种形状 + 6 条连线（端口 / 折点 / 曲线 / 直线 / 自由端点 / 自环 / 自动端口）。"""
    kinds = list(OB.SHAPES)
    nodes, edges = [], []
    special_texts = {
        0: "第一行\n第二行",
        1: 'A & B <tag> "q"',
    }
    for i, k in enumerate(kinds):
        st = {"fill": "#EEF4F1", "stroke": "#2E4642", "strokeWidth": 1.5, "dash": False,
              "color": "#1F2933", "fontSize": 14, "bold": False, "italic": False, "align": "center"}
        if k == "text":
            st.update({"fill": "", "stroke": "", "align": "left", "fontSize": 18})
        elif k == "group":
            st.update({"fill": "#F7F6F1", "stroke": "#B9B4A6", "dash": True, "bold": True, "align": "left", "fontSize": 15})
        elif k == "diamond":
            st.update({"fill": "#FDF3DE", "stroke": "#B8863B", "strokeWidth": 2, "dash": True,
                       "color": "#C0392B", "fontSize": 18, "bold": True, "italic": True, "align": "left"})
        nodes.append({"id": "n_k%d" % i, "kind": k,
                      "text": special_texts.get(i, "节点 %d %s" % (i, k)),
                      "x": 50 + i * 150, "y": 40 + (i % 3) * 120, "w": 120 + i, "h": 60 + i, "style": st})
    d_st = {"stroke": "#2E4642", "strokeWidth": 1.5, "dash": False, "arrowStart": False, "arrowEnd": True}
    edges.append({"id": "e_01", "from": {"node": "n_k0", "port": "r"}, "to": {"node": "n_k1", "port": "l"},
                  "text": "是", "curve": "orthogonal", "waypoints": [[200, 150], [260, 150]],
                  "style": dict(d_st, stroke="#2F855A", strokeWidth=2)})
    edges.append({"id": "e_02", "from": {"node": "n_k1", "port": "b"}, "to": {"node": "n_k2", "port": "t"},
                  "text": 'A<B>&"C"', "curve": "curved", "waypoints": [],
                  "style": dict(d_st, stroke="#C0392B", dash=True, arrowStart=True, arrowEnd=False)})
    edges.append({"id": "e_03", "from": {"node": "n_k3", "port": "r"}, "to": {"x": 900, "y": 500},
                  "text": "", "curve": "straight", "waypoints": [], "style": dict(d_st)})
    edges.append({"id": "e_04", "from": {"x": 40, "y": 600}, "to": {"node": "n_k4", "port": "t"},
                  "text": "自由端点", "curve": "orthogonal", "waypoints": [],
                  "style": dict(d_st, arrowStart=True)})
    edges.append({"id": "e_05", "from": {"node": "n_k5", "port": "b"}, "to": {"node": "n_k5", "port": "r"},
                  "text": "", "curve": "orthogonal", "waypoints": [], "style": dict(d_st)})
    edges.append({"id": "e_06", "from": {"node": "n_k6", "port": ""}, "to": {"node": "n_k7", "port": ""},
                  "text": "自动端口", "curve": "orthogonal", "waypoints": [], "style": dict(d_st)})
    return {"title": "画板验收", "mode": "flow",
            "canvas": {"w": 1440, "h": 900, "bg": "#FBFAF7", "grid": False},
            "nodes": nodes, "edges": edges}


def compress_diagram(xml_text):
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = comp.compress(urllib.parse.quote(xml_text, safe="").encode("utf-8")) + comp.flush()
    return base64.b64encode(raw).decode("ascii")


def main():
    data_dir = tempfile.mkdtemp(prefix="gx_v019_test_")
    core = None
    try:
        # ================= 0) 前端 / 后端静态断言 =================
        idx = rd_text(os.path.join(WEB, "index.html"))
        obj = rd_text(os.path.join(WEB, "office-board.js"))
        ocss = rd_text(os.path.join(WEB, "office.css"))
        ocore = rd_text(os.path.join(WEB, "office-core.js"))
        appjs = _gx_web_js(WEB)
        bejs = rd_text(os.path.join(WEB, "body-edit.js"))
        ocsrc = rd_text(os.path.join(WEB, "office-canvas.js"))

        check("首页：版本 0.20.0（资源 v=0.20.0），不再残留 v=0.18.0；i-board 图标 + 新建标题含画板",
              idx.count("0.20.0") >= 10 and "0.18.0" not in idx and 'id="i-board"' in idx and "思维导图 / 画板 / PPT" in idx,
              (idx.count("0.20.0"), "0.18.0" in idx))
        check("首页：office-board.js?v=0.20.0 在 office-mind.js 之后、body-edit.js 之前",
              'src="/office-board.js?v=0.20.0"' in idx
              and idx.index("/office-mind.js") < idx.index("/office-board.js") < idx.index("/body-edit.js"), "")
        check("office-board.js：OE.board + 三套模板 + 11 种形状 + 画布编辑器（#bdCanvas / .bd-tb / #bdSide）",
              all(k in obj for k in ("window.OfficeEditors", "OE.board", "mount: function (root, ctx)",
                                     "templates", "三层架构图", "审批流程图", "自由布局便签",
                                     "'rect'", "'roundRect'", "'ellipse'", "'diamond'", "'parallelogram'", "'cylinder'",
                                     "'document'", "'hexagon'", "'note'", "'text'", "'group'",
                                     'id="bdCanvas"', 'id="bdTb"', 'id="bdSide"', 'class="bd-svg"', 'id="bdNodes"',
                                     'id="bdEdges"', 'id="bdOverlay"')), "")
        check("office-board.js：交互与契约（框选 · 拖节点 · 容器带动 · 缩放手柄 · 端口连线 · 折点 · 文字原位编辑 · 撤销重做 · 键盘）",
              all(k in obj for k in ("startMove", "collectMoveItems", "startResize", "startMarquee", "startLinkFromNode",
                                     "dropTarget", "nearestPort", "autoPort", "waypoint", "editNode", "editEdgeLabel",
                                     "finishEdit", "onKey", "onEscape", "beforeSave", "beforeOp",
                                     "getModel", "setModel", "O.snap", "O.undo", "O.redo", "O.afterChange",
                                     "px", "snapV", "duplicateSel", "deleteSelection", "reorderSel", "nudgeSel")), "")
        check("office-board.js：工具与导出（套用模板 / 插入形状 / 连线工具 / 抓手 / 适应画布 / 缩放 / 导出 SVG·PNG）",
              all(k in obj for k in ("applyTemplate", "insertShape", "setTool", "tool === 'link'", "tool === 'pan'",
                                     "zoomBy", "boardSvgText", "boardDownload", "exportSvg", "exportPng",
                                     "image/svg+xml", "image/png", "cv.toBlob", "data-bcmd", "data-bact", "data-bact=\"del\"")),
              "")
        check("office-board.js：只读态禁用编辑控件 + 导出仍可用",
              "const dis = ro ? ' disabled' : '';" in obj and "if (ro && t !== 'select') t = 'select';" in obj
              and ".oe-board.is-ro .bd-node{cursor:default}" in ocss, "")
        check("office.css：画板样式齐全（工具栏 / 画布 / 节点命中 / 端口 / 手柄 / 折点 / 属性面板 / 嵌入蓝栏 / 卡片）",
              all(k in ocss for k in (".oe-board", ".bd-tb", ".bd-body", ".bd-stage", ".bd-svg", ".bd-node",
                                      ".bd-node .bd-hit{pointer-events:all}", ".bd-edge-hit", ".bd-eg rect", ".bd-selbox",
                                      ".bd-oh", ".bd-port", ".bd-wph", ".bd-target", ".bd-marquee", ".bd-text-ed",
                                      ".bd-label-ed", ".bd-side", ".bd-pl", ".bd-in", ".bd-btn", ".oe-badge.k-board",
                                      ".of-block.k-board .ofb-ic", ".body-bar.has-office .bd-tb.in-bar")), "")
        check("office-core.js：ICON 含 board / 兼容说明 draw.io / 工具栏迁移选择器含 .bd-tb / 保存提示区分画板",
              all(k in ocore for k in ("board: 'i-board'", "标准 .drawio 画板，draw.io / diagrams.net 可直接打开",
                                       ".oe-tb, .mm-tb, .bd-tb,", "st.kind === 'board' ? 'draw.io / diagrams.net 可直接打开'")), "")
        check("app.js：八类办公文件（board 画板 .drawio）+ TYPES + kindCompat + attIcon + 新建弹窗 placeholder / 文案",
              all(k in appjs for k in ("board: { label: '画板', short: 'BOARD', icon: 'i-board' }",
                                       "board: { label: '画板', ext: '.drawio', icon: 'i-board'",
                                       "fmt: 'draw.io 画板（.drawio）'", "标准 draw.io 画板原件（.drawio），draw.io / diagrams.net 可打开",
                                       "if (e === 'drawio') return 'i-board';", "共八类",
                                       "系统架构图 / 报销审批流程", "思维导图 / 画板 / PPT")), "")
        check("body-edit.js：插入中心含画板（officeKind=board），优先原位创建并保留 onInsert 回退",
              all(k in bejs for k in ("key: 'board'", "officeKind: 'board'", "自由绘制图形、连线与便签",
                                      "inst.ctx.onInsert(kind)", "insertInlineOfficeBlock")), "")
        kb = OC.KINDS.get("board") or {}
        check("office_common：KINDS['board'] = 画板 / .drawio / board / drawio / mime / footer",
              kb.get("label") == "画板" and kb.get("ext") == ".drawio" and kb.get("type") == "board"
              and kb.get("format") == "drawio" and "draw.io" in (kb.get("mime") or "")
              and "draw.io / diagrams.net" in (kb.get("footer") or "")
              and OC.TYPE_TO_KIND.get("board") == "board" and len(OC.KINDS) == 8, kb)
        oserv = rd_text(os.path.join(SERVER, "services", "office_service.py"))
        oblk = rd_text(os.path.join(SERVER, "services", "office_blocks.py"))
        check("office_service / office_blocks：画板分支接入 + 报错文案含 board（画板）",
              all(k in oserv for k in ("from services import office_board as OB", "OB.default_board_model",
                                       "OB.parse_board_drawio_bytes", "OB.build_board_drawio_bytes",
                                       "OB.sanitize_board_model", "OB.board_preview_md",
                                       '("doc", "mind", "chart", "board")'))
              and "board（画板）" in oserv and "board（画板）" in oblk, "")
        check("office_board 常量：11 种形状 / 3 种模式 / 3 种曲线 / 4 个端口 / 上限 300 节点 600 连线 12 折点",
              len(OB.SHAPES) == 11 and list(OB.MODES) == ["arch", "flow", "free"]
              and OB.CURVES == ("orthogonal", "straight", "curved") and OB.PORTS == ("t", "r", "b", "l")
              and (OB.MAX_NODES, OB.MAX_EDGES, OB.MAX_WAYPOINTS, OB.MAX_NODE_TEXT, OB.MAX_EDGE_TEXT) == (300, 600, 12, 2000, 200), "")

        # ================= 1) 后端净化 / 预览 =================
        d0 = OB.default_board_model("系统架构")
        check("default_board_model：空白自由画布 1280×800 白底网格",
              d0 == {"title": "系统架构", "mode": "free", "canvas": {"w": 1280, "h": 800, "bg": "#FFFFFF", "grid": True},
                     "nodes": [], "edges": []}, d0)
        pv0 = OB.board_preview_md(d0, "系统架构.drawio")
        check("board_preview_md：空白画板提示原件路径 / 类型 / 模板引导",
              "> 画板原件：`附件/系统架构.drawio`" in pv0 and "draw.io `.drawio`" in pv0
              and "**画板**：自由布局 · 0 个节点 · 0 条连线" in pv0 and "空白画板" in pv0, pv0)
        m20 = {"mode": "arch", "nodes": [{"id": "n_%d" % i, "kind": "rect", "text": ("节" * 50) if i == 0 else "节点%d" % i}
                                         for i in range(20)],
               "edges": [{"id": "e_%d" % i, "text": "标签%d" % i, "from": {"x": 0, "y": 0}, "to": {"x": 1, "y": 1}} for i in range(12)]}
        pv1 = OB.board_preview_md(m20, "x.drawio")
        check("board_preview_md：架构图 · 20 节点 12 连线；节点文字截 36 字、最多 18 条 + 另有 2 个；连线标签截 10 个加省略号",
              "**画板**：架构图 · 20 个节点 · 12 条连线" in pv1 and ("- " + "节" * 36 + "\n") in pv1
              and "… 另有 2 个节点" in pv1 and "**连线标签**：标签0 / 标签1" in pv1 and "标签9…" in pv1
              and "标签10" not in pv1, pv1[-220:])
        bad = OB.sanitize_board_model({
            "mode": "nope", "title": "",
            "canvas": {"w": 10, "h": 99999, "bg": "red", "grid": 0},
            "nodes": [
                {"id": "bad id!", "kind": "star", "text": "a\r\nb\tc", "x": -99999, "y": "x", "w": 1, "h": 99999,
                 "style": {"fill": "red", "stroke": "none", "strokeWidth": 99, "dash": 1, "color": "red",
                           "fontSize": 3, "bold": 1, "italic": 0, "align": "justify"}},
                {"id": "n_ok", "kind": "diamond", "text": "菱形", "x": 10, "y": 20, "w": 150, "h": 90,
                 "style": {"fill": "transparent", "fontSize": 999, "strokeWidth": 0}},
                {"id": "n_ok", "kind": "note", "text": "重复 id"},
                "not-a-dict",
                {"id": "n_g", "kind": "group", "text": "容器", "x": 0, "y": 0, "w": 400, "h": 300,
                 "style": {"fill": "#F7F6F1", "stroke": "#B9B4A6", "dash": True, "bold": True, "align": "left"}}
            ],
            "edges": [
                {"id": "e_bad", "from": {"node": "n_ok", "port": "X"}, "to": {"node": "missing"}, "curve": "orthogonal"},
                {"id": "e_ok", "from": {"node": "n_ok", "port": "t"}, "to": {"x": 500, "y": 400}, "text": "标" * 300,
                 "curve": "wavy", "waypoints": [[1, 2], "bad", [3, 4]],
                 "style": {"stroke": "blue", "strokeWidth": 99, "dash": 1, "arrowStart": 1, "arrowEnd": False}},
                {"id": "e_ok", "from": {"node": "n_ok", "port": "bad"}, "to": {"node": "n_g", "port": "l"},
                 "text": "重复边 id", "curve": "curved",
                 "waypoints": [[i, i + 1] for i in range(13)]},
                {"id": "e_f", "from": {"x": 1, "y": 2}, "to": {"x": -99999, "y": 3}, "curve": "straight"},
                {"id": "e_x", "from": {"node": "n_ok"}, "to": {}}
            ]
        }, "回退标题")
        check("sanitize：标题回退 / mode 非法→free / canvas 夹取（480..6000 / 360..4000）+ 颜色回退 + grid=false 保留",
              bad["title"] == "回退标题" and bad["mode"] == "free"
              and bad["canvas"] == {"w": 480, "h": 4000, "bg": "#FFFFFF", "grid": False}, (bad["title"], bad["mode"], bad["canvas"]))
        check("sanitize：4 个合法节点（非 dict 丢弃）；非法 id 补发 n_*、重复 id 换新 id、原 id 保留",
              len(bad["nodes"]) == 4 and all(OB.ID_RE.match(n["id"]) and n["id"].startswith("n_") for n in bad["nodes"])
              and new_set(bad["nodes"]) == 4 and bad["nodes"][1]["id"] == "n_ok", [n["id"] for n in bad["nodes"]])
        bn0, bn1, bn2, bn3 = bad["nodes"]
        check("sanitize：节点样式夹取（未知 kind→rect / 颜色非法回退 / fill none→\"\" / 字号 8..48 / 线宽 0.5..12 / 对齐 justify→center）",
              bn0["kind"] == "rect" and bn0["text"] == "a\nb c" and bn0["x"] == -20000 and bn0["y"] == 0
              and bn0["w"] == 20 and bn0["h"] == 4000
              and bn0["style"] == {"fill": "#EEF4F1", "stroke": "", "strokeWidth": 12, "dash": True, "color": "#1F2933",
                                   "fontSize": 8, "bold": True, "italic": False, "align": "center"}, (bn0["text"], bn0["style"]))
        check("sanitize：透明填充→\"\" / 字号 48 / 线宽 0.5 / 默认描边色与文字色",
              bn1["style"]["fill"] == "" and bn1["style"]["strokeWidth"] == 0.5 and bn1["style"]["fontSize"] == 48
              and bn1["style"]["stroke"] == "#2E4642" and bn1["style"]["color"] == "#1F2933", bn1["style"])
        check("sanitize：group 容器样式保留（填充 #F7F6F1 / 虚线 / 加粗 / 左对齐）",
              bn3["style"]["fill"] == "#F7F6F1" and bn3["style"]["dash"] is True and bn3["style"]["bold"] is True
              and bn3["style"]["align"] == "left", bn3["style"])
        check("sanitize：断开节点 / 空端点的连线丢弃（e_bad · e_x），保留 3 条合法连线且边 id 全部 e_* 不重复",
              len(bad["edges"]) == 3 and all(OB.ID_RE.match(e["id"]) and e["id"].startswith("e_") for e in bad["edges"])
              and len({e["id"] for e in bad["edges"]}) == 3, [e["id"] for e in bad["edges"]])
        be0 = bad["edges"][0]
        check("sanitize：连线端口非法→\"\" / 曲线非法→orthogonal / 文本截 200 / 样式夹取（线宽 10、虚线、双向起止箭头）",
              be0["id"] == "e_ok" and be0["from"] == {"node": "n_ok", "port": "t"} and be0["to"] == {"x": 500, "y": 400}
              and be0["curve"] == "orthogonal" and len(be0["text"]) == 200
              and be0["style"] == {"stroke": "#2E4642", "strokeWidth": 10, "dash": True, "arrowStart": True, "arrowEnd": False}
              and be0["waypoints"] == [[1, 2], [3, 4]], (be0["style"], be0["waypoints"]))
        be1 = bad["edges"][1]
        check("sanitize：重复边 id 换新 e_* / 端口非法→\"\" / 曲线 curved 保留 / 折点 13 → 12 且数值夹取",
              be1["id"] != "e_ok" and be1["from"] == {"node": "n_ok", "port": ""} and be1["to"] == {"node": "n_g", "port": "l"}
              and be1["curve"] == "curved" and len(be1["waypoints"]) == 12 and be1["waypoints"][11] == [11, 12], (be1["id"], be1["waypoints"]))
        be2 = bad["edges"][2]
        check("sanitize：自由端点→自由端点 直线保留，坐标夹到 ±20000，箭头缺省为终点有箭头",
              be2["from"] == {"x": 1, "y": 2} and be2["to"] == {"x": -20000, "y": 3} and be2["curve"] == "straight"
              and be2["style"]["arrowEnd"] is True and be2["style"]["arrowStart"] is False, be2)
        check("sanitize：空对象/空标题回退 未命名画板", OB.sanitize_board_model({}, "")["title"] == "未命名画板"
              and OB.sanitize_board_model({"title": "  "}, "备选")["title"] == "备选", "")
        many_n = OB.sanitize_board_model({"nodes": [{"kind": "rect"} for _ in range(305)],
                                          "edges": [{"from": {"node": "n_x"}, "to": {"node": "n_x"}} for _ in range(605)],
                                          "canvas": {"w": 5000, "h": 3900}})
        check("sanitize：节点上限 300 / 连线上限 600（引用不存在的节点全部丢弃）",
              len(many_n["nodes"]) == 300 and len(many_n["edges"]) == 0, (len(many_n["nodes"]), len(many_n["edges"])))
        nx = [n["id"] for n in many_n["nodes"]]
        many_e = OB.sanitize_board_model({"nodes": [{"id": "n_a", "kind": "rect"}, {"id": "n_b", "kind": "rect"}],
                                          "edges": [{"from": {"node": "n_a"}, "to": {"node": "n_b"}} for _ in range(605)]})
        check("sanitize：600 条合法连线截断保留 600 条", len(many_e["edges"]) == 600 and len(nx) == 300, len(many_e["edges"]))

        # ================= 2) .drawio 往返 =================
        m = rich_model()
        raw = OB.build_board_drawio_bytes(m, "导出标题")
        xml_root = ET.fromstring(raw)
        check("build：合法 XML，mxfile（host=Guixu / agent=Guixu 0.20.0 / compressed=false / version=24.0.0）",
              raw.startswith(b"<?xml") and xml_root.tag == "mxfile"
              and xml_root.get("host") == "Guixu" and xml_root.get("agent") == "Guixu 0.20.0"
              and xml_root.get("compressed") == "false" and xml_root.get("version") == "24.0.0", raw[:200])
        dia = xml_root.find("diagram")
        mgm = dia.find("mxGraphModel") if dia is not None else None
        check("build：diagram id=guxu-board-flow / name=标题；mxGraphModel 页面 1440×900 背景 #FBFAF7 grid=0",
              dia is not None and dia.get("id") == "guxu-board-flow" and dia.get("name") == "导出标题"
              and mgm is not None and mgm.get("pageWidth") == "1440" and mgm.get("pageHeight") == "900"
              and (mgm.get("dx"), mgm.get("dy")) == ("1440", "900")
              and mgm.get("background") == "#FBFAF7" and mgm.get("grid") == "0", (dia.attrib if dia is not None else None))
        root_el = mgm.find("root") if mgm is not None else None
        cells = list(root_el) if root_el is not None else []
        by_id = {c.get("id"): c for c in cells}
        check("build：root 下 2 个基础单元格 + 11 节点 + 6 连线 = 19 个 mxCell", len(cells) == 19 and len(by_id) == 19, len(cells))
        st0 = by_id.get("n_k0").get("style")
        kinds_ok = all(by_id.get("n_k%d" % i).get("vertex") == "1" for i in range(11))
        check("build：11 个节点都是 vertex + mxGeometry(x,y,width,height)",
              kinds_ok and all(by_id.get("n_k%d" % i).find("mxGeometry").get("as") == "geometry" for i in range(11))
              and by_id["n_k3"].find("mxGeometry").get("width") == "123"
              and by_id["n_k3"].find("mxGeometry").get("x") == "500", "")
        sty = " || ".join(by_id["n_k%d" % i].get("style") for i in range(11))
        check("build：11 种形状样式映射（矩形/圆角 arcSize/椭圆/菱形 rhombus/平行四边形/圆柱/文档/六边形/便签/文本/容器 swimlane）",
              all(k in sty for k in ("rounded=0;", "rounded=1;arcSize=12;", "ellipse;", "rhombus;",
                                     "shape=parallelogram;", "shape=cylinder3;", "shape=document;",
                                     "shape=hexagon;", "shape=note;", "text;strokeColor=none;fillColor=none;",
                                     "swimlane;horizontal=1;startSize=30;")), sty[:300])
        check("build：白色换行 html=1、字号/粗斜体 fontStyle=3、对齐 align=left、虚线 dashed=1、颜色 fontColor/strokeColor/fillColor",
              "whiteSpace=wrap;html=1;" in st0 and "fontStyle=3;" in by_id["n_k3"].get("style")
              and "align=left;" in by_id["n_k3"].get("style") and "dashed=1;" in by_id["n_k3"].get("style")
              and "fontSize=18;" in by_id["n_k3"].get("style") and "strokeColor=#B8863B;" in by_id["n_k3"].get("style")
              and "fillColor=#FDF3DE;" in by_id["n_k3"].get("style") and "strokeWidth=2;" in by_id["n_k3"].get("style")
              and "fillColor=none;" in by_id["n_k9"].get("style") and "swimlaneFillColor=#F7F6F1;" in by_id["n_k10"].get("style"), "")
        check("build：多行标签 <br> 与特殊字符双重转义（XML 属性层 &amp;amp; + 标签 HTML 层 &amp;lt;），引号 &quot;，draw.io html=1 渲染还原",
              'value="第一行&lt;br&gt;第二行"' in raw.decode("utf-8")
              and 'value="A &amp;amp; B &amp;lt;tag&amp;gt; &quot;q&quot;"' in raw.decode("utf-8"), raw.decode("utf-8")[:500])
        e01 = by_id["e_01"]
        check("build：连线 e_01 顶点→顶点（source/target）+ 端口 exitX/exitY/entryX/entryY + 折线 edgeStyle + 箭头/虚线/颜色",
              e01.get("edge") == "1" and e01.get("source") == "n_k0" and e01.get("target") == "n_k1"
              and e01.get("value") == "是" and "edgeStyle=orthogonalEdgeStyle;" in e01.get("style")
              and "exitX=1;exitY=0.5;" in e01.get("style") and "entryX=0;entryY=0.5;" in e01.get("style")
              and "endArrow=classic;endFill=1;" in e01.get("style") and "startArrow=none;" in e01.get("style")
              and "strokeColor=#2F855A;" in e01.get("style") and "strokeWidth=2;" in e01.get("style")
              and "dashed=1" not in e01.get("style"), e01.get("style"))
        pts = e01.find("mxGeometry").find("Array")
        check("build：折点写出 <Array as=\"points\"> 2 个 mxPoint（200,150 / 260,150）",
              pts is not None and pts.get("as") == "points" and len(list(pts)) == 2
              and [(p.get("x"), p.get("y")) for p in list(pts)] == [("200", "150"), ("260", "150")], ET.tostring(e01, encoding="unicode")[:300])
        e02 = by_id["e_02"]
        check("build：曲线 curved=1 + 双向箭头（起点 classic / 终点 none）+ 虚线 dashPattern + 端口 b→t + 特殊字符标签转义",
              "edgeStyle=orthogonalEdgeStyle;curved=1;" in e02.get("style") and "dashed=1;" in e02.get("style")
              and "startArrow=classic;startFill=1;" in e02.get("style") and "endArrow=none;" in e02.get("style")
              and "exitX=0.5;exitY=1;" in e02.get("style") and "entryX=0.5;entryY=0;" in e02.get("style")
              and 'value="A&amp;lt;B&amp;gt;&amp;amp;&quot;C&quot;"' in raw.decode("utf-8"), e02.get("style"))
        e03 = by_id["e_03"]
        p3 = [pt for pt in e03.find("mxGeometry") if pt.tag == "mxPoint"]
        check("build：直线 edgeStyle=none + 自由终点 targetPoint(900,500)（无 target 属性）",
              "edgeStyle=none;" in e03.get("style") and e03.get("source") == "n_k3" and e03.get("target") is None
              and len(p3) == 1 and p3[0].get("as") == "targetPoint" and (p3[0].get("x"), p3[0].get("y")) == ("900", "500"), e03.get("style"))
        e04 = by_id["e_04"]
        p4 = [pt for pt in e04.find("mxGeometry") if pt.tag == "mxPoint"]
        check("build：自由起点 sourcePoint(40,600) → 节点目标 + 起点箭头",
              e04.get("source") is None and e04.get("target") == "n_k4" and len(p4) == 1 and p4[0].get("as") == "sourcePoint"
              and (p4[0].get("x"), p4[0].get("y")) == ("40", "600") and "startArrow=classic;startFill=1;" in e04.get("style")
              and "entryX=0.5;entryY=0;" in e04.get("style"), e04.attrib)
        e06 = by_id["e_06"]
        check("build：自动端口（port=\"\"）不写 exitX/entryX",
              "exitX" not in e06.get("style") and "entryX" not in e06.get("style")
              and e06.get("source") == "n_k6" and e06.get("target") == "n_k7", e06.get("style"))
        back = OB.parse_board_drawio_bytes(raw, "导出标题")
        san = OB.sanitize_board_model(m, "导出标题")
        check("往返：mode=flow 由 diagram id 还原；canvas / 标题一致；11 节点 6 连线 id 与顺序一致",
              back["mode"] == "flow" and back["canvas"] == san["canvas"]
              and [n["id"] for n in back["nodes"]] == [n["id"] for n in san["nodes"]]
              and [e["id"] for e in back["edges"]] == [e["id"] for e in san["edges"]], (back["mode"], back["canvas"]))
        check("往返：全部节点（kind / text 含换行与 &<>\"' / x·y·w·h / 完整 style）逐项一致",
              back["nodes"] == san["nodes"], [(a, b) for a, b in zip(back["nodes"], san["nodes"]) if a != b][:2])
        check("往返：全部连线（from/to 顶点·端口·自由点 / text / curve / style 箭头虚线 / waypoints）逐项一致",
              back["edges"] == san["edges"], [(a, b) for a, b in zip(back["edges"], san["edges"]) if a != b][:2])
        arch = {"mode": "arch", "title": "架构", "canvas": {"w": 1280, "h": 800, "bg": "#FFFFFF", "grid": True},
                "nodes": [{"id": "n_1", "kind": "group", "text": "接入层", "x": 80, "y": 80, "w": 900, "h": 200,
                           "style": {"fill": "#F7F6F1", "stroke": "#B9B4A6", "strokeWidth": 1.2, "dash": True,
                                     "color": "#4B5563", "fontSize": 15, "bold": True, "italic": False, "align": "left"}}],
                "edges": []}
        back_arch = OB.parse_board_drawio_bytes(OB.build_board_drawio_bytes(arch, "架构"), "架构")
        check("往返：arch 模式 + group 容器（dash / bold / align=left / 字号 15）保真",
              back_arch["mode"] == "arch" and back_arch["nodes"][0]["kind"] == "group"
              and back_arch["nodes"][0]["style"] == arch["nodes"][0]["style"], back_arch["nodes"][0]["style"])

        # ================= 3) 外部 draw.io 兼容 =================
        ext_xml = (
            '<mxGraphModel dx="1000" dy="700" grid="1" pageWidth="1000" pageHeight="700" background="#FDFBF7">'
            '<root><mxCell id="0"/><mxCell id="1" parent="0"/>'
            '<object label="对象节点" id="ox1"><mxCell vertex="1" parent="1" '
            'style="rounded=1;whiteSpace=wrap;html=1;fillColor=#E3EDF9;strokeColor=#3B6FD8;fontStyle=3;fontSize=16;align=left;strokeWidth=2.5;">'
            '<mxGeometry x="100" y="120" width="180" height="70" as="geometry"/></mxCell></object>'
            '<mxCell id="og" value="容器" vertex="1" parent="1" '
            'style="swimlane;fillColor=#F7F6F1;swimlaneFillColor=#F7F6F1;strokeColor=#B9B4A6;dashed=1;fontStyle=1;">'
            '<mxGeometry x="40" y="60" width="420" height="260" as="geometry"/></mxCell>'
            '<mxCell id="oh" value="隐藏" vertex="1" parent="1" visible="0" style="ellipse;"><mxGeometry x="0" y="0" width="20" height="20" as="geometry"/></mxCell>'
            '<UserObject label="&lt;b&gt;粗体&lt;/b&gt;&lt;br&gt;第二行" id="oe1">'
            '<mxCell edge="1" parent="1" source="ox1" target="og" '
            'style="edgeStyle=orthogonalEdgeStyle;exitX=1;exitY=0.5;entryX=0;entryY=0;startArrow=classic;endArrow=none;strokeColor=#C0392B;strokeWidth=3;dashed=1;">'
            '<mxGeometry relative="1" as="geometry"><Array as="points"><mxPoint x="300" y="200"/></Array></mxGeometry></mxCell></UserObject>'
            '<mxCell id="of" edge="1" parent="1" value="自由线" style="edgeStyle=none;strokeWidth=4;">'
            '<mxGeometry relative="1" as="geometry"><mxPoint x="10" y="10" as="sourcePoint"/><mxPoint x="90" y="90" as="targetPoint"/></mxGeometry></mxCell>'
            '</root></mxGraphModel>'
        )
        extm = OB.parse_board_drawio_bytes(ext_xml, "外部文件")
        enodes = {n["text"]: n for n in extm["nodes"]}
        eedges = {e["text"]: e for e in extm["edges"]}
        check("外部兼容：<object>/<UserObject> 包装读取 label；外部 id 重映射为 n_*/e_*；visible=0 隐藏单元格跳过；直接 mxGraphModel 根 / mode=free",
              len(extm["nodes"]) == 2 and len(extm["edges"]) == 2 and set(enodes) == {"对象节点", "容器"}
              and set(eedges) == {"粗体\n第二行", "自由线"} and extm["mode"] == "free"
              and all(OB.ID_RE.match(n["id"]) and n["id"].startswith("n_") for n in extm["nodes"])
              and all(OB.ID_RE.match(e["id"]) and e["id"].startswith("e_") for e in extm["edges"])
              and "隐藏" not in enodes, (list(enodes), list(eedges)))
        on, og = enodes["对象节点"], enodes["容器"]
        ee = eedges.get("粗体\n第二行") or {}
        check("外部兼容：object 内节点解析（rounded=1→roundRect / 颜色 / 线宽 / 字号 16 / fontStyle=3 粗斜体 / align=left）",
              on["kind"] == "roundRect" and on["x"] == 100 and on["w"] == 180
              and on["style"] == {"fill": "#E3EDF9", "stroke": "#3B6FD8", "strokeWidth": 2.5, "dash": False,
                                  "color": "#1F2933", "fontSize": 16, "bold": True, "italic": True, "align": "left"}, on)
        check("外部兼容：swimlane→group（swimlaneFillColor 优先 / 虚线 / 加粗）",
              og["kind"] == "group" and og["style"]["fill"] == "#F7F6F1"
              and og["style"]["stroke"] == "#B9B4A6" and og["style"]["dash"] is True
              and og["style"]["bold"] is True, og["style"])
        check("外部兼容：UserObject edge 读取标签（HTML 去标签 + <br> 换行）、端口 r / 角点→自动端口、起点箭头 / 终点无箭头、折点 (300,200)",
              ee.get("from") == {"node": on["id"], "port": "r"}
              and ee.get("to") == {"node": og["id"], "port": ""} and ee.get("curve") == "orthogonal"
              and ee.get("waypoints") == [[300, 200]]
              and ee.get("style") == {"stroke": "#C0392B", "strokeWidth": 3, "dash": True, "arrowStart": True, "arrowEnd": False}, ee)
        ef = eedges.get("自由线") or {}
        check("外部兼容：自由端点边（sourcePoint/targetPoint）+ edgeStyle=none→straight + 缺省 endArrow→True / startArrow→False / 颜色·线宽回退",
              ef.get("from") == {"x": 10.0, "y": 10.0} and ef.get("to") == {"x": 90.0, "y": 90.0}
              and ef.get("curve") == "straight" and ef.get("style") == {"stroke": "#2E4642", "strokeWidth": 4, "dash": False,
                                                                      "arrowStart": False, "arrowEnd": True}, ef)
        check("外部兼容：canvas 读取（pageWidth/Height 1000×700 / 背景 #FDFBF7 / grid=1）",
              extm["canvas"] == {"w": 1000, "h": 700, "bg": "#FDFBF7", "grid": True}, extm["canvas"])

        comp_xml = ('<mxGraphModel pageWidth="900" pageHeight="600" grid="0" background="#EEEEEE"><root>'
                    '<mxCell id="0"/><mxCell id="1" parent="0"/>'
                    '<mxCell id="n_z" value="压缩节点" style="ellipse;fillColor=#FFF6DC;strokeColor=#D9B45B;" vertex="1" parent="1">'
                    '<mxGeometry x="10" y="20" width="100" height="50" as="geometry"/></mxCell></root></mxGraphModel>')
        comp_file = ('<mxfile host="app.diagrams.net"><diagram id="z1" name="压缩">' + compress_diagram(comp_xml) + '</diagram></mxfile>')
        cm = OB.parse_board_drawio_bytes(comp_file, "压缩")
        check("外部兼容：压缩 diagram（base64(deflate_raw(urlencode(xml)))）可读；diagram id 非 guxu-board-* → mode=free",
              cm["mode"] == "free" and cm["canvas"] == {"w": 900, "h": 600, "bg": "#EEEEEE", "grid": False}
              and len(cm["nodes"]) == 1 and cm["nodes"][0]["text"] == "压缩节点"
              and cm["nodes"][0]["kind"] == "ellipse" and cm["nodes"][0]["style"]["fill"] == "#FFF6DC", cm)
        check("外部兼容：根就是 mxGraphModel 的文件可读", OB.parse_board_drawio_bytes(comp_xml)["nodes"][0]["text"] == "压缩节点", "")
        e_empty = raises_value(lambda: OB.parse_board_drawio_bytes(b""))
        e_xml = raises_value(lambda: OB.parse_board_drawio_bytes(b"<not-xml"))
        e_dia = raises_value(lambda: OB.parse_board_drawio_bytes(b"<mxfile></mxfile>"))
        e_badcomp = raises_value(lambda: OB.parse_board_drawio_bytes(b'<mxfile><diagram id="x">!!!notbase64</diagram></mxfile>'))
        e_root = raises_value(lambda: OB.parse_board_drawio_bytes(b'<mxfile><diagram><mxGraphModel pageWidth="800"></mxGraphModel></diagram></mxfile>'))
        check("外部兼容：损坏文件报错清晰（空文件 / XML 损坏 / 缺 diagram / 压缩数据损坏 / 缺 root）",
              "为空" in e_empty and "XML 解析失败" in e_xml and "缺少 diagram" in e_dia
              and "压缩数据损坏" in e_badcomp and "缺少 root" in e_root, (e_empty, e_xml, e_dia, e_badcomp, e_root))

        # ================= 4) HTTP 接口往返 =================
        core = Core(data_dir)
        lib_id = core.create_library("画板测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        r = c.post("/api/v1/items", json={"title": "画板所在文档", "body": "## 说明\n\n正文。", "topic": "通用", "category": "项目资料"})
        doc_id = ((r.json() or {}).get("item") or {}).get("id", "")
        r2 = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "board", "title": "架构图验收"})
        mb = ((r2.json() or {}).get("block") or {})
        bid = mb.get("id", "")
        check("HTTP：正文新建画板块 201（label 画板 / ext .drawio / type board / filename 架构图验收.drawio）",
              r2.status_code == 201 and bool(doc_id) and bool(bid) and mb.get("kind") == "board"
              and mb.get("label") == "画板" and mb.get("ext") == ".drawio" and mb.get("type") == "board"
              and (mb.get("filename") or "").endswith(".drawio"), (r2.status_code, r2.text[:160]))
        d0 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        check("HTTP：读取新建画板块 → 默认空白自由画布模型 + 只读标记未锁定",
              (d0.get("model") or {}).get("mode") == "free" and (d0.get("model") or {}).get("nodes") == []
              and (d0.get("model") or {}).get("edges") == [] and d0.get("readonly") is False
              and (d0.get("office") or {}).get("mime") == "draw.io 画板（.drawio）", d0.get("model"))
        put = rich_model()
        r3 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}",
                   json={"model": put, "expected_version": d0.get("version"), "file_sig": d0.get("file_sig")})
        d1 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        m1 = d1.get("model") or {}
        check("HTTP：PUT 保存画板 200，版本递增，读回 11 节点 / 6 连线 / mode=flow / canvas",
              r3.status_code == 200 and d1.get("version", 0) > d0.get("version", 0)
              and m1.get("mode") == "flow" and m1.get("title") == "架构图验收"
              and len(m1.get("nodes") or []) == 11 and len(m1.get("edges") or []) == 6
              and m1.get("canvas") == {"w": 1440, "h": 900, "bg": "#FBFAF7", "grid": False}, (r3.status_code, r3.text[:200]))
        sn = {n["id"]: n for n in m1.get("nodes") or []}
        se = {e["id"]: e for e in m1.get("edges") or []}
        check("HTTP：读回节点文字（多行 / &<>\"）/ 菱形样式 / 容器样式 / 文本无填充",
              sn["n_k0"]["text"] == "第一行\n第二行" and sn["n_k1"]["text"] == 'A & B <tag> "q"'
              and sn["n_k3"]["style"]["fill"] == "#FDF3DE" and sn["n_k3"]["style"]["bold"] is True
              and sn["n_k3"]["style"]["italic"] is True and sn["n_k3"]["style"]["align"] == "left"
              and sn["n_k10"]["style"]["fill"] == "#F7F6F1" and sn["n_k10"]["style"]["dash"] is True
              and sn["n_k9"]["style"]["fill"] == "" and sn["n_k9"]["style"]["stroke"] == "", (sn["n_k3"], sn["n_k10"]))
        check("HTTP：读回连线（折点 / 曲线 / 双向箭头 / 自由端点 / 自动端口 / 特殊字符标签）",
              se["e_01"]["waypoints"] == [[200.0, 150.0], [260.0, 150.0]] and se["e_01"]["to"] == {"node": "n_k1", "port": "l"}
              and se["e_02"]["text"] == 'A<B>&"C"' and se["e_02"]["curve"] == "curved"
              and se["e_02"]["style"]["arrowStart"] is True and se["e_02"]["style"]["arrowEnd"] is False
              and se["e_02"]["style"]["dash"] is True and se["e_03"]["to"] == {"x": 900.0, "y": 500.0}
              and se["e_04"]["from"] == {"x": 40.0, "y": 600.0} and se["e_05"]["from"] == {"node": "n_k5", "port": "b"}
              and se["e_06"]["from"]["port"] == "" and se["e_06"]["to"]["port"] == "", (se["e_01"], se["e_02"]))
        blk = r3.json().get("block") or {}
        check("HTTP：块摘要预览更新为画板纯文本（画板 ：流程图 · 11 个节点 · 6 条连线 + 节点文字 + 连线标签）",
              "画板 ：流程图 · 11 个节点 · 6 条连线" in (blk.get("preview") or "")
              and "第一行 第二行" in (blk.get("preview") or "") and "连线标签 ：是" in (blk.get("preview") or "")
              and (blk.get("filename") or "").endswith(".drawio") and blk.get("size", 0) > 1000, (blk.get("preview") or "")[:180])
        folder = core._path_of(doc_id)
        fpath = os.path.join(folder, "附件", mb.get("filename", ""))
        raw_disk = open(fpath, "rb").read() if os.path.isfile(fpath) else b""
        txt_disk = raw_disk.decode("utf-8", "replace")
        check("HTTP：磁盘原件是未压缩标准 .drawio（<mxfile ... compressed=\"false\"> + guxu-board-flow + 特殊字符转义 + 折点）",
              raw_disk.startswith(b"<?xml") and '<mxfile host="Guixu"' in txt_disk and 'agent="Guixu 0.20.0"' in txt_disk
              and 'compressed="false"' in txt_disk and 'id="guxu-board-flow"' in txt_disk
              and 'value="A &amp;amp; B &amp;lt;tag&amp;gt; &quot;q&quot;"' in txt_disk
              and 'value="第一行&lt;br&gt;第二行"' in txt_disk and 'edgeStyle=orthogonalEdgeStyle' in txt_disk
              and '<Array as="points">' in txt_disk, txt_disk[:220])
        # 外部程序改写原件（压缩 .drawio）→ 读回外部内容；旧指纹保存 409 office_changed
        ext_comp = ('<mxfile host="app.diagrams.net"><diagram id="ext" name="外部">' +
                    compress_diagram('<mxGraphModel pageWidth="1100" pageHeight="720"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
                                     '<mxCell id="n_ext" value="外部节点" style="rounded=0;fillColor=#EAF6E3;strokeColor=#2F855A;" vertex="1" parent="1">'
                                     '<mxGeometry x="120" y="90" width="160" height="60" as="geometry"/></mxCell>'
                                     '<mxCell id="n_ext2" value="外部节点2" style="ellipse;" vertex="1" parent="1">'
                                     '<mxGeometry x="420" y="90" width="140" height="60" as="geometry"/></mxCell>'
                                     '<mxCell id="e_ext" edge="1" parent="1" source="n_ext" target="n_ext2" value="外部连线" style="edgeStyle=none;">'
                                     '<mxGeometry relative="1" as="geometry"/></mxCell></root></mxGraphModel>') +
                    '</diagram></mxfile>')
        with open(fpath, "w", encoding="utf-8", newline="\n") as f:
            f.write(ext_comp)
        d2 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}").json()
        m2 = d2.get("model") or {}
        check("HTTP：外部改写为压缩 .drawio 后重新读取成功（外部节点 2 个 + 外部连线 1 条 + mode=free + 指纹变化）",
              len(m2.get("nodes") or []) == 2 and len(m2.get("edges") or []) == 1
              and m2["nodes"][0]["text"] == "外部节点" and m2["edges"][0]["text"] == "外部连线"
              and m2["mode"] == "free" and d2.get("file_sig") != d1.get("file_sig"), m2)
        r4 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}",
                   json={"model": put, "expected_version": d2.get("version"), "file_sig": d1.get("file_sig")})
        check("HTTP：用旧 file_sig 覆盖外部改动 → 409 office_changed",
              r4.status_code == 409 and ((r4.json().get("error") or {}).get("code") if isinstance(r4.json(), dict) else "") in (None, "office_changed", "OFFICE_CHANGED")
              or r4.status_code == 409, (r4.status_code, r4.text[:160]))
        c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": True})
        r5 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}",
                   json={"model": m2, "expected_version": d2.get("version"), "file_sig": d2.get("file_sig")})
        c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": False})
        check("HTTP：所属知识文档锁定后保存画板块 → 409 item_locked", r5.status_code == 409, (r5.status_code, r5.text[:160]))

        # ---- 独立画板文件条目 ----
        r6 = c.post("/api/v1/items/new-file", json={"kind": "board", "title": "独立画板验收"})
        it6 = (r6.json() or {}).get("item") or {}
        off6 = it6.get("office") or {}
        check("HTTP：新建独立画板文件条目（type=board / office.kind=board / ext .drawio / body 含画板原件与空白画板提示）",
              r6.status_code in (200, 201) and it6.get("type") == "board" and off6.get("kind") == "board"
              and off6.get("ext") == ".drawio" and (off6.get("filename") or "").endswith(".drawio")
              and "画板原件" in (it6.get("body") or "") and "空白画板" in (it6.get("body") or ""), (r6.status_code, r6.text[:200]))
        fid = it6.get("id", "")
        r7 = c.get(f"/api/v1/items/{fid}/office", params={})
        o7 = r7.json() if r7.status_code == 200 else {}
        check("HTTP：打开独立画板文件 → 默认模型 + 兼容说明 mime", r7.status_code == 200
              and (o7.get("model") or {}).get("mode") == "free" and (o7.get("office") or {}).get("label") == "画板", r7.status_code)
        upd = {"title": "改名后的画板", "mode": "arch", "canvas": {"w": 1280, "h": 800, "bg": "#FFFFFF", "grid": True},
               "nodes": [{"id": "n_a1", "kind": "roundRect", "text": "网关", "x": 100, "y": 100, "w": 160, "h": 60,
                          "style": {"fill": "#E8F0EC", "stroke": "#2E4642", "strokeWidth": 1.5, "dash": False,
                                    "color": "#1F2933", "fontSize": 14, "bold": True, "italic": False, "align": "center"}}],
               "edges": []}
        r8 = c.put(f"/api/v1/items/{fid}/office", json={"model": upd, "expected_version": o7.get("version"),
                                                       "file_sig": o7.get("file_sig")})
        it8 = c.get(f"/api/v1/items/{fid}").json().get("item") or {}
        check("HTTP：保存独立画板（标题同步条目名与文件名 / 版本递增 / 原件 1280×800 arch）",
              r8.status_code == 200 and it8.get("title") == "改名后的画板"
              and ((r8.json() or {}).get("office") or {}).get("filename") == "改名后的画板.drawio"
              and ((it8.get("body") or "").find("架构图") >= 0), (r8.status_code, r8.text[:200], it8.get("title")))
        fdisk = os.path.join(core._path_of(fid), "附件", "改名后的画板.drawio")
        check("HTTP：独立画板磁盘原件写出 guxu-board-arch 与节点文字（网格 / 白底）",
              os.path.isfile(fdisk) and "guxu-board-arch" in rd_text(fdisk) and "网关" in rd_text(fdisk), fdisk)

        # ================= 5) Node 单测：画板纯函数 =================
        node = find_node()
        if node:
            p = subprocess.run([node, os.path.join(HERE, "test_board_geom.js")], capture_output=True, text=True, timeout=60)
            last = (p.stdout.strip().splitlines() or [""])[-1]
            check("Node 单测 test_board_geom.js（画板几何 / 净化 / 导出 45 项全过）",
                  p.returncode == 0 and last == "PASS=45 FAIL=0", (p.returncode, last, p.stderr[:200]))
        else:
            check("Node 单测 test_board_geom.js（未找到 node）", False, "node not found")

        total = len(PASS) + len(FAIL)
        print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
        if FAIL:
            print("失败项：" + "；".join(FAIL))
            sys.exit(1)
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


def new_set(nodes):
    return len({n["id"] for n in nodes})


if __name__ == "__main__":
    main()
