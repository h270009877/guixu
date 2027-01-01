# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」生成文件检测与归属（v0.33.0；v0.34.0 扩展 TXT / JSON / BAT 等文本类格式）。

锁定 / 重新读取问答窗口时，同步找出「问答过程中生成的文件」
（MD / HTML / PDF 以及 TXT / JSON / BAT / CMD / CSV / LOG / XML / YAML / INI / PS1 / SH / SQL 等文本类文件），
并把每个文件归属到产生它的那一轮问答。

一、去哪找（发现）
  1) 问答原文里直接提到的文件：完整路径、file:// 链接、或文件名（最直接的线索）；
  2) 问答原文里提到的本机目录（例如「归墟在 F:\\WORK\\...\\归墟」）；
  3) 应用工作区线索：最近改动过的 Electron 类应用 Local Storage（LevelDB）里出现过的
     本机目录（聊天客户端最近打开过的工作区）；结果短暂缓存；
  4) 已知文件夹：桌面 / 下载 / 文档（Windows Known Folder API，有深度、数量、时间预算）；
  5) 环境变量 GX_QA_SCAN_ROOTS（分号分隔）里指定的额外目录。
  扫描只建索引（不读正文）；正文 / 标题 / PDF 前几页文本只在需要打分时才读。

二、归给哪轮（打分，全部是「看得见、说得清」的证据）
    完整路径出现在问答里        100
    文件名出现在问答里           78
    主题（去扩展名的文件名）出现  56
    文件标题（首个标题 / HTML title）出现  45
    正文与此轮问答高度吻合       0–32（覆盖了本轮问答多少关键片段）
    文件名关键词与此轮问答相似   0–22
    修改时间紧挨这一轮的回答     0–28（有时间戳用真时间，没时间戳只给很弱的「近期」分）
    与同一轮已确认的文件同目录   +26（解决 README.md 这类重名）
  提及的文件即使重名，也按上面的分数在候选里选唯一一个；没被提及的文件必须同时满足
  「内容或标题吻合 + 名称 / 时间佐证」才会归属（宁缺毋滥）。全局每个文件只归一轮问答。

三、输出（给主进程 / 界面）
  {"ok": True,
   "by_index": [[附件…], …],          # 与传入 pairs 一一对应
   "unmatched": [{name, dir, mtime, size}],   # 近期但没找到可靠归属的文件（只在界面提示数量）
   "missing": [{index, name}],        # 问答里提到、但本机没找到的文件
   "stats": {…}, "roots": [{path, source}], "notes": [str]}
  附件字段：aid / name / path / dir / ext / format / size / mtime / mtime_iso /
            title / matched_by / evidence / score
