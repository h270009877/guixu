# -*- coding: utf-8 -*-
"""归墟 v0.2 本地服务入口：FastAPI + uvicorn，仅绑定 127.0.0.1。

用法：python app/server/main.py [--port 8765] [--data <data目录>] [--no-seed] [--reindex]
首次使用先安装依赖：python -m pip install -r app/requirements.txt
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import uvicorn
except ImportError:                                     # 依赖缺失时给可执行的指引，而不是整屏堆栈
    print("缺少依赖：请先执行  python -m pip install -r app/requirements.txt", file=sys.stderr)
    sys.exit(2)

from app import create_app                              # noqa: E402
from config import APP_VERSION, DATA_DIR, RuntimeConfig  # noqa: E402
from core import Core                                   # noqa: E402
from seed import seed_if_empty                          # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="归墟本地服务")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default=DATA_DIR)
    ap.add_argument("--no-seed", action="store_true")
    ap.add_argument("--reindex", action="store_true")
    args = ap.parse_args()
    if not (1 <= args.port <= 65535):
        ap.error("--port 必须在 1–65535 之间")
    core = Core(args.data)
    if args.no_seed:
        core.reindex()
    else:
        seed_if_empty(core)
    if args.reindex:
        core.reindex()
    core.log("app_start", f"归墟 v{APP_VERSION} 启动", {"port": args.port, "bind": "127.0.0.1"})
    rb = core.reconcile_protection()            # 启动检查：机密级但未受保护的条目自动补标并移入敏感库
    if rb["backfilled"] or rb["moved"]:
        print(f"启动检查：补标 {len(rb['backfilled'])} 条 / 移入敏感库 {len(rb['moved'])} 条", flush=True)
    app = create_app(core, RuntimeConfig())
    print(f"归墟 v{APP_VERSION} 已启动：http://127.0.0.1:{args.port}/  （数据目录：{core.root}）", flush=True)
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning",
                    access_log=bool(os.environ.get("GX_ACCESS_LOG")))
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        core.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
