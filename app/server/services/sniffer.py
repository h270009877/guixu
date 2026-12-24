# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 页面结构嗅探器（「收集页面资料」流程的前置环节）。

对用户提交的网址做一次「只读探测」：抓取 HTML → 用 lxml 解析 → 输出页面类型、整体布局、
主要内容区块、导航结构与资料分布（文字 / 图片 / 媒体 / 链接 / 表单 / 脚本），并生成
结构预览数据（分组行 + SVG 线框图），供界面展示与后续模块复用；嗅探不写入知识库。

对外接口（供路由与其他功能模块复用）：
  · sniff_url(core, cfg, url, library_id=None)   出站校验 + 抓取 + 解析 + 落盘 + 记日志 → 嗅探结果
  · analyze_html(html, final_url)                纯函数：HTML → 结构分析结果（不含预览）
  · build_preview(result)                        纯函数：嗅探结果 → 结构预览数据（groups + SVG）
  · get_sniff(core, sniff_id)                    读取已落盘的嗅探结果（数据目录 嗅探/<sniff_id>.json）
  · list_sniffs(core, limit=10)                  列出最近的嗅探记录（摘要）
  · detect_challenge(html)                       识别 WAF / 人机验证挑战页（如阿里云 WAF acw_sc__v2）

异常（统一 ApiError，路由层转成 {"error": {"code", "message"}}）：
  bad_url 400 · library_not_found 404 · library_sensitive 403 · outbound_disabled 403 ·
  private_address 403 · robots_disallowed 403 · fetch_timeout 504 · fetch_failed 502 ·
  fetch_http_error 502 · too_many_redirects 502 · page_too_large 413 · unsupported_content 415 ·
  not_html 415（非网页：PDF / Office / 纯文本等）· antibot_challenge 422（风控挑战页）·
  extract_failed 422（空内容 / 无可解析结构）· sniff_not_found 404。
