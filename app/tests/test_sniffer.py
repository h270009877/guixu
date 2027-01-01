# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 页面结构嗅探器自动化测试（采集前置环节）。

不联网：本机起一个「夹具站点」（127.0.0.1 随机端口），覆盖
  页面类型判定（文章 / 图集 / 商品 / 列表 / 表单 / 视频）· 布局与区块顺序 · 导航结构 ·
  资料分布（文字 / 图片 / 媒体 / 链接 / 附件 / 表单 / 脚本）· 预览 SVG（XML 合法）·
  嗅探结果落盘与复用接口（GET /sniff/{id} · /sniff/history）· 与采集联动（sniff_id 写入抓取信息）·
  异常（非网页 PDF/TXT/图片 · 挑战页 · 空壳页 · 空内容 · 404 · 跳转死循环 · 大页面 · robots · 坏链接 · 不存在的库）·
  出站策略（敏感库 / 总开关 / 内网地址）· 日志与哈希链。

运行：app/.venv/Scripts/python.exe app/tests/test_sniffer.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from lxml import etree                                 # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig, APP_VERSION          # noqa: E402
from core import Core                                  # noqa: E402
from services import web_capture as wc                 # noqa: E402
from services import sniffer as sn                     # noqa: E402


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
REQUESTS = []
REQ_LOCK = threading.Lock()


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def hits(prefix):
    with REQ_LOCK:
        return [p for p, _ in REQUESTS if p.startswith(prefix)]


ARTICLE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>结构嗅探测试文章：镜面小家电白底图验收</title>
<meta name="description" content="用于结构嗅探的测试文章">
<meta name="author" content="归墟测试员">
<meta property="og:type" content="article">
<meta property="og:site_name" content="归墟测试站">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Article","headline":"结构嗅探测试文章"}</script>
<script src="/static/app.js"></script>
</head><body>
<header><a href="/">首页</a>
  <nav><a href="/products">产品中心</a><a href="/docs">文档</a><a href="/about">关于我们</a><a href="https://ext.example.com/x">外部站</a></nav>
</header>
<div class="breadcrumb"><a href="/">首页</a> &gt; <a href="/docs">文档</a> &gt; 正文</div>
<main><article>
<h1>结构嗅探测试文章：镜面小家电白底图验收</h1>
<p>在电商平台的白底图审核中，镜面小家电的色温一致性往往决定了返工率。本文通过三组样品对比，说明提高色温一致性之后，审核通过率是否一样能够达成效果。</p>
<p>第一组样品在 5200K 到 6500K 之间波动，金属高光出现明显色偏，平台审核以“颜色与实物不符”为由退回，需要重新拍摄与精修。</p>
<figure><img src="/img/a.png" alt="样品对比图"><figcaption>三组样品对比</figcaption></figure>
<h2>一、背景</h2>
<p>第二组样品固定色温并增加环境反射，白底 RGB 稳定在 250 以上，边缘没有灰边，高光连续，审核一次通过。</p>
<ul><li>白底 RGB 不低于 250</li><li>边缘不得出现灰边</li><li>高光连续不过曝</li></ul>
<h2>二、结论</h2>
<table><tr><th>组别</th><th>结果</th></tr><tr><td>第一组</td><td>退回</td></tr></table>
<blockquote>验收顺序：先白底，再精修。</blockquote>
<pre><code>rgb &gt;= 250 &amp;&amp; edge != gray</code></pre>
<p>第三组样品只提高色温一致性但不调整反射结构，因投影方向不一致被退回。结论：色温一致性提高后，曝光与反射结构仍是决定通过率的关键，两者需要同时达标。详见 <a href="/docs/guide.pdf">验收手册 PDF</a>。</p>
</article></main>
<aside><h3>热门文章</h3><a href="/p1">文章一</a><a href="/p2">文章二</a></aside>
<section class="comments"><h3>评论 3</h3><p>写得不错，收藏了。</p></section>
<footer><a href="/about">关于</a><a href="/help">帮助</a> 版权所有 © 归墟测试站</footer>
</body></html>"""

GALLERY_IMGS = "".join(f'<img src="/img/kv{i}.jpg" alt="KV 长图 {i}">' for i in range(1, 13))
GALLERY_HTML = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>作品展示：长图流视觉</title></head><body>
<header><nav><a href="/">首页</a><a href="/discover">发现</a></nav></header>
<main><h1>品牌视觉长图</h1>
<p>这是一段很短的说明文字，整体以图片为主，展示品牌长图与关键视觉。</p>
<section class="gallery">{GALLERY_IMGS}</section>
<video src="/demo.mp4" poster="/poster.jpg"></video>
</main>
<div class="comments"><p>很棒的视觉设计，学习了！</p></div>
<footer>© 归墟测试站</footer></body></html>"""

