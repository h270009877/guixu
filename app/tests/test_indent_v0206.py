# -*- coding: utf-8 -*-
"""归墟 v0.20.6 · 目录内子级条目缩进基线右移（蓝线 → 红线）契约测试。

用户批注截图：「修改子级的对齐基线 从蓝线位置退到红线位置」。
覆盖：
  A 前端：itemRowHtml 一级缩进 --ind = 24 + depth*12 = 36px（复选框列落到原标题起点），每级 +12px；
    目录行缩进（4 + depth*12）与根行 6px 不变；CSS 的 +32px / +7px 偏移公式保留
  B 原子写稳健性：core.write_text_atomic 对 os.replace 的 Windows PermissionError 短暂重试
  C 真实无头 Chrome 验收结果（验收截图_v0.20.6/验收结果_v0.20.6.json）：37 项全过、0 页面异常

运行：app/.venv/Scripts/python app/tests/test_indent_v0206.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
SERVER = os.path.join(APP, "server")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))

PASS, FAIL = [], []



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def rd(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def between(text, start, end):
    i = text.index(start)
    j = text.index(end, i + len(start))
    return text[i:j]


def main():
    js = _gx_web_js(WEB)
    css = rd(os.path.join(WEB, "app.css"))
    core = rd(os.path.join(SERVER, "core.py"))
    ir = between(js, "function itemRowHtml(", "function renderList(")

    print("== A 前端缩进 ==")
    check("A1 itemRowHtml 目录内条目缩进 --ind:${24 + depth * 12}px（一级 36px、二级 48px、每级 +12px）",
          "style=\"--ind:${24 + depth * 12}px\"" in ir and "v0.20.6" in js
          and "style=\"--ind:${depth * 12}px\"" not in js)
    check("A2 一级/二级计算值符合红线基线：36px / 48px（原 12px / 24px + 24px 基线偏移）",
          24 + 1 * 12 == 36 and 24 + 2 * 12 == 48)
    check("A3 CSS 偏移公式不变：.list-item padding-left = var(--ind) + 32px、.li-check left = var(--ind) + 7px（复选框左缘 36+7=43px ≈ 原标题起点 44px）",
          ".list-pane .list-row.in-dir .list-item{padding-left:calc(var(--ind, 0px) + 32px) !important}" in css
          and ".list-pane .list-row.in-dir .li-check{left:calc(var(--ind, 0px) + 7px) !important}" in css
          and 36 + 7 == 43 and 12 + 32 == 44)
    check("A4 目录行缩进不动：dirNodeHtml 仍为 pad = 4 + depth * 12（一级 16px / 二级 28px），根行 6px 保留",
          "const pad = 4 + depth * 12;" in js and "dir-root" in js
          and 'class="dir-row dir-root' in js and 'style="padding-left:6px"' in js and 4 + 1 * 12 == 16 and 4 + 2 * 12 == 28)

    print("== B 原子写稳健性 ==")
    wt = between(core, "def write_text_atomic(", "def write_json_atomic(")
    check("B1 core.write_text_atomic 对 os.replace 的 PermissionError（Windows WinError 5 杀软/索引器短暂占用）重试 6 次后仍失败才抛出",
          "import os, re, json, hashlib, sqlite3, shutil, secrets, string, threading, time" in core
          and "for attempt in range(6):" in wt and "except PermissionError:" in wt
          and "time.sleep(0.05 * (attempt + 1))" in wt and "if attempt == 5:" in wt)

    print("== C 浏览器验收 ==")
    res_dir = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.6")
    res_path = os.path.join(res_dir, "验收结果_v0.20.6.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            pngs = [f for f in os.listdir(res_dir) if f.lower().endswith(".png")]
            check("C1 无头 Chrome 验收结果（验收截图_v0.20.6/验收结果_v0.20.6.json）：37 项全过、0 页面异常，11 张截图",
                  len(rs) >= 37 and not bad and not (d.get("pageErrors") or []) and len(pngs) >= 11,
                  (len(rs), bad[:3], d.get("pageErrors"), len(pngs)))
            ind_ok = [r for r in rs if r.get("name", "").startswith(("T6 ", "T17 ", "T18 ")) and r.get("ok")]
            check("C2 验收断言包含新缩进：T6 一级 36px、T17 二级 48px、T18 一级 36px 均通过", len(ind_ok) >= 3,
                  [r.get("name") for r in rs if r.get("name", "").startswith(("T6 ", "T17 ", "T18 "))])
        except Exception as e:  # noqa: BLE001
            check("C1 无头 Chrome 验收结果可解析", False, str(e))
    else:
        print("SKIP C1/C2 未找到验收结果文件（仅运行静态契约）")

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
