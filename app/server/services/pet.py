# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""卷灵桌面管家联动桥（v0.28）：给桌面宠物提供「归墟正在做什么 / 刚发生了什么」。

设计目标：**零侵入业务模块**——
- 中间件记录正在进行的 API 动作 → ``busy``（think / read / work），桌面管家实时切换 托腮 / 翻书 / 书写；
- 后台线程增量读 ``软件日志.jsonl``，把关键动作翻译成管家事件（done / alert / error / info），不重放旧日志；
- 直接只读查询 ``活知识/mind.sqlite`` 与故障仓库拿到待办计数（待我定夺候选 / 失据原子 / 未解决故障）；
- 所有状态只在内存（事件环形缓冲 200 条）；桌面管家带 ``since`` 游标增量拉取，重启服务后自动归零。

不写库、不写业务日志、不联网。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

try:  # 与 routers 同进程导入；测试环境同样可用
    import config as C
except Exception:  # noqa: BLE001
    C = None

CST = timezone(timedelta(hours=8))
MAX_EVENTS = 200
LOG_POLL_SEC = 0.6
COUNT_REFRESH_SEC = 2.5


def _now_iso():
    return datetime.now(CST).isoformat(timespec="seconds")


def _now_ms():
    return int(time.time() * 1000)


def _quoted(summary):
    m = re.search(r"「([^」]{1,48})」", summary or "")
    return m.group(1).strip() if m else ""


def _mk(type_, state, title, say, action="", log_summary=""):
    return {"type": type_, "state": state, "title": title, "say": say,
            "action": action, "log_summary": log_summary[:200] if log_summary else ""}


# ------------------------------------------------------------------ 忙碌分类
def classify_busy(method, path):
    """把一次 API 写请求翻成「卷灵此刻的姿态」；只读请求与联动接口自身不算。"""
    m = (method or "").upper()
    if m in ("GET", "HEAD", "OPTIONS"):
        return None
    p = path or ""
    if not p.startswith("/api/v1/"):
        return None
    sub = p[len("/api/v1/"):]
    if sub.startswith("pet") or sub.startswith("health"):
        return None
    if sub == "ask" or sub.startswith("ask/"):
        return ("think", "托腮想答案中…")
    if sub.startswith("reader"):
        return ("read", "研读书稿中…")
    if sub.startswith("mind/scan"):
        return ("read", "翻书检索中…")
    if sub.startswith("mind/"):
        return ("work", "整理知识中…")
    if sub.startswith(("capture", "sniffer", "plugin", "ocr", "search", "web")):
        return ("read", "翻书查阅中…")
    if sub.startswith(("items", "categories", "trash", "office", "presentation", "kbpack", "backup")):
        return ("work", "写入知识库中…")
    if sub.startswith(("ai", "xiao", "summary", "compliance")):
        return ("think", "托腮推算中…")
    if sub.startswith(("tasks", "jobs", "skills", "scheduler")):
        return ("work", "打理事务中…")
    return ("work", "处理事务中…")