"""
import json
import os
import re
import secrets
import time
from collections import Counter
from urllib.parse import unquote, urljoin, urlsplit
from xml.sax.saxutils import escape as _xml_escape

from config import APP_VERSION
from core import ApiError, now_iso
from services import page_modules
from services import sniff_rules
from services import web_capture as wc

try:
    from lxml import etree, html as lhtml
except ImportError:                                    # pragma: no cover - 环境缺依赖时给出可读报错
    etree = None
    lhtml = None

SNIFF_DIR_NAME = "嗅探"
SNIFF_SCHEMA = "guixu.sniff/1.0"
PREVIEW_SCHEMA = "guixu.sniff.preview/1.0"
PREVIEW_WIDTH = 680
MAX_BLOCKS = 36                    # 主体区块上限（超出记 blocks_truncated）
PREVIEW_MAIN_ROWS = 12             # 预览图最多画出的主体区块行数
MAX_NAV_ITEMS = 24
MIN_CONTENT_CHARS = wc.MIN_CONTENT_CHARS
_SNIFF_ID_RE = re.compile(r"^sn_\d{8}_\d{6}_[0-9a-f]{6}$")

# ---------------- 文案与分类表 ----------------

PAGE_TYPES = {
    "article": "文章 / 资讯详情",
    "gallery": "图片作品 / 图集",
    "product": "商品详情",
    "listing": "列表 / 聚合页",
    "video": "视频页",
    "form": "表单 / 登录页",
    "homepage": "站点首页",
    "other": "其他网页",
}
_TYPE_PRIORITY = {"article": 6, "gallery": 5, "product": 5, "video": 4, "listing": 4,
                  "form": 3, "homepage": 2, "other": 0}

KIND_LABEL = {
    "heading": "标题", "text": "段落", "image": "图片", "gallery": "图片组", "video": "视频",
    "audio": "音频", "embed": "嵌入", "list": "列表", "cards": "卡片", "table": "表格",
    "form": "表单", "code": "代码", "quote": "引用", "comments": "评论", "unknown": "其他",
}

CHROME_TAGS = {"header", "nav", "footer", "aside"}
SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas", "head", "meta",
             "link", "title", "option", "source", "track", "map", "area", "base", "col",
             "param", "dialog"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
INLINE_TAGS = {"a", "span", "strong", "b", "em", "i", "u", "s", "small", "code", "br", "sub",
               "sup", "mark", "time", "label", "abbr", "cite", "q", "del", "ins", "kbd", "samp",
               "var", "wbr", "font", "tt", "big", "strike", "nobr", "bdi", "bdo", "data", "dfn"}
BLOCKISH_TAGS = {"img", "div", "section", "article", "main", "p", "ul", "ol", "li", "table",
                 "figure", "video", "iframe", "audio", "pre", "blockquote", "form", "h1", "h2",
                 "h3", "h4", "h5", "h6", "dl", "picture"}

_COMMENT_RE = re.compile(
    r"(?:^|[\s_\-])(?:comments?|comment[-_]?(?:list|box|area|section|content)|replies|reply|"
    r"discuss(?:ion)?|pinglun|评论)(?:[\s_\-]|$)", re.I)
_BREADCRUMB_RE = re.compile(r"breadcrumb|crumb|面包屑", re.I)
_AD_RE = re.compile(r"(?:^|[\s_\-])(?:advert|advertisement|ads?|banner[-_]?ad|sponsor|promo)(?:[\s_\-]|$)", re.I)
_VIDEO_HOSTS = ("youtube.com", "youtu.be", "bilibili.com", "b23.tv", "vimeo.com", "youku.com",
                "iqiyi.com", "v.qq.com", "douyin.com", "ixigua.com", "ted.com", "dailymotion.com",
                "acfun.cn", "miaopai.com", "weibo.com/tv")
_CHALLENGE_RE = re.compile(
    r"aliyun_waf|aliyun_waf_aa|acw_sc__v2|__jsl_clearance|cf-browser-verification|cf_chl_opt|"
    r"cf_app_waf|__cf_chl|cf-challenge|cf_chl_|challenge-platform|turnstile|geetest|nc_wrapper|"
    r"just a moment\.\.\.|checking your browser|enable javascript and cookies to continue|"
    r"请开启\s*JavaScript|网站防火墙|人机验证|安全验证|滑动验证|请完成.*验证", re.I)
_STRONG_CHALLENGE_RE = re.compile(
    r"aliyun_waf|aliyun_waf_aa|acw_sc__v2|__jsl_clearance|cf-browser-verification|cf_chl_opt|"
    r"cf_app_waf|__cf_chl", re.I)
_ATTACH_EXTS = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "txt", "md", "rtf",
                "zip", "rar", "7z", "tar", "gz", "bz2", "apk", "dmg", "exe", "msi", "epub",
                "mobi", "psd", "ai", "sketch", "fig", "svg", "ttf", "otf", "woff", "woff2"}
_BG_RE = re.compile(r"background(?:-image)?\s*:[^;]*url\(\s*['\"]?([^'\")]+)", re.I)
_PRICE_RE = re.compile(r"[¥￥]\s*\d|\d+(?:\.\d+)?\s*元|价格|售价|原价|促销价|到手价|price", re.I)
_BUY_RE = re.compile(r"加入购物车|立即购买|马上抢|立即抢购|领券购买|add\s*to\s*cart|buy\s*now", re.I)
_COPYRIGHT_RE = re.compile(r"版权所有|禁止转载|禁止商用|禁止保存|未经授权|版权归|all rights reserved|©", re.I)
_LOGIN_RE = re.compile(r"登录|登陆|注册|login|sign\s*in|sign\s*up", re.I)
_VIDEO_EMBED_RE = re.compile(r"视频|video|播放|play", re.I)
_TWO_COL_HINTS = re.compile(r"side|aside|right[-_]?col|left[-_]?col|sidebar", re.I)

_FONT = "Microsoft YaHei UI, Segoe UI, PingFang SC, Hiragino Sans GB, sans-serif"
_KIND_ACCENT = {
    "heading": "#1B1B19", "text": "#B8B6AF", "image": "#7E6438", "gallery": "#7E6438",
    "video": "#8E5046", "audio": "#8E5046", "embed": "#8E5046", "list": "#6F6E69",
    "cards": "#7E6438", "table": "#6F6E69", "form": "#6F6E69", "code": "#6F6E69",
    "quote": "#9C9A93", "comments": "#8E5046", "nav": "#1B1B19", "more": "#B8B6AF",
}


# ---------------- 基础小工具 ----------------

def _tag(el):
    t = getattr(el, "tag", None)
    return t.lower() if isinstance(t, str) else ""


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _nonws(s):
    return len(re.sub(r"\s+", "", s or ""))


def _clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[: max(0, n - 1)].rstrip() + "…"


def _txt(el):
    try:
        return _clean(el.text_content())
    except Exception:
        return ""


def _first_xpath(doc, expr):
    try:
        res = doc.xpath(expr)
    except Exception:
        return None
    return res[0] if res else None


def _idcls(el):
    return ((el.get("id") or "") + " " + (el.get("class") or "")).strip()


def _is_comment(el):
    return bool(_COMMENT_RE.search(_idcls(el)))


def _is_ad(el):
    return bool(_AD_RE.search(_idcls(el)))


def _has_ancestor_in(el, roots):
    node = el
    while node is not None:
        if node in roots:
            return True
        node = node.getparent()
    return False


def _in_scope(el, root, blocker_set):
    """el 是否在主体范围（root 之内，且不在页头/页脚/侧栏/评论区等 blocker 之内）。"""
    node = el
    while node is not None:
        if node in blocker_set:
            return False
        if node is root:
            return True
        node = node.getparent()
    return False


def _host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def _site_key(host):
    """站点归属：取注册域近似（处理 com.cn / org.cn 等双后缀）。"""
    host = (host or "").lower().lstrip(".")
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and parts[-1] in ("cn", "uk", "jp", "au", "hk", "tw") and parts[-2] in ("com", "net", "org", "gov", "edu", "co"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _abs_url(base, href):
    try:
        return urljoin(base, (href or "").strip())
    except Exception:
        return href or ""


def _url_ext(url):
    try:
        path = urlsplit(url).path
    except Exception:
        return ""
    seg = path.rsplit("/", 1)[-1]
    return seg.rsplit(".", 1)[-1].lower() if "." in seg else ""


def _filename(url):
    try:
        seg = urlsplit(url).path.rsplit("/", 1)[-1]
        return unquote(seg)[:80]
    except Exception:
        return ""


def _strip_noise(doc):
    """移除注释与脚本/样式等不可见节点（保留 tail 文本）。"""
    for c in doc.xpath("//comment()"):
        p = c.getparent()
        if p is not None:
            p.remove(c)
    for el in doc.xpath("//script | //style | //noscript | //template | //svg | //canvas"):
        try:
            el.drop_tree()
        except Exception:
            p = el.getparent()
            if p is not None:
                p.remove(el)


def _nested_outermost(els):
    """去重并只保留最外层元素（祖先已入选则丢弃）。"""
    s = set(els)
    out = []
    seen = set()
    for e in els:
        if e in seen:
            continue
        seen.add(e)
        anc = e.getparent()
        covered = False
        while anc is not None:
            if anc in s:
                covered = True
                break
            anc = anc.getparent()
        if not covered:
            out.append(e)
    return out


# ---------------- 挑战页识别 ----------------

def detect_challenge(html):
    """识别 WAF / 人机验证挑战页：命中特征词且页面可见文字极少 → 返回命中词，否则返回 ''。
    强特征（阿里云 WAF / CF 等）放宽阈值：这类挑战页常带隐藏 textarea 里的脚本片段文字。"""
    if not html:
        return ""
    head = html[:120000]
    m = _CHALLENGE_RE.search(head)
    if not m:
        return ""
    strict = bool(_STRONG_CHALLENGE_RE.search(m.group(0)))
    txt = re.sub(r"(?is)<(script|style|noscript|textarea)[^>]*>.*?</\1>", " ", head)
    txt = re.sub(r"(?s)<!--.*?-->", " ", txt)
    txt = re.sub(r"(?s)<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", "", txt)
    if len(txt) < (600 if strict else 120):
        return m.group(0)
    return ""


# ---------------- JSON-LD ----------------

def _iter_jsonld_types(data, out):
    if isinstance(data, dict):
        t = data.get("@type")
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, list):
            out.extend([x for x in t if isinstance(x, str)])
        if "@graph" in data:
            _iter_jsonld_types(data["@graph"], out)
        for key in ("mainEntity", "itemListElement"):
            if key in data and len(out) < 20:
                sub = data[key]
                if isinstance(sub, list) and sub and isinstance(sub[0], dict):
                    _iter_jsonld_types(sub[0], out)
                elif isinstance(sub, dict):
                    _iter_jsonld_types(sub, out)
    elif isinstance(data, list):
        for x in data:
            if len(out) >= 20:
                break
            _iter_jsonld_types(x, out)


# ---------------- 页面类型判定 ----------------

def _classify(feat, meta, path, jsonld_types):
    scores, why = {}, {}

    def add(key, n, reason=""):
        if n <= 0:
            return
        scores[key] = scores.get(key, 0) + n
        if reason:
            why.setdefault(key, []).append(reason)

    jl = {t.lower() for t in jsonld_types}
    og = (meta.get("og_type") or "").lower()
    chars = feat["chars"]
    img_flow = feat["img_flow"]
    cards = feat["cards_items"]
    cards_blocks = feat["cards_blocks"]

    # 文章 / 资讯
    if chars >= 300:
        add("article", 2, f"正文约 {chars} 字")
    if chars >= 800:
        add("article", 1)
    if feat["p_count"] >= 3:
        add("article", 1, f"含 {feat['p_count']} 个段落块")
    if feat["article_tag"]:
        add("article", 2, "存在 <article> 语义标签")
    if jl & {"article", "newsarticle", "blogposting", "scholarlyarticle", "report", "techarticle"}:
        add("article", 3, "结构化数据标注为文章（Article）")
    if og == "article":
        add("article", 2, "og:type = article")
    if feat["img_main"] <= 4 and chars >= 300:
        add("article", 1)
    if feat["h1"] and feat["headings"] >= 2:
        add("article", 1)

    # 图片 / 作品展示
    if img_flow >= 6:
        add("gallery", 3, f"主体区含 {img_flow} 张图片")
    if img_flow >= 10:
        add("gallery", 2)
    if img_flow >= 6 and chars < 1500:
        add("gallery", 2, f"正文文字较少（约 {chars} 字）" if chars else "正文几乎没有文字")
    if img_flow >= 4 and chars < 300:
        add("gallery", 2)
    if jl & {"imagegallery", "photograph"}:
        add("gallery", 3, "结构化数据标注为图集（ImageGallery）")
    if feat["video"] > 0 and img_flow >= 3:
        add("gallery", 1)
    if feat["p_count"] <= 2 and img_flow >= 4:
        add("gallery", 1)

    # 商品
    if "product" in jl or "productmodel" in jl:
        add("product", 4, "结构化数据标注为商品（Product）")
    if og == "product":
        add("product", 2, "og:type = product")
    if feat["price_markers"] >= 1:
        add("product", 2, "页面含价格 / 购买文案")
    if feat["buy_markers"] >= 1:
        add("product", 2, "页面含「加入购物车 / 立即购买」等购买入口")
    if feat["img_main"] >= 1 and chars < 2500:
        add("product", 1)

    # 列表 / 聚合
    if cards_blocks >= 1 and cards >= 8:
        add("listing", 3, f"识别到卡片 / 列表集合（{cards} 项）")
    elif cards_blocks >= 1 and cards >= 5:
        add("listing", 2, f"识别到卡片 / 列表集合（{cards} 项）")
    if feat["article_tag_count"] >= 5:
        add("listing", 3, f"同页出现 {feat['article_tag_count']} 个 <article>")
    if feat["links_total"] >= 60 and chars < 1200 and feat["img_main"] >= 4:
        add("listing", 1)
    if feat["h1"] and cards >= 10:
        add("listing", 1)

    # 表单 / 登录
    if feat["forms"] >= 1 and feat["fields"] >= 2 and chars < 400:
        add("form", 3, f"页面以表单为主（{feat['fields']} 个字段）")
    if feat["has_password"]:
        add("form", 2, "包含密码输入框")
    if feat["search_field"] and chars < 200 and feat["img_main"] == 0:
        add("form", 1)
    if _LOGIN_RE.search((meta.get("title") or "") + " " + path):
        add("form", 2, "标题 / 路径为登录或注册")

    # 视频
    if feat["video"] > 0:
        add("video", 2, f"含 {feat['video']} 个视频")
    if "videoobject" in jl:
        add("video", 3, "结构化数据标注为视频（VideoObject）")
    if feat["embed_video"] > 0:
        add("video", 2, "含视频平台嵌入播放器")
    if feat["video"] > 0 and chars < 300 and feat["img_main"] <= 4:
        add("video", 1)

    # 首页
    if path in ("", "/", "/index.html", "/index.htm", "/home"):
        add("homepage", 2, "URL 为站点根路径")

    if not scores:
        return {"key": "other", "label": PAGE_TYPES["other"], "confidence": 0.4, "reasons": ["未命中明确的页面类型特征"]}
    ranked = sorted(scores.items(), key=lambda kv: (kv[1], _TYPE_PRIORITY.get(kv[0], 0)), reverse=True)
    best, score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0
    if best != "homepage" and score < 2:
        return {"key": "other", "label": PAGE_TYPES["other"], "confidence": 0.45,
                "reasons": [f"特征较弱（{PAGE_TYPES[best]} 得分 {score}）"]}
    conf = min(0.95, 0.42 + 0.06 * score + 0.04 * (score - second))
    reasons = (why.get(best) or [])[:3]
    return {"key": best, "label": PAGE_TYPES[best], "confidence": round(conf, 2), "reasons": reasons}


# ---------------- 主体区块提取 ----------------

def _is_inline_el(el):
    if _tag(el) not in INLINE_TAGS:
        return False
    for d in el.iter():
        if d is el:
            continue
        if _tag(d) in BLOCKISH_TAGS:
            return False
    return True


def _cards_dom(el):
    """判断容器是否是一组重复卡片（≥5 个同构子项，多数带链接/图片，平均文字短）→ 返回子项列表。"""
    kids = [c for c in el if isinstance(c.tag, str) and _tag(c) not in SKIP_TAGS and _tag(c) not in CHROME_TAGS]
    if len(kids) < 5:
        return None
    cnt = Counter(_tag(c) for c in kids)
    tag0, n0 = cnt.most_common(1)[0]
    if n0 < 5 or n0 < 0.7 * len(kids):
        return None
    dom = [c for c in kids if _tag(c) == tag0]
    with_target = 0
    with_img = 0
    total_chars = 0
    for c in dom:
        t = _tag(c)
        has_a = t == "a" or bool(c.xpath(".//a[@href]"))
        has_img = bool(c.xpath(".//img")) or any(_BG_RE.search(d.get("style") or "") for d in c.iter() if isinstance(d.tag, str))
        if has_a or has_img:
            with_target += 1
        if has_img:
            with_img += 1
        total_chars += _nonws(_txt(c))
    if with_target < 0.75 * len(dom):
        return None
    avg = total_chars / max(1, len(dom))
    if avg > 160:
        return None
    if with_img < 0.5 * len(dom) and not (len(dom) >= 8 and avg >= 12):
        return None
    return dom


def _item_title(c):
    for h in c.xpath(".//h1 | .//h2 | .//h3 | .//h4 | .//h5 | .//h6"):
        t = _clean(_txt(h))
        if t:
            return _clip(t, 24)
    links = c.xpath("./a[@href] | .//a[@href]")
    if links:
        t = _clean(_txt(links[0]))
        if t:
            return _clip(t, 24)
    t = _clean(c.text_content())
    if t:
        return _clip(t, 24)
    img = c.xpath(".//img")
    if img:
        return _clip(img[0].get("alt") or _filename(img[0].get("src") or "") or "", 24)
    return ""


def _extract_blocks(doc, content_root, blocker_set, img_meta, base_url=""):
    """按文档顺序遍历主体容器，把内容折叠为有序区块（标题 / 段落 / 图片 / 图片组 / 视频 / 列表 / 卡片 / 表格 / 表单 / 代码 / 引用）。"""
    blocks = []
    state = {"truncated": False}

    def add(region, kind, preview, chars=0, count=1, meta=None):
        if region == "main" and len(blocks) >= MAX_BLOCKS:
            state["truncated"] = True
            return None
        b = {"id": f"b{len(blocks) + 1:02d}", "order": len(blocks) + 1, "region": region,
             "kind": kind, "kind_label": KIND_LABEL.get(kind, kind),
             "label": KIND_LABEL.get(kind, kind), "preview": _clip(preview or "", 90),
             "chars": int(chars), "count": int(count)}
        if meta:
            b["meta"] = meta
        blocks.append(b)
        return b

    def add_image(el):
        m = img_meta.get(id(el))
        if not m or m.get("data_uri"):
            return
        add("main", "image", m.get("alt") or _filename(m.get("src") or "") or "图片", 0, 1,
            {"src": m.get("src") or "", "alt": m.get("alt") or "", "lazy": bool(m.get("lazy"))})

    def add_images_in(el):
        imgs = [m for m in el.xpath(".//img") if img_meta.get(id(m)) and not img_meta[id(m)].get("data_uri")]
        if not imgs:
            return
        if len(imgs) >= 2:
            titles = []
            for im in imgs[:3]:
                mm = img_meta[id(im)]
                titles.append(mm.get("alt") or _filename(mm.get("src") or "") or "图片")
            add("main", "gallery", f"{len(imgs)} 张图片：" + "、".join(titles), 0, len(imgs),
                {"images": len(imgs)})
        else:
            add_image(imgs[0])

    def walk(el, region="main", depth=0):
        if depth > 18:
            return
        if not isinstance(el.tag, str):
            return
        tag = _tag(el)
        if tag in SKIP_TAGS or tag in CHROME_TAGS or tag == "hr":
            return
        if el in blocker_set:
            return
        if "display:none" in (el.get("style") or "").replace(" ", "").lower():
            return
        if _is_comment(el) or _is_ad(el):
            return
        if tag == "img":
            add_image(el)
            return
        if tag in ("video", "audio"):
            src = el.get("src") or (el.xpath(".//source/@src") or [""])[0]
            post = el.get("poster") or ""
            add(region, tag, _filename(src) or ("视频" if tag == "video" else "音频"), 0, 1,
                {"src": _abs_url("", src) if src else "", "poster": post})
            return
        if tag == "iframe":
            src = el.get("src") or el.get("data-src") or ""
            host = _host(_abs_url(base_url, src)) if src else ""
            is_video = bool(src) and any(h in src.lower() for h in _VIDEO_HOSTS)
            add(region, "video" if is_video else "embed",
                (src or "嵌入框架")[:90], 0, 1, {"src": src[:300], "host": host})
            return
        if tag in HEADING_TAGS:
            t = _txt(el)
            if _nonws(t) >= 1:
                add(region, "heading", t, _nonws(t), 1, {"level": int(tag[1])})
            return
        if tag == "p":
            t = _txt(el)
            imgs = el.xpath(".//img")
            if _nonws(t) >= 2:
                add(region, "text", t, _nonws(t), 1)
            for im in imgs:
                add_image(im)
            return
        if tag in ("ul", "ol"):
            dom = _cards_dom(el)
            if dom:
                add(region, "cards", "卡片 / 列表集合：" + "、".join(x for x in (_item_title(c) for c in dom[:3]) if x),
                    sum(_nonws(_txt(c)) for c in dom), len(dom),
                    {"links": len(el.xpath(".//a[@href]")), "images": len(el.xpath(".//img"))})
                return
            lis = [c for c in el if _tag(c) == "li"]
            t = _txt(el)
            if lis:
                first = "、".join(x for x in (_clip(_txt(li), 16) for li in lis[:2]) if x)
                add(region, "list", f"{len(lis)} 项：{first}" if first else f"{len(lis)} 项", _nonws(t), len(lis),
                    {"items": len(lis)})
            elif _nonws(t) >= 2:
                add(region, "text", t, _nonws(t), 1)
            return
        if tag == "table":
            rows = el.xpath(".//tr")
            cols = max((len(tr.xpath("./th | ./td")) for tr in rows), default=0)
            t = _txt(el)
            head = _clip(t, 40)
            add(region, "table", f"{len(rows)} 行 × {cols} 列{f'：{head}' if head else ''}", _nonws(t), len(rows),
                {"rows": len(rows), "cols": cols})
            return
        if tag == "pre":
            t = _txt(el)
            if _nonws(t) >= 1:
                add(region, "code", t, _nonws(t), 1)
            return
        if tag == "blockquote":
            t = _txt(el)
            if _nonws(t) >= 2:
                add(region, "quote", t, _nonws(t), 1)
            return
        if tag == "form":
            fields = len(el.xpath(".//input[not(@type) or @type != 'hidden'] | .//select | .//textarea"))
            if fields == 0:
                return
            hint = ""
            for h in el.xpath(".//h1 | .//h2 | .//h3 | .//legend | .//label"):
                hint = _txt(h)
                if hint:
                    break
            add(region, "form", f"表单（{fields} 个字段）" + (f"：{_clip(hint, 24)}" if hint else ""), 0, fields,
                {"fields": fields})
            return
        if tag == "figure":
            imgs = el.xpath(".//img")
            cap = ""
            for fc in el.xpath(".//figcaption"):
                cap = _txt(fc)
                if cap:
                    break
            if imgs:
                if len(imgs) >= 2:
                    add_images_in(el)
                else:
                    add_image(imgs[0])
                if _nonws(cap) >= 2:
                    add(region, "text", cap, _nonws(cap), 1)
            elif _nonws(_txt(el)) >= 2:
                add(region, "text", _txt(el), _nonws(_txt(el)), 1)
            return
        if tag == "a" and not _is_inline_el(el):
            # 卡片式链接：<a> 里包着标题 / 图片 / 段落
            dom = _cards_dom(el)
            if dom:
                add(region, "cards", "卡片 / 列表集合：" + "、".join(x for x in (_item_title(c) for c in dom[:3]) if x),
                    0, len(dom), {"links": 1, "images": len(el.xpath(".//img"))})
                return

        # 通用容器
        dom = _cards_dom(el)
        if dom:
            links = len(el.xpath(".//a[@href]"))
            imgs = len(el.xpath(".//img"))
            add(region, "cards", "卡片 / 列表集合：" + "、".join(x for x in (_item_title(c) for c in dom[:3]) if x),
                sum(_nonws(_txt(c)) for c in dom), len(dom), {"links": links, "images": imgs})
            return
        kids = [c for c in el if isinstance(c.tag, str)]
        total_text = _nonws(_txt(el))
        imgs_under = [m for m in el.xpath(".//img") if img_meta.get(id(m)) and not img_meta[id(m)].get("data_uri")]
        if len(imgs_under) >= 2 and total_text < 80 and not el.xpath(".//video | .//audio | .//iframe"):
            add_images_in(el)
            return
        has_block_child = any((not _is_inline_el(c)) and _tag(c) not in SKIP_TAGS and _tag(c) not in CHROME_TAGS for c in kids)
        if not has_block_child:
            if _nonws(_txt(el)) >= 2:
                add(region, "text", _txt(el), _nonws(_txt(el)), 1)
            for im in el.xpath(".//img"):
                add_image(im)
            return
        buf = []

        def flush():
            if not buf:
                return
            t = _clean(" ".join(x for x in buf if x))
            del buf[:]
            if _nonws(t) >= 8:
                add(region, "text", t, _nonws(t), 1)

        if el.text and el.text.strip():
            buf.append(el.text)
        for c in kids:
            ctag = _tag(c)
            if ctag in SKIP_TAGS or ctag in CHROME_TAGS:
                if c.tail and c.tail.strip():
                    buf.append(c.tail)
                continue
            if _is_inline_el(c):
                if ctag == "img":
                    flush()
                    add_image(c)
                elif c.xpath(".//img"):
                    flush()
                    walk(c, region, depth + 1)
                else:
                    t = _txt(c)
                    if t:
                        buf.append(" " + t + " ")
            else:
                flush()
                walk(c, region, depth + 1)
            if c.tail and c.tail.strip():
                buf.append(" " + c.tail + " ")
        flush()

    walk(content_root, "main", 0)
    return blocks, state["truncated"]


# ---------------- HTML 结构分析（纯函数） ----------------

def analyze_html(html, final_url):
    """解析一个 HTML 页面并输出结构分析结果（不含 sniff_id / duplicate 等抓取元信息）。"""
    if lhtml is None:
        raise ApiError("extractor_missing", "缺少 HTML 解析依赖 lxml：请先执行 pip install -r app/requirements.txt", 500)
    t0 = time.monotonic()
    if not isinstance(html, str) or not html.strip():
        raise ApiError("extract_failed", "页面内容为空，无法分析结构", 422)
    try:
        try:
            doc = lhtml.fromstring(html)
        except ValueError:
            doc = lhtml.fromstring(html.encode("utf-8", "ignore"))
    except Exception:
        raise ApiError("extract_failed", "页面 HTML 无法解析（格式异常）", 422)
    if doc is None:
        raise ApiError("extract_failed", "页面 HTML 无法解析（格式异常）", 422)
    node_count = len(doc.xpath("//*"))
    base_host = _host(final_url)
    base_site = _site_key(base_host)
    path = urlsplit(final_url).path or "/"

    # ---- 1) 清理噪音前的统计 ----
    scripts = doc.xpath("//script")
    script_total = len(scripts)
    script_external = sum(1 for s in scripts if s.get("src"))
    inline_bytes = sum(len((s.text or "").encode("utf-8")) for s in scripts if not s.get("src"))
    jsonld_types = []
    for s in scripts:
        if "ld+json" in (s.get("type") or "").lower():
            raw = (s.text or "").strip()
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except Exception:
                continue
            _iter_jsonld_types(data, jsonld_types)
    jsonld_types = list(dict.fromkeys(jsonld_types))[:12]

    try:
        title = _clean(str(doc.xpath("string(//title)") or ""))[:200]
    except Exception:
        title = ""
    meta = {
        "title": title,
        "description": "",
        "keywords": "",
        "og_type": "",
        "site_name": "",
        "author": "",
        "lang": _clean(doc.get("lang") or "")[:20],
        "canonical": "",
    }

    def mval(name):
        for expr in (f"//meta[@name='{name}']/@content", f"//meta[@property='{name}']/@content",
                     f"//meta[@name='{name}' i]/@content"):
            try:
                r = doc.xpath(expr)
            except Exception:
                r = []
            if r and _clean(str(r[0])):
                return _clean(str(r[0]))
        return ""

    meta["description"] = _clip(mval("description") or mval("og:description"), 240)
    meta["keywords"] = _clip(mval("keywords"), 160)
    meta["og_type"] = mval("og:type")[:40]
    meta["site_name"] = _clip(mval("og:site_name") or mval("application-name"), 80)
    meta["author"] = _clip(mval("author") or mval("article:author"), 60)
    canon = doc.xpath("//link[@rel='canonical']/@href")
    meta["canonical"] = str(canon[0])[:300] if canon else ""
    og_title = mval("og:title")
    if og_title and not title:
        title = _clean(og_title)[:200]
        meta["title"] = title

    # ---- 2) 移除不可见噪音 ----
    _strip_noise(doc)

    # ---- 3) 区域识别 ----
    body_el = _first_xpath(doc, "//body")
    if body_el is None:
        body_el = doc
    header_el = _first_xpath(doc, "(//header | //*[@role='banner'])[1]")
    footer_el = _first_xpath(doc, "(//footer | //*[@role='contentinfo'])[1]")
    semantic_header = header_el is not None
    semantic_footer = footer_el is not None
    nav_els = _nested_outermost([e for e in doc.xpath("//nav | //*[@role='navigation']")
                                 if not (footer_el is not None and _has_ancestor_in(e, {footer_el}))])
    aside_els = _nested_outermost(doc.xpath("//aside | //*[@role='complementary']"))
    main_tag = _first_xpath(doc, "(//main | //*[@role='main'])[1]")
    article_els = doc.xpath("//article")
    article_el = article_els[0] if article_els else None
    content_root = main_tag if main_tag is not None else (article_el if article_el is not None else body_el)

    def _chrome_fallback(names):
        """非语义化页面：用常见 id / class（如 #header / .site-footer）补出页头 / 页脚，且必须与主体范围不相交。"""
        for el in doc.iter():
            if not isinstance(el.tag, str):
                continue
            if not (set(_idcls(el).lower().split()) & names):
                continue
            if el is body_el or el is content_root or not el.xpath(".//a[@href]"):
                continue
            if content_root is not body_el:
                node = content_root
                contains = False
                while node is not None:
                    if node is el:
                        contains = True
                        break
                    node = node.getparent()
                if contains:
                    continue
                node = el.getparent()
                inside = False
                while node is not None:
                    if node is content_root:
                        inside = True
                        break
                    node = node.getparent()
                if inside:
                    continue
            return el
        return None

    if header_el is None:
        header_el = _chrome_fallback({"header", "masthead", "topbar", "site-header", "page-header"})
    if footer_el is None:
        footer_el = _chrome_fallback({"footer", "site-footer", "page-footer"})

    comment_els = _nested_outermost([e for e in doc.iter() if isinstance(e.tag, str) and _is_comment(e)])
    # 排除位于页脚 / 侧栏中的“评论”装饰节点
    chrome_roots = _nested_outermost([e for e in ([header_el] if header_el is not None else [])
                                      + ([footer_el] if footer_el is not None else [])
                                      + nav_els + aside_els])

    def _inside_any(el, roots, root_set):
        node = el
        while node is not None:
            if node in root_set:
                return True
            node = node.getparent()
        return False

    chrome_set = set(chrome_roots)
    comment_set = set(comment_els)
    scope_blockers = set(chrome_set) | set(comment_set)

    # ---- 4) 图片清单 ----
    img_nodes = doc.xpath("//img")
    img_meta = {}
    data_uri_imgs = 0
    for im in img_nodes:
        src = (im.get("src") or "").strip()
        lazy = False
        for attr in ("data-src", "data-original", "data-lazy-src", "data-url", "data-actualsrc"):
            if not src or src.startswith("data:"):
                v = (im.get(attr) or "").strip()
                if v:
                    src = v
                    lazy = True
        if not src:
            ss = (im.get("srcset") or im.get("data-srcset") or "").strip()
            if ss:
                src = ss.split(",")[0].strip().split(" ")[0]
                lazy = True
        if src.startswith("data:"):
            data_uri_imgs += 1
            img_meta[id(im)] = {"src": "", "alt": _clean(im.get("alt")), "lazy": True, "data_uri": True}
            continue
        absu = _abs_url(final_url, src) if src else ""
        img_meta[id(im)] = {"src": absu[:500], "alt": _clean(im.get("alt"))[:120], "lazy": lazy, "data_uri": False}

    bg_urls = []
    for el in doc.xpath("//*[@style]"):
        st = el.get("style") or ""
        if "url(" in st:
            bg_urls.extend(_BG_RE.findall(st))
    bg_urls = [u for u in bg_urls if u and not u.startswith("data:")][:40]

    def img_in_main(im):
        return _in_scope(im, content_root, scope_blockers)

    # ---- 5) 主体文本量（原始文本 - 区块外文本） ----
    text_all = _nonws(_txt(content_root))
    blockers_inside = []
    for b in _nested_outermost(chrome_roots + comment_els):
        if b is content_root:
            continue
        node = b.getparent()
        inside = False
        while node is not None:
            if node is content_root:
                inside = True
                break
            node = node.getparent()
        if inside:
            blockers_inside.append(b)
    main_chars = max(0, text_all - sum(_nonws(_txt(b)) for b in blockers_inside))

    # ---- 6) 链接统计与导航结构 ----
    anchors = doc.xpath("//a[@href]")
    internal = external = skipped_links = 0
    links_main = 0
    attachments = []
    seen_att = set()
    top_nav_roots = set(nav_els)
    if header_el is not None:
        top_nav_roots.add(header_el)
    footer_roots = {footer_el} if footer_el is not None else set()
    bc_roots = set()
    for el in doc.iter():
        if not isinstance(el.tag, str):
            continue
        cls = _idcls(el)
        if cls and _BREADCRUMB_RE.search(cls):
            bc_roots.add(el)
    for a in anchors:
        href = (a.get("href") or "").strip()
        if not href or href.startswith("#") or href.lower().startswith(("javascript:", "mailto:", "tel:", "data:")):
            skipped_links += 1
            continue
        absu = _abs_url(final_url, href)
        h = _host(absu)
        if not h or absu.startswith("javascript:"):
            skipped_links += 1
            continue
        ext = _site_key(h) != base_site
        if ext:
            external += 1
        else:
            internal += 1
        if _in_scope(a, content_root, scope_blockers):
            links_main += 1
        ae = _url_ext(absu)
        if ae in _ATTACH_EXTS and not ext and absu not in seen_att:
            seen_att.add(absu)
            attachments.append({"name": _clip(unquote(urlsplit(absu).path.rsplit("/", 1)[-1]) or absu, 80),
                                "ext": ae, "href": absu[:300]})

    def _link_item(a):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("#") or href.lower().startswith(("javascript:", "mailto:", "tel:", "data:")):
            return None
        text = _txt(a) or _clean(a.get("title") or a.get("aria-label") or "")
        if not text:
            im = a.xpath(".//img")
            if im:
                text = _clean(im[0].get("alt") or "")
        text = _clip(text, 40)
        if not text:
            return None
        absu = _abs_url(final_url, href)
        h = _host(absu)
        return {"text": text, "href": absu[:300], "external": _site_key(h) != base_site}

    def _nav_items(find_roots, limit=MAX_NAV_ITEMS):
        if not find_roots:
            return []
        items, seen = [], set()
        for a in anchors:
            if not _has_ancestor_in(a, find_roots):
                continue
            it = _link_item(a)
            if not it:
                continue
            key = (it["text"], it["href"])
            if key in seen:
                continue
            seen.add(key)
            items.append(it)
            if len(items) >= limit:
                break
        return items

    top_items = _nav_items(top_nav_roots)
    footer_items = _nav_items(footer_roots, 16)
    bc_items = _nav_items(bc_roots, 8)
    nav_groups = []
    if top_items:
        nav_groups.append({"key": "top", "label": "顶部导航", "items": top_items})
    if bc_items:
        nav_groups.append({"key": "breadcrumb", "label": "面包屑", "items": bc_items})
    if footer_items:
        nav_groups.append({"key": "footer", "label": "页脚导航", "items": footer_items})
    navigation = {
        "groups": nav_groups,
        "counts": {
            "links_total": internal + external, "internal": internal, "external": external,
            "top": len(top_items), "footer": len(footer_items), "breadcrumb": len(bc_items),
            "in_content": links_main, "attachments": len(attachments), "skipped": skipped_links,
        },
    }

    # ---- 7) 区块提取 ----
    blocks, truncated = _extract_blocks(doc, content_root, scope_blockers, img_meta, final_url)
    # 评论区作为「互动区」区块追加（不在主体遍历里重复）
    extra_comment_chars = 0
    for ce in comment_els:
        if ce is content_root or any(_has_ancestor_in(ce, {c}) for c in chrome_roots):
            continue
        # 主体是 <article>/<main> 时评论区常位于其外（同页兄弟节点），同样计入互动区
        extra_comment_chars += _nonws(_txt(ce))
    if extra_comment_chars >= 5:
        blocks.append({"id": f"b{len(blocks) + 1:02d}", "order": len(blocks) + 1, "region": "extra",
                       "kind": "comments", "kind_label": KIND_LABEL["comments"], "label": KIND_LABEL["comments"],
                       "preview": f"评论区 / 互动：约 {extra_comment_chars} 字", "chars": extra_comment_chars, "count": 1})

    main_blocks = [b for b in blocks if b["region"] == "main"]
    extra_blocks = [b for b in blocks if b["region"] == "extra"]

    # ---- 8) 资料分布 ----
    in_main_imgs = [im for im in img_nodes if img_in_main(im) and not img_meta[id(im)]["data_uri"]]
    img_total = sum(1 for im in img_nodes if not img_meta[id(im)]["data_uri"])
    img_hosts = Counter(_host(img_meta[id(im)]["src"]) or "?" for im in in_main_imgs)
    samples = []
    for im in sorted(in_main_imgs, key=lambda x: 0 if not img_meta[id(x)]["lazy"] else 1)[:6]:
        mm = img_meta[id(im)]
        samples.append({"src": mm["src"], "alt": mm["alt"], "lazy": bool(mm["lazy"])})

    videos = doc.xpath("//video")
    audios = doc.xpath("//audio")
    iframes = doc.xpath("//iframe")
    iframe_hosts = Counter()
    embed_video = 0
    for f in iframes:
        s = f.get("src") or f.get("data-src") or ""
        if not s:
            continue
        h = _host(_abs_url(final_url, s))
        iframe_hosts[h or "?"] += 1
        if any(v in s.lower() for v in _VIDEO_HOSTS):
            embed_video += 1

    forms = doc.xpath("//form")
    fields = len(doc.xpath("//input[not(@type) or @type != 'hidden'] | //select | //textarea"))
    has_password = bool(doc.xpath("//input[@type='password']"))
    search_field = bool(doc.xpath(
        "//input[@type='search'] | //form[.//input[@name='q' or @name='word' or @name='wd' or @name='query' "
        "or @name='keyword' or @name='search' or @name='keywords' or @name='k']]"))

    # 价格 / 购买信号、版权声明（在清理后的可见文本中判定）
    visible_all = _txt(body_el)
    price_markers = len(_PRICE_RE.findall(visible_all[:20000])) + (1 if any(_PRICE_RE.search(_txt(b)) for b in main_blocks) else 0)
    buy_markers = len(_BUY_RE.findall(visible_all))
    copyright_hit = bool(_COPYRIGHT_RE.search(visible_all)) or bool(_COPYRIGHT_RE.search(meta["description"] or ""))

    # ---- 9) 页面类型特征与判定 ----
    cards_blocks = [b for b in main_blocks if b["kind"] == "cards"]
    cards_items = max((b["count"] for b in cards_blocks), default=0)
    heading_blocks = [b for b in main_blocks if b["kind"] == "heading"]
    h1_count = sum(1 for b in heading_blocks if (b.get("meta") or {}).get("level") == 1)
    feat = {
        "chars": main_chars, "p_count": sum(1 for b in main_blocks if b["kind"] == "text"),
        "headings": len(heading_blocks), "h1": h1_count,
        "img_total": img_total, "img_main": len(in_main_imgs),
        "img_flow": len(in_main_imgs) if cards_items < 5 else 0,
        "video": len(videos) + embed_video, "embed_video": embed_video,
        "forms": len(forms), "fields": fields, "has_password": has_password, "search_field": search_field,
        "links_total": internal + external, "links_main": links_main,
        "cards_blocks": len(cards_blocks), "cards_items": cards_items,
        "article_tag": bool(article_els),
        "article_tag_count": len(article_els),
        "price_markers": price_markers, "buy_markers": buy_markers,
    }
    page_type = _classify(feat, meta, path, jsonld_types)

    # ---- 10) 布局 ----
    def _stats(roots):
        roots = [r for r in roots if r is not None]
        if not roots:
            return {"links": 0, "images": 0, "chars": 0}
        return {"links": sum(len(r.xpath(".//a[@href]")) for r in roots),
                "images": sum(len(r.xpath(".//img")) for r in roots),
                "chars": sum(_nonws(_txt(r)) for r in roots)}

    header_stats = _stats([header_el] if header_el is not None else [])
    header_stats["nav_items"] = len(top_items)
    aside_stats = _stats(aside_els)
    footer_stats = _stats([footer_el] if footer_el is not None else [])

    regions = []
    header_present = header_el is not None or bool(nav_els)
    if header_present:
        s = f"页头：链接 {header_stats['links']} 个"
        if header_stats["nav_items"]:
            s += f"（顶部导航 {header_stats['nav_items']} 项）"
        if header_stats["images"]:
            s += f" · 图片 {header_stats['images']} 张"
        regions.append({"key": "header", "label": "页头", "present": True, "summary": s, "stats": header_stats})
    regions.append({"key": "main", "label": "主体内容", "present": True,
                    "summary": f"主体内容：{len(main_blocks)} 个区块（约 {main_chars} 字、{len(in_main_imgs)} 张图片）",
                    "stats": {"blocks": len(main_blocks), "chars": main_chars, "images": len(in_main_imgs)}})
    if extra_blocks:
        regions.append({"key": "extra", "label": "互动区", "present": True,
                        "summary": f"互动 / 评论区：约 {extra_comment_chars} 字", "stats": {"chars": extra_comment_chars}})
    if aside_els:
        regions.append({"key": "aside", "label": "侧栏", "present": True,
                        "summary": f"侧栏：链接 {aside_stats['links']} 个 · 图片 {aside_stats['images']} 张 · 约 {aside_stats['chars']} 字",
                        "stats": aside_stats})
    if footer_el is not None:
        regions.append({"key": "footer", "label": "页脚", "present": True,
                        "summary": f"页脚：链接 {footer_stats['links']} 个 · 约 {footer_stats['chars']} 字",
                        "stats": footer_stats})

    two_col = bool(aside_els)
    layout = {
        "kind": "two_column" if two_col else "single_column",
        "label": "两栏布局（主体 + 侧栏）" if two_col else "单栏布局（页头 → 主体 → 页脚）",
        "has_header": header_el is not None, "has_nav": bool(nav_els or top_items),
        "has_main_tag": main_tag is not None, "has_article_tag": bool(article_els),
        "has_aside": bool(aside_els), "has_footer": footer_el is not None,
        "semantic": bool(semantic_header or semantic_footer or nav_els or main_tag is not None or article_els or aside_els),
        "sidebars": len(aside_els), "regions": regions,
    }

    # ---- 11) 资料分布汇总 ----
    kind_counts = Counter(b["kind"] for b in main_blocks)
    text_blocks = [b for b in main_blocks if b["kind"] in ("text", "heading", "list", "quote", "code")]
    media_blocks = [b for b in main_blocks if b["kind"] in ("video", "audio", "embed")]
    img_blocks_n = kind_counts.get("image", 0) + kind_counts.get("gallery", 0)
    other_blocks = max(0, len(main_blocks) - len(text_blocks) - img_blocks_n - len(media_blocks))
    materials = {
        "text": {
            "chars": main_chars,
            "paragraphs": kind_counts.get("text", 0),
            "headings": len(heading_blocks),
            "lists": kind_counts.get("list", 0),
            "tables": kind_counts.get("table", 0),
            "quotes": kind_counts.get("quote", 0),
            "code_blocks": kind_counts.get("code", 0),
            "forms": kind_counts.get("form", 0),
            "reading_minutes": round(main_chars / 400.0, 1),
        },
        "images": {
            "total": img_total,
            "in_main": len(in_main_imgs),
            "with_alt": sum(1 for im in img_nodes if img_meta[id(im)]["alt"] and not img_meta[id(im)]["data_uri"]),
            "lazy": sum(1 for im in img_nodes if img_meta[id(im)]["lazy"] and not img_meta[id(im)]["data_uri"]),
            "data_uri": data_uri_imgs,
            "backgrounds": len(bg_urls),
            "hosts": [{"host": h, "count": c} for h, c in img_hosts.most_common(5)],
            "samples": samples,
        },
        "media": {
            "video": len(videos), "audio": len(audios), "iframes": len(iframes),
            "video_embeds": embed_video,
            "iframe_hosts": [{"host": h, "count": c} for h, c in iframe_hosts.most_common(5)],
        },
        "links": {
            "total": internal + external, "internal": internal, "external": external,
            "in_main": links_main,
            "attachment_count": len(attachments), "attachments": attachments[:8],
        },
        "forms": {"count": len(forms), "fields": fields, "has_password": has_password, "has_search": search_field},
        "scripts": {"count": script_total, "external": script_external, "inline_bytes": inline_bytes,
                    "json_ld": jsonld_types},
        "mix": {"text_blocks": len(text_blocks), "image_blocks": img_blocks_n,
                "media_blocks": len(media_blocks), "other_blocks": other_blocks},
    }

    # ---- 12) 采集建议 / 采集范围 / 提示 ----
    h23 = []
    for h in content_root.xpath(".//h2 | .//h3"):
        if _in_scope(h, content_root, scope_blockers):
            t = _txt(h)
            if _nonws(t) >= 2 and t not in h23:
                h23.append(_clip(t, 40))
        if len(h23) >= 12:
            break
    localize_ok = len(in_main_imgs) > 0
    split_ok = len(h23) >= 2
    suggested = {
        "localize_images": localize_ok,
        "split_sections": split_ok,
        "images_to_localize": min(len(in_main_imgs), wc.MAX_IMAGES),
        "estimated_chars": main_chars,
        "sections": h23[:10],
        "sections_count": len(h23),
    }
    scope = [
        {"key": "text", "label": "正文文字", "available": main_chars >= 1, "default": True,
         "detail": f"约 {main_chars} 字（{kind_counts.get('text', 0)} 段）"},
        {"key": "images", "label": "正文图片本地化", "available": localize_ok, "default": localize_ok,
         "detail": (f"正文图片 {len(in_main_imgs)} 张，最多本地化 {min(len(in_main_imgs), wc.MAX_IMAGES)} 张（单页上限 {wc.MAX_IMAGES} 张）"
                    if localize_ok else "未识别到正文图片")},
        {"key": "sections", "label": "按 ## 章节拆为元素", "available": len(h23) >= 1, "default": split_ok,
         "detail": (f"识别到 {len(h23)} 个小标题（H2 / H3）" if h23 else "未识别到二级 / 三级标题")},
    ]
    warnings = []
    if main_chars < 120 and script_total >= 3:
        warnings.append({"code": "dynamic_shell", "level": "warn",
                         "message": "页面可见文字很少且脚本较多，可能是脚本动态渲染页；静态采集可能只拿到少量内容，建议浏览器打开后核对。"})
    if len(in_main_imgs) > wc.MAX_IMAGES:
        warnings.append({"code": "image_heavy", "level": "warn",
                         "message": f"正文以图片为主（{len(in_main_imgs)} 张 / 文字约 {main_chars} 字）：文字抽取可能偏少，图片最多本地化 {wc.MAX_IMAGES} 张，其余保留原链接。"})
    elif len(in_main_imgs) >= 5 and main_chars < 300:
        warnings.append({"code": "image_heavy", "level": "info",
                         "message": f"图片占比较高（正文 {len(in_main_imgs)} 张 / 文字约 {main_chars} 字），采集结果可能以图片为主。"})
    if copyright_hit:
        warnings.append({"code": "copyright_notice", "level": "info",
                         "message": "页面含版权 / 转载声明，请确认采集范围与使用方式，仅作个人学习与资料留存。"})
    if has_password or (len(forms) >= 1 and search_field is False and fields >= 2 and main_chars < 200):
        warnings.append({"code": "login_wall", "level": "warn",
                         "message": "页面疑似包含登录 / 表单入口；嗅探与采集不会登录或绕过验证，登录后的内容可能拿不到。"})
    if not layout["semantic"]:
        warnings.append({"code": "no_semantic", "level": "info",
                         "message": "页面缺少 <header>/<main>/<article>/<nav>/<footer> 等语义标签，区块与导航为启发式推断，结果仅供参考。"})

    capture = {"suggested": suggested, "scope": scope, "warnings": warnings,
               "headings": [{"level": (b.get("meta") or {}).get("level"), "text": _clip(b["preview"], 50)}
                            for b in heading_blocks[:12]],
               "sections": h23[:10]}

    parse_ms = int((time.monotonic() - t0) * 1000)
    result = {
        "title": title or (_clip(h23[0], 80) if h23 else "") or (_host(final_url) or "未命名页面"),
        "meta": meta,
        "page_type": page_type,
        "layout": layout,
        "navigation": navigation,
        "blocks": blocks,
        "blocks_truncated": bool(truncated),
        "materials": materials,
        "capture": capture,
        "parse": {"parser": f"lxml {getattr(etree, '__version__', '?')}", "nodes": node_count,
                  "html_bytes": len(html.encode("utf-8", "ignore")), "elapsed_ms": parse_ms},
    }
    result["preview"] = build_preview(result)
    # ---- 13) 模块化结构清单（v0.8.0 · M6.6）：可逐项勾选的资料模块 + 默认采用/排除 + 自动命名 ----
    try:
        pm = page_modules.collect(html, final_url)
        result["modules"] = pm.public()
    except ApiError:
        raise
    except Exception:
        result["modules"] = {"schema": page_modules.MODULES_SCHEMA, "structure_key": "", "site": _site_key(base_host),
                             "site_name": "", "site_label": base_host, "total": 0, "kept": 0, "excluded": 0,
                             "max_modules": page_modules.MAX_MODULES, "items": [], "groups": [],
                             "suggested_name": f"{(base_host or '网页')}-页面内容提取"}
    return result


