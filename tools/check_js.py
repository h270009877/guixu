#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 前端 / 桌面端 JS 语法检查（逐个文件 node --check，CI 与本地同款）。

用法（仓库根目录）：
  python tools/check_js.py                # 用 PATH 里的 node
  python tools/check_js.py --node <路径>  # 指定 node 可执行文件

范围：app/web 下的一方可读源码（*.js 与 modules/*.js，排除 vendor / dist）、
      归墟桌面端 三个主进程文件、plugins 浏览器扩展脚本。
"""
import argparse
import os
import shutil
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def collect():
    out = []
    web = os.path.join(ROOT, "app", "web")
    for name in sorted(os.listdir(web)):
        if name.endswith(".js"):
            out.append(os.path.join(web, name))
    mod = os.path.join(web, "modules")
    if os.path.isdir(mod):
        for name in sorted(os.listdir(mod)):
            if name.endswith(".js"):
                out.append(os.path.join(mod, name))
    desk = os.path.join(ROOT, "归墟桌面端")
    for name in ("main.js", "preload.js"):
        p = os.path.join(desk, name)
        if os.path.isfile(p):
            out.append(p)
    ext = os.path.join(ROOT, "app", "extension")
    if os.path.isdir(ext):
        for name in sorted(os.listdir(ext)):
            if name.endswith(".js"):
                out.append(os.path.join(ext, name))
    plugs = os.path.join(ROOT, "plugins")
    if os.path.isdir(plugs):
        for sub in sorted(os.listdir(plugs)):
            for sub2 in ("renderer", "background", "scripts"):
                d = os.path.join(plugs, sub, sub2)
                if os.path.isdir(d):
                    for name in sorted(os.listdir(d)):
                        if name.endswith(".js"):
                            out.append(os.path.join(d, name))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=os.environ.get("GX_NODE") or shutil.which("node") or "node")
    args = ap.parse_args()
    files = collect()
    bad = []
    for f in files:
        r = subprocess.run([args.node, "--check", f], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            bad.append((os.path.relpath(f, ROOT), (r.stderr or "").strip()[:500]))
    for rel, err in bad:
        print("FAIL %s\n%s" % (rel, err))
    print("==== %d 个 JS 文件：通过 %d，失败 %d ====" % (len(files), len(files) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
