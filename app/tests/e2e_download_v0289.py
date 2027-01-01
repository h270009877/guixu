# -*- coding: utf-8 -*-
"""v0.28.9 端到端：真 Electron 桌面端「下载文件设置（全局参数）」在 will-download 生效。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe app/tests/e2e_download_v0289.py

做法：起一个假归墟服务（/api/v1/health、页面、两个下载文件），临时 userData + 临时保存目录隔离。
页面里通过 preload 桥 guixuDesktop.setDownloadPrefs 同步下载设置，再点下载链接：
  ① folder + rename：两次下载同名 sample.txt → sample.txt 与 sample (1).txt 都在（自动重命名不覆盖）；
  ② folder + overwrite：两次下载 other.txt（服务端第 2 次返回不同内容）→ 只留 other.txt 且内容为第 2 次（覆盖，无 other (1).txt）。
断言主进程调试日志 `download prefs` / `download → folder` / `download done completed` 与真实落盘文件。
运行期间会短暂出现一个测试用「归墟 · 本地知识库」窗口（约 12 秒），结束时按 PID 精确清理。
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


HITS = {"other": 0}
SAVE_DIR = ""


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, ctype, body, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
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
            page = PAGE.replace("__SAVE_DIR__", json.dumps(SAVE_DIR))
            self._send(200, "text/html; charset=utf-8", page.encode("utf-8"))
        elif path == "/download/sample.txt":
            self._send(200, "application/octet-stream", b"SAMPLE-CONTENT-v1",
                       {"Content-Disposition": 'attachment; filename="sample.txt"'})
        elif path == "/download/other.txt":
            HITS["other"] += 1
            body = ("OTHER-v%d" % HITS["other"]).encode("utf-8")
            self._send(200, "application/octet-stream", body,
                       {"Content-Disposition": 'attachment; filename="other.txt"'})
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_a):
        pass


PAGE = f"""<!doctype html><html><head><meta charset="utf-8"><title>{TITLE}</title></head>
<body style="background:#F2F2F0"><h1 id="ok">MOCK GUIXU PAGE</h1>
<script>
(async function () {{
  const DIR = __SAVE_DIR__;
  const st = (m) => {{ const d = document.createElement('div'); d.id = 'st-' + m; d.textContent = m; document.body.appendChild(d); }};
  function dl(name) {{
    const a = document.createElement('a');
    a.href = '/download/' + name;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }}
  async function run() {{
    try {{
      if (!window.guixuDesktop || !window.guixuDesktop.setDownloadPrefs) {{ st('NO-BRIDGE'); return; }}
      await window.guixuDesktop.setDownloadPrefs({{ mode: 'folder', dir: DIR, conflict: 'rename', open: false }});
      st('prefs-rename-ok');
      dl('sample.txt');
      setTimeout(() => dl('sample.txt'), 900);
      setTimeout(async () => {{
        await window.guixuDesktop.setDownloadPrefs({{ mode: 'folder', dir: DIR, conflict: 'overwrite', open: false }});
        st('prefs-overwrite-ok');
        dl('other.txt');
        setTimeout(() => dl('other.txt'), 900);
      }}, 2600);
    }} catch (e) {{ st('ERR:' + (e && e.message)); }}
  }}
  setTimeout(run, 500);
}})();
</script>
</body></html>"""


def kill_tree(pid):
    if not pid:
        return
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    except Exception:
        pass


def read_text_safe(path):
    """下载写盘期间 Chromium 可能独占文件（Windows 上 read 抛 PermissionError）→ 当作尚未完成。"""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def rmtree_retry(path):
    for _ in range(12):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.3)
    shutil.rmtree(path, ignore_errors=True)


def main():
    global SAVE_DIR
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

    ud_desk = tempfile.mkdtemp(prefix="gx_dl_desk_ud_")
    SAVE_DIR = tempfile.mkdtemp(prefix="gx_dl_save_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH"):
        env.pop(k, None)
    env.update({
        "GX_DESKTOP_USERDATA": ud_desk,
        "GX_DESKTOP_BASEURL": base,
        "GX_DESKTOP_DEBUG": "1",
    })

    lines = []
    lock = threading.Lock()
    proc = None
    try:
        proc = subprocess.Popen([str(DESK_EXE), "."], cwd=str(DESK_DIR), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)

        def reader(stream):
            try:
                for line in iter(stream.readline, ""):
                    with lock:
                        lines.append(line.rstrip("\r\n"))
            except Exception:
                pass

        threading.Thread(target=reader, args=(proc.stdout,), daemon=True).start()

        def wait_for(pred, timeout):
            deadline = time.time() + timeout
            while time.time() < deadline:
                with lock:
                    for ln in lines:
                        if pred(ln):
                            return ln
                time.sleep(0.1)
            return ""

        l_online = wait_for(lambda s: "online:" in s, 30)
        check("E1 桌面窗口连上假归墟服务（online）", bool(l_online), lines[-10:])

        p_sample = Path(SAVE_DIR) / "sample.txt"
        p_sample1 = Path(SAVE_DIR) / "sample (1).txt"
        p_other = Path(SAVE_DIR) / "other.txt"
        p_other1 = Path(SAVE_DIR) / "other (1).txt"

        deadline = time.time() + 25
        ok_r = ok_o = False
        while time.time() < deadline:
            if p_sample.exists() and p_sample1.exists():
                a, b = read_text_safe(p_sample), read_text_safe(p_sample1)
                ok_r = (a == "SAMPLE-CONTENT-v1" and b == "SAMPLE-CONTENT-v1")
            if p_other.exists() and read_text_safe(p_other) == "OTHER-v2":
                ok_o = True
            if ok_r and ok_o:
                break
            time.sleep(0.25)

        with lock:
            log_all = "\n".join(lines)

        check("E2 主进程收到同步的下载设置（download prefs mode=folder 两次）",
              log_all.count("download prefs") >= 2 and '"mode":"folder"' in log_all, lines[-12:])
        check("E3 rename：两次下载 sample.txt → sample.txt 与 sample (1).txt 均存在且内容正确（不覆盖）",
              ok_r, sorted(os.listdir(SAVE_DIR)))
        check("E4 overwrite：两次下载 other.txt → 只保留 other.txt 且内容为第 2 次（覆盖）",
              ok_o and not p_other1.exists(), (p_other.exists() and read_text_safe(p_other), os.listdir(SAVE_DIR)))
        check("E5 主进程日志：download → folder 指向保存目录 + download done completed",
              "download → folder" in log_all and "download done completed" in log_all and SAVE_DIR in log_all, lines[-8:])

        # 优雅退出（复用 --gx-quit；同时清 running.json）
        subprocess.run([str(DESK_EXE), ".", "--gx-quit"], cwd=str(DESK_DIR), env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        marker_p = Path(ud_desk) / "running.json"
        deadline = time.time() + 15
        gone = False
        while time.time() < deadline:
            if proc.poll() is not None and not marker_p.exists():
                gone = True
                break
            time.sleep(0.2)
        check("E6 --gx-quit 优雅退出：进程结束且 running.json 已清理", gone, (proc.poll(), marker_p.exists()))
    finally:
        if proc and proc.poll() is None:
            kill_tree(proc.pid)
        try:
            srv.shutdown()
        except Exception:
            pass
        rmtree_retry(ud_desk)
        rmtree_retry(SAVE_DIR)

    return summary()


if __name__ == "__main__":
    sys.exit(main())
