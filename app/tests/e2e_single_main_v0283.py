# -*- coding: utf-8 -*-
"""v0.28.3 端到端：真 Electron 卷灵 → 拉起归墟独立桌面窗口（唯一）→ 再触发只提示「软件已打开」不再多开。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/e2e_single_main_v0283.py

做法：起一个假归墟服务（/api/v1/health、/api/v1/pet/state、首页），用临时 userData 目录同时隔离
卷灵与桌面端（不碰真实 8765 / 真实窗口 / 真实配置）。运行期间会短暂出现一个测试用卷灵窗口和
一个测试用「归墟 · 本地知识库」窗口（约 12–18 秒），结束时按 PID 精确清理（绝不按进程名杀）。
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

    ud_pet = tempfile.mkdtemp(prefix="gx_single_pet_ud_")
    ud_desk = tempfile.mkdtemp(prefix="gx_single_desk_ud_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_PET_USERDATA": ud_pet,
        "GX_PET_BASEURL": base,
        "GX_PET_DEBUG": "1",
        "GX_PET_TEST_OPEN": "2200,6800",       # 模拟两次「双击卷灵打开主程序」
        "GX_DESKTOP_USERDATA": ud_desk,
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_DEBUG": "1",
    })

    lines = []
    lock = threading.Lock()
    pet_proc = None
    desk_pid = 0
    ok_all = False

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

        # 1) 第一次「双击卷灵」→ 打开主程序（此前没有主窗口）
        l1 = wait_for(lambda s: '[pet] open-main {"ok":true,"already":false' in s, 25)
        check("E1 第一次双击卷灵：拉起主程序，返回 already=false（未打开过）", bool(l1), snapshot_lines()[-8:])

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
        check("E2 主程序启动后写出运行标记 running.json（含 pid）", bool(pid1) and bool(marker.get("base") == base),
              (marker, base))

        wins = []
        deadline = time.time() + 15
        while time.time() < deadline:
            wins = [w for w in windows_for_pid(pid1) if w["title"] == TITLE and w["visible"]] if pid1 else []
            if wins:
                break
            time.sleep(0.2)
        check("E3 主程序窗口可见且标题正确（归墟 · 本地知识库）", len(wins) == 1, (pid1, wins))
        deadline = time.time() + 15
        while time.time() < deadline and not (HITS["health"] >= 1 and HITS["page"] >= 1):
            time.sleep(0.2)
        check("E4 假归墟服务确实收到健康检查与首页请求（窗口真的加载了主界面）",
              HITS["health"] >= 1 and HITS["page"] >= 1, HITS)

        # 2) 第二次「双击卷灵」→ 已有主窗口：只提示「软件已打开」，不再多开
        l2 = wait_for(lambda s: '[pet] open-main {"ok":true,"already":true' in s, 20)
        check("E5 第二次双击卷灵：识别到主程序已打开（already=true）", bool(l2), snapshot_lines()[-8:])
        try:
            j2 = json.loads(l2[l2.index("{"):])
        except Exception:
            j2 = {}
        check("E6 返回的 pid 就是第一次打开的那个主窗口", int(j2.get("pid") or 0) == pid1 and pid1 > 0, (j2, pid1))

        ln = wait_for(lambda s: "[pet] notice already" in s, 10)
        check("E7 已把「已打开」通知发给卷灵气泡（notice already → 渲染层显示「软件已打开」）", bool(ln), snapshot_lines()[-6:])

        time.sleep(2.0)   # 给第二次拉起的进程足够时间退出（若它没退出就会体现在进程数上）
        try:
            marker2 = json.loads(marker_p.read_text(encoding="utf-8"))
        except Exception:
            marker2 = {}
        check("E8 运行标记里的 pid 未被覆盖（仍是原窗口）", int(marker2.get("pid") or 0) == pid1, marker2)

        wins2 = [w for w in windows_for_pid(pid1) if w["title"] == TITLE and w["visible"]]
        check("E9 原主窗口仍只有 1 个可见窗口", len(wins2) == 1, wins2)

        # 第二次拉起的进程要自行退出（单实例锁失败即退出）：给它最多 15 秒收尾
        deadline = time.time() + 15
        now_mains = set()
        while time.time() < deadline:
            now_mains = set(desktop_main_pids()) - baseline
            if now_mains == {pid1}:
                break
            time.sleep(0.3)
        check("E10 全程只新增 1 个主程序进程（第二次双击拉起的进程已退出，没有多开）",
              now_mains == {pid1}, (sorted(now_mains), sorted(baseline), pid1))

        ok_all = all(x[1] for x in checks)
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
