# -*- coding: utf-8 -*-
"""v0.28.6 端到端：真 Electron 在 1440/1366/1280/1120/1024 五种窗口宽度下渲染真实页面，
确认左侧导航每一项都是整行、文字完整不截断（修复前 ≤1440 会被压成 42px，显示「工…」）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/e2e_nav_text_v0286.py

做法：起一个只读静态 HTTP 服务（指向 app/web，不需要后端接口/数据），用归墟桌面端自带的 Electron
启动隐藏窗口加载页面并量尺寸；用临时 userData 目录隔离，不碰真实窗口和配置。约 10 秒，不弹界面。
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "app" / "web"
ELECTRON = ROOT / "归墟桌面端" / "node_modules" / "electron" / "dist" / "electron.exe"
PROBE = ROOT / "app" / "tests" / "nav_text_v0286_probe.js"

LABELS = ["工作台", "全部知识", "收件箱", "关键词图谱", "活知识", "任务看板", "定时巡检",
          "技能中心", "阅读室", "智能分析", "操作日志", "回收站", "数据格式", "设置"]
WIDTHS = [1440, 1366, 1280, 1120, 1024]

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


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve_web():
    handler = functools.partial(_Quiet, directory=str(WEB))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def main():
    check("E0 归墟桌面端的 Electron 与探针脚本存在", ELECTRON.is_file() and PROBE.is_file(), (str(ELECTRON), str(PROBE)))
    if not (ELECTRON.is_file() and PROBE.is_file()):
        return summary()

    srv, port = serve_web()
    ud = tempfile.mkdtemp(prefix="gx_navtext_ud_")
    shots = tempfile.mkdtemp(prefix="gx_navtext_shots_")
    env = os.environ.copy()
    for k in ("ELECTRON_RUN_AS_NODE", "NODE_PATH", "GX_PET_USERDATA"):
        env.pop(k, None)
    env.update({
        "GX_NAV_PROBE_URL": f"http://127.0.0.1:{port}/index.html",
        "GX_NAV_PROBE_WIDTHS": ",".join(str(w) for w in WIDTHS),
        "GX_NAV_PROBE_SHOTS": shots,
    })
    cmd = [str(ELECTRON), str(PROBE), f"--user-data-dir={ud}"]
    results = {}
    try:
        p = subprocess.run(cmd, cwd=str(ROOT / "归墟桌面端"), env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        for ln in (p.stdout or "").splitlines():
            if ln.startswith("RESULT "):
                try:
                    d = json.loads(ln[7:])
                    results[int(d.get("width") or 0)] = d
                except Exception as e:
                    print("  bad RESULT line:", ln[:160], e)
    finally:
        srv.shutdown()
        shutil.rmtree(ud, ignore_errors=True)
        shutil.rmtree(shots, ignore_errors=True)

    check("E1 5 种窗口宽度都拿到测量结果", all(w in results for w in WIDTHS), sorted(results))

    for w in WIDTHS:
        d = results.get(w) or {}
        items = d.get("items") or []
        labels = [x.get("label") for x in items]
        clipped = [x.get("label") for x in items if x.get("clipped")]
        widths_ok = bool(items) and all(x["w"] == d["nav"]["w"] and x["w"] >= 140 and x["h"] == 32 for x in items)
        check(f"窗口 {w}px：导航 14 项文字完整、无一项被截断（clipped=0）",
              d.get("vw", 9999) <= w and len(items) == 14 and labels == LABELS and not clipped,
              {"vw": d.get("vw"), "n": len(items), "clipped": clipped})
        check(f"窗口 {w}px：导航项=整行宽（与 #sideNav 同宽、高度 32，不是 42px 图标钮）",
              widths_ok and d.get("nav", {}).get("w", 0) >= 140,
              {"navW": (d.get("nav") or {}).get("w"), "item0": (items[0] if items else None)})
        check(f"窗口 {w}px：侧栏宽度 174px（已按 2026-12-29 反馈收窄，把宽度让给右侧知识内容区）",
              (d.get("sidebar") or {}).get("w") == 174, (d.get("sidebar") or {}).get("w"))
        # 侧栏 2026-12-29 收窄至 174px 后，带计数的最窄文字槽为 81px（「数据格式」+「v1.0」），
        # 其次为 94px（「全部知识」+ 四位计数）；文字 4 字 50px 仍完整显示，14 项 clipped 均为 0。
        check(f"窗口 {w}px：文字槽实际宽度 ≥ 80px 且不被挤压（flex 起点左对齐；带计数时 81–94px）",
              bool(items) and all(x["txW"] >= 80 and x["justify"] == "flex-start" for x in items),
              [(x["label"], x["txW"], x["justify"]) for x in items[:3]])

    return summary()


if __name__ == "__main__":
    sys.exit(main())
