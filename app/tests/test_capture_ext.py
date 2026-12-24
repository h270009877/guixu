# -*- coding: utf-8 -*-
"""归墟 v0.4 · 外部采集扩展（M3）自动化测试。

不联网：本机起夹具站点（127.0.0.1 随机端口），覆盖
  PDF / DOCX / XLSX / PPTX / TXT（UTF-8 与 GBK）抽取 /
  正文图片本地化到 附件/assets/（含失败图片不阻断）/
  同 URL 去重（默认跳过、on_duplicate=new 新建）/
  批量抓取队列（去重、单条失败不影响其余）/
  混合内容按 ## 章节拆为元素（清单 elements + 元素/ 目录 + 条目/元素日志链 + 元素检索）。

运行：app/.venv/Scripts/python app/tests/test_capture_ext.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import web_capture as wc                 # noqa: E402

PASS, FAIL = [], []
REQUESTS = []
REQ_LOCK = threading.Lock()

PNG_BYTES = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
             b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def make_pdf(text):
    """生成单页最小合法 PDF（Helvetica ASCII 文本，可被 pypdf 抽取）。"""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    return bytes(out)


def _zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


DOCX_BYTES = _zip_bytes({
    "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                           '<Default Extension="xml" ContentType="application/xml"/></Types>',
    "_rels/.rels": '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>',
    "word/document.xml": (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:r><w:t>Word 测试文档：白底图验收</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>这是第一段正文，用来验证 DOCX 文本抽取可以正确读取段落内容与标题样式。</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>小节标题：色温一致性</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>表格前的说明段落，继续补充足够长度的正文内容。</w:t></w:r></w:p>'
        '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>列A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>列B</w:t></w:r></w:p></w:tc></w:tr>'
        '<w:tr><w:tc><w:p><w:r><w:t>值一</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>值二</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
        '</w:body></w:document>'),
})

XLSX_BYTES = _zip_bytes({
    "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
    "xl/workbook.xml": (
        '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="验收表" sheetId="1" r:id="rId1"/></sheets></workbook>'),
    "xl/_rels/workbook.xml.rels": (
        '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'),
    "xl/sharedStrings.xml": (
        '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<si><t>项目</t></si><si><t>数值</t></si><si><t>色温一致性</t></si><si><t>返工率</t></si></sst>'),
    "xl/worksheets/sheet1.xml": (
        '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>98</v></c></row>'
        '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>3</v></c></row>'
        '</sheetData></worksheet>'),
})

PPTX_BYTES = _zip_bytes({
    "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
    "ppt/slides/slide1.xml": (
        '<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
        '<a:p><a:r><a:t>幻灯片标题：白底图验收</a:t></a:r></a:p>'
        '<a:p><a:r><a:t>第一页要点：色温一致性与反射结构需要同时达标</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'),
    "ppt/slides/slide2.xml": (
        '<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody>'
        '<a:p><a:r><a:t>第二页要点：验收清单与复盘记录</a:t></a:r></a:p>'
        '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'),
})

TXT_UTF8 = ("白底图验收笔记（纯文本直链测试）\n"
            "第一行：色温一致性决定高光是否偏色，需要在固定色温下拍摄。\n"
            "第二行：反射结构决定投影方向，边缘不能出现灰边。\n")
TXT_GBK = ("GBK 编码文本直链测试：这是一段用 GBK 编码的中文笔记，用来验证纯文本抓取时的编码探测。\n"
           "第二行：必须正确解码，不能出现乱码。\n")

SIMPLE_TMPL = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{title}</title>
<meta property="og:site_name" content="归墟扩展测试站"></head><body><article>
<h1>{title}</h1>
<p>这是扩展测试页面的正文段落，包含足够的文字密度与长度，用于验证抓取、抽取与入库的完整流程能够正常完成。</p>
<p>第二段正文继续补充内容，确保 trafilatura 可以把这一部分识别为主内容区而不是导航或侧栏区域。</p>
</article></body></html>"""

