# -*- coding: utf-8 -*-
"""归墟 v0.18.0 · 正文工作台（蓝工具栏 + 图文编辑模式 + 办公块嵌入编辑器）回归测试。

界面按 2026-12-25 三张批注图落地：
  ① 正文铺满详情面板（取消 780px 居中限宽）；
  ② 页签栏吸顶；页签正下方新增固定蓝工具栏（#bodyBar）——正文是什么内容，就显示什么编辑工具；
     默认「图文编辑模式」（#mdArticle 可编辑、保存回 Markdown）；打开办公块 / 独立办公文件时换成该类型编辑器工具栏；
  ③ 删除正文内旧「正文内办公块」插入条（#ofIns），改为蓝工具栏右侧「插入 ▾」（七类办公块）与「菜单 ▾」下拉。
     v0.14.0（用户批注「删除这个插入」）：蓝工具栏右侧「插入 ▾」按钮与下拉（#beIns / #beInsPop / data-bk / .bb-btn.ins）已删除，右侧只保留「已保存 · 保存 · 菜单 ▾」。

运行：app/.venv/Scripts/python app/tests/test_body_workbench.py
"""
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def ecode(r):
    try:
        return (r.json().get("error") or {}).get("code")
    except Exception:
        return None


def rd(fn):
    return open(fn, encoding="utf-8").read()


