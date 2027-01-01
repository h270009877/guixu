# -*- coding: utf-8 -*-
"""静态发布产物优化：源码兼容、指纹缓存、br/gzip 协商、降级路径。

运行：app/.venv/Scripts/python app/tests/test_static_delivery_opt_20261230.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402
from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from static_delivery import StaticDelivery, _pick_encoding  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(detail)))


def raw_get(client, url, headers):
    with client.stream("GET", url, headers=headers) as r:
        return r.status_code, dict(r.headers), b"".join(r.iter_raw())


def main():
    dist = os.path.join(WEB, "dist")
    manifest = json.load(open(os.path.join(dist, "assets.json"), encoding="utf-8"))
    assets = manifest["assets"]
    html_src = open(os.path.join(WEB, "index.html"), "rb").read()
    check("A1 可读 index.html 未被发布构建改写", b"/dist/" not in html_src and b'/app.js?v=' in html_src)
    check("A2 构建清单含 32 个指纹资源（含动态 vendor JS，v0.30.0 新增 assist.css/js）与优化 HTML",
          len(assets) == 32 and "app.js" in assets and "app.css" in assets
          and "vendor/simple-mind-map/simpleMindMap.esm.min.js" in assets and manifest["html"]["output"])
    digest_ok = all(hashlib.sha256(open(os.path.join(dist, e["output"]), "rb").read()).hexdigest() == e["sha256"]
                    for e in assets.values())
    digest_ok = digest_ok and hashlib.sha256(open(os.path.join(dist, manifest["html"]["output"]), "rb").read()).hexdigest() == manifest["html"]["sha256"]
    check("A3 每个产物 SHA256 与清单一致", digest_ok)
    js = assets["app.js"]
    css = assets["app.css"]
    vendor = assets["vendor/simple-mind-map/simpleMindMap.esm.min.js"]
    _js_src = os.path.getsize(os.path.join(WEB, "app.js")) + sum(
        os.path.getsize(os.path.join(WEB, "modules", _f)) for _f in os.listdir(os.path.join(WEB, "modules"))
        if _f.endswith(".js")) if os.path.isdir(os.path.join(WEB, "modules")) else os.path.getsize(os.path.join(WEB, "app.js"))
    check("A4 JS/CSS 可读源码保留且产物明显更小（app.js 源码 = app.js + modules/*.js）",
          _js_src > js["output_bytes"]
          and os.path.getsize(os.path.join(WEB, "app.css")) > css["output_bytes"])
    check("A5 br 与 gzip 双格式均存在且小于原始字节",
          all(e["br_bytes"] < e["source_bytes"] and e["gzip_bytes"] < e["source_bytes"] for e in (js, css, vendor))
          and os.path.getsize(os.path.join(dist, js["output"] + ".br")) == js["br_bytes"]
          and os.path.getsize(os.path.join(dist, js["output"] + ".gz")) == js["gzip_bytes"])
    om = open(os.path.join(dist, assets["office-mind.js"]["output"]), encoding="utf-8").read()
    check("A6 office-mind 动态 import 指向指纹 vendor URL", vendor["url"] in om and "/vendor/simple-mind-map/simpleMindMap.esm.min.js\"" not in om)
    # newline="" 保留原样换行：Windows 检出（CRLF）时构建产物也是 CRLF，要与 HTTP 响应文本逐字比较
    opt_html = open(os.path.join(dist, manifest["html"]["output"]), encoding="utf-8", newline="").read()
    linked = [e for k, e in assets.items() if k != "vendor/simple-mind-map/simpleMindMap.esm.min.js"]
    check("A7 优化 HTML 引用全部为 /dist 指纹 URL", opt_html.count("/dist/") == len(linked) and all(e["url"] in opt_html for e in linked))
    check("A8 序列压缩质量参数 q 选择", _pick_encoding("br;q=0.2, gzip;q=0.9") == "gzip"
          and _pick_encoding("br;q=0, gzip") == "gzip" and _pick_encoding("gzip;q=0, br;q=0") == "identity"
          and _pick_encoding("gzip, br") == "br" and _pick_encoding("*") == "br")

    data = tempfile.mkdtemp(prefix="gx_staticopt_")
    try:
        core = Core(data)
        app = create_app(core, RuntimeConfig())
        client = TestClient(app, base_url="http://127.0.0.1")
        check("B0 应用加载到构建清单", len(app.state.static_delivery.assets) == 32 and app.state.static_delivery.html)
        r = client.get("/")
        check("B1 旧式客户端仍取原始 index 与 no-store", r.status_code == 200 and r.content == html_src
              and r.headers.get("cache-control") == "no-store" and "content-encoding" not in r.headers)
        for name, entry in (("app.js", js), ("app.css", css)):
            r = client.get("/" + name + "?v=old")
            check("B2 旧式客户端仍取原始未压缩 %s" % name,
                  r.status_code == 200 and r.content == open(os.path.join(WEB, name), "rb").read()
                  and r.headers.get("cache-control") == "no-store" and "content-encoding" not in r.headers)
        r = client.get("/logo.png", headers={"sec-fetch-dest": "image", "accept-encoding": "br"})
        check("B3 未映射的普通资源走原逻辑", r.status_code == 200 and r.headers.get("cache-control") == "no-store")
        r = client.get("/not-exist.js", headers={"sec-fetch-dest": "script"})
        check("B4 不存在资源仍 404 且为原错误格式", r.status_code == 404 and r.json()["error"]["code"] == "not_found")

        h = {"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "accept-encoding": "gzip"}
        r = client.get("/", headers=h)
        check("C1 浏览器导航取压缩的指纹 HTML（no-store）", r.status_code == 200 and r.text == opt_html
              and r.headers.get("content-encoding") == "gzip" and r.headers.get("cache-control") == "no-store"
              and r.headers.get("content-type", "").startswith("text/html"))
        check("C2 安全头保留", r.headers.get("x-content-type-options") == "nosniff" and "default-src 'self'" in r.headers.get("content-security-policy", ""))

        h = {"sec-fetch-dest": "script", "sec-fetch-mode": "no-cors", "accept-encoding": "gzip"}
        r = client.get("/app.js?v=0.30.0", headers=h)
        out = open(os.path.join(dist, js["output"]), "rb").read()
        check("D1 浏览器脚本请求：br 不可用时取 gzip 并校验解压内容", r.status_code == 200
              and r.headers.get("content-encoding") == "gzip" and r.content == out
              and r.headers.get("cache-control") == "public, max-age=0, must-revalidate"
              and "Sec-Fetch-Dest" in r.headers.get("vary", ""))
        etag = r.headers.get("etag", "")
        r304 = client.get("/app.js?v=0.30.0", headers={**h, "if-none-match": etag})
        check("D2 条件请求返 304 且无正文", r304.status_code == 304 and not r304.content and r304.headers.get("etag") == etag)
        r_id = client.get("/app.js", headers={"sec-fetch-dest": "script", "accept-encoding": "identity"})
        check("D3 不接受压缩时返回 minified identity", r_id.status_code == 200 and r_id.content == out
              and "content-encoding" not in r_id.headers and r_id.headers.get("etag") != etag)
        hbr = {"sec-fetch-dest": "style", "sec-fetch-mode": "no-cors", "accept-encoding": "br, gzip;q=0.8"}
        code, headers, raw = raw_get(client, "/app.css?v=0.30.0", hbr)
        check("D4 接受 br 时返回真实 br 侧文件", code == 200 and headers.get("content-encoding") == "br"
              and raw == open(os.path.join(dist, css["output"] + ".br"), "rb").read()
              and int(headers.get("content-length", "-1")) == css["br_bytes"])
        check("D5 br/gzip 使用不同强 ETag", headers.get("etag", "") != etag and "-br" in headers.get("etag", ""))
        r = client.get("/app.css?v=0.30.0", headers={"sec-fetch-dest": "style", "accept-encoding": "br;q=0,gzip;q=0"})
        check("D6 q=0 拒绝压缩时降级 identity", r.status_code == 200 and "content-encoding" not in r.headers
              and r.content == open(os.path.join(dist, css["output"]), "rb").read())

        r = client.get(js["url"])
        check("E1 指纹 URL 任意客户端取 gzip 且一年 immutable", r.status_code == 200 and r.content == out
              and r.headers.get("content-encoding") == "gzip"
              and r.headers.get("cache-control") == "public, max-age=31536000, immutable"
              and r.headers.get("vary") == "Accept-Encoding")
        r = client.get(css["url"], headers={"accept-encoding": "identity"})
        check("E2 指纹 URL identity 直接返回 minified 文件", r.status_code == 200 and r.headers.get("cache-control") == "public, max-age=31536000, immutable"
              and r.content == open(os.path.join(dist, css["output"]), "rb").read())
        r = client.get(manifest["html"]["url"], headers={"accept-encoding": "gzip"})
        check("E3 指纹 HTML 可直接取用", r.status_code == 200 and r.text == opt_html)

        check("F1 缺失 dist 清单时自然禁用", len(StaticDelivery(tempfile.mkdtemp(prefix="gx_nodist_")).assets) == 0)
        with tempfile.TemporaryDirectory(prefix="gx_baddist_") as td:
            os.makedirs(os.path.join(td, "dist"))
            open(os.path.join(td, "dist", "assets.json"), "w").write("{bad")
            check("F2 损坏清单不抛异常且回退", len(StaticDelivery(td).assets) == 0)
            json.dump({"schema": 1, "assets": {"x.js": {"output": "../secret.js", "sha256": "aa", "url": "/dist/x"}}},
                      open(os.path.join(td, "dist", "assets.json"), "w"))
            check("F3 清单越界 output 被拒绝", len(StaticDelivery(td).assets) == 0)
        empty_web = tempfile.mkdtemp(prefix="gx_emptyweb_")
        empty_data = tempfile.mkdtemp(prefix="gx_staticopt2_")
        cfg_no = RuntimeConfig(web_dir=empty_web)
        try:
            r = TestClient(create_app(Core(empty_data), cfg_no), base_url="http://127.0.0.1").get("/")
            check("F4 未构建环境照常运行（/ 仍 404 原逻辑，无启动异常）", r.status_code == 404)
        finally:
            shutil.rmtree(empty_web, ignore_errors=True)
            shutil.rmtree(empty_data, ignore_errors=True)
    finally:
        shutil.rmtree(data, ignore_errors=True)
    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