# ---------------- 结构预览（SVG 线框图） ----------------

def _tw(s, size):
    return sum(size if ord(ch) > 0x2E80 else size * 0.56 for ch in s)


def _fit(s, max_w, size):
    s = _clean(s or "")
    if max_w <= 0:
        return ""
    if _tw(s, size) <= max_w:
        return s
    out = ""
    for ch in s:
        if _tw(out + ch + "…", size) > max_w:
            break
        out += ch
    return (out.rstrip() + "…") if out else "…"


def _xe(s):
    return _xml_escape(str(s if s is not None else ""), {'"': "&quot;"})


def _preview_groups(result):
    layout = result.get("layout") or {}
    nav = result.get("navigation") or {}
    blocks = result.get("blocks") or []
    regions = {r["key"]: r for r in (layout.get("regions") or [])}
    groups = []

    if "header" in regions:
        rows = []
        top = next((g for g in (nav.get("groups") or []) if g.get("key") == "top"), None)
        if top and top.get("items"):
            names = "、".join(i["text"] for i in top["items"][:4])
            more = "…" if len(top["items"]) > 4 else ""
            rows.append({"kind": "nav", "k": "导航", "text": f"顶部导航 {len(top['items'])} 项：{names}{more}"})
        st = regions["header"].get("stats") or {}
        if st.get("links") or st.get("images"):
            rows.append({"kind": "text", "k": "页头", "text": f"链接 {st.get('links', 0)} · 图片 {st.get('images', 0)} · 约 {st.get('chars', 0)} 字"})
        if not rows:
            rows.append({"kind": "text", "k": "页头", "text": "页头区域"})
        groups.append({"key": "header", "label": "① 页头", "rows": rows})

    main_blocks = [b for b in blocks if b.get("region") == "main"]
    rows = []
    for b in main_blocks[:PREVIEW_MAIN_ROWS]:
        rows.append({"kind": b.get("kind") or "unknown", "k": b.get("kind_label") or "", "text": b.get("preview") or "—"})
    if len(main_blocks) > PREVIEW_MAIN_ROWS:
        rows.append({"kind": "more", "k": "…", "text": f"另有 {len(main_blocks) - PREVIEW_MAIN_ROWS} 块未画出（共 {len(main_blocks)} 块）"})
    if not rows:
        rows.append({"kind": "text", "k": "—", "text": "未解析到明确的主体区块"})
    label = f"② 主体内容 · {len(main_blocks)} 块" if main_blocks else "② 主体内容"
    groups.append({"key": "main", "label": label, "rows": rows})

    extra_blocks = [b for b in blocks if b.get("region") == "extra"]
    if extra_blocks:
        rows = [{"kind": b.get("kind") or "comments", "k": b.get("kind_label") or "评论", "text": b.get("preview") or ""}
                for b in extra_blocks[:3]]
        groups.append({"key": "extra", "label": "③ 互动区", "rows": rows})

    if "aside" in regions:
        st = regions["aside"].get("stats") or {}
        rows = [{"kind": "text", "k": "侧栏", "text": f"链接 {st.get('links', 0)} · 图片 {st.get('images', 0)} · 约 {st.get('chars', 0)} 字"}]
        groups.append({"key": "aside", "label": "侧栏", "rows": rows})

    if "footer" in regions:
        st = regions["footer"].get("stats") or {}
        rows = [{"kind": "text", "k": "页脚", "text": f"链接 {st.get('links', 0)} 个 · 约 {st.get('chars', 0)} 字"}]
        groups.append({"key": "footer", "label": "页脚", "rows": rows})
    return groups


