# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」插件归档服务（v0.32.0；v0.33.0 增加生成文件附件）。

把桌面插件从目标窗口提取出来的问答对批量写入归墟知识库：
  · 逐条处理、互不牵连：某一条失败不影响其它条，失败项带 retryable 供插件重试；
  · 问题与答案完整写入条目正文（不截断；超长会明确失败而不是悄悄裁剪）；
  · 三重防重复：批内指纹、归档账本 `<data>/问答归档/已收录.json`、以及同标题条目里的
    `扩展/问答指纹.json`（账本丢失也能找回重复）；重复项不写库、返回已有条目的 id 供插件提示；
  · 每个新条目附带 `扩展/问答指纹.json`（指纹 + 来源 + 归档时间），并在操作日志里记一条
    `qa_archive` 汇总（成功 / 重复跳过 / 失败 条数，不写问答原文）；
  · v0.33.0 生成文件附件：每条问答可带 `attachments`（v0.34 起支持 MD / HTML / PDF / TXT / JSON / BAT /
    CMD / CSV / LOG / XML / YAML / INI / PS1 / SH / SQL 等文本类文件，由插件按「产生它的那轮问答」
    归属后传入）。后端逐项校验（格式白名单、单文件 ≤15MB、单条 ≤10 个、本批合计 ≤60MB、可读非空）后
    把原文件写入条目的 `附件/` 目录，并把「文件 ↔ 问答」的关联写进 `扩展/问答附件.json`
    与正文「## 附件」小节；附件校验失败时整条问答不写入（可重试），不会出现「有附件没问答」的半截数据。
    重复跳过的条目返回原条目已有的附件清单，便于插件提示「附件未重复保存」。

接口（routers/qa.py）：
  GET  /api/v1/qa/targets   可归档的知识库列表 + 默认库 / 默认分类
  POST /api/v1/qa/check     重复预检（只读）：插件勾选/展示列表时提前标出「已收录」+ 原条目附件数
  POST /api/v1/qa/archive   批量归档：返回 saved / duplicates / failed 三类明细与 summary
