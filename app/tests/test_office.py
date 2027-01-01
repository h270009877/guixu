# -*- coding: utf-8 -*-
"""归墟 v0.11.0 · 新建办公文件（五类：文档 / 表格 / 画图 / 数据表 / PPT；v0.12.0 新增图表 / 思维导图，接口测试见 test_office_mind_chart.py）集成测试。

不连接运行中的服务与互联网：临时数据目录 + 测试客户端（TestClient）逐项验证
  1) 新建：doc / sheet / draw / table / ppt 五类 201，附件生成 OOXML 原件，清单 office 指针、事件 office_create、日志；
  2) 打开：GET /items/{id}/office 直接解析附件原件（含 file_sig / version / readonly / office 摘要）；
  3) 保存：PUT /items/{id}/office 重建 OOXML 原件（原子替换）→ 重开模型往返一致：
       doc  标题 / 段落加粗 / 颜色 / 对齐 / 列表 / 引用 / 表格 / 分隔线 / 图片（data URL → 附件/assets）；
       sheet 多工作表 / 样式（字体 颜色 填充 对齐 边框 数字格式）/ 公式 / 日期 / 合并 / 列宽行高 / 冻结；
       table 字段类型（文本 单选 数字 日期）/ 下拉选项 / 隐藏表「归墟字段」/ 视图（筛选 排序 分组 行高）；
       draw  9 种元素（矩形 圆角矩形 椭圆 菱形 文本 直线 箭头 自由画笔 图片）/ 箭头翻转 / 背景色；
       ppt   多页 / 背景 / 备注（含换行）/ 形状文字 / 图片；
  4) 用 python-docx / openpyxl / python-pptx 直接重读生成物，并用它们改写后保存 → 归墟 GET 能读回外部改动（WPS / Office 兼容证据）；
  5) 边界：版本冲突 409 / 外部修改 409 / 锁定 409 + readonly / 回滚（核心更新失败还原原件）/ 损坏 422 / 超大 413 /
       主文件缺失 404 / 非办公条目 400 / 旧条目（无 office 清单）按类型 + 后缀兜底识别 / 复制条目保留 office 指针；
  6) 前端静态断言：七类弹窗关键标识、五份编辑器脚本与样式文件、开源库与许可证记录。

运行：app/.venv/Scripts/python app/tests/test_office.py
"""
import base64
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from PIL import Image                                  # noqa: E402
from docx import Document                              # noqa: E402
from openpyxl import load_workbook                     # noqa: E402
from pptx import Presentation                          # noqa: E402
from pptx.util import Pt                               # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import office_table                      # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def ecode(r):
    try:
        return (r.json().get("error") or {}).get("code")
    except Exception:
        return None


def actions_of(events):
    return [e.get("action") for e in (events or [])]


def znames(data):
    return set(zipfile.ZipFile(io.BytesIO(data)).namelist())


def ztext(data, name):
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode("utf-8", "ignore")