def build_preview(result):
    """把嗅探结果渲染为结构预览数据：{schema,width,height,svg,groups,truncated}。"""
    groups = _preview_groups(result)
    type_label = ((result.get("page_type") or {}).get("label") or "网页")
    host = result.get("url_host") or _host(result.get("final_url") or result.get("url") or "")
    title = result.get("title") or ""
    parts = []

    def render_group(g, x, y, w):
        rows = g["rows"]
        n = len(rows)
        gh = n * 34 + 32
        out = [f'<rect x="{x}" y="{y}" width="{w}" height="{gh}" rx="12" fill="#F7F7F5" stroke="#E4E3DF" stroke-width="0.5"/>',
               f'<text x="{x + 12}" y="{y + 18}" font-size="12" font-weight="500" fill="#6F6E69">{_xe(g["label"])}</text>']
        rx = x + 10
        rw = w - 20
        for i, r in enumerate(rows):
            ry = y + 28 + i * 34
            accent = _KIND_ACCENT.get(r["kind"], "#C9C7C0")
            out.append(f'<rect x="{rx}" y="{ry}" width="{rw}" height="28" rx="7" fill="#FFFFFF" stroke="#E9E7E2" stroke-width="0.5"/>')
            out.append(f'<rect x="{rx}" y="{ry + 4}" width="3" height="20" rx="1.5" fill="{accent}"/>')
            out.append(f'<text x="{rx + 12}" y="{ry + 18}" font-size="11" fill="#8A8880">{_xe(_fit(r["k"], 44, 11))}</text>')
            weight = "500" if r["kind"] == "heading" else "400"
            out.append(f'<text x="{rx + 60}" y="{ry + 18}" font-size="12" font-weight="{weight}" fill="#1B1B19">'
                       f'{_xe(_fit(r["text"], rw - 70, 12))}</text>')
        return gh, "".join(out)

    head_txt = f"结构预览 · {type_label} ｜ {title}"
    parts.append(f'<text x="40" y="26" font-size="13" font-weight="500" fill="#1B1B19">{_xe(_fit(head_txt, 440, 13))}</text>')
    parts.append(f'<text x="640" y="26" font-size="11" fill="#8A8880" text-anchor="end">{_xe(_fit(host, 160, 11))}</text>')

    by_key = {g["key"]: g for g in groups}
    cur = 42
    if "header" in by_key:
        gh, svg = render_group(by_key["header"], 40, cur, 600)
        parts.append(svg)
        cur += gh + 10
    aside = by_key.get("aside")
    left = [by_key[k] for k in ("main", "extra") if k in by_key]
    if aside:
        yL = yR = cur
        for g in left:
            gh, svg = render_group(g, 40, yL, 392)
            parts.append(svg)
            yL += gh + 10
        gh, svg = render_group(aside, 444, yR, 196)
        parts.append(svg)
        yR += gh + 10
        cur = max(yL, yR)
    else:
        for g in left:
            gh, svg = render_group(g, 40, cur, 600)
            parts.append(svg)
            cur += gh + 10
    if "footer" in by_key:
        gh, svg = render_group(by_key["footer"], 40, cur, 600)
        parts.append(svg)
        cur += gh + 10
    height = cur - 10 + 20
    main_total = sum(1 for b in (result.get("blocks") or []) if b.get("region") == "main")
    desc = f"{type_label} 页面结构示意：{len(groups)} 个分组、{main_total} 个主体区块"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PREVIEW_WIDTH} {height}" width="100%" '
           f'role="img" aria-label="页面结构预览图" font-family="{_FONT}">'
           f'<title>页面结构预览图 · {_xe(title)}</title><desc>{_xe(desc)}</desc>'
           + "".join(parts) + "</svg>")
    return {
        "schema": PREVIEW_SCHEMA,
        "width": PREVIEW_WIDTH,
        "height": height,
        "svg": svg,
        "groups": groups,
        "truncated": bool(result.get("blocks_truncated")) or main_total > PREVIEW_MAIN_ROWS,
    }