"""
import hashlib
import json
import os
import re
from datetime import datetime

from core import ApiError, clean_title, norm_tags, now_iso, read_json, write_json_atomic

LEDGER_REL = "问答归档/已收录.json"
DEFAULT_CATEGORY = "问答归档"
DEFAULT_TOPIC = "问答归档"
FINGERPRINT_REL = "扩展/问答指纹.json"
ATTACH_META_REL = "扩展/问答附件.json"

MAX_ITEMS = 100          # 单次归档最多条数
MAX_CHECK = 500          # 单次预检最多条数
MAX_QUESTION = 20000     # 问题字符上限（超过直接失败并提示，不截断）
MAX_ANSWER = 200000      # 答案字符上限（同上；约 20 万字）
TITLE_LIMIT = 48         # 条目标题最多字数（来自问题首行）

# v0.33.0 生成文件附件；v0.34.0 扩展 TXT / JSON / BAT 等文本、配置与脚本类格式
ATTACH_EXTS = {
    ".md": "MD", ".markdown": "MD",
    ".html": "HTML", ".htm": "HTML",
    ".pdf": "PDF",
    ".txt": "TXT", ".json": "JSON", ".bat": "BAT", ".cmd": "CMD", ".csv": "CSV", ".log": "LOG",
    ".xml": "XML", ".yaml": "YAML", ".yml": "YAML", ".ini": "INI", ".ps1": "PS1", ".sh": "SH", ".sql": "SQL",
}
ATTACH_FORMATS_LABEL = "MD / HTML / PDF / TXT / JSON / BAT 等"
MAX_ATTACHMENTS = 10                      # 单条问答最多附件数
MAX_ATTACH_BYTES = 15 * 1024 * 1024       # 单个附件上限 15 MB
MAX_ATTACH_TOTAL = 60 * 1024 * 1024       # 单次归档本批附件合计上限 60 MB
_ATTACH_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_ATTACH_SPACE = re.compile(r"\s+")

_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_SPACE = re.compile(r"[ \t\u00a0\u3000]+")
_MD_NOISE = re.compile(r"^[#>\-*+`~\s]+")


class _AttachError(Exception):
    """附件校验 / 读取失败：携带错误码、给用户看的原因、是否可重试。"""

    def __init__(self, code, message, retryable=True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def human_size(n):
    n = float(n or 0)
    if n < 1024:
        return f"{int(n)} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.2f} MB"



def norm_text(s):
    """归一化：去零宽字符、统一换行、合并行内空白；用于指纹与空值判断。"""
    s = ("" if s is None else str(s)).replace("\r\n", "\n").replace("\r", "\n")
    s = _ZERO_WIDTH.sub("", s)
    lines = [_SPACE.sub(" ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def fingerprint(question, answer):
    """问答指纹：问题 + 答案归一化后的 sha256（批内 / 跨次归档共用）。"""
    raw = norm_text(question) + "\x1f" + norm_text(answer)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def derive_title(question):
    """从问题里取一个短标题：去掉 Markdown 前缀、取第一行、最多 TITLE_LIMIT 字。"""
    q = norm_text(question)
    first = ""
    for ln in q.split("\n"):
        cand = _MD_NOISE.sub("", ln).strip()
        if cand:
            first = cand
            break
    if not first:
        first = q
    if len(first) > TITLE_LIMIT:
        first = first[:TITLE_LIMIT].rstrip() + "…"
    return clean_title(first, TITLE_LIMIT + 1)


def _load_ledger(core):
    d = read_json(os.path.join(core.root, *LEDGER_REL.split("/")), {})
    items = d.get("items") if isinstance(d, dict) else None
    return dict(items) if isinstance(items, dict) else {}


def _save_ledger(core, ledger):
    path = os.path.join(core.root, *LEDGER_REL.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json_atomic(path, {"schema": "guixu.qa_ledger@1.0.0", "updated_at": now_iso(), "items": ledger})


def _library_entry(core, library_id=None):
    reg = core._registry()
    libs = reg.get("libraries", [])
    lib_id = library_id or core.current_library()
    entry = next((e for e in libs if e.get("library_id") == lib_id), None)
    if not entry:
        raise ApiError("library_not_found", "知识库不存在", 404)
    try:
        mode = core.effective_egress(lib_id, reg)["mode"]
    except Exception:
        mode = entry.get("mode") or "standard"
    if mode == "sensitive":
        raise ApiError("library_sensitive", "敏感资料库不能接收「提取问答」归档，请换一个普通知识库", 403)
    return lib_id, entry


def _norm_category(cat, default=DEFAULT_CATEGORY):
    """分类路径规范化（与目录树同一套规则：最多 4 层、每层 1–20 字）；空 / 非法退回默认分类。"""
    from services import category_tree as CT
    raw = ("" if cat is None else str(cat)).strip()
    if not raw:
        raw = default
    try:
        return CT.norm_path(raw, "分类")
    except ApiError:
        if raw == default:
            raise
        try:
            return CT.norm_path(default, "分类")
        except ApiError:
            return default


def _item_alive(core, item_id):
    try:
        core.get_item(item_id)
        return True
    except Exception:
        return False


def _fingerprints_by_title(core, lib_id):
    """已入归档账本的兜底：同标题条目里若有 `扩展/问答指纹.json`，把指纹补回索引。

    只在本次请求内扫描一次（惰性），避免每次归档都遍历整库。
    """
    cache = {}
    try:
        rows = core.list_items(lib_id, limit=5000)
    except Exception:
        return cache
    for it in rows:
        title = it.get("title") or ""
        cache.setdefault(title, []).append(it)
    return cache


def _fp_from_item_folder(core, item_id):
    try:
        folder = core._path_of(item_id)
    except Exception:
        return None
    p = os.path.join(folder, *FINGERPRINT_REL.split("/"))
    if not os.path.isfile(p):
        return None
    d = read_json(p, None)
    if isinstance(d, dict) and d.get("fingerprint"):
        return d
    return None


# ---------------- v0.33.0：生成文件附件 ----------------
def _safe_attach_name(name, ext):
    """附件名清洗：去路径、替换非法字符、去首尾空格与点，最多 80 字；空则用「附件」。"""
    base = os.path.basename(str(name or "").replace("\\", "/")).strip()
    stem = os.path.splitext(base)[0] if base else ""
    stem = _ATTACH_BAD.sub("_", stem)
    stem = _ATTACH_SPACE.sub(" ", stem).strip(" .")[:80]
    return (stem or "附件") + ext


def _attachments_in_item(core, item_id):
    """读条目已保存的附件清单：[{name, rel}]（优先 扩展/问答附件.json，缺了则数 附件/ 目录）。"""
    try:
        folder = core._path_of(item_id)
    except Exception:
        return []
    p = os.path.join(folder, *ATTACH_META_REL.split("/"))
    d = read_json(p, None)
    if isinstance(d, dict) and isinstance(d.get("attachments"), list):
        out = []
        for a in d["attachments"]:
            if isinstance(a, dict) and a.get("name"):
                out.append({"name": str(a.get("name")), "rel": str(a.get("rel") or ("附件/" + str(a.get("name"))))})
        return out
    # 没有元数据（例如手工放进来的附件）：退回列举 附件/ 目录
    att = os.path.join(folder, "附件")
    out = []
    try:
        for nm in sorted(os.listdir(att)):
            fp = os.path.join(att, nm)
            if os.path.isfile(fp) and os.path.splitext(nm)[1].lower() in ATTACH_EXTS:
                out.append({"name": nm, "rel": "附件/" + nm})
    except OSError:
        pass
    return out


def _prepare_attachments(raw_list, batch_bytes):
    """校验并读取一条问答的附件（在写库之前完成：任何附件不合格 → 整条不写入）。

    返回 [{name, rel, data, meta}]；失败抛 _AttachError（带错误码 / 原因 / 是否可重试）。
    batch_bytes：本次请求已累计的附件字节数（用于 60MB 合计上限）。
    """
    if raw_list in (None, ""):
        return []
    if not isinstance(raw_list, list):
        raise _AttachError("bad_attachments", "attachments 必须是附件数组", False)
    if len(raw_list) > MAX_ATTACHMENTS:
        raise _AttachError("too_many_attachments",
                           f"单条问答最多带 {MAX_ATTACHMENTS} 个附件（本次 {len(raw_list)} 个），请取消部分勾选后再收集", False)
    out, total, used = [], 0, set()
    for raw in raw_list:
        it = raw if isinstance(raw, dict) else {}
        raw_path = str(it.get("path") or "").strip()
        raw_name = str(it.get("name") or "").strip() or (os.path.basename(raw_path.replace("\\", "/")) if raw_path else "")
        shown = raw_name or "未命名附件"
        if not raw_path:
            raise _AttachError("attachment_missing", f"附件「{shown}」没有文件路径，请重新读取窗口后再收集", True)
        p = os.path.abspath(os.path.expanduser(raw_path))
        ext = os.path.splitext(p)[1].lower()
        base_name = os.path.basename(p) or shown
        if ext not in ATTACH_EXTS:
            raise _AttachError("attachment_type",
                               f"附件「{base_name}」不是支持的格式（只支持 {ATTACH_FORMATS_LABEL}文本类文件），请取消勾选后再收集", False)
        if not os.path.isfile(p):
            raise _AttachError("attachment_missing",
                               f"附件「{base_name}」已找不到（可能被移动或删除），请取消勾选它或重新读取窗口后再收集", True)
        try:
            st = os.stat(p)
        except OSError:
            raise _AttachError("attachment_unreadable", f"附件「{base_name}」无法读取，请重新读取窗口后再收集", True)
        if st.st_size <= 0:
            raise _AttachError("attachment_empty", f"附件「{base_name}」是空文件（0 字节），没有可写入的内容", False)
        if st.st_size > MAX_ATTACH_BYTES:
            raise _AttachError("attachment_too_large",
                               f"附件「{base_name}」有 {human_size(st.st_size)}，超过单附件 {human_size(MAX_ATTACH_BYTES)} 上限；请取消勾选该附件后再收集", False)
        if batch_bytes + total + st.st_size > MAX_ATTACH_TOTAL:
            raise _AttachError("attachments_too_large",
                               f"本批附件合计超过 {human_size(MAX_ATTACH_TOTAL)} 上限，请少选几个附件或分批收集", False)
        try:
            with open(p, "rb") as fh:
                data = fh.read()
        except OSError:
            raise _AttachError("attachment_unreadable", f"附件「{base_name}」读取失败，请重新读取窗口后再收集", True)
        if not data:
            raise _AttachError("attachment_empty", f"附件「{base_name}」是空文件（0 字节），没有可写入的内容", False)
        name = _safe_attach_name(raw_name or base_name, ext)
        stem, name = os.path.splitext(name)
        cand, k = stem + ext, 2
        while cand.lower() in used:
            cand = f"{stem}_{k}{ext}"
            k += 1
        used.add(cand.lower())
        total += len(data)
        score = it.get("score")
        meta = {
            "name": cand, "rel": "附件/" + cand, "format": ATTACH_EXTS[ext], "ext": ext.lstrip("."),
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "original_path": p,
            "mtime": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
            "matched_by": str(it.get("matched_by") or "")[:40],
            "evidence": str(it.get("evidence") or "")[:300],
            "score": score if isinstance(score, (int, float)) else None,
        }
        out.append({"name": cand, "rel": "附件/" + cand, "data": data, "meta": meta})
    return out


def _attachment_section(files):
    """条目正文里的「## 附件」小节：让文件 ↔ 问答的关联随正文一起可读、可搜索。"""
    if not files:
        return ""
    lines = ["\n## 附件\n",
             f"\n本组问答在生成过程中产出 {len(files)} 个文件，已随条目保存在「附件/」目录：\n\n"]
    for f in files:
        m = f["meta"]
        why = f" — 归属依据：{m['evidence']}" if m.get("evidence") else (f" — 归属依据：{m['matched_by']}" if m.get("matched_by") else "")
        lines.append(f"- **{m['name']}**（{m['format']} · {human_size(m['size'])}）{why}\n")
    return "".join(lines)


