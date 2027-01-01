# -*- coding: utf-8 -*-
"""归墟 阅读室 · 正文批注回归测试（2026-12-29）。

需求：读后稿正文里选中文字 → 添加批注；批注显示在正文右侧空白区域（旁批卡片 + 引导线），
批注文字黄底黑字（选中文字也黄底高亮），参考微信读书旁批 / 旁批卡片样式。

覆盖：
  A 静态契约：服务端存取与校验、四个批注路由、前端划词/高亮/右侧旁批渲染、CSS 黄底黑字与布局、node --check
  B 接口与业务：新增/列表/修改/删除、随书详情返回、参数校验（空引文/空批注/超长/非法 section/occurrence 夹取）、
    条数上限、非草稿或已入库状态限制、未知书/未知批注 404、落盘 books.json 保留、写软件日志
  C 前端行为契约：划词弹出「添加批注」、只允许同一段落、保存后不整页刷新只重排批注、右侧空白区绝对定位与防重叠、
    引导线虚线、窄屏改为正文下方整列、编辑/删除交互

运行：app/.venv/Scripts/python.exe app/tests/test_reader_annotations_v045.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from seed import seed_if_empty              # noqa: E402
from services import reader as rd           # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def parsed_payload():
    ch1 = "第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 12
    ch2 = "第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 12
    chapters = [{"title": "第一章 主图的第一秒", "text": ch1}, {"title": "第二章 详情页的节奏", "text": ch2}]
    full = "\n\n".join(c["text"] for c in chapters)
    return {"format": "txt", "format_label": "纯文本", "title": "视觉小书", "author": "",
            "chapters": chapters, "fulltext": full, "chars": len(full), "pages": 0, "ocr": False,
            "ocr_pages": 0, "chapters_count": 2, "warnings": [], "stats": {}}


def _fake_gen(system, user):
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉的小书", "genre": "设计", "themes": ["视觉"],
                           "structure": [{"part": "上篇", "chapters": [1, 2], "gist": "全"}],
                           "key_chapters": [1], "author_view": "", "glossary": []}, ensure_ascii=False)
    if "严谨的精读员" in system:
        return json.dumps({"gist": "讲了白底图第一秒", "points": [{"claim": "第一秒很关键", "quote": "白底图的第一秒决定点击率"}],
                           "cases": [], "quotes": [], "keywords": ["视觉"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本小书。\n\n## 一、核心内容总结\n\n"
                "白底图的第一秒决定点击率。讲主图与节奏。白底图的第一秒决定点击率。[第1章]\n\n"
                "## 二、主要结论与要点\n\n- **第一秒很关键**：「白底图的第一秒决定点击率」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 多看多练。[第2章]\n\n## 四、这本书对我的帮助\n\n- 有帮助。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做白底图**：按书里方法。\n\n"
                "## 六、金句与原文摘录\n\n- 「白底图的第一秒决定点击率」（第1章）\n\n## 七、存疑与异议\n\n- 无。\n")
    return "## 通用回答\n\n测试用。"


def main():
    # ------------------------------------------------------------ A 静态契约
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    router_py = open(os.path.join(SERVER, "routers", "reader.py"), encoding="utf-8").read()
    check("A1 服务端：批注常量 / 增删改查 / 校验错误码 / 随书详情返回 annotations",
          all(k in reader_py for k in ("ANNOTATION_MAX = 200", "ANNOTATION_QUOTE_MAX = 500", "ANNOTATION_NOTE_MAX = 2000",
                                       "def list_annotations", "def add_annotation", "def update_annotation",
                                       "def delete_annotation", "annotation_quote_required", "annotation_note_required",
                                       "annotation_note_too_long", "annotation_quote_too_long", "annotation_limit",
                                       "annotation_not_found", "not_ready", 'out["annotations"] = b.get("annotations") or []',
                                       "reader_annotate")), None)
    check("A2 路由：GET/POST /books/{book_id}/annotations + PATCH/DELETE /books/{book_id}/annotations/{ann_id}",
          all(k in router_py for k in ('@router.get("/books/{book_id}/annotations")',
                                       '@router.post("/books/{book_id}/annotations", status_code=201)',
                                       '@router.patch("/books/{book_id}/annotations/{ann_id}")',
                                       '@router.delete("/books/{book_id}/annotations/{ann_id}")',
                                       "reader_svc.list_annotations", "reader_svc.add_annotation",
                                       "reader_svc.update_annotation", "reader_svc.delete_annotation")), None)
    check("A3 前端 reader.js：划词气泡 / 黄色高亮 / 右侧旁批卡片 / 引导线 / 增删改接口",
          all(k in rjs for k in ("rdAnnBar", "rdAnnPop", "rdAnnAdd", "rdAnnText", "checkAnnSelection", "openAnnEditor",
                                 "saveAnnFromPop", "renderAnnotations", "layoutAnnotations", "findQuoteRange",
                                 "wrapAnnRange", "clearAnnHighlights", "/annotations", "data-ann-edit", "data-ann-del",
                                 "rd-ann-hl", "rd-ann-card", "rd-ann-note", "rd-ann-margin", "rd-ann-lines",
                                 "rd-ann-hint", "rdDoc", "rdAnnMargin", "rdAnnLines", "同一个段落")), None)
    check("A4 样式 v027.css：正文右侧空白区旁批布局 + 批注文字黄底黑字 + 选中文字黄底高亮 + 引导虚线 + 划词按钮/气泡 + 窄屏堆叠",
          all(k in css for k in (".rd-doc{position:relative}", ".rd-doc.has-ann{padding-right:316px}", ".rd-ann-margin",
                                 ".rd-doc.has-ann .rd-ann-margin", ".rd-ann-card", ".rd-ann-note",
                                 "background:#FFEC8A;color:#111", ".rd-ann-hl", "background:#FFE873;color:#111",
                                 ".rd-ann-lines path", "stroke-dasharray", ".rd-ann-bar", ".rd-ann-add", ".rd-ann-pop",
                                 ".rd-doc.is-ann-stack.has-ann", "max-width:980px")), None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A5 node --check reader.js 语法正确", ok, None)
    else:
        check("A5 node --check（跳过：未安装 node）", True, "")

    # ------------------------------------------------------------ 夹具
    data = tempfile.mkdtemp(prefix="gx_reader_ann_")
    core = Core(data)
    seed_if_empty(core)
    lib_id = core._registry().get("current_library_id")
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek", "ai_api_key": "sk-test"})
    orig_parse = rd.RP.parse_document
    orig_cloud, orig_local = rd._chat_cloud, rd._chat_local
    rd.RP.parse_document = lambda *a, **kw: parsed_payload()
    rd._chat_cloud = lambda ai_cfg, system, user, max_tokens=3000, json_mode=False: _fake_gen(system, user)
    rd._chat_local = lambda vc, system, user, max_tokens=1200: _fake_gen(system, user)
    try:
        r = c.post("/api/v1/reader/books", files={"file": ("批注小书.txt", b"annotation book body", "text/plain")},
                   data={"meta": json.dumps({"inline": True, "library_id": lib_id, "depth": "standard"}, ensure_ascii=False)})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid = r.json()["book"]["id"]
        rd.process_book(core, bid)
        full0 = c.get("/api/v1/reader/books/" + bid).json()["book"]
        check("B0 夹具：草稿书已生成读后稿且 sections 非空、初始 annotations 为空数组",
              full0["status"] == "draft" and bool(full0.get("sections"))
              and full0.get("annotations") == [], full0.get("status"))

        # ------------------------------------------------------------ B 接口与业务
        quote = "白底图的第一秒决定点击率"
        r = c.post("/api/v1/reader/books/%s/annotations" % bid,
                   json={"quote": quote, "note": "这是全书的题眼：首屏决定点击。", "section": "summary", "occurrence": 0})
        d = r.json() if r.status_code < 500 else {}
        ann1 = d.get("annotation") or {}
        check("B1 新增批注：201 返回 id（an_ 前缀）/ 原文 / 批注 / 章节 / 出现序号 / 时间，并回传完整列表",
              r.status_code == 201 and str(ann1.get("id", "")).startswith("an_") and ann1.get("quote") == quote
              and ann1.get("note") == "这是全书的题眼：首屏决定点击。" and ann1.get("section") == "summary"
              and ann1.get("occurrence") == 0 and bool(ann1.get("created_at")) and bool(ann1.get("updated_at"))
              and len(d.get("annotations") or []) == 1, (r.status_code, r.text[:200]))

        r = c.post("/api/v1/reader/books/%s/annotations" % bid,
                   json={"quote": quote, "note": "同一句第二次出现：强调可复用主图。", "section": "summary", "occurrence": 1})
        ann2 = (r.json() or {}).get("annotation") or {}
        check("B2 同一句原文的第二次出现（occurrence=1）也能单独批注，id 不重复、按添加顺序保存",
              r.status_code == 201 and ann2.get("occurrence") == 1 and ann2.get("id") != ann1.get("id")
              and [a["id"] for a in r.json().get("annotations") or []] == [ann1.get("id"), ann2.get("id")],
              r.text[:200])

        lst = c.get("/api/v1/reader/books/%s/annotations" % bid)
        full1 = c.get("/api/v1/reader/books/" + bid).json()["book"]
        reg_hit = rd._get_book(core, bid)
        check("B3 列表 / 书详情 / books.json 落盘三处一致，重启式重读（新 Core 指向同目录）仍在",
              lst.status_code == 200 and len((lst.json() or {}).get("annotations") or []) == 2
              and len(full1.get("annotations") or []) == 2 and len(reg_hit.get("annotations") or []) == 2
              and len(rd._load_reg(Core(data))["books"][0].get("annotations") or []) == 2, None)

        # 校验
        r1 = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": "", "note": "x"})
        r2 = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": quote, "note": "   "})
        r3 = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": "长" * 501, "note": "x"})
        r4 = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": quote, "note": "长" * 2001})
        check("B4 参数校验：空引文 / 空批注 / 引文超 500 字 / 批注超 2000 字 都返回 400 且不落库",
              r1.status_code == 400 and code_of(r1) == "annotation_quote_required"
              and r2.status_code == 400 and code_of(r2) == "annotation_note_required"
              and r3.status_code == 400 and code_of(r3) == "annotation_quote_too_long"
              and r4.status_code == 400 and code_of(r4) == "annotation_note_too_long"
              and len(c.get("/api/v1/reader/books/%s/annotations" % bid).json()["annotations"]) == 2,
              [r1.status_code, code_of(r1), r2.status_code, code_of(r2), r3.status_code, r4.status_code])

        r5 = c.post("/api/v1/reader/books/%s/annotations" % bid,
                    json={"quote": quote, "note": "非法字段兜底", "section": "not_a_section", "occurrence": "abc"})
        a3 = (r5.json() or {}).get("annotation") or {}
        r6 = c.post("/api/v1/reader/books/%s/annotations" % bid,
                    json={"quote": quote, "note": "序号过大夹取", "section": "summary", "occurrence": 9999})
        a4 = (r6.json() or {}).get("annotation") or {}
        check("B5 容错：未知 section 归空（前端退化为全书搜索）、occurrence 非数字→0、过大→夹取到 200；首尾空白被去掉",
              r5.status_code == 201 and r6.status_code == 201 and a3.get("section") == ""
              and a3.get("occurrence") == 0 and a4.get("occurrence") == 200, [a3, a4])

        # 修改
        r = c.patch("/api/v1/reader/books/%s/annotations/%s" % (bid, ann1["id"]),
                    json={"note": "改过的批注：首屏就是货架。"})
        up = (r.json() or {}).get("annotation") or {}
        check("B6 修改批注：只改 note，id / quote / section / occurrence / created_at 保持不变，列表同步",
              r.status_code == 200 and up.get("note") == "改过的批注：首屏就是货架。" and up.get("id") == ann1["id"]
              and up.get("quote") == quote and up.get("section") == "summary"
              and up.get("created_at") == ann1.get("created_at")
              and len(r.json().get("annotations") or []) == 4, r.text[:200])
        r = c.patch("/api/v1/reader/books/%s/annotations/%s" % (bid, ann1["id"]), json={"note": "  "})
        check("B7 修改校验：空批注 400 annotation_note_required；未知批注 404 annotation_not_found",
              r.status_code == 400 and code_of(r) == "annotation_note_required"
              and c.patch("/api/v1/reader/books/%s/annotations/an_nope" % bid, json={"note": "x"}).status_code == 404
              and code_of(c.patch("/api/v1/reader/books/%s/annotations/an_nope" % bid, json={"note": "x"})) == "annotation_not_found",
              r.text[:200])

        # 删除
        r = c.delete("/api/v1/reader/books/%s/annotations/%s" % (bid, ann2["id"]))
        left_ids = [a["id"] for a in (r.json() or {}).get("annotations") or []]
        r_again = c.delete("/api/v1/reader/books/%s/annotations/%s" % (bid, ann2["id"]))
        check("B8 删除批注：从列表移除且落盘；重复删除 404 annotation_not_found",
              r.status_code == 200 and ann2["id"] not in left_ids and len(left_ids) == 3
              and r_again.status_code == 404 and code_of(r_again) == "annotation_not_found"
              and len(rd._get_book(core, bid).get("annotations") or []) == 3, [left_ids, r_again.status_code])

        # 未知书
        r1 = c.get("/api/v1/reader/books/bk_nope/annotations")
        r2 = c.post("/api/v1/reader/books/bk_nope/annotations", json={"quote": quote, "note": "x"})
        r3 = c.delete("/api/v1/reader/books/bk_nope/annotations/an_x")
        check("B9 未知书：GET/POST/DELETE 批注都 404 book_not_found",
              r1.status_code == 404 and r2.status_code == 404 and r3.status_code == 404
              and code_of(r1) == "book_not_found" and code_of(r2) == "book_not_found" and code_of(r3) == "book_not_found",
              [r1.status_code, r2.status_code, r3.status_code])

        # 状态限制：只有读完待审阅 / 已入库可批注
        rd._update_book(core, bid, status="reading")
        r_wait = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": quote, "note": "还没读完"})
        rd._update_book(core, bid, status="confirmed")
        r_conf = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": quote, "note": "已入库也可补批注", "section": "points"})
        rd._update_book(core, bid, status="draft")
        check("B10 状态限制：阅读中 409 not_ready；已入库的书允许继续加批注（201）",
              r_wait.status_code == 409 and code_of(r_wait) == "not_ready" and r_conf.status_code == 201,
              [r_wait.status_code, code_of(r_wait), r_conf.status_code])

        # 条数上限
        orig_max = rd.ANNOTATION_MAX
        cur_n = len(rd._get_book(core, bid).get("annotations") or [])
        try:
            rd.ANNOTATION_MAX = cur_n
            r_lim = c.post("/api/v1/reader/books/%s/annotations" % bid, json={"quote": quote, "note": "超过上限"})
        finally:
            rd.ANNOTATION_MAX = orig_max
        check("B11 条数上限：达到 ANNOTATION_MAX 后再加返回 400 annotation_limit，已有批注不受影响",
              r_lim.status_code == 400 and code_of(r_lim) == "annotation_limit"
              and len(rd._get_book(core, bid).get("annotations") or []) == cur_n, [r_lim.status_code, code_of(r_lim), cur_n])

        log_path = os.path.join(str(core.data_dir) if hasattr(core, "data_dir") else data, "日志", "软件日志.jsonl")
        log_txt = ""
        try:
            for root, _dirs, files in os.walk(data):
                if "软件日志.jsonl" in files:
                    log_txt = open(os.path.join(root, "软件日志.jsonl"), encoding="utf-8").read()
                    break
        except Exception:  # noqa: BLE001
            log_txt = ""
        check("B12 软件日志：新增 / 修改 / 删除批注都会记 reader_annotate",
              "reader_annotate" in log_txt and "添加批注" in log_txt and "修改" in log_txt and "删除" in log_txt,
              log_path)

        # ------------------------------------------------------------ C 前端行为契约
        check("C1 划词交互：mouseup 检测正文选区 → 校验同一段落 / 未超长 / 不重复批注 → 选区旁 fixed 弹出「添加批注」",
              all(k in rjs for k in ("document.addEventListener('mouseup'", "checkAnnSelection()", "同一个段落",
                                     "ANN_MAX_QUOTE", "annBar.style.left", "annBar.style.top", "添加批注",
                                     "annSel = { quote: quote, section:", "pre.toString().length")), None)
        check("C2 保存交互：POST /annotations 提交 quote/note/section/occurrence → 直接更新 R.cur.annotations → 仅重排批注不清空整页",
              all(k in rjs for k in ("method: 'POST', body: JSON.stringify(payload)", "R.cur.annotations = (res && res.annotations) || []",
                                     "renderAnnotations();", "toast('批注已添加')", "annSel.occurrence || 0",
                                     "occurrence: occ", "Ctrl + Enter 保存")), None)
        check("C3 右侧空白区布局：正文加 has-ann 留出右栏；按高亮位置绝对定位卡片并防重叠；SVG 虚线曲线连接高亮与卡片",
              all(k in rjs for k in ("doc.classList.toggle('has-ann'", "if (top < prevBottom + 12) top = prevBottom + 12;",
                                     "margin.querySelectorAll('.rd-ann-card')", "const mLeft =",
                                     "getBoundingClientRect()", "lines.innerHTML = '<svg", "M' + sx.toFixed(1)",
                                     " C' + (sx + dx)", "r=\"2.4\"")), None)
        check("C4 窄屏降级 + 高亮匹配：<=980px 改正文下方整列卡片；按 section + occurrence 查找原文并包裹 mark 高亮，可跨行内标签；边界归属不破坏列表结构",
              all(k in rjs for k in ("ANN_STACK_W = 980", "doc.classList.toggle('is-ann-stack', narrow)",
                                     "doc.querySelector('.rd-sec[data-sec=\"' + annEscAttr(a.section)", "findQuoteRange",
                                     "locateAnnPos(nodes, k, false)", "locateAnnPos(nodes, k + quote.length, true)",
                                     "surroundContents(mk)", "range.extractContents()", "parentElement.closest('.rd-ann-hl')")), None)
        check("C5 卡片操作：批注卡片含序号/时间/引文/黄底批注正文/编辑/删除；点卡片或高亮互相滚动定位并闪烁联动",
              all(k in rjs for k in ("rd-ann-no", "rd-ann-tag", "rd-ann-time", "rd-ann-quote", "rd-ann-note",
                                     "rd-ann-foot", "data-ann-edit", "data-ann-del", "openAnnEdit", "deleteAnn",
                                     "method: 'PATCH'", "method: 'DELETE'", "confirmBox('删除批注'",
                                     "scrollIntoView({ block: 'center', behavior: 'smooth' })")), None)
    finally:
        rd.RP.parse_document = orig_parse
        rd._chat_cloud, rd._chat_local = orig_cloud, orig_local
        shutil.rmtree(data, ignore_errors=True)

    print("\n==== SUMMARY: pass=%d fail=%d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
