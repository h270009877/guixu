# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 离线媒体（正文图片 / 视频本地化 + 附件读取接口）回归测试。

不联网：本机起夹具站点（127.0.0.1 随机端口）覆盖
  图片 / 外链包裹图片（[![alt](img)](href)）/ 视频 / 音频 下载到 附件/assets/ 并改写为相对路径；
  robots.txt 禁止资源抓取时子资源仍可下载（浏览器语义，仅 robots 页面抓取受限）；下载带 Referer；
  单个资源失败（404 / 假媒体）不阻断入库；单页数量上限（MAX_IMAGES / MAX_MEDIA）保留原链接；
  浏览器插件采集链路（plugin_capture）端到端落盘 + 正文相对路径；
  GET /api/v1/items/{id}/asset/附件/... 返回 200 / 正确 MIME / Range 206；
  目录穿越、非 附件 目录、非媒体类型（html/svg/pdf）一律 404；
  图文笔记导出内嵌本地视频 / 图片；前端 mdToHtml 离线渲染脚本（test_md_render.js）。

运行：app/.venv/Scripts/python app/tests/test_offline_media.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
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
from services import page_modules, plugin_capture      # noqa: E402
from services import web_capture as wc                 # noqa: E402

PASS, FAIL = [], []
REQS = []
REQ_LOCK = threading.Lock()

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 14
MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(64)) * 8
MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + bytes(range(32)) * 4


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def reqs(prefix):
    with REQ_LOCK:
        return [p for p, _h in REQS if p.startswith(prefix)]


def referers(path):
    with REQ_LOCK:
        return [h for p, h in REQS if p == path]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body, ctype, headers=None):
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
        p = urllib.parse.urlsplit(self.path).path
        with REQ_LOCK:
            REQS.append((p, self.headers.get("Referer") or ""))
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nDisallow: /\n", "text/plain; charset=utf-8")
        if p == "/p":
            return self._send(200, PAGE_HTML, "text/html; charset=utf-8")
        if p == "/img/a.png":
            return self._send(200, PNG, "image/png")
        if p == "/img/b.webp":
            return self._send(200, WEBP, "image/webp")
        if p == "/img/poster.png":
            return self._send(200, PNG, "image/png")
        if p == "/img/missing.png":
            return self._send(404, "not found", "text/plain; charset=utf-8")
        if p == "/v/demo.mp4":
            return self._send(200, MP4, "video/mp4", {"Accept-Ranges": "bytes"})
        if p == "/v/a.mp3":
            return self._send(200, MP3, "audio/mpeg")
        if p == "/v/fake.mp4":
            return self._send(200, "<html>blocked</html>", "text/html; charset=utf-8")
        return self._send(404, "<html>not found</html>", "text/html; charset=utf-8")


