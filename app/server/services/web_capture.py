# -*- coding: utf-8 -*-
"""归墟 v0.2 · 网页抓取入库（M1 最小流程）。

流程（对齐《外部采集与混合内容拆分设计方案》§7.2 / §7.4 的 M1 子集）：
  1. URL 归一化（补协议、去 utm_* 跟踪参数、去片段）
  2. 出站策略检查：敏感库拒绝；出站网络请求总开关关闭拒绝（均写 egress_blocked，未访问目标）
  3. robots.txt 检查（禁止则不抓）
  4. 静态抓取：仅 http/https；SSRF 防护（每次跳转都校验解析地址为公网）；超时 15s；
     最大 5MB；最多 5 次跳转；只接收 HTML；编码探测（响应头 → meta → utf-8 → gb18030）
  5. 正文抽取：trafilatura 选主内容区、去导航/评论/广告 → Markdown
  6. 入库：正文.md（frontmatter 带 type/source）+ 扩展/原始页面.html + 扩展/抓取信息.json
     + 条目日志（create → capture）+ 软件日志（web_fetch_start → web_fetch_done → import_commit）

明确不做（留给 M3 及以后）：JS 动态渲染、图片本地化、混合拆分、合规 16 项预览、结构规则库、批量 URL。
"""
import hashlib
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.robotparser
from dataclasses import dataclass, field
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from core import ApiError, now_iso, norm_tags

try:
    import trafilatura
except ImportError:                                    # 缺依赖时在抽取步骤给出可读报错
    trafilatura = None

UA_TOKEN = "Guixu"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36 Guixu/0.2")
ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"
ACCEPT_LANGUAGE = "zh-CN,zh;q=0.9,en;q=0.6"
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml")

MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_ROBOTS_BYTES = 256 * 1024
MAX_REDIRECTS = 5
MAX_URL_LEN = 2048
MAX_TITLE_LEN = 120
MIN_CONTENT_CHARS = 80                    # 正文短于该值视为抽取失败（登录墙 / 纯脚本页 / 空页）
TIMEOUT = httpx.Timeout(15.0, connect=5.0)
MIN_HOST_GAP = 1.0                        # 同域名两次抓取间隔（礼貌抓取）
ROBOTS_TTL = 3600.0

DEFAULT_CATEGORY = "阅读剪藏"
DEFAULT_TOPIC = "网页剪藏"

_polite_lock = threading.Lock()
_last_fetch_at = {}
_robots_lock = threading.Lock()
_robots_cache = {}                        # origin -> (expires_at, RobotFileParser | None)


@dataclass
class FetchedPage:
    url: str
    final_url: str
    status: int
    content_type: str
    encoding: str
    html: str
    raw_bytes: int
    html_sha256: str
    elapsed_ms: int
    redirects: list = field(default_factory=list)
    fetched_at: str = ""


@dataclass
class Article:
    title: str
    site: str
    author: str
    date: str
    description: str
    markdown: str
    char_count: int
    extractor: str


# ---------------- URL 与地址安全 ----------------

def normalize_url(raw):
    """补全协议、去 utm_* 跟踪参数、去片段；拒绝非 http(s)、带账号密码、超长与含空白字符的地址。"""
    if not isinstance(raw, str):
        raise ApiError("bad_url", "请填写网页链接", 400)
    s = raw.strip()
    if not s:
        raise ApiError("bad_url", "请填写网页链接", 400)
    if len(s) > MAX_URL_LEN:
        raise ApiError("bad_url", f"链接过长（上限 {MAX_URL_LEN} 字符）", 400)
    if re.search(r"[\s\x00-\x1f]", s):
        raise ApiError("bad_url", "链接中不能包含空格或控制字符", 400)
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", s):
        s = "https://" + s
    try:
        u = urlsplit(s)
        port = u.port
    except ValueError:
        raise ApiError("bad_url", "链接格式不正确", 400)
    scheme = u.scheme.lower()
    if scheme not in ("http", "https"):
        raise ApiError("bad_url", "只支持 http:// 或 https:// 链接", 400)
    if u.username is not None or u.password is not None:
        raise ApiError("bad_url", "链接里不允许携带账号密码", 400)
    host = u.hostname
    if not host:
        raise ApiError("bad_url", "链接缺少域名", 400)
    if "%" in host:
        raise ApiError("bad_url", "不支持带区域标识的 IPv6 地址", 400)
    try:
        host_ascii = host.encode("idna").decode("ascii")
    except Exception:
        raise ApiError("bad_url", "域名格式不正确", 400)
    netloc = f"[{host_ascii}]" if ":" in host_ascii else host_ascii
    if port is not None:
        if not (1 <= port <= 65535):
            raise ApiError("bad_url", "端口超出范围", 400)
        netloc += f":{port}"
    pairs = parse_qsl(u.query, keep_blank_values=True)
    query = urlencode([(k, v) for k, v in pairs if not k.lower().startswith("utm_")])
    return urlunsplit((scheme, netloc, u.path or "/", query, ""))


