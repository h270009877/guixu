# -*- coding: utf-8 -*-
"""归墟 v0.26「定时巡检 + 技能中心」自动化测试。

运行：app/.venv/Scripts/python.exe app/tests/test_cron_skills_v026.py

覆盖：
  A 静态契约：cron.js / skills.js / 样式 / 入口 / 服务启动挂调度线程
  B 定时巡检：4 个预设、日程校验、compute_next（每日/每周）、新建/改日程/删除（预设不可删）、summary_batch 上限钳制
  C 立即运行与运行记录：checkup / backup_and_verify / verify_latest、runs 过滤、last_run 与 next_run_at 更新
  D tick 调度：到期执行、错过只补跑一次（catchup）、不重复执行、停用 scheduler 跳过
  E 技能中心：9 张能力卡、依赖/状态、试跑、启停门控（409 skill_disabled）
  F 学习技能：本地目录 → 草稿 → 试跑 → 登记；未试跑不可登记 409；删除草稿；异常来源 400；出站关闭拒绝 URL
  G 日志：cron_run / skill_trial / skill_toggle / skill_learn / skill_draft_trial / skill_register
"""
import json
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
from services import scheduler as sch       # noqa: E402

PASS, FAIL = [], []
BOOKS_KB_IDS = ("book_to_skill", "page_reader", "faithful_verify", "cited_qa")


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
    cjs = open(os.path.join(WEB, "cron.js"), encoding="utf-8").read()
    sjs = open(os.path.join(WEB, "skills.js"), encoding="utf-8").read()
    check("A1 cron.js 暴露 GxCron 并接入 /cron/jobs、运行、改日程",
          all(k in cjs for k in ("GxCron", "/cron/jobs", "/run", "/cron/jobs", "data-cr-toggle", "data-cr-run", "data-cr-edit")), None)
    check("A2 skills.js 暴露 GxSkills 并接入能力卡/试跑/学习/登记",
          all(k in sjs for k in ("GxSkills", "/skills", "/learn", "/trial", "/approve", "data-sk-trial", "data-sk-dtoggle" if False else "data-sk-toggle", "data-sk-dtrial", "data-sk-dapprove")), None)
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    check("A3 index 含巡检/技能容器与脚本", all(k in html for k in ('id="cronWrap"', 'id="skillsWrap"', "/cron.js", "/skills.js", 'id="cronDot"')), None)
    css = open(os.path.join(WEB, "v026.css"), encoding="utf-8").read()
    check("A4 样式含巡检/技能类", all(k in css for k in (".cr-card", ".sk-card", ".sk-draft", "#cronDot")), None)
    mainpy = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
    check("A5 main.py 启动挂调度线程并在退出时关闭", "attach_scheduler" in mainpy and "sched.close()" in mainpy, None)
    apppy = open(os.path.join(SERVER, "app.py"), encoding="utf-8").read()
    check("A6 app.py 注册 ask/tasks/cron/skills 路由", all(k in apppy for k in ("ask_router", "tasks_router", "cron_router", "skills_router")), None)

    # 用假 WorkBuddy 技能目录，测试只读列表
    wb_dir = tempfile.mkdtemp(prefix="gx_wbskills_")
    for nm, title, ver in (("skill-alpha", "阿尔法技能", "1.0.0"), ("skill-beta", "贝塔技能", "2.0.0")):
        os.makedirs(os.path.join(wb_dir, nm))
        with open(os.path.join(wb_dir, nm, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: %s\ndescription: %s 的说明\nversion: %s\n---\n\n# %s\n" % (title, title, ver, title))
    os.environ["GX_WORKBUDDY_SKILLS_DIR"] = wb_dir

    data = tempfile.mkdtemp(prefix="gx_cron_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        # ---------- B 定时巡检：预设与日程 ----------
        d = c.get("/api/v1/cron/jobs").json()
        jobs = d.get("jobs") or []
        ids = [j.get("id") for j in jobs]
        check("B1 默认 4 个预设", d.get("total") == 4 and set(ids) == {"backup_daily", "checkup_weekly", "backup_verify_weekly", "summary_batch_weekly"}, ids)
        check("B2 预设默认启用且算好下次运行", d.get("enabled") == 4 and all(j.get("next_run_at") for j in jobs) and bool(d.get("next_run_at")), d.get("enabled"))
        check("B3 每个预设带中文日程与动作名",
              all(j.get("schedule_text") and j.get("action_label") for j in jobs)
              and any(j["schedule_text"] == "每天 03:30" for j in jobs), [(j.get("schedule_text"), j.get("action_label")) for j in jobs])
        check("B4 actions 白名单 4 个", len(d.get("actions") or []) == 4, d.get("actions"))

        # compute_next 纯函数
        n1 = sch.compute_next({"kind": "daily", "time": "03:30"}, "2026-01-01T02:00:00+08:00")
        n2 = sch.compute_next({"kind": "daily", "time": "03:30"}, "2026-01-01T03:30:00+08:00")
        check("B5 compute_next daily 当天未到取当天、已到取次日",
              n1.isoformat() == "2026-01-01T03:30:00+08:00" and n2.isoformat() == "2026-01-02T03:30:00+08:00", (str(n1), str(n2)))
        # 2026-01-01 是周四（weekday=3）；周一 = 0
        n3 = sch.compute_next({"kind": "weekly", "time": "09:00", "weekday": 0}, "2026-01-01T10:00:00+08:00")
        n4 = sch.compute_next({"kind": "weekly", "time": "09:00", "weekday": 3}, "2026-01-01T08:00:00+08:00")
        check("B6 compute_next weekly 取下一个指定星期", n3.isoformat() == "2026-01-05T09:00:00+08:00" and n4.isoformat() == "2026-01-01T09:00:00+08:00", (str(n3), str(n4)))

        r = c.post("/api/v1/cron/jobs", json={"action": "checkup", "schedule": {"kind": "hourly", "time": "09:00"}})
        check("B7 非法 schedule.kind 400 bad_schedule", r.status_code == 400 and _err(r) == "bad_schedule", r.text[:200])
        r = c.post("/api/v1/cron/jobs", json={"action": "checkup", "schedule": {"kind": "daily", "time": "25:00"}})
        check("B8 非法时间 400 bad_schedule", r.status_code == 400 and _err(r) == "bad_schedule", r.text[:200])
        r = c.post("/api/v1/cron/jobs", json={"action": "checkup", "schedule": {"kind": "weekly", "time": "09:00"}})
        check("B9 weekly 缺 weekday 400", r.status_code == 400 and _err(r) == "bad_schedule", r.text[:200])
        r = c.post("/api/v1/cron/jobs", json={"action": "checkup", "schedule": {"kind": "weekly", "time": "09:00", "weekday": 7}})
        check("B10 weekday 越界 400", r.status_code == 400 and _err(r) == "bad_schedule", r.text[:200])
        r = c.post("/api/v1/cron/jobs", json={"action": "rm_rf", "schedule": {"kind": "daily", "time": "09:00"}})
        check("B11 动作不在白名单 400 bad_cron_action", r.status_code == 400 and _err(r) == "bad_cron_action", r.text[:200])

        r = c.post("/api/v1/cron/jobs", json={"name": "测试体检", "action": "checkup", "schedule": {"kind": "daily", "time": "05:00"}})
        cj = r.json().get("job") or {}
        check("B12 新建自定义任务 201 且 preset=False", r.status_code == 201 and cj.get("preset") is False and cj.get("enabled") is True
              and cj.get("schedule_text") == "每天 05:00" and bool(cj.get("next_run_at")), r.text[:200])
        jid = cj.get("id") or ""
        r = c.delete("/api/v1/cron/jobs/backup_daily")
        check("B13 预设任务不可删除 400", r.status_code == 400, r.text[:200])
        r = c.patch(f"/api/v1/cron/jobs/{jid}", json={"enabled": False})
        check("B14 停用任务", r.status_code == 200 and r.json()["job"].get("enabled") is False, r.text[:200])
        r = c.patch(f"/api/v1/cron/jobs/{jid}", json={"schedule": {"kind": "weekly", "time": "09:15", "weekday": 0}, "enabled": True})
        cj2 = r.json().get("job") or {}
        check("B15 修改为每周一并重算下次运行", r.status_code == 200 and cj2.get("schedule_text") == "每周一 09:15"
              and "T09:15:00" in (cj2.get("next_run_at") or ""), cj2)
        r = c.patch(f"/api/v1/cron/jobs/{jid}", json={"schedule": {"kind": "weekly", "time": "09:15", "weekday": 9}})
        check("B16 修改为非法日程 400", r.status_code == 400 and _err(r) == "bad_schedule", r.text[:200])
        r = c.post("/api/v1/cron/jobs", json={"action": "summary_batch", "schedule": {"kind": "daily", "time": "10:00"}, "params": {"limit": 99}})
        sbj = r.json().get("job") or {}
        check("B17 summary_batch 上限钳制到 20", r.status_code == 201 and (sbj.get("params") or {}).get("limit") == 20, sbj)
        r = c.patch(f"/api/v1/cron/jobs/{sbj['id']}", json={"params": {"limit": 0}})
        check("B18 summary_batch 下限钳制到 1", r.status_code == 200 and (r.json()["job"].get("params") or {}).get("limit") == 1, r.text[:200])
        r = c.delete(f"/api/v1/cron/jobs/{sbj['id']}")
        check("B19 删除自定义任务成功", r.status_code == 200 and r.json().get("deleted") == sbj["id"], r.text[:200])
        check("B20 删除/改不存在的任务 404", c.delete("/api/v1/cron/jobs/nope").status_code == 404
              and c.patch("/api/v1/cron/jobs/nope", json={"enabled": False}).status_code == 404, None)

        # ---------- C 立即运行与运行记录 ----------
        r = c.post("/api/v1/cron/jobs/checkup_weekly/run")
        dr = r.json()
        check("C1 立即运行「知识体检」成功", r.status_code == 200 and dr.get("ok") is True
              and (dr.get("run") or {}).get("status") == "ok" and "体检" in (dr.get("run") or {}).get("summary", ""), r.text[:260])
        check("C2 手动触发标记 trigger=manual", (dr.get("run") or {}).get("trigger") == "manual" and (dr.get("run") or {}).get("catchup") is False, dr.get("run"))
        check("C3 任务 last_run 与 last_run_at 更新", bool((dr.get("job") or {}).get("last_run_at")) and (dr.get("job") or {}).get("last_run", {}).get("status") == "ok", dr.get("job"))

        r = c.post("/api/v1/cron/jobs/backup_daily/run")
        db = r.json()
        check("C4 立即运行「备份并校验」成功且校验通过",
              r.status_code == 200 and db.get("ok") is True and (db.get("run", {}).get("result") or {}).get("verify_ok") is True
              and (db.get("run", {}).get("result") or {}).get("file_count", 0) > 0, r.text[:300])
        r = c.post("/api/v1/cron/jobs/backup_verify_weekly/run")
        dv = r.json()
        check("C5 立即运行「复验最新备份」成功", r.status_code == 200 and dv.get("ok") is True
              and (dv.get("run", {}).get("result") or {}).get("verify_ok") is True, r.text[:260])

        runs = c.get("/api/v1/cron/runs", params={"limit": 10}).json()
        check("C6 运行记录倒序且含 3 条", runs.get("count", 0) >= 3 and len(runs.get("runs") or []) >= 3
              and runs["runs"][0].get("finished_at", "") >= runs["runs"][-1].get("finished_at", ""), runs.get("count"))
        runs_c = c.get("/api/v1/cron/runs", params={"limit": 10, "job_id": "checkup_weekly"}).json()
        check("C7 运行记录可按任务过滤", runs_c.get("count", 0) >= 1 and all(x.get("job_id") == "checkup_weekly" for x in runs_c.get("runs") or []), runs_c.get("count"))
        d2 = c.get("/api/v1/cron/jobs").json()
        check("C8 overview 汇总最近运行与失败数", d2.get("last_run_at") and isinstance(d2.get("recent_failed"), int) and len(d2.get("runs") or []) >= 3, d2.get("last_run_at"))
        r = c.post("/api/v1/cron/jobs/nope/run")
        check("C9 运行不存在任务 404", r.status_code == 404, r.text[:200])

        # ---------- D tick 调度 ----------
        # 先停用所有预设，只留自定义任务验证 tick
        for pid in ("backup_daily", "checkup_weekly", "backup_verify_weekly", "summary_batch_weekly", jid):
            c.patch(f"/api/v1/cron/jobs/{pid}", json={"enabled": False})
        r = c.post("/api/v1/cron/jobs", json={"name": "tick 测试", "action": "checkup", "schedule": {"kind": "daily", "time": "00:00"}})
        tj = r.json().get("job") or {}
        tjid = tj.get("id") or ""
        # 手动把它的下一次运行改到过去，模拟到期
        jp = os.path.join(data, "巡检", "jobs.json")
        raw = json.load(open(jp, encoding="utf-8"))
        for j in raw["jobs"]:
            if j["id"] == tjid:
                j["next_run_at"] = "2026-01-01T00:00:00+08:00"
        json.dump(raw, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

        res = sch.tick(core, now="2026-01-02T12:00:00+08:00")
        ran = [x for x in (res.get("ran") or []) if x.get("job_id") == tjid]
        check("D1 到期任务被 tick 执行", len(ran) == 1 and ran[0].get("status") == "ok", res)
        check("D2 停机错过超过 2 分钟 → catchup 补跑标记", ran and ran[0].get("catchup") is True, ran)
        runs_t = c.get("/api/v1/cron/runs", params={"limit": 5, "job_id": tjid}).json().get("runs") or []
        check("D3 补跑记录 trigger=catchup/catchup=True", runs_t and runs_t[0].get("trigger") == "catchup" and runs_t[0].get("catchup") is True, runs_t[:1])
        res2 = sch.tick(core, now="2026-01-02T12:00:00+08:00")
        ran2 = [x for x in (res2.get("ran") or []) if x.get("job_id") == tjid]
        check("D4 同一时间再 tick 不会重复执行（错过只补跑一次）", len(ran2) == 0, res2)
        # 准时触发（未迟到 → trigger=schedule）
        raw = json.load(open(jp, encoding="utf-8"))
        for j in raw["jobs"]:
            if j["id"] == tjid:
                j["next_run_at"] = "2026-01-03T00:00:00+08:00"
        json.dump(raw, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        res3 = sch.tick(core, now="2026-01-03T00:00:30+08:00")
        ran3 = [x for x in (res3.get("ran") or []) if x.get("job_id") == tjid]
        check("D5 准时到期（迟到 < 120 秒）→ 正常触发不标补跑", len(ran3) == 1 and ran3[0].get("catchup") is False, ran3)
        # 停用 scheduler 技能后 tick 跳过
        c.patch("/api/v1/skills/scheduler", json={"enabled": False})
        res4 = sch.tick(core, now="2026-02-01T00:00:00+08:00")
        check("D6 停用「定时巡检」技能后 tick 跳过", res4.get("skipped") == "disabled" and res4.get("ran") == [], res4)
        r = c.post(f"/api/v1/cron/jobs/{tjid}/run")
        check("D7 停用后「立即运行」409 skill_disabled", r.status_code == 409 and _err(r) == "skill_disabled", r.text[:200])
        c.patch("/api/v1/skills/scheduler", json={"enabled": True})
        c.delete(f"/api/v1/cron/jobs/{tjid}")

        # ---------- E 技能中心 ----------
        sk = c.get("/api/v1/skills").json()
        cards = sk.get("builtin") or []
        by = {x.get("id"): x for x in cards}
        check("E1 15 张归墟能力卡（v0.34 新增 qa_extract 提取问答；v0.57 新增 books-kb 4 张技能卡）",
              len(cards) == 15 and all(k in by for k in ("ask", "xiao_a", "e0_summary", "ocr", "web_capture", "image_localize",
                                                         "backup_verify", "tasks", "scheduler", "reader", "qa_extract",
                                                         "book_to_skill", "page_reader", "faithful_verify", "cited_qa"))
              and by["qa_extract"].get("launchable") is True
              and all("MIT" in (by[k].get("upstream") or "") and by[k].get("plugin") == "plugins/books-kb" for k in BOOKS_KB_IDS), list(by))
        check("E2 能力卡字段齐全（做什么/输入/输出/状态）",
              all(x.get("what") and x.get("input") and x.get("output") and x.get("status") in ("ready", "needs_config", "disabled") for x in cards), [x.get("id") for x in cards if not x.get("what")])
        check("E3 默认无引擎时 ask 卡为缺配置、e0 卡就绪", by["ask"].get("status") == "needs_config" and by["e0_summary"].get("status") == "ready", (by["ask"].get("status"), by["e0_summary"].get("status")))
        check("E4 只读 WorkBuddy 技能列表（假目录 2 个）", (sk.get("workbuddy") or {}).get("count") == 2
              and all(x.get("title") in ("阿尔法技能", "贝塔技能") for x in sk["workbuddy"]["skills"]), sk.get("workbuddy"))
        check("E5 明示不改全局技能目录", "全局" in (sk.get("git_guard") or "") and "~/.workbuddy/skills" in (sk.get("git_guard") or ""), sk.get("git_guard"))
        check("E6 初始无草稿/已登记", sk.get("drafts") == [] and sk.get("registered") == [], None)

        r = c.post("/api/v1/skills/e0_summary/trial")
        dt = r.json()
        check("E7 e0_summary 试跑通过", r.status_code == 200 and (dt.get("trial") or {}).get("ok") is True and "E0" in (dt.get("trial") or {}).get("message", ""), r.text[:240])
        r = c.post("/api/v1/skills/tasks/trial")
        check("E8 tasks 试跑返回统计结果", r.status_code == 200 and isinstance((r.json().get("trial") or {}).get("ok"), bool) and (r.json().get("trial") or {}).get("message"), r.text[:240])
        r = c.post("/api/v1/skills/ask/trial")
        check("E9 ask 无引擎试跑未通过并说明原因", r.status_code == 200 and (r.json().get("trial") or {}).get("ok") is False
              and "没有可用回答引擎" in (r.json().get("trial") or {}).get("message", ""), r.text[:240])
        r = c.post("/api/v1/skills/ocr/trial")
        check("E10 ocr 试跑有明确结果", r.status_code == 200 and "ok" in (r.json().get("trial") or {}), r.text[:240])
        r = c.post("/api/v1/skills/nope/trial")
        check("E11 不存在的技能试跑 404", r.status_code == 404, r.text[:200])
        sk2 = c.get("/api/v1/skills").json()
        ask_card = next(x for x in sk2["builtin"] if x["id"] == "ask")
        check("E12 试跑结果回写到能力卡", (ask_card.get("trial") or {}).get("ok") is False, ask_card.get("trial"))

        r = c.patch("/api/v1/skills/ask", json={"enabled": False})
        check("E13 停用技能：卡片状态变 disabled", r.status_code == 200 and (r.json().get("skill") or {}).get("status") == "disabled", r.text[:240])
        r = c.post("/api/v1/skills/ask/trial")
        check("E14 停用后试跑 409 skill_disabled", r.status_code == 409 and _err(r) == "skill_disabled", r.text[:200])
        c.patch("/api/v1/skills/ask", json={"enabled": True})

        # ---------- F 学习技能 ----------
        src = tempfile.mkdtemp(prefix="gx_learn_")
        with open(os.path.join(src, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: 白底图精修验收法\ndescription: 三步验收白底图是否合格\n---\n\n# 白底图精修验收法\n\n先看主光与投影方向一致，再看材质反光，最后看边缘干净。\n")
        with open(os.path.join(src, "checklist.txt"), "w", encoding="utf-8") as f:
            f.write("主光方向\n材质反光\n边缘干净\n")
        r = c.post("/api/v1/skills/learn", json={"source": src})
        dl = r.json()
        dr_ = dl.get("draft") or {}
        did = dr_.get("id") or ""
        check("F1 从本地目录学习生成草稿 201", r.status_code == 201 and dr_.get("status") == "draft" and did.startswith("skd_")
              and dr_.get("source_kind") == "dir" and dr_.get("name") == "白底图精修验收法", r.text[:240])
        md = dl.get("content") or ""
        check("F2 草稿 SKILL.md 结构完整", all(k in md for k in ("## 它能做什么", "## 什么时候用", "## 步骤", "## 验收清单", "## 资料摘录", "## 来源", "status: draft"))
              and "checklist.txt" in md, md[:300])
        sk3 = c.get("/api/v1/skills").json()
        check("F3 草稿列表出现且带正文", len(sk3.get("drafts") or []) == 1 and "## 步骤" in (sk3["drafts"][0].get("content") or ""), len(sk3.get("drafts") or []))

        r = c.post(f"/api/v1/skills/drafts/{did}/approve")
        check("F4 未试跑通过不能登记 409 trial_required", r.status_code == 409 and _err(r) == "trial_required", r.text[:200])
        r = c.post(f"/api/v1/skills/drafts/{did}/trial")
        dt2 = r.json()
        check("F5 草稿试跑通过（结构检查）", r.status_code == 200 and (dt2.get("draft") or {}).get("trial_ok") is True, r.text[:240])
        r = c.post(f"/api/v1/skills/drafts/{did}/approve")
        check("F6 试跑通过后登记为正式技能", r.status_code == 200 and (r.json().get("registered") or {}).get("status") == "registered"
              and (r.json().get("registered") or {}).get("id") == did, r.text[:240])
        reg_file = os.path.join(data, "技能", "已登记", did, "SKILL.md")
        check("F7 登记技能落在库内 技能/已登记 目录", os.path.isfile(reg_file), reg_file)
        sk4 = c.get("/api/v1/skills").json()
        check("F8 登记后草稿清空、已登记 1 个", sk4.get("drafts") == [] and len(sk4.get("registered") or []) == 1, (len(sk4.get("drafts") or []), len(sk4.get("registered") or [])))
        r = c.post(f"/api/v1/skills/drafts/{did}/approve")
        check("F9 重复登记已不存在的草稿 404", r.status_code == 404, r.text[:200])

        r = c.post("/api/v1/skills/learn", json={"source": src, "name": "待删除草稿"})
        did2 = (r.json().get("draft") or {}).get("id") or ""
        r = c.delete(f"/api/v1/skills/drafts/{did2}")
        check("F10 删除草稿成功且草稿目录清掉", r.status_code == 200 and r.json().get("deleted") == did2
              and not os.path.isdir(os.path.join(data, "技能", "草稿", did2)), r.text[:200])
        check("F11 删除不存在草稿 404", c.delete(f"/api/v1/skills/drafts/{did2}").status_code == 404, None)

        check("F12 空来源 400 bad_source", c.post("/api/v1/skills/learn", json={"source": ""}).status_code == 400, None)
        check("F13 不存在目录 400 bad_source", _err(c.post("/api/v1/skills/learn", json={"source": "/no/such/dir/xyz"})) == "bad_source", None)
        r = c.post("/api/v1/skills/learn", json={"source": "https://example.com/a"})
        check("F14 出站总开关关闭时拒绝 URL 学习 400 outbound_disabled", r.status_code == 400 and _err(r) == "outbound_disabled", r.text[:200])
        shutil.rmtree(src, ignore_errors=True)

        # ---------- G 日志 ----------
        logs = c.get("/api/v1/logs", params={"limit": 80}).json().get("logs", [])
        acts = [l.get("action") for l in logs]
        check("G1 日志含 cron_run / cron_update / cron_create / cron_delete",
              all(a in acts for a in ("cron_run", "cron_create", "cron_update", "cron_delete")), acts[:16])
        check("G2 日志含 skill_trial / skill_toggle / skill_learn / skill_draft_trial / skill_register / skill_draft_delete",
              all(a in acts for a in ("skill_trial", "skill_toggle", "skill_learn", "skill_draft_trial", "skill_register", "skill_draft_delete")), acts[:20])
    finally:
        c.close()
        os.environ.pop("GX_WORKBUDDY_SKILLS_DIR", None)
        shutil.rmtree(wb_dir, ignore_errors=True)
        shutil.rmtree(data, ignore_errors=True)

    print("\n==== 定时巡检 + 技能中心 v0.26 测试：PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
