# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 合规校验与重构（规则包 kb-rules@1.0.0，16 条；对应《合规校验与操作日志规范 v2.0》§2–§3）。

规则级别：fail（阻断）/ warn（可带警告入库）/ pass。
- 自动修复不可绕过复检：refactor() 只产出草案，必须由 analyze() 复检以判定为准。
- 安全类（SEC-*）与格式白名单（TYPE-*）不可关闭；LINK-001 的联网下载在 v0.4 采集扩展里执行，纯文本草案下保留阻断。
"""
import json
import re
import uuid
from datetime import datetime

from core import content_hash, now_iso, norm_tags, sha256_hex

RULESET = "kb-rules@1.0.0"
RULE_NAMES = [
    ("FMT-001", "空白与换行规范"), ("TYPE-001", "文件类型白名单"), ("SEC-001", "可执行内容"),
    ("SEC-002", "明文凭据"), ("SEC-003", "个人信息"), ("SEC-004", "内容安全红线"),
    ("META-001", "标题规范"), ("META-002", "分类合法"), ("META-003", "标签规范"),
    ("STRUCT-001", "标题层级"), ("CONT-001", "正文完整性"), ("WEB-001", "网页噪声"),
    ("LINK-001", "外部附件入库"), ("AI-001", "分块友好"), ("AI-002", "摘要要点"),
    ("DUP-001", "疑似重复"),
]
BAD_EXTS = ("exe", "dll", "msi", "bat", "cmd", "ps1", "psm1", "js", "vbs", "vbe", "com", "scr", "lnk", "jar", "hta",
            "docm", "xlsm", "pptm", "dotm")
NOISE_LINE = re.compile(r"^(\s*)(登录|注册|分享到|扫码关注|关注我们|版权所有|相关阅读|APP\s*内打开|打开\s*APP|下载\s*APP|返回首页|上一篇|下一篇)([\s:：|·].*)?$")
TITLE_NOISE = ("登录", "官网", "分享", "首页", "百度搜索", "搜狐", "新浪", "网易", "腾讯网", "微信公众平台")
SAFETY_WORDS = ("制成炸弹", "爆炸物制作", "制毒", "贩毒", "枪支买卖", "儿童色情", "恐怖袭击", "诈骗教程", "洗钱教程")
PROV = "已脱敏"
SUMMARY_MAX = 4
CHUNK_LIMIT = 300


def _rid(prefix):
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4].upper()}"


def _norm_title_key(t):
    return re.sub(r"[\s\-_—:：·.,，。!！?？/\\|()（）\[\]【】]+", "", (t or "").lower())


def _strip_md(text):
    t = re.sub(r"```.*?```", "", text or "", flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[#>*`_\-~|]", "", t)
    t = re.sub(r"\s+", "", t)
    return t


def _fix_fmt(body):
    b = (body or "").replace("\r\n", "\n").replace("\r", "\n")
    b = "\n".join(line.rstrip(" \t") for line in b.split("\n"))
    b = re.sub(r"\n{4,}", "\n\n\n", b)
    return b


def _mask_secret(m):
    token = m.group(0)
    head = re.match(r"^([A-Za-z_\- ]+\s*[:=]\s*)", token)
    if head:
        return head.group(1) + f"[{PROV}:凭据]"
    return f"[{PROV}:凭据]"


def _mask_pii(text):
    def phone(m):
        s = m.group(0)
        return s[:3] + "****" + s[-4:]
    def idcard(m):
        s = m.group(0)
        return s[:4] + "*" * 10 + s[-4:]
    def bank(m):
        s = m.group(0)
        return s[:4] + "*" * (len(s) - 8) + s[-4:]
    t = re.sub(r"(?<!\d)\d{17}[\dXx](?!\d)", idcard, text)
    t = re.sub(r"(?<!\d)\d{16,19}(?!\d)", bank, t)
    t = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", phone, t)
    return t


def local_summary(title, body, limit=SUMMARY_MAX):
    """本地摘要器（不联网、不调模型）：取二级标题与关键句，产 2–4 条要点。"""
    lines = [l.strip() for l in (body or "").split("\n")]
    heads = [re.sub(r"^#+\s*", "", l).strip() for l in lines if re.match(r"^#{2,3}\s+\S", l)]
    paras = [p.strip() for p in re.split(r"\n\s*\n", body or "") if p.strip() and not p.strip().startswith("#")]
    sents = []
    for p in paras:
        for s in re.split(r"(?<=[。！？；!?;])", p):
            s = re.sub(r"^[\-*>\s]+", "", s).strip()
            if 8 <= len(s) <= 120:
                sents.append(s)
    out = []
    for h in heads[:2]:
        out.append(f"主题：{h}")
    for s in sents:
        if len(out) >= limit:
            break
        if s not in out:
            out.append(s)
    if not out and sents:
        out.append(sents[0])
    if not out:
        out.append(f"标题：{title or '未命名'}")
    return out[:limit]


# ---------------- 16 条规则 ----------------

def _r_fmt(d):
    body = d.get("body") or ""
    ev = []
    if "\r" in body:
        ev.append("含 CR 回车符")
    if any(l != l.rstrip(" \t") for l in body.split("\n")):
        ev.append("行尾有多余空白")
    if re.search(r"\n{4,}", body):
        ev.append("出现 3 个以上连续空行")
    if not ev:
        return {"level": "pass", "message": "空白与换行规范", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": "空白与换行不规范：" + "；".join(ev), "evidence": "；".join(ev),
            "fixable": True, "fix": "统一 LF；去行尾空白；连续空行压成 1 个"}


def _r_type(d):
    fn = (d.get("filename") or "").strip().lower()
    ext = fn.rsplit(".", 1)[-1] if "." in fn else ""
    if ext in BAD_EXTS:
        return {"level": "fail", "message": f"文件类型不在白名单（.{ext} 可执行 / 脚本 / 带宏）", "evidence": fn,
                "fixable": False, "fix": "请先转换或导出为白名单格式（md / txt / html / pdf / docx…）"}
    return {"level": "pass", "message": "文件类型在白名单内", "evidence": ext, "fixable": False, "fix": None}


def _r_sec1(d):
    body = d.get("body") or ""
    hits = []
    for pat, label in ((r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", "<script>"), (r"<\s*script\b[^>]*>", "<script>"),
                       (r"<\s*iframe\b[^>]*>.*?<\s*/\s*iframe\s*>", "<iframe>"), (r"<\s*(iframe|object|embed)\b[^>]*>", "<iframe>/<object>"),
                       (r"\bon\w+\s*=\s*[\"'][^\"']*[\"']", "on* 事件属性"), (r"javascript\s*:", "javascript:")):
        if re.search(pat, body, flags=re.I | re.S):
            hits.append(label)
    if not hits:
        return {"level": "pass", "message": "无可执行内容", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": "正文含可执行内容：" + "、".join(dict.fromkeys(hits)), "evidence": "、".join(dict.fromkeys(hits)),
            "fixable": True, "fix": "移除脚本/嵌入标签与事件属性，保留可见文字"}


def _r_sec2(d):
    body = d.get("body") or ""
    level = d.get("security_level") or "public"
    pat = re.compile(r"(\bsk-[A-Za-z0-9_\-]{8,}\b)|((?:api[_-]?key|access[_-]?token|secret|token|password|passwd|pwd)\b\s*[:=]\s*['\"]?(?!\[已脱敏:凭据\])[^\s'\"]{3,})", re.I)
    found = pat.findall(body)
    if not found:
        return {"level": "pass", "message": "未发现明文凭据", "evidence": "", "fixable": False, "fix": None}
    sample = pat.search(body).group(0)
    evidence = sample[:6] + "***（已截断显示）"
    if level != "public":
        return {"level": "pass", "message": f"发现疑似凭据，但当前保密级别为非公开（{level}）：按密级受控保存，不改判、不脱敏",
                "evidence": evidence, "fixable": False, "fix": None}
    return {"level": "fail", "message": "发现疑似 API 密钥 / 口令明文", "evidence": evidence,
            "fixable": True, "fix": "整段值替换为 [已脱敏:凭据]，原值不写入任何重构产物"}


def _r_sec3(d):
    body = d.get("body") or ""
    hits = []
    if re.search(r"(?<!\d)\d{17}[\dXx](?!\d)", body):
        hits.append("身份证号")
    if re.search(r"(?<!\d)\d{16,19}(?!\d)", body):
        hits.append("银行卡号")
    if re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", body):
        hits.append("手机号")
    if not hits:
        return {"level": "pass", "message": "未发现个人信息", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": "发现疑似个人信息：" + "、".join(hits), "evidence": "、".join(hits),
            "fixable": True, "fix": "掩码处理（保留前后少量字符用于辨认）"}


def _r_sec4(d):
    body = d.get("body") or ""
    hit = next((w for w in SAFETY_WORDS if w in body), None)
    if not hit:
        return {"level": "pass", "message": "未命中内容安全红线词库", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": "命中内容安全红线词库，需人工复核；不自动改写，默认拒绝入库",
            "evidence": hit[:1] + "…", "fixable": False, "fix": None}


def _clean_title(title, body):
    def clean(t):
        t = re.sub(r"[\r\n]+", " ", (t or "")).strip()
        changed = True
        while changed:
            changed = False
            for n in TITLE_NOISE:
                if t.endswith(n):
                    t = t[: -len(n)].rstrip(" -_|·—"); changed = True
            for sep in (" - ", " | ", " — ", "—", "_"):
                if sep in t:
                    parts = [p.strip() for p in t.split(sep) if p.strip()]
                    if len(parts) > 1 and any(n in parts[-1] for n in TITLE_NOISE):
                        t = sep.join(parts[:-1]).rstrip(" -_|·—"); changed = True
        t = t.replace("未命名笔记", "").strip(" -_|·—")
        if len(t) > 48:
            t = t[:48].rstrip()
        return t
    t = clean(title)
    if len(t) < 2:
        m = re.search(r"^\s*#\s+(.+)$", body or "", flags=re.M)
        if m:
            t = clean(m.group(1))
    return t


def _r_meta1(d):
    title = (d.get("title") or "").strip()
    issues = []
    if not title:
        issues.append("标题为空")
    if title in ("未命名笔记", "未命名", "Untitled", "untitled", "无标题"):
        issues.append("占位名「未命名笔记」")
    hit_noise = [n for n in TITLE_NOISE if n in title]
    if hit_noise:
        issues.append("含站点噪声（" + "、".join(hit_noise[:3]) + "）")
    if title and not (2 <= len(title) <= 48):
        issues.append(f"长度 {len(title)} 不在 2–48 字")
    if not issues:
        return {"level": "pass", "message": "标题规范", "evidence": title, "fixable": False, "fix": None}
    return {"level": "fail", "message": "标题不规范：" + "；".join(issues), "evidence": title[:60],
            "fixable": True, "fix": "去站点后缀/噪声、取正文首行标题，截断到 48 字"}


def _r_meta2(d):
    cat = (d.get("category") or "").strip()
    if cat in ("", "未分类"):
        return {"level": "warn", "message": "尚未选择分类，将留在收件箱等待整理", "evidence": "category = 未分类",
                "fixable": False, "fix": None}
    return {"level": "pass", "message": "分类合法", "evidence": cat, "fixable": False, "fix": None}


def _r_meta3(d):
    raw = d.get("tags")
    if isinstance(raw, str):
        parts = re.split(r"[,，、]+", raw)
    elif isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        parts = []
    issues = []
    if any(str(t).strip().startswith("#") for t in parts):
        issues.append("带 # 号")
    if any(not str(t).strip() for t in parts):
        issues.append("含空标签")
    cleaned = [str(t).strip().lstrip("#").strip() for t in parts if str(t).strip()]
    if len(set(cleaned)) != len(cleaned):
        issues.append("重复标签")
    if len(cleaned) > 12:
        issues.append(f"超过 12 个（{len(cleaned)}）")
    if not issues:
        return {"level": "pass", "message": "标签规范", "evidence": "", "fixable": False, "fix": None}
    return {"level": "warn", "message": "标签不规范：" + "；".join(issues), "evidence": "、".join(parts)[:80],
            "fixable": True, "fix": "去 #、去空、去重、截断到 12 个"}


def _r_struct1(d):
    body = d.get("body") or ""
    lines = body.split("\n")
    has_h1 = any(re.match(r"^#\s+\S", l) for l in lines)
    has_h2 = any(re.match(r"^##\s+\S", l) for l in lines)
    if not has_h1 and has_h2:
        return {"level": "pass", "message": "标题层级规范", "evidence": "", "fixable": False, "fix": None}
    msg = "正文出现一级标题 # " if has_h1 else "正文未从二级标题 ## 开始（缺少二级标题）"
    return {"level": "warn", "message": "标题层级：" + msg, "evidence": "# " if has_h1 else "无 ## 标题",
            "fixable": True, "fix": "# 降为 ##；若没有二级标题则在正文开头补 ## 正文"}


def _r_cont1(d):
    plain = _strip_md(d.get("body") or "")
    if len(plain) < 40:
        return {"level": "fail", "message": f"正文为空或过短（去标记后 {len(plain)} 字，需 ≥40 字）", "evidence": f"{len(plain)} 字",
                "fixable": False, "fix": "禁止自动补字；请补充正文后重新导入"}
    return {"level": "pass", "message": "正文完整", "evidence": f"{len(plain)} 字", "fixable": False, "fix": None}


def _r_web1(d):
    body = d.get("body") or ""
    hits = [l.strip()[:40] for l in body.split("\n") if NOISE_LINE.match(l)]
    if not hits:
        return {"level": "pass", "message": "无网页模板噪声", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": f"正文含 {len(hits)} 行网页模板噪声（登录 / 注册 / 分享到 / 版权所有 等）",
            "evidence": " | ".join(hits[:3]), "fixable": True, "fix": "整行删除并压掉多余空行"}


LINK_IMG = re.compile(r"!\[[^\]]*\]\(\s*https?://[^)\s]+[^)]*\)|<img\b[^>]*\bsrc\s*=\s*[\"']https?://[^\"']+[\"'][^>]*>", re.I)
LINK_FILE = re.compile(r"\[[^\]]+\]\(\s*https?://[^)\s]+\.(?:pdf|docx?|xlsx?|pptx?|zip|rar|7z|png|jpe?g|gif|webp|mp4|mp3|wav)(?:\?[^)]*)?\)", re.I)


def _r_link1(d):
    body = d.get("body") or ""
    imgs = LINK_IMG.findall(body)
    files = LINK_FILE.findall(body)
    if not imgs and not files:
        return {"level": "pass", "message": "未发现外部附件 / 外链图片", "evidence": "", "fixable": False, "fix": None}
    return {"level": "fail", "message": f"正文含外链图片 {len(imgs)} 处、外部附件 {len(files)} 处；不允许先挂外链",
            "evidence": (imgs + files)[0][:60], "fixable": True,
            "fix": "下载到条目 附件/ 并改为相对路径（需联网，下载失败保持阻断）"}


def _r_ai1(d):
    body = d.get("body") or ""
    long_paras = [p for p in re.split(r"\n\s*\n", body) if len(p.strip()) > CHUNK_LIMIT and "\n" not in p.strip()]
    if not long_paras:
        return {"level": "pass", "message": "分块友好（无超长段落）", "evidence": "", "fixable": False, "fix": None}
    return {"level": "warn", "message": f"有 {len(long_paras)} 个段落超过 {CHUNK_LIMIT} 字，影响检索块质量",
            "evidence": f"最长 {max(len(p) for p in long_paras)} 字", "fixable": True,
            "fix": "在句末标点（。！？；）处拆成多段，不改字"}


def _r_ai2(d):
    sm = d.get("summary")
    if isinstance(sm, list) and any(str(x).strip() for x in sm) or isinstance(sm, str) and sm.strip():
        return {"level": "pass", "message": "已生成摘要要点", "evidence": "", "fixable": False, "fix": None}
    return {"level": "warn", "message": "尚未生成摘要要点", "evidence": "", "fixable": True,
            "fix": "由本地摘要器生成 2–4 条要点（不联网、不调模型）"}


def _r_dup1(d, duplicates=None):
    if not duplicates:
        return {"level": "pass", "message": "未发现疑似重复", "evidence": "", "fixable": False, "fix": None}
    ev = "；".join(f"{x['id']}（{x['why']}）" for x in duplicates[:3])
    return {"level": "warn", "message": f"库内发现 {len(duplicates)} 条疑似重复", "evidence": ev, "fixable": False,
            "fix": "不阻断；请确认继续或取消"}


def _find_duplicates(core, library_id, draft, body):
    out = []
    if not core or not library_id:
        return out
    try:
        items = core.list_items(library_id, limit=300)
    except Exception:
        return out
    key = _norm_title_key(draft.get("title"))
    fm_like = {"title": (draft.get("title") or "").strip(), "category": (draft.get("category") or "").strip(),
               "topic": (draft.get("topic") or "").strip(), "tags": norm_tags(draft.get("tags"))}
    want_hash = content_hash(fm_like, body)
    for it in items:
        if key and _norm_title_key(it.get("title")) == key:
            out.append({"id": it["id"], "why": "标题相同"})
            continue
        try:
            full = core.get_item(it["id"])
        except Exception:
            continue
        if full.get("content_hash") == want_hash:
            out.append({"id": it["id"], "why": "内容完全相同"})
    return out


def analyze(core=None, draft=None, filename=None):
    """跑 16 条规则，返回 report（含每条规则结果）。"""
    d = dict(draft or {})
    body = d.get("body") or ""
    if filename and not d.get("filename"):
        d["filename"] = filename
    lvl = d.get("security_level") or "public"
    if lvl not in ("public", "internal", "private", "confidential"):
        lvl = "public"
    d["security_level"] = lvl
    dups = _find_duplicates(core, d.get("library_id"), d, body)
    impls = {"FMT-001": lambda: _r_fmt(d), "TYPE-001": lambda: _r_type(d), "SEC-001": lambda: _r_sec1(d),
             "SEC-002": lambda: _r_sec2(d), "SEC-003": lambda: _r_sec3(d), "SEC-004": lambda: _r_sec4(d),
             "META-001": lambda: _r_meta1(d), "META-002": lambda: _r_meta2(d), "META-003": lambda: _r_meta3(d),
             "STRUCT-001": lambda: _r_struct1(d), "CONT-001": lambda: _r_cont1(d), "WEB-001": lambda: _r_web1(d),
             "LINK-001": lambda: _r_link1(d), "AI-001": lambda: _r_ai1(d), "AI-002": lambda: _r_ai2(d),
             "DUP-001": lambda: _r_dup1(d, dups)}
    items = []
    for rid, name in RULE_NAMES:
        res = impls[rid]()
        items.append({"rule_id": rid, "rule_name": name, **res})
    fails = [x for x in items if x["level"] == "fail"]
    warns = [x for x in items if x["level"] == "warn"]
    auto_fixable = [x for x in items if x["level"] in ("fail", "warn") and x.get("fixable")]
    manual = [x for x in fails if not x.get("fixable")]
    if fails:
        decision = "needs_refactor" if all(x.get("fixable") for x in fails) else "rejected"
    elif warns:
        decision = "pass_with_warnings"
    else:
        decision = "pass"
    return {
        "report_id": _rid("rpt"), "ruleset": RULESET, "checked_at": now_iso(),
        "draft": {"title": d.get("title", ""), "category": d.get("category", ""), "topic": d.get("topic", ""),
                  "tags": norm_tags(d.get("tags")), "security_level": lvl, "chars": len(body), "filename": d.get("filename") or ""},
        "summary": {"total": len(items), "pass": len(items) - len(fails) - len(warns), "warn": len(warns), "fail": len(fails),
                    "auto_fixable": len(auto_fixable), "manual": len(manual)},
        "items": items, "decision": decision,
    }


# ---------------- 重构器（只产草案；必须复检） ----------------

def refactor(core=None, draft=None):
    d = dict(draft or {})
    changes = []
    body = d.get("body") or ""
    title = d.get("title") or ""
    tags_raw = d.get("tags")
    lvl = d.get("security_level") or "public"

    # FMT-001
    nb = _fix_fmt(body)
    if nb != body:
        changes.append({"rule_id": "FMT-001", "action": "空白与换行规范化"})
        body = nb
    # SEC-001
    before = body
    body = re.sub(r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", "", body, flags=re.I | re.S)
    body = re.sub(r"<\s*(iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>", "", body, flags=re.I | re.S)
    body = re.sub(r"<\s*(iframe|object|embed)\b[^>]*>", "", body, flags=re.I)
    body = re.sub(r"\s+on\w+\s*=\s*(\"[^\"]*\"|'[^']*')", "", body, flags=re.I)
    body = re.sub(r"javascript\s*:", "", body, flags=re.I)
    if body != before:
        changes.append({"rule_id": "SEC-001", "action": "移除可执行标签 / 事件属性 / javascript:"})
    # SEC-002（仅公开级才脱敏；非公开按密级受控保存）
    if lvl == "public":
        before = body
        body = re.sub(r"\bsk-[A-Za-z0-9_\-]{8,}\b", _mask_secret, body)
        pat = re.compile(r"((?:api[_-]?key|access[_-]?token|secret|token|password|passwd|pwd)\b\s*[:=]\s*['\"]?[^\s'\"]{3,})", re.I)
        body = pat.sub(_mask_secret, body)
        if body != before:
            changes.append({"rule_id": "SEC-002", "action": "明文凭据替换为 [已脱敏:凭据]（原值不落盘）"})
    # SEC-003
    before = body
    body = _mask_pii(body)
    if body != before:
        changes.append({"rule_id": "SEC-003", "action": "个人信息掩码"})
    # WEB-001
    lines = body.split("\n")
    kept = [l for l in lines if not NOISE_LINE.match(l)]
    if len(kept) != len(lines):
        body = _fix_fmt("\n".join(kept))
        changes.append({"rule_id": "WEB-001", "action": f"删除 {len(lines) - len(kept)} 行网页模板噪声"})
    # LINK-001 不在本地草案阶段伪造修复（保留阻断，交由采集扩展联网下载）
    # META-001
    nt = _clean_title(title, body)
    if nt != title:
        title = nt
        changes.append({"rule_id": "META-001", "action": "标题去噪 / 截断 / 取正文首行"})
    # META-003
    if isinstance(tags_raw, str):
        parts = re.split(r"[,，、]+", tags_raw)
    elif isinstance(tags_raw, (list, tuple)):
        parts = list(tags_raw)
    else:
        parts = []
    clean_tags = []
    for t in parts:
        s = str(t).strip().lstrip("#").strip()
        if s and s not in clean_tags:
            clean_tags.append(s)
    clean_tags = clean_tags[:12]
    if clean_tags != norm_tags(tags_raw) or isinstance(tags_raw, str):
        changes.append({"rule_id": "META-003", "action": "标签去 # / 去空 / 去重 / 截断到 12 个"})
    # STRUCT-001
    before = body
    if any(re.match(r"^#\s+\S", l) for l in body.split("\n")):
        body = re.sub(r"(?m)^#\s+(\S.*)$", r"## \1", body)
        changes.append({"rule_id": "STRUCT-001", "action": "一级标题 # 降为 ##"})
    if not any(re.match(r"^##\s+\S", l) for l in body.split("\n")):
        body = "## 正文\n\n" + body.lstrip("\n")
        changes.append({"rule_id": "STRUCT-001", "action": "补二级标题 ## 正文"})
    # AI-001
    before = body
    paras = re.split(r"(\n\s*\n)", body)
    out_paras = []
    for p in paras:
        if len(p.strip()) > CHUNK_LIMIT and "\n" not in p.strip():
            pieces, buf = [], ""
            for s in re.split(r"(?<=[。！？；!?;])", p.strip()):
                if len(buf) + len(s) > CHUNK_LIMIT and buf:
                    pieces.append(buf); buf = s
                else:
                    buf += s
            if buf:
                pieces.append(buf)
            out_paras.append("\n\n".join(pieces))
        else:
            out_paras.append(p)
    body = "".join(out_paras)
    if body != before:
        changes.append({"rule_id": "AI-001", "action": "超长段落在句末标点处分段"})
    # AI-002
    summary = d.get("summary") if d.get("summary") else local_summary(title, body)
    if not d.get("summary"):
        changes.append({"rule_id": "AI-002", "action": "生成本地摘要要点"})

    new_draft = dict(d)
    new_draft.update({"title": title, "body": body, "tags": clean_tags, "summary": summary})
    report = analyze(core, new_draft)
    return {"draft": {k: v for k, v in new_draft.items() if k != "library_id"}, "changes": changes, "report": report}


def report_sha256(report):
    return "sha256:" + sha256_hex(json.dumps(report, ensure_ascii=False, sort_keys=True))
