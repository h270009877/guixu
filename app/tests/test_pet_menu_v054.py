# -*- coding: utf-8 -*-
"""v0.54.0 回归：卷灵右键菜单新增「启动服务 / 重新启动 / 全部退出」三项。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe app/tests/test_pet_menu_v054.py

覆盖：菜单结构与顺序、主进程函数契约（停服务 / 只起服务 / 全部退出 / 重新启动 / 重启后拉起）、
渲染层气泡文案、测试钩子、JS 语法。
真 Electron 的「全部退出」端到端在 e2e_pet_quit_all_v054.py。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]              # 归墟/
PET = ROOT / "卷灵桌面管家"

checks = []


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


def find_node():
    cands = [shutil.which("node"),
             r"C:\Users\Administrator\.workbuddy\binaries\node\versions\22.23.4-6\node.exe"]
    for c in cands:
        if c and Path(c).is_file():
            return str(c)
    return ""


def func_body(src, sig, stop_at):
    """取某函数（或 `async function`）从签名起到 stop_at 之前的源码片段。"""
    i = src.find(sig)
    if i < 0:
        return ""
    j = src.find(stop_at, i + len(sig))
    return src[i:j] if j > 0 else src[i:]


def main():
    pet_main_p = PET / "main.js"
    pet_js_p = PET / "renderer" / "pet.js"
    need = [pet_main_p, pet_js_p]
    missing = [p.name for p in need if not p.is_file()]
    check("A1 文件齐全（卷灵 main.js / renderer/pet.js）", not missing, missing)
    if missing:
        return summary()

    pet_main = pet_main_p.read_text(encoding="utf-8")
    pet_js = pet_js_p.read_text(encoding="utf-8")

    # ============================================================ A. 菜单结构
    menu_start = pet_main.index("function showMenu() {")
    menu_end = pet_main.index("menu.popup(", menu_start)
    tmpl = pet_main[menu_start:menu_end]
    check("A2 菜单含「启动服务」→ startService()",
          "{ label: '启动服务', click: () => { startService(); } }" in tmpl, "")
    check("A3 菜单含「重新启动」→ restartAll()",
          "{ label: '重新启动', click: () => { restartAll(); } }" in tmpl, "")
    check("A4 菜单含「全部退出」→ quitAll()",
          "{ label: '全部退出', click: () => { quitAll(); } }" in tmpl, "")
    i_start_svc = tmpl.find("启动服务")
    i_start_gx = tmpl.find("启动归墟")
    i_restart = tmpl.find("重新启动")
    i_quit_all = tmpl.find("全部退出")
    i_quit_pet = tmpl.find("退出卷灵")
    i_quit_gx = tmpl.find("退出归墟")
    check("A5 顺序：启动服务 → 启动归墟 → 重新启动 → 全部退出 → 退出卷灵 → 退出归墟(最后)",
          0 < i_start_svc < i_start_gx < i_restart < i_quit_all < i_quit_pet < i_quit_gx,
          (i_start_svc, i_start_gx, i_restart, i_quit_all, i_quit_pet, i_quit_gx))
    item_gx = "{ label: '退出归墟', click: () => { quitMain(); } }"
    after_item = tmpl[tmpl.index(item_gx) + len(item_gx):] if item_gx in tmpl else ""
    check("A6 「退出归墟」仍是菜单最后一项（之后没有其它菜单项）",
          bool(after_item) and "label:" not in after_item and "click:" not in after_item, after_item[:200])
    check("A7 原有菜单项全部保留（打开归墟 / 待我定夺 / 静音气泡 / 穿透 / 置顶 / 状态条 / 重新连接 / 启动归墟 / 退出卷灵）",
          all(k in tmpl for k in ("待我定夺（打开归墟）", "静音气泡", "透明处点击穿透", "窗口置顶",
                                  "显示底部状态条", "重新连接归墟", "退出卷灵")), "")
    i_rc = tmpl.find("重新连接归墟")
    check("A8 「启动服务」排在「重新连接归墟」之后", i_rc < i_start_svc, (i_rc, i_start_svc))

    # ============================================================ B. 主进程函数契约
    keys = ["const RESTART_ARG = '--gx-restart'", "function sendNotice(kind, extra)",
            "function postJson(pathname, obj, timeoutMs)", "function basePort()", "function listenPids(port)",
            "function killPid(pid)", "async function stopServer()", "function spawnServer(opts)",
            "function waitHealth(timeoutMs)", "async function startService()", "async function quitAll()",
            "function restartAll()", "async function bootAfterRestart()"]
    check("B1 新增辅助函数与三个动作入口齐全",
          all(k in pet_main for k in keys), [k for k in keys if k not in pet_main])

    stop_src = func_body(pet_main, "async function stopServer()", "function spawnServer(")
    check("B2 stopServer：先请求 /api/v1/system/shutdown 安全退出，轮询 health 变离线",
          "'/api/v1/system/shutdown'" in stop_src and "graceful: true" in stop_src and "sleep(250)" in stop_src, stop_src[:400])
    check("B3 stopServer：6 秒没退干净 → 按端口反查进程强杀兜底（listenPids → killPid）",
          "Date.now() + 6000" in stop_src and "listenPids(basePort())" in stop_src and "killPid(pid)" in stop_src
          and "graceful: false" in stop_src, stop_src[:600])
    check("B4 killPid 用 taskkill /PID /T /F（Windows）",
          "execFile('taskkill.exe', ['/PID', String(pid), '/T', '/F']" in pet_main, "")

    spawn_src = func_body(pet_main, "function spawnServer(opts)", "function waitHealth(")
    check("B5 spawnServer：opts.window===false → GX_DESKTOP_WINDOW=0（不弹窗），opts.pet===false → GX_PET_AUTOSTART=0（不再起卷灵）",
          "env.GX_DESKTOP_WINDOW = '0'" in spawn_src and "env.GX_PET_AUTOSTART = '0'" in spawn_src
          and "o.window === false" in spawn_src and "o.pet === false" in spawn_src, spawn_src)

    svc_src = func_body(pet_main, "async function startService()", "async function quitAll()")
    check("B6 startService：只起后台服务（window:false, pet:false），已在线则不重复启动并重连",
          "spawnServer({ window: false, pet: false })" in svc_src and "service-online" in svc_src
          and "helloPending = true; seq = 0; pollOnce()" in svc_src
          and "service-started" in svc_src and "service-failed" in svc_src, svc_src[:600])

    qa_src = func_body(pet_main, "async function quitAll()", "function restartAll()")
    i_w = qa_src.find("desktopLink.closeMainWindow")
    i_s = qa_src.find("stopServer()")
    i_q = qa_src.find("app.quit()")
    check("B7 quitAll：先关主程序窗口 → 再停本地服务 → 最后退出卷灵自己（app.quit）",
          0 < i_w < i_s < i_q and "quitting-all" in qa_src, (i_w, i_s, i_q))

    ra_src = func_body(pet_main, "function restartAll()", "async function bootAfterRestart()")
    i_w2 = ra_src.find("desktopLink.closeMainWindow")
    i_s2 = ra_src.find("stopServer()")
    i_r = ra_src.find("app.relaunch({ args: [__dirname, RESTART_ARG] })")
    i_e = ra_src.find("app.exit(0)")
    check("B8 restartAll：关主窗口 → 停服务 → app.relaunch 带 --gx-restart 重启卷灵自身 → app.exit",
          0 < i_w2 < i_s2 < i_r < i_e and "restarting" in ra_src, (i_w2, i_s2, i_r, i_e))

    boot_src = func_body(pet_main, "async function bootAfterRestart()", "function setIgnore(")
    check("B9 bootAfterRestart：新卷灵自动把服务拉起（spawnServer({ pet: false })，会弹主窗口），成功后重连",
          "spawnServer({ pet: false })" in boot_src and "waitHealth(30000)" in boot_src
          and "restarting-boot" in boot_src and "restarted" in boot_src and "restart-failed" in boot_src, boot_src[:500])
    check("B10 启动时：带 --gx-restart 的卷灵自动调用 bootAfterRestart",
          "process.argv.includes(RESTART_ARG)" in pet_main and "bootAfterRestart();" in pet_main, "")

    check("B11 自动化测试钩子：GX_PET_TEST_START_SERVICE / GX_PET_TEST_QUIT_ALL",
          "GX_PET_TEST_START_SERVICE" in pet_main and "GX_PET_TEST_QUIT_ALL" in pet_main
          and "setTimeout(() => { startService(); }, ms)" in pet_main
          and "setTimeout(() => { quitAll(); }, ms)" in pet_main, "")

    check("B12 startMain 仍保留（并改进：服务已在跑就直接开窗口）",
          "function startMain()" in pet_main and "if (await healthOnce()) return openMain();" in pet_main
          and "spawnServer({})" in pet_main, "")

    # ============================================================ C. 渲染层气泡
    kinds = ["service-online", "service-starting", "service-started", "service-failed",
             "quitting-all", "restarting", "restarting-boot", "restarted", "restart-failed"]
    missing_kinds = [k for k in kinds if ("n.kind === '" + k + "'") not in pet_js]
    check("C1 渲染层新增 9 种通知分支齐全", not missing_kinds, missing_kinds)
    texts = ["服务已经在线", "正在启动归墟服务…", "服务已启动", "启动服务失败",
             "正在全部退出…", "正在重新启动归墟与卷灵…", "卷灵已就位，正在重新拉起归墟…", "已重新启动", "重启失败"]
    missing_txt = [t for t in texts if t not in pet_js]
    check("C2 新增气泡文案齐全", not missing_txt, missing_txt)
    check("C3 新提示在静音模式下也强制显示（force=true）",
          all(t in pet_js for t in ["'服务已经在线', '归墟本地服务本来就开着，不用再启动。', 'info', true",
                                     "'正在全部退出…', 'info', true",
                                     "'正在重新启动归墟与卷灵…', 'info', true",
                                     "'已重新启动', '归墟与卷灵都重新起来了。', 'done', true"]), "")
    old = ["n.kind === 'already'", "n.kind === 'quitting'", "n.kind === 'quit'", "n.kind === 'starting'",
           "n.kind === 'started'", "n.kind === 'start-failed'"]
    check("C4 原有通知分支未丢失", all(k in pet_js for k in old), [k for k in old if k not in pet_js])

    # ============================================================ D. 语法
    node = find_node()
    if node:
        ok_all = True
        for f in (pet_main_p, pet_js_p):
            r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
            if r.returncode != 0:
                ok_all = False
                check("D 语法检查 " + f.name, False, (r.stderr or "")[:300])
        if ok_all:
            check("D1 JS 语法检查通过（main.js / pet.js）", True, "")
    else:
        check("D1 JS 语法检查（未找到 node，跳过）", True, "skip")

    return summary()


if __name__ == "__main__":
    if hasattr(__import__("sys").stdout, "reconfigure"):
        __import__("sys").stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
