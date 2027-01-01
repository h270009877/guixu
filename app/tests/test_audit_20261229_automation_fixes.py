# -*- coding: utf-8 -*-
"""2026-12-29 只读审计发现修复回归：预算准入/用量净化/自动化边界。"""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from errors import ApiError  # noqa: E402
from mind.extract import utcnow  # noqa: E402
from mind.gateway import GatewayError, MAX_USAGE_TOKENS  # noqa: E402
from mind.service import MindService  # noqa: E402
from services import scheduler as cron  # noqa: E402
from services import text_edit as text_editor  # noqa: E402
from services.automation import AutomationService  # noqa: E402


class GatewayBudgetFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-audit-gw-")
        self.core = Core(self.tmp)
        self.mind = MindService(self.core)
        self.gw = self.mind.gateway
        self.gw._validate_endpoint = lambda url: None
        self.core.update_settings({
            "outbound_enabled": True, "steward_ai_enabled": True,
            "steward_ai_provider": "openai_compatible",
            "steward_ai_base_url": "https://steward.example.com/v1",
            "steward_ai_model": "steward-model", "steward_ai_api_key": "sk-test",
            "steward_ai_daily_budget": 1000000,
        })

    def tearDown(self):
        try:
            self.mind.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _reply(text="ok", usage=None):
        return {"choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50} if usage is None else usage}

    def _ask(self, **kw):
        return self.gw.complete([{"role": "user", "content": "x" * 60}], kind="steward", profile="steward", **kw)

    def test_concurrent_call_reserves_output_budget_and_settles_atomically(self):
        self.core.update_settings({"steward_ai_daily_budget": 250})
        entered, release = threading.Event(), threading.Event()
        calls = []

        def transport(endpoint, headers, body):
            calls.append(body)
            entered.set()
            self.assertTrue(release.wait(5.0), "测试未及时释放 transport")
            return self._reply()

        self.gw.transport = transport
        result, failure = {}, []

        def worker():
            try:
                result.update(self._ask(max_tokens=100))
            except Exception as exc:  # noqa: BLE001
                failure.append(exc)

        th = threading.Thread(target=worker, daemon=True)
        th.start()
        try:
            self.assertTrue(entered.wait(3.0), "首个请求未进入 transport")
            st = self.gw.status("steward")
            self.assertEqual(st["used_today"], 0, "在途请求不应提前写成已消费")
            self.assertEqual(st["reserved_today"], 161, "应预留 prompt_est=61 与 max_tokens=100")
            self.assertEqual(st["remaining_today"], 89)
            with self.assertRaises(GatewayError) as ctx:
                self._ask(max_tokens=100)
            self.assertEqual(ctx.exception.code, "BUDGET_EXCEEDED")
            self.assertEqual(len(calls), 1, "余额已被在途请求预留，第二个请求不能出站")
        finally:
            release.set()
            th.join(5.0)
        self.assertFalse(th.is_alive())
        self.assertEqual(failure, [], "首个请求应最终成功")
        self.assertEqual(result.get("tokens"), 50)
        self.assertEqual(self.gw.used_today("steward"), 50)
        self.assertEqual(self.gw.reserved_today("steward"), 0)
        self.assertEqual(self.gw.status("steward")["remaining_today"], 200)
        # 首次实际 usage 为准；此后 sequential 请求仍按“已用 + 本次最大可能消耗”准入。
        self.assertEqual(self._ask(max_tokens=100)["tokens"], 50)
        self.assertEqual(len(calls), 2)
        with self.assertRaises(GatewayError) as ctx:
            self._ask(max_tokens=100)
        self.assertEqual(ctx.exception.code, "BUDGET_EXCEEDED")
        self.assertEqual(self.gw.used_today("steward"), 100)
        rows = self.mind.store.all("SELECT status,total_tokens FROM ai_usage ORDER BY id")
        self.assertEqual([(r["status"], r["total_tokens"]) for r in rows], [("ok", 50), ("ok", 50)])

    def test_expired_pending_is_reclaimed_but_live_pending_blocks(self):
        self.core.update_settings({"steward_ai_daily_budget": 300})
        now = time.time()
        self.gw._ensure_budget_table()
        self.mind.store.run(
            "INSERT INTO ai_budget_pending(id,day,profile,kind,run_id,amount,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
            ("crashed", utcnow()[:10], "steward", "steward", "", 250, now, now + 60),
        )
        self.assertEqual(self.gw.reserved_today("steward"), 250)
        self.gw.transport = lambda *a: self._reply()
        with self.assertRaises(GatewayError) as ctx:
            self._ask(max_tokens=100)
        self.assertEqual(ctx.exception.code, "BUDGET_EXCEEDED")
        self.mind.store.run("UPDATE ai_budget_pending SET expires_at=? WHERE id='crashed'", (time.time() - 1,))
        self.assertEqual(self.gw.reserved_today("steward"), 0, "过期预留必须被回收")
        self.assertEqual(self._ask(max_tokens=100)["tokens"], 50)
        self.assertEqual(self.gw.reserved_today("steward"), 0)
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM ai_budget_pending"), 0)

    def test_failed_or_unparseable_response_releases_reservation(self):
        self.core.update_settings({"steward_ai_daily_budget": 250})

        def timeout(*args):
            raise GatewayError("AI_TIMEOUT", "模拟超时", 504)

        self.gw.transport = timeout
        with self.assertRaises(GatewayError) as ctx:
            self._ask(max_tokens=100)
        self.assertEqual(ctx.exception.code, "AI_TIMEOUT")
        self.assertEqual(self.gw.reserved_today("steward"), 0)
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM ai_budget_pending"), 0)
        self.gw.transport = lambda *a: {"choices": []}
        with self.assertRaises(GatewayError) as ctx:
            self._ask(max_tokens=100)
        self.assertEqual(ctx.exception.code, "AI_BAD_RESPONSE")
        self.assertEqual(self.gw.reserved_today("steward"), 0)
        self.assertEqual(self.gw.status("steward")["remaining_today"], 250)

    def test_usage_is_sanitized_and_unknown_stays_success(self):
        replies = [
            {"prompt_tokens": -10, "completion_tokens": "oops", "total_tokens": None},
            {"prompt_tokens": float("nan"), "completion_tokens": True, "total_tokens": float("inf")},
            {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
            {"prompt_tokens": "30", "completion_tokens": 20.0, "total_tokens": "50"},
            ["not", "an", "object"],
            {},
            {"prompt_tokens": 7, "completion_tokens": -1, "total_tokens": 10 ** 40},
        ]

        def transport(*args):
            return self._reply(usage=replies.pop(0))

        self.gw.transport = transport
        r = self._ask()
        self.assertGreater(r["tokens"], 0)
        self.assertEqual(r["usage"]["total_tokens"], r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"])
        self.assertEqual(self.mind.store.scalar("SELECT estimated FROM ai_usage ORDER BY id DESC LIMIT 1"), 1)
        r = self._ask()
        self.assertTrue(all(isinstance(r["usage"][k], int) and r["usage"][k] > 0
                            for k in ("prompt_tokens", "completion_tokens", "total_tokens")))
        r = self._ask()
        self.assertEqual(r["usage"], {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4})
        self.assertEqual(self.mind.store.scalar("SELECT estimated FROM ai_usage ORDER BY id DESC LIMIT 1"), 0)
        r = self._ask()
        self.assertEqual(r["usage"], {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50})
        r = self._ask()
        self.assertGreater(r["tokens"], 0)
        r = self._ask()
        self.assertGreater(r["tokens"], 0)
        r = self._ask()
        self.assertEqual(r["usage"]["prompt_tokens"], 7)
        self.assertGreater(r["usage"]["completion_tokens"], 0)
        self.assertEqual(r["tokens"], MAX_USAGE_TOKENS)
        self.assertTrue(all(isinstance(r["usage"][k], int) and r["usage"][k] >= 0
                            for k in ("prompt_tokens", "completion_tokens", "total_tokens")))
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM ai_usage WHERE status='ok'"), 7)
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM ai_usage WHERE total_tokens < 0"), 0)
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM ai_budget_pending"), 0)

    def test_negative_historical_usage_cannot_refund_budget(self):
        self.mind.store.run(
            "INSERT INTO ai_usage(day,ts,kind,run_id,provider,model,prompt_tokens,completion_tokens,total_tokens,estimated,status,chars) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (utcnow()[:10], utcnow(), "steward", "", "legacy", "legacy", -500, 0, -500, 1, "ok", 0),
        )
        self.assertEqual(self.gw.used_today("steward"), 0)
        self.core.update_settings({"steward_ai_daily_budget": 250})
        self.gw.transport = lambda *a: self._reply()
        self.assertEqual(self._ask(max_tokens=100)["tokens"], 50)
        self.assertEqual(self.gw.status("steward")["remaining_today"], 200)


class AutomationFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-audit-auto-")
        self.core = Core(self.tmp)
        self.mind = MindService(self.core)
        self.svc = AutomationService(self.core, self.mind)

    def tearDown(self):
        try:
            self.mind.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enable_keeps_overdue_deadline_for_catchup(self):
        now = datetime.now().astimezone().replace(microsecond=0)
        past = cron._iso(now - timedelta(hours=2))
        created = self.svc.create_task({"time": "09:00", "prompt": "整理巡检结果", "enabled": False})
        task_id = created["task"]["id"]
        data = self.svc._load()
        self.svc._find(data, task_id)["next_run_at"] = past
        self.svc._save(data)
        enabled = self.svc.update_task(task_id, {"enabled": True})["task"]
        self.assertEqual(enabled["next_run_at"], past, "重新启用应保留过期截止时间，由 tick 补跑一次")

    def test_broken_time_never_runs_and_does_not_block_valid_task(self):
        now = datetime.now().astimezone().replace(microsecond=0)
        past = cron._iso(now - timedelta(hours=2))
        ids = {}
        for name in ("bad", "good"):
            ids[name] = self.svc.create_task({"time": "09:00", "prompt": "整理" + name})["task"]["id"]
        data = self.svc._load()
        self.svc._find(data, ids["bad"]).update({"time": "25:99", "next_run_at": past})
        self.svc._find(data, ids["good"])["next_run_at"] = past
        self.svc._save(data)
        touched = []

        def begin(task_id, trigger):
            touched.append(task_id)
            return None, ""

        with mock.patch.object(self.svc, "_begin", side_effect=begin):
            self.svc.tick(now=now)
        self.assertEqual(touched, [ids["good"]], "坏时间任务不能执行，后续有效任务仍应处理")

    def test_valid_time_with_missing_deadline_recomputes_future(self):
        now = datetime.now().astimezone().replace(microsecond=0)
        task_id = self.svc.create_task({"time": "09:00", "prompt": "整理"})["task"]["id"]
        data = self.svc._load()
        self.svc._find(data, task_id)["next_run_at"] = "not-a-date"
        self.svc._save(data)
        self.assertEqual(self.svc.tick(now=now)["ran"], [])
        task = self.svc._find(self.svc._load(), task_id)
        self.assertGreater(cron._parse_iso(task["next_run_at"]), now, "有效日程缺截止时间应重算未来而非立即执行")

    def test_save_knowledge_never_selects_sensitive_library(self):
        self.core.create_library("全部知识", "同名敏感库", "sensitive")
        standard = self.core.create_library("归档", "通用归档", "standard")
        ok, result = self.svc.call_tool("save_knowledge", {"title": "巡检", "content": "巡检结果"})
        self.assertTrue(ok, result)
        self.assertEqual(result["library"], "归档")
        rows = self.core.list_items(standard["library_id"])
        self.assertEqual([r["title"] for r in rows], ["巡检"])
        self.assertEqual(rows[0]["security_level"], "internal")

    def test_save_knowledge_fails_without_standard_library(self):
        self.core.create_library("全部知识", "同名敏感库", "sensitive")
        ok, result = self.svc.call_tool("save_knowledge", {"title": "巡检", "content": "巡检结果"})
        self.assertFalse(ok)
        self.assertIn("标准知识库", result["error"])


class CronAndTextEditFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-audit-cron-")
        self.core = Core(self.tmp)

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_corrupt_schedule_cannot_run_or_repeat_and_valid_job_still_runs(self):
        now = datetime.now().astimezone().replace(microsecond=0)
        past = cron._iso(now - timedelta(hours=2))
        data = cron.ensure_jobs(self.core)
        data["jobs"] = [
            {"id": "broken", "name": "坏日程", "enabled": True, "action": "verify_latest",
             "schedule": {"kind": "daily", "time": "25:99"}, "next_run_at": past},
            {"id": "healthy", "name": "有效日程", "enabled": True, "action": "verify_latest",
             "schedule": {"kind": "daily", "time": "09:00"}, "next_run_at": past},
        ]
        cron._save_jobs(self.core, data)
        fake = {"ok": True, "run": {"status": "ok", "summary": "已运行"}}
        with mock.patch.object(cron, "run_job", return_value=fake) as run_job:
            result = cron.tick(self.core, now=now)
        self.assertEqual([c.args[1] for c in run_job.call_args_list], ["healthy"])
        self.assertEqual([r["job_id"] for r in result["ran"]], ["healthy"])
        broken = next(j for j in cron.ensure_jobs(self.core)["jobs"] if j["id"] == "broken")
        self.assertEqual(broken["next_run_at"], past, "被跳过的损坏任务只保留配置，不应被重建/执行")

    def test_manual_run_also_rejects_corrupt_schedule_before_action(self):
        data = cron.ensure_jobs(self.core)
        data["jobs"] = [
            {"id": "broken", "name": "坏日程", "enabled": True, "action": "verify_latest",
             "schedule": {"kind": "weekly", "time": "04:00"}, "next_run_at": ""},
        ]
        cron._save_jobs(self.core, data)
        action = mock.Mock(return_value=(True, "不应执行", {}))
        with self.core.lock, mock.patch.dict(cron._ACTIONS, {"verify_latest": action}):
            with self.assertRaises(ApiError) as ctx:
                cron.run_job(self.core, "broken")
        self.assertEqual(ctx.exception.code, "bad_schedule")
        action.assert_not_called()

    def test_edit_fallback_calls_local_once_on_success_and_failure(self):
        lib = self.core.create_library("全部知识", "编辑测试", "standard")
        payload = {"library_id": lib["library_id"], "text": "原文", "instruction": "润色", "engine": "auto"}
        availability = {"local_ready": True, "local_label": "本地", "cloud_label": "云端"}
        with mock.patch.object(text_editor.ask_svc, "_pick_engine", return_value=("cloud", availability)), \
                mock.patch.object(text_editor, "_chat_cloud_edit", side_effect=RuntimeError("云端不可用")):
            with mock.patch.object(text_editor, "_chat_local_edit", return_value="改写结果") as local:
                result = text_editor.edit_text(self.core, payload)
            self.assertEqual(local.call_count, 1, "云失败自动回退时本地模型只能调用一次")
            self.assertEqual(result["text"], "改写结果")
            self.assertEqual(result["engine"]["kind"], "local")
            self.assertEqual(result["engine"]["fallback_from"], "cloud")
            with mock.patch.object(text_editor, "_chat_local_edit", side_effect=RuntimeError("本地失败")) as local:
                with self.assertRaises(ApiError) as ctx:
                    text_editor.edit_text(self.core, payload)
            self.assertEqual(local.call_count, 1)
            self.assertEqual(ctx.exception.code, "edit_local_failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
