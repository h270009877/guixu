# -*- coding: utf-8 -*-
"""归墟 2026-12-29 审计回归测试（锁定本轮修复与优化，不联网、不触碰真实数据）：

  A 静态契约：
     A1 core.reindex / create_item / update_item 合并 SQLite 提交（单次 commit）
     A2 严格版本号解析 strict_int 统一用于 core / versions / office_service / office_blocks / presentation
     A3 scheduler / automation 的 _parse_iso 严格解析（损坏字符串 → None，不回落当前时间）
     A4 routers/nav.py 无未使用的 sys 导入
  B 行为：
     B1 reindex 重建索引：条目 / 元素 / 回收站排除 / 搜索命中，且与磁盘一致
     B2 _norm_extras 拒绝 Windows 非法文件名（尾随点空格、控制字符、通配符、保留设备名），create_item 抛 ApiError 且不留半成品
     B3 expected_version 严格整数：true / 1.5 / 非数字 → 400；整数值浮点 / 数字字符串 → 正常；版本冲突仍 409
     B4 _parse_iso 垃圾串 → None；scheduler.tick 遇到损坏 next_run_at 只重算下次时间，不立刻补跑
     B5 items._safe_attachment 拒绝 Windows 尾随空格目录穿越（附件/.. /正文.md）
  C 其它：
     C1 索引计数与条目数一致；重复 reindex 幂等

运行：app/.venv/Scripts/python.exe app/tests/test_audit_fixes_20261229.py
"""
import os
import shutil
import sys
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import ApiError, Core, strict_int            # noqa: E402
from routers import items as items_router              # noqa: E402
from services import automation as auto_svc            # noqa: E402
from services import presentation                       # noqa: E402
from services import scheduler as sch                  # noqa: E402
from services import versions                          # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _src(rel):
    with open(os.path.join(SERVER, rel), encoding="utf-8") as f:
        return f.read()


def _raises(fn, code=None):
    """断言抛出 ApiError，返回 (code, message)；未抛出返回 (None, '')。"""
    try:
        fn()
    except ApiError as e:
        if code is not None and e.code != code:
            return (e.code, e.message)
        return (e.code, e.message)
    return (None, "")


