# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 页面模块清单 + 按勾选抓取 + 站点嗅探规则库 自动化测试。

不联网：本机起夹具站点（127.0.0.1 随机端口），覆盖
  模块清单（分组 / 默认采用 / 默认排除 / 逐项可勾 / 内嵌 PDF 与 Markdown 默认采用 / 结构指纹）·
  按 module_ids 抓取（仅抽中勾选模块 / 未知编号 409 modules_mismatch / 空选 400 / 非数组 400 /
  内嵌 Markdown 附件抓取拼接）· 规则库（POST /sniff/rules 自动命名 / adopted 与 excluded 互斥 /
  同 site+structure_key 覆盖更新 / 跨页同结构自动套用 / 不同结构不命中 / 坏参数 400 / 坏编号 404）·
  落盘位置（设置/嗅探规则库.json，不落 嗅探/）· 日志（sniff_rule_save / sniff_done 字段）· 前端入口。

运行：app/.venv/Scripts/python.exe app/tests/test_page_modules.py
"""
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
from app import create_app                             # noqa: E402
from config import RuntimeConfig, APP_VERSION          # noqa: E402
from core import Core                                  # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


DOCPAGE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>模块清单测试文章：__TAG__</title>
<meta name="description" content="用于模块清单与规则库测试的文章">
<meta name="author" content="归墟测试员">
<meta property="og:type" content="article">
<meta property="og:site_name" content="归墟测试站">
</head><body>
<header><a href="/">首页</a>
  <nav><a href="/products">产品中心</a><a href="/docs">文档</a><a href="/about">关于我们</a></nav>
</header>
<main><article>
<h1>模块清单测试文章：__TAG__</h1>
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
<footer><a href="/about">关于</a> UNIQUE_FOOTER 版权所有 © 归墟测试站</footer>
</body></html>"""


def _docpage(tag):
    return DOCPAGE_HTML.replace("__TAG__", tag)


PLAIN_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>结构完全不同的简页</title></head>
<body><main><p>这是一个结构完全不同的页面，只有一个段落块，没有标题、图片、列表或其它区块，用来验证结构指纹不同时规则不会误命中。</p></main></body></html>"""

# 全页模块结构测试页：正文容器（<main><article>）之外还有首屏横幅 / 相关推荐 / 广告位，
# 用来验证「页面全部区域都列出来（采用 + 排除）、命中规则时按规则预选状态」
FULLPAGE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>全页模块结构测试页</title>
<meta property="og:site_name" content="全页测试站"><meta property="og:type" content="article"></head><body>
<header><a href="/">首页</a><nav><a href="/products">产品中心</a><a href="/docs">文档</a></nav></header>
<div id="app">
  <section class="hero-banner"><h1>首屏横幅</h1><p>首屏宣传文案文字，属于正文之外的首屏区域，用来验证横幅模块被单独列出。</p><img src="/img/a.png" alt="横幅图"></section>
  <main><article><h1>全页模块结构测试正文</h1><p>正文第一段：用于验证正文容器内模块仍然默认采用，不受新增区域影响。</p><p>正文第二段：继续补充文字，让正文模块被正常识别并默认可采。</p></article></main>
  <section class="related-articles"><h3>相关推荐</h3><ul><li><a href="/r1">推荐一</a></li><li><a href="/r2">推荐二</a></li><li><a href="/r3">推荐三</a></li></ul></section>
  <div class="advert-box"><p>UNIQUE_AD 广告推广位内容，不应进入正文默认采集。</p></div>
</div>
<footer><a href="/about">关于</a> UNIQUE_FULL_FOOTER 版权所有</footer>
</body></html>"""

EXTRA_MD = "# 嵌入的 Markdown 附件\n\nUNIQUE_ATTACH_MD 这是通过 iframe 嵌入的 Markdown 文档内容，勾选对应模块后应被抓取并拼接到正文末尾。\n"