"""
import ctypes
import ctypes.wintypes as wt
import html as _html
import json
import os
import re
import time
import unicodedata
from datetime import datetime

# 文本类扩展（统一按文本读取 + 首行取标题）；其余见 ALLOWED_EXT
_TEXT_EXTS = (".md", ".markdown", ".txt", ".log", ".json", ".csv", ".xml", ".yaml", ".yml",
              ".ini", ".bat", ".cmd", ".ps1", ".sh", ".sql")
ALLOWED_EXT = {
    ".md": "MD", ".markdown": "MD", ".html": "HTML", ".htm": "HTML", ".pdf": "PDF",
    ".txt": "TXT", ".json": "JSON", ".bat": "BAT", ".cmd": "CMD", ".csv": "CSV", ".log": "LOG",
    ".xml": "XML", ".yaml": "YAML", ".yml": "YAML", ".ini": "INI", ".ps1": "PS1", ".sh": "SH", ".sql": "SQL",
}
MAX_FILE_BYTES = 15 * 1024 * 1024       # 与后端一致：单附件 15 MB
MAX_PER_PAIR = 10                       # 与后端一致：单条问答最多 10 个附件
RECENT_DAYS = 7.0                       # 没有时间戳时，「近期文件」的窗口（天）

SCAN_BUDGET_S = 2.2                     # 单次扫描总预算（秒）
SCAN_MAX_DIRS = 3500
SCAN_MAX_FILES = 5000
SCAN_MAX_DEPTH = 6
HINT_BUDGET_S = 1.2                     # 应用工作区线索扫描预算（秒）
HINT_MAX_BYTES = 14 * 1024 * 1024
HINT_MAX_AGE_DAYS = 30
HINT_CACHE_S = 60.0
CONTENT_BUDGET_S = 1.6                  # 读正文 / PDF 的预算（秒）

SKIP_DIRS = {"node_modules", ".git", ".svn", ".hg", ".venv", "venv", "__pycache__", ".idea", ".vscode",
             "site-packages", "dist", "build", ".next", ".nuxt", ".cache", "obj", "bin", "packages",
             "临时", "temp", "tmp"}
BAD_ROOT_PARTS = ("windows", "program files", "program files (x86)", "programdata", "appdata", "system32")

_ZERO = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_SP = re.compile(r"[ \t\u00a0\u3000]+")
_EXT_ALT = r"(?:md|markdown|html?|pdf|txt|json|bat|cmd|csv|log|xml|ya?ml|ini|ps1|sh|sql)"
_NAME_BODY = r"[^\s/\\:*?\"<>|\r\n\t()（）\[\]{}《》【】“”‘’'`，。；：、！？,;:!?]{1,140}"
_REF_NAME_RE = re.compile(r"(?P<name>" + _NAME_BODY + r"\.(?:" + _EXT_ALT + r"))(?![A-Za-z0-9])", re.I)
_TEXT_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|file:///)[^\s\"'<>|，。；、）)\]》」】]{2,260}")
_URLISH_RE = re.compile(r"^(?:file:///|sandbox:|[A-Za-z]:[\\/])", re.I)

_WORD_RE = re.compile(r"[a-z][a-z0-9_+#.\-]{2,}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
_STOP_WORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "not", "you", "your", "can", "will",
               "http", "https", "www", "com", "org", "html", "pdf", "md", "div", "span", "class", "style", "href",
               "src", "meta", "http-equiv", "content", "script", "width", "height", "title", "body", "head"}
_STOP_BIGRAMS = {"一个", "我们", "可以", "这个", "以及", "如果", "需要", "就是", "不是", "进行", "通过", "使用",
                 "这些", "已经", "什么", "时候", "没有", "因为", "所以", "但是", "或者", "然后", "还是", "并且",
                 "对于", "关于", "每个", "所有", "其中", "分别", "包括", "主要", "同时", "另外", "比如", "例如",
                 "如何", "为什么", "是否", "不能", "不会", "不要", "支持", "提供", "实现", "一个", "这是一", "以下",
                 "如下", "上面", "下面", "目前", "已经", "还有", "只是", "而且", "不过", "当然", "确实", "应该",
                 "可能", "非常", "一些", "这种", "那种", "自己", "大家", "这里", "那里", "的话", "来说", "方面",
                 "问题", "内容", "方式", "方法", "情况", "时候", "结果", "部分", "过程", "基础", "核心", "重要"}

_FORMAT_LABELS = {"path": "路径命中", "filename": "答案提及", "stem": "主题提及", "title": "标题提及",
                  "content": "内容吻合", "name": "名称相似", "time": "时间吻合", "sibling": "同目录归组"}


# ------------------------------------------------------------------ 基础工具
def low_text(s):
    s = _ZERO.sub("", ("" if s is None else str(s))).replace("\r\n", "\n").replace("\r", "\n")
    try:
        s = unicodedata.normalize("NFC", s)
    except Exception:
        pass
    return s.lower()


def fmt_size(n):
    n = float(n or 0)
    if n < 1024:
        return f"{int(n)} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.2f} MB"


def _iso(ts):
    try:
        return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    except Exception:
        return ""


def _path_key(p):
    return os.path.normcase(os.path.normpath(p))


def _parse_time(s):
    """把问答里的时间文本转成本机时间戳（秒）；认不出返回 None。"""
    if not s:
        return None
    t = str(s).strip()
    now = datetime.now()
    try:
        if "T" in t or re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}", t):
            d = datetime.fromisoformat(t.replace("Z", "+00:00"))
            return d.timestamp()
        # 14:12 / 14:12:30
        m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM|am|pm)?$", t)
        if m:
            hh, mm, ss, ap = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4)
            if ap:
                ap = ap.lower()
                if ap == "pm" and hh < 12:
                    hh += 12
                if ap == "am" and hh == 12:
                    hh = 0
            dt = now.replace(hour=hh % 24, minute=mm, second=ss, microsecond=0)
            if dt.timestamp() > now.timestamp() + 300:
                dt = dt - _td(1)
            return dt.timestamp()
        # 今天 / 昨天 / 前天 / 星期X + 时间
        m = re.match(r"^(今天|昨天|前天|星期[一二三四五六日天])\s*(\d{1,2}):(\d{2})$", t)
        if m:
            word, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
            days = {"今天": 0, "昨天": 1, "前天": 2}.get(word)
            if days is None:
                idx = "一二三四五六日".find(word[-1]) if word[-1] != "天" else 6
                idx = idx if idx >= 0 else 6
                days = (now.weekday() - idx) % 7
            dt = (now.replace(hour=hh, minute=mm, second=0, microsecond=0)) - _td(days)
            return dt.timestamp()
        # 12月28日 14:12 / 2026年12月28日 14:12 / 2026-12-28 14:12
        m = re.match(r"^(?:(\d{4})[年\-/])?(\d{1,2})[月\-/](\d{1,2})日?\s+(\d{1,2}):(\d{2})$", t)
        if m:
            y = int(m.group(1) or now.year)
            dt = datetime(y, int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)))
            if not m.group(1) and dt.timestamp() > now.timestamp() + 86400:
                dt = dt.replace(year=y - 1)
            return dt.timestamp()
    except Exception:
        return None
    return None


def _td(days):
    from datetime import timedelta
    return timedelta(days=days)


# ------------------------------------------------------------------ 根目录发现
def _known_folders():
    """桌面 / 下载 / 文档：优先 Windows Known Folder API（OneDrive 重定向也能拿对）。"""
    out = []
    guids = {
        "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
        "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
        "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    }
    try:
        import uuid
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        for label, g in guids.items():
            try:
                guid_bytes = uuid.UUID(g).bytes_le
                buf = ctypes.c_wchar_p()
                hr = shell32.SHGetKnownFolderPath(ctypes.c_char_p(guid_bytes), 0, None, ctypes.byref(buf))
                if hr == 0 and buf.value:
                    out.append({"path": buf.value, "source": "known", "label": label})
                try:
                    ole32.CoTaskMemFree(buf)
                except Exception:
                    pass
            except Exception:
                pass
    except Exception:
        pass
    home = os.path.expanduser("~")
    for label in ("Desktop", "Downloads", "Documents"):
        p = os.path.join(home, label)
        if os.path.isdir(p) and all(_path_key(p) != _path_key(x["path"]) for x in out):
            out.append({"path": p, "source": "known", "label": label})
    return out


def _root_ok(path):
    try:
        if not path or not os.path.isdir(path):
            return False
        ap = os.path.abspath(path)
        parts = [p for p in ap.replace("\\", "/").split("/") if p]
        if len(parts) < 3:            # 盘符根 / 一级目录太大，不扫
            return False
        low = ap.replace("\\", "/").lower()
        for bad in BAD_ROOT_PARTS:
            if ("/" + bad + "/") in low + "/" or low.endswith("/" + bad):
                return False
        if low.startswith(os.path.expanduser("~").replace("\\", "/").lower() + "/appdata/"):
            return False
        return True
    except Exception:
        return False


def _dirs_from_text(text):
    """问答原文里以 Windows 绝对路径出现的目录（及文件所在目录）。"""
    dirs = []
    for m in _TEXT_PATH_RE.finditer(text or ""):
        raw = m.group(0).rstrip(".,;:!?)）】」》\"'")
        p = raw
        if p.lower().startswith("file:///"):
            p = p[8:]
        p = p.replace("/", "\\")
        # 去掉行尾粘上的中文说明（只在路径本身不存在时逐步截短）
        cand = p
        for _ in range(4):
            if os.path.exists(cand):
                break
            cand = re.sub(r"[^\x00-\x7f]+.*$", "", cand) if re.search(r"[^\x00-\x7f]", cand) else cand
            if cand == p:
                # 英文路径可能粘了后续文字：按分隔符截短
                nxt = cand.rstrip("\\")
                if "\\" in nxt[3:]:
                    cand = nxt.rsplit("\\", 1)[0]
                else:
                    break
        if os.path.isfile(cand):
            dirs.append(os.path.dirname(cand))
        elif os.path.isdir(cand):
            dirs.append(cand)
    return dirs


def _hint_regex_paths(buf):
    """从字节流（LevelDB 的 .ldb / .log，UTF-8 与 UTF-16LE 混排）里抠出本机文件路径。"""
    out = []
    ext = r"(?:md|markdown|html?|pdf|zip|txt|json|py|js|ts|tsx|docx?|xlsx?|pptx?|png|jpe?g|css|vue|ya?ml)"
    pat = re.compile(r"[A-Za-z]:[\\/][^\x00-\x1f\"<>|*?\r\n]{1,200}?\." + ext + r"(?![A-Za-z0-9])", re.I)
    for enc in ("utf-8", "utf-16le"):
        try:
            s = buf.decode(enc, "ignore")
        except Exception:
            continue
        if ":/" not in s and ":\\" not in s:
            continue
        for m in pat.finditer(s):
            raw = m.group(0).replace("\\\\", "\\").replace("\\", "/")
            k = re.search(r"[A-Za-z]:/", raw)
            if k:
                out.append(raw[k.start():])
    return out


_HINT_CACHE = {"at": 0.0, "dirs": []}


def _workspace_hints(force=False):
    """Electron 类应用 Local Storage（LevelDB）里出现过的本机目录 → 工作区候选根目录。"""
    now = time.time()
    if not force and (now - _HINT_CACHE["at"]) < HINT_CACHE_S:
        return list(_HINT_CACHE["dirs"])
    t0 = time.time()
    roots, seen = [], set()

    def add(d):
        if not d or not _root_ok(d):
            return
        key = _path_key(d)
        if key in seen:
            return
        seen.add(key)
        # 只要「工作区」一级：如果 d 的父目录也像个工程目录（父目录的子目录里有它），保留 d；否则也加上父目录
        roots.append(d)
        parent = os.path.dirname(os.path.abspath(d))
        if _root_ok(parent) and len([p for p in parent.replace("\\", "/").split("/") if p]) >= 3:
            pk = _path_key(parent)
            if pk not in seen:
                seen.add(pk)
                roots.append(parent)

    appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    skip_tops = {"microsoft", "packages", "temp", "local", "adobe", "mozilla", "crashdumps"}
    read_bytes = 0
    try:
        tops = []
        for name in os.listdir(appdata):
            if name.lower() in skip_tops:
                continue
            p = os.path.join(appdata, name)
            if not os.path.isdir(p):
                continue
            tops.append(p)
            if name.startswith("@"):
                try:
                    for sub in os.listdir(p):
                        sp = os.path.join(p, sub)
                        if os.path.isdir(sp):
                            tops.append(sp)
                except OSError:
                    pass
        # 最近改动的优先（时间预算用完了就先看活跃的应用）
        cands = []
        for top in tops:
            ldb = os.path.join(top, "Local Storage", "leveldb")
            if not os.path.isdir(ldb):
                continue
            try:
                for fn in os.listdir(ldb):
                    if not (fn.endswith(".ldb") or fn.endswith(".log")):
                        continue
                    fp = os.path.join(ldb, fn)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    if st.st_size <= 0 or st.st_size > 6 * 1024 * 1024:
                        continue
                    if st.st_mtime < now - HINT_MAX_AGE_DAYS * 86400:
                        continue
                    cands.append((st.st_mtime, fp))
            except OSError:
                continue
        cands.sort(reverse=True)
        for _mt, fp in cands:
            if time.time() - t0 > HINT_BUDGET_S or read_bytes > HINT_MAX_BYTES:
                break
            try:
                with open(fp, "rb") as f:
                    buf = f.read()
            except OSError:
                continue
            read_bytes += len(buf)
            for raw in _hint_regex_paths(buf):
                d = os.path.dirname(raw)
                if d and os.path.isdir(d):
                    add(d)
    except Exception:
        pass
    _HINT_CACHE.update({"at": time.time(), "dirs": roots})
    return roots


def _env_roots():
    raw = os.environ.get("GX_QA_SCAN_ROOTS") or ""
    return [p.strip().strip('"') for p in re.split(r"[;\n]", raw) if p.strip()]


def discover_roots(pairs, window=None):
    """汇总扫描根目录：问答里提到的目录 → 环境变量 → 应用工作区线索 → 桌面/下载/文档。"""
    roots, seen = [], set()

    def add(path, source, prio, explicit=False):
        try:
            ap = os.path.abspath(path)
        except Exception:
            return
        key = _path_key(ap)
        # 显式指定（GX_QA_SCAN_ROOTS）的目录只要求存在：测试 / TEMP 常位于 %LOCALAPPDATA%\Temp，
        # 不能被 BAD_ROOT_PARTS 里的 appdata 规则误挡；自动发现的目录仍走 _root_ok 过滤。
        ok = os.path.isdir(ap) if explicit else _root_ok(ap)
        if key in seen or not ok:
            return
        seen.add(key)
        roots.append({"path": ap, "source": source, "prio": prio})

    env_roots = _env_roots()
    if os.environ.get("GX_QA_SCAN_ONLY") == "1":      # 测试 / 高级用法：只用指定的目录，不做自动发现
        for d in env_roots:
            add(d, "env", 2, explicit=True)
        return roots
    all_text = "\n".join((p.get("question") or "") + "\n" + (p.get("answer") or "") for p in pairs)
    for d in _dirs_from_text(all_text):
        add(d, "mentioned", 1)
    for d in env_roots:
        add(d, "env", 2, explicit=True)
    for d in _workspace_hints():
        add(d, "app_hint", 3)
    for k in _known_folders():
        add(k["path"], "known", 5)
    roots.sort(key=lambda r: r["prio"])
    return roots


# ------------------------------------------------------------------ 扫描
def _scan_roots(roots):
    t0 = time.time()
    entries, visited, truncated = [], set(), False
    dirs_n, files_n = 0, 0
    for r in roots:
        root = r["path"]
        stack = [(root, 0)]
        while stack:
            d, depth = stack.pop()
            if time.time() - t0 > SCAN_BUDGET_S or dirs_n >= SCAN_MAX_DIRS or files_n >= SCAN_MAX_FILES:
                truncated = True
                break
            dk = _path_key(d)
            if dk in visited:
                continue
            visited.add(dk)
            dirs_n += 1
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            nm = e.name
                            if nm.startswith(".") or nm.startswith("~$"):
                                continue
                            if e.is_dir(follow_symlinks=False):
                                if nm.lower() in SKIP_DIRS or nm in SKIP_DIRS:
                                    continue
                                if depth + 1 <= SCAN_MAX_DEPTH:
                                    stack.append((e.path, depth + 1))
                            elif e.is_file(follow_symlinks=False):
                                ext = os.path.splitext(nm)[1].lower()
                                if ext not in ALLOWED_EXT:
                                    continue
                                files_n += 1
                                entries.append(_entry_from_path(e.path, root=r["source"]))
                                if files_n >= SCAN_MAX_FILES:
                                    truncated = True
                                    break
                        except OSError:
                            continue
            except OSError:
                continue
        if truncated:
            break
    return entries, {"dirs": dirs_n, "files": files_n, "truncated": truncated, "seconds": round(time.time() - t0, 2)}


def _entry_from_path(p, root=""):
    p = os.path.abspath(p)
    try:
        st = os.stat(p)
    except OSError:
        return None
    name = os.path.basename(p)
    ext = os.path.splitext(name)[1].lower()
    stem = os.path.splitext(name)[0]
    return {
        "path": p, "dir": os.path.dirname(p), "name": name, "name_l": low_text(name), "stem": stem,
        "stem_l": low_text(stem), "ext": ext.lstrip("."), "ext_dot": ext, "format": ALLOWED_EXT.get(ext, ext.lstrip(".").upper()),
        "size": st.st_size, "mtime": st.st_mtime, "mtime_iso": _iso(st.st_mtime),
        "root": root, "title": "", "title_l": "", "snippet": "", "keys": None,
    }


# ------------------------------------------------------------------ 读正文 / 标题 / 关键片段
_TAG_SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_HTML_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)


def _strip_html(s):
    s = _TAG_SCRIPT_RE.sub(" ", s)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = _TAG_RE.sub(" ", s)
    s = _html.unescape(s)
    return _SP.sub(" ", s.replace("\n", " ")).strip()


def _read_text_file(p, limit):
    with open(p, "rb") as f:
        raw = f.read(limit)
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def _load_content(f):
    """读文件标题与关键片段（一次）：文本类（MD / TXT / JSON / BAT …）与 HTML 直接读（UTF-8 → GB18030 回退）；PDF 用 pypdf 取前 3 页。"""
    if f.get("_content_loaded"):
        return
    f["_content_loaded"] = True
    ext = f["ext_dot"]
    text = ""
    try:
        if ext in _TEXT_EXTS:
            raw = _read_text_file(f["path"], 96 * 1024)
            text = raw
        elif ext in (".html", ".htm"):
            raw = _read_text_file(f["path"], 128 * 1024)
            m = _HTML_TITLE_RE.search(raw) or _HTML_H1_RE.search(raw)
            if m:
                f["title"] = _SP.sub(" ", _html.unescape(_TAG_RE.sub(" ", m.group(1)))).strip()[:120]
            text = _strip_html(raw)
        elif ext == ".pdf":
            try:
                from pypdf import PdfReader
                rd = PdfReader(f["path"])
                parts = []
                for pg in (rd.pages or [])[:3]:
                    parts.append(pg.extract_text() or "")
                text = "\n".join(parts)
            except Exception:
                text = ""
            if text.strip():
                first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
                f["title"] = first[:120]
    except Exception:
        text = ""
    f["snippet"] = text[:12000]
    if not f.get("title"):
        # 只有「首行像标题」的文本类才用首行做标题（JSON / CSV / XML 首行是符号或表头，直接用文件名 stem）
        if ext in (".md", ".markdown", ".txt", ".log", ".bat", ".cmd", ".ps1", ".sh", ".sql"):
            for ln in text.splitlines()[:40]:
                s = ln.strip()
                if not s or s.lower() in ("@echo off", "echo off"):
                    continue
                if ext in (".md", ".markdown"):
                    s = re.sub(r"^[#>\-*+`~\s]+", "", s).strip() or s
                if len(s) >= 2:
                    f["title"] = s[:120]
                    break
        if not f.get("title"):
            f["title"] = f["stem"]
    f["title_l"] = low_text(f["title"])
    f["keys"] = key_set((f.get("title") or "") + "\n" + f.get("snippet", "")[:6000])


def key_set(text):
    """文本的关键片段集合：英文词（≥3）+ 中文 2/3 元组；用于算「正文与问答的吻合度」。"""
    s = low_text(text)
    ks = set()
    for m in _WORD_RE.finditer(s):
        w = m.group(0)
        if w not in _STOP_WORDS and len(w) >= 3:
            ks.add(w)
    for run in _CJK_RE.findall(s):
        n = len(run)
        for i in range(n - 1):
            g = run[i:i + 2]
            if g not in _STOP_BIGRAMS:
                ks.add(g)
        for i in range(n - 2):
            g = run[i:i + 3]
            if g not in _STOP_BIGRAMS:
                ks.add(g)
    return ks


def _content_ratio(fkeys, pkeys):
    if not fkeys or not pkeys:
        return 0.0
    inter = len(fkeys & pkeys)
    if inter <= 0:
        return 0.0
    # 「这轮问答的关键片段有多大比例出现在这份文件里」：答案越长要求覆盖得越多，短答案也不至于被一两句凑满
    return inter / float(max(12, len(pkeys)))


# ------------------------------------------------------------------ 打分
def _name_sim(f, pair_low, pair_keys):
    """文件名关键词与这轮问答的相似度（0–1）：主题词命中 + 主题 2 元组命中。"""
    stem = f["stem_l"]
    if stem in ("readme", "index", "report", "final", "draft", "license", "changelog", "notice", "agents", "claude", "package", "makefile", "todo"):
        return 0.0                     # 通用名（README.md 之类）本身不说明任何主题，只看内容 / 时间 / 目录证据
    toks = [t for t in re.split(r"[_\-\s.()（）\[\]【】·]+", stem) if t]
    good = [t for t in toks if len(t) >= 2 and not re.match(r"^v?\d+(\.\d+)?$", t)]
    if not good:
        good = [stem] if len(stem) >= 3 else []
    hit = sum(1 for t in good if t in pair_low or (len(t) >= 4 and t in pair_low))
    frac = hit / float(len(good)) if good else 0.0
    sk = [g for g in key_set(stem) if len(g) >= 2 and not g.isascii() or len(g) >= 4]
    sk = set(sk)
    tri = 0.0
    if sk:
        tri = len(sk & pair_keys) / float(len(sk))
    return max(frac, min(1.0, tri * 1.15))


def _time_score(pair_ts, f_mtime, recent_cut):
    if pair_ts:
        d = f_mtime - pair_ts
        if -120 <= d <= 900:
            return 28, "文件修改时间紧跟在回答之后"
        if -600 <= d < -120:
            return 20, "文件修改时间就在这轮回答前后"
        if -1800 <= d < -600:
            return 12, "文件修改时间离这轮回答较近"
        if abs(d) <= 6 * 3600:
            return 5, "文件修改时间与这轮问答在同半天内"
        return 0, ""
    if recent_cut and f_mtime >= recent_cut:
        return 6, "文件是近期生成的"
    return 0, ""


def _score_file(f, pair, mention=None, sibling_dirs=None, recent_cut=0.0, session_dirs=None):
    """返回 (score, evidences[ list of (kind, weight, text) ])。"""
    low = pair["_low"]
    ev = []
    if mention:
        if mention.get("path"):
            ev.append(("path", 100, "问答里给出了这个文件的完整路径"))
        if mention.get("name"):
            ev.append(("filename", 78, f"答案里提到了文件名「{f['name']}」"))
        elif mention.get("stem"):
            ev.append(("stem", 56, f"答案里提到了名称「{f['stem']}」"))
    # 标题出现在问答里
    t = f.get("title_l") or ""
    if len(t) >= 5 and t != f["stem_l"] and t in low:
        ev.append(("title", 45, f"文件标题「{f.get('title')}」出现在这轮问答里"))
    # 正文吻合
    if f.get("keys"):
        ratio = _content_ratio(f["keys"], pair["_keys"])
        f["_last_ratio"] = ratio
        if ratio >= 0.60:
            ev.append(("content", 32, f"文件正文与这轮问答高度吻合（覆盖 {int(round(min(ratio, 1.0) * 100))}% 关键片段）"))
        elif ratio >= 0.42:
            ev.append(("content", 24, f"文件正文与这轮问答明显相关（覆盖 {int(round(ratio * 100))}% 关键片段）"))
        elif ratio >= 0.28:
            ev.append(("content", 15, f"文件正文与这轮问答部分吻合（覆盖 {int(round(ratio * 100))}% 关键片段）"))
        elif ratio >= 0.18:
            ev.append(("content", 7, "文件正文与这轮问答有少量重合"))
    # 名称相似
    sim = _name_sim(f, low, pair["_keys"])
    if sim >= 0.75:
        ev.append(("name", 22, "文件名关键词与这轮问答高度相似"))
    elif sim >= 0.5:
        ev.append(("name", 14, "文件名关键词与这轮问答相似"))
    elif sim >= 0.3:
        ev.append(("name", 7, "文件名关键词与这轮问答部分重合"))
    # 时间
    ts, why = _time_score(pair["_ts"], f["mtime"], recent_cut)
    if ts > 0:
        ev.append(("time", ts, why))
    # 目录佐证：同一轮已确认的文件同目录（+26）；本次对话其它轮生成的文件同目录（+12，消歧用）
    fdir = _path_key(f["dir"])
    if sibling_dirs and fdir in sibling_dirs:
        ev.append(("sibling", 26, "与这轮问答已确认的文件在同一个文件夹"))
    elif session_dirs and fdir in session_dirs:
        ev.append(("sibling", 12, "与本次对话其它问答生成的文件在同一个文件夹"))
    score = sum(e[1] for e in ev)
    return score, ev


def _top_evidence(ev):
    """取权重最高的一条做「归属依据」标签（同级按优先级）。"""
    if not ev:
        return "", ""
    order = {"path": 0, "filename": 1, "stem": 2, "title": 3, "content": 4, "name": 5, "time": 6, "sibling": 7}
    best = sorted(ev, key=lambda e: (-e[1], order.get(e[0], 9)))[0]
    text = "；".join(e[2] for e in sorted(ev, key=lambda e: (-e[1], order.get(e[0], 9)))[:2])
    return best[0], text[:220]


# ------------------------------------------------------------------ 主流程
def _pair_ctx(pairs):
    out = []
    for i, p in enumerate(pairs or []):
        q = str((p or {}).get("question") or "")
        a = str((p or {}).get("answer") or "")
        txt = q + "\n" + a
        ts = p.get("_ts")
        if ts is None:
            ts = _parse_time(p.get("time")) if p.get("time") else None
        out.append({"i": i, "question": q, "answer": a, "text": txt, "_low": low_text(txt), "_keys": key_set(txt), "_ts": ts})
    return out


def _mentions_for_pair(ctx, by_name, entries):
    """这轮问答提到的文件：完整路径、文件名、主题词。"""
    low = ctx["_low"]
    m = {"paths": [], "names": [], "stems": []}
    # 1) 完整路径
    for pm in _TEXT_PATH_RE.finditer(ctx["text"]):
        raw = pm.group(0).rstrip(".,;:!?)）】」》\"'")
        p = raw[8:] if raw.lower().startswith("file:///") else raw
        p = p.replace("/", "\\")
        if p.lower().endswith(tuple(ALLOWED_EXT)):
            ap = os.path.abspath(p)
            if os.path.isfile(ap):
                m["paths"].append(ap)
    # 2) 文件名（用已扫描到的文件名在文本里找：中文里文件名常与正文连写，反向匹配更稳）
    for f in entries:
        name_l = f["name_l"]
        if len(name_l) < 4:
            continue
        if name_l in low:
            # 纯英文短名字（如 a.md）要求前后不是字母数字
            if name_l.isascii() and len(name_l) < 7:
                if not re.search(r"(?<![a-z0-9_])" + re.escape(name_l) + r"(?![a-z0-9_])", low):
                    continue
            m["names"].append(f["path"])
    # 3) 去扩展名的主题（只认「独特」的文件名：中文名≥4字，或带 _ - 数字，或够长的英文名；
    #    notice / search / window / agents 这类通用英文词太容易在正文里偶遇，不算提及）
    for f in entries:
        stem_l = f["stem_l"]
        if f["path"] in m["names"]:
            continue
        if not _distinctive_stem(stem_l):
            continue
        if stem_l in low:
            m["stems"].append(f["path"])
    return m


def _distinctive_stem(stem_l):
    if not stem_l or len(stem_l) < 4:
        return False
    if stem_l in ("readme", "index", "report", "license", "changelog", "notice", "agents", "claude", "package", "makefile"):
        return False
    if re.search(r"[\u4e00-\u9fff]", stem_l):
        return len(stem_l) >= 4
    if re.search(r"[_\-\d]", stem_l):
        return len(stem_l) >= 6
    return len(stem_l) >= 14


def _missing_refs(ctxs, entries):
    """问答里提到、但本机扫描范围里没找到的文件名（给用户一个交代）。"""
    out = []
    names = {f["name_l"] for f in entries}
    stems = {f["stem_l"] for f in entries}
    for c in ctxs:
        seen = set()
        for m in _REF_NAME_RE.finditer(c["text"]):
            tok = m.group("name").strip()
            nl = low_text(tok)
            if nl in seen or nl in names:
                continue
            # 中文连写时 token 可能带上前面的字：只要以某个已知文件名的后缀命中，就算找到过
            if any(nl.endswith(n) for n in names):
                continue
            stem = os.path.splitext(nl)[0]
            if stem in stems or any(stem.endswith(s_) and len(s_) >= 6 for s_ in stems):
                continue
            # 太短或像版本号 / 网址片段的忽略
            if len(nl) < 5 or "/" in tok or "\\" in tok:
                continue
            seen.add(nl)
            out.append({"index": c["i"], "name": tok[:80]})
    return out


def detect(req):
    """主入口：req = {"pairs": [{question, answer, time?}], "window": {title, app, exe, hwnd}}。"""
    t0 = time.time()
    pairs = (req or {}).get("pairs") or []
    window = (req or {}).get("window") or {}
    notes = []
    if not pairs:
        return {"ok": True, "by_index": [], "unmatched": [], "missing": [], "roots": [],
                "stats": {"roots": 0, "scanned": 0, "matched": 0, "pairs": 0},
                "notes": ["没有问答，跳过生成文件检测"], "elapsed_ms": 0}

    ctxs = _pair_ctx(pairs)
    ts_list = [c["_ts"] for c in ctxs if c["_ts"]]
    now = time.time()
    recent_cut = (min(ts_list) - 86400) if ts_list else (now - RECENT_DAYS * 86400)
    # 没有时间戳的问答：只把「最近 7 天 / 距最早问答 1 天内」的文件当近期候选
    recent_cut = min(recent_cut, now - RECENT_DAYS * 86400) if not ts_list else recent_cut

    # ---- 发现 + 扫描
    roots = discover_roots(pairs, window)
    entries, scan_info = _scan_roots(roots)
    # 文本里给出的完整路径（即使不在扫描根目录下）
    by_path = {}
    for f in entries:
        by_path[_path_key(f["path"])] = f
    for c in ctxs:
        for m in _TEXT_PATH_RE.finditer(c["text"]):
            raw = m.group(0).rstrip(".,;:!?)）】」》\"'")
            p = raw[8:] if raw.lower().startswith("file:///") else raw
            ap = os.path.abspath(p)
            if os.path.splitext(ap)[1].lower() in ALLOWED_EXT and os.path.isfile(ap):
                k = _path_key(ap)
                if k not in by_path:
                    e = _entry_from_path(ap, root="text")
                    if e:
                        by_path[k] = e
                        entries.append(e)

    # 过滤：空文件 / 超大文件不参与（并在 notes 里说一声——用户在收集时会得到明确原因）
    usable, skipped = [], []
    for f in entries:
        if f["size"] <= 0:
            skipped.append({"name": f["name"], "reason": "空文件"})
            continue
        if f["size"] > MAX_FILE_BYTES:
            skipped.append({"name": f["name"], "reason": f"超过 {fmt_size(MAX_FILE_BYTES)}"})
            continue
        usable.append(f)
    entries = usable

    by_name = {}
    for f in entries:
        by_name.setdefault(f["name_l"], []).append(f)

    # ---- 提及
    mentions = [_mentions_for_pair(c, by_name, entries) for c in ctxs]

    # ---- 正文按需加载：被提及的、近期的、同名多候选的（用于区分）
    def need_content(f):
        if f.get("_content_loaded"):
            return False
        if f["mtime"] >= recent_cut:
            return True
        for m in mentions:
            if f["path"] in m["names"] or f["path"] in m["stems"] or f["path"] in m["paths"]:
                return True
        return False

    ct0 = time.time()
    for f in entries:
        if time.time() - ct0 > CONTENT_BUDGET_S:
            notes.append("读取文件正文超出时间预算，部分文件只按文件名与时间归属")
            break
        if need_content(f):
            _load_content(f)

    # ---- 归属：按「证据强度」分轮处理，每个文件全局只归一轮问答
    assigned = {}          # path_key -> pair index
    by_index = [[] for _ in ctxs]
    pair_dirs = [set() for _ in ctxs]     # 每轮已确认文件所在目录
    session_dirs = set()                  # 本次对话所有已确认文件所在目录（跨轮消歧用）
    detail = []            # 所有归属结果（日志 / 统计用）

    def record(i, f, score, ev, via):
        fk = _path_key(f["path"])
        assigned[fk] = i
        fdir = _path_key(f["dir"])
        pair_dirs[i].add(fdir)
        session_dirs.add(fdir)
        kind, evtext = _top_evidence(ev)
        by_index[i].append({
            "aid": "", "name": f["name"], "path": f["path"], "dir": f["dir"], "ext": f["ext"],
            "format": f["format"], "size": f["size"], "mtime": f["mtime"], "mtime_iso": f["mtime_iso"],
            "title": f.get("title") or f["stem"], "matched_by": kind or "name", "evidence": evtext,
            "score": score, "via": via,
        })
        detail.append({"index": i, "path": f["path"], "score": score, "matched_by": kind or "name"})

    # 第一轮：完整路径命中（最确定；同一路径出现在多轮时只归第一轮）
    for i, m in enumerate(mentions):
        for ap in m["paths"]:
            f = by_path.get(_path_key(ap))
            if not f or _path_key(f["path"]) in assigned or len(by_index[i]) >= MAX_PER_PAIR:
                continue
            score, ev = _score_file(f, ctxs[i], mention={"path": True}, sibling_dirs=pair_dirs[i],
                                    recent_cut=recent_cut, session_dirs=session_dirs)
            record(i, f, score, ev, "path")

    # 第二轮：文件名命中。先简后难：只有一个候选的先归属（同时建立「会话目录」），
    # 同名多候选的（README.md 之类）再借助 同目录 / 正文 / 时间 / 会话目录 选出唯一一个
    tasks = []
    for i, m in enumerate(mentions):
        for ap in m["names"]:
            f = by_path.get(_path_key(ap))
            if not f:
                continue
            cand_n = len(by_name.get(f["name_l"], []))
            tasks.append((0 if cand_n == 1 else 1, i, f["name_l"]))
    tasks.sort()
    handled = set()
    for _tier, i, name_l in tasks:
        if (i, name_l) in handled:
            continue
        handled.add((i, name_l))
        cands = [f for f in by_name.get(name_l, []) if _path_key(f["path"]) not in assigned]
        if not cands:
            continue
        pool = []
        for k, f in enumerate(cands):
            score, ev = _score_file(f, ctxs[i], mention={"name": True}, sibling_dirs=pair_dirs[i],
                                    recent_cut=recent_cut, session_dirs=session_dirs)
            pool.append((score, k, f, ev))
        pool.sort(key=lambda x: (-x[0], x[1]))
        score, _k, f, ev = pool[0]
        if len(pool) > 1 and score - pool[1][0] < 4:
            notes.append(f"「{f['name']}」有 {len(pool)} 个同名文件且无法可靠区分，未自动归属")
            continue
        if len(by_index[i]) >= MAX_PER_PAIR:
            continue
        record(i, f, score, ev, "name")

    # 第三轮：主题词（去掉扩展名的文件名）命中——只认独特的文件名（见 _distinctive_stem）
    for i, m in enumerate(mentions):
        for ap in m["stems"]:
            f = by_path.get(_path_key(ap))
            if not f or _path_key(f["path"]) in assigned or len(by_index[i]) >= MAX_PER_PAIR:
                continue
            cands = [c for c in by_name.get(f["name_l"], []) if _path_key(c["path"]) not in assigned] or [f]
            pool = []
            for c in cands:
                sc, evc = _score_file(c, ctxs[i], mention={"stem": True}, sibling_dirs=pair_dirs[i],
                                      recent_cut=recent_cut, session_dirs=session_dirs)
                pool.append((sc, c, evc))
            pool.sort(key=lambda x: -x[0])
            score, f, ev = pool[0]
            if score < 58:
                continue
            if len(pool) > 1 and score - pool[1][0] < 4:
                continue
            record(i, f, score, ev, "stem")

    # 第四轮：没被提及的近期文件——必须「正文明显吻合（≥42%）」且「标题 / 名称 / 时间」至少一项佐证，才归属
    rest = [f for f in entries if _path_key(f["path"]) not in assigned and f["mtime"] >= recent_cut]
    for f in rest:
        if not f.get("_content_loaded") and time.time() - ct0 <= CONTENT_BUDGET_S + 0.8:
            _load_content(f)
        if not f.get("keys"):
            continue
        pool = []
        for i, c in enumerate(ctxs):
            if len(by_index[i]) >= MAX_PER_PAIR:
                continue
            score, ev = _score_file(f, c, mention=None, sibling_dirs=None, recent_cut=recent_cut, session_dirs=None)
            kinds = {e[0]: e[1] for e in ev}
            if kinds.get("content", 0) < 24:
                continue
            if not (kinds.get("title", 0) >= 45 or kinds.get("name", 0) >= 14 or kinds.get("time", 0) >= 20):
                continue
            if score >= 52:
                pool.append((score, i, ev))
        if not pool:
            continue
        pool.sort(key=lambda x: -x[0])
        if len(pool) > 1 and pool[0][0] - pool[1][0] < 8:
            continue
        score, i, ev = pool[0]
        record(i, f, score, ev, "inferred")

    # ---- 收尾：编号、未归属、缺失、统计
    for lst in by_index:
        lst.sort(key=lambda a: (-a["score"], a["name"]))
        for k, a in enumerate(lst, 1):
            a["aid"] = "a%d" % k

    unmatched = []
    for f in entries:
        if _path_key(f["path"]) in assigned:
            continue
        if f["mtime"] >= now - 3 * 86400:      # 只把最近 3 天的当作「未归属」提示，避免噪音
            unmatched.append({"name": f["name"], "dir": f["dir"], "mtime": f["mtime"], "mtime_iso": f["mtime_iso"],
                              "size": f["size"]})
    unmatched.sort(key=lambda x: -x["mtime"])
    unmatched = unmatched[:20]

    missing = _missing_refs(ctxs, entries)
    matched_n = sum(len(x) for x in by_index)
    stats = {
        "pairs": len(ctxs), "roots": len(roots), "scanned": scan_info["files"], "scan_dirs": scan_info["dirs"],
        "scan_truncated": scan_info["truncated"], "matched": matched_n, "matched_pairs": sum(1 for x in by_index if x),
        "unmatched": len(unmatched), "missing": len(missing), "skipped": len(skipped),
    }
    if scan_info["truncated"]:
        notes.append("扫描达到时间 / 数量预算，只索引了部分目录；可在 GX_QA_SCAN_ROOTS 里直接指定常用输出目录")
    elapsed = int((time.time() - t0) * 1000)
    return {
        "ok": True, "by_index": by_index, "unmatched": unmatched, "missing": missing,
        "stats": stats, "roots": [{"path": r["path"], "source": r["source"]} for r in roots],
        "notes": notes, "elapsed_ms": elapsed,
    }