PRODUCT_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>轻量保温杯 500ml</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"轻量保温杯","offers":{"@type":"Offer","price":"129"}}</script>
</head><body>
<header><nav><a href="/">首页</a><a href="/c">分类</a></nav></header>
<main><h1>轻量保温杯 500ml</h1>
<img src="/img/p.jpg" alt="保温杯主图">
<div class="price">¥129.00</div>
<p>316 不锈钢内胆，24 小时保温，轻至 230g，适合通勤与户外携带使用。</p>
<button>加入购物车</button><button>立即购买</button>
<h2>商品参数</h2>
<table><tr><td>容量</td><td>500ml</td></tr></table>
</main>
<footer>© 归墟测试商城</footer></body></html>"""

LISTING_CARDS = "".join(
    f'<div class="card"><a href="/work/{i}"><img src="/img/t{i}.jpg" alt="作品{i}"><h3>海报设计 {i}</h3>'
    f'<p>设计师 {i} · 浏览 {i * 10}</p></a></div>' for i in range(1, 16))
LISTING_HTML = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>海报设计作品列表</title></head><body>
<header><nav><a href="/">首页</a><a href="/discover">发现</a></nav></header>
<main><h1>海报设计</h1><div class="grid">{LISTING_CARDS}</div></main>
<footer><a href="/about">关于</a></footer></body></html>"""

FORM_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>用户登录 - 测试站</title></head><body>
<main><h1>登录</h1>
<form><input name="user" placeholder="手机号"><input type="password" name="pw" placeholder="密码"><button>登录</button></form>
<p>还没有账号？<a href="/reg">立即注册</a></p></main></body></html>"""

VIDEO_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>产品演示视频</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"VideoObject","name":"演示"}</script>
</head><body>
<header><a href="/">首页</a></header>
<main><h1>产品演示</h1>
<video src="/demo.mp4" poster="/poster.jpg"></video>
<p>这段视频演示了产品的完整使用流程与注意事项，欢迎观看并反馈。</p></main>
<footer>© 归墟测试站</footer></body></html>"""

