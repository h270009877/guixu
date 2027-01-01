# -*- coding: utf-8 -*-
"""阅读批注回归：独立 sidecar、校验、增改删、正文不受影响。

运行：app/.venv/Scripts/python app/tests/test_reading_annotations.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:240]) if extra and not cond else ""))


def code(resp):
    try:
        return (resp.json().get("error") or {}).get("code")
    except Exception:
        return None


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    data = tempfile.mkdtemp(prefix="gx_annotations_test_")
    try:
        core = Core(data)
        lib_id = core.create_library("阅读批注测试库")["library_id"]
        core.switch_library(lib_id)
        quote = "阅读时遇到真正重要的句子，先把它留下来。"
        body = "# 批注测试正文\n\n" + quote + " 然后再继续往下读。\n"
        it = core.create_item(lib_id, "阅读批注测试条目", body, topic="阅读")
        iid = it["id"]
        base = "/api/v1/items/" + iid + "/annotations"
        folder = core._path_of(iid)
        md_path = os.path.join(folder, "正文.md")
        sidecar = os.path.join(folder, "批注.json")
        before_hash = digest(md_path)
        before = dict(core.get_item(iid))
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")

        r = c.get(base)
        check("初始没有批注文件：GET 200 且空列表", r.status_code == 200 and r.json().get("annotations") == [], r.text[:200])
        check("查询不会写入空文件", not os.path.exists(sidecar))

        r = c.post(base, json={"quote": quote})
        check("缺 note -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text)
        r = c.post(base, json={"note": "只有想法"})
        check("缺 quote -> 400 bad_annotation", r.status_code == 400 and code(r) == "bad_annotation", r.text)
        r = c.post(base, json={"quote": "   ", "note": "空选文"})
        check("空白 quote 拒绝", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.post(base, json={"quote": "不存在位置", "note": "错位置", "start": 20, "end": 10})
        check("start>=end 拒绝", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.post(base, json={"quote": "不存在位置", "note": "只给一端", "start": 2})
        check("只给 start 拒绝", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.post(base, json={"quote": "不存在位置", "note": "布尔位置", "start": True, "end": 3})
        check("布尔不是合法偏移", r.status_code == 400 and code(r) == "bad_annotation")

        payload = {"quote": quote, "note": "  第一遍读到这里，想到版式留白。  ", "prefix": "甲" * 200,
                   "suffix": "乙" * 200, "start": 15, "end": 15 + len(quote)}
        r = c.post(base, json=payload)
        j = r.json()
        a1 = j.get("annotation") or {}
        check("POST 创建一条批注并返回 201", r.status_code == 201 and a1.get("id", "").startswith("ann_"), r.text[:300])
        check("note 去首尾空白、quote 原样保留", a1.get("note") == "第一遍读到这里，想到版式留白。" and a1.get("quote") == quote)
        check("上下文各限 160 字（前缀取尾部，后缀取头部）",
              a1.get("prefix") == "甲" * 160 and a1.get("suffix") == "乙" * 160)
        check("选区起止位置与时间戳保存", a1.get("start") == 15 and a1.get("end") == 15 + len(quote)
              and bool(a1.get("created_at")) and a1.get("updated_at") == a1.get("created_at"))
        check("POST 返回完整列表", len(j.get("annotations") or []) == 1 and j["annotations"][0]["id"] == a1.get("id"))
        check("批注写入独立 批注.json", os.path.isfile(sidecar))
        raw = json.load(open(sidecar, encoding="utf-8"))
        check("sidecar 版本/归属/内容正确", raw.get("version") == 1 and raw.get("item_id") == iid
              and len(raw.get("annotations") or []) == 1 and raw["annotations"][0]["note"] == "第一遍读到这里，想到版式留白。")
        check("保存批注不改写正文文件哈希", digest(md_path) == before_hash)
        check("保存批注不升正文版本", dict(core.get_item(iid)).get("version") == before.get("version"))

        r = c.post(base, json={"quote": "继续往下读。", "note": "第二处；没有传偏移也应允许。"})
        j2 = r.json()
        a2 = j2.get("annotation") or {}
        check("允许纯文本锚点（无 start/end）并追加", r.status_code == 201 and len(j2.get("annotations") or []) == 2
              and "start" not in a2 and a2.get("prefix") == "" and a2.get("suffix") == "")
        r = c.post(base, json={"quote": "x", "note": " n " * 5000})
        check("note 超过 4000 字拒绝", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.post(base, json={"quote": "x", "note": "n", "prefix": 123})
        check("非字符串 prefix 会按空串安全处理", r.status_code == 201)
        a3 = r.json()["annotation"]
        c.delete(base + "/" + a3["id"])

        c.get(base)
        time.sleep(1.05)
        r = c.patch(base + "/" + a1["id"], json={"note": "  改过的批注，补一个反问。 "})
        aj = r.json().get("annotation") or {}
        check("PATCH 更新 note，保留原文/位置/创建时间", r.status_code == 200 and aj.get("note") == "改过的批注，补一个反问。"
              and aj.get("quote") == quote and aj.get("start") == 15 and aj.get("created_at") == a1.get("created_at"))
        check("PATCH 更新 updated_at", aj.get("updated_at") != a1.get("updated_at"))
        r = c.patch(base + "/" + a1["id"], json={"note": "   "})
        check("PATCH 拒绝空 note", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.patch(base + "/" + a1["id"], json={"quote": "只许改备注"})
        check("PATCH 必须给 note", r.status_code == 400 and code(r) == "bad_annotation")
        r = c.patch(base + "/ann_missing", json={"note": "无此条"})
        check("PATCH 不存在 -> 404 annotation_not_found", r.status_code == 404 and code(r) == "annotation_not_found")
        r = c.delete(base + "/ann_missing")
        check("DELETE 不存在 -> 404 annotation_not_found", r.status_code == 404 and code(r) == "annotation_not_found")
        check("改/删失败不会改正文哈希", digest(md_path) == before_hash)

        r = c.delete(base + "/" + a1["id"])
        j3 = r.json()
        check("DELETE 成功并返回剩余列表（只删指定条）", r.status_code == 200 and j3.get("ok") is True
              and j3.get("id") == a1.get("id") and len(j3.get("annotations") or []) == 1
              and j3["annotations"][0]["id"] == a2.get("id"))
        r = c.delete(base + "/" + a2["id"])
        check("删除最后一条后返回空列表", r.status_code == 200 and r.json().get("annotations") == [])
        check("没有地址的损坏数据：查询不存在条目 -> 404", c.get("/api/v1/items/not-there/annotations").status_code == 404)

        # 损坏的 sidecar 不覆盖、不假装空文件。
        broken = "{ not json"
        open(sidecar, "w", encoding="utf-8").write(broken)
        r = c.get(base)
        check("损坏的 批注.json -> 500 bad_annotations", r.status_code == 500 and code(r) == "bad_annotations", r.text)
        r = c.post(base, json={"quote": "x", "note": "y"})
        check("损坏文件存在时添加失败且原文件字节不变", r.status_code == 500 and open(sidecar, encoding="utf-8").read() == broken)
        os.remove(sidecar)
        r = c.post(base, json={"quote": "x", "note": "恢复后可保存"})
        check("损坏文件移走后可重新保存", r.status_code == 201)
        check("全流程后正文未变", digest(md_path) == before_hash and dict(core.get_item(iid)).get("version") == before.get("version"))

        idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        js = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()
        css = open(os.path.join(WEB, "reading-annotations.css"), encoding="utf-8").read()
        aj = _web_js()
        check("应用已接线：样式、脚本和正文条目标识", idx.index("/reading-annotations.css") < idx.index("/reading-annotations.js")
              and "art.dataset.itemId = it.id" in aj)
        check("前端不需要 contenteditable 包裹批注；用 Custom Highlight 独立着色",
              "::highlight(gx-reading-annotation)" in css and "CSS.highlights" in js and ".ann-note" in css)
        check("前端包含三态高亮和脱离原文仍留卡的回退", all(k in js for k in
              ("gx-reading-annotation-active", "gx-reading-annotation-preview", "is-orphan", "原文已变化")))
        print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
        if FAIL:
            raise SystemExit(1)
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
