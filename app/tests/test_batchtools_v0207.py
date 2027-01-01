# -*- coding: utf-8 -*-
"""归墟 v0.20.7 · 多选后上方编辑工具图标（删除 / 导出 / 移动）契约测试。

用户批注截图（列表栏「目录」细行红框）：「多选后在上方显示编辑工具ICON；删除ICON：选中几个删除几个；
导出ICON：在安全级别内导出；移动ICON：弹出选择位置」。
覆盖：
  A 前端：目录细行插入 dirSelToolsHtml（已选 N + 删除 / 导出 / 移动 三个图标，位于 ＋ 左边）；
    未多选不显示；搜索平铺模式多选也显示；点击委托 handleDirSelAct；
    批量删除逐条 DELETE（只删选中的，锁定跳过，清选择）；批量移动弹窗选目录逐条 PATCH category（锁定 / 同目录跳过）；
    批量导出逐条 /export?format=md（白名单 / 敏感库 / 密级受限跳过，可导出合并为 1 个 Markdown 下载，全被拦弹窗说明）；
    清空选择时 renderTabBar 同步隐藏底部多选条
  B 样式：.dir-sel-tools / .dir-sel-n / .dir-tool（含 danger 悬停）
  C 真实无头 Chrome 验收结果（验收截图_v0.20.7/验收结果_v0.20.7.json）：13 项全过、0 页面异常

运行：app/.venv/Scripts/python app/tests/test_batchtools_v0207.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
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
    idx = rd(os.path.join(WEB, "index.html"))
    tools = between(js, "function dirSelToolsHtml() {", "function renderDirTreeHtml() {")
    del_func = between(js, "function batchDeleteSelected() {", "function openDirPickerBatch() {")
    pick = between(js, "function openDirPickerBatch() {", "async function batchMoveSelected(")
    move = between(js, "async function batchMoveSelected(", "async function batchExportSelected(")
    exp = between(js, "async function batchExportSelected(", "function closeDirMenu()")
    rtree = between(js, "function renderDirTreeHtml() {", "function clearListSearch()")
    rlist = between(js, "function renderList() {", "async function openItem(")

    print("== A 前端多选工具 ==")
    check("A1 未多选不显示：dirSelToolsHtml 仅当 checkedItemIds().length > 0 才返回工具条（已选 N）",
          "const n = checkedItemIds().length;" in tools and "if (!n) return '';" in tools
          and 'class="dir-sel-tools" id="dirSelTools"' in tools and 'class="dir-sel-n">已选 ${n}</span>' in tools
          and 'checkedItemIds' in js and "function checkedItemIds() { return (state.checked || []).filter(id => !!itemById(id)); }" in js)
    check("A2 三个编辑图标：删除 data-dir-sel=delete（#i-trash，danger）、导出 export（#i-download）、移动 move（#i-move），tooltip 写明选中数量与作用",
          'data-dir-sel="delete"' in tools and '#i-trash' in tools and 'dir-tool danger' in tools
          and 'data-dir-sel="export"' in tools and '#i-download' in tools
          and 'data-dir-sel="move"' in tools and '#i-move' in tools
          and 'title="删除选中的 ${n} 篇（移入回收站）"' in tools
          and 'title="导出选中的 ${n} 篇（在安全级别内导出）"' in tools
          and 'title="移动选中的 ${n} 篇到目录…"' in tools)
    check("A3 显示位置：目录细行「目录」与 ＋ 之间插 ${dirSelToolsHtml()}；搜索平铺模式多选也显示工具行",
          "<span>目录</span>${dirSelToolsHtml()}<button class=\"dir-new\"" in rtree
          and "const selTools = dirSelToolsHtml();" in rlist
          and "list-dir-grp\"><span>${state.q ? '搜索结果' : '列表'}</span>${selTools}</div>" in rlist)
    check("A4 点击委托：#list 点击最前处理 [data-dir-sel] → handleDirSelAct（delete → 批量删除 / export → 批量导出 / move → 移动弹窗）",
          "const dsel = e.target.closest('[data-dir-sel]');" in js and "handleDirSelAct(dsel.dataset.dirSel)" in js
          and "function handleDirSelAct(act) {" in js and "if (act === 'delete') batchDeleteSelected();" in js
          and "else if (act === 'export') batchExportSelected();" in js and "else if (act === 'move') openDirPickerBatch();" in js)
    check("A5 删除图标：选中几个删几个 —— 只对勾选条目逐个 DELETE，锁定跳过并说明，确认框写清数量，删后从 checked 移除并刷新列表 / 回收站角标",
          "const unlocked = its.filter(it => !it.locked), lockedN = its.length - unlocked.length;" in del_func
          and "confirmBox('移入回收站'" in del_func and "个条目文件夹移到本库的 99_回收站/" in del_func
          and "已锁定条目会被跳过" in del_func
          and "await api('/items/' + encodeURIComponent(it.id), { method: 'DELETE' });" in del_func
          and "state.checked = (state.checked || []).filter(x => x !== it.id);" in del_func
          and "await refreshItems(); updateShell(); renderTabBar(); renderBatchBar();" in del_func
          and "跳过锁定 ${lockedN} 篇" in del_func)
    check("A6 移动图标：弹出选择位置（未分类 + 全部目录），选后逐条 PATCH category，已在该目录 / 锁定跳过并汇报数量",
          "function openDirPickerBatch() {" in js and "移动 ${its.length} 篇条目到目录" in pick
          and 'data-dir-pick=""' in pick and "data-dir-pick=\"${esc(p)}\"" in pick and "closeModal(); batchMoveSelected(t);" in pick
          and "const to = dirNormCat(target);" in move and "if (it.locked) { lockedN++; continue; }" in move
          and "if (dirNormCat(it.category) === to) { same++; continue; }" in move
          and "body: JSON.stringify({ category: to })" in move
          and "已移动 ${moved} 篇到" in move and "await refreshItems(); updateShell();" in move)
    check("A7 导出图标：在安全级别内导出 —— 逐条走 GET /export?format=md 同一规则（白名单 / 敏感库 / 密级受限失败跳过），可导出合并为 1 个 Markdown 文件（批量导出_N篇_时间.md）下载",
          "api('/items/' + encodeURIComponent(it.id) + '/export?format=md')" in exp
          and "skipped.push({ it, msg: e.message" in exp
          and "downloadBlob(content, 'text/markdown;charset=utf-8', `批量导出_${got.length}篇_${stamp}.md`)" in exp
          and "归墟批量导出" in exp and "已导出 ${got.length} 篇（安全级别内）" in exp
          and "跳过 ${skipped.length} 篇（受保护 / 敏感库 / 密级限制）" in exp)
    check("A8 全部被安全级别拦住：不下载，弹窗「没有可导出的条目」列出原因；导出 / 删除不破坏原 bottom bar 文案",
          "if (!got.length) {" in exp and "没有可导出的条目" in exp and "均受安全级别 / 受保护白名单 / 敏感库限制，未导出" in exp
          and "上方图标可删除 / 导出 / 移动" in js)
    check("A9 清空选择联动：renderTabBar 空选择分支同步调用 renderBatchBar（修复清空后底部多选条不隐藏）；清空按钮清 checked 并重绘",
          "if (!ids.length) { bar.hidden = true; bar.innerHTML = ''; if (dp) dp.classList.remove('has-v5tabbar'); renderBatchBar(); return; }" in js
          and "if (b.dataset.batch === 'clear') { state.checked = []; renderList(); renderTabBar(); }" in js)
    check("A10 图标符号存在：index.html 内 i-trash / i-download / i-move 图标定义可被引用",
          'id="i-trash"' in idx and 'id="i-download"' in idx and 'id="i-move"' in idx)

    print("== B 样式 ==")
    seg = css[css.index("v0.20.7 增量"):]
    check("B1 工具条样式：.list-pane .dir-sel-tools（靠右、flex、gap）+ .dir-sel-n 计数 + .dir-tool（22px 方形圆角、悬停底色、danger 红、图标 14px）",
          ".list-pane .dir-sel-tools{display:inline-flex; align-items:center; gap:1px; flex:none; margin-left:auto; margin-right:2px}" in seg
          and ".list-pane .dir-sel-n{font-size:10.5px; font-weight:600; color:#96702F; white-space:nowrap; margin-right:3px}" in seg
          and ".list-pane .dir-tool{width:22px; height:22px;" in seg
          and ".list-pane .dir-tool:hover{background:#EEF0F5; color:#121316}" in seg
          and ".list-pane .dir-tool.danger:hover{background:#FDF3F1; color:#B4463C}" in seg
          and ".list-pane .dir-tool .ic{width:14px; height:14px}" in seg)

    print("== C 浏览器验收 ==")
    res_dir = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.7")
    res_path = os.path.join(res_dir, "验收结果_v0.20.7.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            pngs = [f for f in os.listdir(res_dir) if f.lower().endswith(".png")]
            check("C1 无头 Chrome 验收结果（验收截图_v0.20.7/验收结果_v0.20.7.json）：13 项全过、0 页面异常、≥8 张截图",
                  len(rs) >= 13 and not bad and not (d.get("pageErrors") or []) and len(pngs) >= 8,
                  (len(rs), bad[:3], d.get("pageErrors"), len(pngs)))
            names = [r.get("name", "") for r in rs if r.get("ok")]
            check("C2 验收覆盖：勾选 1/2 篇出现三图标、移动弹窗与入目录、删除 2 篇入回收站、安全级别内导出跳过受保护、全拦弹窗、锁定跳过、清空隐藏、刷新残留",
                  any(x.startswith("T2 ") for x in names) and any(x.startswith("T4 ") for x in names)
                  and any(x.startswith("T4b ") for x in names) and any(x.startswith("T5 ") for x in names)
                  and any(x.startswith("T5b ") for x in names) and any(x.startswith("T6 ") for x in names)
                  and any(x.startswith("T7 ") for x in names) and any(x.startswith("T8 ") for x in names)
                  and any(x.startswith("T8b ") for x in names) and any(x.startswith("T9 ") for x in names)
                  and any(x.startswith("T10 ") for x in names), names[:16])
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
