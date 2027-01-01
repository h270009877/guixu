# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.27 阅读室 · 原书解析（全部本地离线，不联网、不调用 AI）。

支持格式（均为可免费商用的开源实现）：
  - PDF（文字版）：pypdf（BSD-3-Clause）逐页抽字 + 书签目录切章；双栏/表格等排版会有长尾问题，交给「清洗 + 自检」
  - PDF（扫描版 / 图片版）：pypdfium2（BSD-3-Clause / Apache-2.0）逐页渲图 → RapidOCR（Apache-2.0，本地离线）识别
  - EPUB：标准库 zipfile + XML 直接读（OPF 书目 / spine 顺序 / nav 或 NCX 目录；天然带章节）；不用 EbookLib（AGPL）
  - DOCX：python-docx（MIT）读段落，按 Heading 切章
  - TXT / MD / HTML：编码探测（utf-8 → gb18030）后按标题行切章，找不到标题就按 8000 字左右分段
  - MOBI / AZW3：不支持，明确提示用 Calibre 转 EPUB（不绕 DRM）
  - 加密 / DRM：明确拒绝，不绕过

安全：格式白名单 + 扩展名与文件头（magic）一致性检查 + zip 解压总量/条目数限制（防压缩炸弹）+ 字段长度上限。
"""
import io
import json
import os
import posixpath
import re
import unicodedata
import zipfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from html import unescape

from core import ApiError

MAX_FILE_BYTES = 100 * 1024 * 1024          # 单文件上限 100MB
MAX_CHARS = 1_500_000                         # 单本正文上限约 150 万字（超出截断并提示）
MAX_ZIP_ENTRIES = 4000
MAX_ZIP_TOTAL_BYTES = 400 * 1024 * 1024
# PDF 文字层可能不可读，需要用本机 OCR 重建；上限同时约束扫描版整本识别。
MAX_OCR_PAGES = 1200
MAX_VISION_OCR_PAGES = 24                    # OCR 不可用 / 识别为空时，本机视觉模型读图兜底最多处理多少页（很慢，封顶）
MIN_PDF_PAGE_CHARS = 40                       # 平均每页有效字数低于此值 → 判为扫描版
OCR_RENDER_SCALE = 1.5                        # 扫描页渲图倍率：1.5 对中文正文足够，比 2.0 省约 20% 时间
OCR_ENGINE_THREADS = 2                        # 每个并行 OCR 引擎的 ONNX intra-op 线程数
OCR_MAX_WORKERS = 8                           # 扫描版逐页 OCR 最多并行路数（按 CPU 核数自适应，封顶 8）
OCR_CACHE_VERSION = "v1"                      # 逐页 OCR 缓存格式版本（渲图倍率变化自动失效）
CHAPTER_FALLBACK_SIZE = 9000

FORMAT_BY_EXT = {
    ".pdf": "pdf", ".epub": "epub", ".docx": "docx", ".txt": "txt",
    ".md": "md", ".markdown": "md", ".html": "html", ".htm": "html",
}
UNSUPPORTED_EBOOK = {".mobi": "MOBI", ".azw3": "AZW3", ".azw": "AZW", ".kf8": "KF8"}
FORMAT_LABEL = {"pdf": "PDF", "epub": "EPUB", "docx": "Word 文档", "txt": "纯文本", "md": "Markdown", "html": "网页"}
ACCEPT_TEXT = "PDF / EPUB / DOCX / TXT / MD / HTML"

_HEAD_RE = re.compile(
    r"^\s*(?:"
    r"(第[0-9０-９零〇一二三四五六七八九十百千万两]{1,8}[章回卷部篇节集])"
    r"|((?:Chapter|CHAPTER|Part|PART|Section|SECTION)\s*(?:[0-9]{1,3}|[IVXLC]{1,8}))"
    r"|((?:序言|序章|前言|引言|导言|导语|楔子|尾声|后记|结语|附录|致谢|跋|自序|推荐序|译者序)(?:\s|$|[：:]))"
    r"|(#{1,3}\s+\S.*)"
    r")"
)
_SENT_END = ("。", "，", "；", "！", "？", ",", ";", ".", "…")
_CTRL_RE = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\ufeff]")


# ---------------------------------------------------------------- 嗅探与校验

def sniff(filename, data):
    """按扩展名 + 文件头校验格式；返回 (fmt, ext)。"""
    name = str(filename or "").strip() or "未命名"
    ext = os.path.splitext(name)[1].lower()
    if ext in UNSUPPORTED_EBOOK:
        raise ApiError("ebook_format_unsupported",
                       "暂不支持 %s 格式：这类文件几乎都带 DRM（数字版权保护），归墟不做绕过。"
                       "请先用电子书管理工具（如 Calibre）把它转换成 EPUB，再重新上传。" % UNSUPPORTED_EBOOK[ext], 400)
    fmt = FORMAT_BY_EXT.get(ext)
    if not fmt:
        raise ApiError("bad_format", "只支持 %s 格式（收到扩展名 %s）" % (ACCEPT_TEXT, ext or "（无）"), 400)
    if not data:
        raise ApiError("empty_file", "文件是空的（0 字节）", 400)
    if len(data) > MAX_FILE_BYTES:
        raise ApiError("file_too_large", "文件超过 %d MB 上限，请压缩或拆分后再上传" % (MAX_FILE_BYTES // (1024 * 1024)), 400)
    if fmt == "pdf" and not data[:1024].lstrip().startswith(b"%PDF"):
        raise ApiError("bad_format", "文件内容不像 PDF（文件头不是 %PDF），请确认扩展名没有改错", 400)
    if fmt in ("epub", "docx"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except Exception:
            raise ApiError("bad_format", "文件已损坏或不是有效的 %s（不是 zip 容器）" % FORMAT_LABEL[fmt], 400) from None
        names = set(zf.namelist()[:MAX_ZIP_ENTRIES])
        if fmt == "epub" and not ({n for n in names if n.lower() == "meta-inf/container.xml"}):
            raise ApiError("bad_format", "文件不像 EPUB（缺少 META-INF/container.xml），请确认扩展名没有改错", 400)
        if fmt == "docx" and "word/document.xml" not in names:
            raise ApiError("bad_format", "文件不像 DOCX（缺少 word/document.xml；如果是老式 .doc，请先另存为 .docx）", 400)
        _zip_guard(zf)
    return fmt, ext


def _zip_guard(zf):
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ApiError("bad_format", "压缩容器内文件数异常（%d 个），已拒绝解析" % len(infos), 400)
    total = sum(max(0, i.file_size or 0) for i in infos)
    if total > MAX_ZIP_TOTAL_BYTES:
        raise ApiError("bad_format", "压缩容器解压后超过 %d MB，已拒绝解析" % (MAX_ZIP_TOTAL_BYTES // (1024 * 1024)), 400)


# ---------------------------------------------------------------- 文本清洗

def clean_text(t):
    t = str(t or "").replace("\r\n", "\n").replace("\r", "\n")
    t = _CTRL_RE.sub("", t)
    t = t.replace("\u00a0", " ").replace("\u3000", " ")
    lines = [ln.rstrip() for ln in t.split("\n")]
    t = "\n".join(lines)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _non_ws_len(t):
    return len(re.sub(r"\s+", "", t or ""))


def norm_for_quote(s):
    """引文比对用：去掉空白与常见标点，只留文字本身。"""
    return re.sub(r"[\s\"'“”‘’「」『』,，.。;；:：!！?？—\-…()（）\[\]【】《》<>·、]", "", str(s or "")).lower()


def _strip_running_lines(page_texts):
    """去掉 PDF 每页重复出现的页眉 / 页脚（数字归一后统计占比 ≥ 30% 的短行）。"""
    pages = [p.split("\n") for p in page_texts if p.strip()]
    n = len(pages)
    if n < 4:
        return page_texts

    def norm(ln):
        return re.sub(r"\d+", "#", ln.strip())[:40]

    cnt = {}
    for lines in pages:
        seen = set()
        for ln in (lines[0], lines[-1]):
            k = norm(ln)
            if 1 <= len(k) <= 30 and k not in seen:
                seen.add(k)
                cnt[k] = cnt.get(k, 0) + 1
    bad = {k for k, c in cnt.items() if c >= max(4, int(n * 0.3)) and re.search(r"[\d#]", k) or c >= max(4, int(n * 0.5))}
    out = []
    for p in page_texts:
        lines = p.split("\n")
        while lines and norm(lines[0]) in bad:
            lines = lines[1:]
        while lines and norm(lines[-1]) in bad:
            lines = lines[:-1]
        out.append("\n".join(lines))
    return out


# ---------------------------------------------------------------- 通用切章

def _split_by_headings(text, max_chapters=300):
    lines = text.split("\n")
    hits = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or len(s) > 60:
            continue
        if _HEAD_RE.match(s) and not s.endswith(_SENT_END):
            title = re.sub(r"^#+\s*", "", s).strip()
            hits.append((i, title[:60]))
    if len(hits) < 2 or len(hits) > max_chapters:
        return None
    chapters = []
    pre = "\n".join(lines[:hits[0][0]]).strip()
    if len(pre) >= 200:
        chapters.append({"title": "开篇", "text": pre})
    for k, (i, title) in enumerate(hits):
        j = hits[k + 1][0] if k + 1 < len(hits) else len(lines)
        body = "\n".join(lines[i + 1:j]).strip()
        if len(body) < 20:
            continue       # 目录行 / 空标题
        chapters.append({"title": title or ("第 %d 章" % (len(chapters) + 1)), "text": body})
    if len(chapters) < 2:
        return None
    return chapters


def _split_by_size(text, size=CHAPTER_FALLBACK_SIZE):
    text = text.strip()
    if not text:
        return []
    chunks, cur, cur_len = [], [], 0
    for para in text.split("\n\n"):
        p = para.strip()
        if not p:
            continue
        if cur and cur_len + len(p) > size and cur_len >= size * 0.4:
            chunks.append("\n\n".join(cur))
            cur, cur_len = [], 0
        cur.append(p)
        cur_len += len(p) + 2
    if cur:
        chunks.append("\n\n".join(cur))
    out = []
    for c in chunks:
        if len(c) < 20:
            if out:
                out[-1]["text"] += "\n\n" + c
            continue
        out.append({"title": "第 %d 部分" % (len(out) + 1), "text": c})
    return out


def finalize(chapters, warnings, max_chars=MAX_CHARS):
    """清洗、截断、去掉过短章节；返回 (chapters, fulltext, chars)。"""
    out, total, truncated = [], 0, False
    for ch in chapters or []:
        t = clean_text(ch.get("text"))
        title = clean_text(ch.get("title")) or ("第 %d 章" % (len(out) + 1))
        title = re.sub(r"\s+", " ", title)[:80]
        if _non_ws_len(t) < 20:
            continue
        if total >= max_chars:
            truncated = True
            break
        if total + len(t) > max_chars:
            t = t[:max(0, max_chars - total)]
            truncated = True
        out.append({"title": title, "text": t})
        total += len(t)
    if truncated:
        warnings.append("正文超过 %d 万字上限，已截断（只读了前面的部分）" % (max_chars // 10000))
    fulltext = "\n\n".join(c["text"] for c in out)
    return out, fulltext, len(fulltext)


# ---------------------------------------------------------------- PDF

def _flatten_outline(reader):
    out = []

    def walk(items, depth=0):
        for it in items or []:
            if isinstance(it, list):
                walk(it, depth + 1)
                continue
            try:
                pno = reader.get_destination_page_number(it)
            except Exception:  # noqa: BLE001
                pno = None
            title = str(getattr(it, "title", "") or "").strip()
            title = re.sub(r"\s+", " ", title)
            if title and isinstance(pno, int) and pno >= 0 and len(title) <= 80:
                out.append((pno, title, depth))

    try:
        walk(reader.outline or [])
    except Exception:  # noqa: BLE001
        return []
    return out


def _split_pdf_with_outline(page_texts, outline, warnings):
    page_offsets, parts, pos = [], [], 0
    for t in page_texts:
        page_offsets.append(pos)
        parts.append(t)
        pos += len(t) + 2
    full = "\n\n".join(parts)
    marks = []
    for pno, title, _depth in outline:
        if 0 <= pno < len(page_offsets):
            marks.append((page_offsets[pno], title))
    # 去掉位置重复的（同一页多个书签只留最前面一个）
    dedup, seen = [], set()
    for p, title in sorted(marks, key=lambda x: x[0]):
        key = p // 50
        if key in seen:
            continue
        seen.add(key)
        dedup.append((p, title))
    if len(dedup) < 2:
        return None
    chapters = []
    pre = full[:dedup[0][0]].strip()
    if len(pre) >= 200:
        chapters.append({"title": "开篇", "text": pre})
    for k, (p, title) in enumerate(dedup):
        end = dedup[k + 1][0] if k + 1 < len(dedup) else len(full)
        body = full[p:end].strip()
        lines = body.split("\n")
        if lines and _similar_title(lines[0], title):
            body = "\n".join(lines[1:]).strip()
        if len(body) < 20:
            continue
        chapters.append({"title": title, "text": body})
    return chapters if len(chapters) >= 2 else None


def _similar_title(line, title):
    a = norm_for_quote(line)[:24]
    b = norm_for_quote(title)[:24]
    if not a or not b:
        return False
    return a in b or b in a or (len(a) >= 6 and a[:6] == b[:6])


def _pdf_text_layer_garbled(page_texts):
    """识别 PDF 的“假文字层”（有字但编码坏了），避免把乱码直接当原文展示。

    两类已复现样本：
    1. Identity-H 子集字体缺少 ToUnicode：抽出大量西里尔/希腊/彝文等混排字母；
    2. 旧式字体的字节被按 ASCII 抽取：字母元音比例反常低且不同字符很少。

    正常中文（含中英混排）、正常英文、俄文单语书不会同时满足对应条件。
    """
    text = "".join(str(t or "") for t in (page_texts or []))
    chars = [c for c in text if not c.isspace()]
    n = len(chars)
    if n < 120:
        return False
    cjk = ascii_letters = other_alpha = vowels = 0
    scripts = set()
    for c in chars:
        if "\u4e00" <= c <= "\u9fff":
            cjk += 1
        elif "a" <= c.lower() <= "z":
            ascii_letters += 1
            if c.lower() in "aeiou":
                vowels += 1
        elif c.isalpha():
            other_alpha += 1
            # 中文书名/英文里偶尔出现的重音字母不算异常；多文字体系混排才可疑。
            name = unicodedata.name(c, "")
            if name and not name.startswith(("CJK ", "LATIN ")):
                scripts.add(name.split(" ", 1)[0])
    # 第一类：非中文主体却混入三种以上异常文字体系，且几乎没有正常中文。
    if cjk / n < 0.08 and other_alpha / n >= 0.20 and len(scripts) >= 3:
        return True
    # 第二类：英文字母占多数，但元音比例和常用字符分布都不像自然语言。
    if ascii_letters / n >= 0.55 and vowels / max(1, ascii_letters) < 0.29 and len(set(chars)) <= 45:
        return True
    return False


def _ocr_workers(total):
    """扫描版 OCR 并行路数：按 CPU 核数自适应（避免每引擎独占全部核导致线程争抢），封顶 OCR_MAX_WORKERS。"""
    cpu = os.cpu_count() or 2
    if total <= 2 or cpu <= 2:
        return 1
    if cpu <= 4:
        return min(2, total)
    return max(2, min(OCR_MAX_WORKERS, cpu // 2, total))


def _ocr_cache_load(cache_dir, total):
    """读取未完成 OCR 的逐页缓存（页码总数 / 渲染倍率 / 版本对不上则作废并清掉旧页）。"""
    if not cache_dir:
        return {}, 0
    meta_path = os.path.join(cache_dir, "meta.json")
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:  # noqa: BLE001
        meta = None
    ok = (isinstance(meta, dict) and meta.get("total") == total
          and meta.get("scale") == OCR_RENDER_SCALE and meta.get("v") == OCR_CACHE_VERSION)
    if not ok:
        try:
            for name in os.listdir(cache_dir):
                if name.startswith("p_") and name.endswith(".txt"):
                    os.remove(os.path.join(cache_dir, name))
        except Exception:  # noqa: BLE001
            pass
        return {}, 0
    out = {}
    for i in range(total):
        p = os.path.join(cache_dir, "p_%04d.txt" % (i + 1))
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                out[i] = f.read()
        except Exception:  # noqa: BLE001
            pass
    return out, len(out)


def _ocr_cache_init(cache_dir, total):
    if not cache_dir:
        return
    try:
        os.makedirs(cache_dir, exist_ok=True)
        tmp = os.path.join(cache_dir, "meta.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": OCR_CACHE_VERSION, "total": total, "scale": OCR_RENDER_SCALE}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(cache_dir, "meta.json"))
    except Exception:  # noqa: BLE001
        pass


def _ocr_cache_save(cache_dir, idx, text):
    if not cache_dir:
        return
    p = os.path.join(cache_dir, "p_%04d.txt" % (idx + 1))
    try:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text or "")
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001
        pass


def _jpeg_has_ink(raw, thresh=170, min_ratio=0.0015):
    """粗判一页图里有没有「墨迹」（深色像素够不够多）：避免把纯空白页也丢给视觉模型。"""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert("L")
        im.thumbnail((160, 160))
        px = im.tobytes()
        if not px:
            return False
        dark = sum(1 for v in px if v < thresh)
        return (dark / float(len(px))) >= min_ratio
    except Exception:  # noqa: BLE001
        return True


def _pdf_ocr(data, warnings, on_progress=None, cache_dir=None, vision_fn=None):
    """扫描版 PDF：多页并行渲图 → RapidOCR，返回按页码顺序排列的 page_texts。
    - 每页独立渲图 + 识别，结果按页序拼回，顺序与串行完全一致；
    - 每个工作线程独立 RapidOCR 实例并限制 ONNX 线程数，避免多个引擎抢核；
    - cache_dir 传入时逐页落盘，强行停止 / 中断后「继续读」只补未识别页；
    - vision_fn（可选，JPEG 字节 → 文字）：RapidOCR 装不上/不可用，或某页 OCR 没认出字而页面有墨迹时，
      改用本机视觉模型逐页读图兜底（最多 MAX_VISION_OCR_PAGES 页），结果同样写页缓存。"""
    try:
        import pypdfium2 as pdfium
    except Exception:  # noqa: BLE001
        raise ApiError("ocr_dep_missing",
                       "这本 PDF 是扫描版（抽不出文字），需要逐页做 OCR：请先在虚拟环境安装 pypdfium2（pip install pypdfium2）", 400) from None
    from services import ocr as ocr_svc
    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as e:  # noqa: BLE001
        raise ApiError("pdf_unreadable", "PDF 文件无法打开（可能损坏或加密）：" + str(e)[:80], 400) from None
    vision_used = [0]
    vision_failed = [0]
    ocr_dead = [None]

    def _render_page_jpeg(i):
        page = pdf[i]
        try:
            img = page.render(scale=OCR_RENDER_SCALE).to_pil()
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=86)
            return buf.getvalue()
        finally:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass

    try:
        n = len(pdf)
        total = min(n, MAX_OCR_PAGES)
        if n > MAX_OCR_PAGES:
            warnings.append("扫描版共 %d 页，超过 %d 页上限，只识别了前 %d 页" % (n, MAX_OCR_PAGES, MAX_OCR_PAGES))
        cached, cached_n = _ocr_cache_load(cache_dir, total)
        _ocr_cache_init(cache_dir, total)
        if cached_n:
            warnings.append("OCR 续跑：复用上次已识别的 %d 页缓存，只补剩余 %d 页" % (cached_n, total - cached_n))
        texts = [cached.get(i, "") for i in range(total)]
        done_n = [cached_n]
        if cached_n and on_progress:
            on_progress(cached_n, total)
        todo = [i for i in range(total) if i not in cached]
        # 测试替身 / 单页场景走原来的串行调用；真实 recognizer 才启用并行工作线程
        orig_recognize = getattr(ocr_svc, "_ORIGINAL_RECOGNIZE", None)
        real_recognize = bool(orig_recognize is not None and ocr_svc.recognize is orig_recognize)

        if real_recognize and todo:
            # 先探一次 OCR 引擎能不能用：装不上 / 初始化失败 → 直接改走本机视觉模型兜底
            try:
                ocr_svc._get_engine()
            except ApiError as _e:
                if _e.code != "ocr_unavailable":
                    raise
                if not vision_fn:
                    raise
                ocr_dead[0] = _e.message or "本机 OCR 不可用"

        if ocr_dead[0]:
            warnings.append("本机 OCR 不可用（%s），已改用本机视觉模型逐页读图转写（较慢、可能有识别错字）" % str(ocr_dead[0])[:70])
        elif todo:
            workers = _ocr_workers(len(todo)) if real_recognize else 1
            if workers <= 1:
                for i in todo:
                    page = pdf[i]
                    try:
                        img = page.render(scale=OCR_RENDER_SCALE).to_pil()
                        buf = io.BytesIO()
                        img.convert("RGB").save(buf, format="JPEG", quality=86)
                        res = ocr_svc.recognize(buf.getvalue())
                        texts[i] = res.get("text") or ""
                    except ApiError:
                        raise
                    except Exception:  # noqa: BLE001
                        texts[i] = ""
                    finally:
                        try:
                            page.close()
                        except Exception:  # noqa: BLE001
                            pass
                    _ocr_cache_save(cache_dir, i, texts[i])
                    done_n[0] += 1
                    if on_progress:
                        on_progress(done_n[0], total)
            else:
                def ocr_worker(raw):
                    try:
                        ocr_svc.use_thread_engine(OCR_ENGINE_THREADS)
                        res = ocr_svc.recognize(raw)
                        return res.get("text") or ""
                    except ApiError:
                        raise
                    except Exception:  # noqa: BLE001
                        return ""

                pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gx-ocr")
                todo_iter = iter(todo)
                pending = {}
                exhausted = False

                def fill_pending():
                    # 渲图留在主线程（PDFium 不做跨线程共享），同时最多排队 2×路数张图，边渲边识别
                    nonlocal exhausted
                    while not exhausted and len(pending) < workers * 2:
                        try:
                            idx = next(todo_iter)
                        except StopIteration:
                            exhausted = True
                            break
                        try:
                            raw = _render_page_jpeg(idx)
                        except ApiError:
                            raise
                        except Exception:  # noqa: BLE001
                            texts[idx] = ""
                            _ocr_cache_save(cache_dir, idx, "")
                            done_n[0] += 1
                            if on_progress:
                                on_progress(done_n[0], total)
                            continue
                        pending[pool.submit(ocr_worker, raw)] = idx

                ok = False
                try:
                    fill_pending()
                    while pending:
                        done_set, _ = wait(list(pending), return_when=FIRST_COMPLETED)
                        for fut in done_set:
                            idx = pending.pop(fut)
                            try:
                                text = fut.result()
                            except ApiError:
                                raise
                            except Exception:  # noqa: BLE001
                                text = ""
                            texts[idx] = text
                            _ocr_cache_save(cache_dir, idx, text)
                            done_n[0] += 1
                            if on_progress:
                                on_progress(done_n[0], total)
                        fill_pending()
                    ok = True
                finally:
                    if ok:
                        pool.shutdown(wait=True)
                    else:
                        pending_all = list(pending)
                        pool.shutdown(wait=False, cancel_futures=True)
                        for fut in pending_all:
                            fut.cancel()

        # ---- 视觉模型兜底：OCR 整机不可用 → 全部待识别页；否则只救「有墨迹但 OCR 一个字都没认出」的页
        if vision_fn and todo:
            if ocr_dead[0]:
                need = [(i, True) for i in todo]
            else:
                need = [(i, False) for i in todo if not (texts[i] or "").strip()]
            tried = 0
            skipped_cap = False
            for idx, uncounted in need:
                if tried >= MAX_VISION_OCR_PAGES:
                    skipped_cap = True
                    break
                try:
                    raw = _render_page_jpeg(idx)
                except Exception:  # noqa: BLE001
                    raw = None
                if not raw:
                    if uncounted:
                        done_n[0] += 1
                        if on_progress:
                            on_progress(done_n[0], total)
                    continue
                if not ocr_dead[0] and not _jpeg_has_ink(raw):
                    continue        # 空白页 / 插图页，不值得让视觉模型瞎猜
                tried += 1
                vtxt = ""
                try:
                    vtxt = str(vision_fn(raw) or "").strip()
                    if vtxt:
                        vision_used[0] += 1
                    else:
                        vision_failed[0] += 1
                except Exception:  # noqa: BLE001
                    vision_failed[0] += 1
                if vtxt or uncounted:
                    texts[idx] = vtxt
                    _ocr_cache_save(cache_dir, idx, texts[idx])
                if uncounted:
                    done_n[0] += 1
                    if on_progress:
                        on_progress(done_n[0], total)
            if tried:
                warnings.append("其中 %d 页改由本机视觉模型读图转写%s"
                                % (vision_used[0], ("（%d 页没读出文字）" % vision_failed[0]) if vision_failed[0] else ""))
            if skipped_cap:
                warnings.append("本机视觉模型兜底最多处理前 %d 页，其余页留空（修复 OCR 后点「继续读」可补）" % MAX_VISION_OCR_PAGES)
    finally:
        try:
            pdf.close()
        except Exception:  # noqa: BLE001
            pass
    if vision_used[0]:
        warnings.append("已按扫描版逐页 OCR 识别（%d 页，其中 %d 页由本机视觉模型兜底）：识别可能有错字，建议审阅时留意原文引用"
                        % (len(texts), vision_used[0]))
    else:
        warnings.append("已按扫描版逐页 OCR 识别（%d 页）：识别可能有错字，建议审阅时留意原文引用" % len(texts))
    return texts


def _pdf_parse(data, warnings, allow_ocr=True, on_progress=None, ocr_cache_dir=None, vision_fn=None):
    try:
        import pypdf
    except Exception:  # noqa: BLE001
        raise ApiError("parse_dep_missing", "缺少 PDF 解析依赖 pypdf：请执行 pip install -r app/requirements.txt", 500) from None
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ApiError("pdf_unreadable", "PDF 文件无法解析（可能损坏）：" + str(e)[:80], 400) from None
    if getattr(reader, "is_encrypted", False):
        ok = 0
        try:
            ok = reader.decrypt("")
        except Exception:  # noqa: BLE001
            ok = 0
        if not ok:
            raise ApiError("pdf_encrypted", "这个 PDF 已加密（需要密码才能读取正文），归墟不做解密破解，请用无密码版本再上传", 400)
    try:
        pages = list(reader.pages)
    except Exception as e:  # noqa: BLE001
        raise ApiError("pdf_unreadable", "PDF 页读取失败（可能加密或损坏）：" + str(e)[:80], 400) from None
    n = len(pages)
    if n == 0:
        raise ApiError("pdf_empty", "PDF 没有任何页面", 400)
    page_texts = []
    for pg in pages:
        try:
            t = pg.extract_text() or ""
        except Exception:  # noqa: BLE001
            t = ""
        page_texts.append(t)
    meta_title, meta_author = "", ""
    try:
        info = reader.metadata or {}
        meta_title = str(info.get("/Title") or "").strip()
        meta_author = str(info.get("/Author") or "").strip()[:60]
    except Exception:  # noqa: BLE001
        pass
    nonws = sum(_non_ws_len(t) for t in page_texts)
    ocr_used, ocr_pages, pages_used = False, 0, n
    if n and nonws / n < MIN_PDF_PAGE_CHARS:
        if not allow_ocr:
            raise ApiError("pdf_needs_ocr", "这个 PDF 抽不出文字（像是扫描版 / 图片版），需要 OCR 识别", 400)
        warnings.append("PDF 抽不出文字（平均每页 %d 字），判断是扫描版 / 图片版，改用逐页 OCR" % int(nonws / n))
        page_texts = _pdf_ocr(data, warnings, on_progress=on_progress, cache_dir=ocr_cache_dir, vision_fn=vision_fn)
        ocr_used, ocr_pages, pages_used = True, len(page_texts), len(page_texts)
    page_texts = [clean_text(t) for t in page_texts]
    garbled_ocr = False
    if not ocr_used:
        page_texts = _strip_running_lines(page_texts)
        # 有的 PDF 页面看着正常、文字层却缺 ToUnicode 或映射错乱。此时不能把
        # 乱码交给原文对照/模型；改用本机离线 OCR 从页面图像重建可读正文。
        if allow_ocr and n <= MAX_OCR_PAGES and _pdf_text_layer_garbled(page_texts):
            warnings.append("检测到 PDF 文字层编码异常，提取的文字不可读；已改用本机离线 OCR 重建原文（%d 页），识别结果可能有少量错字" % n)
            try:
                warn_from = len(warnings)
                page_texts = [clean_text(t) for t in _pdf_ocr(
                    data, warnings, on_progress=on_progress, cache_dir=ocr_cache_dir, vision_fn=vision_fn)]
                # _pdf_ocr 的固定文案面向扫描版；这里统一为“文字层重建”，避免误导。
                for i in range(warn_from, len(warnings)):
                    warnings[i] = warnings[i].replace("已按扫描版逐页 OCR 识别", "已用本机 OCR 逐页重建文字层").replace("扫描版共", "PDF 共")
                # OCR 会把纸质页眉/页脚一起读进来；重建时同样去掉反复出现的书眉/页码。
                page_texts = _strip_running_lines(page_texts)
                ocr_used, ocr_pages, pages_used, garbled_ocr = True, len(page_texts), len(page_texts), True
            except ApiError as e:
                if e.code not in ("ocr_dep_missing", "ocr_unavailable"):
                    raise
                warnings.append("本机 OCR 暂不可用，已保留原文字层；可修复 OCR 依赖后重新上传")
    full = "\n\n".join(t for t in page_texts if t)
    if _non_ws_len(full) < 30:
        if not ocr_used and allow_ocr and n <= MAX_OCR_PAGES:
            page_texts = _pdf_ocr(data, warnings, on_progress=on_progress, cache_dir=ocr_cache_dir, vision_fn=vision_fn)
            ocr_used, ocr_pages, pages_used = True, len(page_texts), len(page_texts)
            full = "\n\n".join(clean_text(t) for t in page_texts if t and clean_text(t))
        if _non_ws_len(full) < 30:
            raise ApiError("pdf_no_text", "这个 PDF 里没有可读的文字（扫描件且 OCR 也没认出内容）；可以换清晰一点的版本再上传", 400)
    chapters = None
    # 扫描版仍沿用原逻辑；文字层损坏但书签完整时，书签页号可用于 OCR 文本切章。
    outline = _flatten_outline(reader) if (not ocr_used or garbled_ocr) else []
    if outline:
        chapters = _split_pdf_with_outline(page_texts, outline, warnings)
    if not chapters:
        chapters = _split_by_headings(full)
    if not chapters:
        chapters = _split_by_size(full, 9000)
        warnings.append("没有找到清晰的章节标题，按约 %d 字一段分成 %d 段" % (9000, len(chapters)))
    return {"title": meta_title, "author": meta_author, "chapters": chapters, "pages": pages_used,
            "ocr": ocr_used, "ocr_pages": ocr_pages, "outline": bool(outline)}


# ---------------------------------------------------------------- EPUB

def _xhtml_doc(txt):
    """XHTML 字节 → lxml 文档：去掉 XML 声明与命名空间（否则 lxml.html 认不出 nav / h1）。"""
    t = re.sub(r"^\s*<\?xml[^>]*\?>", "", str(txt or ""), count=1)
    t = re.sub(r'\sxmlns(?::[A-Za-z0-9_-]+)?="[^"]*"', "", t)
    t = re.sub(r"\sepub:[A-Za-z_-]+=\"[^\"]*\"", "", t)
    from lxml import html as LH
    return LH.fromstring(t)


def _epub_text_of(raw_bytes):
    txt = raw_bytes.decode("utf-8", "replace") if isinstance(raw_bytes, (bytes, bytearray)) else str(raw_bytes)
    try:
        doc = _xhtml_doc(txt)
    except Exception:  # noqa: BLE001
        return clean_text(re.sub(r"<[^>]+>", "\n", txt))
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    blocks = doc.xpath("//h1|//h2|//h3|//h4|//p|//li|//blockquote|//pre|//div[not(*)]|//td|//th")
    if blocks:
        lines = [clean_text(el.text_content()) for el in blocks]
        return "\n".join(x for x in lines if x)
    return clean_text(doc.text_content() or "")


def _epub_first_heading(raw_bytes):
    try:
        doc = _xhtml_doc(raw_bytes.decode("utf-8", "replace"))
        for tag in ("h1", "h2", "h3", "title"):
            els = doc.xpath("//" + tag)
            if els:
                t = clean_text(els[0].text_content())
                if t:
                    return re.sub(r"\s+", " ", t)[:80]
    except Exception:  # noqa: BLE001
        pass
    return ""


def _epub_parse(data, warnings):
    from xml.etree import ElementTree as ET
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
        names = {n: n for n in zf.namelist()}
        container = zf.read("META-INF/container.xml").decode("utf-8", "replace")
        croot = ET.fromstring(container)
        opf_path = None
        for el in croot.iter():
            if str(el.tag).lower().endswith("rootfile"):
                opf_path = el.attrib.get("full-path") or opf_path
                break
        if not opf_path or opf_path not in names:
            raise ApiError("epub_unreadable", "EPUB 缺少 OPF 书目文件（rootfile），无法解析", 400)
        opf_raw = zf.read(opf_path)
        oroot = ET.fromstring(opf_raw)
        title, author = "", ""
        for el in oroot.iter():
            tag = str(el.tag)
            if tag.endswith("}title") and not title and (el.text or "").strip():
                title = (el.text or "").strip()
            elif tag.endswith("}creator") and not author and (el.text or "").strip():
                author = (el.text or "").strip()[:60]
        manifest, spine = {}, []
        for el in oroot.iter():
            tag = str(el.tag.split("}")[-1])
            if tag == "item":
                manifest[el.attrib.get("id") or ""] = {"href": el.attrib.get("href") or "",
                                                      "type": el.attrib.get("media-type") or "",
                                                      "props": el.attrib.get("properties") or ""}
            elif tag == "itemref":
                spine.append(el.attrib.get("idref") or "")
        base = posixpath.dirname(opf_path)

        def full_path(href):
            h = href.split("#")[0]
            h = posixpath.normpath(posixpath.join(base, h)) if base else posixpath.normpath(h)
            return h.lstrip("/")

        toc_map = {}
        # EPUB3 nav
        nav_href = None
        for m in manifest.values():
            if "nav" in (m["props"] or ""):
                nav_href = m["href"]
        if nav_href and full_path(nav_href) in names:
            try:
                doc = _xhtml_doc(zf.read(full_path(nav_href)).decode("utf-8", "replace"))
                for a in doc.xpath("//nav//a[@href]"):
                    hp = full_path(str(a.get("href")))
                    t = clean_text(a.text_content())
                    if t and hp not in toc_map:
                        toc_map[hp] = re.sub(r"\s+", " ", t)[:80]
            except Exception:  # noqa: BLE001
                pass
        # EPUB2 NCX
        ncx_href = None
        for el in oroot.iter():
            if str(el.tag.split("}")[-1]) == "spine":
                ncx_href = el.attrib.get("{http://www.idpf.org/2007/opf}toc") or el.attrib.get("toc")
        if ncx_href and ncx_href in manifest and full_path(manifest[ncx_href]["href"]) in names:
            try:
                nroot = ET.fromstring(zf.read(full_path(manifest[ncx_href]["href"])))
                for np in nroot.iter():
                    if str(np.tag.split("}")[-1]) == "navPoint":
                        lab = None
                        content = None
                        for ch in np:
                            t = str(ch.tag.split("}")[-1])
                            if t == "navLabel":
                                lab = "".join(ch.itertext()).strip()
                            elif t == "content":
                                src = ch.attrib.get("src") or ""
                                content = full_path(src)
                        if lab and content and content not in toc_map:
                            toc_map[content] = re.sub(r"\s+", " ", lab)[:80]
            except Exception:  # noqa: BLE001
                pass
        chapters = []
        for idref in spine:
            m = manifest.get(idref)
            if not m:
                continue
            mt = (m["type"] or "").lower()
            if mt and ("html" not in mt):
                continue
            fp = full_path(m["href"])
            if fp not in names:
                continue
            raw = zf.read(fp)
            body = _epub_text_of(raw)
            if _non_ws_len(body) < 50:
                continue
            t = toc_map.get(fp) or _epub_first_heading(raw) or ("第 %d 部分" % (len(chapters) + 1))
            chapters.append({"title": t, "text": body})
        if not chapters:
            raise ApiError("epub_no_text", "EPUB 里没有读到正文（可能文件损坏或只有图片）", 400)
        full = "\n\n".join(c["text"] for c in chapters)
        if len(chapters) < 2:
            alt = _split_by_headings(full) or _split_by_size(full, 9000)
            if alt:
                chapters = alt
        return {"title": title, "author": author, "chapters": chapters, "pages": 0, "ocr": False, "ocr_pages": 0, "outline": True}


# ---------------------------------------------------------------- DOCX

def _docx_parse(data, warnings):
    import docx
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        _zip_guard(zf)
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ApiError("docx_unreadable", "DOCX 文件无法解析（可能损坏）：" + str(e)[:80], 400) from None
    title, author = "", ""
    try:
        title = str(d.core_properties.title or "").strip()
        author = str(d.core_properties.author or "").strip()[:60]
    except Exception:  # noqa: BLE001
        pass
    chapters, cur_title, cur = [], "", []

    def flush():
        nonlocal cur
        if cur:
            body = "\n".join(cur).strip()
            if _non_ws_len(body) >= 20:
                chapters.append({"title": cur_title or ("第 %d 部分" % (len(chapters) + 1)), "text": body})
        cur = []

    for p in d.paragraphs:
        t = clean_text(p.text)
        if not t:
            continue
        style = ""
        try:
            style = (p.style.name or "") if p.style is not None else ""
        except Exception:  # noqa: BLE001
            style = ""
        m = re.match(r"(?i)^(heading|标题)\s*([1-9])", style)
        is_title = bool(m and int(m.group(2)) <= 2) or style.lower() == "title"
        if is_title and len(t) <= 80:
            flush()
            cur_title = re.sub(r"\s+", " ", t)[:80]
            continue
        cur.append(t)
    flush()
    for tb in d.tables:
        try:
            rows = []
            for row in tb.rows[:60]:
                cells = [clean_text(c.text).replace("\n", " ")[:60] for c in row.cells]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                block = "[表格]\n" + "\n".join(rows)
                if chapters:
                    chapters[-1]["text"] += "\n\n" + block
                else:
                    chapters.append({"title": "表格", "text": block})
                warnings.append("文档中的表格已按“单元格 | 单元格”文本化，版面关系会丢失")
        except Exception:  # noqa: BLE001
            continue
    if not chapters:
        raise ApiError("docx_no_text", "DOCX 里没有读到正文", 400)
    full = "\n\n".join(c["text"] for c in chapters)
    if len(chapters) < 2:
        alt = _split_by_headings(full) or _split_by_size(full, 9000)
        if alt:
            chapters = alt
    return {"title": title, "author": author, "chapters": chapters, "pages": 0, "ocr": False, "ocr_pages": 0, "outline": bool(chapters)}


# ---------------------------------------------------------------- TXT / MD / HTML

def _decode_text(data):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace"), "utf-8(有损)"


def _txt_parse(data, fmt, warnings):
    text, enc = _decode_text(data)
    if enc not in ("utf-8", "utf-8-sig"):
        warnings.append("文本不是 UTF-8，已按 %s 解码（如出现乱码可另存为 UTF-8 再传）" % enc)
    title, author = "", ""
    if fmt == "md":
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, flags=re.S)
        if m:
            for ln in m.group(1).split("\n"):
                kv = re.match(r"^\s*(title|author|标题|作者)\s*[:：]\s*(.+)$", ln)
                if kv:
                    if kv.group(1).lower() in ("title", "标题"):
                        title = kv.group(2).strip().strip("\"'")
                    else:
                        author = kv.group(2).strip().strip("\"'")[:60]
            text = text[m.end():]
        hm = re.search(r"^#\s+(.+)$", text, flags=re.M)
        if hm and not title:
            title = hm.group(1).strip()[:80]
    elif fmt == "html":
        try:
            doc = _xhtml_doc(text)
            for bad in doc.xpath("//script|//style"):
                bad.drop_tree()
            tt = doc.xpath("//title")
            title = clean_text(tt[0].text_content())[:80] if tt else ""
            body = "\n".join(x for x in (clean_text(el.text_content()) for el in doc.xpath("//h1|//h2|//h3|//p|//li|//blockquote")) if x)
            if _non_ws_len(body) >= 30:
                text = body
            else:
                text = clean_text(doc.text_content())
        except Exception:  # noqa: BLE001
            text = clean_text(re.sub(r"<[^>]+>", "\n", unescape(text)))
    text = clean_text(text)
    if _non_ws_len(text) < 30:
        raise ApiError("text_too_short", "文件内容太短（不到 30 字），不像一本书", 400)
    chapters = _split_by_headings(text) or _split_by_size(text, 9000)
    return {"title": title, "author": author, "chapters": chapters, "pages": 0, "ocr": False, "ocr_pages": 0, "outline": True}


# ---------------------------------------------------------------- 入口

def parse_document(data, filename, *, allow_ocr=True, max_chars=MAX_CHARS, on_progress=None, ocr_cache_dir=None, vision_fn=None):
    """解析原书字节 → 统一结构（含 chapters / fulltext / warnings）。
    ocr_cache_dir（可选）：扫描版 PDF 逐页 OCR 缓存目录，用于中断后断点续跑。
    vision_fn（可选）：本机视觉模型读图函数（JPEG 字节 → 文字）；RapidOCR 不可用或某页没认出字时兜底。"""
    fmt, _ext = sniff(filename, data)
    warnings = []
    if fmt == "pdf":
        r = _pdf_parse(data, warnings, allow_ocr=allow_ocr, on_progress=on_progress, ocr_cache_dir=ocr_cache_dir, vision_fn=vision_fn)
    elif fmt == "epub":
        r = _epub_parse(data, warnings)
    elif fmt == "docx":
        r = _docx_parse(data, warnings)
    else:
        r = _txt_parse(data, fmt, warnings)
    chapters, fulltext, chars = finalize(r["chapters"], warnings, max_chars=max_chars)
    if not chapters:
        raise ApiError("no_text", "没有从文件里读到正文内容", 400)
    stem = re.sub(r"[_]+", " ", os.path.splitext(str(filename or "未命名"))[0]).strip()
    title = clean_text(r.get("title") or "") or stem or "未命名书籍"
    if len(title) > 80:
        title = title[:80]
    author = clean_text(r.get("author") or "")[:60]
    return {
        "format": fmt, "format_label": FORMAT_LABEL.get(fmt, fmt), "title": title, "author": author,
        "chapters": chapters, "fulltext": fulltext, "chars": chars, "pages": int(r.get("pages") or 0),
        "ocr": bool(r.get("ocr")), "ocr_pages": int(r.get("ocr_pages") or 0),
        "chapters_count": len(chapters), "warnings": list(dict.fromkeys(warnings)), "stats": {},
    }
