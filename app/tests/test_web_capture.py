# -*- coding: utf-8 -*-
"""归墟 v0.2 · 网页抓取入库（M1）自动化测试。

不联网：本机起一个「夹具站点」（127.0.0.1 随机端口），覆盖
  正文抽取 / 导航评论页脚去除 / GBK 编码 / 重定向与 utm 清理 / robots.txt /
  大页面 / 非 HTML / 空正文 / 404 / 跳转死循环 / 私网与危险协议拦截 /
  出站总开关 / 敏感库拒绝 / 原始快照与抓取信息落盘 / 条目与软件日志哈希链 / 检索命中。

运行：app/.venv/Scripts/python app/tests/test_web_capture.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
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


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


ARTICLE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>测试文章：镜面小家电白底图验收</title>
<meta name="description" content="关于镜面小家电白底图验收的测试文章">
<meta property="og:site_name" content="归墟测试站">
<meta property="og:type" content="article">
</head><body>
<header><nav>首页导航 产品中心 关于我们 登录注册</nav></header>
<main><article>
<h1>镜面小家电白底图验收：色温一致性的影响</h1>
<p>在电商平台的白底图审核中，镜面小家电的色温一致性往往决定了返工率。本文通过三组样品对比，说明提高色温一致性之后，审核通过率是否一样能够达成效果。</p>
<p>第一组样品在 5200K 到 6500K 之间波动，金属高光出现明显色偏，平台审核以“颜色与实物不符”为由退回，需要重新拍摄与精修。</p>
<p>第二组样品固定色温并增加环境反射，白底 RGB 稳定在 250 以上，边缘没有灰边，高光连续，审核一次通过。</p>
<p>第三组样品只提高色温一致性但不调整反射结构，虽然色偏减少，仍因投影方向不一致被退回。结论：色温一致性提高后，曝光与反射结构仍是决定通过率的关键，两者需要同时达标。</p>
</article></main>
<aside>侧栏推荐 热门文章 广告位</aside>
<footer>版权所有 © 归墟测试站 备案号 000000</footer>
<div class="comments"><p>网友评论：写得不错，收藏了。</p></div>
</body></html>"""

GBK_HTML = """<!doctype html>
<html><head><meta charset="gbk"><title>GBK 编码测试页：精修返工复盘</title></head>
<body><article><h1>精修返工复盘</h1>
<p>这篇页面使用 GBK 编码且响应头没有声明字符集，用来验证编码探测：标题与正文中的中文必须正确解码，不能出现乱码。</p>
<p>复盘要点：白底图边缘灰边多来自抠图羽化过度；金属高光死白多来自补光过近；塑料拖尾多来自降噪过度。三项都应写入验收清单。</p>
</article></body></html>"""

SHORT_HTML = "<html><head><title>短页</title></head><body><nav>导航</nav><p>太短了。</p></body></html>"


class FixtureHandler(BaseHTTPRequestHandler):
    server_version = "GuixuFixture/1.0"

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
        if p == "/article":
            return self._send(200, ARTICLE_HTML)
        if p == "/gbk":
            return self._send(200, GBK_HTML.encode("gbk"), "text/html")
        if p == "/redirect":
            return self._send(302, "", "text/html", {"Location": "/article?utm_source=fixture&keep=1"})
        if p == "/redirect-loop":
            return self._send(302, "", "text/html", {"Location": "/redirect-loop"})
        if p == "/secret/page":
            return self._send(200, ARTICLE_HTML)
        if p == "/empty":
            return self._send(200, SHORT_HTML)
        if p == "/pdf":
            return self._send(200, b"%PDF-1.4 fixture pdf body", "application/pdf")
        if p == "/plain":
            return self._send(200, "just plain text, not html", "text/plain; charset=utf-8")
        if p == "/image.png":
            return self._send(200, b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "image/png")
        if p == "/big":
            body = b"<html><body>" + b"a" * (5 * 1024 * 1024 + 256) + b"</body></html>"
            return self._send(200, body, "text/html; charset=utf-8")
        if p == "/never":
            return self._send(200, ARTICLE_HTML)
        return self._send(404, "<html><body>not found</body></html>")