def _is_public_ip(ip):
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not (ip.is_multicast or ip.is_reserved or ip.is_loopback
                                       or ip.is_link_local or ip.is_private or ip.is_unspecified)


def check_host(host, port, allow_private=False):
    """解析域名并校验所有地址：默认拒绝内网 / 本机 / 保留地址（SSRF 防护）。返回 IP 列表。"""
    host = (host or "").strip("[]")
    if not host:
        raise ApiError("bad_url", "链接缺少域名", 400)
    try:
        lit = ipaddress.ip_address(host)
        ips = [str(lit)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, port or 80, type=socket.SOCK_STREAM)
        except socket.gaierror:
            raise ApiError("dns_failed", f"无法解析域名：{host}", 400)
        except UnicodeError:
            raise ApiError("bad_url", "域名格式不正确", 400)
        ips = sorted({i[4][0] for i in infos if i[4] and i[4][0]})
        if not ips:
            raise ApiError("dns_failed", f"无法解析域名：{host}", 400)
    if not allow_private:
        for a in ips:
            ip = ipaddress.ip_address(a.split("%")[0])
            if not _is_public_ip(ip):
                raise ApiError("private_address", f"出于安全考虑，不抓取内网 / 本机地址：{host}", 403)
    return ips


def _polite_wait(host, allow_private=False):
    """同域名两次抓取间隔 ≥ 1 秒（夹具测试例外）。"""
    if allow_private:
        return
    while True:
        with _polite_lock:
            now = time.monotonic()
            wait = MIN_HOST_GAP - (now - _last_fetch_at.get(host, 0.0))
            if wait <= 0:
                _last_fetch_at[host] = now
                return
        time.sleep(min(wait, 0.25))


# ---------------- robots.txt ----------------

def _load_robots(origin, allow_private=False):
    """返回 RobotFileParser；None 表示不限制（404/网络异常）。401/403 → 全站禁止。"""
    try:
        with httpx.Client(follow_redirects=False, timeout=httpx.Timeout(5.0, connect=3.0),
                          headers={"User-Agent": UA, "Accept": "text/plain,*/*;q=0.5"}) as client:
            with client.stream("GET", origin + "/robots.txt") as r:
                if r.status_code == 200:
                    buf = b""
                    for chunk in r.iter_bytes():
                        buf += chunk
                        if len(buf) > MAX_ROBOTS_BYTES:
                            break
                    rp = urllib.robotparser.RobotFileParser()
                    rp.parse(buf.decode("utf-8", errors="replace").splitlines())
                    return rp
                if r.status_code in (401, 403):
                    rp = urllib.robotparser.RobotFileParser()
                    rp.parse(["User-agent: *", "Disallow: /"])
                    return rp
                return None
    except Exception:
        return None


def robots_allowed(url, allow_private=False):
    u = urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    check_host(u.hostname or "", port, allow_private)
    origin = f"{u.scheme}://{u.netloc}"
    now = time.time()
    with _robots_lock:
        hit = _robots_cache.get(origin)
    if hit and hit[0] > now:
        rp = hit[1]
    else:
        rp = _load_robots(origin, allow_private)
        with _robots_lock:
            _robots_cache[origin] = (now + ROBOTS_TTL, rp)
    if rp is None:
        return True
    try:
        return bool(rp.can_fetch(UA_TOKEN, url))
    except Exception:
        return True


def reset_runtime_cache():
    """测试用：清空 robots 缓存与抓取间隔记录。"""
    with _robots_lock:
        _robots_cache.clear()
    with _polite_lock:
        _last_fetch_at.clear()


# ---------------- 抓取 ----------------

