# -*- coding: utf-8 -*-
"""v0.28.2 端到端：真 Electron 窗口 + 假归墟服务（不碰真实 8765 / 真实数据 / 真实窗口配置）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/e2e_desktop_shell_v0282.py

流程：空闲端口起假服务前先开窗口 → 等待页「正在打开」→ 4.5 秒后切「没有响应」→ 启动假服务 → 窗口自动进入页面
      → 校验可见窗口（标题/尺寸/进程号）→ 单实例二次启动快速退出 → 收尾清理。
说明：运行期间会短暂弹出一个「归墟 · 本地知识库」测试窗口（约 10–15 秒）。
"""
from __future__ import annotations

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
DESK = ROOT / "归墟桌面端"
EXE = DESK / "node_modules" / "electron" / "dist" / "electron.exe"
TITLE = "归墟 · 本地知识库"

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


HITS = {"health": 0, "page": 0}


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/v1/health":
            HITS["health"] += 1
            body = json.dumps({"ok": True, "name": "归墟", "version": "0.9.0"}).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif path in ("/", "/index.html"):
            HITS["page"] += 1
            body = ('<!doctype html><html><head><meta charset="utf-8">'
                    f'<title>{TITLE}</title></head><body style="background:#F2F2F0">'
                    '<h1 id="ok">MOCK GUIXU PAGE</h1></body></html>').encode("utf-8")
            ctype = "text/html; charset=utf-8"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_a):
        pass


def windows_for_pid(pid):
    """返回某进程的顶层窗口 [{title, rect, visible}]（Windows）。"""
    import ctypes
    import ctypes.wintypes as wt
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
                r = wt.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                out.append({"title": buf.value, "rect": (r.left, r.top, r.right, r.bottom),
                            "visible": bool(u.IsWindowVisible(hwnd))})
        return True

    u.EnumWindows(EnumProc(_cb), 0)
    return out


def main():
    if os.name != "nt":
        print("SKIP E2E 仅支持 Windows（当前系统不是 Windows）")
        return 0
    if not EXE.is_file():
        check("Electron 运行时存在", False, str(EXE))
        return summary()

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    ud = tempfile.mkdtemp(prefix="gx_desk_e2e_ud_")
    shot_dir = tempfile.mkdtemp(prefix="gx_desk_e2e_shot_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_DESKTOP_DEBUG": "1",
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_USERDATA": ud,
        "GX_DESKTOP_SHOT_DIR": shot_dir,
        "GX_DESKTOP_SHOT_MS": "800",
    })

    lines = []
    lock = threading.Lock()
    proc = None
    srv = None
    ok_all = False

    def reader(stream):
        try:
            for line in iter(stream.readline, ""):
                line = line.rstrip("\r\n")
                with lock:
                    lines.append(line)
        except Exception:
            pass

    def wait_line(sub, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with lock:
                for ln in lines:
                    if sub in ln:
                        return ln
            time.sleep(0.1)
        return ""

    def has_line(sub):
        with lock:
            return any(sub in ln for ln in lines)

    try:
        proc = subprocess.Popen([str(EXE), str(DESK)], cwd=str(DESK), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=reader, args=(proc.stdout,), daemon=True).start()

        l_boot = wait_line("showWaitPage boot", 15)
        check("E1 启动先显示本地等待页（boot）", bool(l_boot), lines[-5:])
        l_off = wait_line("showWaitPage offline", 15)
        check("E2 服务没起：约 4.5 秒后切成「归墟本地服务没有响应」（offline）", bool(l_off), lines[-5:])
        check("E3 离线期间没有误进入页面", not has_line("online:"), [l for l in lines if "online:" in l])

        # 窗口应在离线阶段就可见（标题 + 属于本测试进程）
        wins = [w for w in windows_for_pid(proc.pid) if w["title"] == TITLE]
        check("E4 离线等待窗口已可见（标题正确、属于测试进程）",
              any(w["visible"] for w in wins), windows_for_pid(proc.pid))

        # 启动假归墟服务
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _MockHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        l_on = wait_line("online:", 15)
        check("E5 服务起来后窗口自动进入（online 日志）",
              bool(l_on) and f"127.0.0.1:{port}" in l_on, lines[-6:])
        check("E6 假服务确实收到了 health 与首页请求", HITS["health"] >= 1 and HITS["page"] >= 1, HITS)

        time.sleep(0.8)
        wins = [w for w in windows_for_pid(proc.pid) if w["title"] == TITLE and w["visible"]]
        good = None
        for w in wins:
            l, t, r, b = w["rect"]
            ww, hh = r - l, b - t
            ratio = (ww / hh) if hh else 0
            if ww >= 1024 and abs(ratio - 1500 / 920) < 0.04:
                good = (ww, hh, ratio)
        check("E7 可见独立窗口尺寸符合默认 1500×920（含标题栏，按屏幕缩放等比）",
              bool(good) and len(wins) == 1, (wins, good))

        meta_files = sorted(Path(shot_dir).glob("*.png"))
        check("E8 调试截图正常产出（窗口真实渲染）", len(meta_files) >= 1, meta_files[:3])

        # 单实例：同一个 userData 再启动一次应快速退出，不产生第二个窗口
        t0 = time.time()
        try:
            r2 = subprocess.run([str(EXE), str(DESK)], cwd=str(DESK), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            rc2 = r2.returncode
            fast = time.time() - t0 < 12
        except subprocess.TimeoutExpired:
            rc2, fast = -999, False
        wins2 = [w for w in windows_for_pid(proc.pid) if w["title"] == TITLE and w["visible"]]
        check("E9 单实例：第二次启动快速退出（rc=0）且窗口仍只有 1 个",
              rc2 == 0 and fast and len(wins2) == 1 and proc.poll() is None,
              (rc2, round(time.time() - t0, 1), len(wins2), proc.poll()))

        ok_all = all(x[1] for x in checks)
    finally:
        try:
            if srv:
                srv.shutdown()
                srv.server_close()
        except Exception:
            pass
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        time.sleep(0.4)
        for _ in range(3):
            try:
                shutil.rmtree(ud, ignore_errors=True)
                shutil.rmtree(shot_dir, ignore_errors=True)
                break
            except Exception:
                time.sleep(0.4)

    rc = summary()
    return rc


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
