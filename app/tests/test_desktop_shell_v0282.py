# -*- coding: utf-8 -*-
"""v0.28.2 回归：归墟独立桌面窗口（静态契约 + 启动器单测；不弹窗口）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_desktop_shell_v0282.py

真 Electron 的端到端联调在 e2e_desktop_shell_v0282.py（会短暂弹出一个测试窗口）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest.mock as mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]              # 归墟/
SRV = ROOT / "app" / "server"
DESK = ROOT / "归墟桌面端"
if str(SRV) not in sys.path:
    sys.path.insert(0, str(SRV))

checks = []


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def main():
    # ============================================================ A. 静态契约
    main_js_p = DESK / "main.js"
    pre_js_p = DESK / "preload.js"
    off_p = DESK / "offline.html"
    pkg_p = DESK / "package.json"
    vbs_p = DESK / "启动归墟窗口（无黑窗）.vbs"
    ico_p = DESK / "icon.ico"
    png_p = DESK / "icon.png"
    readme_p = DESK / "README.md"
    need = [main_js_p, pre_js_p, off_p, pkg_p, vbs_p, ico_p, png_p, readme_p]
    missing = [p.name for p in need if not p.is_file()]
    check("A1 桌面端核心文件齐全", not missing, missing)
    if missing:
        return summary()

    main_js = main_js_p.read_text(encoding="utf-8")
    pre_js = pre_js_p.read_text(encoding="utf-8")
    off = off_p.read_text(encoding="utf-8")
    readme = readme_p.read_text(encoding="utf-8")

    exe = DESK / "node_modules" / "electron" / "dist" / "electron.exe"
    if exe.is_file():
        check("A2 Electron 运行时已装（与卷灵同版本 45）",
              exe.stat().st_size > 50 * 1024 * 1024, str(exe))
    else:
        print("SKIP A2 本机未安装 Electron（node_modules 不入库），运行时体积检查跳过")
    try:
        pkg = json.loads(pkg_p.read_text(encoding="utf-8"))
    except Exception as e:
        pkg = {}
        check("A3 package.json 可解析", False, e)
    else:
        check("A3 package.json：guixu-desktop / main.js / v0.28.x（v0.28.3 起允许小版本递增）",
              pkg.get("name") == "guixu-desktop" and pkg.get("main") == "main.js"
              and str(pkg.get("version") or "") == _ver, pkg)

    node = shutil.which("node")
    if node:
        r1 = subprocess.run([node, "--check", str(main_js_p)], capture_output=True, text=True, timeout=30)
        r2 = subprocess.run([node, "--check", str(pre_js_p)], capture_output=True, text=True, timeout=30)
        check("A4 main.js / preload.js 语法通过 node --check",
              r1.returncode == 0 and r2.returncode == 0, (r1.stderr or r2.stderr)[:200])
    else:
        check("A4 main.js / preload.js 语法通过 node --check（跳过：本机 PATH 无 node）", True)

    keys_a5 = ["contextIsolation: true", "nodeIntegration: false", "sandbox: true",
               "preload: PRELOAD_JS", "setWindowOpenHandler", "will-navigate",
               "shell.openExternal", "will-attach-webview", "setPermissionRequestHandler",
               "clipboard-read", "createChildWindow"]
    check("A5 主进程：隔离渲染 + 外链拦截 + 权限收口", all(k in main_js for k in keys_a5),
          [k for k in keys_a5 if k not in main_js])
    keys_a6 = ["autoHideMenuBar: true", "icon: iconFile()", "title: APP_TITLE",
               "minWidth: MIN_W", "show: false", "backgroundColor: '#F2F2F0'"]
    check("A6 窗口选项：独立标题栏/图标/隐藏菜单/背景色", all(k in main_js for k in keys_a6),
          [k for k in keys_a6 if k not in main_js])
    keys_a7 = ["requestSingleInstanceLock", "'second-instance'", "bringToFront"]
    check("A7 单实例锁与唤起已有窗口", all(k in main_js for k in keys_a7),
          [k for k in keys_a7 if k not in main_js])

    keys_a8 = ["'/api/v1/health'", "name === '归墟'", "showWaitPage('boot')",
               "showWaitPage('offline')", "'did-fail-load'", "phase = 'online'",
               "startHealthLoop", "> 4500", "gx:retry", "gx:info"]
    check("A8 健康检查（只认归墟）+ 等待页/离线页/重试", all(k in main_js for k in keys_a8),
          [k for k in keys_a8 if k not in main_js])
    a8b = ("gotoApp()" in main_js and "phase === 'boot' || phase === 'offline'" in main_js
           and "win.loadURL(BASE + '/')" in main_js)
    check("A8b 服务恢复后自动进入首页", a8b, "")

    keys_a9 = ["window.json", "WIN_GEN = 2", "DEFAULT_W = 1500", "DEFAULT_H = 920",
               "getNormalBounds", "saveWindowStateNow", "winState.width === 1280"]
    check("A9 窗口记忆：1500×920 默认 + 旧 1280×840 迁移 + 最大化",
          all(k in main_js for k in keys_a9), [k for k in keys_a9 if k not in main_js])
    keys_a10 = ["GX_DESKTOP_BASEURL", "GX_DESKTOP_USERDATA", "GX_DESKTOP_DEBUG",
                "GX_DESKTOP_SHOT_DIR", "GX_DESKTOP_SHOT_MS"]
    check("A10 调试/测试环境变量", all(k in main_js for k in keys_a10),
          [k for k in keys_a10 if k not in main_js])
    keys_a11 = ["label: '文件(&F)'", "label: '编辑(&E)'", "label: '视图(&V)'", "label: '帮助(&H)'",
                "accelerator: 'F5'", "accelerator: 'CommandOrControl+F5'",
                "accelerator: 'F11'", "在浏览器中打开", "context-menu", "关于归墟"]
    check("A11 中文应用菜单 + 右键菜单", all(k in main_js for k in keys_a11),
          [k for k in keys_a11 if k not in main_js])

    keys_pre = ["contextBridge.exposeInMainWorld('guixuDesktop'", "isDesktop: true", "getInfo",
                "retry", "onRetrying"]
    check("A12 preload 只暴露最小能力", all(k in pre_js for k in keys_pre)
          and "nodeIntegration" not in pre_js, "")

    keys_off = ["Content-Security-Policy", "icon.png", "正在打开归墟", "归墟本地服务没有响应",
                "__gxSetPhase", "立即重试", "guixuDesktop.retry", "onRetrying", "服务恢复后",
                "本地知识库 · 桌面窗口"]
    check("A13 本地等待页：标题/两种文案/重试/CSP", all(k in off for k in keys_off),
          [k for k in keys_off if k not in off])
    check("A13b 等待页不引用任何外部资源", 'src="http' not in off and 'href="http' not in off, "")
    check("A13c 等待页标题与网页一致", "<title>归墟 · 本地知识库</title>" in off, "")

    try:
        from PIL import Image
        im = Image.open(png_p)
        size_ok = im.size == (256, 256)
        ico_size = ico_p.stat().st_size
        check("A14 图标：256×256 PNG + 多尺寸 ICO", size_ok and ico_size > 5000,
              (getattr(im, "size", None), ico_size))
    except Exception as e:
        check("A14 图标：256×256 PNG + 多尺寸 ICO", False, e)

    try:
        vbs = vbs_p.read_bytes().decode("utf-16")
        keys_vbs = ["node_modules\\electron\\dist\\electron.exe", 'Remove "ELECTRON_RUN_AS_NODE"',
                    'Remove "NODE_PATH"', "CurrentDirectory = base", ', 1, False']
        check("A15 无黑窗 VBS：UTF-16 + 清环境变量 + 窗口样式 1（避免首次 show 被隐藏）",
              all(k in vbs for k in keys_vbs) and ", 0, False" not in vbs,
              [k for k in keys_vbs if k not in vbs])
    except Exception as e:
        check("A15 无黑窗 VBS 解码", False, e)

    try:
        pet_vbs_p = ROOT / "卷灵桌面管家" / "启动卷灵（无黑窗）.vbs"
        rawp = pet_vbs_p.read_bytes()
        tp = rawp.decode("utf-16") if rawp[:2] == b"\xff\xfe" else rawp.decode("utf-8")
        check("A16 卷灵 VBS 也改为窗口样式 1（同款隐藏问题一并修）",
              ", 1, False" in tp and ", 0, False" not in tp, tp[-120:])
    except Exception as e:
        check("A16 卷灵 VBS 检查", False, e)

    keys_rd = ["启动归墟窗口（无黑窗）.vbs", "1500×920", "GX_DESKTOP_WINDOW=0", "在浏览器中打开",
               "没有地址栏和标签页", "window.json"]
    check("A17 README 写清用法/尺寸/环境变量/回退浏览器", all(k in readme for k in keys_rd),
          [k for k in keys_rd if k not in readme])

    # ============================================================ B. 启动器单测
    from services import desktop_launch as DL

    st = DL.launcher_status()
    if exe.is_file():
        check("B1 launcher_status 就位", st.get("ok") is True and Path(st["exe"]).is_file(), st)
    else:
        print("SKIP B1 本机未安装 Electron，launcher_status 就位检查跳过")

    with mock.patch.object(DL, "desktop_dir", return_value=Path(tempfile.gettempdir()) / "gx_not_exist_desk_xyz"):
        st2 = DL.launcher_status()
    check("B2 缺桌面端目录：ok=False 且给原因",
          st2.get("ok") is False and "没找到桌面窗口目录" in (st2.get("reason") or ""), st2)

    with mock.patch("services.fault_heal.fetch_health", return_value={"ok": True}):
        ok_h = DL.health_ok(8765)
    with mock.patch("services.fault_heal.fetch_health", return_value={"ok": False}):
        bad_h = DL.health_ok(8765)
    with mock.patch("services.fault_heal.fetch_health", side_effect=RuntimeError("boom")):
        err_h = DL.health_ok(8765)
    check("B3 health_ok 只认 fetch_health 的 ok，异常当 False", ok_h is True and bad_h is False and err_h is False,
          (ok_h, bad_h, err_h))

    calls = {"pings": 0, "launch": 0}
    st_ok = {"ok": True, "dir": str(DESK), "exe": str(exe), "reason": ""}

    def _ping(port):
        calls["pings"] += 1
        return calls["pings"] >= 3

    def _fake_launch():
        calls["launch"] += 1
        return {"ok": True, "pid": 4321}

    with mock.patch.object(DL, "launcher_status", return_value=st_ok), \
            mock.patch.object(DL, "launch_desktop", side_effect=_fake_launch):
        t = DL.open_window_after_ready(8765, wait_max=5.0, ping=_ping)
        alive_before = t is not None and t.is_alive()
        if t:
            t.join(8)
    check("B4 就绪后启动：等 ping 通过再拉起一次（daemon 线程）",
          t is not None and alive_before and not t.is_alive() and calls["launch"] == 1 and calls["pings"] == 3,
          calls)

    with mock.patch.object(DL, "launcher_status", return_value={"ok": False, "reason": "缺 Electron"}), \
            mock.patch.object(DL, "launch_desktop") as _ld:
        res = DL.open_window_after_ready(8765, wait_max=0.5, ping=lambda p: True)
    check("B5 桌面端未就位：返回 None 且不尝试启动", res is None and not _ld.called, res)

    calls2 = {"n": 0}
    with mock.patch.object(DL, "launcher_status", return_value=st_ok), \
            mock.patch.object(DL, "launch_desktop", side_effect=lambda: calls2.__setitem__("n", calls2["n"] + 1)):
        t2 = DL.open_window_after_ready(8765, wait_max=0.25, ping=lambda p: False)
        if t2:
            t2.join(4)
    check("B6 ping 一直不通：超时后不拉起", t2 is not None and not t2.is_alive() and calls2["n"] == 0, calls2)

    captured = {}

    class _FakeP:
        pid = 7777

    def _fake_popen(cmd, **kw):
        captured["cmd"] = cmd
        captured["kw"] = kw
        return _FakeP()

    with mock.patch.object(DL, "launcher_status", return_value=st_ok), \
            mock.patch.object(DL.subprocess, "Popen", side_effect=_fake_popen), \
            mock.patch.dict(os.environ, {"ELECTRON_RUN_AS_NODE": "1", "NODE_PATH": "junk"}):
        res = DL.launch_desktop()
    kw = captured.get("kw") or {}
    env = kw.get("env") or {}
    flags = kw.get("creationflags") or 0
    detached = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    check("B7 launch_desktop：独立进程 + 清 ELECTRON_RUN_AS_NODE/NODE_PATH + cwd=桌面端",
          res == {"ok": True, "pid": 7777}
          and captured.get("cmd") == [str(exe), str(DESK)]
          and kw.get("cwd") == str(DESK)
          and "ELECTRON_RUN_AS_NODE" not in env and "NODE_PATH" not in env
          and (os.name != "nt" or (flags & detached) == detached),
          (res, captured.get("cmd"), kw.get("cwd"), [k for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH") if k in env], flags))

    with mock.patch.object(DL, "launcher_status", return_value={"ok": False, "reason": "缺 X"}):
        res3 = DL.launch_desktop()
    check("B8 launch_desktop 未就位：带原因失败不抛异常",
          res3.get("ok") is False and "缺 X" in (res3.get("reason") or ""), res3)

    mpy = (SRV / "main.py").read_text(encoding="utf-8")
    keys_main = ["from services import desktop_launch",
                 "desktop_launch.open_window_after_ready(args.port)",
                 'os.environ.get("GX_DESKTOP_WINDOW", "1") != "0"',
                 'os.environ.get("GX_PET_AUTOSTART", "1") != "0"',
                 "pet_launch.autostart_after_ready(args.port)"]
    check("B9 main.py：默认端口就绪后弹窗（GX_DESKTOP_WINDOW=0 可关）+ 卷灵自动启动保留",
          all(k in mpy for k in keys_main), [k for k in keys_main if k not in mpy])

    # 启动归墟.bat：GBK / CRLF / 无 BOM；已运行与正常启动都改走独立窗口
    raw_bat = (ROOT / "启动归墟.bat").read_bytes()
    try:
        bat = raw_bat.decode("gbk")
        dec_ok = "\ufffd" not in bat
    except Exception:
        bat, dec_ok = "", False
    check("B10 启动归墟.bat 编码/行尾不变",
          dec_ok and raw_bat[:3] != b"\xef\xbb\xbf" and b"\r\n" in raw_bat
          and raw_bat.replace(b"\r\n", b"").count(b"\n") == 0, "")
    keys_bat = [":open_desktop_window", "call :open_desktop_window", "启动归墟窗口（无黑窗）.vbs",
                "wscript.exe", "rem ---------- 5. 启动服务（就绪后主程序自动弹出独立桌面窗口，不再打开浏览器）",
                "app\\server\\fault_heal.py preflight --port 8765", "HEALRC",
                ":already_running", ":preflight_blocked", "skip_preflight", "--port 9000",
                "-r app\\requirements.txt", "启动归墟服务"]
    check("B11 启动归墟.bat：保留自检/依赖/退出码分支 + 已运行与正常启动都不再开浏览器",
          all(k in bat for k in keys_bat) and "Start-Process 'http://127.0.0.1" not in bat,
          [k for k in keys_bat if k not in bat] or ("still has Start-Process" if "Start-Process 'http://127.0.0.1" in bat else ""))
    check("B12 启动归墟.bat：桌面端缺失时退回浏览器（兜底地址仍在）",
          bat.count('start "" "http://127.0.0.1:8765/"') == 1, bat.count('start "" "http://127.0.0.1:8765/"'))

    # 卷灵与归墟 8765 现有契约不受影响（pet 路由 / 启动桥）
    pet_router = (SRV / "routers" / "pet.py").read_text(encoding="utf-8")
    check("B13 卷灵联动桥接口文件仍在（/ping /state /launch）",
          '"/ping"' in pet_router and '"/state"' in pet_router and '"/launch"' in pet_router, "")

    return summary()


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