def decode_html(raw, header_charset=None, content_type=""):
    """编码探测：响应头 charset → <meta charset> → utf-8 → gb18030 → 替换解码。"""
    cands = []
    if header_charset:
        cands.append(header_charset)
    m = re.search(r'content\s*=\s*["\'][^"\']*charset\s*=\s*["\']?\s*([a-zA-Z0-9._-]+)',
                  content_type or "", re.I)
    if m:
        cands.append(m.group(1))
    head = raw[:4096].decode("ascii", errors="ignore")
    m = re.search(r'<meta[^>]+charset\s*=\s*["\']?\s*([a-zA-Z0-9._-]+)', head, re.I)
    if m:
        cands.append(m.group(1))
    m = re.search(r'<meta[^>]+content\s*=\s*["\'][^"\']*charset\s*=\s*([a-zA-Z0-9._-]+)', head, re.I)
    if m:
        cands.append(m.group(1))

    def norm(c):
        c = str(c or "").strip().lower().strip('"\'')
        return "gb18030" if c in ("gb2312", "gbk", "gb18030", "x-gbk", "gb_2312-80") else c

    seen = set()
    for c in cands:
        c = norm(c)
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            return raw.decode(c), c
        except (LookupError, UnicodeDecodeError):
            continue
    for c in ("utf-8", "gb18030"):
        try:
            return raw.decode(c), c
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def fetch_html(url, allow_private=False, timeout=None, max_bytes=MAX_HTML_BYTES):
    """静态抓取 HTML：手动处理跳转，每一跳都做地址安全校验。"""
    cur = url
    redirects = []
    t0 = time.monotonic()
    host0 = urlsplit(url).hostname or ""
    _polite_wait(host0, allow_private)
    headers = {"User-Agent": UA, "Accept": ACCEPT, "Accept-Language": ACCEPT_LANGUAGE}
    with httpx.Client(follow_redirects=False, timeout=timeout or TIMEOUT, headers=headers) as client:
        for hop in range(MAX_REDIRECTS + 1):
            u = urlsplit(cur)
            port = u.port or (443 if u.scheme == "https" else 80)
            check_host(u.hostname or "", port, allow_private)
            try:
                with client.stream("GET", cur) as r:
                    status = r.status_code
                    if status in (301, 302, 303, 307, 308):
                        loc = r.headers.get("location")
                        if not loc:
                            raise ApiError("fetch_http_error", f"目标页面返回 {status} 但没有跳转地址", 502)
                        if hop >= MAX_REDIRECTS:
                            raise ApiError("too_many_redirects", f"页面跳转次数过多（超过 {MAX_REDIRECTS} 次），已停止", 502)
                        cur = normalize_url(urljoin(cur, loc))
                        redirects.append(cur)
                        continue
                    if status in (401, 403):
                        raise ApiError("fetch_http_error",
                                       f"目标页面拒绝访问（HTTP {status}），可能需要登录或存在反爬限制；可改用浏览器复制正文", 502)
                    if status == 404:
                        raise ApiError("fetch_http_error", "目标页面不存在（HTTP 404）", 502)
                    if status == 429:
                        raise ApiError("fetch_http_error", "目标站点限流（HTTP 429），请稍后再试", 502)
                    if status >= 400:
                        raise ApiError("fetch_http_error", f"目标页面返回错误（HTTP {status}）", 502)
                    ctype_full = r.headers.get("content-type") or ""
                    ctype = ctype_full.split(";")[0].strip().lower()
                    if ctype and ctype not in ALLOWED_CONTENT_TYPES:
                        raise ApiError("unsupported_content",
                                       f"暂只支持 HTML 网页（该地址返回 {ctype}）；PDF / 图片等文件类型将在后续迭代支持", 415)
                    chunks, total = [], 0
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise ApiError("page_too_large",
                                           f"页面体积超过 {max_bytes // 1024 // 1024} MB 上限，已停止抓取", 413)
                        chunks.append(chunk)
                    raw = b"".join(chunks)
                    if not raw.strip():
                        raise ApiError("extract_failed", "目标页面返回了空内容", 422)
                    html, enc = decode_html(raw, r.charset_encoding, ctype_full)
                    elapsed = int((time.monotonic() - t0) * 1000)
                    return FetchedPage(url=url, final_url=cur, status=status, content_type=ctype or "text/html",
                                       encoding=enc, html=html, raw_bytes=len(raw),
                                       html_sha256="sha256:" + hashlib.sha256(raw).hexdigest(),
                                       elapsed_ms=elapsed, redirects=redirects, fetched_at=now_iso())
            except httpx.InvalidURL as e:
                raise ApiError("bad_url", "链接格式不正确：" + str(e)[:80], 400)
            except httpx.TimeoutException:
                raise ApiError("fetch_timeout", "抓取超时（15 秒），目标站点响应过慢或不可达", 504)
            except httpx.HTTPError as e:
                raise ApiError("fetch_failed", f"抓取失败：{e.__class__.__name__}", 502)
    raise ApiError("too_many_redirects", f"页面跳转次数过多（超过 {MAX_REDIRECTS} 次），已停止", 502)


