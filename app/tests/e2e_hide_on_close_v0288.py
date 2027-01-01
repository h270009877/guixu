# -*- coding: utf-8 -*-
"""v0.28.8 端到端：真 Electron 桌面端 → 点窗口 ×（WM_CLOSE）→ 只隐藏到托盘（进程/标记/托盘都在）→ 再次启动唤起 → --gx-quit 才真正退出。

用法（在 归墟/ 目录）：
    ./app/.venv/Scripts/python.exe app/tests/e2e_hide_on_close_v0288.py

做法：假归墟服务（/api/v1/health、首页）+ 临时 userData 隔离；运行约 15 秒，会短暂出现一个测试窗口和测试托盘图标；
结束时按 PID 精确清理（绝不按进程名杀）。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESK_DIR = ROOT / "归墟桌面端"
DESK_EXE = DESK_DIR / "node_modules" / "electron" / "dist" / "electron.exe"
TITLE = "归墟 · 本地知识库"
WM_CLOSE = 0x0010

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


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/v1/health":
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"ok": True, "name": "归墟", "version": "0.9.0"}).encode("utf-8"))
        elif path in ("/", "/index.html"):
            body = ('<!doctype html><html><head><meta charset="utf-8">'
                    f'<title>{TITLE}</title></head><body style="background:#F2F2F0">'
                    '<h1 id="ok">MOCK GUIXU PAGE</h1></body></html>').encode("utf-8")
            self._send(200, "text/html; charset=utf-8", body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_a):
        pass


def windows_for_pid(pid):
    """返回某进程的顶层窗口 [{hwnd, title, visible}]（Windows）。"""
    u = ctypes.windll.user32
    out = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def _cb(hwnd, _lparam):
        n = u.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            wp = wt.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(wp))
            if wp.value == pid:
                out.append({"hwnd": int(hwnd), "title": buf.value, "visible": bool(u.IsWindowVisible(hwnd))})
        return True

    u.EnumWindows(EnumProc(_cb), 0)
    return out


def main_windows(pid):
    return [w for w in windows_for_pid(pid) if w["title"] == TITLE]


def kill_tree(pid):
    if not pid:
        return
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    except Exception:
        pass


def main():
    if os.name != "nt":
        print("SKIP E2E 仅支持 Windows（当前系统不是 Windows）")
        return 0
    if not DESK_EXE.is_file():
        check("Electron 运行时存在（归墟桌面端）", False, str(DESK_EXE))
        return summary()

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _MockHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    ud_desk = tempfile.mkdtemp(prefix="gx_hide_desk_ud_")
    probe_p = Path(ud_desk) / "tray_probe.json"
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_DESKTOP_USERDATA": ud_desk,
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_DEBUG": "1",
        "GX_DESKTOP_TRAY_PROBE": str(probe_p),
    })

    lines = []
    lock = threading.Lock()
    proc = None

    def reader(stream):
        try:
            for line in iter(stream.readline, ""):
                with lock:
                    lines.append(line.rstrip("\r\n"))
        except Exception:
            pass

    def wait_for(pred, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with lock:
                for ln in lines:
                    if pred(ln):
                        return ln
            time.sleep(0.1)
        return ""

    def snapshot():
        with lock:
            return list(lines)

    try:
        proc = subprocess.Popen([str(DESK_EXE), "."], cwd=str(DESK_DIR), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=reader, args=(proc.stdout,), daemon=True).start()
        pid = proc.pid

        l_online = wait_for(lambda s: "online:" in s, 30)
        check("E1 桌面窗口启动并连上假归墟服务（online）", bool(l_online), snapshot()[-8:])
        l_tray = wait_for(lambda s: "tray created" in s, 10)
        check("E2 托盘图标已创建（后台运行标志之一）", bool(l_tray), snapshot()[-8:])

        # 等窗口可见
        hwnd = 0
        deadline = time.time() + 15
        while time.time() < deadline:
            mw = main_windows(pid)
            vis = [w for w in mw if w["visible"]]
            if vis:
                hwnd = vis[0]["hwnd"]
                break
            time.sleep(0.2)
        check("E3 主窗口初始可见（标题「归墟 · 本地知识库」）", bool(hwnd), main_windows(pid))

        marker_p = Path(ud_desk) / "running.json"
        check("E4 已写运行标记 running.json", marker_p.exists(), str(marker_p))

        # 1) 模拟点窗口 ×（WM_CLOSE）
        if hwnd:
            ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        l_hide = wait_for(lambda s: "hide to tray" in s, 10)
        check("E5 点 ×（WM_CLOSE）被拦下 → 日志 window close → hide to tray", bool(l_hide), snapshot()[-8:])

        time.sleep(0.8)
        alive = proc.poll() is None
        vis_after = [w for w in main_windows(pid) if w["visible"]]
        check("E6 关闭后进程仍存活（后台服务 / 卷灵 / 定时任务 / 托盘都在跑）", alive, proc.poll())
        check("E7 主窗口只是隐藏（IsWindowVisible=false，窗口对象未销毁）",
              len(vis_after) == 0 and len(main_windows(pid)) >= 1, main_windows(pid))
        check("E8 运行标记 running.json 保留（卷灵仍判定主程序已打开，不会重复拉起）",
              marker_p.exists() and json.loads(marker_p.read_text(encoding="utf-8")).get("pid") == pid, marker_p)
        probe = {}
        try:
            probe = json.loads(probe_p.read_text(encoding="utf-8"))
        except Exception:
            pass
        check("E9 托盘图标仍在（探针 created=true）", probe.get("created") is True, probe)

        # 2) 再次启动主程序（等同卷灵双击 / 双击脚本）→ 唤回隐藏窗口，不新建
        subprocess.run([str(DESK_EXE), "."], cwd=str(DESK_DIR), env=env, timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        vis_back = []
        deadline = time.time() + 12
        while time.time() < deadline:
            vis_back = [w for w in main_windows(pid) if w["visible"]]
            if vis_back:
                break
            time.sleep(0.2)
        check("E10 再次启动（bringToFront）→ 隐藏窗口重新显示", len(vis_back) == 1, main_windows(pid))
        created_cnt = sum(1 for ln in snapshot() if "window created" in ln)
        check("E11 唤回是显示原窗口，不是新建窗口（日志 window created 仍 1 次）", created_cnt == 1, created_cnt)

        # 3) 只有 --gx-quit 才真正退出：进程结束 + 标记清理
        subprocess.run([str(DESK_EXE), ".", "--gx-quit"], cwd=str(DESK_DIR), env=env, timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 15
        gone = False
        while time.time() < deadline:
            if proc.poll() is not None and not marker_p.exists():
                gone = True
                break
            time.sleep(0.2)
        check("E12 「退出归墟」（--gx-quit）才真正退出：进程结束 + running.json 清理",
              gone, (proc.poll(), marker_p.exists()))
    finally:
        if proc and proc.poll() is None:
            kill_tree(proc.pid)
        try:
            srv.shutdown()
        except Exception:
            pass
        shutil.rmtree(ud_desk, ignore_errors=True)

    return summary()


if __name__ == "__main__":
    sys.exit(main())