def make_png(w=48, h=28, color=(192, 57, 43)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


PNG = make_png()
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")


def base_el(t, eid, x, y, w, h, **kw):
    d = {"id": eid, "type": t, "x": x, "y": y, "w": w, "h": h, "fill": "none", "stroke": "none", "sw": 1.5,
         "dash": False, "flipH": False, "flipV": False}
    d.update(kw)
    return d


def text_props(**kw):
    d = {"text": "", "color": "#1F2933", "fs": 20, "bold": False, "italic": False, "underline": False,
         "align": "center", "valign": "middle"}
    d.update(kw)
    return d


DOC_MODEL = {
    "title": "季度复盘报告（改）",
    "blocks": [
        {"type": "heading", "level": 1, "html": "一、核心结论"},
        {"type": "paragraph", "html": '本季度 <b>GMV（成交总额）</b> 同比 <span style="color:#C0392B">+32%</span>，<i>重点</i>来自 <u>顺德</u> 家电产业带。<br>第二行'},
        {"type": "paragraph", "html": '<span style="font-weight: bold;">粗体A</span>居中段落 <span style="font-style: italic;">斜体B</span><span style="text-decoration: underline;">下划线C</span><span style="text-decoration: line-through;">删除线D</span>', "align": "center"},
        {"type": "bullet", "html": "要点一：详情页转化率提升"},
        {"type": "numbered", "html": "第一步：拆解卖点"},
        {"type": "numbered", "html": "第二步：重做首屏"},
        {"type": "quote", "html": "把复杂留给自己，把简单留给客户"},
        {"type": "table", "rows": [["月份", "GMV", "同比"], ["1 月", "120 万", "+18%"], ["2 月", "156 万", "+42%"]], "header": True},
        {"type": "divider"},
        {"type": "image", "src": PNG_URL, "width": 320},
        {"type": "heading", "level": 2, "html": "二、下一步动作"},
        {"type": "paragraph", "html": "继续优化详情页转化。", "align": "right"},
    ],
}

SHEET_MODEL = {
    "sheets": [
        {"name": "销售明细", "rows": 20, "cols": 8, "cells": {
            "A1": {"v": "产品", "s": {"b": True, "color": "#FFFFFF", "bg": "#2E4642", "ha": "center", "va": "center"}},
            "B1": {"v": "单价", "s": {"b": True, "bg": "#2E4642", "color": "#FFFFFF", "ha": "center"}},
            "C1": {"v": "数量", "s": {"b": True, "bg": "#2E4642", "color": "#FFFFFF", "ha": "center"}},
            "D1": {"v": "金额", "s": {"b": True, "bg": "#2E4642", "color": "#FFFFFF", "ha": "center"}},
            "E1": {"v": "占比", "s": {"b": True, "bg": "#2E4642", "color": "#FFFFFF", "ha": "center"}},
            "F1": {"v": "日期", "s": {"b": True, "bg": "#2E4642", "color": "#FFFFFF", "ha": "center"}},
            "A2": {"v": "净水器", "s": {"border": True}}, "B2": {"v": 1299.5, "s": {"nf": "currency"}},
            "C2": {"v": 12, "s": {"nf": "integer"}}, "D2": {"v": "=B2*C2", "s": {"nf": "currency"}},
            "E2": {"v": 0.32, "s": {"nf": "percent"}}, "F2": {"v": "2026-12-01", "s": {"nf": "date"}},
            "A3": {"v": "空气炸锅"}, "B3": {"v": 399, "s": {"nf": "currency"}}, "C3": {"v": 20},
            "D3": {"v": "=B3*C3", "s": {"nf": "currency"}},
            "A4": {"v": "合计", "s": {"b": True}}, "C4": {"v": "=SUM(C2:C3)", "s": {"b": True}},
            "D4": {"v": "=SUM(D2:D3)", "s": {"b": True, "nf": "currency"}},
            "A6": {"v": "合并标题：2026 年 12 月销售明细", "s": {"ha": "center", "wrap": True, "bg": "#F3F1EA"}},
        }, "merges": ["A6:B6"], "colWidths": {"A": 140, "B": 96}, "rowHeights": {"1": 30}, "freeze": "A2"},
        {"name": "汇总", "rows": 10, "cols": 4, "cells": {
            "A1": {"v": "汇总表", "s": {"b": True, "fs": 16, "color": "#2E4642"}},
            "A2": {"v": 1}, "A3": {"v": 2}, "A4": {"v": "=SUM(A2:A3)", "s": {"b": True}},
        }, "merges": [], "colWidths": {}, "rowHeights": {}, "freeze": ""},
    ],
    "active": 1,
}

TABLE_MODEL = {
    "name": "客户跟进台账",
    "fields": [
        {"id": "f_name", "name": "客户", "type": "text", "options": []},
        {"id": "f_stage", "name": "阶段", "type": "select", "options": ["初步接触", "方案报价", "已成交", "已流失"]},
        {"id": "f_amt", "name": "预计金额", "type": "number", "options": []},
        {"id": "f_date", "name": "跟进日期", "type": "date", "options": []},
    ],
    "records": [
        {"id": "r_1", "values": {"f_name": "顺德美的", "f_stage": "方案报价", "f_amt": 128000, "f_date": "2026-12-10"}},
        {"id": "r_2", "values": {"f_name": "佛山格兰仕", "f_stage": "已成交", "f_amt": 86000.5, "f_date": "2026-12-12"}},
        {"id": "r_3", "values": {"f_name": "空白记录"}},
        {"id": "r_4", "values": {"f_name": "中山某电器", "f_stage": "初步接触", "f_amt": "45000", "f_date": "2026-12-15"}},
    ],
    "views": [
        {"id": "v_all", "name": "全部", "search": "", "filter": {"field": "", "q": ""},
         "sort": {"field": "", "dir": "asc"}, "group": "", "rowHeight": "normal"},
        {"id": "v_hot", "name": "重点客户", "search": "顺德", "filter": {"field": "f_stage", "q": "方案报价"},
         "sort": {"field": "f_amt", "dir": "desc"}, "group": "f_stage", "rowHeight": "tall"},
    ],
    "activeView": 1,
}

DRAW_MODEL = {
    "width": 960, "height": 540, "background": "#F7F4EC",
    "elements": [
        base_el("text", "e_txt", 80, 40, 520, 48, **text_props(text="2026 年 Q4 投放流程画布", fs=30, bold=True, align="left", valign="top")),
        base_el("rect", "e_rect", 80, 120, 220, 110, fill="#E8F0EC", stroke="#2E4642", sw=2, **text_props(text="投放计划", fs=22, bold=True)),
        base_el("roundRect", "e_round", 350, 120, 170, 110, fill="#EAF4EE", stroke="#2F7A4F", sw=1.5, **text_props(text="素材准备", fs=18)),
        base_el("ellipse", "e_ellipse", 560, 120, 150, 110, fill="#FBEEDC", stroke="#B8863B", sw=1.5, dash=True, **text_props(text="复盘", fs=18, italic=True)),
        base_el("diamond", "e_dia", 740, 110, 160, 130, fill="#FFFFFF", stroke="#2E4642", sw=1.5, **text_props(text="通过？", fs=16)),
        base_el("line", "e_line", 300, 175, 50, 0.5, stroke="#2E4642", sw=1.5),
        base_el("arrow", "e_arrow", 520, 170, 40, 20, stroke="#C0392B", sw=2, flipV=True, startArrow=True),
        base_el("free", "e_free", 100, 300, 260, 120, stroke="#3B6FD8", sw=3, points=[[0, 0.5], [0.2, 0.1], [0.45, 0.7], [0.7, 0.2], [1, 0.5]]),
        base_el("image", "e_img", 660, 330, 200, 120, src=PNG_URL),
    ],
}

PPT_MODEL = {
    "width": 960, "height": 540, "active": 1,
    "slides": [
        {"id": "s_1", "background": "#FFFFFF", "notes": "开场备注：先讲结论", "elements": [
            base_el("text", "t_1", 150, 190, 660, 84, **text_props(text="2026 年度复盘", fs=44, bold=True, align="center", valign="middle")),
            base_el("text", "t_2", 210, 292, 540, 44, **text_props(text="顺德家电出海 · 运营部", fs=20, color="#6B7280", align="center", valign="middle")),
        ]},
        {"id": "s_2", "background": "#F7F4EC", "notes": "第二页备注\n含换行", "elements": [
            base_el("rect", "r_1", 60, 56, 840, 72, fill="#2E4642", sw=1.5, **text_props(text="一、核心数据", fs=28, bold=True, color="#FFFFFF", align="left", valign="middle")),
            base_el("roundRect", "r_2", 60, 170, 250, 120, fill="#E8F0EC", stroke="#2E4642", sw=1.5, **text_props(text="GMV\n+32%", fs=24, bold=True)),
            base_el("arrow", "a_1", 330, 230, 120, 0.5, stroke="#B8863B", sw=3, dash=True),
            base_el("ellipse", "e_1", 470, 180, 180, 100, fill="#FBEEDC", stroke="#B8863B", sw=1.5, **text_props(text="利润\n+18%", fs=22, italic=True, underline=True)),
            base_el("image", "i_1", 690, 173, 190, 114, src=PNG_URL),
        ]},
        {"id": "s_3", "background": "#2E4642", "notes": "", "elements": [
            base_el("text", "t_3", 180, 230, 600, 80, **text_props(text="谢谢观看", fs=40, bold=True, color="#FFFFFF", align="center", valign="middle")),
        ]},
    ],
}


def main():
    data = tempfile.mkdtemp(prefix="gx_office_test_")
    core = None
    try:
        core = Core(data)
        lib_id = core.create_library("办公文件测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        c_soft = TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False)

        # ================= 0) 前端静态断言 =================
        idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        js = _web_js()
        ocs = open(os.path.join(WEB, "office-core.js"), encoding="utf-8").read()
        ogs = open(os.path.join(WEB, "office-grid.js"), encoding="utf-8").read()
        oca = open(os.path.join(WEB, "office-canvas.js"), encoding="utf-8").read()
        ocss = open(os.path.join(WEB, "office.css"), encoding="utf-8").read()
        check("首页：v0.20.0 + 办公样式与六份编辑器脚本（core / grid / canvas / chart / mind / board）+ 思维导图 vendor 样式按顺序引入",
              all(k in idx for k in ('href="/office.css?v=0.20.0"', 'src="/office-core.js?v=0.20.0"',
                                     'src="/office-grid.js?v=0.20.0"', 'src="/office-canvas.js?v=0.20.0"',
                                     'src="/office-chart.js?v=0.20.0"', 'src="/office-mind.js?v=0.20.0"',
                                     'src="/office-board.js?v=0.20.0"',
                                     'href="/vendor/simple-mind-map/simpleMindMap.esm.min.css?v=0.20.0"',
                                     'id="i-pen"', 'id="i-undo"', 'id="i-redo"', 'id="i-chart"', 'id="i-mind"', 'id="i-board"'))
              and idx.index("/office-core.js") < idx.index("/office-grid.js") < idx.index("/office-canvas.js")
              < idx.index("/office-chart.js") < idx.index("/office-mind.js") < idx.index("/office-board.js"), "")
        check("新建弹窗八类：文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / 画板 / PPT（v0.10 五类 + v0.12 图表 / 思维导图 + v0.19 画板）",
              all(k in js for k in ("doc: { label: '文档', ext: '.docx'", "sheet: { label: '表格', ext: '.xlsx'",
                                    "chart: { label: '图表', ext: '.xlsx'", "draw: { label: '画图', ext: '.pptx'",
                                    "table: { label: '数据表', ext: '.xlsx'", "mind: { label: '思维导图', ext: '.xmind'",
                                    "board: { label: '画板', ext: '.drawio', icon: 'i-board'",
                                    "ppt: { label: 'PPT', ext: '.pptx'", "id=\"nfGo\"", "插入并开始编辑", "nfFmt", "nfDesc", "openNewDocModal", "office-blocks"))
              and "kind: 'pptx'" not in js, "")
        check("office-core.js：外壳 + 保存 / 撤销 / 重做 / 对话框 + 文档编辑器（OE.doc）",
              all(k in ocs for k in ("window.OfficeUI", "OE.doc", "O.save", "O.undo", "O.redo", "O.snap", "O.ask",
                                     "PUT", "/office", "expected_version", "file_sig", "dcmd", "docBlocks")), "")
        check("office-grid.js：表格（公式求值 + 数字格式）与数据表（字段类型 + 视图）编辑器",
              all(k in ogs for k in ("OE.sheet", "OE.table", "evalFormula", "function tokenize", "DataValidation", "onCellChange",
                                     "rowHeight", "activeView")) or all(k in ogs for k in ("OE.sheet", "OE.table", "evalFormula", "tokenize", "onCellChange", "activeView")), "")
        check("office-canvas.js：画布渲染器 + 画图（OE.draw）+ PPT（OE.ppt，缩略图 / 版式 / 备注 / 放映）",
              all(k in oca for k in ("OE.draw", "OE.ppt", "renderPageSvg", "createCanvas", "buildLayoutSlide",
                                     "pp-present", "pp-thumb", "enterPresent", "finishEdit")), "")
        check("office.css：八类编辑器与弹窗样式齐全（含 v0.12 图表 .oe-chart/.ch-grid、思维导图 .oe-mind/.mm-stage 与 v0.19 画板 .oe-board/.bd-stage/.bd-node）",
              all(k in ocss for k in (".nf-kinds", ".nf-kind", ".nf-desc-box", ".of-hero", ".oe-top", ".oe-tb", ".oe-doc", ".oe-sheet",
                                      ".oe-dt", ".oe-draw", ".oe-ppt", ".cv-page", ".cv-handle", ".pp-thumb", ".pp-present",
                                      ".oe-chart", ".ch-prev", ".oe-mind", ".mm-stage", ".oe-board", ".bd-stage", ".bd-node")), "")
        req = open(os.path.join(SERVER, "..", "requirements.txt"), encoding="utf-8").read()
        check("requirements.txt：记录四个办公开源库及可商用许可证（MIT / MIT-CMU / BSD）",
              all(k in req for k in ("python-docx==1.2.0", "openpyxl==3.1.5", "python-pptx==1.0.2", "pillow==11.3.0", "MIT")), "")

        # ================= 1) 新建五类 =================
        ids, created = {}, {}
        specs = [
            ("doc", "季度复盘报告", "docx", "doc", ".docx", "Word（.docx）"),
            ("sheet", "2026 年 12 月销售统计", "xlsx", "xlsx", ".xlsx", "Excel（.xlsx）"),
            ("draw", "投放流程画布", "pptx", "draw", ".pptx", "单页画布（.pptx）"),
            ("table", "客户跟进台账", "xlsx", "dtable", ".xlsx", "Excel 数据表（.xlsx）"),
            ("ppt", "2026 年度复盘演示", "pptx", "pptx", ".pptx", "PowerPoint 演示（.pptx）"),
        ]
        for kind, title, ext, typ, x, mime in specs:
            r = c.post("/api/v1/items/new-file", json={"kind": kind, "title": title, "category": "办公测试", "topic": "办公文件"})
            it = (r.json() or {}).get("item") or {}
            of = it.get("office") or {}
            iid = it.get("id", "")
            ids[kind] = iid
            created[kind] = it
            folder = core._path_of(iid) if iid else ""
            mainf = os.path.join(folder, "附件", of.get("filename", "")) if folder else ""
            ok = (r.status_code == 201 and bool(iid) and it.get("type") == typ and of.get("kind") == kind
                  and of.get("editable") is True and of.get("ext") == x and of.get("file", "").startswith("附件/")
                  and of.get("filename", "").endswith(x) and of.get("mime") == mime and of.get("size", 0) > 1000
                  and os.path.isfile(mainf))
            check(f"新建 {kind}（{title}）201：type={typ}、office.kind={kind}、附件/{of.get('filename', '?')}", ok,
                  (r.status_code, r.text[:240]))
            if not ok:
                continue
            evs = c.get(f"/api/v1/items/{iid}/events").json().get("events") or []
            mf = json.load(open(os.path.join(folder, "清单.json"), encoding="utf-8"))
            md = open(os.path.join(folder, "正文.md"), encoding="utf-8").read()
            check(f"{kind}：条目事件 office_create + 清单 office 指针 + 正文预览含原件引用（不把 office 写进正文）",
                  "office_create" in actions_of(evs) and (mf.get("office") or {}).get("kind") == kind
                  and "附件/" in md and "office:" not in md.split("---")[1] and of.get("filename") in md, actions_of(evs))
            check(f"{kind}：分类 / 主题 / 版本 1 / 未锁定",
                  it.get("category") == "办公测试" and it.get("topic") == "办公文件" and it.get("version") == 1 and it.get("locked") is False, (it.get("category"), it.get("version")))
        logs = [x.get("action") for x in core.logs(500)]
        check("软件日志记录 office_create（五类各一次）", logs.count("office_create") >= 5, logs[:30])

        # 新建参数校验
        r = c.post("/api/v1/items/new-file", json={"kind": "pptx", "title": "未知类型"})
        check("新建未知 kind（pptx 不是合法类型）→ 400 bad_kind", r.status_code == 400 and ecode(r) == "bad_kind", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/new-file", json={"kind": "doc", "title": "   "})
        check("新建缺标题 → 400 title_required", r.status_code == 400 and ecode(r) == "title_required", (r.status_code, r.text[:160]))
        long_title = "超长标题" * 40
        r = c.post("/api/v1/items/new-file", json={"kind": "doc", "title": long_title})
        it = (r.json() or {}).get("item") or {}
        of = it.get("office") or {}
        check("新建超长标题：条目标题截到 120 字、文件名截到 24 字 + .docx、路径安全",
              r.status_code == 201 and len(it.get("title", "")) == 120 and of.get("filename", "").endswith(".docx")
              and len(of.get("filename", "")) <= 29 and "/" not in of.get("filename", "") and os.path.isfile(os.path.join(core._path_of(it["id"]), "附件", of["filename"])),
              (r.status_code, len(it.get("title", "")), of.get("filename")))
        id_long = it.get("id", "")
        r = c.post("/api/v1/items/new-file", json={"kind": "table", "title": "报告/测试:版*?数据表"})
        it = (r.json() or {}).get("item") or {}
        of = it.get("office") or {}
        check("新建含非法字符标题：文件名清理后仍是 .xlsx 且落盘",
              r.status_code == 201 and of.get("filename", "").endswith(".xlsx")
              and os.path.isfile(os.path.join(core._path_of(it["id"]), "附件", of["filename"])), (r.status_code, of.get("filename")))
        ids["_long"], ids["_weird"] = id_long, it.get("id", "")

        # 旧四类接口保留
        r = c.post("/api/v1/items/new-file", json={"kind": "csv", "title": "旧版 CSV 接口", "content": "a,b\n1,2"})
        check("旧版 v0.9.1 四类接口（csv）仍兼容 201", r.status_code == 201 and ((r.json().get("item") or {}).get("type") == "csv"), (r.status_code, r.text[:120]))

        # ================= 2) 打开五类 =================
        for kind, *_ in specs:
            iid = ids[kind]
            r = c.get(f"/api/v1/items/{iid}/office")
            j = r.json() if r.status_code == 200 else {}
            of = j.get("office") or {}
            mainf = os.path.join(core._path_of(iid), "附件", of.get("filename", ""))
            sig_ok = os.path.isfile(mainf) and j.get("file_sig") == hashlib.sha256(open(mainf, "rb").read()).hexdigest()
            check(f"打开 {kind}：200 + version=1 + readonly=false + file_sig=原件 sha256 + office 摘要一致",
                  r.status_code == 200 and j.get("item_id") == iid and j.get("version") == 1 and j.get("readonly") is False
                  and sig_ok and of.get("kind") == kind and of.get("editable") is True and isinstance(j.get("model"), dict),
                  (r.status_code, r.text[:200]))

        # 下载原件：MIME + 包内结构
        dl = c.get(f"/api/v1/items/{ids['doc']}/file/附件/" + created["doc"]["office"]["filename"])
        data = dl.content if dl.status_code == 200 else b""
        check("下载文档原件：200 + MIME wordprocessingml + 是合法 zip（word/document.xml + styles.xml）",
              dl.status_code == 200 and "wordprocessingml.document" in dl.headers.get("content-type", "")
              and {"word/document.xml", "word/styles.xml", "[Content_Types].xml", "_rels/.rels"} <= znames(data),
              (dl.status_code, dl.headers.get("content-type"), list(znames(data))[:8]))
        dl = c.get(f"/api/v1/items/{ids['sheet']}/file/附件/" + created["sheet"]["office"]["filename"])
        data = dl.content if dl.status_code == 200 else b""
        check("下载表格原件：200 + MIME spreadsheetml + 包内 xl/workbook.xml / xl/styles.xml",
              dl.status_code == 200 and "spreadsheetml.sheet" in dl.headers.get("content-type", "")
              and {"xl/workbook.xml", "xl/styles.xml", "xl/worksheets/sheet1.xml"} <= znames(data), (dl.status_code, list(znames(data))[:8]))
        dl = c.get(f"/api/v1/items/{ids['ppt']}/file/附件/" + created["ppt"]["office"]["filename"])
        data = dl.content if dl.status_code == 200 else b""
        check("下载 PPT 原件：200 + MIME presentationml + 包内 ppt/presentation.xml / ppt/slides/slide1.xml",
              dl.status_code == 200 and "presentationml.presentation" in dl.headers.get("content-type", "")
              and {"ppt/presentation.xml", "ppt/slides/slide1.xml", "ppt/slideLayouts/slideLayout7.xml"} <= znames(data),
              (dl.status_code, list(znames(data))[:10]))
        dl = c.get(f"/api/v1/items/{ids['table']}/file/附件/" + created["table"]["office"]["filename"])
        check("下载数据表原件：200 + MIME spreadsheetml", dl.status_code == 200 and "spreadsheetml.sheet" in dl.headers.get("content-type", ""), dl.status_code)

        # ================= 3) 保存 + 往返 =================
        # ---------- 3.1 文档 ----------
        iid = ids["doc"]
        r = c.get(f"/api/v1/items/{iid}/office")
        j = r.json()
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": DOC_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        sj = r.json() if r.status_code == 200 else {}
        of = sj.get("office") or {}
        folder = core._path_of(iid)
        newf = os.path.join(folder, "附件", of.get("filename", ""))
        old_name = created["doc"]["office"]["filename"]
        new_name = of.get("filename", "")
        data = open(newf, "rb").read() if os.path.isfile(newf) else b""
        check("保存文档（改标题）200：版本 2、标题同步、文件名随标题更新且旧文件已清理",
              r.status_code == 200 and sj.get("version") == 2 and (sj.get("item") or {}).get("title") == "季度复盘报告（改）"
              and new_name != old_name and new_name.endswith(".docx") and not os.path.exists(os.path.join(folder, "附件", old_name)),
              (r.status_code, r.text[:240]))
        check("文档 ZIP 结构：document.xml 含表格 / 加粗 / 颜色 / 图片，media 与 assets 落盘",
              {"word/document.xml", "word/styles.xml", "word/media/image1.png"} <= znames(data)
              and "<w:tbl>" in ztext(data, "word/document.xml") and "<w:b/>" in ztext(data, "word/document.xml")
              and "C0392B" in ztext(data, "word/document.xml") and "<w:drawing>" in ztext(data, "word/document.xml"),
              list(znames(data))[:12])
        assets = os.path.join(folder, "附件", "assets")
        asset_files = sorted(os.listdir(assets)) if os.path.isdir(assets) else []
        check("文档图片 data URL 已转存到 附件/assets/of_*.png", len(asset_files) == 1 and asset_files[0].startswith("of_") and asset_files[0].endswith(".png"), asset_files)
        j2 = c.get(f"/api/v1/items/{iid}/office").json()
        m = j2.get("model") or {}
        blks = m.get("blocks") or []
        types = [b.get("type") for b in blks]
        p1 = next((b for b in blks if b.get("type") == "paragraph" and "GMV" in (b.get("html") or "")), {})
        img = next((b for b in blks if b.get("type") == "image"), {})
        tbl = next((b for b in blks if b.get("type") == "table"), {})
        check("重开文档：标题 / 12 个内容块类型与顺序完全一致（标题 段落 列表 引用 表格 分隔线 图片）",
              m.get("title") == "季度复盘报告（改）" and len(blks) == 12
              and types == ["heading", "paragraph", "paragraph", "bullet", "numbered", "numbered", "quote", "table", "divider", "image", "heading", "paragraph"],
              (m.get("title"), types))
        check("重开文档：加粗 <b>、颜色 span、斜体 <i>、下划线 <u>、换行 <br> 往返保留",
              all(k in (p1.get("html") or "") for k in ("<b>GMV（成交总额）</b>", 'style="color:#C0392B"', "<i>重点</i>", "<u>顺德</u>", "<br>")), p1.get("html"))
        pc = next((b for b in blks if b.get("type") == "paragraph" and b.get("align") == "center"), {})
        check("重开文档：对齐方式（居中 / 右对齐）保留",
              bool(pc) and any(b.get("type") == "paragraph" and b.get("align") == "right" for b in blks), "")
        check("重开文档：浏览器 contenteditable 风格的 span 内联样式（font-weight / font-style / text-decoration）被识别并规范为 <b><i><u><s>",
              all(k in (pc.get("html") or "") for k in ("<b>粗体A</b>", "居中段落", "<i>斜体B</i>", "<u>下划线C</u>", "<s>删除线D</s>")), pc.get("html"))
        check("重开文档：表格 3×3 内容保留、标题级别 1 / 2 保留",
              tbl.get("rows") == [["月份", "GMV", "同比"], ["1 月", "120 万", "+18%"], ["2 月", "156 万", "+42%"]]
              and blks[0].get("level") == 1 and blks[10].get("level") == 2, tbl.get("rows"))
        check("重开文档：图片指向 附件/assets/of_*.png 且宽度保留",
              str(img.get("src", "")).startswith("附件/assets/of_") and img.get("width") == 320, img)
        body = open(os.path.join(folder, "正文.md"), encoding="utf-8").read()
        check("保存后正文预览更新（含新标题、加粗文本与原件引用）",
              "季度复盘报告（改）" in body and "GMV（成交总额）" in body and "附件/" in body and new_name in body, body[:120])
        # python-docx 直接重读
        d = Document(io.BytesIO(data))
        paras = [p.text for p in d.paragraphs]
        tab = d.tables[0] if d.tables else None
        check("python-docx 重读：表格 3 行 3 列、段落含结论文字、标题段落 = 新标题、有图片内嵌",
              tab is not None and len(tab.rows) == 3 and len(tab.columns) == 3 and tab.cell(1, 1).text == "120 万"
              and any("GMV（成交总额）" in t for t in paras) and paras[0] == "季度复盘报告（改）"
              and len(d.inline_shapes) == 1, (len(paras), tab and len(tab.rows)))
        # 外部（WPS / Word / python-docx）改写后再读回
        d2 = Document(newf)
        d2.add_paragraph("外部新增：WPS 编辑后的段落")
        d2.save(newf)
        j3 = c.get(f"/api/v1/items/{iid}/office").json()
        ext_html = [b.get("html") or "" for b in (j3.get("model") or {}).get("blocks", [])]
        check("外部程序改写 .docx 后重开：新段落读回、旧 file_sig 失效、表格 / 图片仍在",
              j3.get("file_sig") != sj.get("file_sig") and any("外部新增：WPS 编辑后的段落" in h for h in ext_html)
              and len(ext_html) == 13 and any(b.get("type") == "table" for b in j3["model"]["blocks"]), len(ext_html))
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": DOC_MODEL, "expected_version": sj["version"], "file_sig": sj["file_sig"]})
        check("用过期 file_sig 保存 → 409 office_changed（不覆盖外部改动）",
              r.status_code == 409 and ecode(r) == "office_changed", (r.status_code, r.text[:160]))
        check("409 后磁盘原件仍为外部改写后的内容（未被覆盖）",
              hashlib.sha256(open(newf, "rb").read()).hexdigest() == j3.get("file_sig"), "")
        ext_model = json.loads(json.dumps(j3["model"]))
        ext_model["title"] = "季度复盘报告（定稿）"
        ext_model["blocks"].append({"type": "paragraph", "html": "归墟补充：下周新增 3 条素材"})
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": ext_model, "expected_version": j3["version"], "file_sig": j3["file_sig"]})
        j4 = r.json() if r.status_code == 200 else {}
        j5 = c.get(f"/api/v1/items/{iid}/office").json()
        b5 = j5["model"]["blocks"]
        check("用最新 file_sig 保存（在外部读回的模型上继续编辑）→ 200、版本 3、外部段落与归墟补充段落同时保留",
              r.status_code == 200 and j4.get("version") == 3 and any("GMV（成交总额）" in (b.get("html") or "") for b in b5)
              and any("外部新增：WPS 编辑后的段落" in (b.get("html") or "") for b in b5)
              and any("归墟补充：下周新增 3 条素材" in (b.get("html") or "") for b in b5)
              and (j4.get("item") or {}).get("title") == "季度复盘报告（定稿）",
              (r.status_code, r.text[:160], len(b5)))
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": DOC_MODEL, "expected_version": 2, "file_sig": j5["file_sig"]})
        check("用过期 expected_version 保存 → 409 version_conflict", r.status_code == 409 and ecode(r) == "version_conflict", (r.status_code, r.text[:160]))

        # ---------- 3.2 表格 ----------
        iid = ids["sheet"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": SHEET_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        sj = r.json() if r.status_code == 200 else {}
        check("保存表格（2 个工作表，活动表 = 汇总）200：版本 2", r.status_code == 200 and sj.get("version") == 2, (r.status_code, r.text[:200]))
        newf = os.path.join(core._path_of(iid), "附件", (sj.get("office") or {}).get("filename", ""))
        j2 = c.get(f"/api/v1/items/{iid}/office").json()
        m = j2.get("model") or {}
        shs = m.get("sheets") or []
        s0 = shs[0] if shs else {}
        c0 = s0.get("cells") or {}
        check("重开表格：2 个工作表名称 / 活动表索引 / 网格至少覆盖默认 40 行 × 12 列",
              [s.get("name") for s in shs] == ["销售明细", "汇总"] and m.get("active") == 1
              and s0.get("rows", 0) >= 40 and s0.get("cols", 0) >= 12, (m.get("active"), [s.get("name") for s in shs], s0.get("rows"), s0.get("cols")))
        check("重开表格：表头样式（加粗 / 白字 / 深绿底 / 居中）保留",
              all(c0.get("A1", {}).get("s", {}).get(k) == v for k, v in {"b": True, "color": "#FFFFFF", "bg": "#2E4642", "ha": "center"}.items()), c0.get("A1"))
        check("重开表格：公式文本（=B2*C2 / =SUM(D2:D3) / =SUM(A2:A3)）保留",
              c0.get("D2", {}).get("v") == "=B2*C2" and c0.get("D4", {}).get("v") == "=SUM(D2:D3)"
              and (shs[1].get("cells") or {}).get("A4", {}).get("v") == "=SUM(A2:A3)", (c0.get("D2"), c0.get("D4")))
        check("重开表格：数值 / 百分比 / 日期值 + 数字格式保留",
              c0.get("E2", {}).get("v") == 0.32 and c0.get("E2", {}).get("s", {}).get("nf") == "percent"
              and c0.get("F2", {}).get("v") == "2026-12-01" and c0.get("F2", {}).get("s", {}).get("nf") == "date"
              and c0.get("B2", {}).get("v") == 1299.5 and c0.get("B2", {}).get("s", {}).get("nf") == "currency", c0.get("F2"))
        check("重开表格：合并单元格 A6:B6、冻结 A2、列宽 A=140 / B=96、行高 1=30 保留",
              s0.get("merges") == ["A6:B6"] and s0.get("freeze") == "A2" and (s0.get("colWidths") or {}).get("A") == 140
              and (s0.get("colWidths") or {}).get("B") == 96 and (s0.get("rowHeights") or {}).get("1") == 30,
              (s0.get("merges"), s0.get("freeze"), s0.get("colWidths"), s0.get("rowHeights")))
        check("重开表格：边框 / 自动换行 / 背景填充样式保留（A2 border、A6 wrap+bg）",
              c0.get("A2", {}).get("s", {}).get("border") is True and c0.get("A6", {}).get("s", {}).get("wrap") is True
              and c0.get("A6", {}).get("s", {}).get("bg") == "#F3F1EA", (c0.get("A2"), c0.get("A6")))
        # openpyxl 直接重读生成物
        wb = load_workbook(newf)
        ws = wb["销售明细"]
        check("openpyxl 重读：sheetnames / 冻结 A2 / 合并区域 / 列宽行高",
              wb.sheetnames == ["销售明细", "汇总"] and ws.freeze_panes == "A2" and "A6:B6" in [str(x) for x in ws.merged_cells.ranges]
              and abs(ws.column_dimensions["A"].width - (140 - 5) / 7) < 0.05 and abs(ws.row_dimensions[1].height - 30 * 72 / 96) < 0.05,
              (wb.sheetnames, ws.freeze_panes, [str(x) for x in ws.merged_cells.ranges], ws.column_dimensions["A"].width, ws.row_dimensions[1].height))
        check("openpyxl 重读：公式是真正的公式（data_type=f）且数值单元格类型正确（含日期 datetime）",
              ws["D2"].data_type == "f" and ws["D2"].value == "=B2*C2" and ws["D4"].value == "=SUM(D2:D3)"
              and ws["F2"].value == datetime.datetime(2026, 12, 1) and ws["E2"].value == 0.32 and ws["C2"].value == 12,
              (ws["D2"].data_type, ws["D2"].value, ws["F2"].value))
        check("openpyxl 重读：数字格式（日期 yyyy-mm-dd、百分比、货币、整数）与表头填充色 / 加粗",
              "yyyy-mm-dd" in ws["F2"].number_format and "%" in ws["E2"].number_format and "¥" in ws["B2"].number_format
              and ws["A1"].font.bold is True and str(ws["A1"].fill.fgColor.rgb).endswith("2E4642")
              and ws["A1"].alignment.horizontal == "center" and ws["A6"].alignment.wrap_text is True,
              (ws["F2"].number_format, ws["E2"].number_format, ws["B2"].number_format, ws["A1"].fill.fgColor.rgb))
        wb2 = load_workbook(newf)
        wb2["销售明细"]["A10"] = "外部写入：WPS 表格"
        wb2.save(newf)
        j3 = c.get(f"/api/v1/items/{iid}/office").json()
        m3 = j3.get("model") or {}
        c3 = (m3.get("sheets") or [{}])[0].get("cells") or {}
        check("外部程序改写 .xlsx 后重开：新单元格读回、公式 / 样式 / 第二个工作表仍保留",
              c3.get("A10", {}).get("v") == "外部写入：WPS 表格" and c3.get("D4", {}).get("v") == "=SUM(D2:D3)"
              and [s.get("name") for s in m3.get("sheets", [])] == ["销售明细", "汇总"] and c3.get("A1", {}).get("s", {}).get("bg") == "#2E4642",
              (c3.get("A10"), c3.get("D4"), len(m3.get("sheets", []))))

        # ---------- 3.3 数据表 ----------
        iid = ids["table"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": TABLE_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        sj = r.json() if r.status_code == 200 else {}
        newf = os.path.join(core._path_of(iid), "附件", (sj.get("office") or {}).get("filename", ""))
        check("保存数据表（4 字段 / 4 条记录 / 2 个视图）200：版本 2、.xlsx 落盘",
              r.status_code == 200 and sj.get("version") == 2 and os.path.isfile(newf), (r.status_code, r.text[:200]))
        j2 = c.get(f"/api/v1/items/{iid}/office").json()
        m = j2.get("model") or {}
        flds = m.get("fields") or []
        recs = m.get("records") or []
        views = m.get("views") or []
        check("重开数据表：表名 / 4 个字段（id 名称 类型 下拉选项）保留",
              m.get("name") == "客户跟进台账" and [(f.get("id"), f.get("name"), f.get("type")) for f in flds]
              == [("f_name", "客户", "text"), ("f_stage", "阶段", "select"), ("f_amt", "预计金额", "number"), ("f_date", "跟进日期", "date")]
              and flds[1].get("options") == ["初步接触", "方案报价", "已成交", "已流失"], flds)
        v1 = (recs[0].get("values") if recs else {}) or {}
        v3 = (recs[2].get("values") if len(recs) > 2 else {}) or {}
        v4 = (recs[3].get("values") if len(recs) > 3 else {}) or {}
        check("重开数据表：记录 id / 文本 / 单选 / 数字 / 日期值保留，空记录不丢",
              len(recs) == 4 and recs[0].get("id") == "r_1" and v1.get("f_name") == "顺德美的" and v1.get("f_stage") == "方案报价"
              and v1.get("f_amt") == 128000 and v1.get("f_date") == "2026-12-10" and v3.get("f_name") == "空白记录"
              and recs[1].get("values", {}).get("f_amt") == 86000.5, recs[:2])
        check("重开数据表：数字型字符串转数字（45000）、非法 / 空值不破坏结构",
              v4.get("f_amt") == 45000 and isinstance(v4.get("f_amt"), (int, float)), v4)
        check("重开数据表：2 个视图（搜索 / 筛选 / 排序 / 分组 / 行高）+ 活动视图索引保留",
              len(views) == 2 and m.get("activeView") == 1 and views[1].get("name") == "重点客户" and views[1].get("search") == "顺德"
              and (views[1].get("filter") or {}).get("field") == "f_stage" and (views[1].get("filter") or {}).get("q") == "方案报价"
              and (views[1].get("sort") or {}).get("field") == "f_amt" and (views[1].get("sort") or {}).get("dir") == "desc"
              and views[1].get("group") == "f_stage" and views[1].get("rowHeight") == "tall", views)
        wb = load_workbook(newf)
        ws = wb["数据表"]
        check("openpyxl 重读数据表：可见表「数据表」+ 隐藏表「归墟字段」",
              "数据表" in wb.sheetnames and "归墟字段" in wb.sheetnames and wb["归墟字段"].sheet_state == "hidden" and ws.sheet_state == "visible",
              [(n, wb[n].sheet_state) for n in wb.sheetnames])
        check("openpyxl 重读数据表：首行表头 4 列 + 深绿底白字 + 冻结首行 + 自动筛选",
              [ws.cell(1, i).value for i in range(1, 5)] == ["客户", "阶段", "预计金额", "跟进日期"]
              and str(ws.cell(1, 1).fill.fgColor.rgb).endswith("2E4642") and ws["A1"].font.bold is True
              and str(ws["A1"].font.color.rgb).endswith("FFFFFF") and ws.freeze_panes == "A2" and bool(ws.auto_filter.ref),
              ([ws.cell(1, i).value for i in range(1, 5)], ws.freeze_panes, ws.auto_filter.ref))
        dvs = list(ws.data_validations.dataValidation)
        check("openpyxl 重读数据表：单选列带真正的下拉列表（DataValidation type=list，含全部选项）",
              len(dvs) == 1 and dvs[0].type == "list" and "初步接触" in (dvs[0].formula1 or "") and "已流失" in (dvs[0].formula1 or "")
              and any(("B2" in str(rng)) for rng in dvs[0].sqref.ranges), [(dv.type, dv.formula1, str(dv.sqref)) for dv in dvs])
        check("openpyxl 重读数据表：日期是真日期（datetime）+ yyyy-mm-dd 格式，数字为数值",
              ws["D2"].value == datetime.datetime(2026, 12, 10) and "yyyy-mm-dd" in ws["D2"].number_format
              and ws["C2"].value == 128000 and ws["A2"].value == "顺德美的", (ws["D2"].value, ws["D2"].number_format, ws["C2"].value))
        meta_ws = wb["归墟字段"]
        meta_txt = " ".join(str(v) for row in meta_ws.iter_rows(min_row=1, max_row=30, values_only=True) for v in row if v is not None)
        check("隐藏表「归墟字段」保存字段定义与视图（字段 id/名称/类型/选项 + F2 存 views / activeView / recordIds）",
              all(k in meta_txt for k in ("f_name", "f_stage", "f_date", "重点客户", "activeView", "recordIds", "方案报价")), meta_txt[:200])

        # ---------- 3.4 画图 ----------
        iid = ids["draw"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": DRAW_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        sj = r.json() if r.status_code == 200 else {}
        newf = os.path.join(core._path_of(iid), "附件", (sj.get("office") or {}).get("filename", ""))
        check("保存画图（9 类元素）200：版本 2", r.status_code == 200 and sj.get("version") == 2, (r.status_code, r.text[:200]))
        j2 = c.get(f"/api/v1/items/{iid}/office").json()
        m = j2.get("model") or {}
        els = m.get("elements") or []
        by = {e.get("id"): e for e in els}
        check("重开画图：9 个元素类型与顺序完全保留（text rect roundRect ellipse diamond line arrow free image）",
              [e.get("type") for e in els] == ["text", "rect", "roundRect", "ellipse", "diamond", "line", "arrow", "free", "image"], [e.get("type") for e in els])
        check("重开画图：背景色 #F7F4EC + 几何属性（x/y/w/h）与线宽虚线保留",
              m.get("background") == "#F7F4EC" and by["e_rect"]["x"] == 80 and by["e_rect"]["y"] == 120 and by["e_rect"]["w"] == 220
              and by["e_rect"]["h"] == 110 and by["e_rect"]["sw"] == 2 and by["e_ellipse"].get("dash") is True, (m.get("background"), by.get("e_rect")))
        check("重开画图：形状内文字 / 字号 / 加粗 / 斜体 / 颜色 / 对齐保留",
              by["e_rect"].get("text") == "投放计划" and by["e_rect"].get("fs") == 22 and by["e_rect"].get("bold") is True
              and by["e_ellipse"].get("text") == "复盘" and by["e_ellipse"].get("italic") is True
              and by["e_txt"].get("fs") == 30 and by["e_txt"].get("align") == "left" and by["e_txt"].get("valign") == "top"
              and by["e_ellipse"].get("color") == "#1F2933", (by.get("e_rect"), by.get("e_txt")))
        check("重开画图：直线 / 箭头方向（flipV）与起点箭头（startArrow）保留",
              by["e_arrow"].get("flipV") is True and by["e_arrow"].get("startArrow") is True and by["e_arrow"].get("stroke") == "#C0392B"
              and by["e_arrow"].get("sw") == 2 and by["e_line"].get("flipH") is False and by["e_line"].get("flipV") is False,
              (by.get("e_arrow"), by.get("e_line")))
        pts = by["e_free"].get("points") or []
        want_abs = [(100 + q[0] * 260, 300 + q[1] * 120) for q in [[0, 0.5], [0.2, 0.1], [0.45, 0.7], [0.7, 0.2], [1, 0.5]]]
        fx, fy, fw, fh = [(by["e_free"].get(k) or 0) for k in ("x", "y", "w", "h")]
        pts_abs = [(fx + p[0] * fw, fy + p[1] * fh) for p in pts]
        pts_ok = len(pts) == 5 and all(abs(a[0] - b[0]) < 0.6 and abs(a[1] - b[1]) < 0.6 for a, b in zip(pts_abs, want_abs))
        check("重开画图：自由画笔路径 5 个点的画布绝对坐标不变（包围盒收紧到 100,312 260×72）+ 颜色 / 线宽保留",
              pts_ok and fx == 100 and fy == 312 and fw == 260 and fh == 72
              and by["e_free"].get("stroke") == "#3B6FD8" and by["e_free"].get("sw") == 3 and by["e_free"].get("fill") == "none",
              (pts, fx, fy, fw, fh))
        img = by.get("e_img") or {}
        imgp = os.path.join(core._path_of(iid), *str(img.get("src", "")).split("/")) if img.get("src") else ""
        check("重开画图：图片 data URL 转存为 附件/assets/of_*.png 且文件是合法 PNG",
              img.get("src", "").startswith("附件/assets/of_") and os.path.isfile(imgp) and open(imgp, "rb").read()[:8] == b"\x89PNG\r\n\x1a\n", img.get("src"))
        data = open(newf, "rb").read()
        sx = ztext(data, "ppt/slides/slide1.xml")
        want_names = ['gx-%s-%s' % (e["type"], e["id"]) for e in els]
        missing_names = [n for n in want_names if n not in sx]
        check("画图 .pptx 结构：每个图形以 gx-类型-id 命名（WPS / PowerPoint 可分别选中编辑）",
              missing_names == [], missing_names)
        check("画图 .pptx 结构：含媒体图片 ppt/media/*、箭头 a:tailEnd / a:headEnd、自定义几何 a:custGeom",
              any(n.startswith("ppt/media/") for n in znames(data)) and "a:tailEnd" in sx and "a:headEnd" in sx and "a:custGeom" in sx, list(znames(data))[:12])
        prs = Presentation(newf)
        shp = list(prs.slides[0].shapes)
        names = [s.name for s in shp]
        r_rect = next((s for s in shp if s.name == "gx-rect-e_rect"), None)
        r_text = next((s for s in shp if s.name == "gx-text-e_txt"), None)
        check("python-pptx 重读画图：960×540pt（16:9）单页、9 个形状、名称可追溯、文字可编辑",
              len(prs.slides) == 1 and prs.slide_width.pt == 960 and prs.slide_height.pt == 540 and len(shp) == 9
              and r_rect is not None and r_rect.has_text_frame and r_rect.text_frame.text == "投放计划"
              and r_text is not None and r_text.text_frame.text == "2026 年 Q4 投放流程画布"
              and any(s.shape_type is not None and "PICTURE" in str(s.shape_type) for s in shp), (len(shp), names))
        try:
            bg_rgb = str(prs.slides[0].background.fill.fore_color.rgb)
        except Exception as e:
            bg_rgb = "ERR:" + str(e)
        check("python-pptx 重读画图：页面背景色 F7F4EC", bg_rgb == "F7F4EC", bg_rgb)
        # 外部（WPS / PowerPoint / python-pptx）改写后再读回
        prs2 = Presentation(newf)
        tb = prs2.slides[0].shapes.add_textbox(Pt(100), Pt(470), Pt(260), Pt(40))
        tb.text_frame.text = "外部标注：WPS 演示补充"
        prs2.save(newf)
        j3 = c.get(f"/api/v1/items/{iid}/office").json()
        els3 = (j3.get("model") or {}).get("elements") or []
        check("外部程序改写 .pptx 后重开：新增文本框读回、原有 9 个元素与图片仍保留",
              len(els3) == 10 and any(e.get("type") == "text" and e.get("text") == "外部标注：WPS 演示补充" for e in els3)
              and any(e.get("type") == "image" for e in els3) and j3.get("file_sig") != sj.get("file_sig"), [e.get("type") for e in els3])

        # ---------- 3.5 PPT ----------
        iid = ids["ppt"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": PPT_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        sj = r.json() if r.status_code == 200 else {}
        newf = os.path.join(core._path_of(iid), "附件", (sj.get("office") or {}).get("filename", ""))
        check("保存 PPT（3 页 / 2 条备注 / 形状 + 图片）200：版本 2、条目标题不变（PPT 标题以条目为准）",
              r.status_code == 200 and sj.get("version") == 2 and (sj.get("item") or {}).get("title") == "2026 年度复盘演示", (r.status_code, r.text[:200]))
        j2 = c.get(f"/api/v1/items/{iid}/office").json()
        m = j2.get("model") or {}
        sls = m.get("slides") or []
        check("重开 PPT：3 页顺序 / 每页 id 齐全 / 背景色保留",
              len(sls) == 3 and all(str(s.get("id", "")).startswith("s_") for s in sls)
              and [s.get("background") for s in sls] == ["#FFFFFF", "#F7F4EC", "#2E4642"] and m.get("active") == 0,
              ([s.get("id") for s in sls], [s.get("background") for s in sls], m.get("active")))
        check("重开 PPT：备注保留（含换行），空白备注保持为空",
              sls[0].get("notes") == "开场备注：先讲结论" and sls[1].get("notes") == "第二页备注\n含换行" and sls[2].get("notes") == "", [s.get("notes") for s in sls])
        e2 = sls[1].get("elements") or []
        types2 = [e.get("type") for e in e2]
        by2 = {e.get("id"): e for e in e2}
        check("重开 PPT 第 2 页：5 个元素类型顺序保留（rect roundRect arrow ellipse image）+ 文本 / 颜色 / 下划线 / 斜体",
              types2 == ["rect", "roundRect", "arrow", "ellipse", "image"] and by2["r_1"].get("text") == "一、核心数据"
              and by2["r_1"].get("color") == "#FFFFFF" and by2["r_2"].get("text") == "GMV\n+32%"
              and by2["e_1"].get("italic") is True and by2["e_1"].get("underline") is True and by2["a_1"].get("dash") is True
              and by2["a_1"].get("stroke") == "#B8863B" and by2["a_1"].get("type") == "arrow", types2)
        check("重开 PPT：第 1 页标题 / 副标题文字与字号保留，第 3 页文字保留",
              [e.get("text") for e in sls[0].get("elements", [])] == ["2026 年度复盘", "顺德家电出海 · 运营部"]
              and sls[0]["elements"][0].get("fs") == 44 and sls[2]["elements"][0].get("text") == "谢谢观看", sls[0].get("elements"))
        prs = Presentation(newf)
        notes1 = prs.slides[0].notes_slide.notes_text_frame.text
        notes2 = prs.slides[1].notes_slide.notes_text_frame.text
        check("python-pptx 重读 PPT：3 页、16:9 尺寸、每页备注文本（备注页 notesSlide）正确",
              len(prs.slides) == 3 and prs.slide_width.pt == 960 and prs.slide_height.pt == 540
              and notes1 == "开场备注：先讲结论" and notes2 == "第二页备注\n含换行", (len(prs.slides), notes1, notes2))
        try:
            bg2 = str(prs.slides[1].background.fill.fore_color.rgb); bg3 = str(prs.slides[2].background.fill.fore_color.rgb)
        except Exception as e:
            bg2 = bg3 = "ERR:" + str(e)
        s2names = [s.name for s in prs.slides[1].shapes]
        check("python-pptx 重读 PPT：第 2 / 3 页背景色、第 2 页形状名称与图片对象",
              bg2 == "F7F4EC" and bg3 == "2E4642" and [n for n in s2names if n.startswith("gx-")] == ["gx-rect-r_1", "gx-roundRect-r_2", "gx-arrow-a_1", "gx-ellipse-e_1", "gx-image-i_1"]
              and any("PICTURE" in str(s.shape_type) for s in prs.slides[1].shapes), (bg2, bg3, s2names))
        prs2 = Presentation(newf)
        tb = prs2.slides[2].shapes.add_textbox(Pt(80), Pt(420), Pt(320), Pt(44))
        tb.text_frame.text = "外部新增文本框"
        prs2.save(newf)
        j3 = c.get(f"/api/v1/items/{iid}/office").json()
        sls3 = (j3.get("model") or {}).get("slides") or []
        check("外部程序改写 .pptx 后重开：第 3 页新增文本框读回、其余页与备注保留",
              len(sls3) == 3 and any(e.get("text") == "外部新增文本框" for e in sls3[2].get("elements", []))
              and sls3[1].get("notes") == "第二页备注\n含换行" and j3.get("file_sig") != sj.get("file_sig"), len(sls3[2].get("elements", [])))

        # ================= 4) 打开 / 列表 / 版本 / 非办公条目 =================
        r = c.get("/api/v1/items")
        rows = {x.get("id"): x for x in (r.json().get("items") or [])}
        check("列表：五类办公条目均带 office 摘要（kind / filename / editable），普通条目 office=null",
              all((rows.get(ids[k]) or {}).get("office", {}).get("kind") == k for k in ("doc", "sheet", "draw", "table", "ppt")), [(k, (rows.get(ids[k]) or {}).get("office")) for k in ("doc", "sheet")][:2])
        r = c.post("/api/v1/items", json={"title": "普通笔记", "body": "# 普通笔记\n\n没有办公原件\n", "topic": "测试"})
        normal_id = (r.json().get("item") or {}).get("id", "")
        check("普通 Markdown 条目创建 201 且 office 字段为 null", r.status_code == 201 and bool(normal_id) and (r.json()["item"].get("office", "missing") is None), (r.status_code, r.text[:160]))
        r = c.get(f"/api/v1/items/{normal_id}/office")
        check("普通 Markdown 条目 GET /office → 400 not_office_file", r.status_code == 400 and ecode(r) == "not_office_file", (r.status_code, r.text[:160]))
        r = c.put(f"/api/v1/items/{normal_id}/office", json={"model": {}})
        check("普通 Markdown 条目 PUT /office → 400 not_office_file", r.status_code == 400 and ecode(r) == "not_office_file", (r.status_code, r.text[:160]))
        r = c.get(f"/api/v1/items/{normal_id}")
        check("普通条目的 office 字段为 null", (r.json().get("item") or {}).get("office", "missing") is None, (r.json().get("item") or {}).get("office", "missing"))

        # 坏模型 / 缺字段
        r = c.put(f"/api/v1/items/{ids['ppt']}/office", json={"model": "不是对象"})
        check("保存时 model 不是对象 → 400 bad_model", r.status_code == 400 and ecode(r) == "bad_model", (r.status_code, r.text[:160]))
        j = c.get(f"/api/v1/items/{ids['draw']}/office").json()
        r = c.put(f"/api/v1/items/{ids['draw']}/office", json={"model": j["model"], "expected_version": "abc"})
        check("expected_version 非整数 → 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))

        # ================= 5) 锁定 / 复制 / 旧条目 / 缺失 / 损坏 / 过大 / 回滚 =================
        # 锁定
        iid = ids["ppt"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        r = c.post(f"/api/v1/items/{iid}/lock", json={"locked": True})
        r2 = c.get(f"/api/v1/items/{iid}/office")
        check("锁定后 GET /office：200 且 readonly=true（仍可查看 / 下载）", r.status_code == 200 and r2.status_code == 200 and (r2.json().get("readonly") is True), (r.status_code, r2.json().get("readonly")))
        r = c.put(f"/api/v1/items/{iid}/office", json={"model": PPT_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        check("锁定后 PUT /office → 409 item_locked，原件不变",
              r.status_code == 409 and ecode(r) == "item_locked" and hashlib.sha256(open(os.path.join(core._path_of(iid), "附件", j["office"]["filename"]), "rb").read()).hexdigest() == j["file_sig"],
              (r.status_code, r.text[:160]))
        c.post(f"/api/v1/items/{iid}/lock", json={"locked": False})
        r = c.get(f"/api/v1/items/{iid}/office")
        check("解锁后 GET /office readonly=false", r.json().get("readonly") is False, r.json().get("readonly"))

        # 事件链 + 日志
        evs = c.get(f"/api/v1/items/{ids['doc']}/events").json().get("events") or []
        acts = actions_of(evs)
        check("文档条目事件链：create → office_create → … → office_save（多次），哈希链完好",
              acts[0] == "create" and "office_create" in acts and acts.count("office_save") >= 2 and acts.index("office_create") < acts.index("office_save")
              and core._chain_ok(core._events(core._path_of(ids["doc"]))[0]) is True, acts)
        logs2 = [x.get("action") for x in core.logs(800)]
        check("软件日志记录 office_save（文档 2 次 + 表格 / 数据表 / 画图 / PPT 各 1 次）", logs2.count("office_save") >= 6, [a for a in logs2 if a.startswith("office")][:20])

        # 复制条目保留 office 指针
        r = c.post(f"/api/v1/items/{ids['draw']}/duplicate", json={})
        dup = r.json() if r.status_code in (200, 201) else {}
        dup_id = (dup.get("item") or {}).get("id", "")
        r2 = c.get(f"/api/v1/items/{dup_id}/office") if dup_id else None
        check("复制条目：副本继承 office 指针与原件，GET /office 可直接打开且模型一致",
              r.status_code in (200, 201) and bool(dup_id) and r2 is not None and r2.status_code == 200
              and (r2.json().get("office") or {}).get("kind") == "draw" and len((r2.json().get("model") or {}).get("elements", [])) == 10,
              (r.status_code, r.text[:160], r2 and r2.status_code))
        r = c.put(f"/api/v1/items/{dup_id}/office", json={"model": {"width": 960, "height": 540, "background": "#FFFFFF", "elements": []}, "expected_version": 1, "file_sig": r2.json().get("file_sig")})
        o_after = c.get(f"/api/v1/items/{ids['draw']}/office").json()
        n_after = c.get(f"/api/v1/items/{dup_id}/office").json()
        check("保存副本不影响原条目（各自独立原件）", r.status_code == 200 and len(n_after["model"]["elements"]) == 0 and len(o_after["model"]["elements"]) == 10, (r.status_code, len(n_after["model"]["elements"]), len(o_after["model"]["elements"])))

        # 旧条目（v0.9.1 没有 manifest.office）：按 type + 后缀兜底识别
        tb_bytes = office_table.build_table_xlsx_bytes(office_table.default_table_model(), "旧数据表")
        old_it = core.create_item(lib_id, "旧版数据表条目", "# 旧版数据表\n\nv0.9.1 创建\n", category="旧版", topic="办公文件", type="dtable", extras={"附件/旧数据表.xlsx": tb_bytes})
        old_id = old_it["id"]
        r = c.get(f"/api/v1/items/{old_id}/office")
        oj = r.json() if r.status_code == 200 else {}
        check("旧版 dtable 条目（无清单 office）GET /office 兜底识别为数据表（kind=table）",
              r.status_code == 200 and (oj.get("office") or {}).get("kind") == "table" and (oj.get("model") or {}).get("fields") and (oj.get("office") or {}).get("filename") == "旧数据表.xlsx",
              (r.status_code, r.text[:200]))
        r = c.put(f"/api/v1/items/{old_id}/office", json={"model": oj.get("model"), "expected_version": oj.get("version"), "file_sig": oj.get("file_sig")})
        check("旧版数据表条目保存 200，并写入清单 office 指针 + 日志 office_save 增加到 7 次",
              r.status_code == 200 and (json.load(open(os.path.join(core._path_of(old_id), "清单.json"), encoding="utf-8")).get("office") or {}).get("kind") == "table"
              and [x.get("action") for x in core.logs(800)].count("office_save") >= 7, (r.status_code, r.text[:160]))

        # 原件缺失 / 损坏 / 过大
        miss = ids["_long"]
        of = c.get(f"/api/v1/items/{miss}").json()["item"]["office"]
        p_miss = os.path.join(core._path_of(miss), "附件", of["filename"])
        os.remove(p_miss)
        r = c.get(f"/api/v1/items/{miss}/office")
        check("主文件被删除后 GET /office → 404 office_file_missing", r.status_code == 404 and ecode(r) == "office_file_missing", (r.status_code, r.text[:160]))
        r = c.put(f"/api/v1/items/{miss}/office", json={"model": {"title": "x", "blocks": []}})
        check("主文件被删除后 PUT /office → 404 office_file_missing（不会悄悄重建）", r.status_code == 404 and ecode(r) == "office_file_missing", (r.status_code, r.text[:160]))

        bad = ids["_weird"]
        of_b = c.get(f"/api/v1/items/{bad}").json()["item"]["office"]
        p_bad = os.path.join(core._path_of(bad), "附件", of_b["filename"])
        open(p_bad, "wb").write(b"this is not a valid xlsx file")
        r = c.get(f"/api/v1/items/{bad}/office")
        check("原件损坏（非 zip）→ 422 office_parse_failed（不崩服务）", r.status_code == 422 and ecode(r) == "office_parse_failed", (r.status_code, r.text[:160]))
        with open(p_bad, "wb") as f:
            f.write(b"0" * (30 * 1024 * 1024 + 10))
        r = c.get(f"/api/v1/items/{bad}/office")
        check("原件超过 30 MB → 413 office_too_large", r.status_code == 413 and ecode(r) == "office_too_large", (r.status_code, r.text[:160]))

        # 回滚：核心更新失败时还原旧原件与清单
        iid = ids["sheet"]
        j = c.get(f"/api/v1/items/{iid}/office").json()
        f_abs = os.path.join(core._path_of(iid), "附件", j["office"]["filename"])
        before_bytes = open(f_abs, "rb").read()
        before_mf = json.load(open(os.path.join(core._path_of(iid), "清单.json"), encoding="utf-8"))
        before_ver = j["version"]
        orig_update = core.update_item
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise RuntimeError("模拟核心写入失败")

        core.update_item = boom
        import logging
        logging.disable(logging.CRITICAL)      # 模拟 500 时屏蔽预期的异常堆栈输出
        try:
            r = c_soft.put(f"/api/v1/items/{iid}/office", json={"model": SHEET_MODEL, "expected_version": j["version"], "file_sig": j["file_sig"]})
        finally:
            core.update_item = orig_update
            logging.disable(logging.NOTSET)
        after_bytes = open(f_abs, "rb").read()
        after_mf = json.load(open(os.path.join(core._path_of(iid), "清单.json"), encoding="utf-8"))
        after_item = c.get(f"/api/v1/items/{iid}").json()["item"]
        check("保存中途核心更新失败（500）：原件字节回滚、清单回滚、版本不变、条目仍可正常打开",
              calls["n"] == 1 and r.status_code == 500 and after_bytes == before_bytes and after_mf.get("office") == before_mf.get("office")
              and after_item.get("version") == before_ver and c.get(f"/api/v1/items/{iid}/office").status_code == 200,
              (r.status_code, after_item.get("version"), after_mf.get("office")))
        left_tmp = [n for n in os.listdir(os.path.join(core._path_of(iid), "附件")) if n.endswith(".tmp")]
        check("回滚后附件目录没有遗留 .tmp 临时文件", left_tmp == [], left_tmp)
    finally:
        try:
            if core is not None:
                core.close()
        except Exception:
            pass
        try:
            shutil.rmtree(data, ignore_errors=True)
        except Exception:
            pass

    print("\n合计 PASS %d / FAIL %d（共 %d 项）" % (len(PASS), len(FAIL), len(PASS) + len(FAIL)))
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print("  - " + f)
        sys.exit(1)


if __name__ == "__main__":
    main()
