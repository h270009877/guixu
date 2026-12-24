# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 外部采集（M3：多类型文档 / 图片本地化 / 同 URL 去重 / 批量队列 / 混合内容按章节拆分；M6.6：按嗅探模块勾选抽取 + 文档附件；M6.7：入库段抽成共享函数供浏览器插件复用）。

流程（对齐《外部采集与混合内容拆分设计方案》§7.2 / §7.4 / §8 / §9 的 M3 子集）：
  1. URL 归一化（补协议、去 utm_* 跟踪参数、去片段）
  2. 同 URL 去重（本地查询 source.url，不联网）：默认跳过并返回已有条目信息；on_duplicate=new 才新建
  3. 出站策略检查：敏感库拒绝；出站网络请求总开关关闭拒绝（均写 egress_blocked，未访问目标）
  4. robots.txt 检查（禁止则不抓）
  5. 静态抓取：仅 http/https；SSRF 防护（每次跳转都校验解析地址为公网）；超时 15s；最多 5 次跳转；
     只接收 HTML / PDF / DOCX / XLSX / PPTX / TXT；编码探测（响应头 → meta → utf-8 → gb18030）
  6. 内容抽取：
     - HTML：trafilatura 选主内容区、去导航/评论/广告 → Markdown（可保留正文图片，下载到 附件/assets/）
     - PDF：pypdf 逐页抽文字；DOCX/XLSX/PPTX：标准库 zipfile + XML 解析；TXT：编码探测后直读
  7. 混合内容按 `## ` 章节拆为元素（可选）：清单 elements[] + 元素/ 子目录（各自 内容.md/版本/日志）+ 元素索引
  8. 入库：正文.md + 扩展/原始页面.html（或 扩展/原始文件.<ext>）+ 扩展/抓取信息.json + 条目日志 + 软件日志
  9. 按模块勾选抽取（M6.6，可选 module_ids）：只取勾选的页面模块拼 Markdown；勾中的内嵌 PDF / Markdown / Office
     附件最多再下载 5 个并追加为「附件：xxx」小节（失败只记报告不阻断入库）；空选 400 / 未知编号 409 modules_mismatch