# ---------------- 嗅探编排：出站校验 → 抓取 → 解析 → 落盘 → 日志 ----------------

def _sniff_root(core):
    return os.path.join(core.root, SNIFF_DIR_NAME)


def _write_json(path, data):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def sniff_url(core, cfg, url, library_id=None):
    """对网址做结构嗅探：只读抓取，不写入知识库；返回完整嗅探结果（含 preview.svg）。"""
    allow_private = bool(getattr(cfg, "allow_private_fetch", False))
    norm = wc.normalize_url(url)
    host = _host(norm)

    # ① 出站策略（与网页采集一致：敏感库禁止、总开关关闭禁止；拦截时未访问目标）
    with core.lock:
        lib_id = library_id or core.current_library()
        reg = core._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        eff = core.effective_egress(lib_id)
        settings = core.get_settings()
        if eff["mode"] != "standard":
            core.log("egress_blocked", f"拒绝出站嗅探：敏感库「{entry['name']}」· 目标主机 {host}（未访问）",
                     {"library_id": lib_id, "purpose": "sniff", "code": "library_sensitive", "url_host": host})
            raise ApiError("library_sensitive",
                           f"敏感库「{entry['name']}」禁止出网，无法嗅探外部网址（链接不会被访问）；请切换到通用库，或改用粘贴文本", 403)
        if not settings.get("outbound_enabled"):
            core.log("egress_blocked", f"拒绝出站嗅探：出站网络请求总开关未开启 · 目标主机 {host}（未访问）",
                     {"library_id": lib_id, "purpose": "sniff", "code": "outbound_disabled", "url_host": host})
            raise ApiError("outbound_disabled",
                           "「出站网络请求」总开关当前为关闭状态，未访问外部页面；请先在设置中开启（或点「嗅探页面结构」时按提示开启）", 403)
        core.log("sniff_start", f"开始嗅探页面结构：{host}", {"url": norm, "url_host": host, "library_id": lib_id})

    t0 = time.monotonic()
    try:
        u0 = urlsplit(norm)
        wc.check_host(host, u0.port or (443 if u0.scheme == "https" else 80), allow_private)
        if not wc.robots_allowed(norm, allow_private=allow_private):
            raise ApiError("robots_disallowed", "目标站点的 robots.txt 不允许抓取该页面，无法嗅探；可改用浏览器打开后复制正文", 403)
        page = wc.fetch_url(norm, allow_private=allow_private)
        if page.kind != "html":
            label = wc.KIND_LABEL.get(page.kind, page.kind)
            raise ApiError("not_html",
                           f"该地址返回的是「{label}」（Content-Type: {page.content_type}），不是 HTML 网页，无法做结构嗅探；"
                           f"可改用「导入网页 / 文档」直接采集该文件，或改用文本入库", 415)
        hit = detect_challenge(page.html)
        if hit:
            raise ApiError("antibot_challenge",
                           "目标页面被站点风控 / 人机验证拦截（疑似阿里云 WAF / Cloudflare 等挑战页），静态嗅探只拿到验证脚本，未得到页面内容；"
                           "建议用浏览器打开页面后用「归墟浏览器插件」在当前页面嗅探采集（读取浏览器已渲染内容），"
                           "或复制正文通过「文本入库」保存，或稍后重试", 422)
        result = analyze_html(page.html, page.final_url)
        result["rule"] = _apply_rule(core, result.get("modules") or {}, page.final_url, page.final_url)
        _mt = result["materials"]
        _has_main = any(b["region"] == "main" for b in result["blocks"])
        if _mt["text"]["chars"] < 20 and _mt["images"]["total"] == 0 and not _has_main:
            raise ApiError("extract_failed",
                           "页面可以访问，但未解析到有效内容结构（可见文字、图片、区块都很少：可能是登录墙、跳转脚本或纯动态渲染页）；"
                           "建议用浏览器打开后复制正文粘贴入库（文本入库）", 422)
    except ApiError as e:
        elapsed = int((time.monotonic() - t0) * 1000)
        with core.lock:
            core.log("sniff_failed", f"嗅探失败：{host}（{e.code}）",
                     {"url": norm, "url_host": host, "ok": False, "error": e.code, "elapsed_ms": elapsed})
        raise

    elapsed = int((time.monotonic() - t0) * 1000)
    sniff_id = "sn_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)

    # 同链接已入库提示（本地查询，不联网）
    dups = []
    for u in dict.fromkeys([norm, page.final_url]):
        try:
            hits = core.find_by_url(u)
        except Exception:
            hits = []
        for h in hits:
            if h.get("id") not in [d["id"] for d in dups]:
                dups.append({"id": h.get("id"), "title": h.get("title") or h.get("id")})

    payload = {
        "schema": SNIFF_SCHEMA,
        "sniff_id": sniff_id,
        "sniffed_at": now_iso(),
        "url": norm,
        "final_url": page.final_url,
        "url_host": host,
        "http_status": page.status,
        "content_type": page.content_type,
        "encoding": page.encoding,
        "redirects": page.redirects,
        "bytes": page.raw_bytes,
        "fetch_ms": page.elapsed_ms,
        "elapsed_ms": elapsed,
        "html_sha256": page.html_sha256,
        "app_version": APP_VERSION,
        "duplicate": {"exists": bool(dups), "items": dups},
        **result,
    }
    _write_json(os.path.join(_sniff_root(core), sniff_id + ".json"), payload)

    mods = payload.get("modules") or {}
    rule_info = payload.get("rule") or {}
    with core.lock:
        pt = payload["page_type"]
        core.log("sniff_done",
                 f"嗅探完成：{host}（{pt.get('label')} · {len(payload['blocks'])} 个区块 · "
                 f"模块 {mods.get('kept', 0)}/{mods.get('total', 0)} 采用 · "
                 f"{payload['materials']['images']['in_main']} 图 / {payload['materials']['text']['chars']} 字，{elapsed} ms）",
                 {"sniff_id": sniff_id, "url": norm, "final_url": page.final_url, "url_host": host, "ok": True,
                  "page_type": pt.get("key"), "confidence": pt.get("confidence"),
                  "blocks": len(payload["blocks"]), "chars": payload["materials"]["text"]["chars"],
                  "images_in_main": payload["materials"]["images"]["in_main"],
                  "elapsed_ms": elapsed, "preview": "svg", "duplicate": bool(dups),
                  "modules": mods.get("total", 0), "modules_kept": mods.get("kept", 0),
                  "rule_matched": bool(rule_info.get("matched")), "rule_id": rule_info.get("rule_id")})
    return payload


