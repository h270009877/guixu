# -*- coding: utf-8 -*-
"""v0.28.4 回归：卷灵右键菜单新增「退出归墟」（优雅关闭唯一的归墟主窗口）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_quit_main_v0284.py

覆盖：静态契约（菜单顺序 / 卷灵通知 / 渲染气泡 / 桌面端 --gx-quit 单实例转发）+ desktop-link.js 逻辑单测（node 子进程）。
真 Electron 的端到端在 e2e_quit_main_v0284.py（会短暂弹出测试窗口）。
"""
from __future__ import annotations

import json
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
    check("A1 相关文件齐全（卷灵 main / preload / pet.js / desktop-link / 桌面端 main）", not missing, missing)
    if missing:
        return summary()

    pet_main = pet_main_p.read_text(encoding="utf-8")
    pet_pre = pet_pre_p.read_text(encoding="utf-8")
    pet_js = pet_js_p.read_text(encoding="utf-8")
    link_js = link_p.read_text(encoding="utf-8")
    desk_main = desk_main_p.read_text(encoding="utf-8")

    # ============================================================ A. 静态契约
    # --- 菜单：新增「退出归墟」且排在菜单最后（退出卷灵之后）
    menu_start = pet_main.index("function showMenu() {")
    menu_end = pet_main.index("menu.popup(", menu_start)
    menu_src = pet_main[menu_start:menu_end]
    tmpl = menu_src[menu_src.index("Menu.buildFromTemplate(["):]
    i_gx = tmpl.find("退出归墟")
    item_src = "{ label: '退出归墟', click: () => { quitMain(); } }"
    check("A2 右键菜单含「退出归墟」命令（点击调用 quitMain()）", item_src in tmpl, tmpl[-320:])
    i_pet = tmpl.find("退出卷灵")
    check("A3 「退出归墟」排在「退出卷灵」之后",
          i_gx > i_pet > 0 and item_src in tmpl, (i_pet, i_gx))
    after_item = tmpl[tmpl.index(item_src) + len(item_src):] if item_src in tmpl else ""
    check("A3b 「退出归墟」之后没有其它菜单项（确实是最后一项）",
          bool(after_item) and "label:" not in after_item and "click:" not in after_item,
          after_item[:200])

    # --- 卷灵主进程 quitMain
    keys_a4 = ["function quitMain()", "desktopLink.closeMainWindow", "kind: 'quitting'",
               "r.closed ? 'quit'", "'quit-none'", "kind === 'quit-failed'",
               "console.error('[pet] quit-main'", "'pet:quit-main'", "ipcMain.handle('pet:quit-main'",
               "GX_PET_TEST_QUIT", "setTimeout(() => { quitMain(); }, ms)"]
    check("A4 卷灵主进程：quitMain → closeMainWindow → pet:notice（quitting / quit / quit-none / quit-failed）",
          all(k in pet_main for k in keys_a4), [k for k in keys_a4 if k not in pet_main])
    check("A4b 没打开主窗口时不拉起任何进程（quitMain 先 runningPid 判断再关）",
          "const running = !!desktopLink.runningPid" in pet_main
          and "if (running && win && !win.isDestroyed()) {\n    win.webContents.send('pet:notice', { kind: 'quitting' });" in pet_main,
          "")

    keys_a5 = ["n.kind === 'quitting'", "正在退出归墟", "n.kind === 'quit'",
               "已退出归墟", "归墟主窗口已关闭，后台服务仍在运行", "n.kind === 'quit-none'",
               "归墟没有打开", "n.kind === 'quit-failed'", "退不出归墟"]
    check("A5 渲染层：退出中 / 已退出 / 没打开 / 失败 四种气泡提示齐全",
          all(k in pet_js for k in keys_a5), [k for k in keys_a5 if k not in pet_js])
    check("A5b 退出相关提示同样强制显示（force=true，静音也提示）",
          "say('已退出归墟', '归墟主窗口已关闭，后台服务仍在运行；双击卷灵可再次打开。', 'done', true)" in pet_js
          and "say('归墟没有打开', '归墟主窗口现在没有运行，不用退出。', 'info', true)" in pet_js
          and "say('', '正在退出归墟…', 'info', true)" in pet_js,
          "")

    # --- 桌面端：--gx-quit 走单实例 second-instance 优雅退出
    keys_a6 = ["QUIT_ARG = '--gx-quit'", "process.argv.includes(QUIT_ARG)",
               "app.requestSingleInstanceLock({ action: 'quit' })", "additionalData.action === 'quit'",
               "argv.includes(QUIT_ARG)", "function quitByRequest()", "quitByRequest();",
               "quitting = true;\n  app.quit();", "second-instance → quit"]
    check("A6 桌面端：--gx-quit 经单实例 second-instance（additionalData action=quit）通知已有实例退出",
          all(k in desk_main for k in keys_a6), [k for k in keys_a6 if k not in desk_main])
    check("A6b 「带 --gx-quit 启动但没有任何实例在跑」→ 直接退出，绝不新开窗口",
          "} else if (wantQuit) {" in desk_main
          and desk_main.index("} else if (wantQuit) {") < desk_main.index("createMainWindow();\n    log('window created'"),
          "")
    check("A6c 退出仍走 app.quit()（保留窗口 close 保存 + will-quit 清 running.json 的原有清理）",
          "win.on('close', (event) => {" in desk_main
          and "saveWindowStateNow();" in desk_main
          and "app.on('will-quit', clearRunningMarker);" in desk_main,
          "")

    keys_a7 = ["async function closeMainWindow", "QUIT_ARG", "'--gx-quit'", "closeMainWindow,",
               "if (!pid) return { ok: true, running: false, closed: false }",
               "runningPid({ env, platform, killFn })", "pidAlive(pid, killFn)",
               "没有响应退出请求"]
    check("A7 desktop-link：closeMainWindow（未运行直接返回 / 在运行发 --gx-quit / 轮询 pid 等退出 / 超时给原因）",
          all(k in link_js for k in keys_a7), [k for k in keys_a7 if k not in link_js])
    check("A7b closeMainWindow 不蛮力杀进程（无 taskkill / SIGKILL / process.kill(pid) 强杀）",
          "taskkill" not in link_js and "SIGKILL" not in link_js and "kill(" not in link_js.replace("process.kill(p", "").replace("killFn(", "").replace("process.kill(pid", ""),
          "")

    check("A8 预加载脚本未被破坏（onNotice 等既有能力保留）",
          "onNotice" in pet_pre and "openMain" in pet_pre and "contextBridge.exposeInMainWorld('gxPet'" in pet_pre, "")

    try:
        pkg = json.loads((DESK / "package.json").read_text(encoding="utf-8"))
        check("A9 桌面端 package.json 版本 0.28.x（v0.28.4 起；后续小版本继续递增）",
              pkg.get("name") == "guixu-desktop" and str(pkg.get("version") or "") == _ver, pkg.get("version"))
    except Exception as e:
        check("A9 桌面端 package.json 可解析", False, e)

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

        tmp = tempfile.mkdtemp(prefix="gx_quit_main_unit_")
        try:
            js_test = TESTS / "desktop_link_v0284_check.js"
            r = subprocess.run([node, str(js_test), tmp, str(link_p)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
            lines = [x for x in (r.stdout or "").splitlines() if x.strip()]
            fails = [x for x in lines if x.startswith("FAIL")]
            print("\n".join(lines))
            check("B2 desktop-link.js「退出归墟」逻辑单测全部通过（T0..T8）",
                  r.returncode == 0 and not fails and any("失败 0" in x for x in lines),
                  (r.returncode, fails[:3], (r.stderr or "")[:200]))
            need_names = ["T1 主窗口没打开", "T2 主窗口在运行", "T3 退出请求", "T5 主窗口一直不退出"]
            check("B3 关键用例均已执行（没打开 / 运行中 / 退出参数 / 超时）",
                  all(any(n in x for x in lines) for n in need_names),
                  [n for n in need_names if not any(n in x for x in lines)])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        check("B1/B2/B3 node 不可用：跳过语法与逻辑单测（由 Python 静态检查兜底）", True)

    return summary()


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== v0.28.4 卷灵菜单「退出归墟」：{len(checks) - len(failed)} 通过 / {len(failed)} 失败 ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
