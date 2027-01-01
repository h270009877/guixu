# -*- coding: utf-8 -*-
"""v0.28.8 回归：关闭窗口只收起界面（后台服务 / 卷灵 / 定时任务 / 托盘图标继续运行），只有「退出归墟」才真正退出。

用法（在 归墟/ 目录）：
    ./app/.venv/Scripts/python.exe app/tests/test_hide_on_close_v0288.py

真 Electron 运行态验收在 e2e_hide_on_close_v0288.py。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]              # 归墟/
DESK = ROOT / "归墟桌面端"

checks = []


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def find_node():
    cands = [shutil.which("node"),
             r"C:\Users\Administrator\.workbuddy\binaries\node\versions\22.23.4-6\node.exe"]
    for c in cands:
        if c and Path(c).is_file():
            return str(c)
    return ""


def section_between(text, start_marker, end_marker):
    i = text.find(start_marker)
    if i < 0:
        return ""
    j = text.find(end_marker, i + len(start_marker))
    return text[i:j if j >= 0 else len(text)]


def main():
    main_p = DESK / "main.js"
    pkg_p = DESK / "package.json"
    if not (main_p.is_file() and pkg_p.is_file()):
        check("A1 文件齐全（main.js / package.json）", False)
        return summary()
    js = main_p.read_text(encoding="utf-8")
    pkg = json.loads(pkg_p.read_text(encoding="utf-8"))

    node = find_node()
    if node:
        r = subprocess.run([node, "--check", str(main_p)], capture_output=True, text=True, timeout=30)
        check("A2 main.js 语法通过 node --check", r.returncode == 0, (r.stderr or "")[:200])
    else:
        check("A2 main.js 语法通过 node --check（跳过：未找到 node）", True)

    check("A3 版本号 v0.28.x（v0.28.8 关闭收起功能在案；小版本继续递增）",
          str(pkg.get("version") or "") == _ver and "v0.28.8" in js, pkg.get("version"))

    # ---- 关闭 → 收起
    hide_fn = section_between(js, "function hideToTray()", "function createMainWindow()")
    check("B1 hideToTray()：保存窗口状态 → win.hide()（只隐藏不销毁，后台服务/卷灵/定时任务/托盘继续跑）",
          all(k in hide_fn for k in ("saveWindowStateNow()", "win.hide()", "displayBalloon")))
    check("B2 hideToTray()：首次收起弹一次托盘气泡提示（每次运行只弹一次，hideHintShown 控频）",
          "hideHintShown" in js and "归墟仍在后台运行" in hide_fn and "hideHintShown = true" in hide_fn)
    close_block = section_between(js, "win.on('close', (event) => {", "win.on('closed'")
    check("B3 close 事件拦截：!quitting → preventDefault() + hideToTray()（点 × / Alt+F4 不退出程序）",
          "if (!quitting) {" in close_block and "event.preventDefault();" in close_block
          and "hideToTray();" in close_block)
    check("B4 真正退出（quitting）时才放行关闭并保存窗口状态",
          "saveWindowStateNow();" in close_block and "return;" in close_block)

    # ---- 可重新打开
    btf = section_between(js, "function bringToFront()", "// v0.28.4")
    check("B5 收起后能重新打开：bringToFront() 对隐藏窗口 win.show() + focus（托盘单击 / 卷灵双击 / 再次启动共用）",
          "if (!win.isVisible()) win.show();" in btf and "win.focus();" in btf
          and "if (win.isMinimized()) win.restore();" in btf)
    tray_fn = section_between(js, "function createTray()", "function destroyTray()")
    check("B6 托盘单击/双击 → bringToFront()（窗口收起到托盘后点图标即回来）",
          "tray.on('click', () => { if (!quitting) bringToFront(); })" in tray_fn
          and "tray.on('double-click', () => { if (!quitting) bringToFront(); })" in tray_fn)

    # ---- 退出路径完整保留
    check("B7 托盘「退出归墟」→ quitByRequest()（置 quitting=true 再 app.quit()，窗口这次真正关闭）",
          "click: () => quitByRequest()" in js
          and "function quitByRequest() {" in js and "quitting = true;" in js and "app.quit();" in js)
    check("B8 窗口菜单 文件→退出 仍 role: 'quit'；before-quit 置 quitting（菜单退出不受收起拦截）",
          "{ label: '退出', role: 'quit' }" in js
          and "app.on('before-quit', () => { quitting = true;" in js)
    check("B9 卷灵 --gx-quit 仍走 second-instance → quitByRequest()（先于 bringToFront 判断）",
          "additionalData.action === 'quit'" in js and "argv.includes(QUIT_ARG)" in js
          and "quitByRequest();" in js)
    check("B10 后台标记只在真正退出时清理：will-quit 仍清 running.json + 销毁托盘",
          "app.on('will-quit', clearRunningMarker);" in js and "app.on('will-quit', destroyTray);" in js)
    check("B11 收起到托盘后进程仍在，running.json 保留 → 卷灵双击判定「已打开」会走 bringToFront 重新显示窗口，而不是多开",
          "function writeRunningMarker()" in js and "function clearRunningMarker()" in js)
    check("B12 未删除窗口收起的日志埋点（GX_DESKTOP_DEBUG 下可核对 window close → hide to tray）",
          "window close → hide to tray" in js)
    return summary()


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
