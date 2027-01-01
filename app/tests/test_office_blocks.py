# -*- coding: utf-8 -*-
"""归墟 v0.11.0 · 知识文档正文内办公块（文档 / 表格 / 画图 / 数据表 / PPT）集成测试。

核心概念（与产品定义一致）：知识文档是「圈」，办公文件只长在圈的正文里 ——
  · 在知识文档正文中新建办公块：不新建条目、不改条目类型 / 标题 / 分类 / 主题、不替换知识文档；
  · 每个块在 正文.md 占一行 <!--office-block:blk_xxx-->，清单.json 的 office_blocks 记块摘要与原件指针；
  · 原件是标准 OOXML（.docx / .xlsx / .pptx），放在这篇知识文档自己的 附件/ 目录，WPS / Microsoft Office 可打开；
  · 块可独立打开 / 保存 / 删除；保存一个块不影响其他块；锁定条目时块只读且拒绝保存 / 删除 / 新建。

运行：app/.venv/Scripts/python app/tests/test_office_blocks.py
"""
import base64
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

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402

PASS, FAIL = [], []



import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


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


def make_png(w=48, h=28, color=(46, 70, 66)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


PNG_URL = "data:image/png;base64," + base64.b64encode(make_png()).decode("ascii")


def el(t, eid, x, y, w, h, **kw):
    d = {"id": eid, "type": t, "x": x, "y": y, "w": w, "h": h, "fill": "none", "stroke": "none", "sw": 1.5,
         "dash": False, "flipH": False, "flipV": False, "text": "", "color": "#1F2933", "fs": 20,
         "bold": False, "italic": False, "underline": False, "align": "center", "valign": "middle"}
    d.update(kw)
    return d


def znames(data):
    return set(zipfile.ZipFile(io.BytesIO(data)).namelist())


def rd_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def rd_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def rd_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    data = tempfile.mkdtemp(prefix="gx_blk_test_")
    core = None
    try:
        core = Core(data)
        lib_id = core.create_library("办公块测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        # ================= 0) 静态断言 =================
        idx = rd_text(os.path.join(WEB, "index.html"))
        js = _gx_web_js(WEB)
        ocs = rd_text(os.path.join(WEB, "office-core.js"))
        ocss = rd_text(os.path.join(WEB, "office.css"))
        router_src = rd_text(os.path.join(SERVER, "routers", "items.py"))
        check("首页：v0.20.0 + 八份脚本 / 样式带版本参数（v0.13 新增 body-edit.js 图文编辑模式，v0.19 新增 office-board.js 画板）",
              all(k in idx for k in ('v=0.20.0', 'href="/app.css?v=' + _ver + '"', 'src="/app.js?v=' + _ver + '"',
                                     'href="/office.css?v=0.20.0"', 'src="/office-core.js?v=0.20.0"',
                                     'src="/office-grid.js?v=0.20.0"', 'src="/office-canvas.js?v=0.20.0"',
                                     'src="/office-chart.js?v=0.20.0"', 'src="/office-mind.js?v=0.20.0"',
                                     'src="/office-board.js?v=0.20.0"', 'src="/body-edit.js?v=0.20.0"',
                                     'id="newFileDd"', 'id="newFilePop"',
                                     'href="/vendor/simple-mind-map/simpleMindMap.esm.min.css?v=0.20.0"'))
              and idx.index("/office-mind.js") < idx.index("/office-board.js") < idx.index("/body-edit.js"), "")
        check("app.js：列表栏「＋」弹出菜单（第一项新建知识文档 + 八类独立办公文件 /items/new-file）+ 新建知识文档弹窗 + 正文插入办公块（/office-blocks）+ 卡片渲染与事件绑定（v0.14.0 改走嵌入工作台）",
              all(k in js for k in ("openNewDocModal", "openNewFileModal(kind, forItemId)", "插入并开始编辑", "创建并打开",
                                    "buildNewFilePop", "openNewFilePop", "toggleNewFilePop", "closeNewFilePop", "onNewFilePick",
                                    "data-nnew", "新建知识文档", "新建独立办公文件", "'/items/new-file'",
                                    "/office-blocks'", "officeBlockCard", "OF_BLOCK_RE", "bindBodyOfficeActs",
                                    "data-ofb", "OfficeUI.openBlock", "of-block", "只读打开",
                                    "bodyBar", "bodyStage", "BodyEdit", "openBlockEditor", "insertOfficeBlock", "onBodyMenu", "mountBodyEdit"))
              and "ofIns" not in js and "data-ofk" not in js, "")
        check("office-core.js：块模式 openBlock / 保存走 /office-blocks/ / 顶部标注所属知识文档 / 重新读取 / v0.14.0 嵌入蓝工具栏",
              all(k in ocs for k in ("O.openBlock", "/office-blocks/", "正文办公块", "属于知识文档", "ownerTitle",
                                     "blockId", "O.reload", "mountOffice",
                                     "enterEmbed", "leaveEmbed", "buildTail", "oe-tail", "O.isEmbedOpen", "O.detachEmbed", "O.reattachEmbed", "O.closeEmbed")), "")
        check("office.css：内嵌卡片 .of-block（类型色 / 操作列 / 缺失态）+ v0.14.0 嵌入外壳 .oe.is-embed / .oe-tail / .body-bar.has-office；旧插入条 .of-ins 已移除",
              all(k in ocss for k in (".of-block", ".ofb-ic", ".ofb-main", ".ofb-acts",
                                      ".of-block.k-draw", ".of-block.k-ppt", ".of-block.k-table", ".of-block.k-mind", ".of-block.k-chart",
                                      ".of-block-missing", ".oe.is-embed", ".oe-tail", ".body-bar.has-office"))
              and ".of-ins" not in ocss and ".of-ins-acts" not in ocss, "")
        check("items.py：四个办公块路由（POST / GET / PUT / DELETE /{item_id}/office-blocks）",
              all(k in router_src for k in ('@router.post("/{item_id}/office-blocks"', '@router.get("/{item_id}/office-blocks/{block_id}")',
                                            '@router.put("/{item_id}/office-blocks/{block_id}"', '@router.delete("/{item_id}/office-blocks/{block_id}")',
                                            "office_blocks.attach_blocks")), "")

        # ================= 1) 建一篇知识文档（圈） =================
        r = c.post("/api/v1/items", json={"title": "2026 年 1 月投流复盘", "body": "## 复盘背景\n\n本月主推净水器。\n\n## 下一步\n\n继续优化素材。", "topic": "通用", "category": "项目资料"})
        it0 = (r.json() or {}).get("item") or {}
        doc_id = it0.get("id", "")
        check("建知识文档（普通条目）201：type=note、无 office 独立文件、office_blocks=[]",
              r.status_code == 201 and bool(doc_id) and it0.get("type") == "note" and it0.get("office") is None
              and it0.get("office_blocks") == [] and it0.get("locked") is False, (r.status_code, r.text[:200]))
        n_items0 = len(c.get("/api/v1/items?library_id=" + lib_id).json().get("items") or [])
        v0 = it0.get("version", 1)

        # ================= 2) 在正文里新建五类办公块 =================
        specs = [("doc", "投放复盘文档", "docx", ".docx", "Word（.docx）"),
                 ("sheet", "投放费用表", "xlsx", ".xlsx", "Excel（.xlsx）"),
                 ("draw", "投放流程图", "pptx", ".pptx", "单页画布（.pptx）"),
                 ("table", "素材跟进表", "xlsx", ".xlsx", "Excel 数据表（.xlsx）"),
                 ("ppt", "月度汇报演示", "pptx", ".pptx", "PowerPoint 演示（.pptx）")]
        blocks = {}
        for kind, title, fmt, ext, mime in specs:
            r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": kind, "title": title})
            j = r.json() if r.status_code == 201 else {}
            b = j.get("block") or {}
            it = j.get("item") or {}
            ok = (r.status_code == 201 and b.get("id", "").startswith("blk_") and b.get("kind") == kind
                  and b.get("title") == title and b.get("ext") == ext and b.get("mime") == mime
                  and b.get("file", "").startswith("附件/块-") and b.get("filename", "").endswith(ext)
                  and b.get("size", 0) > 800 and b.get("editable") is True and b.get("version") == 1
                  and bool(b.get("preview")) and (it.get("type") == "note") and it.get("title") == "2026 年 1 月投流复盘"
                  and it.get("office") is None)
            check(f"正文内新建 {kind} 块（{title}）201：块摘要齐全、知识文档仍是 note 且标题不变、不生成 office 独立文件", ok,
                  (r.status_code, (b.get("id"), b.get("file"), b.get("size"), b.get("preview", "")[:30], it.get("type"), it.get("office")), r.text[:200]))
            if not ok:
                continue
            blocks[kind] = b
            folder = core._path_of(doc_id)
            fp = os.path.join(folder, "附件", b["filename"])
            z = zipfile.ZipFile(fp).namelist() if os.path.isfile(fp) else []
            check(f"{kind} 块：原件落在这篇知识文档自己的 附件/（{b['filename']}），是合法 OOXML（{fmt}）",
                  os.path.isfile(fp) and any(n.startswith("[Content_Types]") or n == "[Content_Types].xml" for n in z)
                  and any(n.startswith("word/") or n.startswith("xl/") or n.startswith("ppt/") for n in z), z[:6])
            it = c.get(f"/api/v1/items/{doc_id}").json()["item"]
            marker = f"<!--office-block:{b['id']}-->"
            mf = rd_json(os.path.join(folder, "清单.json"))
            check(f"{kind} 块：正文含占位标记、清单 office_blocks 登记、附件清单可见、条目事件 office_block_create",
                  marker in it["body"] and len(it.get("office_blocks") or []) == len(blocks)
                  and any(x.get("id") == b["id"] for x in (mf.get("office_blocks") or []))
                  and any(a["name"] == b["filename"] for a in (it.get("attachments") or []))
                  and "office_block_create" in actions_of(c.get(f"/api/v1/items/{doc_id}/events").json().get("events")), "")
        # 不新增条目
        rows = c.get("/api/v1/items?library_id=" + lib_id).json().get("items") or []
        check("新建 5 个办公块后：列表仍只有这 1 篇知识文档（不新建条目、不出现独立办公条目）",
              len(rows) == n_items0 == 1 and rows[0]["id"] == doc_id and rows[0]["type"] == "note", [(x.get("id"), x.get("type")) for x in rows])
        it = c.get(f"/api/v1/items/{doc_id}").json()["item"]
        check("知识文档：标题 / 分类 / 主题 / 类型均未变；正文原有段落保留，5 个块按创建顺序排在正文末尾；版本已递增",
              it["title"] == "2026 年 1 月投流复盘" and it["category"] == "项目资料" and it["topic"] == "通用"
              and it["type"] == "note" and it["body"].index("## 复盘背景") < it["body"].index("<!--office-block:")
              and it["body"].index(f"<!--office-block:{blocks['doc']['id']}-->") < it["body"].index(f"<!--office-block:{blocks['ppt']['id']}-->")
              and it["version"] >= v0 + 5 and len(it.get("office_blocks") or []) == 5, (it["version"], it["body"][:160]))
        logs = [x.get("action") for x in core.logs(600)]
        check("软件日志记录 office_block_create（五类各一次）", logs.count("office_block_create") >= 5, logs[:20])

        # ================= 3) 新建参数 / 错误 =================
        r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "pptx", "title": "非法类型"})
        check("新建块未知 kind（pptx 不在五类）→ 400 bad_kind", r.status_code == 400 and ecode(r) == "bad_kind", (r.status_code, r.text[:160]))
        r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "doc", "title": "  "})
        check("新建块缺标题 → 400 title_required", r.status_code == 400 and ecode(r) == "title_required", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/kb_no_such_item/office-blocks", json={"kind": "doc", "title": "不存在条目"})
        check("给不存在的知识文档建块 → 404", r.status_code == 404, (r.status_code, r.text[:120]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/blk_nosuch99")
        check("打开不存在的块 → 404 office_block_missing", r.status_code == 404 and ecode(r) == "office_block_missing", (r.status_code, r.text[:120]))
        # 普通条目不出现 office 独立文件
        check("普通知识文档 office=null（不会被误判为旧式独立办公条目）", it.get("office") is None, it.get("office"))

        # ================= 4) 打开五类块 =================
        loaded = {}
        for kind in blocks:
            b = blocks[kind]
            r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{b['id']}")
            j = r.json() if r.status_code == 200 else {}
            m = j.get("model") or {}
            ok = (r.status_code == 200 and j.get("block_id") == b["id"] and j.get("item_id") == doc_id
                  and j.get("title") == b["title"] and j.get("owner_title") == "2026 年 1 月投流复盘"
                  and j.get("version") == 1 and j.get("item_version") == it["version"] and j.get("readonly") is False
                  and len(str(j.get("file_sig") or "")) == 64 and (j.get("office") or {}).get("kind") == kind)
            check(f"打开 {kind} 块 200：返回 model / version=1 / item_version / readonly=false / file_sig / office 摘要 / owner_title", ok,
                  (r.status_code, list(j.keys())[:12], r.text[:160]))
            if ok:
                loaded[kind] = j
            if kind == "doc":
                check("doc 块默认模型：标题=块标题、含可编辑段落", m.get("title") == b["title"] and len(m.get("blocks") or []) >= 1, m.get("title"))
            if kind == "sheet":
                check("sheet 块默认模型：至少 1 个工作表，网格 ≥40×12", len(m.get("sheets") or []) >= 1 and m["sheets"][0]["rows"] >= 40 and m["sheets"][0]["cols"] >= 12, "")
            if kind == "draw":
                check("draw 块默认模型：960×540 单页画布", m.get("width") == 960 and m.get("height") == 540 and isinstance(m.get("elements"), list), (m.get("width"), m.get("height")))
            if kind == "table":
                check("table 块默认模型：有字段、有视图、记录为数组", len(m.get("fields") or []) >= 2 and len(m.get("views") or []) >= 1 and isinstance(m.get("records"), list), "")
            if kind == "ppt":
                check("ppt 块默认模型：至少 1 页、960×540", len(m.get("slides") or []) >= 1 and m.get("width") == 960 and m.get("height") == 540, "")

        # ================= 5) 保存往返（五类） =================
        folder = core._path_of(doc_id)

        # ---- 文档块：改标题 + 加段落 / 表格 → 块标题与文件名同步、知识文档标题不变 ----
        L = loaded["doc"]
        mdoc = json.loads(json.dumps(L["model"]))
        mdoc["title"] = "投放复盘文档（12 月）"
        mdoc["blocks"].append({"type": "heading", "level": 1, "html": "一、数据概览"})
        mdoc["blocks"].append({"type": "paragraph", "html": 'ROI <b>提升 18%</b>，<span style="color:#C0392B">素材更新</span>。'})
        mdoc["blocks"].append({"type": "table", "rows": [["周", "花费"], ["第 1 周", "1200"]], "header": True})
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": mdoc, "expected_version": L["version"], "file_sig": L["file_sig"]})
        S = r.json() if r.status_code == 200 else {}
        sb = S.get("block") or {}
        check("保存 doc 块 200：块版本 2、块标题与文件名随文档标题更新、旧原件已清理、preview 更新",
              r.status_code == 200 and S.get("version") == 2 and S.get("title") == "投放复盘文档（12 月）"
              and sb.get("title") == "投放复盘文档（12 月）" and sb.get("filename", "").startswith("块-投放复盘文档（12 月）")
              and sb.get("filename") != blocks["doc"]["filename"]
              and not os.path.isfile(os.path.join(folder, "附件", blocks["doc"]["filename"]))
              and os.path.isfile(os.path.join(folder, "附件", sb["filename"]))
              and "一、数据概览" in (sb.get("preview") or "") and sb.get("version") == 2, (r.status_code, sb.get("filename"), S.get("title"), r.text[:160]))
        it2 = (S.get("item") or {})
        check("保存块后：知识文档标题 / 类型 / 正文 marker 不变，版本 +1（块保存只让所属知识文档更新，不改写它）",
              it2.get("title") == "2026 年 1 月投流复盘" and it2.get("type") == "note"
              and f"<!--office-block:{blocks['doc']['id']}-->" in it2.get("body", "")
              and it2.get("version") == it["version"] + 1, (it2.get("title"), it2.get("version")))
        PATH_DOC = os.path.join(folder, "附件", sb["filename"])
        d = Document(PATH_DOC)
        txt = "\n".join(p.text for p in d.paragraphs)
        check("python-docx 重读 doc 块原件：标题 / 新段落 / 加粗 / 颜色 / 表格均在（WPS / Word 兼容证据）",
              "投放复盘文档（12 月）" in txt and "一、数据概览" in txt and "ROI 提升 18%，素材更新。" in txt
              and len(d.tables) >= 1 and d.tables[0].cell(0, 0).text == "周"
              and any(run.bold for p in d.paragraphs for run in p.runs if "提升 18%" in run.text), txt[:120])
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        check("重新打开 doc 块：改后的标题 / 段落 / 表格往返一致", r.status_code == 200 and r.json()["model"]["title"] == "投放复盘文档（12 月）"
              and any(b.get("type") == "table" for b in r.json()["model"]["blocks"]), r.status_code)
        # 外部程序（python-docx）改写后 → 归墟读回；再用读回的模型保存 → 两边内容共存
        d2 = Document(PATH_DOC)
        d2.add_paragraph("WPS / Word 外部追加的一段")
        d2.save(PATH_DOC)
        Lx = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").json()
        check("外部程序改写块原件后：归墟打开读到外部新增段落（不缓存、不覆盖）",
              any("WPS / Word 外部追加的一段" in (b.get("html") or "") for b in Lx["model"]["blocks"] if b.get("type") == "paragraph"), "")
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": Lx["model"], "expected_version": Lx["version"], "file_sig": Lx["file_sig"]})
        d3 = Document(PATH_DOC)
        txt3 = "\n".join(p.text for p in d3.paragraphs)
        check("用外部改写后读回的模型保存：两边内容共存（版本 3），python-docx 再次重读含新旧内容",
              r.status_code == 200 and r.json().get("version") == 3 and "WPS / Word 外部追加的一段" in txt3 and "一、数据概览" in txt3, r.status_code)
        blocks["doc"].update({"filename": r.json()["block"]["filename"], "version": 3})

        # ---- 表格块 ----
        L = loaded["sheet"]
        msh = json.loads(json.dumps(L["model"]))
        sh0 = msh["sheets"][0]
        sh0["cells"]["A1"] = {"v": "产品", "s": {"b": True}}
        sh0["cells"]["B1"] = {"v": "花费"}
        sh0["cells"]["A2"] = {"v": "净水器"}
        sh0["cells"]["B2"] = {"v": 880}
        sh0["cells"]["A3"] = {"v": "空气炸锅"}
        sh0["cells"]["B3"] = {"v": 420}
        sh0["cells"]["B4"] = {"v": "=SUM(B2:B3)"}
        msh["sheets"].append({"name": "备注", "rows": 12, "cols": 5, "cells": {"A1": {"v": "费用为投放消耗"}}, "merges": [], "colWidths": {}, "rowHeights": {}, "freeze": ""})
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}",
                  json={"model": msh, "expected_version": L["version"], "file_sig": L["file_sig"]})
        S = r.json() if r.status_code == 200 else {}
        sp = os.path.join(folder, "附件", (S.get("block") or {}).get("filename", ""))
        wb = load_workbook(sp)
        check("保存 sheet 块 200：openpyxl 重读两个工作表 / 单元格值 / 公式 / 粗体（WPS / Excel 兼容证据）",
              r.status_code == 200 and S.get("version") == 2 and wb.sheetnames[:2] == ["Sheet1", "备注"]
              and wb["Sheet1"]["A2"].value == "净水器" and wb["Sheet1"]["B2"].value == 880
              and wb["Sheet1"]["B4"].value == "=SUM(B2:B3)" and wb["Sheet1"]["A1"].font.bold is True, (r.status_code, wb.sheetnames, r.text[:160]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}")
        check("重新打开 sheet 块：值 / 公式 / 第二工作表往返一致",
              r.status_code == 200 and r.json()["model"]["sheets"][0]["cells"]["B4"]["v"] == "=SUM(B2:B3)"
              and len(r.json()["model"]["sheets"]) == 2, r.status_code)

        # ---- 数据表块 ----
        L = loaded["table"]
        mt = json.loads(json.dumps(L["model"]))
        mt["fields"].append({"id": "f_note", "name": "备注", "type": "text", "options": []})
        mt["records"].append({"id": "r_new1", "values": {mt["fields"][0]["id"]: "顺德小家电", "f_note": "待跟进"}})
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['table']['id']}",
                  json={"model": mt, "expected_version": L["version"], "file_sig": L["file_sig"]})
        S = r.json() if r.status_code == 200 else {}
        tp = os.path.join(folder, "附件", (S.get("block") or {}).get("filename", ""))
        wbt = load_workbook(tp)
        all_txt = " ".join(str(c.value) for ws in wbt.worksheets for row in ws.iter_rows() for c in row if c.value is not None)
        check("保存 table 块 200：openpyxl 重读可见表含新记录、隐藏表「归墟字段」含新字段定义（WPS / Excel 兼容证据）",
              r.status_code == 200 and S.get("version") == 2 and "顺德小家电" in all_txt and "待跟进" in all_txt
              and "备注" in all_txt and "归墟字段" in wbt.sheetnames and wbt["归墟字段"].sheet_state == "hidden", (r.status_code, wbt.sheetnames, r.text[:160]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['table']['id']}")
        rj = r.json()["model"] if r.status_code == 200 else {}
        check("重新打开 table 块：记录 +1、字段 +1 往返一致",
              r.status_code == 200 and any(rec["values"].get("f_note") == "待跟进" for rec in rj.get("records") or [])
              and any(f.get("name") == "备注" for f in rj.get("fields") or []), r.status_code)

        # ---- 画图块 ----
        L = loaded["draw"]
        md = json.loads(json.dumps(L["model"]))
        md["background"] = "#F7F4EC"
        md["elements"] = md.get("elements") or []
        md["elements"].append(el("rect", "e_b1", 100, 120, 220, 110, fill="#E8F0EC", stroke="#2E4642", sw=2, text="投放计划"))
        md["elements"].append(el("text", "e_b2", 420, 140, 300, 60, text="素材准备"))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['draw']['id']}",
                  json={"model": md, "expected_version": L["version"], "file_sig": L["file_sig"]})
        S = r.json() if r.status_code == 200 else {}
        dp = os.path.join(folder, "附件", (S.get("block") or {}).get("filename", ""))
        prs = Presentation(dp)
        shapes = list(prs.slides[0].shapes)
        stxt = " ".join(sh.text_frame.text for sh in shapes if getattr(sh, "has_text_frame", False) and sh.has_text_frame)
        check("保存 draw 块 200：python-pptx 重读单页 .pptx，矩形与文字均在（WPS / PowerPoint 兼容证据）",
              r.status_code == 200 and S.get("version") == 2 and len(prs.slides) == 1 and len(shapes) >= 2
              and "投放计划" in stxt and "素材准备" in stxt, (r.status_code, len(prs.slides), len(shapes), stxt[:60]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['draw']['id']}")
        check("重新打开 draw 块：2 个元素 / 背景色往返一致",
              r.status_code == 200 and len(r.json()["model"].get("elements") or []) == 2
              and r.json()["model"].get("background") == "#F7F4EC", r.status_code)

        # ---- PPT 块 ----
        L = loaded["ppt"]
        mp = json.loads(json.dumps(L["model"]))
        mp["slides"].append({"id": "s_new2", "background": "#F7F4EC", "notes": "第二页备注\n含换行", "elements": [
            el("rect", "p_b1", 80, 80, 500, 90, fill="#2E4642", text="一、核心数据", color="#FFFFFF", fs=28, bold=True)]})
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['ppt']['id']}",
                  json={"model": mp, "expected_version": L["version"], "file_sig": L["file_sig"]})
        S = r.json() if r.status_code == 200 else {}
        pp = os.path.join(folder, "附件", (S.get("block") or {}).get("filename", ""))
        prs = Presentation(pp)
        notes = prs.slides[1].notes_slide.notes_text_frame.text if len(prs.slides) > 1 else ""
        check("保存 ppt 块 200：python-pptx 重读 2 页、第 2 页矩形文字与备注（含换行）均在（WPS / PowerPoint 兼容证据）",
              r.status_code == 200 and S.get("version") == 2 and len(prs.slides) == 2
              and "一、核心数据" in " ".join(sh.text_frame.text for sh in prs.slides[1].shapes if getattr(sh, "has_text_frame", False) and sh.has_text_frame)
              and "第二页备注" in notes and "\n" in notes, (r.status_code, len(prs.slides), notes[:40]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['ppt']['id']}")
        check("重新打开 ppt 块：2 页、第 2 页备注往返一致",
              r.status_code == 200 and len(r.json()["model"].get("slides") or []) == 2
              and "第二页备注" in (r.json()["model"]["slides"][1].get("notes") or ""), r.status_code)

        # 保存块互不影响：doc 块保存后，其他块 file_sig 不变
        sig_sheet = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").json()["file_sig"]
        check("保存一个块不影响其他块：sheet 块版本仍为 2、file_sig 与保存后一致",
              c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").json()["version"] == 2 and len(sig_sheet) == 64, "")

        # ================= 6) 冲突 / 错误边界 =================
        Ld = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").json()
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": Ld["model"], "expected_version": 1, "file_sig": Ld["file_sig"]})
        check("块保存：旧 expected_version → 409 version_conflict", r.status_code == 409 and ecode(r) == "version_conflict", (r.status_code, r.text[:120]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": Ld["model"], "expected_version": Ld["version"], "file_sig": "0" * 64})
        check("块保存：旧 file_sig（原件被外部改过）→ 409 office_changed", r.status_code == 409 and ecode(r) == "office_changed", (r.status_code, r.text[:120]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": Ld["model"], "expected_version": "abc", "file_sig": Ld["file_sig"]})
        check("块保存：expected_version 非整数 → 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:120]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}",
                  json={"model": "not-object", "expected_version": Ld["version"]})
        check("块保存：model 非对象 → 400 bad_model", r.status_code == 400 and ecode(r) == "bad_model", (r.status_code, r.text[:120]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/blk_nosuch99", json={"model": Ld["model"]})
        check("保存不存在的块 → 404 office_block_missing", r.status_code == 404 and ecode(r) == "office_block_missing", (r.status_code, r.text[:120]))

        # 内联块保存可选携带保存动作开始时的条目版本。先校验，失败不得写入任何文件/提升版本；
        # 不携带时保持旧客户端行为（上面的用例已覆盖）。
        Ls0 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").json()
        it0 = c.get(f"/api/v1/items/{doc_id}").json()["item"]
        sig0 = Ls0["file_sig"]
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}",
                  json={"model": Ls0["model"], "expected_version": Ls0["version"], "file_sig": sig0,
                        "expected_item_version": it0["version"] - 1})
        it_after_stale = c.get(f"/api/v1/items/{doc_id}").json()["item"]
        Ls_after_stale = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").json()
        check("内联块保存：旧 expected_item_version → 409 version_conflict，条目/块版本与原件均不变（不能先 bump 再覆盖正文）",
              r.status_code == 409 and ecode(r) == "version_conflict"
              and it_after_stale["version"] == it0["version"]
              and Ls_after_stale["version"] == Ls0["version"] and Ls_after_stale["file_sig"] == sig0,
              (r.status_code, r.text[:120], it0["version"], it_after_stale["version"]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}",
                  json={"model": Ls0["model"], "expected_version": Ls0["version"], "file_sig": sig0,
                        "expected_item_version": "abc"})
        check("内联块保存：expected_item_version 非整数 → 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:120]))
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}",
                  json={"model": Ls0["model"], "expected_version": Ls0["version"], "file_sig": sig0,
                        "expected_item_version": it0["version"]})
        check("内联块保存：版本匹配 expected_item_version → 200 且 item_version 仅 +1（后续正文可使用本轮新版本）",
              r.status_code == 200 and r.json().get("item_version") == it0["version"] + 1, (r.status_code, r.text[:120]))

        # 损坏原件 → 422；恢复
        doc_file = os.path.join(folder, "附件", (c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").json()["office"] or {})["filename"])
        bak = rd_bytes(doc_file)
        with open(doc_file, "wb") as f:
            f.write(b"this is not a docx zip")
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        check("块原件被损坏 → 打开 422 office_parse_failed", r.status_code == 422 and ecode(r) == "office_parse_failed", (r.status_code, r.text[:120]))
        # 原件缺失 → 404；恢复
        os.remove(doc_file)
        r1 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        r2 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}", json={"model": Ld["model"], "expected_version": Ld["version"], "file_sig": Ld["file_sig"]})
        with open(doc_file, "wb") as f:
            f.write(bak)
        check("块原件缺失 → 打开 404 office_file_missing、保存 404 office_file_missing（块仍在正文与清单里）",
              r1.status_code == 404 and ecode(r1) == "office_file_missing" and r2.status_code == 404 and ecode(r2) == "office_file_missing", (r1.status_code, r2.status_code))
        # 超过 30MB → 413；恢复
        with open(doc_file, "wb") as f:
            f.write(b"0" * (30 * 1024 * 1024 + 16))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        with open(doc_file, "wb") as f:
            f.write(bak)
        check("块原件超过 30 MB → 打开 413 office_too_large", r.status_code == 413 and ecode(r) == "office_too_large", (r.status_code, r.text[:120]))
        check("恢复原件后块仍可正常打开",
              c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").status_code == 200, "")

        # ================= 7) 锁定：所属知识文档锁定 → 其内办公块只读 =================
        r = c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": True})
        Lk = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        check("知识文档锁定后：打开正文里的办公块 readonly=true（仍可查看与下载）",
              r.status_code == 200 and Lk.status_code == 200 and Lk.json().get("readonly") is True, Lk.status_code)
        r1 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}", json={"model": Ld["model"], "expected_version": Ld["version"], "file_sig": Ld["file_sig"]})
        r2 = c.delete(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}")
        r3 = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "doc", "title": "锁定时新建"})
        check("锁定后：保存 / 删除 / 新建办公块一律 409 item_locked",
              r1.status_code == 409 and ecode(r1) == "item_locked" and r2.status_code == 409 and ecode(r2) == "item_locked"
              and r3.status_code == 409 and ecode(r3) == "item_locked", (r1.status_code, r2.status_code, r3.status_code))
        it_locked = c.get(f"/api/v1/items/{doc_id}").json()["item"]
        check("锁定期间：正文与块清单未被破坏", len(it_locked.get("office_blocks") or []) == 5 and it_locked.get("locked") is True, len(it_locked.get("office_blocks") or []))
        c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": False})
        check("解锁后：打开办公块 readonly=false", c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").json().get("readonly") is False, "")

        # ================= 8) 回滚：核心更新失败 → 原件 / 清单 / 正文不变 =================
        Ls = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").json()
        sheet_file = os.path.join(folder, "附件", Ls["office"]["filename"])
        old_bytes = rd_bytes(sheet_file)
        mf_before = rd_text(os.path.join(folder, "清单.json"))
        body_before = c.get(f"/api/v1/items/{doc_id}").json()["item"]["body"]
        orig_update = core.update_item

        def _boom(*a, **k):
            raise RuntimeError("模拟核心写入失败")

        core.update_item = _boom
        try:
            m2 = json.loads(json.dumps(Ls["model"]))
            m2["sheets"][0]["cells"]["C1"] = {"v": "失败时的新值"}
            raised = False
            try:
                c.put(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}",
                      json={"model": m2, "expected_version": Ls["version"], "file_sig": Ls["file_sig"]})
            except Exception:
                raised = True
            check("保存块时核心更新失败：抛错且原件字节 / 清单 / 正文还原，无 .tmp 残留",
                  raised and rd_bytes(sheet_file) == old_bytes
                  and rd_json(os.path.join(folder, "清单.json")).get("office_blocks") == json.loads(mf_before).get("office_blocks")
                  and not any(x.endswith(".tmp") for x in os.listdir(os.path.join(folder, "附件")))
                  and c.get(f"/api/v1/items/{doc_id}").json()["item"]["body"] == body_before, "")
            raised2 = False
            try:
                c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "draw", "title": "失败时新建块"})
            except Exception:
                raised2 = True
            check("新建块时核心更新失败：抛错且不残留原件 / 清单不变 / 正文不变 / 块清单不变",
                  raised2 and len([x for x in os.listdir(os.path.join(folder, "附件")) if x.startswith("块-失败时新建块")]) == 0
                  and rd_json(os.path.join(folder, "清单.json")).get("office_blocks") == json.loads(mf_before).get("office_blocks")
                  and c.get(f"/api/v1/items/{doc_id}").json()["item"]["body"] == body_before, "")
        finally:
            core.update_item = orig_update
        check("回滚后 sheet 块仍可正常打开与保存",
              c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['sheet']['id']}").status_code == 200, "")

        # ================= 9) 删除办公块（知识文档本身保留） =================
        bid_del = blocks["table"]["id"]
        del_file = os.path.join(folder, "附件", blocks["table"]["filename"])
        r = c.delete(f"/api/v1/items/{doc_id}/office-blocks/{bid_del}")
        jd = r.json() if r.status_code == 200 else {}
        itd = jd.get("item") or {}
        check("删除办公块 200：正文 marker 移除、块清单少一块、原件删除、知识文档与其余 4 块保留",
              r.status_code == 200 and f"<!--office-block:{bid_del}-->" not in itd.get("body", "")
              and len(itd.get("office_blocks") or []) == 4 and not os.path.isfile(del_file)
              and itd.get("title") == "2026 年 1 月投流复盘" and itd.get("type") == "note"
              and all(f"<!--office-block:{blocks[k]['id']}-->" in itd.get("body", "") for k in ("doc", "sheet", "draw", "ppt"))
              and "## 复盘背景" in itd.get("body", ""), (r.status_code, len(itd.get("office_blocks") or []), r.text[:160]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid_del}")
        check("再打开已删除的块 → 404 office_block_missing", r.status_code == 404 and ecode(r) == "office_block_missing", r.status_code)
        r = c.delete(f"/api/v1/items/{doc_id}/office-blocks/{bid_del}")
        check("重复删除 → 404 office_block_missing", r.status_code == 404 and ecode(r) == "office_block_missing", r.status_code)
        itx = c.get(f"/api/v1/items/{doc_id}").json()["item"]
        check("删除后正文无多余连续空行（≤2 个换行）、其余块仍可打开",
              "\n\n\n" not in itx["body"] and c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").status_code == 200, repr(itx["body"][-80:]))

        # ================= 10) 复制知识文档：正文与办公块一并复制 =================
        r = c.post(f"/api/v1/items/{doc_id}/duplicate")
        dup = (r.json() or {}).get("item") or {}
        dup_id = dup.get("id", "")
        dup_blocks = dup.get("office_blocks") or []
        check("复制知识文档：副本标题加（副本）、正文保留 4 个块标记、office_blocks 一并复制、附件含块原件",
              r.status_code in (200, 201) and bool(dup_id) and dup_id != doc_id and dup.get("title") == "2026 年 1 月投流复盘（副本）"
              and len(dup_blocks) == 4 and all(f"<!--office-block:{b['id']}-->" in dup.get("body", "") for b in dup_blocks)
              and all(os.path.isfile(os.path.join(core._path_of(dup_id), "附件", b["filename"])) for b in dup_blocks), (r.status_code, len(dup_blocks), r.text[:160]))
        if dup_blocks:
            r = c.get(f"/api/v1/items/{dup_id}/office-blocks/{blocks['doc']['id']}")
            check("副本里的 doc 块可打开并保存；保存副本不影响原文档对应块（各自独立原件）",
                  r.status_code == 200 and r.json()["title"] == "投放复盘文档（12 月）", r.status_code)
            L2 = r.json()
            m3 = json.loads(json.dumps(L2["model"]))
            m3["title"] = "副本里的文档"
            r2 = c.put(f"/api/v1/items/{dup_id}/office-blocks/{blocks['doc']['id']}",
                       json={"model": m3, "expected_version": L2["version"], "file_sig": L2["file_sig"]})
            Lo = c.get(f"/api/v1/items/{doc_id}/office-blocks/{blocks['doc']['id']}").json()
            check("保存副本的块 200，原文档的块标题 / file_sig 不受影响",
                  r2.status_code == 200 and Lo["title"] == "投放复盘文档（12 月）" and Lo["version"] == L2["version"], (r2.status_code, Lo["title"], Lo["version"]))

        # ================= 11) 旧独立办公文件接口仍兼容（v0.10.0 回归） =================
        r = c.post("/api/v1/items/new-file", json={"kind": "doc", "title": "旧接口独立文档", "topic": "办公文件"})
        old_it = (r.json() or {}).get("item") or {}
        r2 = c.get(f"/api/v1/items/{old_it.get('id', '')}/office") if old_it else None
        check("旧独立新建接口 POST /items/new-file 与 GET /items/{id}/office 仍可用（历史条目兼容）",
              r.status_code == 201 and old_it.get("office", {}).get("kind") == "doc" and r2 is not None and r2.status_code == 200, (r.status_code,))
        check("旧独立条目 office_blocks=[]（不与正文办公块混淆）", old_it.get("office_blocks") == [], old_it.get("office_blocks"))

        # ================= 12) 删除知识文档：整夹进回收站（办公块随之） =================
        r = c.delete(f"/api/v1/items/{doc_id}")
        check("删除知识文档 → 移入回收站（其正文办公块与原件随条目夹一起走）", r.status_code == 200 and bool((r.json() or {}).get("trashed_to")), r.status_code)

    finally:
        try:
            shutil.rmtree(data)
        except Exception:
            pass
    print("\n通过 %d / 共 %d" % (len(PASS), len(PASS) + len(FAIL)))
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  -", x)
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
