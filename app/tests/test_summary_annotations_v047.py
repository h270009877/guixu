# -*- coding: utf-8 -*-
"""v0.47：正文模块 + 总结模块的阅读批注（scope=body / summary）。

覆盖：
- 正文批注（默认 scope=body）与总结批注（scope=summary）同存一个 批注.json，互不串扰；
- 旧数据（没有 scope 字段）按正文处理；
- 非法 scope 拒绝（POST / GET / PATCH / DELETE 均 400）；
- 上限按模块分别计数，正文写满不影响总结；
- 前端接线：正文 #mdArticle 与总结 .sum-main / .xa-doc 均带批注区域标识，批注栏按模块挂载。

运行：app/.venv/Scripts/python app/tests/test_summary_annotations_v047.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from services import reading_annotations as rasvc  # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:280]) if extra and not cond else ""))


def code(resp):
    try:
        return (resp.json().get("error") or {}).get("code")
    except Exception:
        return None


def main():
    data = tempfile.mkdtemp(prefix="gx_summary_annot_test_")
    try:
        core = Core(data)
        lib_id = core.create_library("总结批注测试库")["library_id"]
        core.switch_library(lib_id)
        body = "# 总结批注测试正文\n\n正文里的一段话，用来占位。\n"
        it = core.create_item(lib_id, "总结批注测试条目", body, topic="阅读")
        iid = it["id"]
        base = "/api/v1/items/" + iid + "/annotations"
        folder = core._path_of(iid)
        sidecar = os.path.join(folder, "批注.json")
        md_path = os.path.join(folder, "正文.md")
        md_hash = open(md_path, "rb").read()
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")

        # ---------- A. 正文 / 总结 分开存取 ----------
        r = c.post(base, json={"scope": "body", "quote": "正文里的一段话", "note": "正文批注"})
        b_ann = r.json().get("annotation") or {}
        check("A1 正文批注（scope=body）创建成功并带 scope", r.status_code == 201 and b_ann.get("scope") == "body", r.text[:240])

        r = c.post(base, json={"scope": "summary", "quote": "一句话总结", "note": "总结批注：这里说得太满",
                                "prefix": "前文", "suffix": "后文", "start": 5, "end": 10})
        s1 = r.json().get("annotation") or {}
        check("A2 总结批注（scope=summary）创建成功并带 scope", r.status_code == 201 and s1.get("scope") == "summary", r.text[:240])
        check("A2b 总结批注的原文/位置/注释完整保存",
              s1.get("quote") == "一句话总结" and s1.get("start") == 5 and s1.get("end") == 10
              and s1.get("note") == "总结批注：这里说得太满")

        r = c.post(base, json={"scope": "summary", "quote": "内容概要", "note": "总结第二条"})
        s2 = r.json().get("annotation") or {}
        check("A3 总结可以继续追加批注", r.status_code == 201 and len(r.json().get("annotations") or []) == 2, r.text[:240])

        g_body = c.get(base + "?scope=body").json().get("annotations") or []
        g_sum = c.get(base + "?scope=summary").json().get("annotations") or []
        g_all = c.get(base).json().get("annotations") or []
        check("A4 按 scope 读取互不串扰",
              [a["id"] for a in g_body] == [b_ann["id"]] and [a["id"] for a in g_sum] == [s1["id"], s2["id"]], (g_body, g_sum))
        check("A5 不带 scope 读取返回全部（兼容旧调用）", len(g_all) == 3 and all(a.get("scope") in ("body", "summary") for a in g_all))
        raw = json.load(open(sidecar, encoding="utf-8"))
        check("A6 同一份 批注.json 保存两种 scope，且不改动正文文件与版本",
              len(raw.get("annotations") or []) == 3 and open(md_path, "rb").read() == md_hash
              and dict(core.get_item(iid)).get("version") == it.get("version"))

        # ---------- B. 改 / 删 只影响对应模块 ----------
        r = c.patch(base + "/" + s1["id"] + "?scope=summary", json={"note": "总结批注（已改）"})
        j = r.json()
        check("B1 PATCH 总结批注：只返回 summary 列表，正文批注不计入",
              r.status_code == 200 and len(j.get("annotations") or []) == 2
              and all(a.get("scope") == "summary" for a in j.get("annotations") or [])
              and (j.get("annotation") or {}).get("note") == "总结批注（已改）", j)
        r = c.patch(base + "/" + s1["id"] + "?scope=body", json={"note": "不应改到正文列表"})
        summary_now = c.get(base + "?scope=summary").json().get("annotations") or []
        check("B2 PATCH scope 不匹配应 404，且不改动或返回其它 scope 的批注",
              r.status_code == 404 and code(r) == "annotation_not_found"
              and [(a["id"], a["note"]) for a in summary_now] ==
                  [(s1["id"], "总结批注（已改）"), (s2["id"], s2["note"])], r.text[:240])

        r = c.delete(base + "/" + b_ann["id"] + "?scope=body")
        check("B3 删除正文批注后，总结批注仍保留",
              r.status_code == 200 and r.json().get("annotations") == []
              and len(c.get(base + "?scope=summary").json().get("annotations") or []) == 2, r.text[:240])

        r = c.delete(base + "/" + s2["id"] + "?scope=summary")
        check("B4 删除总结批注只删指定条，返回剩余总结列表",
              r.status_code == 200 and [a["id"] for a in r.json().get("annotations") or []] == [s1["id"]], r.text[:240])

        # ---------- C. 非法 scope 拒绝 ----------
        r = c.post(base, json={"scope": "other", "quote": "x", "note": "y"})
        check("C1 POST 非法 scope -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text[:200])
        r = c.post(base, json={"scope": 123, "quote": "x", "note": "y"})
        check("C2 POST 非字符串 scope -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text[:200])
        r = c.get(base + "?scope=other")
        check("C3 GET 非法 scope -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text[:200])
        r = c.patch(base + "/" + s1["id"] + "?scope=other", json={"note": "x"})
        check("C4 PATCH 非法 scope -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text[:200])
        r = c.delete(base + "/" + s1["id"] + "?scope=other")
        check("C5 DELETE 非法 scope -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text[:200])
        check("C6 非法请求没有改动已保存的总结批注", len(c.get(base + "?scope=summary").json().get("annotations") or []) == 1)

        # ---------- D. 旧数据（没有 scope）按正文处理 ----------
        legacy = {"version": 1, "item_id": iid, "annotations": [
            {"id": "ann_legacy_1", "quote": "旧正文原文", "note": "旧版批注", "created_at": "2026-01-01T00:00:00+08:00",
             "updated_at": "2026-01-01T00:00:00+08:00"},
            {"id": "ann_legacy_2", "scope": "summary", "quote": "旧总结原文", "note": "带 scope 的总结批注",
             "created_at": "2026-01-01T00:00:00+08:00", "updated_at": "2026-01-01T00:00:00+08:00"},
        ]}
        open(sidecar, "w", encoding="utf-8").write(json.dumps(legacy, ensure_ascii=False))
        gb = c.get(base + "?scope=body").json().get("annotations") or []
        gs = c.get(base + "?scope=summary").json().get("annotations") or []
        check("D1 旧批注无 scope 归入正文，不影响已有 summary 批注",
              [a["id"] for a in gb] == ["ann_legacy_1"] and gb[0].get("scope") == "body"
              and [a["id"] for a in gs] == ["ann_legacy_2"], (gb, gs))
        r = c.patch(base + "/ann_legacy_1", json={"note": "旧批注改备注"})
        check("D2 旧批注 PATCH 后仍归正文（不会被归到总结）",
              r.status_code == 200 and (r.json().get("annotation") or {}).get("scope") == "body", r.text[:240])
        r = c.get(base)
        check("D3 带 scope 的响应字段稳定", all("scope" in a for a in (r.json().get("annotations") or [])))

        # ---------- E. 上限按模块分别计算 ----------
        it2 = core.create_item(lib_id, "总结批注上限测试", "# 上限\n\n文本", topic="阅读")
        iid2 = it2["id"]
        base2 = "/api/v1/items/" + iid2 + "/annotations"
        old_max = rasvc.MAX_ANNOTATIONS
        rasvc.MAX_ANNOTATIONS = 2
        try:
            r1 = c.post(base2, json={"scope": "body", "quote": "甲", "note": "一"})
            r2 = c.post(base2, json={"scope": "body", "quote": "乙", "note": "二"})
            r3 = c.post(base2, json={"scope": "body", "quote": "丙", "note": "三"})
            check("E1 正文批注到达上限后拒绝", r1.status_code == 201 and r2.status_code == 201
                  and r3.status_code == 400 and code(r3) == "too_many_annotations", r3.text[:240])
            r4 = c.post(base2, json={"scope": "summary", "quote": "总结", "note": "总结不受正文上限影响"})
            check("E2 正文写满后，总结批注仍可新增（上限按模块分别计数）", r4.status_code == 201, r4.text[:240])
            r5 = c.post(base2, json={"scope": "summary", "quote": "总结二", "note": "第二"})
            r6 = c.post(base2, json={"scope": "summary", "quote": "总结三", "note": "第三"})
            check("E3 总结批注各自有自己的上限", r5.status_code == 201 and r6.status_code == 400
                  and code(r6) == "too_many_annotations", r6.text[:240])
        finally:
            rasvc.MAX_ANNOTATIONS = old_max

        # ---------- F. 前端接线 ----------
        idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        aj = _web_js()
        js = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()
        css = open(os.path.join(WEB, "reading-annotations.css"), encoding="utf-8").read()

        check("F1 正文文章容器带批注区域标识",
              '<article class="md" id="mdArticle"></article>' in aj
              and "art.dataset.annArticle = ''" in aj and "art.dataset.annScope = 'body'" in aj)
        check("F2 总结·提炼要点（E0）主文区带 summary 批注标识",
              'class="sum-main" data-ann-article data-ann-scope="summary" data-item-id=' in aj)
        check("F3 总结·XIAO-A 文字版带 summary 批注标识（图文版/无 html 两种分支都有）",
              aj.count('data-ann-scope="summary"') == 3
              and 'id="xaDocText" hidden data-ann-article data-ann-scope="summary"' in aj
              and 'class="xa-doc md" data-ann-article data-ann-scope="summary"' in aj)
        check("F4 总结正文被 xa-body/xa-main 包裹，供批注栏并排挂载",
              'class="xa-body" id="xaBody"><div class="xa-main">' in aj)
        check("F5 XIAO-A 图文版/文字版切换后刷新批注挂载",
              "ReadingAnnotations.refresh" in aj)
        check("F6 批注脚本按可见 [data-ann-article] 选区域，并按 scope 请求接口",
              "querySelectorAll('[data-ann-article]')" in js and "'?scope=' + (scope === 'summary' ? 'summary' : 'body')" in js
              and "function mountInfo" in js and "grid.querySelector('.sum-side')" in js
              and "art.closest('.xa-body')" in js)
        check("F7 总结批注栏挂在 .sum-grid（E0）或 .xa-body（XIAO-A），不遮住原文",
              "isSummary ? 'sumAnnot' : 'mdAnnot'" in js and "state.asideBefore" in js
              and ".sum-grid.has-annot" in css and ".xa-body.has-annot" in css)
        check("F8 批注卡不参与原文索引；总结可执行要点文字仍可批注",
              ".md-annot'" in js and "button:not(.sum-chk)" in js)
        check("F9 高亮仍走 Custom Highlight（不向正文/总结内容插批注标签）",
              "CSS.highlights" in js and "::highlight(gx-reading-annotation)" in css)
        check("F10 仍用同一套黄底黑字批注卡片与空态提示（按模块显示 正文/总结）",
              ".ann-note" in css and "在' + where + '中划选一句话" in js and "moduleLabel" in js)
        check("F11 批注样式表在脚本前加载", idx.index("/reading-annotations.css") < idx.index("/reading-annotations.js"))

        print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
        if FAIL:
            raise SystemExit(1)
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
