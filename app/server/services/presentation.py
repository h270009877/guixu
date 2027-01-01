# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.6 展示层服务（M5）：
  · 总结页（提炼要点 E0，本地零网络）：总结.md + 扩展/总结记录.json + 清单.json summary 登记
  · 标签索引与筛选辅助
  · 关键词关系谱（标签 + 标题关键词共现）
  · 相似推荐（TF-IDF 余弦，同库范围）
  · 工作台聚合（问候 / 统计 / 最近条目 / 热门标签）
"""
import os
import re
import json
import math
import shutil
from collections import Counter, defaultdict
from datetime import datetime

from core import (ApiError, strict_int, content_hash, now_iso, read_json,
                  write_json_atomic, write_text_atomic, sha256_hex)
from services import item_ops

SUMMARY_SCHEMA = "1.0"
SUMMARY_KIND = "kb_summary"
SUMMARY_RECORD_KIND = "kb_summary_record"
SUMMARY_ENGINE = {"kind": "rule", "name": "归墟·总结引擎（提炼要点）", "model": None,
                  "prompt_id": "summary.rule.generic", "prompt_version": "1.0.0"}
SUMMARY_TEMPLATE = {"id": "generic", "version": "1.0.0"}
SUMMARY_HISTORY_KEEP = 3
STATUS_LABEL = {"draft": "草稿（待确认）", "confirmed": "已确认", "stale": "已过期", "failed": "生成失败"}
RELATION_LABEL = {"source": "同源", "upstream": "前置依据", "downstream": "后续落地", "same_topic": "同主题",
                  "complement": "互补", "contrast": "可对照", "related": "相关"}

SCENE_MAP = {
    "设计规范": [("交付前自检", "按「可执行要点」逐条核对，命中一票否决项直接退回。"),
                 ("新人培训", "用本文的检查项带练一遍，再用真实返工案例做测试。")],
    "项目资料": [("项目启动前查阅", "先核对必填项与合规要点，再进入执行。"),
                 ("交付验收", "对照要点清单逐项确认并保留记录。")],
    "客户与报价": [("商务沟通前复阅", "引用前先确认保密范围，避免外发。")],
    "阅读剪藏": [("回顾与摘录", "先读「核心观点」，再把可执行要点合并进自己的工作清单。")],
}


def _fmt_min(iso):
    try:
        return datetime.fromisoformat(str(iso)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso or "")[:16].replace("T", " ")


def _clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[: max(1, n - 1)].rstrip() + "…"


def _read_text(path):
    """读取 UTF-8 文本并确保句柄关闭。"""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _as_int(v, default=0):
    """安全转整数：None / 布尔 / 非数字（如被手改坏的 YAML 头）一律回落到 default，不抛 500。"""
    if isinstance(v, bool) or v is None or v == "":
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _rev_int(v):
    """expected_revision 的严格整数校验：整数 / 纯数字字符串 / 值为整数的浮点 → int；其余（含布尔、小数、非数字串）→ None。"""
    return strict_int(v)


# ---------------- 总结页：E0 规则抽取 ----------------

def _chunks(item_id, body):
    """按 H2 拆分为分块：每块 {ref, chunk_id, heading, text}；无 H2 时按段落合并。"""
    lines = (body or "").replace("\r\n", "\n").split("\n")
    heads, in_code = [], False
    for i, ln in enumerate(lines):
        if ln.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r"^##\s+(.+?)\s*$", ln)
        if m:
            heads.append((i, m.group(1).strip()))
    raw = []
    if not heads:
        paras = [p.strip() for p in re.split(r"\n\s*\n", body or "") if p.strip()]
        buf, size = [], 0
        for p in paras or [(body or "").strip()]:
            if buf and size + len(p) > 700:
                raw.append(("正文", "\n".join(buf)))
                buf, size = [], 0
            buf.append(p)
            size += len(p)
        if buf:
            raw.append(("正文", "\n".join(buf)))
    else:
        if any(x.strip() for x in lines[: heads[0][0]]):
            raw.append(("引言", "\n".join(lines[: heads[0][0]]).strip()))
        for idx, (li, h) in enumerate(heads):
            end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
            t = "\n".join(lines[li + 1:end]).strip()
            if t:
                raw.append((h, t))
    chunks = []
    for i, (h, t) in enumerate(raw[:80], 1):
        chunks.append({"ref": f"c{i:02d}", "chunk_id": f"{item_id}#c{i:02d}", "heading": h, "text": t})
    return chunks


_END_RE = re.compile(r"(?<=[。！？!?；;])|\n+")


def _sentences(text):
    out = []
    for raw in _END_RE.split(text or ""):
        s = (raw or "").strip()
        if not s or s.startswith("#") or s.startswith("![") or s.startswith("|") or s.startswith("```"):
            continue
        s = re.sub(r"^[-*+]\s+(\[[ xX]\]\s*)?", "", s)
        s = re.sub(r"^\d+[.、]\s*", "", s)
        s = re.sub(r"^>\s*", "", s)
        s = s.replace("**", "").strip()
        if len(s) >= 4:
            out.append(s)
    return out


_VIEW_RE = re.compile(r"(必须|应|不得|禁止|建议|优先|关键|核心|一律|严禁|务必)")
_CONC_RE = re.compile(r"(不低于|不超过|直接退回|一票否决|判定|结论|因此|所以|不高于|至少|最多|\d)")
_CONCEPT_RE = re.compile(r"\*\*([^*\n]{1,20})\*\*\s*[：:]\s*([^\n]{2,80})")
_TERM_RE = re.compile(r"^([\u4e00-\u9fffA-Za-z0-9_\-/ ]{2,12})[：:]\s*(.{4,80})$")
_CHECK_RE = re.compile(r"^\s*(?:[-*+]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.、]\s*)?(.*)$")


def _extract_e0(item, body):
    """确定性规则抽取：返回 (structured, citations, coverage)。不联网、不调用模型。"""
    title = item.get("title") or "未命名"
    category = item.get("category") or ""
    topic = item.get("topic") or ""
    chunks = _chunks(item["id"], body)
    chars_read = sum(len(c["text"]) for c in chunks)
    sents = [(c, s) for c in chunks for s in _sentences(c["text"])]

    # 一句话
    first_sent = sents[0][1] if sents else f"共 {len((body or '').strip())} 字"
    one_liner = _clip(first_sent, 60)

    # 内容概要
    heads_txt = "、".join(c["heading"] for c in chunks[:6])
    ov_parts = [f"《{title}》共 {len(chunks)} 节" + (f"（{heads_txt}）" if heads_txt else "") + f"，约 {chars_read} 字。"]
    for _c, s in sents[:3]:
        if s not in ov_parts and len("".join(ov_parts)) < 220:
            ov_parts.append(s)
    overview = _clip("".join(ov_parts), 300)

    def _pick(pattern, limit):
        out, seen = [], set()
        for c, s in sents:
            if s in seen:
                continue
            if pattern.search(s):
                seen.add(s)
                out.append({"text": _clip(s, 160), "refs": [c["ref"]], "claim": "stated"})
            if len(out) >= limit:
                break
        return out

    viewpoints = _pick(_VIEW_RE, 4)

    # 关键概念
    concepts, seen_terms = [], set()
    for c, s in sents:
        for m in _CONCEPT_RE.finditer(s):
            term, definition = m.group(1).strip(), m.group(2).strip()
            if term and term not in seen_terms:
                seen_terms.add(term)
                concepts.append({"term": term, "definition": _clip(definition, 80), "refs": [c["ref"]], "claim": "stated"})
        if len(concepts) < 4:
            m = _TERM_RE.match(s)
            if m and m.group(1).strip() not in seen_terms and not m.group(1).strip().startswith("资料"):
                term, definition = m.group(1).strip(), m.group(2).strip()
                seen_terms.add(term)
                concepts.append({"term": term, "definition": _clip(definition, 80), "refs": [c["ref"]], "claim": "stated"})
    concepts = concepts[:4]

    # 重要结论
    conclusions = _pick(_CONC_RE, 4)
    if not conclusions and viewpoints:
        conclusions = [dict(viewpoints[0])]

    # 可执行要点（含原文勾选框 / 编号列表 / 祈使句）
    actions, seen_act = [], set()
    for c in chunks:
        for raw in c["text"].split("\n"):
            line = raw.strip()
            if not line:
                continue
            is_check = bool(re.match(r"^[-*+]\s*\[[ xX]\]\s+", line))
            is_num = bool(re.match(r"^(?:\d+[.、]|[-*+]\s)\s*\S", line))
            txt = _CHECK_RE.match(line).group(1).replace("**", "").strip()
            done = bool(re.match(r"^[-*+]\s*\[[xX]\]\s+", line))
            if not txt or txt in seen_act or txt.startswith("![") or txt.startswith("|") or txt.startswith("```"):
                continue
            if is_check or (is_num and len(txt) >= 6) or (len(txt) >= 6 and re.match(r"(请|先|再|把|核对|检查|按|确保|保留|复核|清理|避免|记录|逐条|使用)", txt)):
                seen_act.add(txt)
                actions.append({"text": _clip(txt, 120), "refs": [c["ref"]], "claim": "stated", "done": done})
            if len(actions) >= 5:
                break
        if len(actions) >= 5:
            break

    # 应用场景（按类别映射，不硬凑）
    scenarios = []
    for key, lst in SCENE_MAP.items():
        if key in category:
            scenarios = [{"title": t, "how": h} for t, h in lst]
            break
    if not scenarios:
        scenarios = [{"title": "快速回顾", "how": f"需要回顾「{topic or category or '该主题'}」时，先读一句话与核心观点，再看可执行要点。"}]

    # 引用与结构化
    used = {}
    for group in (viewpoints, concepts, conclusions, actions):
        for x in group:
            for r in x.get("refs", []):
                used[r] = True
    citations = {}
    for c in chunks:
        if c["ref"] in used:
            citations[c["ref"]] = {"chunk_id": c["chunk_id"], "heading": c["heading"]}

    structured = {"one_liner": one_liner, "overview": overview, "viewpoints": viewpoints, "concepts": concepts,
                  "conclusions": conclusions, "actions": actions, "scenarios": scenarios, "related": []}
    coverage = {"chunks_total": len(chunks), "chunks_used": len(chunks), "chars_read": chars_read,
                "ratio": 1.0, "truncated": len(chunks) >= 80}
    return structured, citations, coverage


def _fm_val(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return json.dumps(list(v), ensure_ascii=False)
    return json.dumps(str(v), ensure_ascii=False)


def _render_summary_fm(fm):
    lines = ["---"]
    top = ["schema_version", "kind", "item_id", "item_title", "item_category", "item_tags",
           "source_version", "source_content_hash", "source_updated_at", "summary_version", "revision",
           "status", "language", "generated_at", "generated_by"]
    for k in top:
        lines.append(f"{k}: {_fm_val(fm.get(k))}")
    for k in ("engine", "template", "coverage", "review"):
        d = fm.get(k) or {}
        lines.append(f"{k}:")
        for kk in d:
            lines.append(f"  {kk}: {_fm_val(d.get(kk))}")
    lines.append(f"user_edited: {_fm_val(bool(fm.get('user_edited')))}")
    lines.append("---")
    return "\n".join(lines)


def _render_summary_body(fm, st, citations, chunks):
    title = fm.get("item_title") or ""
    L = [f"# 总结：{title}", "", f"> 一句话：{st.get('one_liner') or ''}", "", "## 一、内容概要", "", st.get("overview") or "（无）", "",
         "## 二、重点提炼", "", "### 2.1 核心观点", ""]
    for x in st.get("viewpoints") or []:
        L.append(f"- {x['text']}" + (" " + "".join(f"[{r}]" for r in x.get("refs") or [])))
    if not st.get("viewpoints"):
        L.append("（规则引擎未抽取到含「应/必须/不得/建议」等标志词的句子）")
    L += ["", "### 2.2 关键概念", ""]
    for x in st.get("concepts") or []:
        L.append(f"- **{x['term']}**：{x['definition']}" + (" " + "".join(f"[{r}]" for r in x.get("refs") or [])))
    if not st.get("concepts"):
        L.append("（未识别到「术语：定义」或加粗术语模式）")
    L += ["", "### 2.3 重要结论", ""]
    for x in st.get("conclusions") or []:
        L.append(f"- {x['text']}" + (" " + "".join(f"[{r}]" for r in x.get("refs") or [])))
    if not st.get("conclusions"):
        L.append("（未抽取到含阈值 / 判定词的结论句）")
    L += ["", "### 2.4 可执行要点", ""]
    for x in st.get("actions") or []:
        mark = "x" if x.get("done") else " "
        L.append(f"- [{mark}] {x['text']}" + (" " + "".join(f"[{r}]" for r in x.get("refs") or [])))
    if not st.get("actions"):
        L.append("（原文未给出明确的清单 / 祈使句要点）")
    L += ["", "## 三、应用场景", ""]
    for x in st.get("scenarios") or []:
        L.append(f"- **{x['title']}**：{x['how']}")
    L += ["", "## 四、关联提示", "", "| 条目 | 关系 | 为什么 |", "| --- | --- | --- |"]
    for x in st.get("related") or []:
        L.append(f"| {x['title']}（{x['item_id']}） | {RELATION_LABEL.get(x.get('relation'), '相关')} | {x.get('why') or ''} |")
    if not st.get("related"):
        L.append("| （暂无可关联条目） | — | — |")
    L += ["", "## 五、依据", ""]
    if citations:
        for ref in sorted(citations):
            c = citations[ref]
            L.append(f"- [{ref}] {c['heading']} · `{c['chunk_id']}`")
    else:
        L.append("（本总结未引用具体分块）")
    L += ["", "## 六、生成信息", "",
          f"- 总结 v{fm.get('summary_version')} · {STATUS_LABEL.get(fm.get('status'), fm.get('status'))} · 生成于 {fm.get('generated_at')}",
          f"- 引擎：提炼要点（prompt {SUMMARY_ENGINE['prompt_id']}@{SUMMARY_ENGINE['prompt_version']}）· 模板 {fm.get('template', {}).get('id', 'generic')}@{fm.get('template', {}).get('version', '1.0.0')}",
          f"- 基于正文 v{fm.get('source_version')}（`{str(fm.get('source_content_hash') or '')[:22]}…`）· 覆盖 {fm.get('coverage', {}).get('chunks_used', 0)}/{fm.get('coverage', {}).get('chunks_total', 0)} 分块",
          "- 提示：本总结由规则引擎自动抽取生成（本地、零网络），要点可经引用回查原文；如有出入以正文为准。"]
    return "\n".join(L) + "\n"


def _summary_files(core, item_id):
    folder = core._path_of(item_id)
    return folder, os.path.join(folder, "总结.md"), os.path.join(folder, "扩展", "总结记录.json")


def _parse_yaml_scalar(s):
    s = s.strip()
    if s == "null":
        return None
    if s == "true":
        return True
    if s == "false":
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if s.startswith('"') or s.startswith("["):
        try:
            return json.loads(s)
        except Exception:
            pass
    return s


def _parse_summary_md(text):
    """解析 总结.md → (fm, body)。解析失败抛 ValueError。"""
    text = (text or "").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ValueError("总结.md 缺少 YAML 文件头")
    end = text.find("\n---", 4)
    if end < 0:
        raise ValueError("总结.md 的 YAML 文件头未闭合")
    head, body = text[4:end], text[end + 4:]
    if body.startswith("\n"):
        body = body[1:]
    fm, nested = {}, None
    for raw in head.split("\n"):
        if not raw.strip():
            continue
        if raw.startswith("  ") and nested:
            k, _, v = raw.strip().partition(":")
            fm[nested][k.strip()] = _parse_yaml_scalar(v)
            continue
        k, _, v = raw.partition(":")
        k = k.strip()
        if not v.strip():
            nested = k
            fm[k] = {}
        else:
            nested = None
            fm[k] = _parse_yaml_scalar(v)
    if fm.get("kind") != SUMMARY_KIND:
        raise ValueError("总结.md 的 kind 不是 kb_summary")
    return fm, body


def _parse_summary_body(body):
    """从总结正文解析结构化要点（记录文件缺失或被手改时的兜底）。"""
    st = {"one_liner": "", "overview": "", "viewpoints": [], "concepts": [], "conclusions": [],
          "actions": [], "scenarios": [], "related": []}
    m = re.search(r"^>\s*一句话[：:]\s*(.+)$", body, re.M)
    if m:
        st["one_liner"] = m.group(1).strip()

    def section(name):
        mm = re.search(rf"^##\s+{re.escape(name)}[^\n]*\n(.*?)(?=^##\s+|\Z)", body, re.M | re.S)
        return mm.group(1) if mm else ""

    def refs_of(line):
        return re.findall(r"\[(c\d{2})\]", line)

    def strip_refs(line):
        return re.sub(r"\s*(\[c\d{2}\])+\s*$", "", line).strip()

    ov = section("一、内容概要").strip()
    st["overview"] = ov
    sub = section("二、重点提炼")
    parts = re.split(r"^###\s+2\.\d[^\n]*\n", sub, flags=re.M)
    names = re.findall(r"^###\s+2\.(\d)[^\n]*", sub, flags=re.M)
    blocks = {int(n): parts[i + 1] if i + 1 < len(parts) else "" for i, n in enumerate(names)}
    for ln in blocks.get(1, "").split("\n"):
        if ln.startswith("- "):
            _t = strip_refs(ln[2:])
            if _t:
                st["viewpoints"].append({"text": _t, "refs": refs_of(ln), "claim": "stated"})
    for ln in blocks.get(2, "").split("\n"):
        mm = re.match(r"^-\s+(?:\*\*)?([^：:*\n]+?)(?:\*\*)?\s*[：:]\s*(.+)$", ln)
        if mm:
            _d = strip_refs(mm.group(2))
            if _d:
                st["concepts"].append({"term": mm.group(1).strip(), "definition": _d, "refs": refs_of(ln), "claim": "stated"})
    for ln in blocks.get(3, "").split("\n"):
        if ln.startswith("- "):
            _t = strip_refs(ln[2:])
            if _t:
                st["conclusions"].append({"text": _t, "refs": refs_of(ln), "claim": "stated"})
    for ln in blocks.get(4, "").split("\n"):
        mm = re.match(r"^-\s+\[([ xX])\]\s+(.+)$", ln)
        if mm:
            _t = strip_refs(mm.group(2))
            if _t:
                st["actions"].append({"text": _t, "refs": refs_of(ln), "claim": "stated", "done": mm.group(1).lower() == "x"})
    for ln in section("三、应用场景").split("\n"):
        mm = re.match(r"^-\s+(?:\*\*)?([^：:*\n]+?)(?:\*\*)?\s*[：:]\s*(.+)$", ln)
        if mm:
            st["scenarios"].append({"title": mm.group(1).strip(), "how": mm.group(2).strip()})
    for ln in section("四、关联提示").split("\n"):
        mm = re.match(r"^\|\s*(.+?)（(kb_[^）]+)）\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$", ln)
        if mm:
            rel_cn = mm.group(3)
            rel = next((k for k, v in RELATION_LABEL.items() if v == rel_cn), "related")
            st["related"].append({"item_id": mm.group(2), "title": mm.group(1), "relation": rel, "why": mm.group(4), "origin": "summary"})
    cit = {}
    for ln in section("五、依据").split("\n"):
        mm = re.match(r"^-\s+\[(c\d{2})\]\s*(.+?)\s*·\s*`([^`]+)`", ln)
        if mm:
            cit[mm.group(1)] = {"chunk_id": mm.group(3), "heading": mm.group(2)}
    return st, cit


def _manifest_summary_block(fm, rec):
    return {"schema_version": SUMMARY_SCHEMA, "present": True, "status": fm.get("status"),
            "summary_version": fm.get("summary_version"), "revision": fm.get("revision"),
            "source_content_hash": fm.get("source_content_hash"), "generated_at": fm.get("generated_at"),
            "md_checksum": rec.get("md_checksum"), "engine_kind": (fm.get("engine") or {}).get("kind"),
            "template": f"{(fm.get('template') or {}).get('id', 'generic')}@{(fm.get('template') or {}).get('version', '1.0.0')}",
            "stale": fm.get("status") == "stale"}


def _manifest_set_summary(folder, block):
    mp = os.path.join(folder, "清单.json")
    mf = read_json(mp, {}) or {}
    if block is None:
        mf.pop("summary", None)
    else:
        mf["summary"] = block
    write_json_atomic(mp, mf)


def _archive_history(folder, old_text, sfm):
    hist = os.path.join(folder, "扩展", "总结历史")
    os.makedirs(hist, exist_ok=True)
    name = f"s{_as_int(sfm.get('revision'), 1):04d}_v{_as_int(sfm.get('summary_version'), 1)}.md"
    if not os.path.exists(os.path.join(hist, name)):
        write_text_atomic(os.path.join(hist, name), old_text)
    files = sorted(f for f in os.listdir(hist) if f.endswith(".md"))
    for f in files[:-SUMMARY_HISTORY_KEEP] if len(files) > SUMMARY_HISTORY_KEEP else []:
        try:
            os.remove(os.path.join(hist, f))
        except OSError:
            pass


def _write_summary(core, folder, mdp, recp, fm, st, citations, body, record_extra=None):
    """落盘 总结.md + 扩展/总结记录.json + 清单登记；返回 record。"""
    md = _render_summary_fm(fm) + "\n\n" + body
    write_text_atomic(mdp, md)
    digest = "sha256:" + sha256_hex(md)
    raw = md.encode("utf-8")
    rec = {"schema_version": SUMMARY_SCHEMA, "kind": SUMMARY_RECORD_KIND, "item_id": fm.get("item_id"),
           "md_path": "总结.md", "md_checksum": digest, "md_bytes": len(raw),
           "summary_version": fm.get("summary_version"), "revision": fm.get("revision"),
           "status": fm.get("status"),
           "source": {"version": fm.get("source_version"), "content_hash": fm.get("source_content_hash"),
                      "updated_at": fm.get("source_updated_at")},
           "engine": fm.get("engine"), "template": fm.get("template"), "coverage": fm.get("coverage"),
           "structured": st, "citations": citations, "generated_at": fm.get("generated_at"),
           "parse_ok": True}
    if record_extra:
        rec.update(record_extra)
    write_json_atomic(recp, rec)
    _manifest_set_summary(folder, _manifest_summary_block(fm, rec))
    return rec


def _summary_payload(core, item_id, extra=None):
    folder, mdp, recp = _summary_files(core, item_id)
    fm_item, body, manifest = core._read_item(folder)
    cur_hash = content_hash(fm_item, body)
    out = {"present": False, "item_id": item_id, "item_title": fm_item.get("title"),
           "item_version": fm_item.get("version"), "item_content_hash": cur_hash,
           "status": "none", "status_label": "未生成", "stale": False,
           "files": {"summary_md": "总结.md", "record_json": "扩展/总结记录.json"}}
    # v0.21.0：附带图文总结（精读）状态（配置 / 后台任务进度 / 产物附件清单）
    try:
        from services import xiao_a as _xiao_a
        out["xiao_a"] = _xiao_a.payload_extra(core, item_id, folder)
    except Exception:
        out["xiao_a"] = None
    if not os.path.isfile(mdp):
        out["can_generate"] = True
        out["note"] = "尚未生成总结页；可点「生成总结」由本地规则引擎 E0 抽取（不联网、零依赖）。"
        if extra:
            out.update(extra)
        return out
    text = _read_text(mdp)
    try:
        sfm, md_body = _parse_summary_md(text)
    except ValueError as e:
        out.update({"present": True, "status": "failed", "status_label": "格式无法解析", "parse_ok": False,
                    "parse_error": str(e), "md_text": text, "can_generate": True})
        if extra:
            out.update(extra)
        return out
    # 源内容变更 → 标记过期（内容不动，仅状态 + revision + 日志）
    stale = bool(sfm.get("source_content_hash") and sfm.get("source_content_hash") != cur_hash)
    if stale and sfm.get("status") != "stale":
        prev = sfm.get("status")
        sfm["status"] = "stale"
        sfm["revision"] = _as_int(sfm.get("revision"), 1) + 1
        try:
            old_st, old_cit = _parse_summary_body(md_body)
            rec_old = read_json(recp, {}) or {}
            if isinstance(rec_old.get("structured"), dict):
                old_st = rec_old["structured"]
            if isinstance(rec_old.get("citations"), dict):
                old_cit = rec_old["citations"]
            rec = _write_summary(core, folder, mdp, recp, sfm, old_st, old_cit, md_body, {"stale_from": prev})
            core._item_event(folder, "summary_stale", {"from": prev, "revision": sfm["revision"]})
            core.log("summary_stale", f"总结页已过期：「{fm_item.get('title')}」正文在生成后被修改", {"item_id": item_id, "from": prev})
        except Exception:
            pass
        text = _read_text(mdp)
        try:
            sfm, md_body = _parse_summary_md(text)
        except ValueError:
            pass
    digest_now = "sha256:" + sha256_hex(text)
    rec = read_json(recp, None)
    rec_ok = isinstance(rec, dict)
    md_checksum_ok = bool(rec_ok and rec.get("md_checksum") == digest_now)
    parsed_st, parsed_cit = _parse_summary_body(md_body)
    if rec_ok and md_checksum_ok and isinstance(rec.get("structured"), dict):
        st = rec["structured"]
        cit = rec.get("citations") if isinstance(rec.get("citations"), dict) else parsed_cit
    else:
        st, cit = parsed_st, parsed_cit
    if not isinstance(st, dict):
        st, cit = parsed_st, parsed_cit
    out.update({"present": True, "can_generate": True, "stale": bool(stale or sfm.get("status") == "stale"),
                "status": sfm.get("status"), "status_label": STATUS_LABEL.get(sfm.get("status"), sfm.get("status")),
                "parse_ok": True, "md_checksum_ok": md_checksum_ok,
                "md_checksum": digest_now,
                "summary": {"meta": sfm, "markdown": md_body, "structured": st, "citations": cit},
                "record": rec if rec_ok else None})
    if extra:
        out.update(extra)
    return out


def summary_get(core, item_id):
    return _summary_payload(core, item_id)


def summary_action(core, item_id, action="generate", payload=None):
    """动作：generate / confirm / unconfirm / toggle_action / remove / save_markdown（阅读区右键编辑保存）。"""
    b = payload or {}
    action = str(b.get("action") or action or "generate")
    folder, mdp, recp = _summary_files(core, item_id)
    fm_item, body, manifest = core._read_item(folder)
    title = fm_item.get("title") or item_id
    exists = os.path.isfile(mdp)
    cur_sfm, cur_body = None, None
    if exists:
        text_old = _read_text(mdp)
        try:
            cur_sfm, cur_body = _parse_summary_md(text_old)
        except ValueError as e:
            if action not in ("generate", "remove"):
                raise ApiError("summary_unparseable", f"总结页格式无法解析：{e}；请重新生成", 409) from None
    exp = b.get("expected_revision")
    if exp is not None:
        exp = _rev_int(exp)
        if exp is None:
            raise ApiError("bad_request", "expected_revision 必须是整数", 400)
    if exp is not None and cur_sfm is not None and exp != _as_int(cur_sfm.get("revision"), 1):
        raise ApiError("summary_revision_conflict", "总结页已被其他操作修改（revision 不一致），请刷新后重试", 409)
    if action not in ("generate", "confirm", "unconfirm", "toggle_action", "remove", "generate_xiao_a", "save_markdown"):
        raise ApiError("bad_action", "action 只能是 generate / generate_xiao_a / confirm / unconfirm / toggle_action / save_markdown / remove", 400)
    if action == "generate":
        from services import skills as _skills
        if _skills.is_disabled(core, "e0_summary"):
            raise ApiError("skill_disabled", "技能「提炼要点」已停用，请到技能中心启用", 409)
    # 总结页属于条目派生内容；锁定条目允许查看，但任何生成 / 确认 / 勾选 / 移除都不允许。
    item_ops.ensure_unlocked(core, item_id, "修改总结页")

    if action == "remove":
        if not exists:
            raise ApiError("summary_not_found", "该条目尚未生成总结页", 404)
        for p in (mdp, recp):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                raise ApiError("summary_remove_failed", "删除总结页文件失败", 500)
        hist = os.path.join(folder, "扩展", "总结历史")
        if os.path.isdir(hist):
            shutil.rmtree(hist, ignore_errors=True)
        try:
            from services import xiao_a as _xiao_a
            _xiao_a.cleanup_on_remove(core, item_id, folder)
        except Exception:
            pass
        _manifest_set_summary(folder, None)
        core._item_event(folder, "summary_remove", {"by": "human:owner"})
        core.log("summary_remove", f"移除总结页：「{title}」", {"item_id": item_id})
        return {"ok": True, "present": False, "item_id": item_id, "item_title": title,
                "status": "none", "status_label": "未生成", "stale": False, "removed": True,
                "files": {"summary_md": "总结.md", "record_json": "扩展/总结记录.json"}}

    if action == "generate_xiao_a":
        # v0.21.0：图文总结（精读）（本地 Ollama 视觉模型）——后台线程跑，立即返回任务进度；前端轮询本接口
        from services import xiao_a
        job = xiao_a.start_generate(core, item_id, b)
        return _summary_payload(core, item_id, {"ok": True, "action": "generate_xiao_a", "job": job})

    if action == "generate":
        # 提炼要点重新生成：覆盖为七段文字总结；顺手清掉图文总结（精读）的图文产物，避免「总结页与附件区不一致」
        try:
            from services import xiao_a as _xiao_a
            _xiao_a.cleanup_on_remove(core, item_id, folder)
        except Exception:
            pass
        old_ver = _as_int(cur_sfm.get("summary_version"), 0) if cur_sfm else 0
        old_rev = _as_int(cur_sfm.get("revision"), 0) if cur_sfm else 0
        if exists and cur_sfm and cur_body is not None:
            _archive_history(folder, text_old, cur_sfm)
        item_ctx = {"id": fm_item["id"], "title": title, "category": fm_item.get("category", ""), "topic": fm_item.get("topic", "")}
        st, citations, coverage = _extract_e0(item_ctx, body)
        # 关联提示：同库相似条目 Top 3（规则原因，不调用模型）
        try:
            st["related"] = _related_candidates(core, item_ctx, fm_item, limit=3)
        except Exception:
            st["related"] = []
        now_min = _fmt_min(now_iso())
        sfm = {"schema_version": SUMMARY_SCHEMA, "kind": SUMMARY_KIND, "item_id": fm_item["id"],
               "item_title": title, "item_category": fm_item.get("category", ""),
               "item_tags": list(fm_item.get("tags") or []),
               "source_version": _as_int(fm_item.get("version"), 1), "source_content_hash": content_hash(fm_item, body),
               "source_updated_at": _fmt_min(fm_item.get("updated")),
               "summary_version": old_ver + 1, "revision": old_rev + 1, "status": "draft",
               "language": "zh", "generated_at": now_min, "generated_by": "rule:extractor",
               "engine": dict(SUMMARY_ENGINE), "template": dict(SUMMARY_TEMPLATE),
               "coverage": coverage,
               "review": {"reviewed_by": None, "reviewed_at": None},
               "user_edited": False}
        rec = _write_summary(core, folder, mdp, recp, sfm, st, citations, _render_summary_body(sfm, st, citations, []))
        core._item_event(folder, "summary_generate", {"summary_version": sfm["summary_version"], "revision": sfm["revision"],
                                                      "engine": "rule", "md_checksum": rec["md_checksum"]})
        core.log("summary_generate", f"生成总结页（v{sfm['summary_version']}，提炼要点 E0）：「{title}」",
                 {"item_id": item_id, "summary_version": sfm["summary_version"], "revision": sfm["revision"],
                  "engine": "rule", "chars_read": coverage["chars_read"], "chunks": coverage["chunks_total"]})
        return _summary_payload(core, item_id, {"ok": True, "generated": True, "action": "generate"})

    if not exists:
        raise ApiError("summary_not_found", "该条目尚未生成总结页，请先生成", 404)

    text_old = _read_text(mdp)
    sfm, md_body = _parse_summary_md(text_old)
    rec = read_json(recp, {}) or {}
    digest_now = "sha256:" + sha256_hex(text_old)
    if isinstance(rec.get("structured"), dict) and rec.get("md_checksum") == digest_now:
        st, cit = rec["structured"], rec.get("citations") or {}
    else:
        st, cit = _parse_summary_body(md_body)

    if action == "save_markdown":
        # v0.51：阅读区（总结）右键菜单编辑后保存总结.md 正文；front matter 与版本信息由服务端维护
        new_body = b.get("markdown")
        if not isinstance(new_body, str):
            raise ApiError("bad_request", "markdown 必须是字符串", 400)
        new_body = new_body.replace("\r\n", "\n").replace("\r", "\n")
        if not new_body.strip():
            raise ApiError("bad_request", "总结正文不能为空（如需清空请直接移除总结页）", 400)
        if len(new_body) > 200000:
            raise ApiError("bad_request", "总结正文过长（上限 20 万字）", 400)
        # 图文总结（精读）的视图直接渲染 markdown，结构化数据（xiao_a）原样保留；
        # 提炼要点（E0）的视图来自结构化要点，按改后的 markdown 重新解析，改动能立刻反映到页面。
        is_vision = (sfm.get("engine") or {}).get("kind") == "vision" or bool((st or {}).get("xiao_a"))
        if not is_vision:
            st, cit = _parse_summary_body(new_body)
        _archive_history(folder, text_old, sfm)
        sfm["user_edited"] = True
        sfm["revision"] = _as_int(sfm.get("revision"), 1) + 1
        rec2 = _write_summary(core, folder, mdp, recp, sfm, st, cit, new_body)
        core._item_event(folder, "summary_edit", {"change": "markdown", "revision": sfm["revision"]})
        core.log("summary_edit", f"编辑总结页正文（v{sfm.get('summary_version')}）：「{title}」",
                 {"item_id": item_id, "revision": sfm["revision"], "chars": len(new_body), "by": "reading_menu"})
        return _summary_payload(core, item_id, {"ok": True, "action": "save_markdown", "md_checksum": rec2["md_checksum"]})

    if action in ("confirm", "unconfirm"):
        if action == "confirm":
            sfm["status"] = "confirmed"
            sfm["review"] = {"reviewed_by": "human:owner", "reviewed_at": _fmt_min(now_iso())}
        else:
            sfm["status"] = "draft"
            sfm["review"] = {"reviewed_by": None, "reviewed_at": None}
        sfm["revision"] = _as_int(sfm.get("revision"), 1) + 1
        rec2 = _write_summary(core, folder, mdp, recp, sfm, st, cit, md_body)
        core._item_event(folder, "summary_confirm", {"action": action, "revision": sfm["revision"]})
        core.log("summary_confirm", f"{'确认' if action == 'confirm' else '撤回确认'}总结页：「{title}」",
                 {"item_id": item_id, "action": action, "revision": sfm["revision"]})
        return _summary_payload(core, item_id, {"ok": True, "action": action, "md_checksum": rec2["md_checksum"]})

    # toggle_action
    idx = b.get("index")
    try:
        idx = int(idx)
    except (TypeError, ValueError):
        raise ApiError("bad_request", "toggle_action 需要 index（可执行要点序号，从 0 开始）", 400)
    actions = st.get("actions") or []
    if idx < 0 or idx >= len(actions):
        raise ApiError("bad_request", "可执行要点序号越界", 400)
    actions[idx]["done"] = not bool(actions[idx].get("done"))
    mark = "x" if actions[idx]["done"] else " "
    lines = md_body.split("\n")
    seen = -1
    for i, ln in enumerate(lines):
        if re.match(r"^- \[[ xX]\] ", ln):
            seen += 1
            if seen == idx:
                lines[i] = re.sub(r"^- \[[ xX]\] ", f"- [{mark}] ", ln)
                break
    md_body = "\n".join(lines)
    sfm["user_edited"] = True
    sfm["revision"] = _as_int(sfm.get("revision"), 1) + 1
    rec2 = _write_summary(core, folder, mdp, recp, sfm, st, cit, md_body)
    core._item_event(folder, "summary_edit", {"change": "action_toggle", "index": idx, "done": actions[idx]["done"],
                                              "revision": sfm["revision"]})
    core.log("summary_edit", f"勾选总结可执行要点：「{title}」#{idx + 1}", {"item_id": item_id, "index": idx,
                                                                      "done": actions[idx]["done"], "revision": sfm["revision"]})
    return _summary_payload(core, item_id, {"ok": True, "action": "toggle_action", "index": idx,
                                            "done": actions[idx]["done"], "md_checksum": rec2["md_checksum"]})


# ---------------- 相似推荐 ----------------

_STOP_BG = {"我们", "你们", "他们", "这个", "那个", "以及", "可以", "需要", "进行", "通过", "相关", "使用", "如果", "但是", "因为", "所以", "或者", "一个", "不是", "没有", "就是", "什么", "怎么", "如何", "以下", "如下", "其中", "同时", "并且", "用于", "所有", "每个", "不能", "不得", "必须"}


def _tokens(text):
    text = (text or "").lower()
    toks = []
    for t in re.findall(r"[a-z][a-z0-9_]{1,}", text):
        if len(t) >= 2:
            toks.append(t)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) < 2:
            continue
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _STOP_BG:
                toks.append(bg)
    return toks


def _doc_text(it):
    tags = " ".join(it.get("tags") or [])
    return " ".join([it.get("title") or "", (it.get("title") or ""), tags, tags,
                     it.get("category") or "", it.get("category") or "", it.get("topic") or "", it.get("topic") or "",
                     it.get("body") or ""])


def _tfidf_rank(target, candidates):
    """target: item dict；candidates: [{id,...,body}]。返回 [(score, cand)] 降序。"""
    docs = [target] + candidates
    tfs = [Counter(_tokens(_doc_text(d))) for d in docs]
    df = Counter()
    for tf in tfs:
        for w in tf:
            df[w] += 1
    n = len(docs)
    vecs = []
    for tf in tfs:
        vec = {}
        for w, c in tf.items():
            idf = math.log((n + 1) / (df[w] + 1)) + 1.0
            vec[w] = (1 + math.log(c)) * idf
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vecs.append({w: v / norm for w, v in vec.items()})
    tv = vecs[0]
    out = []
    for i, cand in enumerate(candidates, 1):
        cv = vecs[i]
        if len(tv) > len(cv):
            dot = sum(v * cv.get(w, 0.0) for w, v in tv.items())
        else:
            dot = sum(v * tv.get(w, 0.0) for w, v in cv.items())
        out.append((round(dot, 4), cand))
    out.sort(key=lambda x: (-x[0], x[1].get("id") or ""))
    return out


def _rel_reason(target, cand):
    """相似/关联理由（≤30 字）与关系枚举。"""
    t_tags = [str(t).casefold() for t in (target.get("tags") or [])]
    shared = []
    for raw in (cand.get("tags") or []):
        if str(raw).casefold() in t_tags and raw not in shared:
            shared.append(raw)
    if shared:
        return "same_topic", _clip("共同标签：" + "、".join(shared[:3]), 30)
    tt, ct = (target.get("topic") or "").strip(), (cand.get("topic") or "").strip()
    if tt and tt.casefold() == ct.casefold():
        return "same_topic", _clip(f"同主题「{tt}」", 30)
    tc, cc = (target.get("category") or "").strip(), (cand.get("category") or "").strip()
    if tc and tc.casefold() == cc.casefold():
        return "related", _clip(f"同类别「{tc}」", 30)
    return "related", "正文内容相近"


def similar_items(core, item_id, limit=5, library_id=None):
    try:
        limit = max(1, min(int(limit), 20))
    except (TypeError, ValueError):
        limit = 5
    target = core.get_item(item_id)
    lib_id = library_id or target["library_id"]
    ctx = {"reg": core._registry()}
    cands = []
    for (cid,) in core.db.execute("SELECT id FROM docs WHERE library_id=? AND id<>? ORDER BY updated DESC", (lib_id, item_id)).fetchall():
        try:
            it = core.get_item(cid, ctx=ctx)
        except Exception:
            continue
        if it.get("library_id") != target.get("library_id"):
            continue
        cands.append(it)
    scored = []
    if cands:
        for score, c in _tfidf_rank(target, cands):
            if score <= 0.02:
                continue
            rel, why = _rel_reason(target, c)
            scored.append({"id": c["id"], "title": c["title"], "category": c.get("category", ""), "topic": c.get("topic", ""),
                           "tags": c.get("tags", []), "security_level": c.get("security_level", "public"),
                           "security_label": c.get("security_label", "公开"), "protected": bool(c.get("protected")),
                           "version": c.get("version", 1), "updated": c.get("updated"),
                           "score": score, "similarity": round(score * 100, 1), "reason": why,
                           "relation": rel, "relation_label": RELATION_LABEL.get(rel, "相关")})
    scored.sort(key=lambda x: (-x["score"], x["id"]))
    top = scored[:limit]
    return {"item_id": item_id, "item_title": target.get("title"), "library_id": lib_id,
            "count": len(top), "total_candidates": len(cands), "limit": limit,
            "note": "本地 TF-IDF 余弦相似度（同库范围，排除自身）；不发任何网络请求。",
            "similar": top}


def _related_candidates(core, item_ctx, fm_item, limit=3):
    """总结页「关联提示」候选：复用相似推荐 Top，转换为 related 结构。"""
    if not core.db.execute("SELECT 1 FROM docs WHERE id=?", (fm_item["id"],)).fetchone():
        return []
    try:
        res = similar_items(core, fm_item["id"], limit=limit)
    except Exception:
        return []
    target = {"tags": fm_item.get("tags") or [], "topic": fm_item.get("topic") or "", "category": fm_item.get("category") or ""}
    out = []
    for s in res.get("similar", []):
        rel, why = _rel_reason(target, s)
        # 只保留有具体依据的关联（共同标签 / 同主题 / 同类别）；纯“正文内容相近”需较高相似度才写入
        if why == "正文内容相近" and s.get("score", 0) < 0.15:
            continue
        out.append({"item_id": s["id"], "title": s["title"], "relation": rel, "why": why, "origin": "similar",
                    "score": s["score"]})
    return out[:limit]


# ---------------- 标签索引 ----------------

def tags_index(core, library_id=None):
    reg = core._registry()
    lib_id = library_id or reg.get("current_library_id")
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    lib_name = entry.get("name") if entry else None
    items = core.list_items(lib_id, limit=2000)
    groups = {}
    order = []
    for it in items:
        for t in it.get("tags") or []:
            tag = str(t).strip()
            if not tag:
                continue
            key = tag.casefold()
            if key not in groups:
                groups[key] = {"key": key, "tag": tag, "count": 0, "items": []}
                order.append(key)
            g = groups[key]
            g["count"] += 1
            if len(g["items"]) < 100:
                g["items"].append({"id": it["id"], "title": it["title"]})
    tags = sorted(groups.values(), key=lambda g: (-g["count"], g["tag"]))
    tagged = sum(1 for it in items if it.get("tags"))
    return {"library_id": lib_id, "library_name": lib_name, "total_items": len(items),
            "tagged_items": tagged, "untagged_items": len(items) - tagged,
            "unique_tags": len(tags), "tags": tags}


# ---------------- 关键词关系谱 ----------------

_KW_SPLIT = re.compile(r"[^\w\u4e00-\u9fff]+")
_KW_STOP = {"the", "and", "for", "with", "sop", "pdf", "html", "http", "https", "com", "www"}


def _title_keywords(title):
    out, seen = [], set()
    for part in _KW_SPLIT.split((title or "").lower()):
        p = part.strip()
        if len(p) < 2 or len(p) > 16 or p.isdigit() or p in _KW_STOP or p in _STOP_BG:
            continue
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def keyword_graph(core, library_id=None, limit=40):
    try:
        limit = max(5, min(int(limit), 120))
    except (TypeError, ValueError):
        limit = 40
    reg = core._registry()
    lib_id = library_id or reg.get("current_library_id")
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    items = core.list_items(lib_id, limit=2000)
    tag_counts = Counter()
    tag_pair = Counter()
    tag_items = defaultdict(set)
    kw_counts = Counter()
    kw_pair = Counter()
    tag_kw = Counter()
    for it in items:
        tags = []
        for t in it.get("tags") or []:
            s = str(t).strip()
            if s and s not in tags:
                tags.append(s)
        for t in tags:
            tag_counts[t] += 1
            tag_items[t].add(it["id"])
        for i in range(len(tags)):
            for j in range(i + 1, len(tags)):
                tag_pair[(tags[i], tags[j])] += 1
        kws = _title_keywords(it.get("title") or "")
        for k in kws:
            kw_counts[k] += 1
        for i in range(len(kws)):
            for j in range(i + 1, len(kws)):
                kw_pair[(kws[i], kws[j])] += 1
        for t in tags:
            for k in kws:
                tag_kw[(t, k)] += 1
    nodes = []
    for t, c in tag_counts.items():
        nodes.append({"id": "tag:" + t, "label": t, "type": "tag", "count": c})
    top_kws = [k for k, c in kw_counts.most_common(16) if c >= 2 or len(items) <= 5]
    for k in top_kws:
        nodes.append({"id": "kw:" + k, "label": k, "type": "keyword", "count": kw_counts[k]})
    nodes.sort(key=lambda n: (0 if n["type"] == "tag" else 1, -n["count"], n["label"]))
    nodes = nodes[:limit]
    keep = {n["id"] for n in nodes}
    edges = []
    for (a, b), w in tag_pair.items():
        if ("tag:" + a) in keep and ("tag:" + b) in keep:
            edges.append({"source": "tag:" + a, "target": "tag:" + b, "weight": w, "kind": "tag_tag"})
    for (t, k), w in tag_kw.items():
        if ("tag:" + t) in keep and ("kw:" + k) in keep:
            edges.append({"source": "tag:" + t, "target": "kw:" + k, "weight": w, "kind": "tag_keyword"})
    for (a, b), w in kw_pair.items():
        if ("kw:" + a) in keep and ("kw:" + b) in keep:
            edges.append({"source": "kw:" + a, "target": "kw:" + b, "weight": w, "kind": "keyword_keyword"})
    edges.sort(key=lambda e: (-e["weight"], e["source"], e["target"]))
    edges = edges[:300]
    return {"library_id": lib_id, "library_name": entry.get("name") if entry else None,
            "scope": "tag + title keyword co-occurrence (same library)",
            "stats": {"items": len(items), "nodes": len(nodes), "edges": len(edges),
                      "tag_nodes": sum(1 for n in nodes if n["type"] == "tag"),
                      "keyword_nodes": sum(1 for n in nodes if n["type"] == "keyword")},
            "nodes": nodes, "edges": edges}


# ---------------- 关键词关系谱（v5 原型：关键词 / 标签 → 星形关联条目） ----------------
GRAPH_TAG_ALIAS = {"验收标准": "验收", "修图": "精修"}
GRAPH_SCOPE_TEXT = {"all": "标题 + 正文 + 标签", "title": "仅标题",
                    "tag_incl": "仅标签 · 含子标签", "tag_self": "仅标签 · 仅自身"}


def _graph_tag_table(items):
    """库内标签表（标签名 → 含子标签篇数 self）；按 self 降序、名称升序。"""
    table = {}
    for it in items:
        for t in it.get("tags") or []:
            name = str(t).strip()
            if not name:
                continue
            key = name.lower()
            if key not in table:
                table[key] = {"key": key, "name": name,
                              "id": "tg_" + sha256_hex(key)[:6].upper(), "self": 0}
            table[key]["self"] += 1
    return sorted(table.values(), key=lambda t: (-t["self"], t["name"]))


def _graph_resolve_kw(raw, table):
    """解析关键词：#标签 / tag:标签 / tag:=标签 / title:词 前缀可指定匹配方式（与原型 v5 口径一致）。"""
    s = str(raw or "").strip()
    scope, kw = "", s
    if s.startswith("tag:="):
        scope, kw = "tag_self", s[5:]
    elif s.startswith("tag:"):
        scope, kw = "tag_incl", s[4:]
    elif s.startswith("title:"):
        scope, kw = "title", s[6:]
    elif s.startswith("#"):
        scope, kw = "tag_incl", s[1:]
    kw = re.sub(r"\s+", " ", kw.strip())[:24].strip()
    lk = kw.lower()
    tag = next((t for t in table if t["key"] == lk), None)
    alias = False
    if tag is None and kw in GRAPH_TAG_ALIAS:
        tag = next((t for t in table if t["key"] == GRAPH_TAG_ALIAS[kw].lower()), None)
        alias = bool(tag)
    return {"kw": kw, "scope": scope, "tag": tag, "kind": "tag" if tag else "free", "alias": alias}


