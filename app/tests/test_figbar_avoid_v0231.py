# -*- coding: utf-8 -*-
"""归墟 v0.23.1 · 图片悬浮工具栏避让图注 / 描述文字（静态契约 + 旧契约同步检查，不联网）：

  A1 positionFigBar 新算法关键字：按 figcaption 底边算 textBottom、上方放不下放图注下方、
     上下都放不下回退编辑区顶部（只压图片不压字）、水平居中/夹取保持不变
  A2 旧定位写法已移除：不再 `r.bottom + 10`（贴图片底边压文字）与 `let top = r.top - bh - 10`
  A3 图注编辑框打开 / 输入变高 / 取消 / 完成时都会重定位浮条（figCapOpen / figCapAbort / figCapFinish）
  A4 figCapFinish 的提交分支不再重复调用 positionFigBar（统一收在函数末尾一次）
  A5 旧契约测试 test_workspace_v017.py 的悬浮条定位断言已同步到新源码（不再断言旧公式）
  A6 定位纯逻辑单测 test_figbar_pos_v0231.js 存在且覆盖主要场景；E2E 脚本 ocr_bar_e2e.mjs 存在

运行：app/.venv/Scripts/python.exe app/tests/test_figbar_avoid_v0231.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
be = open(os.path.join(WEB, "body-edit.js"), encoding="utf-8").read()

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def seg(text, start, end):
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    if i < 0 or j < 0:
        return ""
    return text[i:j]


def main():
    pos = seg(be, "function positionFigBar() {", "  function selectFig(fig) {")
    check("A1a 按 figcaption 底边计算文字底边（含图注 / 描述编辑框），无图注时回退图片底边",
          "let textBottom = r.bottom;" in pos and "fig.querySelectorAll('figcaption')" in pos
          and "if (cr.height > 0 && cr.bottom > textBottom) textBottom = cr.bottom;" in pos, pos[:400])
    check("A1b 上方够 → 图片上方 10px；不够 → 图注下方 10px（且不超出视口）；上下都不够 → 编辑区顶部",
          all(k in pos for k in (
              "const above = r.top - bh - gap;",
              "const below = textBottom + gap;",
              "if (above >= minTop) top = above;",
              "else if (below + bh <= window.innerHeight - pad) top = below;",
              "else top = minTop;",
          )), pos[-600:])
    check("A1c 水平居中与左右夹取保持不变（left = 图片中心 - 条宽/2；夹在 8 … innerWidth-条宽-8）",
          "let left = r.left + r.width / 2 - bw / 2;" in pos
          and "left = Math.max(8, Math.min(window.innerWidth - bw - 8, left));" in pos)
    check("A1d 图片底边在编辑区顶部之上仍隐藏并关闭弹出层（原可见性判断保留）",
          "if (r.bottom < paneTop + 56 || r.top > window.innerHeight) { figBar.hidden = true; closeFigPops(); return; }" in pos)
    check("A2 旧写法已移除：不再 r.bottom + 10 贴图片底边（压住图注），也不再 let top = r.top - bh - 10",
          "r.bottom + 10" not in pos and "let top = r.top - bh - 10;" not in pos)

    abort = seg(be, "function figCapAbort() {", "  function figCapFinish(")
    check("A3a 取消编辑（figCapAbort）后重新定位浮条",
          "positionFigBar();" in abort and "st.el.remove();" in abort, abort)
    finish = seg(be, "function figCapFinish(commit, refocus) {", "  /* 在 figure 末尾挂可编辑框")
    check("A3b 编辑完成 / 取消（figCapFinish）在函数末尾统一重新定位浮条",
          "positionFigBar();" in finish and finish.rstrip().endswith("}"), finish[-500:])
    check("A4 figCapFinish 的提交分支不再重复调用 positionFigBar（统一收在末尾一次）",
          "commitSoon(); positionFigBar();" not in finish and finish.count("positionFigBar();") == 1, finish)
    opn = seg(be, "function figCapOpen(fig, mode, initial, old) {", "  function editFigAlt() {")
    check("A3c 编辑框打开时（figCapOpen 末尾）重新定位：图注变高后浮条改贴编辑框下方",
          "figCapPlaceCaret(cap, true);" in opn and opn.rstrip().endswith("positionFigBar();\n  }") or
          "cur.figCap = { fig: fig, el: cap, old: old, mode: mode, live: live };" in opn
          and "figCapPlaceCaret(cap, true);\n    positionFigBar();" in opn, opn[-300:])
    check("A3d 编辑框输入时（input 监听）重新定位：换行变高时贴在下面的浮条同步下移",
          "cap.addEventListener('input', () => {" in opn and "positionFigBar();   /* 换行让编辑框变高时，贴在下面的浮条同步下移，不盖住文字 */" in opn)

    old = open(os.path.join(HERE, "test_workspace_v017.py"), encoding="utf-8").read()
    check("A5 旧契约 test_workspace_v017.py 的悬浮条定位断言已同步（不再要求旧公式，改断言新关键字）",
          "let top = r.top - bh - 10;" not in old and "const above = r.top - bh - gap;" in old
          and "const below = textBottom + gap;" in old)

    js_unit = os.path.join(HERE, "test_figbar_pos_v0231.js")
    e2e = os.path.normpath(os.path.join(APP, "..", "..", ".workbuddy", "_e2e_v020", "ocr_bar_e2e.mjs"))
    check("A6a 定位纯逻辑单测 test_figbar_pos_v0231.js 存在并覆盖 N1–N10 场景",
          os.path.isfile(js_unit) and all(k in open(js_unit, encoding="utf-8").read() for k in
                                         ("N1 ", "N2 ", "N3 ", "N4 ", "N5 ", "N6 ", "N7 ", "N8 ", "N9 ", "N10 ")))
    if os.path.isfile(e2e):
        check("A6b 无头 Chrome E2E 脚本 ocr_bar_e2e.mjs 存在并覆盖 F1–F9",
              all(k in open(e2e, encoding="utf-8").read() for k in
                  ("F1 ", "F2 ", "F3 ", "F4 ", "F5 ", "F6 ", "F7a ", "F7b ", "F8 ", "F9 ")))
    else:
        print("SKIP A6b 私有验收脚本（.workbuddy/_e2e_v020/ocr_bar_e2e.mjs）不入库，跳过")

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
