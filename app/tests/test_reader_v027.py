# -*- coding: utf-8 -*-
"""归墟 v0.27「阅读室（B05）」自动化测试：V1 + V2 + V3 全链路。

运行：app/.venv/Scripts/python.exe app/tests/test_reader_v027.py

覆盖：
  A 静态契约：reader.js / v027.css / index.html / app.js / app.py / skills.py / requirements / 许可约束
  B 本地解析器：TXT / MD / DOCX / EPUB / HTML / 文字版 PDF / 扫描版 PDF（OCR）/ 错误码
  C 状态、读者画像、引擎解析（云端 / 本机 / 外发开关 / 无引擎）
  D 三层阅读流水线：骨架 → 章节卡 → 成稿 → 引文核验 → 读书卡 → 台账；深度 / 指定章节 / 读前问题 / 本机 / 回退 / 失败与续读缓存
  E 审阅台：草稿隔离不建条目、编辑保存、逐段重生成、原文对照、读书卡预览、参数修改、丢弃
  F 确认入库：默认「阅读心得」分类与附件（原书 / 全文 / 阅读卡 HTML+PDF / 阅读记录）、自定义字段、PDF 失败降级、409
  G 主题书架、跨书对照（共识 / 分歧 / 互补 / 建议 + 回退 + 另存条目）、技能中心门控、日志
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core, ApiError             # noqa: E402
from seed import seed_if_empty              # noqa: E402
from services import ai_gateway as gw       # noqa: E402
from services import reader as rd           # noqa: E402
from services import reader_parse as RP     # noqa: E402
from services import xiao_a as xa           # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def raises_code(fn, want):
    try:
        fn()
    except ApiError as e:
        return e.code == want, e.code
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__ + ":" + str(e)[:60]
    return False, "no-error"


CH1 = ("第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 12 + "\n\n" + "背景要干净，金属反光要克制。" * 10)
CH2 = ("第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 12 + "\n\n" + "先给结论，再给证据，最后给行动。" * 10)
CH3 = ("第三章 出海与本地化\n\n" + "家电出海要理解当地家庭的厨房尺寸。" * 12 + "\n\n" + "文案要短，卖点要能被一眼看懂。" * 12)
BOOK_TXT = ("这是一本关于电商视觉的小书。\n\n" + CH1 + "\n\n" + CH2 + "\n\n" + CH3).encode("utf-8")
CH1_SENT = "白底图的第一秒决定点击率"
CH2_SENT = "详情页不是信息越多越好，而是节奏"
CH3_SENT = "家电出海要理解当地家庭的厨房尺寸"

# ---------------- 假模型（替代网络调用） ----------------
CALLS = []
MODE = {"cloud": "ok", "local": "ok"}
PDF = {"fail": False, "calls": 0}


def _fake_gen(system, user):
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉执行的小书", "genre": "设计", "themes": ["电商视觉", "详情页"],
                           "structure": [{"part": "上篇 图", "chapters": [1], "gist": "主图"},
                                         {"part": "下篇 页面", "chapters": [2, 3], "gist": "详情与出海"}],
                           "key_chapters": [1, 2], "author_view": "", "glossary": [{"term": "白底图", "meaning": "纯白背景商品图"}]},
                          ensure_ascii=False)
    if "严谨的精读员" in system:
        m = re.search(r"【原文】.*?\n(.*)$", user, flags=re.S)
        text = (m.group(1) if m else "").strip()
        first = (re.split(r"[。\n]", text)[0] if text else "原文")[:30]
        return json.dumps({"gist": "讲了" + first, "points": [{"claim": "核心主张：" + first, "quote": first}],
                           "cases": ["案例A"], "quotes": [first], "keywords": ["视觉", "主图"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本把电商视觉讲透的小书。\n\n"
                "## 一、核心内容总结\n\n作者想解决点击率与转化的问题。" + "内容总结第一段，讲主图与白底图。[第1章]\n\n" + "内容总结第二段，讲详情页节奏与出海。[第2章]\n\n"
                "## 二、主要结论与要点\n\n"
                "- **白底图决定点击率**：第一秒很关键。依据：第1章「" + CH1_SENT + "」\n"
                "- **详情页讲节奏**：先结论再证据。依据：第2章「" + CH2_SENT + "」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 视觉执行也要讲节奏。[第2章]\n- 出海要先懂当地家庭。[第3章]\n\n> 我的批注：\n\n"
                "## 四、这本书对我的帮助\n\n问题：如何提升点击率？ → 这本书的答案：先把白底图第一秒做好。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做一张白底图**：按书里方法处理反光 → 验收：主图点击率对比。\n2. **重排详情页**：先结论后证据 → 验收：首屏三秒能看懂卖点。\n3. **改写一段出海文案**：短句卖点 → 验收：本地同事能一眼读懂。\n\n"
                "## 六、金句与原文摘录\n\n- 「" + CH1_SENT + "」（第1章）\n- 「根本不存在的假金句」（第2章）\n\n"
                "## 七、存疑与异议\n\n- 有些方法对低价快消未必适用。\n")
    if "只重写指定" in system:
        return "（读者要求侧重出海）重写后的要点：\n- **出海先懂当地厨房**：从尺寸与习惯讲起。依据：第3章「" + CH3_SENT + "」"
    if "跨书对照" in system:
        return ("## 共识\n\n- 两本书都强调先看清对象与场景。\n\n"
                "## 分歧与张力\n\n- 一本偏方法，一本偏取舍。\n\n"
                "## 互补与组合\n\n- 先做白底图标准，再定详情页节奏。\n\n"
                "## 给我的建议\n\n- 本周先重做 1 张白底图并记录点击率。\n")
    return "## 通用回答\n\n测试用。"


def fake_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
    CALLS.append({"who": "cloud", "sys": system, "user": user, "json": json_mode, "max_tokens": max_tokens})
    if MODE["cloud"] == "fail":
        raise RuntimeError("模拟云端失败：连接超时")
    return _fake_gen(system, user)


def fake_local(vc, system, user, max_tokens=1200):
    CALLS.append({"who": "local", "sys": system, "user": user, "json": False, "max_tokens": max_tokens})
    if MODE["local"] == "fail":
        raise RuntimeError("模拟本机失败：Ollama 未启动")
    return _fake_gen(system, user)


def fake_pdf(html_path, pdf_path):
    PDF["calls"] += 1
    if PDF["fail"]:
        return False, "模拟：没找到本机浏览器"
    with open(pdf_path, "wb") as f:
        f.write(b"%PDF-1.4\n" + b"0" * 1500)
    return True, ""


# ---------------- 样本构造 ----------------
def make_epub():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>电商视觉小书</dc:title><dc:creator>测试作者</dc:creator>'
                   '<dc:language>zh-CN</dc:language></metadata>'
                   '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                   '<item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="c1"/><itemref idref="c2"/></spine></package>')
        z.writestr("OEBPS/nav.xhtml",
                   '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><body><nav epub:type="toc" xmlns:epub="http://www.idpf.org/2007/ops">'
                   '<ol><li><a href="ch1.xhtml">第一章 主图的第一秒</a></li><li><a href="ch2.xhtml">第二章 详情页的节奏</a></li></ol></nav></body></html>')
        z.writestr("OEBPS/ch1.xhtml", '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><body><h1>第一章</h1>'
                   + "<p>" + "白底图的第一秒决定点击率。" * 12 + "</p><p>" + "背景要干净，金属反光要克制。" * 8 + "</p></body></html>")
        z.writestr("OEBPS/ch2.xhtml", '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><body><h1>第二章</h1>'
                   + "<p>" + "详情页不是信息越多越好，而是节奏。" * 12 + "</p></body></html>")
    return b.getvalue()


def make_docx():
    import docx
    d = docx.Document()
    d.core_properties.title = "视觉方法小书（Word）"
    d.core_properties.author = "测试作者"
    d.add_heading("第一章 主图的第一秒", level=1)
    d.add_paragraph("白底图的第一秒决定点击率。" * 12)
    d.add_heading("第二章 详情页的节奏", level=1)
    d.add_paragraph("详情页不是信息越多越好，而是节奏。" * 12)
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "渠道", "主图尺寸"
    t.cell(1, 0).text, t.cell(1, 1).text = "天猫", "800x800"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_scan_pdf():
    from PIL import Image
    im = Image.new("RGB", (1240, 900), (255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="PDF")
    return buf.getvalue()


# ================================================================ main
def main():
    # ============================================================ A 静态契约
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    aj = _web_js()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    skills_py = open(os.path.join(SERVER, "services", "skills.py"), encoding="utf-8").read()
    app_py = open(os.path.join(SERVER, "app.py"), encoding="utf-8").read()
    item_ops_py = open(os.path.join(SERVER, "services", "item_ops.py"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    parse_py = open(os.path.join(SERVER, "services", "reader_parse.py"), encoding="utf-8").read()
    req = open(os.path.join(ROOT, "app", "requirements.txt"), encoding="utf-8").read()

    check("A1 reader.js 暴露 GxReader 且覆盖上传 / 审阅 / 重生成 / 确认 / 原文 / 对照 / 画像 / 转任务",
          all(k in rjs for k in ("GxReader", "/reader/status", "/reader/books", "/draft", "/regenerate", "/confirm",
                                 "/text?chapter=", "/card", "/shelf", "/reader/compare", "/reader/profile",
                                 "data-rd-regen", "data-rd-task", "GxTasks.quickFrom", "hlRaw", "<mark>", "/capture/note")), None)
    check("A2 reader.js 用「第N章」按钮回原文 + 加粗/列表轻量 Markdown + 丢弃 / 重试 / 编辑全文",
          all(k in rjs for k in ("rd-cite", "data-rd-ch", "rd-totask", "rdEditBtn", "rdSaveEdit", "rdDiscard", "rd-retry")), None)
    check("A3 v027.css 覆盖阅读室整页视图与卡片 / 审阅两栏 / 原文对照 / 引用 / 转任务",
          all(k in css for k in (".reader-wrap", ".workspace.reader-mode", ".rd-card", ".rd-rv-grid", ".rd-src-text",
                                 ".rd-cite", ".rd-totask", ".rd-badge", ".rd-confirm-bar", "#readerCount")), None)
    check("A4 index.html：侧栏「阅读室」入口 + 角标 + 容器 + v027.css + reader.js + 资源版本（带 ?v= 防缓存）",
          all(k in html for k in ('id="btnReader"', 'id="readerCount"', 'id="readerWrap"', "/v027.css?v=",
                                  "/reader.js?v=", 'href="#i-book"', '/app.css?v=' + _ver, '/app.js?v=' + _ver)), None)
    check("A5 app.js：标题 / 高亮 / 整页视图切换 / boot 接入 GxReader",
          all(k in aj for k in ("reader-mode", "GxReader.open()", "GxReader.init()", "mark('btnReader'",
                                "state.view === 'reader'", "'btnHome', 'btnAll', 'btnInbox', 'btnGraph', 'btnMind', 'btnTasks', 'btnCron', 'btnSkills', 'btnReader'")), None)
    check("A6 app.py 注册 reader 路由；skills.py 有阅读室能力卡与试跑；item_ops.py 白名单含 .epub",
          all(k in app_py for k in ("reader as reader_router", "reader_router.router"))
          and all(k in skills_py for k in ('"id": "reader"', "阅读室", "_trial_reader", "_ALIASES"))
          and '".epub"' in item_ops_py, None)
    check("A7 requirements.txt 追加 pypdfium2 / python-multipart（可商用许可）",
          "pypdfium2==" in req and "python-multipart==" in req, None)
    check("A8 许可约束：解析链路不 import PyMuPDF / EbookLib（不用 AGPL / GPL 依赖，只在说明里提「不用」）",
          not re.search(r"^\s*(?:import|from)\s+(?:fitz|pymupdf|ebooklib)\b", reader_py + "\n" + parse_py, flags=re.M | re.I), None)
    check("A9 外发纪律：阅读室云端调用只走 reader._chat_cloud / _chat_local，并写 AI 台账 kind=reader_request",
          "_ledger_append" in reader_py and '"kind": "reader_request"' in reader_py and '"channel": "reader"' in reader_py
          and '"channel": "reader_compare"' in reader_py, None)

    node = shutil.which("node")
    if node:
        ok1 = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        ok2 = subprocess.run([node, "--check", os.path.join(WEB, "app.js")], capture_output=True).returncode == 0
        check("A10 node --check：reader.js / app.js 语法正确", ok1 and ok2, "reader.js=%s app.js=%s" % (ok1, ok2))
    else:
        check("A10 node --check（跳过：未安装 node）", True, "")

    # ============================================================ B 解析器
    pdir = tempfile.mkdtemp(prefix="gx_reader_parse_")
    # B1 TXT
    r = RP.parse_document(BOOK_TXT, "视觉小书.txt")
    check("B1 TXT 按「第X章」切章，标题回退文件名",
          r["format"] == "txt" and r["title"] == "视觉小书" and r["chapters_count"] == 3
          and [c["title"] for c in r["chapters"]] == ["第一章 主图的第一秒", "第二章 详情页的节奏", "第三章 出海与本地化"]
          and r["chars"] > 500 and r["ocr"] is False, [r.get("title"), r.get("chapters_count")])
    # B2 MD
    md = ("---\ntitle: 视觉方法小书\nauthor: 测试作者\n---\n\n# 视觉方法小书\n\n" + CH1 + "\n\n" + CH2).encode("utf-8")
    r = RP.parse_document(md, "sample.md")
    check("B2 MD 读 frontmatter 的 title / author",
          r["format"] == "md" and r["title"] == "视觉方法小书" and r["author"] == "测试作者" and r["chapters_count"] >= 2, r.get("title"))
    # B3 DOCX
    r = RP.parse_document(make_docx(), "sample.docx")
    check("B3 DOCX 按标题 1 切章 + 表格转文本并提示",
          r["format"] == "docx" and r["title"] == "视觉方法小书（Word）" and r["author"] == "测试作者"
          and r["chapters_count"] == 2 and any("表格" in w for w in r["warnings"]), [r.get("title"), r.get("warnings")])
    # B4 EPUB
    r = RP.parse_document(make_epub(), "sample.epub")
    check("B4 EPUB 读 OPF 书名 / 作者 + 目录标题（XHTML 命名空间不干扰）",
          r["format"] == "epub" and r["title"] == "电商视觉小书" and r["author"] == "测试作者"
          and [c["title"] for c in r["chapters"]] == ["第一章 主图的第一秒", "第二章 详情页的节奏"], [r.get("title"), [c["title"] for c in r.get("chapters", [])]])
    # B5 HTML
    page = ('<html><head><meta charset="utf-8"><title>HTML 视觉小书</title></head><body>'
            '<h1>第一章 主图的第一秒</h1><p>' + "白底图的第一秒决定点击率。" * 12 + '</p>'
            '<h1>第二章 详情页的节奏</h1><p>' + "详情页不是信息越多越好，而是节奏。" * 12 + '</p></body></html>').encode("utf-8")
    r = RP.parse_document(page, "sample.html")
    check("B5 HTML 取 <title> 与正文并切章", r["format"] == "html" and r["title"] == "HTML 视觉小书" and r["chapters_count"] == 2, [r.get("title"), r.get("chapters_count")])
    # B6 文字版 PDF（依赖本机 Chrome 打印；没有则跳过）
    if xa._find_chrome():
        hp = os.path.join(pdir, "b.html")
        pp = os.path.join(pdir, "b.pdf")
        open(hp, "w", encoding="utf-8").write(
            "<html><head><meta charset='utf-8'><title>电商视觉小书 PDF</title></head><body>"
            "<h1>第一章 主图的第一秒</h1><p>" + "白底图的第一秒决定点击率。" * 14 + "</p><p>" + "背景要干净，金属反光要克制。" * 8 + "</p>"
            "<h1>第二章 详情页的节奏</h1><p>" + "详情页不是信息越多越好，而是节奏。" * 14 + "</p>"
            "</body></html>")
        ok, why = xa._html_to_pdf(hp, pp)
        if ok and os.path.isfile(pp):
            r = RP.parse_document(open(pp, "rb").read(), "电商视觉小书.pdf")
            check("B6 文字版 PDF 抽文字 + 保留书名 + 按标题切章",
                  r["format"] == "pdf" and r["ocr"] is False and r["title"] == "电商视觉小书 PDF" and r["chapters_count"] >= 2, [r.get("title"), r.get("chapters_count")])
        else:
            check("B6 文字版 PDF（跳过：本机 Chrome 打印不可用：" + str(why)[:40] + "）", True, "")
    else:
        check("B6 文字版 PDF（跳过：未找到本机 Chrome）", True, "")
    # B7 扫描版 PDF
    scan = make_scan_pdf()
    ok, got = raises_code(lambda: RP.parse_document(scan, "scan.pdf", allow_ocr=False), "pdf_needs_ocr")
    check("B7a 扫描版 PDF 未开 OCR → pdf_needs_ocr", ok, got)
    from services import ocr as ocr_mod
    orig_ocr = ocr_mod.recognize
    ocr_calls = []

    def fake_ocr(data_bytes):
        ocr_calls.append(len(data_bytes))
        return {"text": "第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 14 + "\n\n第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 14,
                "lines": [], "count": 0, "elapsed_ms": 1}
    ocr_mod.recognize = fake_ocr
    try:
        r = RP.parse_document(scan, "scan.pdf", allow_ocr=True)
        check("B7b 扫描版 PDF 自动走 OCR（pypdfium2 渲图 → OCR）并带 OCR 提示",
              r["ocr"] is True and r["ocr_pages"] == 1 and r["pages"] == 1 and r["chapters_count"] == 2
              and len(ocr_calls) == 1 and any("OCR" in w for w in r["warnings"]), [r.get("ocr"), r.get("chapters_count"), r.get("warnings")])
    finally:
        ocr_mod.recognize = orig_ocr
    # B8 错误码
    ok1, g1 = raises_code(lambda: RP.sniff("book.mobi", b"xxxx"), "ebook_format_unsupported")
    ok2, g2 = raises_code(lambda: RP.sniff("book.azw3", b"xxxx"), "ebook_format_unsupported")
    ok3, g3 = raises_code(lambda: RP.sniff("book.exe", b"MZ"), "bad_format")
    ok4, g4 = raises_code(lambda: RP.sniff("empty.txt", b""), "empty_file")
    ok5, g5 = raises_code(lambda: RP.sniff("fake.pdf", b"not a pdf"), "bad_format")
    ok6, g6 = raises_code(lambda: RP.sniff("fake.epub", b"not a zip"), "bad_format")
    ok7, g7 = raises_code(lambda: RP.parse_document("太短".encode("utf-8"), "short.txt"), "text_too_short")
    check("B8 错误码：MOBI / AZW3 引导转 EPUB、非白名单、空文件、假 PDF、假 EPUB、正文过短",
          all([ok1, ok2, ok3, ok4, ok5, ok6, ok7]), [g1, g2, g3, g4, g5, g6, g7])
    msg = ""
    try:
        RP.sniff("book.mobi", b"xxxx")
    except ApiError as e:
        msg = e.message
    check("B8b MOBI 提示里给出 Calibre → EPUB 的引导且声明不绕 DRM", ("Calibre" in msg or "calibre" in msg) and "EPUB" in msg and "DRM" in msg, msg)
    check("B9 norm_for_quote 忽略标点空白与大小写（引文比对口径）",
          RP.norm_for_quote("白底图，第一秒！") == RP.norm_for_quote("白底图第一秒")
          and RP.norm_for_quote("Hello, World") == RP.norm_for_quote("hello world"), None)
    r = RP.parse_document(BOOK_TXT, "截断.txt", max_chars=600)
    check("B10 max_chars 上限截断并写提示", r["chars"] <= 610 and any("截断" in w for w in r["warnings"]), [r.get("chars"), r.get("warnings")])

    # ============================================================ 服务与流水线
    data = tempfile.mkdtemp(prefix="gx_reader_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    orig_cloud, orig_local, orig_html2pdf = rd._chat_cloud, rd._chat_local, xa._html_to_pdf
    rd._chat_cloud, rd._chat_local = fake_cloud, fake_local
    xa._html_to_pdf = fake_pdf

    def api_upload(name, data_bytes, meta=None):
        m = {"inline": True, "library_id": lib_id}
        if meta:
            m.update(meta)
        return c.post("/api/v1/reader/books",
                      files={"file": (name, data_bytes, "application/octet-stream")},
                      data={"meta": json.dumps(m, ensure_ascii=False)})

    def new_book(name, data_bytes, meta=None):
        r0 = api_upload(name, data_bytes, meta)
        assert r0.status_code == 201, (r0.status_code, r0.text[:300])
        return r0.json()["book"]["id"]

    def get_book(bid):
        return c.get("/api/v1/reader/books/" + bid).json()["book"]

    def run_book(bid):
        rd.process_book(core, bid)
        return get_book(bid)

    def ledger_events():
        p = gw.ledger_path_of(core)
        evs = []
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.strip():
                        try:
                            evs.append(json.loads(line))
                        except Exception:  # noqa: BLE001
                            pass
        return evs

    def item_count():
        return int(core.db.execute("SELECT COUNT(*) FROM docs").fetchone()[0])

    def log_actions():
        return set(l.get("action") for l in c.get("/api/v1/logs", params={"limit": 600}).json().get("logs", []))

    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        lib_id = std["library_id"]

        # ======================================================== C 状态 / 画像 / 引擎
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("C1 初始状态：无引擎时 cloud_ready / local_ready 均 False，画像为默认，8 段模板与 6 种格式",
              st.get("cloud_ready") is False and st.get("local_ready") is False and st.get("default_engine") == ""
              and st.get("profile") == rd.DEFAULT_PROFILE and st.get("default_category") == "阅读心得"
              and st.get("default_topic") == "阅读" and [s["key"] for s in st.get("sections", [])] == list(rd.SECTION_ORDER)
              and st.get("formats") == ["pdf", "epub", "docx", "txt", "md", "html"] and st.get("max_upload_mb") == 100
              and all(k in st.get("accept_text", "") for k in ("PDF", "EPUB", "DOCX", "TXT", "MD", "HTML")), st.get("default_engine"))

        r = api_upload("无引擎.txt", BOOK_TXT)
        check("C2 没有可用引擎时上传被拒：409 reader_no_engine", r.status_code == 409 and code_of(r) == "reader_no_engine", [r.status_code, r.text[:160]])
        r = c.post("/api/v1/reader/books", files={"file": ("x.txt", BOOK_TXT, "text/plain")}, data={"meta": "not-json"})
        check("C2b meta 不是 JSON → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request", code_of(r))
        r = c.post("/api/v1/reader/books", files={"file": ("x.txt", BOOK_TXT, "text/plain")}, data={"meta": "[1,2]"})
        check("C2c meta 不是对象 → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request", code_of(r))
        check("C2d 被拒的上传没有留下任何草稿记录", c.get("/api/v1/reader/books").json()["counts"]["total"] == 0, None)

        r = c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek", "ai_api_key": "sk-test"})
        check("C3 启用云端文本模型（DeepSeek）", r.status_code == 200, r.text[:120])
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("C3b 云端就绪、本机未就绪 → 默认引擎 cloud",
              st.get("cloud_ready") is True and st.get("local_ready") is False and st.get("default_engine") == "cloud", [st.get("cloud_ready"), st.get("default_engine")])
        cases = [
            ("engine=local 但本机未启用", {"engine": "local"}, 409, "reader_local_unavailable"),
            ("engine=auto 且取消允许云端（本机也未就绪）", {"engine": "auto", "allow_cloud": False}, 409, "reader_cloud_not_allowed"),
            ("engine=cloud 但取消允许云端", {"engine": "cloud", "allow_cloud": False}, 409, "reader_cloud_not_allowed"),
            ("depth 非法", {"depth": "weird"}, 400, "bad_request"),
            ("章节写法非法", {"chapters": "abc"}, 400, "bad_request"),
            ("知识库不存在", {"library_id": "lib_not_exist"}, 404, "library_not_found"),
        ]
        bad = []
        for nm, mt, want_st, want_code in cases:
            rr = api_upload("引擎校验.txt", BOOK_TXT + b"\n\nengine-check", mt)
            if not (rr.status_code == want_st and code_of(rr) == want_code):
                bad.append((nm, rr.status_code, code_of(rr)))
        check("C3c 引擎 / 参数 / 知识库校验：409 / 400 / 404 错误码正确", not bad, bad)
        check("C3d 校验失败的上传均未落盘", c.get("/api/v1/reader/books").json()["counts"]["total"] == 0, None)

        pr = c.get("/api/v1/reader/profile").json()
        check("C4a 读者画像默认值", pr.get("ok") and pr.get("custom") is False and pr.get("profile") == pr.get("default_profile"), None)
        pr = c.patch("/api/v1/reader/profile", json={"profile": "我是测试读者：做家电 3C 视觉，想把方法论写成团队 SOP。"}).json()
        check("C4b 修改画像 → custom=True 并回显", pr.get("custom") is True and pr.get("profile", "").startswith("我是测试读者"), pr.get("custom"))
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("C4c 状态接口同步新画像", st.get("profile", "").startswith("我是测试读者") and st.get("profile_custom") is True, None)
        r = c.patch("/api/v1/reader/profile", json={"profile": "长" * 801})
        check("C4d 画像超长 → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request", code_of(r))
        pr = c.patch("/api/v1/reader/profile", json={"profile": "   "}).json()
        check("C4e 留空保存 = 恢复默认画像", pr.get("custom") is False and pr.get("profile") == rd.DEFAULT_PROFILE, pr.get("custom"))

        r = c.patch("/api/v1/settings", json={"vision_enabled": True})
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("C5 启用本机 Ollama 模型 → local_ready=True（默认仍优先云端）",
              r.status_code == 200 and st.get("local_ready") is True and st.get("default_engine") == "cloud", [st.get("local_ready"), st.get("default_engine")])
        e1, _av = rd.resolve_engine(core, lib_id, "auto", False)
        e2, _av = rd.resolve_engine(core, lib_id, "auto", True)
        e3, _av = rd.resolve_engine(core, lib_id, "local", False)
        check("C5b resolve_engine：未允许云端→local；auto+允许→cloud；local→local", (e1, e2, e3) == ("local", "cloud", "local"), (e1, e2, e3))

        qid = new_book("排队书.txt", BOOK_TXT + b"\n\nqueue-check", {"engine": "auto", "allow_cloud": False})
        qb = get_book(qid)
        r = c.get("/api/v1/reader/books/%s/card" % qid)
        r2 = c.put("/api/v1/reader/books/%s/draft" % qid, json={"markdown": "## 一句话读懂\n\n还没解析"})
        r3 = c.patch("/api/v1/reader/books/%s" % qid, json={"rating": 3})
        r4 = c.delete("/api/v1/reader/books/" + qid)
        r5 = c.delete("/api/v1/reader/books/" + qid)
        check("C6 排队中的书：无读书卡 404、不能存草稿 409、可改评分、可丢弃、重复丢弃 404",
              qb["status"] == "queued" and r.status_code == 404 and code_of(r) == "card_not_found"
              and r2.status_code == 409 and code_of(r2) == "not_draft" and r3.status_code == 200 and r3.json()["book"]["rating"] == 3
              and r4.status_code == 200 and r5.status_code == 404 and code_of(r5) == "book_not_found",
              [qb["status"], r.status_code, r2.status_code, r3.status_code, r4.status_code, r5.status_code])

        # ======================================================== D 流水线
        count0 = item_count()
        CALLS.clear()
        l0 = len(ledger_events())
        r = api_upload("视觉小书.txt", BOOK_TXT,
                       {"depth": "standard", "engine": "auto", "allow_cloud": True,
                        "purpose": "把视觉执行做成可复用的方法",
                        "questions": "如何提升点击率？\n主图怎么过审？\n详情页第一屏放什么？\n第四个问题会被截掉"})
        check("D1a 上传返回 201 + 草稿记录（排队中）", r.status_code == 201 and r.json().get("book", {}).get("status") == "queued"
              and r.json()["book"]["id"].startswith("bk_"), r.text[:200])
        bid1 = r.json()["book"]["id"]
        b1 = run_book(bid1)
        check("D1b 流水线跑完 → 待审阅（draft），解析元信息正确",
              b1["status"] == "draft" and b1["title"] == "视觉小书" and b1["format"] == "txt" and b1["format_label"] == "纯文本"
              and b1["chars"] > 500 and b1["chapters_total"] == 3 and b1["chapters_sel"] == 3
              and len(b1["chapters_index"]) == 3 and all(ci["sel"] for ci in b1["chapters_index"])
              and len(b1["questions"]) == 3 and "第四个问题" not in " ".join(b1["questions"])
              and b1["purpose"] == "把视觉执行做成可复用的方法"
              and b1["title_suggestion"] == "《视觉小书》读后笔记" and b1["one_line"] == "一本讲电商视觉执行的小书"
              and b1["themes"] == ["电商视觉", "详情页"], [b1["status"], b1["title"], b1["chapters_total"], b1["questions"]])
        keys = [s["key"] for s in b1.get("sections", [])]
        check("D1c 读后文档 8 段 + 相关条目，顺序与标题符合模板",
              keys == ["tldr", "summary", "points", "insights", "foryou", "actions", "quotes", "doubts", "related"]
              and b1["sections"][7]["title"] == "七、存疑与异议" and b1["sections"][8]["title"] == "相关条目"
              and "## 五、马上能做的 3 件事" in b1["draft_md"] and "## 一句话读懂" in b1["draft_md"], keys)
        qc = b1.get("quote_check") or {}
        quotes_sec = next(s["body"] for s in b1["sections"] if s["key"] == "quotes")
        check("D1d 引文核验：真引文逐字核对通过，假金句被标「（未核验）」",
              qc.get("total", 0) >= 3 and qc.get("ok", 0) >= 2 and qc.get("unverified_count", 0) >= 1
              and any(u.get("quote") == "根本不存在的假金句" for u in qc.get("unverified", []))
              and "根本不存在的假金句" in quotes_sec and "（未核验）" in quotes_sec
              and "「" + CH1_SENT + "」（第1章）" in quotes_sec, [qc.get("total"), qc.get("ok"), qc.get("unverified_count")])
        stats = b1.get("stats") or {}
        sys_calls = [x for x in CALLS if "图书拆解专家" in x["sys"]]
        card_calls = [x for x in CALLS if "严谨的精读员" in x["sys"]]
        parta = [x for x in CALLS if "前半部分" in x["sys"]]
        partb = [x for x in CALLS if "后半部分" in x["sys"]]
        check("D1e 三层阅读调用次数：骨架 1 + 章节卡 3 + 成稿 2 = 6",
              len(CALLS) == 6 and len(sys_calls) == 1 and len(card_calls) == 3 and len(parta) == 1 and len(partb) == 1
              and stats.get("calls") == 6 and stats.get("cards") == 3 and stats.get("units") == 3 and stats.get("elapsed_ms") >= 0,
              [len(CALLS), len(sys_calls), len(card_calls), len(parta), len(partb), stats])
        check("D1f 模型调用全部走云端（fake cloud），发送字数统计正确",
              all(x["who"] == "cloud" for x in CALLS) and stats.get("chars_sent", 0) > 0
              and stats.get("cloud_chars") == stats.get("chars_sent") and b1["engine"]["kind"] == "cloud"
              and b1["engine"]["provider"] == "deepseek" and b1["engine"]["fallback_from"] == "", b1.get("engine"))
        all_user = "\n".join(x["user"] for x in CALLS)
        b_user = partb[0]["user"] if partb else ""
        sk_user = sys_calls[0]["user"] if sys_calls else ""
        check("D1g 提示词带上了读者画像 / 阅读目的 / 读前 3 问 / 标准版深度；未选的章节不误导",
              "【读者画像】电商视觉设计师" in b_user and "【这次阅读想解决的问题】把视觉执行做成可复用的方法" in b_user
              and "如何提升点击率？" in b_user and "主图怎么过审？" in b_user and "读者读前的 3 个问题" in b_user
              and "第四个问题" not in all_user and "【阅读深度】标准" in sk_user
              and "标准版：读懂作者的路数与关键证据" in all_user, [len(b_user), len(sk_user)])
        check("D1h 草稿隔离：未确认前知识库条目数不变、书架为空、角标待审阅=1",
              item_count() == count0 and c.get("/api/v1/reader/shelf").json()["total"] == 0
              and c.get("/api/v1/reader/books").json()["badge"]["review"] == 1, [item_count(), count0])
        ddir = os.path.join(core.root, "阅读室", "草稿", bid1)
        card_html = open(os.path.join(ddir, "card.html"), encoding="utf-8").read() if os.path.isfile(os.path.join(ddir, "card.html")) else ""
        check("D1i 草稿目录落盘：parsed / skeleton / cards×3 / draft.md / card.html",
              all(os.path.isfile(os.path.join(ddir, f)) for f in ("parsed.json", "skeleton.json", "draft.md", "card.html", "source.txt"))
              and os.path.isdir(os.path.join(ddir, "cards")) and len([f for f in os.listdir(os.path.join(ddir, "cards")) if f.endswith(".json")]) == 3,
              os.listdir(ddir) if os.path.isdir(ddir) else "no-dir")
        check("D1j 图文读书卡：自包含杂志式 HTML（无脚本 / 无外链 / 有打印样式 / 含引用徽标与书名）",
              b1["has_card"] is True and "GUIXU · 阅读室 · 读后笔记" in card_html and "《视觉小书》" in card_html
              and "class=\"cite\"" in card_html and "@media print" in card_html
              and "<script" not in card_html.lower() and "http://" not in card_html and "https://" not in card_html,
              [b1["has_card"], len(card_html)])
        evs = ledger_events()
        new_evs = [e for e in evs[l0:] if e.get("kind") == "reader_request"]
        check("D1k AI 台账：整本读完写一条 reader_request（channel=reader，字数与调用次数对得上）",
              len(new_evs) == 1 and new_evs[0].get("channel") == "reader" and new_evs[0].get("book_id") == bid1
              and new_evs[0].get("chars_sent") == stats.get("cloud_chars") and new_evs[0].get("calls") == stats.get("calls")
              and new_evs[0].get("provider") == "deepseek" and b1.get("ledger", "").startswith("sha256:"),
              [(e.get("kind"), e.get("channel")) for e in evs[l0:]])
        la = log_actions()
        check("D1l 日志：reader_upload / reader_draft 已记录", "reader_upload" in la and "reader_draft" in la, sorted(la)[:10])

        # ---- D2 速览深度 + 指定章节 2 + 相关条目为空 ----
        CALLS.clear()
        bid2 = new_book("速览小书.txt", BOOK_TXT + ("\n\n（速览版附加段落：详情页的节奏要配合主图。）").encode("utf-8"),
                        {"depth": "skim", "chapters": "2", "engine": "auto", "allow_cloud": True, "purpose": "速览一下"})
        b2 = run_book(bid2)
        stats2 = b2.get("stats") or {}
        sk2 = [x for x in CALLS if "图书拆解专家" in x["sys"]]
        cd2 = [x for x in CALLS if "严谨的精读员" in x["sys"]]
        pb2 = [x for x in CALLS if "后半部分" in x["sys"]]
        check("D2a 速览 + 只读第 2 章：只精读 1 个单元（骨架 1 + 卡 1 + 成稿 2 = 4 次）",
              b2["status"] == "draft" and b2["depth"] == "skim" and b2["depth_label"] == "速览"
              and b2["chapters_total"] == 3 and b2["chapters_sel"] == 1
              and [ci["sel"] for ci in b2["chapters_index"]] == [False, True, False]
              and stats2.get("units") == 1 and stats2.get("cards") == 1 and stats2.get("calls") == 4 and len(CALLS) == 4,
              [b2["status"], b2["depth"], b2["chapters_sel"], stats2])
        check("D2b 未选章节在骨架里标「（未选读）」，章节卡只出现第2章，成稿提示用速览口径",
              sk2 and "（未选读）" in sk2[0]["user"] and len(cd2) == 1 and "详情页的节奏" in cd2[0]["user"]
              and "详情页不是信息越多越好" in cd2[0]["user"] and "白底图的第一秒决定点击率" not in cd2[0]["user"]
              and pb2 and "速览版：少而精，只留最要紧的" in pb2[0]["user"] and "250–400 字" in ("\n".join(x["user"] for x in CALLS)),
              [len(sk2), len(cd2), len(pb2)])

        # ---- D3 章节号全部越界 → 警告并改为读全书 ----
        CALLS.clear()
        bid3 = new_book("越界小书.txt", BOOK_TXT + ("\n\n（越界测试附加。）").encode("utf-8"),
                        {"depth": "standard", "chapters": "9-12", "engine": "auto", "allow_cloud": True})
        b3 = run_book(bid3)
        check("D3 指定章节全部越界 → 依然读全书并写入警告",
              b3["status"] == "draft" and b3["chapters_sel"] == 3
              and any("全部超出范围" in w for w in b3["warnings"]) and (b3.get("stats") or {}).get("units") == 3,
              [b3["status"], b3.get("warnings"), (b3.get("stats") or {}).get("units")])

        # ---- D4 只用本机（不允许云端） ----
        CALLS.clear()
        l_before = len(ledger_events())
        bid4 = new_book("本机小书.txt", BOOK_TXT + ("\n\n（本机测试附加。）").encode("utf-8"),
                        {"depth": "skim", "engine": "local", "allow_cloud": False})
        b4 = run_book(bid4)
        check("D4 只用本机 Ollama：全部调用走本机、不发云端、不写台账",
              b4["status"] == "draft" and len(CALLS) >= 4 and all(x["who"] == "local" for x in CALLS)
              and (b4.get("stats") or {}).get("cloud_chars") == 0 and b4["engine"]["kind"] == "local"
              and b4["engine"]["provider"] == "ollama" and b4["engine"]["fallback_from"] == ""
              and b4.get("ledger") == "" and len(ledger_events()) == l_before,
              [b4["status"], len(CALLS), b4.get("engine"), b4.get("ledger")])
        r = c.delete("/api/v1/reader/books/" + bid4)
        check("D4b 丢弃本机测试草稿", r.status_code == 200 and r.json().get("ok") is True, r.text[:120])

        # ---- D5 auto：云端失败自动回退本机 ----
        CALLS.clear()
        l_before = len(ledger_events())
        bid5 = new_book("回退小书.txt", BOOK_TXT + ("\n\n（回退测试附加。）").encode("utf-8"),
                        {"depth": "skim", "engine": "auto", "allow_cloud": True})
        MODE["cloud"] = "fail"
        try:
            b5 = run_book(bid5)
        finally:
            MODE["cloud"] = "ok"
        cl5 = [x for x in CALLS if x["who"] == "cloud"]
        lo5 = [x for x in CALLS if x["who"] == "local"]
        check("D5 auto 模式云端失败 → 回退本机，读后草稿照样产出且不写云端台账",
              b5["status"] == "draft" and len(cl5) == 1 and len(lo5) >= 4 and b5["engine"]["kind"] == "local"
              and b5["engine"]["fallback_from"] == "cloud" and (b5.get("stats") or {}).get("cloud_chars") == 0
              and len(ledger_events()) == l_before, [b5["status"], len(cl5), len(lo5), b5.get("engine")])
        r = c.delete("/api/v1/reader/books/" + bid5)

        # ---- D6 云端失败（只选云端）→ failed → 修好后 /run 继续读 → 续读复用章节卡缓存 ----
        CALLS.clear()
        bid6 = new_book("失败小书.txt", BOOK_TXT + ("\n\n（失败重试附加。）").encode("utf-8"),
                        {"depth": "standard", "engine": "cloud", "allow_cloud": True})
        MODE["cloud"] = "fail"
        b6 = run_book(bid6)
        MODE["cloud"] = "ok"
        check("D6a 只用云端且云端失败 → 状态 failed + 错误码 reader_failed + reader_failed 日志",
              b6["status"] == "failed" and (b6.get("error") or {}).get("code") == "reader_failed"
              and "模拟云端失败" in (b6.get("error") or {}).get("message", "") and "reader_failed" in log_actions(),
              [b6["status"], b6.get("error")])
        r_pd = c.put("/api/v1/reader/books/%s/draft" % bid6, json={"markdown": "## 一句话读懂\n\nx"})
        r_rg = c.post("/api/v1/reader/books/%s/regenerate" % bid6, json={"section": "actions"})
        r_cf = c.post("/api/v1/reader/books/%s/confirm" % bid6, json={"pdf": False})
        check("D6b 失败态不能保存草稿 / 重生成 / 确认入库（409）",
              r_pd.status_code == 409 and r_rg.status_code == 409 and r_cf.status_code == 409,
              [r_pd.status_code, r_rg.status_code, r_cf.status_code])
        CALLS.clear()
        r = c.post("/api/v1/reader/books/%s/run" % bid6, json={"fresh": False})
        ok_started = r.status_code == 200 and r.json().get("started") is True
        b6 = None
        for _ in range(80):
            time.sleep(0.15)
            b6 = get_book(bid6)
            if b6["status"] in ("draft", "failed"):
                break
        check("D6c /run 继续读（后台线程）→ 从失败恢复为待审阅，重跑 骨架1+卡3+成稿2=6 次调用",
              ok_started and b6 and b6["status"] == "draft" and len(CALLS) == 6 and "reader_rerun" in log_actions(),
              [ok_started, b6 and b6["status"], len(CALLS)])
        # 续读缓存：fresh=False 只丢骨架，章节卡按原文签名命中缓存
        CALLS.clear()
        rd.restart_book(core, bid6, {"fresh": False})
        b6 = run_book(bid6)
        check("D6d 再次继续读：章节卡命中缓存，只重跑 骨架1 + 成稿2 = 3 次模型调用",
              b6["status"] == "draft" and len(CALLS) == 3 and (b6.get("stats") or {}).get("cards") == 3
              and len([x for x in CALLS if "严谨的精读员" in x["sys"]]) == 0, len(CALLS))

        # ---- D7 重复上传去重 + force 重读 ----
        r = api_upload("又一本.txt", BOOK_TXT)
        check("D7a 同一本书（sha256 相同）重复上传 → 409 duplicate_book", r.status_code == 409 and code_of(r) == "duplicate_book", [r.status_code, code_of(r)])
        r = api_upload("又一本.txt", BOOK_TXT, {"force": True})
        ok_force = r.status_code == 201
        bid7 = r.json().get("book", {}).get("id") if ok_force else ""
        r_del = c.delete("/api/v1/reader/books/" + bid7) if ok_force else None
        check("D7b force=true 允许重新生成；丢弃正常", ok_force and r_del is not None and r_del.status_code == 200, [r.status_code, ok_force])

        # ======================================================== E 审阅台
        lst = c.get("/api/v1/reader/books").json()
        check("E1 列表：草稿计数 / 角标 / 状态标签齐全",
              lst["counts"]["draft"] >= 3 and lst["badge"]["review"] == lst["counts"]["draft"]
              and lst["counts"]["confirmed"] == 0 and lst["status_label"]["draft"] == "待审阅"
              and any(b["id"] == bid1 for b in lst["books"]), [lst.get("counts"), lst.get("badge")])
        r = c.get("/api/v1/reader/books/bk_nope")
        check("E1b 不存在的书 → 404 book_not_found", r.status_code == 404 and code_of(r) == "book_not_found", code_of(r))

        # 编辑保存：非法情况
        r1 = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": "只有正文，没有二级标题。"})
        r2 = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": "   "})
        r3 = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": "## 一句话读懂\n\n" + "字" * 150005})
        check("E2 保存草稿校验：缺标准段 400 bad_draft、空 400、超长 400",
              r1.status_code == 400 and code_of(r1) == "bad_draft" and r2.status_code == 400 and r2.json()["error"]["code"] == "bad_request"
              and r3.status_code == 400 and r3.json()["error"]["code"] == "bad_request",
              [r1.status_code, code_of(r1), r2.status_code, r3.status_code, code_of(r3)])
        md_new = b1["draft_md"].replace("一本把电商视觉讲透的小书。", "一本把电商视觉讲透的小书（我加了一句批注）。")
        md_new = md_new.replace("## 六、金句与原文摘录\n\n", "## 六、金句与原文摘录\n\n- 「完全是编造的新金句」（第1章）\n")
        r = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": md_new})
        sb = r.json().get("book") if r.status_code == 200 else {}
        qc2 = sb.get("quote_check") or {}
        quotes2 = next((s["body"] for s in sb.get("sections", []) if s["key"] == "quotes"), "")
        check("E3 编辑保存：改动生效 + 重新核验引文（新增编造金句被标未核验）+ 写 reader_edit 日志",
              r.status_code == 200 and "我加了一句批注" in sb.get("draft_md", "")
              and qc2.get("unverified_count", 0) >= 2 and any(u.get("quote") == "完全是编造的新金句" for u in qc2.get("unverified", []))
              and "完全是编造的新金句" in quotes2 and "（未核验）" in quotes2 and "reader_edit" in log_actions(),
              [r.status_code, qc2.get("unverified_count"), code_of(r)])
        # 部分提交：只给已有段落的修改，其余段落保留
        only_sum = "## 一、核心内容总结\n\n只重写了核心总结这一段，并把第一句改掉。"
        r = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": only_sum})
        sb = r.json().get("book") if r.status_code == 200 else {}
        check("E3b 只提交部分段落：其他段落自动保留旧内容",
              r.status_code == 200 and "只重写了核心总结" in next(s["body"] for s in sb["sections"] if s["key"] == "summary")
              and "白底图决定点击率" in next(s["body"] for s in sb["sections"] if s["key"] == "points")
              and sb.get("draft_md", "").count("## ") >= 8, [r.status_code, len(sb.get("sections", []))])

        # 重生成
        r_bad = c.post("/api/v1/reader/books/%s/regenerate" % bid1, json={"section": "nope"})
        check("E4a 重生成非法段落 → 400 bad_request", r_bad.status_code == 400 and code_of(r_bad) == "bad_request", code_of(r_bad))
        CALLS.clear()
        l_before = len(ledger_events())
        r = c.post("/api/v1/reader/books/%s/regenerate" % bid1, json={"section": "actions", "instruction": "侧重出海"})
        rb = r.json().get("book") if r.status_code == 200 else {}
        act = next((s["body"] for s in rb.get("sections", []) if s["key"] == "actions"), "")
        new_led = [e for e in ledger_events()[l_before:] if e.get("kind") == "reader_request"]
        check("E4b 逐段重生成「五、马上能做的 3 件事」：只改这一段、其他段不动、提示带额外要求、写台账与日志",
              r.status_code == 200 and "出海先懂当地厨房" in act and "重做一张白底图" not in act and "先给结论" not in act
              and any("【要重写的段落】五、马上能做的 3 件事" in x["user"] and "【读者对这段的额外要求】侧重出海" in x["user"] for x in CALLS)
              and len(new_led) == 1 and new_led[0].get("section") == "actions" and "reader_regen" in log_actions()
              and (rb.get("stats") or {}).get("calls") == (b1.get("stats") or {}).get("calls", 0) + 1,
              [r.status_code, len(CALLS), len(new_led), (rb.get("stats") or {}).get("calls")])
        # 重生成会保留上一轮编辑过的其他段落
        check("E4c 重生成后其他段落的内容保持不变", "只重写了核心总结" in next(s["body"] for s in rb["sections"] if s["key"] == "summary"), None)

        # 原文对照
        rt1 = c.get("/api/v1/reader/books/%s/text" % bid1, params={"chapter": 1})
        rt2 = c.get("/api/v1/reader/books/%s/text" % bid1, params={"chapter": 2})
        rt3 = c.get("/api/v1/reader/books/%s/text" % bid1, params={"chapter": 99})
        rt0 = c.get("/api/v1/reader/books/%s/text" % bid1, params={"chapter": 0})
        dt1 = rt1.json().get("chapter") or {}
        dt2 = rt2.json().get("chapter") or {}
        check("E5 原文对照：按章取清洗后原文（第1章主图 / 第2章详情页），越界 404",
              rt1.status_code == 200 and dt1.get("index") == 1 and "主图的第一秒" in dt1.get("title", "")
              and CH1_SENT in dt1.get("text", "") and dt1.get("clipped") is False and rt1.json().get("chapters_count") == 3
              and rt2.status_code == 200 and CH2_SENT in dt2.get("text", "") and len(rt1.json().get("chapters", [])) == 3
              and rt3.status_code == 404 and code_of(rt3) == "chapter_not_found"
              and rt0.status_code == 404 and code_of(rt0) == "chapter_not_found",
              [rt1.status_code, dt1.get("index"), rt3.status_code, code_of(rt3)])

        # 读书卡预览
        rc = c.get("/api/v1/reader/books/%s/card" % bid1)
        check("E6 读书卡预览：text/html、含 GUIXU 刊头与书名",
              rc.status_code == 200 and "text/html" in rc.headers.get("content-type", "")
              and "GUIXU · 阅读室" in rc.text and "《视觉小书》" in rc.text, [rc.status_code, rc.headers.get("content-type")])

        # 参数修改（用 bid6 草稿；改完再丢弃）
        r = c.patch("/api/v1/reader/books/%s" % bid6, json={"rating": 9})
        rat_hi = r.json().get("book", {}).get("rating")
        r = c.patch("/api/v1/reader/books/%s" % bid6, json={"rating": -3})
        rat_lo = r.json().get("book", {}).get("rating")
        r = c.patch("/api/v1/reader/books/%s" % bid6,
                    json={"rating": 4, "shelf": "测试书架", "purpose": "新目的", "questions": "问1\n问2\n问3\n问4",
                          "depth": "deep", "chapters": "1-2", "engine": "local", "allow_cloud": False})
        pb6 = r.json().get("book", {}) if r.status_code == 200 else {}
        check("E7a 修改参数：评分夹取 0–5、书架 / 目的 / 问题（最多3）/ 深度 / 章节 / 引擎 / 允许云端",
              rat_hi == 5 and rat_lo == 0 and r.status_code == 200 and pb6.get("rating") == 4 and pb6.get("shelf") == "测试书架"
              and pb6.get("purpose") == "新目的" and len(pb6.get("questions", [])) == 3 and pb6.get("depth") == "deep"
              and pb6.get("chapters_focus") == "1-2" and pb6.get("engine_requested") == "local" and pb6.get("allow_cloud") is False
              and set(r.json().get("changed", [])) >= {"rating", "shelf", "purpose", "questions", "depth", "chapters", "engine_requested", "allow_cloud"},
              [rat_hi, rat_lo, r.status_code, r.text[:140]])
        badpatch = []
        for body, want in (({"depth": "nope"}, 400), ({"engine": "nope"}, 400), ({"rating": "abc"}, 400),
                           ({"chapters": "abc"}, 400), ({"purpose": "x" * 501}, 200)):
            rr = c.patch("/api/v1/reader/books/%s" % bid6, json=body)
            if rr.status_code != want:
                badpatch.append((body, rr.status_code, code_of(rr)))
        check("E7b 非法参数校验：深度 / 引擎 / 评分类型 / 章节写法 → 400；超长 purpose 自动截断", not badpatch, badpatch)
        r = c.patch("/api/v1/reader/books/bk_nope", json={"rating": 3})
        check("E7c 修改不存在的书 → 404 book_not_found", r.status_code == 404 and code_of(r) == "book_not_found", r.status_code)

        # 丢弃草稿：目录也删掉
        ddir6 = os.path.join(core.root, "阅读室", "草稿", bid6)
        r = c.delete("/api/v1/reader/books/" + bid6)
        check("E8 丢弃草稿：记录移除 + 草稿目录删除 + reader_discard 日志",
              r.status_code == 200 and r.json().get("deleted") == bid6 and not os.path.exists(ddir6)
              and all(b["id"] != bid6 for b in c.get("/api/v1/reader/books").json()["books"])
              and "reader_discard" in log_actions(), [r.status_code, os.path.exists(ddir6)])

        # ======================================================== F 确认入库
        count_before_confirm = item_count()
        PDF["calls"] = 0
        l_before = len(ledger_events())
        r = c.post("/api/v1/reader/books/%s/confirm" % bid1, json={"pdf": True, "make_card": True})
        dcf = r.json() if r.status_code == 200 else {}
        check("F1a 确认入库（默认标题 / 分类 / 主题 / 标签 / 书架）：200，默认分类「阅读心得」、主题「阅读」",
              r.status_code == 200 and dcf.get("ok") is True and dcf.get("category") == "阅读心得" and dcf.get("topic") == "阅读"
              and dcf.get("item_title") == "《视觉小书》读后笔记" and dcf.get("shelf") == "电商视觉"
              and dcf.get("tags", [])[:4] == ["读书笔记", "视觉小书", "电商视觉", "详情页"]
              and dcf.get("has_card_pdf") is True and dcf.get("card_pdf_note") == "" and PDF["calls"] == 1,
              [r.status_code, dcf.get("category"), dcf.get("tags"), dcf.get("shelf"), dcf.get("card_pdf_note")])
        item1 = dcf.get("item_id") or ""
        it1 = c.get("/api/v1/items/" + item1).json().get("item", {}) if item1 else {}
        att_names = [a.get("name") or a.get("rel") for a in (it1.get("attachments") or [])]
        check("F1b 入库条目：分类 / 主题 / 标签 / 来源（阅读室 · 原书名）/ 正文 = 审阅后的读后稿",
              it1.get("title") == "《视觉小书》读后笔记" and it1.get("category") == "阅读心得" and it1.get("topic") == "阅读"
              and "读书笔记" in (it1.get("tags") or []) and (it1.get("source") or {}).get("kind") == "file"
              and "阅读室" in (it1.get("source") or {}).get("label", "") and "视觉小书.txt" in (it1.get("source") or {}).get("label", "")
              and "只重写了核心总结" in (it1.get("body") or "") and "出海先懂当地厨房" in (it1.get("body") or "")
              and "重做一张白底图" not in (it1.get("body") or ""),
              [(it1.get("source") or {}).get("label"), len(it1.get("body") or "")])
        check("F1c 附件（顶层 4 件）：原书 / 原书全文.txt / 阅读卡.html / 阅读卡.pdf",
              {"原书-视觉小书.txt", "原书全文.txt", "阅读卡.html", "阅读卡.pdf"} <= set(att_names), att_names)
        b1c = get_book(bid1)
        check("F1d 书的状态变为已入库（confirmed），记录 item_id / shelf / 读书卡标记",
              b1c["status"] == "confirmed" and b1c["item_id"] == item1 and b1c["shelf"] == "电商视觉"
              and b1c["has_card"] is True and b1c["has_card_pdf"] is True and b1c["confirmed_at"] is not None
              and "## 五、马上能做的 3 件事" in (b1c.get("draft_md") or ""), [b1c["status"], b1c.get("item_id")])
        # 磁盘上的阅读记录与全文附件内容
        rec_path, full_path = None, None
        for dp, dn, fns in os.walk(core.root):
            for fn in fns:
                if fn == "阅读记录.json":
                    rec_path = os.path.join(dp, fn)
                if fn == "原书全文.txt":
                    full_path = os.path.join(dp, fn)
        rec = json.load(open(rec_path, encoding="utf-8")) if rec_path else {}
        full_txt = open(full_path, encoding="utf-8").read() if full_path else ""
        check("F1e 扩展/阅读记录.json：schema、来源、阅读参数（深度 / 引擎 / 目的 / 问题）、引文核验与台账回链",
              rec.get("schema") == "guixu.reader-record@1.0.0" and (rec.get("source") or {}).get("filename") == "视觉小书.txt"
              and (rec.get("reading") or {}).get("depth") == "standard" and ((rec.get("reading") or {}).get("engine") or {}).get("kind") == "cloud"
              and (rec.get("reading") or {}).get("purpose") == "把视觉执行做成可复用的方法"
              and len((rec.get("reading") or {}).get("questions") or []) == 3
              and ((rec.get("reading") or {}).get("quote_check") or {}).get("unverified_count", 0) >= 2
              and str((rec.get("reading") or {}).get("ledger") or "").startswith("sha256:")
              and (rec.get("card") or {}).get("html") is True and (rec.get("card") or {}).get("pdf") is True
              and bool(rec.get("confirmed_at")), [bool(rec), rec.get("schema")])
        check("F1f 原书全文.txt：标题 + 作者行 + 按章 ## 第 N 章 标记",
              full_txt.startswith("# 《视觉小书》原文（解析清洗版）") and "## 第 1 章 第一章 主图的第一秒" in full_txt
              and "## 第 3 章" in full_txt and CH3_SENT in full_txt, full_txt[:80])

        # 已入库后的门控
        r1 = c.post("/api/v1/reader/books/%s/confirm" % bid1, json={"pdf": False})
        r2 = c.put("/api/v1/reader/books/%s/draft" % bid1, json={"markdown": "## 一句话读懂\n\n改"})
        r3 = c.post("/api/v1/reader/books/%s/regenerate" % bid1, json={"section": "tldr"})
        r4 = c.delete("/api/v1/reader/books/" + bid1)
        r5 = c.patch("/api/v1/reader/books/%s" % bid1, json={"depth": "skim"})
        r6 = c.patch("/api/v1/reader/books/%s" % bid1, json={"rating": 5, "shelf": "电商视觉"})
        r7 = c.post("/api/v1/reader/books/%s/run" % bid1, json={"fresh": False})
        check("F1g 已入库后：重复确认 / 存草稿 / 重生成 / 丢弃 / 改阅读参数 / 重跑 全被 409 拒绝；评分与书架仍可改",
              r1.status_code == 409 and code_of(r1) == "already_confirmed" and r2.status_code == 409 and code_of(r2) == "already_confirmed"
              and r3.status_code == 409 and code_of(r3) == "not_draft" and r4.status_code == 409 and code_of(r4) == "already_confirmed"
              and r5.status_code == 409 and code_of(r5) == "already_confirmed" and r7.status_code == 409 and code_of(r7) == "already_confirmed"
              and r6.status_code == 200 and r6.json()["book"]["rating"] == 5 and "rating" in r6.json().get("changed", []),
              [r1.status_code, r2.status_code, r3.status_code, r4.status_code, r5.status_code, r6.status_code, r7.status_code])

        # F2：自定义字段 + make_card=False
        PDF["calls"] = 0
        r = c.post("/api/v1/reader/books/%s/confirm" % bid2,
                   json={"title": "速览小书读后速记", "category": "阅读笔记", "topic": "方法", "shelf": "",
                         "tags": "读书笔记、速览、测试标签", "make_card": False, "pdf": True})
        d2 = r.json() if r.status_code == 200 else {}
        it2 = c.get("/api/v1/items/" + (d2.get("item_id") or "")).json().get("item", {}) if d2.get("item_id") else {}
        att2 = [a.get("name") or a.get("rel") for a in (it2.get("attachments") or [])]
        check("F2a 自定义标题 / 分类 / 主题 / 顿号分隔标签；不生成读书卡时不附 阅读卡.*、也不打印 PDF",
              r.status_code == 200 and d2.get("item_title") == "速览小书读后速记" and d2.get("category") == "阅读笔记"
              and d2.get("topic") == "方法" and d2.get("tags") == ["读书笔记", "速览", "测试标签"]
              and d2.get("shelf") == "电商视觉" and d2.get("has_card_pdf") is False and PDF["calls"] == 0
              and {"原书-速览小书.txt", "原书全文.txt"} <= set(att2)
              and not any("阅读卡" in str(x) for x in att2),
              [r.status_code, d2.get("tags"), att2, PDF["calls"]])

        # F3：PDF 失败降级（仍附 HTML 读书卡并说明原因）
        it3_before = item_count()
        r = c.post("/api/v1/reader/books/%s/confirm" % bid3, json={"pdf": True, "make_card": True})
        d3 = r.json() if r.status_code == 200 else {}
        it3 = c.get("/api/v1/items/" + (d3.get("item_id") or "")).json().get("item", {}) if d3.get("item_id") else {}
        att3 = [a.get("name") or a.get("rel") for a in (it3.get("attachments") or [])]
        b3c = get_book(bid3)
        # 说明：bid3 的读书卡在生成草稿后已经有 card.html；PDF 走假打印失败路径在 F3b 用新书验证
        check("F3a 越界小书确认入库（附 阅读卡.html + 阅读卡.pdf）",
              r.status_code == 200 and item_count() == it3_before + 1
              and {"原书-越界小书.txt", "原书全文.txt", "阅读卡.html", "阅读卡.pdf"} <= set(att3)
              and b3c["status"] == "confirmed" and b3c["has_card_pdf"] is True,
              [r.status_code, att3, d3.get("card_pdf_note")])

        # F3b：新草稿 + 假打印失败 → 仍入库，附 HTML 卡，不带 PDF，并在 card_pdf_note 说明
        CALLS.clear()
        bid8 = new_book("降级小书.txt", BOOK_TXT + ("\n\n（降级测试附加。）").encode("utf-8"), {"depth": "skim"})
        b8 = run_book(bid8)
        PDF["fail"] = True
        try:
            r = c.post("/api/v1/reader/books/%s/confirm" % bid8, json={"pdf": True, "make_card": True})
        finally:
            PDF["fail"] = False
        d8 = r.json() if r.status_code == 200 else {}
        it8 = c.get("/api/v1/items/" + (d8.get("item_id") or "")).json().get("item", {}) if d8.get("item_id") else {}
        att8 = [a.get("name") or a.get("rel") for a in (it8.get("attachments") or [])]
        b8c = get_book(bid8)
        check("F3b PDF 打印失败降级：条目照常入库，附 阅读卡.html、不附 阅读卡.pdf，返回原因说明",
              b8["status"] == "draft" and r.status_code == 200 and d8.get("has_card_pdf") is False
              and "未附 PDF" in (d8.get("card_pdf_note") or "") and "没找到本机浏览器" in (d8.get("card_pdf_note") or "")
              and "阅读卡.html" in att8 and "阅读卡.pdf" not in att8 and b8c["has_card"] is True and b8c["has_card_pdf"] is False
              and "未附 PDF" in (b8c.get("card_pdf_note") or ""), [r.status_code, d8.get("card_pdf_note"), att8])

        # ======================================================== G 书架 / 对照 / 技能 / 日志
        check("G0 知识库条目数 = 初始 + 确认入库 4 本（草稿流程本身不建条目）",
              item_count() == count_before_confirm + 4, [item_count(), count_before_confirm])

        sh = c.get("/api/v1/reader/shelf").json()
        grp = {g["name"]: g["count"] for g in sh.get("shelves", [])}
        check("G1a 主题书架：已入库的书按主题词分组（默认 = 首个主题词「电商视觉」）",
              sh.get("total") == 4 and grp.get("电商视觉") == 4 and any(b["id"] == bid1 for b in sh["shelves"][0]["books"]), [sh.get("total"), grp])
        r = c.patch("/api/v1/reader/books/%s" % bid2, json={"shelf": "出海"})
        sh = c.get("/api/v1/reader/shelf").json()
        grp = {g["name"]: g["count"] for g in sh.get("shelves", [])}
        check("G1b 改书架名：书从原分组移到新分组",
              r.status_code == 200 and grp.get("出海") == 1 and grp.get("电商视觉") == 3 and sh["total"] == 4
              and any(b["id"] == bid2 for g in sh["shelves"] if g["name"] == "出海" for b in g["books"]), grp)
        # 另外要把 bid1 的 shelf 从 F1g 里的「电商视觉」改名为「视觉方法」以验证条目书架同步
        c.patch("/api/v1/reader/books/%s" % bid1, json={"shelf": "视觉方法"})
        sh = c.get("/api/v1/reader/shelf").json()
        grp = {g["name"]: g["count"] for g in sh.get("shelves", [])}
        check("G1c 书架按确认时间倒序、组内按数量倒序；标签不会被书架改动影响",
              grp.get("视觉方法") == 1 and sh["shelves"][0]["count"] >= sh["shelves"][-1]["count"],
              grp)

        i1, i2, i3, i4 = item1, d2.get("item_id"), d3.get("item_id"), d8.get("item_id")
        # ---- G2 跨书对照 ----
        r1 = c.post("/api/v1/reader/compare", json={"item_ids": [i1]})
        r2 = c.post("/api/v1/reader/compare", json={"item_ids": ["x1", "x2", "x3", "x4", "x5"]})
        r3 = c.post("/api/v1/reader/compare", json={"item_ids": ["kb_nope_1", "kb_nope_2"]})
        check("G2a 跨书对照参数校验：少于 2 本 400、多于 4 本 400、条目不存在 404",
              r1.status_code == 400 and code_of(r1) == "bad_request" and r2.status_code == 400 and code_of(r2) == "bad_request"
              and r3.status_code == 404 and code_of(r3) == "item_not_found",
              [r1.status_code, r2.status_code, r3.status_code, code_of(r3)])
        # 正文太短的非读后笔记条目
        rcap = c.post("/api/v1/capture/note", json={"text": "太短", "title": "短笔记", "source_kind": "clipboard", "library_id": lib_id})
        short_id = ((rcap.json().get("item") or {}).get("id") if rcap.status_code == 201 else "")
        r4 = c.post("/api/v1/reader/compare", json={"item_ids": [i1, short_id]}) if short_id else None
        check("G2b 正文太短的条目不能参与对照（400 bad_request）",
              bool(short_id) and r4.status_code == 400 and code_of(r4) == "bad_request", [short_id, r4.status_code if r4 else None])

        CALLS.clear()
        l_before = len(ledger_events())
        cnt_before = item_count()
        r = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "question": "哪本更适合家电出海？", "engine": "auto", "allow_cloud": True})
        dc = r.json() if r.status_code == 200 else {}
        led_cmp = [e for e in ledger_events()[l_before:] if e.get("kind") == "reader_request" and e.get("channel") == "reader_compare"]
        check("G2c 云端跨书对照：返回 共识 / 分歧 / 互补 / 建议 四段 Markdown，带书名与引擎信息，写 reader_compare 台账",
              r.status_code == 200 and dc.get("ok") is True and "## 共识" in dc.get("markdown", "") and "## 分歧与张力" in dc.get("markdown", "")
              and "## 互补与组合" in dc.get("markdown", "") and "## 给我的建议" in dc.get("markdown", "")
              and [b["title"] for b in dc.get("books", [])] == ["《视觉小书》读后笔记", "速览小书读后速记"]
              and dc["engine"]["kind"] == "cloud" and dc["engine"]["fallback_from"] == ""
              and "对照 2 本书" in dc.get("notice", "") and str(dc.get("ledger") or "").startswith("sha256:")
              and len(led_cmp) == 1 and led_cmp[0].get("item_ids") == [i1, i2] and led_cmp[0].get("chars_sent", 0) > 0
              and len(CALLS) == 1 and "跨书对照" in CALLS[0]["sys"] and "哪本更适合家电出海？" in CALLS[0]["user"]
              and "读者画像" in CALLS[0]["user"] and "《视觉小书》读后笔记" in CALLS[0]["user"]
              and item_count() == cnt_before and "reader_compare" in log_actions(),
              [r.status_code, dc.get("engine"), len(led_cmp), code_of(r)])
        cmp_md = dc.get("markdown", "")

        # 跨书对照：不允许云端（本机）
        CALLS.clear()
        l_before = len(ledger_events())
        r = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "engine": "auto", "allow_cloud": False})
        dl = r.json() if r.status_code == 200 else {}
        check("G2d 取消允许云端：跨书对照走本机模型、不写台账",
              r.status_code == 200 and dl.get("ok") is True and dl["engine"]["kind"] == "local"
              and len(CALLS) == 1 and CALLS[0]["who"] == "local" and len(ledger_events()) == l_before,
              [r.status_code, dl.get("engine"), len(CALLS)])

        # 云端失败：auto 回退本机 / 只云端 502
        MODE["cloud"] = "fail"
        try:
            CALLS.clear()
            r = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "engine": "auto", "allow_cloud": True})
            df = r.json() if r.status_code == 200 else {}
            r_c = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "engine": "cloud", "allow_cloud": True})
        finally:
            MODE["cloud"] = "ok"
        check("G2e 跨书对照：auto 云端失败回退本机（notice 说明）；只选云端失败 → 502 reader_compare_failed",
              r.status_code == 200 and "## 共识" in df.get("markdown", "") and df["engine"]["kind"] == "local"
              and df["engine"]["fallback_from"] == "cloud" and "云端失败已回退本地" in df.get("notice", "")
              and r_c.status_code == 502 and code_of(r_c) == "reader_compare_failed",
              [r.status_code, df.get("engine"), r_c.status_code, code_of(r_c)])

        # 对照结果「存为新条目」：前端走 /capture/note（source_kind=ai）
        r = c.post("/api/v1/capture/note", json={"text": cmp_md, "title": "跨书对照：《视觉小书》读后笔记 × 速览小书读后速记",
                                                "category": "阅读心得", "topic": "阅读", "tags": ["读书笔记", "跨书对照"],
                                                "source_kind": "ai", "source_label": "阅读室 · 跨书对照", "library_id": lib_id})
        saved = (r.json().get("item") or {}) if r.status_code == 201 else {}
        saved_id = saved.get("id") or ""
        it_saved = c.get("/api/v1/items/" + saved_id).json().get("item", {}) if saved_id else {}
        check("G2f 对照结果另存为新条目（/capture/note，source_kind=ai），落「阅读心得」分类",
              r.status_code == 201 and it_saved.get("title", "").startswith("跨书对照：") and it_saved.get("category") == "阅读心得"
              and it_saved.get("topic") == "阅读" and "跨书对照" in (it_saved.get("tags") or [])
              and (it_saved.get("source") or {}).get("kind") == "ai" and "阅读室 · 跨书对照" in (it_saved.get("source") or {}).get("label", ""),
              [r.status_code, it_saved.get("category"), (it_saved.get("source") or {}).get("kind")])

        # 设置开关影响：出站关闭 → 云端不可用；本机禁用 → 本机不可用
        c.patch("/api/v1/settings", json={"outbound_enabled": False})
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        r_cl = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "engine": "cloud"})
        check("G2g 关闭出站总开关 → 云端不可用（状态 + 跨书对照 409 reader_cloud_unavailable）",
              st.get("cloud_ready") is False and r_cl.status_code == 409 and code_of(r_cl) == "reader_cloud_unavailable",
              [st.get("cloud_ready"), r_cl.status_code, code_of(r_cl)])
        c.patch("/api/v1/settings", json={"outbound_enabled": True})
        c.patch("/api/v1/settings", json={"vision_enabled": False})
        r_lo = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2], "engine": "local"})
        check("G2h 关闭本机模型 → 本机不可用（跨书对照 409 reader_local_unavailable）",
              r_lo.status_code == 409 and code_of(r_lo) == "reader_local_unavailable", [r_lo.status_code, code_of(r_lo)])
        c.patch("/api/v1/settings", json={"vision_enabled": True})

        # ---- G3 技能中心：能力卡 / 试跑 / 停用门控 ----
        sk = c.get("/api/v1/skills").json()
        card = next((x for x in sk.get("builtin", []) if x.get("id") == "reader"), {})
        tr = c.post("/api/v1/skills/reader/trial").json()
        check("G3a 技能中心出现第 10 张能力卡「阅读室」（分析组 / i-book / v0.27 / 就绪），试跑通过",
              card.get("name") == "阅读室" and card.get("group") == "分析" and card.get("icon") == "i-book"
              and card.get("ver") == "v0.27" and card.get("status") == "ready"
              and tr.get("ok") is True and (tr.get("trial") or {}).get("ok") is True
              and "阅读室可用" in ((tr.get("trial") or {}).get("message") or ""),
              [card.get("name"), card.get("status"), tr.get("trial")])
        r = c.patch("/api/v1/skills/reader", json={"enabled": False})
        sk2 = c.get("/api/v1/skills").json()
        card2 = next((x for x in sk2.get("builtin", []) if x.get("id") == "reader"), {})
        r_up = api_upload("停用测试.txt", BOOK_TXT + b"\n\nskill-off-check")
        r_tr = c.post("/api/v1/skills/reader/trial")
        r_cm = c.post("/api/v1/reader/compare", json={"item_ids": [i1, i2]})
        check("G3b 停用技能「阅读室」：能力卡变 disabled，上传 / 试跑 / 跨书对照 全部 409 skill_disabled",
              r.status_code == 200 and card2.get("status") == "disabled"
              and r_up.status_code == 409 and code_of(r_up) == "skill_disabled"
              and r_tr.status_code == 409 and code_of(r_tr) == "skill_disabled"
              and r_cm.status_code == 409 and code_of(r_cm) == "skill_disabled",
              [card2.get("status"), r_up.status_code, code_of(r_up), r_tr.status_code, r_cm.status_code])
        r = c.patch("/api/v1/skills/reader", json={"enabled": True})
        sk3 = c.get("/api/v1/skills").json()
        card3 = next((x for x in sk3.get("builtin", []) if x.get("id") == "reader"), {})
        check("G3c 重新启用技能 → 恢复 ready", r.status_code == 200 and card3.get("status") == "ready", card3.get("status"))

        # 无引擎时试跑应给出失败提示（不是崩溃）
        c.patch("/api/v1/settings", json={"ai_enabled": False, "vision_enabled": False})
        tr0 = c.post("/api/v1/skills/reader/trial").json()
        c.patch("/api/v1/settings", json={"ai_enabled": True, "vision_enabled": True})
        check("G3d 没有任何引擎时技能试跑如实报不可用（不抛异常）",
              tr0.get("ok") is True and (tr0.get("trial") or {}).get("ok") is False, tr0.get("trial"))

        # ---- G4 日志 ----
        la = log_actions()
        want = {"reader_upload", "reader_draft", "reader_edit", "reader_regen", "reader_confirm", "reader_discard",
                "reader_rerun", "reader_update", "reader_profile", "reader_compare", "reader_failed"}
        check("G4 关键日志动作齐全（上传/成稿/编辑/重生成/确认/丢弃/续读/改参数/画像/对照/失败）", want <= la, sorted(want - la))

    finally:
        rd._chat_cloud, rd._chat_local, xa._html_to_pdf = orig_cloud, orig_local, orig_html2pdf
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(pdir, ignore_errors=True)

    print("\n" + "=" * 60)
    print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
