# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.25 任务看板服务（B02）：任务对象 + 状态流转 + 评论 / 清单 + 来源回链。

数据落盘：`<data>/任务/tasks.json`（独立 JSON 目录，随备份一起打包）。
任务状态：draft（草案）→ todo（待办）→ doing（进行中）→ review（待验收）→ done（完成）；
可阻塞（blocked 标记 + 原因），阻塞不改变状态列。看板四列 = todo / doing / review / done，
草案排进「待办」列顶部并带「草案」标，人确认后转 todo 入列（对应「草案 → 人改完确认 → 进工作台」）。
"""
import os
import re
import secrets
from datetime import date, datetime

from core import ApiError, now_iso, read_json, write_json_atomic

SCHEMA = "guixu.tasks@1.0.0"
REL_PATH = "任务/tasks.json"
STATUSES = ("draft", "todo", "doing", "review", "done")
STATUS_LABEL = {"draft": "草案", "todo": "待办", "doing": "进行中", "review": "待验收", "done": "完成"}
COLUMNS = ("todo", "doing", "review", "done")
OPEN_STATUSES = ("draft", "todo", "doing", "review")
PRIORITIES = ("low", "normal", "high")
PRIORITY_LABEL = {"low": "低", "normal": "普通", "high": "高"}
# 状态机：key → 允许进入的状态（含自身表示保持）；UI 的「下一步」按钮按 NEXT_STEP 显示
FLOW = {
    "draft": ["todo"],
    "todo": ["draft", "doing"],
    "doing": ["todo", "review"],
    "review": ["doing", "done"],
    "done": ["todo", "doing"],
}
NEXT_STEP = {
    "draft": ("todo", "确认入列"),
    "todo": ("doing", "开始做"),
    "doing": ("review", "提交验收"),
    "review": ("done", "验收通过"),
    "done": ("", "已完成"),
}
MAX_TITLE = 120
MAX_TEXT = 4000
MAX_CHECK = 30
MAX_COMMENTS = 200


def _path(core):
    return os.path.join(core.root, *REL_PATH.split("/"))


def _empty():
    return {"schema": SCHEMA, "seq": 0, "updated": "", "tasks": []}


def _load(core):
    data = read_json(_path(core), None)
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        return _empty()
    data.setdefault("seq", len(data["tasks"]))
    data.setdefault("schema", SCHEMA)
    return data


def _save(core, data):
    data["schema"] = SCHEMA
    data["updated"] = now_iso()
    os.makedirs(os.path.dirname(_path(core)), exist_ok=True)
    write_json_atomic(_path(core), data)


def _clip(s, n):
    s = "" if s is None else str(s)
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _check_due(v):
    """截止日期：空 / YYYY-MM-DD；其它 400。"""
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ApiError("bad_request", "截止日期必须是 YYYY-MM-DD 字符串", 400)
    s = v.strip()
    if not s:
        return ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        raise ApiError("bad_request", "截止日期格式应为 YYYY-MM-DD", 400)
    try:
        date.fromisoformat(s)
    except ValueError:
        raise ApiError("bad_request", "截止日期不是有效日期", 400) from None
    return s


def _norm_status(v, default="todo"):
    s = str(v or default).strip().lower()
    if s not in STATUSES:
        raise ApiError("bad_request", "任务状态只能是 " + " / ".join(STATUSES), 400)
    return s


def _norm_priority(v, default="normal"):
    s = str(v or default).strip().lower()
    if s not in PRIORITIES:
        raise ApiError("bad_request", "优先级只能是 low / normal / high", 400)
    return s


def _norm_source(src):
    if src is None:
        return None
    if not isinstance(src, dict):
        raise ApiError("bad_request", "source 必须是对象", 400)
    out = {}
    for k, n in (("item_id", 80), ("item_title", 160), ("section", 80), ("quote", 600), ("from", 40)):
        v = src.get(k)
        if v is not None and str(v).strip():
            out[k] = _clip(v, n)
    return out or None


def _norm_checklist(v):
    if v is None:
        return []
    if not isinstance(v, list):
        raise ApiError("bad_request", "checklist 必须是数组", 400)
    if len(v) > MAX_CHECK:
        raise ApiError("bad_request", f"checklist 最多 {MAX_CHECK} 条", 400)
    out = []
    for x in v:
        if isinstance(x, str):
            t, done = x.strip(), False
        elif isinstance(x, dict):
            t, done = str(x.get("text") or "").strip(), bool(x.get("done"))
        else:
            continue
        if t:
            out.append({"text": _clip(t, 200), "done": done})
    return out


def _new_id(core, data):
    data["seq"] = int(data.get("seq") or 0) + 1
    return "t_" + datetime.now().strftime("%Y%m%d") + "_" + str(data["seq"]) + "_" + secrets.token_hex(2)


def _find(core, data, task_id):
    t = next((x for x in data["tasks"] if x.get("id") == task_id), None)
    if not t:
        raise ApiError("task_not_found", "任务不存在", 404)
    return t


def _validate_title(v):
    title = ("" if v is None else str(v)).strip()
    if not title:
        raise ApiError("title_required", "任务标题必填", 400)
    if len(title) > MAX_TITLE:
        raise ApiError("bad_request", f"任务标题最多 {MAX_TITLE} 字", 400)
    return title


def counts_of(tasks):
    out = {s: 0 for s in STATUSES}
    blocked = 0
    overdue = 0
    today = date.today().isoformat()
    for t in tasks:
        st = t.get("status")
        if st in out:
            out[st] += 1
        if t.get("blocked") and st != "done":
            blocked += 1
        due = t.get("due") or ""
        if due and st != "done" and due < today:
            overdue += 1
    out["blocked"] = blocked
    out["overdue"] = overdue
    out["total"] = len(tasks)
    out["open"] = sum(out[s] for s in OPEN_STATUSES)
    return out


def _decorate(t):
    """给任务补上展示字段（状态 / 优先级中文、是否逾期、下一步）。"""
    t = dict(t)
    t["status_label"] = STATUS_LABEL.get(t.get("status"), t.get("status"))
    t["priority_label"] = PRIORITY_LABEL.get(t.get("priority"), "普通")
    due = t.get("due") or ""
    t["overdue"] = bool(due and t.get("status") != "done" and due < date.today().isoformat())
    nxt, nxt_label = NEXT_STEP.get(t.get("status"), ("", ""))
    t["next_status"] = nxt
    t["next_label"] = nxt_label
    t["allowed_next"] = list(FLOW.get(t.get("status"), []))
    return t


def list_tasks(core, status=None, item_id=None, q=""):
    data = _load(core)
    rows = data["tasks"]
    if status:
        st = str(status).strip().lower()
        if st == "open":
            rows = [t for t in rows if t.get("status") in OPEN_STATUSES]
        elif st in STATUSES:
            rows = [t for t in rows if t.get("status") == st]
        elif st == "blocked":
            rows = [t for t in rows if t.get("blocked") and t.get("status") != "done"]
        else:
            raise ApiError("bad_request", "status 只能是 open / blocked / " + " / ".join(STATUSES), 400)
    if item_id:
        rows = [t for t in rows if (t.get("source") or {}).get("item_id") == item_id]
    q = (q or "").strip().lower()
    if q:
        rows = [t for t in rows if q in (t.get("title") or "").lower() or q in (t.get("goal") or "").lower()
                or q in (t.get("deliverable") or "").lower()]
    rows = sorted(rows, key=lambda t: (STATUSES.index(t.get("status")) if t.get("status") in STATUSES else 9,
                                        t.get("due") or "9999", -(t.get("order") or 0), t.get("created") or ""))
    counts = counts_of(data["tasks"])
    return {"ok": True, "schema": SCHEMA, "tasks": [_decorate(t) for t in rows], "counts": counts,
            "columns": list(COLUMNS), "statuses": list(STATUSES), "status_labels": dict(STATUS_LABEL),
            "priorities": list(PRIORITIES), "priority_labels": dict(PRIORITY_LABEL), "flow": dict(NEXT_STEP)}


def get_task(core, task_id):
    data = _load(core)
    return {"ok": True, "task": _decorate(_find(core, data, task_id))}


def create_task(core, payload=None):
    b = payload if isinstance(payload, dict) else {}
    title = _validate_title(b.get("title"))
    status = _norm_status(b.get("status"), "todo")
    goal = _clip(b.get("goal"), MAX_TEXT)
    deliverable = _clip(b.get("deliverable"), MAX_TEXT)
    due = _check_due(b.get("due"))
    priority = _norm_priority(b.get("priority"))
    source = _norm_source(b.get("source"))
    checklist = _norm_checklist(b.get("checklist"))
    data = _load(core)
    ts = now_iso()
    task = {"id": _new_id(core, data), "title": title, "goal": goal, "deliverable": deliverable,
            "due": due, "status": status, "blocked": bool(b.get("blocked")), "blocked_reason": _clip(b.get("blocked_reason"), 300),
            "priority": priority, "source": source, "checklist": checklist, "comments": [],
            "created": ts, "updated": ts, "completed_at": ts if status == "done" else "",
            "order": int(data.get("seq") or 0), "status_history": [{"from": "", "to": status, "at": ts, "note": "创建"}]}
    data["tasks"].append(task)
    _save(core, data)
    core.log("task_create", f"新建任务「{title}」（{STATUS_LABEL[status]}）",
             {"task_id": task["id"], "status": status, "source_item": (source or {}).get("item_id")})
    return {"ok": True, "task": _decorate(task)}


def _apply_status(core, task, to_status, note=""):
    frm = task.get("status")
    if to_status == frm:
        return False
    if to_status not in (FLOW.get(frm) or []):
        raise ApiError("bad_transition", f"任务不能从「{STATUS_LABEL.get(frm, frm)}」直接改为「{STATUS_LABEL.get(to_status, to_status)}」", 409)
    ts = now_iso()
    task["status"] = to_status
    task["updated"] = ts
    if to_status == "done":
        task["completed_at"] = ts
        task["blocked"] = False
        task["blocked_reason"] = ""
    elif to_status != "done":
        task["completed_at"] = ""
    task.setdefault("status_history", []).append({"from": frm, "to": to_status, "at": ts, "note": _clip(note, 200)})
    return True


def update_task(core, task_id, patch=None):
    b = patch if isinstance(patch, dict) else {}
    data = _load(core)
    task = _find(core, data, task_id)
    changed = []
    if "title" in b:
        task["title"] = _validate_title(b.get("title")); changed.append("title")
    for k in ("goal", "deliverable", "blocked_reason"):
        if k in b:
            task[k] = _clip(b.get(k), MAX_TEXT if k != "blocked_reason" else 300); changed.append(k)
    if "due" in b:
        task["due"] = _check_due(b.get("due")); changed.append("due")
    if "priority" in b:
        task["priority"] = _norm_priority(b.get("priority")); changed.append("priority")
    if "checklist" in b:
        task["checklist"] = _norm_checklist(b.get("checklist")); changed.append("checklist")
    if "source" in b:
        task["source"] = _norm_source(b.get("source")); changed.append("source")
    if "blocked" in b:
        task["blocked"] = bool(b.get("blocked"))
        if not task["blocked"]:
            task["blocked_reason"] = ""
        changed.append("blocked")
    if "status" in b and b.get("status") is not None:
        to_status = _norm_status(b.get("status"))
        if _apply_status(core, task, to_status, str(b.get("note") or "")):
            changed.append("status")
            core.log("task_move", f"任务「{task['title']}」移到「{STATUS_LABEL[to_status]}」",
                     {"task_id": task_id, "from": (task.get("status_history") or [{}])[-1].get("from"), "to": to_status})
    if changed:
        task["updated"] = now_iso()
        _save(core, data)
        core.log("task_update", f"编辑任务「{task['title']}」", {"task_id": task_id, "fields": changed})
    return {"ok": True, "task": _decorate(task)}


def move_task(core, task_id, status, note=""):
    to_status = _norm_status(status)
    data = _load(core)
    task = _find(core, data, task_id)
    if not _apply_status(core, task, to_status, note):
        return {"ok": True, "task": _decorate(task), "unchanged": True}
    _save(core, data)
    core.log("task_move", f"任务「{task['title']}」移到「{STATUS_LABEL[to_status]}」",
             {"task_id": task_id, "to": to_status})
    return {"ok": True, "task": _decorate(task)}


def set_blocked(core, task_id, blocked, reason=""):
    data = _load(core)
    task = _find(core, data, task_id)
    if task.get("status") == "done" and blocked:
        raise ApiError("bad_transition", "已完成的任务不能再标阻塞", 409)
    task["blocked"] = bool(blocked)
    task["blocked_reason"] = _clip(reason, 300) if blocked else ""
    task["updated"] = now_iso()
    _save(core, data)
    core.log("task_block", ("任务「%s」标为阻塞" if blocked else "任务「%s」解除阻塞") % task["title"],
             {"task_id": task_id, "blocked": bool(blocked)})
    return {"ok": True, "task": _decorate(task)}


def add_comment(core, task_id, text, by="owner"):
    t = ("" if text is None else str(text)).strip()
    if not t:
        raise ApiError("bad_request", "评论内容不能为空", 400)
    if len(t) > 2000:
        raise ApiError("bad_request", "评论内容最多 2000 字", 400)
    data = _load(core)
    task = _find(core, data, task_id)
    task.setdefault("comments", [])
    if len(task["comments"]) >= MAX_COMMENTS:
        raise ApiError("bad_request", "评论数量已达上限", 400)
    c = {"id": "c_" + secrets.token_hex(4), "at": now_iso(), "by": _clip(by, 40) or "owner", "text": _clip(t, 2000)}
    task["comments"].append(c)
    task["updated"] = now_iso()
    _save(core, data)
    core.log("task_comment", f"任务「{task['title']}」新增评论", {"task_id": task_id, "comment_id": c["id"]})
    return {"ok": True, "task": _decorate(task), "comment": c}


def toggle_checklist(core, task_id, index):
    try:
        idx = int(index)
    except (TypeError, ValueError):
        raise ApiError("bad_request", "index 必须是整数", 400) from None
    data = _load(core)
    task = _find(core, data, task_id)
    items = task.get("checklist") or []
    if idx < 0 or idx >= len(items):
        raise ApiError("bad_request", "清单序号越界", 400)
    items[idx]["done"] = not bool(items[idx].get("done"))
    task["updated"] = now_iso()
    _save(core, data)
    return {"ok": True, "task": _decorate(task)}


def delete_task(core, task_id):
    data = _load(core)
    task = _find(core, data, task_id)
    data["tasks"] = [x for x in data["tasks"] if x.get("id") != task_id]
    _save(core, data)
    core.log("task_delete", f"删除任务「{task['title']}」", {"task_id": task_id, "status": task.get("status")})
    return {"ok": True, "deleted": task_id}


def badge_counts(core):
    """导航角标：未完成任务数（不含已完成）。"""
    try:
        c = counts_of(_load(core)["tasks"])
    except Exception:
        c = {"open": 0, "blocked": 0, "overdue": 0, "total": 0}
    return c
