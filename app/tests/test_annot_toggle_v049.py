# -*- coding: utf-8 -*-
"""v0.49：批注默认隐藏 + 工具栏「显示/隐藏批注」开关 + 隐藏侧边只收侧边栏模块（用户 2026-12-29 截图反馈）

覆盖：
- 批注默认不显示（localStorage gx_annot_shown 默认 false）；不显示批注栏、不显示文中黄色高亮、不出现「添加批注」浮钮；
- 正文工具栏「提取问答」后面新增开关按钮 #beAnnotToggle（data-ann-toggle），总结页签（提炼要点 / 图文总结（精读））标题行同样有开关；
- 开关联动：显示时挂 has-annot、展示批注栏与高亮；隐藏时撤掉 has-annot、隐藏批注栏与高亮，批注数据原样保留；
- 「隐藏侧边」#btnSideHide 只收起大纲与附件等侧栏模块（#mdToc / .sum-side），不参与批注栏显隐。

运行：app/.venv/Scripts/python app/tests/test_annot_toggle_v049.py
"""
import os


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:280]) if extra and not cond else ""))


def main():
    idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    js = _web_js()
    css = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()
    be = open(os.path.join(WEB, "body-edit.js"), encoding="utf-8").read()
    ann_js = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()
    ann_css = open(os.path.join(WEB, "reading-annotations.css"), encoding="utf-8").read()

    # ── A. 默认不显示 & 持久化 ──
    check("A1 批注显隐偏好键 gx_annot_shown，默认 false（只有值为 '1' 才显示）",
          "const VIS_KEY = 'gx_annot_shown'" in ann_js
          and "function readVisible() { try { return localStorage.getItem(VIS_KEY) === '1'; }" in ann_js
          and "visible: false" in ann_js)
    check("A2 启动时读取偏好并给 <html> 挂 annot-off 类（默认隐藏）",
          "state.visible = readVisible();" in ann_js
          and "document.documentElement.classList.toggle('annot-off', !state.visible)" in ann_js)
    check("A3 切换时写回 localStorage（setVisible → writeVisible）",
          "function writeVisible(v) { try { localStorage.setItem(VIS_KEY, v ? '1' : '0'); }" in ann_js
          and "writeVisible(on);" in ann_js)

    # ── B. 开关按钮 ──
    i_qa = be.index('id="beQaExtract"')
    i_ann = be.index('id="beAnnotToggle"')
    i_main_end = be.index('id="beTbRight"')
    check("B1 正文工具栏在「提取问答」后面新增批注开关 #beAnnotToggle（仍在左侧工具组内）",
          i_qa < i_ann < i_main_end and 'class="tb-btn txt be-annot"' in be)
    btn = be[i_ann:i_ann + 700]
    check("B2 按钮带 data-ann-toggle / aria-pressed，默认文案「显示批注」+ 闭眼图标",
          'data-ann-toggle' in btn and 'aria-pressed="false"' in btn
          and '<span class="ann-tg-tx">显示批注</span>' in btn and 'href="#i-eye-off"' in btn)
    check("B3 总结页签（提炼要点 + 图文总结（精读）两种头图）标题行都带同一个开关 data-ann-toggle",
          js.count('data-ann-toggle') == 2 and js.count('class="btn btn-ghost sm ann-toggle-btn"') == 2
          and js.count('<span class="ann-tg-tx">显示批注</span>') == 2)
    check("B4 开关由 reading-annotations.js 事件委托接管（点任意 [data-ann-toggle] 都切换）",
          "closest('[data-ann-toggle]')" in ann_js and "document.addEventListener('click', onDocClick)" in ann_js)
    check("B5 所有开关按钮文案 / 图标 / aria-pressed 随状态同步（显示批注 ⇄ 隐藏批注，i-eye-off ⇄ i-eye）",
          "function syncToggleButtons()" in ann_js
          and "const label = on ? '隐藏批注' : '显示批注';" in ann_js
          and "const href = on ? '#i-eye' : '#i-eye-off';" in ann_js
          and "b.setAttribute('aria-pressed', on ? 'true' : 'false')" in ann_js)

    # ── C. 显示 / 隐藏行为 ──
    check("C1 隐藏态：不挂 has-annot 类 + 批注栏 HTML hidden（版面回到原样，不占列）",
          "state.wrap.classList.toggle(state.wrapClass, !!state.visible)" in ann_js
          and "aside.hidden = !state.visible;" in ann_js)
    check("C2 隐藏态：清空文中高亮与命中索引（applyHighlights 早退）",
          "if (!state.visible) {\n      /* 隐藏批注时同时收起文中黄色高亮，原文保持干净 */\n      state.ranges = new Map();\n      setHL(HL, []); setHL(HL_ACTIVE, []);\n      return;\n    }" in ann_js)
    check("C3 隐藏态：划选不弹「添加批注」浮钮；关闭编辑中的批注纸笺",
          "if (!state.visible) { hideTrigger(); return; }" in ann_js
          and "if (editor && !editor.hidden) { editor.hidden = true; state.editing = null; state.saveBusy = false; }" in ann_js)
    check("C4 重新显示时：重新挂批注栏并重画高亮与卡片（applyVisibility → ensureAside → paintAll）",
          "function applyVisibility()" in ann_js and "function setVisible(v)" in ann_js
          and "ensureAside();\n        paintAll();\n        scheduleSelection();" in ann_js)
    check("C5 只做显隐，不改批注数据：批注脚本没有新增写接口，仍走原 apiBase/annotations；状态只在批注脚本维护",
          "setItem('gx_annot_shown'" not in js and "getItem('gx_annot_shown'" not in js
          and ann_js.count("apiBase(") >= 4 and "/annotations" in ann_js and "VIS_KEY" in ann_js)
    check("C6 对外暴露 isVisible / setVisible / toggle，getState 带 visible 字段",
          "isVisible: () => !!state.visible" in ann_js and "setVisible: setVisible" in ann_js
          and "toggle: toggleVisible" in ann_js and "visible: !!state.visible" in ann_js)
    check("C7 CSS 兜底：html.annot-off 时批注栏（正文 / 总结）display:none !important",
          "html.annot-off .md-annot,\nhtml.annot-off .sum-annot { display: none !important; }" in ann_css)
    check("C8 文件缓存参数已更新（reading-annotations.css/js v=1.2.0；v0.51 批注脚本导出选区给阅读区右键菜单复用）",
          "reading-annotations.css?v=1.2." in idx and "reading-annotations.js?v=1.2." in idx)
    check("C9 正文工具栏按钮样式：图标 + 文字横排，开启态有淡金底强调",
          ".body-tb .tb-btn.be-annot{display:inline-flex;align-items:center;gap:4px}" in css
          and ".body-tb .tb-btn.be-annot.is-on{" in css)

    # ── D. 隐藏侧边只收侧边栏模块 ──
    check("D1 #detail.side-hidden 只隐藏 #mdToc 与 .sum-side，不再隐藏批注栏",
          "#detail.side-hidden #mdToc,\n#detail.side-hidden .sum-side{display:none !important}" in css
          and "#detail.side-hidden #mdAnnot" not in css
          and "#detail.side-hidden .sum-annot" not in css)
    check("D2 side-hidden 不再把正文/总结批注版式压成单栏",
          "#detail.side-hidden .md-wrap.has-annot" not in css
          and "#detail.side-hidden .xa-body.has-annot" not in css
          and "#detail.side-hidden .sum-grid.has-annot{grid-template-columns:minmax(0,1fr)}" not in css)
    check("D3 侧边隐藏 + 批注显示叠加时：总结网格仍给批注留一栏（含 1460 / 1120 断点）",
          "#detail.side-hidden .sum-grid.has-annot { grid-template-columns: minmax(0, 1fr) 258px; }" in ann_css
          and "#detail.side-hidden .sum-grid.has-annot { grid-template-columns: minmax(0, 1fr) 242px; }" in ann_css
          and "#detail.side-hidden .sum-grid.has-annot { grid-template-columns: minmax(0, 1fr); }" in ann_css)
    check("D4 「隐藏侧边」按钮提示明确只收起大纲 / 附件等侧栏模块、不影响批注",
          "隐藏右侧边栏（只收起大纲、附件等侧栏模块，不影响批注）" in js
          and "展开右侧边栏（大纲、附件等侧栏模块）" in js
          and js.count("隐藏右侧边栏（只收起大纲、附件等侧栏模块，不影响批注）") >= 2)
    check("D5 侧边按钮仍保留「隐藏侧边 / 展开侧边」文案与 i-eye / i-eye-off 图标切换",
          "'展开侧边' : '隐藏侧边'" in js and "rightHideState() ? 'i-eye' : 'i-eye-off'" in js)

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
