# -*- coding: utf-8 -*-
"""归墟 v0.20.9 · 图片体积上限放宽（普通 800 MB / GIF 2000 MB / 单页 2000 张 / 批次 4000 MB / 预取缓存 8000 MB）。

背景：站酷「旋涌长白」条目 7 张动图 GIF（15–16.68 MB）因 asset_too_large 未本地化。
用户确认数值（原话“为了不错过任意一张图和文件，所以确认写成 2000 MB / 800 MB / 8000 MB、2000 张、4000 MB”）：
  · 普通图片单张 800 MB（web_capture.MAX_IMAGE_BYTES，4 处共用 / 插件同步）
  · 动图 GIF 单张 2000 MB（web_capture.MAX_GIF_BYTES，按 MIME / 扩展名判断）
  · 预取缓存总容量 8000 MB（prefetch_cache.MAX_CACHE_BYTES）
  · 单页图片张数 2000 张（web_capture.MAX_IMAGES / prefetch_cache.MAX_PREFETCH_IMAGES）
  · 浏览器补采整批 4000 MB（asset_repair.MAX_BROWSER_BYTES）
行为测试用 monkeypatch 把上限改小（普通 64B / GIF 128B）后走真实下载器 / 缓存 / 补采逻辑，不联网。

运行：app/.venv/Scripts/python app/tests/test_image_limits_v0209.py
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
from services import asset_repair, prefetch_cache as PC, web_capture as WC   # noqa: E402

PASS, FAIL = [], []
MB = 1024 * 1024
GIF_BLOB = b"GIF89a" + b"\x00" * 94                  # 100 字节（合法 GIF 文件头）
PNG_BLOB = b"\x89PNG\r\n\x1a\n" + b"\x00" * 92       # 100 字节（合法 PNG 文件头）



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (("  -> " + str(extra)[:420]) if (extra and not cond) else ""))


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/pic.gif"):
            body, ctype = GIF_BLOB, "application/octet-stream"      # 扩展名 .gif，响应头不说类型
        elif self.path.startswith("/mime-gif"):
            body, ctype = GIF_BLOB, "image/gif"                     # URL 不含 .gif，响应头是 image/gif
        elif self.path.startswith("/plain.png"):
            body, ctype = PNG_BLOB, "image/png"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _rd(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    wc_py = _rd(os.path.join(SERVER, "services", "web_capture.py"))
    pc_py = _rd(os.path.join(SERVER, "services", "prefetch_cache.py"))
    ar_py = _rd(os.path.join(SERVER, "services", "asset_repair.py"))
    popup_js = _rd(os.path.join(APP, "extension", "popup.js"))
    app_js = _gx_web_js(os.path.join(APP, "web"))

    print("== A 常量与实现（静态契约） ==")
    check("A1 web_capture：MAX_IMAGE_BYTES = 800 MB、MAX_GIF_BYTES = 2000 MB、MAX_IMAGES = 2000（MAX_MEDIA_BYTES 已在 v0.20.10 放宽为 600 MB）",
          "MAX_IMAGE_BYTES = 800 * 1024 * 1024" in wc_py
          and "MAX_GIF_BYTES = 2000 * 1024 * 1024" in wc_py
          and "MAX_IMAGES = 2000" in wc_py
          and "MAX_MEDIA_BYTES = 600 * 1024 * 1024" in wc_py
          and "MAX_IMAGE_BYTES = 8 * 1024 * 1024" not in wc_py)
    check("A2 取值规则 image_limit_for(url, mime)：MIME=image/gif 或地址路径以 .gif 结尾 → MAX_GIF_BYTES；否则 MAX_IMAGE_BYTES",
          "def image_limit_for(url=\"\", mime=\"\"):" in wc_py
          and "if m == \"image/gif\":" in wc_py
          and "path.lower().endswith(\".gif\")" in wc_py
          and "return MAX_GIF_BYTES" in wc_py and "return MAX_IMAGE_BYTES" in wc_py)
    check("A3 _fetch_asset 默认 max_bytes=None：流式累计前按资源类型定 limit（media → MAX_MEDIA_BYTES；图片 → max(image_limit_for(url, ctype), image_limit_for(cur, ctype))），超限报 asset_too_large 413",
          "def _fetch_asset(url, allow_private=False, max_bytes=None, timeout=None, referer=\"\", media=False):" in wc_py
          and "elif media:\n                        limit = MAX_MEDIA_BYTES" in wc_py
          and "limit = max(image_limit_for(url, ctype), image_limit_for(cur, ctype))" in wc_py
          and "if total > limit:" in wc_py
          and "raise ApiError(\"asset_too_large\", f\"超过 {limit // 1024 // 1024} MB 上限\", 413)" in wc_py)
    check("A4 _localize_asset_job：图片下载不传死 max_bytes（走 GIF/普通动态上限），音视频仍传 MAX_MEDIA_BYTES",
          "return _fetch_asset(absu, allow_private=allow_private, referer=base_url)" in wc_py
          and "max_bytes=MAX_MEDIA_BYTES, timeout=MEDIA_TIMEOUT" in wc_py)
    check("A5 prefetch_cache：MAX_CACHE_BYTES = 8000 MB、MAX_PREFETCH_IMAGES = 2000；put_bytes 用 wc.image_limit_for(url, ctype)；_default_fetcher 不再传死 wc.MAX_IMAGE_BYTES",
          "MAX_CACHE_BYTES = 8000 * 1024 * 1024" in pc_py
          and "MAX_PREFETCH_IMAGES = 2000" in pc_py
          and "if len(raw) > wc.image_limit_for(url, ctype):" in pc_py
          and "max_bytes=wc.MAX_IMAGE_BYTES" not in pc_py
          and "MAX_CACHE_BYTES = 500 * 1024 * 1024" not in pc_py)
    check("A6 asset_repair：MAX_BROWSER_BYTES = 4000 MB；apply_browser_assets 按 GIF/普通选上限（ctype=image/gif → MAX_GIF_BYTES，否则 wc.image_limit_for），整批超过仍拒 batch_too_large",
          "MAX_BROWSER_BYTES = 4000 * 1024 * 1024" in ar_py
          and "limit = wc.MAX_GIF_BYTES if ctype == \"image/gif\" else wc.image_limit_for(url, mime)" in ar_py
          and "if not raw or len(raw) > limit:" in ar_py
          and "if total_bytes > MAX_BROWSER_BYTES:" in ar_py
          and "reason\": \"batch_too_large\"" in ar_py
          and "len(raw) > wc.MAX_IMAGE_BYTES" not in ar_py)
    check("A7 插件 popup.js 补采上限同步：GIF 2000 MB / 普通 800 MB（按响应 MIME 或地址 .gif 判断），不再硬编码 8 MB",
          "const isGif = mime === 'image/gif' || /\\.gif(?:$|[?#])/i.test(target);" in popup_js
          and "const limit = isGif ? 2000 * 1024 * 1024 : 800 * 1024 * 1024;" in popup_js
          and "8 * 1024 * 1024" not in popup_js)
    check("A8 网页端提示文案同步：采集弹窗 / 图片模块默认说明改为「单页最多本地化 2000 张图片」，无残留 200 张",
          "单页最多本地化 2000 张图片、8 个视频 / 音频" in app_js
          and "单页最多本地化 2000 张图片，失败保留原链接" in app_js
          and "单页最多本地化 200 张图片" not in app_js)

    print("== B image_limit_for 取值 ==")
    check("B1 .gif 地址（带签名查询串 / 大写扩展名）→ 2000 MB；image/gif MIME → 2000 MB；普通地址/MIME → 800 MB",
          WC.image_limit_for("https://img.zcool.cn/community/a.gif?k=1&t=2") == 2000 * MB
          and WC.image_limit_for("https://img.zcool.cn/community/A.GIF") == 2000 * MB
          and WC.image_limit_for("https://img.zcool.cn/community/a.png", "image/gif") == 2000 * MB
          and WC.image_limit_for("https://img.zcool.cn/community/a.png?x=1", "image/png") == 800 * MB
          and WC.image_limit_for("https://img.zcool.cn/community/a.webp") == 800 * MB
          and WC.image_limit_for("", "") == 800 * MB)

    print("== C 行为：小上限 monkeypatch 跑真实下载 / 缓存 / 补采 ==")
    data_dir = tempfile.mkdtemp(prefix="gx_img_limit_")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % port
    old_lim = (WC.MAX_IMAGE_BYTES, WC.MAX_GIF_BYTES, getattr(asset_repair, "MAX_BROWSER_BYTES", None))
    core = None
    try:
        WC.MAX_IMAGE_BYTES, WC.MAX_GIF_BYTES = 64, 128
        # C1 下载器：扩展名 .gif（响应头 octet-stream）→ 走 GIF 上限 128，100 字节通过
        ok1 = False
        try:
            _f, _s, _c, raw = WC._fetch_asset(base + "/pic.gif?sign=abc", allow_private=True, timeout=5)
            ok1 = len(raw) == 100
        except Exception as e:  # noqa: BLE001
            ok1 = False
            print("  C1 err:", e)
        # C2 响应头 image/gif（URL 不含 .gif）→ 走 GIF 上限 128，100 字节通过
        ok2 = False
        try:
            _f, _s, _c, raw = WC._fetch_asset(base + "/mime-gif", allow_private=True, timeout=5)
            ok2 = len(raw) == 100
        except Exception as e:  # noqa: BLE001
            ok2 = False
            print("  C2 err:", e)
        # C3 普通 PNG 100 字节 > 普通上限 64 → asset_too_large
        c3 = None
        try:
            WC._fetch_asset(base + "/plain.png", allow_private=True, timeout=5)
        except ApiError as e:
            c3 = e
        # C4 显式传 max_bytes=64 仍优先（旧调用方式不被放宽）
        c4 = None
        try:
            WC._fetch_asset(base + "/pic.gif", allow_private=True, max_bytes=64, timeout=5)
        except ApiError as e:
            c4 = e
        check("C1 下载器：URL 扩展名 .gif（带查询串、响应头 octet-stream）按 GIF 上限放行 100 字节（普通上限 64 会拒）", ok1)
        check("C2 下载器：响应 MIME=image/gif（URL 无 .gif）按 GIF 上限放行 100 字节", ok2)
        check("C3 下载器：普通 PNG（image/png）100 字节仍受普通上限 64 约束 → asset_too_large",
              c3 is not None and getattr(c3, "code", "") == "asset_too_large", c3 and str(c3))
        check("C4 下载器：显式 max_bytes 参数优先（max_bytes=64 时 GIF 100 字节同样被拒）",
              c4 is not None and getattr(c4, "code", "") == "asset_too_large", c4 and str(c4))

        core = Core(os.path.join(data_dir, "data"))
        lib_id = core.create_library("上限测试库")["library_id"]
        core.switch_library(lib_id)

        # C5 预取缓存 put_bytes：GIF 100 字节可写、普通 PNG 100 字节写入被拒
        ent_gif = PC.put_bytes(core, "https://img.zcool.cn/community/zzlimit.gif?k=new&t=2", GIF_BLOB, "image/gif")
        ent_png = PC.put_bytes(core, "https://img.zcool.cn/community/zzlimit.png?k=new&t=2", PNG_BLOB, "image/png")
        ent_gif_mime = PC.put_bytes(core, "https://img.zcool.cn/community/noext", GIF_BLOB, "image/gif")
        check("C5 预取缓存 put_bytes：GIF（image/gif）100 字节写入成功；普通 PNG 100 字节超普通上限 64 返回 None；无扩展名 URL 靠 MIME 判定 GIF 可写",
              bool(ent_gif) and ent_png is None and bool(ent_gif_mime),
              (bool(ent_gif), ent_png, bool(ent_gif_mime)))
        check("C6 预取缓存默认值：prefetch_settings 未写设置文件时 max_mb=8000、max_images=2000（与常量一致）",
              PC.prefetch_settings(core).get("max_mb") == 8000
              and PC.prefetch_settings(core).get("max_images") == 2000,
              PC.prefetch_settings(core))

        # C7 浏览器补采：GIF 100 字节（mime image/gif）通过 128 上限并替换正文；普通 PNG 100 字节被拒 empty_or_too_large
        old_url = "https://img.zcool.cn/community/zzlimit.gif?x-oss-process=image/resize&k=old&t=1"
        fresh_url = "https://img.zcool.cn/community/zzlimit.gif?x-oss-process=image/resize&k=new&t=2"
        with core.lock:
            it = core.create_item(lib_id, "GIF 补采上限测试", "正文段落\n\n![动图](%s)\n" % old_url,
                                  "阅读剪藏", "www.zcool.com.cn", [], type="web",
                                  source={"kind": "url", "label": "https://www.zcool.com.cn/work/zzlimit.html",
                                          "url": "https://www.zcool.com.cn/work/zzlimit.html", "site": "www.zcool.com.cn"})
            it_id = it["id"]
        res = asset_repair.apply_browser_assets(core, it_id, [
            {"url": fresh_url, "mime": "image/gif", "data_b64": base64.b64encode(GIF_BLOB).decode()},
        ])
        it_after = core.get_item(it_id)
        check("C7 补采：GIF 100 字节 > 普通上限 64，但按 GIF 上限 128 通过并落盘替换正文、剩余外链 0",
              res.get("replaced") == 1 and res.get("remaining") == 0 and res.get("received") == 1
              and "附件/assets/" in (it_after.get("body") or "")
              and not (res.get("rejected") or []),
              (res, (it_after.get("body") or "")[:120]))

        png_old = "https://img.zcool.cn/community/zzlimitpng.png?k=old&t=1"
        png_new = "https://img.zcool.cn/community/zzlimitpng.png?k=new&t=2"
        with core.lock:
            it2 = core.create_item(lib_id, "PNG 补采上限测试", "正文段落\n\n![普通图](%s)\n" % png_old,
                                   "阅读剪藏", "www.zcool.com.cn", [], type="web",
                                   source={"kind": "url", "label": "https://www.zcool.com.cn/work/zzlimit2.html",
                                           "url": "https://www.zcool.com.cn/work/zzlimit2.html", "site": "www.zcool.com.cn"})
            it2_id = it2["id"]
        res2 = asset_repair.apply_browser_assets(core, it2_id, [
            {"url": png_new, "mime": "image/png", "data_b64": base64.b64encode(PNG_BLOB).decode()},
        ])
        check("C8 补采：普通 PNG 100 字节仍受普通上限 64 约束 → 被拒 empty_or_too_large，正文保持外链",
              res2.get("replaced") == 0 and res2.get("remaining") == 1
              and any(x.get("reason") == "empty_or_too_large" for x in (res2.get("rejected") or []))
              and png_old in (core.get_item(it2_id).get("body") or ""),
              res2)

        # C9 整批上限：MAX_BROWSER_BYTES 仍是硬闸（monkeypatch 成 150 字节，两张 GIF 各 100 字节 → 第二张 batch_too_large）
        g1_old = "https://img.zcool.cn/community/zzbatch1.gif?k=old&t=1"
        g2_old = "https://img.zcool.cn/community/zzbatch2.gif?k=old&t=1"
        g1_new = "https://img.zcool.cn/community/zzbatch1.gif?k=new&t=2"
        g2_new = "https://img.zcool.cn/community/zzbatch2.gif?k=new&t=2"
        with core.lock:
            it3 = core.create_item(lib_id, "整批上限测试", "正文\n\n![图一](%s)\n\n![图二](%s)\n" % (g1_old, g2_old),
                                   "阅读剪藏", "www.zcool.com.cn", [], type="web",
                                   source={"kind": "url", "label": "https://www.zcool.com.cn/work/zzbatch.html",
                                           "url": "https://www.zcool.com.cn/work/zzbatch.html", "site": "www.zcool.com.cn"})
            it3_id = it3["id"]
        asset_repair.MAX_BROWSER_BYTES = 150
        res3 = asset_repair.apply_browser_assets(core, it3_id, [
            {"url": g1_new, "mime": "image/gif", "data_b64": base64.b64encode(GIF_BLOB).decode()},
            {"url": g2_new, "mime": "image/gif", "data_b64": base64.b64encode(GIF_BLOB).decode()},
        ])
        check("C9 补采整批上限仍是硬闸：MAX_BROWSER_BYTES 改小为 150 后，两张 100 字节 GIF 只收第一张，第二张 batch_too_large、剩余外链 1",
              res3.get("replaced") == 1 and res3.get("remaining") == 1
              and any(x.get("reason") == "batch_too_large" for x in (res3.get("rejected") or [])),
              res3)
    finally:
        srv.shutdown()
        srv.server_close()
        WC.MAX_IMAGE_BYTES, WC.MAX_GIF_BYTES = old_lim[0], old_lim[1]
        if old_lim[2] is not None:
            asset_repair.MAX_BROWSER_BYTES = old_lim[2]
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data_dir, ignore_errors=True)

    print("== D 浏览器验收 ==")
    res_dir = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.9")
    res_path = os.path.join(res_dir, "验收结果_v0.20.9.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(_rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            pngs = [f for f in os.listdir(res_dir) if f.lower().endswith(".png")]
            check("D1 无头 Chrome 验收结果（验收截图_v0.20.9/验收结果_v0.20.9.json）：≥6 项全过、0 页面异常、≥2 张截图",
                  len(rs) >= 6 and not bad and not (d.get("pageErrors") or []) and len(pngs) >= 2,
                  (len(rs), bad[:3], d.get("pageErrors"), len(pngs)))
            names = [r.get("name", "") for r in rs if r.get("ok")]
            check("D2 验收覆盖：真实服务常量化上限（800/2000/8000/2000/4000）、>8MB GIF 真实采集入库（offline_ready）、采集弹窗提示 2000 张",
                  any(x.startswith("T1 ") for x in names) and any(x.startswith("T2 ") for x in names)
                  and any(x.startswith("T3 ") for x in names) and any(x.startswith("T4 ") for x in names),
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
