# -*- coding: utf-8 -*-
"""归墟 · 目录层级（目录树）自动化测试（v0.20 增量）。

覆盖：
  A 静态：app.js 目录树函数 / 单行列表（不再渲染 li-snippet）/ app.css 单行与目录树样式 / index.html 图标与脚本
  B 服务：目录路径校验（层级上限、非法字符、保留名）、目录.json 持久化与损坏容忍、由条目分类还原目录、
    新建子目录、重命名（移动条目 + 物理目录）、删除（条目移到未分类）、锁定目录拒绝改名/删除、
    同名冲突、空目录保留
  C HTTP：GET/POST/PATCH/DELETE /api/v1/categories 全链路 + 错误码 + 条目移动 PATCH 到嵌套目录
运行：app/.venv/Scripts/python app/tests/test_categories_v020.py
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
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

import app as app_mod  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import ApiError, Core  # noqa: E402
from errors import ApiError as EApiError  # noqa: E402
from services import category_tree as CT  # noqa: E402
from services import item_ops  # noqa: E402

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


def expect_err(fn, code, exc=EApiError):
    try:
        fn()
        return False, "no error"
    except exc as e:
        return getattr(e, "code", "") == code, "%s / %s" % (getattr(e, "code", ""), getattr(e, "message", e))
    except Exception as e:  # noqa: BLE001
        return False, repr(e)


def read_web(name):
    with open(os.path.join(WEB, name), "r", encoding="utf-8") as f:
        return f.read()


def section_a():
    print("== A 静态 ==")
    js, css, idx = _gx_web_js(WEB), read_web("app.css"), read_web("index.html")
    for k in ("function dirTree(", "function renderDirTreeHtml(", "function dirNodeHtml(", "function itemRowHtml(",
              "function openDirCreateModal(", "function openDirRenameModal(", "function confirmDeleteDir(",
              "function moveItemToDir(", "function openDirPicker(", "function openDirMenu(", "function loadDirClosed("):
        check("A1 app.js 含 " + k, k in js)
    rl = js[js.find("function itemRowHtml("):js.find("async function openItem(")]
    check("A2 单行列表：条目行模板不渲染摘要 li-snippet / 标签 / 多行 meta",
          "li-snippet" not in rl and "li-meta" not in rl and "li-top" in rl and "li-title" in rl)
    check("A3 单行列表：条目行模板含锁定 / 白名单小图标与收藏按钮",
          "li-mini-lock" in rl and "li-mini-wl" in rl and "li-fav" in rl)
    check("A4 目录树事件绑定在列表栏 #list（v0.20.4 目录并入列表）：折叠 / 新建 / 选择 / 根行 / 右键 / 拖拽",
          all(k in js for k in ("const listBox = $('#list');", "[data-dir-toggle]", "[data-dir-new-sub]",
                                "closest('.dir-row[data-dir-path]')", "closest('.dir-row[data-dir-all]')",
                                "listBox.addEventListener('contextmenu'", "listBox.addEventListener('dragstart'",
                                "listBox.addEventListener('dragover'", "listBox.addEventListener('drop'",
                                "listBox.addEventListener('dragend'")))
    check("A4b 左侧栏不再出现目录：index.html 无 sideCats / catSep，app.js 无 renderSideCats；列表复用目录树渲染",
          'id="sideCats"' not in idx and 'id="catSep"' not in idx and "renderSideCats" not in js
          and "renderDirTreeHtml()" in js and "renderSideCats" not in idx)
    check("A5 app.js 选中目录按目录及子目录过滤、未分类过滤空分类",
          "c === path || c.startsWith(path + '/')" in js and "inDirCat(it.category, state.cat)" in js)
    check("A6 app.css 单行列表覆盖：常规字重、标题单行省略、紧凑内边距与行距",
          all(k in css for k in (".list-pane .li-title{flex:1 1 auto", "font-weight:400 !important",
                                 "white-space:nowrap; overflow:hidden; text-overflow:ellipsis",
                                 "min-height:30px", "padding:5px 30px 5px 32px !important")))
    check("A7 app.css 目录树样式齐全（含列表栏融合：目录行 / 缩进列表行）",
          all(k in css for k in (".dir-tree{", ".dir-row{", ".dir-row.on{", ".dir-caret.is-closed", ".dir-add{",
                                 ".dir-row.drop-hover", ".dir-pick-row{", ".list-pane .dir-row{",
                                 ".list-pane .list-row.in-dir .list-item{", "--ind")))
    check("A8 app.css 侧栏宽度收窄（174–180px，把宽度让给右侧知识内容区）", "--dr-side:clamp(174px, 9.6vw, 180px)" in css)
    check("A9 index.html 新增 folder / folder-open / folder-plus 图标",
          all(('id="%s"' % s) in idx for s in ("i-folder", "i-folder-open", "i-folder-plus")))
    check("A10 版本资源参数仍为 v0.20.0 未误改",
          'href="/app.css?v=' + _ver + '"' in idx and 'src="/app.js?v=' + _ver + '"' in idx)


def section_b():
    print("== B 服务 ==")
    td = tempfile.mkdtemp(prefix="gx_cattest_")
    try:
        core = Core(td)
        core.create_library("测试库", "", "standard")
        lib = core.current_library()
        lib_dir = os.path.join(td, "知识库", "测试库")
        f1 = core.create_item(lib, "规范一", "正文一", category="设计规范", topic="通用")
        f2 = core.create_item(lib, "规范二", "正文二", category="设计规范", topic="通用")
        u1 = core.create_item(lib, "散记", "正文三", category="", topic="通用")
        u2 = core.create_item(lib, "旧未分类", "正文四", category="未分类", topic="通用")

        check("B1 初始目录由条目分类推导（去重、去未分类）", CT.list_folders(core)["folders"] == ["设计规范"])
        r = CT.create_folder(core, {"name": "包装规范", "parent": "设计规范"})
        check("B2 新建子目录：设计规范/包装规范，清单含父子", r["folders"] == ["设计规范", "设计规范/包装规范"], r)
        check("B3 目录.json 已落盘（字段含 version/folders）",
              os.path.isfile(os.path.join(lib_dir, "目录.json"))
              and json.loads(open(os.path.join(lib_dir, "目录.json"), encoding="utf-8").read())["folders"] == ["设计规范", "设计规范/包装规范"])
        n3 = core.create_item(lib, "礼盒规范", "正文五", category="设计规范/包装规范", topic="通用")
        r = CT.rename_folder(core, {"path": "设计规范/包装规范", "new_name": "礼盒规范"})
        check("B4 重命名子目录：清单更新 + 1 个条目一起移动", r["to"] == "设计规范/礼盒规范" and r["moved"] == 1
              and r["folders"] == ["设计规范", "设计规范/礼盒规范"], r)
        check("B5 条目分类已改为新路径，旧目录已无该条目",
              core.get_item(n3["id"])["category"] == "设计规范/礼盒规范"
              and core.get_item(f1["id"])["category"] == "设计规范")
        check("B6 物理目录按嵌套分类分目录（/ 换成 __ 作为目录名）",
              any("礼盒规范" in d for d in os.listdir(lib_dir)) and core.get_item(n3["id"]) is not None)

        # 非法 / 边界
        ok, why = expect_err(lambda: CT.create_folder(core, {"name": "a/b", "parent": ""}), "bad_folder_name")
        check("B7 新建目录名含 / 被拒绝（400 bad_folder_name）", ok, why)
        ok, why = expect_err(lambda: CT.create_folder(core, {"name": "未分类"}), "bad_folder_name")
        check("B8 保留名「未分类」被拒绝", ok, why)
        ok, why = expect_err(lambda: CT.create_folder(core, {"name": "字" * 21}), "bad_folder_name")
        check("B9 目录名超过 20 字被拒绝", ok, why)
        ok, why = expect_err(lambda: CT.create_folder(core, {"name": "一", "parent": "不存在"}), "folder_not_found")
        check("B10 上级目录不存在 404 folder_not_found", ok, why)
        ok, why = expect_err(lambda: CT.create_folder(core, {"name": "礼盒规范", "parent": "设计规范"}), "folder_exists")
        check("B11 同名目录 409 folder_exists", ok, why)
        ok, why = expect_err(lambda: CT.norm_path("a/b/c/d/e"), "bad_folder_name")
        check("B12 超过 4 层被拒绝", ok, why)
        CT.create_folder(core, {"name": "包装规范", "parent": "设计规范"})
        ok, why = expect_err(lambda: CT.rename_folder(core, {"path": "设计规范/礼盒规范", "new_name": "包装规范"}), "folder_exists")
        check("B13 改名撞同级已有目录 409", ok, why)
        ok, why = expect_err(lambda: CT.rename_folder(core, {"path": "没有这个目录", "new_name": "x"}), "folder_not_found")
        check("B14 重命名不存在目录 404", ok, why)

        # 锁定目录
        item_ops.set_locked(core, f1["id"], True)
        ok, why = expect_err(lambda: CT.rename_folder(core, {"path": "设计规范", "new_name": "设计规范2"}), "folder_locked")
        check("B15 目录内含锁定条目：拒绝重命名 409 folder_locked", ok, why)
        ok, why = expect_err(lambda: CT.delete_folder(core, {"path": "设计规范"}), "folder_locked")
        check("B16 目录内含锁定条目：拒绝删除 409 folder_locked", ok, why)
        item_ops.set_locked(core, f1["id"], False)

        # 空目录保留 + 从条目还原
        CT.create_folder(core, {"name": "空目录"})
        check("B17 空目录持久化并出现在清单末尾", "空目录" in CT.list_folders(core)["folders"])
        with open(os.path.join(lib_dir, "目录.json"), "w", encoding="utf-8") as f:
            f.write("{broken json")
        ff = CT.list_folders(core)["folders"]
        check("B18 目录.json 损坏时容错：从条目分类还原目录", "设计规范" in ff and "设计规范/礼盒规范" in ff, ff)

        # 删除目录 → 条目移到未分类
        r = CT.delete_folder(core, {"path": "设计规范"})
        check("B19 删除目录：递归移动 3 个条目（规范一 / 规范二 / 礼盒规范）并移除子目录记录",
              r["moved_to_uncat"] == 3 and [x for x in r["folders"] if x.startswith("设计规范")] == [], r)
        check("B20 被删目录下条目 category 清空",
              core.get_item(f1["id"])["category"] == "" and core.get_item(n3["id"])["category"] == ""
              and core.get_item(f2["id"])["category"] == "")
        check("B21 未分类条目未被移动（原文仍正常）",
              core.get_item(u1["id"])["category"] == "" and core.get_item(u2["id"])["category"] == "未分类")
        # 深层目录重命名
        CT.create_folder(core, {"name": "L1"})
        CT.create_folder(core, {"name": "L2", "parent": "L1"})
        x = core.create_item(lib, "深层", "正文六", category="L1/L2", topic="通用")
        rr = CT.rename_folder(core, {"path": "L1", "new_name": "甲"})
        check("B22 重命名含子目录的目录：子目录路径跟着改，深层条目分类前缀更新",
              rr["folders"] == ["甲", "甲/L2"] and core.get_item(x["id"])["category"] == "甲/L2", rr)
    finally:
        shutil.rmtree(td, ignore_errors=True)


def section_c():
    print("== C HTTP ==")
    td = tempfile.mkdtemp(prefix="gx_cathttp_")
    old_fault = os.environ.get("GX_FAULT_DIR")
    os.environ["GX_FAULT_DIR"] = os.path.join(td, "faults")
    try:
        core = Core(td)
        app = app_mod.create_app(core, RuntimeConfig())
        cl = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
        r = cl.post("/api/v1/libraries", json={"name": "目录HTTP库", "mode": "standard"})
        lib = (r.json().get("libraries") or [{}])[0].get("library_id")
        cl.post("/api/v1/libraries/current", json={"library_id": lib})
        check("C1 创建并切换知识库成功", r.status_code == 201 and bool(lib), r.text[:200])
        r = cl.post("/api/v1/items", json={"title": "HTTP条目A", "body": "正文", "category": "设计规范", "topic": "通用"})
        ia = r.json()["item"]["id"]
        r = cl.post("/api/v1/items", json={"title": "HTTP条目B", "body": "正文", "topic": "通用"})
        ib = r.json()["item"]["id"]
        r = cl.get("/api/v1/categories?library_id=" + lib)
        check("C2 GET 分类接口：由条目推导出 设计规范", r.status_code == 200 and r.json()["folders"] == ["设计规范"], r.text[:200])
        r = cl.post("/api/v1/categories", json={"name": "包装规范", "parent": "设计规范", "library_id": lib})
        check("C3 POST 新建子目录 201", r.status_code == 201 and r.json()["path"] == "设计规范/包装规范"
              and r.json()["folders"] == ["设计规范", "设计规范/包装规范"], r.text[:240])
        r = cl.post("/api/v1/categories", json={"name": "包装规范", "parent": "设计规范", "library_id": lib})
        check("C4 POST 重复目录 409", r.status_code == 409 and r.json()["error"]["code"] == "folder_exists", r.text[:200])
        r = cl.post("/api/v1/categories", json={"name": "坏/名", "library_id": lib})
        check("C5 POST 非法目录名 400", r.status_code == 400 and r.json()["error"]["code"] == "bad_folder_name", r.text[:200])
        r = cl.patch("/api/v1/items/" + ia, json={"category": "设计规范/包装规范"})
        check("C6 PATCH 条目移动到嵌套目录成功", r.status_code == 200 and r.json()["item"]["category"] == "设计规范/包装规范")
        r = cl.patch("/api/v1/categories", json={"path": "设计规范/包装规范", "new_name": "礼盒规范", "library_id": lib})
        check("C7 PATCH 重命名目录：条目一起移动", r.status_code == 200 and r.json()["to"] == "设计规范/礼盒规范"
              and r.json()["moved"] == 1 and r.json()["folders"] == ["设计规范", "设计规范/礼盒规范"], r.text[:240])
        r = cl.get("/api/v1/items/" + ia)
        check("C8 重命名后条目分类已是新路径", r.json()["item"]["category"] == "设计规范/礼盒规范", r.text[:160])
        # 移到未分类（空字符串）与移回
        r = cl.patch("/api/v1/items/" + ib, json={"category": ""})
        check("C9 未分类条目 PATCH category 空串保持未分类", r.status_code == 200 and r.json()["item"]["category"] == "", r.text[:160])
        r = cl.delete("/api/v1/categories?path=" + "设计规范".replace("设", "%E8%AE%BE") + "&library_id=" + lib)
        check("C10 DELETE 递归删除目录：1 个条目移到未分类", r.status_code == 200 and r.json()["moved_to_uncat"] == 1
              and r.json()["folders"] == [], r.text[:240])
        r = cl.get("/api/v1/items/" + ia)
        check("C11 删除目录后条目回到未分类", r.json()["item"]["category"] == "", r.text[:160])
        r = cl.delete("/api/v1/categories?path=%E4%B8%8D%E5%AD%98%E5%9C%A8")
        check("C12 DELETE 不存在目录 404", r.status_code == 404 and r.json()["error"]["code"] == "folder_not_found", r.text[:200])
        r = cl.get("/api/v1/categories?library_id=lib_not_exist")
        check("C13 GET 不存在知识库 404", r.status_code == 404 and r.json()["error"]["code"] == "library_not_found", r.text[:200])
        cl.post("/api/v1/categories", json={"name": "锁定测试", "library_id": lib})
        r = cl.patch("/api/v1/items/" + ia, json={"category": "锁定测试"})
        rl = cl.post("/api/v1/items/" + ia + "/lock", json={"locked": True})
        r2 = cl.delete("/api/v1/categories?path=%E9%94%81%E5%AE%9A%E6%B5%8B%E8%AF%95&library_id=" + lib)
        r2b = cl.patch("/api/v1/categories", json={"path": "锁定测试", "new_name": "锁定改名", "library_id": lib})
        check("C14 目录内条目锁定后 DELETE / 重命名目录 409 folder_locked",
              r.status_code == 200 and rl.status_code == 200 and r2.status_code == 409
              and r2.json()["error"]["code"] == "folder_locked" and r2b.status_code == 409
              and r2b.json()["error"]["code"] == "folder_locked", (r2.text[:160], r2b.text[:160]))
        cl.post("/api/v1/items/" + ia + "/lock", json={"locked": False})
        r3 = cl.delete("/api/v1/categories?path=%E9%94%81%E5%AE%9A%E6%B5%8B%E8%AF%95&library_id=" + lib)
        check("C15 解锁后可正常删除目录", r3.status_code == 200 and r3.json()["folders"] == [], r3.text[:200])
        r = cl.get("/api/v1/logs?limit=30")
        acts = [x.get("action") for x in r.json().get("logs", [])] if r.status_code == 200 else []
        check("C16 操作日志记录 category_create / category_rename / category_delete",
              all(a in acts for a in ("category_create", "category_rename", "category_delete")), acts[:12])
    finally:
        if old_fault is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_fault
        shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    section_a()
    section_b()
    section_c()
    print("=" * 46)
    print("PASS=%d FAIL=%d TOTAL=%d" % (len(PASS), len(FAIL), len(PASS) + len(FAIL)))
    if FAIL:
        for x in FAIL:
            print("  FAIL " + x)
        sys.exit(1)
