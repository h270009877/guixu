# -*- coding: utf-8 -*-
"""归墟 MCP P0–P4 领域层回归（临时数据；不触碰真实知识库）。

运行：app/.venv/Scripts/python -B app/tests/test_mcp_p0_p4_20261230.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
import config  # noqa: E402
from mcp_runtime.gateway import Gateway, MCPError, MCP_SCOPES, TOOL_NAMES  # noqa: E402
from mcp_runtime.agenthub import _normalise_result  # noqa: E402
from mcp_runtime import cli as mcp_cli  # noqa: E402
from mcp_runtime.store import now_ts  # noqa: E402


class MCPGatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="guixu-mcp-tests-")
        cls.core = Core(cls.tmp)
        cls.gw = Gateway(cls.core, start_workers=False)
        cls.lib_a = cls.core.create_library("MCP回归库A", "隔离测试")["library_id"]
        cls.lib_b = cls.core.create_library("MCP回归库B", "隔离测试")["library_id"]
        cls.tokens = {}
        cls.profiles = {}
        cls._mk("writer", list(MCP_SCOPES), [cls.lib_a], max_security="internal")
        cls._mk("reader", ["knowledge.read"], [cls.lib_a], max_security="internal")
        cls._mk("public", ["knowledge.read", "knowledge.write", "analysis.ingest"], [cls.lib_a], max_security="public")
        cls._mk("only_a", ["knowledge.read", "agents.read"], [cls.lib_a], max_security="internal")
        cls.writer = cls._auth("writer")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.gw.close()
        finally:
            cls.tmp_obj = None
            shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _mk(cls, key, scopes, libs, **extra):
        out = cls.gw.admin_create_profile({"name": "test-" + key, "scopes": scopes, "library_ids": libs, **extra})
        cls.tokens[key] = out["token"]
        cls.profiles[key] = out["profile"]

    @classmethod
    def _auth(cls, key):
        return cls.gw.authenticate(cls.tokens[key])

    def _err(self, code, fn, *args, **kwargs):
        with self.assertRaises(MCPError) as cm:
            fn(*args, **kwargs)
        seq = cm.exception
        self.assertEqual(seq.code, code, seq.payload())
        return seq

    def _create(self, title, content, lib=None, **extra):
        args = {"idempotency_key": "create-" + os.urandom(6).hex(), "library_id": lib or self.lib_a,
                "title": title, "content": content, "topic": "回归", **extra}
        return self.gw.create_knowledge(self.writer, args)

    # ------------------------------ P0 身份、边界、审计基础 ------------------------------
    def test_01_auth_expiry_revoke_rate_limit(self):
        self.assertFalse(self.gw.store.verify_admin("wrong"))
        self._err("unauthorized", self.gw.authenticate, "short")
        self._err("unauthorized", self.gw.authenticate, "x" * 32)
        self._mk("temp_auth", ["knowledge.read"], [self.lib_a], expires_in_seconds=60, rate_limit=1)
        self.assertEqual(self.gw.authenticate(self.tokens["temp_auth"])["id"], self.profiles["temp_auth"]["id"])
        self.gw.rate_limit(self._auth("temp_auth"))
        rate = self._err("rate_limited", self.gw.rate_limit, self._auth("temp_auth"))
        self.assertEqual((rate.status, rate.retryable), (429, True))
        self.gw.store.run("UPDATE profiles SET expires_at=? WHERE id=?", (str(now_ts() - 1), self.profiles["temp_auth"]["id"]))
        self._err("token_expired", self.gw.authenticate, self.tokens["temp_auth"])
        self.gw.admin_revoke_profile(self.profiles["temp_auth"]["id"])
        self._err("unauthorized", self.gw.authenticate, self.tokens["temp_auth"])
        self.assertNotIn(self.tokens["temp_auth"], json.dumps(self.gw.admin_list_profiles(), ensure_ascii=False))

    def test_01b_cli_uses_the_running_service_data_directory(self):
        # 管理 CLI 若默认写到 app/data，会为真实服务生成一份“看不见的管理员令牌”。
        self.assertEqual(os.path.normcase(os.path.abspath(mcp_cli.DATA_DIR)),
                         os.path.normcase(os.path.abspath(config.DATA_DIR)))

    def test_02_scope_library_security_boundaries(self):
        self.assertEqual(len(TOOL_NAMES), 17)
        self.assertIn("retry_ingest_job", TOOL_NAMES)
        self.assertNotIn("admin_create_profile", TOOL_NAMES)
        reader = self._auth("reader")
        self._err("forbidden", self.gw.create_knowledge, reader, {"idempotency_key": "denied-create-0001", "content": "x"})
        self._err("forbidden", self.gw.list_agents, reader)
        internal = self._create("MCP权限边界内测", "权限边界内测正文。")["data"]["id"]
        self._err("security_level_exceeded", self.gw.get_knowledge, self._auth("public"), {"item_id": internal})
        other = self.core.create_item(self.lib_b, "MCP库B机密原料", "库B私有内容，不能跨库看到。", category="资料", topic="回归")["id"]
        self._err("knowledge_not_found", self.gw.get_knowledge, reader, {"item_id": other})
        hits = self.gw.search_knowledge(reader, {"q": "库B私有内容"})["data"]["hits"]
        self.assertNotIn(other, [h["id"] for h in hits])
        self._err("library_not_allowed", self.gw.search_knowledge, reader, {"q": "库B私有内容", "library_id": self.lib_b})
        ctx = self.gw.get_workspace_context(reader)["data"]
        self.assertNotIn(self.lib_b, json.dumps(ctx, ensure_ascii=False))
        self._err("invalid_argument", self.gw.get_knowledge, reader, {"item_id": "../../secret"})

    def test_03_public_only_profile_cannot_escalate_on_write(self):
        profile = self._auth("public")
        out = self.gw.create_knowledge(profile, {"idempotency_key": "public-create-0001", "title": "公开级MCP新建", "content": "公开级写入正文。"})
        self.assertEqual(out["data"]["security_level"], "public")
        self._err("security_level_exceeded", self.gw.ingest_analysis, profile,
                  {"idempotency_key": "public-ingest-0001", "library_id": self.lib_a, "content": "默认 internal 超过配置上限。"})
        ok = self.gw.ingest_analysis(profile, {"idempotency_key": "public-ingest-0002", "library_id": self.lib_a, "content": "公开分析正文。", "security_level": "public"})
        self.assertEqual(ok["data"]["status"], "ingested")
        self.assertEqual(self.core.get_item(ok["data"]["item_ids"][0])["security_level"], "public")

    def test_04_input_guardrails_and_remote_adapter_errors(self):
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp_runtime import remote as remote_mod
        original = "# 初稿\n\n## 概览\n\n```python\n# 不是标题\n## 方法\nprint('保留')\n```\n\n## 方法\n\n原始方法。\n\n## 注意\n\n保留记录。\n"
        item = self._create("MCP围栏与空白校验", original)["data"]["id"]
        args = {"item_id": item, "expected_version": 1, "mode": "replace_section", "heading": "方法",
                "content": "改动后说明。", "idempotency_key": "update-fence-0001"}
        out = self.gw.update_knowledge(self.writer, args)
        body = self.core.get_item(item)["body"]
        self.assertEqual(out["data"]["version"], 2)
        self.assertIn("改动后说明", body); self.assertIn("print('保留')", body); self.assertIn("## 注意", body)
        self.assertNotIn("原始方法", body)
        for i, patch in enumerate(({"mode": "append", "content": " \n\t"}, {"mode": "append", "heading": "   ", "content": "x"},
                                   {"mode": "metadata", "title": "  "}, {"mode": "metadata", "topic": "  "})):
            bad = {"item_id": item, "expected_version": 2, "idempotency_key": f"update-bad-{i:04d}", **patch}
            self._err("invalid_argument", self.gw.update_knowledge, self.writer, bad)
        self.assertEqual(self.core.get_item(item)["version"], 2)
        bad_agent = self._agent_payload(agent_id="invalid_schema_agent", parameters_schema={"type": "definitely-not-a-type"})
        self._err("invalid_argument", self.gw.admin_upsert_agent, bad_agent)
        self.assertIsNone(self.gw.store.one("SELECT * FROM agents WHERE agent_id=?", ("invalid_schema_agent",)))
        self._err("invalid_argument", self.gw.dispatch_agent_task, self.writer,
                  {"idempotency_key": "dispatch-invalid-id1", "agent_id": "notmatter", "task_type": "review",
                   "objective": "x", "input_item_ids": [{"bad": 1}]})
        self._err("invalid_argument", self.gw.retry_ingest_job, self.writer, {"job_id": "x", "extra": 1})
        # P4 远程适配层复用同一 Gateway：必须限流，且未知异常只返回稳定错误、不泄露内部信息。
        self._mk("remote_unit", ["knowledge.read"], [self.lib_a], rate_limit=1)
        profile = self.profiles["remote_unit"]
        old_access = remote_mod.get_access_token
        remote_mod.get_access_token = lambda: SimpleNamespace(subject=profile["id"], scopes=["knowledge.read"])
        try:
            adapter = remote_mod.GatewayAdapter(self.gw)
            self.assertTrue(adapter.call("get_workspace_context")["ok"])
            with self.assertRaises(ToolError) as cm:
                adapter.call("get_workspace_context")
            self.assertIn("rate_limited", str(cm.exception))
            self.assertEqual(self.gw.store.one("SELECT COUNT(*) c FROM audit WHERE result_code='rate_limited'")["c"], 1)
            self._mk("remote_error", ["knowledge.read"], [self.lib_a], rate_limit=5)
            profile = self.profiles["remote_error"]
            original_ctx = self.gw.get_workspace_context
            self.gw.get_workspace_context = lambda p: (_ for _ in ()).throw(RuntimeError("SECRET_PATH_TOKEN"))
            try:
                with self.assertRaises(ToolError) as cm2:
                    adapter.call("get_workspace_context")
                self.assertIn("internal_error", str(cm2.exception)); self.assertNotIn("SECRET_PATH_TOKEN", str(cm2.exception))
            finally:
                self.gw.get_workspace_context = original_ctx
        finally:
            remote_mod.get_access_token = old_access

    # ------------------------------ P2 受控写、版本、软归档 ------------------------------
    def test_10_write_lifecycle_versioning_and_soft_archive(self):
        base = "# 初稿\n\n## 方法\n\n原始方法：低温慢烘。\n\n## 注意\n\n记录一。\n"
        r1 = self._create("MCP回归测试条目", base, category="测试")
        item = r1["data"]["id"]
        self.assertEqual((r1["data"]["version"], r1["data"]["created"]), (1, True))
        args = {"idempotency_key": "create-" + os.urandom(6).hex(), "library_id": self.lib_a, "title": "重复键验证条目", "content": "幂等正文一。", "topic": "回归"}
        first = self.gw.create_knowledge(self.writer, args)
        replay = self.gw.create_knowledge(self.writer, args)
        self.assertTrue(replay["meta"].get("duplicate")); self.assertEqual(first["data"]["id"], replay["data"]["id"])
        bad = dict(args, content="同键不同正文")
        self._err("idempotency_conflict", self.gw.create_knowledge, self.writer, bad)

        def upd(v, mode, key, **kw):
            return self.gw.update_knowledge(self.writer, {"item_id": item, "expected_version": v, "mode": mode, "idempotency_key": key, **kw})
        a2 = upd(1, "append", "update-append-0001", heading="补充", content="新增内容：出炉后静置。")
        self.assertEqual(a2["data"]["version"], 2)
        self.assertIn("## 补充", self.core.get_item(item)["body"])
        self.assertTrue(upd(1, "append", "update-append-0001", heading="补充", content="新增内容：出炉后静置。")["meta"].get("duplicate"))
        stale = self._err("version_conflict", upd, 1, "append", "update-stale-00001", content="不应写入")
        self.assertEqual(stale.extra.get("current_version"), 2)
        s3 = upd(2, "replace_section", "update-section-0001", heading="方法", content="新方法：分段控温。")
        self.assertEqual(s3["data"]["version"], 3)
        b3 = self.core.get_item(item)["body"]
        self.assertIn("新方法：分段控温", b3); self.assertNotIn("低温慢烘", b3); self.assertIn("记录一", b3)
        m4 = upd(3, "metadata", "update-meta-000001", title="MCP回归已更名条目", category="测试改名", tags=["回归", "v2", "回归"])
        self.assertEqual(m4["data"]["version"], 4)
        self.assertEqual(self.core.get_item(item)["tags"], ["回归", "v2"])
        r5 = upd(4, "replace_all", "update-all-000001", reason="回归：全量替换可审计", content="# 定稿\n\n最终内容，独立可检索。\n")
        self.assertEqual(r5["data"]["version"], 5)
        self.assertEqual(len(r5["data"]["old_content_hash"]), 64); self.assertEqual(len(r5["data"]["new_content_hash"]), 64)
        self._err("invalid_argument", upd, 5, "metadata", "update-illegal-001", security_level="public")
        self._err("forbidden", self.gw.archive_knowledge, self._auth("reader"), {"item_id": item, "expected_version": 5, "idempotency_key": "reader-archive-0001", "reason": "x"})

        ar = self.gw.archive_knowledge(self.writer, {"item_id": item, "expected_version": 5, "reason": "回归：软归档可恢复", "idempotency_key": "archive-item-0001"})
        self.assertEqual((ar["data"]["version"], ar["data"]["archived"]), (6, True))
        self.assertTrue(os.path.isdir(self.core._path_of(item)))
        self._err("knowledge_not_found", self.gw.get_knowledge, self.writer, {"item_id": item})
        hidden = self.gw.search_knowledge(self.writer, {"q": "最终内容"})["data"]["hits"]
        self.assertNotIn(item, [h["id"] for h in hidden])
        self._err("item_archived", upd, 6, "append", "update-archived-01", content="不能写归档项")
        vs = self.gw.list_knowledge_versions(self.writer, {"item_id": item})["data"]
        self.assertEqual((vs["current_version"], vs["archived"]), (6, True)); self.assertGreaterEqual(len(vs["versions"]), 6)
        rr = self.gw.restore_knowledge(self.writer, {"item_id": item, "expected_version": 6, "idempotency_key": "restore-item-0001"})
        self.assertEqual((rr["data"]["version"], rr["data"]["archived"]), (7, False))
        self.assertIn("最终内容", self.gw.get_knowledge(self.writer, {"item_id": item})["data"]["content"])
        rv = self.gw.restore_knowledge_version(self.writer, {"item_id": item, "version": 1, "expected_version": 7, "idempotency_key": "restore-version-001", "reason": "回滚到初稿"})
        self.assertEqual((rv["data"]["restored_from"], rv["data"]["version"]), (1, 8))
        old = self.core.get_item(item)["body"]
        self.assertIn("低温慢烘", old); self.assertNotIn("最终内容", old)
        self._err("not_archived", self.gw.restore_knowledge, self.writer, {"item_id": item, "expected_version": 8, "idempotency_key": "restore-not-arch-01"})

    # ------------------------------ P1 分析入库、幂等、拒绝/重试 ------------------------------
    def test_20_ingest_sync_dedupe_validation_and_retry(self):
        content = "## 玻璃工艺分析\n\n透光率七十三的回归结论：先核对口径，再引用。"
        base = {"idempotency_key": "ingest-sync-0001", "library_id": self.lib_a, "title": "MCP分析收集回归", "content": content, "category": "AI 分析", "topic": "待归类"}
        r = self.gw.ingest_analysis(self.writer, base)
        self.assertEqual(r["data"]["status"], "ingested"); self.assertEqual(len(r["data"]["item_ids"]), 1)
        item_id = r["data"]["item_ids"][0]; job_id = r["data"]["job_id"]
        item = self.core.get_item(item_id)
        self.assertEqual(item["category"], "AI 分析"); self.assertTrue({"AI分析", "待核验"}.issubset(set(item["tags"])))
        self.assertEqual(item["security_level"], "internal")
        marker = os.path.join(self.core._path_of(item_id), "扩展", "MCP来源.json")
        with open(marker, "r", encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual((meta["origin"], meta["review"], meta["job_id"]), ("mcp_analysis", "unreviewed", job_id))
        replay = self.gw.ingest_analysis(self.writer, base)
        self.assertTrue(replay["meta"].get("duplicate")); self.assertEqual(replay["data"]["job_id"], job_id)
        self._err("idempotency_conflict", self.gw.ingest_analysis, self.writer, dict(base, content="同键不同内容"))
        dup = self.gw.ingest_analysis(self.writer, dict(base, idempotency_key="ingest-sync-0002", content=content + "\n\n"))
        self.assertTrue(dup["meta"].get("duplicate")); self.assertEqual(dup["data"]["item_ids"], [item_id]); self.assertIn("duplicate_content", dup["meta"].get("warnings", []))
        hits = self.gw.search_knowledge(self.writer, {"q": "透光率七十三"})["data"]["hits"]
        self.assertIn(item_id, [h["id"] for h in hits])
        self._err("security_level_not_allowed", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-sec-0001", security_level="private"))
        self._err("split_sections_not_supported", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-split-1", split_sections=True))
        self._err("invalid_argument", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-src-0001", source={"evil": "x"}))
        self._err("invalid_argument", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-hash-01", source={"input_files": [{"name": "a.pdf", "sha256": "zz"}]}))
        self._err("invalid_argument", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-mode-01", async_mode="sometimes"))
        self._err("invalid_argument", self.gw.ingest_analysis, self.writer, dict(base, idempotency_key="ingest-bad-len-001", content="x" * 500001))

        original = self.gw._create_core_item
        def disk_down(*a, **k):
            raise OSError("模拟磁盘暂时不可写")
        self.gw._create_core_item = disk_down
        try:
            fail = self._err("ingest_failed", self.gw.ingest_analysis, self.writer,
                             {"idempotency_key": "ingest-recover-001", "library_id": self.lib_a, "title": "可重试失败任务", "content": "本次写入模拟失败，恢复后只能生成一份。"})
        finally:
            self.gw._create_core_item = original
        self.assertTrue(fail.retryable); self.assertIn("job_id", fail.extra)
        failed = self.gw.get_ingest_job(self.writer, {"job_id": fail.extra["job_id"]})["data"]
        self.assertEqual((failed["status"], failed["retryable"]), ("failed", True))
        fixed = self.gw.retry_ingest_job(self.writer, {"job_id": fail.extra["job_id"]})
        self.assertEqual((fixed["data"]["status"], len(fixed["data"]["item_ids"])), ("ingested", 1))
        self._err("job_not_retryable", self.gw.retry_ingest_job, self.writer, {"job_id": fail.extra["job_id"]})

    def test_21_async_dedupe_pending_and_recovery(self):
        content = "异步去重独占内容：同一内容在队列处理期间再次提交，不得落成两份。"
        first = self.gw.ingest_analysis(self.writer, {"idempotency_key": "async-dedupe-0001", "library_id": self.lib_a, "title": "异步去重测试", "content": content, "async_mode": True})
        self.assertEqual(first["data"]["status"], "queued"); jid = first["data"]["job_id"]
        second = self.gw.ingest_analysis(self.writer, {"idempotency_key": "async-dedupe-0002", "library_id": self.lib_a, "title": "异步去重测试", "content": content})
        self.assertTrue(second["meta"].get("duplicate")); self.assertEqual(second["data"]["job_id"], jid); self.assertEqual(second["data"]["status"], "queued")
        self.assertEqual(self.gw.store.one("SELECT COUNT(*) c FROM intake_jobs WHERE content_hash=? AND status IN ('queued','ingested')", (__import__("hashlib").sha256(content.rstrip().encode("utf-8")).hexdigest(),))["c"], 1)
        done = self.gw._process_ingest(jid)
        self.assertEqual((done["status"], len(json.loads(done["result_item_ids_json"]))), ("ingested", 1))
        third = self.gw.ingest_analysis(self.writer, {"idempotency_key": "async-dedupe-0003", "library_id": self.lib_a, "title": "异步去重测试", "content": content})
        item_id = json.loads(done["result_item_ids_json"])[0]
        self.assertEqual(third["data"]["item_ids"], [item_id]); self.assertEqual(third["data"]["duplicate_of"], item_id)
        # 模拟写入中断再启动：重新入队后通过任务 id 元数据认领，不重复建条目。
        self.gw.store.run("UPDATE intake_jobs SET status='ingesting', result_item_ids_json='[]' WHERE id=?", (jid,))
        self.gw._start_workers()
        deadline = time.time() + 8
        while time.time() < deadline:
            row = self.gw.store.one("SELECT status,result_item_ids_json FROM intake_jobs WHERE id=?", (jid,))
            if row["status"] == "ingested":
                break
            time.sleep(0.1)
        self.assertEqual(row["status"], "ingested"); self.assertEqual(json.loads(row["result_item_ids_json"]), [item_id])
        self.gw._stop_workers()

    # ------------------------------ P3 受限 Client / Agent Hub 闭环 ------------------------------
    def _agent_payload(self, **extra):
        return {"agent_id": "regression_echo_agent", "display_name": "回归回声智能体", "enabled": True, "transport": "stdio",
                "command": sys.executable, "args": [os.path.join(APP, "mcp_examples", "echo_agent.py")], "cwd": APP,
                "timeout_seconds": 25, "max_retries": 0, "task_types": ["review"], "allowed_tools": ["echo"],
                "result_library_id": self.lib_a, **extra}

    def test_30_agent_admin_dispatch_validation_cancel(self):
        structured = SimpleNamespace(structured_content={"content": "正文", "title": "题名"}, content=[])
        text_only = SimpleNamespace(structured_content=None, content=[SimpleNamespace(text='{"content":"文本块正文","title":"文本题"}')])
        self.assertEqual(_normalise_result(structured), ("正文", "题名"))
        self.assertEqual(_normalise_result(text_only), ("文本块正文", "文本题"))
        out = self.gw.admin_upsert_agent(self._agent_payload(env={"MCP_TEST_SECRET_TOKEN": "must-not-leak"}, parameters_schema={"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}))
        self.assertTrue(out["agent"]["enabled"])
        # 私有 HTTP 门面统一以 (profile, args, request_id) 调用工具；零参工具也必须兼容该约定。
        listed = self.gw.list_agents(self.writer, {})["data"]["agents"]
        shown = json.dumps(listed, ensure_ascii=False)
        self.assertIn("regression_echo_agent", shown)
        self.assertNotIn("must-not-leak", shown); self.assertNotIn("command", listed[0]); self.assertNotIn("args", listed[0])
        self._err("forbidden", self.gw.dispatch_agent_task, self._auth("reader"), {"agent_id": "regression_echo_agent", "task_type": "review", "objective": "x", "idempotency_key": "denied-agent-0001"})
        payload = {"idempotency_key": "dispatch-cancel-0001", "agent_id": "regression_echo_agent", "task_type": "review", "objective": "排队后取消", "parameters": {"n": 1}}
        self._err("invalid_argument", self.gw.dispatch_agent_task, self.writer, dict(payload, idempotency_key="dispatch-bad-param-1", parameters=[]))
        self._err("invalid_argument", self.gw.dispatch_agent_task, self.writer, dict(payload, idempotency_key="dispatch-bad-param-2", parameters={"n": "not-int"}))
        item = self._create("MCP出站隔离测试", "不应未经出站授权发送。")["data"]["id"]
        self._err("egress_blocked", self.gw.dispatch_agent_task, self.writer, dict(payload, idempotency_key="dispatch-egress-001", input_item_ids=[item]))
        task = self.gw.dispatch_agent_task(self.writer, payload)
        tid = task["data"]["task_id"]
        self.assertEqual(task["data"]["status"], "queued")
        self.assertTrue(self.gw.dispatch_agent_task(self.writer, payload)["meta"].get("duplicate"))
        self._err("idempotency_conflict", self.gw.dispatch_agent_task, self.writer, dict(payload, objective="同键不同目标"))
        self.assertEqual(self.gw.get_agent_task(self.writer, {"task_id": tid})["data"]["status"], "queued")
        self.assertEqual(self.gw.list_agent_tasks(self.writer, {"status": "queued"})["data"]["count"] >= 1, True)
        cancel = self.gw.cancel_agent_task(self.writer, {"task_id": tid})
        self.assertTrue(cancel["data"]["cancelled"]); self.assertEqual(cancel["data"]["status"], "cancelled")
        self.assertEqual(self.gw.get_agent_task(self.writer, {"task_id": tid})["data"]["status"], "cancelled")
        self._err("task_not_found", self.gw.get_agent_task, self._auth("only_a"), {"task_id": tid})

    def test_31_agent_worker_real_stdio_closed_loop(self):
        # 本节在临时目录真实启动官方 SDK stdio 子进程；只调用本地 echo 示例，不访问外部网络或付费模型。
        self.assertEqual(self.gw._workers, [])
        self.gw.admin_upsert_agent(self._agent_payload())
        import threading
        done = threading.Event(); seen = {}
        def run():
            seen["out"] = self.gw.dispatch_agent_task(self.writer, {"idempotency_key": "dispatch-real-0001", "agent_id": "regression_echo_agent", "task_type": "review", "objective": "真实入库闭环", "parameters": {}})
            done.set()
        self.gw._start_workers()
        th = threading.Thread(target=run, daemon=True); th.start(); th.join(5); self.assertTrue(done.is_set())
        tid = seen["out"]["data"]["task_id"]
        deadline = time.time() + 20; task = None
        while time.time() < deadline:
            task = self.gw.get_agent_task(self.writer, {"task_id": tid})["data"]
            if task["status"] in ("ingested", "failed", "rejected", "ingest_failed", "outcome_unknown", "timed_out"):
                break
            time.sleep(0.2)
        self.assertIsNotNone(task); self.assertEqual(task["status"], "ingested", task)
        ids = task["result_item_ids"]; self.assertEqual(len(ids), 1)
        kb = self.gw.get_knowledge(self.writer, {"item_id": ids[0]})["data"]
        self.assertEqual(kb["title"], "【智能体】任务回执"); self.assertEqual(kb["category"], "智能体产出")
        self.assertTrue({"智能体产出", "待核验"}.issubset(set(kb["tags"])))
        self.assertIn("任务回执", kb["content"]); self.assertNotIn('"content":', kb["content"])
        with open(os.path.join(self.core._path_of(ids[0]), "扩展", "MCP来源.json"), encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual((meta["origin"], meta["agent_id"], meta["task_id"]), ("agent_hub", "regression_echo_agent", tid))
        self.assertIn("任务回执", kb["content"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