明确不做（留给后续里程碑）：JS 动态渲染、OCR、视频/音频转写（视频 / 音频本体可随正文下载到 附件/assets/）。
（合规 16 项预览已在 M2 实现，见 routers/compliance.py；采集流不强制复核合规，见操作流程图 R4，勿再当作“不做”。）
"""
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.robotparser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import httpx

from core import ApiError, now_iso
from services import page_modules

try:
    import trafilatura
except ImportError:                                    # 缺依赖时在抽取步骤给出可读报错
    trafilatura = None

try:
    import pypdf
except ImportError:
    pypdf = None

UA_TOKEN = "Guixu"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36 Guixu/0.9")
ACCEPT = "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,*/*;q=0.5"
ACCEPT_LANGUAGE = "zh-CN,zh;q=0.9,en;q=0.6"
HTML_CONTENT_TYPES = ("text/html", "application/xhtml+xml")
DOC_CONTENT_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/markdown": "txt",
    "text/x-markdown": "txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
}
ALLOWED_CONTENT_TYPES = HTML_CONTENT_TYPES + tuple(DOC_CONTENT_TYPES)   # 兼容旧引用
_EXT_KIND = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx",
             ".txt": "txt", ".md": "txt", ".csv": "txt", ".log": "txt"}
KIND_LABEL = {"html": "HTML 网页", "pdf": "PDF 文档", "docx": "Word 文档",
              "xlsx": "Excel 表格", "pptx": "PowerPoint 演示", "txt": "纯文本"}
KIND_EXT = {"html": "html", "pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "pptx": "pptx", "txt": "txt"}
IMAGE_MIME_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif",
                  "image/webp": "webp", "image/bmp": "bmp", "image/avif": "avif"}
IMG_EXT_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                ".webp": "image/webp", ".bmp": "image/bmp", ".avif": "image/avif"}
# 视频 / 音频（v0.9.0 补全：正文内的「[视频：文件.mp4](url)」链接一并下载到 附件/assets/）
MEDIA_MIME_EXT = {"video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov",
                  "video/x-m4v": "m4v", "video/ogg": "ogv",
                  "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac",
                  "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg", "audio/flac": "flac"}
MEDIA_EXT_MIME = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
                  ".m4v": "video/mp4", ".ogv": "video/ogg",
                  ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
                  ".wav": "audio/wav", ".ogg": "audio/ogg", ".flac": "audio/flac"}

MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_DOC_BYTES = 20 * 1024 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_MEDIA_BYTES = 60 * 1024 * 1024
MAX_ROBOTS_BYTES = 256 * 1024
MAX_REDIRECTS = 5
MAX_URL_LEN = 2048
MAX_TITLE_LEN = 120
MAX_IMAGES = 200                         # 单页最多本地化 200 张正文图片（设计图集常 50–100+ 张）
MAX_MEDIA = 8                            # 单页最多本地化 8 个视频 / 音频文件
MAX_ASSET_WORKERS = 6                    # 资源并发下载线程数
MIN_CONTENT_CHARS = 80                   # HTML 正文短于该值视为抽取失败（登录墙 / 纯脚本页 / 空页）
MIN_DOC_CHARS = 20                       # 文档/纯文本抽取文字下限（去空白）
TIMEOUT = httpx.Timeout(15.0, connect=5.0)
ASSET_TIMEOUT = httpx.Timeout(10.0, connect=4.0)
MEDIA_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
MIN_HOST_GAP = 1.0                       # 同域名两次抓取间隔（礼貌抓取）
ROBOTS_TTL = 3600.0

DEFAULT_CATEGORY = "阅读剪藏"
DEFAULT_TOPIC = "网页剪藏"
MAX_BATCH_URLS = 30

_polite_lock = threading.Lock()
_last_fetch_at = {}
_robots_lock = threading.Lock()
_robots_cache = {}                        # origin -> (expires_at, RobotFileParser | None)

_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_MD_MEDIA_RE = re.compile(r"\[((?:视频|音频)[^\]\n]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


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
    kind: str = "html"
    raw: bytes = b""
    filename: str = ""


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
    meta: dict = field(default_factory=dict)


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


# ---------------- 编码与类型识别 ----------------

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


def kind_of(ctype, url=""):
    """按 Content-Type（必要时结合扩展名）识别受支持的内容大类；不支持返回 None。"""
    ctype = (ctype or "").split(";")[0].strip().lower()
    if ctype in HTML_CONTENT_TYPES:
        return "html"
    if ctype in DOC_CONTENT_TYPES:
        return DOC_CONTENT_TYPES[ctype]
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    if ctype in ("", "application/octet-stream", "binary/octet-stream", "application/x-download",
                 "application/force-download"):
        if ext in _EXT_KIND:
            return _EXT_KIND[ext]
        if ext in (".html", ".htm", ".xhtml"):
            return "html"
        return "html" if ctype == "" else None
    return None


# ---------------- 抓取 ----------------

def fetch_url(url, allow_private=False, timeout=None, max_bytes=None):
    """静态抓取：手动处理跳转，每一跳都做地址安全校验；按内容类型分派 HTML / PDF / Office / TXT。"""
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
                    kind = kind_of(ctype, cur)
                    if not kind:
                        raise ApiError("unsupported_content",
                                       f"暂只支持 HTML 网页、PDF、Office（DOCX/XLSX/PPTX）与 TXT 文本（该地址返回 {ctype or '未知类型'}）", 415)
                    limit = max_bytes or (MAX_HTML_BYTES if kind in ("html", "txt") else MAX_DOC_BYTES)
                    chunks, total = [], 0
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > limit:
                            raise ApiError("page_too_large",
                                           f"内容体积超过 {limit // 1024 // 1024} MB 上限，已停止抓取", 413)
                        chunks.append(chunk)
                    raw = b"".join(chunks)
                    if not raw.strip():
                        raise ApiError("extract_failed", "目标页面返回了空内容", 422)
                    if kind in ("html", "txt"):
                        html, enc = decode_html(raw, r.charset_encoding, ctype_full)
                    else:
                        html, enc = "", (r.charset_encoding or "")
                    elapsed = int((time.monotonic() - t0) * 1000)
                    fname = os.path.basename(urlsplit(cur).path) or ""
                    return FetchedPage(url=url, final_url=cur, status=status,
                                       content_type=ctype or ("text/html" if kind == "html" else "application/octet-stream"),
                                       encoding=enc, html=html, raw_bytes=len(raw),
                                       html_sha256="sha256:" + hashlib.sha256(raw).hexdigest(),
                                       elapsed_ms=elapsed, redirects=redirects, fetched_at=now_iso(),
                                       kind=kind, raw=raw, filename=fname)
            except httpx.InvalidURL as e:
                raise ApiError("bad_url", "链接格式不正确：" + str(e)[:80], 400)
            except httpx.TimeoutException:
                raise ApiError("fetch_timeout", "抓取超时（15 秒），目标站点响应过慢或不可达", 504)
            except httpx.HTTPError as e:
                raise ApiError("fetch_failed", f"抓取失败：{e.__class__.__name__}", 502)
    raise ApiError("too_many_redirects", f"页面跳转次数过多（超过 {MAX_REDIRECTS} 次），已停止", 502)


def fetch_html(url, allow_private=False, timeout=None, max_bytes=MAX_HTML_BYTES):
    """兼容旧入口：抓取一个地址（M3 起按内容类型识别 HTML / PDF / Office / TXT）。"""
    return fetch_url(url, allow_private=allow_private, timeout=timeout, max_bytes=max_bytes)


def _fetch_asset(url, allow_private=False, max_bytes=MAX_IMAGE_BYTES, timeout=None, referer="", media=False):
    """轻量二进制下载（图片 / 视频 / 音频等资源）：逐跳地址校验，返回 (final_url, status, ctype, raw)。"""
    cur = url
    headers = {"User-Agent": UA, "Referer": referer or "/",
               "Accept": ("*/*" if media else "image/avif,image/webp,image/png,image/*;q=0.8,*/*;q=0.5")}
    with httpx.Client(follow_redirects=False, timeout=timeout or ASSET_TIMEOUT, headers=headers) as client:
        for hop in range(MAX_REDIRECTS + 1):
            u = urlsplit(cur)
            port = u.port or (443 if u.scheme == "https" else 80)
            check_host(u.hostname or "", port, allow_private)
            try:
                with client.stream("GET", cur) as r:
                    if r.status_code in (301, 302, 303, 307, 308):
                        loc = r.headers.get("location")
                        if not loc or hop >= MAX_REDIRECTS:
                            raise ApiError("too_many_redirects", "资源跳转次数过多", 502)
                        cur = normalize_url(urljoin(cur, loc))
                        continue
                    if r.status_code >= 400:
                        raise ApiError("fetch_http_error", f"HTTP {r.status_code}", 502)
                    ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                    chunks, total = [], 0
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise ApiError("asset_too_large", f"超过 {max_bytes // 1024 // 1024} MB 上限", 413)
                        chunks.append(chunk)
                    raw = b"".join(chunks)
                    if not raw:
                        raise ApiError("extract_failed", "资源为空", 422)
                    return cur, r.status_code, ctype, raw
            except httpx.TimeoutException:
                raise ApiError("fetch_timeout", "资源下载超时", 504)
            except httpx.HTTPError as e:
                raise ApiError("fetch_failed", f"资源下载失败：{e.__class__.__name__}", 502)
    raise ApiError("too_many_redirects", "资源跳转次数过多", 502)


# ---------------- HTML 正文抽取 ----------------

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


def extract_article(html, final_url, include_images=False):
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
                                       include_links=False, include_images=bool(include_images),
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
                   description=desc, markdown=md, char_count=len(md), extractor=f"trafilatura {version}",
                   meta={"doc_kind": "html"})


# ---------------- 文档抽取（PDF / DOCX / XLSX / PPTX / TXT） ----------------

def _base_title(page, meta_title=""):
    t = re.sub(r"\s+", " ", meta_title or "").strip()
    if not t:
        fn = unescape(page.filename or "")
        t = os.path.splitext(fn)[0] or (urlsplit(page.final_url).hostname or "未命名文档")
        t = re.sub(r"[_]+", " ", t).strip()
    return t[:MAX_TITLE_LEN] or "未命名文档"


def _non_ws_len(text):
    return len(re.sub(r"\s+", "", text or ""))


def extract_pdf(page):
    if pypdf is None:
        raise ApiError("extractor_missing", "缺少 PDF 解析依赖 pypdf：请先执行 pip install -r app/requirements.txt", 500)
    try:
        reader = pypdf.PdfReader(io.BytesIO(page.raw))
        page_count = len(reader.pages)
        texts = []
        for pg in reader.pages:
            try:
                t = pg.extract_text() or ""
            except Exception:
                t = ""
            t = "\n".join(ln.rstrip() for ln in t.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
            if t:
                texts.append(t)
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("extract_failed", f"PDF 文件无法解析（可能已损坏或加密）：{str(e)[:60]}", 422)
    text = "\n\n".join(texts).strip()
    if _non_ws_len(text) < MIN_DOC_CHARS:
        raise ApiError("extract_failed",
                       "未能从 PDF 中抽取到文字（可能是扫描件 / 图片型 PDF，需要先做 OCR）；可复制正文后粘贴入库", 422)
    md = _clean_md(text)
    meta_title, author = "", ""
    try:
        info = reader.metadata
        if info:
            meta_title = str(info.get("/Title") or "").strip()
            author = str(info.get("/Author") or "").strip()[:60]
    except Exception:
        pass
    host = urlsplit(page.final_url).hostname or ""
    ver = getattr(pypdf, "__version__", "?")
    return Article(title=_base_title(page, meta_title), site=host, author=author, date="", description="",
                   markdown=md, char_count=len(md), extractor=f"pypdf {ver}",
                   meta={"doc_kind": "pdf", "pages": page_count, "text_pages": len(texts)})


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _docx_para_text(p):
    out = []
    for node in p.iter():
        if node.tag == _W_NS + "t":
            out.append(node.text or "")
        elif node.tag == _W_NS + "tab":
            out.append(" ")
        elif node.tag == _W_NS + "br":
            out.append("\n")
    return "".join(out).strip()


def extract_docx(page):
    try:
        with zipfile.ZipFile(io.BytesIO(page.raw)) as z:
            names = set(z.namelist())
            if "word/document.xml" not in names:
                raise ValueError("缺少 word/document.xml")
            root = ET.fromstring(z.read("word/document.xml"))
    except Exception as e:
        raise ApiError("extract_failed", f"Word 文档无法解析（可能已损坏或不是 .docx）：{str(e)[:60]}", 422)
    body_el = root.find(_W_NS + "body")
    blocks, paras, tables = [], 0, 0
    children = list(body_el) if body_el is not None else []
    for el in children:
        if el.tag == _W_NS + "p":
            txt = _docx_para_text(el)
            if not txt:
                continue
            paras += 1
            style = ""
            ppr = el.find(_W_NS + "pPr")
            if ppr is not None:
                ps = ppr.find(_W_NS + "pStyle")
                if ps is not None:
                    style = ps.get(_W_NS + "val") or ""
            m = re.match(r"Heading\s*(\d)", style, re.I)
            if m:
                blocks.append("#" * min(6, max(1, int(m.group(1)))) + " " + txt.replace("\n", " "))
            elif style.lower() == "title":
                blocks.append("# " + txt.replace("\n", " "))
            else:
                blocks.append(txt)
        elif el.tag == _W_NS + "tbl":
            rows = []
            for tr in el.findall(_W_NS + "tr"):
                cells = []
                for tc in tr.findall(_W_NS + "tc"):
                    ct = " ".join(_docx_para_text(p) for p in tc.findall(_W_NS + "p")).strip().replace("|", "\\|")
                    cells.append(ct)
                if cells:
                    rows.append(cells)
            if rows:
                tables += 1
                width = max(len(r) for r in rows)
                lines = []
                for i, r in enumerate(rows):
                    r = r + [""] * (width - len(r))
                    lines.append("| " + " | ".join(r) + " |")
                    if i == 0:
                        lines.append("| " + " | ".join(["---"] * width) + " |")
                blocks.append("\n".join(lines))
    text = "\n\n".join(blocks).strip()
    if _non_ws_len(text) < MIN_DOC_CHARS:
        raise ApiError("extract_failed", "未能从 Word 文档中抽取到文字（文档可能为空）", 422)
    md = _clean_md(text)
    host = urlsplit(page.final_url).hostname or ""
    return Article(title=_base_title(page), site=host, author="", date="", description="",
                   markdown=md, char_count=len(md), extractor="builtin-docx",
                   meta={"doc_kind": "docx", "paragraphs": paras, "tables": tables})


def extract_xlsx(page):
    try:
        with zipfile.ZipFile(io.BytesIO(page.raw)) as z:
            names = set(z.namelist())
            shared = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in sroot.findall(_S_NS + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(_S_NS + "t")))
            sheets = []
            try:
                wb = ET.fromstring(z.read("xl/workbook.xml"))
                rels = {}
                if "xl/_rels/workbook.xml.rels" in names:
                    rr = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
                    for rel in rr:
                        rels[rel.get("Id")] = rel.get("Target") or ""
                for sh in wb.iter(_S_NS + "sheet"):
                    nm = sh.get("name") or "Sheet"
                    rid = sh.get(_R_NS + "id") or sh.get("id") or ""
                    tgt = str(rels.get(rid, "")).lstrip("/")
                    if tgt and not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    if tgt:
                        sheets.append((nm, tgt))
            except Exception:
                sheets = []
            if not sheets:
                ws = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
                sheets = [(f"Sheet{i + 1}", n) for i, n in enumerate(ws)]
            if not sheets:
                raise ValueError("缺少工作表")
            blocks, total_rows = [], 0
            for nm, sp in sheets:
                if sp not in names:
                    continue
                root = ET.fromstring(z.read(sp))
                rows = []
                for row in root.iter(_S_NS + "row"):
                    vals = []
                    for c in row.findall(_S_NS + "c"):
                        t = c.get("t") or ""
                        v = c.find(_S_NS + "v")
                        isel = c.find(_S_NS + "is")
                        if t == "s" and v is not None:
                            try:
                                val = shared[int(v.text)]
                            except Exception:
                                val = ""
                        elif t == "inlineStr" and isel is not None:
                            val = "".join(x.text or "" for x in isel.iter(_S_NS + "t"))
                        else:
                            val = (v.text or "") if v is not None else ""
                        vals.append(str(val).replace("\n", " ").replace("|", "\\|").strip())
                    while vals and not vals[-1]:
                        vals.pop()
                    if vals:
                        rows.append(vals)
                if not rows:
                    continue
                total_rows += len(rows)
                width = min(30, max(len(r) for r in rows))
                lines = [f"## {nm}"]
                for i, r in enumerate(rows[:500]):
                    r = r + [""] * (width - len(r))
                    lines.append("| " + " | ".join(r[:width]) + " |")
                    if i == 0:
                        lines.append("| " + " | ".join(["---"] * width) + " |")
                blocks.append("\n".join(lines))
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("extract_failed", f"Excel 表格无法解析（可能已损坏或不是 .xlsx）：{str(e)[:60]}", 422)
    text = "\n\n".join(blocks).strip()
    if _non_ws_len(text) < MIN_DOC_CHARS:
        raise ApiError("extract_failed", "未能从 Excel 表格中抽取到内容（表格可能为空）", 422)
    md = _clean_md(text)
    host = urlsplit(page.final_url).hostname or ""
    return Article(title=_base_title(page), site=host, author="", date="", description="",
                   markdown=md, char_count=len(md), extractor="builtin-xlsx",
                   meta={"doc_kind": "xlsx", "sheets": len(blocks), "rows": total_rows})


def extract_pptx(page):
    try:
        with zipfile.ZipFile(io.BytesIO(page.raw)) as z:
            names = z.namelist()
            slides = []
            for n in names:
                m = re.match(r"ppt/slides/slide(\d+)\.xml$", n)
                if m:
                    slides.append((int(m.group(1)), n))
            slides.sort()
            if not slides:
                raise ValueError("缺少幻灯片")
            blocks = []
            for num, sp in slides:
                root = ET.fromstring(z.read(sp))
                paras = []
                for p in root.iter(_A_NS + "p"):
                    t = "".join(x.text or "" for x in p.iter(_A_NS + "t")).strip()
                    if t:
                        paras.append(t)
                if paras:
                    blocks.append(f"## 幻灯片 {num}\n\n" + "\n\n".join(paras))
    except ApiError:
        raise
    except Exception as e:
        raise ApiError("extract_failed", f"PowerPoint 演示无法解析（可能已损坏或不是 .pptx）：{str(e)[:60]}", 422)
    text = "\n\n".join(blocks).strip()
    if _non_ws_len(text) < MIN_DOC_CHARS:
        raise ApiError("extract_failed", "未能从 PowerPoint 演示中抽取到文字（演示可能为空）", 422)
    md = _clean_md(text)
    host = urlsplit(page.final_url).hostname or ""
    return Article(title=_base_title(page), site=host, author="", date="", description="",
                   markdown=md, char_count=len(md), extractor="builtin-pptx",
                   meta={"doc_kind": "pptx", "slides": len(blocks)})


def extract_txt(page):
    text = (page.html or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if _non_ws_len(text) < MIN_DOC_CHARS:
        raise ApiError("extract_failed", "文本内容过短（少于 20 字），未入库", 422)
    md = _clean_md(text)
    host = urlsplit(page.final_url).hostname or ""
    return Article(title=_base_title(page), site=host, author="", date="", description="",
                   markdown=md, char_count=len(md), extractor="plain-text",
                   meta={"doc_kind": "txt", "encoding": page.encoding})


def extract_document(page, include_images=False):
    """按内容大类分派抽取器：html → trafilatura；pdf/docx/xlsx/pptx/txt → 各自抽取函数。"""
    kind = page.kind or "html"
    if kind == "html":
        return extract_article(page.html, page.final_url, include_images=include_images)
    if kind == "pdf":
        return extract_pdf(page)
    if kind == "docx":
        return extract_docx(page)
    if kind == "xlsx":
        return extract_xlsx(page)
    if kind == "pptx":
        return extract_pptx(page)
    if kind == "txt":
        return extract_txt(page)
    raise ApiError("unsupported_content", f"不支持的内容类型：{kind}", 415)


def build_body(page, article):
    """正文.md 正文区：顶部保留出处与抓取时间（文档类追加文件类型行），紧接抽取后的 Markdown。"""
    head = f"> 来源：{page.final_url}  \n> 站点：{article.site} · 抓取时间：{page.fetched_at}  "
    if (page.kind or "html") != "html":
        label = KIND_LABEL.get(page.kind, page.kind)
        m = article.meta or {}
        if page.kind == "pdf" and m.get("pages"):
            label += f" · 共 {m['pages']} 页"
        elif page.kind == "docx":
            label += f" · {m.get('paragraphs', 0)} 段" + (f" · {m['tables']} 表" if m.get("tables") else "")
        elif page.kind == "xlsx":
            label += f" · {m.get('sheets', 0)} 个工作表"
        elif page.kind == "pptx":
            label += f" · {m.get('slides', 0)} 页幻灯片"
        head += f"\n> 文件类型：{label}  "
    return head + "\n\n" + article.markdown


# ---------------- 正文图片 / 视频本地化 ----------------

def _localize_asset_job(kind, absu, base_url, allow_private=False):
    """下载单个资源并分类；不抛异常，返回 {ok, rel?, reason?}。图片与音视频分别套用体积 / 类型上限。"""
    try:
        if kind == "media":
            final, _status, ctype, raw = _fetch_asset(
                absu, allow_private=allow_private, max_bytes=MAX_MEDIA_BYTES, timeout=MEDIA_TIMEOUT,
                referer=base_url, media=True)
        else:
            final, _status, ctype, raw = _fetch_asset(
                absu, allow_private=allow_private, referer=base_url)
    except ApiError as e:
        return {"ok": False, "reason": e.code}
    if kind == "media":
        if not ctype:
            ctype = MEDIA_EXT_MIME.get(os.path.splitext(urlsplit(final).path)[1].lower(), "")
        ext = MEDIA_MIME_EXT.get(ctype)
        if not ext and ctype in ("", "application/octet-stream", "binary/octet-stream"):
            ext = os.path.splitext(urlsplit(final).path)[1].lower().lstrip(".")
            if ("." + ext) not in MEDIA_EXT_MIME:
                ext = ""
            else:
                ctype = MEDIA_EXT_MIME["." + ext]
        if not ext:
            return {"ok": False, "reason": f"not_media:{ctype or 'unknown'}"}
    else:
        if not ctype:
            ctype = IMG_EXT_MIME.get(os.path.splitext(urlsplit(final).path)[1].lower(), "")
        ext = IMAGE_MIME_EXT.get(ctype)
        if not ext:
            return {"ok": False, "reason": f"not_image:{ctype or 'unknown'}"}
    digest = hashlib.sha256(raw).hexdigest()
    rel = f"附件/assets/{digest[:16]}.{ext}"
    return {"ok": True, "rel": rel, "raw": raw, "bytes": len(raw), "mime": ctype,
            "sha256": "sha256:" + digest, "url": absu}


def localize_markdown_images(markdown, base_url, allow_private=False):
    """把 Markdown 中的远程图片与视频 / 音频下载到 附件/assets/<sha16>.<ext> 并改写为相对路径。
    返回 (新正文, extras{相对路径: bytes}, 报告)；单个资源失败不影响入库，保留原链接并记入报告。
    资源是页面子资源（浏览器加载资源时不看 robots.txt），这里只做地址安全校验（SSRF 防护）。"""
    text = markdown or ""
    report = {"total": 0, "localized": 0, "failed": [], "skipped": [], "files": [],
              "media": {"total": 0, "localized": 0, "failed": [], "skipped": [], "files": []}}
    extras = {}
    img_jobs, media_jobs = [], []
    img_seen, media_seen = set(), set()

    for m in _MD_IMG_RE.finditer(text):
        src = m.group(2)
        report["total"] += 1
        try:
            absu = normalize_url(urljoin(base_url, unescape(src)))
        except ApiError as e:
            report["failed"].append({"url": src[:200], "reason": e.code})
            continue
        if absu in img_seen:
            continue
        img_seen.add(absu)
        if len(img_jobs) >= MAX_IMAGES:
            report["skipped"].append({"url": absu[:200], "reason": "max_images"})
        else:
            img_jobs.append(absu)

    for m in _MD_MEDIA_RE.finditer(text):
        src = m.group(2)
        ext0 = os.path.splitext(urlsplit(unescape(src)).path)[1].lower()
        if ext0 not in MEDIA_EXT_MIME:
            continue                                  # 只处理指向真实媒体文件的「视频 / 音频」链接
        report["media"]["total"] += 1
        try:
            absu = normalize_url(urljoin(base_url, unescape(src)))
        except ApiError as e:
            report["media"]["failed"].append({"url": src[:200], "reason": e.code})
            continue
        if absu in media_seen:
            continue
        media_seen.add(absu)
        if len(media_jobs) >= MAX_MEDIA:
            report["media"]["skipped"].append({"url": absu[:200], "reason": "max_media"})
        else:
            media_jobs.append(absu)

    results = {}
    jobs = [("image", u) for u in img_jobs] + [("media", u) for u in media_jobs]
    if jobs:
        with ThreadPoolExecutor(max_workers=min(MAX_ASSET_WORKERS, len(jobs))) as pool:
            futs = {pool.submit(_localize_asset_job, kind, u, base_url, allow_private): (kind, u)
                    for kind, u in jobs}
            for fut, (kind, u) in futs.items():
                try:
                    results[(kind, u)] = fut.result()
                except Exception as e:                  # 兜底：单资源异常不影响入库
                    results[(kind, u)] = {"ok": False, "reason": f"fetch_failed:{e.__class__.__name__}"}

    mapping = {}
    for u in img_jobs:
        r = results.get(("image", u)) or {"ok": False, "reason": "fetch_failed"}
        if r.get("ok"):
            rel = r["rel"]
            if rel not in extras:
                extras[rel] = r["raw"]
                report["files"].append({"url": u[:300], "path": rel, "bytes": r["bytes"], "mime": r["mime"],
                                        "sha256": r["sha256"]})
            mapping[u] = rel
            report["localized"] += 1
        else:
            report["failed"].append({"url": u[:200], "reason": r.get("reason") or "fetch_failed"})
    for u in media_jobs:
        r = results.get(("media", u)) or {"ok": False, "reason": "fetch_failed"}
        if r.get("ok"):
            rel = r["rel"]
            if rel not in extras:
                extras[rel] = r["raw"]
                report["media"]["files"].append({"url": u[:300], "path": rel, "bytes": r["bytes"],
                                                 "mime": r["mime"], "sha256": r["sha256"]})
            mapping[u] = rel
            report["media"]["localized"] += 1
        else:
            report["media"]["failed"].append({"url": u[:200], "reason": r.get("reason") or "fetch_failed"})

    def _abs_of(src):
        try:
            return normalize_url(urljoin(base_url, unescape(src)))
        except ApiError:
            return None

    def repl_img(m):
        rel = mapping.get(_abs_of(m.group(2)))
        return f"![{m.group(1)}]({rel})" if rel else m.group(0)

    def repl_media(m):
        rel = mapping.get(_abs_of(m.group(2)))
        return f"[{m.group(1)}]({rel})" if rel else m.group(0)

    report["localized"] = sum(1 for m in _MD_IMG_RE.finditer(text) if mapping.get(_abs_of(m.group(2))))
    report["media"]["localized"] = sum(1 for m in _MD_MEDIA_RE.finditer(text)
                                       if mapping.get(_abs_of(m.group(2))))
    new_md = _MD_IMG_RE.sub(repl_img, text)
    new_md = _MD_MEDIA_RE.sub(repl_media, new_md)
    return new_md, extras, report


# ---------------- 混合内容按章节拆分 ----------------

def split_sections_markdown(markdown):
    """按 `## ` 章节把 Markdown 拆为元素草案（忽略围栏代码块里的标题）；不足 2 节返回 []。"""
    text = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    sections = []
    cur_title, cur_lines = None, []
    in_fence = False
    for ln in text.split("\n"):
        if re.match(r"^\s*```", ln):
            in_fence = not in_fence
        if not in_fence:
            m = re.match(r"^##\s+(.+?)\s*#*\s*$", ln)
            if m:
                if cur_title is not None:
                    sections.append((cur_title, "\n".join(cur_lines).strip()))
                cur_title = re.sub(r"\s+", " ", m.group(1)).strip()
                cur_lines = []
                continue
        if cur_title is not None:
            cur_lines.append(ln)
    if cur_title is not None:
        sections.append((cur_title, "\n".join(cur_lines).strip()))
    sections = [(t, b) for t, b in sections if t and b]
    if len(sections) < 2:
        return []
    out = []
    for t, b in sections:
        typ, lang = "text", None
        stripped = b.strip()
        m = re.fullmatch(r"```([a-zA-Z0-9_+-]*)\n([\s\S]*?)\n```", stripped)
        if m:
            typ, lang = "code", (m.group(1) or None)
        elif re.fullmatch(r"(!\[[^\]]*\]\([^)]+\)\s*)+", stripped):
            typ = "image"
        out.append({"type": typ, "title": t[:80], "body": b, "language": lang})
    return out


# ---------------- v0.8.0（M6.6）：按嗅探模块勾选抽取 ----------------

def _fetch_attachment(att, allow_private=False):
    """抓取一个被勾选的文档附件（PDF / Markdown / Office / TXT）并抽取文字；失败只返回原因不阻断入库。"""
    url = (att.get("url") or "").strip()
    rep = {"name": att.get("name") or "", "url": url[:300], "ext": att.get("ext") or "",
           "ok": False, "chars": 0}
    if not url:
        rep["reason"] = "empty_url"
        return "", rep
    try:
        if not robots_allowed(url, allow_private=allow_private):
            rep["reason"] = "robots_disallowed"
            return "", rep
        ap = fetch_url(url, allow_private=allow_private)
        if ap.kind == "html":
            rep["reason"] = "not_document"
            return "", rep
        art = extract_document(ap)
        txt = (art.markdown or "").strip()
        rep.update(ok=True, chars=_non_ws_len(txt), page_kind=ap.kind)
        return txt, rep
    except ApiError as e:
        rep["reason"] = e.code
        return "", rep
    except Exception:
        rep["reason"] = "fetch_failed"
        return "", rep


def _extract_by_modules(page, module_ids, allow_private=False):
    """按勾选的模块编号抽取 Markdown（只取勾中模块；不匹配当前页面结构时抛 409 modules_mismatch）。"""
    if not isinstance(module_ids, (list, tuple)):
        raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
    cleaned = []
    for x in module_ids:
        if not isinstance(x, str):
            raise ApiError("bad_request", "module_ids 必须是模块编号数组", 400)
        s = x.strip()
        if s and s not in cleaned:
            cleaned.append(s)
    if not cleaned:
        raise ApiError("bad_request", "请至少勾选一个页面模块后再抓取", 400)
    if len(cleaned) > page_modules.MAX_MODULES + 4:
        raise ApiError("bad_request", "勾选的模块数量超过上限", 400)
    pm = page_modules.collect(page.html, page.final_url)
    selected, unknown = pm.select(cleaned)
    if unknown:
        raise ApiError("modules_mismatch",
                       f"所选模块与当前页面结构不一致（未知编号：{'、'.join(unknown[:3])}）；页面可能已更新，请重新嗅探后再抓取", 409)
    md = pm.markdown([m["id"] for m in selected])
    att_reports = []
    for m in selected:
        att = m.get("attachment")
        if not att or att.get("ext") == "zip":
            continue
        if len(att_reports) >= 5:
            break
        txt, rep = _fetch_attachment(att, allow_private=allow_private)
        att_reports.append(rep)
        if txt:
            md += f"\n\n## 附件：{att['name']}\n\n{txt}"
    if _non_ws_len(md) < MIN_DOC_CHARS:
        raise ApiError("extract_failed",
                       "所选模块未抽取到足够内容（可能全部为空或仅含图片）；请调整勾选后重试", 422)
    md = _clean_md(md)
    meta = pm.meta
    host = urlsplit(page.final_url).hostname or ""
    article = Article(
        title=(meta.get("title") or _fallback_title(page.html) or host or "未命名网页")[:MAX_TITLE_LEN],
        site=(meta.get("site_name") or meta.get("site") or host)[:120],
        author=(meta.get("author") or "")[:60], date=(meta.get("published_at") or "")[:32],
        description=(meta.get("description") or "")[:200], markdown=md, char_count=len(md),
        extractor="guixu_modules v1",
        meta={"doc_kind": "html", "modules_selected": [m["id"] for m in selected],
              "modules_total": len(pm.modules), "structure_key": pm.structure_key,
              "attachments": att_reports},
    )
    report = {
        "source": "selection", "structure_key": pm.structure_key, "total": len(pm.modules),
        "selected": [{"id": m["id"], "title": m["title"], "kind": m["kind"], "group": m["group"],
                      "attachment": bool(m.get("attachment"))} for m in selected],
        "attachments": att_reports,
    }
    return article, report


# ---------------- 入库编排 ----------------

def _commit_web_capture(core, page, article, module_report, *, lib_id, category=None, topic=None,
                        tags=None, on_duplicate="skip", localize_images=True, split_sections=False,
                        sniff_ref=None, allow_private=False, render_mode="static",
                        source_via="web_capture", extra_capture=None, device=None):
    """把一个已抽取好的页面/文档写入知识库（抓取与浏览器渲染采集共用：快照、图片本地化、章节拆分、日志）。"""
    captured_at = page.fetched_at
    extras = {}
    if page.kind == "html":
        rel_snapshot = "扩展/原始页面.html"
        extras[rel_snapshot] = page.html
    else:
        rel_snapshot = "扩展/原始文件." + KIND_EXT.get(page.kind, "bin")
        extras[rel_snapshot] = page.raw
    rel_meta = "扩展/抓取信息.json"

    # 正文图片本地化（仅 HTML）
    images_report = None
    if page.kind == "html" and localize_images:
        article.markdown, img_extras, images_report = localize_markdown_images(
            article.markdown, page.final_url, allow_private=allow_private)
        extras.update(img_extras)
        article.char_count = len(article.markdown)

    # 混合内容按章节拆分
    elements = None
    if split_sections and page.kind == "html":
        els = split_sections_markdown(article.markdown)
        if els:
            elements = els

    body = build_body(page, article)
    capture_meta = {
        "schema_version": "1.0",
        "url": page.url,
        "final_url": page.final_url,
        "url_host": (urlsplit(page.url).hostname or ""),
        "http_status": page.status,
        "content_type": page.content_type,
        "page_kind": page.kind,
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
        "doc_meta": article.meta or {},
        "images": images_report,
        "elements": [{"order": i, "type": e["type"], "title": e["title"]} for i, e in enumerate(elements or [], 1)],
        "options": {"on_duplicate": on_duplicate, "localize_images": bool(localize_images),
                    "split_sections": bool(split_sections)},
        "user_agent": UA,
        "snapshot_file": rel_snapshot,
        "render_mode": render_mode,
        "capture_via": source_via,
        "sniff_id": sniff_ref,
        "modules": module_report,
    }
    if extra_capture:
        capture_meta.update(extra_capture)
    source = {"kind": "url", "label": page.final_url[:120], "url": page.final_url,
              "site": article.site, "captured_at": captured_at}
    if source_via != "web_capture":
        source["via"] = source_via
    if device and device.get("device_id"):
        source["plugin_device"] = device.get("name") or device.get("device_id")
    if article.author:
        source["author"] = article.author
    if article.date:
        source["published_at"] = article.date

    cat = (category.strip() if isinstance(category, str) else "") or DEFAULT_CATEGORY
    top = (topic.strip() if isinstance(topic, str) else "") or (article.site or DEFAULT_TOPIC)

    host = urlsplit(page.url).hostname or ""
    with core.lock:
        item = core.create_item(
            lib_id, article.title, body, cat, top, tags, type="web", source=source,
            extras={**extras, rel_meta: json.dumps(capture_meta, ensure_ascii=False, indent=2) + "\n"},
            event_action="capture",
            event_detail={"url": page.final_url, "http_status": page.status, "bytes": page.raw_bytes,
                          "html_sha256": page.html_sha256, "extractor": article.extractor,
                          "captured_at": captured_at, "page_kind": page.kind,
                          "render_mode": render_mode,
                          "images_localized": (images_report or {}).get("localized", 0),
                          "elements": len(elements or []), "sniff_id": sniff_ref,
                          "modules_selected": len((module_report or {}).get("selected") or []) if module_report else 0,
                          "structure_key": (module_report or {}).get("structure_key")},
            elements=elements,
        )
        med = (images_report or {}).get("media") or {}
        if images_report and (images_report.get("total") or med.get("total")):
            media_txt = f"；视频 / 音频 {med.get('localized', 0)} / 共 {med.get('total', 0)}" if med.get("total") else ""
            core.log("asset_localize",
                     f"正文图片本地化：成功 {images_report['localized']} / 共 {images_report['total']}{media_txt}",
                     {"item_id": item["id"], "total": images_report["total"], "localized": images_report["localized"],
                      "failed": len(images_report.get("failed") or []),
                      "media_total": med.get("total", 0), "media_localized": med.get("localized", 0),
                      "media_failed": len(med.get("failed") or [])})
        core.log("web_fetch_done",
                 f"抓取完成：{host}（{page.raw_bytes / 1024:.0f} KB，{page.elapsed_ms} ms，"
                 f"{'正文 ' + str(article.char_count) + ' 字' if page.kind == 'html' else KIND_LABEL.get(page.kind, page.kind)}）",
                 {"url_host": host, "url": page.url, "final_url": page.final_url, "ok": True, "status": page.status,
                  "page_type": "article" if page.kind == "html" else page.kind, "render_mode": render_mode,
                  "bytes": page.raw_bytes, "elapsed_ms": page.elapsed_ms, "chars": article.char_count,
                  "extractor": article.extractor,
                  "images_localized": (images_report or {}).get("localized", 0),
                  "media_localized": ((images_report or {}).get("media") or {}).get("localized", 0),
                  "elements": len(elements or []), "sniff_id": sniff_ref,
                  "modules_selected": len((module_report or {}).get("selected") or []) if module_report else 0,
                  "structure_key": (module_report or {}).get("structure_key")})
        core.log("import_commit", f"网页抓取入库：「{article.title}」 ← {host}",
                 {"item_id": item["id"], "library_id": lib_id, "url_host": host,
                  "source_url": page.final_url, "via": source_via, "page_kind": page.kind})
    return {"ok": True, "status": "created", "item": item,
            "capture": {**capture_meta, "snapshot_file": rel_snapshot, "meta_file": rel_meta},
            "images": images_report, "elements": item.get("elements") or [],
            "modules": module_report}


def capture_web(core, cfg, *, url, library_id=None, category=None, topic=None, tags=None,
                on_duplicate="skip", localize_images=True, split_sections=False, sniff_id=None,
                module_ids=None):
    """抓取一个地址并入库。返回 {ok, status, item, capture, images, elements}；
    同 URL 已入库且 on_duplicate=skip 时返回 {ok, status:"skipped", existing, duplicates}（不联网）。
    sniff_id：可选的嗅探编号（采集前置的页面结构嗅探结果），仅记录到 抓取信息.json 与条目事件，便于追溯。
    module_ids：v0.8.0（M6.6）可选的模块编号数组（嗅探结果 modules 的 id）；给出时只抽取这些模块的 Markdown 入库，
                与当前页面结构不一致（页面更新 / 编号未知）返回 409 modules_mismatch。"""
    allow_private = bool(getattr(cfg, "allow_private_fetch", False))
    if on_duplicate not in ("skip", "new"):
        raise ApiError("bad_request", "on_duplicate 只能是 skip（跳过重复）或 new（仍然新建）", 400)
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

    # ② 地址安全校验（无论是否命中重复，内网/本机地址一律拒绝）
    u0 = urlsplit(norm)
    check_host(host, u0.port or (443 if u0.scheme == "https" else 80), allow_private)

    # ③ 同 URL 去重（本地查询，不联网）：默认跳过并返回已有条目，由用户决定是否新建
    if on_duplicate == "skip":
        with core.lock:
            hits = core.find_by_url(norm)
            if hits:
                ex = hits[0]
                core.log("web_fetch_done",
                         f"跳过重复链接：{host}（已入库「{ex.get('title') or ex.get('id')}」）",
                         {"url_host": host, "url": norm, "ok": True, "skipped": True, "reason": "duplicate",
                          "existing_id": ex.get("id"), "bytes": 0, "elapsed_ms": 0})
                return {"ok": True, "status": "skipped", "skipped": True,
                        "existing": ex, "duplicates": hits}

    sniff_ref = sniff_id.strip()[:64] if isinstance(sniff_id, str) and sniff_id.strip() else None
    if module_ids is not None and not isinstance(module_ids, (list, tuple)):
        raise ApiError("bad_request", "module_ids 必须是（已勾选模块编号的）数组", 400)
    with core.lock:
        target_lib = library_id or core.current_library()
        core.log("web_fetch_start", f"开始抓取网页：{host}",
                 {"url_host": host, "url": norm, "library_id": target_lib, "sniff_id": sniff_ref})

    t0 = time.monotonic()
    module_report = None
    try:
        if not robots_allowed(norm, allow_private=allow_private):
            raise ApiError("robots_disallowed", "目标站点的 robots.txt 不允许抓取该页面；可改用浏览器打开后复制正文", 403)
        page = fetch_url(norm, allow_private=allow_private)
        if page.kind == "html" and module_ids is not None:
            article, module_report = _extract_by_modules(page, module_ids, allow_private=allow_private)
        else:
            article = extract_document(page, include_images=bool(localize_images) and page.kind == "html")
    except ApiError as e:
        elapsed = int((time.monotonic() - t0) * 1000)
        with core.lock:
            core.log("web_fetch_done", f"抓取失败：{host}（{e.code}）",
                     {"url_host": host, "url": norm, "ok": False, "error": e.code, "elapsed_ms": elapsed})
        raise

    return _commit_web_capture(
        core, page, article, module_report, lib_id=lib_id, category=category, topic=topic, tags=tags,
        on_duplicate=on_duplicate, localize_images=localize_images, split_sections=split_sections,
        sniff_ref=sniff_ref, allow_private=allow_private, render_mode="static", source_via="web_capture")


def parse_url_list(urls, max_urls=MAX_BATCH_URLS):
    """批量链接输入：数组或每行一条的文本；去空行与重复；上限 max_urls。"""
    if isinstance(urls, str):
        items = [x.strip() for x in re.split(r"[\r\n]+", urls) if x.strip()]
    elif isinstance(urls, (list, tuple)):
        items = [str(x).strip() for x in urls if x is not None and str(x).strip()]
    else:
        raise ApiError("bad_request", "urls 必须是链接数组或每行一条的文本", 400)
    if not items:
        raise ApiError("bad_url", "请至少填写一个链接", 400)
    if len(items) > max_urls:
        raise ApiError("bad_request", f"单次批量抓取最多 {max_urls} 条链接", 400)
    seen, out = set(), []
    for u in items:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def capture_web_batch(core, cfg, *, urls, library_id=None, category=None, topic=None, tags=None,
                      on_duplicate="skip", localize_images=True, split_sections=False, module_ids=None):
    """批量抓取队列（进程内顺序执行，同域由 _polite_wait 保证 ≥1s 间隔）。单条失败不影响其余条目。
    批量队列不套用单页模块勾选（module_ids 忽略：模块编号只对单次嗅探对应的那个页面有效）。"""
    items = parse_url_list(urls)
    results = []
    n_created = n_skipped = n_failed = 0
    for raw in items:
        try:
            r = capture_web(core, cfg, url=raw, library_id=library_id, category=category, topic=topic, tags=tags,
                            on_duplicate=on_duplicate, localize_images=localize_images,
                            split_sections=split_sections)
            if r.get("status") == "skipped":
                n_skipped += 1
                ex = r.get("existing") or {}
                results.append({"url": raw, "status": "skipped", "ok": True, "item_id": ex.get("id"),
                                "title": ex.get("title"), "duplicate_of": ex.get("id")})
            else:
                n_created += 1
                it = r.get("item") or {}
                results.append({"url": raw, "status": "created", "ok": True, "item_id": it.get("id"),
                                "title": it.get("title"), "chars": (r.get("capture") or {}).get("char_count"),
                                "page_kind": (r.get("capture") or {}).get("page_kind")})
        except ApiError as e:
            n_failed += 1
            results.append({"url": raw, "status": "failed", "ok": False, "code": e.code,
                            "error": e.message, "http_status": e.status})
        except Exception as e:                                   # 兜底：单条异常不打断队列
            n_failed += 1
            results.append({"url": raw, "status": "failed", "ok": False, "code": "internal_error",
                            "error": str(e)[:160]})
    with core.lock:
        core.log("web_batch_done",
                 f"批量抓取完成：共 {len(items)} 条（成功 {n_created} / 跳过 {n_skipped} / 失败 {n_failed}）",
                 {"total": len(items), "created": n_created, "skipped": n_skipped, "failed": n_failed})
    return {"ok": True, "total": len(items), "created": n_created, "skipped": n_skipped,
            "failed": n_failed, "results": results}
