# -*- coding: utf-8 -*-
"""最小受限智能体示例：stdio MCP Server，只提供一个确定、无外网的 echo 工具。"""
from mcp.server.mcpserver import MCPServer

server = MCPServer("guixu-echo-agent", version="1.0.0")


@server.tool()
def echo(objective: str, inputs: list | None = None, parameters: dict | None = None,
         task_id: str = "", trace_id: str = "") -> dict:
    """返回本次任务的目标与收到证据条数，用于验证 Agent Hub。"""
    items = inputs or []
    summary = f"任务 {task_id or '(未命名)'} 已收到：{objective}"
    return {"content": f"## 任务回执\n\n{summary}\n\n收到 {len(items)} 条知识证据。", "title": "任务回执"}


if __name__ == "__main__":
    server.run(transport="stdio")