# ------------------------------------------------------------------ 日志 → 事件
def map_log_entry(entry, counts):
    """业务审计日志 → 卷灵事件列表（纯函数，便于单测）。

    ``type``：done（做到了一件事）/ alert（要人定夺）/ error（没走通）/ info（轻提示）
    ``state``：给桌面管家选动效的语义态（done / doneParty / alert / error / greet / None）
    """
    action = str(entry.get("action") or "")
    summary = str(entry.get("summary") or "").strip()
    detail = entry.get("detail") if isinstance(entry.get("detail"), dict) else {}
    name = _quoted(summary)
    c = counts or {}
    out = []

    def add(type_, state, title, say):
        out.append(_mk(type_, state, title, say, action=action, log_summary=summary))

    if action == "ask_query":
        if "未检索到" in summary:
            add("info", None, "问归墟", "资料里没翻到相关内容，换个说法再问问。")
        else:
            m = re.search(r"引用\s*(\d+)\s*条", summary)
            used = int(m.group(1)) if m else 0
            add("done", "done", "问归墟 · 答好了",
                ("答好了，引用了 %d 条知识" % used) if used else "答好了，这次没敢乱引原文")
    elif action == "ask_append":
        add("done", "done", "回答已追加", "答案已经追加到「%s」正文里了" % (name or "条目"))
    elif action == "mind_scan":
        pending = int(c.get("pending_candidates") or 0)
        if pending > 0:
            add("alert", "alert", "活知识 · 等你定夺", "扫描完了，有 %d 条候选等你定夺" % pending)
        else:
            add("done", "done", "活知识 · 扫描完成", "翻过一遍了，没有新的待你定夺")
    elif action == "mind_decision":
        add("done", "done", "决定已记账", "你的决定已经记进账本")
    elif action == "mind_batch_accept":
        add("done", "doneParty", "批量通过", "选中的候选都通过了，决定已记账")
    elif action == "mind_batch_dismiss":
        add("done", "done", "批量忽略", "选中的建议都忽略了，原文没动")
    elif action == "mind_batch_delete":
        add("done", "done", "已删除待复核", "那几条建议删掉了，知识原文没动")
    elif action == "mind_steward":
        add("done", "done", "管家代管完成", "我替你看过一遍了，结果记在决定历史里")
    elif action == "item_create":
        add("done", "done", "新条目入库", ("「%s」已经存进知识库" % name[:24]) if name else "新条目已经存进知识库")
    elif action == "item_edit":
        add("info", None, "已保存修改", ("「%s」已保存" % name[:24]) if name else "修改已保存")
    elif action == "item_delete":
        add("info", None, "移入回收站", ("「%s」进了回收站" % name[:24]) if name else "条目移进了回收站")
    elif action in ("import_commit", "plugin_capture", "note_capture_done"):
        add("done", "done", "已采集入库", "新采的内容存进知识库了")
    elif action == "reader_upload":
        add("info", None, "阅读室", "书稿收到了，可以开始读了")
    elif action == "reader_draft":
        add("done", "done", "读后草稿写好了", "这本书的读后草稿写好了，等你过目")
    elif action == "reader_confirm":
        add("done", "done", "读后笔记已入库", "读后笔记确认入库啦")
    elif action == "reader_failed":
        add("error", "error", "阅读室 · 没读通", "这次没读通，去阅读室看看卡在哪一步")
    elif action == "summary_generate":
        add("done", "done", "总结页好了", "总结页生成好了，记得看看合不合意")
    elif action == "summary_confirm":
        add("done", "done", "总结已确认", "总结页确认好了")
    elif action == "ai_response":
        add("done", "done", "AI 分析完成", "智能分析跑完了")
    elif action == "cron_run":
        status = str(detail.get("status") or "")
        job = name or "定时任务"
        job_id = str(detail.get("job_id") or "")
        if status and status != "ok":
            add("error", "error", "定时任务没跑通", "「%s」没跑成，去运行记录里瞧瞧" % job[:14])
        elif not job_id.startswith("backup"):
            add("done", "done", "定时任务完成", "「%s」跑完了" % job[:14])
    elif action == "backup_run":
        add("done", "done", "本地备份完成", "备份做完了")
    elif action == "sniff_failed":
        add("error", "error", "网页没嗅探成功", "这个页面嗅不动，可能得手动采一下")
    elif action == "asset_fault":
        add("error", "error", "素材没处理成功", "有份素材没处理成，已记进故障记录")
    elif action == "egress_blocked":
        add("error", "error", "出站被拦下", "当前是敏感库，这一步不能出网，已经拦住了")
    elif action == "fault_resolved":
        add("done", "done", "故障已登记", "故障解决方法登记好了")
    elif action == "skill_trial":
        add("done", "done", "技能试跑通过", "技能试跑通过啦")
    elif action == "library_switch":
        add("info", None, "切换知识库", ("换到「%s」了" % name[:16]) if name else "知识库切换好了")
    elif action == "summary_remove":
        add("info", None, "总结页已移除", "总结页拿掉了")
    return out


