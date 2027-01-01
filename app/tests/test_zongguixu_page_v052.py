# -*- coding: utf-8 -*-
"""v0.52：问归墟（右侧 440px 悬浮抽屉）→ 总归墟（主程序内独立导航页面）。

背景：原「问归墟」是主程序上的悬浮抽屉，问答过程中生成的长回答 / 代码 / 表格显示不全、文字被裁切「出画」。
现改为 workspace 内的整页导航视图「总归墟」：侧栏新增入口（data-view="ask" / data-nav="ask"），
顶部标题栏「问归墟」按钮、工作台「问归墟」、活知识「统一入口」都改为切换到该页面。

覆盖：
  A index.html：侧栏「总归墟」入口 / #askWrap 整页容器（workspace 内）/ 旧抽屉移除 / 控件保留 / 资源版本
  B v026.css：整页布局、旧 fixed 抽屉样式清除、长文本 / 代码块 / 表格防溢出
  C ask.js：open→切换视图、enter、Esc 不再关闭、引用回跳、mdLite 围栏代码与 GFM 表格
  D app.js：NAV_ENTRIES、标题 / 导航高亮 / ask-mode / switchView / 深链 ?view=ask
  E 后端 nav.py：NAV_ENTRIES 注册 ask（可隐藏/恢复）+ 与 index.html data-nav 一致

运行：app/.venv/Scripts/python app/tests/test_zongguixu_page_v052.py
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:300]) if extra and not cond else ""))


def main():
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v026.css"), encoding="utf-8").read()
    askjs = open(os.path.join(WEB, "ask.js"), encoding="utf-8").read()
    appjs = _web_js()
    navpy = open(os.path.join(SERVER, "routers", "nav.py"), encoding="utf-8").read()

    # ---------- A index.html ----------
    check("A1 侧栏新增「总归墟」入口（data-view=ask / data-nav=ask / 标题说明）",
          'id="btnAskNav"' in html and 'data-view="ask"' in html and 'data-nav="ask"' in html
          and '<span class="v5n-tx">总归墟</span>' in html
          and 'title="总归墟：向整个知识库提问' in html)
    i_nav_mind = html.index('id="btnMind"')
    i_nav_ask = html.index('id="btnAskNav"')
    i_nav_tasks = html.index('id="btnTasks"')
    check("A2 侧栏顺序：活知识 → 总归墟 → 任务看板", i_nav_mind < i_nav_ask < i_nav_tasks, (i_nav_mind, i_nav_ask, i_nav_tasks))
    check("A3 问归墟改为 workspace 内整页容器（#askWrap > #askDrawer.ask-page，位于列表栏之前）",
          '<section class="ask-wrap" id="askWrap" hidden' in html
          and '<div class="ask-page" id="askDrawer">' in html
          and html.index('id="askWrap"') < html.index('id="listPane"')
          and html.index('id="readerWrap"') < html.index('id="askWrap"'))
    check("A4 旧右侧悬浮抽屉与关闭按钮已移除（不再有 ask-drawer / askClose / </aside> 抽屉）",
          'class="ask-drawer"' not in html and 'id="askClose"' not in html
          and 'ask-drawer' not in askjs)
    check("A5 问答控件全部保留（模式 / 范围 / 引擎 / 原子模式 / 提示 / 消息区 / 表单）",
          all(k in html for k in ('id="askModeDocs"', 'id="askModeAtoms"', 'data-ask-mode="docs"', 'data-ask-mode="atoms"',
                                  'id="askScope"', 'id="askEngine"', 'id="askAtomMode"', 'id="askHint"',
                                  'id="askMsgs"', 'id="askForm"', 'id="askInput"', 'id="askSend"', 'id="askSub"')))
    check("A6 页面主标题为「总归墟」", '<b>总归墟</b>' in html)
    check("A7 引用资源版本已更新（v026.css → 0.53.0 / ask.js → 0.52.0）",
          '/v026.css?v=0.53.0' in html and '/ask.js?v=0.52.0' in html)
    check("A8 顶栏「问归墟」按钮保留并提示指向总归墟",
          'id="btnAsk"' in html and 'total' not in html and '「总归墟」问答主页' in html)

    # ---------- B v026.css ----------
    check("B1 整页视图布局：.ask-wrap / .workspace.askpage-mode（避开 .ask-mode 页签按钮类名）/ 隐藏列表栏详情栏 / .ask-page",
          ".ask-wrap{display:none;flex:1;min-width:0;min-height:0" in css
          and ".workspace.askpage-mode .ask-wrap{display:flex}" in css
          and ".workspace.askpage-mode .list-pane,.workspace.askpage-mode .detail-pane{display:none !important}" in css
          and ".ask-page{flex:1;min-width:0;width:100%;max-width:1180px;margin:0 auto" in css
          and "flex-direction:column;min-height:0}" in css)
    check("B2 旧 fixed 440px 抽屉样式已清除（无 .ask-drawer / askIn 动画 / z-index:55）",
          ".ask-drawer" not in css and "@keyframes askIn" not in css
          and "width:440px;max-width:94vw;z-index:55" not in css)
    check("B3 消息区内部滚动、页头与输入框固定（flex:1 + overflow-y:auto + overflow-x:hidden）",
          ".ask-page .ask-msgs{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;" in css
          and ".ask-page .ask-head{" in css and ".ask-page .ask-form{" in css)
    check("B4 防「出画」：气泡 / 答案区强制换行（max-width:100% + min-width:0 + overflow-wrap:anywhere）",
          ".ask-page .ask-bubble{font-size:13.5px;line-height:1.8;max-width:100%;min-width:0;overflow-wrap:anywhere;word-break:break-word}" in css
          and ".ask-page .ask-ans{max-width:100%;overflow-wrap:anywhere;word-break:break-word}" in css
          and ".ask-page .ask-err-tx{overflow-wrap:anywhere}" in css)
    check("B5 代码块与表格样式：.ask-pre 横向滚动 / .ask-tbl 可滚 + 单元格换行",
          ".ask-pre{max-width:100%" in css and "overflow-x:auto" in css and "white-space:pre" in css
          and ".ask-tbl{max-width:100%" in css and ".ask-tbl th,.ask-tbl td{" in css
          and ".ask-tbl th,.ask-tbl td{padding:6px 10px;border-bottom:1px solid var(--line-soft);text-align:left;vertical-align:top;overflow-wrap:anywhere;word-break:break-word" in css)
    check("B6 宽版页头 / 优化选项 / 加高输入框（与阅读室 / 任务看板整页节奏一致）",
          ".ask-bar{flex:none;display:flex;align-items:center;justify-content:space-between" in css
          and ".ask-page .ask-title b{font-size:21px;font-weight:750" in css
          and ".ask-page .ask-send{height:46px;padding:0 24px" in css
          and "@media (max-width:900px){" in css)
    check("B7 窄屏不再写死 440px / 抽屉定位（无 position:fixed 的 .ask-* 容器）",
          ".ask-wrap{display:none;flex:1" in css and "position:fixed" not in css.split("/* ---------- v0.52 总归墟整页布局")[1])

    # ---------- C ask.js ----------
    check("C1 导出 GxAsk（新增 enter 供 switchView 调用；保留 close 兼容旧调用）",
          "window.GxAsk = { open, close, enter, init, setMode };" in askjs
          and "function enter()" in askjs and "function close() { /* no-op */ }" in askjs)
    check("C2 open() 先切到 ask 视图（已在则 enter）；带问题直接发送",
          "if (state.view !== 'ask' && typeof switchView === 'function') switchView('ask');" in askjs
          and "if (q) { const inp = $('#askInput'); if (inp) inp.value = String(q); send(); }" in askjs
          and "if (state.view === 'ask') inp.focus();" in askjs)
    check("C3 不再给 body 加 ask-open 类（旧抽屉痕迹清除）",
          "classList.add('ask-open')" not in askjs and "classList.remove('ask-open')" not in askjs)
    check("C4 Esc 不再关闭整页（无 Escape 关闭监听）", "e.key === 'Escape'" not in askjs and "askClose" not in askjs)
    check("C5 点引用条目 [n]：切回全部知识并打开条目",
          "switchView('library'); openItem(id); return;" in askjs and "close(); switchView('library')" not in askjs)
    check("C6 原子精答提示里的「活知识设置」：切到活知识再开今日页签",
          "if (typeof switchView === 'function') switchView('mind'); window.GxMind.openTab('today');" in askjs)
    check("C7 顶栏「问归墟」按钮：直接进入总归墟页面（不再 toggle 关闭）",
          "const b = $('#btnAsk'); if (b) b.onclick = () => open('');" in askjs)
    check("C8 mdLite 支持围栏代码块（ask-pre）与 GFM 表格（ask-tbl）",
          "/^\\s*```/.test(ln)" in askjs and '<pre class="ask-pre"><code>' in askjs
          and "isTblSep" in askjs and '<div class="ask-tbl"><table>' in askjs
          and "<th>" in askjs and "<td>" in askjs and "i = j - 1;" in askjs)
    check("C9 两种模式与四个出口保留（条目检索 / 原子精答 / 存为新条目 / 追加 / 转任务 / 思想卡）",
          all(k in askjs for k in ("条目检索", "原子精答", "/ask/status", "'/ask'", "/mind/ask", "/ask/append",
                                   "/tasks", "/capture/note", "/mind/thoughts/save-answer", "存为思想卡")))

    # ---------- D app.js ----------
    check("D1 NAV_ENTRIES 含总归墟（导航设置可显隐）", "{ key: 'ask', label: '总归墟' }" in appjs)
    check("D2 updateShell：标题「总归墟」/ 副标题 / 导航高亮 / 不被兜底清除",
          "} else if (v === 'ask') {" in appjs
          and "if (t) t.textContent = '总归墟';" in appjs
          and "向整个知识库提问 · 条目检索 / 原子精答" in appjs
          and "mark('btnAskNav', v === 'ask');" in appjs
          and "'btnReader', 'btnAssist', 'btnAskNav', 'btnAiNav'].includes(b.id)" in appjs)
    check("D3 setWorkspaceMode：askpage-mode 切换 + #askWrap 显隐",
          "ws.classList.toggle('askpage-mode', state.view === 'ask');" in appjs
          and "const tw = $('#tasksWrap'), cw = $('#cronWrap'), sw = $('#skillsWrap'), rw = $('#readerWrap'), asw = $('#assistWrap'), aw = $('#askWrap'), aiw = $('#aiWrap');" in appjs
          and "if (aw) aw.hidden = state.view !== 'ask';" in appjs)
    check("D4 switchView('ask') 调用 GxAsk.enter()",
          "if (v === 'ask' && window.GxAsk) window.GxAsk.enter();" in appjs)
    check("D5 深链 ?view=ask 可直达总归墟",
          "if (wantView && ['tasks', 'cron', 'skills', 'reader', 'assist', 'ask', 'ai'].includes(wantView)) switchView(wantView);" in appjs)
    check("D6 工作台「问归墟」仍走 GxAsk.open(q)（已自动切到总归墟页面）",
          "if (window.GxAsk) { window.GxAsk.open(q); return; }" in appjs)
    check("D7 旧列表栏可视化与详情区不受影响（showList 仅 library / inbox）",
          "const showList = state.view === 'library' || state.view === 'inbox';" in appjs)

    # ---------- E 后端 nav.py ----------
    check("E1 nav.py NAV_ENTRIES 注册 ask=总归墟（活知识之后、任务看板之前）",
          '{"key": "ask", "label": "总归墟"}' in navpy
          and navpy.index('"label": "活知识"') < navpy.index('"label": "总归墟"') < navpy.index('"label": "任务看板"'))

    data = tempfile.mkdtemp(prefix="gx_zgx_")
    try:
        core = Core(data)
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")
        d = c.get("/api/v1/nav/settings").json()
        ent = {e["key"]: e for e in d.get("entries", [])}
        check("E2 GET /nav/settings 返回 ask 入口（标签=总归墟，默认显示）",
              ent.get("ask", {}).get("label") == "总归墟" and ent.get("ask", {}).get("hidden") is False
              and len(ent) == 17, ent.get("ask"))
        r = c.patch("/api/v1/nav/settings", json={"hidden": ["ask"]})
        d2 = r.json()
        ent2 = {e["key"]: e for e in d2.get("entries", [])}
        check("E3 PATCH hidden=['ask'] 可隐藏总归墟入口（落盘 + entries.hidden=True）",
              r.status_code == 200 and d2.get("hidden") == ["ask"] and ent2.get("ask", {}).get("hidden") is True,
              (r.status_code, d2))
        d3 = c.patch("/api/v1/nav/settings", json={"hidden": []}).json()
        check("E4 恢复显示成功", d3.get("hidden") == [] and {e["key"]: e for e in d3["entries"]}["ask"]["hidden"] is False)
        r = c.patch("/api/v1/nav/settings", json={"hidden": ["nope"]})
        check("E5 未知入口仍 400（白名单校验未放宽）", r.status_code == 400 and "未知的导航入口" in r.json()["error"]["message"])
        # index.html 的 data-nav 与后端 NAV_ENTRIES 完全一致
        import re
        idx_keys = re.findall(r'data-nav="([a-z]+)"', html)
        api_keys = [e["key"] for e in d["entries"]]
        check("E6 index.html 侧栏 data-nav 集合与后端 NAV_ENTRIES 一致",
              sorted(set(idx_keys)) == sorted(api_keys) and len(idx_keys) == len(api_keys),
              (idx_keys, api_keys))
    finally:
        shutil.rmtree(data, ignore_errors=True)

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