def _attach_meta_doc(fp, files, ts, src):
    src = src if isinstance(src, dict) else {}
    return {
        "schema": "guixu.qa_attachments@1.0",
        "fingerprint": fp,
        "archived_at": ts,
        "source": {"window_title": str(src.get("window_title") or ""), "app": str(src.get("app") or ""),
                   "hwnd": src.get("hwnd")},
        "attachments": [dict(f["meta"], rel=f["rel"]) for f in files],
    }


class _Deduper:
    """批内 + 账本 + 同标题指纹文件的三重查重（同一次请求内复用缓存）。"""

    def __init__(self, core, lib_id):
        self.core = core
        self.lib_id = lib_id
        self.ledger = _load_ledger(core)
        self.ledger_dirty = False
        self._by_title = None
        self._fp_cache = {}

    def _title_index(self):
        if self._by_title is None:
            self._by_title = _fingerprints_by_title(self.core, self.lib_id)
        return self._by_title

    def find(self, fp, title):
        """返回已有条目信息 dict 或 None；找到时顺手把账本补上（自愈）。"""
        rec = self.ledger.get(fp)
        if isinstance(rec, dict) and rec.get("item_id"):
            if _item_alive(self.core, rec["item_id"]):
                return {"item_id": rec["item_id"], "title": rec.get("title") or title,
                        "library_id": rec.get("library_id") or self.lib_id, "via": "ledger"}
            # 条目已被删除 / 进回收站：账本作废，允许重新归档
            self.ledger.pop(fp, None)
            self.ledger_dirty = True
        if title not in self._fp_cache:
            self._fp_cache[title] = self._scan_title(title)
        hit = self._fp_cache[title].get(fp)
        if hit:
            self._mark(fp, hit["item_id"], hit["title"])
            return dict(hit, via="item-fingerprint")
        return None

    def _scan_title(self, title):
        out = {}
        for it in (self._title_index().get(title) or []):
            iid = it.get("id")
            if not iid:
                continue
            d = _fp_from_item_folder(self.core, iid)
            if d and d.get("fingerprint"):
                out[d["fingerprint"]] = {"item_id": iid, "title": it.get("title") or title}
        return out

    def _mark(self, fp, item_id, title):
        self.ledger[fp] = {"item_id": item_id, "title": title, "library_id": self.lib_id,
                           "saved_at": now_iso()}
        self.ledger_dirty = True

    def remember(self, fp, item_id, title):
        self._mark(fp, item_id, title)
        self._fp_cache.setdefault(title, {})[fp] = {"item_id": item_id, "title": title}
        self._by_title = None   # 新条目已入库，同标题索引下次重新取

    def flush(self):
        if self.ledger_dirty:
            _save_ledger(self.core, self.ledger)
            self.ledger_dirty = False