# ------------------------------------------------------------------ 桥接器
class PetBridge:
    """内存态联动桥：``app.state.pet``。"""

    def __init__(self, core, app=None):
        self.core = core
        self.app = app
        self._lock = threading.RLock()
        self._seq = 0
        self._events = deque(maxlen=MAX_EVENTS)
        self._active = {}
        self._tok = 0
        self._counts = {"pending_candidates": 0, "orphan_atoms": 0, "unresolved_faults": 0}
        self._counts_at = ""
        self._library = None
        self._t0 = time.time()
        self._started_at = _now_iso()
        self._log_path = getattr(core, "log_path", "") or os.path.join(str(getattr(core, "root", "")), "日志", "软件日志.jsonl")
        self._log_offset = 0
        self._log_partial = b""
        self._last_checkup = 0.0
        self._stop = threading.Event()
        self._watcher = None
        self._init_log_tail()
        try:
            self._collect_counts()
        except Exception:  # noqa: BLE001
            pass

    # ---------- 日志游标 ----------
    def _init_log_tail(self):
        try:
            self._log_offset = os.path.getsize(self._log_path) if os.path.isfile(self._log_path) else 0
        except OSError:
            self._log_offset = 0

    # ---------- 忙碌 ----------
    def begin(self, kind, label, path):
        with self._lock:
            self._tok += 1
            tok = self._tok
            self._active[tok] = {"kind": kind, "label": label, "path": path,
                                 "since_ms": _now_ms(), "since": _now_iso()}
            return tok

    def end(self, token, status_code=200):
        with self._lock:
            info = self._active.pop(token, None)
        if info and int(status_code or 200) >= 500:
            self._push({"type": "error", "state": "error", "title": "刚才那一步没走通",
                        "say": "服务报了个错，要不要去故障记录看看？",
                        "at": _now_iso(), "ts": _now_ms(), "action": "http_%s" % status_code})

    # ---------- 计数 ----------
    def _collect_counts(self):
        """只读刷新待办计数（线程安全：不拿 core.lock，直接读文件 / 只读查询）。"""
        out = dict(self._counts)
        # 活知识：直接查 mind.sqlite（WAL 支持并发读）
        db = os.path.join(str(getattr(self.core, "root", "")), "活知识", "mind.sqlite")
        if os.path.isfile(db):
            try:
                conn = sqlite3.connect(db, timeout=1.0)
                try:
                    out["pending_candidates"] = int(conn.execute(
                        "SELECT COUNT(*) FROM candidates WHERE status='pending'").fetchone()[0])
                    out["orphan_atoms"] = int(conn.execute(
                        "SELECT COUNT(*) FROM atoms WHERE status='orphaned'").fetchone()[0])
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001
                pass
        # 故障仓库
        try:
            fs = getattr(self.app.state, "fault_store", None) if self.app is not None else None
            if fs is not None:
                out["unresolved_faults"] = int(fs.stats().get("unresolved") or 0)
        except Exception:  # noqa: BLE001
            pass
        # 当前知识库
        try:
            cid = self.core.current_library()
            libs = self.core.libraries() if hasattr(self.core, "libraries") else []
            lib = next((x for x in libs if x.get("library_id") == cid), None)
            if lib:
                self._library = {"id": cid, "name": lib.get("name") or "", "mode": lib.get("mode") or "standard"}
        except Exception:  # noqa: BLE001
            pass
        with self._lock:
            self._counts = out
            self._counts_at = _now_iso()
        return out

    # ---------- 事件 ----------
    def _push(self, ev):
        with self._lock:
            self._seq += 1
            ev = dict(ev)
            ev["seq"] = self._seq
            self._events.append(ev)
            return ev

    def scan_log_once(self):
        """增量读日志并翻成事件；返回本次新增事件数。测试可直接调用。"""
        path = self._log_path
        if not path or not os.path.isfile(path):
            return 0
        size = os.path.getsize(path)
        if size < self._log_offset:
            self._log_offset, self._log_partial = 0, b""
        if size == self._log_offset:
            return 0
        with open(path, "rb") as f:
            f.seek(self._log_offset)
            chunk = f.read()
        self._log_offset += len(chunk)
        data = self._log_partial + chunk
        lines = data.split(b"\n")
        self._log_partial = lines.pop()
        added = 0
        for raw in lines:
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw.decode("utf-8", errors="replace"))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(entry, dict):
                continue
            action = str(entry.get("action") or "")
            if action in ("mind_scan", "mind_decision", "mind_batch_accept", "mind_batch_dismiss",
                          "mind_batch_delete", "mind_steward"):
                self._collect_counts()
                self._last_checkup = time.time()
            with self._lock:
                counts = dict(self._counts)
            for ev in map_log_entry(entry, counts):
                ev["at"] = entry.get("at") or _now_iso()
                ev["ts"] = _now_ms()
                ev["log_seq"] = entry.get("seq")
                self._push(ev)
                added += 1
        return added

    def _watcher_loop(self):
        while not self._stop.is_set():
            try:
                self.scan_log_once()
                now = time.time()
                if now - self._last_checkup >= COUNT_REFRESH_SEC:
                    self._collect_counts()
                    self._last_checkup = now
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(LOG_POLL_SEC)

    def start(self):
        if self._watcher is not None and self._watcher.is_alive():
            return
        self._stop.clear()
        self._watcher = threading.Thread(target=self._watcher_loop, name="pet-bridge", daemon=True)
        self._watcher.start()

    def close(self):
        self._stop.set()
        w = self._watcher
        if w is not None and w.is_alive():
            w.join(timeout=1.5)

    # ---------- 快照 ----------
    def snapshot(self, since=0, hello=False):
        """``hello=True``：客户端首次连接，只对齐游标不返回历史事件；
        其余情况返回 ``seq > since`` 的事件（``since`` 大于服务端 ``seq`` 说明服务重启过，自然返回空）。"""
        now_ms = _now_ms()
        with self._lock:
            seq = self._seq
            events = list(self._events)
            active = list(self._active.items())
            busy = None
            if active:
                # 取最后登记（最新）的那个动作；同一毫秒内多次调用也不会选错
                cur = dict(active[-1][1])
                busy = {"kind": cur["kind"], "label": cur["label"], "path": cur["path"],
                        "since": cur["since"], "busy_ms": max(0, now_ms - cur["since_ms"])}
            counts = dict(self._counts)
            counts_at = self._counts_at
            lib = dict(self._library) if self._library else None
        try:
            since = int(since or 0)
        except (TypeError, ValueError):
            since = 0
        if hello or since > seq:
            evs = []          # 首连对齐游标 / 服务重启：不重放历史事件
        else:
            evs = [dict(e) for e in events if e.get("seq", 0) > since]
        version = getattr(C, "APP_VERSION", "") if C is not None else ""
        return {
            "ok": True,
            "name": "卷灵",
            "at": _now_iso(),
            "now_ms": now_ms,
            "seq": seq,
            "server": {"version": version, "started_at": self._started_at,
                       "uptime_s": int(time.time() - self._t0), "library": lib},
            "busy": busy,
            "alerts": {"pending_candidates": int(counts.get("pending_candidates") or 0),
                       "orphan_atoms": int(counts.get("orphan_atoms") or 0),
                       "unresolved_faults": int(counts.get("unresolved_faults") or 0),
                       "updated_at": counts_at},
            "events": evs,
        }

    # ---------- 装配 ----------
    def install(self, app):
        self.app = app
        bridge = self

        async def _pet_activity_mw(request, call_next):
            info = classify_busy(request.method, request.url.path)
            token = bridge.begin(info[0], info[1], request.url.path) if info else None
            try:
                response = await call_next(request)
            except Exception:
                if token is not None:
                    bridge.end(token, 500)
                raise
            if token is not None:
                bridge.end(token, response.status_code)
            return response

        app.middleware("http")(_pet_activity_mw)
        # FastAPI 新版已移除 add_event_handler；直接挂到 router.on_shutdown 列表，并加 atexit 兜底
        try:
            handlers = getattr(getattr(app, "router", None), "on_shutdown", None)
            if isinstance(handlers, list) and self.close not in handlers:
                handlers.append(self.close)
        except Exception:  # noqa: BLE001
            pass
        try:
            import atexit
            atexit.register(self.close)
        except Exception:  # noqa: BLE001
            pass
        self.start()
        return self