# ---------------- 正文抽取 ----------------

def _clean_md(md):
    lines = [ln.rstrip() for ln in md.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out, blank = [], 0
    for ln in lines:
        if not ln.strip():
            blank += 1
            if blank <= 2:
                out.append("")
        else:
            blank = 0
            out.append(ln)
    return "\n".join(out).strip()


def _fallback_title(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.I | re.S)
    if m:
        t = re.sub(r"<[^>]+>", "", m.group(1))
        t = re.sub(r"\s+", " ", unescape(t)).strip()
        if t:
            return t
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html or "", re.I | re.S)
    if m:
        t = re.sub(r"<[^>]+>", "", m.group(1))
        t = re.sub(r"\s+", " ", unescape(t)).strip()
        if t:
            return t
    return ""


def extract_article(html, final_url):
    """用 trafilatura 选正文区并转 Markdown；抽取不到足够正文时抛 extract_failed。"""
    if trafilatura is None:
        raise ApiError("extractor_missing", "缺少正文抽取依赖 trafilatura：请先执行 pip install -r app/requirements.txt", 500)
    host = urlsplit(final_url).hostname or ""
    meta = None
    try:
        meta = trafilatura.extract_metadata(html, default_url=final_url)
    except Exception:
        meta = None
    md = None
    for kwargs in (dict(), dict(favor_recall=True)):
        try:
            cand = trafilatura.extract(html, url=final_url, output_format="markdown",
                                       include_comments=False, include_tables=True,
                                       include_links=False, include_images=False,
                                       deduplicate=True, **kwargs)
        except Exception:
            cand = None
        if cand and len(cand.strip()) >= MIN_CONTENT_CHARS:
            md = cand
            break
    if not md:
        raise ApiError("extract_failed",
                       "未能从页面中抽取到正文（可能需要登录、由脚本动态渲染，或正文过短）；可改用浏览器复制正文后粘贴入库", 422)
    md = _clean_md(md)

    def _attr(name):
        v = getattr(meta, name, None) if meta is not None else None
        return (v or "").strip() if isinstance(v, str) else ""

    title = re.sub(r"\s+", " ", _attr("title") or _fallback_title(html) or host).strip()[:MAX_TITLE_LEN]
    site = re.sub(r"\s+", " ", _attr("sitename") or host).strip()[:120]
    author = _attr("author")[:60]
    date = _attr("date")[:32]
    desc = re.sub(r"\s+", " ", _attr("description"))[:200]
    version = getattr(trafilatura, "__version__", "?")
    return Article(title=title or "未命名网页", site=site or host, author=author, date=date,
                   description=desc, markdown=md, char_count=len(md), extractor=f"trafilatura {version}")


def build_body(page, article):
    """正文.md 正文区：顶部保留出处与抓取时间，紧接抽取后的 Markdown。"""
    head = f"> 来源：{page.final_url}  \n> 站点：{article.site} · 抓取时间：{page.fetched_at}  "
    return head + "\n\n" + article.markdown


# ---------------- 入库编排 ----------------

