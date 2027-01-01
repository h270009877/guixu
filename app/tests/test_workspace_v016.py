# -*- coding: utf-8 -*-
"""归墟 v0.18.0 · 详情工作区体验增强回归测试（静态断言 + 接口数据口径 + 回归）。
运行：app/.venv/Scripts/python app/tests/test_workspace_v016.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient
from app import create_app
from config import RuntimeConfig
from core import Core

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
    if cond:
        print("PASS " + name)
    else:
        print("FAIL " + name + ("  -> " + str(extra)[:300]))


def ecode(r):
    try:
        return (r.json().get("error") or {}).get("code")
    except Exception:
        return None


def rd(fn):
    return open(fn, encoding="utf-8").read()


def seg(text, start, end):
    i = text.index(start)
    s = text[i:]
    j = s.index(end, len(start)) if end else len(s)
    return s[:j]


def main():
    data = tempfile.mkdtemp(prefix="gx_ws_v016_test_")
    core = None
    try:
        core = Core(data)
        lib_id = core.create_library("工作区增强测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        idx = rd(os.path.join(WEB, "index.html"))
        js = _gx_web_js(WEB)
        be = rd(os.path.join(WEB, "body-edit.js"))
        acss = rd(os.path.join(WEB, "app.css"))

        check("首页 v0.20.0：静态资源版本参数与副标题同步",
              "v=0.20.0" in idx and "v=0.15.0" not in idx and "本地知识库 · v0.20.0" in idx)
        check("首页：查找条 #findBar 与 #findInput/#findCount/#findPrev/#findNext/#findClose 就位，计数 aria-live",
              all(x in idx for x in ['id="findBar"', 'id="findInput"', 'id="findCount"', 'id="findPrev"', 'id="findNext"', 'id="findClose"', 'aria-live="polite"']))
        check("首页：星标 #i-star 与向上箭头 #i-chevron-up 已补图标",
              'id="i-star"' in idx and 'id="i-chevron-up"' in idx)

        check("引用回跳：sum-cite 带 data-cite-ref 并在 bindSummary 绑定点击",
              "data-cite-ref=" in js and "jumpToCitation(b.dataset.citeRef)" in js)
        jc = seg(js, "function jumpToCitation(ref) {", "function bindSummary(s) {")
        check("引用回跳：读 citations.heading -> 切正文页签 -> 找同名标题 -> ref-flash 高亮 + 滚动",
              "citations" in jc and "doSwitchDetailTab('body')" in jc and "ref-flash" in jc and "scrollIntoView" in jc)
        check("引用回跳：找不到小节有中文提示，不抛异常",
              "正文已改动，未找到对应小节" in jc and "未找到引用 " in jc)
        check("引用回跳：.ref-flash 样式已定义", ".ref-flash{" in acss)

        check("快捷键帮助：菜单含 data-bm=\"keys\" 与 data-bm=\"find\"，点击进 showKeysPanel",
              'data-bm="keys"' in be and 'data-bm="find"' in be and "showKeysPanel()" in be)
        kp = seg(be, "function showKeysPanel() {", "五之一、图片对象")
        check("快捷键帮助：列出真实键位（Ctrl+S / Ctrl+Z / Ctrl+Y / Ctrl+Shift+H / 代码区键 / 图片键 / 斜杠 / Ctrl+F）",
              all(x in kp for x in ["Ctrl + S", "Ctrl + Z", "Ctrl + Y / Ctrl + Shift + Z", "Ctrl + Shift + H", "Shift + Tab", "Backspace", "Delete / Backspace", "在空段落输入 /", "Ctrl + F"]))

        check("＋插入中心：工具栏 #beAddBtn 唤起搜索面板 #beInsertPop，表格网格 #beInsGrid 就位",
              'id="beAddBtn"' in be and "slashEl.id = 'beInsertPop'" in be
              and "insGridEl.id = 'beInsGrid'" in be and "openSlash(btn, false)" in be)
        build = seg(be, "function buildPops() {", "五、编辑命令")
        check("插入中心：13 项分组命令共用 execSlashAt；表格 / 图片 / 分隔线 / 代码块 / 文本框 / 三类办公块各有落点",
              all(x in be for x in ["const INSERT_ITEMS = [", "group: '基础'", "group: '画板类'", "group: '排版'",
                                    "if (key === 'table')", "else if (key === 'image')", "else if (key === 'hr')",
                                    "else if (key === 'code')", "else if (key === 'box')", "item && item.officeKind"])
              and 'id="beCodePop"' in be and 'data-bcmd="table"' not in be and 'id="beCodeBtn"' not in be
              and 'data-add=' not in be)
        check("插入中心：空段落输入 / 唤出，可搜索、最近使用、↑↓/Enter/Esc，删占位斜杠后走同一命令",
              "maybeSlash();" in be and "slashEl.id = 'beInsertPop'" in be
              and all(("key: '" + k + "'") in be for k in ["table", "image", "hr", "code", "h2", "quote", "bullet", "numbered", "mind", "board"])
              and "function renderInsertItems()" in be and "function rememberInsert(key)" in be
              and "handleSlashKey(e)" in be and "document.execCommand('delete', false, null)" in be)
        check("插入中心：代码区、表格、办公块内不触发",
              "if (!blk || cbBlockOf(r.startContainer) || blk.querySelector('table, .of-block, .code-block, .gx-box')) { closeSlash(); return; }" in be)

        check("高亮：data-bcmd=\"hl\" 包 mark / 拆 mark，Ctrl+Shift+H 同一命令",
              'data-bcmd="hl"' in be and "document.createElement('mark')" in be
              and "if (mod && e.shiftKey && k === 'h')" in be and "toggleHighlight(); return;" in be)
        check("高亮：Markdown 往返保留 mark（inlineToMd + mdToHtml 白名单）",
              "if (tag === 'sub' || tag === 'sup' || tag === 'mark')" in be and "(u|s|sub|sup|mark)" in js)
        check("清除格式：只拆行内格式标签（保留链接 / 行内代码）",
              'data-bcmd="clearformat"' in be and "FMT_UNWRAP_SEL = 'b,strong,i,em,u,ins,s,strike,del,mark,sub,sup,span,font'" in be)
        check("格式刷：取格式 -> 选中目标后 mouseup 套用；Esc 取消；不做字号/字体族/复杂背景色",
              'data-bcmd="formatbrush"' in be and "function captureFormatAt(r)" in be and "function applyFormatBrush(r)" in be
              and "inst.onArticleUp = () => {" in be and "cancelFormatBrush('已取消格式刷')" in be)
        cap = seg(be, "function captureFormatAt(r) {", "五之零二、v0.20.0 插入中心")
        check("格式刷：只保留 Markdown 可往返的六种格式（无 fontSize/fontFamily/backgroundColor）",
              "fontSize" not in cap and "fontFamily" not in cap and "backgroundColor" not in cap)

        check("粘贴图片：剪贴板图片文件走 insertImageFile；纯文字与代码区粘贴路径不变",
              "if (cd.files && cd.files.length) Array.from(cd.files).forEach(f => fl.push(f));" in be
              and "if (isImageFile(fl[i])) { img = fl[i]; break; }" in be and "insertImageFile(img);" in be
              and "cbPasteCodeInfo(html, txt)" in be and "cbInsertPlain(pr, txt);" in be)
        check("拖入图片：按落点插入，非图片拦下并提示",
              "articleEl.addEventListener('drop', e => {" in be and "document.caretRangeFromPoint(e.clientX, e.clientY)" in be
              and "只支持拖入图片文件" in be)
        check("图片大小上限：100 MB（MAX_IMG_BYTES）+ data:image 白名单不变",
              "const MAX_IMG_BYTES = 100 * 1024 * 1024;" in be and "if (file.size > MAX_IMG_BYTES)" in be
              and "bmp|avif);base64," in be)

        fav = seg(js, "function favKey(lib)", "function esc(s)")
        check("收藏置顶：localStorage 按库分开（gx_fav_v1_），不调接口不改后端",
              "gx_fav_v1_" in fav and "localStorage.getItem" in fav and "localStorage.setItem" in fav
              and "api(" not in fav and "fetch(" not in fav and "patchItem" not in fav)
        check("收藏置顶：列表收藏稳定前置 + 每行星标 data-action=\"fav\"",
              "const pin = list.filter(x => fv.includes(x.id));" in js and 'data-action="fav"' in js and 'class="li-fav' in js)
        check("收藏置顶：详情标题行 #btnFav（aria-pressed），点击只改本机收藏",
              'id="btnFav"' in js and "toggleFav(it.id)" in js and "aria-pressed" in js)

        check("页内查找：Ctrl+F 仅详情区聚焦时接管（弹窗/办公嵌入/列表不抢）",
              "if (!(pane && ae && (pane === ae || pane.contains(ae)))) return;" in js
              and "if (document.querySelector('#modalRoot .modal-mask')) return;" in js
              and "OfficeUI.isEmbedOpen()) return null;" in js)
        check("页内查找：只在 #tabBody 扫文本节点，跳过按钮与代码区标题栏，用 Range 选区不改正文",
              "return $('#tabBody');" in js and "code-block__header" in js and "NodeFilter.SHOW_TEXT" in js and "function findCollect(q)" in js)
        check("页内查找：Enter / Shift+Enter / Esc、换页签重绘时收起、关闭时选区收成光标",
              "e.shiftKey ? -1 : 1" in js and "if (findSt.open) closeFindBar(true);" in js
              and "r.collapse(false); sel.removeAllRanges(); sel.addRange(r);" in js and ".find-bar{" in acss)

        check("v0.18.0 回归 · 保密级别条：sec-row 位于 #detailInfo 内，CSS 用后代选择器 .detail-inner .sec-row（display:flex 横排生效，不再用直接子元素 >）",
              'id="detailInfo"' in js and 'class="sec-row" id="v5SecRow"' in js
              and ".detail-inner .sec-row{display:flex" in acss and ".detail-inner .sec-row:hover" in acss
              and ".detail-inner > .sec-row" not in acss)

        body = ("## 一、适用范围\n\n本规范适用于顺德家电出海详情页的视觉验收与抽检流程。\n\n"
                "## 二、抽检步骤\n\n抽检时应随机抽取三张详情页，逐项核对白底图、材质描述与合规声明。\n\n"
                "## 三、记录与留档\n\n验收记录需留存原始截图与版本号，便于追溯。\n")
        r = c.post("/api/v1/items", json={"title": "引用回跳测试条目", "body": body, "category": "设计规范", "topic": "验收"})
        iid = r.json()["item"]["id"]
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "generate"})
        s = r.json()
        cits = ((s.get("summary") or {}).get("citations")) or {}
        check("E2E：总结接口自带 citations（ref -> 小节标题，如 c02 -> 二、抽检步骤），供引用回跳使用",
              r.status_code == 200 and len(cits) > 0
              and all((v.get("heading") and ("## " + v["heading"]) in body) for v in cits.values())
              and "二、抽检步骤" in [v.get("heading") for v in cits.values()],
              (r.status_code, list(cits.items())[:3]))
        st = (s.get("summary") or {}).get("structured") or {}
        used = []
        for k in ("viewpoints", "concepts", "conclusions", "actions"):
            for x in (st.get(k) or []):
                for ref in (x.get("refs") or []):
                    if ref in cits and cits[ref].get("heading"):
                        used.append(cits[ref]["heading"])
        check("E2E：总结条目 refs 都能在 citations 找到 heading，且正文存在同名 ## 标题",
              len(used) > 0 and all(("## " + h) in body for h in set(used)), used[:5])

        hl_body = body + "\n## 四、高亮示例\n\n这段文字里有 <mark>需要重点记住的结论</mark>，也有 **加粗** 与 <span style=\"color:#C0392B\">红色提示</span>。\n"
        r = c.patch("/api/v1/items/" + iid, json={"body": hl_body, "expected_version": 1})
        b2 = (c.get("/api/v1/items/" + iid).json().get("item") or {}).get("body") or ""
        check("E2E：含 <mark> / 颜色 span 的正文能保存并逐字读回（Markdown 内联 HTML 白名单）",
              r.status_code == 200 and "<mark>需要重点记住的结论</mark>" in b2
              and '<span style="color:#C0392B">红色提示</span>' in b2, (r.status_code, b2[-120:]))

        c.post("/api/v1/items/" + iid + "/whitelist", json={"reason": "回归保护"})
        r = c.get("/api/v1/items/" + iid + "/export?format=md")
        check("回归：受保护条目导出仍 403 export_blocked（新增入口未绕开闸门）",
              r.status_code == 403 and ecode(r) == "export_blocked", (r.status_code, r.text[:120]))
        r = c.get("/api/v1/items/" + iid + "/versions")
        vs = r.json()
        check("回归：版本历史接口仍可用（PATCH 一次后为 v2，列表倒序且含当前版）",
              r.status_code == 200 and vs.get("ok") and vs.get("count", 0) >= 2
              and vs["versions"][0].get("current") is True and vs["versions"][0].get("version") == 2,
              (r.status_code, vs.get("count")))
    finally:
        try:
            if core is not None:
                core.close()
        except Exception:
            pass

    print("\n合计 PASS %d / FAIL %d（共 %d 项）" % (len(PASS), len(FAIL), len(PASS) + len(FAIL)))
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print("  - " + f)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
