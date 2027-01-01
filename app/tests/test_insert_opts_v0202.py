# -*- coding: utf-8 -*-
"""归墟 v0.20.2 · 插入下拉结构优化（内联代码区选项 / 彩色文本框样式）静态契约测试。

覆盖：
  1) 兼容旧契约：13 项命令表、box 分支原样、legacy 的 cbOpenPopAt 调用仍在；
  2) 内联选项：代码区选项 3 行（包裹 / 插入 / 取消）+ 语言胶囊；彩色文本框 3 行
     （添加 / 插入 / 删除样式）+ 6 色块 + 自定义取色，全部在列表条目下方直接展开；
  3) 新能力：wrapSelectionInBox（选中文字包进文本框）、unwrapBoxAtSelection（去框留字）、
     insSetLang（按锚点选区切当前代码区语言）、insBoxColor 本地记忆；
  4) 事件与执行：click 委托 data-bi-act / data-ins-lang / data-ins-box-c，execInsAct 分派；
  5) 样式：.bi-opts / .bi-opt / .bi-lang / .bi-sw / .bi-sw-cus；真实浏览器验收结果文件（若存在）。

运行：app/.venv/Scripts/python app/tests/test_insert_opts_v0202.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))

PASS, FAIL = [], []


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
    be = rd(os.path.join(WEB, "body-edit.js"))
    css = rd(os.path.join(WEB, "app.css"))

    # ================= 1) 旧契约兼容 =================
    items_block = between(be, "const INSERT_ITEMS = [", "];")
    keys = [ln.split("key: '")[1].split("'")[0] for ln in items_block.splitlines() if ln.lstrip().startswith("{ key: '")]
    check("A1 命令表仍为 13 项且含 code-options / box（未新增/删改条目数量）",
          len(keys) == 13 and "code-options" in keys and "box" in keys and len(set(keys)) == 13, keys)
    check("A2 彩色文本框父行仍走原命令：else if (key === 'box') { insertBox(); rememberInsert('box'); }",
          "else if (key === 'box') { insertBox(); rememberInsert('box'); }" in be)
    check("A3 旧悬浮菜单入口保留（仅显式 legacy 才调用 cbOpenPopAt(cur.bar.querySelector('#beAddBtn'))）",
          "if (opts && opts.legacy) { if (cur) cbOpenPopAt(cur.bar.querySelector('#beAddBtn')); }" in be
          and "cbOpenPopAt(cur.bar.querySelector('#beAddBtn'))" in be)
    box_line = [ln for ln in items_block.splitlines() if "key: 'box'" in ln][0]
    code_line = [ln for ln in items_block.splitlines() if "key: 'code-options'" in ln][0]
    check("A4 关键词补全：彩色文本框含 底色/添加/插入/删除/样式/文字保留；代码区选项含 插入/取消/文字保留",
          all(w in box_line for w in ("底色", "添加", "插入", "删除", "样式", "文字保留"))
          and all(w in code_line for w in ("插入", "取消", "文字保留")), (box_line, code_line))

    # ================= 2) 内联选项结构与文案 =================
    rnd = between(be, "function renderInsertItems() {", "function ensureInsGrid() {")
    check("B1 renderInsertItems：每个条目按钮后拼接 insOptsFor(it)（内联选项随分组一起渲染）",
          "+ insOptsFor(it);" in rnd and "</button>' + insOptsFor(it)" in rnd)
    check("B2 insOptsFor：代码区选项 → div.bi-opts[data-opts=code][aria-label=代码区选项]；彩色文本框 → [data-opts=box][aria-label=彩色文本框样式]",
          "if (it.key === 'code-options') return '<div class=\"bi-opts\" data-opts=\"code\" role=\"group\" aria-label=\"代码区选项\">'" in be
          and "if (it.key === 'box') return '<div class=\"bi-opts\" data-opts=\"box\" role=\"group\" aria-label=\"彩色文本框样式\">'" in be)
    box_fn = between(be, "function insBoxOptsHtml() {", "function insOptsFor(it) {")
    check("B3 彩色文本框内联 3 行文案与说明完全按批注：添加（先选中文字）/ 插入（在光标处插入）/ 删除（文字保留去效果）",
          "insOptRow('box-wrap', '添加彩色文本框样式', '先选中文字', st.wrap)" in box_fn
          and "insOptRow('box-insert', '插入彩色文本框样式', '在光标处插入', st.insert)" in box_fn
          and "insOptRow('box-unwrap', '删除彩色文本框样式', '文字保留去效果', st.unwrap)" in box_fn)
    check("B4 文本框底色行：6 色块 data-ins-box-c + 选中 .on + 自定义取色 #beInsBoxColor（type=color）",
          all(k in box_fn for k in ("<span class=\"bi-pal-lb\">文本框底色</span>", "BOX_COLORS.map(", "data-ins-box-c=\"' + c[0] + '\"",
                                     "class=\"bi-sw' + (on ? ' on' : '')", "id=\"beInsBoxColor\"", 'type="color"', "aria-pressed")))
    code_fn = between(be, "function insCodeOptsHtml() {", "function insBoxOptsHtml() {")
    check("B5 代码区选项内联 3 行：包裹选区为代码区（选中文字即可/先选中文字）、插入代码区（在光标处插入）、取消代码区（文字保留/光标在代码区内）",
          "insOptRow('code-wrap', '包裹选区为代码区', st.wrap ? '选中文字即可' : '先选中文字', st.wrap)" in code_fn
          and "insOptRow('code-insert', '插入代码区', '在光标处插入', st.insert)" in code_fn
          and "insOptRow('code-unwrap', '取消代码区', st.unwrap ? '文字保留' : '光标在代码区内', st.unwrap)" in code_fn)
    check("B6 代码语言行：代码语言 + 当前代码区 / 下一个 + CODE_LANGS 胶囊 data-ins-lang（当前语言 .on / aria-pressed）",
          all(k in code_fn for k in ("<span class=\"bi-pal-lb\">代码语言</span>", "当前代码区 / 下一个", "CODE_LANGS.map(",
                                     "data-ins-lang=\"' + p[0] + '\"", "class=\"bi-lang' + (st.lang === p[0] ? ' on' : '')", "aria-pressed")))
    row_fn = between(be, "function insOptRow(act, label, hint, ok) {", "function insCodeOptsHtml() {")
    check("B7 操作行：button.bi-opt + data-bi-act + 不可用时 disabled/aria-disabled + .bi-opt-t 标签 + .bi-opt-h 说明",
          all(k in row_fn for k in ('<button class="bi-opt" type="button" data-bi-act="\' + act + \'"', "(ok ? '' : ' disabled aria-disabled=\"true\"')",
                                     '<span class="bi-opt-t">', '<span class="bi-opt-h">')))
    check("B8 paintInsOpts：只重绘两个内联选项容器，不关闭面板（供选色 / 选语言后刷新状态）",
          "const c = slashEl.querySelector('[data-opts=\"code\"]'); if (c) c.innerHTML = insCodeOptsHtml();" in be
          and "const b = slashEl.querySelector('[data-opts=\"box\"]'); if (b) b.innerHTML = insBoxOptsHtml();" in be)

    # ================= 3) 状态判定 =================
    cs = between(be, "function insCodeState() {", "function insBoxState() {")
    check("C1 insCodeState：按锚点选区判定 wrap（非折叠 + 双端有顶层块）/ unwrap（在代码区或跨代码区块）/ insert（可编辑）与当前语言",
          all(k in cs for k in ("insAnchorRange()", "cbBlockOf(r.startContainer)", "st.wrap = canEdit() && !r.collapsed",
                                 "cbBlocksInRange(r).length > 0", "st.lang = cb ? cbLang(", "lastCodeLang")))
    bs = between(be, "function insBoxState() {", "function insOptRow(")
    check("C2 insBoxState：跨块判断 gx-box；已选中/位于文本框内时 wrap 禁用、unwrap 可用；单框时底色显示当前框颜色",
          all(k in bs for k in ("insTopBlocksInRange(r)", "classList.contains('gx-box')", "st.inBox = boxes.length > 0",
                                 "st.wrap = canEdit() && !r.collapsed && span.length > 0 && !st.inBox",
                                 "if (boxes.length === 1) st.color = boxColorOf(boxes[0]);")))
    ar = between(be, "function insAnchorRange() {", "function insTopBlocksInRange(r) {")
    check("C3 insAnchorRange：优先当前选区（须在正文内），焦点在搜索框时回退到打开面板时记下的 insLastAnchor",
          "if (r && cur && cur.article.contains(r.commonAncestorContainer)) return r;" in ar and "return insLastAnchor;" in ar)
    tb = between(be, "function insTopBlocksInRange(r) {", "function insCodeState() {")
    check("C4 insTopBlocksInRange：起止顶层块均须存在并按 article.children 切片（反向选区自动交换）",
          "const sb = topBlockOf(r.startContainer), eb = topBlockOf(r.endContainer);" in tb
          and "const blocks = Array.from(cur.article.children);" in tb and "if (ei < si) { const t = si; si = ei; ei = t; }" in tb)

    # ================= 4) 事件与执行 =================
    click = between(be, "slashEl.addEventListener('click', function (e) {", "slashEl.addEventListener('mouseleave'")
    check("D1 点击委托：data-bi-act → execInsAct（禁用不触发）；data-ins-lang → insSetLang + paintInsOpts；data-ins-box-c → setInsBoxColor；三者均 stopPropagation 且不收起面板",
          all(k in click for k in ("e.target.closest('[data-bi-act]')", "if (!act.disabled) execInsAct(act.getAttribute('data-bi-act'));",
                                    "e.target.closest('[data-ins-lang]')", "insSetLang(lg.getAttribute('data-ins-lang')); paintInsOpts();",
                                    "e.target.closest('[data-ins-box-c]')", "setInsBoxColor(sw.getAttribute('data-ins-box-c'));")))
    evt = between(be, "slashEl.addEventListener('input', function (e) {", "slashEl.addEventListener('mousedown'")
    check("D2 自定义取色：input（取色中静默应用）/ change（关闭取色器后刷新色块选中态）都走 #beInsBoxColor → setInsBoxColor",
          "e.target.id === 'beInsBoxColor') setInsBoxColor(e.target.value, true)" in evt
          and "e.target.id === 'beInsBoxColor') setInsBoxColor(e.target.value, false)" in evt)
    act = between(be, "function execInsAct(act) {", "function handleSlashKey(e) {")
    check("D3 execInsAct：先 closeSlash + restoreInsertAnchor（/ 触发删占位），再分派 6 个内联操作到既有命令",
          all(k in act for k in ("closeSlash();", "restoreInsertAnchor();", "if (hadSlash) deleteSlashPlaceholder();",
                                 "if (act === 'code-wrap') { cbWrap(); rememberInsert('code'); }",
                                 "else if (act === 'code-insert') { cbInsert(); rememberInsert('code'); }",
                                 "else if (act === 'code-unwrap') { cbUnwrap(); rememberInsert('code'); }",
                                 "else if (act === 'box-wrap') { wrapSelectionInBox(insBoxColor); rememberInsert('box'); }",
                                 "else if (act === 'box-insert') { insertBox(); rememberInsert('box'); }",
                                 "else if (act === 'box-unwrap') { unwrapBoxAtSelection(); rememberInsert('box'); }")))
    ex = between(be, "function execSlashAt(key, opts) {", "function execInsAct(act) {")
    check("D4 父行行为：code-options 非 legacy 时直接 cbInsert()（不再弹悬浮子菜单），legacy 才 cbOpenPopAt",
          "if (opts && opts.legacy) { if (cur) cbOpenPopAt(cur.bar.querySelector('#beAddBtn')); }" in ex
          and "else { cbInsert(); rememberInsert('code'); }" in ex)

    # ================= 5) 新能力 =================
    ib = between(be, "function insertBox(afterBox) {", "function deleteBox(box) {")
    check("E1 insertBox：光标处插入沿用已选底色 insBoxColor（追加时仍顺延下一个底色）",
          "const color = anchor ? nextBoxColor(boxColorOf(anchor)) : insBoxColor;" in ib)
    sb = between(be, "function setInsBoxColor(hex, quiet) {", "function readInsertRecent() {")
    check("E2 setInsBoxColor：校验 #RRGGBB → 写 localStorage gx.insBoxColor.v1 → 若锚点在文本框内同步 applyBoxColor → 非静默重绘",
          all(k in sb for k in ("if (!/^#[0-9a-fA-F]{6}$/.test(raw)) return false;", "insBoxColor = raw.toUpperCase();",
                                 "localStorage.setItem(INS_BOX_COLOR_KEY, insBoxColor)", "boxColorOf(b) !== insBoxColor) applyBoxColor(b, insBoxColor);",
                                 "if (!quiet) paintInsOpts();")))
    check("E3 底色记忆键：gx.insBoxColor.v1 读取时校验 #RRGGBB、默认 #EAF6E3",
          "const INS_BOX_COLOR_KEY = 'gx.insBoxColor.v1';" in be and "if (/^#[0-9A-F]{6}$/.test(c)) return c;" in be and "return '#EAF6E3';" in be)
    ws = between(be, "function wrapSelectionInBox(color) {", "function boxCaretTo(el, toEnd) {")
    check("E4 wrapSelectionInBox：要求非折叠选中有顶层块且不含 gx-box；建 div.gx-box[data-box-color][style.background] 包住跨块选区，末尾补尾段，光标落入框内并同步浮条",
          all(k in ws for k in ("if (r.collapsed) { toast('请先选中要放进彩色文本框的文字'); return false; }",
                                 "if (span.some(function (b) { return b.classList && b.classList.contains('gx-box'); }))",
                                 "box.className = 'gx-box';", "box.setAttribute('data-box-color', c);", "box.style.backgroundColor = c;",
                                 "first.parentNode.insertBefore(box, first);", "span.forEach(function (b) { box.appendChild(b); });",
                                 "if (!box.nextSibling) { const p = document.createElement('p'); p.innerHTML = '<br>'; box.parentNode.appendChild(p); }",
                                 "boxCaretTo(box, true);", "cur.selBox = box;", "syncBoxBar();", "toast('已添加彩色文本框（可撤销）');")))
    us = between(be, "function unwrapBoxAtSelection() {", "五之一、图片对象")
    check("E5 unwrapBoxAtSelection：拆壳前把子节点逐个移回父级、移除 gx-box、隐藏浮条并保持文字 / 光标（不删除内容）",
          all(k in us for k in ("const boxes = insTopBlocksInRange(r).filter(function (b) { return b.classList && b.classList.contains('gx-box'); });",
                                 "kids.forEach(function (k) { parent.insertBefore(k, box); });", "parent.removeChild(box);",
                                 "hideBoxBar();", "boxCaretTo(caretHost, true);", "toast('已删除彩色文本框样式（文字保留，可撤销）');"))
          and "box.remove()" not in us and "innerHTML = ''" not in us)
    isl = between(be, "function insSetLang(lang) {", "function setInsBoxColor(hex, quiet) {")
    check("E6 insSetLang：按锚点选区找到当前代码区并写 data-language / 清 data-label / cbSync；不在代码区时提示将用于下一个",
          all(k in isl for k in ("const r = insAnchorRange();", "const blk = r ? cbBlockOf(r.startContainer) : null;",
                                 "if (!blk) { toast('已选择语言：' + cbLabel(lg) + '（将用于下一个新代码区）'); return true; }",
                                 "blk.setAttribute('data-language', lg);", "blk.removeAttribute('data-label');", "cbSync(blk);")))
    bc = between(be, "function boxCaretTo(el, toEnd) {", "function unwrapBoxAtSelection() {")
    check("E7 boxCaretTo：TreeWalker 找框内首/末文本节点，toEnd 落末尾、否则落开头，并记 lastRange",
          all(k in bc for k in ("document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null)", "if (toEnd && last) rr.setStart(last, String(last.nodeValue || '').length);",
                                 "cur.lastRange = rr.cloneRange();")))

    # ================= 6) 样式 =================
    check("F1 CSS 新增：.bi-opts 缩进竖线、.bi-opt 行 + 禁用态、.bi-opt-h 说明、.bi-pal/.bi-pal-col 底色与语言区、.bi-lang(.on)、.bi-sw(.on)/.bi-sw-cus",
          all(k in css for k in (".bi-opts{position:relative;margin:0 4px 6px 27px;", ".bi-opt{appearance:none;display:flex;align-items:center;justify-content:space-between;",
                                  ".bi-opt:disabled{opacity:.42;cursor:not-allowed}", ".bi-opt-h{flex:0 0 auto;font-size:10.5px;",
                                  ".bi-pal{display:flex;align-items:center;flex-wrap:wrap;", ".bi-langs{display:flex;flex-wrap:wrap;gap:4px}",
                                  ".bi-lang.on{border-color:#2E4642;background:#2E4642;color:#fff;font-weight:600}", ".bi-sw.on{box-shadow:0 0 0 2px #2E4642}",
                                  ".bi-sw-cus{position:relative;", ".bi-pal-head{display:flex;")))
    check("F2 旧插入中心样式保持不变（面板 / 最近使用 / 条目选中 / 网格 / 图标 / 最近 chip 字体简写）",
          all(k in css for k in (".be-insert-pop{", ".bi-recent-chip{", ".bi-item.on{", ".be-ins-grid{", ".be-ig-cell.on{", ".be-ig-cell.cur{",
                                  ".bi-ico-db{", ".bi-ico-mind{", ".bi-ico-board{", "font:inherit;font-size:11.5px;font-weight:500;line-height:1.3")))

    # ================= 7) 真实浏览器验收结果（若本轮产物在） =================
    res_path = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.2", "验收结果_v0.20.2.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            check("G1 无头 Chrome 验收结果（验收截图_v0.20.2/验收结果_v0.20.2.json）：≥22 项全过、0 页面异常",
                  len(rs) >= 22 and not bad and not (d.get("pageErrors") or []), (len(rs), bad[:3], d.get("pageErrors")))
        except Exception as e:
            check("G1 无头 Chrome 验收结果可解析", False, str(e))
    else:
        print("SKIP G1 未找到验收结果文件（仅运行静态契约）")

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
