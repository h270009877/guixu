# -*- coding: utf-8 -*-
"""归墟 v0.20.4 · 目录并入列表栏（目录与条目融合）静态契约测试。

用户批注截图：「左边不要出现目录，将左边的目录合到右边与条目结构融合」。
覆盖：
  A 首页：左侧栏不再有目录（#sideCats / #catSep 移除），列表栏 #listPane 承载目录树 + 条目
  B 前端：itemRowHtml 目录内条目行（in-dir / --ind 缩进 / draggable）、renderDirTreeHtml（目录 + 条目同树）、
    dirTree 按可见条目 state.items 建树、renderList 搜索平铺其余同树、事件委托迁到 #list、侧栏不再处理目录、
    条目右键融合移动到目录 / 移到未分类、文案更新
  C 样式：列表栏内目录行 / 根行 / 拖拽高亮 / 缩进列表行；旧 .dir-doc 移除；单行列表样式保留
  D 真实无头 Chrome 验收结果（若文件在）

运行：app/.venv/Scripts/python app/tests/test_dir_fused_v0204.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))

PASS, FAIL = [], []



import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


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
    idx = rd(os.path.join(WEB, "index.html"))
    js = _gx_web_js(WEB)
    css = rd(os.path.join(WEB, "app.css"))

    # ================= A 首页 =================
    print("== A 首页 ==")
    side = between(idx, '<aside class="sidebar"', '</aside>')
    check("A1 左侧栏不再出现目录：sidebar 内无 #sideCats / #catSep / dir-tree，导航项仍在",
          'id="sideCats"' not in idx and 'id="catSep"' not in idx and 'id="sideCats"' not in side
          and 'id="catSep"' not in side and 'id="sideNav"' in side and 'id="btnAll"' in side
          and 'id="btnSettings"' in side)
    lp = between(idx, '<aside class="list-pane"', '</aside>')
    check("A2 列表栏承载目录树与条目：index.html 注释说明 v0.20.4 目录并入、#list 在 #listPane 内、序列在侧栏之后",
          "v0.20.4" in idx and "目录树并入这里" in idx and 'id="listPane"' in idx and 'id="list"' in lp
          and idx.index('class="sidebar"') < idx.index('id="listPane"'))
    check("A3 目录树图标保留（i-folder / i-folder-open / i-folder-plus）与根行 i-book",
          all(('id="%s"' % s) in idx for s in ("i-folder", "i-folder-open", "i-folder-plus", "i-book")))
    check("A4 版本资源参数仍为 v0.20.0（与 v0.20.x 各轮一致，静态资源 no-store）",
          'href="/app.css?v=' + _ver + '"' in idx and 'src="/app.js?v=' + _ver + '"' in idx)

    # ================= B 前端 =================
    print("== B 前端 ==")
    ir = between(js, "function itemRowHtml(it, depth) {", "function emptyListHtml()")
    check("B1 itemRowHtml(it, depth)：目录内条目带 .in-dir + --ind 缩进 + 可拖动（锁定 draggable=false）",
          "const inDir = depth > 0;" in ir and "in-dir" in ir and "style=\"--ind:${24 + depth * 12}px\"" in ir
          and "draggable=\"${locked ? 'false' : 'true'}\"" in ir and "li-top" in ir and "li-fav" in ir)
    rl = between(js, "function renderList() {", "async function openItem(")
    check("B2 renderList：搜索平铺，其余（全部知识 / 收件箱 / 标签 / 目录）走目录树 renderDirTreeHtml()",
          "searchMode" in rl and "renderDirTreeHtml()" in rl and "itemRowHtml(it, 0)" in rl
          and "state.items[0]._search" in rl and "data-dir-path=" in rl)
    dt = between(js, "function dirTree() {", "function dirFindNode(")
    check("B3 dirTree 按可见条目 state.items 建树（计数跟随筛选 / 目录聚焦），不再用未过滤的 allItems",
          "(state.items || []).forEach(it =>" in dt and "state.allItems" not in dt)
    check("B4 dirFilterOn：仅看白名单 / 保密级别 / 标签筛选时隐藏零条目目录",
          "function dirFilterOn()" in js and "state.onlyWl || state.secFilter || state.tag" in js)
    dh = between(js, "function dirNodeHtml(n, depth) {", "function renderDirTreeHtml(")
    check("B5 dirNodeHtml：展开先列本目录条目（复用 itemRowHtml(it, depth)）再列子目录，行内 ＋ 新建子目录；旧 dir-doc 行已移除",
          "n.items.map(it => itemRowHtml(it, depth))" in dh and "n.children.map(ch => dirNodeHtml(ch, depth + 1))" in dh
          and 'data-dir-new-sub=' in dh and "dir-doc" not in js and "dirItemHtml" not in js)
    rh = between(js, "function renderDirTreeHtml() {", "function clearListSearch()")
    check("B6 renderDirTreeHtml：目录细行（+ 新建根目录）+ 根行「全部」+ 目录分组 / 未分类（v0.27.1 起聚焦分支仅给显式「只看这个目录 / 收件箱」用，点目录行不再聚焦）",
          "dir-grp list-dir-grp" in rh and 'data-dir-new=""' in rh and 'data-dir-all="1"' in rh
          and "cat === '未分类'" in rh and "dirFindNode(root, cat)" in rh
          and "!filterOn || ch.count > 0" in rh and "dir-fused" in rh)
    check("B7 折叠 / 选中目录后刷新走 renderList；renderSideCats 已移除",
          "function dirToggle(path)" in js and "saveDirClosed(); renderList();" in js
          and "applyItemFilter(); renderListFilters(); renderList(); updateShell();" in js
          and "renderSideCats" not in js)
    lstart = js.index("const listBox = $('#list');")
    lblock = js[lstart:js.index("document.addEventListener('mousedown'", lstart)]
    check("B8 目录事件全部委托到列表栏 #list：折叠 / 新建子目录 / 新建目录 / 选目录 / 根行 / 右键 / 拖拽",
          all(k in lblock for k in ("[data-dir-toggle]", "[data-dir-new-sub]", "[data-dir-new]", ".dir-row[data-dir-path]",
                                    ".dir-row[data-dir-all]", "listBox.addEventListener('contextmenu'",
                                    "listBox.addEventListener('dragstart'", "listBox.addEventListener('dragend'",
                                    "listBox.addEventListener('dragover'", "listBox.addEventListener('dragleave'",
                                    "listBox.addEventListener('drop'", "openDirMenu('dir'", "openDirMenu('root'"))
          and "moveItemToDir(id, tp)" in lblock)
    nav = between(js, "$('#sideNav').addEventListener('click'", "$('#btnSettingsTop').onclick")
    check("B9 侧栏 #sideNav 只处理导航 / 设置，不再有目录分支与拖拽",
          "data-dir-" not in nav and "sideNavEl" not in js and "contextmenu" not in nav and "dragstart" not in nav)
    om = between(js, "function openItemMenu(id, x, y) {", "async function exportItemById(")
    ra = between(js, "async function runItemAction(act, id) {", "/* ---------- 正文办公块")
    check("B10 条目右键菜单融合目录：移动到目录… / 移到「未分类」（已分类条目才显示，锁定禁用）",
          "['move-dir', '移动到目录…', 'i-folder'" in om and "['to-uncat', '移到「未分类」', 'i-inbox'" in om
          and "dirNormCat(it.category) ?" in om and "act === 'move-dir'" in ra and "openDirPicker(id)" in ra
          and "act === 'to-uncat'" in ra and "moveItemToDir(id, '')" in ra)
    check("B11 拖拽只在目录树内条目启用：dragstart 校验锁定条目并阻止拖拽，drop 落在目录行 / 根行",
          "if (!it || it.locked) { e.preventDefault(); return; }" in lblock
          and "let tp = row.hasAttribute('data-dir-path') ? (row.dataset.dirPath || '') : '';" in lblock
          and "if (tp === '未分类') tp = '';" in lblock)
    check("B12 文案更新：新建目录说明「目录显示在列表栏里…同一棵树」、移动弹窗「在列表里拖到目标目录上」；旧「左侧目录树」不再出现",
          "目录显示在列表栏里（和条目同一棵树）" in js and "在列表里拖到目标目录上" in js
          and "左侧目录树" not in js and "挂在左侧「全部知识」下" not in js)
    ft = between(js, "async function filterByTag(tag) {", "async function doSearch(q) {")
    check("B14 标签 chip 筛选不覆盖全量 state.allItems（v0.20.4 修：取消筛选后条目 / 目录计数能完整恢复；标题由 updateShell 复位）",
          "state.allItems =" not in ft and "state.tag = tag || ''" in ft and "applyItemFilter();" in ft
          and "updateShell();" in ft and "state.tag ? '标签筛选'" in js)
    check("B13 搜索 / 标签 / 收件箱兼容：搜索仍平铺（state.q）、收件箱按未分类聚焦（state.cat='未分类'）、标签筛选保留目录树",
          "state.view === 'inbox') state.cat = '未分类'" in js and "state.q = q; state.tag = ''; state.cat = '';" in js
          and "searchMode = !!state.q" in js)

    # ================= C 样式 =================
    print("== C 样式 ==")
    seg = css[css.index("v0.20.4 增量"):]
    check("C1 列表栏目录行：30px 高、整行高亮（非白底阴影）、根行样式、悬停 + 新建子目录",
          all(k in seg for k in (".list-pane .dir-row{height:30px;", ".list-pane .dir-row.on{background:#F3F5F9;",
                                 ".list-pane .dir-row.dir-root{background:transparent;", ".list-pane .dir-row.on::before{",
                                 ".list-pane .dir-row.drop-hover{")))
    check("C2 目录内条目行按 --ind 缩进（复选框与列表项一起右移，右侧日期 / 星标对齐不变）",
          ".list-pane .list-row.in-dir .list-item{padding-left:calc(var(--ind, 0px) + 32px) !important}" in css
          and ".list-pane .list-row.in-dir .li-check{left:calc(var(--ind, 0px) + 7px) !important}" in css)
    check("C3 拖动中的条目半透明、锁定行默认光标；目录树基础样式（折叠箭头 / drop-hover / 选择弹窗）保留",
          ".list-pane .list-row.is-dragging{opacity:.42}" in seg and ".dir-caret.is-closed" in css
          and ".dir-row.drop-hover" in css and ".dir-pick-row{" in css and ".dir-tree{" in css)
    check("C4 旧左侧目录条目样式 .dir-doc 已清理；单行列表覆盖样式保留",
          ".dir-doc{" not in css and ".dir-doc-ic{" not in css and ".dir-doc-tx{" not in css
          and ".list-pane .li-title{flex:1 1 auto" in css and "min-height:30px" in css)
    check("C5 目录树 / 列表在列表栏内的滚动容器一致（.dir-kids 纵向列、min-width:0 防长名撑破）",
          ".list-pane .dir-kids{display:flex; flex-direction:column; min-width:0}" in seg
          and ".list-pane .dir-add{width:18px; height:18px}" in seg)

    # ================= D 真实浏览器验收 =================
    print("== D 浏览器验收 ==")
    res_path = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.4", "验收结果_v0.20.4.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            check("D1 无头 Chrome 验收结果（验收截图_v0.20.4/验收结果_v0.20.4.json）：≥26 项全过、0 页面异常",
                  len(rs) >= 26 and not bad and not (d.get("pageErrors") or []), (len(rs), bad[:3], d.get("pageErrors")))
        except Exception as e:  # noqa: BLE001
            check("D1 无头 Chrome 验收结果可解析", False, str(e))
    else:
        print("SKIP D1 未找到验收结果文件（仅运行静态契约）")

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
