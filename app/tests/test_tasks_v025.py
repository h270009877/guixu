# -*- coding: utf-8 -*-
"""归墟 v0.25「任务看板 + 来源回链」自动化测试。

运行：app/.venv/Scripts/python.exe app/tests/test_tasks_v025.py

覆盖：
  A 静态契约：tasks.js 四列/来源回跳/转任务入口，前端样式与入口标记
  B 创建：必填标题 / 默认状态 todo / 草案 draft / 字段裁剪 / 来源对象 / 清单 / 截止校验
  C 列表与筛选：counts、columns、status=open/blocked/草稿、item_id 来源筛选、q 关键词
  D 状态流转：draft→todo→doing→review→done→todo；非法流转 409 bad_transition；重复移动 unchanged
  E 编辑：PATCH 标题/目标/优先级/清单/来源/通过 PATCH 改状态也走流转校验
  F 阻塞：标阻塞/解除、已完成任务不可标阻塞 409、blocked 计数
  G 评论与清单勾选：201 评论、空评论 400、勾选翻转、越界 400
  H 删除：204? 200 deleted、不存在 404、badge 未完成数
  I 技能门控：停用 tasks → 创建 409 skill_disabled；日志 task_create / task_move / task_delete
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from seed import seed_if_empty              # noqa: E402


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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _err(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def main():
    # ---------- A 静态契约 ----------
    tjs = open(os.path.join(WEB, "tasks.js"), encoding="utf-8").read()
    check("A1 tasks.js 存在并暴露 GxTasks", os.path.isfile(os.path.join(WEB, "tasks.js")) and "GxTasks" in tjs, None)
    check("A2 tasks.js 含四列/来源回跳/转任务/接口",
          all(k in tjs for k in ("/tasks", "goSource", "quickFrom", "data-tk-src", "data-tk-move", "highlight", "draft")), None)
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    check("A3 index 含任务页签与入口", 'id="tasksWrap"' in html and 'id="btnTasks"' in html and "/tasks.js" in html, None)
    css = open(os.path.join(WEB, "v026.css"), encoding="utf-8").read()
    check("A4 样式含任务看板与高亮闪烁", all(k in css for k in (".tk-cols", ".tk-src", ".sum-to-task"))
          and ".ref-flash" in open(os.path.join(WEB, "app.css"), encoding="utf-8").read(), None)
    appjs = _web_js()
    check("A5 app.js 含来源高亮、总结转任务、视图切换",
          all(k in appjs for k in ("function flashBodyText", "data-act-idx", "data-xa-act", "tasks-mode", "GxTasks.open")), None)

    data = tempfile.mkdtemp(prefix="gx_tasks_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        lib_id = next(l for l in libs if l["mode"] == "standard")["library_id"]
        it = c.post("/api/v1/items", json={"library_id": lib_id, "title": "白底图精修 SOP",
                                           "body": "# 白底图精修 SOP\n\n- 主光方向与投影方向一致\n- 出图后核对金属反光\n",
                                           "category": "视觉规范", "topic": "精修", "tags": ["精修"]}).json()["item"]

        # ---------- B 创建 ----------
        r = c.post("/api/v1/tasks", json={"title": "  "})
        check("B1 空标题 400 title_required", r.status_code == 400 and _err(r) == "title_required", r.text[:200])
        r = c.post("/api/v1/tasks", json={"title": "出图后核对金属反光", "goal": "减少返工", "priority": "high",
                                          "due": "2030-01-01",
                                          "source": {"item_id": it["id"], "item_title": it["title"], "section": "正文",
                                                     "quote": "出图后核对金属反光"},
                                          "checklist": ["整理反光案例", {"text": "写进 SOP", "done": True}]})
        t1 = r.json().get("task") or {}
        tid1 = t1.get("id") or ""
        check("B2 创建任务 201 默认状态 todo", r.status_code == 201 and t1.get("status") == "todo" and t1.get("status_label") == "待办", r.text[:200])
        check("B3 字段完整（目标/优先级/截止/来源/清单）",
              t1.get("goal") == "减少返工" and t1.get("priority") == "high" and t1.get("priority_label") == "高"
              and t1.get("due") == "2030-01-01" and (t1.get("source") or {}).get("quote") == "出图后核对金属反光"
              and (t1.get("source") or {}).get("item_id") == it["id"]
              and len(t1.get("checklist") or []) == 2 and t1["checklist"][1].get("done") is True, t1)
        check("B4 下一步提示 draft→todo 以外：todo 的下一步是 doing",
              t1.get("next_status") == "doing" and "doing" in (t1.get("allowed_next") or []), t1.get("allowed_next"))

        r = c.post("/api/v1/tasks", json={"title": "草案：问归墟对话转任务", "status": "draft"})
        td = r.json().get("task") or {}
        check("B5 可直接建草案（status=draft）", r.status_code == 201 and td.get("status") == "draft" and td.get("next_status") == "todo", r.text[:200])
        check("B6 标题过长 400", c.post("/api/v1/tasks", json={"title": "字" * 300}).status_code == 400, None)
        check("B7 非法状态 400", c.post("/api/v1/tasks", json={"title": "x", "status": "nope"}).status_code == 400, None)
        check("B8 非法优先级 400", c.post("/api/v1/tasks", json={"title": "x", "priority": "urgent"}).status_code == 400, None)
        check("B9 非法截止日期 400", c.post("/api/v1/tasks", json={"title": "x", "due": "2030/01/01"}).status_code == 400, None)
        check("B10 非法清单 400", c.post("/api/v1/tasks", json={"title": "x", "checklist": "abc"}).status_code == 400, None)

        # 一条逾期任务（2020 年截止）
        r = c.post("/api/v1/tasks", json={"title": "逾期示例", "due": "2020-01-01", "source": {"item_id": "kb_none", "quote": "x"}})
        t_over = r.json().get("task") or {}
        check("B11 过期未完成任务标记 overdue", t_over.get("overdue") is True and t_over.get("due") == "2020-01-01", t_over)

        # ---------- C 列表与筛选 ----------
        d = c.get("/api/v1/tasks").json()
        cnt = d.get("counts") or {}
        check("C1 counts 统计正确", cnt.get("todo") == 2 and cnt.get("draft") == 1 and cnt.get("total") == 3
              and cnt.get("open") == 3 and cnt.get("overdue") == 1, cnt)
        check("C2 columns 四列顺序", d.get("columns") == ["todo", "doing", "review", "done"], d.get("columns"))
        check("C3 flow 含状态流转信息", isinstance(d.get("flow"), dict) and "review" in d.get("flow", {}), d.get("flow"))
        d_draft = c.get("/api/v1/tasks", params={"status": "draft"}).json()
        check("C4 status=draft 过滤", len(d_draft.get("tasks") or []) == 1 and d_draft["tasks"][0]["status"] == "draft", d_draft.get("counts"))
        d_open = c.get("/api/v1/tasks", params={"status": "open"}).json()
        check("C5 status=open 不含 done", all(t.get("status") != "done" for t in d_open.get("tasks") or []) and len(d_open.get("tasks") or []) == 3, len(d_open.get("tasks") or []))
        d_item = c.get("/api/v1/tasks", params={"item_id": it["id"]}).json()
        check("C6 item_id 来源筛选", len(d_item.get("tasks") or []) == 1 and d_item["tasks"][0]["id"] == tid1, d_item.get("counts"))
        d_q = c.get("/api/v1/tasks", params={"q": "金属"}).json()
        check("C7 q 关键词匹配标题", len(d_q.get("tasks") or []) == 1 and d_q["tasks"][0]["id"] == tid1, d_q.get("counts"))
        check("C8 非法 status 过滤 400", c.get("/api/v1/tasks", params={"status": "weird"}).status_code == 400, None)

        # ---------- D 状态流转 ----------
        r = c.post(f"/api/v1/tasks/{td['id']}/move", json={"status": "doing"})
        check("D1 草案不能直接 → 进行中（409 bad_transition）", r.status_code == 409 and _err(r) == "bad_transition", r.text[:200])
        r = c.post(f"/api/v1/tasks/{td['id']}/move", json={"status": "todo"})
        check("D2 草案 → 待办（确认入列）", r.status_code == 200 and r.json()["task"]["status"] == "todo", r.text[:200])
        r = c.post(f"/api/v1/tasks/{td['id']}/move", json={"status": "todo"})
        check("D3 同状态移动返回 unchanged", r.status_code == 200 and r.json().get("unchanged") is True, r.text[:200])
        r = c.post(f"/api/v1/tasks/{td['id']}/move", json={"status": "review"})
        check("D4 待办不能直接 → 待验收（409）", r.status_code == 409 and _err(r) == "bad_transition", r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "doing", "note": "开始做"})
        check("D5 待办 → 进行中", r.status_code == 200 and r.json()["task"]["status"] == "doing", r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "done"})
        check("D6 进行中不能直接 → 完成（必须经待验收，409）", r.status_code == 409 and _err(r) == "bad_transition", r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "review"})
        check("D7 进行中 → 待验收", r.status_code == 200 and r.json()["task"]["status"] == "review", r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "done"})
        tdone = r.json().get("task") or {}
        check("D8 待验收 → 完成并写 completed_at", r.status_code == 200 and tdone.get("status") == "done" and bool(tdone.get("completed_at")), tdone)
        r = c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "todo"})
        check("D9 完成后可重开 → 待办（清空 completed_at）", r.status_code == 200 and r.json()["task"]["status"] == "todo"
              and not r.json()["task"].get("completed_at"), r.text[:200])
        hist = c.get(f"/api/v1/tasks/{tid1}").json()["task"].get("status_history") or []
        check("D10 status_history 记录完整流转", [x.get("to") for x in hist] == ["todo", "doing", "review", "done", "todo"],
              [x.get("to") for x in hist])
        check("D11 非法状态值 400", c.post(f"/api/v1/tasks/{tid1}/move", json={"status": "xx"}).status_code == 400, None)
        check("D12 任务不存在 404", c.post("/api/v1/tasks/t_nope/move", json={"status": "todo"}).status_code == 404, None)

        # ---------- E 编辑 ----------
        r = c.patch(f"/api/v1/tasks/{tid1}", json={"title": "出图后核对金属反光（新版）", "priority": "low", "goal": "改目标",
                                                   "checklist": ["A", "B", "C"], "source": {"item_id": it["id"], "section": "正文", "quote": "主光方向与投影方向一致"}})
        te = r.json().get("task") or {}
        check("E1 PATCH 更新标题/优先级/目标/清单/来源",
              r.status_code == 200 and te.get("title") == "出图后核对金属反光（新版）" and te.get("priority") == "low"
              and te.get("goal") == "改目标" and len(te.get("checklist") or []) == 3
              and (te.get("source") or {}).get("quote") == "主光方向与投影方向一致", te)
        r = c.patch(f"/api/v1/tasks/{tid1}", json={"status": "review"})
        check("E2 PATCH 改状态也走流转校验（todo→review 非法 409）", r.status_code == 409 and _err(r) == "bad_transition", r.text[:200])
        r = c.patch(f"/api/v1/tasks/{tid1}", json={"status": "doing"})
        check("E3 PATCH 合法流转生效（todo→doing）", r.status_code == 200 and r.json()["task"]["status"] == "doing", r.text[:200])
        check("E4 PATCH 空标题 400", c.patch(f"/api/v1/tasks/{tid1}", json={"title": ""}).status_code == 400, None)
        check("E5 PATCH 非数字 due 400", c.patch(f"/api/v1/tasks/{tid1}", json={"due": "abc"}).status_code == 400, None)

        # ---------- F 阻塞 ----------
        r = c.post(f"/api/v1/tasks/{tid1}/block", json={"blocked": True, "reason": "等客户确认材质"})
        tb = r.json().get("task") or {}
        check("F1 标阻塞并记原因", r.status_code == 200 and tb.get("blocked") is True and tb.get("blocked_reason") == "等客户确认材质", tb)
        cnt2 = c.get("/api/v1/tasks", params={"status": "blocked"}).json()
        check("F2 blocked 过滤与计数", len(cnt2.get("tasks") or []) == 1 and cnt2["counts"].get("blocked") == 1, cnt2.get("counts"))
        r = c.post(f"/api/v1/tasks/{tid1}/block", json={"blocked": False})
        check("F3 解除阻塞清空原因", r.status_code == 200 and r.json()["task"].get("blocked") is False and r.json()["task"].get("blocked_reason") == "", r.text[:200])
        c.post("/api/v1/tasks", json={"title": "已完成不可阻塞"})
        tdone_id = next(t["id"] for t in c.get("/api/v1/tasks").json()["tasks"] if t["title"] == "已完成不可阻塞")
        c.post(f"/api/v1/tasks/{tdone_id}/move", json={"status": "doing"})
        c.post(f"/api/v1/tasks/{tdone_id}/move", json={"status": "review"})
        c.post(f"/api/v1/tasks/{tdone_id}/move", json={"status": "done"})
        r = c.post(f"/api/v1/tasks/{tdone_id}/block", json={"blocked": True, "reason": "x"})
        check("F4 已完成任务不可标阻塞（409）", r.status_code == 409 and _err(r) == "bad_transition", r.text[:200])

        # ---------- G 评论与清单 ----------
        r = c.post(f"/api/v1/tasks/{tid1}/comments", json={"text": "客户已确认"})
        check("G1 添加评论 201 返回评论", r.status_code == 201 and (r.json().get("comment") or {}).get("text") == "客户已确认", r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/comments", json={"text": "   "})
        check("G2 空评论 400", r.status_code == 400, r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/checklist/0/toggle")
        check("G3 勾选清单第 0 项", r.status_code == 200 and r.json()["task"]["checklist"][0]["done"] is True, r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/checklist/0/toggle")
        check("G4 再勾一次取消", r.status_code == 200 and r.json()["task"]["checklist"][0]["done"] is False, r.text[:200])
        r = c.post(f"/api/v1/tasks/{tid1}/checklist/99/toggle")
        check("G5 清单越界 400", r.status_code == 400, r.text[:200])
        check("G6 给不存在任务加评论 404", c.post("/api/v1/tasks/t_nope/comments", json={"text": "x"}).status_code == 404, None)

        # ---------- H 删除与角标 ----------
        d_pre = c.get("/api/v1/tasks").json()["counts"]
        r = c.delete(f"/api/v1/tasks/{tdone_id}")
        check("H1 删除任务 200", r.status_code == 200 and r.json().get("deleted") == tdone_id, r.text[:200])
        d_post = c.get("/api/v1/tasks").json()["counts"]
        check("H2 删除后计数减 1", d_post.get("total") == d_pre.get("total") - 1, (d_pre, d_post))
        check("H3 删除不存在任务 404", c.delete("/api/v1/tasks/t_nope").status_code == 404, None)
        d_item2 = c.get("/api/v1/tasks", params={"item_id": it["id"]}).json()
        check("H4 删除后来源回链任务仍在（t1 保留）", any(t["id"] == tid1 for t in d_item2.get("tasks") or []), d_item2.get("counts"))

        # ---------- I 门控与日志 ----------
        r = c.patch("/api/v1/skills/tasks", json={"enabled": False})
        check("I1 停用任务技能", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
        r = c.post("/api/v1/tasks", json={"title": "停用后创建"})
        check("I2 停用后创建任务 409 skill_disabled", r.status_code == 409 and _err(r) == "skill_disabled", r.text[:200])
        c.patch("/api/v1/skills/tasks", json={"enabled": True})
        r = c.post("/api/v1/tasks", json={"title": "重新启用后创建"})
        check("I3 重新启用后可创建", r.status_code == 201, r.text[:200])
        logs = c.get("/api/v1/logs", params={"limit": 40}).json().get("logs", [])
        acts = [l.get("action") for l in logs]
        check("I4 软件日志记录 task_create/task_move/task_comment/task_delete",
              all(a in acts for a in ("task_create", "task_move", "task_comment", "task_delete")), acts[:14])
    finally:
        c.close()
        shutil.rmtree(data, ignore_errors=True)

    print("\n==== 任务看板 v0.25 测试：PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