SHELL_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>空壳页</title></head>
<body><div id="app"></div><script src="/app.js"></script></body></html>"""

CHALLENGE_HTML = """<html><head><meta name="aliyun_waf_aa" content="x">
<script>var a="acw_sc__v2";function f(){return a}</script></head><body></body></html>"""


class FixtureHandler(BaseHTTPRequestHandler):
    server_version = "GuixuSniffFixture/1.0"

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
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nDisallow: /secret/\n", "text/plain; charset=utf-8")
        pages = {"/article": ARTICLE_HTML, "/gallery": GALLERY_HTML, "/product": PRODUCT_HTML,
                 "/listing": LISTING_HTML, "/form": FORM_HTML, "/video": VIDEO_HTML,
                 "/shell": SHELL_HTML, "/challenge": CHALLENGE_HTML}
        if p in pages:
            return self._send(200, pages[p])
        if p == "/redirect":
            return self._send(302, "", headers={"Location": "/article"})
        if p == "/redirect-loop":
            return self._send(302, "", headers={"Location": "/redirect-loop"})
        if p == "/doc.pdf":
            return self._send(200, "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")
        if p == "/plain.txt":
            return self._send(200, "just plain text, not a web page", "text/plain; charset=utf-8")
        if p == "/img.png":
            return self._send(200, b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")
        if p == "/empty":
            return self._send(200, "", "text/html; charset=utf-8")
        if p == "/big":
            return self._send(200, "<html><body><p>" + "x" * (6 * 1024 * 1024) + "</p></body></html>")
        if p == "/err404":
            return self._send(404, "not found")
        if p == "/secret/page":
            return self._send(200, ARTICLE_HTML)
        return self._send(404, "not found")


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    data = tempfile.mkdtemp(prefix="gx_sniff_test_")
    core = None
    try:
        core = Core(data)
        lib = core.create_library("嗅探测试库")
        std_id = lib["library_id"]
        core.switch_library(std_id)
        app = create_app(core, RuntimeConfig(allow_private_fetch=True))
        c = TestClient(app, base_url="http://127.0.0.1")
        strict_app = create_app(core, RuntimeConfig(allow_private_fetch=False))
        cs = TestClient(strict_app, base_url="http://127.0.0.1")
        sniff_dir = os.path.join(core.root, "嗅探")

        def n_files():
            return len([x for x in os.listdir(sniff_dir) if x.endswith(".json")]) if os.path.isdir(sniff_dir) else 0

        # ---------- 0) 版本与前端入口 ----------
        h = c.get("/api/v1/health").json()
        check("health 版本与 config.APP_VERSION 一致", h["version"] == APP_VERSION, h.get("version"))
        idx_html = open(os.path.join(SERVER, "..", "web", "index.html"), encoding="utf-8").read()
        js_txt = _web_js()
        css_txt = open(os.path.join(SERVER, "..", "web", "app.css"), encoding="utf-8").read()
        check("首页版本 v0.20.0", "v0.20.0" in idx_html, idx_html[:120])
        check("前端含嗅探入口与预览渲染",
              all(k in js_txt for k in ('id="impSniff"', "sniffBox", "/sniff", "snLocalize", "snSplit", "renderSniff", "结构预览图")), "")
        check("前端含嗅探日志动作中文名", all(k in js_txt for k in ("sniff_start: '嗅探开始'", "sniff_done: '嗅探完成'", "sniff_failed: '嗅探失败'")), "")
        check("样式含嗅探预览段", ".sniff-preview" in css_txt and ".sniff-scope" in css_txt and ".modal.imp-modal" in css_txt, "")
        check("首页静态资源带版本参数（避免旧脚本缓存）",
              'href="/app.css?v=' + _ver + '"' in idx_html and 'src="/app.js?v=' + _ver + '"' in idx_html, "")
        check("嗅探模块支持在采用 / 排除间切换（按钮 + 整卡点击、字符串 id 比较、aria-pressed）",
              all(k in js_txt for k in (".v5reg-tog", "it.keep = !it.keep", "String(x.id) === String(mid)",
                                        'aria-pressed="${it.keep', "t.closest('.v5st-reg')",
                                        "当前：采用（点击改为排除）", "当前：排除（点击改为采用）",
                                        "点击卡片或按钮切换采用 / 排除")), "")
        check("样式含采用 / 排除卡片可点态与悬停反馈", ".v5st-reg:hover" in css_txt and ".v5st-reg.is-use:hover" in css_txt
              and "background:#fff; cursor:pointer;" in css_txt and ".v5st-reg code{cursor:text}" in css_txt, "")

        # ---------- 1) 出站总开关关闭：拒绝且不访问目标 ----------
        before = len(hits("/article"))
        r = c.post("/api/v1/sniff", json={"url": base + "/article", "library_id": std_id})
        check("出站总开关关闭 → 403 outbound_disabled", r.status_code == 403 and r.json()["error"]["code"] == "outbound_disabled", r.text[:160])
        check("总开关关闭时未访问目标页面", len(hits("/article")) == before, hits("/article"))
        logs0 = c.get("/api/v1/logs?limit=30").json()["logs"]
        eb = next((x for x in logs0 if x["action"] == "egress_blocked"), None)
        check("出站拦截记 egress_blocked（purpose=sniff）", bool(eb) and (eb.get("detail") or {}).get("purpose") == "sniff"
              and (eb.get("detail") or {}).get("code") == "outbound_disabled", eb)
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("开启出站总开关", r.status_code == 200 and r.json()["settings"]["outbound_enabled"] is True, r.text[:120])

        # ---------- 2) 文章页：完整嗅探结果 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/article", "library_id": std_id})
        d = r.json() if r.status_code == 200 else {}
        check("文章页嗅探 200", r.status_code == 200 and d.get("schema") == "guixu.sniff/1.0", (r.status_code, r.text[:200]))
        sid = d.get("sniff_id", "")
        check("嗅探编号格式 sn_YYYYMMDD_HHMMSS_xxxxxx", bool(re.match(r"^sn_\d{8}_\d{6}_[0-9a-f]{6}$", sid)), sid)
        check("记录 url / final_url / host / app_version / http_status",
              d.get("url") == base + "/article" and d.get("final_url") == base + "/article"
              and d.get("url_host") == "127.0.0.1" and d.get("app_version") == APP_VERSION and d.get("http_status") == 200, d.get("url"))
        check("标题取 <title>", d.get("title") == "结构嗅探测试文章：镜面小家电白底图验收", d.get("title"))
        meta = d.get("meta") or {}
        check("meta：description/og_type/site_name/author",
              meta.get("og_type") == "article" and meta.get("site_name") == "归墟测试站"
              and meta.get("author") == "归墟测试员" and "结构嗅探" in (meta.get("description") or ""), meta)

        pt = d.get("page_type") or {}
        check("页面类型判定为 article 且给出置信度与依据",
              pt.get("key") == "article" and pt.get("label") == "文章 / 资讯详情" and 0.7 <= pt.get("confidence", 0) <= 0.95
              and isinstance(pt.get("reasons"), list) and len(pt["reasons"]) >= 2, pt)

        ly = d.get("layout") or {}
        check("布局：两栏（主体 + 侧栏）且语义标签齐全",
              ly.get("kind") == "two_column" and "侧栏" in (ly.get("label") or "")
              and ly.get("has_header") and ly.get("has_nav") and ly.get("has_main_tag")
              and ly.get("has_article_tag") and ly.get("has_aside") and ly.get("has_footer") and ly.get("semantic") is True, ly)
        regs = [x["key"] for x in (ly.get("regions") or [])]
        check("区域顺序：header/main/extra/aside/footer", regs == ["header", "main", "extra", "aside", "footer"], regs)
        check("区域摘要含区块数 / 字数 / 图片数",
              any("主体内容：13 个区块" in x["summary"] for x in ly["regions"])
              and any(x["key"] == "aside" and "側栏" not in x["summary"] and "侧栏" in x["summary"] for x in ly["regions"]), ly.get("regions"))

        blocks = d.get("blocks") or []
        main_blocks = [b for b in blocks if b["region"] == "main"]
        extra_blocks = [b for b in blocks if b["region"] == "extra"]
        kinds = [b["kind"] for b in main_blocks]
        check("区块 ID / 顺序连续且带中文标签",
              [b["id"] for b in blocks] == [f"b{i:02d}" for i in range(1, len(blocks) + 1)]
              and [b["order"] for b in blocks] == list(range(1, len(blocks) + 1))
              and all(b.get("kind_label") for b in blocks), [b["id"] for b in blocks])
        check("文章区块顺序：H1 → 段落 → 图 → 说明 → H2 → 段落 → 列表 → H2 → 表格 → 引用 → 代码 → 段落",
              kinds == ["heading", "text", "text", "image", "text", "heading", "text", "list", "heading",
                        "table", "quote", "code", "text"], kinds)
        check("H1 区块带 level=1 与完整标题",
              main_blocks[0].get("meta", {}).get("level") == 1 and main_blocks[0]["preview"].startswith("结构嗅探测试文章"), main_blocks[0])
        img_b = next((b for b in main_blocks if b["kind"] == "image"), {})
        check("图片区块含 src / alt 元信息", img_b.get("preview") == "样品对比图" and (img_b.get("meta") or {}).get("src") == base + "/img/a.png", img_b)
        list_b = next((b for b in main_blocks if b["kind"] == "list"), {})
        check("列表区块：3 项与首两项预览", list_b.get("count") == 3 and list_b["preview"].startswith("3 项：白底 RGB 不低于 250"), list_b)
        table_b = next((b for b in main_blocks if b["kind"] == "table"), {})
        check("表格区块：2 行 × 2 列", table_b.get("count") == 2 and "2 行 × 2 列" in table_b["preview"]
              and (table_b.get("meta") or {}).get("cols") == 2, table_b)
        check("引用 / 代码区块预览", any(b["kind"] == "quote" and "验收顺序" in b["preview"] for b in main_blocks)
              and any(b["kind"] == "code" and "rgb" in b["preview"] for b in main_blocks), "")
        check("评论区追加为互动区区块", len(extra_blocks) == 1 and extra_blocks[0]["kind"] == "comments"
              and "评论区" in extra_blocks[0]["preview"], extra_blocks)

        nav = d.get("navigation") or {}
        ng = {g["key"]: g for g in (nav.get("groups") or [])}
        check("导航分组：顶部导航 / 面包屑 / 页脚导航",
              set(ng.keys()) == {"top", "breadcrumb", "footer"}, list(ng.keys()))
        top_txts = [i["text"] for i in ng["top"]["items"]]
        check("顶部导航含 首页/产品中心/文档/关于我们/外部站 且外链标记 external",
              all(t in top_txts for t in ("首页", "产品中心", "文档", "关于我们", "外部站"))
              and any(i["text"] == "外部站" and i["external"] is True for i in ng["top"]["items"]), top_txts)
        check("面包屑：首页 > 文档", [i["text"] for i in ng["breadcrumb"]["items"]] == ["首页", "文档"], ng.get("breadcrumb"))
        check("页脚导航：关于 / 帮助", [i["text"] for i in ng["footer"]["items"]] == ["关于", "帮助"], ng.get("footer"))
        nc = nav.get("counts") or {}
        check("链接计数：总数 = 内部 + 外部；外链 1",
              nc.get("links_total") == nc.get("internal", 0) + nc.get("external", 0) and nc.get("external") == 1
              and nc.get("top") == 5 and nc.get("footer") == 2 and nc.get("in_content", 0) >= 1, nc)
        check("附件链接识别（guide.pdf）", nc.get("attachments") == 1, nc)

        mt = d.get("materials") or {}
        tx, im, lk, md, fm, scn = mt.get("text", {}), mt.get("images", {}), mt.get("links", {}), mt.get("media", {}), mt.get("forms", {}), mt.get("scripts", {})
        check("文字分布：字数 ≥ 300 / 段落 5 / 标题 3 / 列表 1 / 表格 1 / 引用 1 / 代码 1",
              tx.get("chars", 0) >= 300 and tx.get("paragraphs") == 5 and tx.get("headings") == 3
              and tx.get("lists") == 1 and tx.get("tables") == 1 and tx.get("quotes") == 1 and tx.get("code_blocks") == 1, tx)
        check("图片分布：总数 1 / 正文 1 / 带 alt 1 / hosts 为本机",
              im.get("total") == 1 and im.get("in_main") == 1 and im.get("with_alt") == 1
              and (im.get("hosts") or [{}])[0].get("host") == "127.0.0.1", im)
        check("图片样本保留 src / alt", len(im.get("samples") or []) == 1 and im["samples"][0]["alt"] == "样品对比图"
              and im["samples"][0]["src"].endswith("/img/a.png"), im.get("samples"))
        check("链接分布：内部 11 / 外部 1 / 正文内链 1", lk.get("internal") == 11 and lk.get("external") == 1 and lk.get("in_main") == 1, lk)
        check("附件清单：guide.pdf（pdf）",
              lk.get("attachment_count") == 1 and lk["attachments"][0]["ext"] == "pdf" and lk["attachments"][0]["name"] == "guide.pdf", lk.get("attachments"))
        check("脚本与 JSON-LD：2 个脚本（1 外链）/ inline_bytes > 0 / Article",
              scn.get("count") == 2 and scn.get("external") == 1 and scn.get("inline_bytes", 0) > 0
              and "Article" in (scn.get("json_ld") or []), scn)
        mix = mt.get("mix") or {}
        check("区块分布（mix）与主体区块数一致",
              mix.get("text_blocks", 0) + mix.get("image_blocks", 0) + mix.get("media_blocks", 0) + mix.get("other_blocks", 0) == len(main_blocks),
              (mix, len(main_blocks)))
        check("表单与媒体计数（文章页：无表单 / 无视频）", fm.get("count") == 0 and md.get("video") == 0 and md.get("iframes") == 0, (fm, md))

        cap = d.get("capture") or {}
        sug = cap.get("suggested") or {}
        check("采集建议：图片本地化 / 按章节拆分 / 识别 2 个小标题",
              sug.get("localize_images") is True and sug.get("split_sections") is True
              and sug.get("sections") == ["一、背景", "二、结论"] and sug.get("images_to_localize") == 1
              and sug.get("estimated_chars") == tx.get("chars"), sug)
        scopes = {s["key"]: s for s in (cap.get("scope") or [])}
        check("采集范围三项：文字 / 图片 / 章节（含可用性与明细）",
              set(scopes.keys()) == {"text", "images", "sections"} and all(s["available"] and s["default"] for s in scopes.values())
              and "正文图片 1 张" in scopes["images"]["detail"] and "2 个小标题" in scopes["sections"]["detail"], cap.get("scope"))
        wcodes = [w["code"] for w in (cap.get("warnings") or [])]
        check("提示：含版权声明提示（copyright_notice）", "copyright_notice" in wcodes and
              all(w.get("message") and w.get("level") in ("warn", "info") for w in cap["warnings"]), wcodes)
        check("capture.headings 列出 3 个标题层级",
              len(cap.get("headings") or []) == 3 and [x["level"] for x in cap["headings"]] == [1, 2, 2], cap.get("headings"))

        pv = d.get("preview") or {}
        check("预览数据：schema / 宽 680 / 高度合理 / groups 含 5 组",
              pv.get("schema") == "guixu.sniff.preview/1.0" and pv.get("width") == 680 and pv.get("height", 0) > 400
              and [g["key"] for g in (pv.get("groups") or [])] == ["header", "main", "extra", "aside", "footer"], list(pv.keys()))
        svg = pv.get("svg") or ""
        check("预览 SVG 带 viewBox / role=img / title / 结构预览文案",
              svg.startswith("<svg ") and 'viewBox="0 0 680 ' in svg and 'role="img"' in svg
              and "<title>" in svg and "结构预览" in svg and "文章 / 资讯详情" in svg, svg[:120])
        try:
            root = etree.fromstring(svg.encode("utf-8"))
            ns_ok = root.tag.endswith("svg") and len(root.findall("{http://www.w3.org/2000/svg}text")) >= 10
        except Exception as e:                                   # noqa: BLE001
            ns_ok = False
            print("SVG 解析失败", e)
        check("预览 SVG 为合法 XML 且含标题 / 导航 / 页头 / 页脚文案",
              ns_ok and "顶部导航" in svg and "① 页头" in svg and "页脚" in svg and "主" in svg, "")
        mg = next(g for g in pv["groups"] if g["key"] == "main")
        check("预览分组行：主体 13 行（标题 / 段落 / 图片…）+ 侧栏行",
              len(mg["rows"]) == 13 and mg["rows"][0]["kind"] == "heading" and mg["rows"][0]["text"].startswith("结构嗅探测试文章")
              and any(g["key"] == "aside" and "链接 2" in g["rows"][0]["text"] for g in pv["groups"]), mg["rows"][:2])
        check("预览截断：13 块只画前 12 块 → 末行 more 且 truncated=True",
              pv.get("truncated") is True and mg["rows"][-1]["kind"] == "more"
              and "另有 1 块未画出" in mg["rows"][-1]["text"], (pv.get("truncated"), mg["rows"][-1]))
        check("parse 信息：lxml 解析器 / 节点数 / 耗时",
              str((d.get("parse") or {}).get("parser", "")).startswith("lxml") and d["parse"]["nodes"] > 20
              and isinstance(d["parse"].get("elapsed_ms"), int), d.get("parse"))
        check("duplicate：采集前不存在", (d.get("duplicate") or {}).get("exists") is False, d.get("duplicate"))

        # ---------- 3) 落盘、复用接口与日志 ----------
        fp = os.path.join(sniff_dir, sid + ".json")
        check("嗅探结果落盘 嗅探/<sniff_id>.json", os.path.isfile(fp), os.listdir(sniff_dir) if os.path.isdir(sniff_dir) else "no dir")
        saved = json.load(open(fp, encoding="utf-8"))
        check("落盘内容与响应一致（含 preview.svg）",
              saved["sniff_id"] == sid and saved["preview"]["svg"] == svg and saved["page_type"]["key"] == "article", "")
        r = c.get(f"/api/v1/sniff/{sid}")
        g = r.json() if r.status_code == 200 else {}
        check("GET /sniff/{id} 复用读取：结果一致", r.status_code == 200 and g.get("sniff_id") == sid
              and g.get("title") == d["title"] and g.get("preview", {}).get("svg") == svg and g.get("blocks") == blocks, r.status_code)
        r = c.get("/api/v1/sniff/sn_20260101_000000_abcdef")
        check("不存在的 sniff_id → 404 sniff_not_found", r.status_code == 404 and r.json()["error"]["code"] == "sniff_not_found", r.text[:120])
        r = c.get("/api/v1/sniff/not-a-valid-id")
        check("非法 sniff_id 格式 → 404 sniff_not_found", r.status_code == 404 and r.json()["error"]["code"] == "sniff_not_found", r.text[:120])
        r = c.get("/api/v1/sniff/history")
        hj = r.json() if r.status_code == 200 else {}
        check("GET /sniff/history 列表：含刚嗅探记录且不含 SVG",
              r.status_code == 200 and hj.get("count") == 1 and hj["sniffs"][0]["sniff_id"] == sid
              and hj["sniffs"][0]["page_type"]["key"] == "article" and "svg" not in json.dumps(hj, ensure_ascii=False), hj)
        r = c.get("/api/v1/sniff/history?limit=0")
        check("history limit=0 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:100])
        logs = c.get("/api/v1/logs?limit=60").json()["logs"]
        s_actions = [x["action"] for x in logs]
        check("日志含 sniff_start 与 sniff_done", "sniff_start" in s_actions and "sniff_done" in s_actions, s_actions[:10])
        sd = next((x for x in logs if x["action"] == "sniff_done"), None)
        check("sniff_done 明细：sniff_id / page_type / ok / blocks / chars",
              bool(sd) and (sd.get("detail") or {}).get("sniff_id") == sid and sd["detail"].get("page_type") == "article"
              and sd["detail"].get("ok") is True and sd["detail"].get("blocks") == len(blocks) and sd["detail"].get("chars") == tx.get("chars"), sd)

        # 纯函数复用：analyze_html / build_preview / detect_challenge
        pure = sn.analyze_html("<html><head><title>纯函数</title></head><body><main><h1>标题</h1>"
                               "<p>这是一段用于直接调用纯函数的正文内容，长度足够被识别为一个普通文本段落。</p></main></body></html>",
                               "https://pure.example.com/p/1")
        check("analyze_html 可直接复用（无需 Core / 网络）",
              pure["page_type"]["key"] in ("article", "other") and pure["title"] == "纯函数"
              and pure["preview"]["width"] == 680 and pure["blocks"][0]["kind"] == "heading", pure.get("page_type"))
        pv2 = sn.build_preview(pure)
        check("build_preview 可单独调用且输出一致", pv2["svg"] == pure["preview"]["svg"] and pv2["width"] == 680, "")
        check("detect_challenge：挑战页命中 / 正常页不误报",
              sn.detect_challenge(CHALLENGE_HTML) != "" and sn.detect_challenge(ARTICLE_HTML) == "", "")
        legacy = sn.analyze_html("<!doctype html><html><head><title>老式页面</title></head><body>"
                                 "<div id=\"header\"><a href=\"/\">首页</a><a href=\"/about\">关于</a></div>"
                                 "<div id=\"content\"><h1>老式博客标题</h1>"
                                 "<p>这是一段足够长的正文内容，用来确认非语义化页面的主体区块能被正常提取出来，不会被页头页脚污染。</p>"
                                 "<p>第二段正文继续补充一些文字，使页面正文长度达到普通文章的水平。</p></div>"
                                 "<div id=\"footer\"><a href=\"/privacy\">隐私</a></div></body></html>",
                                 "https://legacy.example.com/post/1")
        leg_kinds = [b["kind"] for b in legacy["blocks"] if b["region"] == "main"]
        check("非语义页面：#header / #footer 回退识别页头页脚与导航，且不混入主体区块",
              legacy["layout"]["has_header"] is True and legacy["layout"]["has_footer"] is True
              and legacy["layout"]["semantic"] is False
              and [g["key"] for g in legacy["navigation"]["groups"]] == ["top", "footer"]
              and [i["text"] for i in legacy["navigation"]["groups"][0]["items"]] == ["首页", "关于"]
              and leg_kinds[:3] == ["heading", "text", "text"] and all("首页" not in b["preview"] for b in legacy["blocks"]),
              (legacy["layout"], legacy["navigation"]["groups"], leg_kinds))

        # ---------- 4) 其他页面类型 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/gallery", "library_id": std_id})
        gd = r.json() if r.status_code == 200 else {}
        check("图集页 → gallery", r.status_code == 200 and gd["page_type"]["key"] == "gallery"
              and gd["layout"]["kind"] == "single_column" and gd["layout"]["has_header"] and gd["layout"]["has_footer"], (r.status_code, gd.get("page_type")))
        gk = [(b["kind"], b["count"], b["preview"]) for b in gd["blocks"]]
        check("图集区块：12 张图片折叠为一个 gallery 区块 + video 区块",
              any(k == "gallery" and c == 12 for k, c, _ in gk) and any("12 张图片" in p for _, _, p in gk)
              and any(k == "video" for k, _, _ in gk), gk)
        gw = [w["code"] for w in gd["capture"]["warnings"]]
        check("图集提示：图片较多（image_heavy，info）+ 版权声明",
              "image_heavy" in gw and any(w["code"] == "image_heavy" and w["level"] == "info" for w in gd["capture"]["warnings"])
              and "copyright_notice" in gw, gw)
        check("图集采集建议：localize_images=True / images_to_localize=12（上限 12）",
              gd["capture"]["suggested"]["localize_images"] is True and gd["capture"]["suggested"]["images_to_localize"] == 12, gd["capture"]["suggested"])
        check("图集资料分布：正文图片 12 / 视频 1 / 无 H2 时不建议拆章节",
              gd["materials"]["images"]["in_main"] == 12 and gd["materials"]["media"]["video"] == 1
              and gd["capture"]["suggested"]["split_sections"] is False, gd["materials"]["images"])

        r = c.post("/api/v1/sniff", json={"url": base + "/product", "library_id": std_id})
        pd = r.json() if r.status_code == 200 else {}
        check("商品页 → product（JSON-LD + 价格 + 购买入口）",
              r.status_code == 200 and pd["page_type"]["key"] == "product" and "Product" in pd["materials"]["scripts"]["json_ld"]
              and any("JSON-LD" in x or "Product" in x for x in pd["page_type"]["reasons"]), pd.get("page_type"))
        pk = [b["kind"] for b in pd["blocks"]]
        check("商品页区块：标题 / 图片 / 文本 / 表格", pk[0] == "heading" and "image" in pk and "text" in pk and "table" in pk, pk)
        check("商品页媒体与表单：无表单", pd["materials"]["forms"]["count"] == 0, pd["materials"]["forms"])

        r = c.post("/api/v1/sniff", json={"url": base + "/listing", "library_id": std_id})
        ld = r.json() if r.status_code == 200 else {}
        check("列表页 → listing（卡片集合 15 项）",
              r.status_code == 200 and ld["page_type"]["key"] == "listing"
              and any(b["kind"] == "cards" and b["count"] == 15 for b in ld["blocks"]), ld.get("page_type"))
        cards_b = next((b for b in ld["blocks"] if b["kind"] == "cards"), {})
        check("卡片区块预览：标题摘录 + links/images 元信息",
              cards_b.get("preview", "").startswith("卡片 / 列表集合：海报设计 1、海报设计 2")
              and (cards_b.get("meta") or {}).get("images") == 15, cards_b)
        check("列表页资料分布：正文图片 15（含卡片缩略图）/ 链接计数 ≥ 15",
              ld["materials"]["images"]["in_main"] == 15 and ld["navigation"]["counts"]["links_total"] >= 15, ld["navigation"]["counts"])

        r = c.post("/api/v1/sniff", json={"url": base + "/form", "library_id": std_id})
        fd = r.json() if r.status_code == 200 else {}
        check("登录表单页 → form（2 字段 / 密码框 / 标题含登录）",
              r.status_code == 200 and fd["page_type"]["key"] == "form"
              and fd["materials"]["forms"]["fields"] == 2 and fd["materials"]["forms"]["has_password"] is True, fd.get("page_type"))
        check("表单页区块含 form 区块（count=2）且提示登录墙",
              any(b["kind"] == "form" and b["count"] == 2 for b in fd["blocks"])
              and "login_wall" in [w["code"] for w in fd["capture"]["warnings"]], fd.get("capture", {}).get("warnings"))

        r = c.post("/api/v1/sniff", json={"url": base + "/video", "library_id": std_id})
        vd = r.json() if r.status_code == 200 else {}
        check("视频页 → video（<video> + VideoObject）",
              r.status_code == 200 and vd["page_type"]["key"] == "video"
              and any(b["kind"] == "video" and b["preview"] == "demo.mp4" for b in vd["blocks"]), vd.get("page_type"))

        # ---------- 5) 跳转 sniff + 与采集联动 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/redirect", "library_id": std_id})
        rd = r.json() if r.status_code == 200 else {}
        check("302 跳转：跟随并记录 final_url / redirects",
              r.status_code == 200 and rd.get("final_url") == base + "/article" and len(rd.get("redirects") or []) == 1
              and rd["page_type"]["key"] == "article", (r.status_code, rd.get("final_url"), rd.get("redirects")))
        check("同一 URL 再次嗅探生成新 sniff_id（不覆盖旧结果）",
              rd.get("sniff_id") != sid and os.path.isfile(os.path.join(sniff_dir, rd["sniff_id"] + ".json")), rd.get("sniff_id"))

        n_items0 = len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"])
        r = c.post("/api/v1/capture/web", json={"url": base + "/article", "library_id": std_id, "sniff_id": sid})
        cd = r.json() if r.status_code == 201 else {}
        check("采集接口接受 sniff_id 并返回 capture.sniff_id", r.status_code == 201 and (cd.get("capture") or {}).get("sniff_id") == sid, (r.status_code, r.text[:160]))
        item_id = (cd.get("item") or {}).get("id")
        meta_p = os.path.join(core._path_of(item_id), "扩展", "抓取信息.json") if item_id else ""
        meta_j = json.load(open(meta_p, encoding="utf-8")) if meta_p and os.path.isfile(meta_p) else {}
        check("抓取信息.json 记录 sniff_id", meta_j.get("sniff_id") == sid, meta_j.get("sniff_id"))
        log_fd = next((x for x in c.get("/api/v1/logs?limit=80").json()["logs"]
                       if x["action"] == "web_fetch_done" and (x.get("detail") or {}).get("ok") is True), None)
        check("web_fetch_done 明细记录 sniff_id", bool(log_fd) and (log_fd.get("detail") or {}).get("sniff_id") == sid, log_fd)
        r = c.post("/api/v1/sniff", json={"url": base + "/article", "library_id": std_id})
        dd = r.json() if r.status_code == 200 else {}
        check("采集后嗅探提示重复：duplicate.exists + 条目 id/title",
              (dd.get("duplicate") or {}).get("exists") is True and dd["duplicate"]["items"][0]["id"] == item_id
              and dd["duplicate"]["items"][0]["title"] and dd["duplicate"]["items"][0]["title"] in d["title"], dd.get("duplicate"))
        check("嗅探本身不写入知识库（采集前条目数不变，仅采集新增 1 条）",
              n_items0 >= 0 and len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"]) == n_items0 + 1, n_items0)

        # ---------- 6) 异常路径：明确错误码与提示，且不落盘新结果 ----------
        n0 = n_files()

        def expect(path, code, status, name, must=None):
            rr = c.post("/api/v1/sniff", json={"url": base + path, "library_id": std_id})
            er = rr.json().get("error") or {}
            ok = rr.status_code == status and er.get("code") == code and bool(er.get("message"))
            if ok and must:
                ok = all(m in er.get("message", "") for m in must)
            check(name, ok, (rr.status_code, er))

        expect("/doc.pdf", "not_html", 415, "非网页 PDF → 415 not_html（提示 PDF 文档）", ["PDF", "不是 HTML 网页"])
        expect("/plain.txt", "not_html", 415, "非网页 TXT → 415 not_html（提示纯文本）", ["纯文本"])
        expect("/img.png", "unsupported_content", 415, "图片直链 → 415 unsupported_content（采集层拦截）", ["暂只支持"])
        expect("/challenge", "antibot_challenge", 422, "风控挑战页 → 422 antibot_challenge（提示人机验证）", ["人机验证", "文本入库"])
        expect("/shell", "extract_failed", 422, "纯脚本空壳页 → 422 extract_failed（提示动态渲染）", ["未解析到有效内容"])
        expect("/empty", "extract_failed", 422, "空响应 → 422 extract_failed", [])
        expect("/err404", "fetch_http_error", 502, "目标 404 → 502 fetch_http_error", ["404"])
        expect("/redirect-loop", "too_many_redirects", 502, "跳转死循环 → 502 too_many_redirects", [])
        _old_html_limit = wc.MAX_HTML_BYTES          # v0.20.10 起正式上限 500MB；夹具 /big 仅 6MB，临时压低验证超限分支
        wc.MAX_HTML_BYTES = 5 * 1024 * 1024
        try:
            expect("/big", "page_too_large", 413, "超过 HTML 上限（临时压低为 5MB，夹具 6MB）→ 413 page_too_large", [])
        finally:
            wc.MAX_HTML_BYTES = _old_html_limit
        n_secret = len(hits("/secret/"))
        expect("/secret/page", "robots_disallowed", 403, "robots.txt 禁止 → 403 robots_disallowed", ["robots.txt"])
        check("robots 禁止的页面未被实际请求", len(hits("/secret/")) == n_secret and len(hits("/secret/page")) == 0, hits("/secret/"))

        r = c.post("/api/v1/sniff", json={"url": "", "library_id": std_id})
        check("空链接 → 400 bad_url", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        r = c.post("/api/v1/sniff", json={"url": "file:///C:/Windows/win.ini", "library_id": std_id})
        check("file:// 协议 → 400 bad_url", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        r = c.post("/api/v1/sniff", json={"url": base + "/article", "library_id": "lib_NOTEXIST"})
        check("不存在的库 → 404 library_not_found", r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:120])
        r = c.post("/api/v1/sniff", json={})
        check("缺少 url → 400 bad_url", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        check("失败路径均未落盘新的嗅探结果", n_files() == n0, (n0, n_files()))

        logs = c.get("/api/v1/logs?limit=200").json()["logs"]
        sf = [x for x in logs if x["action"] == "sniff_failed"]
        fail_codes = {(x.get("detail") or {}).get("error") for x in sf}
        check("失败均记 sniff_failed 且带错误码",
              {"not_html", "unsupported_content", "antibot_challenge", "extract_failed", "fetch_http_error",
               "too_many_redirects", "page_too_large", "robots_disallowed"} <= fail_codes, fail_codes)
        check("sniff_failed 明细含 url 与 ok=false",
              all((x.get("detail") or {}).get("ok") is False and (x.get("detail") or {}).get("url") for x in sf), len(sf))

        # ---------- 7) 出站策略：敏感库 / 内网地址 ----------
        sen = core.create_library("嗅探敏感库", mode="sensitive")
        core.switch_library(sen["library_id"])
        n_before = len(hits("/gallery"))
        r = c.post("/api/v1/sniff", json={"url": base + "/gallery", "library_id": sen["library_id"]})
        check("敏感库禁止嗅探 → 403 library_sensitive 且未访问目标",
              r.status_code == 403 and r.json()["error"]["code"] == "library_sensitive" and len(hits("/gallery")) == n_before, r.text[:160])
        logs = c.get("/api/v1/logs?limit=30").json()["logs"]
        eb = next((x for x in logs if x["action"] == "egress_blocked" and (x.get("detail") or {}).get("code") == "library_sensitive"), None)
        check("敏感库拦截记 egress_blocked（purpose=sniff）", bool(eb) and (eb.get("detail") or {}).get("purpose") == "sniff", eb)
        core.switch_library(std_id)

        r = cs.post("/api/v1/sniff", json={"url": base + "/article", "library_id": std_id})
        check("生产配置（不放行内网）→ 403 private_address",
              r.status_code == 403 and r.json()["error"]["code"] == "private_address", r.text[:140])
        r = cs.post("/api/v1/sniff", json={"url": "http://169.254.169.254/latest/meta-data", "library_id": std_id})
        check("拒绝云元数据地址 169.254.169.254", r.status_code == 403 and r.json()["error"]["code"] == "private_address", r.text[:140])

        # ---------- 8) 日志链与历史 ----------
        lv = c.get("/api/v1/logs/verify").json()
        check("软件日志哈希链完整", lv["software_log"]["ok"] is True and lv["software_log"]["events"] >= 15, lv["software_log"])
        check("全部条目日志链完整", lv["item_logs_bad"] == [], lv["item_logs_bad"])
        hj = c.get("/api/v1/sniff/history?limit=3").json()
        check("history 倒序返回最近 3 条且时间不增",
              hj.get("count") == 3 and all(hj["sniffs"][i]["sniffed_at"] >= hj["sniffs"][i + 1]["sniffed_at"] for i in range(2)), hj.get("count"))
        hh = c.get("/api/v1/health").json()
        check("health 正常且日志链通过", hh["ok"] is True and hh["stats"]["log_chain"]["ok"] is True, hh.get("stats"))

        check("全部通过", not FAIL, FAIL)
    finally:
        srv.shutdown()
        srv.server_close()
        if core is not None:
            core.close()
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