def keyword_relations(core, library_id=None, keyword="", scope="all", cap=24):
    """关键词关系谱：以关键词或标签为中心节点，匹配 标题 / 标签 / 正文 命中的条目（本地计算，不出网）。
    返回字段与原型 v5「关键词关系谱 v1.1」一致：hits 带 title_count / tag_hit / body_count / only_tag / score。"""
    try:
        cap = max(24, min(int(cap), 60))
    except (TypeError, ValueError):
        cap = 24
    reg = core._registry()
    lib_id = library_id or reg.get("current_library_id")
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    items = core.list_items(lib_id, limit=2000)
    table = _graph_tag_table(items)
    r = _graph_resolve_kw(keyword, table)
    scope = scope if scope in GRAPH_SCOPE_TEXT else "all"
    eff = r["scope"] or scope
    q = r["kw"].lower()
    bodies = {}
    if q:
        try:
            rows = core.db.execute("SELECT id, body FROM docs WHERE library_id=?", (lib_id or "",)).fetchall()
            bodies = {row[0]: (row[1] or "") for row in rows}
        except Exception:
            bodies = {}
    hits = []
    if q:
        tag = r["tag"]
        for it in items:
            title = str(it.get("title") or "")
            tl = title.lower()
            tags = [str(t) for t in (it.get("tags") or [])]
            tag_names = []
            if tag:
                tag_names = [t for t in tags
                             if t.lower() == tag["key"]
                             or (eff == "tag_incl" and t.lower().startswith(tag["key"] + "/"))]
            tag_hit = len(tag_names)
            title_count = tl.count(q)
            body_count = bodies.get(it["id"], "").lower().count(q)
            if eff == "title":
                hit = title_count > 0
            elif eff in ("tag_incl", "tag_self"):
                hit = tag_hit > 0
            else:
                hit = title_count > 0 or tag_hit > 0 or body_count > 0
            if not hit:
                continue
            only_tag = tag_hit > 0 and title_count == 0 and body_count == 0
            score = (3 if title_count > 0 else 0) + min(tag_hit, 5) * 2 + min(body_count, 10) * 0.4
            hits.append({"id": it["id"], "title": title, "type": it.get("type") or "note",
                         "category": it.get("category") or "", "tags": tags,
                         "updated": it.get("updated") or "", "in_title": title_count > 0,
                         "title_count": title_count, "tag_hit": tag_hit, "tag_names": tag_names,
                         "body_count": body_count, "score": round(score, 2), "only_tag": only_tag})
        # 与原型排序一致：score 降序 → updated 降序 → id 升序（稳定排序分三步）
        hits.sort(key=lambda h: h["id"])
        hits.sort(key=lambda h: h["updated"], reverse=True)
        hits.sort(key=lambda h: -h["score"])
    cnt_self = 0
    if r["tag"]:
        cnt_self = sum(1 for it in items
                       if any(str(t).lower() == r["tag"]["key"] for t in (it.get("tags") or [])))
    total = len(hits)
    return {"library_id": lib_id, "library_name": entry.get("name") if entry else None,
            "mode": "keyword_relations", "raw": str(keyword or ""), "keyword": r["kw"],
            "scope": eff, "scope_text": GRAPH_SCOPE_TEXT[eff],
            "resolved": {"kind": r["kind"], "alias": r["alias"],
                         "tag": ({"key": r["tag"]["key"], "name": r["tag"]["name"],
                                  "id": r["tag"]["id"], "self": r["tag"]["self"]} if r["tag"] else None)},
            "counts": {"incl": total, "self": cnt_self},
            "total": total, "cap": cap, "truncated": total > cap,
            "tags": table, "hits": hits[:cap]}


