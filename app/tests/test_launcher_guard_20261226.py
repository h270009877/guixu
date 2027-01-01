# -*- coding: utf-8 -*-
"""启动器接线守卫：启动前必须调用已安装的 fault_heal，且健康探测只认归墟。"""
from __future__ import annotations

import http.server
import importlib.util
import subprocess
import sys
import threading
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "启动归墟.bat"
WRAPPER = ROOT / "app" / "server" / "fault_heal.py"
REAL = ROOT / "app" / "server" / "services" / "fault_heal.py"
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, extra="") -> None:
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


class _Probe(http.server.BaseHTTPRequestHandler):
    status = 200
    ctype = "application/json; charset=utf-8"
    body = b"{}"

    def do_GET(self):  # noqa: N802
        self.send_response(self.__class__.status)
        self.send_header("Content-Type", self.__class__.ctype)
        self.send_header("Content-Length", str(len(self.__class__.body)))
        self.end_headers()
        try:
            self.wfile.write(self.__class__.body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_args):
        pass


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raw = LAUNCHER.read_bytes().decode("gbk")
    check("启动器仍是 GBK 文本（保留原有 Windows 双击体验）", "归墟" in raw and "\ufffd" not in raw)
    check("启动器调用真实存在的 fault_heal 预检入口并按退出码分支",
          "app\\server\\fault_heal.py preflight --port 8765" in raw
          and "HEALRC" in raw and ":already_running" in raw and ":preflight_blocked" in raw)
    check("兼容入口 app/server/fault_heal.py 存在且委托给 services/fault_heal.py",
          WRAPPER.is_file() and REAL.is_file()
          and "from services.fault_heal import main" in WRAPPER.read_text(encoding="utf-8"))
    if not WRAPPER.is_file():
        return 1

    h = subprocess.run([sys.executable, str(WRAPPER), "--help"], capture_output=True, timeout=15)
    check("兼容入口可独立执行并列出 preflight 子命令",
          h.returncode == 0 and b"preflight" in h.stdout, f"exit={h.returncode}")

    spec = importlib.util.spec_from_file_location("guxu_fault_heal_probe", str(REAL))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Probe)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cases = [
            ("404 HTML（别的网页服务）", 404, "text/html; charset=utf-8", b"<h1>404 not found</h1>", False),
            ("200 但不是 JSON", 200, "text/plain", b"hello", False),
            ("200 JSON 但服务名不是归墟", 200, "application/json", '{"ok": true, "name": "other"}'.encode(), False),
            ("200 JSON 的 ok=false", 200, "application/json", '{"ok": false, "name": "归墟"}'.encode(), False),
            ("200 JSON 缺少 name", 200, "application/json", b'{"ok": true}', False),
            ("真正的归墟 health 响应", 200, "application/json",
             '{"ok": true, "name": "归墟", "version": "0.9.0", "stats": {}}'.encode("utf-8"), True),
        ]
        for name, status, ctype, body, expected in cases:
            _Probe.status = status
            _Probe.ctype = ctype
            _Probe.body = body
            info = mod.fetch_health(port)
            ok = bool(info.get("ok")) is expected
            check("健康探测：" + name + (" → 通过" if expected else " → 拒绝"), ok, str(info))
    finally:
        server.shutdown()
        server.server_close()

    failed = [x[0] for x in checks if not x[1]]
    print(f"合计 PASS {len(checks) - len(failed)} / FAIL {len(failed)}（共 {len(checks)} 项）")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
