# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」问答解析：把目标窗口的 UIA 文本块还原成 (问题, 答案) 对。

两条路线：
  A. 显式标记：文本里本来就有「问：/答：」「Q:/A:」「问题一：/答案一：」这类标记 → 直接按标记成对；
  B. 聊天版面：像 AI 聊天窗口那样没有标记时——
       1) 按横向空白把窗口切成若干列（聊天列、侧栏、右侧预览面板）；
       2) 在聊天列里找「靠右对齐的气泡」当作用户提问（若下面紧跟时间戳，则只认带时间戳的气泡，
          避免把答案里的卡片/表格误当提问）；
       3) 气泡之后、下一气泡之前的内容按 DOM 顺序（i）拼成答案；行内碎片（以标点开头/结尾）不换行；
       4) 去掉「复制 / 已完成 / 重新生成」等界面小字与时间戳。

输出：{"method": "markers|chat|none", "pairs": [{"question": str, "answer": str}], "column": [L, R]|None}
"""
import re

_ZERO = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_TIME_RE = re.compile(
    r"^(?:(\d{4}年)?\d{1,2}月\d{1,2}日\s*)?\d{1,2}:\d{2}$"
    r"|^(?:昨天|今天|前天|星期[一二三四五六日天])\s*\d{1,2}:\d{2}$"
    r"|^\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}$"
    r"|^\d{1,2}:\d{2}\s*(?:AM|PM|am|pm)$"
)
_Q_RE = re.compile(
    r"^\s*(?:❓\s*)?(?:(?:问题|提问|问)\s*[0-9一二三四五六七八九十]*|Q\s*\d*)\s*[：:.、]\s*(.*)$"
)
_A_RE = re.compile(
    r"^\s*(?:✅\s*)?(?:(?:答案|回答|答)\s*[0-9一二三四五六七八九十]*|A\s*\d*)\s*[：:.、]\s*(.*)$"
)

STOP_TEXTS = {
    "复制", "已完成", "重新生成", "重新回答", "编辑", "分享", "收起", "展开", "收藏", "朗读", "停止",
    "停止生成", "继续", "新对话", "更多", "重试", "发送", "删除", "赞", "踩", "保存", "取消",
    "展开全部", "收起全部", "去使用", "换一个", "重试一次", "再来一次",
}
_UI_RE = re.compile(
    r"^(?:已完成[，,].{0,40}"
    r"|发消息或创建任务.*|调用指令.*|@ ?文件或对话.*|如何运用|深度思考|联网搜索(?:中)?|上传附件.*"
    r"|新建对话|新会话|AI ?生成.*有误.*|内容由 ?AI ?生成.*|仅可从已完成轮次.*"
    r"|[\d,.\s]{1,12}|[·•\-_.…\s]{1,12})$"
)
_PUNCT_HEAD = set("，。、；：！？）》」』】”’,.;:!?)]}%")
_PUNCT_TAIL = set("，、；—-（《「『【“‘(,;")


def clean_text(s):
    s = ("" if s is None else str(s)).replace("\r\n", "\n").replace("\r", "\n")
    s = _ZERO.sub("", s.replace("\ufffc", " "))
    return re.sub(r"[ \t\u00a0\u3000]+", " ", s).strip()


def is_time_text(t):
    return bool(_TIME_RE.match((t or "").strip()))


def is_ui_junk(t):
    t = (t or "").strip()
    return (not t) or (t in STOP_TEXTS) or is_time_text(t) or bool(_UI_RE.match(t))


def _norm_blocks(blocks):
    out = []
    for k, b in enumerate(blocks or []):
        try:
            t = clean_text(b.get("t"))
            if not t:
                continue
            l, tp, w, h = int(b.get("l", 0)), int(b.get("tp", 0)), int(b.get("w", 0)), int(b.get("h", 0))
            if w <= 0 or h <= 0:
                continue
            out.append({"i": int(b.get("i", k)), "ct": str(b.get("ct") or "Text"), "t": t,
                        "l": l, "tp": tp, "w": w, "h": h, "r": l + w, "b": tp + h})
        except Exception:
            continue
    return out


# ---------------- A. 显式标记（问：/答：） ----------------
def parse_markers(blocks):
    lines = [clean_text(b["t"]) for b in sorted(blocks, key=lambda x: x["i"])]
    pairs = []
    cur = None  # {"q": [...], "a": [...], "seen_a": bool}

    def flush():
        nonlocal cur
        if cur:
            q = "\n".join(x for x in cur["q"] if x).strip()
            a = "\n".join(x for x in cur["a"] if x).strip()
            if q and a:
                pairs.append({"question": q, "answer": a})
        cur = None

    for ln in lines:
        if not ln or is_time_text(ln) or ln in STOP_TEXTS:
            continue
        mq = _Q_RE.match(ln)
        if mq:
            flush()
            qtext = mq.group(1).strip()
            # 单块内「问：xxx 答：yyy」同行写法 → 拆成问题 + 答案
            inline_q = re.split(r"\s*(?:答|答案|回答|A)\s*[：:]\s*", qtext, maxsplit=1)
            if len(inline_q) == 2 and inline_q[0].strip() and inline_q[1].strip():
                cur = {"q": [inline_q[0].strip()], "a": [inline_q[1].strip()]}
            else:
                cur = {"q": [qtext], "a": []}
            continue
        ma = _A_RE.match(ln)
        if ma and cur is not None and not cur["a"]:
            cur["a"].append(ma.group(1).strip())
            continue
        if cur is not None:
            # 单块内「问：xxx 答：yyy」同行写法
            inline = re.split(r"\s+(?:答|答案|A)\s*[：:]\s*", ln, maxsplit=1)
            if not cur["a"] and len(inline) == 2 and cur["q"]:
                cur["q"].append(inline[0].strip())
                cur["a"].append(inline[1].strip())
            elif cur["a"] or re.search(r"(?:答|答案|A)\s*[：:]", ln) and cur["q"]:
                # 当前块以「答：」开头但正则没匹配（如“答：…”无空格），已经由 _A_RE 处理；这里只处理续行
                cur["a"].append(ln)
            else:
                cur["q"].append(ln)
    flush()
    # 只保留看起来像“一组问答”的结果（多于 1 对，或问题里有问号/较长）
    return pairs


# ---------------- B. 聊天版面 ----------------
def _dedupe_contained(items):
    """去掉被大块包含的小块（如列表项里重复的标题 Text）。大块文本需以小块文本开头/包含它。"""
    keep = []
    ordered = sorted(items, key=lambda b: (b["tp"], -len(b["t"])))
    alive = [True] * len(ordered)
    for a in range(len(ordered)):
        if not alive[a]:
            continue
        A = ordered[a]
        for c in range(a + 1, len(ordered)):
            if not alive[c]:
                continue
            B = ordered[c]
            if B["tp"] > A["b"]:
                break
            if B["i"] == A["i"]:
                continue
            if B["l"] >= A["l"] - 2 and B["r"] <= A["r"] + 2 and B["tp"] >= A["tp"] - 2 and B["b"] <= A["b"] + 2 \
                    and len(B["t"]) < len(A["t"]) and B["t"] in A["t"]:
                alive[c] = False
    for k, b in enumerate(ordered):
        if alive[k]:
            keep.append(b)
    return keep


def _columns(items, gap=36):
    cols = []
    for b in sorted(items, key=lambda x: x["l"]):
        if cols and b["l"] <= cols[-1][1] + gap:
            cols[-1][1] = max(cols[-1][1], b["r"])
        else:
            cols.append([b["l"], b["r"]])
    return cols


def _join_blocks(blocks):
    """按 DOM 顺序拼文本：界面小字/时间戳跳过；行内碎片不换行。"""
    bs = sorted([b for b in blocks if b["ct"] != "Edit" and not is_ui_junk(b["t"])], key=lambda x: x["i"])
    out = ""
    for b in bs:
        t = b["t"]
        if not t:
            continue
        if not out:
            out = t
            continue
        prev = out[-1]
        if prev in _PUNCT_TAIL or t[0] in _PUNCT_HEAD:
            out += t
        else:
            out += "\n" + t
    return out.strip()


def parse_chat(blocks):
    items = [b for b in blocks if b["ct"] != "Edit" and (not is_ui_junk(b["t"]) or is_time_text(b["t"]))]
    if len(items) < 2:
        return {"method": "none", "pairs": [], "column": None}
    items = _dedupe_contained(items)
    cols = _columns(items)

    def evaluate(L, R):
        col = [b for b in items if L - 1 <= (b["l"] + b["r"]) / 2 <= R + 1]
        if len(col) < 4:
            return None
        W = R - L
        if W < 120:
            return None
        times = [b for b in col if is_time_text(b["t"])]
        bubbles = [b for b in col if b["ct"] == "Text" and len(b["t"]) >= 2 and not is_time_text(b["t"])
                   and b["l"] >= L + 0.22 * W and b["r"] >= R - 60 and b["w"] <= 0.85 * W and b["h"] <= 600]
        if not bubbles:
            return None
        # 气泡的右边缘应大体落在同一条竖线上（取中位数），去掉答案里偶然靠右的碎片
        rights = sorted(b["r"] for b in bubbles)
        mid = rights[len(rights) // 2]
        bubbles = [b for b in bubbles if abs(b["r"] - mid) <= 14]
        if not bubbles:
            return None

        def near_time(b):
            return any(b["b"] - 8 <= tt["tp"] <= b["b"] + 92 and tt["r"] >= b["r"] - 110 for tt in times)

        qualified = [b for b in bubbles if near_time(b)]
        if qualified:
            bubbles = qualified
        left_n = sum(1 for b in col if b["l"] <= L + 0.08 * W)
        if left_n < 1:
            return None
        # 同分时优先更宽的窗口（把被空白隔开的短答案与气泡并进同一列）
        return {"score": len(bubbles) * 5 + min(left_n, 30) + W / 100000.0, "col": col, "L": L, "R": R, "bubbles": bubbles}

    # 候选列 = 任意连续几个横栏的合并（有的窗口答案很短，和提问气泡之间会出现空白隔栏）
    best = None
    n = len(cols)
    for a in range(n):
        for b in range(a, n):
            L = min(x["l"] for x in items if cols[a][0] <= (x["l"] + x["r"]) / 2 <= cols[b][1]) if False else cols[a][0]
            R = cols[b][1]
            cand = evaluate(L, R)
            if cand and (best is None or cand["score"] > best["score"]):
                best = cand
    if best is None:
        return {"method": "none", "pairs": [], "column": None}

    col, bubbles = best["col"], sorted(best["bubbles"], key=lambda x: (x["tp"], x["l"]))
    clusters = []
    for b in bubbles:
        if clusters and b["tp"] - clusters[-1]["bot"] <= 20 and abs(b["l"] - clusters[-1]["l"]) <= 60:
            c = clusters[-1]
            c["blocks"].append(b)
            c["bot"] = max(c["bot"], b["b"])
            c["top"] = min(c["top"], b["tp"])
        else:
            clusters.append({"top": b["tp"], "bot": b["b"], "l": b["l"], "blocks": [b]})
    times = [b for b in col if is_time_text(b["t"])]
    pairs = []
    for k, c in enumerate(clusters):
        nxt = clusters[k + 1]["top"] if k + 1 < len(clusters) else 10 ** 12
        ids = {id(x) for x in c["blocks"]}
        a_blocks = [b for b in col if b["tp"] >= c["bot"] - 2 and b["tp"] < nxt - 2 and id(b) not in ids]
        q = clean_text(_join_blocks(c["blocks"]))
        a = _join_blocks(a_blocks)
        if q and a:
            item = {"question": q, "answer": a}
            tb = _time_near_cluster(c, times)
            if tb:
                item["time"] = tb          # 气泡附近的时间戳（v0.33.0：用于把生成文件的时间与这轮问答对上）
            pairs.append(item)
    return {"method": "chat", "pairs": pairs, "column": [best["L"], best["R"]]}


def _time_near_cluster(c, times):
    """气泡正下方（或紧邻右侧）的时间戳文本，如「14:12」「昨天 09:30」。"""
    cands = [tt for tt in times if c["top"] - 12 <= tt["tp"] <= c["bot"] + 92 and tt["r"] >= c["l"] - 80]
    if not cands:
        return ""
    cands.sort(key=lambda tt: abs(tt["tp"] - c["bot"]))
    return cands[0]["t"]


def parse_blocks(blocks):
    """总入口：先试显式标记，再用聊天版面。"""
    norm = _norm_blocks(blocks)
    if not norm:
        return {"method": "none", "pairs": [], "column": None}
    marked = parse_markers(norm)
    if marked:
        return {"method": "markers", "pairs": marked, "column": None}
    return parse_chat(norm)
