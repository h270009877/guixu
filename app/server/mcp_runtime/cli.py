# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""本机 MCP 管理 CLI。只操作本机 ops 账本；不打印 token 哈希。"""
from __future__ import annotations

import argparse
import json
import os
import sys

from config import DATA_DIR
from .store import OpsStore


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m mcp_runtime.cli", description="归墟 MCP 本机管理")
    p.add_argument("--data", default=DATA_DIR,
                   help="归墟数据根目录（默认项目 data）")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("admin-token", help="首次初始化并显示管理员令牌（只显示一次）")
    sub.add_parser("status", help="查看本机 MCP 配置/任务数量，不显示密钥")
    opts = p.parse_args(argv)
    store = OpsStore(opts.data)
    try:
        if opts.cmd == "admin-token":
            token = store.bootstrap_admin_token()
            if token is None:
                print("管理员令牌已经初始化；为安全起见不再显示。请使用已保存的令牌。", file=sys.stderr)
                return 1
            print("仅显示一次的本机 MCP 管理员令牌（妥善保存，勿发给 AI 或提交 Git）：")
            print(token)
            print("使用方式：HTTP 头 X-MCP-Admin: <token> 调用 /api/v1/mcp/admin/*；不要配置到 MCP 宿主中。", file=sys.stderr)
            return 0
        counts = {t: store.one("SELECT COUNT(*) AS n FROM " + t)["n"] for t in ("profiles", "agents", "agent_tasks", "intake_jobs", "audit")}
        print(json.dumps({"data_root": os.path.abspath(opts.data), "counts": counts}, ensure_ascii=False))
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
