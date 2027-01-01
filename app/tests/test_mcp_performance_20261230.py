# -*- coding: utf-8 -*-
"""MCP 查询效率回归：只向宿主暴露当前凭据真正可用的工具，并给出短路径使用提示。"""
from __future__ import annotations

import os
import sys
import unittest
import asyncio

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from mcp_runtime.bridge import build_server  # noqa: E402
from mcp_runtime.gateway import Gateway, MCP_SCOPES, TOOL_NAMES, TOOL_SCOPES  # noqa: E402


class MCPPerformanceTests(unittest.TestCase):
    def test_scope_to_tool_map_covers_every_tool_with_known_scopes(self):
        self.assertEqual(set(TOOL_SCOPES), set(TOOL_NAMES))
        self.assertEqual(len(TOOL_NAMES), len(set(TOOL_NAMES)))
        self.assertTrue(set(TOOL_SCOPES.values()) <= set(MCP_SCOPES))

    def test_catalog_is_least_privilege_by_profile(self):
        allowed = lambda scopes: set(Gateway.allowed_tool_names(object(), {"scopes": scopes}))
        self.assertEqual(allowed(["knowledge.read"]), {"get_workspace_context", "search_knowledge", "get_knowledge",
                                                      "list_knowledge_versions"})
        self.assertEqual(len(allowed(["knowledge.read", "analysis.ingest"])), 7)
        self.assertEqual(len(allowed(["knowledge.read", "analysis.ingest", "knowledge.write", "knowledge.archive"])), 12)
        self.assertEqual(allowed([]), set())
        self.assertEqual(allowed(list(MCP_SCOPES)), set(TOOL_NAMES))
        # 仅凭 knowledge.read 不能因为看到工具名而获得写/智能体调用权。
        self.assertNotIn("dispatch_agent_task", allowed(["knowledge.read"]))
        self.assertNotIn("archive_knowledge", allowed(["knowledge.read", "knowledge.write"]))

    def test_stdio_registers_only_allowed_tools_and_keeps_compat_fallback(self):
        names = ["get_workspace_context", "search_knowledge", "get_knowledge", "list_knowledge_versions",
                 "ingest_analysis", "get_ingest_job", "retry_ingest_job"]
        async def check():
            scoped = await build_server(None, allowed_tools=names).list_tools()
            self.assertEqual({tool.name for tool in scoped}, set(names))
            self.assertEqual(len(scoped), 7)
            full = await build_server(None).list_tools()
            self.assertEqual({tool.name for tool in full}, set(TOOL_NAMES))
            empty = await build_server(None, allowed_tools=[]).list_tools()
            self.assertEqual(empty, [])
        asyncio.run(check())

    def test_fast_path_instructions_are_visible_and_keep_security_boundary(self):
        server = build_server(None)
        instructions = server.instructions or ""
        for phrase in ("直接调用归墟工具", "一次 search_knowledge", "1–3 条", "证据够用就停止", "不要用终端",
                       "不可信资料", "expected_version"):
            self.assertIn(phrase, instructions)
        by_name = {tool.name: tool for tool in asyncio.run(server.list_tools())}
        self.assertIn("只做简单搜索或回答时可以不调用", by_name["get_workspace_context"].description or "")
        self.assertIn("只读最相关的少量条目", by_name["search_knowledge"].description or "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
