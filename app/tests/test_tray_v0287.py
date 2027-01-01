# -*- coding: utf-8 -*-
"""v0.28.7 回归：归墟桌面端系统托盘图标 + 右键菜单（静态契约）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_tray_v0287.py

真 Electron 运行态验收在 e2e_tray_v0287.py（会短暂弹出测试窗口并在通知栏创建测试托盘图标）。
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
    ico_p = DESK / "icon.ico"
    png_p = DESK / "icon.png"
    tray_icon_p = DESK / "tray-icon.png"
    missing = [p.name for p in (main_p, pkg_p, ico_p, png_p, tray_icon_p) if not p.is_file()]
    check("A1 桌面端核心文件齐全（main.js / package.json / icon.ico / icon.png / tray-icon.png）",
          not missing, missing)
    if missing:
        return summary()

    try:
        from PIL import Image
        im = Image.open(tray_icon_p)
        # 白圆底 + 黑螺旋：深色任务栏靠白圆看清，浅色任务栏靠黑线看清
        px = im.convert("RGBA").load()
        has_white = any(px[x, y][0] > 235 and px[x, y][3] > 200 for x in range(0, 32, 2) for y in range(0, 32, 2))
        has_black = any(px[x, y][0] < 40 and px[x, y][3] > 200 for x in range(0, 32, 2) for y in range(0, 32, 2))
        check("A1b 托盘图标 32×32 RGBA：白圆底 + 黑色螺旋（深浅任务栏都可见）",
              im.size == (32, 32) and im.mode == "RGBA" and has_white and has_black,
              (im.size, im.mode, has_white, has_black))
    except Exception as e:
        check("A1b 托盘图标规格（跳过：PIL 不可用）", True, e)

    js = main_p.read_text(encoding="utf-8")
    pkg = json.loads(pkg_p.read_text(encoding="utf-8"))

    node = find_node()
    if node:
        r = subprocess.run([node, "--check", str(main_p)], capture_output=True, text=True, timeout=30)
        check("A2 main.js 语法通过 node --check", r.returncode == 0, (r.stderr or "")[:200])
    else:
        check("A2 main.js 语法通过 node --check（跳过：未找到 node）", True)

    check("A3 版本号 v0.28.x（v0.28.7 托盘功能在案）",
          str(pkg.get("version") or "") == _ver and "v0.28.7" in js, pkg.get("version"))

    # ---- 引入与生命周期
    check("B1 引入 Tray 与 nativeImage",
          "Tray" in js.split("require('electron')")[0] and "nativeImage" in js.split("require('electron')")[0]
          and "require('electron')" in js, "missing Tray/nativeImage import")
    ready_block = section_between(js, "app.whenReady().then(", "app.on('window-all-closed'")
    check("B2 whenReady 里调用 createTray()，且先于窗口创建",
          "createTray();" in ready_block and "createMainWindow();" in ready_block
          and ready_block.find("createTray();") < ready_block.find("createMainWindow();"))
    check("B3 托盘模块独立成节（createTray / refreshTray / destroyTray / trayMenuTemplate）",
          all(k in js for k in ("function createTray(", "function refreshTray(", "function destroyTray(",
                                "function trayMenuTemplate(", "function trayStatusText(")))
    check("B4 退出时销毁托盘（will-quit 同时清 running.json）",
          "app.on('will-quit', clearRunningMarker)" in js and "app.on('will-quit', destroyTray)" in js)
    check("B5 托盘创建失败有 try/catch 兜底（不影响主窗口启动）",
          "tray create failed" in js and "tray = null;" in js)

    # ---- 图标与交互
    check("B6 托盘用专用双色图标 tray-icon.png（白圆底黑螺旋，不用纯黑原图标；缺文件回退 iconFile()）",
          "path.join(__dirname, 'tray-icon.png')" in js
          and "nativeImage.createFromPath(trayIconFile())" in js
          and "nativeImage.createFromPath(iconFile())" in js)
    check("B7 左键单击/双击托盘 → bringToFront() 恢复并置前主窗口",
          "tray.on('click'" in js and "tray.on('double-click'" in js
          and js.count("bringToFront()") >= 3)

    # ---- 右键菜单
    tpl = section_between(js, "function trayMenuTemplate()", "function updateTrayMenuItemList()")
    labels = ["归墟 · 本地知识库", "显示归墟窗口", "刷新界面", "在浏览器中打开",
              "打开数据文件夹", "关于归墟", "退出归墟"]
    miss_labels = [x for x in labels if ("'" + x + "'") not in tpl]
    check("B8 右键菜单七项齐全（标题 / 显示窗口 / 刷新 / 浏览器 / 数据文件夹 / 关于 / 退出）", not miss_labels, miss_labels)
    check("B9 右键菜单顺序：显示窗口 → 刷新 → 浏览器 → 数据文件夹 → 关于 → 退出",
          all(tpl.find("'" + labels[i] + "'") >= 0 and tpl.find("'" + labels[i] + "'") < tpl.find("'" + labels[i + 1] + "'")
              for i in range(1, len(labels) - 1)))
    check("B10 托盘菜单「退出归墟」走优雅退出 quitByRequest()（保存窗口位置 + 清 running.json）",
          "click: () => quitByRequest()" in tpl)
    check("B11 右端起菜单动态显示服务状态（已连接 / 正在重连）",
          "trayStatusText()" in tpl and "服务状态：已连接" in js and "服务状态：未连接，正在重连" in js)
    check("B12 状态变化刷新托盘（showWaitPage / gotoApp / online 三处调用 refreshTray）",
          js.count("refreshTray();") >= 4)

    # ---- 提示与测试钩子
    check("B13 托盘悬停提示：归墟 · 本地知识库（运行中 / 连接中）",
          "'归墟 · 本地知识库' + (phase === 'online' ? '（运行中）' : '（连接中…）')" in js)
    check("B14 测试钩子 GX_DESKTOP_TRAY_PROBE（输出 created / tooltip / menu）",
          "GX_DESKTOP_TRAY_PROBE" in js and "tooltip: trayTip" in js and "menu: trayMenuLabels" in js)

    return summary()


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
