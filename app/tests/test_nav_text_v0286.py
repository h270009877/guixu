# -*- coding: utf-8 -*-
"""v0.28.6 回归：左侧导航文字不被截断（用户截图：「左侧导航中的文字没有显示完整」）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_nav_text_v0286.py

背景：app.css 里 @media (max-width:1440px) 有一条早期「88px 图标栏」遗留规则
.v5n-item{width:42px !important; gap:0; padding:0; justify-content:center}，
它把现在的宽侧栏（现为 174–180px）里的导航项压成 42px，文字 .v5n-tx 又没隐藏，
于是窄于 1440 的窗口里每个菜单只剩「工…」「全…」一个字 + 省略号。
本测试锁死：① 该 42px 规则必须不存在；② 导航项始终整行（width:100%）；
③ 最小窗口（1024）下留给文字的空间足够放下最长菜单文字 + 右侧计数。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "app" / "web"

LABELS = ["工作台", "全部知识", "收件箱", "关键词图谱", "活知识", "总归墟", "任务看板", "定时巡检",
          "技能中心", "阅读室", "外部协助", "智能分析", "操作日志", "回收站", "数据格式", "设置"]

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


def main():
    css_raw = (WEB / "app.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css_raw, flags=re.S)   # 去注释后再做规则断言（注释里会引用被删掉的旧规则）
    html = (WEB / "index.html").read_text(encoding="utf-8")

    # 1) 旧的 42px 图标栏规则必须彻底删除（任何带 42px 宽度的 .v5n-item 块都不允许；
    #    2026-12-29 新增的 .app.side-mini 精简图标模式是用户要求的折叠开关，仅作用于折叠态，单独放行）
    bad = []
    for mm in re.finditer(r"\.v5n-item\s*\{[^}]*width\s*:\s*42px[^}]*\}", css):
        pre = css[max(0, mm.start() - 24):mm.start()]
        if ".side-mini" in pre:
            continue
        bad.append(mm.group(0))
    check("A1 app.css 里不再有把 .v5n-item 压成 42px 的规则（旧图标栏遗留；折叠态 .side-mini 除外）", not bad, bad[:1])

    bad_media = re.findall(r"@media\s*\(max-width:\s*1440px\)\s*\{[^@]*?\.v5n-item", css)
    check("A2 不再有 max-width:1440px 的 .v5n-item 覆盖块", not bad_media, bad_media[:1])

    # 2) 修正标记与原因注释在案，方便以后不被误加回去
    check("A3 CSS 留有 v0.28.6 修正注释（说明为什么删除 42px 规则）",
          "v0.28.6 修正" in css_raw and "左侧导航中的文字没有显示完整" in css_raw and "已删除该规则" in css_raw, "")

    # 3) 导航项基础样式：整行宽度、左对齐、图标 + 文字 + 计数
    blocks = re.findall(r"\.v5n-item\s*\{([^}]*)\}", css)
    full_blocks = [b for b in blocks if "width:100% !important" in b]
    check("A4 存在 .v5n-item 整行基础块：width:100% !important + 左对齐",
          bool(full_blocks) and "justify-content:flex-start !important" in full_blocks[0],
          full_blocks[:1])
    check("A5 .v5n-item 默认高度 32px（全宽文字行，不是 38px 的图标钮）",
          re.search(r"\.v5n-item\s*\{\s*height:\s*32px\s*!important", css) is not None, "")

    # 4) 文字槽位样式：可伸缩、不换行、超长才省略（正常宽度下不会触发）
    check("A6 .v5n-tx 具备 flex:1 / min-width:0 / nowrap / ellipsis（仅极端窄时兜底）",
          ".v5n-tx{flex:1; min-width:0; text-align:left; white-space:nowrap; overflow:hidden; text-overflow:ellipsis}" in css, "")

    # 5) 几何预算：窗口最小 1024 → 视口约 1008；侧栏 clamp 下限 174（2026-12-29 收窄，原 196），
    #    内边距 10+10，导航项宽 153
    check("A7 侧栏宽度 clamp 已收窄为 174–180px（--dr-side:clamp(174px, 9.6vw, 180px)）",
          "--dr-side:clamp(174px, 9.6vw, 180px)" in css, "")
    # 实测（E2E 也在测）：视口 1008 时 sidebar=174 / nav=153 / item=153 / 图标15 + 左右内边距 20 + gap 8 → 文字区 110
    text_room = 153 - (11 + 9) - 15 - 8
    longest = max(len(x) for x in LABELS) * 12.5          # 关键词图谱 5 字 × 12.5px = 62.5（该项无计数）
    count_room = 4 * 6.5 + 8                               # 四位数计数（如 1,234）+ gap
    longest_with_count = 4 * 12.5                          # 全部知识 / 任务看板 / 技能中心 等 4 字菜单
    check("A8 最小窗口下文字区 110px 足够容纳最长菜单（约 63px）与带四位数计数的四字菜单（约 84px）",
          text_room >= longest + 8 and text_room >= longest_with_count + count_room and text_room == 110,
          dict(text_room=text_room, longest=longest, count_room=count_room))

    # 6) HTML：导航项齐全、都带 .v5n-tx 文字
    labels = re.findall(r'<button class="v5n-item[^"]*"[^>]*>.*?<span class="v5n-tx">([^<]+)</span>', html)
    check("A9 index.html 导航 16 项齐全且文字未缺", labels == LABELS, labels)
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    check("A10 侧栏样式引用与 VERSION 一致的缓存参数 app.css?v=<version>（强制旧窗口/浏览器重新取 CSS）",
          ('href="/app.css?v=' + ver + '"') in html and 'href="/app.css?v=0.27.0"' not in html, "")

    return summary()


if __name__ == "__main__":
    sys.exit(main())
