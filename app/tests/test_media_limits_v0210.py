# -*- coding: utf-8 -*-
"""归墟 v0.20.10 · 视频/音频、网页 HTML、浏览器单次补采张数上限放宽。

用户确认数值（原话“视频、音频单文件上限仍为 600 MB，浏览器单次补采最多张数仍为 400 张，网页 HTML 500 MB”）：
  · 单个视频 / 音频文件 60 MB → 600 MB（web_capture.MAX_MEDIA_BYTES）
  · 浏览器单次补采最多张数 40 → 400 张（asset_repair.MAX_BROWSER_ASSETS）
  · 网页 HTML / TXT 单页 5 MB → 500 MB（web_capture.MAX_HTML_BYTES）
保持不变：MAX_MEDIA = 8（单页最多 8 个音视频）、MAX_DOC_BYTES = 20 MB、plugin_capture.MAX_PLUGIN_HTML_BYTES = 6 MB、
          asset_repair.MAX_BROWSER_BYTES = 4000 MB（整批字节上限）。
另加自动化测试专用开关 GX_ALLOW_PRIVATE_FETCH=1（main.py 启动时放行 127.0.0.1 夹具站点，默认关闭）。
行为测试用 monkeypatch 把上限改小后走真实下载器 / 补采 / HTTP 夹具站点，不访问外网。

运行：app/.venv/Scripts/python app/tests/test_media_limits_v0210.py
"""
import base64
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
SERVER = os.path.join(APP, "server")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))
sys.path.insert(0, SERVER)

from core import ApiError, Core                       # noqa: E402
from services import asset_repair as AR, plugin_capture as PG, web_capture as WC   # noqa: E402

