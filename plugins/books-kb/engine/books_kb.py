# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟阅读室 · 插件引擎 books-kb（书 → 可检索知识）v0.1.0。

由归墟主程序按需加载（app/server/services/reader.py 的 books_kb_module() 用 importlib 按文件路径载入），
只依赖 Python 标准库、不联网、不单独调用模型 —— 语言生成仍由阅读室顶部选的「阅读模型」完成，
本插件只接管「怎么读、读成什么」四步（对应 skills/ 下四份技能）：

  1. book-to-skill   （上游 virgiliojr94/book-to-skill，MIT）            书 → 可检索知识包
  2. page-reader     （上游 echohive42/AI-reads-books-page-by-page，MIT）逐章提取 + 断点续跑
  3. faithful-verify （上游 bookleme/bookleme，MIT）                     结论回查原文，挂不上就降级
  4. cited-qa        （上游 Jatin-Roopchandani/LORE，MIT）               引用锚定 + 防剧透

上游均使用 MIT 许可证（版权归各自作者所有），原文见 LICENSES/：
  · book-to-skill               Copyright (c) 2025 virgiliojr94
  · AI-reads-books-page-by-page Copyright (c) 2025 echohive
  · bookleme                    Copyright (c) 2026 BookLeme contributors
  · LORE                        Copyright (c) 2026 Jatin Roopchandani
