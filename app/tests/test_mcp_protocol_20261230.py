# -*- coding: utf-8 -*-
"""归墟 MCP 真实协议回归：官方 SDK stdio、私有 HTTP、OAuth 2.1 + PKCE、Streamable HTTP。

只在 OS 临时目录启动孤立服务并使用随机 loopback 端口；不读取/改写项目 data，
不连接外部网络、不调用付费模型。需要已安装 requirements.txt 中的 mcp==2.4.1。

运行：app/.venv/Scripts/python -B app/tests/test_mcp_protocol_20261230.py
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from mcp_runtime.gateway import MCP_SCOPES, TOOL_NAMES, TOOL_SCOPES  # noqa: E402
from mcp_runtime.store import OpsStore  # noqa: E402

ALL_SCOPES = list(MCP_SCOPES)
READ_COLLECT_SCOPES = {"knowledge.read", "analysis.ingest"}
READ_COLLECT_TOOLS = {name for name in TOOL_NAMES if TOOL_SCOPES[name] in READ_COLLECT_SCOPES}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MCPProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="guixu-mcp-protocol-")
        cls.data = os.path.join(cls.tmp, "data")
        os.makedirs(cls.data, exist_ok=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.base = "http://127.0.0.1:%d" % cls.port

        core = Core(cls.data)
        try:
            cls.lib_a = core.create_library("MCP协议测试库A", "隔离协议回归")["library_id"]
            cls.lib_b = core.create_library("MCP协议测试库B", "隔离协议回归")["library_id"]
            core.update_settings({"outbound_enabled": True})  # 仅临时测试数据开启，用于本地回环智能体
            cls.item_b = core.create_item(cls.lib_b, "库B专属机密研究", "仅B库可读的蓝色蜻蜓秘密。", category="测试", topic="隔离")["id"]
        finally:
            core.close()
        store = OpsStore(cls.data)
        try:
            cls.admin = store.bootstrap_admin_token()
            assert cls.admin and cls.admin.startswith("gxa_")
        finally:
            store.close()

        evidence = os.environ.get("GUIXU_MCP_TEST_EVIDENCE") or cls.tmp
        os.makedirs(evidence, exist_ok=True)
        cls.log_path = os.path.join(evidence, "protocol-server-%d.log" % cls.port)
        cls.log = open(cls.log_path, "w", encoding="utf-8")
        env = os.environ.copy()
        env.update({"GUIXU_MCP_REMOTE_URL": cls.base, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"})
        cls.proc = subprocess.Popen(
            [sys.executable, "-B", os.path.join(SERVER, "main.py"), "--port", str(cls.port), "--data", cls.data, "--no-seed"],
            cwd=APP, env=env, stdout=cls.log, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 35
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                raise RuntimeError("隔离 MCP 服务启动失败，退出码 %s；日志 %s" % (cls.proc.returncode, cls.log_path))
            try:
                status, _, raw = cls._http("/api/v1/mcp/status")
                if status == 200 and json.loads(raw).get("ok"):
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("隔离 MCP 服务 35 秒内未就绪；日志 " + cls.log_path)

        cls.profiles = {}
        cls.tokens = {}
        cls._create_profile("writer", ALL_SCOPES, [cls.lib_a])
        cls._create_profile("reader", ["knowledge.read"], [cls.lib_a])
        cls._create_profile("limited", ["knowledge.read", "analysis.ingest"], [cls.lib_a])
        cls._create_profile("reader_b", ["knowledge.read"], [cls.lib_b])

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        log = getattr(cls, "log", None)
        if log is not None:
            log.close()
        shutil.rmtree(getattr(cls, "tmp", ""), ignore_errors=True)

    @classmethod
    def _http(cls, path, body=None, headers=None, form=False, redirect=True):
        headers = dict(headers or {})
        data = None
        if form and body is not None:
            data = urllib.parse.urlencode(body).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(cls.base + path, data=data, headers=headers, method="POST" if data is not None else "GET")
        opener = urllib.request.build_opener() if redirect else urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    @classmethod
    def _admin_headers(cls):
        return {"X-MCP-Admin": cls.admin}

    @classmethod
    def _create_profile(cls, key, scopes, libs):
        payload = {"name": "协议测试-" + key, "scopes": scopes, "library_ids": libs, "default_library_id": libs[0]}
        status, _, raw = cls._http("/api/v1/mcp/admin/profiles", payload, cls._admin_headers())
        assert status == 200, (status, raw.decode("utf-8", "replace"))
        data = json.loads(raw)["data"]
        cls.tokens[key] = data["token"]
        cls.profiles[key] = data["profile"]

    @classmethod
    def _http_tool(cls, token, name, arguments=None):
        status, _, raw = cls._http("/api/v1/mcp/tools/" + name, arguments or {}, {"Authorization": "Bearer " + token})
        try:
            return status, json.loads(raw)
        except Exception:
            return status, raw.decode("utf-8", "replace")

    @classmethod
    def _server_tail(cls):
        try:
            cls.log.flush()
            with open(cls.log_path, "r", encoding="utf-8", errors="replace") as handle:
                return "\n".join(handle.read().splitlines()[-20:])
        except OSError:
            return ""

    @staticmethod
    def _text(result):
        if getattr(result, "structured_content", None):
            try:
                return json.dumps(result.structured_content, ensure_ascii=False)
            except Exception:
                pass
        return "\n".join(getattr(part, "text", "") for part in (getattr(result, "content", None) or [])).strip()

    @classmethod
    def _payload(cls, result):
        if getattr(result, "is_error", False):
            raise AssertionError("MCP 工具返回错误：%s" % cls._text(result))
        structured = getattr(result, "structured_content", None)
        if isinstance(structured, dict) and set(structured) == {"result"}:
            structured = structured["result"]
        if isinstance(structured, dict):
            return structured
        text = cls._text(result)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AssertionError("无法解析工具返回：%s；原文=%r" % (exc, text[:500]))

    @classmethod
    def _assert_tool_error(cls, result, *needles):
        text = cls._text(result)
        if not getattr(result, "is_error", False):
            raise AssertionError("预期工具错误，但调用成功：%s" % text[:500])
        for needle in needles:
            if needle not in text:
                raise AssertionError("错误中缺少 %r：%r" % (needle, text[:800]))
        return text

    @staticmethod
    def _stdio_params(token):
        from mcp.client.stdio import StdioServerParameters
        env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
               "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
               "GUIXU_MCP_TOKEN": token}
        return StdioServerParameters(
            command=sys.executable,
            args=["-B", os.path.join(SERVER, "mcp_runtime", "bridge.py"), "--url", MCPProtocolTests.base],
            env=env, cwd=APP,
        )

    @classmethod
    def _stdio_session(cls, token):
        from contextlib import asynccontextmanager
        from mcp.client.stdio import stdio_client
        from mcp.client.session import ClientSession

        @asynccontextmanager
        async def opening():
            async with stdio_client(cls._stdio_params(token)) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
        return opening()

    def test_01_official_stdio_full_read_write_ingest_and_agent_loop(self):
        async def scenario():
            writer = self.tokens["writer"]
            async with self._stdio_session(writer) as session:
                listed = await session.list_tools()
                names = {tool.name for tool in listed.tools}
                self.assertEqual(len(names), 17)
                self.assertEqual(names, set(TOOL_NAMES))
                self.assertIn("retry_ingest_job", names)

                ctx = self._payload(await session.call_tool("get_workspace_context", {}))
                self.assertTrue(ctx["ok"])
                ctx_text = json.dumps(ctx, ensure_ascii=False)
                self.assertIn(self.lib_a, ctx_text)
                self.assertNotIn("API_KEY", ctx_text.upper())

                # P1：分析自动入库、原文不改、标签为待核验、幂等重放与冲突。
                ingest_args = {"idempotency_key": "proto-ingest-0001", "library_id": self.lib_a,
                               "title": "协议测试-分析收集", "content": "## 外部证据\n\n蓝色蜻蜓协议证据七十三。",
                               "source": {"model": "offline-protocol-test"}}
                first = self._payload(await session.call_tool("ingest_analysis", ingest_args))
                self.assertEqual(first["data"]["status"], "ingested")
                self.assertEqual(len(first["data"]["item_ids"]), 1)
                ingest_id = first["data"]["item_ids"][0]
                replay = self._payload(await session.call_tool("ingest_analysis", ingest_args))
                self.assertTrue(replay["meta"].get("duplicate"))
                self.assertEqual(replay["data"]["job_id"], first["data"]["job_id"])
                conflict = await session.call_tool("ingest_analysis", dict(ingest_args, content="同键不同内容，必须拒绝。"))
                self._assert_tool_error(conflict, "idempotency_conflict")
                search = self._payload(await session.call_tool("search_knowledge", {"q": "协议证据七十三"}))
                self.assertIn(ingest_id, [hit["id"] for hit in search["data"]["hits"]])
                got_ingest = self._payload(await session.call_tool("get_knowledge", {"item_id": ingest_id}))
                self.assertEqual(got_ingest["data"]["security_level"], "internal")
                self.assertIn("待核验", got_ingest["data"]["tags"])
                ingest_job = self._payload(await session.call_tool("get_ingest_job", {"job_id": first["data"]["job_id"]}))
                self.assertEqual(ingest_job["data"]["status"], "ingested")
                self._assert_tool_error(await session.call_tool("retry_ingest_job", {"job_id": first["data"]["job_id"]}), "job_not_retryable")
                self._assert_tool_error(await session.call_tool("get_knowledge", {"item_id": "../settings"}), "invalid_argument")

                # P2：创建、同键重放、追加、按标题替换、版本冲突、软归档、隐藏、版本列表、恢复。
                create_args = {"idempotency_key": "proto-create-0001", "library_id": self.lib_a, "title": "协议测试条目",
                               "topic": "协议", "content": "# 初稿\n\n## 方法\n\n原始方法甲。\n\n## 保留\n\n保留信息乙。\n"}
                created = self._payload(await session.call_tool("create_knowledge", create_args))
                item = created["data"]["id"]
                self.assertEqual((created["data"]["version"], created["data"]["created"]), (1, True))
                created_again = self._payload(await session.call_tool("create_knowledge", create_args))
                self.assertTrue(created_again["meta"].get("duplicate"))
                self.assertEqual(created_again["data"]["id"], item)
                updated = self._payload(await session.call_tool("update_knowledge", {
                    "item_id": item, "expected_version": 1, "mode": "append", "heading": "补充",
                    "content": "追加丙，用于版本与检索验证。", "idempotency_key": "proto-update-0001"}))
                self.assertEqual(updated["data"]["version"], 2)
                stale = await session.call_tool("update_knowledge", {
                    "item_id": item, "expected_version": 1, "mode": "append", "heading": "过期写入",
                    "content": "绝对不能写入。", "idempotency_key": "proto-update-0002"})
                self._assert_tool_error(stale, "version_conflict")
                section = self._payload(await session.call_tool("update_knowledge", {
                    "item_id": item, "expected_version": 2, "mode": "replace_section", "heading": "方法",
                    "content": "方法改为分段控温丁。", "idempotency_key": "proto-update-0003"}))
                self.assertEqual(section["data"]["version"], 3)
                live = self._payload(await session.call_tool("get_knowledge", {"item_id": item, "max_chars": 3000}))
                body = live["data"]["content"]
                self.assertIn("方法改为分段控温丁", body)
                self.assertIn("保留信息乙", body)
                self.assertIn("追加丙", body)
                self.assertNotIn("原始方法甲", body)
                versions_before = self._payload(await session.call_tool("list_knowledge_versions", {"item_id": item}))
                self.assertEqual(versions_before["data"]["current_version"], 3)
                archived = self._payload(await session.call_tool("archive_knowledge", {
                    "item_id": item, "expected_version": 3, "reason": "协议测试软归档", "idempotency_key": "proto-archive-0001"}))
                self.assertEqual((archived["data"]["version"], archived["data"]["archived"]), (4, True))
                self.assertTrue(os.path.isdir(os.path.join(self.data, "知识库")))  # 临时 data 确已被服务使用
                self._assert_tool_error(await session.call_tool("get_knowledge", {"item_id": item}), "knowledge_not_found")
                hidden = self._payload(await session.call_tool("search_knowledge", {"q": "分段控温丁"}))
                self.assertNotIn(item, [hit["id"] for hit in hidden["data"]["hits"]])
                self._assert_tool_error(await session.call_tool("update_knowledge", {
                    "item_id": item, "expected_version": 4, "mode": "append", "content": "归档后禁止写。",
                    "idempotency_key": "proto-update-0004"}), "item_archived")
                restored = self._payload(await session.call_tool("restore_knowledge", {
                    "item_id": item, "expected_version": 4, "idempotency_key": "proto-restore-0001"}))
                self.assertEqual((restored["data"]["version"], restored["data"]["archived"]), (5, False))
                visible = self._payload(await session.call_tool("search_knowledge", {"q": "分段控温丁"}))
                self.assertIn(item, [hit["id"] for hit in visible["data"]["hits"]])
                listing = self._payload(await session.call_tool("get_knowledge", {"item_id": item, "max_chars": 120}))
                self.assertIn("content", listing["data"])

            # 只读令牌不能借协议层越权写入；未授权库的内容既搜不到也读不到。
            async with self._stdio_session(self.tokens["reader"]) as reader:
                reader_tools = await reader.list_tools()
                self.assertNotIn("create_knowledge", {t.name for t in reader_tools.tools})
                denied = await reader.call_tool("create_knowledge", {
                    "idempotency_key": "proto-denied-0001", "title": "越权条目", "content": "不应落库", "topic": "协议"})
                # 写工具不再暴露给只读令牌，直接猜测调用也只会得到未注册错误；底层 HTTP 仍是 forbidden。
                self._assert_tool_error(denied, "Unknown tool")
                invisible = self._payload(await reader.call_tool("search_knowledge", {"q": "蓝色蜻蜓秘密"}))
                self.assertNotIn(self.item_b, [hit["id"] for hit in invisible["data"]["hits"]])
                self._assert_tool_error(await reader.call_tool("get_knowledge", {"item_id": self.item_b}), "knowledge_not_found")
                self._assert_tool_error(await reader.call_tool("search_knowledge", {"q": "秘密", "library_id": self.lib_b}), "library_not_allowed")

            # 另一个用户只能看到自己的库；管理员令牌散列/凭据不在输出中。
            async with self._stdio_session(self.tokens["reader_b"]) as session_b:
                only_b = self._payload(await session_b.call_tool("search_knowledge", {"q": "蓝色蜻蜓秘密"}))
                self.assertIn(self.item_b, [hit["id"] for hit in only_b["data"]["hits"]])
                other_view = self._payload(await session_b.call_tool("search_knowledge", {"q": "分段控温丁"}))
                self.assertNotIn(item, [hit["id"] for hit in other_view["data"]["hits"]])

            # P3：管理员本机登记回声智能体 -> 模型可调用工具派发 -> 后台官方 SDK Worker -> 验证并自动入库。
            agent = {"agent_id": "protocol_echo_agent", "display_name": "协议回归回声智能体", "enabled": True, "transport": "stdio",
                     "command": sys.executable, "args": ["-B", os.path.join(APP, "mcp_examples", "echo_agent.py")], "cwd": APP,
                     "timeout_seconds": 30, "max_retries": 0, "task_types": ["review"], "allowed_tools": ["echo"],
                     "result_library_id": self.lib_a}
            status, _, raw = self._http("/api/v1/mcp/admin/agents", agent, self._admin_headers())
            self.assertEqual(status, 200, raw.decode("utf-8", "replace"))
            async with self._stdio_session(writer) as session:
                agents = self._payload(await session.call_tool("list_agents", {}))
                self.assertIn("protocol_echo_agent", json.dumps(agents, ensure_ascii=False))
                self.assertNotIn("echo_agent.py", json.dumps(agents, ensure_ascii=False))
                dispatch = self._payload(await session.call_tool("dispatch_agent_task", {
                    "idempotency_key": "proto-agent-0001", "agent_id": "protocol_echo_agent", "task_type": "review",
                    "objective": "协议闭环目标：核验回执", "parameters": {}}))
                task_id = dispatch["data"]["task_id"]
                self.assertEqual(dispatch["data"]["status"], "queued")
                replay = self._payload(await session.call_tool("dispatch_agent_task", {
                    "idempotency_key": "proto-agent-0001", "agent_id": "protocol_echo_agent", "task_type": "review",
                    "objective": "协议闭环目标：核验回执", "parameters": {}}))
                self.assertTrue(replay["meta"].get("duplicate"))
                deadline = time.time() + 25
                task = None
                while time.time() < deadline:
                    task = self._payload(await session.call_tool("get_agent_task", {"task_id": task_id}))["data"]
                    if task["status"] in ("ingested", "failed", "rejected", "ingest_failed", "outcome_unknown", "timed_out"):
                        break
                    await asyncio.sleep(0.2)
                self.assertIsNotNone(task)
                self.assertEqual(task["status"], "ingested", task)
                self.assertEqual(len(task["result_item_ids"]), 1)
                result_id = task["result_item_ids"][0]
                result_item = self._payload(await session.call_tool("get_knowledge", {"item_id": result_id, "max_chars": 3000}))["data"]
                self.assertEqual(result_item["title"], "【智能体】任务回执")
                self.assertEqual(result_item["category"], "智能体产出")
                self.assertIn("待核验", result_item["tags"])
                self.assertIn("协议闭环目标：核验回执", result_item["content"])
                self.assertNotIn('"content":', result_item["content"])
                tasks = self._payload(await session.call_tool("list_agent_tasks", {"limit": 20}))
                self.assertTrue(any(row["task_id"] == task_id for row in tasks["data"]["tasks"]))

        try:
            asyncio.run(scenario())
        except BaseException:
            sys.stderr.write("\n--- 隔离服务日志尾部 ---\n" + self._server_tail() + "\n")
            raise

    def test_02_private_http_admin_boundary_and_no_secret_projection(self):
        status, _, raw = self._http("/api/v1/mcp/status")
        self.assertEqual(status, 200)
        status_data = json.loads(raw)
        self.assertTrue(status_data["ok"])
        self.assertIn("get_workspace_context", status_data["data"]["tools"])

        # 管理端必须由本机管理员凭据保护；错误/缺失均拒绝。
        status, _, _ = self._http("/api/v1/mcp/admin/profiles", None, {})
        self.assertEqual(status, 401)
        status, _, _ = self._http("/api/v1/mcp/admin/profiles", None, {"X-MCP-Admin": "wrong-admin-token"})
        self.assertEqual(status, 401)
        status, _, raw = self._http("/api/v1/mcp/admin/profiles", None, self._admin_headers())
        self.assertEqual(status, 200)
        listing_text = raw.decode("utf-8")
        self.assertNotIn("token_hash", listing_text)
        for secret in self.tokens.values():
            self.assertNotIn(secret, listing_text)
        self.assertNotIn(self.admin, listing_text)

        # MCP 私有 HTTP 只认独立 MCP token，管理员令牌不是 MCP token。
        status, _ = self._http_tool("wrong-token", "get_workspace_context")
        self.assertEqual(status, 401)
        status, _ = self._http_tool(self.admin, "get_workspace_context")
        self.assertEqual(status, 401)
        status, payload = self._http_tool(self.tokens["reader"], "get_workspace_context")
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"])
        status, payload = self._http_tool(self.tokens["reader"], "create_knowledge",
                                          {"idempotency_key": "http-denied-0001", "title": "越权", "content": "不允许", "topic": "协议"})
        self.assertEqual(status, 403, payload)
        self.assertEqual(payload["error"]["code"], "forbidden")
        status, payload = self._http_tool(self.tokens["reader"], "not_a_real_tool", {})
        self.assertEqual(status, 404, payload)

    def test_03_oauth_pkce_refresh_scope_and_revocation_over_streamable_http(self):
        # 独立客户端注册与授权码流程。授权请求携带本机 owner 凭据，等价于已登录管理员确认同意。
        status, _, raw = self._http("/oauth/clients", {"client_name": "protocol-pkce-client", "redirect_uris": ["http://127.0.0.1:19999/cb"]}, self._admin_headers())
        self.assertEqual(status, 201, raw.decode("utf-8", "replace"))
        client_id = json.loads(raw)["client_id"]
        redirect = "http://127.0.0.1:19999/cb"
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")

        def authorize(scope="knowledge.read analysis.ingest"):
            query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect,
                     "profile_id": self.profiles["limited"]["id"], "scope": scope, "state": secrets.token_urlsafe(8),
                     "code_challenge": challenge, "code_challenge_method": "S256", "resource": self.base + "/mcp"}
            status_, headers_, raw_ = self._http("/oauth/authorize?" + urllib.parse.urlencode(query), None, self._admin_headers(), redirect=False)
            return status_, headers_, raw_

        # 未确认的管理员授权不得直接发码；错误 PKCE 不得换到 token。
        status, denied_headers, denied_body = self._http("/oauth/authorize?" + urllib.parse.urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "profile_id": self.profiles["limited"]["id"], "scope": "knowledge.read", "state": "s", "code_challenge": challenge, "code_challenge_method": "S256", "resource": self.base + "/mcp"}), None, {}, redirect=False)
        self.assertEqual(status, 200)
        self.assertNotIn("code=", denied_headers.get("location", ""))
        self.assertNotIn("location", {key.lower() for key in denied_headers})
        self.assertIn(b"admin_token", denied_body)
        status, headers, raw = authorize()
        self.assertEqual(status, 302, raw.decode("utf-8", "replace"))
        code = urllib.parse.parse_qs(urllib.parse.urlparse(headers["location"]).query)["code"][0]
        status, _, raw = self._http("/oauth/token", {"grant_type": "authorization_code", "client_id": client_id, "code": code, "redirect_uri": redirect, "code_verifier": verifier + "x"}, form=True)
        self.assertIn(status, (400, 401), raw)
        status, _, raw = self._http("/oauth/token", {"grant_type": "authorization_code", "client_id": client_id, "code": code, "redirect_uri": redirect, "code_verifier": verifier}, form=True)
        self.assertEqual(status, 200, raw.decode("utf-8", "replace"))
        first = json.loads(raw)
        access, refresh = first["access_token"], first["refresh_token"]
        status, _, _ = self._http("/oauth/token", {"grant_type": "authorization_code", "client_id": client_id, "code": code, "redirect_uri": redirect, "code_verifier": verifier}, form=True)
        self.assertEqual(status, 400)  # 授权码一次性，重放失败
        status, _, raw = self._http("/oauth/token", {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh}, form=True)
        self.assertEqual(status, 200, raw.decode("utf-8", "replace"))
        second = json.loads(raw)
        refreshed_access = second["access_token"]
        status, _, _ = self._http("/oauth/token", {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh}, form=True)
        self.assertEqual(status, 400)  # 刷新令牌轮换，旧值不可重放

        # 未认证的 Streamable HTTP 请求应被拒绝；持有 access token 才能初始化。
        status, _, _ = self._http("/mcp/", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2026-07-28", "capabilities": {}, "clientInfo": {"name": "no-auth", "version": "1"}}}, {"Accept": "application/json, text/event-stream"})
        self.assertIn(status, (401, 403))
        status, _, _ = self._http("/mcp/", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2026-07-28", "capabilities": {}, "clientInfo": {"name": "bad-token", "version": "1"}}}, {"Authorization": "Bearer " + "x" * 40, "Accept": "application/json, text/event-stream"})
        self.assertIn(status, (401, 403))

        async def remote_scenario():
            from mcp.client.streamable_http import streamable_http_client, create_mcp_http_client
            async with create_mcp_http_client(headers={"Authorization": "Bearer " + access}) as hc:
                async with streamable_http_client(self.base + "/mcp", http_client=hc) as streams:
                    from mcp.client.session import ClientSession
                    async with ClientSession(streams[0], streams[1]) as session:
                        info = await session.initialize()
                        self.assertIsNotNone(info.server_info)
                        tools = await session.list_tools()
                        # 共享远程端点按请求令牌鉴权，目录保持稳定；实际越权写入仍由服务端拒绝。
                        self.assertEqual({t.name for t in tools.tools}, set(TOOL_NAMES))
                        found = self._payload(await session.call_tool("search_knowledge", {"q": "协议证据七十三"}))
                        self.assertTrue(any("协议测试-分析收集" == hit["title"] for hit in found["data"]["hits"]))
                        # 令牌只含 knowledge.read + analysis.ingest：读取和新建收集允许，通用写入必须拒绝。
                        new_ingest = self._payload(await session.call_tool("ingest_analysis", {
                            "idempotency_key": "remote-ingest-0001", "library_id": self.lib_a,
                            "title": "远程 OAuth 收集测试", "content": "远程受控分析收集唯一证据蓝鲸九十一。"}))
                        self.assertEqual(new_ingest["data"]["status"], "ingested")
                        denied = await session.call_tool("create_knowledge", {
                            "idempotency_key": "remote-denied-0001", "library_id": self.lib_a, "title": "远程越权", "content": "不允许", "topic": "协议"})
                        self._assert_tool_error(denied, "forbidden")
                        cross = await session.call_tool("get_knowledge", {"item_id": self.item_b})
                        self._assert_tool_error(cross, "knowledge_not_found")

            # 刷新得到的 access token 同样可读；撤销 profile 后新会话与刷新令牌都必须失效。
            async with create_mcp_http_client(headers={"Authorization": "Bearer " + refreshed_access}) as hc:
                async with streamable_http_client(self.base + "/mcp", http_client=hc) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        await session.initialize()
                        ok = self._payload(await session.call_tool("get_workspace_context", {}))
                        self.assertTrue(ok["ok"])

        try:
            asyncio.run(remote_scenario())
        except BaseException:
            sys.stderr.write("\n--- 隔离服务日志尾部 ---\n" + self._server_tail() + "\n")
            raise
        status, _, raw = self._http("/api/v1/mcp/admin/profiles/%s/revoke" % self.profiles["limited"]["id"], {}, self._admin_headers())
        self.assertEqual(status, 200, raw)
        status, _, _ = self._http("/mcp/", {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2026-07-28", "capabilities": {}, "clientInfo": {"name": "revoked", "version": "1"}}}, {"Authorization": "Bearer " + refreshed_access, "Accept": "application/json, text/event-stream"})
        self.assertIn(status, (401, 403))
        status, _, _ = self._http("/oauth/token", {"grant_type": "refresh_token", "client_id": client_id, "refresh_token": second["refresh_token"]}, form=True)
        self.assertIn(status, (400, 401))

    def test_04_capability_catalog_is_authenticated_and_profile_scoped(self):
        # test_03 会按业务撤销 limited；这里另建独立 Profile，保证用例可单独/按任意顺序运行。
        self._create_profile("limited_caps", ["knowledge.read", "analysis.ingest"], [self.lib_a])
        limited_token = self.tokens["limited_caps"]
        status, _, raw = self._http("/api/v1/mcp/capabilities", headers={"Authorization": "Bearer " + limited_token})
        self.assertEqual(status, 200, raw)
        payload = json.loads(raw)["data"]
        self.assertEqual(set(payload["allowed_tools"]), READ_COLLECT_TOOLS)
        self.assertEqual(payload["count"], 7)
        self.assertEqual(len(payload["allowed_tools"]), len(set(payload["allowed_tools"])))
        self.assertNotIn(limited_token, raw.decode("utf-8"))
        status, _, raw = self._http("/api/v1/mcp/capabilities", headers={"Authorization": "Bearer " + self.tokens["writer"]})
        self.assertEqual(status, 200, raw)
        self.assertEqual(set(json.loads(raw)["data"]["allowed_tools"]), set(TOOL_NAMES))
        status, _, raw = self._http("/api/v1/mcp/capabilities", headers={"Authorization": "Bearer " + self.tokens["reader"]})
        self.assertEqual(status, 200, raw)
        self.assertEqual(set(json.loads(raw)["data"]["allowed_tools"]), {"get_workspace_context", "search_knowledge", "get_knowledge", "list_knowledge_versions"})
        for headers in ({}, {"Authorization": "Bearer " + "x" * 30}):
            status, _, raw = self._http("/api/v1/mcp/capabilities", headers=headers)
            self.assertEqual(status, 401)
            self.assertNotIn("allowed_tools", json.loads(raw).get("data") or {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
