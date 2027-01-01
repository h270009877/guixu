#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 自有源码版权头检查 / 补齐。

用法：
  python tools/check_headers.py --check   # 校验（CI 与测试用）：缺失则列出文件并返回 1
  python tools/check_headers.py --fix     # 为缺失文件补上统一的版权与 SPDX 头（幂等）

范围：仓库内归墟自有的 Python / JavaScript 源码（不含第三方 vendor、构建产物、测试与脚本）。
第三方组件（simple-mind-map、books-kb 上游技能等）保留其原有版权头，不在本工具处理范围内。
"""
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPDX = "SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0"
COPYRIGHT = "Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>"
PY_HEADER = ["# " + COPYRIGHT, "# " + SPDX]
JS_HEADER = ["/* " + COPYRIGHT, " * " + SPDX + " */"]

EXCLUDE_DIRS = {"__pycache__", "node_modules", "dist", "vendor", ".venv", "venv", ".git", ".tmp_split"}

# (相对路径或目录, 扩展名, 语言)
TARGETS = [
    ("app/server", ".py", "py"),
    ("app/tools", ".py", "py"),
    ("tools", ".py", "py"),
    ("plugins/books-kb/engine", ".py", "py"),
    ("plugins/qa-extract/helper", ".py", "py"),
    ("app/web", ".js", "js"),
    ("plugins/qa-extract", ".js", "js"),
    ("归墟桌面端", ".js", "js"),
    ("卷灵桌面管家", ".js", "js"),
]


def _iter_files():
    seen = set()
    for rel, ext, lang in TARGETS:
        base = os.path.join(ROOT, rel)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for fn in sorted(filenames):
                if not fn.endswith(ext):
                    continue
                full = os.path.join(dirpath, fn)
                # plugins/qa-extract 只收主进程 / 预加载 / 渲染层源码，跳过测试与依赖
                norm = os.path.relpath(full, ROOT).replace("\\", "/")
                if "/node_modules/" in norm or norm.endswith(".min.js") or "/tests/" in norm:
                    continue
                if full in seen:
                    continue
                seen.add(full)
                yield full, lang


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def has_header(text):
    return SPDX in text and "jimmy-白石" in text and "https://github.com/h270009877/" in text


def add_header(text, lang):
    lines = text.split("\n")
    if lang == "js":
        header = JS_HEADER
        insert_at = 0
        if lines and lines[0].startswith("#!"):
            insert_at = 1
        return "\n".join(lines[:insert_at] + header + lines[insert_at:])
    header = PY_HEADER
    insert_at = 0
    if lines and lines[0].startswith("#!"):
        insert_at = 1
    # 保留编码声明在前两行（PEP 263）
    for i in range(insert_at, min(insert_at + 2, len(lines))):
        if "coding" in lines[i] and lines[i].lstrip().startswith("#"):
            insert_at = i + 1
            break
    return "\n".join(lines[:insert_at] + header + lines[insert_at:])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    do_fix = "--fix" in argv
    missing = []
    total = 0
    for full, lang in _iter_files():
        total += 1
        try:
            text = _read(full)
        except (OSError, UnicodeDecodeError) as e:
            print("读取失败：%s（%s）" % (os.path.relpath(full, ROOT), e))
            continue
        if has_header(text):
            continue
        rel = os.path.relpath(full, ROOT).replace("\\", "/")
        missing.append(rel)
        if do_fix:
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write(add_header(text, lang))
    if do_fix:
        print("已为 %d / %d 个源文件补齐版权头" % (len(missing), total))
        return 0
    if missing:
        print("以下 %d / %d 个源文件缺少版权头（运行 python tools/check_headers.py --fix 补齐）：" % (len(missing), total))
        for rel in missing:
            print("  - " + rel)
        return 1
    print("版权头齐全：%d / %d 个自有源文件" % (total, total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
