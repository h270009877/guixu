# -*- coding: utf-8 -*-
"""归墟 v0.20.8 · 详情正文「回到顶部」悬浮图标契约测试。

用户批注截图（详情正文右下角红框，批注）：「添加一键回到顶部的ICON（中间灰色圆形带向上的符号），
点击后页面回到顶部，且ICON消失，但浏览超过一页时，则ICON显示」。
覆盖：
  A 前端：index.html 在详情栏外新增 #backTop（.back-top，灰色圆形 + #i-chevron-up，默认 hidden）；
    app.js updateBackTop（仅 #detailPane 可见且 scrollTop > clientHeight 时显示，按实测矩形定 right/bottom；
    未超过一页 / 首页·图谱·日志等视图隐藏）；backTopClick（置 backTopJump、立即隐藏、平滑滚回顶部）；
    bindBackTop（click + scroll + resize + ResizeObserver）；bind() / updateShell() / openItem 调用
  B 样式：.back-top（fixed / 40px 圆形 / 灰底白箭头 / 阴影 / hover）；[hidden] 强制隐藏；z-index 45（在 modal 60、toast 90 之下）
  C 真实无头 Chrome 验收结果（验收截图_v0.20.8/验收结果_v0.20.8.json）：全过、0 页面异常

运行：app/.venv/Scripts/python app/tests/test_backtop_v0208.py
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
    seg = between(js, "/* ---------- v0.20.8：详情栏「回到顶部」悬浮图标 ----------", "function bind() {")
    upd = between(seg, "function updateBackTop() {", "function backTopClick() {")
    click = between(seg, "function backTopClick() {", "function bindBackTop() {")
    bindfn = seg[seg.index("function bindBackTop() {"):]
    shell = between(js, "function updateShell() {", "function setWorkspaceMode() {")
    opn = between(js, "async function openItem(id, opts = {}) {", "loadSummary(id); loadSimilar(id);")

    print("== A 前端「回到顶部」悬浮图标 ==")
    check("A1 index.html：#backTop（class=back-top、type=button、title/aria-label=回到顶部、默认 hidden、#i-chevron-up 向上箭头）位于 #detailPane 之外的浮动层",
          'id="backTop"' in idx and 'class="back-top"' in idx and 'type="button"' in idx
          and 'title="回到顶部"' in idx and 'aria-label="回到顶部"' in idx
          and 'id="backTop"' in idx and idx[idx.index('id="backTop"'):idx.index('id="backTop"') + 260].count(" hidden") >= 1
          and '#i-chevron-up' in idx[idx.index('id="backTop"'):idx.index('id="backTop"') + 260]
          and idx.index("</main>") < idx.index('id="backTop"') < idx.index('id="modalRoot"')
          and 'id="i-chevron-up"' in idx)
    check("A2 显示条件：仅 #detailPane 可见（!pane.hidden 且矩形 width/height > 0）且 scrollTop > clientHeight（浏览超过一页）才显示；否则 btn.hidden = true",
          "const paneVisible = !pane.hidden && rect.width > 0 && rect.height > 0;" in upd
          and "const overPage = paneVisible && pane.scrollTop > pane.clientHeight && !backTopJump;" in upd
          and "if (!overPage) { btn.hidden = true; return; }" in upd
          and "btn.hidden = false;" in upd)
    check("A3 定位：fixed 按钮按 #detailPane 实测矩形写 right / bottom（innerWidth - rect.right + 22 / innerHeight - rect.bottom + 26，最小 12px）",
          "const rect = pane.getBoundingClientRect();" in upd
          and "window.innerWidth - rect.right" in upd and "+ 22" in upd
          and "window.innerHeight - rect.bottom" in upd and "+ 26" in upd
          and "btn.style.right =" in upd and "btn.style.bottom =" in upd)
    check("A4 点击：置 backTopJump（回顶动画期间抑制 scroll 再次显示）、立即隐藏、平滑滚回顶部（scrollTo top:0 behavior:smooth，异常退回 scrollTop=0），到顶后清除 backTopJump",
          "function backTopClick() {" in seg and "backTopJump = true;" in click
          and "if (btn) btn.hidden = true;" in click
          and "pane.scrollTo({ top: 0, behavior: 'smooth' })" in click
          and "catch (e) { pane.scrollTop = 0; }" in click
          and "if (pane.scrollTop <= 0) backTopJump = false;" in click
          and "if (backTopJump && pane.scrollTop <= 0) backTopJump = false;" in upd)
    check("A5 事件绑定：bindBackTop 绑定按钮 click → backTopClick、#detailPane scroll / window resize → updateBackTop、ResizeObserver 观察 #detailPane 与 #detail；bind() 内调用且防重复绑定",
          "function bindBackTop() {" in bindfn
          and "if (bindBackTop._bound) return;" in bindfn
          and "btn.addEventListener('click', backTopClick);" in bindfn
          and "pane.addEventListener('scroll', updateBackTop, { passive: true });" in bindfn
          and "window.addEventListener('resize', updateBackTop);" in bindfn
          and "new ResizeObserver(updateBackTop)" in bindfn
          and "ro.observe(pane);" in bindfn and "ro.observe(detail);" in bindfn
          and "function bind() {\n  bindBackTop();" in js)
    check("A6 视图切换 / 切换条目同步：updateShell 末尾调用 updateBackTop（首页 / 图谱 / 日志等隐藏详情栏时按钮不残留）；openItem 重置 scrollTop=0 后调用 updateBackTop 隐藏",
          "renderSideStore();\n  updateBackTop();\n}" in shell
          and "const pane = $('#detailPane'); if (pane) pane.scrollTop = 0;\n    updateBackTop();" in opn)

    print("== B 样式 ==")
    cseg = css[css.index("v0.20.8 增量"):]
    check("B1 .back-top：fixed 定位、40px 圆形（border-radius:50%）、灰底 #8F939C、白色箭头、白色描边 + 阴影、hover 加深上移",
          ".back-top{position:fixed;" in cseg and "width:40px; height:40px;" in cseg
          and "border-radius:50%;" in cseg and "background:#8F939C; color:#fff;" in cseg
          and "box-shadow:0 0 0 3px rgba(255,255,255,.92)" in cseg
          and ".back-top .ic{width:18px; height:18px;" in cseg
          and ".back-top:hover{background:#747882;" in cseg)
    check("B2 隐藏与层级：.back-top[hidden]{display:none}（覆盖 display:flex）；z-index 45 低于 .modal-mask 的 60 与 toast 的 90（弹窗 / 提示在按钮之上）",
          ".back-top[hidden]{display:none}" in cseg
          and "z-index:45;" in cseg and ".modal-mask{position:fixed;inset:0;z-index:60;" in css
          and ".toast-wrap{position:fixed;left:50%;bottom:26px;z-index:90;" in css)

    print("== C 浏览器验收 ==")
    res_dir = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.20.8")
    res_path = os.path.join(res_dir, "验收结果_v0.20.8.json")
    if os.path.isfile(res_path):
        try:
            d = json.loads(rd(res_path))
            rs = d.get("results") or []
            bad = [r.get("name") for r in rs if not r.get("ok")]
            pngs = [f for f in os.listdir(res_dir) if f.lower().endswith(".png")]
            check("C1 无头 Chrome 验收结果（验收截图_v0.20.8/验收结果_v0.20.8.json）：≥9 项全过、0 页面异常、≥4 张截图",
                  len(rs) >= 9 and not bad and not (d.get("pageErrors") or []) and len(pngs) >= 4,
                  (len(rs), bad[:3], d.get("pageErrors"), len(pngs)))
            names = [r.get("name", "") for r in rs if r.get("ok")]
            check("C2 验收覆盖：未超一页不显示、超过一页显示（圆形灰底白箭头 + 右下定位）、回到不足一页自动隐藏、点击回顶后 scrollTop=0 且隐藏、切换视图 / 条目隐藏、短条目不显示",
                  any(x.startswith("T2 ") for x in names) and any(x.startswith("T3 ") for x in names)
                  and any(x.startswith("T4 ") for x in names) and any(x.startswith("T5 ") for x in names)
                  and any(x.startswith("T6 ") for x in names) and any(x.startswith("T7 ") for x in names)
                  and any(x.startswith("T8 ") for x in names), names[:16])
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