def hits(path_prefix):
    with REQ_LOCK:
        return [r for r in REQUESTS if r[0].startswith(path_prefix)]


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    data = tempfile.mkdtemp(prefix="gx_web_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))     # 夹具站点在 127.0.0.1，仅测试放行
    strict_app = create_app(core, RuntimeConfig(allow_private_fetch=False))
    c = TestClient(app, base_url="http://127.0.0.1")
    cs = TestClient(strict_app, base_url="http://127.0.0.1")

    try:
        # ---------- 0) 归一化与地址安全（单元级） ----------
        check("URL 归一化：补协议/去 utm_/去片段",
              wc.normalize_url("example.com/a?utm_source=x&b=2#frag") == "https://example.com/a?b=2",
              wc.normalize_url("example.com/a?utm_source=x&b=2#frag"))
        check("URL 归一化：保留 http 与中文路径",
              wc.normalize_url("http://example.com/中文?q=测试") == "http://example.com/中文?q=%E6%B5%8B%E8%AF%95")
        for bad in ("", "   ", "file:///etc/passwd", "ftp://example.com/", "javascript:alert(1)",
                    "https://user:pass@example.com/", "http://exa mple.com/", "http://" + "a" * 3000 + ".com/"):
            try:
                wc.normalize_url(bad); ok = False; err = "未拒绝"
            except Exception as e:
                ok = getattr(e, "code", "") == "bad_url"; err = getattr(e, "code", str(e))
            check(f"非法链接被拒：{bad[:28]!r}", ok, err)
        for private in ("127.0.0.1", "localhost", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254",
                        "::1", "::ffff:127.0.0.1", "100.64.0.1"):
            try:
                wc.check_host(private, 80, allow_private=False); ok = False; err = "未拒绝"
            except Exception as e:
                ok = getattr(e, "code", "") == "private_address"; err = getattr(e, "code", str(e))
            check(f"内网/本机地址被拒：{private}", ok, err)

        # ---------- 1) 设置与出站策略 ----------
        r = c.get("/api/v1/health")
        check("/health 就绪且版本号合法", r.status_code == 200 and re.match(r"^\d+\.\d+\.\d+$", r.json().get("version", "")), r.text[:120])

        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        std_id = std["library_id"]
        sens = next(l for l in libs if l["mode"] == "sensitive")
        sens_id = sens["library_id"]

        s0 = c.get("/api/v1/settings").json()["settings"]
        check("出站网络请求总开关默认关闭", s0.get("outbound_enabled") is False, s0)

        r = c.post("/api/v1/capture/web", json={"url": base + "/article", "library_id": std_id})
        check("总开关关闭 → 403 outbound_disabled 且未访问目标",
              r.status_code == 403 and r.json()["error"]["code"] == "outbound_disabled" and len(hits("/article")) == 0, r.text[:160])

        r = c.patch("/api/v1/settings", json={"outbound_enabled": "yes"})
        check("设置类型校验：非布尔 → 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True},
                    headers={"Origin": "http://evil.example"})
        check("设置接口拒绝跨站 Origin", r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:120])

        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("开启出站网络请求总开关", r.status_code == 200 and r.json()["settings"]["outbound_enabled"] is True, r.text[:160])
        check("设置落盘 data/设置/设置.json", os.path.isfile(os.path.join(data, "设置", "设置.json")))

        r = c.post("/api/v1/capture/web", json={"url": base + "/never", "library_id": sens_id})
        check("敏感库 → 403 library_sensitive 且未访问目标",
              r.status_code == 403 and r.json()["error"]["code"] == "library_sensitive" and len(hits("/never")) == 0, r.text[:160])

        # ---------- 2) 主流程：真实抓取 → 抽取 → 入库 ----------
        before = len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"])
        r = c.post("/api/v1/capture/web", json={
            "url": base + "/article?utm_source=ni&utm_medium=test#top", "library_id": std_id,
            "category": "阅读剪藏", "topic": "网页测试", "tags": "网页, 抓取"})
        check("抓取入库返回 201", r.status_code == 201, r.text[:300])
        body = r.json() if r.status_code == 201 else {}
        it = body.get("item") or {}
        cap = body.get("capture") or {}
        iid = it.get("id")
        check("条目 type=web 且 source 记录来源 URL",
              it.get("type") == "web" and (it.get("source") or {}).get("kind") == "url"
              and (it.get("source") or {}).get("url") == base + "/article"
              and (it.get("source") or {}).get("captured_at"), it.get("source"))
        check("标题取自页面标题（title/h1）", "镜面小家电白底图验收" in (it.get("title") or ""), it.get("title"))
        check("进入指定类别/主题与标签",
              it.get("category") == "阅读剪藏" and it.get("topic") == "网页测试" and it.get("tags") == ["网页", "抓取"],
              (it.get("category"), it.get("topic"), it.get("tags")))
        md = it.get("body") or ""
        check("正文开头保留来源与抓取时间", md.startswith("> 来源：" + base + "/article  \n> 站点："), md[:80])
        check("正文抽取到文章主体（含色温一致性）", "色温一致性" in md and "第三组样品" in md)
        check("正文去除了导航 / 侧栏 / 页脚 / 评论",
              all(x not in md for x in ("首页导航", "侧栏推荐", "版权所有", "网友评论")),
              [x for x in ("首页导航", "侧栏推荐", "版权所有", "网友评论") if x in md])
        check("抓取元信息完整",
              cap.get("http_status") == 200 and cap.get("encoding_used") == "utf-8"
              and str(cap.get("html_sha256", "")).startswith("sha256:") and cap.get("bytes", 0) > 500
              and cap.get("extractor", "").startswith("trafilatura") and cap.get("char_count", 0) > 100, cap)

        # 落盘核对
        folder = os.path.join(data, *it["folder"].split("/"))
        with open(os.path.join(folder, "正文.md"), encoding="utf-8") as f:
            raw_md = f.read()
        check("正文.md frontmatter 写入 type 与 source 块",
              'type: "web"' in raw_md and "\nsource:\n  kind: \"url\"\n  label: \"http" in raw_md
              and "  captured_at: " in raw_md and "  url: \"" + base + "/article\"" in raw_md, raw_md[:320])
        snap = os.path.join(folder, "扩展", "原始页面.html")
        meta_p = os.path.join(folder, "扩展", "抓取信息.json")
        check("原始页面快照保存到 扩展/原始页面.html", os.path.isfile(snap) and "镜面小家电" in open(snap, encoding="utf-8").read())
        meta = json.load(open(meta_p, encoding="utf-8")) if os.path.isfile(meta_p) else {}
        check("抓取信息.json 字段齐全",
              all(k in meta for k in ("url", "final_url", "http_status", "fetched_at", "bytes", "html_sha256",
                                      "title", "site", "extractor", "encoding_used")), meta)
        with open(os.path.join(folder, "操作日志.jsonl"), encoding="utf-8") as f:
            evs = [json.loads(l) for l in f if l.strip()]
        check("条目日志：create → capture 且哈希链完整",
              [e["action"] for e in evs] == ["create", "capture"] and core.verify_chain(os.path.join(folder, "操作日志.jsonl"))["ok"],
              [e["action"] for e in evs])
        with open(os.path.join(folder, "清单.json"), encoding="utf-8") as f:
            mf = json.load(f)
        check("清单.json 写入 type/source 与 log_head",
              mf.get("type") == "web" and (mf.get("source") or {}).get("url") == base + "/article" and mf.get("log_head"), mf)

        # 列表 / 检索 / 日志
        items = c.get(f"/api/v1/items?library_id={std_id}").json()["items"]
        check("列表条数 +1 且含新条目", len(items) == before + 1 and any(x["id"] == iid for x in items), len(items))
        g = c.get("/api/v1/items/" + iid).json()["item"]
        check("详情接口返回 type/source", g.get("type") == "web" and (g.get("source") or {}).get("url") == base + "/article")
        sr = c.get("/api/v1/search?q=" + urllib.parse.quote("色温一致性") + "&library_id=" + std_id).json()
        check("新条目可被全文检索命中", sr["hits"] >= 1 and any(h["id"] == iid for h in sr["results"]), sr.get("hits"))
        logs = c.get("/api/v1/logs?limit=50").json()["logs"]
        acts = [x["action"] for x in logs]
        for a in ("ai_switch_on", "egress_blocked", "web_fetch_start", "web_fetch_done", "import_commit", "item_create"):
            check("软件日志含动作 " + a, a in acts, acts[:12])
        done = next((x for x in logs if x["action"] == "web_fetch_done" and x.get("detail", {}).get("ok") is True), None)
        check("web_fetch_done 记录字节/耗时/主机", bool(done) and done["detail"].get("bytes", 0) > 0
              and "elapsed_ms" in done["detail"] and done["detail"].get("url_host") == "127.0.0.1", done)
        ua_ok = all("Guixu" in ua for _, ua in hits("/article"))
        check("抓取请求带 Guixu 标识 UA", ua_ok, hits("/article")[:1])

        # ---------- 3) GBK 编码 ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/gbk", "library_id": std_id})
        gb = r.json().get("item", {}) if r.status_code == 201 else {}
        check("GBK 页面（无响应头字符集）正确解码",
              r.status_code == 201 and "精修返工复盘" in (gb.get("title") or "")
              and "白底图边缘灰边多来自抠图羽化过度" in (gb.get("body") or "")
              and (r.json().get("capture") or {}).get("encoding_used") == "gb18030",
              (r.status_code, gb.get("title"), (r.json().get("capture") or {}).get("encoding_used")))

        # ---------- 4) 重定向 + utm 清理 ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/redirect", "library_id": std_id})
        rd = r.json() if r.status_code == 201 else {}
        check("302 跳转跟随并对最终地址归一化",
              r.status_code == 201 and rd["item"]["source"]["url"] == base + "/article?keep=1"
              and len(rd["capture"].get("redirects") or []) == 1
              and rd["capture"]["final_url"] == base + "/article?keep=1",
              (r.status_code, (rd.get("item") or {}).get("source"), (rd.get("capture") or {}).get("redirects")))

        # ---------- 4b) M3：纯文本直链可入库 ----------
        r = c.post("/api/v1/capture/web", json={"url": base + "/plain", "library_id": std_id})
        pl = r.json() if r.status_code == 201 else {}
        check("text/plain 直链抓取入库（M3）",
              r.status_code == 201 and (pl.get("capture") or {}).get("page_kind") == "txt"
              and "plain text" in ((pl.get("item") or {}).get("body") or "")
              and (pl.get("capture") or {}).get("extractor") == "plain-text",
              (r.status_code, r.text[:160]))

        # ---------- 5) 失败路径 ----------
        def expect(URL, code, status, name):
            n0 = len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"])
            rr = c.post("/api/v1/capture/web", json={"url": URL, "library_id": std_id})
            n1 = len(c.get(f"/api/v1/items?library_id={std_id}").json()["items"])
            ok = rr.status_code == status and rr.json()["error"]["code"] == code and n1 == n0
            check(name, ok, (rr.status_code, rr.text[:140], n0, n1))

        n_secret_before = len(hits("/secret/"))
        expect(base + "/secret/page", "robots_disallowed", 403, "robots.txt 禁止 → 403 robots_disallowed")
        check("robots 禁止的页面未被实际请求", len(hits("/secret/")) == n_secret_before, hits("/secret/"))
        expect(base + "/pdf", "extract_failed", 422, "损坏的 PDF → 422 extract_failed（M3：支持 PDF，但无法解析）")
        expect(base + "/image.png", "unsupported_content", 415, "不支持的图片直链 → 415 unsupported_content")
        _old_html_limit = wc.MAX_HTML_BYTES          # v0.20.10 起正式上限 500MB；夹具 /big 仅 5MB+，临时压低验证超限分支
        wc.MAX_HTML_BYTES = 5 * 1024 * 1024
        try:
            expect(base + "/big", "page_too_large", 413, "超过 HTML 上限（临时压低为 5MB，夹具 5MB+）→ 413 page_too_large")
        finally:
            wc.MAX_HTML_BYTES = _old_html_limit
        expect(base + "/empty", "extract_failed", 422, "正文过短/抽取失败 → 422 extract_failed")
        expect(base + "/err404", "fetch_http_error", 502, "目标 404 → 502 fetch_http_error")
        expect(base + "/redirect-loop", "too_many_redirects", 502, "跳转死循环 → 502 too_many_redirects")

        # 失败也要写 web_fetch_done(ok:false)
        logs = c.get("/api/v1/logs?limit=80").json()["logs"]
        fails = [x for x in logs if x["action"] == "web_fetch_done" and x.get("detail", {}).get("ok") is False]
        codes = {x["detail"].get("error") for x in fails}
        check("失败路径均记 web_fetch_done(ok=false) 与错误码",
              {"robots_disallowed", "unsupported_content", "page_too_large", "extract_failed",
               "fetch_http_error", "too_many_redirects"} <= codes, codes)

        # ---------- 6) 严格配置（生产默认）：内网/本机地址拦截 ----------
        r = cs.post("/api/v1/capture/web", json={"url": base + "/article", "library_id": std_id})
        check("生产配置拒绝抓取本机/内网地址 → 403 private_address",
              r.status_code == 403 and r.json()["error"]["code"] == "private_address", r.text[:160])
        r = cs.post("/api/v1/capture/web", json={"url": "http://169.254.169.254/latest/meta-data", "library_id": std_id})
        check("拒绝云元数据地址 169.254.169.254", r.status_code == 403 and r.json()["error"]["code"] == "private_address", r.text[:160])
        r = cs.post("/api/v1/capture/web", json={"url": "http://[::ffff:127.0.0.1]:%d/article" % port, "library_id": std_id})
        check("拒绝 IPv4 映射的 IPv6 回环地址", r.status_code in (400, 403), (r.status_code, r.text[:120]))
        r = cs.post("/api/v1/capture/web", json={"url": "file:///C:/Windows/win.ini", "library_id": std_id})
        check("拒绝 file:// 协议", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        r = cs.post("/api/v1/capture/web", json={"url": "", "library_id": std_id})
        check("空链接 → 400 bad_url", r.status_code == 400 and r.json()["error"]["code"] == "bad_url", r.text[:120])
        r = cs.post("/api/v1/capture/web", json={"url": base + "/article", "library_id": "lib_NOTEXIST"})
        check("不存在的库 → 404 library_not_found", r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:120])

        # ---------- 7) 日志链与索引一致性 ----------
        lv = c.get("/api/v1/logs/verify").json()
        check("软件日志哈希链完整", lv["software_log"]["ok"] is True and lv["software_log"]["events"] >= 10, lv["software_log"])
        check("全部条目日志链完整", lv["item_logs_bad"] == [], lv["item_logs_bad"])
        h = c.get("/api/v1/health").json()
        check("health 正常且日志链通过", h["ok"] is True and h["stats"]["log_chain"]["ok"] is True, h["stats"])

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
