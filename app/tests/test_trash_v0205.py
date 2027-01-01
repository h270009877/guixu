# -*- coding: utf-8 -*-
"""归墟 v0.20.5 · 回收站：侧栏入口 + 列出 / 还原 / 彻底删除 / 清空。

用户批注截图：右键「删除（移入回收站）」后看不到回收站位置 → 要求「请加入口 加在导航条位置」。

覆盖：
  A 静态：侧栏导航新增「回收站」（操作日志之后、分隔线之前，带角标 #trashCount）；前端弹窗 / 接口调用 / 日志动作标签 / 样式
  B 服务（services/trash.py）：列出 99_回收站 条目（标题 / 原分类 / 移入时间 / 大小）、还原回原目录并重建索引与检索、
    彻底删除、清空、非法名 / 不存在 / 重复 ID / 缺正文头 的错误、条目事件与软件日志
  C HTTP（/api/v1/trash）：GET + POST /restore /purge /empty 全链路与错误码
  D 真实验收结果文件（若在）

运行：app/.venv/Scripts/python app/tests/test_trash_v0205.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
SERVER = os.path.join(APP, "server")
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

import app as app_mod  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import ApiError, Core  # noqa: E402
from services import item_ops  # noqa: E402
from services import trash as TR  # noqa: E402

PASS, FAIL = [], []



import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:340]) if (extra and not cond) else ""))


def expect_err(fn, code):
    try:
        fn()
        return False, "no error"
    except ApiError as e:
        return getattr(e, "code", "") == code, "%s / %s" % (getattr(e, "code", ""), getattr(e, "message", e))
    except Exception as e:  # noqa: BLE001
        return False, repr(e)


def rd(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def between(text, start, end):
    i = text.index(start)
    j = text.index(end, i + len(start))
    return text[i:j]


def section_a():
    print("== A 静态 ==")
    idx = rd(os.path.join(WEB, "index.html"))
    js = _gx_web_js(WEB)
    css = rd(os.path.join(WEB, "app.css"))
    side = between(idx, '<aside class="sidebar"', '</aside>')
    check("A1 侧栏导航新增「回收站」入口：#btnTrash[data-view=trash] + 图标 i-trash + 文本「回收站」+ 角标 #trashCount",
          'id="btnTrash"' in side and 'data-view="trash"' in side and 'href="#i-trash"' in side
          and '<span class="v5n-tx">回收站</span>' in side and 'id="trashCount"' in side
          and side.index('id="btnLogs"') < side.index('id="btnTrash"') < side.index('class="v5n-sep"'))
    it = between(js, "async function openTrashModal() {", "/* ---------- 弹窗基础 ---------- */")
    check("A2 前端：state.trash / trashCount；loadItems 与 refreshItems 并行取 /trash 更新角标；renderSideStore 同步 #trashCount",
          "trash: [], trashCount: 0" in js and "api('/trash?library_id='" in js
          and js.count("api('/trash?library_id='") >= 2
          and "state.trashCount = state.trash.length" in js
          and "$('#trashCount')" in js and "tc.hidden = !tn" in js)
    check("A3 回收站弹窗：列表行 .trash-row + 「还原」/「彻底删除」按钮 + 「清空回收站」；调用 /trash/restore /purge /empty",
          "trash-row" in it and 'data-trash-act="restore"' in it and 'data-trash-act="purge"' in it
          and 'id="trashEmptyBtn"' in it and "api('/trash/restore'" in it and "api('/trash/purge'" in it
          and "api('/trash/empty'" in it and "confirmBox('清空回收站'" in it and "confirmBox('彻底删除条目'" in it
          and "回收站是空的" in it)
    check("A4 侧栏点击 data-view=trash 打开回收站弹窗；删除确认文案指向左侧「回收站」还原",
          "else if (v === 'trash') await openTrashModal();" in js
          and "可在左侧「回收站」还原" in js)
    check("A5 日志动作标签：trash_restore / trash_purge / trash_empty",
          all(k in js for k in ("trash_restore: '从回收站还原'", "trash_purge: '彻底删除条目'", "trash_empty: '清空回收站'")))
    seg = css[css.index("v0.20.5 增量"):]
    check("A6 样式（v0.20.5 段）：弹窗回收站列表 / 行 / 危险按钮 / 空态",
          all(k in seg for k in (".trash-list{", ".trash-row{", ".trash-title{", ".trash-meta{",
                                 ".trash-act.danger{", ".trash-empty{")))
    check("A7 版本资源参数仍为 v0.20.0（未误改）",
          'href="/app.css?v=' + _ver + '"' in idx and 'src="/app.js?v=' + _ver + '"' in idx)


def section_b():
    print("== B 服务 ==")
    td = tempfile.mkdtemp(prefix="gx_trash_")
    try:
        core = Core(td)
        core.create_library("回收站库", "", "standard")
        lib = core.current_library()
        lib_dir = os.path.join(td, "知识库", "回收站库")
        trash_dir = os.path.join(lib_dir, "99_回收站")
        a = core.create_item(lib, "回收一", "正文甲：可检索关键词青铜", category="设计规范", topic="通用")
        b = core.create_item(lib, "回收二", "正文乙", category="设计规范/包装规范", topic="礼盒")
        c = core.create_item(lib, "散记", "正文丙", category="", topic="通用")

        check("B1 初始回收站为空（count 0 / entries []）", TR.list_trash(core)["count"] == 0 and TR.list_trash(core)["entries"] == [])
        d = item_ops.delete_item(core, a["id"])
        check("B2 删除后回收站目录出现 <原夹名>__deleted_<时间戳>（99_回收站 下），返回 trashed_to",
              os.path.isdir(trash_dir) and d["trashed_to"].index("99_回收站/") > 0
              and os.path.isdir(os.path.join(td, *d["trashed_to"].split("/"))), d)
        r = TR.list_trash(core)
        e = (r["entries"] or [{}])[0]
        check("B3 list_trash：1 条，字段齐（name / item_id / title / type / category / topic / deleted / size / has_body）",
              r["count"] == 1 and e.get("item_id") == a["id"] and e.get("title") == "回收一"
              and e.get("category") == "设计规范" and e.get("type") == a.get("type")
              and e.get("deleted", "").startswith("20") and "T" in e.get("deleted", "")
              and e.get("size", 0) > 0 and e.get("has_body") is True, e)
        srch = core.search("青铜", lib)
        sids = [x["id"] for x in (srch.get("results") if isinstance(srch, dict) else srch)]
        check("B4 删除后条目不在列表 / 检索里（索引已摘除）",
              all(x["id"] != a["id"] for x in core.list_items(lib, limit=2000)) and a["id"] not in sids)

        rr = TR.restore_trash(core, {"name": e["name"]})
        got = core.get_item(a["id"])
        check("B5 还原：返回 item_id / title / category / restored_to；条目回到列表且分类 = 原分类、正文完整",
              rr["item_id"] == a["id"] and rr["category"] == "设计规范"
              and got["category"] == "设计规范" and "正文甲" in (got.get("body") or "")
              and rr["restored_to"].startswith("知识库/回收站库/") and "99_回收站" not in rr["restored_to"], rr)
        check("B6 还原后回收站为空、回收站目录里无残留夹；检索恢复",
              TR.list_trash(core)["count"] == 0
              and (not os.path.isdir(trash_dir) or not [x for x in os.listdir(trash_dir) if os.path.isdir(os.path.join(trash_dir, x))])
              and any(x["id"] == a["id"] for x in core.search("青铜", lib)))
        evs = core.item_events(a["id"])
        check("B7 条目操作日志新增 restore 事件（from_trash）；软件日志含 trash_restore",
              any(ev.get("action") == "restore" for ev in (evs.get("events") if isinstance(evs, dict) else evs))
              and any(l.get("action") == "trash_restore" for l in core.logs()))

        # 嵌套分类还原
        d2 = item_ops.delete_item(core, b["id"])
        e2 = next(x for x in TR.list_trash(core)["entries"] if x["item_id"] == b["id"])
        TR.restore_trash(core, {"name": e2["name"]})
        got2 = core.get_item(b["id"])
        check("B8 嵌套分类条目（设计规范/包装规范）还原后分类与主题保持",
              got2["category"] == "设计规范/包装规范" and got2["topic"] == "礼盒", got2.get("category"))

        # 彻底删除
        item_ops.delete_item(core, c["id"])
        e3 = TR.list_trash(core)["entries"][0]
        pr = TR.purge_trash(core, {"name": e3["name"]})
        check("B9 彻底删除：返回 name / title；回收站为空且文件夹已物理删除、条目不在列表",
              pr["name"] == e3["name"] and pr["title"] == "散记" and TR.list_trash(core)["count"] == 0
              and not os.path.exists(os.path.join(trash_dir, e3["name"]))
              and all(x["id"] != c["id"] for x in core.list_items(lib, limit=2000)))
        check("B10 软件日志含 trash_purge", any(l.get("action") == "trash_purge" for l in core.logs()))

        # 清空
        item_ops.delete_item(core, a["id"])
        item_ops.delete_item(core, b["id"])
        em = TR.empty_trash(core, {})
        check("B11 清空回收站：removed=2，回收站为空，日志 trash_empty",
              em["removed"] == 2 and TR.list_trash(core)["count"] == 0
              and any(l.get("action") == "trash_empty" for l in core.logs()), em)

        # 错误与边界
        ok, why = expect_err(lambda: TR.restore_trash(core, {"name": "../x"}), "bad_trash_name")
        check("B12 名字含路径被拒（400 bad_trash_name）", ok, why)
        ok, why = expect_err(lambda: TR.restore_trash(core, {"name": "不存在__deleted_20260101_000000"}), "trash_not_found")
        check("B13 还原不存在的回收站条目 404 trash_not_found", ok, why)
        ok, why = expect_err(lambda: TR.purge_trash(core, {"name": "不存在__deleted_20260101_000000"}), "trash_not_found")
        check("B14 彻底删除不存在的条目 404 trash_not_found", ok, why)

        # 重复 ID：还原成功后，再放一个同 ID 的回收站夹 → 409 item_exists
        dup_src = core.create_item(lib, "重复条目", "正文重复", category="设计规范", topic="通用")
        item_ops.delete_item(core, dup_src["id"])
        e4 = next(x for x in TR.list_trash(core)["entries"] if x["item_id"] == dup_src["id"])
        TR.restore_trash(core, {"name": e4["name"]})
        # 直接找还原后的条目目录并复制回回收站（模拟同 ID 的第二个回收站夹）
        src = None
        for dp, _dn, fns in os.walk(lib_dir):
            if "99_回收站" in dp:
                continue
            if os.path.basename(dp).endswith("__" + dup_src["id"]) and "正文.md" in fns:
                src = dp
                break
        dup_name = "dup__deleted_20260101_000001"
        shutil.copytree(src, os.path.join(trash_dir, dup_name))
        ok, why = expect_err(lambda: TR.restore_trash(core, {"name": dup_name}), "item_exists")
        check("B15 同 ID 条目已在库内时再还原 409 item_exists（不覆盖现有条目）", ok, why)
        shutil.rmtree(os.path.join(trash_dir, dup_name), ignore_errors=True)

        # 缺正文头
        bad_name = "broken__deleted_20260101_000002"
        os.makedirs(os.path.join(trash_dir, bad_name), exist_ok=True)
        with open(os.path.join(trash_dir, bad_name, "正文.md"), "w", encoding="utf-8") as f:
            f.write("没有头部的正文")
        ok, why = expect_err(lambda: TR.restore_trash(core, {"name": bad_name}), "bad_trash_entry")
        check("B16 缺 正文.md 条目头无法还原（400 bad_trash_entry）", ok, why)
        shutil.rmtree(os.path.join(trash_dir, bad_name), ignore_errors=True)

        # 锁定条目仍不可删除（回收站入口不绕过锁定）
        lk = core.create_item(lib, "锁定条目", "正文", category="设计规范", topic="通用")
        item_ops.set_locked(core, lk["id"], True)
        ok, why = expect_err(lambda: item_ops.delete_item(core, lk["id"]), "item_locked")
        check("B17 锁定条目仍拒绝移入回收站（409 item_locked），回收站不出现该条",
              ok and TR.list_trash(core)["count"] == 0, why)
        item_ops.set_locked(core, lk["id"], False)

        # 库不存在
        ok, why = expect_err(lambda: TR.list_trash(core, "lib_not_exist"), "library_not_found")
        check("B18 不存在的知识库 404 library_not_found", ok, why)
    finally:
        shutil.rmtree(td, ignore_errors=True)


def section_c():
    print("== C HTTP ==")
    td = tempfile.mkdtemp(prefix="gx_trashhttp_")
    old_fault = os.environ.get("GX_FAULT_DIR")
    os.environ["GX_FAULT_DIR"] = os.path.join(td, "faults")
    try:
        core = Core(td)
        app = app_mod.create_app(core, RuntimeConfig())
        cl = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
        r = cl.post("/api/v1/libraries", json={"name": "回收站HTTP库", "mode": "standard"})
        lib = (r.json().get("libraries") or [{}])[0].get("library_id")
        cl.post("/api/v1/libraries/current", json={"library_id": lib})
        r = cl.post("/api/v1/items", json={"title": "接口回收A", "body": "正文A", "category": "设计规范", "topic": "通用"})
        ia = r.json()["item"]["id"]
        r = cl.post("/api/v1/items", json={"title": "接口回收B", "body": "正文B", "topic": "通用"})
        ib = r.json()["item"]["id"]

        r = cl.get("/api/v1/trash?library_id=" + lib)
        check("C1 GET /trash 初始为空（count 0 / entries []）", r.status_code == 200 and r.json()["count"] == 0 and r.json()["entries"] == [])
        r = cl.get("/api/v1/trash?library_id=lib_not_exist")
        check("C2 GET /trash 库不存在 404 library_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:160])
        r = cl.delete("/api/v1/items/" + ia)
        check("C3 DELETE /items/{id} 移入回收站", r.status_code == 200 and r.json().get("trashed_to", "").find("99_回收站/") > 0, r.text[:200])
        r = cl.get("/api/v1/trash?library_id=" + lib)
        e = (r.json().get("entries") or [{}])[0]
        check("C4 GET /trash 列出刚删除的条目（title/category/deleted/name）",
              r.json()["count"] == 1 and e.get("item_id") == ia and e.get("title") == "接口回收A"
              and e.get("category") == "设计规范" and "__deleted_" in e.get("name", ""), e)
        r = cl.post("/api/v1/trash/restore", json={"name": e["name"], "library_id": lib})
        check("C5 POST /trash/restore 200：返回 item_id / category / restored_to",
              r.status_code == 200 and r.json().get("item_id") == ia and r.json().get("category") == "设计规范"
              and "__deleted_" not in r.json().get("restored_to", ""), r.text[:240])
        r = cl.get("/api/v1/items/" + ia)
        check("C6 还原后条目可读、分类正确、正文完整",
              r.status_code == 200 and r.json()["item"]["category"] == "设计规范" and "正文A" in r.json()["item"].get("body", ""))
        r = cl.get("/api/v1/trash?library_id=" + lib)
        check("C7 还原后回收站为空", r.json()["count"] == 0)

        r = cl.post("/api/v1/trash/restore", json={"name": "不存在__deleted_20260101_000000", "library_id": lib})
        check("C8 POST /trash/restore 不存在 404 trash_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "trash_not_found", r.text[:160])
        r = cl.post("/api/v1/trash/restore", json={"name": "../x", "library_id": lib})
        check("C9 POST /trash/restore 非法名 400 bad_trash_name",
              r.status_code == 400 and r.json()["error"]["code"] == "bad_trash_name", r.text[:160])

        cl.delete("/api/v1/items/" + ia)
        e2 = cl.get("/api/v1/trash?library_id=" + lib).json()["entries"][0]
        r = cl.post("/api/v1/trash/purge", json={"name": e2["name"], "library_id": lib})
        check("C10 POST /trash/purge 200 彻底删除，回收站清空",
              r.status_code == 200 and r.json()["name"] == e2["name"]
              and cl.get("/api/v1/trash?library_id=" + lib).json()["count"] == 0, r.text[:200])
        r = cl.get("/api/v1/items/" + ia)
        check("C11 彻底删除后条目已不在（404 item_not_found）", r.status_code == 404, r.text[:160])
        r = cl.post("/api/v1/trash/purge", json={"name": e2["name"], "library_id": lib})
        check("C12 POST /trash/purge 再次删除同一条目 404 trash_not_found",
              r.status_code == 404 and r.json()["error"]["code"] == "trash_not_found", r.text[:160])

        cl.delete("/api/v1/items/" + ib)
        r = cl.post("/api/v1/trash/empty", json={"library_id": lib})
        check("C13 POST /trash/empty 200：removed=1，回收站为空",
              r.status_code == 200 and r.json()["removed"] == 1
              and cl.get("/api/v1/trash?library_id=" + lib).json()["count"] == 0, r.text[:200])
        r = cl.get("/api/v1/logs?limit=60")
        acts = [l.get("action") for l in (r.json().get("logs") or [])]
        check("C14 软件日志记录 trash_restore / trash_purge / trash_empty",
              all(a in acts for a in ("trash_restore", "trash_purge", "trash_empty")), acts[:20])
    finally:
        if old_fault is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_fault
        shutil.rmtree(td, ignore_errors=True)


def section_d():
    print("== D 浏览器验收 ==")
    res_path = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.5", "验收结果_v0.20.5.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            check("D1 无头 Chrome 验收结果（验收截图_v0.20.5/验收结果_v0.20.5.json）：≥15 项全过、0 页面异常",
                  len(rs) >= 15 and not bad and not (d.get("pageErrors") or []), (len(rs), bad[:3], d.get("pageErrors")))
        except Exception as e:  # noqa: BLE001
            check("D1 无头 Chrome 验收结果可解析", False, str(e))
    else:
        print("SKIP D1 未找到验收结果文件（仅运行静态契约）")


def main():
    for fn in (section_a, section_b, section_c, section_d):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(fn.__name__ + " 未抛异常", False, repr(e))
    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
