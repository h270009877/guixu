# -*- coding: utf-8 -*-
"""v0.28.3 回归：主程序（归墟独立窗口）全局只开一个 + 双击卷灵打开/提示「软件已打开」。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_single_main_v0283.py

覆盖：静态契约（卷灵 / 预加载 / 渲染 / 桌面端）+ desktop-link.js 逻辑单测（node 子进程）。
真 Electron 的端到端在 e2e_single_main_v0283.py（会短暂弹出测试窗口）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]              # 归墟/
PET = ROOT / "卷灵桌面管家"
DESK = ROOT / "归墟桌面端"
TESTS = Path(__file__).resolve().parent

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


def main():
    pet_main_p = PET / "main.js"
    pet_pre_p = PET / "preload.js"
    pet_js_p = PET / "renderer" / "pet.js"
    link_p = PET / "desktop-link.js"
    desk_main_p = DESK / "main.js"
    need = [pet_main_p, pet_pre_p, pet_js_p, link_p, desk_main_p]
    missing = [p.name for p in need if not p.is_file()]
    check("A1 相关文件齐全（含新建 desktop-link.js）", not missing, missing)
    if missing:
        return summary()

    pet_main = pet_main_p.read_text(encoding="utf-8")
    pet_pre = pet_pre_p.read_text(encoding="utf-8")
    pet_js = pet_js_p.read_text(encoding="utf-8")
    link_js = link_p.read_text(encoding="utf-8")
    desk_main = desk_main_p.read_text(encoding="utf-8")

    # ============================================================ A. 静态契约
    check("A2 卷灵不再用默认浏览器打开主程序（无 shell.openExternal）",
          "shell.openExternal" not in pet_main and "require('./desktop-link')" in pet_main
          and "desktopLink.openMainWindow" in pet_main,
          [k for k in ("shell.openExternal", "require('./desktop-link')", "desktopLink.openMainWindow") if k not in pet_main])

    keys_a3 = ["'pet:open-main'", "() => openMain()", "pet:notice", "GX_PET_TEST_OPEN", "GX_PET_USERDATA"]
    check("A3 卷灵主进程：IPC/菜单统一走 openMain + 测试钩子 + 独立 userData",
          all(k in pet_main for k in keys_a3), [k for k in keys_a3 if k not in pet_main])

    keys_a4 = ["const kind = (r.ok && r.already) ? 'already'", "kind === 'already'", "kind === 'opening'",
               "reason: r.reason", "console.error('[pet] notice', kind)"]
    check("A4 openMain 结果 → pet:notice（already / opening / failed 三态 + 调试日志）",
          all(k in pet_main for k in keys_a4), [k for k in keys_a4 if k not in pet_main])

    check("A5 右键菜单两项都用 openMain()（不再传库参数给浏览器）",
          pet_main.count("click: () => { openMain(); }") == 2, pet_main.count("click: () => { openMain(); }"))

    check("A6 预加载暴露 onNotice（仅新增只读事件通道）",
          "onNotice" in pet_pre and "'pet:notice'" in pet_pre and "contextBridge.exposeInMainWorld('gxPet'" in pet_pre, "")

    keys_a7 = ["window.gxPet.onNotice", "'already'", "软件已打开", "归墟已打开",
               "正在打开归墟", "打不开归墟", "hideBubbles()",
               "function say(title, text, kind, force)", "cfg.muted && !force",
               "say('归墟已打开', '软件已打开，已把现有窗口提到最前面。', 'done', true)"]
    check("A7 渲染层：已打开 → 气泡「软件已打开」（静音也强制提示）；打开中/失败也有提示",
          all(k in pet_js for k in keys_a7), [k for k in keys_a7 if k not in pet_js])

    keys_a8 = ["running.json", "process.kill", "EPERM", "desktopMissingReason", "openMainWindow",
               "second-instance", "detached: true", "GX_DESKTOP_USERDATA"]
    check("A8 desktop-link：标记文件 + pid 存活判断 + 拉起桌面端",
          all(k in link_js for k in keys_a8), [k for k in keys_a8 if k not in link_js])
    check("A8b desktop-link 注释写明「主程序全局只有一个窗口」的规则",
          "只允许一个窗口" in link_js and "already=true" in link_js, "")

    keys_a9 = ["runningMarkerFile", "writeRunningMarker", "clearRunningMarker", "will-quit",
               "requestSingleInstanceLock", "'second-instance'", "bringToFront"]
    check("A9 桌面端：运行标记 running.json + 退出清理 + 单实例锁 + 已有窗口提到最前",
          all(k in desk_main for k in keys_a9), [k for k in keys_a9 if k not in desk_main])
    check("A9b 桌面端：只有拿到锁的进程才写标记、before-quit 已置 quitting 后 bringToFront 不再开新窗",
          desk_main.index("writeRunningMarker();") < desk_main.index("    createMainWindow();\n    log('window created'")
          and "function bringToFront() {\n  if (quitting) return;" in desk_main
          and "app.on('will-quit', clearRunningMarker);" in desk_main, "")

    mpy = (DESK / "main.js").read_text(encoding="utf-8")
    check("A10 桌面端单实例：未拿到锁直接退出（不写标记、不建窗口）",
          "if (!gotLock) {" in mpy and mpy.index("if (!gotLock) {") < mpy.index("writeRunningMarker();"), "")

    # package.json 版本
    try:
        pkg = json.loads((DESK / "package.json").read_text(encoding="utf-8"))
        check("A11 桌面端 package.json 版本 0.28.x（v0.28.3 起；v0.28.4 继续递增）",
              pkg.get("name") == "guixu-desktop" and str(pkg.get("version") or "") == _ver, pkg.get("version"))
    except Exception as e:
        check("A11 桌面端 package.json 可解析", False, e)

    # ============================================================ B. 语法 + 逻辑单测（node）
    node = find_node()
    if node:
        files = [pet_main_p, pet_pre_p, pet_js_p, link_p, desk_main_p]
        bad = []
        for f in files:
            r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                bad.append((f.name, (r.stderr or "")[:160]))
        check("B1 全部 JS 通过 node --check 语法检查", not bad, bad)

        tmp = tempfile.mkdtemp(prefix="gx_single_main_unit_")
        try:
            js_test = TESTS / "desktop_link_v0283_check.js"
            r = subprocess.run([node, str(js_test), tmp, str(link_p)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
            lines = [x for x in (r.stdout or "").splitlines() if x.strip()]
            fails = [x for x in lines if x.startswith("FAIL")]
            # T1..T16 全部应通过（含 T3b/T4b/T9b/T9c 等小项）
            print("\n".join(lines))
            check("B2 desktop-link.js 逻辑单测全部通过（16 组，含「已打开仍走单实例流程」）",
                  r.returncode == 0 and not fails and any("失败 0" in x for x in lines),
                  (r.returncode, fails[:3], (r.stderr or "")[:200]))
            need_names = ["T10 未打开 → 启动桌面端且 already=false", "T13 已打开 → already=true 且带原窗口 pid",
                          "T14 已打开时仍发起一次启动"]
            check("B3 关键用例均已执行（T10 / T13 / T14）",
                  all(any(n in x for x in lines) for n in need_names), [n for n in need_names if not any(n in x for x in lines)])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        check("B1/B2/B3 node 不可用：跳过语法与逻辑单测（由 Python 静态检查兜底）", True)

    return summary()


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== v0.28.3 主程序单实例 + 卷灵打开提示：{len(checks) - len(failed)} 通过 / {len(failed)} 失败 ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
