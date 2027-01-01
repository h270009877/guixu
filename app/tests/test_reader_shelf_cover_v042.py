# -*- coding: utf-8 -*-
"""归墟 阅读室 · 主题书架封面回归测试（2026-12-29）。

需求：读完的书审阅入库后，在首页「主题书架」按主题分组展示书本封面（参考书架 App 的样式），
点封面即可打开这本书（读后稿）；没有真实封面图源的格式用文字封面兜底。

覆盖：
  A 静态契约：封面生成函数 / 封面路由 / 前端书架结构 + CSS + node --check
  B 封面生成：PDF 首页（跳过空白页）、EPUB 封面（EPUB2 meta cover / EPUB3 cover-image）、坏图安全返回 None
  C 接口与业务：确认入库即生成封面并在书架返回 has_cover / author；无封面书 404 cover_not_found；
    旧数据首次打开书架自动补生成；未知书 404；删除后不再可取
  D 前端行为契约：点封面打开读后稿、搜索过滤、每排书独立搁板、默认 2 排折叠与「全部 N 本」展开、
    悬停书本下方显示编辑菜单（打开 / 编辑 / 条目）与已入库书编辑弹窗

运行：app/.venv/Scripts/python.exe app/tests/test_reader_shelf_cover_v042.py
"""
import io
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
import zipfile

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
    print(("PASS " if cond else FAIL) + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def make_pdf_bytes(first_white=True):
    """用 Pillow 造两页 PDF：首页是空白页（验证会跳过），第二页是蓝绿色（当作真正的封面）。"""
    from PIL import Image
    white = Image.new("RGB", (600, 800), (255, 255, 255))
    color = Image.new("RGB", (600, 800), (36, 96, 78))
    buf = io.BytesIO()
    if first_white:
        white.save(buf, format="PDF", resolution=72.0, save_all=True, append_images=[color])
    else:
        color.save(buf, format="PDF", resolution=72.0, save_all=True, append_images=[white])
    return buf.getvalue()


def make_epub_bytes(epub3=False):
    from PIL import Image
    im = Image.new("RGB", (360, 520), (176, 58, 48))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    if epub3:
        meta = ""
        item = '<item id="cov" href="images/front.jpg" media-type="image/jpeg" properties="cover-image"/>'
    else:
        meta = '<meta name="cover" content="cov"/>'
        item = '<item id="cov" href="images/front.jpg" media-type="image/jpeg"/>'
    opf = ('<?xml version="1.0" encoding="utf-8"?>'
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           '<metadata>' + meta + '</metadata>'
           '<manifest>' + item + '</manifest><spine/></package>')
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container/>')
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/images/front.jpg", buf.getvalue())
    return zbuf.getvalue()


def parsed_payload():
    ch1 = "第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 12
    ch2 = "第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 12
    chapters = [{"title": "第一章 主图的第一秒", "text": ch1}, {"title": "第二章 详情页的节奏", "text": ch2}]
    full = "\n\n".join(c["text"] for c in chapters)
    return {"format": "pdf", "format_label": "PDF", "title": "视觉小书", "author": "张三",
            "chapters": chapters, "fulltext": full, "chars": len(full), "pages": 2, "ocr": False,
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
        return "## 一句话读懂\n\n一本小书。\n\n## 一、核心内容总结\n\n讲主图与节奏。[第1章]\n"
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
    check("A1 服务端：封面生成（PDF 首页 / EPUB 封面图）+ 空白页跳过 + 统一 JPEG 编码",
          all(k in reader_py for k in ("COVER_FILE", "def _looks_blank", "def _encode_cover", "def _cover_from_pdf",
                                       "def _cover_from_epub", "def _ensure_cover_file", "def ensure_cover")), None)
    check("A2 服务端：书架视图返回 author / has_cover；confirm 入库时生成封面并落盘 has_cover；旧书首次打开书架补生成",
          all(k in reader_py for k in ('"author": b.get("parsed_author") or ""', '"has_cover": bool(b.get("has_cover"))',
                                       "cover_ok = _ensure_cover_file(core, book_id)", "has_cover=bool(cover_ok)",
                                       "if b.get(\"has_cover\") is None and b.get(\"id\")")), None)
    check("A3 路由：GET /api/v1/reader/books/{book_id}/cover（调用 ensure_cover；无封面 404 cover_not_found）",
          all(k in router_py for k in ('/books/{book_id}/cover', "reader_svc.ensure_cover", "cover_not_found",
                                       'media_type="image/jpeg"')), None)
    check("A4 前端 reader.js：书架搜索 / 封面卡 / 文字封面兜底 / 点封面打开读后稿 / 折叠展开 / 每排搁板 / 悬停编辑菜单 / 右侧简介与关键词",
          all(k in rjs for k in ("rd-shelf-search", "rd-shelf-plank", "rd-bk-cover", "rd-bk-ty", "rd-bk-img",
                                 "has_cover", "/cover", "onerror=\"this.remove()\"", "data-rd-shelf-more",
                                 "renderShelfBox", "shelvedGroups", "COVER_TONES", "SHELF_LEAD = 3", "SHELF_PER_ROW = 5",
                                 "shelfRowsHtml", "rd-bk-wrap", "rd-bk-menu", "data-rd-edit-book",
                                 "rd-bk-card", "rd-bk-info", "rd-bk-line", "rd-bk-tag", "rd-bk-name",
                                 "openBook(el.dataset.rdOpen)", "nameHit", "b.one_line", "b.themes",
                                 "全部 ' + all.length + ' 本")), None)
    check("A5 样式 v027.css：搜索胶囊 / 书架分组 / 白搁板 / 书封立体阴影 / 悬停打开条 / 小屏适配 / 冷灰白配色板 / 第一排 3 本大封面 + 第二排起每排 5 本 / 右侧简介与关键词",
          all(k in css for k in (".rd-shelf-search", ".rd-shelf-group", ".rd-shelf-books", ".rd-shelf-row.is-lead",
                                 ".rd-shelf-row.is-grid", ".rd-shelf-plank", ".rd-bk-card", ".rd-bk-info", ".rd-bk-line",
                                 ".rd-bk-tags", ".rd-bk-tag", ".rd-bk-name",
                                 "grid-template-columns:repeat(3,minmax(0,1fr))", "grid-template-columns:repeat(5,minmax(0,1fr))",
                                 ".rd-bk-wrap", ".rd-bk-menu", ".rd-bkm", ".rd-bk-cover", ".rd-bk-ty", ".rd-bk-img", ".rd-bk-open", ".rd-shelf-all",
                                 "@media (max-width:820px)", ".rd-shelf-board", ".rd-bk-ghost",
                                 "background:#F3F3F5", "background:#E8E8EC", ".rd-bk-card:hover .rd-bk-menu")), None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A6 node --check reader.js 语法正确", ok, None)
    else:
        check("A6 node --check（跳过：未安装 node）", True, "")

    # ------------------------------------------------------------ B 封面生成（纯函数）
    from PIL import Image
    pdf_bytes = make_pdf_bytes(first_white=True)
    tmp_pdf = os.path.join(tempfile.mkdtemp(prefix="gx_cov_unit_"), "sample.pdf")
    with open(tmp_pdf, "wb") as f:
        f.write(pdf_bytes)
    cov_pdf = rd._cover_from_pdf(tmp_pdf)
    ok_jpeg = bool(cov_pdf) and cov_pdf[:2] == b"\xff\xd8" and len(cov_pdf) > 1000
    pix = Image.open(io.BytesIO(cov_pdf or b"")).convert("RGB") if ok_jpeg else None
    center = pix.getpixel((pix.width // 2, pix.height // 2)) if pix else (0, 0, 0)
    check("B1 PDF 封面：跳过空白首页，取第二页彩色页；输出 JPEG 且宽度压到 520",
          ok_jpeg and abs(center[0] - 36) < 24 and abs(center[1] - 96) < 24 and abs(center[2] - 78) < 24
          and pix.width == rd.COVER_W and 10 < pix.height < pix.width * 2,
          [ok_jpeg, len(cov_pdf or b""), center, pix.width if pix else None, pix.height if pix else None])

    tmp_epub = os.path.join(tempfile.mkdtemp(prefix="gx_cov_unit_"), "sample.epub")
    with open(tmp_epub, "wb") as f:
        f.write(make_epub_bytes(epub3=False))
    cov_epub = rd._cover_from_epub(tmp_epub)
    check("B2 EPUB2 封面：按 OPF <meta name=cover> 找图并转 JPEG",
          bool(cov_epub) and cov_epub[:2] == b"\xff\xd8" and len(cov_epub) > 1000, [bool(cov_epub), len(cov_epub or b"")])
    tmp_epub3 = os.path.join(tempfile.mkdtemp(prefix="gx_cov_unit_"), "sample3.epub")
    with open(tmp_epub3, "wb") as f:
        f.write(make_epub_bytes(epub3=True))
    cov_epub3 = rd._cover_from_epub(tmp_epub3)
    check("B3 EPUB3 封面：按 properties=\"cover-image\" 找图并转 JPEG",
          bool(cov_epub3) and cov_epub3[:2] == b"\xff\xd8" and len(cov_epub3) > 1000, [bool(cov_epub3)])
    check("B4 坏图不崩：非图片字节 / 损坏 zip / 加密失败都返回 None",
          rd._encode_cover(b"not an image at all") is None and rd._cover_from_pdf(tmp_epub) is None
          and rd._cover_from_epub(tmp_pdf) is None, None)

    # ------------------------------------------------------------ C 接口与业务
    data = tempfile.mkdtemp(prefix="gx_reader_shelf_")
    core = Core(data)
    seed_if_empty(core)
    lib_id = core._registry().get("current_library_id")
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek", "ai_api_key": "sk-test"})
    orig_cloud, orig_local, orig_parse = rd._chat_cloud, rd._chat_local, rd.RP.parse_document
    rd._chat_cloud = lambda ai_cfg, system, user, max_tokens=3000, json_mode=False: _fake_gen(system, user)
    rd._chat_local = lambda vc, system, user, max_tokens=1200: _fake_gen(system, user)
    rd.RP.parse_document = lambda *a, **kw: parsed_payload()

    def upload(name, body, mime="application/octet-stream", meta=None):
        m = {"inline": True, "library_id": lib_id, "depth": "standard"}
        if meta:
            m.update(meta)
        r = c.post("/api/v1/reader/books", files={"file": (name, body, mime)},
                   data={"meta": json.dumps(m, ensure_ascii=False)})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        return r.json()["book"]["id"]

    try:
        # ---- C1 PDF 走完阅读 + 确认入库：书架出现封面，has_cover True，author 正确
        bid_pdf = upload("视觉小书.pdf", pdf_bytes, "application/pdf")
        b = rd.process_book(core, bid_pdf)
        check("C1 夹具：PDF 书阅读完成进入待审阅（draft）",
              b.get("status") == "draft" and bool(b.get("sections")), [b.get("status"), (b.get("error") or {})])
        r = c.post("/api/v1/reader/books/%s/confirm" % bid_pdf,
                   json={"title": "《视觉小书》读后笔记", "shelf": "视觉方法", "category": "阅读心得",
                         "make_card": False, "pdf": False})
        conf = r.json() if r.status_code == 200 else {}
        bk = c.get("/api/v1/reader/books/" + bid_pdf).json()["book"]
        cover_file = os.path.join(rd._draft_dir(core, bid_pdf), rd.COVER_FILE)
        check("C2 确认入库：状态 confirmed、shelf=视觉方法、has_cover=True、cover.jpg 已生成",
              r.status_code == 200 and bk.get("status") == "confirmed" and bk.get("shelf") == "视觉方法"
              and bk.get("has_cover") is True and os.path.isfile(cover_file) and os.path.getsize(cover_file) > 1000,
              [r.status_code, bk.get("status"), bk.get("shelf"), bk.get("has_cover"), os.path.isfile(cover_file)])
        check("C3 视图补全作者：_view 返回 author=张三（不再永远「作者未知」）", bk.get("author") == "张三", bk.get("author"))

        sh = c.get("/api/v1/reader/shelf").json()
        grp = {g["name"]: g for g in sh.get("shelves", [])}
        g1 = grp.get("视觉方法") or {}
        sb = (g1.get("books") or [{}])[0]
        check("C4 主题书架：已入库书按主题分组，书含 has_cover=True / author / item_id 关联",
              sh.get("total") == 1 and g1.get("count") == 1 and sb.get("id") == bid_pdf and sb.get("has_cover") is True
              and sb.get("author") == "张三" and bool(sb.get("item_id")),
              [sh.get("total"), list(grp), {k: sb.get(k) for k in ("id", "has_cover", "author", "item_id")}])

        rcov = c.get("/api/v1/reader/books/%s/cover" % bid_pdf)
        raw = rcov.content if rcov.status_code == 200 else b""
        check("C5 GET /cover：200 image/jpeg、JPEG 头、大小合理、有客户端缓存头",
              rcov.status_code == 200 and rcov.headers.get("content-type", "").startswith("image/jpeg")
              and raw[:2] == b"\xff\xd8" and len(raw) > 1000 and "max-age" in (rcov.headers.get("cache-control") or ""),
              [rcov.status_code, rcov.headers.get("content-type"), len(raw), rcov.headers.get("cache-control")])
        rcov2 = c.get("/api/v1/reader/books/%s/cover" % bid_pdf)
        check("C5b 第二次取封面命中磁盘缓存（字节一致）", rcov2.status_code == 200 and rcov2.content == raw, len(rcov2.content))
        img = Image.open(io.BytesIO(raw or b"")).convert("RGB") if raw[:2] == b"\xff\xd8" else None
        px = img.getpixel((img.width // 2, img.height // 2)) if img else (0, 0, 0)
        check("C5c 接口返回的封面确实是彩色封面页（非空白页）",
              img is not None and abs(px[0] - 36) < 24 and abs(px[1] - 96) < 24 and abs(px[2] - 78) < 24, px)

        # ---- C2 无图源格式（TXT）：文字封面兜底，接口 404 cover_not_found
        bid_txt = upload("纯文字书.txt", ("第一章 文本\n\n" + "正文内容。" * 60).encode("utf-8"), "text/plain")
        rd._update_book(core, bid_txt, status="confirmed", confirmed_at="2026-12-29T14:01:00+08:00",
                        shelf="纯文字", item_id="kb_fake_txt", parsed_author="")
        sh2 = c.get("/api/v1/reader/shelf").json()
        tx = [b for g in sh2["shelves"] if g["name"] == "纯文字" for b in g["books"]][0]
        r404 = c.get("/api/v1/reader/books/%s/cover" % bid_txt)
        check("C6 TXT 书无图源：书架 has_cover=False，/cover 返回 404 cover_not_found（前端会用文字封面）",
              tx.get("has_cover") is False and r404.status_code == 404 and code_of(r404) == "cover_not_found",
              [tx.get("has_cover"), r404.status_code, code_of(r404)])
        sh3 = c.get("/api/v1/reader/shelf").json()
        tx3 = [b for g in sh3["shelves"] if g["name"] == "纯文字" for b in g["books"]][0]
        check("C6b 失败结果已记住（再次打开书架仍是 has_cover=False，不反复尝试生成）",
              tx3.get("has_cover") is False and rd._get_book(core, bid_txt).get("has_cover") is False, tx3.get("has_cover"))

        # ---- C3 旧数据（已入库但没有 has_cover 字段）：首次打开书架自动补生成封面
        bid_old = upload("旧书封面.pdf", make_pdf_bytes(first_white=False), "application/pdf")
        rd._update_book(core, bid_old, status="confirmed", confirmed_at="2026-12-28T10:00:00+08:00",
                        shelf="旧书", item_id="kb_fake_old")
        old_raw = rd._get_book(core, bid_old)
        assert old_raw.get("has_cover") is None
        sh4 = c.get("/api/v1/reader/shelf").json()
        ob = [b for g in sh4["shelves"] if g["name"] == "旧书" for b in g["books"]][0]
        rc_old = c.get("/api/v1/reader/books/%s/cover" % bid_old)
        check("C7 旧数据兼容：无 has_cover 字段的已入库书，首次读书架时自动补生成封面并持久化",
              ob.get("has_cover") is True and rd._get_book(core, bid_old).get("has_cover") is True
              and rc_old.status_code == 200 and rc_old.content[:2] == b"\xff\xd8",
              [ob.get("has_cover"), rc_old.status_code])

        # ---- C4 书架排序：分组按数量倒序（视觉方法/纯文字/旧书各 1 本，按名称次序不限）
        check("C8 书架总数与分组数一致", sh4.get("total") == 3 and len(sh4["shelves"]) == 3
              and sorted(g["name"] for g in sh4["shelves"]) == ["旧书", "纯文字", "视觉方法"],
              [(g["name"], g["count"]) for g in sh4["shelves"]])

        # ---- C4b 书架悬停菜单「编辑」：已入库书可改书名 / 书架 / 评分，改书架后按新书架分组
        r_ed = c.patch("/api/v1/reader/books/%s" % bid_pdf,
                       json={"title": "视觉小书（改）", "shelf": "视觉方法2", "rating": 4})
        ed = r_ed.json().get("book", {}) if r_ed.status_code == 200 else {}
        sh_ed = c.get("/api/v1/reader/shelf").json()
        moved = [b for g in sh_ed["shelves"] if g["name"] == "视觉方法2" for b in g["books"]]
        check("C8b 已入库书编辑：PATCH title/shelf/rating 生效，书移到新书架分组，旧书架消失",
              r_ed.status_code == 200 and ed.get("title") == "视觉小书（改）" and ed.get("rating") == 4
              and ed.get("shelf") == "视觉方法2" and len(moved) == 1 and moved[0]["id"] == bid_pdf
              and moved[0]["title"] == "视觉小书（改）"
              and not [g for g in sh_ed["shelves"] if g["name"] == "视觉方法"],
              [r_ed.status_code, ed.get("title"), ed.get("rating"), ed.get("shelf"), [g["name"] for g in sh_ed["shelves"]]])
        r_param = c.patch("/api/v1/reader/books/%s" % bid_pdf, json={"depth": "deep"})
        check("C8c 已入库书仍不能改阅读参数（depth 被 409 拒绝，只允许书名 / 书架 / 评分）",
              r_param.status_code == 409 and code_of(r_param) == "already_confirmed",
              [r_param.status_code, code_of(r_param)])

        # ---- C5 错误路径：未知书 / 删除后
        rn = c.get("/api/v1/reader/books/bk_nope_404/cover")
        check("C9 未知书取封面 → 404 book_not_found", rn.status_code == 404 and code_of(rn) == "book_not_found",
              [rn.status_code, code_of(rn)])
        bid_del = upload("待删除.pdf", pdf_bytes, "application/pdf", meta={"force": True})
        rdel = c.delete("/api/v1/reader/books/" + bid_del)
        rd_dir = rd._draft_dir(core, bid_del)
        r_after = c.get("/api/v1/reader/books/%s/cover" % bid_del)
        check("C10 删除书后：草稿目录清掉，取封面 → 404 book_not_found（不会再生成）",
              rdel.status_code == 200 and not os.path.isdir(rd_dir) and r_after.status_code == 404
              and code_of(r_after) == "book_not_found", [rdel.status_code, os.path.isdir(rd_dir), r_after.status_code, code_of(r_after)])

        # ---- C6 EPUB 走上传 → 确认入库，书架有封面
        bid_epub = upload("电子书.epub", make_epub_bytes(epub3=False), "application/epub+zip")
        rd._update_book(core, bid_epub, status="confirmed", confirmed_at="2026-12-29T14:03:00+08:00",
                        shelf="电子书", item_id="kb_fake_epub")
        sh5 = c.get("/api/v1/reader/shelf").json()
        eb = [b for g in sh5["shelves"] if g["name"] == "电子书" for b in g["books"]][0]
        rc_epub = c.get("/api/v1/reader/books/%s/cover" % bid_epub)
        check("C11 EPUB 书：书架补生成封面 has_cover=True，/cover 返回 JPEG",
              eb.get("has_cover") is True and rc_epub.status_code == 200 and rc_epub.content[:2] == b"\xff\xd8",
              [eb.get("has_cover"), rc_epub.status_code])
    finally:
        rd._chat_cloud, rd._chat_local, rd.RP.parse_document = orig_cloud, orig_local, orig_parse
        shutil.rmtree(data, ignore_errors=True)

    # ------------------------------------------------------------ D 前端行为契约
    check("D1 书架渲染：封面按钮 data-rd-open 绑定 openBook；文字封面含书名/作者；真实封面 img 失败自动移除退回文字封面",
          all(k in rjs for k in ('<button class="rd-bk" type="button" data-rd-open="', 'rd-bk-ty-t', 'rd-bk-ty-a',
                                 'box.querySelectorAll(\'[data-rd-open]\').forEach(function (el) { el.onclick = function () { openBook(el.dataset.rdOpen); }; })',
                                 'onerror="this.remove()"', "(b.rating ? '★' + b.rating + ' · ' : '')")), None)
    check("D2 搜索书架的过滤与空结果：书名/作者/一行简介/关键词/主题名命中，未命中显示空提示",
          all(k in rjs for k in ("nameHit", "[b.title, b.author, b.one_line]", "concat(b.themes || [])", "没找到匹配的书",
                                 "id=\"rdShelfQ\"", "id=\"rdShelfStat\"", "找到 ' : '共 '")), None)
    check("D3 两排书架折叠：每个主题默认摆 2 排（3 本大封面 + 5 本），超出点「全部 N 本」展开/收起；有搜索词时显示全部匹配",
          all(k in rjs for k in ("SHELF_LEAD = 3", "SHELF_PER_ROW = 5", "SHELF_DEFAULT = SHELF_LEAD + SHELF_PER_ROW",
                                 "all.slice(0, SHELF_DEFAULT)", "data-rd-shelf-more", "R.shelfOpen[k] = !R.shelfOpen[k]")), None)
    check("D4 旧的书籍卡片「打开知识库条目」按钮移除后，读后稿页仍有条目入口（rdOpenItem 保留）",
          "rdOpenItem" in rjs and "打开知识库条目" in rjs, None)
    check("D5 书架冷灰配色板 + 空位占位：板内搜索/统计/分组；第一排 3 本大封面、第二排起每排 5 本由 CSS Grid 控制；整组摆出时补浅灰空位",
          all(k in rjs for k in ('class="rd-shelf-board"', "rd-bk-ghost", "function shelfRowsHtml(",
                                 "shown.length === all.length"))
          and all(k in css for k in (".rd-shelf-row.is-lead", ".rd-shelf-row.is-grid",
                                     "grid-template-columns:repeat(3,minmax(0,1fr))",
                                     "grid-template-columns:repeat(5,minmax(0,1fr))")), None)
    check("D6 一行书架放一排书：第一排 3 本 is-lead，后续每排 5 本 is-grid；每排独立 rd-shelf-row + 一条 rd-shelf-plank，末排补空位",
          all(k in rjs for k in ("function shelfRowsHtml(", "shown.slice(0, SHELF_LEAD)", "shown.slice(i, i + SHELF_PER_ROW)",
                                 "'is-lead' : 'is-grid'", "</div><div class=\"rd-shelf-plank\"></div>",
                                 "for (let i = SHELF_LEAD; i < shown.length; i += SHELF_PER_ROW)"))
          and "</div><div class=\"rd-shelf-plank\"></div>" in rjs, None)
    check("D7 悬停书本下方显示编辑菜单：菜单含 打开/编辑/条目；已入库书编辑弹书名/书架/评分并 PATCH 保存",
          all(k in rjs for k in ('class="rd-bk-wrap"', 'class="rd-bk-menu"', 'data-rd-edit-book', 'data-rd-item',
                                 "function shelfMenuHtml(", "function openShelfEdit(", "openShelfEdit(b); return;",
                                 "rdSeTitle", "rdSeShelf", "rdSeRating", "method: 'PATCH', body: JSON.stringify(body)"))
          and all(k in css for k in (".rd-bk-card:hover .rd-bk-menu", ".rd-bk-menu{", ".rd-bkm{", ".rd-modal select")), None)
    check("D8 每本封面右侧：书名 + 作者/评分 + 一句话介绍 b.one_line + 提炼关键词 b.themes（大封面最多 4 个、小封面最多 3 个），点击右侧信息也能打开读后稿",
          all(k in rjs for k in ('class="rd-bk-info"', 'data-rd-open="\' + esc(b.id) + \'" title="点击打开读后稿"',
                                 'class="rd-bk-name"', 'class="rd-bk-author"', 'class="rd-bk-line"',
                                 'class="rd-bk-tags"', 'class="rd-bk-tag"', "b.one_line", "b.themes",
                                 "slice(0, lead ? 4 : 3)")), None)

    print("\n==== SUMMARY: pass=%d fail=%d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
