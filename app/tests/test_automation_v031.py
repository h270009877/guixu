# -*- coding: utf-8 -*-
"""v0.31 回归：活知识 ›「自动化」—— 每天定时让智能管家按提示词自主执行（扫描 / 复盘 / 找资料）。

覆盖：
  A1 时间工具：normalize_time('9:05')→'09:05'、非法时间 400；compute_next 严格晚于当前时刻。
  A2 接口：GET /api/v1/mind/automations、POST/PATCH/DELETE、POST .../run、GET .../runs/{id}；
     校验（空提示词 / 超长 / 时间格式 / enabled 类型 / 不存在 404 / 无 AI 时运行记失败）。
  A3 工具白名单与安全边界：只认 8 个本地工具；read_item 拒绝受保护 / 私密条目；
     save_knowledge 只写【全部知识】/ 管家知识（内部级）；decide_review 只接受 accept / dismiss + 理由。
  A4 工具循环（fake transport）：模型先调用工具 → 回填 tool 结果 → 再写最终报告；
     请求体带 tools / tool_choice；步数用尽时追加一次不带工具的收尾请求。
  A5 调度：到期任务 tick 执行、晚了超过 2 分钟记为「错过补跑」、运行后 next_run_at 推进到次日；
     报告与运行记录落盘（<data>/自动化/runs.jsonl、报告/*.md）。
  A6 静态契约：mind.js 页签 ['auto','自动化'] + 表单/按钮/轮询；mind.css 样式；app.js 日志文案；
     routers/mind.py 路由；main.py 挂载调度；index.html 版本参数升级。

运行：app/.venv/Scripts/python.exe app/tests/test_automation_v031.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
WEB = os.path.join(ROOT, "app", "web")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import ApiError, Core             # noqa: E402
from mind.service import MindService        # noqa: E402
from services.automation import (           # noqa: E402
    AutomationService, MAX_PROMPT, MAX_STEPS, TOOL_NAMES, compute_next, normalize_time,
)



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-auto-")
        self.core = Core(self.tmp)
        self.mind = MindService(self.core)
        self.std = self.core.create_library("全部知识", "自动化测试", "standard")["library_id"]
        self.auto = AutomationService(self.core, self.mind)

    def tearDown(self):
        try:
            self.mind.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    # 配置智能管家自有 AI（非 mock），配合 fake transport 走真实请求分支
    def _steward_real(self):
        self.core.update_settings({
            "outbound_enabled": True,
            "steward_ai_enabled": True, "steward_ai_provider": "openai_compatible",
            "steward_ai_base_url": "https://steward.example.com/v1",
            "steward_ai_model": "steward-model", "steward_ai_api_key": "sk-steward-key",
        })
        gw = self.mind.gateway
        gw._validate_endpoint = lambda url: None
        return gw


class TimeHelperTests(unittest.TestCase):
    def test_normalize_time(self):
        self.assertEqual(normalize_time("9:05"), "09:05")
        self.assertEqual(normalize_time(" 23:59 "), "23:59")
        self.assertEqual(normalize_time("00:00"), "00:00")
        for bad in ("", None, "25:00", "09:60", "9点", "abc", "0900", "09:5"):
            with self.assertRaises(ApiError) as ctx:
                normalize_time(bad)
            self.assertEqual(ctx.exception.code, "bad_time", bad)

    def test_compute_next(self):
        base = datetime(2026, 12, 28, 8, 0, 0).astimezone()
        n = compute_next("09:05", base)
        self.assertEqual((n.year, n.month, n.day, n.hour, n.minute), (2026, 12, 28, 9, 5))
        # 到了 / 过了这个点 → 排到明天（严格晚于 now）
        self.assertEqual(compute_next("09:05", datetime(2026, 12, 28, 9, 5, 0).astimezone()).day, 29)
        self.assertEqual(compute_next("09:05", datetime(2026, 12, 28, 10, 0, 0).astimezone()).day, 29)
        # 跨月 / 跨年
        self.assertEqual(compute_next("08:00", datetime(2026, 12, 31, 9, 0, 0).astimezone()).strftime("%Y-%m-%d"), "2027-01-01")


class ApiCrudTests(Base):
    def setUp(self):
        super().setUp()
        app = create_app(self.core, RuntimeConfig())
        app.state.mind = self.mind
        app.state.automation = self.auto
        self.cli = TestClient(app, base_url="http://127.0.0.1")

    def _create(self, **body):
        payload = {"time": "09:00", "prompt": "每天扫描知识库并写一份简短报告"}
        payload.update(body)
        return self.cli.post("/api/v1/mind/automations", json=payload)

    def test_overview_empty(self):
        r = self.cli.get("/api/v1/mind/automations")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertIs(d.get("ok"), True)
        self.assertEqual(d.get("tasks"), [])
        self.assertEqual(d.get("runs"), [])
        self.assertIn("steward", json.dumps(d.get("ai") or {}, ensure_ascii=False))
        self.assertFalse(d.get("running"))
        self.assertEqual(set((d.get("tools") or [])), set(TOOL_NAMES))
        self.assertEqual((d.get("limits") or {}).get("max_prompt"), MAX_PROMPT)

    def test_create_validation_and_view(self):
        r = self._create(time="9:05", name="  每日   扫描 ")
        self.assertEqual(r.status_code, 201, r.text)
        t = r.json()["task"]
        self.assertTrue(t["id"].startswith("auto_"))
        self.assertEqual(t["time"], "09:05")
        self.assertEqual(t["name"], "每日 扫描")
        self.assertIs(t["enabled"], True)
        self.assertEqual(t["time_text"], "每天 09:05")
        # next_run_at 用本机时区（本地 +08:00，CI runner 为 UTC）：按实际偏移断言，不写死 +08:00
        _off = datetime.now().astimezone().strftime("%z")
        _off = (_off[:3] + ":" + _off[3:]) if len(_off) == 5 else _off
        self.assertRegex(t["next_run_at"], r"^\d{4}-\d{2}-\d{2}T09:05:00" + re.escape(_off) + r"$")
        self.assertIs(t["running"], False)

        # 不填名称 → 用提示词第一行（去掉行首 # - 等符号）
        r2 = self._create(prompt="---\n## 每天整理待我定夺\n细则若干")
        self.assertEqual(r2.status_code, 201, r2.text)
        self.assertEqual(r2.json()["task"]["name"], "每天整理待我定夺")

        # 非法输入
        cases = [
            ({"prompt": "   "}, "bad_prompt"),
            ({"prompt": "字" * (MAX_PROMPT + 1)}, "bad_prompt"),
            ({"time": "25:00"}, "bad_time"),
            ({"time": "早上九点"}, "bad_time"),
            ({"time": "09:00", "enabled": "yes"}, "bad_request"),
        ]
        for patch, code in cases:
            r = self._create(**patch)
            self.assertEqual(r.status_code, 400, (patch.keys(), r.text))
            self.assertEqual(r.json()["error"]["code"], code)

    def test_update_and_delete(self):
        t = self._create().json()["task"]
        tid = t["id"]
        # 改时间 → 重算 next_run_at
        r = self.cli.patch("/api/v1/mind/automations/" + tid, json={"time": "21:30", "prompt": "晚上复盘"})
        self.assertEqual(r.status_code, 200, r.text)
        t2 = r.json()["task"]
        self.assertEqual(t2["time"], "21:30")
        self.assertEqual(t2["prompt"], "晚上复盘")
        self.assertIn("T21:30:00", t2["next_run_at"])
        # 停用 → 再启用 → next_run_at 仍在未来
        r = self.cli.patch("/api/v1/mind/automations/" + tid, json={"enabled": False})
        self.assertIs(r.json()["task"]["enabled"], False)
        r = self.cli.patch("/api/v1/mind/automations/" + tid, json={"enabled": True})
        self.assertIs(r.json()["task"]["enabled"], True)
        self.assertGreater(r.json()["task"]["next_run_at"], datetime.now().astimezone().isoformat(timespec="seconds"))
        # 非法时间 / enabled 类型 → 400
        r = self.cli.patch("/api/v1/mind/automations/" + tid, json={"time": "99:99"})
        self.assertEqual(r.status_code, 400)
        r = self.cli.patch("/api/v1/mind/automations/" + tid, json={"enabled": 1})
        self.assertEqual(r.status_code, 400)
        # 不存在
        self.assertEqual(self.cli.patch("/api/v1/mind/automations/auto_nope", json={"name": "x"}).status_code, 404)
        self.assertEqual(self.cli.delete("/api/v1/mind/automations/auto_nope").status_code, 404)

        # 删除
        r = self.cli.delete("/api/v1/mind/automations/" + tid)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.cli.get("/api/v1/mind/automations").json()["tasks"], [])
        # 审计日志
        log_txt = _read(os.path.join(self.tmp, "日志", "软件日志.jsonl"))
        for act in ("automation_create", "automation_update", "automation_delete"):
            self.assertIn(act, log_txt, act)

    def test_run_without_ai_records_failure(self):
        tid = self._create().json()["task"]["id"]
        r = self.cli.post("/api/v1/mind/automations/" + tid + "/run")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertIs(d.get("started"), True)
        self.assertTrue(d["run_id"].startswith("arun_"))
        # 后台线程很快就会失败（未开启智能管家 AI）
        run = None
        t0 = time.time()
        while time.time() - t0 < 5.0:
            ov = self.cli.get("/api/v1/mind/automations").json()
            runs = [x for x in (ov.get("runs") or []) if x.get("id") == d["run_id"]]
            if runs and not ov.get("running"):
                run = runs[0]
                break
            time.sleep(0.05)
        self.assertIsNotNone(run, "运行记录没有在 5 秒内出现")
        self.assertEqual(run["status"], "failed")
        self.assertIn("智能管家 AI", run.get("error") or "")
        self.assertEqual(run["trigger"], "manual")
        # 通过运行详情接口也能取到
        r = self.cli.get("/api/v1/mind/automations/runs/" + d["run_id"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["run"]["id"], d["run_id"])
        self.assertEqual(self.cli.get("/api/v1/mind/automations/runs/arun_nope").status_code, 404)


class ToolBoundaryTests(Base):
    def setUp(self):
        super().setUp()
        self.normal_id = self.core.create_item(
            self.std, "设计规范甲", "## 章节\n\n电商主图第一屏必须出现核心卖点，字号不小于画面高度的 1/12。",
            category="设计", topic="主图")["id"]
        self.secret_id = self.core.create_item(
            self.std, "受保护条目", "机密正文不应被自动化读走。", category="设计", topic="保密")["id"]
        self.core.mark_whitelist(self.secret_id, reason="测试")
        self.private_id = self.core.create_item(
            self.std, "私密条目", "私密正文不应被自动化读走。", category="设计", topic="私密",
            security_level="private", confirm_sensitive=True)["id"]

    def test_whitelist_of_tools(self):
        ok, res = self.auto.call_tool("delete_items", {"ids": [self.normal_id]})
        self.assertFalse(ok)
        self.assertIn("没有这个工具", res["error"])
        ok, res = self.auto.call_tool("overview", {})
        self.assertTrue(ok, res)
        self.assertIn("libraries", res)
        self.assertIn("counts", res)

    def test_list_and_search_exclude_protected(self):
        ok, res = self.auto.call_tool("list_items", {"library": "全部知识", "limit": 20})
        self.assertTrue(ok, res)
        ids = [x["id"] for x in res["items"]]
        self.assertIn(self.normal_id, ids)
        self.assertNotIn(self.secret_id, ids)
        self.assertNotIn(self.private_id, ids)

        ok, res = self.auto.call_tool("search_items", {"query": "主图"})
        self.assertTrue(ok, res)
        self.assertTrue(any(h["id"] == self.normal_id for h in res["hits"]))
        # 搜「不应被自动化读走」不能把受保护 / 私密正文片段漏出来
        ok, res = self.auto.call_tool("search_items", {"query": "不应被自动化读走"})
        self.assertTrue(ok, res)
        self.assertEqual([h["id"] for h in res["hits"]], [])

        ok, res = self.auto.call_tool("list_items", {"library": "不存在的库"})
        self.assertFalse(ok)
        self.assertIn("没有名为", res["error"])

    def test_read_item_boundaries(self):
        ok, res = self.auto.call_tool("read_item", {"item_id": self.normal_id})
        self.assertTrue(ok, res)
        self.assertIn("核心卖点", res["body"])
        for iid in (self.secret_id, self.private_id):
            ok, res = self.auto.call_tool("read_item", {"item_id": iid})
            self.assertFalse(ok, iid)
            self.assertEqual(res.get("code"), "ITEM_PROTECTED")
        ok, res = self.auto.call_tool("read_item", {"item_id": ""})
        self.assertFalse(ok)

    def test_save_knowledge_goes_to_steward_category(self):
        ok, res = self.auto.call_tool("save_knowledge", {
            "title": "自动化日报 2026-12-28", "content": "## 结论\n\n今天新增 3 条设计规范。", "tags": ["日报", "  周报 "]})
        self.assertTrue(ok, res)
        self.assertEqual(res["library"], "全部知识")
        self.assertEqual(res["category"], "管家知识")
        it = self.core.get_item(res["id"])
        self.assertEqual(it["category"], "管家知识")
        self.assertEqual(it["topic"], "自动化")
        self.assertEqual(it["security_level"], "internal")
        self.assertEqual(it["library_id"], self.std)
        self.assertIn("自动化", it["tags"])
        self.assertIn("日报", it["tags"])
        self.assertIn("周报", it["tags"])
        # 参数校验
        ok, res = self.auto.call_tool("save_knowledge", {"title": " ", "content": "x"})
        self.assertFalse(ok)
        ok, res = self.auto.call_tool("save_knowledge", {"title": "x", "content": ""})
        self.assertFalse(ok)

    def test_decide_review_limits(self):
        for args in ({"ids": [], "action": "accept", "reason": "x"},
                     {"ids": ["c1"], "action": "delete", "reason": "x"},
                     {"ids": ["c1"], "action": "accept", "reason": "  "}):
            ok, res = self.auto.call_tool("decide_review", args)
            self.assertFalse(ok, args)
        ok, res = self.auto.call_tool("list_review", {"limit": 5})
        self.assertTrue(ok, res)
        self.assertIn("items", res)

    def test_scan_mind_tool(self):
        ok, res = self.auto.call_tool("scan_mind", {})
        self.assertTrue(ok, res)
        self.assertIn("atoms_added", res)
        self.assertTrue(res.get("brief"))


class AgentLoopTests(Base):
    def setUp(self):
        super().setUp()
        self.item_id = self.core.create_item(
            self.std, "封面文案规范", "## 要点\n\n封面主标题不超过 12 个字，先讲利益点再讲品牌。",
            category="文案", topic="封面")["id"]
        self.gw = self._steward_real()
        self.bodies = []
        self.replies = []

    def _transport(self, endpoint, headers, body):
        # body["messages"] 会被后续轮次继续追加，这里存快照
        self.bodies.append({"endpoint": endpoint, "headers": headers,
                            "body": json.loads(json.dumps(body, ensure_ascii=False))})
        return self.replies.pop(0) if self.replies else {
            "choices": [{"message": {"content": "## 自动化报告\n\n任务已完成。"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}}

    def _tc(self, cid, name, args):
        return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}

    def test_tool_loop_writes_report_and_shares_findings(self):
        self.gw.transport = self._transport
        self.replies = [
            {"choices": [{"message": {"content": "", "tool_calls": [
                self._tc("tc1", "overview", {}),
                self._tc("tc2", "list_items", {"library": "全部知识"}),
            ]}}], "usage": {"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130}},
            {"choices": [{"message": {"content": "", "tool_calls": [
                self._tc("tc3", "read_item", {"item_id": self.item_id}),
                self._tc("tc4", "search_items", {"query": "封面"}),
                self._tc("tc5", "save_knowledge", {"title": "封面文案要点", "content": "## 要点\n\n封面主标题不超过 12 个字。", "tags": ["封面"]}),
                self._tc("tc6", "bogus_tool", {}),
            ]}}], "usage": {"prompt_tokens": 200, "completion_tokens": 40, "total_tokens": 240}},
            {"choices": [{"message": {"content": "## 今日自动化报告\n\n读取了《封面文案规范》，已写入《封面文案要点》。"}}],
             "usage": {"prompt_tokens": 260, "completion_tokens": 50, "total_tokens": 310}},
        ]
        task = self.auto.create_task({"time": "09:00", "name": "每日找资料", "prompt": "找一遍封面文案相关规范，整理成一条管家知识"})["task"]

        r = self.auto.start_run(task["id"], "manual")
        self.assertTrue(r.get("started"))
        run = self._wait_run(task["id"])
        self.assertEqual(run["status"], "ok", run)
        self.assertEqual(run["trigger"], "manual")
        self.assertEqual([s["tool"] for s in run["steps"]],
                         ["overview", "list_items", "read_item", "search_items", "save_knowledge", "bogus_tool"])
        self.assertEqual([s["ok"] for s in run["steps"]], [True, True, True, True, True, False])
        self.assertIn("今日自动化报告", run["answer"])
        self.assertGreaterEqual(run["tokens"], 130 + 240 + 310)
        # 报告文件落盘（report_path 为相对数据目录的路径）
        self.assertTrue(run["report_path"].startswith("自动化/报告/"), run)
        report_file = os.path.join(self.tmp, run["report_path"])
        self.assertTrue(os.path.isfile(report_file), report_file)
        report = _read(report_file)
        self.assertIn("今日自动化报告", report)
        self.assertIn("每日找资料", report)
        self.assertIn("save_knowledge", report)
        # 新知识条目确实写进了 全部知识 / 管家知识
        saved = self.auto.call_tool("search_items", {"query": "封面主标题不超过"})
        self.assertTrue(saved[0])
        self.assertTrue(any("封面文案要点" == h["title"] for h in saved[1]["hits"]), saved[1])

        # 请求体：带 tools / tool_choice，且第二轮回填了 tool 结果
        self.assertEqual(len(self.bodies), 3)
        b0 = self.bodies[0]["body"]
        self.assertEqual(b0.get("tool_choice"), "auto")
        self.assertEqual({x["function"]["name"] for x in b0.get("tools") or []}, set(TOOL_NAMES))
        self.assertEqual(self.bodies[0]["endpoint"], "https://steward.example.com/v1/chat/completions")
        m2 = self.bodies[1]["body"]["messages"]
        tool_msgs = [m for m in m2 if m.get("role") == "tool"]
        self.assertEqual({m["tool_call_id"] for m in tool_msgs}, {"tc1", "tc2"})
        self.assertTrue(all(m.get("name") in TOOL_NAMES for m in tool_msgs))
        self.assertTrue(any(m.get("role") == "assistant" and m.get("tool_calls") for m in m2))
        # 最后一份 messages 里应包含前面所有工具结果（含被拒的 bogus_tool）
        m3 = self.bodies[2]["body"]["messages"]
        self.assertTrue(any(m.get("tool_call_id") == "tc6" and "没有这个工具" in m.get("content", "") for m in m3))

        # 任务状态：last_run ok，next_run_at 已推进到未来
        ov = self.auto.overview()
        t = ov["tasks"][0]
        self.assertEqual(t["last_run"]["status"], "ok")
        self.assertTrue(t["last_run_at"])
        self.assertGreater(t["next_run_at"], datetime.now().astimezone().isoformat(timespec="seconds"))
        # 审计日志
        log_txt = _read(os.path.join(self.tmp, "日志", "软件日志.jsonl"))
        self.assertIn("automation_run", log_txt)

    def test_step_limit_forces_final_answer_without_tools(self):
        self.gw.transport = self._transport
        for i in range(MAX_STEPS):
            self.replies.append({"choices": [{"message": {"content": "", "tool_calls": [
                self._tc("tc%d" % i, "overview", {})]}}], "usage": {"total_tokens": 10}})
        # 第 MAX_STEPS+1 次（收尾，不带工具）
        self.replies.append({"choices": [{"message": {"content": "## 收尾报告\n\n步数用尽，已完成概览。"}}],
                             "usage": {"total_tokens": 5}})
        task = {"name": "步数上限测试", "prompt": "一直看概览"}
        res = self.auto.run_agent(task, "arun_limit")
        self.assertIn("收尾报告", res["answer"])
        self.assertEqual(len(res["steps"]), MAX_STEPS)
        self.assertEqual(len(self.bodies), MAX_STEPS + 1)
        self.assertIn("tools", self.bodies[0]["body"])
        self.assertNotIn("tools", self.bodies[-1]["body"])
        self.assertNotIn("tool_choice", self.bodies[-1]["body"])

    def _wait_run(self, task_id, timeout=6.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            ov = self.auto.overview()
            runs = [r for r in ov.get("runs") or [] if r.get("task_id") == task_id]
            if runs and not ov.get("running"):
                return runs[0]
            time.sleep(0.05)
        self.fail("自动化任务没有在限定时间内完成")


class TickScheduleTests(Base):
    def setUp(self):
        super().setUp()
        self.gw = self._steward_real()
        self.calls = []

        def fake(endpoint, headers, body):
            self.calls.append(body)
            return {"choices": [{"message": {"content": "## 定时报告\n\n扫描完成，一切正常。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}}

        self.gw.transport = fake

    def _force_due(self, tid, minutes_ago):
        path = os.path.join(self.tmp, "自动化", "tasks.json")
        data = json.loads(_read(path))
        due = (datetime.now().astimezone() - timedelta(minutes=minutes_ago)).replace(microsecond=0)
        for t in data["tasks"]:
            if t["id"] == tid:
                t["next_run_at"] = due.isoformat(timespec="seconds")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def test_tick_runs_due_task_and_marks_catchup(self):
        t_on = self.auto.create_task({"time": "09:00", "name": "到期任务", "prompt": "写报告"})["task"]
        t_off = self.auto.create_task({"time": "09:00", "name": "停用任务", "prompt": "不该跑", "enabled": False})["task"]
        t_future = self.auto.create_task({"time": "23:59", "name": "未到任务", "prompt": "也不该跑"})["task"]

        # 还没到期：什么都不跑
        r = self.auto.tick()
        self.assertEqual(r["ran"], [])

        # 把到期任务拨到 10 分钟前（超过 2 分钟宽限 → 记「错过补跑」）
        self._force_due(t_on["id"], 10)
        self._force_due(t_off["id"], 10)
        r = self.auto.tick()
        self.assertEqual(len(r["ran"]), 1, r)
        self.assertEqual(r["ran"][0]["task_id"], t_on["id"])
        self.assertEqual(r["ran"][0]["status"], "ok")
        self.assertEqual(len(self.calls), 1)

        ov = self.auto.overview()
        by_id = {t["id"]: t for t in ov["tasks"]}
        self.assertEqual(by_id[t_on["id"]]["last_run"]["status"], "ok")
        self.assertEqual(by_id[t_on["id"]]["last_run"]["trigger"], "catchup")
        self.assertEqual(by_id[t_off["id"]].get("last_run"), None)
        self.assertEqual(by_id[t_future["id"]].get("last_run"), None)
        # 报告落盘
        runs = ov["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["status"], "ok")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, runs[0]["report_path"])))
        self.assertTrue(runs[0]["report_path"].startswith("自动化/报告/"))
        # 再次 tick 不会重复跑（next_run_at 已推进）
        r2 = self.auto.tick()
        self.assertEqual(r2["ran"], [])

    def test_tick_on_time_trigger_is_schedule(self):
        tid = self.auto.create_task({"time": "09:00", "name": "准点任务", "prompt": "写报告"})["task"]["id"]
        # 拨到 30 秒前（<=2 分钟宽限 → 记「定时」）
        due = (datetime.now().astimezone() - timedelta(seconds=30)).replace(microsecond=0)
        path = os.path.join(self.tmp, "自动化", "tasks.json")
        data = json.loads(_read(path))
        data["tasks"][0]["next_run_at"] = due.isoformat(timespec="seconds")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        r = self.auto.tick()
        self.assertEqual(r["ran"][0]["status"], "ok", r)
        self.assertEqual(self.auto.overview()["runs"][0]["trigger"], "schedule")

    def test_max_tasks_limit(self):
        for i in range(20):
            self.auto.create_task({"time": "09:00", "prompt": "任务 %d" % i})
        with self.assertRaises(ApiError) as ctx:
            self.auto.create_task({"time": "09:00", "prompt": "第 21 个"})
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.code, "too_many_tasks")


class StaticContractTests(unittest.TestCase):
    def test_backend_contracts(self):
        auto = _read(os.path.join(SERVER, "services", "automation.py"))
        rt = _read(os.path.join(SERVER, "routers", "mind.py"))
        main = _read(os.path.join(SERVER, "main.py"))
        gw = _read(os.path.join(SERVER, "mind", "gateway.py"))
        for k in ('@router.get("/automations")', '@router.post("/automations", status_code=201)',
                  '@router.patch("/automations/{task_id}")', '@router.delete("/automations/{task_id}")',
                  '@router.post("/automations/{task_id}/run")', '@router.get("/automations/runs/{run_id}")'):
            self.assertIn(k, rt, k)
        self.assertIn("attach_automation", main)
        self.assertIn(r'profile="steward"', auto)
        self.assertIn('kind="steward"', auto)
        self.assertIn('category="管家知识"', auto)
        self.assertIn('security_level="internal"', auto)
        self.assertIn("错过补跑", auto)
        self.assertNotIn("过错补跑", auto)
        # 网关支持 tools / tool_calls
        self.assertIn("tool_calls", gw)
        self.assertIn('body["tools"] = tools', gw)
        self.assertIn('body["tool_choice"] = tool_choice', gw)

    def test_frontend_contracts(self):
        mindjs = _read(os.path.join(WEB, "mind.js"))
        mindcss = _read(os.path.join(WEB, "mind.css"))
        appjs = _gx_web_js(WEB)
        html = _read(os.path.join(WEB, "index.html"))
        self.assertIn("['auto', '自动化', 'clock']", mindjs)
        for k in ('id="mxAutoForm"', 'id="mxAutoTime"', 'id="mxAutoPrompt"', 'id="mxAutoSave"',
                  'id="mxAutoBanner"', 'id="mxAutoTasks"', 'id="mxAutoRuns"',
                  "data-mx-action=\"auto-run\"", "data-mx-action=\"auto-edit\"", "data-mx-action=\"auto-delete\"",
                  "data-mx-action=\"auto-example\"", "data-auto-toggle=", "data-auto-field=",
                  "/mind/automations", "auto-open-settings"):
            self.assertIn(k, mindjs, k)
        self.assertIn("renderAutomation", mindjs)
        self.assertIn("loadAutomation", mindjs)
        self.assertIn("stopAutoPoll", mindjs)
        # 页签渲染 / 数据加载分派
        self.assertIn("else if (M.tab === 'auto') renderAutomation();", mindjs)
        self.assertIn("else if (tab === 'auto') await loadAutomation();", mindjs)
        for k in (".mx-auto-banner", ".mx-auto-form-panel", ".mx-auto-task", ".mx-auto-run", ".mx-auto-steps"):
            self.assertIn(k, mindcss, k)
        # 日志动作中文文案
        for k in ("automation_create: '新建自动化任务'", "automation_update: '修改自动化任务'",
                  "automation_delete: '删除自动化任务'", "automation_run: '自动化任务运行'"):
            self.assertIn(k, appjs, k)
        # 设置页说明已同步提到「自动化」
        self.assertIn("与「自动化」用", appjs)
        # 静态资源版本参数升级（破缓存）
        self.assertNotIn("/mind.js?v=3.0.3", html)
        self.assertIn("/mind.js?v=", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