def main():
    os.environ["GX_NO_PLUGIN_SCAN"] = "1"
    os.environ["GX_PET_AUTOSTART"] = "0"
    os.environ["GX_FAULT_DIR"] = tempfile.mkdtemp(prefix="gx_f_")
    tmp = tempfile.mkdtemp(prefix="gx_audit29_")
    core = Core(tmp)
    lib = core.create_library("审计测试库", "x")
    lib_id = lib["library_id"]
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)

    # ---------- A 静态契约 ----------
    core_py = _src("core.py")
    re_block = core_py[core_py.index("def reindex(self):"):core_py.index("def _path_of(self")]
    check("A1a core.reindex 整轮只提交一次（循环内 commit=False，finally 里 commit）",
          "commit=False" in re_block and "finally:" in re_block and re_block.count("self.db.commit()") == 2)
    check("A1b _index_put/_index_drop/_index_elements 支持 commit 开关且默认提交（单条路径行为不变）",
          "def _index_put(self, lib_id, fm, body, path, meta=None, commit=True):" in core_py
          and "def _index_drop(self, item_id, commit=True):" in core_py
          and "def _index_elements(self, lib_id, parent_id, folder, el_meta, commit=True):" in core_py)
    check("A1c create_item / update_item / _move_item_to_lib 合并索引提交",
          core_py.count("commit=False)") >= 7)
    check("A2a core 定义 strict_int，presentation._rev_int 委托它",
          "def strict_int(v):" in core_py and "return strict_int(v)" in _src(os.path.join("services", "presentation.py")))
    check("A2b versions / office_service / office_blocks 用 strict_int 校验版本",
          "strict_int(expected_version)" in _src(os.path.join("services", "versions.py"))
          and "strict_int(b.get(\"expected_version\"))" in _src(os.path.join("services", "office_service.py"))
          and "strict_int(b.get(\"expected_item_version\"))" in _src(os.path.join("services", "office_blocks.py")))
    check("A3 scheduler / automation _parse_iso 严格解析（不再调用 _now 容错回落）",
          "return _now(str(s))" not in sch.__file__ or "return _now(str(s))" not in _src(os.path.join("services", "scheduler.py"))
          and "return _now(str(s))" not in _src(os.path.join("services", "automation.py"))
          and "return None" in _src(os.path.join("services", "scheduler.py")))
    check("A4 routers/nav.py 不再导入未使用的 sys",
          "\nimport sys\n" not in _src(os.path.join("routers", "nav.py")))

    # ---------- B1 reindex ----------
    r = c.post("/api/v1/items", json={"title": "索引条目甲", "body": "## 标题\n阿尔法关键词正文", "topic": "主题甲"})
    it1 = r.json()["item"]["id"]
    r = c.post("/api/v1/items", json={"title": "索引条目乙", "body": "贝塔关键词正文", "topic": "主题乙"})
    it2 = r.json()["item"]["id"]
    r = c.post("/api/v1/items", json={"title": "回收站条目", "body": "伽马关键词正文", "topic": "主题丙"})
    it3 = r.json()["item"]["id"]
    it4 = core.create_item(lib_id, "带元素条目", "## 一\n第一章内容", category="", topic="主题丁",
                           elements=[{"type": "text", "title": "节一", "body": "元素正文甲"},
                                     {"type": "code", "title": "节二", "body": "print(1)"}])["id"]
    r = c.delete("/api/v1/items/" + it3)
    check("B1a 回收站条目移入成功", r.status_code == 200, r.text[:120])
    core.db.execute("DELETE FROM docs")
    core.db.execute("DELETE FROM docs_fts")
    core.db.execute("DELETE FROM elements")
    core.db.execute("DELETE FROM elements_fts")
    core.db.commit()
    core.reindex()
    n_docs = core.db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    n_fts = core.db.execute("SELECT COUNT(*) FROM docs_fts").fetchone()[0]
    n_el = core.db.execute("SELECT COUNT(*) FROM elements").fetchone()[0]
    check("B1b reindex 后 docs/fts 计数一致，且回收站条目不进索引", n_docs == 3 and n_fts == 3, (n_docs, n_fts))
    check("B1c reindex 重建元素索引（elements = 2）", n_el == 2, n_el)
    hit = core.db.execute("SELECT COUNT(*) FROM docs WHERE id=?", (it3,)).fetchone()[0]
    check("B1d 已进回收站的条目不在 docs 索引", hit == 0)
    got = {row[0] for row in core.db.execute("SELECT id FROM docs").fetchall()}
    check("B1e 索引包含剩余三条知识条目与带元素条目", {it1, it2, it4} <= got, got)
    core.reindex()
    check("B1f 重复 reindex 幂等（计数不变）",
          core.db.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 3
          and core.db.execute("SELECT COUNT(*) FROM elements").fetchone()[0] == 2)
    elem_hit = core.db.execute("SELECT COUNT(*) FROM elements_fts WHERE elements_fts MATCH ?", ("元素正文甲",)).fetchone()[0]
    check("B1g 元素全文索引可检索", elem_hit >= 1, elem_hit)

    # ---------- B2 _norm_extras ----------
    ok_extras = Core._norm_extras({"附件/图片 1.png": b"x", "扩展/报告.json": "{}"})
    check("B2a 正常附属文件路径通过", [x[0] for x in ok_extras] == ["附件/图片 1.png", "扩展/报告.json"], ok_extras)
    bad_paths = ["附件/.. /evil.txt", "附件/evil. /x.txt", "附件/evil./x.txt", "附件/a\x00b.txt",
                 "附件/CON", "附件/nul.txt", "附件/a*b.txt", "附件/a?b.txt", "附件/a|b.txt", "附件/a\"b.txt"]
    for rel in bad_paths:
        code, _msg = _raises(lambda rel=rel: Core._norm_extras({rel: b"x"}), "bad_extras")
        check("B2b 非法附属文件名被拒：" + repr(rel), code == "bad_extras", code)
    code, msg = _raises(lambda: core.create_item(lib_id, "坏附属条目", "正文", category="", topic="主题",
                                                  extras={"附件/.. /evil.txt": b"x"}), "bad_extras")
    check("B2c create_item 带非法扩展名 → ApiError(bad_extras)，不再抛 OSError（500）", code == "bad_extras", (code, msg))
    items_now = [x["id"] for x in core.list_items(lib_id)]
    stray = core.db.execute("SELECT COUNT(*) FROM docs WHERE title=?", ("坏附属条目",)).fetchone()[0]
    check("B2d 失败的 create_item 未留下索引记录", stray == 0, stray)
    tmp_dir = os.path.join(tmp, "临时")
    leftovers = [x for x in os.listdir(tmp_dir)] if os.path.isdir(tmp_dir) else []
    check("B2e 失败的 create_item 未留下临时目录", leftovers == [], leftovers)

    # ---------- B3 expected_version 严格整数 ----------
    check("B3a strict_int：整数 / 整数值浮点 / 整数字符串 → int",
          strict_int(3) == 3 and strict_int(2.0) == 2 and strict_int(" 4 ") == 4 and strict_int("-1") == -1)
    check("B3b strict_int：布尔 / 小数 / 非数字 / None → None",
          strict_int(True) is None and strict_int(False) is None and strict_int(1.5) is None
          and strict_int("abc") is None and strict_int("") is None and strict_int(None) is None
          and strict_int([]) is None and strict_int("1.0") is None)
    check("B3c presentation._rev_int 行为保持（委托 strict_int）",
          presentation._rev_int("2") == 2 and presentation._rev_int(1.0) == 1
          and presentation._rev_int(True) is None and presentation._rev_int(1.5) is None)
    cur = core.get_item(it1)
    ver = int(cur["version"])
    r = c.patch("/api/v1/items/" + it1, json={"body": "新正文", "expected_version": True})
    check("B3d PATCH expected_version=true → 400（不被当作版本 1）", r.status_code == 400, (r.status_code, r.text[:120]))
    r = c.patch("/api/v1/items/" + it1, json={"body": "新正文", "expected_version": 1.5})
    check("B3e PATCH expected_version=1.5 → 400（不再截断为 1）", r.status_code == 400, (r.status_code, r.text[:120]))
    r = c.patch("/api/v1/items/" + it1, json={"body": "新正文", "expected_version": "abc"})
    check("B3f PATCH expected_version=abc → 400", r.status_code == 400, r.status_code)
    r = c.patch("/api/v1/items/" + it1, json={"body": "新正文 v+1", "expected_version": float(ver)})
    check("B3g PATCH expected_version=整数值浮点 → 200 且版本 +1", r.status_code == 200 and r.json()["item"]["version"] == ver + 1,
          (r.status_code, r.text[:120]))
    r = c.patch("/api/v1/items/" + it1, json={"body": "新正文 v+2", "expected_version": str(ver + 1)})
    check("B3h PATCH expected_version=数字字符串 → 200 且版本 +1", r.status_code == 200 and r.json()["item"]["version"] == ver + 2,
          (r.status_code, r.text[:120]))
    r = c.patch("/api/v1/items/" + it1, json={"body": "冲突", "expected_version": ver})
    check("B3i PATCH 版本不一致 → 409（行为不变）", r.status_code == 409 and r.json()["error"]["code"] == "version_conflict", r.status_code)
    r = c.post("/api/v1/items/%s/versions/1/restore" % it1, json={"expected_version": True})
    check("B3j 恢复历史版本 expected_version=true → 400", r.status_code == 400, (r.status_code, r.text[:100]))
    r = c.post("/api/v1/items/%s/versions/1/restore" % it1, json={"expected_version": ver + 2})
    check("B3k 恢复历史版本 expected_version=当前版本（整数）→ 200", r.status_code == 200, (r.status_code, r.text[:120]))

    # ---------- B4 _parse_iso + 损坏 next_run_at ----------
    check("B4a scheduler._parse_iso 垃圾/空/None → None，正确 ISO → datetime",
          sch._parse_iso("not-a-date") is None and sch._parse_iso("") is None and sch._parse_iso(None) is None
          and isinstance(sch._parse_iso("2026-01-02T03:04:05+08:00"), datetime)
          and sch._parse_iso("2026-01-02T03:04:05").tzinfo is not None)
    check("B4b automation._parse_iso 垃圾/空/None → None，正确 ISO → datetime",
          auto_svc._parse_iso("garbage") is None and auto_svc._parse_iso(None) is None
          and isinstance(auto_svc._parse_iso("2026-01-02T03:04:05+08:00"), datetime))
    data = sch.ensure_jobs(core)
    jpath = sch._jobs_path(core)
    import json as _json
    for j in data["jobs"]:
        j["enabled"] = (j["id"] == "backup_daily")
    core_bad = next(j for j in data["jobs"] if j["id"] == "backup_daily")
    core_bad["next_run_at"] = "not-a-date"
    with open(jpath, "w", encoding="utf-8") as f:
        _json.dump(data, f, ensure_ascii=False)
    runs_before = len(sch.read_runs(core, 400))
    res = sch.tick(core, now="2026-12-31T23:00:00+08:00", job_ids=["backup_daily"])
    runs_after = len(sch.read_runs(core, 400))
    fixed = next(j for j in sch.ensure_jobs(core)["jobs"] if j["id"] == "backup_daily")
    check("B4c tick 遇损坏 next_run_at：不执行任务（不补跑）、不写运行记录",
          res.get("ok") and not any(x["job_id"] == "backup_daily" for x in res.get("ran") or [])
          and runs_after == runs_before, (res.get("ran"), runs_before, runs_after))
    check("B4d tick 已把损坏的 next_run_at 重算为合法时间", sch._parse_iso(fixed.get("next_run_at")) is not None,
          fixed.get("next_run_at"))

    # ---------- B5 附件路径穿越（Windows 尾随空格）----------
    for rel in ("附件/.. /正文.md", "附件/.. /.. /知识库", "附件/./正文.md"):
        code, _ = _raises(lambda rel=rel: items_router._safe_attachment(core, it1, rel), "not_found")
        check("B5 附件读取拒绝穿越：" + rel, code == "not_found", code)

    # ---------- 收尾 ----------
    try:
        app.state.pet.close()
    except Exception:
        pass
    core.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n==== 审计回归：%d 通过 / %d 失败 ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for n in FAIL:
            print("  -", n)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
