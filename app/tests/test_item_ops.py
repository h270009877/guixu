# -*- coding: utf-8 -*-
"""归墟 v0.12.0 · 条目快捷操作（锁定 / 复制 / 移入回收站）+ 新建办公文件（旧四类接口保留）+ 正文大纲 回归测试。

不连接运行中的服务与互联网：使用临时数据目录 + 测试客户端（TestClient）逐项验证
  锁定：manifest.locked 落盘（不改 正文.md 与其 content_hash）、重复锁定幂等、条目事件追加 lock/unlock、
       锁定后 PATCH 409 item_locked、DELETE 409 item_locked、解锁后恢复可编辑；
  复制：标题加「（副本）」，保留 类型 / 分类 / 主题 / 标签 / 正文 / 附件，不复制锁定状态，原条目不受影响；
  移入回收站：整夹移动到 <库>/99_回收站/<原名>__deleted_<时间戳>，摘索引、列表与 get 不再返回、
       reindex 不会把回收站条目重新索引、_path_of 找不到、回收站内条目事件追加 delete 且哈希链完好；
  新建办公文件：docx / xlsx（含内嵌 PNG 图表，chart=false 可关）/ csv（UTF-8 BOM）/ chart（PNG），
       关键 OOXML 结构（[Content_Types].xml、word/document.xml、xl/workbook.xml、
       xl/drawings/drawing1.xml、xl/media/image1.png）；附件下载接口
       GET /items/{id}/file/附件/...：正确 MIME + attachment + nosniff；
       目录穿越 / 非 附件 目录 / 非白名单后缀 一律 404；attachments 清单只列白名单文件；
  前端静态断言：静态资源版本、右键菜单 / 悬停按钮 / 新建文件弹窗 / 正文大纲关键标识。

运行：app/.venv/Scripts/python app/tests/test_item_ops.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import item_ops, office_create          # noqa: E402


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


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


def main():
    web = os.path.normpath(os.path.join(SERVER, "..", "web"))
    idx = open(os.path.join(web, "index.html"), encoding="utf-8").read()
    js = _web_js()
    css = open(os.path.join(web, "app.css"), encoding="utf-8").read()

    # ---------- 0) 前端静态断言 ----------
    check("首页：静态资源版本 v=0.26.0 + 新建文件按钮 + 锁 / 解锁图标 + 办公编辑器脚本样式",
          all(k in idx for k in ('href="/app.css?v=' + _ver + '"', 'src="/app.js?v=' + _ver + '"', 'id="btnNewFile"', 'id="newFileDd"', 'id="newFilePop"',
                                 'id="i-lock"', 'id="i-unlock"',
                                 'href="/office.css?v=0.20.0"', 'src="/office-core.js?v=0.20.0"',
                                 'src="/office-grid.js?v=0.20.0"', 'src="/office-canvas.js?v=0.20.0"',
                                 'src="/office-chart.js?v=0.20.0"', 'src="/office-mind.js?v=0.20.0"',
                                 'src="/office-board.js?v=0.20.0"',
                                 'href="/vendor/simple-mind-map/simpleMindMap.esm.min.css?v=0.20.0"',
                                 'id="i-undo"', 'id="i-redo"', 'id="i-pen"', 'id="i-chart"', 'id="i-mind"', 'id="i-board"')), "")
    check("前端：右键菜单（语雀式分组：图标 + 文字 + 分隔线）+ 动作分发；悬停快捷图标已删除",
          all(k in js for k in ("openItemMenu", "closeItemMenu", "runItemAction", "exportItemById",
                                "'/duplicate'", "'/lock'", "export-md", "export-note",
                                "contextmenu", "ctx-menu", "ctx-hint", "复制为新条目", "导出 Markdown",
                                "导出图文笔记（HTML）", "锁定条目", "移入回收站", "menu-open"))
          and 'data-liact' not in js and 'li-acts' not in js and 'runListAction' not in js, "")
    check("前端：锁定态的编辑拦截（详情 / 右键菜单）",
          all(k in js for k in ("item.locked", "btnUnlock", "lock-row", "已锁定，先解锁",
                                "条目已锁定：请先解锁后再编辑", "条目已锁定：请先解锁后再删除")), "")
    check("前端：正文内办公块八类 + v0.14.0 列表栏「＋」弹出菜单（新建知识文档 + 八类独立办公文件）+ 正文工作台（蓝工具栏「菜单 ▾」+ 图文编辑模式 + 卡片渲染 / 打开 / 删除，旧 ofIns 插入条与蓝栏「插入 ▾」均已删除）",
          all(k in js for k in ("NEWFILE_KINDS", "openNewDocModal", "openNewFileModal(kind, forItemId)", "data-nfk",
                                "buildNewFilePop", "openNewFilePop", "toggleNewFilePop", "closeNewFilePop", "onNewFilePick",
                                "data-nnew", "新建知识文档", "新建独立办公文件", "'/items/new-file'",
                                "文档", "表格", "图表", "数据表", "思维导图", "画板", "画图", "PPT",
                                "doc: { label: '文档', ext: '.docx'", "sheet: { label: '表格', ext: '.xlsx'",
                                "chart: { label: '图表', ext: '.xlsx'", "draw: { label: '画图', ext: '.pptx'",
                                "table: { label: '数据表', ext: '.xlsx'", "mind: { label: '思维导图', ext: '.xmind'",
                                "board: { label: '画板', ext: '.drawio', icon: 'i-board'",
                                "ppt: { label: 'PPT', ext: '.pptx'", "插入并开始编辑", "创建并打开", "nfFmt", "nfDesc", "nfTitle", "nfGo",
                                "/office-blocks'", "officeBlockCard", "OF_BLOCK_RE", "bindBodyOfficeActs",
                                "data-ofb", "OfficeUI.openBlock", "of-block", "bodyBar", "bodyStage", "BodyEdit", "openBlockEditor",
                                "insertOfficeBlock", "onBodyMenu", "mountBodyEdit", "onOfficeEmbedClosed"))
          and "api('/items/new-file', { method: 'POST'" in js and "ofIns" not in js and "data-ofk" not in js, "")
    check("前端：办公编辑器脚本（文档 / 表格 / 图表 / 数据表 / 思维导图 / 画板 / 画图 / PPT 八类挂载点齐全）",
          all(k in open(os.path.join(web, "office-core.js"), encoding="utf-8").read() for k in ("OE.doc", "OfficeUI", "O.save", "O.undo", "O.ask"))
          and all(k in open(os.path.join(web, "office-grid.js"), encoding="utf-8").read() for k in ("OE.sheet", "OE.table", "evalFormula"))
          and all(k in open(os.path.join(web, "office-canvas.js"), encoding="utf-8").read() for k in ("OE.draw", "OE.ppt", "renderPageSvg", "enterPresent"))
          and all(k in open(os.path.join(web, "office-chart.js"), encoding="utf-8").read() for k in ("OE.chart", "chartSvg", "doughnut"))
          and all(k in open(os.path.join(web, "office-mind.js"), encoding="utf-8").read() for k in ("OE.mind", "/vendor/simple-mind-map/simpleMindMap.esm.min.js"))
          and all(k in open(os.path.join(web, "office-board.js"), encoding="utf-8").read() for k in ("OE.board", "templates", "edgeGeom", "boardSvgText", "exportPng")), "")
    check("样式：办公块卡片 / 新建弹窗七类卡片 / 详情办公入口 / 编辑器外壳 / v0.14.0 嵌入蓝工具栏（office.css；旧 .of-ins 已删除）",
          all(k in open(os.path.join(web, "office.css"), encoding="utf-8").read() for k in (".nf-kinds", ".nf-kind", ".nf-desc-box", ".of-hero", ".of-block", ".ofb-acts", ".oe-top", ".oe-tb",
                                ".oe-doc", ".oe-sheet", ".oe-dt", ".oe-draw", ".oe-ppt", ".cv-page", ".pp-thumb", ".pp-present",
                                ".oe-chart", ".ch-grid", ".oe-mind", ".mm-stage", ".oe.is-embed", ".oe-tail", ".body-bar.has-office"))
          and ".of-ins" not in open(os.path.join(web, "office.css"), encoding="utf-8").read(), "")
    check("前端：右侧栏大纲（生成 / 点击跳转 / 滚动高亮 / 可收起）+ 附件模块（贴底 / 无附件显示「无」）",
          all(k in js for k in ("paintOutline", "scrollToHeading", "updateTocActive", "bindTocScroll",
                                "md-toc", "toc-item", "has-toc", "gx_toc_collapsed", "doc-files",
                                "doc-file", "/file/", "MD_ASSET_PREFIX",
                                "sideFilesHtml", "sizeSideToc", "toc-files", "tf-item", "tf-none", "附件：",
                                "setDetailWide", "syncTabsPad", "detail-head", "detail-body", "--tabs-pad")), "")
    check("前端：右侧栏切换标签卡（大纲 / 附件）始终启用（v0.41.0：不再按内容高度 50% 判定）",
          all(k in js for k in ("tocTabsHtml", "toc-tab", "data-toctab", "tocCaret", "toc-tabs",
                                "measureSideToc", "applySideTocTabs", "setSideTocTab", "is-tabbed",
                                "const need = hasOutline", "tocTab"))
          and "nat.outline > H * 0.5 || nat.files > H * 0.5" not in js, "")
    check("前端：附件行「点文件名用本机默认程序打开 + 右侧独立下载按钮」（v0.12.0）",
          all(k in js for k in ("openLocalAttachment", "bindLocalOpen", "data-tflocal", "attDlBtn", "tf-row", "tf-open",
                                "tf-dl", "df-dl", "df-open", "/file/open", "已用本机默认程序打开", "#i-download")), "")
    check("前端：附件右键菜单（v0.41.0：默认程序打开 / 下载到本地（弹窗另存为）/ 定位文件位置）",
          all(k in js for k in ("openAttMenu", "closeAttMenu", "attCtxMenu", "默认程序打开", "下载到本地（弹窗另存为）",
                                "定位文件位置", "saveAttachmentAs", "revealAttachment", "/file/reveal", "data-attctx",
                                "attctx")), "")
    check("样式：右侧栏附件行下载按钮（.tf-row / .tf-dl）+ 底部附件条（.df-open / .df-dl）",
          all(k in css for k in (".tf-row{", ".tf-dl{", ".doc-file .df-open{", ".doc-file .df-dl{", ".tf-row .tf-item:hover{")), "")
    check("前端：页签栏已移出居中内容容器（#detailTabs 与 detail-body 平级，全宽白底）",
          all(k in js for k in ('<div class="detail-inner detail-head" id="detailHead">',
                                '<div class="detail-tabs" id="detailTabs" role="tablist">',
                                '<div class="detail-inner detail-body" id="detailBody">')), "")
    check("样式：语雀式右键菜单 / 右侧栏附件模块 / 新建文件弹窗 / 锁定提示段",
          all(k in css for k in (".ctx-menu", ".ctx-item", ".ctx-sep", ".li-lock",
                                 ".md-toc", ".md-wrap", ".toc-item", ".md-heading", ".doc-files",
                                 ".toc-files", ".tf-item", ".tf-none", ".tf-lb", ".md-main .doc-files",
                                 ".nf-kinds", ".nf-kind", ".lock-row", ".lock-badge"))
          and '.li-acts' not in css and '.li-act{' not in css, "")
    check("样式：右侧栏标签卡（.toc-tabs / .toc-tab 标签卡圆角描边 / .toc-tab.on 高亮 / .toc-caret / .is-tabbed 只显示选中模块）",
          all(k in css for k in (".toc-tabs{", ".md-toc.is-tabbed .toc-tabs{display:flex}", ".toc-tab{", ".toc-tab.on{",
                                 "border-radius:8px", ".toc-caret{", '.md-toc.is-tabbed[data-toctab="outline"] .toc-main',
                                 '.md-toc.is-tabbed[data-toctab="files"] .toc-files')), "")
    check("样式：页签栏全宽白底（.detail-tabs width:100% + --tabs-pad 对齐正文左缘）",
          '.detail-tabs{width:100%' in css and '--tabs-pad' in css and '.detail-inner.detail-head' in css, "")
    check("v0.18.0：折叠 / 展开信息区按钮放在标题后面（#btnInfoFold.tabs-fold 在 #detailHead 的标题行 .doc-title-row 内、h1#docTitle 之后、信息区 #detailInfo 之前；#detailTabs 不再含折叠按钮）；点击 → toggleInfoFold 切换 #detail.info-folded 只隐藏 / 显示 #detailInfo（标题始终保留）；文案在「折叠信息区 / 展开信息区」间切换；折叠状态存 localStorage gx_info_fold 刷新后保持",
          all(k in js for k in ('id="btnInfoFold"', "tabs-fold", "折叠信息区", "展开信息区", "function toggleInfoFold", "function syncInfoFold",
                                "info-folded", "doc-title-row", 'class="detail-info" id="detailInfo"', "aria-expanded", "aria-controls=\"detailInfo\"",
                                "gx_info_fold", "syncInfoFold();", "$('#btnInfoFold').onclick"))
          and js.index('id="docTitle"') < js.index('id="btnInfoFold"') < js.index('id="detailInfo"')
          and js.index('id="detailInfo"') < js.index('id="detailTabs"') < js.index('id="bodyBar"'), "")
    check("样式：折叠按钮位于标题行右端（.doc-title-row flex 标题 + 按钮 / .doc-title-row .tabs-fold 胶囊圆角 / 箭头随 aria-expanded 翻转；#detail.info-folded 只隐藏 #detailInfo，标题行与 #detailHead 不隐藏，页签栏上移 12px，折叠态按钮变浅绿提示）",
          all(k in css for k in (".doc-title-row{", ".doc-title-row .doc-title{", ".doc-title-row .tabs-fold{",
                                 ".doc-title-row .tabs-fold:hover{", '.tabs-fold[aria-expanded="true"] .ic{',
                                 "#detail.info-folded .detail-info{display:none}", "#detail.info-folded .detail-tabs{",
                                 "#detail.info-folded .tabs-fold{"))
          and "#detail.info-folded .detail-head" not in css and "#detail.info-folded .doc-title" not in css
          and "#detail.info-folded .doc-title-row" not in css, "")
    check("样式：列表紧凑化（单行省略 + 右键菜单时高亮当前行）",
          all(k in css for k in (".li-title", "text-overflow: ellipsis", ".list-row.menu-open")), "")
    check("app.js 关键函数未被意外删除（renderDetail / renderTabBody / renderList 仍在）",
          all(k in js for k in ("function renderList", "function renderDetail", "function renderTabBody")), "")

    data = tempfile.mkdtemp(prefix="gx_itemops_test_")
    core = None
    try:
        core = Core(data)
        lib = core.create_library("条目操作测试库")
        lib_id = lib["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        # ---------- 1) 基础条目 + 锁定 ----------
        r = c.post("/api/v1/items", json={"title": "锁定测试条目", "body": "# 锁定测试\n\n## 一\n\n正文 A\n\n## 二\n\n正文 B\n",
                                          "category": "测试", "topic": "快捷操作", "tags": ["锁定", "回归"]})
        it1 = (r.json() or {}).get("item") or {}
        id1 = it1.get("id", "")
        check("创建基础条目 201 且带 locked=false / attachments=[]",
              r.status_code == 201 and bool(id1) and it1.get("locked") is False and it1.get("locked_at") is None
              and it1.get("attachments") == [], (r.status_code, r.text[:200]))

        folder1 = core._path_of(id1)
        md_before = open(os.path.join(folder1, "正文.md"), "rb").read()
        hash_before = (core.get_item(id1) or {}).get("content_hash")

        r = c.post(f"/api/v1/items/{id1}/lock", json={})
        check("锁定接口缺 locked 字段 -> 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))

        r = c.post(f"/api/v1/items/{id1}/lock", json={"locked": True})
        j = r.json() if r.status_code == 200 else {}
        check("锁定条目 200 -> locked=true 且带 locked_at",
              r.status_code == 200 and (j.get("item") or {}).get("locked") is True
              and bool((j.get("item") or {}).get("locked_at")), (r.status_code, r.text[:200]))
        check("锁定后 正文.md 字节不变、content_hash 不变",
              open(os.path.join(folder1, "正文.md"), "rb").read() == md_before
              and (core.get_item(id1) or {}).get("content_hash") == hash_before, "")
        mf = json.load(open(os.path.join(folder1, "清单.json"), encoding="utf-8"))
        check("锁定状态落在 清单.json 的 locked / locked_at（不改正文 frontmatter）",
              mf.get("locked") is True and bool(mf.get("locked_at")) and "locked:" not in md_before.decode("utf-8").split("---")[1], mf.get("locked"))

        r = c.post(f"/api/v1/items/{id1}/lock", json={"locked": True})
        evs = c.get(f"/api/v1/items/{id1}/events").json().get("events") or []
        check("重复锁定幂等：仍 200 且只追加一次 lock 事件",
              r.status_code == 200 and actions_of(evs).count("lock") == 1 and "lock" in actions_of(evs), actions_of(evs))
        check("条目事件哈希链在 lock 之后依然完好", core._chain_ok(core._events(folder1)[0]) is True, "")

        r = c.get(f"/api/v1/items/{id1}")
        check("GET 详情返回 locked=true", r.status_code == 200 and (r.json().get("item") or {}).get("locked") is True, r.text[:160])
        rows = c.get("/api/v1/items").json().get("items") or []
        row1 = next((x for x in rows if x.get("id") == id1), None)
        check("GET 列表每项带 locked 字段且本条目为 true", row1 is not None and row1.get("locked") is True, row1)

        r = c.patch(f"/api/v1/items/{id1}", json={"title": "被锁后改名"})
        check("锁定后 PATCH 编辑 -> 409 item_locked", r.status_code == 409 and ecode(r) == "item_locked", (r.status_code, r.text[:160]))
        r = c.patch(f"/api/v1/items/{id1}", json={"body": "被锁后改正文"})
        check("锁定后 PATCH 正文 -> 409 item_locked", r.status_code == 409 and ecode(r) == "item_locked", (r.status_code, r.text[:160]))
        r = c.delete(f"/api/v1/items/{id1}")
        check("锁定后 DELETE -> 409 item_locked", r.status_code == 409 and ecode(r) == "item_locked", (r.status_code, r.text[:160]))
        check("被拒的删除 / 编辑未改动条目（标题与目录仍在）",
              core.get_item(id1).get("title") == "锁定测试条目" and os.path.isdir(folder1), "")

        # 锁定不影响导出
        r = c.get(f"/api/v1/items/{id1}/export", params={"format": "md"})
        check("锁定不影响导出 Markdown（200 且含标题）", r.status_code == 200 and "锁定测试条目" in r.text, (r.status_code, r.text[:120]))

        r = c.post(f"/api/v1/items/{id1}/lock", json={"locked": False})
        j = r.json() if r.status_code == 200 else {}
        evs = c.get(f"/api/v1/items/{id1}/events").json().get("events") or []
        check("解锁 200 -> locked=false / locked_at=null 且事件追加 unlock",
              r.status_code == 200 and (j.get("item") or {}).get("locked") is False
              and (j.get("item") or {}).get("locked_at") is None and "unlock" in actions_of(evs), (r.status_code, actions_of(evs)))
        logs = [x.get("action") for x in core.logs(300)]
        check("软件日志记录 item_lock / item_unlock",
              "item_lock" in logs and "item_unlock" in logs, logs[:20])

        r = c.patch(f"/api/v1/items/{id1}", json={"title": "锁定测试条目（已解锁改名）"})
        check("解锁后 PATCH 恢复正常 200", r.status_code == 200 and (r.json().get("item") or {}).get("title") == "锁定测试条目（已解锁改名）",
              (r.status_code, r.text[:160]))
        # 锁回去，供后面验证「复制不继承锁定」
        r = c.post(f"/api/v1/items/{id1}/lock", json={"locked": True})
        check("再次锁定 200", r.status_code == 200 and (r.json().get("item") or {}).get("locked") is True, r.status_code)

        # ---------- 2) 新建办公文件：四种类型 ----------
        r = c.post("/api/v1/items/new-file", json={"kind": "docx", "title": "季度复盘报告",
                                                    "content": "第一段正文内容\n# 小标题\n第二段正文内容",
                                                    "category": "报告", "topic": "复盘", "tags": ["报告", "季度"]})
        d = (r.json() or {}).get("item") or {}
        id_doc = d.get("id", "")
        att_doc = d.get("attachments") or []
        check("新建 Word 文档 201：type=doc、附件列表含 .docx、locked=false",
              r.status_code == 201 and bool(id_doc) and d.get("type") == "doc" and d.get("locked") is False
              and any(a.get("name", "").endswith(".docx") and a.get("rel", "").startswith("附件/") for a in att_doc),
              (r.status_code, r.text[:260]))
        doc_name = next((a["name"] for a in att_doc if a["name"].endswith(".docx")), "")
        check("Word 文档正文包含标题与段落，且引用了附件路径",
              ("# 季度复盘报告" in (d.get("body") or "")) and ("第一段正文内容" in (d.get("body") or ""))
              and ("附件/" + doc_name) in (d.get("body") or ""), (d.get("body") or "")[:160])
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/{doc_name}")
        raw_doc = r.content
        zf = zipfile.ZipFile(io.BytesIO(raw_doc))
        names = zf.namelist()
        doc_xml = zf.read("word/document.xml").decode("utf-8") if "word/document.xml" in names else ""
        check("下载 .docx：200 / 正确 MIME / attachment / nosniff / Cache-Control",
              r.status_code == 200
              and r.headers.get("content-type", "").startswith("application/vnd.openxmlformats-officedocument.wordprocessingml.document")
              and "attachment" in r.headers.get("content-disposition", "").lower()
              and r.headers.get("x-content-type-options") == "nosniff"
              and "private" in r.headers.get("cache-control", ""), dict(r.headers))
        check("docx 包结构：OOXML 必需部件齐全 + 标题/小标题/正文写入 document.xml",
              all(n in names for n in ("[Content_Types].xml", "_rels/.rels", "word/document.xml",
                                       "word/_rels/document.xml.rels", "word/styles.xml"))
              and "季度复盘报告" in doc_xml and "小标题" in doc_xml and "第一段正文内容" in doc_xml
              and 'w:pStyle w:val="Heading1"' in doc_xml, names)

        r = c.post("/api/v1/items/new-file", json={"kind": "xlsx", "title": "曝光点击统计",
                                                    "content": "月份,曝光,点击\n1月,1200,86\n2月,1850,132\n3月,1600,118",
                                                    "category": "报告", "topic": "数据"})
        x = (r.json() or {}).get("item") or {}
        id_xls = x.get("id", "")
        xls_name = next((a["name"] for a in (x.get("attachments") or []) if a["name"].endswith(".xlsx")), "")
        check("新建 Excel 表格 201：type=xlsx、附件含 .xlsx", r.status_code == 201 and x.get("type") == "xlsx" and bool(xls_name),
              (r.status_code, r.text[:220]))
        r = c.get(f"/api/v1/items/{id_xls}/file/附件/{xls_name}")
        raw_xls = r.content
        zx = zipfile.ZipFile(io.BytesIO(raw_xls))
        xn = zx.namelist()
        sheet1 = zx.read("xl/worksheets/sheet1.xml").decode("utf-8") if "xl/worksheets/sheet1.xml" in xn else ""
        png_x = zx.read("xl/media/image1.png") if "xl/media/image1.png" in xn else b""
        check("下载 .xlsx：200 + 正确 MIME",
              r.status_code == 200 and r.headers.get("content-type", "").startswith(
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), (r.status_code, dict(r.headers)))
        check("xlsx 包结构：workbook / styles / sheet1 / 内嵌柱状图 drawing + media/image1.png",
              all(n in xn for n in ("[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/styles.xml",
                                    "xl/worksheets/sheet1.xml", "xl/worksheets/_rels/sheet1.xml.rels",
                                    "xl/drawings/drawing1.xml", "xl/drawings/_rels/drawing1.xml.rels",
                                    "xl/media/image1.png"))
              and png_x[:8] == b"\x89PNG\r\n\x1a\n" and "r:embed" in zx.read("xl/drawings/drawing1.xml").decode("utf-8"),
              xn)
        check("xlsx 表格内容：表头与数据写入 sheet1，表头样式加粗（s=1）",
              all(k in sheet1 for k in ("月份", "曝光", "点击", "2月", "1850")) and 's="1"' in sheet1, sheet1[:200])
        check("xlsx 正文含 Markdown 预览表", "| 月份 | 曝光 | 点击 |" in (x.get("body") or ""), (x.get("body") or "")[:160])

        r = c.post("/api/v1/items/new-file", json={"kind": "xlsx", "title": "无图表表格", "content": "A,B\n1,2", "topic": "数据", "chart": False})
        x2 = (r.json() or {}).get("item") or {}
        x2_name = next((a["name"] for a in (x2.get("attachments") or []) if a["name"].endswith(".xlsx")), "")
        raw2 = c.get(f"/api/v1/items/{x2.get('id')}/file/附件/{x2_name}").content
        n2 = zipfile.ZipFile(io.BytesIO(raw2)).namelist()
        check("Excel 关闭图表开关（chart=false）时不生成 drawing 与 media",
              r.status_code == 201 and "xl/media/image1.png" not in n2 and "xl/drawings/drawing1.xml" not in n2
              and "xl/worksheets/sheet1.xml" in n2, n2)

        r = c.post("/api/v1/items/new-file", json={"kind": "csv", "title": "客户名单", "content": "姓名,城市,等级\n张三,佛山,重点\n李四,广州,普通",
                                                    "topic": "客户"})
        v = (r.json() or {}).get("item") or {}
        id_csv = v.get("id", "")
        csv_name = next((a["name"] for a in (v.get("attachments") or []) if a["name"].endswith(".csv")), "")
        check("新建 CSV 数据表 201：type=csv、附件含 .csv", r.status_code == 201 and v.get("type") == "csv" and bool(csv_name),
              (r.status_code, r.text[:220]))
        r = c.get(f"/api/v1/items/{id_csv}/file/附件/{csv_name}")
        raw_csv = r.content
        check("下载 .csv：text/csv + UTF-8 BOM + CRLF + 数据完整",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("text/csv")
              and raw_csv.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw_csv
              and "张三,佛山,重点" in raw_csv.decode("utf-8-sig"), (r.status_code, raw_csv[:60]))

        r = c.post("/api/v1/items/new-file", json={"kind": "chart", "title": "月度销量图", "content": "1月,1200\n2月,1850\n3月,1600\n4月,2400",
                                                    "topic": "图表"})
        ch = (r.json() or {}).get("item") or {}
        id_chart = ch.get("id", "")
        ch_name = next((a["name"] for a in (ch.get("attachments") or []) if a["name"].endswith(".png")), "")
        check("新建图表 201：type=chart、附件为 .png、正文内嵌本地图片引用",
              r.status_code == 201 and ch.get("type") == "chart" and bool(ch_name)
              and ("![月度销量图" in (ch.get("body") or "")) and ("附件/" + ch_name) in (ch.get("body") or "")
              and "1月：1200" in (ch.get("body") or ""), (r.status_code, r.text[:240]))
        r = c.get(f"/api/v1/items/{id_chart}/file/附件/{ch_name}")
        raw_png = r.content
        check("下载 .png 图表：image/png + PNG 文件头 + 合法尺寸（IHDR 640×360）",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("image/png")
              and raw_png[:8] == b"\x89PNG\r\n\x1a\n" and png_x[:8] == b"\x89PNG\r\n\x1a\n"
              and raw_png[12:16] == b"IHDR" and int.from_bytes(raw_png[16:20], "big") == 640,
              (r.status_code, raw_png[:24]))
        r = c.get(f"/api/v1/items/{id_chart}/asset/附件/{ch_name}")
        check("图表附件也可通过 /asset 预览接口显示（image/png）",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("image/png"), (r.status_code, r.headers.get("content-type")))

        # 参数校验与文件名清洗
        r = c.post("/api/v1/items/new-file", json={"kind": "pdf", "title": "x"})
        check("新建文件 kind 非法 -> 400 bad_kind", r.status_code == 400 and ecode(r) == "bad_kind", (r.status_code, r.text[:140]))
        r = c.post("/api/v1/items/new-file", json={"kind": "docx", "title": "   "})
        check("新建文件标题为空 -> 400 title_required", r.status_code == 400 and ecode(r) == "title_required", (r.status_code, r.text[:140]))
        r = c.post("/api/v1/items/new-file", json={"kind": "csv", "title": "报告/测试:版*?.csv", "content": "A,B\n1,2", "topic": "数据"})
        sf = (r.json() or {}).get("item") or {}
        sf_att = (sf.get("attachments") or [{}])[0].get("name", "")
        check("文件名清洗：去掉 / : * ? 等非法字符且后缀仍为 .csv",
              r.status_code == 201 and sf_att.endswith(".csv") and not any(ch in sf_att for ch in '/\\:*?"<>|'), sf_att)
        r = c.post("/api/v1/items/new-file", json={"kind": "csv", "title": "空内容回退默认表", "content": "", "topic": "数据"})
        dv = (r.json() or {}).get("item") or {}
        dv_name = next((a["name"] for a in (dv.get("attachments") or []) if a["name"].endswith(".csv")), "")
        dv_raw = c.get(f"/api/v1/items/{dv.get('id')}/file/附件/{dv_name}").content.decode("utf-8-sig")
        check("CSV 空内容回退默认示例表（非空、含表头）", r.status_code == 201 and len(dv_raw.splitlines()) >= 2, dv_raw[:80])

        dl = [x.get("action") for x in core.logs(400)]
        check("软件日志记录 office_create，且新建条目事件含 office_create",
              "office_create" in dl and "office_create" in actions_of(c.get(f"/api/v1/items/{id_doc}/events").json().get("events")), dl[:12])

        # 直接校验解析器限额（防超大粘贴）
        h, rows = office_create.parse_delimited("\n".join(f"r{i},{i}" for i in range(400)))
        hh, _rr = office_create.parse_delimited("a,b," + ",".join(str(i) for i in range(60)))
        check("parse_delimited 限额：数据行最多 200（含表头共 201 行）、列最多 26",
              h == ["r0", "0"] and len(rows) == 200 and len(hh) == 26, (len(rows), len(hh)))

        # ---------- 3) 复制条目 ----------
        r = c.post(f"/api/v1/items/{id_doc}/lock", json={"locked": True})
        check("复制前先把 Word 文档条目锁定（用于验证副本不继承锁定）",
              r.status_code == 200 and (r.json().get("item") or {}).get("locked") is True, r.status_code)
        r = c.post(f"/api/v1/items/{id_doc}/duplicate")
        dup = (r.json() or {}).get("item") or {}
        id_dup = dup.get("id", "")
        dup_att = [a.get("name") for a in (dup.get("attachments") or [])]
        src = core.get_item(id_doc)
        check("复制条目 201：新 id、标题加「（副本）」、不继承锁定、类型/分类/主题/标签保留",
              r.status_code == 201 and bool(id_dup) and id_dup != id_doc
              and dup.get("title") == "季度复盘报告（副本）" and dup.get("locked") is False
              and dup.get("type") == "doc" and dup.get("category") == "报告" and dup.get("topic") == "复盘"
              and dup.get("tags") == ["报告", "季度"], (r.status_code, r.text[:300]))
        check("复制条目：正文相同 + 附件一并复制且字节一致",
              dup.get("body") == src.get("body") and dup_att == [doc_name]
              and c.get(f"/api/v1/items/{id_dup}/file/附件/{doc_name}").content == raw_doc
              and os.path.isfile(os.path.join(core._path_of(id_dup), "附件", doc_name)), (dup_att, doc_name))
        check("复制后原条目仍为锁定状态、不受影响",
              item_ops.is_locked(core, id_doc) is True and core.get_item(id_doc).get("title") == "季度复盘报告", "")
        r2 = c.patch(f"/api/v1/items/{id_dup}", json={"title": "副本可直接编辑"})
        check("副本未锁定 -> 可 PATCH 200", r2.status_code == 200 and (r2.json().get("item") or {}).get("title") == "副本可直接编辑",
              (r2.status_code, r2.text[:160]))
        dup_ev = actions_of(c.get(f"/api/v1/items/{id_dup}/events").json().get("events"))
        check("副本条目事件含 create 与 duplicate（记录来源 from）",
              "create" in dup_ev and "duplicate" in dup_ev, dup_ev)
        ev_dup = c.get(f"/api/v1/items/{id_dup}/events").json().get("events") or []
        dup_det = next((e.get("detail") for e in ev_dup if e.get("action") == "duplicate"), {})
        check("duplicate 事件 detail.from 指向原条目", (dup_det or {}).get("from") == id_doc, dup_det)
        logs = [x.get("action") for x in core.logs(500)]
        check("软件日志记录 item_duplicate", "item_duplicate" in logs, logs[:15])

        # ---------- 4) 移入回收站 ----------
        folder_dup = core._path_of(id_dup)
        r = c.delete(f"/api/v1/items/{id_dup}")
        res = r.json() if r.status_code == 200 else {}
        rel_trash = res.get("trashed_to", "")
        check("删除（未锁定）200：返回 item_id/title/trashed_to（位于 99_回收站，带 __deleted_ 时间戳）",
              r.status_code == 200 and res.get("ok") is True and res.get("item_id") == id_dup
              and res.get("title") == "副本可直接编辑"
              and "/99_回收站/" in rel_trash and "__deleted_" in rel_trash, (r.status_code, r.text[:260]))
        trash_abs = os.path.join(core.root, *rel_trash.split("/"))
        check("回收站目录存在且含 正文.md / 清单.json / 操作日志.jsonl / 附件",
              os.path.isdir(trash_abs) and all(os.path.exists(os.path.join(trash_abs, x)) for x in
                                               ("正文.md", "清单.json", "操作日志.jsonl", "附件")), trash_abs)
        check("原条目目录已不存在（整夹移动，非复制）", not os.path.exists(folder_dup), folder_dup)
        r = c.get(f"/api/v1/items/{id_dup}")
        check("删除后 GET 详情 -> 404", r.status_code == 404, r.status_code)
        ids = [x.get("id") for x in (c.get("/api/v1/items").json().get("items") or [])]
        check("删除后列表不再包含该条目（原条目仍在）", id_dup not in ids and id_doc in ids, ids)
        try:
            core._path_of(id_dup)
            path_ok = False
        except Exception as e:
            path_ok = getattr(e, "status", None) == 404
        check("删除后 core._path_of 找不到（404）", path_ok, "")
        r = c.delete(f"/api/v1/items/{id_dup}")
        check("重复删除已不存在的条目 -> 404", r.status_code == 404, r.status_code)

        tevs = []
        with open(os.path.join(trash_abs, "操作日志.jsonl"), "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    tevs.append(json.loads(line))
        check("回收站内条目事件追加 delete（detail.trashed 指向新位置）且哈希链完好",
              actions_of(tevs)[-1] == "delete" and "__deleted_" in str((tevs[-1].get("detail") or {}).get("trashed", ""))
              and core._chain_ok(tevs) is True, (actions_of(tevs), tevs[-1] if tevs else None))

        core.reindex()
        ids2 = [x.get("id") for x in (c.get("/api/v1/items").json().get("items") or [])]
        check("reindex 不会把 99_回收站 里的条目重新索引进列表", id_dup not in ids2 and id_doc in ids2 and os.path.isdir(trash_abs), ids2)
        check("reindex 后回收站内条目文件保持原样", os.path.isfile(os.path.join(trash_abs, "正文.md"))
              and os.path.isfile(os.path.join(trash_abs, "附件", doc_name)), "")

        lg = core.logs(500)
        dlog = next((x for x in lg if x.get("action") == "item_delete"), None)
        check("软件日志记录 item_delete（含 trashed_to）",
              dlog is not None and (dlog.get("detail") or {}).get("trashed_to") == rel_trash, dlog)
        hc = c.get("/api/v1/health").json()
        check("健康检查：日志哈希链完好", hc.get("ok") is True and (hc.get("stats") or {}).get("log_chain", {}).get("ok") is True,
              hc.get("stats"))

        # ---------- 5) 附件下载接口的安全边界 ----------
        r = c.get(f"/api/v1/items/{id_doc}/file/正文.md")
        check("下载接口拒绝非 附件/ 目录（正文.md -> 404）", r.status_code == 404, r.status_code)
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/%2E%2E/清单.json")
        check("下载接口拒绝目录穿越（附件/../清单.json -> 404）", r.status_code == 404, r.status_code)
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/..%5C..%5C清单.json")
        check("下载接口拒绝反斜杠穿越（附件\\..\\..\\清单.json -> 404）", r.status_code == 404, r.status_code)
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/不存在.docx")
        check("下载接口：不存在的附件 -> 404", r.status_code == 404, r.status_code)
        r = c.get("/api/v1/items/kb_20990101_9999/file/附件/a.docx")
        check("下载接口：不存在的条目 -> 404", r.status_code == 404, r.status_code)

        att_dir = os.path.join(core._path_of(id_doc), "附件")
        with open(os.path.join(att_dir, "evil.exe"), "w", encoding="utf-8") as f:
            f.write("<script>alert(1)</script>")
        with open(os.path.join(att_dir, "notes.txt"), "w", encoding="utf-8") as f:
            f.write("hello")
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/evil.exe")
        check("下载接口拒绝白名单外后缀（evil.exe -> 404）", r.status_code == 404, r.status_code)
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/notes.txt")
        check("白名单内 .txt 可下载（text/plain + nosniff）",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("text/plain")
              and r.headers.get("x-content-type-options") == "nosniff" and r.text == "hello", (r.status_code, r.headers.get("content-type")))
        got = c.get(f"/api/v1/items/{id_doc}").json().get("item") or {}
        gnames = [a.get("name") for a in (got.get("attachments") or [])]
        check("attachments 清单只列白名单文件（.txt / .docx 在列，evil.exe 不在列），且带 size/ext",
              "notes.txt" in gnames and doc_name in gnames and "evil.exe" not in gnames
              and all(isinstance(a.get("size"), int) and a.get("size") > 0 and a.get("ext") for a in got.get("attachments") or []),
              gnames)
        r = c.get(f"/api/v1/items/{id_doc}/asset/附件/evil.exe")
        check("/asset 预览接口同样拒绝非媒体类型（evil.exe -> 404；.html 也不在 asset 白名单，防同源脚本）", r.status_code == 404, r.status_code)

        # 右侧「附件」模块：常见媒体 / 办公旧格式也列入白名单并可下载（用户示例：PDF / MP3 / MP4 / PPT）
        for nm in ("我爱中国.PDF", "我爱中国.MP3", "我爱中国.MP4", "我爱中国.PPT"):
            with open(os.path.join(att_dir, nm), "wb") as f:
                f.write(b"demo")
        gotmed = c.get(f"/api/v1/items/{id_doc}").json().get("item") or {}
        med = [a["name"] for a in (gotmed.get("attachments") or [])]
        check("附件白名单扩展：PDF / MP3 / MP4 / PPT 均列入 attachments",
              all(n in med for n in ("我爱中国.PDF", "我爱中国.MP3", "我爱中国.MP4", "我爱中国.PPT")), med)
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/我爱中国.MP3")
        check("附件下载：MP3 -> 200 audio/mpeg + attachment + nosniff",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("audio/mpeg")
              and "attachment" in r.headers.get("content-disposition", "")
              and r.headers.get("x-content-type-options") == "nosniff",
              (r.status_code, r.headers.get("content-type"), r.headers.get("content-disposition")))
        r = c.get(f"/api/v1/items/{id_doc}/file/附件/我爱中国.PPT")
        check("附件下载：PPT -> 200 application/vnd.ms-powerpoint",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("application/vnd.ms-powerpoint"),
              (r.status_code, r.headers.get("content-type")))

        # ---------- 4.5) v0.12.0：附件「点文件名用本机默认程序打开」接口 + 行右侧下载按钮 ----------
        from routers import items as items_router
        calls = []
        orig_launch = items_router._launch_default_app
        items_router._launch_default_app = lambda p: calls.append(p)
        try:
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": f"附件/{doc_name}"})
            j = r.json() if r.status_code == 200 else {}
            check("点文件名打开：POST /items/{id}/file/open -> 200 {ok,name,rel}，并用本机默认程序打开 附件/ 里的真实文件",
                  r.status_code == 200 and j.get("ok") is True and j.get("name") == doc_name
                  and os.path.normcase(os.path.realpath(calls[-1] if calls else "")) == os.path.normcase(os.path.realpath(os.path.join(att_dir, doc_name))),
                  (r.status_code, r.text[:160], calls))
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "附件/我爱中国.PPT"})
            check("点文件名打开：白名单内旧格式（.PPT）同样 200（按系统默认程序如 WPS 演示打开）",
                  r.status_code == 200 and (r.json() or {}).get("name") == "我爱中国.PPT" and len(calls) == 2, (r.status_code, r.text[:160]))
            n_before = len(calls)
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={})
            check("点文件名打开：缺 rel -> 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "   "})
            check("点文件名打开：rel 为空白 -> 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "正文.md"})
            check("点文件名打开：拒绝非 附件/ 目录（正文.md -> 404）", r.status_code == 404, r.status_code)
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "附件/../清单.json"})
            check("点文件名打开：拒绝目录穿越（附件/../清单.json -> 404）", r.status_code == 404, r.status_code)
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "附件/evil.exe"})
            check("点文件名打开：拒绝白名单外后缀（evil.exe -> 404，不会拿浏览器 / 脚本去打开）", r.status_code == 404, r.status_code)
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": "附件/不存在.docx"})
            check("点文件名打开：不存在的附件 -> 404", r.status_code == 404, r.status_code)
            r = c.post("/api/v1/items/kb_20990101_9999/file/open", json={"rel": "附件/a.docx"})
            check("点文件名打开：不存在的条目 -> 404", r.status_code == 404, r.status_code)
            check("点文件名打开：以上被拒请求均未调用本机程序（调用次数不变）", len(calls) == n_before, len(calls))

            def _boom(_p):
                raise OSError("没有为该类型注册关联程序")
            items_router._launch_default_app = _boom
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": f"附件/{doc_name}"})
            msg = ""
            try:
                msg = ((r.json() or {}).get("error") or {}).get("message") or ""
            except Exception:
                pass
            check("点文件名打开：本机拉起失败 -> 500 open_failed，错误信息写明文件名与原因",
                  r.status_code == 500 and ecode(r) == "open_failed" and doc_name in msg and "关联程序" in msg, (r.status_code, r.text[:200]))
        finally:
            items_router._launch_default_app = orig_launch

        # 无桌面环境 / 界面实测用：GUXU_OPEN_NOOP=1 时只校验不真正拉起程序
        os.environ["GUXU_OPEN_NOOP"] = "1"
        try:
            r = c.post(f"/api/v1/items/{id_doc}/file/open", json={"rel": f"附件/{doc_name}"})
            check("点文件名打开：GUXU_OPEN_NOOP=1 时校验通过即返回 200（不真正拉起程序，供界面实测 / 无桌面环境用）",
                  r.status_code == 200 and (r.json() or {}).get("ok") is True, (r.status_code, r.text[:160]))
        finally:
            os.environ.pop("GUXU_OPEN_NOOP", None)

        # ---------- 4.6) v0.41.0：附件右键「定位文件位置」接口 ----------
        rcalls = []
        orig_reveal = items_router._reveal_in_folder
        items_router._reveal_in_folder = lambda p: rcalls.append(p)
        try:
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={"rel": f"附件/{doc_name}"})
            j = r.json() if r.status_code == 200 else {}
            check("定位文件位置：POST /items/{id}/file/reveal -> 200 {ok,name,rel}，并定位到 附件/ 里的真实文件",
                  r.status_code == 200 and j.get("ok") is True and j.get("name") == doc_name
                  and os.path.normcase(os.path.realpath(rcalls[-1] if rcalls else "")) == os.path.normcase(os.path.realpath(os.path.join(att_dir, doc_name))),
                  (r.status_code, r.text[:160], rcalls))
            n_rc = len(rcalls)
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={})
            check("定位文件位置：缺 rel -> 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={"rel": "附件/../清单.json"})
            check("定位文件位置：拒绝目录穿越 -> 404", r.status_code == 404, r.status_code)
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={"rel": "附件/evil.exe"})
            check("定位文件位置：拒绝白名单外后缀 -> 404", r.status_code == 404, r.status_code)
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={"rel": "附件/不存在.docx"})
            check("定位文件位置：不存在的附件 -> 404", r.status_code == 404, r.status_code)
            check("定位文件位置：被拒请求均未调用资源管理器（调用次数不变）", len(rcalls) == n_rc, len(rcalls))

            def _reveal_boom(_p):
                raise OSError("资源管理器不可用")
            items_router._reveal_in_folder = _reveal_boom
            r = c.post(f"/api/v1/items/{id_doc}/file/reveal", json={"rel": f"附件/{doc_name}"})
            msg = ""
            try:
                msg = ((r.json() or {}).get("error") or {}).get("message") or ""
            except Exception:
                pass
            check("定位文件位置：拉起失败 -> 500 reveal_failed，错误信息写明文件名与原因",
                  r.status_code == 500 and ecode(r) == "reveal_failed" and doc_name in msg and "资源管理器" in msg, (r.status_code, r.text[:200]))
        finally:
            items_router._reveal_in_folder = orig_reveal

        # 导出 / 移除后仍正常：导出图文笔记不因附件字段出错
        r = c.get(f"/api/v1/items/{id_doc}/note", params={"format": "html"})
        check("带附件条目导出图文笔记仍 200", r.status_code == 200 and "季度复盘报告" in r.text, (r.status_code, r.text[:120]))

    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
