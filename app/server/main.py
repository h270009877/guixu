# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.2 本地服务入口：FastAPI + uvicorn，仅绑定 127.0.0.1。

用法：python app/server/main.py [--port 8765] [--data <data目录>] [--no-seed] [--reindex]
首次使用先安装依赖：python -m pip install -r app/requirements.txt
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _console_log_target():
    """无控制台启动时，控制台日志写到哪里：<数据目录>/日志/服务控制台.log（GX_CONSOLE_LOG 可覆盖）。"""
    env_path = (os.environ.get("GX_CONSOLE_LOG") or "").strip()
    if env_path:
        return env_path
    data_dir = ""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--data" and i + 1 < len(argv):
            data_dir = argv[i + 1]
        elif a.startswith("--data="):
            data_dir = a.split("=", 1)[1]
    if not data_dir:
        data_dir = os.path.join(os.path.dirname(os.path.dirname(HERE)), "data")
    return os.path.join(data_dir, "日志", "服务控制台.log")


def _ensure_stdio():
    """无控制台启动（pythonw / 任务计划隐藏运行）时 sys.stdout、sys.stderr 都是 None：

    - print(...) 会直接报错，启动日志也全都看不到；
    - 这里把它们重定向到 <数据目录>/日志/服务控制台.log（超过 2 MB 自动滚动为 .1），
      这样任务计划里也能隐藏黑窗，同时保留完整的启动/请求日志可排查。
    """
    if sys.stdout is not None and sys.stderr is not None:
        return None
    path = _console_log_target()
    f = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            if os.path.getsize(path) > 2 * 1024 * 1024:
                os.replace(path, path + ".1")
        except OSError:
            pass
        f = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
        f.write("\n===== %s 服务启动（无控制台模式：窗口已隐藏，输出写在本文件）=====\n"
                % time.strftime("%Y-%m-%d %H:%M:%S"))
        f.flush()
    except OSError:
        f = None
    if f is None:
        try:
            f = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            return None
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f
    return f


# 必须在任何 print / 导入日志之前执行（pythonw 下 sys.stdout 为 None，提前接管）
_STDIO_FILE = _ensure_stdio()

try:
    import uvicorn
except ImportError:                                     # 依赖缺失：先尝试按历史经验自动补装，失败再给可执行指引
    _srv = os.path.dirname(os.path.abspath(__file__))
    if _srv not in sys.path:
        sys.path.insert(0, _srv)
    try:
        from services import fault_heal as _FH
        _dep = _FH.ensure_dependencies(None, auto_install=True)
    except Exception:
        _dep = {"ok": False, "record_id": ""}
    if _dep.get("ok"):
        print("已自动安装缺失依赖，正在重新启动…", file=sys.stderr, flush=True)
        try:
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception:
            pass
    print("缺少依赖：请先执行  python -m pip install -r app/requirements.txt", file=sys.stderr)
    if _dep.get("record_id"):
        print("故障已记录：" + _dep["record_id"], file=sys.stderr)
    sys.exit(2)

