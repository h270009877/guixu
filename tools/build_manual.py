#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 离线使用手册生成器（docs/manual/使用手册.md → app/web/help.html）。

用法：
  python tools/build_manual.py           # 重新生成 app/web/help.html
  python tools/build_manual.py --check   # 只校验 help.html 是否与 Markdown 源同步（CI / 测试用）

特点：
  · 输出单文件、零外部依赖（仅同源 /logo.png），不写 <script>，满足页面 CSP（script-src 'self'）也能离线打开；
  · 左侧目录 + 正文 + 移动端折叠目录 + 打印样式，全部内联 CSS；
  · 页头 / 页脚自动带产品版本、开发者 jimmy-白石（https://github.com/h270009877/）与许可信息。
"""
import html
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "docs", "manual", "使用手册.md")
OUT = os.path.join(ROOT, "app", "web", "help.html")
VERSION_FILE = os.path.join(ROOT, "VERSION")

DEV_NAME = "jimmy-白石"
DEV_URL = "https://github.com/h270009877/"
REPO_URL = "https://github.com/h270009877/guixu"
LICENSE_NAME = "离线个人使用许可 1.0"

CSS = r"""
:root{
  --bg:#f4f3ee;--paper:#fff;--ink:#1d1c19;--ink-2:#47453f;--ink-3:#7b786f;
  --line:#e6e3db;--line-soft:#efede7;--accent:#2f6f5e;--accent-soft:#eaf3ef;--code-bg:#f7f6f2;
  --warn-bg:#fbf6ea;--warn-line:#eadfc6;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.75 "Microsoft YaHei","PingFang SC","Segoe UI",system-ui,-apple-system,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.layout{max-width:1180px;margin:0 auto;padding:24px 22px 64px;display:flex;gap:26px;align-items:flex-start}
/* ---------- 目录 ---------- */
.side{flex:0 0 252px;width:252px;position:sticky;top:24px;max-height:calc(100vh - 48px);overflow:auto;padding:4px 2px 10px;scrollbar-width:thin}
.side-brand{display:flex;align-items:center;gap:10px;padding:2px 8px 12px}
.side-brand img{width:34px;height:34px;border-radius:9px}
.side-brand b{display:block;font-size:15px;letter-spacing:.02em}
.side-brand small{display:block;color:var(--ink-3);font-size:11.5px;line-height:1.4}
.toc-title{padding:4px 10px 6px;font-size:11px;font-weight:700;letter-spacing:.14em;color:var(--ink-3)}
.toc a{display:block;border-radius:8px;color:var(--ink-2);line-height:1.45;transition:background .12s,color .12s}
.toc a:hover{background:#fff;color:var(--ink);text-decoration:none}
.toc .toc-h2{padding:5px 10px;font-size:13px;font-weight:650;margin-top:2px}
.toc .toc-h3{padding:3px 10px 3px 22px;font-size:12.5px;color:var(--ink-3)}
.toc-mobile{display:none;background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin-bottom:14px}
.toc-mobile summary{cursor:pointer;font-weight:700;font-size:13.5px;color:var(--ink)}
.toc-mobile .toc{margin-top:8px}
/* ---------- 正文卡片 ---------- */
.paper{flex:1;min-width:0;background:var(--paper);border:1px solid var(--line);border-radius:18px;box-shadow:0 10px 34px rgba(29,28,25,.05);overflow:hidden}
.doc-head{padding:26px 44px 20px;border-bottom:1px solid var(--line-soft);background:linear-gradient(180deg,#fbfbf8,#fff)}
.doc-head h1{margin:0 0 8px;font-size:27px;line-height:1.3;letter-spacing:-.01em}
.doc-head .doc-sub{margin:0;color:var(--ink-2);font-size:13.5px}
.doc-badges{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.badge{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;background:var(--accent-soft);color:var(--accent);font-size:11.5px;font-weight:650}
.badge.gray{background:#f2f1ec;color:var(--ink-2)}
.doc-body{padding:22px 44px 30px}
/* ---------- 排版 ---------- */
.doc-body h2{margin:38px 0 12px;padding-top:16px;border-top:1px solid var(--line-soft);font-size:20px;line-height:1.4;letter-spacing:-.01em;scroll-margin-top:18px}
.doc-body h2:first-child{margin-top:8px;border-top:0;padding-top:0}
.doc-body h3{margin:24px 0 8px;font-size:16px;line-height:1.5;scroll-margin-top:18px}
.doc-body h4{margin:18px 0 6px;font-size:14.5px}
.doc-body p{margin:9px 0;color:var(--ink-2)}
.doc-body strong{color:var(--ink)}
.doc-body ul,.doc-body ol{margin:8px 0 10px;padding-left:24px;color:var(--ink-2)}
.doc-body li{margin:4px 0}
.doc-body li::marker{color:var(--accent)}
.doc-body code{padding:1px 6px;border-radius:6px;background:var(--code-bg);border:1px solid var(--line-soft);font:12.5px/1.6 Consolas,"Cascadia Mono","Courier New",monospace;color:#2d4a42;word-break:break-word}
.doc-body pre{margin:12px 0;padding:14px 16px;border-radius:12px;background:#20241f;color:#e9efe9;overflow:auto;font:12.5px/1.7 Consolas,"Cascadia Mono","Courier New",monospace}
.doc-body pre code{padding:0;border:0;background:transparent;color:inherit}
.doc-body blockquote{margin:14px 0;padding:10px 16px;border-left:3px solid var(--accent);border-radius:0 10px 10px 0;background:var(--accent-soft);color:var(--ink-2)}
.doc-body blockquote p{margin:0}
.doc-body hr{margin:26px 0;border:0;border-top:1px solid var(--line-soft)}
.table-wrap{margin:12px 0 16px;overflow-x:auto;border:1px solid var(--line);border-radius:12px}
.doc-body table{width:100%;border-collapse:collapse;font-size:13px;line-height:1.6;background:#fff}
.doc-body th,.doc-body td{padding:9px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line-soft)}
.doc-body th{background:#f8f7f3;color:var(--ink);font-weight:700;white-space:nowrap}
.doc-body tr:last-child td{border-bottom:0}
.doc-body td code{white-space:nowrap}
.doc-foot{margin-top:34px;padding:18px 44px 24px;border-top:1px solid var(--line-soft);background:#faf9f6;color:var(--ink-3);font-size:12px;line-height:1.8}
.doc-foot b{color:var(--ink-2)}
.doc-foot a{color:var(--accent)}
@media (max-width:920px){
  .layout{display:block;padding:16px 14px 48px}
  .side{display:none}
  .toc-mobile{display:block}
  .doc-head{padding:20px 22px 16px}
  .doc-head h1{font-size:22px}
  .doc-body{padding:16px 22px 24px}
  .doc-foot{padding:16px 22px 20px}
}
@media print{
  body{background:#fff}
  .layout{display:block;max-width:none;padding:0}
  .side,.toc-mobile{display:none}
  .paper{border:0;border-radius:0;box-shadow:none}
  .doc-body pre{white-space:pre-wrap}
}
"""


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def _version():
    try:
        return _read(VERSION_FILE).strip()
    except OSError:
        return "0.0.0"


def _inline(text):
    """行内 Markdown：`code` / **bold** / [text](url)（先转义 HTML）。"""
    pieces = []

    def _stash_code(m):
        pieces.append("<code>" + html.escape(m.group(1), quote=False) + "</code>")
        return "\x00%d\x00" % (len(pieces) - 1)

    s = re.sub(r"`([^`\n]+)`", _stash_code, text)
    s = html.escape(s, quote=True)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)

    def _link(m):
        label, url = m.group(1), m.group(2)
        low = url.lower()
        if not (low.startswith("http://") or low.startswith("https://") or low.startswith("mailto:") or url.startswith("#")):
            return label
        return '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (url, label)

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _link, s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: pieces[int(m.group(1))], s)
    return s


def _join_lines(lines):
    out = ""
    for raw in lines:
        ln = raw.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif re.search(r"[\u4e00-\u9fff]$", out) or re.match(r"^[\u4e00-\u9fff]", ln):
            out += ln
        else:
            out += " " + ln
    return out


_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_UL = re.compile(r"^\s{0,3}[-*+]\s+(.*)$")
_OL = re.compile(r"^\s{0,3}\d+[.)]\s+(.*)$")


def _split_row(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _render_table(rows, aligns=None):
    if not rows:
        return ""
    head, body = rows[0], rows[1:]
    out = ['<div class="table-wrap"><table><thead><tr>']
    for i, cell in enumerate(head):
        al = (" align=" + aligns[i]) if aligns and i < len(aligns) and aligns[i] else ""
        out.append("<th%s>%s</th>" % (al, _inline(cell)))
    out.append("</tr></thead><tbody>")
    for row in body:
        out.append("<tr>")
        for i in range(len(head)):
            cell = row[i] if i < len(row) else ""
            al = (" align=" + aligns[i]) if aligns and i < len(aligns) and aligns[i] else ""
            out.append("<td%s>%s</td>" % (al, _inline(cell)))
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def render_markdown(md):
    """把使用手册 Markdown 渲染为正文 HTML 与目录（h2 / h3）。"""
    lines = md.split("\n")
    body, toc = [], []
    sec_no = 0
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        # 代码块
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            buf, i = [], i + 1
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            cls = (' class="lang-%s"' % html.escape(lang, quote=True)) if lang else ""
            body.append("<pre><code%s>%s</code></pre>" % (cls, html.escape("\n".join(buf), quote=False)))
            continue
        # 标题
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            if level == 1:
                # 一级标题由页面页头（H1）承载，正文里不再重复
                i += 1
                continue
            sec_no += 1
            hid = "sec-%d" % sec_no
            body.append('<h%d id="%s">%s</h%d>' % (level, hid, _inline(text), level))
            if level in (2, 3):
                toc.append((level, hid, text))
            i += 1
            continue
        # 分隔线
        if re.match(r"^-{3,}\s*$", stripped) or re.match(r"^\*{3,}\s*$", stripped):
            body.append("<hr>")
            i += 1
            continue
        # 表格
        if "|" in line and i + 1 < n and _TABLE_SEP.match(lines[i + 1]):
            aligns = []
            for cell in _split_row(lines[i + 1]):
                c = cell.strip()
                if c.startswith(":") and c.endswith(":"):
                    aligns.append("center")
                elif c.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("")
            rows = [_split_row(line)]
            i += 2
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_row(lines[i]))
                i += 1
            body.append(_render_table(rows, aligns))
            continue
        # 引用块
        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            body.append("<blockquote><p>%s</p></blockquote>" % _inline(_join_lines(buf)))
            continue
        # 列表（有序 / 无序）
        mu, mo = _UL.match(line), _OL.match(line)
        if mu or mo:
            ordered = bool(mo and not mu)
            pat = _OL if ordered else _UL
            items = []
            while i < n:
                mm = pat.match(lines[i])
                if mm:
                    items.append(mm.group(1).strip())
                    i += 1
                elif lines[i].strip() and lines[i].startswith((" ", "\t")) and not _UL.match(lines[i]) and not _OL.match(lines[i]):
                    if items:
                        items[-1] = _join_lines([items[-1], lines[i]])
                    i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            body.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % _inline(x) for x in items), tag))
            continue
        # 段落
        buf = []
        while i < n:
            cur = lines[i]
            s = cur.strip()
            if not s:
                break
            if buf and (s.startswith(("#", "```", ">", "|")) or _UL.match(cur) or _OL.match(cur) or re.match(r"^-{3,}\s*$", s)):
                break
            if not buf and ("|" in cur and i + 1 < n and _TABLE_SEP.match(lines[i + 1])):
                break
            buf.append(cur)
            i += 1
        if buf:
            body.append("<p>%s</p>" % _inline(_join_lines(buf)))
    return "\n".join(body), toc


def _toc_html(toc):
    if not toc:
        return ""
    out = ['<div class="toc-title">目录</div>']
    for level, hid, text in toc:
        plain = re.sub(r"[`*]", "", text)
        out.append('<a class="toc-h%d" href="#%s">%s</a>' % (level, hid, html.escape(plain, quote=False)))
    return "\n".join(out)


def generate():
    md = _read(SRC)
    version = _version()
    body_html, toc = render_markdown(md)
    toc_html = _toc_html(toc)
    dev_esc = html.escape(DEV_NAME, quote=False)
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="author" content="{dev}">
<meta name="description" content="归墟（Guixu）离线使用手册 · v{ver}">
<title>归墟使用手册 · v{ver}</title>
<!-- 本文件由 tools/build_manual.py 从 docs/manual/使用手册.md 自动生成，请勿手工修改。 -->
<style>{css}</style>
</head>
<body>
<div class="layout">
  <aside class="side" aria-label="手册目录">
    <div class="side-brand"><img src="/logo.png" alt="归墟"><div><b>归墟使用手册</b><small>v{ver} · 离线内置</small></div></div>
    <nav class="toc">
{toc}
    </nav>
  </aside>
  <div class="paper">
    <div class="doc-head">
      <h1>归墟使用手册</h1>
      <p class="doc-sub">本地优先的个人知识库 · 离线可用 · 数据只保存在这台电脑上</p>
      <div class="doc-badges">
        <span class="badge">v{ver}</span>
        <span class="badge gray">开发者 {dev}</span>
        <span class="badge gray">{lic}</span>
      </div>
    </div>
    <details class="toc-mobile">
      <summary>目录</summary>
      <nav class="toc">
{toc}
      </nav>
    </details>
    <article class="doc-body">
{body}
    </article>
    <footer class="doc-foot">
      <div><b>归墟（Guixu）v{ver}</b> · 开发者：<b>{dev}</b> · 主页：<a href="{dev_url}" target="_blank" rel="noopener noreferrer">{dev_url}</a></div>
      <div>项目仓库：<a href="{repo_url}" target="_blank" rel="noopener noreferrer">{repo_url}</a> · 许可：{lic}（详见仓库 LICENSE）</div>
      <div>本手册随软件离线内置，由 docs/manual/使用手册.md 自动生成；第三方开源组件与版权声明见仓库 THIRD_PARTY_NOTICES.md。</div>
    </footer>
  </div>
</div>
</body>
</html>
""".format(css=CSS, ver=html.escape(version), dev=dev_esc, lic=LICENSE_NAME, dev_url=DEV_URL, repo_url=REPO_URL,
           toc=toc_html, body=body_html)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in argv
    out = OUT
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    if not os.path.isfile(SRC):
        print("缺少手册源文件：%s" % SRC)
        return 2
    html_text = generate()
    if check:
        old = _read(out) if os.path.isfile(out) else None
        if old != html_text:
            print("手册未同步：请运行 python tools/build_manual.py（源：docs/manual/使用手册.md → 输出：%s）" % os.path.relpath(out, ROOT))
            return 1
        print("手册已同步：%s（v%s）" % (os.path.relpath(out, ROOT), _version()))
        return 0
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(html_text)
    print("已生成 %s（v%s，%d 字节）" % (os.path.relpath(out, ROOT), _version(), len(html_text.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
