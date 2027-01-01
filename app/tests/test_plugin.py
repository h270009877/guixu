# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 浏览器采集插件（配对令牌 / 预检 / 渲染后 HTML 采集 / 文档直采 / 规则管理）自动化测试。

不联网：本机起夹具站点（127.0.0.1 随机端口）+ TestClient。覆盖：
  · 版本与前端/插件静态断言（v0.9.0、MV3 最小权限、配对区 / 规则管理区、R2 显式开关）
  · 配对码（6 位 / 5 分钟 / 一次有效 / 错 5 次作废 / 过期 / 重新生成覆盖旧码）
  · 设备令牌（只存 sha256、X-Guixu-Token / Bearer、撤销后 401、设备列表不含摘要）
  · Origin 守卫（扩展 Origin 仅放行插件接口；其它跨站与扩展写其它接口 403）
  · 预检（模块清单 + 规则命中 + 库 / 总开关闸门 + 重复提示；只读不联网）
  · 结构指纹 v2（仅 main 默认采用模块骨架；页头 / 页脚 / 评论 / 正文文字变化不影响；主体结构变化才变）
  · 采集（按 module_ids / 省略时按规则 adopted 或默认 keep / 保存与覆盖规则 / 使用计数 /
         重复 skip 与 new / 模块不匹配 409 / 总开关关闭 403 且不自动开启 / 敏感库 403 /
         快照与抓取信息.json 字段 / 不重新访问目标网页）
  · 文档直采（.txt 复用静态抓取 / 闸门 / 重复）
  · 规则管理（/plugin/rules 列表 / 改名 / 启停 / 删除；/sniff/rules 静默管理；旧版 key_version=1 不命中）
  · 日志动作（plugin_pair_code / plugin_pair / plugin_revoke / plugin_capture / sniff_rule_update / sniff_rule_delete）

运行：app/.venv/Scripts/python.exe app/tests/test_plugin.py
"""
import hashlib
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
APP = os.path.normpath(os.path.join(HERE, ".."))
EXT = os.path.join(APP, "extension")
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from app import create_app                             # noqa: E402
from config import RuntimeConfig, SERVER_VERSION, APP_VERSION       # noqa: E402
from core import Core, ApiError                        # noqa: E402
from services import page_modules, plugin_auth, plugin_capture, sniff_rules   # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []
EX_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
EX_ORIGIN2 = "chrome-extension://ponmlkjihgfedcbaponmlkjihgfedcba"


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:400]) if (extra and not cond) else ""))


DOCPAGE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>插件采集测试文章：__TAG__</title>
<meta name="description" content="用于浏览器插件测试的文章">
<meta name="author" content="归墟测试员">
<meta property="og:site_name" content="归墟插件测试站">
</head><body>
<header><a href="/">首页</a>
  <nav><a href="/products">产品中心</a><a href="/docs">文档</a><a href="/about">关于我们</a></nav>
</header>
<main><article>
<h1>插件采集测试文章：__TAG__</h1>
<p>第一段正文：甲版内容位于首段，这段文字只存在于正文段落中，用于验证按勾选模块抽取时能被完整取出并写入 Markdown 正文。</p>
<p>第二段正文：继续补充足够长度的说明文字，确保只勾选标题与正文段落时也能达到最少内容字数门槛而不会触发抽取失败。</p>
<figure><img src="/img/a.png" alt="样张图"><figcaption>样张图注</figcaption></figure>
<h2>一、小节标题</h2>
<p>第三段正文：属于小节内的正文内容，同样应该随勾选的正文模块一起被抽取，供后续检索与总结使用。</p>
<pre># Markdown 内容块\n\n这是 **Markdown** 语法块 UNIQUE_MD_SRC，包含 [链接](https://example.com/md)。</pre>
<a href="/manual.pdf">下载验收手册 PDF</a>
<iframe src="/extra.md"></iframe>
<table><tr><th>组别</th><th>结果</th></tr><tr><td>甲</td><td>通过</td></tr></table>
</article></main>
<section class="comments"><h3>评论 3</h3><p>UNIQUE_COMMENT 评论区内容不应出现在只勾选正文的抓取结果中。</p></section>
<footer><a href="/about">关于</a> UNIQUE_FOOTER 版权所有 © 归墟插件测试站</footer>
</body></html>"""