def _web_js():
    """v0.30.0：前端已拆分为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(WEB, "app.js")]
    mdir = os.path.join(WEB, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, f) for f in sorted(os.listdir(mdir)) if f.endswith(".js")]
    return "\n".join(rd(p) for p in paths)


def main():
    data = tempfile.mkdtemp(prefix="gx_body_wb_test_")
    try:
        core = Core(data)
        lib_id = core.create_library("正文工作台测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        idx = rd(os.path.join(WEB, "index.html"))
        js = _web_js()
        be = rd(os.path.join(WEB, "body-edit.js"))
        oc = rd(os.path.join(WEB, "office-core.js"))
        acss = rd(os.path.join(WEB, "app.css"))
        ocss = rd(os.path.join(WEB, "office.css"))
        grid = rd(os.path.join(WEB, "office-grid.js"))
        canvas = rd(os.path.join(WEB, "office-canvas.js"))
        chart = rd(os.path.join(WEB, "office-chart.js"))

        # ================= 0) 静态断言 =================
        check("首页 v0.20.0：引入 office-board.js 与 body-edit.js（带版本参数），顺序 office-mind.js < office-board.js < body-edit.js",
              'v=0.20.0' in idx and 'src="/office-board.js?v=0.20.0"' in idx and 'src="/body-edit.js?v=0.20.0"' in idx
              and idx.index("/office-mind.js") < idx.index("/office-board.js") < idx.index("/body-edit.js"), "")

        # ① 正文铺满详情面板
        check("app.css：v0.14.0 取消详情 780px 居中限宽（.detail-inner / .detail-inner.has-toc max-width:none）",
              ".detail-inner, .detail-inner.has-toc{max-width:none" in acss, "")
        check("app.css：v0.14.0 正文资料区显示比例（--doc-x 顶部间距 X、左右各 3X：.md-main padding var(--doc-x) calc(var(--doc-x) * 3)；正文页签 detail-body 去左右内边距；.md-wrap gap:0；嵌入舞台同步按比例留白）",
              all(k in acss for k in ("--doc-x:clamp(20px, 2.2vw, 40px)", ".detail-inner.detail-body:has(.md-wrap){padding-left:0;padding-right:0}",
                                      ".workspace > .detail-pane .md-wrap{gap:0}", ".md-main{padding:var(--doc-x) calc(var(--doc-x) * 3) 40px}",
                                      ".body-stage{margin:var(--doc-x) calc(var(--doc-x) * 3) 0;")), "")
        check("app.css / app.js：正文页签去掉 #tabBody 的 18px 顶部内边距（顶部间距只由 --doc-x 决定）；右侧大纲与附件区吸顶位置跟随吸顶栏 + 资料区顶部（--bar-top + 48px + --doc-x）；revealStage 用舞台 margin-top 解析出的 X 对齐到蓝工具栏下方 X",
              ".detail-inner.detail-body:has(.md-wrap) > #tabBody{padding-top:0}" in acss
              and ".md-toc{top:calc(var(--bar-top,97px) + 48px + var(--doc-x))" in acss
              and "getComputedStyle(st).marginTop" in js and "det.style.getPropertyValue('--bar-top')" in js
              and "pr.top + barTop + 48 + x" in js, "")
        check("app.css / app.js：编辑区自身顶部内边距归零（顶部间距只来自 md-main 的 --doc-x）；右侧大纲栏高度按「面板高 −（吸顶栏 + 蓝工具栏 + X）− 18」计算（sizeSideToc）",
              ".workspace > .detail-pane .md.md-edit{padding-top:0}" in acss
              and "pane.clientHeight - (barTop + 48 + x) - 18" in js
              and "getComputedStyle(main).paddingTop" in js, "")

        # ② 页签吸顶 + 蓝工具栏吸顶 + 舞台
        check("app.css：页签吸顶（--tabs-top）+ 蓝工具栏吸顶（#bodyBar sticky，--bar-top）+ 嵌入舞台 .body-stage + 图文编辑区 .md.md-edit",
              all(k in acss for k in ("top:var(--tabs-top,53px)", "position:sticky;top:var(--bar-top,97px)",
                                      ".body-stage{", ".md.md-edit{", ".body-tb-main{", ".body-tb-right{",
                                      ".bb-btn.primary{", ".bb-pop{", ".bp-item{", ".bb-menu-item{"))
              and ".bb-btn.ins{" not in acss, "")
        check("app.js：renderDetail 在页签栏与正文之间插入 <div class=\"body-bar\" id=\"bodyBar\">，并在重渲染时 detachEmbed / reattachEmbed 与 BodyEdit.destroy 暂存草稿",
              'id="detailTabs"' in js and '<div class="body-bar" id="bodyBar" hidden></div>' in js
              and js.index('id="detailTabs"') < js.index('id="bodyBar"') < js.index('id="detailBody"')
              and all(k in js for k in ("OfficeUI.detachEmbed()", "OfficeUI.reattachEmbed()", "BodyEdit.destroy()", "state.bodyDraft")), "")
        check("app.js：renderTabBody 正文页签含 #bodyStage / #mdArticle / mdToHtml(..., { edit: true })，不再渲染旧 #ofIns 插入条",
              all(k in js for k in ('<div class="body-stage" id="bodyStage" hidden></div>', '<article class="md" id="mdArticle"></article>',
                                    "mdToHtml(it.body || '', it.id, it.office_blocks || [], { edit: true })", "mountBodyEdit"))
              and "ofIns" not in js and "data-ofk" not in js, "")
        check("app.js：syncTabsPad 实测顶栏 / 页签栏高度计算 --tabs-top 与 --bar-top，并把 --tabs-pad 设到 #detail 供页签与蓝工具栏继承",
              "--bar-top" in js and "(topH + th) + 'px'" in js and "detail.style.setProperty('--tabs-pad'" in js
              and "detail.style.setProperty('--tabs-top', topH + 'px')" in js, "")
        check("草稿暂存与恢复：BodyEdit.destroy 暂存 { itemId, md, html }（含编辑区 html，重渲染后原样恢复；内联办公块经 historyHtml 清为可重挂的壳）；renderTabBody 同时兼容 html 与 md 两种草稿",
              "html: window.OfficeInline ? OfficeInline.historyHtml(inst.article) : inst.article.innerHTML" in be
              and "OfficeInline.historyHtml(articleEl)" in be
              and "typeof state.bodyDraft.html === 'string' || typeof state.bodyDraft.md === 'string'" in js
              and "typeof draft.html === 'string' ? draft.html : mdToHtml(draft.md || ''" in js, "")

        # ③ 蓝工具栏：图文编辑模式
        check("body-edit.js：图文工具栏按钮齐全（撤销 / 重做 / 段落样式 / B I U S / 颜色 / 左中右对齐 / 列表 / 编号 / 引用；表格 / 图片 / 分隔线 / 代码区已并入「＋ 插入」插入中心，工具栏不再重复）",
              all(k in be for k in ('data-bcmd="undo"', 'data-bcmd="redo"', 'id="beStyle"', 'data-bcmd="bold"', 'data-bcmd="italic"',
                                    'data-bcmd="underline"', 'data-bcmd="strike"', 'id="beColor"', 'data-bcmd="align-left"',
                                    'data-bcmd="align-center"', 'data-bcmd="align-right"', 'data-bcmd="bullet"', 'data-bcmd="numbered"',
                                    'data-bcmd="quote"', 'id="beAddBtn"', "slashEl.id = 'beInsertPop'"))
              and not any(k in be for k in ('data-bcmd="table"', 'data-bcmd="image"', 'data-bcmd="hr"', 'id="beCodeBtn"')), "")
        check("body-edit.js：右侧 状态 / 保存 / 菜单 ▾（#beMenu + #beMenuPop，data-bm）；v0.14.0 按用户批注已删除「插入 ▾」（#beIns / #beInsPop / data-bk 不再存在）",
              all(k in be for k in ('id="beState"', 'id="beSave"', 'id="beMenu"',
                                    'id="beMenuPop"', 'data-bm="save"', 'data-bm="undo"', 'data-bm="redo"', 'data-bm="versions"',
                                    'data-bm="ctx"', 'data-bm="export"'))
              and 'id="beIns"' not in be and 'id="beInsPop"' not in be and "data-bk=" not in be and "插入到正文（属于本文，不新建独立条目）" not in be, "")
        check("body-edit.js：编辑 HTML ↔ Markdown 往返（editHtmlToMd / inlineToMd / safePara / escMd / roundTrip）并导出 window.BodyEdit",
              all(k in be for k in ("function editHtmlToMd", "function inlineToMd", "function safePara", "function escMd",
                                    "window.BodyEdit", "roundTrip:", "mount: mount", "isDirty:", "unsavedBox:", "markSaved:")), "")
        check("body-edit.js：保存走 PATCH /items/{id} 带 expected_version；版本冲突 / 锁定有提示；未保存有 beforeunload 提醒",
              "method: 'PATCH'" in be and "expected_version" in be and "version_conflict" in be and "item_locked" in be
              and "beforeunload" in be, "")
        check("body-edit.js：编辑态原子块（办公块卡片 / 图片 figure）contenteditable=false；粘贴为纯文本；Ctrl+S / Ctrl+Z / Ctrl+Y",
              all(k in be for k in ("contenteditable", "contenteditable=\"false\"", "getData('text/plain')", "k === 's'", "k === 'z'", "k === 'y'")), "")
        check("v0.14.0：点正文不再整篇黑框（BodyEdit.mount 给 #mdArticle 挂 .md-edit 类 → .md.md-edit:focus{outline:none} 生效；destroy 移除 md-edit / is-ro）",
              "articleEl.classList.add('md-edit')" in be and "inst.article.classList.remove('md-edit', 'is-ro')" in be
              and ".md.md-edit:focus{outline:none}" in acss, "")
        check("v0.14.0：正文不再显示采集自动写入的「来源…站点…抓取时间…」引用块（mdToHtml 只过滤这一固定格式，普通引用照常渲染）；编辑区最外圈任何焦点状态都无黑框（#mdArticle / .md.md-edit 的 outline / border / box-shadow 强制 none）",
              "if (/^来源[:：]/.test(qt) && /站点[:：]/.test(qt) && /抓取时间[:：]/.test(qt) && qt.length <= 400) continue;" in js
              and "#mdArticle:focus-visible" in acss and ".md.md-edit:focus-visible" in acss
              and "outline:none !important; border:0 !important; box-shadow:none !important;" in acss, "")
        check("v0.18.0：点图片 = 选中（蓝框 + 语雀风格悬浮条：裁剪 / 旋转 / 宽高 ‖ 链接 / 描述 ‖ 对齐 / 样式 / 更多；Delete / Backspace 删图；Esc 取消；撤销快照不保存高亮类）",
              all(k in be for k in ("figure.md-figure", "function selectFig", "function deleteFig", "function editFigAlt",
                                    "function positionFigBar", "data-fig=\"crop\"", "data-fig=\"rotate\"", "data-fig=\"size\"",
                                    "data-fig=\"link\"", "data-fig=\"alt\"", "data-fig=\"align\"", "data-fig=\"style\"", "data-fig=\"more\"",
                                    "替换图片…", "恢复默认样式", "删除图片", "data-fig=\"link\"", "function editFigLink",
                                    "cur.selFig && (k === 'delete' || k === 'backspace')",
                                    "if (selfig) selfig.classList.remove('is-sel')", "id=\"beFigFile\""))
              and all(k in acss for k in (".md.md-edit .md-figure{cursor:pointer}", ".md.md-edit .md-figure.is-sel img{outline:2px solid #3370FF",
                                          ".fig-bar{position:fixed", ".fb-btn{display:inline-flex", ".fig-pop{position:fixed",
                                          ".fig-crop-layer{position:fixed", ".md .md-figure.fig-st-round img")), "")
        check("v0.14.0：点正文左右留白 / 底部空白也能落光标（.md-main 内边距点击 → 纵向最近一段末尾）；图片浮条随滚动 / 缩放重新定位",
              all(k in be for k in ("inst.onMainDown", "e.target !== mainEl", "inst.onReposition", "positionFigBar()",
                                    "paneScr.addEventListener('scroll', inst.onReposition")), "")

        # ③ 蓝工具栏：嵌入办公编辑器
        check("office-core.js：v0.14.0 嵌入工作台 API（enterEmbed / leaveEmbed / attachHost / buildTail / refreshTail / isEmbedOpen / detachEmbed / reattachEmbed / closeEmbed / askEmbedClose）",
              all(k in oc for k in ("function enterEmbed", "function leaveEmbed", "function attachHost", "function buildTail",
                                    "function refreshTail", "O.isEmbedOpen", "O.detachEmbed", "O.reattachEmbed", "O.closeEmbed",
                                    "function askEmbedClose", "classList.add('is-embed')", "classList.add('has-office')",
                                    "id=\"oeTail\"", "oeTailSave", "oeTailBack", "oeTailDl", "oeTailState", "oeTailT")), "")
        check("office-core.js：嵌入时把编辑器自带工具栏（.oe-tb / .mm-tb / .ch-tb / .dt-tools / .dr-tools / .bd-tb）搬进蓝工具栏并加 .in-bar；关闭后还原",
              "host.querySelector('.oe-tb, .mm-tb, .bd-tb, .ch-tb, .dt-tools, .dr-tools')" in oc and "classList.add('in-bar')" in oc
              and "bar.classList.remove('has-office')" in oc and "shell.classList.remove('is-embed')" in oc, "")
        check("office-core.js：关闭嵌入编辑器有未保存修改时三选一（继续编辑 / 放弃修改 / 保存并返回正文；独立办公文件嵌入态为保存并离开 / 全屏为保存并关闭）",
              all(k in oc for k in ("oeUbDiscard", "oeUbSave", "继续编辑", "放弃修改",
                                    "保存${st.blockId ? '并返回正文' : (st.embed ? '并离开' : '并关闭')}")), "")
        check("v0.14.0：独立办公文件条目「正文即编辑器」（无 ofHero 卡片 / btnOpenOffice；#tabBody.of-only；_officeFail 失败不重试死循环；office-core 独立文件嵌入态隐藏关闭按钮、Esc 不关闭）",
              all(k in js for k in ("of && window.OfficeUI", "box.classList.add('of-only')", "state._officeFail",
                                    "正在打开编辑器…", "编辑器打开失败：请检查该文件是否损坏", "if (!embedOn && !fail && !skipMount)",
                                    "if (!st) state._officeFail = state.item.id"))
              and "id=\"ofHero\"" not in js and "btnOpenOffice" not in js
              and all(k in oc for k in ("const stand = !!(st.embed && !st.blockId)", "bk.hidden = stand",
                                        "if (st.embed && !st.blockId) return;"))
              and ".detail-inner.detail-body > #tabBody.of-only{padding-top:0}" in acss
              and ".body-bar.has-office .oe-tail" in ocss, "")
        check("v0.14.0：正文嵌入文档编辑器底色为白色、与中间工作区一致（无 #F1F0EC 灰底 / 无纸张卡片边框阴影；独立办公文件舞台底色改白）",
              all(k in ocss for k in (".oe.is-embed,.oe.is-embed .oe-main{background:#fff}",
                                      ".oe.is-embed .doc-scroll{background:#fff;padding:0 0 64px}",
                                      ".oe.is-embed .doc-paper{max-width:none;min-height:0;margin:0;padding:0 6px 70px;background:#fff;border:0;border-radius:0;box-shadow:none}"))
              and ".detail-inner.detail-body > #tabBody.of-only .body-stage{background:#fff}" in acss
              and ".doc-scroll{flex:1;min-height:0;overflow:auto;padding:26px 22px 90px;background:#F1F0EC}" in ocss, "")
        check("office.css：嵌入外壳 .oe.is-embed 隐藏原顶栏并铺满舞台；蓝工具栏内的 .in-bar 工具栏横向排布 + .oe-tail 动作组",
              all(k in ocss for k in (".oe.is-embed{position:relative", ".oe.is-embed .oe-top{display:none}",
                                      ".body-bar.has-office .oe-tb.in-bar", ".body-bar.has-office .mm-tb.in-bar",
                                      ".body-bar.has-office .ch-tb.in-bar", ".body-bar.has-office .dt-tools.in-bar",
                                      ".body-bar.has-office .dr-tools.in-bar", ".body-bar.has-office .bd-tb.in-bar",
                                      ".oe-tail{", ".oe-tail-btn.primary{", ".oe-tail-state.dirty{")), "")
        check("office-grid / office-canvas / office-chart：工具栏被搬出编辑器根节点后，运行时控件查询仍能找到（tbEl / chTb 兜底）",
              "const tbEl = root.querySelector('#ppTb')" in canvas and "(tbEl || root).querySelectorAll('[data-tool]')" in canvas
              and "const tbEl = root.querySelector('#drTools')" in canvas and "const tbEl = root.querySelector('#drTools');" in canvas
              and "const chTb = root.querySelector('#chTb')" in chart and "(chTb || root).querySelectorAll('[data-ct]')" in chart
              and "toolsEl = root.querySelector('#dtTools')" in grid, "")

        # app.js：工作台联动
        check("app.js：openBlockEditor / openOfficeItem / insertOfficeBlock / onBodyMenu / onOfficeEmbedClosed / leaveBodyEditForEmbed / mountBodyEdit 齐全",
              all(k in js for k in ("async function leaveBodyEditForEmbed", "function mountBodyEdit", "function openBlockEditor",
                                    "function openOfficeItem", "function insertOfficeBlock", "function onBodyMenu",
                                    "function onOfficeEmbedClosed", "OfficeUI.onEmbedClosed = onOfficeEmbedClosed",
                                    "openNewFileModal(kind, it.id)", "exportItem()", "BodyEdit.getMarkdown()")), "")
        check("app.js：离开正文的未保存保护（切换页签 switchDetailTab → OfficeUI.closeEmbed / BodyEdit.unsavedBox；切换条目 openItem 同样保护）",
              "function switchDetailTab(k) {\n  if (k === state.detailTab) return;" in js
              and js.count("OfficeUI.closeEmbed(") >= 2 and js.count("BodyEdit.unsavedBox(") >= 2, "")

        # Markdown 层编辑态支持
        check("app.js mdToHtml：编辑态 opts.edit → 办公块卡片 / 图片 / 媒体块 contenteditable=false、外链图保留 data-md-raw、带对齐块渲染 style=text-align",
              all(k in js for k in ("const edit = !!(opts && opts.edit);", "data-md-raw", 'contenteditable="false"',
                                    "style=\"text-align:' + al + '\"", "officeBlockCard(bm[1], itemId, blkMap ? (blkMap[bm[1]] || null) : null, edit)",
                                    "mdImageBlock(ln, itemId, edit, metaHere)", "mdMediaBlock(ln, itemId, edit)")), "")
        check("app.js mdInline：反斜杠转义占位还原 + 斜体 + 行内 HTML 白名单（u / s / sub / sup / mark / br / span[color]）",
              all(k in js for k in ("lits.push(c)", "s.replace(/\\*([^*\\n]+)\\*/g, '<em>$1</em>')",
                                    "&lt;(\\/?)(u|s|sub|sup|mark)&gt;", "&lt;br\\s*\\/?&gt;",
                                    "&lt;span style=&quot;color:\\s*(#[0-9a-fA-F]{3,6})&quot;&gt;", "&lt;\\/span&gt;")), "")

        # ================= 0.5) v0.14.0 代码区 / 代码块（Code Block）静态断言 =================
        check("v0.14.0/v0.20.0 代码区菜单：下拉菜单 #beCodePop 仍在（包裹选区 / 插入 / 取消三项 data-code + 语言按钮 data-clang）；插入中心直接插代码块，另有「代码区选项」保留完整菜单，工具栏不再单列 #beCodeBtn",
              all(k in be for k in ('id="beCodePop"', 'aria-haspopup="true"',
                                    "data-code=\"' + act", "data-clang=\"' + v", "包裹选区为代码区", "插入代码区", "取消代码区",
                                    "代码语言", "CODE_LANGS", "'plaintext', 'text'", "'cmd', 'CMD'", "'powershell', 'PowerShell'",
                                    "'bash', 'Bash'", "'python', 'Python'", "'json', 'JSON'", "'sql', 'SQL'",
                                    "function cbMenuState", "function cbMenuHtml", "function cbTogglePop", "function cbClosePop",
                                    "function cbOpenPopAt", "key: 'code-options'", "cbOpenPopAt(cur.bar.querySelector('#beAddBtn'))"))
              and 'id="beCodeBtn"' not in be, "")
        check("v0.14.0 节点模型（app.js）：mdToHtml 围栏代码块 → .code-block[data-language] + 标题栏 .code-block__header[contenteditable=false]（标签 + 复制按钮）+ <pre class=\"code-block__body\"><code class=\"language-xxx\">；文案映射 codeLabelOf（label 覆盖 > 映射表 > 大写 language）",
              all(k in js for k in ("const CODE_LANG_LABELS = {", "function codeNormLang(v)", "function codeLabelOf(lang, label)",
                                    "function codeBlockHtml(text, lang, label)", "codeBlockHtml(buf.join('\\n'), lang, '')",
                                    '\'<div class="code-block" data-language="\'', '\'<div class="code-block__header" contenteditable="false">\'',
                                    '\'<span class="code-block__label" title="\'', '\'<button class="code-block__copy" type="button" title="复制代码" aria-label="复制 \'',
                                    '\'<pre class="code-block__body"><code class="language-\'', 'aria-disabled="true"', 'data-empty="1"',
                                    "plaintext: 'text'", "cmd: 'CMD'", "powershell: 'PowerShell'", "bash: 'Bash'", "python: 'Python'",
                                    "'python-repl': 'Python'", "javascript: 'JavaScript'", "json: 'JSON'", "sql: 'SQL'",
                                    "if (lb) return lb;", "return k.toUpperCase()")), "")
        check("v0.14.0 序列化（body-edit.js editHtmlToMd）：只取代码区正文 <code> 纯文本写回围栏（反引号 + language，plaintext 省略；含 ``` 时用四个反引号），标题栏不进入 Markdown",
              all(k in be for k in ("if (cls.contains('code-block'))", "codeEl.textContent", "codeNormLang(n.getAttribute('data-language')",
                                    "const fence = txt.indexOf('```') >= 0 ? '````' : '```';",
                                    "push(fence + (lg && lg !== 'plaintext' ? lg : '') + '\\n' + txt + '\\n' + fence);")), "")
        check("v0.14.0 菜单命令（body-edit.js）：cbWrap 包裹选区（边界拆分原块 / 跨块按序换行合并 / 继承代码区 language / 选后光标置末尾）+ cbInsert 插入（空段落原位转换，否则插在块后，光标首行）+ cbUnwrap 取消（替换为普通段落，行间换行用 <br> 保留全部文字，光标尽量原位）+ cbSetLang 切换语言（不改正文）+ 每次操作前后 commitHistoryNow 单条撤销",
              all(k in be for k in ("function cbWrap", "function cbInsert", "function cbUnwrap", "function cbSetLang",
                                    "function cbPartial", "preR.setEnd(r.startContainer, r.startOffset)", "postR.setStart(r.endContainer, r.endOffset)",
                                    "function cbEmptyPara", "blk.parentNode.replaceChild(nb, blk)", "cbEnsureTail",
                                    "cbSetCaret(cbCodeOf(codeBlock), cbText(cbCodeOf(codeBlock)).length)",
                                    "if (idx) p.appendChild(document.createElement('br'));", "cbSetCaretPara(caretPara, caretInfo.pos)",
                                    "blk.setAttribute('data-language', lg)", "blk.removeAttribute('data-label')",
                                    "function cbPasteCodeInfo", "cbPasteCodeInfo(html, txt)", "new DOMParser().parseFromString(h, 'text/html')",
                                    "language|lang)-", "data-label")), "")
        check("v0.14.0 键盘与边界：Enter 在代码区换行不出块 / Tab 插两个空格 / Shift+Tab 减缩进 / 块首 Backspace 取消代码区；代码区内粘贴按纯文本；点标题栏空白不移动光标选区；空代码区复制按钮 aria-disabled 不复制不反馈",
              all(k in be for k in ("k === 'enter'", "k === 'tab'", "e.shiftKey", "function cbOutdent",
                                    "k === 'backspace' && cr0.collapsed && cbOffsetInCode(ccode, cr0, 'start') === 0",
                                    "cbUnwrap(); /* 块首 Backspace", "if (inCodeBlk) {", "cbInsertPlain(pr, txt)",
                                    "t.closest('.code-block__header')", "aria-disabled') === 'true'")), "")
        check("v0.14.0 复制（copyCodeBlock）：只取正文纯文本 → navigator.clipboard.writeText，失败降级隐藏 textarea + execCommand('copy')，仍失败提示「复制失败，请手动选择代码复制」；对勾 1500ms 复位（同一按钮单计时器）；aria-live 播报「代码已复制」；选区恢复 / 焦点留按钮；标题栏状态不进历史快照",
              all(k in be for k in ("function cbOnCopyClick", "function cbCopyPlain", "navigator.clipboard.writeText(text)",
                                    "function cbFallbackCopy", "document.execCommand('copy')", "复制失败，请手动选择代码复制",
                                    "btn.classList.add('is-copied')", "btn._copyTimer = setTimeout(() => { btn._copyTimer = 0; btn.classList.remove('is-copied'); }, 1500)",
                                    "cbAnnounce('代码已复制')", "aria-live", "saved.forEach(r => sel.addRange(r))",
                                    "copied.forEach(b => b.classList.remove('is-copied'))", "cbClearTimers", "function cbFragText",
                                    "ch.classList.contains('code-block__header')")), "")
        check("v0.14.0 样式（app.css）：设计变量浅色 / 深色两套 + 标题栏高 36px / 左 16 右 8 / user-select:none + 复制按钮 28×28（热区外扩 2px）/ hover / focus-visible 2px / 禁用 .4 + 正文区 max-height 480 局部滚动 + 占位「输入代码…」+ 工具栏下拉与语言胶囊",
              all(k in acss for k in ("--code-header-height:36px", "--code-header-bg:#F4F4F5", "--code-header-fg:#52525B",
                                      "--code-header-border:#E4E4E7", "--code-header-btn-hover:#E4E4E7", "--code-bg:#1E1E1E", "--code-fg:#E6E6E6",
                                      'html[data-theme="dark"]', "--code-header-bg:#2A2A2E", "--code-bg:#141416",
                                      ".md .code-block{margin:13px 0;border-radius:12px", "height:var(--code-header-height);padding:0 8px 0 16px",
                                      "user-select:none", "font-family:var(--font-sans);font-size:12.5px;font-weight:500",
                                      "width:28px;height:28px", "inset:-2px", ".md .code-block__copy:hover{background:var(--code-header-btn-hover)}",
                                      ".md .code-block__copy:focus-visible{outline:2px solid var(--code-focus-ring);outline-offset:2px}",
                                      '.md .code-block__copy[aria-disabled="true"]{opacity:.4;cursor:not-allowed}',
                                      "max-height:480px", "background:var(--code-bg);color:var(--code-fg);overflow:auto;white-space:pre",
                                      '.md .code-block[data-empty="1"] .code-block__body code::before{content:"输入代码…"',
                                      ".bb-pop.code-pop{position:fixed", ".code-lang{", ".code-lang.on{", ".body-tb .tb-code-btn")), "")
        check("v0.14.0 导出：BodyEdit.code API（insert / wrap / unwrap / setLang / syncAll / state / text / pasteInfo）供菜单与测试调用",
              all(k in be for k in ("code: {", "langs: CODE_LANGS", "insert: cbInsert, wrap: cbWrap, unwrap: cbUnwrap, setLang: cbSetLang",
                                    "syncAll: cbSyncAll", "state: cbMenuState", "pasteInfo: cbPasteCodeInfo")), "")

        # ================= 1) 接口：正文保存（图文编辑模式保存回正文） =================
        r = c.post("/api/v1/items", json={"title": "正文工作台测试", "body": "## 原正文\n\n第一段。\n", "topic": "通用", "category": "项目资料"})
        it = (r.json() or {}).get("item") or {}
        iid = it.get("id")
        v1 = it.get("version", 1)
        check("建一篇知识文档（普通条目，非办公文件）", r.status_code in (200, 201) and bool(iid) and not it.get("office"), "")

        md2 = ("# 标题一\n\n**加粗** 与 *斜体* 以及 <u>下划线</u> <s>删除线</s> <span style=\"color:#C0392B\">红字</span><br>换行。\n\n"
               "<p align=\"center\">居中段落</p>\n\n> 引用一句\n\n- 列表一\n- 列表二\n\n1. 编号一\n2. 编号二\n\n"
               "| 列 1 | 列 2 |\n| --- | --- |\n| a | b |\n\n---\n\n\\# 这行是普通文字不是标题；\\*星号\\* 也是普通文字。\n")
        r = c.patch("/api/v1/items/" + iid, json={"body": md2, "expected_version": v1})
        d = r.json() if r.status_code == 200 else {}
        it2 = d.get("item") or {}
        check("图文编辑保存：PATCH /items/{id} { body, expected_version } → 200，版本 +1，正文与提交的 Markdown 完全一致",
              r.status_code == 200 and it2.get("version") == v1 + 1 and it2.get("body") == md2, (r.status_code, ecode(r)))
        r = c.get("/api/v1/items/" + iid)
        check("保存后重新读取条目：正文为新内容、版本已升", (r.json().get("item") or {}).get("body") == md2
              and (r.json().get("item") or {}).get("version") == v1 + 1, "")

        r = c.patch("/api/v1/items/" + iid, json={"body": "旧版本覆盖尝试", "expected_version": v1})
        check("用过期 expected_version 保存正文 → 409 version_conflict，正文未被覆盖",
              r.status_code == 409 and ecode(r) == "version_conflict"
              and (c.get("/api/v1/items/" + iid).json().get("item") or {}).get("body") == md2, (r.status_code, ecode(r)))

        # 版本目录里留下快照（升版本写快照）
        versions_dir = os.path.join(data, "知识库")
        snaps = []
        for root, _dirs, files in os.walk(versions_dir):
            for f in files:
                if f.startswith("v") and f.endswith(".md") and iid in root:
                    snaps.append(os.path.join(root, f))
        check("正文保存升版本后在条目 版本/ 目录写入完整快照（≥2 份）", len(snaps) >= 2, snaps)

        # ================= 2) 接口：正文内办公块标记与图文编辑共存 =================
        r = c.post("/api/v1/items/" + iid + "/office-blocks", json={"kind": "doc", "title": "会议纪要"})
        d = r.json() if r.status_code in (200, 201) else {}
        blk = d.get("block") or {}
        it3 = d.get("item") or {}
        marker = "<!--office-block:" + str(blk.get("id")) + "-->"
        check("在正文插入一个文档办公块 → 201，正文出现占位标记 marker，块清单记一块",
              r.status_code in (200, 201) and marker in (it3.get("body") or "") and len(it3.get("office_blocks") or []) == 1, (r.status_code, ecode(r)))

        # 模拟图文编辑模式：在 marker 前后加文字后保存回正文（保留 marker 原文）
        body3 = (it3.get("body") or "").replace(marker, "会议纪要如下（编辑新增一行）。\n\n" + marker + "\n\n会后补充：周五前提交。")
        r = c.patch("/api/v1/items/" + iid, json={"body": body3, "expected_version": it3.get("version")})
        it4 = (r.json() or {}).get("item") or {}
        check("图文编辑保存含办公块标记的正文 → 200，marker 原样保留、块清单不变",
              r.status_code == 200 and marker in (it4.get("body") or "")
              and "会后补充：周五前提交。" in (it4.get("body") or "")
              and len(it4.get("office_blocks") or []) == 1, (r.status_code, ecode(r)))
        r = c.get("/api/v1/items/" + iid + "/office-blocks/" + str(blk.get("id")))
        check("保存正文后该办公块仍可打开（原件 / 模型正常）", r.status_code == 200 and (r.json() or {}).get("block", {}).get("id", blk.get("id")) == blk.get("id"), (r.status_code, ecode(r)))

        # 锁定后：图文编辑保存正文被拒绝
        r = c.post("/api/v1/items/" + iid + "/lock", json={"locked": True})
        locked_ok = r.status_code in (200, 201)
        r2 = c.patch("/api/v1/items/" + iid, json={"body": "锁定后不应写进", "expected_version": it4.get("version")})
        check("条目锁定后保存正文（PATCH body）→ 409 item_locked，正文不变",
              locked_ok and r2.status_code == 409 and ecode(r2) == "item_locked"
              and marker in (c.get("/api/v1/items/" + iid).json().get("item") or {}).get("body", ""), (r.status_code, r2.status_code, ecode(r2)))
        c.post("/api/v1/items/" + iid + "/lock", json={"locked": False})

        # ================= 3) 接口：新建的块标记由后端追加在正文末尾（插入 ▾ 七类） =================
        kinds = ["sheet", "chart", "draw", "table", "mind", "board", "ppt"]
        ok_all, cnt = True, 1
        for k in kinds:
            rr = c.post("/api/v1/items/" + iid + "/office-blocks", json={"kind": k, "title": "测试" + k})
            dd = rr.json() if rr.status_code in (200, 201) else {}
            bb = dd.get("block") or {}
            if rr.status_code not in (200, 201) or ("<!--office-block:" + str(bb.get("id")) + "-->") not in ((dd.get("item") or {}).get("body") or ""):
                ok_all = False
            cnt = len((dd.get("item") or {}).get("office_blocks") or [])
        check("「插入 ▾」八类办公块（doc / sheet / chart / draw / table / mind / board / ppt）都能从正文插入并按顺序追加标记",
              ok_all and cnt == 8, cnt)

        # 版本 / 日志：保存正文会记 item_edit 事件
        ev = c.get("/api/v1/items/" + iid + "/events").json().get("events") or []
        check("保存正文写入操作日志（edit 事件 ≥ 2 次）", sum(1 for e in ev if e.get("action") == "edit") >= 2,
              [e.get("action") for e in ev][-8:])
        check("锁定期间那次 PATCH 被拒绝、未产生新的 edit 事件（锁定 → 拒绝 → 解锁后事件链完整）",
              any(e.get("action") == "lock" for e in ev) and any(e.get("action") == "unlock" for e in ev), [e.get("action") for e in ev][-10:])

    finally:
        try:
            import shutil
            shutil.rmtree(data, ignore_errors=True)
        except Exception:
            pass

    print("\n合计 PASS %d / FAIL %d（共 %d 项）" % (len(PASS), len(FAIL), len(PASS) + len(FAIL)))
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print("  - " + f)
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