def _check_payload(payload, max_items):
    b = payload if isinstance(payload, dict) else {}
    items = b.get("items")
    if not isinstance(items, list):
        raise ApiError("bad_items", "items 必须是问答数组", 400)
    if len(items) == 0:
        raise ApiError("empty_items", "没有要处理的问答条目", 400)
    if len(items) > max_items:
        raise ApiError("too_many_items", f"单次最多处理 {max_items} 条问答", 400)
    return b, items


def _item_fields(raw):
    """取一条问答的字段（宽容处理：非 dict 视为空）。"""
    it = raw if isinstance(raw, dict) else {}
    q = it.get("question")
    a = it.get("answer")
    q = "" if q is None else str(q)
    a = "" if a is None else str(a)
    return it, q, a


def _source_line(src):
    src = src if isinstance(src, dict) else {}
    name = str(src.get("window_title") or "").strip()
    app = str(src.get("app") or "").strip()
    if not name and not app:
        return "目标窗口"
    if name and app and app.lower() not in name.lower():
        return f"「{name}」（{app}）"
    return f"「{name or app}」"


def archive(core, payload):
    """批量归档问答到知识库。逐条结果见 saved / duplicates / failed；不会因为单条失败丢掉其它条。"""
    b, items = _check_payload(payload, MAX_ITEMS)
    lib_id, _entry = _library_entry(core, b.get("library_id"))
    default_cat = _norm_category(b.get("category"))
    default_topic = (str(b.get("topic") or "").strip() or DEFAULT_TOPIC)[:40]

    saved, duplicates, failed = [], [], []
    deduper = _Deduper(core, lib_id)
    batch_seen = {}   # fp -> 本次请求里已成功的 (item_id, title, index, attachments)
    batch_attach_bytes = 0   # 本次请求已写入的附件总字节（≤ MAX_ATTACH_TOTAL）
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")

    for idx, raw in enumerate(items):
        it, q, a = _item_fields(raw)
        q_n, a_n = norm_text(q), norm_text(a)
        if not q_n:
            failed.append({"index": idx, "error": "empty_question", "message": "问题内容为空，未写入", "retryable": False})
            continue
        if not a_n:
            failed.append({"index": idx, "error": "empty_answer", "message": "答案内容为空，未写入", "retryable": False})
            continue
        if len(q_n) > MAX_QUESTION:
            failed.append({"index": idx, "error": "question_too_long",
                           "message": f"问题超过 {MAX_QUESTION} 字上限（{len(q_n)} 字），未写入；请精简后重试", "retryable": False})
            continue
        if len(a_n) > MAX_ANSWER:
            failed.append({"index": idx, "error": "answer_too_long",
                           "message": f"答案超过 {MAX_ANSWER} 字上限（{len(a_n)} 字），未写入；请精简后重试", "retryable": False})
            continue

        fp = fingerprint(q, a)
        title = derive_title(str(it.get("title") or "") or q)
        if fp in batch_seen:
            prev = batch_seen[fp]
            prev_atts = prev.get("attachments") or []
            msg = f"与本次选中的第 {prev['index'] + 1} 条是同一组问答，已跳过（不重复写入）"
            if prev_atts:
                msg += f"；第 {prev['index'] + 1} 条已带有 {len(prev_atts)} 个附件"
            duplicates.append({"index": idx, "fingerprint": fp, "existing_item_id": prev["item_id"],
                               "existing_title": prev["title"], "existing_index": prev["index"],
                               "existing_attachments": list(prev_atts), "message": msg})
            continue
        hit = deduper.find(fp, title)
        if hit:
            ex_atts = _attachments_in_item(core, hit["item_id"])
            msg = f"知识库里已有相同的问答（「{hit['title']}」），已跳过（不重复写入）"
            if ex_atts:
                msg += f"；原条目已有 {len(ex_atts)} 个附件（附件不重复保存）"
            duplicates.append({"index": idx, "fingerprint": fp, "existing_item_id": hit["item_id"],
                               "existing_title": hit["title"], "existing_library_id": hit.get("library_id") or lib_id,
                               "existing_attachments": [a["name"] for a in ex_atts], "message": msg})
            continue

        # 附件校验 + 读取：在写库之前全部做完；任何附件不合格 → 整条问答不写入（可重试 / 按提示取消勾选）
        try:
            att_files = _prepare_attachments(it.get("attachments"), batch_attach_bytes)
        except _AttachError as e:
            failed.append({"index": idx, "fingerprint": fp, "error": e.code, "message": e.message,
                           "retryable": bool(e.retryable)})
            continue

        try:
            category = _norm_category(it.get("category") or default_cat, default_cat)
        except ApiError:
            category = default_cat
        topic = (str(it.get("topic") or "").strip() or default_topic)[:40]
        tags = norm_tags(list(it.get("tags") or [])) if isinstance(it.get("tags"), (list, tuple)) else norm_tags(it.get("tags") or "")
        tags = ["问答归档"] + [t for t in tags if t != "问答归档"]
        src = it.get("source") if isinstance(it.get("source"), dict) else {}
        src_line = _source_line(src)
        body = (
            f"> **来源**：{src_line} · 由「提取问答」归档于 {ts}\n"
            f"> **指纹**：`{fp}`\n\n"
            f"## 问题\n\n{q.strip()}\n\n"
            f"## 答案\n\n{a.strip()}\n"
            + _attachment_section(att_files)
        )
        fp_meta = {"schema": "guixu.qa_fingerprint@1.0", "fingerprint": fp, "archived_at": now_iso(),
                   "source": {"window_title": str(src.get("window_title") or ""), "app": str(src.get("app") or ""),
                              "hwnd": src.get("hwnd")},
                   "question_chars": len(q.strip()), "answer_chars": len(a.strip()),
                   "attachments": [f["name"] for f in att_files]}
        src_record = {"kind": "note", "label": ("提取问答 · " + src_line)[:120], "via": "qa_plugin",
                      "captured_at": ts}
        extras = {FINGERPRINT_REL: json.dumps(fp_meta, ensure_ascii=False, indent=2) + "\n"}
        if att_files:
            extras[ATTACH_META_REL] = json.dumps(_attach_meta_doc(fp, att_files, ts, src), ensure_ascii=False, indent=2) + "\n"
            for f in att_files:
                extras[f["rel"]] = f["data"]
        try:
            new_item = core.create_item(
                lib_id, title, body, category=category, topic=topic, tags=tags,
                source=src_record,
                extras=extras,
                security_level="internal",
                event_action="qa_archive",
                event_detail={"fingerprint": fp, "chars": [len(q_n), len(a_n)],
                              "attachments": [f["name"] for f in att_files], "source": "提取问答"},
            )
        except ApiError as e:
            failed.append({"index": idx, "fingerprint": fp, "error": e.code, "message": f"写入失败：{e.message}",
                           "retryable": True})
            continue
        except Exception as e:   # noqa: BLE001 - 单条异常不影响其它条
            failed.append({"index": idx, "fingerprint": fp, "error": "internal_error",
                           "message": f"写入失败（{type(e).__name__}），可重试", "retryable": True})
            continue

        item_id = new_item.get("id")
        att_names = [f["name"] for f in att_files]
        batch_attach_bytes += sum(int(f["meta"]["size"]) for f in att_files)
        deduper.remember(fp, item_id, title)
        batch_seen[fp] = {"item_id": item_id, "title": title, "index": idx, "attachments": att_names}
        saved.append({"index": idx, "fingerprint": fp, "item_id": item_id, "title": title,
                      "category": category, "tags": tags, "chars": {"question": len(q_n), "answer": len(a_n)},
                      "attachments": [{"name": f["name"], "rel": f["rel"], "format": f["meta"]["format"],
                                       "size": f["meta"]["size"], "sha256": f["meta"]["sha256"]} for f in att_files],
                      "attachment_count": len(att_files)})

    deduper.flush()
    summary = {"total": len(items), "saved": len(saved), "duplicate": len(duplicates), "failed": len(failed)}
    if saved or duplicates or failed:
        core.log("qa_archive",
                 f"提取问答归档：成功 {summary['saved']} 条，重复跳过 {summary['duplicate']} 条，失败 {summary['failed']} 条",
                 {"library_id": lib_id, "category": default_cat,
                  "item_ids": [s["item_id"] for s in saved],
                  "attachments": sum(s["attachment_count"] for s in saved),
                  "duplicates": [{"index": d["index"], "existing_item_id": d.get("existing_item_id")} for d in duplicates],
                  "failed": [{"index": f["index"], "error": f["error"]} for f in failed], "summary": summary})
    return {"ok": True, "library_id": lib_id, "category": default_cat, "topic": default_topic,
            "summary": summary, "saved": saved, "duplicates": duplicates, "failed": failed}