本文件是按归墟阅读室数据结构改写的适配实现
（不是上游源码的逐字拷贝）。对外函数（都由 reader.py 调用）：

  断点（第 2 步）：checkpoint_load / checkpoint_mark / checkpoint_write / checkpoint_done / locked_chapters
  回验（第 3 步）：verify_cards / quote_anchor / find_anchor / norm_text / split_paragraphs
  知识包（第 1 步）：build_pack（写 SKILL.md、chapters/*.md、glossary.md、patterns.md、cheatsheet.md）
  锚点标签（第 4 步）：anchor_label —— 每条结论带「第N章·第P段」，读到第 N 章之后的章节按阅读进度上锁
"""
import json
import os
import re
from datetime import datetime

ENGINE_ID = "books_kb"
ENGINE_VALUE = "plugin:books_kb"
VERSION = "0.1.0"
ENGINE_LABEL = "插件 · 书→可检索知识（Book-Skill 知识化）"
SHORT_LABEL = "插件引擎 · 书→可检索知识（books-kb）"
CHECKPOINT_SCHEMA = "guixu.books-kb.checkpoint@1"
PACK_SCHEMA = "guixu.books-kb.pack@1"
CHECKPOINT_FILE = "reading-checkpoint.json"
SKILL_FILE = "SKILL.md"
CHAPTERS_DIR = "chapters"
PACK_EXTRA_FILES = ("glossary.md", "patterns.md", "cheatsheet.md")
PACK_FILES = (SKILL_FILE,) + PACK_EXTRA_FILES + (CHECKPOINT_FILE,)
UNVERIFIED = "（未核验）"

# 引文归一化：去空白与常见标点，只留文字本身（与 reader_parse.norm_for_quote 同一口径）
_PUNCT_RE = re.compile(r"[\s\"'“”‘’「」『』,，.。;；:：!！?？—\-…()（）\[\]【】《》<>·、]")
_BADFILE_RE = re.compile(r"[\\/:*?\"<>|\r\n\t]+")


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def norm_text(s):
    """引文比对用归一化（去空白 / 标点、转小写）。"""
    return _PUNCT_RE.sub("", str(s or "")).lower()


def _clip(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def _one(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def split_paragraphs(text):
    """把一章原文拆成段落（连续非空行算一段）；用于算「第P段」锚点。"""
    paras, cur = [], []
    for ln in str(text or "").splitlines():
        if ln.strip():
            cur.append(ln.strip())
        elif cur:
            paras.append("\n".join(cur))
            cur = []
    if cur:
        paras.append("\n".join(cur))
    return paras


def find_anchor(quote, text, norm_fn=None):
    """引文 → 段锚点：{"para": 第几段（1 起；0 = 定不到具体段）}。"""
    norm = norm_fn or norm_text
    q = norm(quote)
    if len(q) < 3:
        return {"para": 0}
    for i, p in enumerate(split_paragraphs(text), 1):
        if q in norm(p):
            return {"para": i}
    return {"para": 0}


def quote_anchor(quote, chapter_text, norm_fn=None):
    """核一条引文：返回 (verified, para)。
    verified=True 表示这句能在本章原文里逐字（忽略空白与标点）核到；para = 段锚点（0 = 定不到段）。
    """
    norm = norm_fn or norm_text
    q = norm(quote)
    if len(q) < 2 or not chapter_text:
        return False, 0
    if q not in norm(chapter_text):
        return False, 0
    return True, int(find_anchor(quote, chapter_text, norm).get("para") or 0)


def anchor_label(chapter, para=0, verified=True):
    """锚点标签（第 4 步 · 引用锚定）：核得上的写「✓ 原文依据（第N章·第P段）」，核不上的只给章号。"""
    ci = int(chapter or 0)
    if verified:
        return "✓ 原文依据（第%d章%s）" % (ci, ("·第%d段" % int(para)) if para else "")
    return "（第%d章）" % ci


# ================================================================ 第 2 步 · 断点续跑（page-reader）

def checkpoint_path(ddir):
    return os.path.join(str(ddir or ""), CHECKPOINT_FILE)


def checkpoint_load(ddir, book_id="", chapters_total=0):
    """读断点；没有 / 版本不对 / 换了一本书 → 返回全新断点（不抛错）。"""
    fresh = {"schema": CHECKPOINT_SCHEMA, "engine": ENGINE_ID, "version": VERSION, "book_id": str(book_id or ""),
             "chapters_total": int(chapters_total or 0), "chapters_sel": [], "depth": "", "stage": "cards",
             "units_total": 0, "units_done": 0, "units": {}, "read_until": 0,
             "started_at": now_iso(), "updated_at": now_iso()}
    try:
        with open(checkpoint_path(ddir), encoding="utf-8") as f:
            ck = json.load(f)
    except Exception:  # noqa: BLE001
        return fresh
    if not isinstance(ck, dict) or ck.get("schema") != CHECKPOINT_SCHEMA:
        return fresh
    if book_id and ck.get("book_id") and str(ck.get("book_id")) != str(book_id):
        return fresh
    out = dict(fresh)
    out.update(ck)
    if not isinstance(out.get("units"), dict):
        out["units"] = {}
    if chapters_total:
        out["chapters_total"] = int(chapters_total)
    return out


def checkpoint_mark(ck, chapter, part=0, parts=1, chars=0, ok=True, error="", title="", total=0):
    """记一段：读完 → status=done（推进 read_until）；没读成 → status=failed（之后「继续读」只补这类段）。"""
    key = "%d:%d" % (int(chapter or 0), int(part or 0))
    units = ck.setdefault("units", {})
    old = units.get(key) if isinstance(units.get(key), dict) else {}
    rec = dict(old)
    rec.update({"chapter": int(chapter or 0), "part": int(part or 0), "parts": int(parts or 1),
                "title": str(title or old.get("title") or "")[:80], "chars": int(chars or old.get("chars") or 0),
                "status": "done" if ok else "failed", "error": str(error or "")[:160], "at": now_iso()})
    units[key] = rec
    done = [u for u in units.values() if isinstance(u, dict) and u.get("status") == "done"]
    ck["units_done"] = len(done)
    if int(total or 0) > 0:
        ck["units_total"] = int(total)
    else:
        ck["units_total"] = max(int(ck.get("units_total") or 0), len(units))
    ck["read_until"] = max([int(u.get("chapter") or 0) for u in done] or [0])
    ck["updated_at"] = now_iso()
    return ck


def checkpoint_write(ddir, ck):
    d = str(ddir or "")
    os.makedirs(d, exist_ok=True)
    p = checkpoint_path(d)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ck, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def checkpoint_done(ck):
    ck["stage"] = "done"
    ck["finished_at"] = now_iso()
    ck["updated_at"] = ck["finished_at"]
    return ck


def locked_chapters(ck, chapters_total=0):
    """第 4 步 · 防剧透：读到第 read_until 章之后、还没读到的章（问答 / 检索不该引用它们）。"""
    total = int(chapters_total or (ck or {}).get("chapters_total") or 0)
    ru = int((ck or {}).get("read_until") or 0)
    return [i for i in range(ru + 1, total + 1)]


# ================================================================ 第 3 步 · 结论回查原文（faithful-verify）

def verify_cards(cards, chapters, norm_fn=None):
    """逐条核对章节卡里的引文（points[].quote 与 quotes[]）能不能在本章原文逐字找到。

    返回 {"total","ok","unverified_count","rate","items":[{"chapter","kind","quote","verified","para"}...],
          "unverified":[...],"checked_at"}；写进 books.json 的 plugin.faithful，供审阅台与知识包共用。
    """
    norm = norm_fn or norm_text
    ch_text = {}
    for i, ch in enumerate(chapters or [], 1):
        if isinstance(ch, dict):
            ch_text[i] = str(ch.get("text") or "")
    items, total, ok = [], 0, 0
    for c in cards or []:
        if not isinstance(c, dict) or c.get("error"):
            continue
        ci = int(c.get("chapter") or 0)
        text = ch_text.get(ci, "")
        for p in (c.get("points") or []):
            q = _one((p or {}).get("quote"))
            if not q:
                continue
            v, para = quote_anchor(q, text, norm)
            total += 1
            ok += 1 if v else 0
            items.append({"chapter": ci, "kind": "point", "quote": q, "verified": v, "para": para})
        for q in (c.get("quotes") or []):
            q = _one(q)
            if not q:
                continue
            v, para = quote_anchor(q, text, norm)
            total += 1
            ok += 1 if v else 0
            items.append({"chapter": ci, "kind": "quote", "quote": q, "verified": v, "para": para})
    unv = [x for x in items if not x["verified"]]
    return {"total": total, "ok": ok, "unverified_count": len(unv),
            "rate": round(ok / float(total), 3) if total else 0.0,
            "items": items[:80], "unverified": unv[:40], "checked_at": now_iso()}


# ================================================================ 第 1 步 · 知识包（book-to-skill）

def _safe_title(title, n=30):
    s = _BADFILE_RE.sub(" ", str(title or ""))
    s = re.sub(r"\s+", " ", s).strip().lstrip(".")
    return (s[:n].strip() or "未命名章节")


def chapter_relpath(idx, title):
    return "%s/%03d-%s.md" % (CHAPTERS_DIR, int(idx), _safe_title(title))


def _write_text(ddir, rel, text):
    p = os.path.join(str(ddir), *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return {"path": rel, "bytes": len(text.encode("utf-8")), "chars": len(text)}


def _range_text(nums):
    """[3,4,5,8] → 「第 3–5、8 章」。"""
    nums = sorted(int(x) for x in (nums or []))
    if not nums:
        return ""
    parts, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        parts.append(str(start) if start == prev else "%d–%d" % (start, prev))
        start = prev = n
    parts.append(str(start) if start == prev else "%d–%d" % (start, prev))
    return "第 " + "、".join(parts) + " 章"


def _chapter_md(book_title, idx, title, cards, ch_text, norm):
    lines = ["# 第 %d 章 %s" % (idx, title or "未命名章节"), "",
             "> 出处：《%s》第 %d 章。引文后的（第%d章·第P段）= 可在原书本章第 P 段逐字核对；标「（未核验）」的是没能核上原文的说法。" % (book_title, idx, idx), ""]
    gists, points, cases, quotes, kws = [], [], [], [], []
    for c in cards or []:
        if c.get("gist"):
            gists.append(_one(c.get("gist")))
        for p in (c.get("points") or []):
            claim, q = _one((p or {}).get("claim")), _one((p or {}).get("quote"))
            if claim or q:
                points.append((claim, q))
        for x in (c.get("cases") or []):
            if _one(x):
                cases.append(_one(x))
        for x in (c.get("quotes") or []):
            if _one(x):
                quotes.append(_one(x))
        for k in (c.get("keywords") or []):
            k = _one(k)
            if k and k not in kws:
                kws.append(k)
    if gists:
        lines += ["## 主旨", "", "；".join(gists), ""]
    if points:
        lines += ["## 核心论点", ""]
        for claim, q in points:
            if q:
                v, para = quote_anchor(q, ch_text, norm)
                if v:
                    lines.append("- **%s** —— 原文「%s」%s" % (claim or q, q, anchor_label(idx, para, True)))
                else:
                    lines.append("- **%s**%s —— 原引文「%s」未能在原文逐字核对，已降级为说法，用前请回原文确认"
                                 % (claim or "（无标题）", UNVERIFIED, q))
            else:
                lines.append("- **%s**（本章未给直接引文）" % (claim or "（无标题）"))
        lines.append("")
    if cases:
        lines += ["## 书里举的案例", ""] + ["- " + c for c in cases] + [""]
    if quotes:
        lines += ["## 原句摘录", ""]
        for q in quotes:
            v, para = quote_anchor(q, ch_text, norm)
            if v:
                lines.append("- 「%s」%s" % (q, anchor_label(idx, para, True)))
            else:
                lines.append("- 「%s」（未核验：原文第 %d 章没找到这句，疑似改写）" % (q, idx))
        lines.append("")
    if kws:
        lines += ["## 关键词", "", "、".join("`%s`" % k for k in kws), ""]
    if not (gists or points or quotes or cases):
        lines += ["（这一章没有读到可用内容）", ""]
    return "\n".join(lines).rstrip() + "\n"


def _glossary_md(title, chapters, by_ch, skel, norm):
    lines = ["# 术语表 · 《%s》" % title, "", "## 全书术语（来自全书骨架）", ""]
    gl = skel.get("glossary") if isinstance(skel.get("glossary"), list) else []
    rows = []
    for g in gl[:30]:
        if not isinstance(g, dict) or not _one(g.get("term")):
            continue
        term, meaning = _one(g.get("term")), _one(g.get("meaning")).replace("|", "／") or "—"
        nt = norm(term)
        hits = [i for i, ch in enumerate(chapters, 1) if nt and nt in norm((ch or {}).get("text") or "")]
        rows.append("| %s | %s | %s |" % (term.replace("|", "／"), meaning, _range_text(hits[:6]) or "—"))
    if rows:
        lines += ["| 术语 | 一句话解释 | 出现章节 |", "|---|---|---|"] + rows + [""]
    else:
        lines += ["（全书骨架没有给出术语表）", ""]
    kw = {}
    for ci in sorted(by_ch):
        for c in by_ch[ci]:
            for k in (c.get("keywords") or []):
                k = _one(k)
                if k:
                    kw.setdefault(k, set()).add(ci)
    lines += ["## 关键词索引（来自章节卡）", ""]
    if kw:
        for k in sorted(kw, key=lambda x: (-len(kw[x]), x))[:40]:
            lines.append("- **%s**：%s" % (k, _range_text(sorted(kw[k]))))
        lines.append("")
    else:
        lines += ["（章节卡没有给出关键词）", ""]
    return "\n".join(lines).rstrip() + "\n"


def _split_points(chapters, cards, norm):
    """把全部章节卡的论点分成「已回查原文」(good) 与「未核验 / 没给引文」(weak)。"""
    good, weak = [], []
    for c in cards:
        if c.get("error"):
            continue
        ci = int(c.get("chapter") or 0)
        text = str((chapters[ci - 1] or {}).get("text") or "") if 1 <= ci <= len(chapters) else ""
        for p in (c.get("points") or []):
            claim, q = _one((p or {}).get("claim")), _one((p or {}).get("quote"))
            if not claim and not q:
                continue
            v, para = quote_anchor(q, text, norm) if q else (False, 0)
            rec = {"chapter": ci, "claim": claim or q, "quote": q, "para": para}
            (good if v else weak).append(rec)
    return good, weak


def _patterns_md(title, good, weak):
    lines = ["# 做法与模式清单 · 《%s》" % title, "",
             "> 用法：挑一条 → 按后面的原文依据回第 N 章第 P 段核对 → 在自己的事情上试一次。", "",
             "## 一、可照着做的模式（引文已回查原文）", ""]
    if good:
        for n, r in enumerate(good, 1):
            lines.append("%d. **%s** —— 原文「%s」%s" % (n, r["claim"], r["quote"], anchor_label(r["chapter"], r["para"], True)))
        lines.append("")
    else:
        lines += ["（这次没有能回查原文的论点）", ""]
    lines += ["## 二、待核对的说法（未核验 / 没给直接引文）", ""]
    if weak:
        for r in weak:
            if r["quote"]:
                lines.append("- **%s**（第%d章）—— 引文「%s」未能在原文逐字核对，已降级，用前请回原文确认"
                             % (r["claim"], r["chapter"], r["quote"]))
            else:
                lines.append("- **%s**（第%d章）—— 没有附直接引文，用前请回原文确认" % (r["claim"], r["chapter"]))
        lines.append("")
    else:
        lines += ["（没有这类说法）", ""]
    return "\n".join(lines).rstrip() + "\n"


def _cheatsheet_md(title, skel, sections, cards, chapters, good, weak, norm):
    lines = ["# 速查表 · 《%s》" % title, ""]
    one = _one(skel.get("one_line"))
    if one:
        lines += ["## 一句话", "", one, ""]
    themes = [_one(x) for x in (skel.get("themes") or []) if _one(x)]
    if themes:
        lines += ["## 主题词", "", "、".join(themes[:8]), ""]
    lines += ["## 最该记住的要点（已回查原文，取前 10 条）", ""]
    if good:
        for n, r in enumerate(good[:10], 1):
            lines.append("%d. **%s**（第%d章%s）" % (n, r["claim"], r["chapter"], ("·第%d段" % r["para"]) if r["para"] else ""))
        lines.append("")
    else:
        lines += ["（没有已回查原文的要点）", ""]
    lines += ["## 金句（已回查原文）", ""]
    qn = 0
    for c in cards:
        if c.get("error"):
            continue
        ci = int(c.get("chapter") or 0)
        text = str((chapters[ci - 1] or {}).get("text") or "") if 1 <= ci <= len(chapters) else ""
        for q in (c.get("quotes") or []):
            q = _one(q)
            if not q:
                continue
            v, para = quote_anchor(q, text, norm)
            if v and qn < 8:
                lines.append("- 「%s」%s" % (q, anchor_label(ci, para, True)))
                qn += 1
    if not qn:
        lines.append("（没有已回查原文的金句）")
    lines.append("")
    if weak:
        lines += ["## 未核验要点（用前请回原文确认）", ""]
        for r in weak[:10]:
            lines.append("- %s（第%d章）%s" % (r["claim"], r["chapter"], UNVERIFIED))
        lines.append("")
    act = str(sections.get("actions") or "").strip()
    if act and act != "1. （这一段模型没有写出，可点「重生成这一段」再试一次。）":
        lines += ["## 马上能做（摘自读后稿「五、马上能做的 3 件事」）", "", act[:1500], ""]
    return "\n".join(lines).rstrip() + "\n"


def _skill_md(title, author, skel, chapters, ch_index, faithful, checkpoint):
    total = len(chapters)
    ck = checkpoint or {}
    ru = int(ck.get("read_until") or 0)
    locked = locked_chapters(ck, total)
    f = faithful or {}
    qtitle = title.replace('"', "'")
    qauth = (author or "").replace('"', "'")
    slug = re.sub(r"\s+", "-", title)[:40]
    lines = [
        "---",
        "name: knowledge-pack:%s" % slug,
        'description: "《%s》的可检索知识包：按章拆分的论点 / 案例 / 金句 / 关键词，每条尽量带原文锚点（第N章·第P段）。"' % qtitle,
        'book: "%s"' % qtitle,
        'author: "%s"' % qauth,
        "engine: %s" % ENGINE_ID,
        "engine_version: %s" % VERSION,
        "chapters_total: %d" % total,
        "chapters_read: %d" % len(ch_index),
        "read_until: %d" % ru,
        "generated_at: %s" % now_iso(),
        "---",
        "",
        "# 《%s》· 可检索知识包" % title,
        "",
        "## 这本书讲什么",
        "",
    ]
    one = _one(skel.get("one_line"))
    lines.append(one or "（没有写出一句话简介）")
    themes = [_one(x) for x in (skel.get("themes") or []) if _one(x)]
    if themes:
        lines += ["", "主题词：" + " / ".join(themes[:8])]
    lines += [
        "",
        "## 怎么用（按需加载）",
        "",
        "1. 先看下面的「章节索引」，只打开用得上的那一章（`chapters/` 里一章一个文件，不用整本读）。",
        "2. 查术语 / 关键词 → `glossary.md`；找能照着做的做法 → `patterns.md`；要一页速览 → `cheatsheet.md`。",
        "3. 结论后面的（第N章·第P段）是**引用锚点**，可回到原书该章第 P 段逐字核对；标「%s」的是没核上原文的说法，只能当线索。" % UNVERIFIED,
        "",
        "## 章节索引（按需打开）",
        "",
    ]
    idx_by_ch = {int(x["chapter"]): x for x in (ch_index or [])}
    for i, ch in enumerate(chapters, 1):
        ctitle = _one((ch or {}).get("title")) or ("第 %d 章" % i)
        it = idx_by_ch.get(i)
        if it:
            lines.append("- [第 %d 章 %s](%s) · 论点 %d 条 · 原句 %d 句" % (
                i, ctitle, it.get("path") or chapter_relpath(i, ctitle), int(it.get("points") or 0), int(it.get("quotes") or 0)))
        elif i <= ru:
            lines.append("- 第 %d 章 %s（没读到 / 未选读，这次没有收入）" % (i, ctitle))
        else:
            lines.append("- 第 %d 章 %s（🔒 未读到，防剧透已上锁）" % (i, ctitle))
    lines += ["", "## 防剧透（按阅读进度）", ""]
    lines.append("- 已读至：第 %d 章（共 %d 章）" % (ru, total))
    if locked:
        lines.append("- 已上锁：%s（还没读到，问答与检索不应引用这些章节）" % _range_text(locked))
    else:
        lines.append("- 已上锁：无（已读到最后一章）")
    lines += ["", "## 引文回验（faithful-verify）", ""]
    if int(f.get("total") or 0) > 0:
        lines.append("共 %d 处引文，**%d 处**可在原文逐字核对；**%d 处未核验**（已在对应位置标「%s」并降级措辞）。"
                     % (int(f.get("total") or 0), int(f.get("ok") or 0), int(f.get("unverified_count") or 0), UNVERIFIED))
        for u in (f.get("unverified") or [])[:6]:
            if isinstance(u, dict):
                lines.append("  - 第 %s 章：「%s」%s" % (u.get("chapter"), _clip(u.get("quote"), 40), UNVERIFIED))
    else:
        lines.append("（这次没有可核对的引文）")
    lines += ["", "## 断点（page-reader）", ""]
    lines.append("已完成 %d/%d 段；断点写在 `%s`，中途停止后点「继续读」会从断点接着跑，已读段落直接用缓存。"
                 % (int(ck.get("units_done") or 0), int(ck.get("units_total") or 0), CHECKPOINT_FILE))
    lines += ["", "## 文件清单", "",
              "- `%s`（本文件）" % SKILL_FILE,
              "- `%s/`（%d 个章节文件）" % (CHAPTERS_DIR, len(ch_index)),
              "- `glossary.md` · `patterns.md` · `cheatsheet.md`",
              "- `%s`" % CHECKPOINT_FILE,
              ""]
    return "\n".join(lines).rstrip() + "\n"


def build_pack(ddir, book, chapters, skel, cards, sections, faithful, checkpoint, sel_idx=None, norm_fn=None):
    """第 1 步 · 书 → 可检索知识包：写 SKILL.md、chapters/*.md、glossary.md、patterns.md、cheatsheet.md。

    返回 manifest（存到 books.json 的 plugin.pack）：
    {"schema","engine","version","files":[{"path","bytes","chars"}],"chapters":[{"chapter","title","path","points","quotes"}],
     "chapters_total","chapters_read","read_until","faithful":{...},"locked":[章号],"generated_at"}
    """
    norm = norm_fn or norm_text
    ddir = str(ddir or "")
    os.makedirs(ddir, exist_ok=True)
    title = _one((book or {}).get("title")) or "未命名书籍"
    author = _one((book or {}).get("author"))
    chapters = [c if isinstance(c, dict) else {"title": "", "text": ""} for c in (chapters or [])]
    skel = skel if isinstance(skel, dict) else {}
    sections = sections if isinstance(sections, dict) else {}
    cards = [c for c in (cards or []) if isinstance(c, dict)]
    total_ch = len(chapters)

    by_ch = {}
    for c in cards:
        ci = int(c.get("chapter") or 0)
        if 1 <= ci <= total_ch:
            by_ch.setdefault(ci, []).append(c)

    # 重读时清掉上一次的章节文件，避免残留旧章
    cdir = os.path.join(ddir, CHAPTERS_DIR)
    if os.path.isdir(cdir):
        for fn in os.listdir(cdir):
            if fn.endswith(".md"):
                try:
                    os.remove(os.path.join(cdir, fn))
                except OSError:
                    pass

    files, ch_index = [], []
    for ci in sorted(by_ch):
        ch = chapters[ci - 1]
        ctitle = _one(ch.get("title")) or ("第 %d 章" % ci)
        rel = chapter_relpath(ci, ctitle)
        part_cards = by_ch[ci]
        files.append(_write_text(ddir, rel, _chapter_md(title, ci, ctitle, part_cards, str(ch.get("text") or ""), norm)))
        n_points = sum(len(c.get("points") or []) for c in part_cards)
        n_quotes = sum(len(c.get("quotes") or []) for c in part_cards)
        ch_index.append({"chapter": ci, "title": ctitle, "path": rel, "points": n_points, "quotes": n_quotes})

    good, weak = _split_points(chapters, cards, norm)
    files.append(_write_text(ddir, "glossary.md", _glossary_md(title, chapters, by_ch, skel, norm)))
    files.append(_write_text(ddir, "patterns.md", _patterns_md(title, good, weak)))
    files.append(_write_text(ddir, "cheatsheet.md", _cheatsheet_md(title, skel, sections, cards, chapters, good, weak, norm)))
    files.append(_write_text(ddir, SKILL_FILE, _skill_md(title, author, skel, chapters, ch_index, faithful, checkpoint)))

    return {"schema": PACK_SCHEMA, "engine": ENGINE_ID, "version": VERSION,
            "rel_to": "阅读室/草稿/<book_id>", "files": files, "chapters": ch_index,
            "chapters_total": total_ch, "chapters_read": len(ch_index),
            "read_until": int((checkpoint or {}).get("read_until") or 0),
            "locked": locked_chapters(checkpoint or {}, total_ch),
            "points": {"total": len(good) + len(weak), "verified": len(good), "unverified": len(weak)},
            "generated_at": now_iso()}