class Handler(BaseHTTPRequestHandler):
    server_version = "GuixuModulesFixture/1.0"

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
        p = urllib.parse.urlsplit(self.path).path
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8")
        if p == "/docpage":
            return self._send(200, _docpage("甲版"))
        if p == "/docpage2":
            return self._send(200, _docpage("乙版"))
        if p == "/plain":
            return self._send(200, PLAIN_HTML)
        if p == "/fullpage":
            return self._send(200, FULLPAGE_HTML)
        if p == "/extra.md":
            return self._send(200, EXTRA_MD, "text/markdown; charset=utf-8")
        if p == "/manual.pdf":
            return self._send(200, "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n", "application/pdf")
        if p == "/img/a.png":
            return self._send(200, b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")
        return self._send(404, "not found")


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    data = tempfile.mkdtemp(prefix="gx_modules_test_")
    core = None
    try:
        core = Core(data)
        lib = core.create_library("模块测试库")
        std_id = lib["library_id"]
        core.switch_library(std_id)
        app = create_app(core, RuntimeConfig(allow_private_fetch=True))
        c = TestClient(app, base_url="http://127.0.0.1")

        # ---------- 0) 基础与前端入口 ----------
        h = c.get("/api/v1/health").json()
        check("health 版本与 config.APP_VERSION 一致", h.get("version") == APP_VERSION, h.get("version"))
        web = os.path.normpath(os.path.join(SERVER, "..", "web"))
        js_txt = _web_js()
        css_txt = open(os.path.join(web, "app.css"), encoding="utf-8").read()
        check("前端含模块清单与规则库入口",
              all(k in js_txt for k in ("v5st-reg", "v5reg-tog", "结构分析结果", "/sniff/rules", "snRuleName",
                                        "impRuleGo", "仅本次跳过", "录入规则库并抓取", "sniff_rule_save", "snMods",
                                        "snLocalize", "snSplit")), "")
        check("样式含模块清单段", all(k in css_txt for k in (".sniff-mod", ".sniff-mods", ".sniff-mgroup",
                                                             ".sniff-rname", ".v5st-reg", ".v5reg-tog")), "")
        ext_dir = os.path.normpath(os.path.join(SERVER, "..", "extension"))
        pjs_txt = open(os.path.join(ext_dir, "popup.js"), encoding="utf-8").read()
        pcss_txt = open(os.path.join(ext_dir, "popup.css"), encoding="utf-8").read()
        check("插件弹窗模块清单同用 v5 结构分析卡片",
              all(k in pjs_txt for k in ("v5st-reg", "v5reg-tog", "结构分析结果", "v5st-callout"))
              and "mod-cb" not in pjs_txt
              and all(k in pcss_txt for k in (".v5st-reg", ".v5reg-tog", ".v5st-callout")), "")
        check("插件弹窗：命中规则也直接展示全部模块并按规则预选，可整卡点击切换 / 可更新规则",
              all(k in pjs_txt for k in ("S.mode = 'hit'; S.view = 'modules'", "hit: { head: '已命中站点规则'",
                                         "点击卡片或按钮切换采用 / 排除", 'aria-pressed="${on ?', "t.closest('.v5st-reg')",
                                         "同时更新站点规则", "data-keep"))
              and ".v5st-reg:hover" in pcss_txt and ".v5st-reg code" in pcss_txt, "")

        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("开启出站总开关", r.status_code == 200 and r.json()["settings"]["outbound_enabled"] is True, r.text[:120])

        # ---------- 1) 嗅探：模块清单 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/docpage", "library_id": std_id})
        d = r.json() if r.status_code == 200 else {}
        check("docpage 嗅探 200", r.status_code == 200 and d.get("title", "").startswith("模块清单测试文章"), r.text[:200])
        sid1 = d.get("sniff_id", "")
        mods = d.get("modules") or {}
        items = mods.get("items") or []
        check("modules schema / structure_key / site / site_label / total",
              mods.get("schema") == "guixu.modules/1.0" and bool(re.match(r"^[0-9a-f]{16}$", mods.get("structure_key", "")))
              and mods.get("site") == "127.0.0.1" and mods.get("site_label") == "归墟测试站"
              and mods.get("total") == len(items) and len(items) >= 6, {k: mods.get(k) for k in ("schema", "structure_key", "site", "site_label", "total")})
        ids = [it["id"] for it in items]
        check("模块编号 mNN 连续且唯一", ids == [f"m{i:02d}" for i in range(1, len(items) + 1)], ids)
        check("分组含 main / extra / header / footer 且 id 全覆盖",
              set(g["key"] for g in mods.get("groups", [])) == {"main", "extra", "header", "footer"}
              and sorted(sum([g["ids"] for g in mods.get("groups", [])], [])) == sorted(ids), mods.get("groups"))
        kinds = [it["kind"] for it in items]
        check("识别到 heading / text / image / md / pdf / table 等模块",
              all(k in kinds for k in ("heading", "text", "image", "md", "pdf", "table")), kinds)
        byk = {}
        for it in items:
            byk.setdefault(it["kind"], []).append(it)
        check("正文类与嵌入文档默认采用（keep/default_keep=True）",
              all(it["keep"] and it["default_keep"] for k in ("heading", "text", "image", "md", "pdf", "table") for it in byk.get(k, []))
              and len(byk.get("pdf", [])) >= 1 and len(byk.get("md", [])) >= 2, {k: [(x["id"], x["keep"]) for x in v] for k, v in byk.items()})
        check("嵌入 Markdown / PDF 模块带 attachment 与内嵌标记",
              any(it.get("attachment", {}).get("ext") == "md" and it["kind"] == "md" for it in items)
              and any(it.get("attachment", {}).get("ext") == "pdf" and it["kind"] == "pdf" for it in items),
              [(it["id"], it["kind"], it.get("attachment")) for it in items if it.get("attachment")])
        check("页头 / 页脚 / 评论区默认排除",
              all(not it["keep"] and not it["default_keep"] for it in items if it["group"] in ("header", "footer", "extra"))
              and any(it["group"] == "extra" for it in items)
              and any(it["group"] == "header" for it in items), [(it["id"], it["group"], it["kind"], it["keep"]) for it in items])
        check("每个模块都有标题 / 摘要 / 选择器 / 理由",
              all(it.get("title") and it.get("summary") and it.get("selector") and it.get("reason") for it in items),
              [it["id"] for it in items if not (it.get("selector") and it.get("reason"))])
        check("默认统计 kept / excluded 与 keep 一致",
              mods.get("kept") == sum(1 for it in items if it["keep"]) and mods.get("excluded") == len(items) - mods.get("kept"), (mods.get("kept"), mods.get("excluded")))
        check("规则命名建议：站点名 + 提取模块",
              (mods.get("suggested_name") or "").startswith("归墟测试站-") and mods.get("suggested_name", "").endswith("提取"), mods.get("suggested_name"))
        rule0 = d.get("rule") or {}
        check("首次嗅探未命中规则（rule.matched False）",
              rule0.get("matched") is False and not rule0.get("rule_id") and not os.path.exists(os.path.join(core.root, "设置", "嗅探规则库.json")), rule0)
        sniff_file = os.path.join(core.root, "嗅探", sid1 + ".json")
        check("嗅探结果落盘且含 modules",
              os.path.isfile(sniff_file) and "modules" in open(sniff_file, encoding="utf-8").read(), sniff_file)
        check("嗅探规则库不落在 嗅探/ 目录",
              not os.path.exists(os.path.join(core.root, "嗅探", "嗅探规则库.json")) and not os.path.exists(os.path.join(core.root, "嗅探规则库.json")), core.root)

        # ---------- 2) 按勾选模块抓取 ----------
        heading_ids = [it["id"] for it in items if it["kind"] == "heading"]
        text_ids = [it["id"] for it in items if it["kind"] == "text"]
        chosen = heading_ids[:1] + text_ids[:2]
        r = c.post("/api/v1/capture/web", json={"url": base + "/docpage", "library_id": std_id, "module_ids": chosen,
                                                "sniff_id": sid1, "category": "模块抽取"})
        cap1 = r.json() if r.status_code == 201 else {}
        check("按勾选模块抓取 201", r.status_code == 201 and cap1.get("status") == "created", r.text[:300])
        iid1 = (cap1.get("item") or {}).get("id")
        got = c.get("/api/v1/items/" + str(iid1)).json()["item"] if iid1 else {}
        body1 = got.get("body") or ""
        check("抓取正文只含勾选模块内容（标题 + 前两段）",
              "模块清单测试文章：甲版" in body1 and "第一段正文" in body1 and "第二段正文" in body1, body1[:300])
        check("未勾选的模块内容未入库（图片 / Markdown 块 / 表格 / 内嵌附件 / 评论区 / 页脚 / 页头导航）",
              all(x not in body1 for x in ("样张图", "UNIQUE_MD_SRC", "UNIQUE_ATTACH_MD", "组别", "UNIQUE_COMMENT", "UNIQUE_FOOTER", "产品中心")), body1)
        rep1 = cap1.get("modules") or {}
        check("抓取返回 modules 报告（source=selection / selected / structure_key）",
              rep1.get("source") == "selection" and [x["id"] for x in rep1.get("selected", [])] == chosen
              and rep1.get("structure_key") == mods.get("structure_key"), rep1)
        check("抓取落盘 capture.modules 报告与返回值一致",
              ((cap1.get("capture") or {}).get("modules") or {}).get("source") == "selection"
              and ((cap1.get("capture") or {}).get("modules") or {}).get("selected") == rep1.get("selected"),
              (cap1.get("capture") or {}).get("modules"))
        logs = c.get("/api/v1/logs?limit=40").json().get("logs") or []
        fd = next((x for x in logs if x["action"] == "web_fetch_done" and (x.get("detail") or {}).get("chars")), None)
        check("抓取日志 web_fetch_done 记录 modules_selected / structure_key",
              bool(fd) and (fd.get("detail") or {}).get("modules_selected") == len(chosen)
              and (fd.get("detail") or {}).get("structure_key") == mods.get("structure_key"), fd)

        # 勾选内嵌 Markdown 附件（iframe）+ Markdown 内容块 + PDF 附件
        md_items = [it for it in items if it["kind"] == "md"]
        pdf_ids = [it["id"] for it in items if it["kind"] == "pdf"]
        sel2 = heading_ids[:1] + text_ids[:1] + [x["id"] for x in md_items] + pdf_ids[:1]
        r = c.post("/api/v1/capture/web", json={"url": base + "/docpage", "library_id": std_id, "module_ids": sel2,
                                                "on_duplicate": "new", "category": "模块抽取"})
        cap2 = r.json() if r.status_code == 201 else {}
        check("勾选 Markdown / PDF 模块抓取 201", r.status_code == 201 and cap2.get("status") == "created", r.text[:300])
        body2 = (c.get("/api/v1/items/" + str(cap2.get("item", {}).get("id"))).json().get("item", {}) or {}).get("body", "") if cap2.get("item") else ""
        check("Markdown 内容块内容进入正文", "UNIQUE_MD_SRC" in body2, body2[:300])
        check("内嵌 Markdown 文档被下载并拼接（附件小节 + 内容）",
              "UNIQUE_ATTACH_MD" in body2 and "附件：" in body2, body2[-400:])
        att_rep = (cap2.get("modules") or {}).get("attachments") or []
        check("modules.attachments 报告含 Markdown 附件成功记录",
              any(x.get("ok") and x.get("ext") == "md" and x.get("chars", 0) > 0 for x in att_rep)
              and any(x.get("ext") == "pdf" for x in att_rep), att_rep)

        # 错误分支
        r = c.post("/api/v1/capture/web", json={"url": base + "/docpage", "library_id": std_id, "module_ids": chosen + ["m99"], "on_duplicate": "new"})
        check("未知模块编号 → 409 modules_mismatch", r.status_code == 409 and r.json()["error"]["code"] == "modules_mismatch"
              and "m99" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/capture/web", json={"url": base + "/docpage", "library_id": std_id, "module_ids": [], "on_duplicate": "new"})
        check("空模块数组 → 400 提示至少勾选一个", r.status_code == 400 and "至少勾选一个" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/capture/web", json={"url": base + "/docpage", "library_id": std_id, "module_ids": "m01", "on_duplicate": "new"})
        check("module_ids 非数组 → 400", r.status_code == 400 and "数组" in r.json()["error"]["message"], r.text[:200])

        # ---------- 3) 站点规则库：录入 ----------
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1, "adopted": chosen, "name": ""})
        sv = r.json() if r.status_code == 200 else {}
        check("保存规则 200 且按采用集自动命名（标题+正文 → 正文提取）", r.status_code == 200 and sv.get("ok") is True
              and sv.get("replaced") is False and sv.get("name") == "归墟测试站-正文提取" and sv.get("adopted") == chosen, r.text[:300])
        rule = sv.get("rule") or {}
        rid = rule.get("rule_id", "")
        check("规则字段齐全（rule_id/name/site/structure_key/adopted/excluded/page_type/example_url）",
              bool(re.match(r"^sr_[0-9a-f]{8}$", rid)) and rule.get("site") == "127.0.0.1"
              and rule.get("structure_key") == mods.get("structure_key") and rule.get("adopted") == chosen
              and sorted(rule.get("excluded") or []) == sorted(set(ids) - set(chosen))
              and (rule.get("page_type") or {}).get("key") == "article" and rule.get("example_url", "").endswith("/docpage"),
              rule)
        rules_path = os.path.join(core.root, "设置", "嗅探规则库.json")
        saved = {}
        if os.path.isfile(rules_path):
            saved = __import__("json").load(open(rules_path, encoding="utf-8"))
        check("规则落盘 设置/嗅探规则库.json（schema / 1 条）",
              os.path.isfile(rules_path) and saved.get("schema") == "guixu.sniff.rules/1.0" and len(saved.get("rules") or []) == 1
              and saved["rules"][0]["rule_id"] == rid, saved)
        logs = c.get("/api/v1/logs?limit=20").json().get("logs") or []
        lsv = next((x for x in logs if x["action"] == "sniff_rule_save"), None)
        check("录入规则记日志 sniff_rule_save（含 rule_id / adopted 数）",
              bool(lsv) and (lsv.get("detail") or {}).get("rule_id") == rid
              and (lsv.get("detail") or {}).get("adopted") == len(chosen), lsv)

        # ---------- 4) 同结构页面自动套用规则 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/docpage2", "library_id": std_id})
        d2 = r.json() if r.status_code == 200 else {}
        mods2 = d2.get("modules") or {}
        rule2 = d2.get("rule") or {}
        sid2 = d2.get("sniff_id", "")
        items2 = mods2.get("items") or []
        check("同站点同结构再次嗅探命中规则", rule2.get("matched") is True and rule2.get("rule_id") == rid
              and rule2.get("name") == rule.get("name"), rule2)
        check("命中后 keep 按规则采用集覆盖并重算 kept/excluded",
              [it["id"] for it in items2 if it["keep"]] == chosen and mods2.get("kept") == len(chosen)
              and mods2.get("excluded") == len(items2) - len(chosen)
              and mods2.get("structure_key") == mods.get("structure_key"), [(it["id"], it["kind"], it["keep"]) for it in items2])
        logs = c.get("/api/v1/logs?limit=10").json().get("logs") or []
        sd = next((x for x in logs if x["action"] == "sniff_done"), None)
        check("嗅探完成日志带 modules / rule_matched / rule_id",
              bool(sd) and (sd.get("detail") or {}).get("modules_kept") == len(chosen)
              and (sd.get("detail") or {}).get("rule_matched") is True and (sd.get("detail") or {}).get("rule_id") == rid, sd)
        check("按命中规则直接抓取（不传 module_ids 仍按整页默认抓取）",
              c.post("/api/v1/capture/web", json={"url": base + "/docpage2", "library_id": std_id, "on_duplicate": "new"}).status_code == 201)

        # ---------- 5) 同结构覆盖更新 / 仅给 excluded ----------
        header_footer = [it["id"] for it in items if it["group"] in ("header", "footer")]
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid2, "excluded": header_footer, "name": "我的自定义规则"})
        sv2 = r.json() if r.status_code == 200 else {}
        check("仅给 excluded → adopted 取补集并覆盖同名结构规则",
              r.status_code == 200 and sv2.get("replaced") is True and (sv2.get("rule") or {}).get("rule_id") == rid
              and sv2.get("name") == "我的自定义规则" and sorted(sv2.get("adopted") or []) == sorted(set(ids) - set(header_footer))
              and sorted(sv2.get("excluded") or []) == sorted(header_footer) and sv2.get("rules_count") == 1, r.text[:300])
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1})
        sv3 = r.json() if r.status_code == 200 else {}
        check("采用/排除都省略 → 取嗅探默认 keep 集",
              r.status_code == 200 and (sv3.get("rule") or {}).get("rule_id") == rid
              and (sv3.get("rule") or {}).get("adopted") == [it["id"] for it in items if it["default_keep"]], r.text[:240])

        # ---------- 6) 规则库错误分支与不同结构不命中 ----------
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1, "adopted": ["m01", "x88"]})
        check("采用列表含未知编号 → 400", r.status_code == 400 and "未知的模块编号" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1, "adopted": "m01"})
        check("采用列表非数组 → 400", r.status_code == 400 and "数组" in r.json()["error"]["message"], r.text[:200])
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": "sn_20260101_000000_abcdef"})
        check("嗅探记录不存在 → 404 sniff_not_found", r.status_code == 404 and r.json()["error"]["code"] == "sniff_not_found", r.text[:200])
        r = c.post("/api/v1/sniff", json={"url": base + "/plain", "library_id": std_id})
        dp = r.json() if r.status_code == 200 else {}
        check("不同结构页面不命中规则（structure_key 不同）",
              dp.get("modules", {}).get("structure_key") != mods.get("structure_key")
              and (dp.get("rule") or {}).get("matched") is False, (dp.get("modules", {}).get("structure_key"), dp.get("rule")))
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1, "adopted": chosen, "excluded": chosen})
        check("同一编号同时出现在 adopted 与 excluded → 采用优先", r.status_code == 200
              and (r.json().get("rule") or {}).get("adopted") == chosen and (r.json().get("rule") or {}).get("excluded") == []
              if r.status_code == 200 else True, r.text[:200])
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": sid1, "adopted": [], "excluded": []})
        check("采用与排除都为空 → 400", r.status_code == 400 and "至少" in r.json()["error"]["message"], r.text[:200])

        # ---------- 7) 全页模块结构：正文之外的区域也全部列出；命中规则按规则预选状态 ----------
        r = c.post("/api/v1/sniff", json={"url": base + "/fullpage", "library_id": std_id})
        df = r.json() if r.status_code == 200 else {}
        mf = df.get("modules") or {}
        itemsf = mf.get("items") or []
        rf = df.get("rule") or {}
        check("全页页嗅探 200 且未误命中旧规则", r.status_code == 200 and rf.get("matched") is False
              and mf.get("structure_key") != mods.get("structure_key"), (r.status_code, rf))
        groupsf = {g["key"] for g in (mf.get("groups") or [])}
        titlesf = [it["title"] for it in itemsf]
        check("正文之外的页面区域也全部列出（横幅 / 相关推荐 / 广告 / 页头 / 页脚）",
              {"header", "main", "extra", "other", "footer"}.issubset(groupsf)
              and "横幅 / 首屏区" in titlesf and "相关推荐区" in titlesf and "广告 / 推广位" in titlesf
              and "页脚版权区" in titlesf and "顶部菜单栏" in titlesf, [(it["id"], it["group"], it["kind"], it["title"]) for it in itemsf])
        otherf = [it for it in itemsf if it["group"] in ("other", "extra")]
        check("正文外区域 / 广告位默认排除，正文类模块仍默认采用（默认采集行为不变）",
              bool(otherf) and all(not it["keep"] and not it["default_keep"] for it in otherf)
              and all(it["keep"] and it["default_keep"] for it in itemsf if it["group"] == "main")
              and mf.get("kept") == len([it for it in itemsf if it["group"] == "main"]), [(it["id"], it["group"], it["keep"]) for it in itemsf])
        herof = next(it for it in itemsf if it["title"] == "横幅 / 首屏区")
        relf = next(it for it in itemsf if it["title"] == "相关推荐区")
        adf = next(it for it in itemsf if it["kind"] == "ad")
        adoptedf = [it["id"] for it in itemsf if it["group"] == "main"] + [herof["id"], relf["id"]]
        r = c.post("/api/v1/sniff/rules", json={"sniff_id": df.get("sniff_id"), "adopted": adoptedf, "name": "全页测试站-全页规则"})
        svf = r.json() if r.status_code == 200 else {}
        check("全页模块规则保存 200（可采用正文外区域，广告位保持排除）",
              r.status_code == 200 and (svf.get("rule") or {}).get("adopted") == adoptedf
              and adf["id"] in ((svf.get("rule") or {}).get("excluded") or []), r.text[:240])
        r = c.post("/api/v1/sniff", json={"url": base + "/fullpage", "library_id": std_id})
        df2 = r.json() if r.status_code == 200 else {}
        mf2 = df2.get("modules") or {}
        itemsf2 = mf2.get("items") or []
        rf2 = df2.get("rule") or {}
        check("再次嗅探命中规则：全部模块仍完整列出（含被排除的页头 / 页脚 / 广告）",
              rf2.get("matched") is True and [it["id"] for it in itemsf2] == [it["id"] for it in itemsf]
              and all(k in [it["title"] for it in itemsf2] for k in ("顶部菜单栏", "页脚版权区", "广告 / 推广位", "横幅 / 首屏区", "相关推荐区")),
              [(it["id"], it["title"], it["keep"]) for it in itemsf2])
        check("命中规则后所有模块按规则预选状态（采用集 = 规则 adopted，其余全部排除）",
              [it["id"] for it in itemsf2 if it["keep"]] == adoptedf
              and mf2.get("kept") == len(adoptedf) and mf2.get("excluded") == len(itemsf2) - len(adoptedf)
              and all(not it["keep"] for it in itemsf2 if it["id"] == adf["id"] or it["group"] in ("header", "footer")),
              [(it["id"], it["title"], it["keep"]) for it in itemsf2])
        r = c.post("/api/v1/capture/web", json={"url": base + "/fullpage", "library_id": std_id, "on_duplicate": "new",
                                                "module_ids": adoptedf, "category": "全页抽取"})
        capf = r.json() if r.status_code == 201 else {}
        bodyf = (c.get("/api/v1/items/" + str((capf.get("item") or {}).get("id"))).json().get("item", {}) or {}).get("body", "") if capf.get("item") else ""
        check("按规则勾选含正文外区域抓取：横幅 / 相关推荐入库，广告位 / 页头 / 页脚不入库",
              r.status_code == 201 and "全页模块结构测试正文" in bodyf and "首屏宣传文案" in bodyf and "推荐一" in bodyf
              and "UNIQUE_AD" not in bodyf and "UNIQUE_FULL_FOOTER" not in bodyf, bodyf[:400])

        # 规则不改动 嗅探/ 落盘文件
        sniff_files = sorted(os.listdir(os.path.join(core.root, "嗅探")))
        check("嗅探目录只含嗅探记录（规则不落此目录）",
              all(x.startswith("sn_") and x.endswith(".json") for x in sniff_files) and len(sniff_files) == 5, sniff_files)

        # 日志哈希链完好
        health = c.get("/api/v1/health").json()
        check("健康检查正常（日志链校验通过）", health.get("ok") is True and health["stats"]["log_chain"]["ok"] is True, health.get("stats"))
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
