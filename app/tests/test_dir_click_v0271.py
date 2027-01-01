# -*- coding: utf-8 -*-
"""归墟 v0.27.1 · 目录树点击改为「展开 / 折叠」（静态契约 + 浏览器验收结果；不联网）：

用户批注截图：「点击目录是展开目录结构，不是进入目录后只显示当前目录内容；点击标题是展开目录结构，其它目录要同时显示」。

  A1 点目录行（标题）= 只展开 / 折叠该目录的下级：点击分支调用 dirToggle(path)，不再调用 selectDir 做筛选；空目录行不动作
  A2 dirToggle 允许任意目录（含「未分类」）折叠，仍存 localStorage 并重绘列表
  A3 默认始终渲染全部目录（root.children 全量映射），state.cat 只留给收件箱 / 右键「只看这个目录 / 只看未分类」的显式聚焦
  A4 根行「全部」= 展开全部目录（清空 dirClosed）+ 清空筛选 / 搜索；收件箱里点它回到知识库视图
  A5 右键菜单保留「只看这个目录」（显式聚焦，可点「全部」退出）；「只看未分类」保留
  A6 提示文案：目录行 title 含「点击展开 / 点击折叠」，空目录显示「空目录」，根行「点击展开全部目录并清空筛选」
  A7 原有目录功能不破坏：拖拽移动 / 新建子目录 / 重命名 / 删除 / 折叠箭头 data-dir-toggle / 收件箱 cat='未分类'
  A8 app.js 通过 node --check；验收脚本与验收结果存在且全部通过

运行：app/.venv/Scripts/python.exe app/tests/test_dir_click_v0271.py
"""
import json
import os
import shutil
import subprocess


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, ".."))
js = _web_js()

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def between(text, start, end):
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    if i < 0 or j < 0:
        return ""
    return text[i:j]


