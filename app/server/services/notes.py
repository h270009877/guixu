# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.7 笔记服务（M6）：
  · 剪贴板 / AI 问答入库（POST /api/v1/capture/note，source.kind = clipboard | ai）
  · 外链图文知识笔记导出（GET /api/v1/items/{id}/note?format=html，自包含 HTML，图片本地化内嵌）
"""
import base64
import mimetypes
import os
import re
from html import escape as _esc

from core import ApiError, clean_title, content_hash, now_iso, sha256_hex
from config import APP_VERSION


def _clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _derive_title(text):
    for raw in (text or "").split("\n"):
        s = raw.strip()
        if not s:
            continue
        s = re.sub(r"^#{1,6}\s+", "", s)
        s = re.sub(r"^[-*+>\d.、\s]+", "", s)
        s = s.replace("**", "").strip()
        if s:
            return _clip(s, 40)
    return "未命名笔记"


def capture_note(core, payload=None):
    """剪贴板 / AI 问答文本入库：正文必填；来源 kind 只允许 clipboard / ai。"""
    b = payload or {}
    confirm_sensitive = b.get("confirm_sensitive", False)
    if not isinstance(confirm_sensitive, bool):
        raise ApiError("bad_request", "confirm_sensitive 必须为布尔值 true/false", 400)
    text = b.get("text") if b.get("text") is not None else b.get("body")
    if not isinstance(text, str) or not text.strip():
        raise ApiError("bad_request", "text（笔记正文）必填且不能为空", 400)
    if len(text) > 500000:
        raise ApiError("bad_request", "笔记正文过长（上限 50 万字符）", 400)
    kind = str(b.get("source_kind") or b.get("kind") or "clipboard").strip().lower()
    if kind not in ("clipboard", "ai"):
        raise ApiError("bad_source_kind", "source_kind 只能是 clipboard 或 ai", 400)
    body = text.replace("\r\n", "\n").strip() + "\n"
    title = str(b.get("title") or "").strip() or _derive_title(body)
    title = title[:120]
    ai = kind == "ai"
    category = (str(b.get("category") or "").strip() or ("AI 问答" if ai else "阅读剪藏"))[:40]
    topic = (str(b.get("topic") or "").strip() or ("AI 问答" if ai else "剪贴板"))[:40]
    tags = b.get("tags")
    if not tags:
        tags = ["AI 问答"] if ai else ["剪贴板"]
    src = {"kind": kind, "label": str(b.get("source_label") or ("AI 问答结果" if ai else "剪贴板摘录"))[:120]}
    for k in ("url", "site", "author"):
        if b.get(k):
            src[k] = str(b.get(k))
    lib_id = b.get("library_id") or core.current_library()
    elements = None
    if bool(b.get("split_sections", False)):
        from services.web_capture import split_sections_markdown
        secs = split_sections_markdown(body)
        if secs:
            elements = secs
    raw_name = "AI问答原文.txt" if ai else "剪贴板原文.txt"
    extras = {"扩展/" + raw_name: text}
    log_detail = {"channel": kind, "chars": len(body), "title": title,
                  "split_sections": bool(elements), "ai": ai}
    core.log("note_capture_start", f"开始采集{'AI 问答' if ai else '剪贴板'}内容：「{title}」（{len(body)} 字）", log_detail)
    try:
        it = core.create_item(lib_id, title, body, category, topic, tags, type="note", source=src,
                              extras=extras, event_action="capture",
                              event_detail={"channel": kind, "chars": len(body), "elements": len(elements or [])},
                              security_level=b.get("security_level"), confirm_sensitive=confirm_sensitive,
                              elements=elements)
    except ApiError as e:
        core.log("note_capture_done", f"笔记入库失败：{title}（{e.code}）", {"channel": kind, "ok": False, "code": e.code})
        raise
    core.log("note_capture_done", f"{'AI 问答' if ai else '剪贴板'}内容已入库：「{it['title']}」", {
        "item_id": it["id"], "channel": kind, "chars": len(body), "library_id": it.get("library_id"),
        "elements": len(elements or []), "security_level": it.get("security_level"), "ok": True})
    return {"ok": True, "status": "created", "channel": kind, "item": it,
            "capture": {"source_kind": kind, "chars": len(body), "title": it["title"],
                        "elements": len(elements or []), "extras": ["扩展/" + raw_name],
                        "category": category, "topic": topic}}


# ---------------- 图文知识笔记导出（HTML） ----------------

_NOTE_CSS = """
:root { --ink:#1B1B19; --ink2:#3A3936; --muted:#6F6E69; --line:#E4E3DF; --soft:#F7F7F5; --ochre:#7E6438; --ochre-bg:#F3EEE3; }
* { box-sizing: border-box; }
body { margin:0; background:#F4F4F2; color:var(--ink); font-family:"Microsoft YaHei UI","Segoe UI","PingFang SC",system-ui,sans-serif; font-size:15px; line-height:1.85; }
.page { max-width: 820px; margin: 28px auto 60px; background:#fff; border:1px solid var(--line); border-radius:12px; padding: 34px 42px 40px; }
.kicker { font-size:12px; color:var(--ochre); letter-spacing:1.5px; margin-bottom:10px; }
h1 { font-size:26px; line-height:1.4; margin:0 0 10px; font-weight:600; letter-spacing:.3px; }
.meta { display:flex; flex-wrap:wrap; gap:8px 12px; font-size:12px; color:var(--muted); padding-bottom:14px; border-bottom:1px solid var(--line); margin-bottom:16px; }
.chip { display:inline-flex; align-items:center; height:22px; padding:0 9px; border-radius:11px; background:var(--soft); border:1px solid var(--line); font-size:11px; color:var(--ink2); }
.chip.ochre { background:var(--ochre-bg); border-color:#E7DCC4; color:var(--ochre); }
.one-liner { margin:0 0 18px; padding:12px 14px; background:var(--ochre-bg); border-left:3px solid var(--ochre); border-radius:0 8px 8px 0; font-size:14.5px; color:var(--ink); }
.tags { display:flex; flex-wrap:wrap; gap:6px; margin: 0 0 18px; }
.tag { font-size:11px; padding:1px 9px; border-radius:10px; background:var(--soft); border:1px solid var(--line); color:var(--ink2); }
.body h2 { font-size:19px; margin:26px 0 10px; font-weight:600; }
.body h3 { font-size:16px; margin:20px 0 8px; font-weight:600; }
.body h4 { font-size:14.5px; margin:16px 0 6px; font-weight:600; }
.body p { margin: 10px 0; }
.body ul, .body ol { margin:10px 0; padding-left:22px; }
.body li { margin:4px 0; }
.body code { font-family: Consolas, monospace; font-size: 12.5px; background:var(--soft); border:1px solid var(--line); border-radius:4px; padding:1px 5px; }
.body pre { background:#F7F7F5; border:1px solid var(--line); border-radius:8px; padding:12px 14px; overflow:auto; font-size:12.5px; line-height:1.7; }
.body pre code { background:transparent; border:0; padding:0; }
.body blockquote { margin:12px 0; padding:6px 14px; border-left:3px solid var(--line); color:var(--ink2); }
.body table { border-collapse:collapse; width:100%; margin:12px 0; font-size:13px; }
.body th, .body td { border:1px solid var(--line); padding:6px 9px; text-align:left; vertical-align:top; }
.body th { background:var(--soft); font-weight:600; }
.body img { max-width:100%; height:auto; border-radius:8px; border:1px solid var(--line); display:block; margin:10px auto; }
.body figure { margin:14px 0; text-align:center; }
.body figcaption { font-size:12px; color:var(--muted); margin-top:4px; }
.body a { color:var(--ochre); }
.body hr { border:0; border-top:1px solid var(--line); margin:20px 0; }
.summary { border:1px solid var(--line); border-radius:10px; background:var(--soft); padding:14px 16px; margin:22px 0; }
.summary h2 { font-size:14px; margin:0 0 8px; }
.summary ul { margin:6px 0 0; padding-left:20px; font-size:13.5px; }
.summary .acts li { list-style:none; margin-left:-16px; }
.source-box { margin-top:24px; padding:12px 14px; border-top:1px solid var(--line); font-size:12px; color:var(--muted); word-break:break-all; }
.source-box a { color:var(--ochre); }
.footer { margin-top:18px; font-size:11px; color:var(--muted); display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap; }
@media print { body { background:#fff; } .page { border:0; margin:0; max-width:none; padding:0; } }
"""

_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
# v0.23.0：图片图注（紧跟在图片下一行）：<!--gx-cap 图注文字--> → <figcaption>图注</figcaption>（无图注时沿用 alt）
_CAP_RE = re.compile(r"<!--\s*gx-cap[ \t]+(.*?)\s*-->")
_MD_MEDIA_RE = re.compile(r"\[((?:视频|音频)[^\]\n]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _local_file_data_uri(folder, url, cache, budget, prefix, max_single):
    """把条目目录内的本地文件读成 data URI（单文件 ≤max_single，总计 ≤8MB）；外链或不存在返回 None。"""
    if re.match(r"^(https?:|data:|mailto:)", url or "", re.I):
        return None
    rel = (url or "").split("#")[0].split("?")[0].replace("\\", "/")
    rel = rel.lstrip("./") if rel.startswith("./") else rel.lstrip("/")
    parts = [p for p in rel.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts) or ":" in rel:
        return None
    full = os.path.realpath(os.path.join(folder, *parts))
    base = os.path.realpath(folder)
    if not (full == base or full.startswith(base + os.sep)) or not os.path.isfile(full):
        return None
    key = os.path.relpath(full, base).replace("\\", "/")
    if key in cache:
        return cache[key]
    try:
        size = os.path.getsize(full)
    except OSError:
        return None
    if size > max_single or budget["used"] + size > 8 * 1024 * 1024:
        return None
    mime = mimetypes.guess_type(full)[0] or "application/octet-stream"
    if not mime.startswith(prefix):
        return None
    try:
        with open(full, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    budget["used"] += len(raw)
    uri = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    cache[key] = uri
    return uri


def _local_image_data_uri(folder, url, cache, budget):
    """本地图片 → data URI（单张 ≤2MB）。"""
    return _local_file_data_uri(folder, url, cache, budget, "image/", 2 * 1024 * 1024)


def _local_media_data_uri(folder, url, cache, budget):
    """本地视频 / 音频 → data URI（单文件 ≤4MB；与图片共用 8MB 总额度）。"""
    return _local_file_data_uri(folder, url, cache, budget, ("video/", "audio/"), 4 * 1024 * 1024)


def _inline_md(text, folder, ctx):
    """行内 Markdown → HTML（先转义，再处理代码/图片/链接/强调）。"""
    codes = []

    def stash(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(r"`([^`]+)`", stash, text or "")
    s = _esc(s)

    def img_repl(m):
        alt, url = m.group(1), m.group(2)
        uri = _local_image_data_uri(folder, url, ctx["cache"], ctx["budget"])
        if uri:
            ctx["embedded"] += 1
            return f'<img src="{uri}" alt="{alt}">'
        if re.match(r"^https?://", url, re.I):
            ctx["external"] += 1
            return f'<img src="{url}" alt="{alt}" loading="lazy">'
        ctx["broken"] += 1
        return f'<span class="chip">{_esc("图片：" + (alt or url))}</span>'

    s = _IMG_RE.sub(img_repl, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', s, flags=re.I)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])", r"<em>\1</em>", s)

    def unstash(m):
        return "<code>" + _esc(codes[int(m.group(1))]) + "</code>"

    return re.sub(r"\x00(\d+)\x00", unstash, s)


def _table_html(lines, folder, ctx):
    rows = []
    for ln in lines:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        rows.append(cells)
    if len(rows) >= 2 and all(re.fullmatch(r":?-{2,}:?", c or "---") for c in rows[1]):
        head, data = rows[0], rows[2:]
    else:
        head, data = None, rows
    out = ["<table>"]
    if head:
        out.append("<thead><tr>" + "".join(f"<th>{_inline_md(c, folder, ctx)}</th>" for c in head) + "</tr></thead>")
    out.append("<tbody>")
    for r in data:
        out.append("<tr>" + "".join(f"<td>{_inline_md(c, folder, ctx)}</td>" for c in r) + "</tr>")
    out.append("</tbody></table>")
    return "\n".join(out)


def md_to_html(body, folder):
    """轻量 Markdown → HTML（标题/段落/列表/复选框/代码块/表格/引用/图片/链接），不使用第三方库。"""
    ctx = {"cache": {}, "budget": {"used": 0}, "embedded": 0, "external": 0, "broken": 0}
    lines = (body or "").replace("\r\n", "\n").split("\n")
    out, para, i, n = [], [], 0, len(lines)

    def flush_para():
        if para:
            txt = " ".join(x.strip() for x in para).strip()
            if txt:
                out.append(f"<p>{_inline_md(txt, folder, ctx)}</p>")
            para.clear()

    while i < n:
        ln = lines[i]
        stripped = ln.strip()
        if stripped.startswith("```"):
            flush_para()
            lang = stripped[3:].strip() or "text"
            code = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            out.append(f'<pre><code class="lang-{_esc(lang)}">{_esc(chr(10).join(code))}</code></pre>')
            continue
        if stripped.startswith("|") and i + 1 < n and lines[i + 1].strip().startswith("|"):
            flush_para()
            tbl = []
            while i < n and lines[i].strip().startswith("|"):
                tbl.append(lines[i])
                i += 1
            out.append(_table_html(tbl, folder, ctx))
            continue
        if re.match(r"^#{1,4}\s+\S", stripped):
            flush_para()
            lvl = len(re.match(r"^(#+)", stripped).group(1))
            lvl = min(4, max(2, lvl + 1))  # # → h2（页面 h1 是标题），## → h3…
            head_txt = re.sub(r"^#+\s+", "", stripped)
            out.append(f"<h{lvl}>{_inline_md(head_txt, folder, ctx)}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^([-*_])\1{2,}$", stripped):
            flush_para()
            out.append("<hr>")
            i += 1
            continue
        if stripped.startswith(">"):
            flush_para()
            quote = []
            while i < n and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote>{_inline_md(' '.join(quote), folder, ctx)}</blockquote>")
            continue
        if re.match(r"^\s*[-*+]\s+", ln) or re.match(r"^\s*\d+[.、]\s+", ln):
            flush_para()
            ordered = bool(re.match(r"^\s*\d+[.、]\s+", ln))
            items = []
            while i < n and (re.match(r"^\s*[-*+]\s+", lines[i]) or re.match(r"^\s*\d+[.、]\s+", lines[i])):
                txt = re.sub(r"^\s*(?:[-*+]\s+|\d+[.、]\s+)", "", lines[i]).strip()
                mchk = re.match(r"^\[([ xX])\]\s+(.*)$", txt)
                if mchk:
                    mark = "☑" if mchk.group(1).lower() == "x" else "☐"
                    items.append(f'<li class="task">{mark} {_inline_md(mchk.group(2), folder, ctx)}</li>')
                else:
                    items.append(f"<li>{_inline_md(txt, folder, ctx)}</li>")
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(items) + f"</{tag}>")
            continue
        if not stripped:
            flush_para()
            i += 1
            continue
        if _IMG_RE.fullmatch(stripped):
            flush_para()
            m = _IMG_RE.fullmatch(stripped)
            alt, url = m.group(1), m.group(2)
            # v0.23.0：图片下一行（允许隔空行）的 <!--gx-cap …--> 作为图注，消费掉该注释行
            j, cap = i + 1, ""
            while j < n and not lines[j].strip():
                j += 1
            cm = _CAP_RE.fullmatch(lines[j].strip()) if j < n else None
            if cm and cm.group(1).strip():
                cap = cm.group(1).replace("\n", " ").strip()
                i = j
            i += 1
            cap_txt = cap or alt
            uri = _local_image_data_uri(folder, url, ctx["cache"], ctx["budget"])
            if uri:
                ctx["embedded"] += 1
                out.append(f'<figure><img src="{uri}" alt="{_esc(alt)}"><figcaption>{_esc(cap_txt)}</figcaption></figure>')
            else:
                if re.match(r"^https?://", url, re.I):
                    ctx["external"] += 1
                    out.append(f'<figure><img src="{_esc(url)}" alt="{_esc(alt)}" loading="lazy"><figcaption>{_esc(cap_txt)}</figcaption></figure>')
                else:
                    ctx["broken"] += 1
                    out.append(f'<p><span class="chip">{_esc("图片未随条目保存：" + (alt or url))}</span></p>')
            continue
        if _CAP_RE.fullmatch(stripped):
            # 不紧跟图片的图注注释行：忽略（不当作正文文字显示）
            flush_para()
            i += 1
            continue
        m = _MD_MEDIA_RE.fullmatch(stripped)
        if m:
            flush_para()
            label, url = m.group(1), m.group(2)
            uri = _local_media_data_uri(folder, url, ctx["cache"], ctx["budget"])
            if uri:
                ctx["embedded"] += 1
                tag = "audio" if label.startswith("音频") else "video"
                out.append(f'<figure><{tag} controls preload="metadata" src="{uri}"></{tag}>'
                           f'<figcaption>{_esc(label)}</figcaption></figure>')
            elif re.match(r"^https?://", url, re.I):
                ctx["external"] += 1
                out.append(f'<p><span class="chip">{_esc(label + "（外链未本地化）")}</span></p>')
            else:
                ctx["broken"] += 1
                out.append(f'<p><span class="chip">{_esc(label + "（文件未内嵌，见条目附件）")}</span></p>')
            i += 1
            continue
        para.append(ln)
        i += 1
    flush_para()
    html = "\n".join(out)
    # 末尾的参考资料（Markdown 链接列表）保持为正文链接
    return html, ctx


def export_note(core, item_id, fmt="html"):
    fmt = (fmt or "html").strip().lower()
    if fmt not in ("html",):
        raise ApiError("bad_request", "format 目前只支持 html", 400)
    folder = core._path_of(item_id)
    fm, body, manifest = core._read_item(folder)
    cur = content_hash(fm, body)
    wl = core.whitelist_state(fm, manifest, cur, folder)
    lib_id, lib_name = core._lib_of_path(folder)
    eff = core.effective_egress(lib_id)
    title = fm.get("title") or item_id
    if wl["state"] != "unmarked":
        core.log("export_blocked", f"拒绝导出图文笔记：条目「{title}」处于受保护白名单", {"item_id": item_id, "code": "protected_whitelist", "format": "html_note"})
        raise ApiError("export_blocked", "该条目处于「受软件保护」状态（白名单）：禁止导出；如需导出，请先移出白名单并选择新的保密级别", 403)
    if eff["mode"] != "standard":
        core.log("export_blocked", f"拒绝导出图文笔记：条目「{title}」位于敏感库「{lib_name}」", {"item_id": item_id, "code": "library_sensitive", "format": "html_note"})
        raise ApiError("export_blocked", f"该条目位于敏感库「{lib_name}」：禁止导出（可先解除保护/调整密级并移出敏感库）", 403)
    body_html, ctx = md_to_html(body, folder)
    # 总结页（若有）：一句话 + 核心观点 + 可执行要点
    summary_html = ""
    st_one = ""
    sm_path = os.path.join(folder, "总结.md")
    if os.path.isfile(sm_path):
        try:
            from services import presentation as pres
            with open(sm_path, encoding="utf-8") as _f:
                sm_text = _f.read()
            sfm, sm_body = pres._parse_summary_md(sm_text)
            st, _cit = pres._parse_summary_body(sm_body)
            st_one = st.get("one_liner") or ""
            if st.get("one_liner") or st.get("viewpoints"):
                s_head = "总结页摘要（v" + str(sfm.get("summary_version", 1)) + " · " + str(pres.STATUS_LABEL.get(sfm.get("status"), sfm.get("status") or "")) + "）"
                parts = [f'<div class="summary"><h2>{_esc(s_head)}</h2>']
                if st.get("overview"):
                    parts.append(f"<p>{_esc(st['overview'])}</p>")
                if st.get("viewpoints"):
                    parts.append("<ul>" + "".join(f"<li>{_esc(x.get('text', ''))}</li>" for x in st["viewpoints"][:4]) + "</ul>")
                if st.get("actions"):
                    parts.append('<ul class="acts">' + "".join(("<li>☑ " if x.get("done") else "<li>☐ ") + _esc(x.get("text", "")) + "</li>" for x in st["actions"][:6]) + "</ul>")
                parts.append("</div>")
                summary_html = "\n".join(parts)
        except Exception:
            summary_html = ""
    src = fm.get("source") if isinstance(fm.get("source"), dict) else None
    tags = fm.get("tags") or []
    lvl_labels = {"public": "公开", "internal": "内部", "private": "私密", "confidential": "机密"}
    lvl = core.security_of(fm)
    meta_bits = [f'<span class="chip">{_esc(fm.get("category") or "收件箱")} / {_esc(fm.get("topic") or "通用")}</span>',
                 f'<span class="chip">v{_esc(str(fm.get("version", 1)))}</span>',
                 f'<span class="chip">更新 {_esc(str(fm.get("updated") or "")[:10])}</span>',
                 f'<span class="chip {"" if lvl == "public" else "ochre"}">密级：{_esc(lvl_labels.get(lvl, lvl))}</span>',
                 f'<span class="chip">条目 <code>{_esc(item_id)}</code></span>']
    src_html = ""
    if src:
        label = src.get("label") or src.get("url") or ""
        link = f'<a href="{_esc(src.get("url"))}" target="_blank" rel="noopener noreferrer">{_esc(label)}</a>' if src.get("url") else _esc(label)
        extra = "".join(f" · {_esc(str(src.get(k)))}" for k in ("site", "author", "published_at") if src.get(k))
        src_html = f'<div class="source-box"><b>来源</b>（{_esc(src.get("kind") or "")}）：{link}{extra}' + (f' · 抓取/入库于 {_esc(str(src.get("captured_at") or ""))}' if src.get("captured_at") else "") + "</div>"
    one = f'<div class="one-liner">{_esc("一句话：" + st_one)}</div>' if st_one else ""
    story = []
    if src and src.get("url"):
        story.append(f'<p><b>原文链接：</b><a href="{_esc(src["url"])}" target="_blank" rel="noopener noreferrer">{_esc(src["url"])}</a></p>')
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)} · 归墟图文知识笔记</title>
<style>{_NOTE_CSS}</style>
</head>
<body>
<article class="page">
  <div class="kicker">归墟 · 图文知识笔记</div>
  <h1>{_esc(title)}</h1>
  <div class="meta">{''.join(meta_bits)}</div>
  {one}
  {('<div class="tags">' + ''.join(f'<span class="tag">#{_esc(t)}</span>' for t in tags) + '</div>') if tags else ''}
  {summary_html}
  <div class="body">
{body_html}
  </div>
  {''.join(story)}
  {src_html}
  <div class="footer"><span>由 归墟 v{_esc(APP_VERSION)} 导出于 {_esc(now_iso())}</span><span>本地生成 · 不含脚本 · 图片内嵌 {ctx['embedded']} 张 / 外链 {ctx['external']} 张</span></div>
</article>
</body>
</html>
"""
    content_ba = doc.encode("utf-8")
    sha = "sha256:" + sha256_hex(doc)
    filename = f"{clean_title(title, 48)}_图文笔记.html"
    core.log("export_ok", f"导出图文知识笔记「{title}」（html）", {
        "item_id": item_id, "format": "html_note", "library_id": lib_id, "size": len(content_ba),
        "sha256": sha, "images_embedded": ctx["embedded"], "images_external": ctx["external"]})
    return {"ok": True, "item_id": item_id, "title": title, "filename": filename, "format": "html_note",
            "mime": "text/html; charset=utf-8", "content": doc, "sha256": sha, "size": len(content_ba),
            "images": {"embedded": ctx["embedded"], "external": ctx["external"], "broken": ctx["broken"]}}
