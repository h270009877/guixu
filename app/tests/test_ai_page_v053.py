# -*- coding: utf-8 -*-
"""v0.53：智能分析（弹窗）→ 主程序内独立整页「智能分析」。

背景：智能分析原为 .modal.ai-modal 弹窗（候选筛选 → 确认卡 → 确认发送 → 台账），
占位池 / 分析方向 / 候选列表 / 确认卡在弹窗里空间局促且遮挡页面。
现改为 workspace 内独立页面（#aiWrap > #aiPage），与总归墟 / 任务看板 / 阅读室同一套整页视图机制：
侧栏「智能分析」/ 顶栏「智能分析」/ 工作台入口 / 页签栏与批量条入口都切到该页；页面内提供「返回」。

覆盖：
  A index.html：workspace 内 #aiWrap / #aiPage、位于列表栏之前、资源版本
  B v026.css：ai-mode 整页布局、隐藏列表 / 详情、页面内排版与操作栏
  C app.js：renderAiModal 渲染到 #aiPage（不再 modal()）、enterAiPage / openAiModal / closeAiPage、
    switchView('ai')、setWorkspaceMode ai-mode、updateShell 标题 / 导航高亮、深链 ?view=ai、原入口保留
  D 既有智能分析前端接线断言仍成立（仅分析项目占位文件可确认 / attachments / 占位文件展示）
  E 后端 nav.py：ai 入口保留在 NAV_ENTRIES，GET / 返回含 aiWrap

运行：app/.venv/Scripts/python app/tests/test_ai_page_v053.py
"""
import os
import re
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
    appcss = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()
    appjs = _web_js()
    navpy = open(os.path.join(SERVER, "routers", "nav.py"), encoding="utf-8").read()

    # ---------- A index.html ----------
    check("A1 侧栏「智能分析」入口保留（data-view=ai / data-nav=ai）",
          'id="btnAiNav"' in html and 'data-view="ai"' in html and 'data-nav="ai"' in html
          and '<span class="v5n-tx">智能分析</span>' in html)
    check("A2 工作区内新增整页容器 #aiWrap > #aiPage（位于列表栏之前）",
          '<section class="ai-wrap" id="aiWrap" hidden aria-label="智能分析">' in html
          and '<div class="ai-page" id="aiPage"></div>' in html
          and html.index('id="aiWrap"') < html.index('id="listPane"'))
    check("A3 顶栏「智能分析」按钮仍在（打开整页而非弹窗）",
          'id="btnAi"' in html and 'class="ai-btn"' in html)
    check("A4 样式版本提升（/v026.css?v=0.53.0）", '/v026.css?v=0.53.0' in html)
    check("A5 智能分析不再依赖弹窗根（#modalRoot 仍为其他弹窗保留）",
          'id="modalRoot"' in html and 'id="aiModal"' not in html)

    # ---------- B v026.css ----------
    check("B1 整页布局：.ai-wrap 默认隐藏 / ai-mode 显示 / 隐藏列表栏与详情栏",
          ".ai-wrap{display:none;flex:1;min-width:0;min-height:0;overflow-y:auto;overflow-x:hidden;padding:0 2px 6px 0}" in css
          and ".workspace.ai-mode .ai-wrap{display:block}" in css
          and ".workspace.ai-mode .list-pane,.workspace.ai-mode .detail-pane{display:none !important}" in css)
    check("B2 页面容器 .ai-page 宽版排版（max-width:1080px，不再受 720px 弹窗宽度限制）",
          ".ai-page{width:100%;max-width:1080px;margin:0 auto;padding:16px 26px 46px}" in css)
    check("B3 页面内样式补齐：标题 / 提示 / 警告 / 操作栏 / 候选与结果放宽高度",
          all(k in css for k in (".ai-page-head h2{", ".ai-page .hint{", ".ai-page .warn-box{",
                                 ".ai-page .foot{display:flex;justify-content:flex-end;",
                                 ".ai-page .ai-cand{max-height:52vh}", ".ai-page .ai-result{max-height:none}")))
    check("B4 占位池 / 分析方向样式在整页内继续生效（.v5aip-grid / textarea.v5aip-dir / .v5aip-slot）",
          ".v5aip-grid{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px}" in appcss
          and ".ai-page textarea.v5aip-dir{display:block;width:100%;min-height:88px;" in css
          and ".ai-page .v5aip-slot.full{padding:10px 8px 8px}" in css)

    # ---------- C app.js ----------
    check("C1 renderAiModal 渲染到 #aiPage，不再调用 modal() 生成弹窗",
          "const wrap = $('#aiPage');" in appjs
          and "wrap.innerHTML = `<div class=\"ai-page-head\">" in appjs
          and "modal(`<h2>智能分析" not in appjs
          and "'ai-modal')" not in appjs)
    check("C2 页面头部有「返回」按钮并绑定 closeAiPage；原取消 / 完成 / 关闭按钮改为返回",
          "data-ai-back" in appjs and "← 返回" in appjs
          and "const backBtn = wrap.querySelector('[data-ai-back]');" in appjs
          and "if (backBtn) backBtn.onclick = closeAiPage;" in appjs
          and "wrap.querySelectorAll('[data-close]').forEach(b => { b.onclick = closeAiPage; });" in appjs)
    check("C3 入口统一走 openAiModal() → enterAiPage(true) → switchView('ai')，记录并返回上一视图",
          "async function enterAiPage(reset) {" in appjs
          and "async function openAiModal() {" in appjs
          and "function closeAiPage() {" in appjs
          and "if (state.view !== 'ai') { switchView('ai'); return; }" in appjs
          and "switchView(back);" in appjs)
    check("C4 switchView('ai') 进入页面（复用已有 aiState 或首次拉取状态）",
          "if (v === 'ai') enterAiPage(false);" in appjs)
    check("C5 setWorkspaceMode：ai-mode 切换 + #aiWrap 显隐",
          "ws.classList.toggle('ai-mode', state.view === 'ai');" in appjs
          and "const tw = $('#tasksWrap'), cw = $('#cronWrap'), sw = $('#skillsWrap'), rw = $('#readerWrap'), asw = $('#assistWrap'), aw = $('#askWrap'), aiw = $('#aiWrap');" in appjs
          and "if (aiw) aiw.hidden = state.view !== 'ai';" in appjs)
    check("C6 updateShell：标题「智能分析」/ 副标题 / 导航高亮 / 不被兜底清除",
          "} else if (v === 'ai') {" in appjs
          and "if (t) t.textContent = '智能分析';" in appjs
          and "候选筛选 → 确认卡 → 确认发送 → 台账" in appjs
          and "mark('btnAiNav', v === 'ai');" in appjs
          and "'btnReader', 'btnAssist', 'btnAskNav', 'btnAiNav'].includes(b.id)" in appjs)
    check("C7 深链 ?view=ai 可直达智能分析页",
          "if (wantView && ['tasks', 'cron', 'skills', 'reader', 'assist', 'ask', 'ai'].includes(wantView)) switchView(wantView);" in appjs)
    check("C8 滚动位置恢复改为记录 #aiWrap scrollTop（不再查 .modal-mask > .modal）",
          "const sc = $('#aiWrap');" in appjs and "const sc2 = $('#aiWrap');" in appjs
          and ".modal-mask > .modal" not in appjs)
    check("C9 页面内事件绑定收敛到 wrap（勾选 / 移出占位 / 点空位选文件）",
          "wrap.querySelectorAll('.ai-cb').forEach(cb => {" in appjs
          and "wrap.querySelectorAll('[data-aip-rm]').forEach(b => {" in appjs
          and "wrap.querySelectorAll('[data-aip-pick]').forEach(b => {" in appjs)
    check("C10 原入口未变：顶栏按钮 / 页签栏 / 批量条 / 工作台都调用 openAiModal",
          "$('#btnAi').onclick = () => openAiModal().catch(e => toast(e.message));" in appjs
          and "if (e.target.closest('#tabAiBtn')) { openAiModal().catch(err => toast(err.message)); return; }" in appjs
          and "else if (b.dataset.batch === 'ai') openAiModal().catch(err => toast(err.message));" in appjs
          and "else if (v === 'ai') await openAiModal();" in appjs)

    # ---------- D 既有前端接线（v0.52 仅分析项目占位文件）不回归 ----------
    check("D1 生成确认卡按钮启用条件只看「分析项目」占位池是否为空",
          "(!cd || !pool.length || s.busy) ? 'disabled' : ''" in appjs
          and "!s.picked.size || s.busy" not in appjs)
    check("D2 点击校验：未选资料但分析项目有占位文件时放行",
          "if (!aiState.picked.size && !locals.length) { toast('请先在「分析项目」放入至少一个文件" in appjs
          and "const locals = aiState.local || [];" in appjs)
    check("D3 /ai/confirm 请求体携带 attachments（仅 name/size/ext/kind，不含文件内容）",
          "locals.map(f => ({ name: f.name, size: f.size || 0, ext: f.ext || '', kind: f.kind || '' }))" in appjs
          and "item_ids: [...aiState.picked], attachments, direction: dir" in appjs)
    check("D4 确认卡展示占位文件（数量 / 清单 / 说明）与「文件本身不随本次请求发送」",
          "const ccAtt = cc.attachments || [];" in appjs and "ccAtt.map(a =>" in appjs
          and "占位文件 ${esc(ccAtt.length)} 个" in appjs and "文件本身不随本次请求发送" in appjs
          and "不读取真实内容（不随本次请求发送）" not in appjs)

    # ---------- E 后端 ----------
    check("E1 nav.py NAV_ENTRIES 保留 ai=智能分析（阅读室之后、操作日志之前）",
          '{"key": "ai", "label": "智能分析"}' in navpy
          and navpy.index('"label": "阅读室"') < navpy.index('"label": "智能分析"') < navpy.index('"label": "操作日志"'))
    idx_keys = re.findall(r'data-nav="([a-z]+)"', html)

    data = tempfile.mkdtemp(prefix="gx_aipg_")
    try:
        core = Core(data)
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")
        d = c.get("/api/v1/nav/settings").json()
        ent = {e["key"]: e for e in d.get("entries", [])}
        check("E2 GET /nav/settings：ai 入口存在且默认显示（17 项，含外部协助）",
              ent.get("ai", {}).get("label") == "智能分析" and ent.get("ai", {}).get("hidden") is False
              and ent.get("assist", {}).get("label") == "外部协助" and len(ent) == 17, ent.get("ai"))
        api_keys = [e["key"] for e in d["entries"]]
        check("E3 index.html 的 data-nav 集合与后端 NAV_ENTRIES 一致",
              sorted(set(idx_keys)) == sorted(api_keys) and len(idx_keys) == len(api_keys),
              (idx_keys, api_keys))
        r = c.get("/")
        check("E4 GET / 返回首页含智能分析整页容器 #aiWrap / #aiPage，且不缓存旧 css",
              r.status_code == 200 and 'id="aiWrap"' in r.text and 'id="aiPage"' in r.text
              and '/v026.css?v=0.53.0' in r.text)
        r = c.get("/app.js")
        check("E5 GET /app.js 提供新脚本（renderAiModal 渲染 #aiPage，无智能分析 modal）",
              r.status_code == 200 and "const wrap = $('#aiPage');" in r.text
              and "modal(`<h2>智能分析" not in r.text)
    finally:
        shutil.rmtree(data, ignore_errors=True)

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