PASS, FAIL = [], []
MB = 1024 * 1024
PNG_BLOB = b"\x89PNG\r\n\x1a\n" + b"\x00" * 92       # 100 字节（合法 PNG 文件头）
MP4_BLOB = b"\x00\x00\x00\x18ftypmp42" + bytes(range(64)) + b"\x00" * 24   # 100 字节（合法 MP4 文件头）


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def _rd(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# 1.1 MB 的合法长文 HTML（> 1 MB 测试上限，< 2 MB 放行上限）
BIG_TEXT = "白底图验收需要统一色温并控制金属高光反射，避免灰边和色偏导致平台退回。" * 11000
BIG_HTML = ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>上限测试页</title></head>"
            "<body><article><h1>上限测试页：长文大页面</h1><p>" + BIG_TEXT + "</p></article></body></html>").encode("utf-8")


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/robots.txt":
            body, ctype = b"User-agent: *\nDisallow:\n", "text/plain; charset=utf-8"
        elif path == "/page.html":
            body, ctype = BIG_HTML, "text/html; charset=utf-8"
        elif path == "/v.mp4":
            body, ctype = MP4_BLOB, "video/mp4"
        elif path == "/s.mp4":
            body, ctype = MP4_BLOB[:60], "video/mp4"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    wc_py = _rd(os.path.join(SERVER, "services", "web_capture.py"))
    ar_py = _rd(os.path.join(SERVER, "services", "asset_repair.py"))
    pg_py = _rd(os.path.join(SERVER, "services", "plugin_capture.py"))
    main_py = _rd(os.path.join(SERVER, "main.py"))

    print("== A 常量与实现（静态契约） ==")
    check("A1 web_capture：MAX_HTML_BYTES = 500 MB、MAX_MEDIA_BYTES = 600 MB；旧值 5 MB / 60 MB 已不存在",
          "MAX_HTML_BYTES = 500 * 1024 * 1024" in wc_py
          and "MAX_MEDIA_BYTES = 600 * 1024 * 1024" in wc_py
          and "MAX_HTML_BYTES = 5 * 1024 * 1024" not in wc_py
          and "MAX_MEDIA_BYTES = 60 * 1024 * 1024" not in wc_py)
    check("A2 未改动项保留：MAX_DOC_BYTES = 20 MB、MAX_MEDIA = 8、MAX_IMAGE_BYTES = 800 MB、MAX_GIF_BYTES = 2000 MB、MAX_IMAGES = 2000",
          "MAX_DOC_BYTES = 20 * 1024 * 1024" in wc_py
          and "MAX_MEDIA = 8" in wc_py
          and "MAX_IMAGE_BYTES = 800 * 1024 * 1024" in wc_py
          and "MAX_GIF_BYTES = 2000 * 1024 * 1024" in wc_py
          and "MAX_IMAGES = 2000" in wc_py)
    check("A3 asset_repair：MAX_BROWSER_ASSETS = 400（原 40）；MAX_BROWSER_BYTES = 4000 MB 不变；超张数报 bad_request 400 且文案取自常量",
          "MAX_BROWSER_ASSETS = 400" in ar_py
          and "MAX_BROWSER_ASSETS = 40\n" not in ar_py
          and "MAX_BROWSER_BYTES = 4000 * 1024 * 1024" in ar_py
          and 'f"单次最多补采 {MAX_BROWSER_ASSETS} 张图片"' in ar_py
          and "if len(assets) > MAX_BROWSER_ASSETS:" in ar_py)
    check("A4 插件页面 HTML 上限 MAX_PLUGIN_HTML_BYTES = 6 MB 未改动（网页端导入才走 500 MB 的 MAX_HTML_BYTES）",
          "MAX_PLUGIN_HTML_BYTES = 6 * 1024 * 1024" in pg_py)
    check("A5 main.py 仅新增测试开关：默认 RuntimeConfig 私网访问关闭，GX_ALLOW_PRIVATE_FETCH=1 才放行（默认生产仍 False）",
          'RuntimeConfig(allow_private_fetch=(os.environ.get("GX_ALLOW_PRIVATE_FETCH") == "1"))' in main_py
          and "RuntimeConfig(allow_private_fetch=(os.environ.get(\"GX_ALLOW_PRIVATE_FETCH\") == \"1\"))" in main_py)
    check("A6 报错文案仍动态取常量：page_too_large 提示 limit // 1024 // 1024 MB、asset_too_large 同；无硬编码 5MB / 60MB 文案",
          'f"内容体积超过 {limit // 1024 // 1024} MB 上限，已停止抓取"' in wc_py
          and 'f"超过 {limit // 1024 // 1024} MB 上限"' in wc_py
          and "超过 5MB" not in wc_py and "超过 60MB" not in wc_py)

    print("== B 常量取值 ==")
    check("B1 运行期常量：HTML 500 MB、媒体 600 MB、补采张数 400、文档 20 MB、单页音视频 8 个、插件 HTML 6 MB、整批 4000 MB",
          WC.MAX_HTML_BYTES == 500 * MB and WC.MAX_MEDIA_BYTES == 600 * MB
          and AR.MAX_BROWSER_ASSETS == 400 and AR.MAX_BROWSER_BYTES == 4000 * MB
          and WC.MAX_DOC_BYTES == 20 * MB and WC.MAX_MEDIA == 8 and PG.MAX_PLUGIN_HTML_BYTES == 6 * MB,
          (WC.MAX_HTML_BYTES, WC.MAX_MEDIA_BYTES, AR.MAX_BROWSER_ASSETS))

    print("== C 行为：小上限 monkeypatch 跑真实下载 / 补采 / HTTP 接口 ==")
    data_dir = tempfile.mkdtemp(prefix="gx_media_limit_")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % port
    old = (WC.MAX_HTML_BYTES, WC.MAX_MEDIA_BYTES, AR.MAX_BROWSER_ASSETS)
    core = None
    try:
        # C1 HTML 超限：MAX_HTML_BYTES 压低到 1 MB，1.1 MB 页面 → page_too_large 413
        WC.MAX_HTML_BYTES = 1 * MB
        try:
            WC.fetch_url(base + "/page.html", allow_private=True, timeout=15)
            check("C1 HTML 超限：MAX_HTML_BYTES 压低为 1 MB 后，1.1 MB 页面 → page_too_large 413", False, "未抛错")
        except ApiError as e:
            check("C1 HTML 超限：MAX_HTML_BYTES 压低为 1 MB 后，1.1 MB 页面 → page_too_large 413（提示 1 MB 上限）",
                  e.code == "page_too_large" and e.status == 413 and "1 MB" in e.message,
                  (e.code, e.status, e.message))

        # C2 HTML 放行：上限抬到 2 MB，同一页面通过
        WC.MAX_HTML_BYTES = 2 * MB
        try:
            pg = WC.fetch_url(base + "/page.html", allow_private=True, timeout=15)
            check("C2 HTML 放行：MAX_HTML_BYTES 调到 2 MB 后同一 1.1 MB 页面抓取成功（raw_bytes≈1.1 MB、kind=html）",
                  pg.kind == "html" and 1 * MB < pg.raw_bytes < 2 * MB and "上限测试页" in (pg.html or ""),
                  (pg.kind, pg.raw_bytes))
        except ApiError as e:
            check("C2 HTML 放行：MAX_HTML_BYTES 调到 2 MB 后同一 1.1 MB 页面抓取成功", False, (e.code, e.message))

        # C3 音视频超限：MAX_MEDIA_BYTES 压低到 64 B，100 字节 mp4 → asset_too_large 413
        WC.MAX_MEDIA_BYTES = 64
        try:
            WC._fetch_asset(base + "/v.mp4", allow_private=True, media=True, timeout=10)
            check("C3 音视频超限：MAX_MEDIA_BYTES 压低为 64 B 后，100 字节 mp4 → asset_too_large 413", False, "未抛错")
        except ApiError as e:
            check("C3 音视频超限：MAX_MEDIA_BYTES 压低为 64 B 后，100 字节 mp4 → asset_too_large 413",
                  e.code == "asset_too_large" and e.status == 413, (e.code, e.status, e.message))

        # C4 音视频放行 + 本地化任务成功
        WC.MAX_MEDIA_BYTES = 128
        try:
            fin, st, ct, raw = WC._fetch_asset(base + "/v.mp4", allow_private=True, media=True, timeout=10)
            job = WC._localize_asset_job("media", base + "/v.mp4", base, allow_private=True)
            check("C4 音视频放行：MAX_MEDIA_BYTES 调到 128 B 后 100 字节 mp4 下载成功；_localize_asset_job 返回 ok=True、ext=mp4、bytes=100",
                  len(raw) == 100 and ct == "video/mp4" and job.get("ok") is True
                  and str(job.get("rel", "")).startswith("附件/assets/") and job.get("rel", "").endswith(".mp4")
                  and job.get("bytes") == 100, (len(raw), ct, job.get("rel"), job.get("bytes")))
        except ApiError as e:
            check("C4 音视频放行：MAX_MEDIA_BYTES 调到 128 B 后 mp4 下载成功", False, (e.code, e.message))

        # C5 显式 max_bytes 仍优先于 MAX_MEDIA_BYTES
        try:
            WC._fetch_asset(base + "/v.mp4", allow_private=True, max_bytes=64, media=True, timeout=10)
            check("C5 显式 max_bytes=64 仍优先于 MAX_MEDIA_BYTES=128 → asset_too_large", False, "未抛错")
        except ApiError as e:
            check("C5 显式 max_bytes=64 仍优先于 MAX_MEDIA_BYTES=128 → asset_too_large 413",
                  e.code == "asset_too_large" and e.status == 413, (e.code, e.status))

        # C6 补采张数：MAX_BROWSER_ASSETS 压低为 2，提交 3 张 → bad_request 400（提示 2 张）
        core = Core(data_dir)
        lib = core.create_library("上限验收库")
        lib_id = lib["library_id"]
        urls = ["https://img.zcool.cn/community/zzmedia%d.png?k=old&t=1" % i for i in range(3)]
        with core.lock:
            it = core.create_item(lib_id, "补采张数上限测试",
                                  "正文段落\n\n" + "\n\n".join("![图%d](%s)" % (i, u) for i, u in enumerate(urls)) + "\n",
                                  "阅读剪藏", "www.zcool.com.cn", [], type="web",
                                  source={"kind": "url", "label": "https://www.zcool.com.cn/work/zzmedia.html",
                                          "url": "https://www.zcool.com.cn/work/zzmedia.html", "site": "www.zcool.com.cn"})
            it_id = it["id"]
        AR.MAX_BROWSER_ASSETS = 2
        try:
            AR.apply_browser_assets(core, it_id, [
                {"url": u, "mime": "image/png", "data_b64": base64.b64encode(PNG_BLOB).decode()} for u in urls])
            check("C6 补采超张数：MAX_BROWSER_ASSETS 压低为 2 后一次提交 3 张 → bad_request 400（提示 单次最多补采 2 张图片）",
                  False, "未抛错")
        except ApiError as e:
            check("C6 补采超张数：MAX_BROWSER_ASSETS 压低为 2 后一次提交 3 张 → bad_request 400（提示 单次最多补采 2 张图片）",
                  e.code == "bad_request" and e.status == 400 and "单次最多补采 2 张图片" in e.message,
                  (e.code, e.status, e.message))

        # C7 补采放行：MAX_BROWSER_ASSETS 调到 3，3 张全部替换
        AR.MAX_BROWSER_ASSETS = 3
        res = AR.apply_browser_assets(core, it_id, [
            {"url": u, "mime": "image/png", "data_b64": base64.b64encode(PNG_BLOB).decode()} for u in urls])
        it_after = core.get_item(it_id)
        check("C7 补采放行：MAX_BROWSER_ASSETS 调到 3 后 3 张全部替换（received=3 / replaced=3 / remaining=0），正文 3 处 附件/assets/*.png",
              res.get("received") == 3 and res.get("replaced") == 3 and res.get("remaining") == 0
              and (it_after.get("body") or "").count("附件/assets/") == 3
              and not (res.get("rejected") or []), res)
    finally:
        srv.shutdown()
        srv.server_close()
        WC.MAX_HTML_BYTES, WC.MAX_MEDIA_BYTES, AR.MAX_BROWSER_ASSETS = old
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data_dir, ignore_errors=True)

    print("== D 浏览器验收 ==")
    res_dir = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.10")
    res_path = os.path.join(res_dir, "验收结果_v0.20.10.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(_rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            pngs = [f for f in os.listdir(res_dir) if f.lower().endswith(".png")]
            check("D1 无头 Chrome 验收结果（验收截图_v0.20.10/验收结果_v0.20.10.json）：≥8 项全过、0 页面异常、≥2 张截图",
                  len(rs) >= 8 and not bad and not (d.get("pageErrors") or []) and len(pngs) >= 2,
                  (len(rs), bad[:3], d.get("pageErrors"), len(pngs)))
            names = [r.get("name", "") for r in rs if r.get("ok")]
            check("D2 验收覆盖：6MB 网页（>原 5MB HTML 上限）、61MB 视频（>原 60MB 媒体上限）、41 张一次补采（>原 40 张）",
                  any(x.startswith("T2 ") for x in names) and any(x.startswith("T3 ") for x in names)
                  and any(x.startswith("T4 ") for x in names) and any(x.startswith("T5 ") for x in names),
                  names[:12])
        except Exception as e:  # noqa: BLE001
            check("D1 无头 Chrome 验收结果可解析", False, str(e))
    else:
        print("SKIP D1/D2 未找到验收结果文件（仅运行静态与行为测试）")

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