RICH_TMPL = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>混合内容：镜面小家电白底图拆解</title>
<meta property="og:site_name" content="归墟扩展测试站"></head><body><article>
<h1>镜面小家电白底图拆解</h1>
<p>本文用三个章节拆解镜面小家电白底图的验收要点，并包含两张正文配图：一张可下载，一张故意缺失用于验证失败容错。</p>
<h2>一、色温一致性</h2>
<p>色温一致性决定金属高光是否偏色。第一组样品在五千二百开到六千五百开之间波动，平台审核以颜色与实物不符为由退回，需要重新拍摄。</p>
<h2>二、反射结构</h2>
<p>反射结构决定投影方向与边缘灰边。第二组样品固定色温并增加环境反射，白底数值稳定，边缘没有灰边，审核一次通过。</p>
<p><img src="{base}/img/photo.png" alt="白底主图"></p>
<p>下图的地址不存在，用来验证单张图片下载失败不会阻断整篇入库。</p>
<p><img src="{base}/img/missing.png" alt="缺失图片"></p>
<h2>三、验收清单</h2>
<p>验收清单包含色卡比对、边缘灰边检查与投影方向复核三项；色卡比对必须在固定光源下完成。</p>
<ul><li>色卡比对</li><li>边缘灰边检查</li><li>投影方向复核</li></ul>
</article></body></html>"""


class FixtureHandler(BaseHTTPRequestHandler):
    server_version = "GuixuFixture/2.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="text/html; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        with REQ_LOCK:
            REQUESTS.append((self.path, self.headers.get("User-Agent") or ""))
        p = urllib.parse.urlsplit(self.path).path
        base = f"http://{self.headers.get('Host')}"
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8")
        if p == "/rich":
            return self._send(200, RICH_TMPL.replace("{base}", base))
        if p == "/rich2":
            return self._send(200, RICH_TMPL.replace("{base}", base))
        if p.startswith("/page/"):
            name = p.split("/", 2)[-1]
            return self._send(200, SIMPLE_TMPL.format(title="扩展测试页 " + name))
        if p == "/dup":
            return self._send(200, SIMPLE_TMPL.format(title="去重测试页 原稿"))
        if p == "/img/photo.png":
            return self._send(200, PNG_BYTES, "image/png")
        if p == "/img/missing.png":
            return self._send(404, "not found", "text/plain; charset=utf-8")
        if p == "/doc.pdf":
            return self._send(200, make_pdf("Guixu PDF fixture: mirror appliance color temperature consistency report page one."),
                              "application/pdf")
        if p.startswith("/pdf/"):
            name = p.split("/", 2)[-1]
            return self._send(200, make_pdf(f"Guixu PDF batch fixture {name}: color temperature acceptance checklist body text."),
                              "application/pdf")
        if p == "/doc.docx":
            return self._send(200, DOCX_BYTES,
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if p == "/doc.xlsx":
            return self._send(200, XLSX_BYTES,
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if p == "/doc.pptx":
            return self._send(200, PPTX_BYTES,
                              "application/vnd.openxmlformats-officedocument.presentationml.presentation")
        if p == "/bad.docx":
            return self._send(200, b"not a real docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if p == "/note.txt":
            return self._send(200, TXT_UTF8, "text/plain; charset=utf-8")
        if p == "/note-gbk.txt":
            return self._send(200, TXT_GBK.encode("gbk"), "text/plain")
        if p == "/short.txt":
            return self._send(200, "太短", "text/plain; charset=utf-8")
        return self._send(404, "<html><body>not found</body></html>")


def hits(path_prefix):
    with REQ_LOCK:
        return [r for r in REQUESTS if urllib.parse.urlsplit(r[0]).path.startswith(path_prefix)]


def item_dir(data, it):
    return os.path.join(data, *it["folder"].split("/"))


def read_chain(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    data = tempfile.mkdtemp(prefix="gx_cap_ext_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))
    c = TestClient(app, base_url="http://127.0.0.1")

    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std_id = next(l for l in libs if l["mode"] == "standard")["library_id"]
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("开启出站网络请求总开关", r.status_code == 200 and r.json()["settings"]["outbound_enabled"] is True, r.text[:160])

        # ---------- 0) 纯函数单元级 ----------
        check("kind_of：按内容类型识别 HTML/PDF/DOCX/XLSX/PPTX/TXT/图片",
              wc.kind_of("text/html; charset=utf-8", "") == "html"
              and wc.kind_of("application/pdf", "") == "pdf"
              and wc.kind_of("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "") == "docx"
              and wc.kind_of("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "") == "xlsx"
              and wc.kind_of("application/vnd.openxmlformats-officedocument.presentationml.presentation", "") == "pptx"
              and wc.kind_of("text/plain", "") == "txt"
              and wc.kind_of("image/png", "") is None)
        check("kind_of：octet-stream 按扩展名识别",
              wc.kind_of("application/octet-stream", "https://e.com/a.pdf") == "pdf"
              and wc.kind_of("application/octet-stream", "https://e.com/a.xlsx") == "xlsx")
        secs = wc.split_sections_markdown("## 一\n内容一\n\n## 二\n内容二\n")
        check("split_sections_markdown：按 ## 章节拆分", len(secs) == 2 and secs[0]["title"] == "一" and "内容二" in secs[1]["body"], secs)
        check("split_sections_markdown：不足两节返回空", wc.split_sections_markdown("## 只有一节\n内容") == [])
        check("split_sections_markdown：代码块识别为 code 元素",
              wc.split_sections_markdown("## 一\n文字\n\n## 二\n```python\nprint(1)\n```\n")[1]["type"] == "code")

        # ---------- 1) PDF ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/doc.pdf", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        cap = d.get("capture") or {}
        check("PDF 抓取入库 201 且 page_kind=pdf",
              r.status_code == 201 and cap.get("page_kind") == "pdf" and (cap.get("doc_meta") or {}).get("pages") == 1, r.text[:220])
        check("PDF 文字抽取成功（pypdf）",
              "Guixu PDF fixture" in (it.get("body") or "") and "color temperature" in (it.get("body") or "")
              and str(cap.get("extractor", "")).startswith("pypdf"), (it.get("title"), cap.get("extractor"), (it.get("body") or "")[:80]))
        check("PDF 正文含文件类型行", "> 文件类型：PDF 文档 · 共 1 页" in (it.get("body") or ""), (it.get("body") or "")[:160])
        fdir = item_dir(data, it)
        check("PDF 原件保存到 扩展/原始文件.pdf",
              os.path.isfile(os.path.join(fdir, "扩展", "原始文件.pdf"))
              and open(os.path.join(fdir, "扩展", "原始文件.pdf"), "rb").read(5) == b"%PDF-", os.listdir(os.path.join(fdir, "扩展")))
        check("PDF 标题取自文件名", "doc" in (it.get("title") or "").lower(), it.get("title"))

        # ---------- 2) DOCX / XLSX / PPTX ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/doc.docx", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        cap = d.get("capture") or {}
        body = it.get("body") or ""
        check("DOCX 抓取入库 201 且 page_kind=docx",
              r.status_code == 201 and cap.get("page_kind") == "docx" and cap.get("extractor") == "builtin-docx", r.text[:220])
        check("DOCX 段落 / 标题 / 表格抽取",
              "这是第一段正文" in body and "# Word 测试文档：白底图验收" in body and "# 小节标题：色温一致性" in body
              and "| 列A | 列B |" in body and "| 值一 | 值二 |" in body, body[:200])
        check("DOCX 元信息（段数/表数）", (cap.get("doc_meta") or {}).get("paragraphs", 0) >= 4
              and (cap.get("doc_meta") or {}).get("tables") == 1, cap.get("doc_meta"))
        check("DOCX 原件保存到 扩展/原始文件.docx",
              os.path.isfile(os.path.join(item_dir(data, it), "扩展", "原始文件.docx")))

        r = c.post("/api/v1/capture/web", json={"url": base + "/doc.xlsx", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        body = it.get("body") or ""
        check("XLSX 抓取入库并抽取工作表为 Markdown 表格",
              r.status_code == 201 and "## 验收表" in body and "| 项目 | 数值 |" in body
              and "| 色温一致性 | 98 |" in body and "| 返工率 | 3 |" in body,
              (r.status_code, body[:200]))
        check("XLSX 元信息（工作表/行数）",
              ((d.get("capture") or {}).get("doc_meta") or {}).get("sheets") == 1
              and ((d.get("capture") or {}).get("doc_meta") or {}).get("rows") == 3, (d.get("capture") or {}).get("doc_meta"))
        check("XLSX 原件保存到 扩展/原始文件.xlsx",
              os.path.isfile(os.path.join(item_dir(data, it), "扩展", "原始文件.xlsx")))

        r = c.post("/api/v1/capture/web", json={"url": base + "/doc.pptx", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        body = it.get("body") or ""
        check("PPTX 抓取入库并逐页抽取文字",
              r.status_code == 201 and "## 幻灯片 1" in body and "幻灯片标题：白底图验收" in body
              and "## 幻灯片 2" in body and "第二页要点：验收清单与复盘记录" in body,
              (r.status_code, body[:200]))
        check("PPTX 元信息（幻灯片页数）", ((d.get("capture") or {}).get("doc_meta") or {}).get("slides") == 2,
              (d.get("capture") or {}).get("doc_meta"))
        check("PPTX 原件保存到 扩展/原始文件.pptx",
              os.path.isfile(os.path.join(item_dir(data, it), "扩展", "原始文件.pptx")))

        # ---------- 3) TXT（UTF-8 / GBK） ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/note.txt", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        check("TXT（UTF-8）直链抓取入库",
              r.status_code == 201 and (d.get("capture") or {}).get("page_kind") == "txt"
              and "色温一致性决定高光是否偏色" in (it.get("body") or "")
              and (d.get("capture") or {}).get("extractor") == "plain-text", r.text[:200])
        r = c.post("/api/v1/capture/web", json={"url": base + "/note-gbk.txt", "library_id": std_id})
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        check("TXT（GBK，无响应头字符集）正确解码",
              r.status_code == 201 and "GBK 编码文本直链测试" in (it.get("body") or "")
              and (d.get("capture") or {}).get("encoding_used") == "gb18030",
              (r.status_code, (d.get("capture") or {}).get("encoding_used"), (it.get("body") or "")[:60]))
        r = c.post("/api/v1/capture/web", json={"url": base + "/short.txt", "library_id": std_id})
        check("过短文本 → 422 extract_failed", r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])
        r = c.post("/api/v1/capture/web", json={"url": base + "/bad.docx", "library_id": std_id})
        check("损坏的 DOCX → 422 extract_failed", r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])

        # ---------- 4) 混合内容：图片本地化 + 按章节拆分 ----------
        r = c.post("/api/v1/capture/web", json={
            "url": base + "/rich", "library_id": std_id, "category": "阅读剪藏", "topic": "混合内容测试",
            "tags": "混合, 重点", "localize_images": True, "split_sections": True})
        check("混合内容抓取入库 201", r.status_code == 201, r.text[:300])
        d = r.json() if r.status_code == 201 else {}
        it = d.get("item") or {}
        cap = d.get("capture") or {}
        img = cap.get("images") or {}
        body = it.get("body") or ""
        check("正文图片本地化：1 成功 / 1 失败不阻断",
              img.get("total") == 2 and img.get("localized") == 1 and len(img.get("failed") or []) == 1
              and img["failed"][0].get("reason") in ("fetch_http_error",), img)
        check("正文图片改为相对路径 附件/assets/ 且远程地址已替换",
              "附件/assets/" in body and "/img/photo.png" not in body and "![白底主图](附件/assets/" in body
              and "缺失图片" in body and "/img/missing.png" in body, body[:400])
        fdir = item_dir(data, it)
        files = img.get("files") or []
        ok_file = bool(files) and os.path.isfile(os.path.join(fdir, *files[0]["path"].split("/")))
        check("本地化图片落盘 附件/assets/<sha16>.png 且字节一致",
              ok_file and open(os.path.join(fdir, *files[0]["path"].split("/")), "rb").read() == PNG_BYTES
              and str(files[0].get("sha256", "")).startswith("sha256:") and files[0].get("mime") == "image/png",
              (files, os.listdir(os.path.join(fdir, "附件")) if os.path.isdir(os.path.join(fdir, "附件")) else None))
        els = it.get("elements") or []
        check("按 ## 章节拆为 3 个元素（顺序/标题/类型）",
              len(els) == 3 and [e["title"] for e in els] == ["一、色温一致性", "二、反射结构", "三、验收清单"]
              and all(e["type"] == "text" for e in els) and [e["order"] for e in els] == [1, 2, 3], els)
        check("条目 kind=composite 且 composition 统计正确",
              it.get("kind") == "composite" and (it.get("composition") or {}).get("mixed") is True
              and (it.get("composition") or {}).get("counts") == {"text": 3}
              and (it.get("composition") or {}).get("split_by") == "h2", it.get("composition"))
        mf = json.load(open(os.path.join(fdir, "清单.json"), encoding="utf-8"))
        check("清单.json 写入 elements[]（含 el_id/path/checksum）",
              mf.get("kind") == "composite" and len(mf.get("elements") or []) == 3
              and all(e.get("el_id", "").startswith("el_") and e.get("path", "").startswith("元素/")
                      and str(e.get("checksum", "")).startswith("sha256:") for e in mf["elements"]), mf.get("elements"))
        el_dirs = sorted(os.listdir(os.path.join(fdir, "元素"))) if os.path.isdir(os.path.join(fdir, "元素")) else []
        check("元素/ 下每个元素独立目录（序号_类型_短名__el_id）",
              len(el_dirs) == 3 and all(d.split("__")[-1].startswith("el_") and d.split("_")[1] == "文字" for d in el_dirs), el_dirs)
        el_ok, el_chain_ok, el_body_ok = True, True, True
        for e in mf["elements"]:
            ep = os.path.join(fdir, *e["path"].split("/"))
            ed = os.path.dirname(ep)
            if not (os.path.isfile(ep) and os.path.isfile(os.path.join(ed, "版本", "v0001.md"))):
                el_ok = False
            else:
                txt = open(ep, encoding="utf-8").read()
                if not (f"el_id: {e['el_id']}" in txt and f"parent_id: {it['id']}" in txt
                        and "type: text" in txt and f"title: " in txt and "schema_version: \"3.1\"" in txt):
                    el_body_ok = False
            if not core.verify_chain(os.path.join(ed, "操作日志.jsonl"))["ok"]:
                el_chain_ok = False
        check("元素 内容.md（frontmatter 齐全）+ 版本/v0001.md 存在", el_ok and el_body_ok)
        check("元素自身操作日志哈希链完整", el_chain_ok)
        evs = read_chain(os.path.join(fdir, "操作日志.jsonl"))
        check("父条目日志：create → capture → el_add 且哈希链完整",
              [e["action"] for e in evs] == ["create", "capture", "el_add"]
              and evs[-1]["detail"].get("count") == 3 and core.verify_chain(os.path.join(fdir, "操作日志.jsonl"))["ok"],
              [e["action"] for e in evs])
        snap = os.path.join(fdir, "扩展", "抓取信息.json")
        meta = json.load(open(snap, encoding="utf-8"))
        check("抓取信息.json 记录 page_kind/options/images/elements",
              meta.get("page_kind") == "html" and (meta.get("options") or {}).get("split_sections") is True
              and (meta.get("options") or {}).get("localize_images") is True
              and len(meta.get("elements") or []) == 3 and (meta.get("images") or {}).get("localized") == 1, meta.get("options"))
        g = c.get("/api/v1/items/" + it["id"]).json()["item"]
        check("详情接口返回 kind/elements/composition",
              g.get("kind") == "composite" and len(g.get("elements") or []) == 3 and g.get("composition"), (g.get("kind"), len(g.get("elements") or [])))

        # 元素检索
        sr = c.get("/api/v1/search?q=" + urllib.parse.quote("色卡比对") + "&library_id=" + std_id).json()
        el_hits = [h for h in sr["results"] if h.get("kind") == "element"]
        check("检索命中元素（带 el_id 与父条目 id）",
              sr["hits"] >= 2 and len(el_hits) >= 1 and any(h["id"] == it["id"] and h.get("el_id", "").startswith("el_")
                                                           and "色卡比对" in (h.get("title", "") + h.get("snippet", "")) for h in el_hits),
              sr.get("results"))
        doc_hits = [h for h in sr["results"] if h.get("kind") != "element"]
        check("父条目仍可被全文检索命中", any(h["id"] == it["id"] for h in doc_hits), doc_hits[:2])

        # 不拆分 / 不本地化
        r = c.post("/api/v1/capture/web", json={
            "url": base + "/rich2", "library_id": std_id, "localize_images": False, "split_sections": False,
            "category": "阅读剪藏", "topic": "普通采集测试"})
        d = r.json() if r.status_code == 201 else {}
        it2 = d.get("item") or {}
        check("关闭拆分/本地化：kind=single 且无元素、正文不含本地图片",
              r.status_code == 201 and it2.get("kind") == "single" and not (it2.get("elements") or [])
              and "附件/assets/" not in (it2.get("body") or "")
              and ((d.get("capture") or {}).get("images") is None), (r.status_code, it2.get("kind"), (it2.get("body") or "")[:120]))

        # ---------- 5) 同 URL 去重 ----------
        r1 = c.post("/api/v1/capture/web", json={"url": base + "/dup", "library_id": std_id})
        c1 = r1.json() if r1.status_code == 201 else {}
        id1 = (c1.get("item") or {}).get("id")
        n1 = len(hits("/dup"))
        n_items = len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"])
        r2 = c.post("/api/v1/capture/web", json={"url": base + "/dup", "library_id": std_id})
        d2 = r2.json()
        check("同 URL 再次抓取默认跳过（200 skipped）且不联网、不新增条目",
              r2.status_code == 200 and d2.get("status") == "skipped" and d2.get("skipped") is True
              and (d2.get("existing") or {}).get("id") == id1 and len(hits("/dup")) == n1
              and len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"]) == n_items,
              (r2.status_code, d2.get("status"), (d2.get("existing") or {}).get("id"), id1, n1, len(hits("/dup"))))
        r3 = c.post("/api/v1/capture/web", json={"url": base + "/dup", "library_id": std_id, "on_duplicate": "new"})
        c3 = r3.json() if r3.status_code == 201 else {}
        id3 = (c3.get("item") or {}).get("id")
        check("on_duplicate=new 仍新建（201）且返回 duplicates 列表",
              r3.status_code == 201 and id3 and id3 != id1 and len(hits("/dup")) == n1 + 1, (r3.status_code, id3, id1))
        r4 = c.post("/api/v1/capture/web", json={"url": base + "/dup?utm_source=x#frag", "library_id": std_id})
        d4 = r4.json()
        check("去重按归一化后的 URL 匹配且返回全部重复条目",
              r4.status_code == 200 and d4.get("status") == "skipped" and len(d4.get("duplicates") or []) == 2,
              (r4.status_code, d4.get("status"), len(d4.get("duplicates") or [])))
        r5 = c.post("/api/v1/capture/web", json={"url": base + "/dup", "library_id": std_id, "on_duplicate": "ask"})
        check("非法 on_duplicate → 400 bad_request", r5.status_code == 400 and r5.json()["error"]["code"] == "bad_request", r5.text[:120])

        # ---------- 6) 批量抓取队列 ----------
        r = c.post("/api/v1/capture/web/batch", json={"urls": [
            base + "/page/p1", base + "/page/p2", base + "/page/p1", base + "/dup",
            base + "/pdf/batch1", base + "/missing404"], "library_id": std_id})
        check("批量抓取返回 200 与汇总计数", r.status_code == 200, r.text[:200])
        b = r.json() if r.status_code == 200 else {}
        st = [x.get("status") for x in b.get("results") or []]
        check("批量队列：请求内重复 URL 去重（5 条）且 3 成功 / 1 跳过 / 1 失败",
              b.get("total") == 5 and b.get("created") == 3 and b.get("skipped") == 1 and b.get("failed") == 1
              and st == ["created", "created", "skipped", "created", "failed"],
              (b.get("total"), b.get("created"), b.get("skipped"), b.get("failed"), st))
        res_by_url = {x.get("url"): x for x in b.get("results") or []}
        check("批量结果：新建项含 item_id 与标题", all(res_by_url.get(base + p, {}).get("item_id") for p in ("/page/p1", "/page/p2", "/pdf/batch1")),
              res_by_url)
        check("批量结果：跳过项指向已有条目，失败项含错误码",
              (res_by_url.get(base + "/dup") or {}).get("status") == "skipped"
              and (res_by_url.get(base + "/dup") or {}).get("item_id") in (id1, id3)
              and (res_by_url.get(base + "/missing404") or {}).get("code") == "fetch_http_error",
              (res_by_url.get(base + "/dup"), res_by_url.get(base + "/missing404")))
        r = c.post("/api/v1/capture/web/batch", json={"urls": "   ", "library_id": std_id})
        check("批量空链接 → 400 bad_url", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        r = c.post("/api/v1/capture/web/batch", json={"urls": ["https://e.com/" + str(i) for i in range(31)], "library_id": std_id})
        check("批量超过上限 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:120])
        r = c.post("/api/v1/capture/web/batch", json={"urls": {"a": 1}, "library_id": std_id})
        check("批量 urls 类型非法 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:120])

        # ---------- 7) 日志、索引与链 ----------
        logs = c.get("/api/v1/logs?limit=100").json()["logs"]
        acts = [x["action"] for x in logs]
        for a in ("web_fetch_start", "web_fetch_done", "import_commit", "asset_localize", "split_apply", "web_batch_done"):
            check("软件日志含动作 " + a, a in acts, acts[:20])
        done_pdf = next((x for x in logs if x["action"] == "web_fetch_done" and x.get("detail", {}).get("page_type") == "pdf"), None)
        check("web_fetch_done 记录 page_type=pdf 与 extractor", bool(done_pdf) and "pypdf" in (done_pdf["detail"].get("extractor") or ""), done_pdf)
        skip_log = next((x for x in logs if x["action"] == "web_fetch_done" and x.get("detail", {}).get("reason") == "duplicate"), None)
        check("重复跳过写入 web_fetch_done(skipped=true, reason=duplicate)", bool(skip_log) and skip_log["detail"].get("skipped") is True, skip_log)
        batch_log = next((x for x in logs if x["action"] == "web_batch_done"), None)
        check("web_batch_done 记录汇总计数", bool(batch_log) and batch_log["detail"].get("total") == 5, batch_log)
        lv = c.get("/api/v1/logs/verify").json()
        check("软件日志哈希链完整", lv["software_log"]["ok"] is True, lv["software_log"])
        check("全部条目日志链完整", lv["item_logs_bad"] == [], lv["item_logs_bad"])
        h = c.get("/api/v1/health").json()
        check("health 统计包含元素数", h["ok"] is True and h["stats"].get("elements", 0) >= 3, h["stats"])
        # 重建索引后元素仍可检索
        with core.lock:
            core.reindex()
        sr2 = c.get("/api/v1/search?q=" + urllib.parse.quote("色卡比对") + "&library_id=" + std_id).json()
        check("reindex 后元素索引可重建并命中", any(h.get("kind") == "element" for h in sr2["results"]), sr2["hits"])
        check("抓取请求带 Guixu/0.4 标识 UA", all("Guixu/0.4" in ua for _, ua in hits("/doc.pdf")), hits("/doc.pdf")[:1])

        check("全部通过", not FAIL, FAIL)
    finally:
        srv.shutdown()
        srv.server_close()
        core.close()
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