OTHER_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>另一种结构的页面</title></head>
<body><main><p>这里是另一个结构完全不同的页面正文，用于验证没有规则时按默认模块采集，并且结构指纹不同不会命中已有的站点规则，内容长度足够通过抽取门槛要求。</p></main></body></html>"""

EXTRA_MD = "# 嵌入的 Markdown 附件\n\nUNIQUE_ATTACH_MD 这是通过 iframe 嵌入的 Markdown 文档内容。\n"
MANUAL_TXT = "浏览器插件文档直采测试\n这是文本文件内容，由本机归墟下载并直接入库，验证文档直采路径与网页采集共用出站闸门与日志。\n"

REQ_LOCK = threading.Lock()
REQUESTS = []


def docpage(tag):
    return DOCPAGE_HTML.replace("__TAG__", tag)


class Handler(BaseHTTPRequestHandler):
    server_version = "GuixuPluginFixture/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="text/html; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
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
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8")
        if p == "/article":
            return self._send(200, docpage("甲版"))
        if p == "/article2":
            return self._send(200, docpage("乙版"))
        if p == "/other":
            return self._send(200, OTHER_HTML)
        if p == "/doc/manual.txt":
            return self._send(200, MANUAL_TXT, "text/plain; charset=utf-8")
        if p == "/extra.md":
            return self._send(200, EXTRA_MD, "text/markdown; charset=utf-8")
        if p == "/manual.pdf":
            return self._send(200, b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")
        if p == "/img/a.png":
            return self._send(200, b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")
        return self._send(404, "not found")


def req_hits(prefix, since=0):
    with REQ_LOCK:
        return [r for r in REQUESTS[since:] if r[0].startswith(prefix)]


def get_logs(c):
    return c.get("/api/v1/logs?limit=200").json().get("logs") or []


def latest_log(c, action):
    return next((x for x in get_logs(c) if x.get("action") == action), None)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    data = tempfile.mkdtemp(prefix="gx_plugin_test_")
    core = None
    try:
        core = Core(data)
        std_id = core.create_library("插件测试库")["library_id"]
        sens_id = core.create_library("插件敏感库", mode="sensitive")["library_id"]
        core.switch_library(std_id)
        app = create_app(core, RuntimeConfig(allow_private_fetch=True))
        c = TestClient(app, base_url="http://127.0.0.1")

        def h(token=None, origin=EX_ORIGIN, extra=None):
            d = {}
            if origin:
                d["Origin"] = origin
            if token:
                d["X-Guixu-Token"] = token
            if extra:
                d.update(extra)
            return d

        # ---------- 0) 版本 / 前端 / 插件静态断言 ----------
        hh = c.get("/api/v1/health").json()
        check("health 版本取 config.APP_VERSION 且 SERVER_VERSION Guixu/<版本>",
              hh.get("version") == APP_VERSION and SERVER_VERSION == "Guixu/" + APP_VERSION, (hh.get("version"), SERVER_VERSION))
        idx_html = c.get("/").text
        app_js = _web_js()
        app_css = open(os.path.join(APP, "web", "app.css"), encoding="utf-8").read()
        check("首页版本 v0.20.0", "v0.20.0" in idx_html and "v0.8.0" not in idx_html, idx_html[:160])
        check("app.js 含插件配对 / 设备撤销 / 规则管理入口",
              all(k in app_js for k in ('id="pairGen"', 'id="pairOut"', 'id="devList"', 'id="ruleMgr"',
                                        "/plugin/pair-code", "/plugin/devices", "/plugin/devices/",
                                        "/sniff/rules", "data-ract", "pairCodeVal", "ruleEditIn",
                                        "sniff_rule_update", "sniff_rule_delete", "plugin_pair_code",
                                        "plugin_pair", "plugin_revoke", "plugin_capture")), "")
        i0 = app_js.find("const ensureOutbound = async (msg) => {")
        i1 = app_js.find("const runCapture", i0) if i0 >= 0 else -1
        seg = app_js[i0:i1] if (i0 >= 0 and i1 > i0) else ""
        check("R2：ensureOutbound 不再隐式开启总开关（只提示并返回 false）",
              i0 > 0 and i1 > i0 and "/settings" not in seg and "PATCH" not in seg and "return false;" in seg, seg[:300])
        check("R2：提示框内提供显式「开启出站网络请求」按钮（只开开关不自动抓取）",
              'id="impGateOn"' in app_js and "开启出站网络请求" in app_js
              and "只开启开关，不会自动开始抓取" in app_js, "")
        check("app.css 含 v0.9 插件 / 规则管理样式",
              all(k in app_css for k in (".pair-code", ".plug-dev", ".rule-row", ".rule-meta", ".rule-edit-in")), "")

        ext_files = ["manifest.json", "popup.html", "popup.css", "popup.js", "background.js", "auto_learn.js",
                     "icons/icon16.png", "icons/icon32.png", "icons/icon48.png", "icons/icon128.png"]
        check("插件目录文件齐全（含 4 个图标）",
              all(os.path.isfile(os.path.join(EXT, f)) for f in ext_files),
              [f for f in ext_files if not os.path.isfile(os.path.join(EXT, f))])
        man = json.load(open(os.path.join(EXT, "manifest.json"), encoding="utf-8"))
        pop_js = open(os.path.join(EXT, "popup.js"), encoding="utf-8").read()
        pop_html = open(os.path.join(EXT, "popup.html"), encoding="utf-8").read()
        pop_css = open(os.path.join(EXT, "popup.css"), encoding="utf-8").read()
        bg_js = open(os.path.join(EXT, "background.js"), encoding="utf-8").read()
        auto_js = open(os.path.join(EXT, "auto_learn.js"), encoding="utf-8").read()
        check("manifest 为 MV3 且只申请 activeTab / scripting / storage",
              man.get("manifest_version") == 3 and sorted(man.get("permissions") or []) == ["activeTab", "scripting", "storage"], man.get("permissions"))
        check("manifest host_permissions 仅本机 127.0.0.1 / localhost",
              sorted(man.get("host_permissions") or []) == ["http://127.0.0.1/*", "http://localhost/*"], man.get("host_permissions"))
        check("manifest 入口：default_popup / service_worker / icons / 版本 1.1.0",
              man.get("action", {}).get("default_popup") == "popup.html"
              and man.get("background", {}).get("service_worker") == "background.js"
              and set((man.get("icons") or {}).keys()) == {"16", "32", "48", "128"}
              and man.get("version") == "1.1.0", man)
        check("manifest 未申请 cookies / tabs / webRequest / 远程 host",
              not any(p in (man.get("permissions") or []) for p in ("cookies", "tabs", "webRequest", "history", "bookmarks"))
              and all("127.0.0.1" in h or "localhost" in h for h in (man.get("host_permissions") or [])), man.get("permissions"))
        check("popup 只与本机 /api/v1/plugin 通信且带设备令牌头",
              "/api/v1/plugin" in pop_js and "X-Guixu-Token" in pop_js and "chrome.scripting.executeScript" in pop_js
              and "outerHTML" in pop_js, "")
        check("popup 不会自行修改设置 / 开启总开关（不调用 /settings，不改 outbound_enabled）",
              "/settings" not in pop_js and "outbound_enabled:" not in pop_js and "'/pair-code'" not in pop_js
              and pop_js.count("method: 'PATCH'") == 2 and pop_js.count("gxApi('/rules/'") >= 2, "")
        check("popup 视图齐全（配对 / 闸门 / 命中 / 勾选 / 进度 / 回执 / 重复 / 规则 / 文档 / 错误）",
              all(k in pop_js for k in ("function pairHtml", "function gateHtml", "function hitHtml", "function modulesHtml",
                                        "function doneHtml", "function duplicateHtml", "function rulesHtml",
                                        "function docHtml", "function errorHtml")), "")
        check("popup.html 无内联脚本 / 外链脚本（仅 popup.js）与样式",
              'src="popup.js"' in pop_html and "http://" not in pop_html and "https://" not in pop_html
              and "<script>" not in pop_html and "popup.css" in pop_html, pop_html[:200])
        cs = (man.get("content_scripts") or [{}])[0]
        check("manifest v1.1.0：自动学习内容脚本匹配 http/https 主文档（document_idle）",
              cs.get("matches") == ["http://*/*", "https://*/*"] and cs.get("js") == ["auto_learn.js"]
              and cs.get("run_at") == "document_idle" and cs.get("all_frames") is False, cs)
        check("自动学习内容脚本：读取 DOM → 后台消息，仅本机学习、不调用采集接口",
              "document.documentElement.outerHTML" in auto_js and "gx-auto-learn" in auto_js
              and "chrome.runtime.sendMessage" in auto_js and "visibilitychange" in auto_js
              and "setInterval" in auto_js and "/capture" not in auto_js, "")
        check("background v1.1.0：保留徽标消息，新增仅本机令牌代理的 auto-learn",
              "gx-badge" in bg_js and "setBadgeText" in bg_js and "onUpdated" in bg_js
              and "gx-auto-learn" in bg_js and "/api/v1/plugin/auto-learn" in bg_js
              and "X-Guixu-Token" in bg_js and "'/api/v1/plugin/capture'" not in bg_js
              and "['127.0.0.1', 'localhost']" in bg_js, "")
        check("popup v1.1.0：页脚提供自动学习开关、持久化 gx_auto_learn，规则行标记自动学习来源",
              "gx_auto_learn" in pop_js and "autoLearnToggle" in pop_js and "S.autoLearn" in pop_js
              and "自动学习" in pop_js and "手动保存" in pop_js and ".al-toggle" in pop_css, "")
        check("popup：非归墟服务 404 给出专用恢复视图（可改地址重试），且连接标题只认真实 /status",
              "not_guixu" in pop_js and "这个端口上的不是归墟服务" in pop_js
              and "retry-net" in pop_js and "errBase" in pop_js and "重试连接" in pop_js
              and "res.status === 404 && !serverMsg" in pop_js
              and "S.status = null; S.view = 'loading'" in pop_js
              and "S.token && S.status && libs.length" in pop_js and "S.token && S.status" in pop_js
              and "S.view === 'loading' || S.view === 'boot'" in pop_js
              and "st.server.name !== '归墟'" in pop_js
              and "(e && e.status === 404) ? 'not_guixu'" in pop_js, "")

        # ---------- 0.6) v0.14.0：模块行内容统计 + 瞄准定位（闪烁蓝框） ----------
        pop_css = open(os.path.join(EXT, "popup.css"), encoding="utf-8").read()
        i_stats = pop_js.find("function itemStats")
        i_loc = pop_js.find("function gxLocateModule")
        check("popup v0.14.0：模块行标题下方小字改为内容统计（itemStats：图 N 张 · 文字 N 字 · PDF N 件…），原始摘要移到悬停提示",
              i_stats > 0 and all(k in pop_js for k in ("function itemStats", 'class="v5st-stats"', "itemStats(it)",
                                                        "`图 ${imgs} 张`", "`文字 ${chars} 字`", "`PDF ${Math.max(1, count)} 件`",
                                                        "`共 ${count} 项`", "`视频 ${Math.max(1, count)} 个`")), "")
        check("popup v0.14.0：每个模块行右侧加「瞄准」定位小图标（.v5loc-btn / data-loc），点它只定位不切换采用 / 排除",
              all(k in pop_js for k in ('class="v5loc-btn"', 'data-loc="${esc(it.id)}"', "function locateOnPage",
                                        "const locBtn", "locateOnPage(locBtn.getAttribute('data-loc'))"))
              and 0 < pop_js.find("const locBtn") < pop_js.find("const hit = btn || row;")
              and pop_js.find("const hit = btn || row;") > i_stats, "")
        check("popup v0.14.0：定位注入页面脚本 —— 滚动到对应元素（smooth / center）+ 外侧 1 秒一闪蓝框（gxLocBlink）+ 模块名标签 + 9 秒自动消失",
              i_loc > i_stats > 0 and all(k in pop_js for k in ("function gxLocateModule", "scrollIntoView", "behavior: 'smooth'",
                                                                "block: 'center'", "gxLocBlink", "@keyframes gxLocBlink", "gx-locate-on", "data-label",
                                                                "gxLocBlink 1s ease-in-out infinite", "9000", "func: gxLocateModule",
                                                                "[it.selector, it.title || '', it.summary || '']")), "")
        check("popup v0.14.0：选择器命中多个元素时按模块摘要（文字 / 链接 / alt）挑对应元素，找不到才退回第一个可见元素",
              "const visible = list.filter" in pop_js and "const toks = clean.split(' · ')" in pop_js
              and "txt.indexOf(t) >= 0" in pop_js and "href.indexOf(t) >= 0" in pop_js and "alt.indexOf(t) >= 0" in pop_js
              and "if (!pool.length) return { ok: false, reason: 'not_found' }" in pop_js, "")
        check("popup.css v0.14.0：瞄准按钮（悬停蓝 / 点击闪烁）/ 定位行蓝框样式",
              all(k in pop_css for k in (".v5loc-btn {", ".v5loc-btn:hover", ".v5loc-btn.is-on", ".v5st-reg.is-loc",
                                         "@keyframes gxlocpulse", "span.v5st-stats")), "")

        # ---------- 1) 配对码 ----------
        r = c.post("/api/v1/plugin/pair-code")
        pc = r.json() if r.status_code == 200 else {}
        check("网页端生成 6 位配对码（200 / ttl 300 / 过期时间）",
              r.status_code == 200 and pc.get("ok") is True and re.match(r"^\d{6}$", str(pc.get("code", "")))
              and pc.get("ttl_s") == 300 and bool(pc.get("expires_at")), r.text[:200])
        lp = latest_log(c, "plugin_pair_code")
        check("日志 plugin_pair_code 且不记录明文配对码",
              bool(lp) and "code" not in (lp.get("detail") or {}) and (lp.get("detail") or {}).get("ttl_s") == 300
              and str(pc.get("code")) not in json.dumps(lp, ensure_ascii=False), lp)
        r = c.post("/api/v1/plugin/pair-code", headers=h(origin=EX_ORIGIN))
        check("扩展 Origin 不能生成配对码（403 bad_origin，须由网页端生成）",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])
        r = c.post("/api/v1/plugin/pair-code", headers={"Origin": "https://evil.example"})
        check("其它站点不能生成配对码（403 bad_origin）", r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])

        # 错 5 次作废
        code0 = pc["code"]
        msgs = []
        for _ in range(5):
            wrong = "000000" if code0 != "000000" else "111111"
            rr = c.post("/api/v1/plugin/pair", json={"code": wrong, "device_name": "测试"}, headers=h())
            msgs.append((rr.status_code, (rr.json().get("error") or {}).get("code"), (rr.json().get("error") or {}).get("message")))
        check("配对码错误提示剩余次数（第 1 次还可在尝试 4 次）",
              msgs[0][0] == 400 and msgs[0][1] == "pair_code_invalid" and "4" in msgs[0][2], msgs[0])
        check("配对码连续错 5 次后作废（提示重新生成）",
              all(m[0] == 400 and m[1] == "pair_code_invalid" for m in msgs) and "作废" in msgs[-1][2], msgs[-1])
        r = c.post("/api/v1/plugin/pair", json={"code": code0, "device_name": "测试"}, headers=h())
        check("作废后的配对码即使正确也失败", r.status_code == 400 and "尚未生成" in r.json()["error"]["message"], r.text[:200])

        # 格式错误
        r = c.post("/api/v1/plugin/pair", json={"code": "12ab", "device_name": "测试"}, headers=h())
        check("配对码格式错误 → 400 pair_code_invalid", r.status_code == 400 and r.json()["error"]["code"] == "pair_code_invalid", r.text[:160])

        # 过期
        g1 = c.post("/api/v1/plugin/pair-code").json()
        plugin_auth._pending["expires_ts"] = time.time() - 1
        r = c.post("/api/v1/plugin/pair", json={"code": g1["code"], "device_name": "测试"}, headers=h())
        check("配对码过期（5 分钟）→ 400 pair_code_expired",
              r.status_code == 400 and r.json()["error"]["code"] == "pair_code_expired", r.text[:200])

        # 重新生成覆盖旧码
        g2 = c.post("/api/v1/plugin/pair-code").json()
        g3 = c.post("/api/v1/plugin/pair-code").json()
        check("重新生成配对码：6 位且与旧码不同（新码覆盖旧码）",
              g2["code"] != g3["code"] and re.match(r"^\d{6}$", g3["code"]), (g2, g3))
        r = c.post("/api/v1/plugin/pair", json={"code": g2["code"], "device_name": "测试"}, headers=h())
        check("旧配对码在重新生成后失效", r.status_code == 400 and "尝试 4 次" in r.json()["error"]["message"], r.text[:200])
        # 注意：上一步尝试会累加 attempts 到 1；g3 仍有效
        r = c.post("/api/v1/plugin/pair", json={"code": g3["code"], "device_name": "  Chrome   ·  Windows  "}, headers=h())
        pr = r.json() if r.status_code == 200 else {}
        token1 = pr.get("token", "")
        dev1 = pr.get("device") or {}
        check("配对成功（200 / paired / gxp_ 令牌 / 设备名规范化）",
              r.status_code == 200 and pr.get("paired") is True and str(token1).startswith("gxp_") and len(token1) > 24
              and dev1.get("name") == "Chrome · Windows" and re.match(r"^dev_[0-9a-f]{8}$", str(dev1.get("device_id", ""))), r.text[:240])
        check("配对响应附带服务状态（版本 0.9.0 / 库列表 / 总开关默认关闭 / 规则数 0）",
              (pr.get("server") or {}).get("version") == APP_VERSION
              and any(l["library_id"] == std_id for l in (pr.get("libraries") or []))
              and (pr.get("settings") or {}).get("outbound_enabled") is False and pr.get("rules_count") == 0, pr)
        tok_path = os.path.join(data, "设置", "插件令牌.json")
        tok_txt = open(tok_path, encoding="utf-8").read() if os.path.isfile(tok_path) else ""
        tok_data = json.loads(tok_txt) if tok_txt else {}
        check("令牌只落盘 sha256 摘要（设置/插件令牌.json，不含明文）",
              tok_data.get("schema") == "guixu.plugin.tokens/1.0" and len(tok_data.get("devices") or []) == 1
              and token1 not in tok_txt and hashlib.sha256(token1.encode()).hexdigest() in tok_txt
              and dev1.get("token_hint") == token1[:8] + "…", tok_txt[:200])
        r = c.post("/api/v1/plugin/pair", json={"code": g3["code"], "device_name": "再次用"}, headers=h())
        check("配对码一次有效（再次使用 → 400）", r.status_code == 400 and r.json()["error"]["code"] == "pair_code_invalid", r.text[:160])

        # 第二台设备（用于撤销测试）
        g4 = c.post("/api/v1/plugin/pair-code").json()
        r = c.post("/api/v1/plugin/pair", json={"code": g4["code"], "device_name": "Edge · Windows"}, headers=h(origin=EX_ORIGIN2))
        pr2 = r.json() if r.status_code == 200 else {}
        token2 = pr2.get("token", "")
        dev2 = pr2.get("device") or {}
        check("第二台设备配对成功（Chrome / Edge 不同扩展 ID 均可）",
              r.status_code == 200 and token2.startswith("gxp_") and token2 != token1 and dev2.get("name") == "Edge · Windows", r.text[:200])

        # ---------- 2) 状态 / 设备管理 / Origin ----------
        r = c.get("/api/v1/plugin/status", headers=h(token1))
        st = r.json() if r.status_code == 200 else {}
        check("GET /plugin/status（令牌）返回服务状态 / 当前库 / 设备",
              r.status_code == 200 and st.get("paired") is True and (st.get("device") or {}).get("device_id") == dev1.get("device_id")
              and (st.get("server") or {}).get("version") == APP_VERSION and st.get("current_library_id") == std_id
              and (st.get("settings") or {}).get("outbound_enabled") is False
              and any(l["current"] is True for l in (st.get("libraries") or []) if l["library_id"] == std_id), st)
        r = c.get("/api/v1/plugin/status", headers=h())
        check("无令牌 → 401 plugin_unauthorized", r.status_code == 401 and r.json()["error"]["code"] == "plugin_unauthorized", r.text[:160])
        r = c.get("/api/v1/plugin/status", headers=h("gxp_not-a-real-token"))
        check("伪造令牌 → 401 plugin_unauthorized", r.status_code == 401 and r.json()["error"]["code"] == "plugin_unauthorized", r.text[:160])
        r = c.get("/api/v1/plugin/status", headers={"Authorization": "Bearer " + token1})
        check("Authorization: Bearer 令牌同样可用", r.status_code == 200 and r.json().get("paired") is True, r.text[:160])
        r = c.get("/api/v1/plugin/status", headers=h(token1, origin="https://evil.example"))
        check("跨站 Origin + 有效令牌访问 GET 不因 Origin 拦截（GET 仅靠令牌；写请求才校验 Origin）",
              r.status_code == 200, r.text[:160])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": docpage("甲版")}, headers=h(token1, origin="https://evil.example"))
        check("跨站 Origin + 有效令牌写插件接口 → 403 bad_origin",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])

        r = c.get("/api/v1/plugin/devices")
        dv = r.json() if r.status_code == 200 else {}
        check("网页端设备列表（2 台，不含令牌摘要）",
              r.status_code == 200 and dv.get("count") == 2 and "token_sha256" not in json.dumps(dv)
              and all(x.get("device_id") and x.get("created_at") and x.get("last_seen_at") for x in dv.get("devices") or []), dv)
        r = c.delete("/api/v1/plugin/devices/" + dev2["device_id"], headers=h(origin=EX_ORIGIN))
        check("扩展 Origin 不能调用设备管理（403 bad_origin，仅网页端同源）",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])
        r = c.delete("/api/v1/plugin/devices/" + dev2["device_id"])
        check("网页端撤销第二台设备（200 / revoked / 剩余 1 台）",
              r.status_code == 200 and r.json().get("revoked") is True and r.json().get("devices_count") == 1, r.text[:200])
        r = c.get("/api/v1/plugin/status", headers=h(token2))
        check("撤销后该设备令牌立即失效（401）", r.status_code == 401 and r.json()["error"]["code"] == "plugin_unauthorized", r.text[:160])
        r = c.get("/api/v1/plugin/status", headers=h(token1))
        check("另一台设备不受影响（200）", r.status_code == 200, r.text[:120])
        r = c.delete("/api/v1/plugin/devices/dev_00000000")
        check("撤销不存在的设备 → 404 device_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "device_not_found", r.text[:160])
        rv = latest_log(c, "plugin_revoke")
        check("日志 plugin_revoke 含 device_id / device_name",
              bool(rv) and (rv.get("detail") or {}).get("device_id") == dev2["device_id"]
              and (rv.get("detail") or {}).get("device_name") == "Edge · Windows", rv)
        lp2 = latest_log(c, "plugin_pair")
        check("日志 plugin_pair 记录设备与 token_hint（不含明文令牌）",
              bool(lp2) and (lp2.get("detail") or {}).get("device_name") == "Edge · Windows"
              and str(token2) not in json.dumps(lp2, ensure_ascii=False), lp2)
        r = c.post("/api/v1/items", json={"title": "x"}, headers=h(token1))
        check("扩展 Origin 写普通接口（/items）仍被拒绝（403 bad_origin）",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])

        # ---------- 3) 预检（只读） ----------
        n_req0 = len(REQUESTS)
        html1 = docpage("甲版")
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": std_id}, headers=h(token1))
        pre = r.json() if r.status_code == 200 else {}
        mods = pre.get("modules") or {}
        items = mods.get("items") or []
        check("预检 200（版本 / 页面标题 / 站点标签 / 结构指纹 v2）",
              r.status_code == 200 and (pre.get("server") or {}).get("version") == APP_VERSION
              and (pre.get("page") or {}).get("title", "").startswith("插件采集测试文章：甲版")
              and (pre.get("page") or {}).get("site_label") == "归墟插件测试站"
              and (pre.get("page") or {}).get("site") == "127.0.0.1"
              and re.match(r"^[0-9a-f]{16}$", (pre.get("page") or {}).get("structure_key", ""))
              and mods.get("structure_key_version") == 2, (r.status_code, pre.get("page")))
        check("预检模块清单含分组 / 默认采用 / 排除 / 建议命名",
              len(items) >= 6 and all(k in [it["kind"] for it in items] for k in ("heading", "text", "image", "md", "pdf", "table"))
              and any(it["default_keep"] for it in items) and any(not it["default_keep"] for it in items)
              and (mods.get("suggested_name") or "").startswith("归墟插件测试站-"), [it["kind"] for it in items])
        check("预检未命中规则（新页面）且总开关关闭 → gates.can_capture False",
              (pre.get("rule") or {}).get("matched") is False and pre.get("rules_count") == 0
              and (pre.get("gates") or {}).get("outbound_enabled") is False
              and (pre.get("gates") or {}).get("library_sensitive") is False
              and (pre.get("gates") or {}).get("can_capture") is False, pre.get("gates"))
        check("预检重复提示：尚未入库（duplicate.exists False）",
              (pre.get("duplicate") or {}).get("exists") is False and pre.get("html_bytes") == len(html1.encode("utf-8")), pre.get("duplicate"))
        check("预检只读：不访问目标网页、不写入条目 / 规则库",
              len(REQUESTS) == n_req0 and not os.path.exists(os.path.join(data, "设置", "嗅探规则库.json"))
              and len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or []) == 0, REQUESTS[n_req0:])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": sens_id}, headers=h(token1))
        p2 = r.json() if r.status_code == 200 else {}
        check("预检敏感库：gates.library_sensitive True / can_capture False",
              r.status_code == 200 and (p2.get("gates") or {}).get("library_sensitive") is True
              and (p2.get("library") or {}).get("mode") == "sensitive"
              and (p2.get("gates") or {}).get("can_capture") is False, p2.get("gates"))
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": "lib_NOPE0000"}, headers=h(token1))
        check("预检不存在的知识库 → 404 library_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:160])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": "", "library_id": std_id}, headers=h(token1))
        check("预检空 HTML → 422 extract_failed",
              r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": None, "library_id": std_id}, headers=h(token1))
        check("预检缺失 HTML → 422 extract_failed", r.status_code == 422, r.text[:160])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1}, headers=h())
        check("预检无令牌 → 401", r.status_code == 401 and r.json()["error"]["code"] == "plugin_unauthorized", r.text[:160])
        try:
            plugin_capture._norm_html("x" * (plugin_capture.MAX_PLUGIN_HTML_BYTES + 1))
            over_ok = False
        except ApiError as e:
            over_ok = e.code == "page_too_large" and e.status == 413
        check("HTML 超过 6MB → 413 page_too_large", over_ok, plugin_capture.MAX_PLUGIN_HTML_BYTES)

        # 开启出站总开关（网页端 PATCH；插件只读它）
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("网页端开启出站总开关", r.status_code == 200 and r.json()["settings"]["outbound_enabled"] is True, r.text[:120])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": std_id}, headers=h(token1))
        pre = r.json() if r.status_code == 200 else {}
        items = (pre.get("modules") or {}).get("items") or []
        ids = [it["id"] for it in items]
        check("总开关开启后预检 gates.can_capture True（仍不联网）",
              r.status_code == 200 and (pre.get("gates") or {}).get("can_capture") is True and len(REQUESTS) == n_req0, pre.get("gates"))
        check("模块编号 mNN 连续", ids == [f"m{i:02d}" for i in range(1, len(items) + 1)], ids)

        # ---------- 4) 结构指纹 v2（仅 main 默认采用模块骨架） ----------
        key1 = (pre.get("page") or {}).get("structure_key")
        pm1 = page_modules.collect(html1, base + "/article")
        pub1 = pm1.public()
        skel = [f"{it['group']}:{it['kind']}:{it['tag']}" for it in pub1["items"]
                if it["group"] == "main" and it["default_keep"]]
        want_key = hashlib.sha256(("v2|" + "|".join(skel)).encode("utf-8")).hexdigest()[:16]
        check("结构指纹 v2 = sha256('v2|' + main 且默认采用模块的 group:kind:tag 骨架)[:16]",
              pm1.structure_key == want_key and key1 == want_key and pub1.get("structure_key_version") == 2,
              (pm1.structure_key, want_key, key1))
        check("骨架只含 main 分组（页头 / 评论区 / 页脚不计入）",
              all(s.startswith("main:") for s in skel) and len(skel) >= 4, skel)
        # 页头 / 页脚 / 评论 / 正文文字变化 → 指纹不变
        html_same = (html1.replace("UNIQUE_FOOTER 版权所有 © 归墟插件测试站", "页脚版权信息已经更新为另一段文字")
                     .replace("产品中心", "全部产品")
                     .replace("UNIQUE_COMMENT 评论区内容不应出现在只勾选正文的抓取结果中。", "这里评论区的文字已经完全不同了。")
                     .replace("第一段正文：甲版内容位于首段", "第一段正文：文字内容已替换为别的内容"))
        pm_same = page_modules.collect(html_same, base + "/article")
        check("v2：页头 / 页脚 / 评论 / 正文文字变化不影响结构指纹",
              pm_same.structure_key == pm1.structure_key, (pm_same.structure_key, pm1.structure_key))
        # 主体默认采用模块集合变化 → 指纹变化（移除表格模块）
        html_chg = re.sub(r"<table>.*?</table>", "", html1, flags=re.S)
        pm_chg = page_modules.collect(html_chg, base + "/article")
        check("v2：主体默认采用模块集合变化（去掉表格）→ 结构指纹变化",
              pm_chg.structure_key != pm1.structure_key and bool(re.match(r"^[0-9a-f]{16}$", pm_chg.structure_key)),
              (pm_chg.structure_key, pm1.structure_key))
        # 仅非默认采用区域变化（页头增加内容）→ 指纹不变
        html_head = html1.replace("<nav>", "<nav><a href=\"/new1\">新频道一</a><a href=\"/new2\">新频道二</a>")
        check("v2：仅页头导航结构变化不影响结构指纹",
              page_modules.collect(html_head, base + "/article").structure_key == pm1.structure_key, "")

        # ---------- 5) 采集：按勾选模块 + 保存规则 ----------
        heading_ids = [it["id"] for it in items if it["kind"] == "heading"]
        text_ids = [it["id"] for it in items if it["kind"] == "text"]
        chosen = heading_ids[:1] + text_ids[:2]
        n_req1 = len(REQUESTS)
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id,
            "module_ids": chosen, "save_rule": True, "rule_name": "插件规则·图文", "on_duplicate": "skip",
        }, headers=h(token1))
        cap = r.json() if r.status_code == 201 else {}
        it1 = cap.get("item") or {}
        check("浏览器插件采集 201（created）",
              r.status_code == 201 and cap.get("status") == "created" and bool(it1.get("id")), r.text[:300])
        iid1 = it1.get("id")
        got = c.get("/api/v1/items/" + str(iid1)).json().get("item") or {}
        body1 = got.get("body") or ""
        check("按勾选模块抽取正文（标题 + 正文段落，不含评论区 / 页脚 / 页头）",
              "插件采集测试文章：甲版" in body1 and "第一段正文" in body1 and "第二段正文" in body1
              and all(x not in body1 for x in ("UNIQUE_COMMENT", "UNIQUE_FOOTER", "产品中心")), body1[:300])
        meta = cap.get("capture") or {}
        check("抓取信息记录渲染来源（render_mode=browser_rendered / capture_via=browser_plugin / UA Guixu/0.9）",
              meta.get("render_mode") == "browser_rendered" and meta.get("capture_via") == "browser_plugin"
              and str(meta.get("user_agent") or "").endswith("Guixu/" + APP_VERSION), {k: meta.get(k) for k in ("render_mode", "capture_via", "user_agent")})
        check("抓取信息记录插件设备与规则信息（rule.saved / plugin_device_id）",
              (meta.get("rule") or {}).get("saved") is True and meta.get("plugin_device_id") == dev1["device_id"]
              and meta.get("plugin_device_name") == "Chrome · Windows", {k: meta.get(k) for k in ("rule", "plugin_device_id", "plugin_device_name")})
        check("条目来源标记 source.via=browser_plugin 与 plugin_device",
              (it1.get("source") or {}).get("via") == "browser_plugin"
              and (it1.get("source") or {}).get("plugin_device") == "Chrome · Windows", it1.get("source"))
        folder = os.path.join(data, *str(it1.get("folder") or "").split("/"))
        snap_p = os.path.join(folder, "扩展", "原始页面.html")
        meta_p = os.path.join(folder, "扩展", "抓取信息.json")
        snap_txt = open(snap_p, encoding="utf-8").read() if os.path.isfile(snap_p) else ""
        meta_disk = json.load(open(meta_p, encoding="utf-8")) if os.path.isfile(meta_p) else {}
        check("快照保存渲染后的整页 HTML（扩展/原始页面.html）",
              os.path.isfile(snap_p) and snap_txt == html1, (snap_p, len(snap_txt)))
        check("落盘 抓取信息.json 与返回值一致（render_mode / capture_via / rule）",
              meta_disk.get("render_mode") == "browser_rendered" and meta_disk.get("capture_via") == "browser_plugin"
              and (meta_disk.get("rule") or {}).get("saved") is True, meta_disk.get("rule"))
        check("采集过程未重新访问目标网页（/article 请求数 0）",
              len(req_hits("/article", n_req1)) == 0, req_hits("/article", n_req1))
        lpc0 = latest_log(c, "plugin_capture")
        check("采集返回值带 via=browser_plugin，日志 plugin_capture 记录 item_id",
              cap.get("via") == "browser_plugin" and bool(lpc0) and (lpc0.get("detail") or {}).get("item_id") == iid1, lpc0)
        lp3 = latest_log(c, "plugin_capture")
        d3 = lp3.get("detail") or {} if lp3 else {}
        check("日志 plugin_capture 记录模块数 / 结构指纹 / 规则保存 / 设备",
              d3.get("modules_selected") == len(chosen) and d3.get("modules_total") == len(items)
              and d3.get("structure_key") == pm1.structure_key and d3.get("rule_saved") is True
              and d3.get("device_id") == dev1["device_id"] and d3.get("rule_used") is False
              and bool(d3.get("saved_rule_id")), d3)
        rr = cap.get("rule") or {}
        check("采集返回 rule：已保存规则（saved / replaced False / saved_rule 名 / rules_count 1）",
              rr.get("saved") is True and rr.get("replaced") is False and rr.get("matched") is False
              and (rr.get("saved_rule") or {}).get("name") == "插件规则·图文"
              and (rr.get("saved_rule") or {}).get("key_version") == 2 and rr.get("rules_count") == 1, rr)
        rule1_id = (rr.get("saved_rule") or {}).get("rule_id")
        lg = latest_log(c, "sniff_rule_save")
        check("保存规则写日志 sniff_rule_save（key_version=2）",
              bool(lg) and (lg.get("detail") or {}).get("rule_id") == rule1_id
              and (lg.get("detail") or {}).get("adopted") == len(chosen), lg)
        r = c.get("/api/v1/plugin/rules", headers=h(token1))
        rl = r.json() if r.status_code == 200 else {}
        row1 = (rl.get("rules") or [{}])[0]
        check("规则库列表（GET /plugin/rules）：1 条 / key_version 2 / 启用 / adopted 与勾选一致",
              r.status_code == 200 and rl.get("count") == 1 and row1.get("rule_id") == rule1_id
              and row1.get("key_version") == 2 and row1.get("enabled") is True and row1.get("adopted") == chosen
              and row1.get("adopted_count") == len(chosen) and row1.get("excluded_count") == len(items) - len(chosen)
              and row1.get("used_count") == 0 and row1.get("module_count") == len(items), row1)
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": std_id}, headers=h(token1))
        pre2 = r.json() if r.status_code == 200 else {}
        check("再次预检命中刚保存的规则（matched / rule_id / name / kept 按规则）",
              (pre2.get("rule") or {}).get("matched") is True and (pre2.get("rule") or {}).get("rule_id") == rule1_id
              and (pre2.get("rule") or {}).get("name") == "插件规则·图文"
              and [it["id"] for it in ((pre2.get("modules") or {}).get("items") or []) if it["keep"]] == chosen
              and (pre2.get("modules") or {}).get("kept") == len(chosen), pre2.get("rule"))
        check("预检重复提示：该链接已入库（existing id）",
              (pre2.get("duplicate") or {}).get("exists") is True
              and ((pre2.get("duplicate") or {}).get("items") or [{}])[0].get("id") == iid1, pre2.get("duplicate"))

        # ---------- 6) 重复 skip / new；按规则 adopted 使用与计数 ----------
        nitems = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        r = c.post("/api/v1/plugin/capture", json={"url": base + "/article", "html": html1, "library_id": std_id}, headers=h(token1))
        sk = r.json() if r.status_code == 200 else {}
        check("同链接 on_duplicate=skip → 200 skipped（不新建 / 不保存规则 / 不重复计使用）",
              r.status_code == 200 and sk.get("status") == "skipped" and (sk.get("existing") or {}).get("id") == iid1
              and len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or []) == nitems, r.text[:200])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        cap2 = r.json() if r.status_code == 201 else {}
        it2 = cap2.get("item") or {}
        body2 = (c.get("/api/v1/items/" + str(it2.get("id"))).json().get("item") or {}).get("body", "") if it2.get("id") else ""
        check("省略 module_ids 且命中规则 → 按规则 adopted 抽取并新建（201）",
              r.status_code == 201 and cap2.get("status") == "created" and it2.get("id") != iid1
              and "第一段正文" in body2 and "UNIQUE_COMMENT" not in body2, r.text[:240])
        r2 = cap2.get("rule") or {}
        check("命中规则采集：matched True / used True / saved False / used_count 累计 1",
              r2.get("matched") is True and r2.get("used") is True and r2.get("saved") is False
              and r2.get("used_count") == 1 and r2.get("rule_id") == rule1_id, r2)
        lpc = latest_log(c, "plugin_capture")
        check("日志 plugin_capture：rule_used True 且未重复保存规则",
              bool(lpc) and (lpc.get("detail") or {}).get("rule_used") is True
              and (lpc.get("detail") or {}).get("rule_saved") is False
              and (lpc.get("detail") or {}).get("rule_id") == rule1_id, lpc)
        r = c.get("/api/v1/plugin/rules", headers=h(token1))
        row1b = ((r.json() or {}).get("rules") or [{}])[0]
        check("规则 used_count=1 / last_used_at 已记录 / updated_count 仍 0",
              row1b.get("used_count") == 1 and bool(row1b.get("last_used_at")) and row1b.get("updated_count") == 0, row1b)

        # 同结构另一页面（/article2）自动套用规则
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article2", "html": docpage("乙版"), "library_id": std_id, "on_duplicate": "skip",
        }, headers=h(token1))
        cap3 = r.json() if r.status_code == 201 else {}
        it3 = cap3.get("item") or {}
        body3 = (c.get("/api/v1/items/" + str(it3.get("id"))).json().get("item") or {}).get("body", "") if it3.get("id") else ""
        check("同结构新链接（/article2）无 module_ids → 自动按规则采集（乙版正文，used_count 2）",
              r.status_code == 201 and "乙版" in body3 and "第一段正文" in body3
              and (cap3.get("rule") or {}).get("matched") is True and (cap3.get("rule") or {}).get("used") is True
              and (cap3.get("rule") or {}).get("used_count") == 2, (r.status_code, cap3.get("rule"), body3[:120]))

        # ---------- 7) 不同结构：无规则 → 默认 keep；保存规则自动命名 ----------
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/other", "html": OTHER_HTML, "library_id": std_id, "save_rule": True, "rule_name": "   ",
        }, headers=h(token1))
        cap4 = r.json() if r.status_code == 201 else {}
        it4 = cap4.get("item") or {}
        body4 = (c.get("/api/v1/items/" + str(it4.get("id"))).json().get("item") or {}).get("body", "") if it4.get("id") else ""
        sr4 = (cap4.get("rule") or {}).get("saved_rule") or {}
        check("不同结构页面：未命中规则 → 按默认模块采集并保存规则（名称留空 → 自动命名）",
              r.status_code == 201 and "另一个结构完全不同的页面正文" in body4
              and (cap4.get("rule") or {}).get("matched") is False and (cap4.get("rule") or {}).get("saved") is True
              and bool(sr4.get("name")) and (sr4.get("name") or "").startswith("127.0.0.1-") and sr4.get("name") != "插件规则·图文"
              and (cap4.get("rule") or {}).get("rules_count") == 2, (r.status_code, sr4, body4[:120]))
        rule2_id = sr4.get("rule_id")

        # ---------- 8) 覆盖更新规则（修改规则勾选） ----------
        chosen_edit = heading_ids[:1] + text_ids[:1]
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article2", "html": docpage("乙版"), "library_id": std_id,
            "module_ids": chosen_edit, "save_rule": True, "rule_name": "插件规则·精简", "on_duplicate": "new",
        }, headers=h(token1))
        cap5 = r.json() if r.status_code == 201 else {}
        r5 = cap5.get("rule") or {}
        check("修改规则勾选并保存 → 覆盖更新原规则（同一 rule_id / replaced True / rules_count 仍 2）",
              r.status_code == 201 and r5.get("saved") is True and r5.get("replaced") is True
              and (r5.get("saved_rule") or {}).get("rule_id") == rule1_id
              and (r5.get("saved_rule") or {}).get("name") == "插件规则·精简"
              and (r5.get("saved_rule") or {}).get("adopted_count") == len(chosen_edit) and r5.get("rules_count") == 2, r5)
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article2", "html": docpage("乙版"), "library_id": std_id}, headers=h(token1))
        pre3 = r.json() if r.status_code == 200 else {}
        check("规则更新后预检按新 adopted 生效（name / kept）",
              (pre3.get("rule") or {}).get("name") == "插件规则·精简"
              and [it["id"] for it in ((pre3.get("modules") or {}).get("items") or []) if it["keep"]] == chosen_edit, pre3.get("rule"))

        # ---------- 9) 采集错误分支 ----------
        nitems = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id, "module_ids": chosen + ["m99"], "on_duplicate": "new",
        }, headers=h(token1))
        check("未知模块编号 → 409 modules_mismatch（不新建条目，写失败日志）",
              r.status_code == 409 and r.json()["error"]["code"] == "modules_mismatch" and "m99" in r.json()["error"]["message"]
              and len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or []) == nitems
              and (latest_log(c, "web_fetch_done").get("detail") or {}).get("error") == "modules_mismatch", r.text[:200])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id, "module_ids": [], "on_duplicate": "new",
        }, headers=h(token1))
        check("module_ids 为空数组 → 400（至少勾选一个）",
              r.status_code == 400 and "至少勾选一个" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id, "module_ids": "m01", "on_duplicate": "new",
        }, headers=h(token1))
        check("module_ids 非数组 → 400",
              r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:200])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": "", "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        check("采集空 HTML → 422 extract_failed",
              r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": std_id, "on_duplicate": "weird",
        }, headers=h(token1))
        check("on_duplicate 非法值 → 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article", "html": html1, "library_id": sens_id, "module_ids": chosen,
        }, headers=h(token1))
        check("采集到敏感库 → 403 library_sensitive（写 egress_blocked 日志）",
              r.status_code == 403 and r.json()["error"]["code"] == "library_sensitive"
              and (latest_log(c, "egress_blocked").get("detail") or {}).get("code") == "library_sensitive"
              and (latest_log(c, "egress_blocked").get("detail") or {}).get("purpose") == "plugin_capture", r.text[:200])
        # 总开关关闭：拒绝且不会自动开启（插件端也不尝试改设置）
        c.patch("/api/v1/settings", json={"outbound_enabled": False})
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article2", "html": docpage("乙版"), "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        st_after = c.get("/api/v1/settings").json().get("settings") or {}
        check("总开关关闭时采集 → 403 outbound_disabled，总开关保持关闭（不自动开启）",
              r.status_code == 403 and r.json()["error"]["code"] == "outbound_disabled"
              and st_after.get("outbound_enabled") is False
              and (latest_log(c, "egress_blocked").get("detail") or {}).get("code") == "outbound_disabled"
              and (latest_log(c, "egress_blocked").get("detail") or {}).get("purpose") == "plugin_capture", (r.text[:200], st_after))
        c.patch("/api/v1/settings", json={"outbound_enabled": True})

        # ---------- 10) 规则管理（插件接口 + 网页端接口） ----------
        r = c.get("/api/v1/plugin/rules?site=127.0.0.1", headers=h(token1))
        check("GET /plugin/rules?site= 过滤（2 条，倒序）",
              r.status_code == 200 and r.json().get("count") == 2, r.text[:200])
        r = c.get("/api/v1/plugin/rules?site=other.example", headers=h(token1))
        check("GET /plugin/rules?site= 无匹配 → 0 条", r.status_code == 200 and r.json().get("count") == 0, r.text[:160])
        r = c.get("/api/v1/plugin/rules?q=" + urllib.parse.quote("精简"), headers=h(token1))
        check("GET /plugin/rules?q= 关键字搜索（按名称）",
              r.status_code == 200 and r.json().get("count") == 1 and r.json()["rules"][0]["rule_id"] == rule1_id, r.text[:200])
        r = c.get("/api/v1/plugin/rules?q=" + urllib.parse.quote("不存在的关键字"), headers=h(token1))
        check("GET /plugin/rules?q= 无匹配 → 0 条", r.status_code == 200 and r.json().get("count") == 0, r.text[:160])
        r = c.get("/api/v1/plugin/rules")
        check("GET /plugin/rules 无令牌 → 401", r.status_code == 401, r.text[:160])

        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"name": "插件规则·改名"}, headers=h(token1))
        check("PATCH /plugin/rules/{id} 改名（扩展 Origin 放行，200）",
              r.status_code == 200 and (r.json().get("rule") or {}).get("name") == "插件规则·改名"
              and r.json().get("rules_count") == 2, r.text[:200])
        lu = latest_log(c, "sniff_rule_update")
        check("日志 sniff_rule_update（changed=[name]）",
              bool(lu) and (lu.get("detail") or {}).get("rule_id") == rule1_id
              and (lu.get("detail") or {}).get("changed") == ["name"], lu)
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"enabled": False}, headers=h(token1))
        check("PATCH /plugin/rules/{id} 停用（enabled False）",
              r.status_code == 200 and (r.json().get("rule") or {}).get("enabled") is False, r.text[:200])
        lu2 = latest_log(c, "sniff_rule_update")
        check("日志 sniff_rule_update（changed=[enabled]，enabled False）",
              bool(lu2) and (lu2.get("detail") or {}).get("changed") == ["enabled"]
              and (lu2.get("detail") or {}).get("enabled") is False, lu2)
        pre_off = c.post("/api/v1/plugin/precheck", json={"url": base + "/article2", "html": docpage("乙版"), "library_id": std_id}, headers=h(token1)).json()
        check("停用规则不参与命中（预检 rule.matched False，keep 回到默认）",
              (pre_off.get("rule") or {}).get("matched") is False
              and any(it["keep"] for it in ((pre_off.get("modules") or {}).get("items") or []) if it["kind"] == "image"), pre_off.get("rule"))
        # 停用状态下采集（不传 module_ids）→ 按默认 keep（含图片 / Markdown 块 / 表格）且不套规则
        r = c.post("/api/v1/plugin/capture", json={
            "url": base + "/article2", "html": docpage("乙版"), "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        cap6 = r.json() if r.status_code == 201 else {}
        body6 = (c.get("/api/v1/items/" + str((cap6.get("item") or {}).get("id"))).json().get("item") or {}).get("body", "") if (cap6.get("item") or {}).get("id") else ""
        check("规则停用后采集：按默认 keep（含默认采用的图片 / Markdown 块）且 rule.matched False",
              r.status_code == 201 and "样张图" in body6 and "UNIQUE_MD_SRC" in body6
              and (cap6.get("rule") or {}).get("matched") is False and (cap6.get("rule") or {}).get("used") is False, (r.status_code, body6[:160]))
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"enabled": True}, headers=h(token1))
        check("PATCH /plugin/rules/{id} 重新启用", r.status_code == 200 and (r.json().get("rule") or {}).get("enabled") is True, r.text[:160])
        pre_on = c.post("/api/v1/plugin/precheck", json={"url": base + "/article2", "html": docpage("乙版"), "library_id": std_id}, headers=h(token1)).json()
        check("重新启用后再次命中规则", (pre_on.get("rule") or {}).get("matched") is True and (pre_on.get("rule") or {}).get("rule_id") == rule1_id, pre_on.get("rule"))

        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={}, headers=h(token1))
        check("PATCH 规则无字段 → 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"enabled": "yes"}, headers=h(token1))
        check("PATCH 规则 enabled 非布尔 → 400", r.status_code == 400, r.text[:160])
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"name": "   "}, headers=h(token1))
        check("PATCH 规则改名为空 → 400", r.status_code == 400, r.text[:160])
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"name": 123}, headers=h(token1))
        check("PATCH 规则名称非字符串 → 400", r.status_code == 400, r.text[:160])
        r = c.patch("/api/v1/plugin/rules/sr_00000000", json={"name": "x"}, headers=h(token1))
        check("PATCH 不存在的规则 → 404 rule_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "rule_not_found", r.text[:160])
        r = c.patch("/api/v1/sniff/rules/" + rule1_id, json={"name": "网页端改名"}, headers=h(origin="https://evil.example"))
        check("跨站 Origin 调网页端规则管理 → 403 bad_origin",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])
        r = c.patch("/api/v1/plugin/rules/" + rule1_id, json={"name": "网页端改名"}, headers=h(origin="https://evil.example"))
        check("跨站 Origin 调插件规则管理 → 403 bad_origin",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])

        # 网页端 /sniff/rules 列表 / 改名 / 删除
        r = c.get("/api/v1/sniff/rules?site=127.0.0.1")
        check("网页端 GET /sniff/rules 列表（2 条，含 adopted_count / used_count）",
              r.status_code == 200 and r.json().get("count") == 2
              and all("adopted_count" in x and "used_count" in x and "enabled" in x for x in r.json()["rules"]), r.text[:200])
        r = c.patch("/api/v1/sniff/rules/" + rule1_id, json={"name": "网页端改名"})
        check("网页端 PATCH /sniff/rules/{id} 改名", r.status_code == 200 and (r.json().get("rule") or {}).get("name") == "网页端改名", r.text[:200])
        r = c.patch("/api/v1/sniff/rules/" + rule1_id, json={"enabled": False})
        check("网页端 PATCH /sniff/rules/{id} 停用", r.status_code == 200 and (r.json().get("rule") or {}).get("enabled") is False, r.text[:200])
        r = c.delete("/api/v1/sniff/rules/" + rule2_id)
        check("网页端 DELETE /sniff/rules/{id}（200 deleted / rules_count 1）",
              r.status_code == 200 and r.json().get("deleted") is True and r.json().get("rules_count") == 1, r.text[:200])
        check("日志 sniff_rule_delete（rule_id / rules_count）",
              (latest_log(c, "sniff_rule_delete").get("detail") or {}).get("rule_id") == rule2_id
              and (latest_log(c, "sniff_rule_delete").get("detail") or {}).get("rules_count") == 1, latest_log(c, "sniff_rule_delete"))
        r = c.delete("/api/v1/plugin/rules/" + rule2_id, headers=h(token1))
        check("DELETE /plugin/rules 已删除规则 → 404 rule_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "rule_not_found", r.text[:160])
        r = c.delete("/api/v1/plugin/rules/" + rule1_id, headers=h(token1))
        check("DELETE /plugin/rules/{id} 成功（deleted True / rules_count 0）",
              r.status_code == 200 and r.json().get("deleted") is True and r.json().get("rules_count") == 0
              and (r.json().get("rule") or {}).get("rule_id") == rule1_id, r.text[:200])
        r = c.post("/api/v1/plugin/precheck", json={"url": base + "/article2", "html": docpage("乙版"), "library_id": std_id}, headers=h(token1)).json()
        check("规则删除后预检回到未命中", (r.get("rule") or {}).get("matched") is False and r.get("rules_count") == 0, r.get("rule"))

        # 旧版指纹规则（key_version=1）：保留展示但不命中
        old_rule, _, old_total = sniff_rules.upsert_rule(
            core, name="旧版规则", site="127.0.0.1", structure_key=pm1.structure_key,
            adopted=chosen, excluded=[], module_count=len(items), example_url=base + "/article", key_version=1)
        check("旧版规则（key_version=1）可写入规则库但不参与命中",
              old_total == 1 and sniff_rules.find_rule(core, "127.0.0.1", pm1.structure_key) is None, old_rule)
        r = c.get("/api/v1/plugin/rules", headers=h(token1))
        orow = ((r.json() or {}).get("rules") or [{}])[0]
        check("列表显示旧版指纹规则（key_version 1）", orow.get("rule_id") == old_rule["rule_id"] and orow.get("key_version") == 1, orow)
        pre_old = c.post("/api/v1/plugin/precheck", json={"url": base + "/article", "html": html1, "library_id": std_id}, headers=h(token1)).json()
        check("预检不命中旧版指纹规则（即使 structure_key 字符串相同）",
              (pre_old.get("rule") or {}).get("matched") is False, pre_old.get("rule"))
        r = c.patch("/api/v1/plugin/rules/" + old_rule["rule_id"], json={"enabled": False}, headers=h(token1))
        r = c.patch("/api/v1/plugin/rules/" + old_rule["rule_id"], json={"enabled": True}, headers=h(token1))
        check("旧版规则启用 / 停用可管理但仍不命中", r.status_code == 200 and r.json()["rule"]["enabled"] is True, r.text[:160])
        r = c.delete("/api/v1/plugin/rules/" + old_rule["rule_id"], headers=h(token1))
        check("旧版规则可删除（规则库清空）", r.status_code == 200 and r.json().get("rules_count") == 0, r.text[:160])

        # ---------- 11) 文档直采（当前标签页是 PDF / Office / TXT） ----------
        n_req2 = len(REQUESTS)
        r = c.post("/api/v1/plugin/capture-document", json={
            "url": base + "/doc/manual.txt", "library_id": std_id,
        }, headers=h(token1))
        dc = r.json() if r.status_code == 201 else {}
        dit = dc.get("item") or {}
        dbody = (c.get("/api/v1/items/" + str(dit.get("id"))).json().get("item") or {}).get("body", "") if dit.get("id") else ""
        check("文档直采 201（.txt → page_kind txt，正文入库）",
              r.status_code == 201 and dc.get("status") == "created"
              and (dc.get("capture") or {}).get("page_kind") == "txt" and "浏览器插件文档直采测试" in dbody, r.text[:240])
        check("文档直采结果 via=browser_plugin_document（抓取信息 capture_via=web_capture / render_mode=static）且由本机下载",
              dc.get("via") == "browser_plugin_document" and (dc.get("capture") or {}).get("capture_via") == "web_capture"
              and (dc.get("capture") or {}).get("render_mode") == "static"
              and len(req_hits("/doc/manual.txt", n_req2)) == 1, (dc.get("via"), dc.get("capture", {}).get("capture_via"), req_hits("/doc/manual.txt", n_req2)))
        check("文档直采 rule 固定为未命中 / 未保存 / rules_count",
              (dc.get("rule") or {}).get("matched") is False and (dc.get("rule") or {}).get("saved") is False
              and isinstance((dc.get("rule") or {}).get("rules_count"), int), dc.get("rule"))
        lpd = latest_log(c, "plugin_capture")
        check("文档直采写日志 plugin_capture（via browser_plugin_document / item_id）",
              bool(lpd) and (lpd.get("detail") or {}).get("via") == "browser_plugin_document"
              and (lpd.get("detail") or {}).get("item_id") == dit.get("id")
              and (lpd.get("detail") or {}).get("device_id") == dev1["device_id"], lpd)
        r = c.post("/api/v1/plugin/capture-document", json={
            "url": base + "/doc/manual.txt", "library_id": std_id,
        }, headers=h(token1))
        check("文档直采重复链接 skip → 200 skipped（不重复下载）",
              r.status_code == 200 and r.json().get("status") == "skipped"
              and (r.json().get("existing") or {}).get("id") == dit.get("id")
              and len(req_hits("/doc/manual.txt", n_req2)) == 1, r.text[:200])
        r = c.post("/api/v1/plugin/capture-document", json={
            "url": base + "/other", "library_id": sens_id,
        }, headers=h(token1))
        check("文档直采到敏感库 → 403 library_sensitive",
              r.status_code == 403 and r.json()["error"]["code"] == "library_sensitive", r.text[:200])
        c.patch("/api/v1/settings", json={"outbound_enabled": False})
        r = c.post("/api/v1/plugin/capture-document", json={
            "url": base + "/doc/manual.txt", "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        st_after = c.get("/api/v1/settings").json().get("settings") or {}
        check("文档直采总开关关闭 → 403 outbound_disabled（不自动开启）",
              r.status_code == 403 and r.json()["error"]["code"] == "outbound_disabled"
              and st_after.get("outbound_enabled") is False, (r.text[:200], st_after))
        c.patch("/api/v1/settings", json={"outbound_enabled": True})
        r = c.post("/api/v1/plugin/capture-document", json={"url": base + "/doc/manual.txt", "library_id": std_id}, headers=h())
        check("文档直采无令牌 → 401", r.status_code == 401, r.text[:160])
        r = c.post("/api/v1/plugin/capture-document", json={
            "url": base + "/doc/manual.txt", "library_id": std_id, "on_duplicate": "new",
        }, headers=h(token1))
        check("文档直采 on_duplicate=new → 仍新建一条（201）", r.status_code == 201 and (r.json().get("item") or {}).get("id") != dit.get("id"), r.text[:200])

        # ---------- 11.5) v0.14.0：只保存规则（POST /plugin/rules），不抓取不入库 ----------
        check("popup v0.14.0：未命中规则时底部拆成「保存规则」+「抓取入库」两个按钮，取消勾选后变为「仅本次抓取（不存规则）」",
              all(k in pop_js for k in ('id="modSaveRule"', '>保存规则<', '抓取入库', '仅本次抓取（不存规则）',
                                        'function saveRuleOnly', 'function ruleSavedHtml', "gxApi('/rules'",
                                        'case \'rulesaved\''))
              and '保存规则并抓取入库' not in pop_js, "")
        n_items_before = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        sr_url = base + "/save-rule"
        r = c.post("/api/v1/plugin/rules", json={
            "url": sr_url, "html": html1, "module_ids": chosen, "rule_name": "只保存规则·测试",
        }, headers=h(token1))
        sr = r.json() if r.status_code == 200 else {}
        check("POST /plugin/rules 200：只保存规则（rule_saved / 规则名 / 采用数 / 结构指纹 / rules_count 1 / replaced False）",
              r.status_code == 200 and sr.get("status") == "rule_saved" and sr.get("ok") is True
              and (sr.get("rule") or {}).get("name") == "只保存规则·测试"
              and (sr.get("rule") or {}).get("adopted_count") == len(chosen)
              and (sr.get("rule") or {}).get("structure_key") == pm1.structure_key
              and sr.get("rules_count") == 1 and sr.get("replaced") is False, r.text[:260])
        n_items_after = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        check("POST /plugin/rules 不新建条目（条目数不变）且不访问目标网页",
              n_items_after == n_items_before and len(req_hits("/save-rule", 0)) == 0,
              (n_items_before, n_items_after, REQUESTS[-3:]))
        lps = latest_log(c, "plugin_save_rule")
        check("只保存规则写日志 plugin_save_rule（设备 / 规则 id / 未抓取入库 / 不带 item_id）",
              bool(lps) and (lps.get("detail") or {}).get("rule_id") == (sr.get("rule") or {}).get("rule_id")
              and (lps.get("detail") or {}).get("device_id") == dev1["device_id"]
              and "未抓取入库" in (lps.get("summary") or "")
              and "item_id" not in (lps.get("detail") or {}), lps)
        pre_sr = c.post("/api/v1/plugin/precheck", json={"url": sr_url, "html": html1, "library_id": std_id}, headers=h(token1)).json()
        check("保存规则后同结构页面预检即命中（不用先抓一次才有规则）",
              (pre_sr.get("rule") or {}).get("matched") is True
              and (pre_sr.get("rule") or {}).get("name") == "只保存规则·测试", pre_sr.get("rule"))
        r = c.post("/api/v1/plugin/rules", json={
            "url": sr_url, "html": html1, "module_ids": heading_ids[:1], "rule_name": "只保存规则·改名",
        }, headers=h(token1))
        sr2 = r.json() if r.status_code == 200 else {}
        check("POST /plugin/rules 同结构再保存 → 覆盖原规则（replaced True / 规则数仍 1 / 采用数更新）",
              r.status_code == 200 and sr2.get("replaced") is True and sr2.get("rules_count") == 1
              and (sr2.get("rule") or {}).get("rule_id") == (sr.get("rule") or {}).get("rule_id")
              and (sr2.get("rule") or {}).get("adopted_count") == 1
              and (sr2.get("rule") or {}).get("excluded_count") == len(items) - 1, r.text[:240])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": html1, "module_ids": chosen}, headers=h(token1))
        check("POST /plugin/rules 省略规则名 → 自动命名（站点名-…）",
              r.status_code == 200 and (r.json().get("rule") or {}).get("name", "").startswith("归墟插件测试站-"), r.text[:220])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": html1, "module_ids": []}, headers=h(token1))
        check("POST /plugin/rules 空 modules → 400 bad_request",
              r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": html1, "module_ids": ["m99"]}, headers=h(token1))
        check("POST /plugin/rules 未知模块 → 409 modules_mismatch",
              r.status_code == 409 and r.json()["error"]["code"] == "modules_mismatch", r.text[:160])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": html1, "module_ids": chosen}, headers=h())
        check("POST /plugin/rules 无令牌 → 401", r.status_code == 401, r.text[:160])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": html1, "module_ids": chosen}, headers=h(origin="https://evil.example"))
        check("POST /plugin/rules 非扩展 Origin → 403 bad_origin",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])
        r = c.post("/api/v1/plugin/rules", json={"url": sr_url, "html": "", "module_ids": chosen}, headers=h(token1))
        check("POST /plugin/rules 空 HTML → 422 extract_failed",
              r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])

        # ---------- 12) 收尾：健康检查 ----------
        health = c.get("/api/v1/health").json()
        check("健康检查正常（日志哈希链校验通过）",
              health.get("ok") is True and health["stats"]["log_chain"]["ok"] is True, health.get("stats"))
    finally:
        try:
            srv.shutdown()
        except Exception:
            pass
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
