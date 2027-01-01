# -*- coding: utf-8 -*-
"""归墟 v0.23.2 · 图片图注（图片下方文字描述）随时可点击编辑（静态契约检查，不联网）：

  A1 点击图注文字直接进入编辑：article click 先把 figcaption.fig-cap-live 分支放在选图分支之前，
     选中图片后调用 editFigCaptionAt(cf, e.clientX, e.clientY)
  A2 editFigCaptionAt / figCapCaretAtPoint 按点击坐标定位光标（caretRangeFromPoint / caretPositionFromPoint），
     落点不在编辑框内回退到末尾；打开编辑框后仍聚焦并选中
  A3 mousedown 落在图注文字上时编辑态 preventDefault，避免浏览器先把光标落进原子图块
  A4 工具栏新增「图注」按钮（data-fig="cap"，位于 OCR 之后、对齐之前），onFigBarClick 处理 act==='cap'
  A5 可编辑提示：figCapSetLive 写 title；figCapInitHints 在 mount 编辑态调用；app.css 编辑态图注 cursor:text + 悬停高亮
  A6 原有契约不破坏：序列化 gx-cap / 占位提示 / OCR 按钮 / 描述编辑 / 对外 API 增补 editAt
  A7 E2E 脚本与验收结果存在

运行：app/.venv/Scripts/python.exe app/tests/test_caption_edit_v0232.py
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))
be = open(os.path.join(WEB, "body-edit.js"), encoding="utf-8").read()
css = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()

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
    # A1 点击图注文字 → 选中图片并打开图注编辑框（分支必须在选图分支之前）
    click_seg = seg(be, "articleEl.addEventListener('click', e => {", "inst.onSelChange = onSelChange;")
    cap_i = click_seg.find("closest('figcaption.fig-cap-live')")
    fig_i = click_seg.find("const fig = e.target && e.target.closest ? e.target.closest('figure.md-figure') : null;")
    check("A1a 点击图注分支存在且位于选图分支之前（不会被选图逻辑吞掉点击）",
          0 < cap_i < fig_i, (cap_i, fig_i))
    cap_branch = click_seg[cap_i:fig_i] if 0 < cap_i < fig_i else ""
    check("A1b 点击图注 → selectFig(cf) 后 editFigCaptionAt(cf, e.clientX, e.clientY)，并阻止默认行为",
          all(k in cap_branch for k in (
              "const cf = capHit.closest('figure.md-figure');",
              "e.preventDefault();",
              "selectFig(cf);",
              "editFigCaptionAt(cf, e.clientX, e.clientY);")), cap_branch[:400])

    # A2 按点击坐标定位光标
    fn = seg(be, "function figCapCaretAtPoint(cap, x, y) {", "function editFigCaptionAt(fig, x, y) {")
    check("A2a figCapCaretAtPoint：用 caretRangeFromPoint / caretPositionFromPoint 取点击点光标，且校验落在编辑框内",
          all(k in fn for k in (
              "function figCapCaretAtPoint(cap, x, y) {",
              "document.caretRangeFromPoint(x, y)",
              "document.caretPositionFromPoint(x, y)",
              "cap.contains(rng.startContainer)",
              "sel.removeAllRanges(); sel.addRange(rng);",
              "cur.lastRange = null;")), fn[:500])
    at_fn = seg(be, "function editFigCaptionAt(fig, x, y) {", "/* v0.23.0：图片「OCR」")
    check("A2b editFigCaptionAt：先 editFigCaption 打开编辑框，点不到就把光标放末尾",
          all(k in at_fn for k in (
              "if (!editFigCaption(fig)) return false;",
              "const cap = cur && cur.figCap && cur.figCap.el;",
              "if (!figCapCaretAtPoint(cap, x, y)) figCapPlaceCaret(cap, true);")), at_fn[:400])

    # A3 mousedown 落在图注文字上：编辑态拦截默认行为
    down = seg(be, "inst.onDocDown = (e) => {", "inst.onKeyDown = (e) => {")
    check("A3 onDocDown：编辑态点图注文字 mousedown preventDefault（只拦图注文字、不拦浮条/弹层/只读）",
          "const capDown = e.target && e.target.closest ? e.target.closest('figcaption.fig-cap-live') : null;" in down
          and "if (capDown && !cur.readonly && e.button === 0) { e.preventDefault(); }" in down, down[-500:])

    # A4 工具栏「图注」按钮
    bar_html = seg(be, "const FIG_BAR_HTML =", "/* ---------- 图片属性（DOM <-> Markdown 注释行） ---------- */")
    ocr_i = bar_html.find('data-fig="ocr"')
    cap_btn_i = bar_html.find('data-fig="cap"')
    align_i = bar_html.find('data-fig="align"')
    cap_btn = bar_html[cap_btn_i:cap_btn_i + 520] if cap_btn_i >= 0 else ""
    check("A4a 悬浮条有「图注」按钮：位于 OCR 之后、对齐之前，带文字标签与「可直接点击」提示",
          0 < ocr_i < cap_btn_i < align_i and '<span>图注</span>' in cap_btn
          and "可直接点击图片下方的图注文字修改" in cap_btn and "FIG_ICO.cap" in bar_html, cap_btn)
    check("A4b FIG_ICO.cap 铅笔图标存在",
          "cap: '<path d=\"M12 20h9\"/><path d=\"M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z\"/>'" in be, "")
    check("A4c onFigBarClick 处理 act==='cap' → editFigCaption()（未选中图片时按原逻辑直接返回）",
          "if (act === 'cap') { closeFigPops(); editFigCaption(); return; }" in be
          and "if (!cur.selFig || !cur.article.contains(cur.selFig)) { clearFigSel(); return; }" in be, "")

    # A5 可编辑提示
    setlive = seg(be, "function figCapSetLive(fig, text) {", "/* v0.23.2：编辑区里已有的图注都挂上提示")
    check("A5a figCapSetLive 给图注节点写「点击文字即可编辑图注」title",
          "live.title = '点击文字即可编辑图注';" in setlive, setlive[-300:])
    hints = seg(be, "function figCapInitHints(root) {", "function figCapPlaceCaret(el, toEnd) {")
    check("A5b figCapInitHints 给已有图注补 title，且在 mount 编辑态分支调用",
          "root.querySelectorAll('figcaption.fig-cap-live').forEach(c => { c.title = '点击文字即可编辑图注'; });" in hints
          and "figCapInitHints(articleEl);" in be, hints[:300])
    check("A5c app.css：编辑态图注文字光标 + 悬停淡蓝底提示",
          ".md.md-edit figure.md-figure > figcaption.fig-cap-live{cursor:text;" in css
          and ".md.md-edit figure.md-figure > figcaption.fig-cap-live:hover{background:rgba(51,112,255,.07);" in css, "")

    # A6 旧契约不破坏 + 对外 API
    check("A6a 序列化 / 占位提示 / OCR 流程 / 图注写入等旧契约保持",
          all(k in be for k in (
              "'<!--gx-img ' + gm + '-->\\n'",
              "'\\n<!--gx-cap ' + capTx + '-->'",
              "cap.setAttribute('data-ph', mode === 'cap' ? '添加图片图注（可先点 OCR 识别图中文字）' : '添加图片描述')",
              "figCapOpen(fig, 'cap', initial, old)",
              "if (act === 'ocr') { closeFigPops(); runFigOcr(); return; }",
              "live.title = '点击文字即可编辑图注';")), "")
    check("A6b 对外 API 增补 caption.editAt，保留 edit / live",
          "caption: { edit: editFigCaption, live: figLiveCapOf, editAt: editFigCaptionAt }," in be, "")

    # A7 E2E 产物
    e2e_dir = os.path.join(ROOT, ".workbuddy", "_e2e_v020")
    script = os.path.join(e2e_dir, "caption_edit_e2e.mjs")
    res = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.23.2", "验收结果_v0.23.2_caption_edit.json")
    if os.path.isdir(e2e_dir) and os.path.isdir(os.path.dirname(res)):
        check("A7 E2E 脚本与验收结果文件存在（验收截图_v0.23.2/）",
              os.path.isfile(script) and os.path.isfile(res), (script, res))
    else:
        print("SKIP A7 私有验收产物（.workbuddy/_e2e_v020、【备份BK】/旧验收截图）不入库，跳过")

    print("\nPASS=%d FAIL=%d" % (len(PASS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