from app import create_app                              # noqa: E402
from config import APP_VERSION, DATA_DIR, RuntimeConfig  # noqa: E402
from core import Core                                   # noqa: E402
from routers.mind import attach_mind                    # noqa: E402
from seed import seed_if_empty                          # noqa: E402
from services import fault_heal as FH                   # noqa: E402
from services.scheduler import attach_scheduler        # noqa: E402
from services.automation import attach_automation     # noqa: E402
from services import watchdog as WD                     # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="归墟本地服务")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default=DATA_DIR)
    ap.add_argument("--no-seed", action="store_true")
    ap.add_argument("--reindex", action="store_true")
    args = ap.parse_args()
    if not (1 <= args.port <= 65535):
        ap.error("--port 必须在 1–65535 之间")
    pf = FH.heal_startup(args.port)                    # 启动前自检 + 按历史故障记录自愈（端口/依赖）
    if pf["code"] == 10:
        print(pf["message"], flush=True)
        return 0
    if pf["code"] == 1:
        print(pf["message"], file=sys.stderr, flush=True)
        return 1
    if pf["code"] == 11:
        print(pf["message"], flush=True)
    core = Core(args.data)
    WD.install_failure_hooks(core)                      # v0.58：后台线程/主进程未捕获异常落日志 + 原生崩溃堆栈转储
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
    # 自动化测试专用：GX_ALLOW_PRIVATE_FETCH=1 时允许抓取本机夹具站点；默认关闭（生产恒为 False）
    _cfg = RuntimeConfig(allow_private_fetch=(os.environ.get("GX_ALLOW_PRIVATE_FETCH") == "1"))
    app = create_app(core, _cfg)
    mind_svc = attach_mind(app, core, start_worker=True)
    sched = attach_scheduler(app, core, start=True)         # v0.26：定时巡检后台线程（跟随服务启动，单进程）
    auto = attach_automation(app, core, mind_svc, start=True)  # v0.31：活知识「自动化」后台调度线程（每 20 秒检查一次到期任务）
    wd = WD.attach_watchdog(app, core, args.port)       # v0.58：防卡死看门狗（事件循环心跳 + 卡死转储 + 自动重启）
    # v0.28.1：主程序就绪后自动拉起卷灵桌面管家（仅默认端口 8765；GX_PET_AUTOSTART=0 可关闭；自动化测试不触发）
    if args.port == 8765 and os.environ.get("GX_PET_AUTOSTART", "1") != "0":
        try:
            from services import pet_launch
            pet_launch.autostart_after_ready(args.port)
        except Exception:  # noqa: BLE001
            pass
    # v0.28.2：默认端口就绪后自动弹出「归墟」独立桌面窗口（不再占用浏览器；GX_DESKTOP_WINDOW=0 可关闭）
    if args.port == 8765 and os.environ.get("GX_DESKTOP_WINDOW", "1") != "0":
        try:
            from services import desktop_launch
            desktop_launch.open_window_after_ready(args.port)
        except Exception:  # noqa: BLE001
            pass
    print(f"归墟 v{APP_VERSION} 已启动：http://127.0.0.1:{args.port}/  （数据目录：{core.root}）", flush=True)
    rc = 0
    try:
        for attempt in (1, 2):
            try:
                # v0.36.0：显式持有 uvicorn.Server 并挂到 app.state，/api/v1/system/shutdown 才能安全触发优雅停机
                cfg = uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning",
                                     access_log=bool(os.environ.get("GX_ACCESS_LOG")),
                                     # v0.58：优雅停机最多等 8 秒，避免长连接/挂起请求把退出流程卡死
                                     timeout_graceful_shutdown=int(float(os.environ.get("GX_SHUTDOWN_GRACE", "8"))))
                server = uvicorn.Server(cfg)
                app.state.uvicorn_server = server
                server.run()
                break
            except KeyboardInterrupt:
                print("\n已停止")
                break
            except SystemExit as se:                   # 端口在自检后被抢占等绑定失败：自愈后重试一次
                code = se.code if isinstance(se.code, int) else 1
                if code == 0:
                    break
                retry = FH.heal_startup(args.port, check_deps=False) if attempt == 1 else None
                if retry and retry.get("healed"):
                    print(retry["message"], flush=True)
                    try:
                        core.log("fault_heal", "绑定端口失败后自愈成功，重试启动",
                                 {"port": args.port, "record_id": retry.get("record_id", "")})
                    except Exception:
                        pass
                    continue
                print("[错误] 启动失败：%s" % ((retry or {}).get("message")
                                          or "端口 %d 绑定失败（退出码 %s）" % (args.port, code)),
                      file=sys.stderr, flush=True)
                rc = code or 1
                break
    finally:
        # v0.58：先停看门狗（避免正常停服过程被误判成「主线程卡死」）
        try:
            _wd = getattr(app.state, "watchdog", None)
            if _wd is not None:
                _wd.stop()
        except Exception:  # noqa: BLE001
            pass
        # v0.36.0：主程序退出时，先安全关闭程序内打开的插件技能（提取问答等），再停后台线程、关数据库
        try:
            from services import skills as _sk
            _sk.close_all_plugins(core)
        except Exception:  # noqa: BLE001
            pass
        try:
            auto.close()
        except Exception:
            pass
        try:
            sched.close()
        except Exception:
            pass
        try:
            mind_svc.close()
        except Exception:
            pass
        try:
            core.log("app_stop", "归墟服务安全退出", {"port": args.port, "rc": rc})
        except Exception:  # noqa: BLE001
            pass
        core.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