def _apply_rule(core, mod_pub, norm_url="", final_url=""):
    """把规则库匹配结果套到模块清单上（只读匹配；写日志由调用方负责）。
    返回 rule 信息 dict；matched=True 时按规则的采用集覆盖 keep 并重算 kept/excluded。"""
    items = mod_pub.get("items") or []
    sk = mod_pub.get("structure_key") or ""
    site = mod_pub.get("site") or _site_key(_host(norm_url or final_url))
    info = {"matched": False, "site": site, "structure_key": sk, "rules_count": 0,
            "rule_id": None, "name": None, "suggested_name": mod_pub.get("suggested_name") or ""}
    if not items:
        return info
    try:
        rules = sniff_rules.load_rules(core).get("rules") or []
        info["rules_count"] = len(rules)
        rule = sniff_rules.find_rule(core, site, sk)
    except Exception:
        rule = None
    if not rule:
        return info
    adopted = set(str(x) for x in (rule.get("adopted") or []))
    known = {it.get("id") for it in items}
    adopted = adopted & known
    if adopted:
        for it in items:
            it["keep"] = it.get("id") in adopted
        kept = sum(1 for it in items if it.get("keep"))
        mod_pub["kept"] = kept
        mod_pub["excluded"] = len(items) - kept
        info.update({"matched": True, "rule_id": rule.get("rule_id"), "name": rule.get("name"),
                     "adopted": sorted(adopted), "updated_at": rule.get("updated_at") or "",
                     "used_count": int(rule.get("used_count") or 0)})
    return info


