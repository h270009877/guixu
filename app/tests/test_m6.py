# -*- coding: utf-8 -*-
"""归墟 v0.7 · M6 自动化测试：剪贴板/AI 问答入库、图文知识笔记导出、备份中心、.kbpack 导出/导入、启动脚本。

运行：app/.venv/Scripts/python app/tests/test_m6.py
"""
import base64
import io
import json
import os
import re
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig, APP_VERSION           # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import notes as notes_svc                # noqa: E402

PASS, FAIL = [], []
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _rewrite_zip(raw, mutate):
    zin = zipfile.ZipFile(io.BytesIO(raw))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            data = mutate(n, zin.read(n))
            if data is None:
                continue
            zout.writestr(n, data)
    return out.getvalue()


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def main():
    data = tempfile.mkdtemp(prefix="gx_m6_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    extra_tmp = []
    try:
        # ================= 版本与静态资源 =================
        h = c.get("/api/v1/health").json()
        check("health 版本与 config.APP_VERSION 一致", h["version"] == APP_VERSION, h)
        idx_html = c.get("/").text
        js_txt = _gx_web_js(os.path.join(REPO, "app", "web"))
        css_txt = c.get("/app.css").text
        check("首页版本 v0.20.0 且含文本入库按钮", "v0.20.0" in idx_html and 'id="btnNote"' in idx_html, idx_html[:200])
        check("app.js 含 M6 关键函数", all(k in js_txt for k in
              ("openNoteModal", "exportNoteHtml", "loadBackupList", "exportKbpack", "importKbpack", "note_capture_start")), "")
        check("app.css 含 v0.7 样式", ".bk-row" in css_txt and ".bk-out" in css_txt, "")
        check("index.html 注释/资源版本一致", "0.6.0" not in idx_html and "0.6.0" not in js_txt.split("\n")[0], js_txt.split("\n")[0])
        check("界面 v5 对齐：圆角窗口 + 侧栏导航 + 胶囊搜索 + Logo",
              all(k in idx_html for k in ('class="app" id="appWin"', 'class="sidebar"', 'id="sideNav"', 'class="titlebar"',
                                          'id="v5Title"', 'id="btnAll"', 'id="btnGraph"', 'src="/logo.png"',
                                          'class="v5n-import"', 'id="sideLibName"', 'id="sideLibKind"')), "")
        check("界面 v5 对齐：app.css / app.js 含 v5 外壳与标题联动",
              all(k in css_txt for k in (".app {", ".v5n-item.on", ".v5n-store", ".titlebar .search", "#v5Title"))
              and all(k in js_txt for k in ("function updateShell", "function renderSideStore", "btnAll", "btnGraph")), "")
        r_logo = c.get("/logo.png")
        check("界面 v5 对齐：Logo 可访问且为 PNG", r_logo.status_code == 200 and r_logo.content[:8] == b"\x89PNG\r\n\x1a\n", r_logo.status_code)

        # ================= 启动脚本 =================
        bat_p = os.path.join(REPO, "run.bat")
        sh_p = os.path.join(REPO, "run.sh")
        bat_txt = open(bat_p, encoding="utf-8").read() if os.path.isfile(bat_p) else ""
        sh_txt = open(sh_p, encoding="utf-8").read() if os.path.isfile(sh_p) else ""
        check("run.bat 存在且指向 app\\server\\main.py", bool(bat_txt) and "@echo off" in bat_txt and "app\\server\\main.py" in bat_txt, bat_txt[:120])
        check("run.bat 优先使用虚拟环境解释器", "app\\.venv\\Scripts\\python.exe" in bat_txt and "if not exist" in bat_txt, bat_txt)
        check("run.sh 存在且可执行语法", sh_txt.startswith("#!/usr/bin/env bash") and "exec" in sh_txt and "app/server/main.py" in sh_txt, sh_txt[:160])

        # ================= 基础数据 =================
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        std_id = std["library_id"]
        sens = next(l for l in libs if l["mode"] == "sensitive")
        sens_id = sens["library_id"]
        std_items0 = c.get("/api/v1/items", params={"library_id": std_id}).json()["items"]
        by_title0 = {it["title"]: it for it in std_items0}
        temu = by_title0["Temu 家电类目合规要点"]

        # ================= 文本入库（剪贴板 / AI 问答） =================
        clip_text = "剪贴板摘录测试：这是从剪贴板粘贴的要点。\n\n- [ ] 待办一\n- 要点二\n"
        r = c.post("/api/v1/capture/note", json={"text": clip_text})
        d = r.json()
        check("剪贴板入库返回 201 + created", r.status_code == 201 and d.get("status") == "created" and d.get("channel") == "clipboard", d)
        clip = d.get("item") or {}
        check("剪贴板入库默认分类/主题/标签/类型",
              clip.get("category") == "阅读剪藏" and clip.get("topic") == "剪贴板" and clip.get("tags") == ["剪贴板"] and clip.get("type") == "note", clip)
        check("剪贴板 source.kind=clipboard 且标签文案", (clip.get("source") or {}).get("kind") == "clipboard" and (clip.get("source") or {}).get("label") == "剪贴板摘录", clip.get("source"))
        check("标题自动取首行且截断", clip.get("title", "").startswith("剪贴板摘录测试") and len(clip.get("title", "")) <= 40, clip.get("title"))
        clip_dir = core._path_of(clip["id"])
        raw_p = os.path.join(clip_dir, "扩展", "剪贴板原文.txt")
        check("剪贴板原文另存 扩展/剪贴板原文.txt", os.path.isfile(raw_p) and open(raw_p, encoding="utf-8").read() == clip_text, raw_p)
        check("capture 返回体含 capture 摘要", (d.get("capture") or {}).get("chars") == len(clip_text.strip() + "\n") and (d.get("capture") or {}).get("source_kind") == "clipboard", d.get("capture"))

        ai_text = ("# AI 问答入库测试\n\n**结论**：必须先验收白底图，再谈精修。\n\n"
                   "## 一、判定标准\n- 白底 RGB 不低于 250\n- 边缘不得出现灰边\n\n"
                   "## 二、返工提醒\n出现结构变形直接退回返工。\n")
        r = c.post("/api/v1/capture/note", json={"text": ai_text, "source_kind": "ai", "split_sections": True,
                                                 "tags": "AI 问答, 精修，验收", "author": "测试助手"})
        d = r.json()
        check("AI 问答入库 201 + channel=ai", r.status_code == 201 and d.get("channel") == "ai", d)
        ai_it = d.get("item") or {}
        check("AI 默认分类/主题/标签", ai_it.get("category") == "AI 问答" and ai_it.get("topic") == "AI 问答", ai_it)
        check("自定义标签按中英文逗号拆分", ai_it.get("tags") == ["AI 问答", "精修", "验收"], ai_it.get("tags"))
        check("AI source.kind=ai + author", (ai_it.get("source") or {}).get("kind") == "ai" and (ai_it.get("source") or {}).get("author") == "测试助手", ai_it.get("source"))
        check("split_sections 拆出元素（>=2）", len(ai_it.get("elements") or []) >= 2 and len(d["capture"]["elements"] if isinstance(d["capture"]["elements"], list) else []) >= 0, ai_it.get("elements"))
        check("capture.elements 为数量", d["capture"]["elements"] == len(ai_it.get("elements") or []) and d["capture"]["elements"] >= 2, d.get("capture"))
        check("AI 原文另存 扩展/AI问答原文.txt", os.path.isfile(os.path.join(core._path_of(ai_it["id"]), "扩展", "AI问答原文.txt")), "")
        ai_get = c.get("/api/v1/items/" + ai_it["id"]).json()["item"]
        check("入库条目 source.kind=ai 持久化", (ai_get.get("source") or {}).get("kind") == "ai", ai_get.get("source"))
        chain_ok = core.verify_chain(os.path.join(core._path_of(ai_it["id"]), "操作日志.jsonl"))
        evs = [json.loads(x) for x in open(os.path.join(core._path_of(ai_it["id"]), "操作日志.jsonl"), encoding="utf-8") if x.strip()]
        check("入库条目操作日志哈希链通过且含 capture 事件", chain_ok.get("ok") and any(e.get("action") == "capture" for e in evs), chain_ok)

        r = c.post("/api/v1/capture/note", json={"text": "自定义标题与元信息\n正文", "source_kind": "clipboard",
                                                 "title": "我的剪贴笔记", "category": "项目资料", "topic": "测试主题",
                                                 "tags": ["A", "B"], "url": "https://example.com/a", "site": "Example"})
        d = r.json()
        it_custom = d.get("item") or {}
        check("自定义标题/分类/主题/标签/URL 生效",
              it_custom.get("title") == "我的剪贴笔记" and it_custom.get("category") == "项目资料" and it_custom.get("topic") == "测试主题"
              and it_custom.get("tags") == ["A", "B"] and (it_custom.get("source") or {}).get("url") == "https://example.com/a"
              and (it_custom.get("source") or {}).get("site") == "Example", it_custom)

        r = c.post("/api/v1/capture/note", json={"text": "   \n  "})
        check("空文本 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:200])
        r = c.post("/api/v1/capture/note", json={"source_kind": "ai"})
        check("缺 text → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:200])
        r = c.post("/api/v1/capture/note", json={"text": "合法文本", "source_kind": "web"})
        check("非法 source_kind → 400 bad_source_kind", r.status_code == 400 and r.json()["error"]["code"] == "bad_source_kind", r.text[:200])
        r = c.post("/api/v1/capture/note", json={"text": "x" * 500001})
        check("超长文本（>50 万字符）→ 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:200])

        r = c.post("/api/v1/capture/note", json={"text": "私密笔记内容", "source_kind": "clipboard", "security_level": "private"})
        check("私密级未确认 → 409 confirm_required", r.status_code == 409 and r.json()["error"]["code"] == "confirm_required", r.text[:200])
        r = c.post("/api/v1/capture/note", json={"text": "私密笔记内容", "source_kind": "clipboard", "security_level": "private", "confirm_sensitive": True})
        dpriv = r.json()
        priv_it = dpriv.get("item") or {}
        check("私密级确认后入库并归入敏感库", r.status_code == 201 and priv_it.get("security_level") == "private" and priv_it.get("library_mode") == "sensitive", dpriv)

        acts = [l["action"] for l in core.logs(limit=500)]
        check("日志含 note_capture_start 与 note_capture_done", acts.count("note_capture_start") >= 2 and acts.count("note_capture_done") >= 2, acts[:20])
        done_log = next((l for l in core.logs(limit=500) if l["action"] == "note_capture_done" and (l.get("detail") or {}).get("channel") == "ai"), None)
        check("note_capture_done 明细含 channel=ai 与 ok", bool(done_log) and done_log["detail"].get("ok") is True, done_log)

        # ================= 图文知识笔记导出 =================
        rich_body = """# 图文笔记导出测试

这是一段 **加粗** 与 `行内代码`，以及 [链接](https://example.com/doc)。

## 表格

| 项目 | 要求 |
| --- | --- |
| 白底 | RGB ≥ 250 |
| 边缘 | 无灰边 |

## 待办

- [ ] 未完成项
- [x] 已完成项
- 普通列表项

1. 第一步
2. 第二步

> 引用一句话

```python
print("hello")
```

---

![示意图](附件/diagram.png)

![外链图](https://example.com/pic.png)

![缺失图](附件/不存在.png)
"""
        rich = core.create_item(std_id, "图文笔记导出测试", rich_body, "设计规范", "图文导出", ["图文", "导出"],
                                type="note", source={"kind": "note", "label": "测试来源", "url": "https://example.com/source"},
                                extras={"附件/diagram.png": PNG_1X1})
        r = c.get("/api/v1/items/" + rich["id"] + "/note", params={"format": "html"})
        nd = r.json()
        html = nd.get("content") or ""
        check("图文笔记导出 200 且返回 html", r.status_code == 200 and nd.get("format") == "html_note" and "text/html" in (nd.get("mime") or ""), nd)
        check("文件名与大小/ sha256", nd.get("filename", "").endswith("_图文笔记.html") and nd.get("size") == len(html.encode("utf-8")) and str(nd.get("sha256", "")).startswith("sha256:"), nd.get("filename"))
        check("HTML 含标题与结构化正文",
              "<!DOCTYPE html>" in html and "图文笔记导出测试" in html and "<table>" in html and "<pre><code" in html
              and "☐ 未完成项" in html and "☑ 已完成项" in html and "<blockquote>" in html and "<hr>" in html, "")
        check("HTML 含加粗/行内代码/链接/有序列表",
              "<strong>加粗</strong>" in html and "<code>行内代码</code>" in html and 'href="https://example.com/doc"' in html
              and "<ol>" in html and "第一步" in html, "")
        check("本地图片内嵌 data URI", ("data:image/png;base64," in html) and nd["images"]["embedded"] == 1, nd.get("images"))
        check("外链图片保留外链并计数", 'src="https://example.com/pic.png"' in html and nd["images"]["external"] == 1, nd.get("images"))
        check("缺失图片显示占位并计数", "图片未随条目保存" in html and nd["images"]["broken"] == 1, nd.get("images"))
        check("HTML 自包含无脚本且含版本页脚", "<script" not in html.lower() and ("由 归墟 v%s 导出" % APP_VERSION) in html and "<style>" in html, "")
        check("HTML 含来源与原文链接", "测试来源" in html and "https://example.com/source" in html and "原文链接" in html, "")

        r = c.get("/api/v1/items/" + rich["id"] + "/note", params={"format": "pdf"})
        check("不支持的格式 → 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c.get("/api/v1/items/kb_不存在/note")
        check("不存在的条目 → 404", r.status_code == 404, r.text[:160])

        # 总结页存在时导出带摘要
        gs = c.post(f"/api/v1/items/{rich['id']}/summary", json={"action": "generate"})
        check("富文本条目生成总结页成功", gs.status_code == 200 and gs.json().get("present") is True, gs.text[:200])
        nd2 = c.get("/api/v1/items/" + rich["id"] + "/note").json()
        check("导出 HTML 嵌入总结页摘要", "总结页摘要" in (nd2.get("content") or "") and "一句话：" in nd2["content"], "")

        # 受保护条目拒绝导出
        wl = c.post(f"/api/v1/items/{temu['id']}/whitelist", json={"reason": "M6 测试"})
        check("Temu 加入白名单受保护", wl.status_code == 200 and wl.json()["item"]["protected"] is True, wl.text[:160])
        r = c.get(f"/api/v1/items/{temu['id']}/note")
        check("受保护条目导出图文笔记 → 403 export_blocked", r.status_code == 403 and r.json()["error"]["code"] == "export_blocked", r.text[:200])
        # 敏感库条目拒绝导出
        sens_item = c.get("/api/v1/items", params={"library_id": sens_id}).json()["items"][0]
        r = c.get(f"/api/v1/items/{sens_item['id']}/note")
        check("敏感库条目导出图文笔记 → 403 export_blocked", r.status_code == 403 and r.json()["error"]["code"] == "export_blocked", r.text[:200])
        logs_now = core.logs(limit=500)
        check("导出拦截与导出成功均有日志",
              any(l["action"] == "export_blocked" and (l.get("detail") or {}).get("format") == "html_note" for l in logs_now)
              and any(l["action"] == "export_ok" and (l.get("detail") or {}).get("format") == "html_note" for l in logs_now), "")

        # md_to_html / _derive_title 单元级
        unit_html, uctx = notes_svc.md_to_html("- [x] 完成\n- [ ] 未完成\n\n> 引用\n\n---\n\n### 小标题\n\n~~x~~ `code`", tempfile.mkdtemp(prefix="gx_md_"))
        check("md_to_html 复选框/引用/分隔线/小标题", "☑ 完成" in unit_html and "☐ 未完成" in unit_html and "<blockquote>" in unit_html and "<hr>" in unit_html and "<h4>" in unit_html, unit_html)
        check("md_to_html 无图片时计数为 0", uctx["embedded"] == 0 and uctx["external"] == 0 and uctx["broken"] == 0, uctx)
        check("_derive_title 去 Markdown 标记并截断", notes_svc._derive_title("## **标题** 内容\n正文") .startswith("标题") and len(notes_svc._derive_title("长" * 80)) <= 40, notes_svc._derive_title("## **标题** 内容\n正文"))

        # ================= 备份中心 =================
        r = c.get("/api/v1/backup/list")
        check("初始备份列表为空", r.status_code == 200 and r.json()["count"] == 0 and r.json()["latest"] is None, r.text[:200])
        r = c.post("/api/v1/backup/verify", json={})
        check("无备份时校验 → 404 backup_not_found", r.status_code == 404 and r.json()["error"]["code"] == "backup_not_found", r.text[:160])

        r = c.post("/api/v1/backup/run", json={"reason": "manual", "label": "M6 自测"})
        b1 = r.json()
        v1 = b1.get("backup_version", "")
        check("运行备份 201 且版本号格式", r.status_code == 201 and bool(re.match(r"^\d{4}-\d{2}-\d{2}_v0001$", v1)), b1)
        check("备份摘要含文件数/字节/指纹", b1["backup"]["file_count"] >= 10 and b1["backup"]["total_bytes"] > 0 and str(b1["backup"]["fingerprint"]).startswith("sha256:") and b1["backup"]["app_version"] == APP_VERSION, b1.get("backup"))
        bdir = os.path.join(core.root, "备份", v1)
        check("版本目录结构：项目文件/ 备份清单/校验清单/已校验.ok",
              os.path.isdir(os.path.join(bdir, "项目文件")) and os.path.isfile(os.path.join(bdir, "备份清单.json"))
              and os.path.isfile(os.path.join(bdir, "校验清单.sha256")) and os.path.isfile(os.path.join(bdir, "已校验.ok")), os.listdir(bdir) if os.path.isdir(bdir) else "no dir")
        man = json.load(open(os.path.join(bdir, "备份清单.json"), encoding="utf-8"))
        paths = [f["path"] for f in man["files"]]
        check("清单 schema/版本/原因/父版本/排除说明",
              man["schema"] == "guixu.backup/1.0" and man["backup_version"] == v1 and man["reason"] == "manual"
              and man["label"] == "M6 自测" and man["parent_version"] is None and {x["path"] for x in man["excluded"]} >= {"备份", "临时", "索引"}, man.get("reason"))
        check("清单逐文件含 sha256/bytes/mtime", all(f.get("sha256", "").startswith("sha256:") and isinstance(f.get("bytes"), int) and f.get("mtime") for f in man["files"]), man["files"][:1])
        check("备份包含知识库与库清单", any(p.startswith("知识库/") and p.endswith("正文.md") for p in paths) and "库清单.json" in paths, paths[:6])
        check("备份排除 备份/ 临时/ 索引/", not any(p.startswith(("备份/", "临时/", "索引/")) for p in paths) and not any(p.startswith("项目文件") for p in paths), paths)
        check("清单计数与指纹自洽", man["file_count"] == len(man["files"]) and man["total_bytes"] == sum(f["bytes"] for f in man["files"])
              and str(man["manifest_sha256"]).startswith("sha256:"), man.get("file_count"))
        csum = open(os.path.join(bdir, "校验清单.sha256"), encoding="utf-8").read().strip().split("\n")
        check("校验清单行数 = 文件数 + 清单自身", len(csum) == man["file_count"] + 1 and csum[0].endswith("  备份清单.json") and "  项目文件/" in csum[1], csum[:2])
        okf = json.load(open(os.path.join(bdir, "已校验.ok"), encoding="utf-8"))
        check("已校验.ok 记录版本与指纹", okf["backup_version"] == v1 and okf["fingerprint"] == man["fingerprint"] and okf["schema"] == "guixu.backup.ok/1.0", okf)
        latest = json.load(open(os.path.join(core.root, "备份", "最新.json"), encoding="utf-8"))
        check("最新.json 指向当前版本", latest["backup_version"] == v1 and latest["fingerprint"] == man["fingerprint"], latest)
        led_ok = core.verify_chain(os.path.join(core.root, "备份", "备份记录.jsonl"))
        check("备份记录台账哈希链通过", led_ok.get("ok") and led_ok.get("events", 0) >= 1, led_ok)

        r = c.post("/api/v1/backup/verify", json={})
        vd = r.json()
        check("校验最新备份通过", r.status_code == 200 and vd["ok"] is True and vd["files_checked"] == man["file_count"]
              and all(vd["checks"].values()) and not vd["files_bad"] and not vd["missing"] and not vd["extra"], vd)
        check("校验返回版本与指纹", vd["backup_version"] == v1 and vd["fingerprint"] == man["fingerprint"] and vd.get("backup", {}).get("is_latest") is True, vd.get("backup"))
        r = c.post("/api/v1/backup/verify", json={})
        okf2 = json.load(open(os.path.join(bdir, "已校验.ok"), encoding="utf-8"))
        check("重复校验通过且记录复验次数", r.json()["ok"] is True and okf2.get("verify_count", 0) >= 2, okf2)

        r = c.get("/api/v1/backup/list")
        lst = r.json()
        check("备份列表包含 v1 且标记最新/已校验",
              lst["count"] == 1 and lst["latest"] == v1 and lst["backups"][0]["is_latest"] is True and lst["backups"][0]["verified"] is True
              and lst["backups"][0]["failed"] is False, lst)

        r = c.post("/api/v1/backup/run", json={"reason": "second"})
        b2 = r.json()
        v2 = b2.get("backup_version", "")
        check("第二次备份版本号递增且记录父版本", r.status_code == 201 and v2.endswith("_v0002") and b2["backup"]["parent_version"] == v1, b2.get("backup"))
        lst = c.get("/api/v1/backup/list").json()
        check("列表最新指向 v2 且 v1 不再最新", lst["latest"] == v2 and lst["count"] == 2 and lst["backups"][0]["backup_version"] == v2
              and lst["backups"][1]["is_latest"] is False, lst)
        bdir2 = os.path.join(core.root, "备份", v2)
        check("v2 备份不含 备份/ 目录内容", not any(f["path"].startswith("备份/") for f in json.load(open(os.path.join(bdir2, "备份清单.json"), encoding="utf-8"))["files"]), "")

        # 篡改 v1 文件 → 校验失败
        tamper = None
        for dp, _dns, fns in os.walk(os.path.join(bdir, "项目文件")):
            for fn in fns:
                if fn == "正文.md":
                    tamper = os.path.join(dp, fn)
                    break
            if tamper:
                break
        with open(tamper, "a", encoding="utf-8") as f:
            f.write("\ntampered\n")
        r = c.post("/api/v1/backup/verify", json={"backup_version": v1})
        tvd = r.json()
        check("篡改文件后校验失败并列出坏文件", r.status_code == 200 and tvd["ok"] is False and len(tvd["files_bad"]) >= 1
              and "正文.md" in tvd["files_bad"][0]["path"], tvd.get("files_bad"))
        check("失败写 校验失败.txt 并移除 已校验.ok",
              os.path.isfile(os.path.join(bdir, "校验失败.txt")) and not os.path.isfile(os.path.join(bdir, "已校验.ok"))
              and "未通过" in open(os.path.join(bdir, "校验失败.txt"), encoding="utf-8").read(), "")
        lst = c.get("/api/v1/backup/list").json()
        v1row = next(b for b in lst["backups"] if b["backup_version"] == v1)
        check("列表中 v1 显示校验失败", v1row["verified"] is False and v1row["failed"] is True, v1row)

        r = c.post("/api/v1/backup/verify", json={"backup_version": v2})
        check("未篡改的 v2 校验仍通过", r.json()["ok"] is True and r.json()["backup_version"] == v2, r.json().get("checks"))

        # 多余文件 / 缺失文件
        extra_p = os.path.join(bdir2, "项目文件", "多余文件.txt")
        open(extra_p, "w", encoding="utf-8").write("extra")
        tvd = c.post("/api/v1/backup/verify", json={"backup_version": v2}).json()
        check("未登记的多余文件 → 校验失败", tvd["ok"] is False and "多余文件.txt" in tvd.get("extra", []), tvd.get("extra"))
        os.remove(extra_p)
        tvd = c.post("/api/v1/backup/verify", json={"backup_version": v2}).json()
        check("移除多余文件后复验通过并清理失败标记", tvd["ok"] is True and not os.path.isfile(os.path.join(bdir2, "校验失败.txt"))
              and os.path.isfile(os.path.join(bdir2, "已校验.ok")), tvd.get("checks"))
        victim = None
        for dp, _dns, fns in os.walk(os.path.join(bdir2, "项目文件")):
            for fn in fns:
                victim = os.path.relpath(os.path.join(dp, fn), os.path.join(bdir2, "项目文件")).replace("\\", "/")
                break
            if victim:
                victim_full = os.path.join(dp, fn)
                break
        os.remove(victim_full)
        tvd = c.post("/api/v1/backup/verify", json={"backup_version": v2}).json()
        check("缺失文件 → 校验失败并列入 missing", tvd["ok"] is False and victim in tvd.get("missing", []), tvd.get("missing"))

        r = c.post("/api/v1/backup/verify", json={"backup_version": "2099-01-01_v0001"})
        check("校验不存在的版本 → 404", r.status_code == 404 and r.json()["error"]["code"] == "backup_not_found", r.text[:160])

        r = c.post("/api/v1/backup/run", json={"reason": "third"})
        v3 = r.json().get("backup_version", "")
        check("第三次备份成功（v0003）", r.status_code == 201 and v3.endswith("_v0003"), v3)
        b_acts = [l["action"] for l in core.logs(limit=800)]
        check("日志含 backup_run 与 backup_verify", b_acts.count("backup_run") >= 3 and b_acts.count("backup_verify") >= 5, b_acts[:30])
        chk_logs = [l for l in core.logs(limit=800) if l["action"] == "backup_verify" and (l.get("detail") or {}).get("ok") is False]
        check("校验失败日志记录 files_bad / missing",
              any((l.get("detail") or {}).get("files_bad", 0) >= 1 for l in chk_logs)
              and any((l.get("detail") or {}).get("missing", 0) >= 1 for l in chk_logs), len(chk_logs))

        # ================= .kbpack 导出 / 导入 =================
        all_libs = c.get("/api/v1/libraries").json()["libraries"]
        std_items = c.get("/api/v1/items", params={"library_id": std_id}).json()["items"]
        total_items = sum(len(c.get("/api/v1/items", params={"library_id": l["library_id"]}).json()["items"]) for l in all_libs)
        std_unprotected = [it for it in std_items if not it["protected"] and it["library_id"] == std_id]
        # 标准库中除 Temu（受保护）之外的条目均来自通用库
        std_plain = [it for it in std_items if it["id"] != temu["id"]]
        expect_default = len(std_plain)

        r = c.post("/api/v1/kbpack/export", json={})
        pk = r.json()
        check("默认导出 200 且返回文件名/大小/sha256", r.status_code == 200 and pk.get("filename", "").endswith(".kbpack") and pk.get("size") > 0
              and str(pk.get("sha256", "")).startswith("sha256:") and pk.get("schema") == "guixu.kbpack/1.0", pk.get("filename"))
        raw_default = base64.b64decode(pk["content_b64"])
        check("导出内容 sha256 与返回一致", "sha256:" + __import__("hashlib").sha256(raw_default).hexdigest() == pk["sha256"], pk.get("sha256"))
        check("默认导出跳过受保护与敏感库条目",
              len(pk["items"]) == expect_default
              and all(x["id"] != temu["id"] for x in pk["items"])
              and {e["reason"] for e in pk["excluded"]} >= {"protected_whitelist", "library_sensitive"}
              and pk["manifest"]["stats"]["items"] == expect_default and pk["manifest"]["stats"]["excluded"] == len(pk["excluded"]), pk.get("excluded"))
        zin = zipfile.ZipFile(io.BytesIO(raw_default))
        names = zin.namelist()
        check("zip 含 manifest/README/data/items", "manifest.json" in names and "README.txt" in names and any(n.startswith("data/items/") for n in names), names[:6])
        man_pk = json.loads(zin.read("manifest.json").decode("utf-8"))
        check("manifest schema/items_root 哈希链格式", man_pk["schema"] == "guixu.kbpack/1.0" and man_pk["app_version"] == APP_VERSION
              and str(man_pk["items_root"]).startswith("sha256:") and len(man_pk["items_index"]) == expect_default, man_pk.get("items_root"))
        e0 = man_pk["items_index"][0]
        eb0 = zin.read(e0["entry_file"])
        check("条目文件 sha256 与索引一致", "sha256:" + __import__("hashlib").sha256(eb0).hexdigest() == e0["entry_sha256"], e0)
        root_calc = "sha256:" + __import__("hashlib").sha256(json.dumps([[x["entry_file"], x["entry_sha256"]] for x in man_pk["items_index"]],
                                                                        ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        check("items_root 可按索引重算", root_calc == man_pk["items_root"], root_calc)

        r = c.post("/api/v1/kbpack/export", json={"library_id": std_id})
        pk_single = r.json()
        check("按库导出仅含该库条目", r.status_code == 200 and len(pk_single["manifest"]["libraries"]) == 1
              and pk_single["manifest"]["libraries"][0]["name"] == std["name"] and len(pk_single["items"]) == expect_default, pk_single["manifest"].get("libraries"))
        r = c.post("/api/v1/kbpack/export", json={"library_id": "lib_不存在"})
        check("按不存在库导出 → 404", r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:160])

        r = c.post("/api/v1/kbpack/export", json={"include_sensitive": True})
        check("包含敏感条目但未确认 → 409 confirm_required", r.status_code == 409 and r.json()["error"]["code"] == "confirm_required", r.text[:200])
        r = c.post("/api/v1/kbpack/export", json={"include_sensitive": True, "confirm_sensitive": True, "label": "全量包"})
        pk_inc = r.json()
        check("确认后全量导出包含所有条目（含敏感/受保护）", r.status_code == 200 and len(pk_inc["items"]) == total_items
              and any(x["id"] == temu["id"] for x in pk_inc["items"]) and pk_inc["manifest"]["label"] == "全量包", (len(pk_inc.get("items", [])), total_items))

        # ---- 导入到全新数据目录 ----
        data2 = tempfile.mkdtemp(prefix="gx_m6_core2_")
        core2 = Core(data2)
        c2 = TestClient(create_app(core2, RuntimeConfig()), base_url="http://127.0.0.1")
        b64_default = pk["content_b64"]
        r = c2.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "skip"})
        imp = r.json()
        check("导入默认知识包 200 且全部入库", r.status_code == 200 and imp.get("ok") is True and imp["stats"]["imported"] == expect_default
              and imp["stats"]["skipped"] == 0 and imp["stats"]["failed"] == 0, imp.get("stats"))
        check("自动创建缺失的知识库", len(imp["libraries_created"]) == 1 and imp["libraries_created"][0]["name"] == std["name"]
              and imp["libraries_created"][0]["mode"] == "standard", imp.get("libraries_created"))
        libs2 = c2.get("/api/v1/libraries").json()["libraries"]
        check("导入后新库存在且为当前库", len(libs2) == 1 and libs2[0]["name"] == std["name"], libs2)
        imported_by_title = {x["title"]: x for x in imp["imported"]}
        check("导入条目按标题可定位", "图文笔记导出测试" in imported_by_title and "AI 问答入库测试" in imported_by_title, list(imported_by_title)[:8])
        it_rich2 = c2.get("/api/v1/items/" + imported_by_title["图文笔记导出测试"]["item_id"]).json()["item"]
        check("导入后正文/标签/来源保持", "| 项目 | 要求 |" in it_rich2["body"] and it_rich2["tags"] == ["图文", "导出"]
              and (it_rich2.get("source") or {}).get("url") == "https://example.com/source" and it_rich2["category"] == "设计规范", it_rich2.get("tags"))
        rich_dir2 = core2._path_of(it_rich2["id"])
        check("导入后附件恢复", os.path.isfile(os.path.join(rich_dir2, "附件", "diagram.png"))
              and open(os.path.join(rich_dir2, "附件", "diagram.png"), "rb").read() == PNG_1X1, "")
        it_ai2 = c2.get("/api/v1/items/" + imported_by_title["AI 问答入库测试"]["item_id"]).json()["item"]
        check("导入后元素（章节拆分）恢复", len(it_ai2.get("elements") or []) == len(ai_it.get("elements") or []) and len(it_ai2.get("elements") or []) >= 2, it_ai2.get("elements"))
        it_clip2 = c2.get("/api/v1/items/" + imported_by_title["剪贴板摘录测试：这是从剪贴板粘贴的要点。"]["item_id"]).json()["item"] if any(
            t.startswith("剪贴板摘录测试") for t in imported_by_title) else None
        if it_clip2 is None:
            clip_title = next(t for t in imported_by_title if t.startswith("剪贴板摘录测试"))
            it_clip2 = c2.get("/api/v1/items/" + imported_by_title[clip_title]["item_id"]).json()["item"]
        clip_raw2 = os.path.join(core2._path_of(it_clip2["id"]), "扩展", "剪贴板原文.txt")
        check("导入后 扩展/ 原文恢复", os.path.isfile(clip_raw2) and "剪贴板摘录测试" in open(clip_raw2, encoding="utf-8").read(), "")
        sr = c2.get("/api/v1/search", params={"q": "剪贴板摘录测试"})
        check("导入后重建索引可检索", sr.status_code == 200 and any(x.get("id") == it_clip2["id"] for x in sr.json().get("results", [])), sr.text[:200])
        check("导入未带入受保护/敏感条目", not any(it["protected"] for it in c2.get("/api/v1/items", params={"library_id": libs2[0]["library_id"]}).json()["items"]), "")

        # 重复导入 skip
        r = c2.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "skip"})
        imp_skip = r.json()
        check("冲突策略 skip：全部跳过并列出冲突", r.status_code == 200 and imp_skip["stats"]["imported"] == 0
              and imp_skip["stats"]["skipped"] == expect_default and imp_skip["stats"]["conflicts"] == expect_default
              and all(s["why"] in ("content_hash", "title") for s in imp_skip["skipped"]), imp_skip.get("stats"))

        # overwrite
        r = c2.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "overwrite"})
        imp_ow = r.json()
        check("冲突策略 overwrite：覆盖已有条目", r.status_code == 200 and imp_ow["stats"]["imported"] == 0
              and imp_ow["stats"]["overwritten"] == expect_default and imp_ow["stats"]["failed"] == 0
              and all(x.get("version", 1) >= 2 for x in imp_ow["overwritten"]), imp_ow.get("stats"))
        it_after_ow = c2.get("/api/v1/items/" + it_rich2["id"]).json()["item"]
        check("覆盖后版本号递增且内容一致", it_after_ow["version"] >= 2 and it_after_ow["title"] == "图文笔记导出测试", it_after_ow.get("version"))

        # rename
        r = c2.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "rename"})
        imp_rn = r.json()
        check("冲突策略 rename：改名后全部入库", r.status_code == 200 and imp_rn["stats"]["renamed"] == expect_default
              and imp_rn["stats"]["imported"] == expect_default and imp_rn["stats"]["skipped"] == 0, imp_rn.get("stats"))
        rn_one = next((x for x in imp_rn["imported"] if x.get("renamed_from") == "图文笔记导出测试"), None)
        check("改名条目带「（导入 N）」后缀", bool(rn_one) and "（导入 2）" in rn_one["title"], rn_one)
        cnt2 = len(c2.get("/api/v1/items", params={"library_id": libs2[0]["library_id"]}).json()["items"])
        check("改名后库内条目数翻倍", cnt2 == expect_default * 2, cnt2)

        # dry_run 到全新库
        data3 = tempfile.mkdtemp(prefix="gx_m6_core3_")
        core3 = Core(data3)
        c3 = TestClient(create_app(core3, RuntimeConfig()), base_url="http://127.0.0.1")
        r = c3.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "skip", "dry_run": True})
        imp_dry = r.json()
        check("dry_run 仅预览且不写入", r.status_code == 200 and imp_dry.get("dry_run") is True
              and imp_dry["stats"]["imported"] == expect_default and imp_dry["stats"]["libraries_created"] == 1, imp_dry.get("stats"))
        check("dry_run 后新库无任何知识库/条目/日志",
              c3.get("/api/v1/libraries").json()["libraries"] == [] and not any(l["action"] == "kbpack_import" for l in core3.logs(limit=100)), "")

        # 敏感包导入需确认
        data4 = tempfile.mkdtemp(prefix="gx_m6_core4_")
        core4 = Core(data4)
        c4 = TestClient(create_app(core4, RuntimeConfig()), base_url="http://127.0.0.1")
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": pk_inc["content_b64"], "conflict": "skip"})
        check("含敏感条目知识包未确认导入 → 409 confirm_required", r.status_code == 409 and r.json()["error"]["code"] == "confirm_required", r.text[:200])
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": pk_inc["content_b64"], "conflict": "skip", "confirm_sensitive": True})
        imp_s = r.json()
        check("确认后全量包导入成功", r.status_code == 200 and imp_s["stats"]["imported"] == total_items and imp_s["stats"]["failed"] == 0, imp_s.get("stats"))
        imp_by_title = {x["title"]: x for x in imp_s["imported"]}
        sens_imp = imp_by_title.get("某客户年度框架合同要点")
        check("敏感库条目导入后仍在敏感库", bool(sens_imp) and c4.get("/api/v1/items/" + sens_imp["item_id"]).json()["item"]["library_mode"] == "sensitive", sens_imp)
        created_modes = {x["name"]: x["mode"] for x in imp_s["libraries_created"]}
        check("敏感库按敏感模式重建", created_modes.get("客户合同库") == "sensitive" and created_modes.get("敏感资料库") == "sensitive", created_modes)
        priv_imp = imp_by_title.get("私密笔记内容")
        if priv_imp:
            pit = c4.get("/api/v1/items/" + priv_imp["item_id"]).json()["item"]
            check("私密级条目导入后保留密级", pit["security_level"] == "private" and pit["library_mode"] == "sensitive", pit.get("security_level"))
        else:
            check("私密级条目导入后保留密级", False, "priv item missing")
        temu_imp = imp_by_title.get("Temu 家电类目合规要点")
        check("受保护条目导入后恢复白名单保护", bool(temu_imp) and c4.get("/api/v1/items/" + temu_imp["item_id"]).json()["item"]["protected"] is True, temu_imp)

        # ---- 损坏包与参数校验 ----
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": b64_default, "conflict": "merge"})
        check("非法冲突策略 → 400 bad_conflict", r.status_code == 400 and r.json()["error"]["code"] == "bad_conflict", r.text[:160])
        r = c4.post("/api/v1/kbpack/import", json={})
        check("缺 content_b64 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": "abc"})
        check("非法 base64 → 400 bad_request", r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(b"this is not a zip")})
        check("非 zip → 400 kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt", r.text[:160])

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("README.txt", "no manifest")
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(buf.getvalue())})
        check("缺 manifest.json → kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt"
              and "manifest" in r.json()["error"]["message"], r.text[:200])

        bad_schema = _rewrite_zip(raw_default, lambda n, d: (
            json.dumps({**json.loads(d.decode("utf-8")), "schema": "guixu.kbpack/0.9"}, ensure_ascii=False).encode("utf-8")
            if n == "manifest.json" else d))
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(bad_schema)})
        check("schema 不符 → kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt", r.text[:200])

        state = {"n": 0}

        def _tamper_entry(n, d):
            if n.startswith("data/items/") and state["n"] == 0:
                state["n"] += 1
                obj = json.loads(d.decode("utf-8"))
                obj["title"] = "被篡改的标题"
                return json.dumps(obj, ensure_ascii=False).encode("utf-8")
            return d

        tampered_entry = _rewrite_zip(raw_default, _tamper_entry)
        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(tampered_entry)})
        check("篡改条目文件 → 哈希不符 kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt"
              and "哈希不符" in r.json()["error"]["message"], r.text[:200])

        def _tamper_root(n, d):
            if n == "manifest.json":
                obj = json.loads(d.decode("utf-8"))
                obj["items_root"] = "sha256:" + "0" * 64
                return json.dumps(obj, ensure_ascii=False).encode("utf-8")
            return d

        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(_rewrite_zip(raw_default, _tamper_root))})
        check("篡改 items_root → 链校验失败 kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt"
              and "items_root" in r.json()["error"]["message"], r.text[:200])

        state2 = {"done": False}

        def _drop_entry(n, d):
            if n.startswith("data/items/") and not state2["done"]:
                state2["done"] = True
                return None
            return d

        r = c4.post("/api/v1/kbpack/import", json={"content_b64": _b64(_rewrite_zip(raw_default, _drop_entry))})
        check("缺少条目文件 → kbpack_corrupt", r.status_code == 400 and r.json()["error"]["code"] == "kbpack_corrupt", r.text[:200])

        k_acts = [l["action"] for l in core.logs(limit=1000)]
        k_acts2 = [l["action"] for l in core2.logs(limit=500)]
        check("日志含 kbpack_export（源库）与 kbpack_import（导入库）",
              k_acts.count("kbpack_export") >= 3 and k_acts2.count("kbpack_import") >= 4, (k_acts[:20], k_acts2[:20]))
        imp_log = next((l for l in core2.logs(limit=500) if l["action"] == "kbpack_import"), None)
        check("kbpack_import 日志明细含统计", bool(imp_log) and (imp_log.get("detail") or {}).get("imported") == expect_default, imp_log)

        print("\n合计 PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
        if FAIL:
            print("FAILED:", FAIL)
            sys.exit(1)
        print("PASS 全部通过")
    finally:
        for t in extra_tmp:
            pass


if __name__ == "__main__":
    main()
