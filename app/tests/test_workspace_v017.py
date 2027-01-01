# -*- coding: utf-8 -*-
"""归墟 v0.18.0 · 图片悬浮工具栏（语雀风格）回归测试（静态断言 + 图片属性 Markdown 往返接口口径）。
运行：app/.venv/Scripts/python.exe app/tests/test_workspace_v017.py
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
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(extra)[:300]))


def rd(fn):
    return open(fn, encoding="utf-8").read()


def seg(text, start, end):
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    return text[i:j] if i >= 0 and j > i else ""


def main():
    data = tempfile.mkdtemp(prefix="gx_ws_v017_test_")
    try:
        core = Core(data)
        lib_id = core.create_library("图片工具栏测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        idx = rd(os.path.join(WEB, "index.html"))
        js = _gx_web_js(WEB)
        be = rd(os.path.join(WEB, "body-edit.js"))
        acss = rd(os.path.join(WEB, "app.css"))

        check("首页 v0.20.0：静态资源版本参数与副标题同步",
              "v=0.20.0" in idx and "v=0.16.1" not in idx and "本地知识库 · v0.20.0" in idx)

        figsec = seg(be, "五之一、图片对象（v0.13.5 点图选中；v0.17.0", "五之二、代码区")
        check("悬浮条：语雀风格 8 个按钮按组排列（裁剪/旋转/宽高 | 链接/描述 | 对齐/样式/更多），两组分隔线",
              all(('data-fig="' + k + '"') in figsec for k in ["crop", "rotate", "size", "link", "alt", "align", "style", "more"])
              and figsec.count('class="fb-sep"') == 2
              and all(x in figsec for x in ["宽高", "描述", "样式", "替换图片…", "恢复默认样式", "删除图片"]))
        check("悬浮条：上方居中定位（left = 图片中心 - 条宽/2；默认图片上方 10px，上方放不下改到图注文字下方，不压描述文字）",
              "let left = r.left + r.width / 2 - bw / 2;" in figsec and "const above = r.top - bh - gap;" in figsec
              and "const below = textBottom + gap;" in figsec and "below + bh <= window.innerHeight - pad" in figsec
              and "fig.querySelectorAll('figcaption')" in figsec)
        check("悬浮条：白底圆角图标分组样式 + 选中蓝框（3370FF）+ 更多菜单 danger 色",
              all(k in acss for k in [".fig-bar{position:fixed;z-index:80;display:flex", "border:1px solid #E5E6EB;border-radius:9px;background:#fff",
                                      ".fb-btn{display:inline-flex", ".fb-sep{flex:none;width:1px", ".fig-pop{position:fixed",
                                      ".md.md-edit .md-figure.is-sel img{outline:2px solid #3370FF", ".fp-item.danger{color:#D83931"]))
        check("旧窄条样式已全部移除（无 .fig-bar button / 旧墨绿选中框）",
              ".fig-bar button" not in acss and ".md.md-edit .md-figure.is-sel img{outline:2px solid #2E4642" not in acss)
        check("菜单：对齐 3 项 / 样式 4 项 / 更多 3 项（data-fm 区分 a: / s: / x:），带 aria-checked 与对勾",
              "data-fm=\"a:' + it[0] + '\"" in figsec and "data-fm=\"s:' + it[0] + '\"" in figsec
              and all('data-fm="x:' + k + '"' in figsec for k in ("replace", "reset", "del"))
              and "[['left', '左对齐'], ['center', '居中'], ['right', '右对齐']]" in figsec
              and "[['', '默认'], ['round', '圆角'], ['outline', '描边'], ['shadow', '阴影']]" in figsec
              and "aria-checked" in figsec and "FIG_CHK" in figsec)

        crop = seg(be, "const FIG_CROP_HANDLES", "五之二、代码区") + seg(be, "function startFigCrop() {", "五之二、代码区")
        check("裁剪：canvas 按选区重绘 → data URL 写回图片；8 个拖动点 + 点框外或 Enter 完成 + Esc 取消 + 滚动退出",
              all(k in crop for k in ["ctx.drawImage(img, px, py, cw, ch, 0, 0, cw, ch);", "FIG_CROP_HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']",
                                      "data-fc=\"cancel\"", "data-fc=\"ok\"", "function applyFigCrop()", "function cancelFigCrop(silent)",
                                      "function onFigCropScroll()", "if (!hEl && box && !box.contains(e.target)) { applyFigCrop(); return; }"]))
        check("裁剪：整图未动不裁剪并提示；裁剪样式（遮罩压暗 + 白框 + 拖动点 + 底部操作条）",
              "裁剪区域仍然是整张图" in crop and all(k in acss for k in [".fig-crop-layer{position:fixed", ".fig-crop-box{position:fixed",
              ".fch{position:absolute", ".fig-crop-hud{position:fixed"]))
        rot = seg(be, "function rotateFig() {", "/* ---------- 裁剪")
        check("旋转：顺时针 90° 用 canvas 重绘写回 data URL；宽高自定义时交换宽高",
              "ctx.translate(h, 0); ctx.rotate(Math.PI / 2); ctx.drawImage(img, 0, 0);" in rot
              and "im.style.width = im.style.height; im.style.height = sw;" in rot)
        size = seg(be, "function openFigSizePop(btn) {", "function positionFigBar() {")
        check("宽高：宽/高数值框 + 锁定比例自动换算 + 恢复原尺寸 + 应用；16–6000 校验；写 width",
              all(k in size for k in ['id="figSizeW"', 'id="figSizeH"', 'id="figSizeLock"', "锁定比例", 'data-fs="reset"', 'data-fs="ok"', "16–6000"]))
        linkf = seg(be, "function editFigLink() {", "function deleteFig() {")
        check("链接：弹窗输入 http(s) 网址 → figure 内包 a[href]；非法协议拒绝；留空移除",
              all(k in linkf for k in ["function editFigLink()", "链接需以 http:// 或 https:// 开头", "figSetLink(f, v)", 'id="figLinkIn"'])
              and "a.setAttribute('href', href);" in be)
        check("描述：沿用 alt（Markdown 方括号）；改为图片下方原位编辑框（figcaption.fig-cap-edit + 灰字占位「添加图片描述」），不再弹窗",
              "function editFigAlt()" in be and "cap.className = 'fig-cap-edit'" in be and "添加图片描述" in be
              and "<h2>图片描述</h2>" not in be)
        meta = seg(be, "function figMetaLine(fig) {", "function figSetLink(fig, href) {")
        check("序列化：宽高 / 左右对齐 / 样式写在图片上一行 gx-img 注释；默认外观不写；链接复用 [![alt](src)](href)",
              all(k in meta for k in ["parts.push('w=' + w);", "parts.push('h=' + h);", "parts.push('a=' + al);", "parts.push('s=' + st);"])
              and "(gm ? ('<!--gx-img ' + gm + '-->\\n') : '') + line" in be and "const line = /^https?:\\/\\//i.test(href) ? '[' + one + '](' " in be)
        mg = seg(js, "const IMG_META_RE", "function mdInline(t, itemId) {")
        check("读模式：mdToHtml 认 gx-img 注释行（只作用于紧邻下一张图、白名单键值、越界忽略），还原宽高 / 对齐 / 样式 / 链接",
              all(k in mg for k in ["IMG_META_RE", "function parseImgMeta(line)", "n >= 16 && n <= 6000", "imgStyle.push('width:' + mt.w + 'px')",
                                    "figCls = 'md-media md-figure'", "figSty"])
              and "const metaHere = imgMeta; imgMeta = null;" in js and "mdImageBlock(ln, itemId, edit, metaHere)" in js)
        check("键盘：裁剪态 Enter / Esc 接管；Esc 先收菜单再取消选中；点外部关闭菜单（不误清选中）",
              "if (figCrop) {" in be and "if ((figPop && !figPop.hidden) || (figSizePop && !figSizePop.hidden)) { closeFigPops(); return; }" in be
              and "#beFigBar, .fig-pop, #beFigCrop" in be)
        check("v0.20.0 工具栏去重：旧「表格 / 图片 / 分隔线 / 代码区」按钮已移除，插入项集中到 INSERT_ITEMS",
              'id="beCodeBtn"' not in be and 'data-bcmd="table"' not in be and 'data-bcmd="image"' not in be
              and 'data-bcmd="hr"' not in be and 'id="beCodePop"' in be
              and all(("key: '" + k + "'") in be for k in ("table", "image", "hr", "code", "mind", "board")))
        check("v0.20.0 插入面板直接落代码区；带语言标签 / 包裹选区 / 取消代码区的原代码工具栏仍保留",
              "function cbOpenPopAt(anchor)" in be and "else if (key === 'code') { cbInsert(); rememberInsert('code'); }" in be
              and "包裹选区为代码区" in be and "取消代码区" in be and "代码语言" in be)
        check("v0.18.0 图片大小上限 100 MB：MAX_IMG_BYTES 常量替换两处限制，下拉 / 斜杠 / 拖入文案同步",
              "const MAX_IMG_BYTES = 100 * 1024 * 1024;" in be and "2 * 1024 * 1024" not in be
              and be.count("MAX_IMG_BYTES") >= 3
              and "插入本机图片（≤ 100 MB）" in be
              and "只支持拖入图片文件（png / jpg / gif / webp / bmp / avif，≤ 100 MB）" in be)
        check("v0.18.0 图片描述原位编辑：点「描述」→ 图片下方居中 figcaption.fig-cap-edit（可编辑 + 灰色占位「添加图片描述」，输入后消失）",
              "cap.className = 'fig-cap-edit' + (initial ? '' : ' is-empty')" in be and "cap.setAttribute('data-ph', mode === 'cap' ? '添加图片图注（可先点 OCR 识别图中文字）' : '添加图片描述')" in be
              and "cap.setAttribute('contenteditable', 'true')" in be and "fig.appendChild(cap);" in be
              and "cap.classList.toggle('is-empty'" in be
              and ".fig-cap-edit.is-empty::before{content:attr(data-ph)" in acss
              and ".fig-cap-edit{display:block" in acss and "text-align:center" in acss and "margin:8px auto 0" in acss)
        check("v0.18.0 图片描述提交：Enter / 失焦写回 alt、Esc 取消、空描述清空 alt；框内输入不退出图片选中",
              "function figCapFinish(commit, refocus)" in be and "img.setAttribute('alt', v);" in be
              and "figCapFinish(false, true); return; }" in be
              and "if (capIn) {" in be
              and "if (e.target && e.target.closest && e.target.closest('.fig-cap-edit')) return;" in be)

        check("v0.18.0 修复：gx-img 注释与图片同块输出且读入容忍空行；重载回写 data-fig-style；描述框随图片对齐",
              "'<!--gx-img ' + gm + '-->\\n'" in be and "imgMeta && /^" in js and "data-fig-style=" in js
              and "cap.style.marginLeft = 'auto'" in be and "fig.classList.contains('fig-st-round')" in be)
        img_md = ("## 图片属性往返\n\n"
                  "<!--gx-img w=320 a=center s=round-->\n"
                  "![品牌主视觉](附件/assets/demo.png)\n")
        r = c.post("/api/v1/items", json={"title": "图片工具栏测试条目", "body": img_md, "category": "设计规范", "topic": "图片"})
        iid = r.json()["item"]["id"]
        body2 = (c.get("/api/v1/items/" + iid).json().get("item") or {}).get("body") or ""
        check("E2E：带 gx-img 注释与图片描述的 Markdown 原样保存 / 读回",
              "<!--gx-img w=320 a=center s=round-->" in body2 and "![品牌主视觉](附件/assets/demo.png)" in body2)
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
