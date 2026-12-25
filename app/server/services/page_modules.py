# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 页面结构模块化（嗅探结果 → 可勾选的「资料模块」→ 按模块抽取 Markdown；M6.6 起，v0.9.0 升结构指纹 v2）。

职责：
  1. collect(html, final_url)  把页面切成有序模块（页头 / 资料主体 / 互动与推荐 / 侧栏 / 页脚），
     每个模块给出标题、摘要、选择器与默认采用/排除；默认规则：
       · 常规页面模块（页头导航 / 侧栏 / 页脚 / 评论互动 / 表单 / 分享推荐等）默认排除；
       · 有资料的模块（正文段落、标题、图片 / 图集、视频、嵌入内容、表格、列表 / 卡片、
         代码 / Markdown 内容块、PDF / Markdown 等文档附件）默认采用；
       · 每个模块都可单独勾选（前端逐项多选框）。
  2. Collected.markdown(module_ids)  只抽取被勾选模块的 Markdown（供 web_capture 按勾选入库）。
  3. structure_key  模块骨架指纹（group:kind:tag 序列的哈希），供站点规则库做「同结构自动套用」。

本模块不联网、不写盘、不依赖 core；纯函数，便于复用与测试。
"""
import hashlib
import re
from urllib.parse import unquote, urljoin, urlsplit

from core import ApiError

try:
    from lxml import html as _lhtml
except ImportError:                                    # pragma: no cover - 环境缺依赖时给出可读报错
    _lhtml = None

MODULES_SCHEMA = "guixu.modules/1.0"
MAX_MODULES = 40
STRUCTURE_KEY_VERSION = 2   # v2（v0.9.0）：只用「资料主体（main）且默认采用」的模块骨架 + 版本前缀，不含页头/侧栏/评论/推荐位

_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas", "head", "meta", "link",
              "title", "option", "source", "track", "map", "area", "base", "col", "param", "dialog",
              "input", "button", "select", "textarea"}
_CHROME_TAGS = {"header", "footer", "aside", "nav"}
_BLOCK_TAGS = {"p", "div", "section", "article", "main", "ul", "ol", "li", "table", "figure",
               "picture", "video", "audio", "iframe", "pre", "blockquote", "form", "img", "embed",
               "object", "hr"} | _HEADING_TAGS
_INLINE_TAGS = {"a", "span", "strong", "b", "em", "i", "u", "s", "small", "code", "br", "sub", "sup",
                "mark", "time", "label", "abbr", "cite", "q", "del", "ins", "kbd", "samp", "var", "wbr",
                "font", "tt", "big", "strike", "nobr", "bdi", "bdo", "data", "dfn", "img"}

KIND_LABEL = {
    "heading": "标题", "text": "正文段落", "list": "列表", "cards": "卡片列表", "image": "图片",
    "gallery": "图集", "video": "视频", "audio": "音频", "embed": "嵌入内容", "table": "表格",
    "code": "代码块", "quote": "引用", "form": "表单", "nav": "导航 / 链接区", "comments": "评论区",
    "aside": "侧栏", "footer": "页脚", "file": "附件", "pdf": "PDF 附件", "md": "Markdown 块",
    "header": "页头", "ad": "广告 / 推广", "other": "页面区域",
}
# 有资料的模块类型：默认采用
_CONTENT_KINDS = {"heading", "text", "list", "cards", "image", "gallery", "video", "audio", "embed",
                  "table", "code", "quote", "file", "pdf", "md"}
_TITLE_BY_KIND = {
    "heading": "标题", "text": "正文段落", "list": "列表", "cards": "卡片列表", "image": "图片",
    "gallery": "图集", "video": "视频", "audio": "音频", "embed": "嵌入内容", "table": "表格",
    "code": "代码块", "quote": "引用", "form": "表单", "nav": "链接区", "comments": "评论 / 互动区",
    "aside": "侧栏", "footer": "页脚", "file": "文档附件", "pdf": "PDF 附件", "md": "Markdown 内容块",
    "header": "页头导航",
}
_ATTACH_LABEL = {"pdf": "PDF", "md": "Markdown", "markdown": "Markdown", "doc": "Word", "docx": "Word",
                 "xls": "Excel", "xlsx": "Excel", "ppt": "PowerPoint", "pptx": "PowerPoint",
                 "csv": "CSV", "txt": "文本", "epub": "EPUB"}
_ATTACH_EXTS = set(_ATTACH_LABEL) | {"rtf", "zip"}
_VIDEO_HOSTS = ("youtube.com", "youtu.be", "bilibili.com", "b23.tv", "vimeo.com", "youku.com",
                "iqiyi.com", "v.qq.com", "douyin.com", "ixigua.com", "ted.com", "dailymotion.com",
                "acfun.cn", "miaopai.com")
_COMMENT_RE = re.compile(
    r"(?:^|[\s_\-])(?:comments?|comment[\s_\-]?(?:list|box|area|section|content|wrap|wrapper)|"
    r"replies|reply|discuss(?:ion)?|pinglun|评论)(?:[\s_\-]|$)", re.I)
_AD_RE = re.compile(
    r"(?:^|[\s_\-])(?:advert|advertisement|ads?|adsbygoogle|advlong|adv[-_]?box|banner[-_]?ad|sponsor|promo)"
    r"(?:[\s_\-]|$)", re.I)
# 正文容器之外的页面区域（全页模块结构补全）：按 id/class 词猜标题与类型，命中不到则看内容形态
_REGION_HINTS = (
    (re.compile(r"(?:^|\s)(?:breadcrumb|breadcrumbs|crumb|location)(?:\s|$)", re.I), "面包屑导航", "nav"),
    (re.compile(r"(?:^|\s)(?:pagination|pager|page[\s_]?nav)(?:\s|$)", re.I), "分页导航", "nav"),
    (re.compile(r"(?:^|\s)(?:related|recommend|recommendation|other[\s_]?content|guess|hot|rank|ranking|"
                r"more[\s_]?(?:article|news|item))(?:\s|$)", re.I), "相关推荐区", "nav"),
    (re.compile(r"(?:^|\s)(?:tags?|tag[\s_]?list|keywords?)(?:\s|$)", re.I), "标签 / 关键词区", "nav"),
    (re.compile(r"(?:^|\s)(?:share|share[\s_]?bar|social|follow)(?:\s|$)", re.I), "分享 / 关注区", "nav"),
    (re.compile(r"(?:^|\s)(?:banner|hero|kv|slogan|jumbotron|slider|carousel|swiper)(?:\s|$)", re.I), "横幅 / 首屏区", "gallery"),
    (re.compile(r"(?:^|\s)(?:sidebar|side[\s_]?bar|aside|right[\s_]?rail|left[\s_]?rail|widget)(?:\s|$)", re.I), "侧栏", "aside"),
    (re.compile(r"(?:^|\s)(?:footer|copyright|foot)(?:\s|$)", re.I), "页脚版权区", "footer"),
    (re.compile(r"(?:^|\s)(?:header|masthead|topbar|top[\s_]?bar|navbar|nav[\s_]?bar|menu|main[\s_]?menu|"
                r"site[\s_]?nav|top[\s_]?nav)(?:\s|$)", re.I), "顶部菜单栏", "header"),
    (re.compile(r"(?:^|\s)(?:search|form|login|signup|subscribe|newsletter)(?:\s|$)", re.I), "搜索 / 表单", "form"),
    (re.compile(r"(?:^|\s)(?:product|goods|sku|price|buy|cart|detail[\s_]?info|spec|param)(?:\s|$)", re.I), "商品 / 参数信息区", "text"),
    (re.compile(r"(?:^|\s)(?:author|byline|profile|user[\s_]?info|writer|creator)(?:\s|$)", re.I), "作者 / 账号信息区", "text"),
)
_NOISE_LINK_RE = re.compile(
    r"(?:^|[\s_\-])(?:share|share[-_]?bar|pagination|pager|page[-_]?nav|breadcrumb|crumb|"
    r"tags?|tag[-_]?list|related|recommend|recommendation|other[\s_\-]?content|hot|rank|ranking|"
    r"toolbar|social|follow)(?:[\s_\-]|$)", re.I)
# 作者 / 发布信息块（v5「作者与发布时间」区域）：类名命中 或 短文本里出现 ≥2 个发布信息特征词
_AUTHOR_CLASS_RE = re.compile(
    r"(?:^|\s)(?:author|byline|by[\s_]?line|post[\s_]?meta|entry[\s_]?meta|article[\s_]?meta|"
    r"article[\s_]?info|post[\s_]?info|user[\s_]?info|detail[\s_]?head[\s_]?user|writer|creator|"
    r"meta[\s_]?info|post[\s_]?author|article[\s_]?author)(?:\s|$)", re.I)
_BYLINE_HINT_RE = re.compile(
    r"(?:作者|发布于|发布时间|发表于|浏览|阅读\s*数|来源\s*[:：]|版权|私信|关注|编辑\s*[:：]|"
    r"\bposted\b|\bviews?\b|\bfollow\b|\bby\s+@)", re.I)
# 吸顶标题栏 / 固定工具条（页面辅助，不计入正文）
_FIXED_BAR_RE = re.compile(
    r"(?:^|\s)(?:fixed[\s_]?(?:head|header|bar|nav)|sticky[\s_]?(?:head|header|bar|nav))(?:\s|$)", re.I)
# 纯操作按钮文案（收藏 / 举报 / 分享…）—— 不计入正文模块
_UI_ACTION_RE = re.compile(
    r"^(?:收藏|收藏图片|取消收藏|收藏单图|点赞|已赞|举报|举报图片|举报作品|分享|下载|评论|关注|取消关注|"
    r"复制|复制链接|全屏|查看原图|查看大图|展开|收起|更多|图片|图片存证|原创存证|版权存证|存证|"
    r"more|like|share|save|download|report|copy|follow)+$", re.I)
_MD_SYNTAX_RE = re.compile(r"(?m)^\s{0,3}(?:#{1,6}\s+\S|[-*+]\s+\S|\d+\.\s+\S|>\s+\S|\|.+\|)")
_BG_RE = re.compile(r"background(?:-image)?\s*:\s*[^;]*url\(\s*['\"]?([^'\")]+)", re.I)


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


def _idcls(el):
    return ((el.get("id") or "") + " " + (el.get("class") or "")).strip()


def _cls_words(el):
    """id / class 拆词（CamelCase → 小写空格串），供区域识别正则匹配。"""
    raw = _idcls(el)
    if not raw:
        return ""
    raw = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", raw)
    raw = re.sub(r"[_\-]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip().lower()


def _host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def _site_key(host):
    host = (host or "").lower().lstrip(".")
    if not host:
        return ""
    try:
        import ipaddress
        ipaddress.ip_address(host)              # IP（含测试夹具 127.0.0.1）按原样作站点键
        return host
    except ValueError:
        pass
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and parts[-1] in ("cn", "uk", "jp", "au", "hk", "tw") and parts[-2] in ("com", "net", "org", "gov", "edu", "co"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _abs(base, href):
    href = (href or "").strip()
    if not href:
        return ""
    try:
        return urljoin(base, unquote(href))
    except Exception:
        return href


def _url_ext(url):
    try:
        seg = urlsplit(url).path.rsplit("/", 1)[-1]
    except Exception:
        return ""
    return seg.rsplit(".", 1)[-1].lower() if "." in seg else ""


def _filename(url):
    try:
        seg = urlsplit(url).path.rsplit("/", 1)[-1]
        return unquote(seg)[:80]
    except Exception:
        return ""


def _img_src(im, base):
    src = (im.get("src") or "").strip()
    for attr in ("data-src", "data-original", "data-lazy-src", "data-url", "data-actualsrc"):
        if not src or src.startswith("data:"):
            v = (im.get(attr) or "").strip()
            if v:
                src = v
    if not src:
        ss = (im.get("srcset") or im.get("data-srcset") or "").strip()
        if ss:
            src = ss.split(",")[0].strip().split(" ")[0]
    return _abs(base, src) if src and not src.startswith("data:") else ""


def _is_ad(el):
    return bool(_AD_RE.search(_cls_words(el)))


def _css_sel(el):
    """给界面展示用的简短选择器（id 优先，其次首个语义化 class，最后 tag[ parent]）。"""
    t = _tag(el)
    if not t:
        return ""
    eid = (el.get("id") or "").strip()
    if eid and re.match(r"^[A-Za-z][\w-]*$", eid):
        return "#" + eid
    for c in re.split(r"\s+", (el.get("class") or "").strip()):
        if c and re.match(r"^[A-Za-z][\w-]*$", c):
            return "." + c
    p = el.getparent()
    pt = _tag(p) if p is not None else ""
    if pt and pt not in ("body", "html", "div", "section"):
        return pt + " " + t
    return t


def _strip_noise(doc):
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


def _outermost(els):
    seen, out, s = set(), [], set(els)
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


def _has_block_desc(el):
    for d in el.iter():
        if d is el or not isinstance(d.tag, str):
            continue
        if _tag(d) in _BLOCK_TAGS:
            return True
    return False


def _has_ancestor(el, roots):
    node = el
    while node is not None:
        if node in roots:
            return True
        node = node.getparent()
    return False


def _inside(el, root):
    node = el
    while node is not None:
        if node is root:
            return True
        node = node.getparent()
    return False


def _attachment_of(el, base):
    """若元素指向可下载文档（PDF / Markdown / Word...）→ 返回附件信息，否则 None。"""
    tag = _tag(el)
    url = ""
    if tag == "a":
        url = (el.get("href") or "").strip()
    elif tag in ("iframe", "embed"):
        url = (el.get("src") or el.get("data") or "").strip()
    elif tag == "object":
        url = (el.get("data") or "").strip()
        if not url:
            srcs = el.xpath(".//@src")
            url = (srcs[0] if srcs else "").strip()
    if not url or url.startswith(("#", "javascript:", "data:", "mailto:", "tel:")):
        return None
    absu = _abs(base, url)
    ext = _url_ext(absu)
    if ext not in _ATTACH_EXTS:
        return None
    name = _filename(absu) or _txt(el)[:60] or (ext.upper() + " 附件")
    return {"url": absu[:500], "ext": ext, "name": name[:120], "label": _ATTACH_LABEL.get(ext, "文档")}


def _matching_comment(el):
    return bool(_COMMENT_RE.search(_cls_words(el)))


def _is_byline(el):
    """作者 / 发布信息块：类名命中作者相关词，或短文本含 ≥2 个发布信息特征词。"""
    if _tag(el) not in ("div", "section", "p", "ul", "dl", "address", "header", "span"):
        return False
    if el.xpath(".//h1 | .//h2 | .//h3") or _is_ad(el) or _matching_comment(el):
        return False
    txt = _txt(el)
    n = _nonws(txt)
    if n < 2 or n > 160:
        return False
    if _AUTHOR_CLASS_RE.search(_cls_words(el)):
        return True
    hints = _BYLINE_HINT_RE.findall(txt)
    return len(set(h.lower() for h in hints)) >= 2


def _is_fixed_bar(el):
    """吸顶标题栏 / 固定工具条（重复标题与关注按钮等页面辅助块）。"""
    if _tag(el) not in ("div", "section", "header", "nav"):
        return False
    return bool(_FIXED_BAR_RE.search(_cls_words(el)))


def _is_ui_only(el):
    """纯操作按钮文案（收藏 / 举报 / 分享…）或只含图标：不计入正文模块。"""
    if _tag(el) in ("img", "a"):
        return False
    if el.xpath(".//img | .//video | .//iframe | .//table | .//pre | .//a[@href]"):
        return False
    if re.search(r"(?:^|\s)(?:proof|proofinfo|watermark|sharebar|likebtn)(?:\s|$)", _cls_words(el)):
        return True
    txt = re.sub(r"\s+", "", _txt(el))
    if 1 <= len(txt) <= 8 and re.fullmatch(r"[\d\W_+]+", txt):
        return True
    return 1 <= len(txt) <= 12 and bool(_UI_ACTION_RE.match(txt))


def _is_floating_img(im):
    """悬浮挂件图片（悬浮侧栏头像 / 返回顶部 / 二维码浮层等）：不计入正文配图。"""
    if _tag(im) != "img":
        return False
    alt = (im.get("alt") or "") + " " + (im.get("title") or "")
    if re.search(r"悬浮|悬停|浮动|二维码|扫一扫|返回顶部|floating|sticky|back[\s_-]?to[\s_-]?top", alt, re.I):
        return True
    p = im.getparent()
    for _ in range(6):
        if p is None:
            break
        if re.search(r"(?:^|\s)(?:fixed|sticky|float|floating|affixed)(?:\s|$)", _cls_words(p)):
            return True
        p = p.getparent()
    return False


# ---------------- 页面元信息 ----------------

def _extract_meta(doc, final_url):
    host = _host(final_url)

    def mvals(*names):
        for n in names:
            for expr in (f"//meta[@name='{n}']/@content", f"//meta[@property='{n}']/@content",
                         f"//meta[@name='{n}' i]/@content"):
                try:
                    r = doc.xpath(expr)
                except Exception:
                    r = []
                if r and _clean(str(r[0])):
                    return _clean(str(r[0]))
        return ""

    try:
        title = _clean(str(doc.xpath("string(//title)") or ""))
    except Exception:
        title = ""
    if not title:
        title = mvals("og:title")
    if not title:
        h1s = doc.xpath("//h1")
        if h1s:
            title = _txt(h1s[0])
    site_name = mvals("og:site_name", "application-name", "site_name")
    published = mvals("article:published_time", "og:article:published_time", "publishdate",
                      "pubdate", "date")
    if not published:
        ts = doc.xpath("//time/@datetime")
        if ts:
            published = _clean(str(ts[0]))
    site_label = (site_name or host.replace("www.", "") or host or "网页")[:40]
    return {
        "title": title[:200] or "未命名页面",
        "site": host,
        "site_name": site_name[:80],
        "site_label": site_label,
        "author": mvals("author", "article:author")[:60],
        "published_at": published[:40],
        "description": mvals("description", "og:description")[:240],
    }


# ---------------- 模块收集 ----------------

class Collected:
    """一次页面解析得到的模块清单与元信息（内部保留 DOM 引用用于抽取 Markdown）。"""

    def __init__(self, modules, final_url, meta, site_key, structure_key):
        self.modules = modules
        self.final_url = final_url
        self.meta = meta
        self.site_key = site_key
        self.structure_key = structure_key
        self.by_id = {m["id"]: m for m in modules}

    # ---- 公开载荷（写入嗅探结果 JSON / 前端渲染） ----
    def public(self):
        items = []
        for m in self.modules:
            it = {
                "id": m["id"], "group": m["group"], "kind": m["kind"], "kind_label": m["kind_label"],
                "title": m["title"], "summary": m["summary"], "tag": m["tag"], "selector": m["selector"],
                "count": m["count"], "chars": m["chars"], "images": m["images"],
                "default_keep": bool(m["default_keep"]), "keep": bool(m.get("keep", m["default_keep"])),
                "reason": m["reason"],
            }
            if m.get("attachment"):
                it["attachment"] = m["attachment"]
            items.append(it)
        kept = sum(1 for x in items if x["keep"])
        group_meta = [("header", "页头"), ("main", "资料主体"), ("extra", "互动与推荐"),
                      ("aside", "侧栏"), ("footer", "页脚"), ("other", "页面其他区域")]
        groups = []
        idx = 0
        for gkey, glabel in group_meta:
            ids = [x["id"] for x in items if x["group"] == gkey]
            if not ids:
                continue
            idx += 1
            groups.append({"key": gkey, "label": f"{'①②③④⑤⑥'[idx - 1] if idx <= 6 else str(idx)} {glabel}",
                           "count": len(ids), "ids": ids})
        return {
            "schema": MODULES_SCHEMA,
            "structure_key": self.structure_key,
            "structure_key_version": STRUCTURE_KEY_VERSION,
            "site": self.site_key,
            "site_name": self.meta.get("site_name") or "",
            "site_label": self.meta.get("site_label") or "",
            "total": len(items),
            "kept": kept,
            "excluded": len(items) - kept,
            "max_modules": MAX_MODULES,
            "items": items,
            "groups": groups,
            "suggested_name": suggest_rule_name(items, self.meta.get("site_label") or self.site_key),
        }

    # ---- 按勾选模块抽取 Markdown ----
    def markdown(self, module_ids):
        ids = [str(x) for x in (module_ids or [])]
        idset = set(ids)
        out = []
        for m in self.modules:
            if m["id"] not in idset:
                continue
            if m.get("attachment"):
                att = m["attachment"]
                md = f"- [{att['name']}]({att['url']})"
            else:
                md = "\n\n".join(p for p in (_block_md(el, self.final_url) for el in m.get("els") or []) if p)
            md = (md or "").strip()
            if md and m["group"] != "main":
                md = f"## {m['title']}\n\n{md}"
            if md:
                out.append(md)
        return "\n\n".join(out).strip()

    def select(self, module_ids):
        """校验勾选编号：返回 (selected_modules, unknown_ids)。"""
        ids = [str(x) for x in (module_ids or [])]
        known, unknown = [], []
        seen = set()
        for mid in ids:
            if mid in seen:
                continue
            seen.add(mid)
            m = self.by_id.get(mid)
            if m is None:
                unknown.append(mid)
            else:
                known.append(m)
        return known, unknown


def _is_md_pre(el):
    txt = _txt(el)
    if _nonws(txt) < 4:
        return False
    if "markdown" in _idcls(el).lower() or "md-" in _idcls(el).lower():
        return True
    return bool(_MD_SYNTAX_RE.search(txt))


def _cards_kids(el, excluded_roots):
    """启发式：容器是否为一组重复卡片（≥5 个同构子项，多数带链接 / 图片，平均文字短）。"""
    kids = [c for c in el if isinstance(c.tag, str) and _tag(c) not in _SKIP_TAGS
            and not _has_ancestor(c, excluded_roots) and _tag(c) not in ("br", "hr")]
    if len(kids) < 5:
        return None
    from collections import Counter
    cnt = Counter(_tag(c) for c in kids)
    tag0, n0 = cnt.most_common(1)[0]
    if n0 < 5 or n0 < 0.7 * len(kids):
        return None
    dom = [c for c in kids if _tag(c) == tag0]
    # 混合功能区块误判防护：含 H1、有超长块（>400 字）、或长短极不均匀（长文 + 短标签）的不是卡片列表
    for c in dom:
        if c.xpath(".//h1"):
            return None
    chars_list = sorted(_nonws(_txt(c)) for c in dom)
    if chars_list[-1] > 400:
        return None
    med = chars_list[len(chars_list) // 2]
    if med <= 0 and chars_list[-1] > 0:
        return None
    if chars_list[-1] > max(80, med * 4):
        return None
    with_target = with_img = 0
    total_chars = 0
    for c in dom:
        has_a = _tag(c) == "a" or bool(c.xpath(".//a[@href]"))
        has_img = bool(c.xpath(".//img"))
        if has_a or has_img:
            with_target += 1
        if has_img:
            with_img += 1
        total_chars += _nonws(_txt(c))
    if with_target < 0.75 * len(dom):
        return None
    if total_chars / max(1, len(dom)) > 160:
        return None
    if with_img < 0.5 * len(dom) and not (len(dom) >= 8 and total_chars / max(1, len(dom)) >= 12):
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
    t = _clean(_txt(c))
    if t:
        return _clip(t, 24)
    imgs = c.xpath(".//img")
    if imgs:
        return _clip(imgs[0].get("alt") or _filename(imgs[0].get("src") or ""), 24)
    return ""


def collect(html, final_url):
    """解析 HTML 并切分模块清单。返回 Collected（异常抛 ApiError extract_failed）。"""
    if _lhtml is None:
        raise ApiError("extractor_missing", "缺少 HTML 解析依赖 lxml：请先执行 pip install -r app/requirements.txt", 500)
    if not isinstance(html, str) or not html.strip():
        raise ApiError("extract_failed", "页面内容为空，无法切分模块", 422)
    try:
        try:
            doc = _lhtml.fromstring(html)
        except ValueError:
            doc = _lhtml.fromstring(html.encode("utf-8", "ignore"))
    except Exception:
        raise ApiError("extract_failed", "页面 HTML 无法解析（格式异常）", 422)
    if doc is None:
        raise ApiError("extract_failed", "页面 HTML 无法解析（格式异常）", 422)
    _strip_noise(doc)
    base = final_url or ""
    host = _host(base)
    site_key = _site_key(host)
    meta = _extract_meta(doc, base)

    body = (doc.xpath("//body") or [doc])[0]
    main_el = None
    r = doc.xpath("//main | //*[@role='main']")
    if r:
        main_el = r[0]
    articles = doc.xpath("//article")
    content_root = main_el if main_el is not None else (articles[0] if articles else body)

    def first_xpath(expr):
        r = doc.xpath(expr)
        return r[0] if r else None

    header_el = first_xpath("(//header | //*[@role='banner'])[1]")
    footer_el = first_xpath("(//footer | //*[@role='contentinfo'])[1]")
    nav_els = _outermost([e for e in doc.xpath("//nav | //*[@role='navigation']")
                          if not (footer_el is not None and _inside(e, footer_el))])
    aside_els = _outermost(doc.xpath("//aside | //*[@role='complementary']"))

    # 非语义页面的页头 / 页脚回退（常见 class / id）
    def chrome_fallback(names):
        for el in doc.iter():
            if not isinstance(el.tag, str) or _tag(el) in ("html", "head", "body"):
                continue
            if el is content_root:
                continue
            if not (set(_idcls(el).lower().split()) & names):
                continue
            if not el.xpath(".//a[@href]"):
                continue
            if content_root is not body:
                if _inside(el, content_root) or _inside(content_root, el):
                    continue
            return el
        return None

    if header_el is None:
        header_el = chrome_fallback({"header", "masthead", "topbar", "site-header", "page-header"})
    if footer_el is None:
        footer_el = chrome_fallback({"footer", "site-footer", "page-footer"})

    comment_candidates = []
    for el in doc.iter():
        if not isinstance(el.tag, str) or _tag(el) in ("html", "head", "body", "a", "p", "span"):
            continue
        if not _matching_comment(el):
            continue
        if header_el is not None and _inside(el, header_el):
            continue
        if footer_el is not None and _inside(el, footer_el):
            continue
        comment_candidates.append(el)
    comment_els = _outermost(comment_candidates)

    chrome_roots = _outermost(([header_el] if header_el is not None else []) +
                              ([footer_el] if footer_el is not None else []) + nav_els + aside_els)
    excluded_roots = set(chrome_roots) | set(comment_els)

    modules = []
    overflow_els = []
    state = {"pending": [], "imgs": [], "count": 0}
    n_overflow_blocks = [0]

    def add(group, kind, title, els, summary="", count=1, chars=None, images=0,
            default_keep=None, selector=None, attachment=None, reason=None):
        els = [e for e in (els or []) if e is not None]
        if not els:
            return None
        if chars is None:
            chars = sum(_nonws(_txt(e)) for e in els)
        if default_keep is None:
            default_keep = kind in _CONTENT_KINDS
        if reason is None:
            reason = "资料主体（默认采用）" if default_keep else "常规页面模块（默认排除）"
        m = {
            "id": "", "group": group, "kind": kind, "kind_label": KIND_LABEL.get(kind, kind),
            "title": title or _TITLE_BY_KIND.get(kind, "内容"), "summary": _clip(summary, 96),
            "tag": _tag(els[0]), "selector": selector or _css_sel(els[0]),
            "count": int(count), "chars": int(chars), "images": int(images),
            "default_keep": bool(default_keep), "keep": bool(default_keep), "reason": reason,
            "els": els,
        }
        if attachment:
            m["attachment"] = attachment
        modules.append(m)
        return m

    def add_main(kind, title, els, **kw):
        if len(modules) >= MAX_MODULES:
            overflow_els.extend(els)
            n_overflow_blocks[0] += len(els)
            return None
        kw.setdefault("selector", _css_sel(els[0]))
        return add("main", kind, title, els, **kw)

    # ---- 页头模块 ----
    if header_el is not None:
        links = header_el.xpath(".//a[@href]")
        names = []
        for a in links[:6]:
            t = _txt(a) or _clean(a.get("title") or "")
            if t and t not in names:
                names.append(_clip(t, 12))
        summ = f"链接 {len(links)} 个" + ("：" + " · ".join(names[:5]) if names else "")
        add("header", "header", "顶部菜单栏", [header_el], summary=summ, count=max(1, len(links)),
            chars=_nonws(_txt(header_el)), images=len(header_el.xpath(".//img")),
            default_keep=False, reason="页头 / 站点导航（默认排除）")
    elif nav_els:
        top_navs = [n for n in nav_els if not (footer_el is not None and _inside(n, footer_el))]
        if top_navs:
            links = sum(len(n.xpath(".//a[@href]")) for n in top_navs)
            add("header", "header", "顶部菜单栏", top_navs[:1], summary=f"导航链接 {links} 个",
                count=max(1, links), chars=_nonws(_txt(top_navs[0])), default_keep=False,
                reason="站点导航（默认排除）")

    # ---- 主体切分 ----
    def flush_text():
        els = state["pending"]
        if not els:
            return
        state["pending"] = []
        els = [e for e in els if not _is_ui_only(e)]
        if not els:
            return
        chars = sum(_nonws(_txt(e)) for e in els)
        if chars < 1:
            return
        first = _clip(_clean(_txt(els[0])), 34) or "正文"
        n = max(1, sum(1 for e in els if _tag(e) == "p"))
        summary = (f"{first}（{n} 段 · 约 {chars} 字）" if n > 1 else f"{first}（约 {chars} 字）")
        add_main("text", "正文内容区", els, summary=summary, count=n, chars=chars,
                 images=sum(len(e.xpath(".//img")) for e in els),
                 reason="标题、正文段落与列表，主要知识来源（默认采用）")

    def flush_imgs():
        els = state["imgs"]
        if not els:
            return
        state["imgs"] = []
        els = [e for e in els if not _is_floating_img(e)]
        if not els:
            return
        n = len(els)
        if n == 1:
            el = els[0]
            src = _img_src(el, base) if _tag(el) == "img" else next(
                (_img_src(im, base) for im in el.xpath(".//img")), "")
            alt = _clean(el.get("alt") or "") if _tag(el) == "img" else ""
            if not alt:
                cap = el.xpath(".//figcaption")
                alt = _clip(_clean(_txt(cap[0])), 30) if cap else ""
            if not alt:
                alt = _filename(src) or "图片"
            add_main("image", "正文配图", els, summary=f"{alt}" + (f" · {_filename(src)}" if src else ""),
                    count=1, chars=0, images=1)
        else:
            titles = []
            for e in els[:3]:
                if _tag(e) == "img":
                    titles.append(_clean(e.get("alt") or "") or _filename(_img_src(e, base)) or "图片")
                else:
                    im = e.xpath(".//img")
                    titles.append((_clean(im[0].get("alt") or "") if im else "") or "图片")
            add_main("gallery", "正文配图", els, summary=f"{n} 张图片：" + "、".join(titles),
                    count=n, chars=0, images=n)

    def walk(el, depth=0):
        if not isinstance(el.tag, str):
            return
        tag = _tag(el)
        if tag in _SKIP_TAGS or tag == "hr":
            return
        if _has_ancestor(el, excluded_roots) or el in excluded_roots:
            return
        if "display:none" in (el.get("style") or "").replace(" ", "").lower():
            return
        if _is_ad(el):
            return
        if depth > 24:
            txt = _txt(el)
            if _nonws(txt) >= 2:
                state["pending"].append(el)
            return
        if tag in _HEADING_TAGS:
            flush_text(); flush_imgs()
            txt = _txt(el)
            if _nonws(txt) >= 1:
                lvl = int(tag[1])
                add_main("heading", "页面标题" if lvl == 1 else "小标题", [el],
                         summary=_clip(txt, 44), chars=_nonws(txt), count=1)
            return
        if tag == "p":
            txt = _nonws(_txt(el))
            imgs = el.xpath(".//img")
            if imgs and txt < 15:
                flush_text()
                for im in imgs:
                    state["imgs"].append(im)
            elif txt >= 1:
                state["pending"].append(el)
            return
        if tag == "img":
            flush_text()
            state["imgs"].append(el)
            return
        if tag in ("figure", "picture"):
            flush_text(); flush_imgs()
            imgs = el.xpath(".//img")
            if imgs:
                n = len(imgs)
                if _tag(el) == "picture" and n == 1:
                    add_main("image", "正文配图", [el], summary=_filename(_img_src(imgs[0], base)) or "图片",
                             count=1, chars=0, images=1)
                elif n >= 2:
                    add_main("gallery", "正文配图", [el], summary=f"{n} 张图片（含图注）", count=n,
                             chars=0, images=n)
                else:
                    alt = _clean(imgs[0].get("alt") or "")
                    cap = el.xpath(".//figcaption")
                    capt = _clip(_clean(_txt(cap[0])), 30) if cap else ""
                    add_main("image", "正文配图", [el], summary=alt or capt or _filename(_img_src(imgs[0], base)) or "图片",
                             count=1, chars=0, images=1)
            elif _nonws(_txt(el)) >= 2:
                add_main("text", "正文内容区", [el], summary=_clip(_txt(el), 44), chars=_nonws(_txt(el)))
            return
        if tag in ("video", "audio"):
            flush_text(); flush_imgs()
            src = el.get("src") or (el.xpath(".//source/@src") or [""])[0]
            att = _attachment_of(el, base) if tag == "audio" and src else None
            label = "视频本体与播放器" if tag == "video" else "音频"
            add_main(tag, label, [el], summary=(_filename(_abs(base, src)) or label), count=1,
                     chars=0, reason="视频 / 音频资料（默认采用）")
            return
        if tag == "iframe":
            flush_text(); flush_imgs()
            att = _attachment_of(el, base)
            src = (el.get("src") or el.get("data-src") or "").strip()
            if att:
                add_main("pdf" if att["ext"] == "pdf" else "md", "PDF 附件" if att["ext"] == "pdf" else "Markdown 文档",
                         [el], summary=f"{att['name']} · {att['url']}", count=1, chars=0,
                         default_keep=True, attachment=att, reason="嵌入文档（默认采用）")
                return
            is_video = bool(src) and (any(h in src.lower() for h in _VIDEO_HOSTS) or "video" in src.lower())
            add_main("video" if is_video else "embed", "视频本体与播放器" if is_video else "嵌入内容", [el],
                     summary=(_clip(src, 56) or "嵌入内容"), count=1, chars=0,
                     reason="嵌入媒体（默认采用）")
            return
        if tag in ("embed", "object"):
            att = _attachment_of(el, base)
            if att:
                flush_text(); flush_imgs()
                add_main("pdf" if att["ext"] == "pdf" else "md",
                         "PDF 附件" if att["ext"] == "pdf" else "Markdown 文档", [el],
                         summary=f"{att['name']} · {att['url']}", count=1, chars=0,
                         attachment=att, reason="嵌入文档（默认采用）")
            return
        if tag == "table":
            flush_text(); flush_imgs()
            rows = el.xpath(".//tr")
            cols = max((len(tr.xpath("./th | ./td")) for tr in rows), default=0)
            if rows:
                add_main("table", "正文表格", [el], summary=f"{len(rows)} 行 × {cols} 列",
                         count=len(rows), chars=_nonws(_txt(el)))
            return
        if tag == "pre":
            flush_text(); flush_imgs()
            txt = _txt(el)
            if _nonws(txt) >= 1:
                is_md = _is_md_pre(el)
                add_main("md" if is_md else "code", "Markdown 内容块" if is_md else "代码块", [el],
                         summary=_clip(txt.replace("\n", " "), 48),
                         chars=_nonws(txt), reason=("Markdown 内容块（默认采用）" if is_md else "代码 / 预格式块（默认采用）"))
            return
        if tag == "blockquote":
            flush_text(); flush_imgs()
            txt = _txt(el)
            if _nonws(txt) >= 2:
                add_main("quote", "引用", [el], summary=_clip(txt, 48), chars=_nonws(txt))
            return
        if tag in ("ul", "ol"):
            flush_text(); flush_imgs()
            lis = [c for c in el if isinstance(c.tag, str) and _tag(c) == "li"]
            if not lis:
                txt = _txt(el)
                if _nonws(txt) >= 2:
                    add_main("text", "正文内容区", [el], summary=_clip(txt, 44), chars=_nonws(txt))
                return
            links = len(el.xpath(".//a[@href]"))
            noise = _NOISE_LINK_RE.search(_cls_words(el))
            if noise and links:
                add_main("nav", "标签 / 分享区", [el], summary=f"{len(lis)} 项链接（默认排除）",
                         count=len(lis), chars=_nonws(_txt(el)), default_keep=False,
                         reason="分享 / 标签 / 推荐等链接区（默认排除）")
                return
            avg = sum(_nonws(_txt(li)) for li in lis) / max(1, len(lis))
            first = "、".join(x for x in (_clip(_txt(li), 14) for li in lis[:2]) if x)
            if links >= 5 and avg <= 80:
                add_main("cards", "卡片列表", [el], summary=f"{len(lis)} 项：{first}" if first else f"{len(lis)} 项",
                         count=len(lis), chars=_nonws(_txt(el)), images=len(el.xpath(".//img")))
            else:
                add_main("list", "列表", [el], summary=f"{len(lis)} 项：{first}" if first else f"{len(lis)} 项",
                         count=len(lis), chars=_nonws(_txt(el)))
            return
        if tag == "form":
            flush_text(); flush_imgs()
            fields = len(el.xpath(".//input[not(@type) or @type != 'hidden'] | .//select | .//textarea"))
            if fields:
                add_main("form", "搜索 / 表单", [el], summary=f"{fields} 个字段（登录 / 搜索 / 提交入口，默认排除）",
                         count=fields, chars=_nonws(_txt(el)), default_keep=False,
                         reason="表单 / 交互入口（默认排除）")
            return
        if tag == "a":
            att = _attachment_of(el, base)
            if att:
                flush_text(); flush_imgs()
                kind = "pdf" if att["ext"] == "pdf" else ("md" if att["ext"] in ("md", "markdown") else "file")
                add_main(kind, f"{att['label']} 附件", [el],
                         summary=f"{att['name']} · {_clip(att['url'], 60)}", count=1, chars=0,
                         attachment=att, reason="文档附件（默认采用）")
                return
            if not _has_block_desc(el):
                if _nonws(_txt(el)) >= 1:
                    state["pending"].append(el)
                return
            # 链接内包块（卡片式链接）→ 当容器继续切分
            walk_children(el, depth + 1)
            return
        if tag == "nav":
            flush_text(); flush_imgs()
            links = len(el.xpath(".//a[@href]"))
            add_main("nav", "栏目导航", [el], summary=f"{links} 个链接（默认排除）",
                     count=max(1, links), chars=_nonws(_txt(el)), default_keep=False,
                     reason="页内导航（默认排除）")
            return

        # 通用容器
        # 区域识别（v0.9.0 · 按原型 v5「结构分析结果」）：吸顶栏 / 作者与发布时间 单独成区域
        if tag in ("div", "section"):
            if _is_fixed_bar(el):
                flush_text(); flush_imgs()
                add_main("nav", "吸顶标题栏", [el], summary="吸顶 / 固定栏（重复标题与关注等，默认排除）",
                         count=1, chars=_nonws(_txt(el)), images=len(el.xpath(".//img")),
                         default_keep=False, reason="吸顶 / 固定辅助栏，不计入正文（默认排除）")
                return
            if _is_byline(el):
                flush_text(); flush_imgs()
                add_main("text", "作者与发布时间", [el], summary=_clip(_txt(el), 60),
                         count=1, chars=_nonws(_txt(el)), images=len(el.xpath(".//img")),
                         reason="作者、发布时间与来源信息（默认采用）")
                return
        noise = _NOISE_LINK_RE.search(_cls_words(el))
        if noise and el.xpath(".//a[@href]"):
            flush_text(); flush_imgs()
            links = len(el.xpath(".//a[@href]"))
            _w = _cls_words(el)
            if re.search(r"other[\s_]?content|related", _w):
                _rt = "相关推荐区"
            elif re.search(r"tags?\b|tag[\s_]?list", _w):
                _rt = "标签 / 分享区"
            elif re.search(r"recommend", _w):
                _rt = "推荐区"
            else:
                _rt = "推荐 / 链接区"
            add_main("nav", _rt, [el], summary=f"{links} 个链接（默认排除）",
                     count=links, chars=_nonws(_txt(el)), default_keep=False,
                     reason="分享 / 推荐 / 相关推荐等链接区（默认排除）")
            return
        cards = _cards_kids(el, excluded_roots)
        if cards:
            flush_text(); flush_imgs()
            first = "、".join(x for x in (_item_title(c) for c in cards[:3]) if x)
            add_main("cards", "卡片列表", cards,
                     summary=f"{len(cards)} 项：{first}" if first else f"{len(cards)} 项",
                     count=len(cards), chars=sum(_nonws(_txt(c)) for c in cards),
                     images=len(el.xpath(".//img")))
            return
        walk_children(el, depth)

    def walk_children(el, depth):
        kids = [c for c in el if isinstance(c.tag, str) and _tag(c) not in _SKIP_TAGS]
        if not kids:
            imgs = el.xpath(".//img")
            if imgs:
                flush_text()
                for im in imgs:
                    state["imgs"].append(im)
            elif _nonws(_txt(el)) >= 1:
                state["pending"].append(el)
            return
        has_block = any(_tag(c) not in _INLINE_TAGS or _has_block_desc(c) for c in kids)
        if not has_block:
            imgs = el.xpath(".//img")
            txt = _nonws(_txt(el))
            if imgs and txt < 15:
                flush_text()
                for im in imgs:
                    state["imgs"].append(im)
            elif txt >= 1:
                state["pending"].append(el)
            return
        for c in kids:
            walk(c, depth + 1)

    walk(content_root, 0)
    flush_text()
    flush_imgs()
    if overflow_els:
        add("main", "text", f"其余内容（{len(overflow_els)} 块）", overflow_els,
            summary="超出单页模块上限，合并列出（可按需取消）", count=len(overflow_els),
            chars=sum(_nonws(_txt(e)) for e in overflow_els), default_keep=True,
            reason="超出模块上限，合并列出")

    # ---- 互动区（评论）----
    if comment_els:
        add("extra", "comments", "底部互动回复区", comment_els,
            summary=f"约 {sum(_nonws(_txt(c)) for c in comment_els)} 字 · 链接 {sum(len(c.xpath('.//a[@href]')) for c in comment_els)} 个（默认排除）",
            count=len(comment_els), chars=sum(_nonws(_txt(c)) for c in comment_els),
            default_keep=False, reason="评论 / 互动回复（默认排除）")

    # ---- 侧栏 ----
    for a in aside_els[:3]:
        links = len(a.xpath(".//a[@href]"))
        add("aside", "aside", "侧栏推荐", [a],
            summary=f"链接 {links} 个 · 图片 {len(a.xpath('.//img'))} 张 · 约 {_nonws(_txt(a))} 字（默认排除）",
            count=max(1, links), chars=_nonws(_txt(a)), images=len(a.xpath(".//img")),
            default_keep=False, reason="侧栏（默认排除）")

    # ---- 页脚 ----
    if footer_el is not None:
        links = len(footer_el.xpath(".//a[@href]"))
        add("footer", "footer", "页脚版权区", [footer_el],
            summary=f"链接 {links} 个 · 约 {_nonws(_txt(footer_el))} 字（默认排除）",
            count=max(1, links), chars=_nonws(_txt(footer_el)), images=len(footer_el.xpath(".//img")),
            default_keep=False, reason="页脚 / 版权（默认排除）")

    # ---- 全页模块结构（v0.9.0）：正文容器之外的其他页面区域 + 广告 / 推广位 ----
    # 目的：结构分析结果把页面全部区域都列出来（含默认排除项），逐项供用户采用 / 排除；
    #      默认一律排除，不改变既有「只按正文类模块采集」的默认结果；命中规则时由规则覆盖采用集。
    ad_roots = []
    for el in body.iter():
        if not isinstance(el.tag, str) or _tag(el) in ("html", "body", "a", "p", "span"):
            continue
        if not _is_ad(el):
            continue
        if any(_inside(el, r) for r in excluded_roots):
            continue
        ad_roots.append(el)
    ad_roots = _outermost(ad_roots)

    outside_roots = []
    if content_root is not body:
        cands = []
        for el in body.iter():
            if not isinstance(el.tag, str):
                continue
            tag = _tag(el)
            if tag in _SKIP_TAGS or tag in ("html", "body", "br", "hr") or tag in _INLINE_TAGS:
                continue
            if el is content_root or _inside(el, content_root) or _inside(content_root, el):
                continue
            if any(_inside(el, r) for r in excluded_roots):
                continue
            if _is_ad(el) or any(_inside(el, a) for a in ad_roots):
                continue                                   # 广告位单独列模块，不混入其他区域
            if any(_inside(r, el) for r in excluded_roots):
                continue                                   # 含页头 / 页脚 / 侧栏等子树的容器先拆开
            if any(_inside(a, el) for a in ad_roots):
                continue                                   # 含广告子树的容器先拆开
            chars = _nonws(_txt(el))
            imgs = len(el.xpath(".//img"))
            media = len(el.xpath(".//video | .//audio | .//iframe | .//embed | .//object"))
            if chars < 1 and imgs == 0 and media == 0:
                continue
            cands.append(el)
        for el in _outermost(cands):
            chars = _nonws(_txt(el))
            imgs = len(el.xpath(".//img"))
            links = len(el.xpath(".//a[@href]"))
            media = len(el.xpath(".//video | .//audio | .//iframe | .//embed | .//object"))
            matched_hint = any(rx.search(_cls_words(el)) for rx, _t, _k in _REGION_HINTS)
            if not matched_hint and not (chars >= 12 or imgs >= 2 or media >= 1 or (links >= 3 and chars >= 3)):
                continue                                   # 过滤只有图标 / 零星链接的小挂件
            outside_roots.append(el)

    def _region_guess(el, chars, imgs, links, media):
        words = _cls_words(el)
        for rx, title, kind in _REGION_HINTS:
            if rx.search(words):
                return title, kind
        if media and not imgs and chars < 40:
            return "媒体 / 嵌入区", "video"
        if imgs >= 2 and chars < 60:
            return "图片区", "gallery"
        if links >= 5 and chars < links * 16:
            return "链接区", "nav"
        for h in el.xpath(".//h1 | .//h2 | .//h3"):
            t = _clip(_clean(_txt(h)), 18)
            if t:
                return t, "text"
        return "页面内容区", "text"

    def _region_summary(el, chars, imgs, links, media):
        prev = _clip(_txt(el), 34)
        bits = []
        if chars:
            bits.append(f"约 {chars} 字")
        if links:
            bits.append(f"链接 {links} 个")
        if imgs:
            bits.append(f"图片 {imgs} 张")
        if media:
            bits.append(f"媒体 {media} 个")
        return ((prev + "｜") if prev else "") + " · ".join(bits) + "（默认排除）"

    for el in outside_roots:
        if len(modules) >= MAX_MODULES:
            break
        chars = _nonws(_txt(el))
        imgs = len(el.xpath(".//img"))
        links = len(el.xpath(".//a[@href]"))
        media = len(el.xpath(".//video | .//audio | .//iframe | .//embed | .//object"))
        title, kind = _region_guess(el, chars, imgs, links, media)
        add("other", kind, title, [el],
            summary=_region_summary(el, chars, imgs, links, media), count=max(1, links or imgs or 1),
            chars=chars, images=imgs, default_keep=False, selector=_css_sel(el),
            reason="正文容器之外的页面区域（默认排除，可按需采用）")
    for el in ad_roots:
        if len(modules) >= MAX_MODULES:
            break
        chars = _nonws(_txt(el))
        imgs = len(el.xpath(".//img"))
        links = len(el.xpath(".//a[@href]"))
        media = len(el.xpath(".//video | .//audio | .//iframe | .//embed | .//object"))
        add("extra", "ad", "广告 / 推广位", [el],
            summary=_region_summary(el, chars, imgs, links, media), count=max(1, links),
            chars=chars, images=imgs, default_keep=False, selector=_css_sel(el),
            reason="广告 / 推广位（默认排除，可按需采用）")

    # 兜底：完全没有模块时至少给出一个「整页文字」模块（先补齐再算编号与结构指纹）
    if not modules:
        add("main", "text", "整页文字", [content_root], summary=_clip(_txt(content_root), 60) or "整页内容",
            chars=_nonws(_txt(content_root)), default_keep=True)

    # 稳定 id 与骨架指纹（v2）：只取「资料主体 + 默认采用」的模块；页头 / 侧栏 / 评论 / 推荐位缺失或改版不影响命中
    skeleton = []
    for i, m in enumerate(modules, 1):
        m["id"] = f"m{i:02d}"
        if m["group"] == "main" and m.get("default_keep"):
            skeleton.append(f"{m['group']}:{m['kind']}:{m['tag']}")
    structure_key = (hashlib.sha256(("v2|" + "|".join(skeleton)).encode("utf-8")).hexdigest()[:16]
                     if skeleton else "")
    return Collected(modules, base, meta, site_key, structure_key)


def suggest_rule_name(items, site_label=""):
    """规则自动命名：「网站名」-「提取模块」（按当前采用的模块推断提取主题）。"""
    site = (site_label or "网页").strip()[:40]
    kept = [it for it in items if it.get("keep", it.get("default_keep"))]
    kinds = {it.get("kind") for it in kept}
    if not kept:
        theme = "页面内容"
    else:
        has_text = bool(kinds & {"heading", "text", "list", "cards", "table", "quote", "code", "md"})
        has_img = bool(kinds & {"image", "gallery"})
        has_video = bool(kinds & {"video"})
        if has_text and (has_img or has_video):
            theme = "图文正文"
        elif has_text:
            theme = "正文"
        elif has_img:
            theme = "图片"
        elif has_video:
            theme = "视频"
        elif "pdf" in kinds:
            theme = "PDF"
        elif "md" in kinds:
            theme = "Markdown"
        elif "file" in kinds:
            theme = "附件"
        else:
            theme = "页面内容"
    return f"{site}-{theme}提取"[:80]


# ---------------- Markdown 抽取 ----------------

def _inline_md(el, base, include_tail=True):
    out = []
    if el.text:
        out.append(el.text)
    for c in el:
        if not isinstance(c.tag, str):
            if c.tail:
                out.append(c.tail)
            continue
        tag = _tag(c)
        if tag in _SKIP_TAGS and tag not in ("input",):
            piece = ""
        elif tag == "br":
            piece = "  \n"
        elif tag == "img":
            src = _img_src(c, base)
            alt = _clean(c.get("alt") or "")
            piece = f"![{alt}]({src})" if src else ""
        elif tag in ("strong", "b"):
            inner = _inline_md(c, base, include_tail=False).strip()
            piece = f"**{inner}**" if inner else ""
        elif tag in ("em", "i"):
            inner = _inline_md(c, base, include_tail=False).strip()
            piece = f"*{inner}*" if inner else ""
        elif tag == "code":
            inner = _clean(_txt(c)).replace("`", "'")
            piece = f"`{inner}`" if inner else ""
        elif tag == "a":
            inner = _inline_md(c, base, include_tail=False).strip()
            href = (c.get("href") or "").strip()
            u = ""
            if href and not href.startswith(("#", "javascript:", "data:", "mailto:", "tel:")):
                u = _abs(base, href)
                if inner and inner != u:
                    piece = f"[{inner}]({u})"
                elif inner:
                    piece = inner
                else:
                    piece = u
            else:
                piece = inner
            att = _attachment_of(c, base)
            if att and inner and u and f"]({u})" not in piece:
                piece = f"[{inner}]({att['url']})"
        elif tag in ("input", "button", "select", "textarea"):
            piece = _clean(c.get("value") or "") if tag == "input" else ""
        else:
            piece = _inline_md(c, base, include_tail=False)
        out.append(piece or "")
        if include_tail and c.tail:
            out.append(c.tail)
    s = "".join(out)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    return s.strip() if include_tail else s


def _table_md(el, base):
    rows = []
    for tr in el.xpath(".//tr"):
        cells = []
        for td in tr.xpath("./th | ./td"):
            cells.append(_inline_md(td, base).replace("\n", " ").replace("|", "\\|").strip())
        if cells:
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    out = []
    for i, r in enumerate(rows[:60]):
        r = r + [""] * (width - len(r))
        out.append("| " + " | ".join(r[:width]) + " |")
        if i == 0:
            out.append("| " + " | ".join(["---"] * min(width, 12)) + (" |" if width <= 12 else ""))
            if width > 12:
                out[-1] = "| " + " | ".join(["---"] * 12) + " |"
    return "\n".join(out)


def _blocks_md(container, base, depth):
    out, buf = [], []

    def flush():
        if not buf:
            return
        t = re.sub(r"[ \t]+", " ", "".join(buf)).strip()
        t = re.sub(r"\n{3,}", "\n\n", t)
        del buf[:]
        if t:
            out.append(t)

    if container.text and container.text.strip():
        buf.append(container.text)
    for c in container:
        if not isinstance(c.tag, str):
            if c.tail and c.tail.strip():
                buf.append(c.tail)
            continue
        tag = _tag(c)
        if tag in _SKIP_TAGS:
            if c.tail and c.tail.strip():
                buf.append(c.tail)
            continue
        if tag == "br":
            buf.append("  \n")
        elif tag in _BLOCK_TAGS or tag in ("embed", "object", "hr"):
            flush()
            piece = _block_md(c, base, depth + 1)
            if piece:
                out.append(piece)
        else:
            buf.append(_inline_md(c, base, include_tail=False))
        if c.tail and c.tail.strip():
            buf.append(c.tail)
    flush()
    return "\n\n".join(x for x in out if x).strip()


def _block_md(el, base, depth=0):
    if depth > 24:
        return _inline_md(el, base)
    tag = _tag(el)
    if tag in _SKIP_TAGS:
        return ""
    if tag in _HEADING_TAGS:
        t = _inline_md(el, base).replace("\n", " ").strip()
        return (("#" * min(6, int(tag[1]))) + " " + t) if t else ""
    if tag == "p":
        return _inline_md(el, base)
    if tag == "img":
        src = _img_src(el, base)
        return f"![{_clean(el.get('alt') or '')}]({src})" if src else ""
    if tag in ("figure", "picture"):
        return _blocks_md(el, base, depth)
    if tag in ("video", "audio"):
        src = el.get("src") or (el.xpath(".//source/@src") or [""])[0]
        if not src:
            return ""
        u = _abs(base, src)
        label = "视频" if tag == "video" else "音频"
        s = f"[{label}：{_filename(u) or u}]({u})"
        poster = el.get("poster") or ""
        if poster:
            s += f"\n\n![封面]({_abs(base, poster)})"
        return s
    if tag == "iframe":
        src = (el.get("src") or el.get("data-src") or "").strip()
        if not src:
            return ""
        return f"[嵌入内容：{_filename(src) or src}]({_abs(base, src)})"
    if tag in ("embed", "object"):
        att = _attachment_of(el, base)
        if att:
            return f"[{att['name']}]({att['url']})"
        src = (el.get("src") or el.get("data") or "").strip()
        return f"[嵌入内容：{_filename(src) or src}]({_abs(base, src)})" if src else ""
    if tag == "table":
        return _table_md(el, base)
    if tag == "pre":
        txt = ""
        try:
            txt = el.text_content()
        except Exception:
            txt = _txt(el)
        txt = (txt or "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        lang = ""
        code_el = el.xpath(".//code")
        cls = _idcls(code_el[0] if code_el else el)
        m = re.search(r"(?:language|lang)-([A-Za-z0-9_+-]+)", cls)
        if m:
            lang = m.group(1)
        return "```" + lang + "\n" + txt + "\n```"
    if tag == "blockquote":
        inner = _blocks_md(el, base, depth)
        if not inner:
            return ""
        return "\n".join(("> " + ln) if ln.strip() else ">" for ln in inner.split("\n"))
    if tag in ("ul", "ol"):
        lines = []
        idx = 0
        for c in el:
            if not isinstance(c.tag, str) or _tag(c) != "li":
                continue
            idx += 1
            t = _inline_md(c, base).replace("\n", " ").strip()
            if not t:
                continue
            lines.append(("- " if tag == "ul" else f"{idx}. ") + t)
        return "\n".join(lines)
    if tag == "hr":
        return "---"
    if tag == "form":
        return _inline_md(el, base)
    if tag == "a":
        return _inline_md(el, base) if not _has_block_desc(el) else _blocks_md(el, base, depth)
    if tag in _INLINE_TAGS:
        return _inline_md(el, base)
    return _blocks_md(el, base, depth)


def extract_markdown(html, final_url, module_ids):
    """独立函数：解析 HTML 并按模块编号返回 Markdown（返回 (markdown, selected_modules, unknown_ids, collected)）。"""
    pm = collect(html, final_url)
    selected, unknown = pm.select(module_ids)
    return pm.markdown([m["id"] for m in selected]), selected, unknown, pm
