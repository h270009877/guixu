# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""确定性摘录器：不调用模型，直接把原文中的可读段落变成可定位的原子。

每个原子保存原文引用 quote、所在标题、字符起止与内容哈希。只做轻度 Markdown
清洗，不生成任何推断。网页抓取残留的站点元数据、播放器状态与纯图片链接被过滤。
"""
import hashlib
import re
import unicodedata
from datetime import datetime, timezone

MIN_NORM = 12
MAX_CHUNK = 280

NOISE_PREFIXES = (
    "> 来源：", "> 来源:", "> 站点：", "> 站点:", "> 抓取时间", "> 原文链接",
    "> 发布时间", "> 作者：", "> 作者:", "文档原件：", "Current Time", "Duration Time",
    "Loaded:", "Progress:", "Playback Rate", "Language:", "Size:",
)
_NOISE_EXACT = {"00:00", "0%", "100%", "0.00%", "100.00%", "0:00", "1.00x", "0.50x", "1.50x", "2.00x"}
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_IMAGE_OR_VIDEO = re.compile(r"^\s*(?:!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\])+\s*$")
_VIDEO_LINK = re.compile(r"^\s*\[视频[^\]]*\]\([^)]*\)\s*$")

# ---- v0.30 抽取过滤：网页外壳、元信息、标签行与网址残片不算知识 ----
# 说明：这里的规则只决定"抽不抽成原子"，不改写任何原文（quote 永远来自原文）。
_WEB_UI_EXACT = {
    "收藏", "点赞", "评论", "分享", "关注", "关注我", "已关注", "展开", "收起", "展开全文",
    "查看更多", "登录", "注册", "下载", "打开APP", "打开App", "上一篇", "下一篇", "版权",
    "版权所有", "转载", "举报", "回到顶部", "首页", "上一张", "下一张", "立即下载", "预览", "下载APP",
}
_META_LABEL = re.compile(
    r"^(?:项目类别|项目时间|项目地点|项目类型|项目名称|项目规模|设计机构|设计师|设计总监|客户|品牌方|"
    r"所属行业|发布时间|更新时间|浏览量|浏览次数|阅读量|点赞|收藏|评论|关注|粉丝|作者|来源|原文|原文链接|"
    r"标签|关键词|分类|主题|地点|时间|价格|版权声明|正在参与|主办方|主办单位|征集时间|报名截止)[：:].{0,80}$")
_TIME_META = re.compile(r"\d+\s*(?:天|小时|分钟|秒)前")
_ENCODED_RUN = re.compile(r"%[0-9A-Fa-f]{2}")
_QUERY_NOISE = re.compile(r"(?:keyword|source|type|xsec_[a-z_]+|utm_[a-z]+)=")
_PURE_URL = re.compile(r"^https?://\S+$")
_H1_LINE = re.compile(r"^ {0,3}#\s+\S")


def _digit_dominant(text):
    """规范化文本里数字占比过半（日期、编号、计数）就不当成知识句子。"""
    norm = normalize_atom_text(text or "")
    if not norm:
        return True
    digits = sum(1 for ch in norm if ch.isdigit())
    return digits / float(len(norm)) >= 0.5


def _is_tag_line(s):
    """小红书/站酷常见的「[#话题](链接) [#话题](链接)」或多枚 # 标签行。"""
    if s.count("[#") >= 2:
        return True
    tags = re.findall(r"(?:^|\s)#[^\s#]{1,30}", s)
    if len(tags) >= 3:
        rest = re.sub(r"(?:^|\s)#[^\s#]{1,30}", "", s).strip()
        if len(rest) <= 12:
            return True
    return False


def _is_web_ui(s):
    if s in _WEB_UI_EXACT:
        return True
    return s.startswith(("正在参与：", "正在参与:", "©", "Copyright", "All rights reserved"))


def _is_web_clip(item, body):
    """判断条目是否为网页剪藏（url/web 来源、剪藏分类，或正文以「> 来源：」开头）。"""
    src = item.get("source")
    if isinstance(src, dict) and str(src.get("kind") or "").lower() in ("url", "web"):
        return True
    cat = str(item.get("category") or "")
    if "剪藏" in cat or "剪贴" in cat or "网页" in cat:
        return True
    head = (body or "").lstrip()[:80]
    return head.startswith(("> 来源", "> 站点", "> 抓取时间"))


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def normalize_atom_text(text):
    """精确去重键：NFKC + 小写，只保留文字与数字，忽略排版/标点差异。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    return "".join(ch for ch in text if ch.isalnum())


def content_of(item):
    title = (item.get("title") or "").strip()
    body = item.get("body") or ""
    return title + "\n\n" + body


def source_flags(item):
    flags = []
    if item.get("protected"):
        flags.append("protected")
    if item.get("export_blocked"):
        flags.append("export_blocked")
    sec = (item.get("security_level") or "public").lower()
    mode = (item.get("library_mode") or "standard").lower()
    if sec not in ("public", "normal", "low") or mode == "sensitive":
        flags.append("sensitive")
    return sorted(set(flags))


def item_hash(item):
    return sha256_text(content_of(item))


def _is_noise(s):
    if not s or s in _NOISE_EXACT:
        return True
    if any(s.startswith(p) for p in NOISE_PREFIXES):
        return True
    if _IMAGE_OR_VIDEO.fullmatch(s) or _VIDEO_LINK.fullmatch(s):
        return True
    if "zcool.cn" in s and s.startswith("!["):
        return True
    # 网页转写残留：只有图片 URL / 播放时间 / 空表格行
    if re.fullmatch(r"(?:\d{1,2}:\d{2}(?::\d{2})?\s*)+", s):
        return True
    if re.fullmatch(r"[\s|:\-—_*=]+", s):
        return True
    # ---- v0.30 过滤：话题标签行、网址编码串、查询参数残片、元信息行、纯链接 ----
    if _is_tag_line(s):
        return True
    if "%25" in s or len(_ENCODED_RUN.findall(s)) >= 4:
        return True
    if _QUERY_NOISE.search(s) and len(s) >= 24:
        return True
    if _PURE_URL.match(s):
        return True
    if _META_LABEL.match(s):
        return True
    if _TIME_META.search(s) and len(s) <= 60 and any(x in s for x in ("/", "·", "|", "，", ",")):
        return True
    return False


def _clean_markdown(raw):
    s = raw
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"^\s{0,3}#{1,6}\s+", "", s)
    s = re.sub(r"^\s{0,3}>\s?", "", s)
    s = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", s)
    s = re.sub(r"[*_`~]{1,3}", "", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _kind(text):
    if re.search(r"必须|不得|禁止|应当|应该|务必|不要|严禁|需要先", text):
        return "rule"
    if re.search(r"\d", text):
        return "fact"
    return "claim"


def _sentence_split(raw, base):
    """按中英文句读切成短块；保留原始字符偏移。"""
    parts = []
    buf_start = 0
    pattern = re.compile(r"[^。！？!?；;]+[。！？!?；;]?|[。！？!?；;]+")
    for m in pattern.finditer(raw):
        piece = m.group(0)
        if not piece.strip():
            continue
        start, end = buf_start, m.end()
        buf_start = m.end()
        if len(_clean_markdown(raw[start:end])) >= MIN_NORM:
            parts.append((start, end))
    if not parts and raw.strip():
        parts = [(0, len(raw))]
    # 合并相邻短句，单块不超过 MAX_CHUNK
    out = []
    cs, ce = parts[0]
    for s, e in parts[1:]:
        candidate = raw[cs:e].strip()
        if len(candidate) <= MAX_CHUNK:
            ce = e
        else:
            out.append((cs, ce))
            cs, ce = s, e
    out.append((cs, ce))
    return [(base + s, base + e) for s, e in out]


def extract_atoms(item):
    """返回 {'content','content_hash','atoms':[{text,normalized,kind,heading,quote,char_start,char_end}]}。"""
    title = (item.get("title") or "").strip()
    body = item.get("body") or ""
    content = content_of(item)
    body_offset = len(title) + 2
    atoms = []
    web_clip = _is_web_clip(item, body)
    # 网页剪藏只取正文段：有 H1 时从 H1 之后开始收，标题前的站点元信息、图片、作者栏一律不抽
    start_at_h1 = web_clip and bool(re.search(r"(?m)^ {0,3}#\s+\S", body))
    in_body = not start_at_h1
    in_comment = False

    def flush(paragraph, heading):
        if not paragraph:
            return
        raw = "\n".join(x[0] for x in paragraph)
        start = paragraph[0][1]
        end = paragraph[-1][2]
        raw = raw.strip()
        start += len(paragraph[0][0]) - len(paragraph[0][0].lstrip())
        end -= len(paragraph[-1][0]) - len(paragraph[-1][0].rstrip())
        if len(_clean_markdown(raw)) > MAX_CHUNK:
            spans = _sentence_split(raw, start)
        else:
            spans = [(start, end)]
        for s, e in spans:
            quote = content[s:e].strip()
            # 去掉首尾空白同时校准字符起止
            lead = len(content[s:e]) - len(content[s:e].lstrip())
            trail = len(content[s:e]) - len(content[s:e].rstrip())
            s2, e2 = s + lead, e - trail
            cleaned = _clean_markdown(quote)
            norm = normalize_atom_text(cleaned)
            if len(norm) < MIN_NORM or not cleaned or _digit_dominant(cleaned):
                continue
            if any(a["normalized"] == norm for a in atoms):
                continue
            atoms.append({
                "text": cleaned, "normalized": norm, "kind": _kind(cleaned),
                "heading": heading, "quote": content[s2:e2], "char_start": s2, "char_end": e2,
            })

    paragraph = []
    heading = ""
    pos = body_offset
    for line in body.splitlines(keepends=True):
        line_start = pos
        line_end = pos + len(line.rstrip("\r\n"))
        pos += len(line)
        s = line.strip()
        if not s:
            flush(paragraph, heading)
            paragraph = []
            continue
        # HTML 注释（网页剪藏的图注 / OCR 残片）：整段跳过，不抽成原子
        if in_comment:
            if "-->" in s:
                in_comment = False
            continue
        if "<!--" in s:
            if "-->" not in s[s.find("<!--") + 4:]:
                in_comment = True
            continue
        m = _HEADING.match(s)
        if m:
            flush(paragraph, heading)
            paragraph = []
            heading = _clean_markdown(m.group(1))[:100]
            if web_clip and not in_body and _H1_LINE.match(s):
                in_body = True
            continue
        if web_clip and not in_body:
            continue
        if _is_noise(s) or (web_clip and _is_web_ui(s)):
            continue
        # 表格分隔行不是知识
        if re.fullmatch(r"\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?", s):
            continue
        paragraph.append((line.rstrip("\r\n"), line_start, line_end))
    flush(paragraph, heading)
    return {"content": content, "content_hash": sha256_text(content), "atoms": atoms}


def atom_terms(normalized):
    """字符二元组 + 英文/数字词。用于轻量近重复候选和本地检索。"""
    s = normalized or ""
    grams = set()
    for i in range(max(0, len(s) - 1)):
        grams.add(s[i:i + 2])
    grams.update(re.findall(r"[a-z0-9]{2,}", s))
    return grams


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def is_thinkable(text, kind=""):
    """夜间思考只读「像知识」的原子：排除网页壳、标签行、网址碎片与过短的数字串。

    与抽取过滤共用同一套规则；这里再要求至少 16 个有效字符，避免把
    「版权声明」「收藏」这类短 UI 文案当成可联想的素材。`kind` 预留给调用方按类型加权。
    """
    s = str(text or "").strip()
    if not s:
        return False
    if _is_noise(s) or _is_web_ui(s):
        return False
    cleaned = _clean_markdown(s)
    norm = normalize_atom_text(cleaned)
    if len(norm) < 16 or _digit_dominant(cleaned):
        return False
    if len(_ENCODED_RUN.findall(s)) >= 2:
        return False
    return True