def main():
    # A1 点目录行 = 展开 / 折叠（不是筛选）
    h = between(js, "const dfolder = e.target.closest('.dir-row[data-dir-path]');", "const sel = e.target.closest('[data-action=\"sel\"]');")
    check("A1a 点目录行的分支调用 dirToggle(...) 并直接 return（不再是 selectDir）",
          "if (!dfolder.querySelector('.dir-caret.is-empty')) dirToggle(dfolder.dataset.dirPath || '');" in h
          and "selectDir" not in h, h[:300])
    check("A1b 旧行为已移除：不存在 selectDir(dfolder.dataset.dirPath …)；空目录（.dir-caret.is-empty）点了不动作",
          "selectDir(dfolder.dataset.dirPath" not in js and ".dir-caret.is-empty" in h)
    check("A1c 折叠箭头分支仍在（data-dir-toggle → dirToggle），与行点击同一函数",
          "const dtog = e.target.closest('[data-dir-toggle]');" in js
          and "if (dtog) { e.stopPropagation(); dirToggle(dtog.dataset.dirToggle); return; }" in js)

    # A2 dirToggle
    dt = between(js, "function dirToggle(path) {", "function dirFilterOn()")
    check("A2 dirToggle：不再排除「未分类」，任意路径都可折叠；仍 saveDirClosed() + renderList()",
          "if (!path) return;" in dt and "未分类" not in dt
          and "state.dirClosed[path] = 1;" in dt and "saveDirClosed(); renderList();" in dt
          and "v0.27.1" in dt, dt[:260])

    # A3 默认渲染全部目录
    rh = between(js, "function renderDirTreeHtml() {", "function clearListSearch()")
    check("A3 默认全量渲染目录：root.children 全部映射（受 filterOn 的标签 / 白名单 / 密级筛选影响），不再因点击而只剩一支",
          "root.children.filter(ch => !filterOn || ch.count > 0).map(ch => dirNodeHtml(ch, 1))" in rh
          and "else if (cat) {" in rh and "dirFindNode(root, cat)" in rh
          and "cat === '未分类'" in rh and "v0.27.1" in js)
    check("A3b 旧注释「选中某目录（state.cat）时只显示该目录分支」已改写为 v0.27.1 说明",
          "选中某目录（state.cat）时只显示该目录分支" not in js
          and "点击目录是展开目录结构，不是进入目录后只显示当前目录内容" in js)

    # A4 根行「全部」
    root = between(js, "const dall = e.target.closest('.dir-row[data-dir-all]');", "const sel = e.target.closest('[data-action=\"sel\"]');")
    check("A4 根行「全部」：清空 dirClosed 展开全部目录 + 清空 cat / tag / 搜索；在收件箱里点它会切回知识库视图",
          "if (state.view === 'inbox') { state.view = 'library'; setWorkspaceMode(); }" in root
          and "state.cat = ''; state.tag = ''; state.dirClosed = {}; saveDirClosed(); clearListSearch();" in root
          and "applyItemFilter(); renderListFilters(); renderList(); updateShell(); return;" in root, root[:320])

    # A5 右键「只看这个目录」
    om = between(js, "if (kind === 'dir') {", "} else if (kind === 'item') {")
    check("A5 右键菜单：目录行新增「只看这个目录」（filter-dir），「只看未分类」保留；点击后逐目录显式聚焦、可点「全部」退出",
          "['filter-dir', '只看这个目录', 'i-filter']" in om and "['filter', '只看未分类', 'i-filter']" in om
          and "else if (act === 'filter-dir') selectDir(key, true);" in js
          and "else if (act === 'filter') selectDir('未分类', true);" in js)

    # A6 提示文案
    check("A6 目录行 title：有子项时含「点击展开 / 点击折叠」、空目录含「空目录」；根行含「点击展开全部目录并清空筛选」",
          "` · 点击${closed ? '展开' : '折叠'}`" in js and "' · 空目录'" in js
          and "点击展开全部目录并清空筛选" in js)

    # A7 原有能力保留
    check("A7 原有目录能力保留：拖拽落点 / 新建子目录 / 重命名 / 删除 / 收件箱 cat='未分类' / 树内条目行 data-id",
          "moveItemToDir(id, tp)" in js and "data-dir-new-sub=" in js and "openDirRenameModal(key)" in js
          and "confirmDeleteDir(key)" in js and "if (state.view === 'inbox') state.cat = '未分类';" in js
          and 'data-id="${esc(it.id)}"' in js and "data-dir-toggle=" in js)

    # A8 语法与验收
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", os.path.join(WEB, "app.js")], capture_output=True, text=True)
        check("A8a app.js 语法检查（node --check）通过", r.returncode == 0, (r.stderr or "")[:200])
    else:
        print("SKIP A8a 未找到 node，跳过语法检查")
    e2e = os.path.join(ROOT, ".workbuddy", "_e2e_v0271_dirs", "e2e.mjs")
    if os.path.isfile(e2e):
        e2e_src = open(e2e, encoding="utf-8").read()
        check("A8b 验收脚本存在且覆盖关键场景（点标题折叠 / 展开、其它目录仍在、子目录独立、只看这个目录、全部展开、收件箱、刷新持久化）",
              all(k in e2e_src for k in ("点「阅读剪藏」标题", "读书心得仍同时显示", "子目录", "只看这个目录", "展开全部目录", "收件箱", "localStorage", "其它目录仍在")))
    else:
        print("SKIP A8b 私有验收脚本（.workbuddy/_e2e_v0271_dirs/e2e.mjs）不入库，跳过")
    res_path = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.27.1", "验收结果_v0.27.1.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(open(res_path, encoding="utf-8").read())
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            check("A8c 无头 Chrome 验收结果（验收截图_v0.27.1/验收结果_v0.27.1.json）：全部通过、页面异常 0、截图 ≥ 7 张",
                  len(rs) >= 18 and not bad and not (d.get("pageErrors") or []) and len(d.get("shots") or []) >= 7,
                  (len(rs), bad[:3], d.get("pageErrors"), len(d.get("shots") or [])))
        except Exception as e:  # noqa: BLE001
            check("A8c 验收结果可解析", False, str(e))
    else:
        print("SKIP A8c 未找到验收结果文件")

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
