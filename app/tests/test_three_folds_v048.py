# -*- coding: utf-8 -*-
"""v0.48：三栏折叠开关（用户 2026-12-29 截图反馈）

覆盖：
- 左侧导航：折叠为「精简图标模式」（隐藏名称/计数/底部存储卡，宽度 64px；不是关闭或隐藏），按钮 #btnSideMini；
- 列表栏：折叠 / 展开（收起为 40px 窄栏 + 展开按钮 #btnListUnfold；把宽度让给阅读区），按钮 #btnListFold；
- 右侧边栏：隐藏 / 展开（只收起大纲、附件等侧栏模块；批注栏由「显示/隐藏批注」独立开关控制，见 test_annot_toggle_v049.py），标题行按钮 #btnSideHide；
- 三个开关都落 localStorage（gx_side_mini / gx_list_folded / gx_right_hidden），启动时恢复；
- 正文 / 总结批注标记仍在（不因折叠改坏）。

运行：app/.venv/Scripts/python app/tests/test_three_folds_v048.py
"""
import os
import sys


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
    ann_js = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()
    ann_css = open(os.path.join(WEB, "reading-annotations.css"), encoding="utf-8").read()

    # ── A. HTML 按钮 ──
    side_block = idx[idx.index('<aside class="sidebar"'):idx.index('</aside>', idx.index('<aside class="sidebar"'))]
    check("A1 左侧导航内有折叠开关 #btnSideMini（在品牌行之前，aria-expanded）",
          'id="btnSideMini"' in side_block and side_block.index('id="btnSideMini"') < side_block.index('class="v5-nhead"')
          and 'aria-expanded="true"' in side_block and "side-mini-btn" in side_block)
    check("A2 左侧折叠按钮带图标与「收起」文字（展开态可点，折叠态只显示图标）",
          '<span class="smb-tx">收起</span>' in side_block and 'href="#i-chevron-right"' in side_block)

    list_block = idx[idx.index('<aside class="list-pane"'):idx.index('</aside>', idx.index('<aside class="list-pane"'))]
    check("A3 列表栏标题工具区有折叠按钮 #btnListFold",
          'id="btnListFold"' in list_block and list_block.index('id="btnListFold"') < list_block.index('id="newFileDd"')
          and "list-fold-btn" in list_block)
    check("A4 列表栏顶部有折叠态专用展开按钮 #btnListUnfold（默认隐藏，折叠后显示）",
          'id="btnListUnfold"' in list_block and "list-unfold" in list_block
          and list_block.index('id="btnListUnfold"') < list_block.index('class="list-head"'))
    check("A5 三个开关都有中文 title / aria-label 提示",
          all(k in idx for k in ('title="折叠侧栏（精简为图标）"', 'aria-label="折叠侧栏"',
                                 'title="折叠列表栏（收起，把宽度让给阅读区）"', 'aria-label="折叠列表栏"',
                                 'title="展开列表栏（目录与条目）"', 'aria-label="展开列表栏"')))

    # ── B. JS 行为 ──
    check("B1 三个状态函数 + localStorage key 齐全（gx_side_mini / gx_list_folded / gx_right_hidden）",
          all(k in js for k in ("function sideMiniState()", "function listFoldState()", "function rightHideState()",
                                "gx_side_mini", "gx_list_folded", "gx_right_hidden")))
    check("B2 左栏折叠：把精简模式类挂在 #appWin，不是隐藏 DOM（只 toggle class）",
          "app.classList.toggle('side-mini', on)" in js and "function toggleSideMini()" in js)
    check("B3 列表栏折叠：把 list-collapsed 挂在 #workspace，折叠/展开共用 toggleListFold",
          "ws.classList.toggle('list-collapsed', on)" in js and "function toggleListFold()" in js
          and "$('#btnListUnfold').onclick = toggleListFold" in js)
    check("B4 右侧边栏隐藏：把 side-hidden 挂在 #detail",
          "det.classList.toggle('side-hidden', on)" in js and "function toggleRightHide()" in js)
    check("B5 标题行有「隐藏侧边 / 展开侧边」按钮 #btnSideHide（放在收藏前，图标随状态切换 i-eye / i-eye-off）",
          'id="btnSideHide"' in js and "隐藏侧边" in js and "展开侧边" in js
          and "rightHideState() ? 'i-eye' : 'i-eye-off'" in js
          and js.index('id="btnSideHide"') < js.index('id="btnFav"'))
    check("B6 renderDetail 绑定 #btnSideHide 并同步状态（重渲染后不丢失隐藏/展开）",
          "if ($('#btnSideHide')) $('#btnSideHide').onclick = toggleRightHide;" in js
          and "syncRightHide();" in js)
    check("B7 bind() 绑定左栏 / 列表栏开关；boot() 恢复三处持久化状态",
          "$('#btnSideMini').onclick = toggleSideMini" in js
          and "$('#btnListFold').onclick = toggleListFold" in js
          and "syncSideMini(); syncListFold(); syncRightHide();" in js)
    check("B8 按钮可访问性：折叠态切换 aria-expanded 与 title 文案",
          "btn.setAttribute('aria-expanded', on ? 'false' : 'true')" in js
          and "展开侧栏（恢复文字导航）" in js)

    # ── C. CSS 样式 ──
    check("C1 左侧精简模式宽度 64px（只容纳图标，不是 0 或隐藏）",
          ".app.side-mini{grid-template-columns:64px minmax(0,1fr) !important}" in css)
    check("C2 左侧精简模式隐藏品牌文字 / 菜单名称 / 计数 / 底部存储卡",
          all(k in css for k in (".app.side-mini .v5-ntext{display:none !important}",
                                 ".app.side-mini .v5n-tx,\n.app.side-mini .v5n-count,", ".app.side-mini .v5-nfoot{display:none !important}")))
    check("C3 左侧精简模式没有把侧栏或菜单项隐藏掉（导航仍可点，只留图标）",
          ".app.side-mini > .sidebar{display:none" not in css and ".app.side-mini .v5n-item{display:none" not in css
          and ".app.side-mini .v5n-item{width:42px !important;height:36px !important;margin:0 auto;padding:0 !important;justify-content:center !important;gap:0 !important}" in css)
    check("C4 左侧折叠按钮的图标方向：展开态朝左（rotate 180deg），折叠态朝右",
          ".side-mini-btn .ic{width:12px;height:12px;transform:rotate(180deg)}" in css
          and ".app.side-mini .side-mini-btn .ic{transform:none}" in css)
    check("C5 列表栏折叠：窄栏 40px + 只显示展开按钮，其余隐藏",
          ".workspace.list-collapsed > .list-pane{width:40px !important" in css
          and ".workspace.list-collapsed > .list-pane > *:not(.list-unfold){display:none !important}" in css
          and ".workspace.list-collapsed > .list-pane > .list-unfold{display:flex" in css)
    check("C6 列表栏折叠按钮箭头朝左（rotate 180deg）",
          ".list-fold-btn .ic{transform:rotate(180deg)}" in css)
    check("C7 「隐藏侧边」只收起侧边栏模块：正文大纲 #mdToc 与总结右栏 .sum-side；不再隐藏批注栏（#mdAnnot / .sum-annot）",
          "#detail.side-hidden #mdToc,\n#detail.side-hidden .sum-side{display:none !important}" in css
          and "#detail.side-hidden #mdAnnot" not in css and "#detail.side-hidden .sum-annot" not in css)
    check("C8 侧边栏隐藏后总结网格单栏；批注栏与侧边栏互不干涉（批注显示时总结仍给批注留一栏，正文保持 flex）",
          "#detail.side-hidden .sum-grid{grid-template-columns:minmax(0,1fr)}" in css
          and "#detail.side-hidden .md-wrap.has-annot{display:block}" not in css
          and "#detail.side-hidden .xa-body.has-annot{display:block}" not in css
          and "#detail.side-hidden .sum-grid.has-annot { grid-template-columns: minmax(0, 1fr) 258px; }" in ann_css)
    check("C9 「隐藏侧边」按钮有独立胶囊样式与隐藏态高亮，且不影响原有「折叠信息区」按钮",
          ".detail-head .doc-title-row .side-hide-btn{" in css and "#detail.side-hidden .side-hide-btn{" in css
          and ".detail-head .doc-title-row .tabs-fold{" in css)
    check("C10 窄屏（≤1460 右栏本就不显示 / ≤1120 单栏）不因 side-hidden 破坏布局：此规则只收不撑开",
          "#detail.side-hidden .sum-grid{grid-template-columns:minmax(0,1fr)}" in css
          and "#detail.side-hidden .sum-grid.has-annot { grid-template-columns: minmax(0, 1fr) 242px; }" in ann_css)

    # ── D. 批注接线未受影响（正文 + 总结） ──
    check("D1 正文 #mdArticle 仍带 data-ann-article / scope=body（批注可挂载）",
          "art.dataset.annArticle = ''" in js and "art.dataset.annScope = 'body'" in js)
    check("D2 总结（提炼要点 + 图文总结（精读）文字版）仍带 data-ann-scope=\"summary\"",
          js.count('data-ann-scope="summary"') == 3)
    check("D3 批注栏按 scope 请求并挂入 .md-wrap / .sum-grid / .xa-body；批注显隐只由批注开关（gx_annot_shown）控制，与侧边栏开关互不干涉",
          "'?scope=' + (scope === 'summary' ? 'summary' : 'body')" in ann_js and ".md-annot" in ann_css
          and "gx_annot_shown" in ann_js and "html.annot-off .md-annot" in ann_css)
    check("D4 三处开关都只改 class / localStorage，不改写正文、总结或批注数据",
          "PATCH /items" not in js[js.index("function toggleSideMini"):js.index("function bind()")])

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
