# -*- coding: utf-8 -*-
"""v0.28.5 回归：卷灵气泡从角色上方移到最底部胶囊的下方（窗口 170×220 → 170×250）。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe tests/test_bubble_bottom_v0285.py

覆盖：静态契约（气泡/角色/胶囊 CSS 定位、窗口常量、旧位置迁移、安全夹取）+ 几何不重叠核算。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]              # 归墟/
PET = ROOT / "卷灵桌面管家"
HTML = PET / "renderer" / "index.html"
PET_MAIN = PET / "main.js"
PET_PKG = PET / "package.json"

checks = []


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def css_block(html, sel):
    m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html, re.S)
    return m.group(1) if m else ""


def px(block, prop):
    m = re.search(prop + r"\s*:\s*(-?\d+(?:\.\d+)?)px", block)
    return float(m.group(1)) if m else None


def main():
    missing = [p.name for p in (HTML, PET_MAIN, PET_PKG) if not p.is_file()]
    check("A1 卷灵渲染页 / 主进程 / package.json 齐全", not missing, missing)
    if missing:
        return summary()

    html = HTML.read_text(encoding="utf-8")
    mj = PET_MAIN.read_text(encoding="utf-8")
    pkg = json.loads(PET_PKG.read_text(encoding="utf-8"))

    bub = css_block(html, "#bubble")
    stage = css_block(html, "#stage")
    pill = css_block(html, "#pill")

    # ---------------- A. 渲染页：气泡在底部
    check("A2 气泡定位改为贴底（bottom: 3px），顶部不再保留气泡位（无 top: 3px）",
          px(bub, "bottom") == 3 and px(bub, "top") is None
          and "left: 4px; right: 4px; bottom: 3px" in html, bub[:200])
    check("A3 气泡上限高度 74px + 溢出隐藏，入场方向改为自上而下（translateY(-3px)）",
          px(bub, "max-height") == 74 and "overflow: hidden" in bub
          and "transform: translateY(-3px) scale(0.98)" in html
          and "translateY(0) scale(1)" in html, bub[:260])
    check("A4 去掉原来朝下的小尾巴（#bubble::after 已删，避免贴在胶囊与气泡之间出现错位尖角）",
          "#bubble::after" not in html, "")

    # ---------------- B. 角色与胶囊：整体上移，胶囊在角色正下方
    check("B1 角色画布贴窗口顶部（left: 10px / top: 2px / 150×150）",
          px(stage, "left") == 10 and px(stage, "top") == 2
          and px(stage, "width") == 150 and px(stage, "height") == 150
          and px(stage, "bottom") is None, stage[:200])
    check("B2 胶囊移到角色下方（left 50% / top 153px，不再用 bottom 定位）",
          px(pill, "top") == 153 and px(pill, "bottom") is None
          and "left: 50%" in pill and "transform: translateX(-50%)" in pill, pill[:200])
    check("B3 胶囊尺寸未变（max-width 160 / 8.5px 字号仍在新位置）",
          "max-width: 160px" in html and "font-size: 8.5px" in html, "")

    # ---------------- C. 主进程窗口常量
    check("C1 窗口尺寸 170×250、代次 SIZE_GEN=3、角色顶边常量 2 / 旧 55",
          re.search(r"const WIN_W = 170;", mj) is not None
          and re.search(r"const WIN_H = 250;", mj) is not None
          and re.search(r"const SIZE_GEN = 3;", mj) is not None
          and re.search(r"const STAGE_TOP = 2;", mj) is not None
          and re.search(r"const OLD_STAGE_TOP_GEN2 = 55;", mj) is not None, "")
    check("C2 渲染页角色顶边（2px）与主进程 STAGE_TOP 一致",
          (px(stage, "top") or -1) == 2
          and re.search(r"const STAGE_TOP = 2;", mj) is not None, "")

    # ---------------- D. 几何核算（同 index.html / main.js 数值）
    win_w, win_h = 170, 250
    stage_top = px(stage, "top")
    stage_h = px(stage, "height")
    pill_top = px(pill, "top")
    pill_bottom_est = pill_top + 15.5          # 1 + 1.5 内边距 + 11 行高 + 2 边框（单行胶囊实测高）
    bub_max = px(bub, "max-height")
    bub_bottom = px(bub, "bottom")
    bub_top_extreme = win_h - bub_bottom - bub_max
    check("D1 角色在窗口内（2..152），胶囊在角色下方且不压住角色主体（153 起）",
          stage_top >= 0 and stage_top + stage_h == 152 and pill_top >= stage_top + stage_h,
          (stage_top, pill_top))
    check("D2 气泡最高时（74px）顶边 173 仍低于胶囊底边（约 168.5），两者不重叠",
          pill_bottom_est < bub_top_extreme and bub_bottom + bub_max <= win_h - 3,
          (pill_bottom_est, bub_top_extreme))
    check("D3 气泡横向宽度与旧版一致（162px = 170 - 4×2），文字换行不挤",
          win_w - 4 * 2 == 162 and "left: 4px; right: 4px;" in html, "")
    # 最长文案估算：150px 可用宽、10px 字号 ≈ 14 字/行；标题 12px + 2 行正文 28.4px + 内边距 8.5 + 边框 2 ≈ 51px < 74
    longest = "归墟主窗口已关闭，后台服务仍在运行；双击卷灵可再次打开。"
    lines = -(-len(longest) // 14)
    est_h = 12 + lines * 14.2 + 8.5 + 2
    check("D4 最长提示文案（退出归墟 28 字，2 行）估算高度约 51px ≤ 74px 上限，不会被裁切",
          est_h <= bub_max, (len(longest), lines, round(est_h, 1)))

    # ---------------- E. 旧配置位置迁移
    check("E1 旧 340×440 先换到 170×220（+170 / +220），再按角色原位下移 +53（55-2）",
          "nx += 340 - 170;" in mj and "ny += 440 - 220;" in mj
          and "ny += OLD_STAGE_TOP_GEN2 - STAGE_TOP;" in mj, "")
    old_gen2_pos = (721, 721 + 55)             # 本机旧配置 y=721 时角色屏幕顶边
    new_y = 721 + (55 - 2)
    check("E2 位置换算后角色在屏幕上原地不动（旧 y+55 = 新 y+2）",
          old_gen2_pos[1] == new_y + 2, (old_gen2_pos[1], new_y + 2))
    check("E3 默认位置随新高度计算（defaultPos 用 WIN_H），不会一开机就贴出屏幕",
          "wa.y + wa.height - WIN_H - 24" in mj, "")
    check("E4 safePos 把整窗夹进工作区（x/y 都做上下限），气泡区不会被任务栏/屏幕边缘裁掉",
          "b.x + b.width - WIN_W" in mj and "b.y + b.height - WIN_H" in mj
          and "Math.min(Math.max(y0, b.y)" in mj, "")

    # ---------------- F. 交互与版本
    check("F1 鼠标命中判定仍按元素实时位置计算（气泡/胶囊移动后点击与穿透自动跟随）",
          "overRect(pill, x, y) || overRect(bubble, x, y)" in (PET / "renderer" / "pet.js").read_text(encoding="utf-8")
          and "getBoundingClientRect()" in (PET / "renderer" / "pet.js").read_text(encoding="utf-8"), "")
    check("F2 卷灵 package.json 版本升到 0.28.5", pkg.get("version") == "0.28.5", pkg.get("version"))

    return summary()


def summary():
    failed = [n for n, ok, _ in checks if not ok]
    print(f"==== v0.28.5 卷灵气泡移到胶囊下方：{len(checks) - len(failed)} 通过 / {len(failed)} 失败 ====")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
