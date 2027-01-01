# -*- coding: utf-8 -*-
"""v0.28.4 端到端：真 Electron 卷灵 → 打开唯一归墟桌面窗口 → 触发「退出归墟」→ 窗口优雅退出、标记清理；再次触发提示「没打开」。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/e2e_quit_main_v0284.py

做法：起一个假归墟服务（/api/v1/health、/api/v1/pet/state、首页），用临时 userData 目录同时隔离
卷灵与桌面端（不碰真实 8765 / 真实窗口 / 真实配置）。运行期间会短暂出现一个测试用卷灵窗口和
一个测试用「归墟 · 本地知识库」窗口（约 25–30 秒），结束时按 PID 精确清理（绝不按进程名杀）。
"""
from __future__ import annotations

import base64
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
PET_DIR = ROOT / "卷灵桌面管家"
DESK_DIR = ROOT / "归墟桌面端"
PET_EXE = PET_DIR / "node_modules" / "electron" / "dist" / "electron.exe"
DESK_EXE = DESK_DIR / "node_modules" / "electron" / "dist" / "electron.exe"
TITLE = "归墟 · 本地知识库"

checks = []


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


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


HITS = {"health": 0, "page": 0, "state": 0}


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
            HITS["health"] += 1
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"ok": True, "name": "归墟", "version": "0.9.0"}).encode("utf-8"))
        elif path == "/api/v1/pet/state":
            HITS["state"] += 1
            now = time.time()
            payload = {
                "ok": True, "name": "卷灵", "at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "now_ms": int(now * 1000), "seq": 1,
                "server": {"version": "0.9.0", "started_at": "2026-12-28T10:00:00+08:00", "uptime_s": 60,
                           "library": {"id": "lib_test", "name": "测试库"}},
                "busy": None,
                "alerts": {"pending_candidates": 0, "orphan_atoms": 0, "unresolved_faults": 0},
                "events": [],
            }
            self._send(200, "application/json; charset=utf-8", json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        elif path in ("/", "/index.html"):
            HITS["page"] += 1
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


def ps_encoded(cmd, timeout=30):
    enc = base64.b64encode(cmd.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return (r.stdout or "").strip()


def desktop_main_pids():
    """当前所有「归墟桌面端」Electron 主进程 pid（不含 --type= 子进程）。"""
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name='electron.exe'\" | "
           "Where-Object { $_.CommandLine -like '*归墟桌面端*' -and $_.CommandLine -notlike '*--type=*' } | "
           "ForEach-Object { $_.ProcessId }")
    out = ps_encoded(cmd)
    pids = []
    for line in out.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return pids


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
    if not (PET_EXE.is_file() and DESK_EXE.is_file()):
        check("Electron 运行时齐全（卷灵 + 桌面端）", False, (str(PET_EXE), str(DESK_EXE)))
        return summary()

    baseline = set(desktop_main_pids())     # 真实在跑的归墟桌面窗口（如有）先排除

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _MockHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    ud_pet = tempfile.mkdtemp(prefix="gx_quit_pet_ud_")
    ud_desk = tempfile.mkdtemp(prefix="gx_quit_desk_ud_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_PET_USERDATA": ud_pet,
        "GX_PET_BASEURL": base,
        "GX_PET_DEBUG": "1",
        "GX_PET_TEST_OPEN": "2200",            # 2.2 秒：模拟双击卷灵打开主程序
        "GX_PET_TEST_QUIT": "18000,25000",     # 18 秒：退出归墟；25 秒：主窗口已关，再点一次应提示「没有打开」
        "GX_DESKTOP_USERDATA": ud_desk,
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_DEBUG": "1",
    })

    lines = []
    lock = threading.Lock()
    pet_proc = None
    desk_pid = 0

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

    def snapshot_lines():
        with lock:
            return list(lines)

    try:
        pet_proc = subprocess.Popen([str(PET_EXE), str(PET_DIR)], cwd=str(PET_DIR), env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=reader, args=(pet_proc.stdout,), daemon=True).start()

        # 1) 先打开主程序（沿用 v0.28.3 的流程）
        l1 = wait_for(lambda s: '[pet] open-main {"ok":true,"already":false' in s, 25)
        check("E1 卷灵打开主程序成功（already=false）", bool(l1), snapshot_lines()[-8:])

        marker_p = Path(ud_desk) / "running.json"
        deadline = time.time() + 15
        marker = None
        while time.time() < deadline:
            try:
                marker = json.loads(marker_p.read_text(encoding="utf-8"))
                if marker.get("pid"):
                    break
            except Exception:
                marker = None
            time.sleep(0.15)
        pid1 = int(marker["pid"]) if marker and marker.get("pid") else 0
        desk_pid = pid1
        check("E2 主程序写出运行标记 running.json（pid / version=0.28.x）",
              bool(pid1) and str(marker.get("version") or "") == _ver, marker)

        wins = []
        deadline = time.time() + 15
        while time.time() < deadline:
            wins = [w for w in windows_for_pid(pid1) if w["title"] == TITLE and w["visible"]] if pid1 else []
            if wins:
                break
            time.sleep(0.2)
        check("E3 主程序窗口可见且标题正确（归墟 · 本地知识库）", len(wins) == 1, (pid1, wins))

        # 2) 到点触发「退出归墟」：应优雅退出原主窗口
        lq = wait_for(lambda s: '[pet] quit-main {"ok":true,"running":true,"closed":true' in s, 30)
        check("E4 触发「退出归墟」：返回 ok=true / running=true / closed=true", bool(lq), snapshot_lines()[-10:])
        try:
            jq = json.loads(lq[lq.index("{"):])
        except Exception:
            jq = {}
        check("E5 退出的是刚才那个主窗口 pid", int(jq.get("pid") or 0) == pid1 and pid1 > 0, (jq, pid1))
        check("E6 先发 quitting 再发 quit 通知给气泡（「正在退出归墟…」→「已退出归墟」）",
              bool(wait_for(lambda s: "[pet] notice quitting" in s, 5))
              and bool(wait_for(lambda s: "[pet] notice quit" in s, 10)),
              snapshot_lines()[-6:])

        # 3) 主窗口进程确实退出、窗口消失、running.json 被优雅清理
        deadline = time.time() + 12
        now_mains = set()
        while time.time() < deadline:
            now_mains = set(desktop_main_pids()) - baseline
            if pid1 not in now_mains:
                break
            time.sleep(0.25)
        check("E7 主程序进程已退出（不再有该 pid 的桌面端主进程）", pid1 not in now_mains,
              (sorted(now_mains), pid1))
        wins_after = [w for w in windows_for_pid(pid1) if w["title"] == TITLE and w["visible"]]
        check("E8 主窗口已从桌面消失", len(wins_after) == 0, wins_after)

        deadline = time.time() + 10
        marker_gone = False
        while time.time() < deadline:
            if not marker_p.exists():
                marker_gone = True
                break
            time.sleep(0.15)
        check("E9 运行标记 running.json 已被 will-quit 清理（优雅退出而非强杀）", marker_gone,
              marker_p.exists())

        # 4) 主窗口已关：再点「退出归墟」→ 提示「归墟没有打开」，不新开窗口
        lq2 = wait_for(lambda s: '[pet] quit-main {"ok":true,"running":false,"closed":false' in s, 25)
        check("E10 主窗口已关时再点「退出归墟」：running=false / closed=false（不启动任何进程）", bool(lq2),
              snapshot_lines()[-8:])
        check("E11 气泡收到 quit-none 通知（渲染层显示「归墟没有打开」）",
              bool(wait_for(lambda s: "[pet] notice quit-none" in s, 8)), snapshot_lines()[-6:])
        time.sleep(1.5)
        now_mains2 = set(desktop_main_pids()) - baseline
        check("E12 全程结束后没有残留/新增任何桌面端主进程（没被「退出」重新拉起）",
              not now_mains2, sorted(now_mains2))
    finally:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
        if pet_proc and pet_proc.poll() is None:
            kill_tree(pet_proc.pid)
        kill_tree(desk_pid)
        time.sleep(0.5)
        for _ in range(3):
            try:
                shutil.rmtree(ud_pet, ignore_errors=True)
                shutil.rmtree(ud_desk, ignore_errors=True)
                break
            except Exception:
                time.sleep(0.4)

    return summary()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