PAGE_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>离线媒体夹具页</title><meta name="description" content="离线媒体回归测试页面">
</head><body><main><article>
<h1>离线媒体夹具页</h1>
<p>这是一段用于占位的正文内容，长度足够让抽取器把它识别成文章主体。设计稿页面通常由文字说明与多张图片组成，采集时需要把图片与视频一并保存到条目目录，离线打开也能完整还原原有排版顺序与层次关系。</p>
<figure><img src="{base}/img/a.png" alt="图A"></figure>
<p>第二段说明文字，继续补充足够长度的正文，确保页面主体被识别为图文正文而不是导航或页脚。这里接着描述图集与视频之间的衔接关系，方便验证多资源顺序。</p>
<figure><a href="https://example.com/work/1"><img src="{base}/img/b.webp" alt="图B"></a></figure>
<video src="{base}/v/demo.mp4" poster="{base}/img/poster.png" controls></video>
<p>第三段说明文字：下面还有一个音频文件与两张无法下载的图片，用来确认单个资源失败不阻断其它资源本地化，并且保留原链接不破坏正文结构。</p>
<audio src="{base}/v/a.mp3" controls></audio>
<figure><img src="{base}/img/missing.png" alt="缺失图"></figure>
<p>最后一段正文，讨论视频封面图与正文图片在本地目录中的命名方式（按内容 sha256 前 16 位命名），同一张图片出现多次只保存一份，页面再次打开时直接读取本地文件，不再依赖外网站点。</p>
</article></main></body></html>
"""


def item_dir(data, it):
    return os.path.join(data, *str(it.get("folder") or "").replace("\\", "/").split("/"))


def main():
    global PAGE_HTML
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    PAGE_HTML = PAGE_HTML.replace("{base}", base)
    data = tempfile.mkdtemp(prefix="gx_offline_media_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))
    c = TestClient(app, base_url="http://127.0.0.1")
    c.headers.update({"Origin": "http://127.0.0.1"})
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std_id = next(l for l in libs if l["mode"] == "standard")["library_id"]
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("开启出站总开关（测试用）", r.status_code == 200, r.text[:160])

        # ---------- 1) 纯函数：图片 + 外链图片 + 视频 + 音频 本地化 ----------
        md = "\n\n".join([
            "前言",
            f"![图A]({base}/img/a.png)",
            f"[![图B]({base}/img/b.webp)](https://example.com/work/1)",
            f"[视频：demo.mp4]({base}/v/demo.mp4)",
            f"[音频：a.mp3]({base}/v/a.mp3)",
            f"![缺失图]({base}/img/missing.png)",
            f"[视频：假.mp4]({base}/v/fake.mp4)",
        ])
        robots_before = len(reqs("/robots.txt"))
        new_md, extras, rep = wc.localize_markdown_images(md, base + "/p", allow_private=True)
        img_files = rep.get("files") or []
        med = rep.get("media") or {}
        check("图片本地化 2 成功 / 1 失败（404 不阻断）",
              rep.get("total") == 3 and rep.get("localized") == 2 and len(rep.get("failed") or []) == 1
              and rep["failed"][0].get("reason") == "fetch_http_error" and len(img_files) == 2, rep)
        check("视频 / 音频本地化 2 成功 / 1 失败（假媒体不是音视频）",
              med.get("total") == 3 and med.get("localized") == 2 and len(med.get("failed") or []) == 1
              and str((med["failed"][0] or {}).get("reason", "")).startswith("not_media:"), med)
        check("图片相对路径改写（含外链包裹图片保留原网页链接）",
              "![图A](附件/assets/" in new_md and "](附件/assets/" in new_md
              and "[![图B](附件/assets/" in new_md and f"](https://example.com/work/1)" in new_md
              and f"]({base}/img/a.png)" not in new_md, new_md)
        check("视频 / 音频链接改写为本地相对路径（原链接保留在失败项）",
              f"[视频：demo.mp4](附件/assets/" in new_md and ".mp4)" in new_md
              and f"[音频：a.mp3](附件/assets/" in new_md and ".mp3)" in new_md
              and f"({base}/v/demo.mp4)" not in new_md and f"({base}/v/a.mp3)" not in new_md, new_md)
        check("失败资源保留原链接且不产生坏文件",
              f"![缺失图]({base}/img/missing.png)" in new_md and f"[视频：假.mp4]({base}/v/fake.mp4)" in new_md, new_md)
        by_path = dict(extras)
        ok_a = any(p.endswith(".png") and b == PNG for p, b in extras.items())
        ok_b = any(p.endswith(".webp") and b == WEBP for p, b in extras.items())
        ok_v = any(p.endswith(".mp4") and b == MP4 for p, b in extras.items())
        ok_s = any(p.endswith(".mp3") and b == MP3 for p, b in extras.items())
        check("extras 含图片 / 视频 / 音频且字节一致，路径在 附件/assets/ 下",
              ok_a and ok_b and ok_v and ok_s and all(k.startswith("附件/assets/") for k in extras), list(extras))
        audio_counts = [f.get("mime") for f in (med.get("files") or [])]
        check("媒体报告含 mime=video/mp4 或 audio/mpeg 与 sha256",
              any(str(m).startswith(("video/", "audio/")) for m in audio_counts)
              and all(str(f.get("sha256", "")).startswith("sha256:") for f in (med.get("files") or [])), med.get("files"))
        check("资源下载带 Referer=页面地址", referers("/img/a.png")[-1:] == [base + "/p"], referers("/img/a.png")[-2:])
        check("资源本地化不请求 robots.txt（子资源按浏览器语义）", len(reqs("/robots.txt")) == robots_before, reqs("/robots.txt"))

        # ---------- 2) 数量上限：保留原链接并记录 skipped ----------
        old_img, old_med = wc.MAX_IMAGES, wc.MAX_MEDIA
        try:
            wc.MAX_IMAGES, wc.MAX_MEDIA = 2, 1
            md3 = "\n".join([
                f"![A]({base}/img/a.png)", f"![B]({base}/img/b.webp)", f"![P]({base}/img/poster.png)",
                f"[视频：demo.mp4]({base}/v/demo.mp4)", f"[音频：a.mp3]({base}/v/a.mp3)"])
            nm3, ex3, rp3 = wc.localize_markdown_images(md3, base + "/p", allow_private=True)
            m3 = rp3.get("media") or {}
            check("超过图片上限（2）第 3 张保留原链接并记 skipped",
                  rp3.get("localized") == 2 and len(rp3.get("skipped") or []) == 1
                  and rp3["skipped"][0].get("reason") == "max_images" and f"![P]({base}/img/poster.png)" in nm3, rp3)
            check("超过媒体上限（1）第 2 个保留原链接并记 skipped",
                  m3.get("localized") == 1 and len(m3.get("skipped") or []) == 1
                  and m3["skipped"][0].get("reason") == "max_media" and f"[音频：a.mp3]({base}/v/a.mp3)" in nm3, m3)
        finally:
            wc.MAX_IMAGES, wc.MAX_MEDIA = old_img, old_med

        # ---------- 3) 浏览器插件采集链路（plugin_capture）：直接渲染后 HTML 入库 ----------
        with core.lock:
            core.update_settings({"outbound_enabled": True})
        cfg = RuntimeConfig(allow_private_fetch=True)
        res = plugin_capture.plugin_capture(core, cfg, url=base + "/p", html=PAGE_HTML, library_id=std_id)
        it = res.get("item") or {}
        cap = res.get("capture") or {}
        im = cap.get("images") or {}
        med2 = im.get("media") or {}
        body = it.get("body") or ""
        check("插件采集入库成功", res.get("ok") is True and res.get("status") == "created" and bool(it.get("id")), str(res)[:200])
        check("插件采集：正文图片本地化成功（3 张：图A / 图B / 封面；缺失图 1 失败）",
              im.get("localized") == 3 and len(im.get("failed") or []) == 1, im)
        check("插件采集：视频 / 音频本地化成功",
              med2.get("localized") == med2.get("total") and (med2.get("localized") or 0) >= 2, med2)
        check("插件采集：正文图片 / 视频 / 音频均改写为 附件/assets/ 相对路径",
              "![图A](附件/assets/" in body and "![图B](附件/assets/" in body and "![封面](附件/assets/" in body
              and "[视频：demo.mp4](附件/assets/" in body and "[音频：a.mp3](附件/assets/" in body
              and f"{base}/img/a.png" not in body and f"{base}/v/demo.mp4" not in body, body[:900])
        fdir = item_dir(data, it)
        adir = os.path.join(fdir, "附件", "assets")
        files = sorted(os.listdir(adir)) if os.path.isdir(adir) else []
        check("附件/assets/ 落盘包含 png / webp / mp4 / mp3",
              bool(files) and any(f.endswith(".png") for f in files) and any(f.endswith(".webp") for f in files)
              and any(f.endswith(".mp4") for f in files) and any(f.endswith(".mp3") for f in files), files)
        mf = json.load(open(os.path.join(fdir, "清单.json"), encoding="utf-8"))
        check("抓取信息.json 记录 images.media 报告",
              len((im.get("media") or {}).get("files") or []) >= 2 and mf.get("source", {}).get("via") == "browser_plugin", mf.get("source"))

        # ---------- 4) 条目附件读取接口（离线查看） ----------
        iid = it["id"]
        png_rel = next(k for k in extras if k.endswith(".png"))
        vid_rel = next((f["path"] for f in (med2.get("files") or []) if f["path"].endswith(".mp4")), "")
        enc = lambda rel: "/api/v1/items/" + iid + "/asset/" + rel
        r = c.get(enc(png_rel))
        check("GET 本地图片 200 / image/png / 字节一致 / nosniff / CSP",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("image/png")
              and r.content == PNG and r.headers.get("x-content-type-options") == "nosniff"
              and "sandbox" in (r.headers.get("content-security-policy") or ""), (r.status_code, r.headers))
        r = c.get(enc(vid_rel))
        check("GET 本地视频 200 / video/mp4 / 字节一致",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("video/mp4")
              and r.content == MP4 and r.headers.get("accept-ranges") == "bytes", (r.status_code, r.headers, len(r.content)))
        r = c.get(enc(vid_rel), headers={"Range": "bytes=0-7"})
        check("GET 本地视频 Range 206（拖动播放）",
              r.status_code == 206 and r.content == MP4[:8] and (r.headers.get("content-range") or "").startswith("bytes 0-7/"), (r.status_code, r.headers))
        r = c.get(enc(vid_rel), headers={"Range": "bytes=99999999-"})
        check("GET 越界 Range 416", r.status_code == 416, r.status_code)

        bad_rels = [
            "清单.json", "正文.md", "扩展/原始页面.html", "附件/../清单.json", "附件/assets/../../清单.json",
            "附件/assets/%2e%2e/%2e%2e/清单.json", "附件/assets/..%5c..%5c清单.json", "附件/evil.html", "附件/evil.svg",
            "附件/assets/evil.png/../../清单.json",
        ]
        all_safe = True
        for rel in bad_rels:
            r = c.get("/api/v1/items/" + iid + "/asset/" + urllib.parse.quote(rel, safe="/%."))
            body_txt = r.text
            if r.status_code not in (400, 403, 404) or "schema_version" in body_txt or "content_hash" in body_txt:
                all_safe = False
                check("非法附件路径被拒绝：" + rel, False, (r.status_code, body_txt[:120]))
        check("目录穿越 / 非 附件 目录 / 非媒体后缀 一律 4xx 且不泄露文件内容", all_safe)
        with open(os.path.join(adir, "evil.html"), "w", encoding="utf-8") as f:
            f.write("<html><script>alert(1)</script></html>")
        with open(os.path.join(adir, "evil.svg"), "w", encoding="utf-8") as f:
            f.write("<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>")
        r1 = c.get(enc("附件/assets/evil.html"))
        r2 = c.get(enc("附件/assets/evil.svg"))
        check("附件中的 html / svg 不通过资源接口下发（防同源 XSS）",
              r1.status_code == 404 and r2.status_code == 404 and b"<script>" not in r1.content, (r1.status_code, r2.status_code))
        r = c.get(enc("附件/assets/not-exist.png"))
        r2 = c.get("/api/v1/items/kb_no_such_item/asset/" + urllib.parse.quote("附件/assets/a.png"))
        r3 = c.get(enc(png_rel) + "?x=1")
        check("不存在的附件 / 不存在的条目 → 404", r.status_code == 404 and r2.status_code == 404, (r.status_code, r2.status_code))
        check("资源接口忽略查询串仍可取到文件", r3.status_code == 200, r3.status_code)

        # ---------- 5) 图文笔记导出内嵌本地视频 / 图片 ----------
        note = c.get("/api/v1/items/" + iid + "/note")
        nd = note.json() if note.status_code == 200 else {}
        content = nd.get("content") or ""
        check("导出图文笔记 200 且内嵌本地图片与视频（data URI）",
              note.status_code == 200 and "<video controls" in content and "data:video/mp4;base64," in content
              and "data:image/png;base64," in content, (note.status_code, str(nd)[:200]))

        # ---------- 6) 前端 mdToHtml 离线渲染（Node 脚本 21 项） ----------
        node = shutil.which("node")
        if node:
            p = subprocess.run([node, os.path.join(HERE, "test_md_render.js")], capture_output=True, text=True, timeout=60)
            last = (p.stdout.strip().splitlines() or [""])[-1]
            check("前端正文渲染脚本 test_md_render.js 全部通过", p.returncode == 0 and "FAIL=0" in last, (p.returncode, last, p.stderr[:200]))
        else:
            print("SKIP 前端正文渲染脚本（未找到 node）")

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
