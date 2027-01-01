#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 版本号工具（单一版本来源 = 仓库根目录 VERSION）。

用法（在仓库根目录执行）：
  python tools/bump_version.py --check        # 只校验各落点是否与 VERSION 一致（CI 用）
  python tools/bump_version.py 0.31.0          # 把 VERSION 改成 0.31.0，并同步所有落点
  python tools/bump_version.py --set 0.31.0    # 同上

落点：
  VERSION                                   产品版本（唯一来源）
  app/web/index.html                        核心静态资源 ?v=（app.css / app.js / fault-panel.css / fault-panel.js）
  app/server/config.py                      _FALLBACK_VERSION（VERSION 缺失时兜底）
  归墟桌面端/package.json                    "version" 与 build.win 的 fileVersion / productVersion

说明：历史说明文档与旧测试里的 v0.xx 是开发迭代批次号，不由本脚本改写。
"""
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(ROOT, "VERSION")
INDEX_FILE = os.path.join(ROOT, "app", "web", "index.html")
CONFIG_FILE = os.path.join(ROOT, "app", "server", "config.py")
PKG_FILE = os.path.join(ROOT, "归墟桌面端", "package.json")

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
INDEX_ASSETS = ("app.css", "app.js", "fault-panel.css", "fault-panel.js")


def read_version():
    with open(VERSION_FILE, "r", encoding="utf-8") as f:
        return f.read().strip()


def _index_versions(html):
    out = {}
    for name in INDEX_ASSETS:
        m = re.search(r'(?:href|src)="/%s\?v=([^"]+)"' % re.escape(name), html)
        out[name] = m.group(1) if m else None
    return out


def collect():
    """返回 {落点: 当前值}，用于校验 / 同步。"""
    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        idx = _index_versions(f.read())
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        m = re.search(r'_FALLBACK_VERSION\s*=\s*"([^"]+)"', f.read())
        fallback = m.group(1) if m else None
    with open(PKG_FILE, "r", encoding="utf-8") as f:
        pkg = json.load(f)
    win = (pkg.get("build") or {}).get("win") or {}
    return {
        "VERSION": read_version(),
        "index.html:app.css": idx.get("app.css"),
        "index.html:app.js": idx.get("app.js"),
        "index.html:fault-panel.css": idx.get("fault-panel.css"),
        "index.html:fault-panel.js": idx.get("fault-panel.js"),
        "app/server/config.py:_FALLBACK_VERSION": fallback,
        "归墟桌面端/package.json": pkg.get("version"),
        "归墟桌面端/package.json:build.win.fileVersion": win.get("fileVersion"),
        "归墟桌面端/package.json:build.win.productVersion": win.get("productVersion"),
    }


def check():
    vals = collect()
    ref = vals["VERSION"]
    bad = [(k, v) for k, v in vals.items() if v != ref]
    if bad:
        print("版本号不一致（基准 VERSION=%s）：" % ref)
        for k, v in bad:
            print("  - %s = %s" % (k, v))
        return 1
    print("版本号一致：%s（%d 个落点）" % (ref, len(vals)))
    return 0


def write_version(new):
    if not SEMVER.match(new):
        print("版本格式必须是 主.次.修（如 0.31.0）：", new)
        return 1
    # 1) VERSION
    with open(VERSION_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(new + "\n")
    # 2) index.html 的四个核心资源
    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        html = f.read()
    for name in INDEX_ASSETS:
        html = re.sub(r'((?:href|src)="/%s\?v=)[^"]+(")' % re.escape(name), lambda m: m.group(1) + new + m.group(2), html)
    with open(INDEX_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    # 3) config.py 兜底常量
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = f.read()
    cfg = re.sub(r'(_FALLBACK_VERSION\s*=\s*")[^"]+(")', lambda m: m.group(1) + new + m.group(2), cfg, count=1)
    with open(CONFIG_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(cfg)
    # 4) 桌面端 package.json（保持 2 空格缩进）
    with open(PKG_FILE, "r", encoding="utf-8") as f:
        pkg = json.load(f)
    pkg["version"] = new
    win = pkg.setdefault("build", {}).setdefault("win", {})
    for key in ("fileVersion", "productVersion"):
        if key in win:
            win[key] = new
    with open(PKG_FILE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pkg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已把版本号同步为 %s" % new)
    return check()


def main(argv):
    if not argv or argv[0] in ("--check", "check"):
        return check()
    if argv[0] == "--set":
        argv = argv[1:]
    if len(argv) != 1:
        print(__doc__)
        return 2
    return write_version(argv[0])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
