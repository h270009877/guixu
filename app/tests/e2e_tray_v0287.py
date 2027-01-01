# -*- coding: utf-8 -*-
"""v0.28.7 端到端：真 Electron 桌面端启动 → 通知栏托盘图标创建 → 右键菜单结构 / 悬停提示随服务状态更新 → 优雅退出。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/e2e_tray_v0287.py

做法：起一个假归墟服务（/api/v1/health、首页），用临时 userData 目录隔离（不碰真实 8765 / 真实窗口 / 真实配置）。
运行期间会短暂出现一个测试用「归墟 · 本地知识库」窗口和一个测试托盘的归墟图标（约 10 秒），结束时按 PID 精确清理。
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
DESK_DIR = ROOT / "归墟桌面端"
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


HITS = {"health": 0, "page": 0}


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

    ud_desk = tempfile.mkdtemp(prefix="gx_tray_desk_ud_")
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

    try:
        proc = subprocess.Popen([str(DESK_EXE), "."], cwd=str(DESK_DIR), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=reader, args=(proc.stdout,), daemon=True).start()

        # 1) 主窗口起来了
        l_online = wait_for(lambda s: "online:" in s, 30)
        check("E1 桌面窗口连上假归墟服务（online）", bool(l_online), lines[-10:])
        pid = proc.pid

        # 2) 托盘创建日志
        l_tray = wait_for(lambda s: "tray created" in s, 10)
        check("E2 主进程日志出现 tray created（系统托盘图标创建成功，无异常）", bool(l_tray), lines[-10:])

        # 3) 探针：在线状态下的托盘状态
        probe = None
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                j = json.loads(probe_p.read_text(encoding="utf-8"))
                if j.get("phase") == "online":
                    probe = j
                    break
            except Exception:
                pass
            time.sleep(0.15)
        check("E3 托盘探针文件生成，created=true 且 phase=online",
              bool(probe) and probe.get("created") is True and probe.get("phase") == "online", probe)
        probe = probe or {}
        menu = probe.get("menu") or []
        need = ["归墟 · 本地知识库", "服务状态：已连接", "显示归墟窗口", "刷新界面", "在浏览器中打开",
                "打开数据文件夹", "关于归墟", "退出归墟"]
        miss = [x for x in need if not any(str(m).startswith(x) for m in menu)]
        check("E4 右键菜单条目齐全且含「服务状态：已连接」", not miss, (miss, menu))
        check("E5 菜单最后一项是「退出归墟」", bool(menu) and menu[-1] == "退出归墟", menu[-2:])
        check("E6 悬停提示为「归墟 · 本地知识库（运行中）」",
              probe.get("tooltip") == "归墟 · 本地知识库（运行中）", probe.get("tooltip"))

        # 4) 用 --gx-quit 优雅退出（顺带验证托盘退出路径同一套清理：running.json 删除）
        marker_p = Path(ud_desk) / "running.json"
        subprocess.run([str(DESK_EXE), ".", "--gx-quit"], cwd=str(DESK_DIR), env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        deadline = time.time() + 15
        gone = False
        while time.time() < deadline:
            if proc.poll() is not None and not marker_p.exists():
                gone = True
                break
            time.sleep(0.2)
        check("E7 --gx-quit 优雅退出：进程结束且 running.json 已清理", gone, (proc.poll(), marker_p.exists()))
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
