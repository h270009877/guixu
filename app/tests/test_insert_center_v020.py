# -*- coding: utf-8 -*-
"""归墟 v0.20.0 · 语雀风插入中心回归测试。

覆盖：
  1) 前端静态契约：13 项分组命令、搜索归一化、最多 5 个最近使用、无匹配空态、
     可访问性属性、鼠标/键盘选择、表格 8×8 行列网格；
  2) 表格形状：1..8 行列夹取、表头列名、表体行数与可编辑尾段；
  3) 三类办公块原位直插：先 POST 原件 → 服务端返回 marker → OfficeInline.hydrate →
     立即 save()；插入 HTML 末尾追加 <p><br></p>，避免办公块位于文末后无法续写；
  4) 后端 HTTP 冒烟：同一正文可创建并保存 table / mind / board 三个办公块。

真实浏览器交互验收另见验收报告；本文件不依赖 Chrome / Playwright。
运行：app/.venv/Scripts/python app/tests/test_insert_center_v020.py
"""
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402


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


def _web_js():
    """v0.30.0：前端拆为 app.js + modules/*.js，契约串在合并文本中查找。"""
    paths = [os.path.join(WEB, "app.js")]
    mdir = os.path.join(WEB, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, f) for f in sorted(os.listdir(mdir)) if f.endswith(".js")]
    return "\n".join(rd(p) for p in paths)