def save_sniff_rule(core, sniff_id, name=None, adopted=None, excluded=None):
    """把一次嗅探的模块采用/排除保存为站点规则（同一站点 + 同结构覆盖原规则）。
    adopted 省略时取嗅探结果里的默认 keep 集；excluded 省略时取补集。"""
    rec = get_sniff(core, sniff_id)
    mods = rec.get("modules") or {}
    items = mods.get("items") or []
    if not items:
        raise ApiError("bad_request", "该嗅探记录没有模块清单（可能是旧版本记录），请重新嗅探后再录入规则", 400)
    ids = [it["id"] for it in items]
    id_set = set(ids)

    def _norm_ids(v, label):
        if v is None:
            return None
        if not isinstance(v, (list, tuple)):
            raise ApiError("bad_request", f"{label}必须是模块编号数组", 400)
        out = []
        for x in v:
            s = str(x).strip()
            if not s:
                continue
            if s not in id_set:
                raise ApiError("bad_request", f"{label}包含未知的模块编号：{s}", 400)
            if s not in out:
                out.append(s)
        return out

    adopted_ = _norm_ids(adopted, "采用列表")
    excluded_ = _norm_ids(excluded, "排除列表")
    if adopted_ is None and excluded_ is None:
        adopted_ = [it["id"] for it in items if it.get("keep", it.get("default_keep"))]
    elif adopted_ is None:
        adopted_ = [i for i in ids if i not in set(excluded_)]
    if excluded_ is None:
        excluded_ = [i for i in ids if i not in set(adopted_)]
    # 采用与排除互斥（采用优先）
    ex_set = set(excluded_) - set(adopted_)
    excluded_ = [i for i in ids if i in ex_set]
    adopted_ = [i for i in ids if i in set(adopted_)]
    if not adopted_ and not excluded_:
        raise ApiError("bad_request", "至少要采用或排除一个模块后再录入规则", 400)

    # 自动命名：「网站名」-「提取模块」（以最终采用的模块推断）
    preview_items = [dict(it, keep=(it["id"] in set(adopted_))) for it in items]
    auto_name = page_modules.suggest_rule_name(preview_items, mods.get("site_label") or mods.get("site") or "")
    rule_name = " ".join(str(name or "").split())[:sniff_rules.MAX_NAME_LEN] or auto_name
    pt = rec.get("page_type") or {}
    rule, replaced, total = sniff_rules.upsert_rule(
        core, name=rule_name, site=mods.get("site") or _site_key(rec.get("url_host") or ""),
        site_name=mods.get("site_name") or "", host=rec.get("url_host") or "",
        structure_key=mods.get("structure_key") or "", page_type={"key": pt.get("key"), "label": pt.get("label")},
        adopted=adopted_, excluded=excluded_, module_count=len(ids),
        example_url=rec.get("final_url") or rec.get("url") or "",
        key_version=page_modules.STRUCTURE_KEY_VERSION,
    )
    return {"ok": True, "rule": rule, "replaced": replaced, "rules_count": total,
            "adopted": adopted_, "excluded": excluded_, "name": rule.get("name")}