def check(core, payload):
    """重复预检（只读）：给插件的问答列表标出「知识库已收录」。"""
    b, items = _check_payload(payload, MAX_CHECK)
    lib_id = b.get("library_id") or ""
    # 库不存在时退化为「只看账本」，不报错打断插件列表展示
    try:
        lib_id, _ = _library_entry(core, b.get("library_id") or None)
        deduper = _Deduper(core, lib_id)
    except ApiError:
        deduper = None
        lib_id = ""

    results = []
    seen = {}
    for idx, raw in enumerate(items):
        it, q, a = _item_fields(raw)
        fp = fingerprint(q, a)
        dup = {"index": idx, "fingerprint": fp, "duplicate": False}
        if fp in seen:
            dup.update(duplicate=True, existing_index=seen[fp], message="与本次列表中另一条重复")
        elif deduper is not None:
            hit = deduper.find(fp, derive_title(str(it.get("title") or "") or q))
            if hit:
                ex_atts = _attachments_in_item(core, hit["item_id"])
                dup.update(duplicate=True, existing_item_id=hit["item_id"], existing_title=hit["title"],
                           existing_library_id=hit.get("library_id") or lib_id,
                           existing_attachment_count=len(ex_atts), message="知识库已收录")
        else:
            rec = _load_ledger(core).get(fp)
            if isinstance(rec, dict) and rec.get("item_id"):
                ex_atts = _attachments_in_item(core, rec["item_id"])
                dup.update(duplicate=True, existing_item_id=rec["item_id"], existing_title=rec.get("title") or "",
                           existing_attachment_count=len(ex_atts), message="知识库已收录")
        if not dup["duplicate"]:
            seen.setdefault(fp, idx)
        results.append(dup)
    if deduper is not None:
        deduper.flush()   # 只读请求也可能自愈账本
    return {"ok": True, "library_id": lib_id, "results": results,
            "summary": {"total": len(results), "duplicate": sum(1 for r in results if r["duplicate"])}}


def targets(core):
    """可归档的知识库 + 默认值，供插件底部「归档到」下拉使用。"""
    reg = core._registry()
    libs = []
    for e in reg.get("libraries", []):
        lid = e.get("library_id")
        try:
            mode = core.effective_egress(lid, reg)["mode"]
        except Exception:
            mode = e.get("mode") or "standard"
        if mode == "sensitive":
            continue
        try:
            cnt = len(core.list_items(lid, limit=5000))
        except Exception:
            cnt = 0
        libs.append({"library_id": lid, "name": e.get("name"), "item_count": cnt})
    # 默认优先「全部知识」，其次当前库，其次第一个
    default_id = ""
    names = {x["library_id"]: x["name"] for x in libs}
    for lid, nm in names.items():
        if nm == "全部知识":
            default_id = lid
            break
    if not default_id and core.current_library() in names:
        default_id = core.current_library()
    if not default_id and libs:
        default_id = libs[0]["library_id"]
    return {"ok": True, "libraries": libs, "default_library_id": default_id,
            "default_category": DEFAULT_CATEGORY, "default_topic": DEFAULT_TOPIC}