def capture_web(core, cfg, *, url, library_id=None, category=None, topic=None, tags=None):
    """抓取一个网页并入库。返回 {ok, item, capture}。网络 I/O 全程不持锁。"""
    allow_private = bool(getattr(cfg, "allow_private_fetch", False))
    norm = normalize_url(url)
    host = urlsplit(norm).hostname or ""

    # ① 出站策略（锁内：库策略 + 总开关 + 写日志），通过后才允许联网
    with core.lock:
        lib_id = library_id or core.current_library()
        reg = core._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        eff = core.effective_egress(lib_id)
        settings = core.get_settings()
        if eff["mode"] != "standard":
            core.log("egress_blocked", f"拒绝出网抓取：敏感库「{entry['name']}」· 目标主机 {host}（未访问）",
                     {"library_id": lib_id, "purpose": "web_fetch", "code": "library_sensitive", "url_host": host})
            raise ApiError("library_sensitive",
                           f"敏感库「{entry['name']}」禁止出网抓取：链接不会被访问；请切换到通用库，或改用本地文件 / 粘贴文本导入", 403)
        if not settings.get("outbound_enabled"):
            core.log("egress_blocked", f"拒绝出网抓取：出站网络请求总开关未开启 · 目标主机 {host}（未访问）",
                     {"library_id": lib_id, "purpose": "web_fetch", "code": "outbound_disabled", "url_host": host})
            raise ApiError("outbound_disabled",
                           "「出站网络请求」总开关当前为关闭状态，未访问外部页面；请先在设置中开启（或点「开启出站并抓取」）", 403)
        core.log("web_fetch_start", f"开始抓取网页：{host}", {"url_host": host, "url": norm, "library_id": lib_id})

    t0 = time.monotonic()
    try:
        if not robots_allowed(norm, allow_private=allow_private):
            raise ApiError("robots_disallowed", "目标站点的 robots.txt 不允许抓取该页面；可改用浏览器打开后复制正文", 403)
        page = fetch_html(norm, allow_private=allow_private)
        article = extract_article(page.html, page.final_url)
    except ApiError as e:
        elapsed = int((time.monotonic() - t0) * 1000)
        with core.lock:
            core.log("web_fetch_done", f"抓取失败：{host}（{e.code}）",
                     {"url_host": host, "url": norm, "ok": False, "error": e.code, "elapsed_ms": elapsed})
        raise

    captured_at = page.fetched_at
    body = build_body(page, article)
    rel_snapshot = "扩展/原始页面.html"
    rel_meta = "扩展/抓取信息.json"
    capture_meta = {
        "schema_version": "1.0",
        "url": norm,
        "final_url": page.final_url,
        "url_host": host,
        "http_status": page.status,
        "content_type": page.content_type,
        "encoding_used": page.encoding,
        "redirects": page.redirects,
        "fetched_at": captured_at,
        "elapsed_ms": page.elapsed_ms,
        "bytes": page.raw_bytes,
        "html_sha256": page.html_sha256,
        "title": article.title,
        "site": article.site,
        "author": article.author,
        "published_at": article.date,
        "description": article.description,
        "char_count": article.char_count,
        "extractor": article.extractor,
        "user_agent": UA,
        "snapshot_file": rel_snapshot,
    }
    source = {"kind": "url", "label": page.final_url[:120], "url": page.final_url,
              "site": article.site, "captured_at": captured_at}
    if article.author:
        source["author"] = article.author
    if article.date:
        source["published_at"] = article.date

    cat = (category.strip() if isinstance(category, str) else "") or DEFAULT_CATEGORY
    top = (topic.strip() if isinstance(topic, str) else "") or (article.site or DEFAULT_TOPIC)

    with core.lock:
        item = core.create_item(
            lib_id, article.title, body, cat, top, tags, type="web", source=source,
            extras={rel_snapshot: page.html,
                    rel_meta: json.dumps(capture_meta, ensure_ascii=False, indent=2) + "\n"},
            event_action="capture",
            event_detail={"url": page.final_url, "http_status": page.status, "bytes": page.raw_bytes,
                          "html_sha256": page.html_sha256, "extractor": article.extractor,
                          "captured_at": captured_at},
        )
        core.log("web_fetch_done",
                 f"抓取完成：{host}（{page.raw_bytes / 1024:.0f} KB，{page.elapsed_ms} ms，正文 {article.char_count} 字）",
                 {"url_host": host, "url": norm, "final_url": page.final_url, "ok": True, "status": page.status,
                  "page_type": "article", "render_mode": "static", "bytes": page.raw_bytes,
                  "elapsed_ms": page.elapsed_ms, "chars": article.char_count, "extractor": article.extractor})
        core.log("import_commit", f"网页抓取入库：「{article.title}」 ← {host}",
                 {"item_id": item["id"], "library_id": lib_id, "url_host": host,
                  "source_url": page.final_url, "via": "web_capture"})
    return {"ok": True, "item": item,
            "capture": {**capture_meta, "snapshot_file": rel_snapshot, "meta_file": rel_meta}}