def get_sniff(core, sniff_id):
    """读取一次已落盘的嗅探结果（供采集确认、其他模块复用）。"""
    sid = str(sniff_id or "").strip()
    if not _SNIFF_ID_RE.match(sid):
        raise ApiError("sniff_not_found", "嗅探记录不存在（sniff_id 格式不正确）", 404)
    path = os.path.join(_sniff_root(core), sid + ".json")
    if not os.path.isfile(path):
        raise ApiError("sniff_not_found", "嗅探记录不存在（可能已被清理）；请重新嗅探", 404)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        raise ApiError("sniff_not_found", "嗅探记录已损坏，无法读取；请重新嗅探", 404)
    if not isinstance(data, dict) or data.get("schema") != SNIFF_SCHEMA:
        raise ApiError("sniff_not_found", "嗅探记录格式不受支持；请重新嗅探", 404)
    return data


def list_sniffs(core, limit=10):
    """列出最近的嗅探记录（摘要，不含 SVG）。按嗅探时间倒序。"""
    try:
        limit = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        limit = 10
    root = _sniff_root(core)
    if not os.path.isdir(root):
        return []
    rows = []
    for fn in os.listdir(root):
        if not fn.endswith(".json") or not _SNIFF_ID_RE.match(fn[:-5]):
            continue
        fp = os.path.join(root, fn)
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        if not isinstance(d, dict) or d.get("schema") != SNIFF_SCHEMA:
            continue
        pt = d.get("page_type") or {}
        mt = d.get("materials") or {}
        rows.append({
            "sniff_id": d.get("sniff_id"), "sniffed_at": d.get("sniffed_at") or "",
            "url": d.get("url"), "final_url": d.get("final_url"), "url_host": d.get("url_host"),
            "title": d.get("title"), "page_type": {"key": pt.get("key"), "label": pt.get("label"), "confidence": pt.get("confidence")},
            "layout": {"kind": (d.get("layout") or {}).get("kind"), "label": (d.get("layout") or {}).get("label")},
            "stats": {"blocks": len(d.get("blocks") or []), "chars": (mt.get("text") or {}).get("chars", 0),
                      "images_in_main": (mt.get("images") or {}).get("in_main", 0)},
            "duplicate": bool((d.get("duplicate") or {}).get("exists")),
        })
    rows.sort(key=lambda r: (r.get("sniffed_at") or "", r.get("sniff_id") or ""), reverse=True)
    return rows[:limit]
