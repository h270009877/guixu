# -*- coding: utf-8 -*-
"""v0.54.0 端到端：真 Electron 卷灵 + 假归墟服务 → 触发「启动服务」「全部退出」。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe app/tests/e2e_pet_quit_all_v054.py

验证：
  1) 服务在线时点「启动服务」→ 不发任何启动动作，只提示"已经在线"（日志 start-service already-online）；
  2) 点「全部退出」→ 先 POST /api/v1/system/shutdown（reason=pet-quit-all）让服务安全退出 →
     等 health 变离线（graceful=true）→ 卷灵进程自己退出。
临时 userData 隔离（卷灵 + 桌面端），不碰真实 8765 / 真实窗口 / 真实配置；结束时按 PID 精确清理。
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
PET_DIR = ROOT / "卷灵桌面管家"
PET_EXE = PET_DIR / "node_modules" / "electron" / "dist" / "electron.exe"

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


HITS = {"state": 0, "health": 0, "shutdown": []}
LOCK = threading.Lock()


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
            with LOCK:
                HITS["health"] += 1
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"ok": True, "name": "归墟", "version": "0.9.0"}).encode("utf-8"))
        elif path == "/api/v1/pet/state":
            with LOCK:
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
            body = ('<!doctype html><html><head><meta charset="utf-8"><title>归墟 · 本地知识库</title></head>'
                    '<body style="background:#F2F2F0"><h1>MOCK GUIXU PAGE</h1></body></html>').encode("utf-8")
            self._send(200, "text/html; charset=utf-8", body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n > 0 else b""
        if path == "/api/v1/system/shutdown":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                body = {}
            with LOCK:
                HITS["shutdown"].append(body)
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"ok": True, "closing": True}).encode("utf-8"))
            # 模拟服务安全退出：稍后关掉 mock 服务（health 从此连不上）
            threading.Thread(target=_shutdown_mock, daemon=True).start()
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_a):
        pass


MOCK = {"srv": None}


def _shutdown_mock():
    time.sleep(0.4)
    try:
        MOCK["srv"].shutdown()
        MOCK["srv"].server_close()
    except Exception:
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
    if not PET_EXE.is_file():
        check("卷灵 Electron 运行时存在", False, str(PET_EXE))
        return summary()

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    MOCK["srv"] = http.server.ThreadingHTTPServer(("127.0.0.1", port), _MockHandler)
    threading.Thread(target=MOCK["srv"].serve_forever, daemon=True).start()

    ud_pet = tempfile.mkdtemp(prefix="gx_quitall_pet_ud_")
    ud_desk = tempfile.mkdtemp(prefix="gx_quitall_desk_ud_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_PET_USERDATA": ud_pet,
        "GX_PET_BASEURL": base,
        "GX_PET_DEBUG": "1",
        "GX_PET_TEST_START_SERVICE": "1800",   # 1.8s：服务在线时点「启动服务」
        "GX_PET_TEST_QUIT_ALL": "4200",        # 4.2s：点「全部退出」
        "GX_DESKTOP_USERDATA": ud_desk,        # 隔离桌面端运行标记（不会误关真实窗口）
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_DEBUG": "1",
    })

    lines = []
    lock = threading.Lock()
    pet_proc = None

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

        # 1) 卷灵连上 mock 服务
        ok_state = wait_for(lambda s: HITS["state"] > 0, 15)
        check("E1 卷灵启动并连上（mock /api/v1/pet/state 被轮询）", HITS["state"] > 0, HITS)

        # 2) 服务在线时点「启动服务」→ 不发启动动作，只提示已在线
        l_on = wait_for(lambda s: "[pet] start-service already-online" in s, 15)
        check("E2 服务在线时「启动服务」→ 走 already-online 分支（不重复拉起服务）", bool(l_on), snapshot_lines()[-8:])
        check("E3 在线分支下没有拉起新服务（无 spawn-server 日志）",
              not any("[pet] spawn-server" in s for s in snapshot_lines()), snapshot_lines()[-8:])

        # 3) 点「全部退出」→ POST shutdown → 服务离线 → 卷灵退出
        l_shut = wait_for(lambda s: "[pet] quit-all done" in s, 25)
        check("E4 触发「全部退出」→ 输出 quit-all done", bool(l_shut), snapshot_lines()[-8:])
        check("E4b 日志含 graceful=true（服务是收到 shutdown 后安全退出的）",
              '"graceful":true' in (l_shut or ""), l_shut)
        with LOCK:
            shut = list(HITS["shutdown"])
        check("E5 mock 收到 POST /api/v1/system/shutdown 且 reason=pet-quit-all",
              len(shut) >= 1 and shut[-1].get("reason") == "pet-quit-all", shut)

        # 4) 卷灵进程自己退出（app.quit）
        deadline = time.time() + 12
        exited = False
        rc = None
        while time.time() < deadline:
            rc = pet_proc.poll()
            if rc is not None:
                exited = True
                break
            time.sleep(0.2)
        check("E6 全部退出后卷灵进程自行退出（app.quit）", exited, (rc, snapshot_lines()[-6:]))
        if not exited:
            kill_tree(pet_proc.pid)
    finally:
        try:
            MOCK["srv"].shutdown()
            MOCK["srv"].server_close()
        except Exception:
            pass
        if pet_proc and pet_proc.poll() is None:
            kill_tree(pet_proc.pid)
        time.sleep(0.4)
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