# ---------------- 工作台 ----------------

def _greeting():
    h = datetime.now().hour
    if h < 5:
        return "夜深了"
    if h < 11:
        return "上午好"
    if h < 13:
        return "中午好"
    if h < 18:
        return "下午好"
    return "晚上好"


def workbench(core, library_id=None):
    reg = core._registry()
    lib_id = library_id or reg.get("current_library_id")
    entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
    now = datetime.now().astimezone()
    items = core.list_items(lib_id, limit=2000)
    recent = items[:8]
    ti = tags_index(core, lib_id)
    all_rows = core.db.execute("SELECT path FROM docs").fetchall()
    summaries = 0
    for (rel,) in all_rows:
        if rel and os.path.isfile(os.path.join(core.root, *rel.split("/"), "总结.md")):
            summaries += 1
    st = core.stats()
    lib_items = [it for it in items]
    # v5 工作台（界面 1:1 复刻所需真实统计；只读，不触发过期标记写入）
    sum_states = {"draft": 0, "confirmed": 0, "stale": 0, "failed": 0, "none": 0}
    for it in items:
        try:
            _folder, mdp, _recp = _summary_files(core, it["id"])
            status = "none"
            if os.path.isfile(mdp):
                try:
                    with open(mdp, "r", encoding="utf-8") as _f:
                        sfm, _ = _parse_summary_md(_f.read())
                    status = sfm.get("status") or "draft"
                except Exception:
                    status = "failed"
            sum_states[status if status in sum_states else "draft"] += 1
        except Exception:
            sum_states["none"] += 1
    type_counts = {}
    for it in items:
        t = it.get("type") or "note"
        type_counts[t] = type_counts.get(t, 0) + 1
    prot_items = [it for it in items if it.get("protected")]
    wl_active = sum(1 for it in prot_items if (it.get("whitelist") or {}).get("state") == "active")
    wl_other = len(prot_items) - wl_active
    sens_n = sum(1 for it in items if it.get("security_level") in ("private", "confidential"))
    pending_n = sum_states["draft"] + sum_states["stale"]
    with_sum_n = sum_states["draft"] + sum_states["confirmed"] + sum_states["stale"]
    return {"ok": True, "greeting": _greeting(), "at": now.isoformat(),
            "date_text": now.strftime("%Y年%m月%d日") + " 星期" + "一二三四五六日"[now.weekday()],
            "library": {"id": lib_id, "name": entry.get("name") if entry else None,
                        "mode": core.effective_egress(lib_id, reg)["mode"]},
            "stats": {"items_in_library": len(lib_items), "items_total": st.get("items", 0),
                      "libraries": st.get("libraries", 0), "elements": st.get("elements", 0),
                      "tags": ti["unique_tags"], "summaries": summaries,
                      "protected": len(prot_items),
                      "protected_active": wl_active, "protected_other": wl_other,
                      "sensitive_items": sens_n,
                      "summary_draft": sum_states["draft"], "summary_stale": sum_states["stale"],
                      "summary_confirmed": sum_states["confirmed"], "summary_pending": pending_n,
                      "with_summary": with_sum_n},
            "summary_states": sum_states,
            "type_counts": type_counts,
            "recent": [{"id": it["id"], "title": it["title"], "category": it.get("category") or "",
                        "topic": it.get("topic") or "", "tags": it.get("tags") or [],
                        "type": it.get("type") or "note",
                        "security_level": it.get("security_level", "public"),
                        "protected": bool(it.get("protected")), "updated": it.get("updated")}
                       for it in recent],
            "tags_top": [{"tag": g["tag"], "count": g["count"]} for g in ti["tags"][:12]],
            "quick_actions": [
                {"id": "import", "label": "导入网页 / 文档", "hint": "HTML · PDF · Office · TXT → Markdown 入库"},
                {"id": "new", "label": "新建条目", "hint": "16 项合规校验 → 可自动重构 → 入库"},
                {"id": "ai", "label": "智能分析", "hint": "候选筛选 → 确认卡 → 确认发送"},
            ]}