def main():
    idx = rd(os.path.join(WEB, "index.html"))
    be = rd(os.path.join(WEB, "body-edit.js"))
    app = _web_js()
    css = rd(os.path.join(WEB, "app.css"))

    # ================= 1) 命令表 / 可搜索面板静态契约 =================
    block = between(be, "const INSERT_ITEMS = [", "const INSERT_BY_KEY = {};")
    items = re.findall(r"\{ key: '([^']+)'", block)
    groups = re.findall(r"group: '([^']+)'", block)
    office = dict(re.findall(r"key: '([^']+)'.*?officeKind: '([^']+)'", block))
    check("首页：v0.20.0 资源版本（不再残留 v0.19.0），body-edit.js 缓存参数已更新",
          "v=0.20.0" in idx and "v=0.19.0" not in idx and 'src="/body-edit.js?v=0.20.0"' in idx, "")
    check("插入命令表：13 项、key 不重复、五组顺序为 基础/内容块/数据表/画板类/排版",
          len(items) == 13 and len(set(items)) == 13
          and list(dict.fromkeys(groups)) == ["基础", "内容块", "数据表", "画板类", "排版"], (items, groups))
    check("插入命令表：数据表 / 思维导图 / 画板映射 officeKind=table/mind/board",
          office == {"datatable": "table", "mind": "mind", "board": "board"}, office)
    check("插入命令表：保留图片 / 表格 / 分隔线 / 代码块 / 代码区选项 / 文本框 / 排版，且每项有 title·desc·icon·keywords",
          {"image", "table", "hr", "code", "code-options", "box", "h2", "quote", "bullet", "numbered"}.issubset(items)
          and all(("title:" in line and "desc:" in line and "icon:" in line and "keywords:" in line)
                  for line in block.splitlines() if line.lstrip().startswith("{ key: '")), "")
    check("最近使用：独立键 gx.insertRecent.v1、上限 5、去重、过滤 format 项并保留有效键",
          "const INS_RECENT_KEY = 'gx.insertRecent.v1';" in be and "const INS_RECENT_MAX = 5;" in be
          and "INSERT_BY_KEY[k] && !INSERT_BY_KEY[k].format && arr.indexOf(k) === i" in be
          and ".slice(0, INS_RECENT_MAX);" in be and "if (!it || it.format) return;" in be, "")
    check("搜索：去首尾空白/小写/去前导斜杠；按标题·分组·描述·keywords·hint·key 多词全部命中",
          "String(v == null ? '' : v).trim().toLowerCase().replace(/^\\/+/, '')" in be
          and "const hay = [it.title, it.group, it.desc, it.keywords, it.hint, it.key].join(' ').toLowerCase();" in be
          and "q.split(/\\s+/).every(function (w) { return hay.indexOf(w) >= 0; })" in be, "")
    check("插入面板：对话框 + 搜索框 + listbox/option + aria-activedescendant + aria-selected 状态",
          "slashEl.setAttribute('role', 'dialog');" in be and "slashEl.setAttribute('aria-label', '插入内容');" in be
          and 'id="beInsList" role="listbox"' in be and 'id="beInsSearch"' in be
          and "inp.setAttribute('aria-activedescendant', row.id);" in be
          and "b.setAttribute('aria-selected', on ? 'true' : 'false');" in be, "")
    check("无匹配空态 / 失焦关闭态：renderInsertItems 显示带关键词的提示并清空 active descendant",
          "没有匹配「' + String(insQuery || '').trim() + '」的插入项" in be
          and "inp0.removeAttribute('aria-activedescendant')" in be
          and "if (slashEl.contains(document.activeElement))" in be, "")

    # ================= 2) 键盘 / 鼠标 / 表格网格 =================
    check("键盘：↑↓ 在 insVisible 对象数组按 key 查找并循环；修复了字符串 indexOf 永远找不到活动项",
          "insVisible.findIndex(function (it) { return it.key === insActive; })" in be
          and "(i + 1) % insVisible.length : (i - 1 + insVisible.length) % insVisible.length" in be
          and "setInsActive(insVisible[next].key, false);" in be, "")
    check("键盘：表格行按 → 进入网格；网格内四方向夹取 1..8；Enter 按当前行列插表；Esc/Tab 关闭并恢复光标",
          "if (k === 'ArrowRight' && !insGridMode)" in be and "it && it.hasGrid" in be
          and "insGridMode = true;" in be
          and "insGridR = Math.max(1, insGridR - 1);" in be and "insGridR = Math.min(INS_GRID_MAX, insGridR + 1);" in be
          and "execSlashAt('table', { rows: r, cols: c });" in be
          and "if (k === 'Escape')" in be and "closeSlash(); restoreInsertAnchor();" in be, "")
    check("鼠标：悬停插入项切 active；悬停事件委托到 [data-ins]；最近使用 chip 点击可再次执行",
          "setInsActive(b.dataset.ins, true);" in be and "e.target.closest('[data-ins]')" in be
          and "const r = e.target.closest('[data-recent]');" in be
          and "execSlashAt(r.dataset.recent);" in be, "")
    check("鼠标：表格条目显示 8×8 网格（64 格），hover 实时标亮/显示尺寸，click 调 execSlashAt('table', rows, cols)",
          "const INS_GRID_MAX = 8;" in be and "r <= INS_GRID_MAX; r++" in be and "c <= INS_GRID_MAX; c++" in be
          and 'data-r="' + "' + r + '" + '" data-c="' + "' + c + '" in be
          and "if (it0 && it0.hasGrid && (!insGridEl || insGridEl.hidden)) showInsGrid(b);" in be
          and "paintInsGrid(Number(c.dataset.r) || 1, Number(c.dataset.c) || 1);" in be
          and "execSlashAt('table', { rows: Number(c.dataset.r) || 1, cols: Number(c.dataset.c) || 1 });" in be, "")
    tab = between(be, "function insertTable(rows, cols) {", "function insertHr() {")
    check("表格形状：rows/cols 四舍五入并夹取 1..8；1 列..cols 个 <th>列 n</th>；表体 rows-1 行 × cols 个空 td",
          "rows = Math.max(1, Math.min(INS_GRID_MAX, Math.round(Number(rows) || 3)));" in tab
          and "cols = Math.max(1, Math.min(INS_GRID_MAX, Math.round(Number(cols) || 3)));" in tab
          and "for (let c = 1; c <= cols; c++) head.push('<th>列 ' + c + '</th>');" in tab
          and "for (let r = 1; r < rows; r++) {" in tab
          and "const cell = '<td><br></td>';" in tab
          and "insertHtmlAtCaret(html, true);" in tab and "直接点单元格改字" in tab, "")
    check("表格尾段：原生表格始终带 <p><br></p>，插后可直接连续输入（不再卡在表格末尾）",
          "bodyRows.join('') + '</tbody>' : '') + '</table><p><br></p>';" in tab, "")

    # ================= 3) 三类办公块原位直插 =================
    office_fn = between(be, "async function insertInlineOfficeBlock(item) {", "/* 执行插入项：")
    check("办公块直插：校验可编辑与光标，防重入 _insertingOffice；浏览器不支持 OfficeInline.supports 才回退 onInsert",
          "if (!canEdit() || !item || !item.officeKind) return;" in office_fn
          and "if (inst._insertingOffice) {" in office_fn
          and "if (!(window.OfficeInline && OfficeInline.supports(kind))) {" in office_fn
          and "inst.ctx.onInsert(kind);" in office_fn, "")
    check("办公块直插：POST /items/{id}/office-blocks → 合并 d.item / office_blocks → marker → hydrate → rememberInsert → save",
          "async function insertInlineOfficeBlock(item) {" in office_fn
          and "encodeURIComponent(inst.item.id) + '/office-blocks'" in office_fn
          and "body: JSON.stringify({ kind: kind, title: title })" in office_fn
          and "live.office_blocks.push(d.block)" in office_fn
          and "const marker = '<!--office-block:' + d.block.id + '-->';" in office_fn
          and "OfficeInline.hydrate(inst.article, live);" in office_fn
          and "rememberInsert(item.key);" in office_fn and "if (cur === inst) await save();" in office_fn, "")
    check("办公块尾段修复：原位 HTML 末尾补 '<p><br></p>'，并附中文原因注释；表格/分隔线/图片仍保持一致",
          "const html = mdToHtml(marker, live.id, live.office_blocks, { edit: true }) + '<p><br></p>';" in office_fn
          and "可编辑尾段" in office_fn and "不必再想办法把光标移到 contenteditable=false 的块外" in office_fn, "")
    check("尾段持久化：序列化时只有文末空段落写入 <!--gx-tail-->，不再被空段忽略逻辑吞掉",
          "const lastEl = root.lastElementChild;" in be
          and "if (n === lastEl) push('<!--gx-tail-->');" in be
          and "if (!inner.replace(/<br\\s*\\/?>/gi, '').trim() && !n.querySelector('img')) {" in be, "")
    check("尾段还原：应用只认整行 gx-tail 注释，编辑模式还原为 <p><br></p>，读模式不产生额外空段",
          "const GX_TAIL_RE = /^\\s*<!--\\s*gx-tail\\s*-->\\s*$/;" in app
          and "if (GX_TAIL_RE.test(ln)) { flushP(); if (edit) out.push('<p><br></p>'); i++; continue; }" in app, "")
    check("插入执行：先 closeSlash + restoreInsertAnchor（/ 触发还删占位斜杠），再分派表格/图片/分隔线/代码/文本框/办公块/排版",
          "if (hadSlash) deleteSlashPlaceholder();" in between(be, "function execSlashAt(key, opts) {", "function handleSlashKey(e) {")
          and all(x in be for x in ("if (key === 'table')", "else if (key === 'hr')", "else if (key === 'code')",
                                     "else if (key === 'box')", "else if (item && item.officeKind)",
                                     "else if (key === 'h2')", "else if (key === 'quote')")), "")
    check("入口：空段落单独输入 / 时 maybeSlash 唤出；＋插入按钮调 openSlash(btn,false)，对外仍暴露 open/close",
          "if (v.slice(0, off) !== '/' || v.slice(off) !== '' || String(blk.textContent || '') !== '/') { closeSlash(); return; }" in be
          and "if (!slashOpen) openSlash(null, true);" in be
          and "openSlash(btn, false);" in be
          and "open: function () { openSlash(null, false); }, close: closeSlash," in be, "")
    check("边界回归：代码块/表格/办公块内不触发 /；工具栏下拉点 #beAddBtn 不再被全局 mousedown 先行关闭",
          "blk.querySelector('table, .of-block, .code-block, .gx-box')" in be
          and "#beCodeBtn, #beCodePop, #beAddBtn, #beInsertPop, #beInsGrid" in be, "")
    check("样式：归墟墨绿面板/网格/最近 chip/图标齐全；最近 chip font 简写已修正为可计算 11.5px",
          all(k in css for k in (".be-insert-pop{", ".bi-recent-chip{", ".bi-item.on{", ".be-ins-grid{",
                                  ".be-ig-cell.on{", ".be-ig-cell.cur{", ".bi-ico-db{", ".bi-ico-mind{", ".bi-ico-board{"))
          and "font:inherit;font-size:11.5px;font-weight:500;line-height:1.3" in css, "")
    check("资源边界：无新增前端第三方库 / 图标全部内联 SVG（INSERT_SVG）；插入面板字体继承归墟主题变量",
          "const INSERT_SVG = {" in be and "bi-ico bi-ico-" in be
          and "font-family:var(--font-body" in css, "")

    # ================= 4) 后端 HTTP 冒烟 =================
    tmp = tempfile.mkdtemp(prefix="gx_v020_insert_")
    core = None
    try:
        core = Core(tmp)
        lib = core.create_library("插入中心回归库")["library_id"]
        core.switch_library(lib)
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")
        r = c.post("/api/v1/items", json={"title": "插入中心直插回归", "body": "开头。\n\n结尾。", "topic": "通用"})
        iid = ((r.json() or {}).get("item") or {}).get("id", "")
        got = {}
        for kind in ("table", "mind", "board"):
            rr = c.post("/api/v1/items/%s/office-blocks" % iid, json={"kind": kind, "title": "插入验收-" + kind})
            bb = (rr.json() or {}).get("block") or {}
            got[kind] = (rr.status_code, bb.get("id", ""), bb.get("kind", ""))
        check("HTTP：同一正文可创建 table / mind / board 三个办公块（201，返回 block.id 与 kind）",
              bool(iid) and all(v[0] == 201 and v[1] and v[2] == k for k, v in got.items()), got)
        markers = ["开头。", "<!--office-block:%s-->" % got["mind"][1], "<!--office-block:%s-->" % got["table"][1],
                   "<!--office-block:%s-->" % got["board"][1], "<p><br></p>", "结尾。"]
        body = "\n\n".join(markers)
        r2 = c.patch("/api/v1/items/" + iid, json={"body": body})
        it = (c.get("/api/v1/items/" + iid).json() or {}).get("item") or {}
        blocks = {b.get("kind") for b in it.get("office_blocks") or []}
        check("HTTP：含三个 marker 的正文 PATCH 成功，读回 body 与 office_blocks 类型集合一致",
              r2.status_code == 200 and blocks == {"table", "mind", "board"}
              and all(x in (it.get("body") or "") for x in markers), (r2.status_code, blocks, it.get("version")))
        r3 = c.get("/api/v1/items/" + iid + "/office-blocks/" + got["board"][1])
        d = r3.json() if r3.status_code == 200 else {}
        check("HTTP：通过原位插入得到的 board 块可 GET 读取模型（新建原件为空白画板、readonly=false）",
              r3.status_code == 200 and (d.get("model") or {}).get("nodes") == []
              and d.get("readonly") is False, (r3.status_code, r3.text[:160]))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
