# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.26 定时巡检服务（B03）：内置调度线程 + 4 个预设任务 + 错过补跑一次 + 运行记录。

数据落盘：`<data>/巡检/jobs.json`（任务表 + 下次运行时间 + 最近一次结果）、`<data>/巡检/runs.jsonl`（运行流水，最多保留约 400 条）。
调度：跟随服务启动的单进程后台线程（main.py 里 attach_scheduler），每 20 秒 tick 一次；同一时刻只允许一个 tick / 一次任务执行。
只跑白名单动作：backup_and_verify / verify_latest / checkup / summary_batch。
错过补跑：服务未启动或电脑休眠导致 next_run_at 已过期，下次 tick 只补跑一次，随后按现在时间重算下一次。
"""
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta

from core import ApiError, now_iso, read_json, write_json_atomic
from services.time_utils import local_now as _now, parse_iso_local as _parse_iso

SCHEMA = "guixu.cron@1.0.0"
JOBS_REL = "巡检/jobs.json"
RUNS_REL = "巡检/runs.jsonl"
ACTION_LABEL = {
    "backup_and_verify": "备份并校验",
    "verify_latest": "复验最新备份",
    "checkup": "知识体检",
    "summary_batch": "批量总结队列",
}
ACTIONS = tuple(ACTION_LABEL)
PRESETS = [
    {"id": "backup_daily", "name": "每日备份并校验", "action": "backup_and_verify", "preset": True, "enabled": True,
     "desc": "每天 03:30 把数据目录备份成一个新版本，并立即做三级校验（回读 / 清单指纹 / 校验清单）。",
     "schedule": {"kind": "daily", "time": "03:30"}, "params": {}},
    {"id": "checkup_weekly", "name": "每周知识体检", "action": "checkup", "preset": True, "enabled": True,
     "desc": "每周一 09:00 扫描全部条目：缺总结、空标签、空正文、失效的本地图片引用、仍为外链的图片。只报告，不改动条目。",
     "schedule": {"kind": "weekly", "weekday": 0, "time": "09:00"}, "params": {}},
    {"id": "backup_verify_weekly", "name": "每周备份有效性复验", "action": "verify_latest", "preset": True, "enabled": True,
     "desc": "每周日 04:00 重新校验最新备份版本是否完整可用（防止备份盘 / 磁盘静默损坏）。",
     "schedule": {"kind": "weekly", "weekday": 6, "time": "04:00"}, "params": {}},
    {"id": "summary_batch_weekly", "name": "批量总结队列", "action": "summary_batch", "preset": True, "enabled": True,
     "desc": "每周六 10:00 给还没有总结的条目补生成「提炼要点」总结（每次最多 5 条，本地规则引擎、不联网）。",
     "schedule": {"kind": "weekly", "weekday": 5, "time": "10:00"}, "params": {"limit": 5}},
]
_TICK_LOCK = threading.Lock()
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ---------------- 时间工具 ----------------

def _iso(dt):
    return dt.isoformat(timespec="seconds")


def validate_schedule(sch):
    if not isinstance(sch, dict):
        raise ApiError("bad_schedule", "schedule 必须是对象，如 {\"kind\":\"daily\",\"time\":\"03:30\"}", 400)
    kind = str(sch.get("kind") or "").strip().lower()
    tm = str(sch.get("time") or "").strip()
    if kind not in ("daily", "weekly"):
        raise ApiError("bad_schedule", "schedule.kind 只能是 daily（每天）或 weekly（每周）", 400)
    if not _TIME_RE.match(tm):
        raise ApiError("bad_schedule", "schedule.time 必须是 HH:MM（24 小时制），如 03:30", 400)
    out = {"kind": kind, "time": tm}
    if kind == "weekly":
        wd = sch.get("weekday")
        if isinstance(wd, bool) or not isinstance(wd, int) or not (0 <= wd <= 6):
            raise ApiError("bad_schedule", "schedule.weekday 必须是 0–6 的整数（0 = 周一，6 = 周日）", 400)
        out["weekday"] = wd
    return out


def compute_next(schedule, now=None):
    """按日程算下一次运行时间（严格晚于 now）。weekday：0 = 周一 … 6 = 周日。"""
    now = _now(now)
    sch = validate_schedule(schedule)
    hh, mm = [int(x) for x in sch["time"].split(":")]
    cand = now.replace(hour=hh, minute=mm, second=0)
    if sch["kind"] == "daily":
        if cand <= now:
            cand = cand + timedelta(days=1)
        return cand
    delta = (sch["weekday"] - now.weekday()) % 7
    cand = cand + timedelta(days=delta)
    if cand <= now:
        cand = cand + timedelta(days=7)
    return cand


# ---------------- 存储 ----------------

def _jobs_path(core):
    return os.path.join(core.root, *JOBS_REL.split("/"))


def _runs_path(core):
    return os.path.join(core.root, *RUNS_REL.split("/"))


def ensure_jobs(core):
    """读取任务表；首次运行写入 4 个预设并算好下一次运行时间；旧表缺预设时自动补齐（不覆盖用户改过的）。"""
    now = _now()
    data = read_json(_jobs_path(core), None)
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        data = {"schema": SCHEMA, "jobs": []}
    by_id = {j.get("id"): j for j in data["jobs"] if isinstance(j, dict) and j.get("id")}
    changed = False
    for p in PRESETS:
        if p["id"] not in by_id:
            job = {**p, "schedule": dict(p["schedule"]), "params": dict(p.get("params") or {}),
                   "created_at": _iso(now), "last_run_at": "", "next_run_at": _iso(compute_next(p["schedule"], now)),
                   "last_run": None}
            data["jobs"].append(job)
            by_id[p["id"]] = job
            changed = True
        else:
            # 预设任务的名称 / 说明随版本更新（如功能改名），日程 / 启停 / 参数仍保留用户的修改
            cur_job = by_id[p["id"]]
            for k in ("name", "desc", "action", "preset"):
                if cur_job.get(k) != p[k]:
                    cur_job[k] = p[k]
                    changed = True
    for j in data["jobs"]:
        if not j.get("next_run_at") and j.get("schedule"):
            try:
                j["next_run_at"] = _iso(compute_next(j["schedule"], now))
                changed = True
            except ApiError:
                pass
    data["schema"] = SCHEMA
    if changed or not os.path.isfile(_jobs_path(core)):
        _save_jobs(core, data)
    return data


def _save_jobs(core, data):
    data["schema"] = SCHEMA
    data["updated_at"] = now_iso()
    os.makedirs(os.path.dirname(_jobs_path(core)), exist_ok=True)
    write_json_atomic(_jobs_path(core), data)


def _append_run(core, run):
    p = _runs_path(core)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lines = []
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                lines = [x for x in f.read().splitlines() if x.strip()]
        except OSError:
            lines = []
    lines.append(json.dumps(run, ensure_ascii=False))
    if len(lines) > 400:
        lines = lines[-300:]
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def read_runs(core, limit=50, job_id=None):
    p = _runs_path(core)
    if not os.path.isfile(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
    except OSError:
        return []
    out = []
    for ln in reversed(lines):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if job_id and r.get("job_id") != job_id:
            continue
        out.append(r)
        if len(out) >= max(1, min(int(limit or 50), 400)):
            break
    return out


# ---------------- 动作（白名单） ----------------

def _act_backup_and_verify(core, job):
    from services import backup as bk
    b = bk.run_backup(core, {"reason": "cron:" + job["id"]})
    ver = b.get("backup_version")
    v = bk.verify_backup(core, {"version": ver})
    ok = bool(v.get("ok"))
    res = {"backup_version": ver, "file_count": (b.get("backup") or {}).get("file_count"),
           "total_bytes": (b.get("backup") or {}).get("total_bytes"),
           "verify_ok": ok, "files_checked": v.get("files_checked"), "files_bad": len(v.get("files_bad") or []),
           "missing": len(v.get("missing") or [])}
    msg = "备份 %s 完成并%s（%s 个文件）" % (ver, "校验通过" if ok else "校验未通过", res["files_checked"])
    return ok, msg, res


def _act_verify_latest(core, job):
    from services import backup as bk
    v = bk.verify_backup(core, {})
    ok = bool(v.get("ok"))
    res = {"backup_version": v.get("backup_version"), "verify_ok": ok, "files_checked": v.get("files_checked"),
           "files_bad": len(v.get("files_bad") or []), "missing": len(v.get("missing") or [])}
    msg = "备份 %s %s（%s 个文件）" % (v.get("backup_version"), "复验通过" if ok else "复验未通过", v.get("files_checked"))
    return ok, msg, res


def _act_checkup(core, job):
    """知识体检：只扫描报告，不改任何条目。"""
    from urllib.parse import unquote
    rows = core.db.execute("SELECT id, library_id, title, tags, category, body, path FROM docs").fetchall()
    items = len(rows)
    no_summary, empty_body, no_tags, broken, external = [], [], [], [], []
    for iid, _lib_id, title, tags, _category, body, path in rows:
        folder = os.path.join(core.root, *str(path or "").split("/")) if path else ""
        if folder and not os.path.isfile(os.path.join(folder, "总结.md")):
            no_summary.append({"item_id": iid, "title": title})
        body = body or ""
        if len(body.strip()) < 20:
            empty_body.append({"item_id": iid, "title": title})
        try:
            tg = json.loads(tags) if isinstance(tags, str) and tags else (tags or [])
        except ValueError:
            tg = []
        if not tg:
            no_tags.append({"item_id": iid, "title": title})
        for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)", body):
            ref = m.group(1).strip("<>")
            if re.match(r"^https?://", ref, re.I):
                external.append({"item_id": iid, "title": title, "ref": ref[:160]})
            elif not re.match(r"^(data:|mailto:)", ref, re.I) and folder:
                local = os.path.join(folder, *unquote(ref).split("/"))
                if not os.path.isfile(local):
                    broken.append({"item_id": iid, "title": title, "ref": ref[:160]})
    rep = {"checked_at": now_iso(), "items": items, "no_summary": len(no_summary), "empty_body": len(empty_body),
           "no_tags": len(no_tags), "broken_images": len(broken), "external_images": len(external),
           "samples": {"no_summary": no_summary[:10], "broken_images": broken[:10], "external_images": external[:10]}}
    issues = rep["no_summary"] + rep["empty_body"] + rep["no_tags"] + rep["broken_images"] + rep["external_images"]
    msg = "体检 %d 条：缺总结 %d、空正文 %d、无标签 %d、失效本地图 %d、未本地化外链图 %d" % (
        items, rep["no_summary"], rep["empty_body"], rep["no_tags"], rep["broken_images"], rep["external_images"])
    res = dict(rep)
    res["issues"] = issues
    # 体检只报告，永远算「运行成功」（有问题是正常现象）
    return True, msg, res


def _act_summary_batch(core, job):
    from services import presentation as pres, item_ops
    try:
        limit = int((job.get("params") or {}).get("limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, 20))
    rows = core.db.execute("SELECT id, path, title FROM docs ORDER BY updated ASC").fetchall()
    done, skipped = [], []
    for iid, path, title in rows:
        folder = os.path.join(core.root, *str(path or "").split("/"))
        if os.path.isfile(os.path.join(folder, "总结.md")):
            continue
        if len(done) >= limit:
            break
        try:
            item_ops.ensure_unlocked(core, iid, "生成总结")
            pres.summary_action(core, iid, "generate", {})
            done.append({"item_id": iid, "title": title})
        except Exception as e:  # noqa: BLE001
            skipped.append({"item_id": iid, "title": title, "reason": getattr(e, "message", None) or str(e)[:120]})
    msg = "批量总结：补生成 %d 条（上限 %d）%s" % (len(done), limit, ("，跳过 %d 条" % len(skipped)) if skipped else "")
    return True, msg, {"done": done, "skipped": skipped, "limit": limit}


_ACTIONS = {
    "backup_and_verify": _act_backup_and_verify,
    "verify_latest": _act_verify_latest,
    "checkup": _act_checkup,
    "summary_batch": _act_summary_batch,
}


# ---------------- 执行与调度 ----------------

def run_job(core, job_id, trigger="manual", now=None, catchup=False):
    """立即执行一个任务并落盘运行记录；更新 last_run_at 与 next_run_at。调用方须持 core.lock。"""
    data = ensure_jobs(core)
    job = next((j for j in data["jobs"] if j.get("id") == job_id), None)
    if not job:
        raise ApiError("cron_job_not_found", "定时任务不存在", 404)
    # 「立即运行」也不能绕过日程完整性校验，否则坏配置仍可触发备份等实际动作。
    validate_schedule(job.get("schedule"))
    action = job.get("action")
    fn = _ACTIONS.get(action)
    if not fn:
        raise ApiError("bad_cron_action", "定时任务动作不在白名单内：" + str(action), 400)
    t0 = time.time()
    started = now_iso()
    try:
        ok, msg, res = fn(core, job)
    except ApiError as e:
        ok, msg, res = False, e.message, {"code": e.code}
    except Exception as e:  # noqa: BLE001
        ok, msg, res = False, "执行出错：" + str(e)[:200], {}
    finished_dt = _now(now)
    elapsed = int(round((time.time() - t0) * 1000))
    run = {"id": "run_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(2),
           "job_id": job_id, "job_name": job.get("name") or job_id, "action": action, "trigger": trigger,
           "status": "ok" if ok else "failed", "started_at": started, "finished_at": _iso(finished_dt),
           "elapsed_ms": elapsed, "summary": msg, "result": res, "error": "" if ok else msg, "catchup": bool(catchup)}
    _append_run(core, run)
    job["last_run_at"] = run["finished_at"]
    job["last_run"] = {"run_id": run["id"], "status": run["status"], "summary": msg, "at": run["finished_at"],
                       "trigger": trigger, "catchup": bool(catchup)}
    try:
        job["next_run_at"] = _iso(compute_next(job["schedule"], finished_dt))
    except ApiError:
        pass
    _save_jobs(core, data)
    core.log("cron_run", "定时任务「%s」%s：%s" % (job.get("name"), "成功" if ok else "失败", msg),
             {"job_id": job_id, "run_id": run["id"], "trigger": trigger, "status": run["status"], "catchup": bool(catchup)})
    return {"ok": ok, "run": run, "job": _job_view(job)}


def tick(core, now=None, force_due=False, job_ids=None):
    """检查并执行到期任务；服务停机期间错过的只在这次补跑一次，随后按现在时间重算下一次。"""
    if not _TICK_LOCK.acquire(blocking=False):
        return {"ok": True, "skipped": "busy", "ran": []}
    try:
        from services import skills as skills_svc
        if skills_svc.is_disabled(core, "scheduler"):
            return {"ok": True, "skipped": "disabled", "ran": []}
        now = _now(now)
        with core.lock:
            data = ensure_jobs(core)
            ran = []
            for job in data["jobs"]:
                if not isinstance(job, dict):
                    continue
                if job_ids is not None and job.get("id") not in job_ids:
                    continue
                if not job.get("enabled"):
                    continue
                try:
                    next_run = _iso(compute_next(job.get("schedule"), now))
                except ApiError:
                    # 日程损坏时先不执行；修复配置后 update_job 会重新计算 next_run_at。
                    continue
                due = _parse_iso(job.get("next_run_at"))
                if due is None:
                    job["next_run_at"] = next_run
                    _save_jobs(core, data)
                    continue
                if due > now:
                    continue
                late = (now - due).total_seconds() > 120
                r = run_job(core, job["id"], trigger="catchup" if late else "schedule", now=now, catchup=late)
                ran.append({"job_id": job["id"], "status": r["run"]["status"], "catchup": late,
                            "summary": r["run"]["summary"]})
            return {"ok": True, "ran": ran, "at": _iso(now)}
    finally:
        _TICK_LOCK.release()


def _job_view(job):
    j = dict(job)
    j["action_label"] = ACTION_LABEL.get(j.get("action"), j.get("action"))
    sch = j.get("schedule") or {}
    wd = "一二三四五六日"
    if sch.get("kind") == "daily":
        j["schedule_text"] = "每天 " + str(sch.get("time") or "")
    elif sch.get("kind") == "weekly":
        try:
            j["schedule_text"] = "每周%s %s" % (wd[int(sch.get("weekday", 0))], sch.get("time") or "")
        except (ValueError, IndexError, TypeError):
            j["schedule_text"] = "每周 " + str(sch.get("time") or "")
    else:
        j["schedule_text"] = "—"
    return j


def jobs_overview(core):
    data = ensure_jobs(core)
    jobs = [_job_view(j) for j in data["jobs"]]
    enabled = [j for j in jobs if j.get("enabled")]
    nxt = min([j["next_run_at"] for j in enabled if j.get("next_run_at")] or [""])
    runs = read_runs(core, 30)
    return {"ok": True, "schema": SCHEMA, "jobs": jobs, "enabled": len(enabled), "total": len(jobs),
            "next_run_at": nxt or "", "runs": runs, "actions": [{"id": k, "label": v} for k, v in ACTION_LABEL.items()],
            "recent_failed": sum(1 for r in runs if r.get("status") != "ok"),
            "last_run_at": runs[0].get("finished_at") if runs else ""}


def update_job(core, job_id, patch=None):
    b = patch if isinstance(patch, dict) else {}
    data = ensure_jobs(core)
    job = next((j for j in data["jobs"] if j.get("id") == job_id), None)
    if not job:
        raise ApiError("cron_job_not_found", "定时任务不存在", 404)
    changed = []
    if "enabled" in b:
        if not isinstance(b["enabled"], bool):
            raise ApiError("bad_request", "enabled 必须是 true / false", 400)
        job["enabled"] = b["enabled"]
        changed.append("enabled")
    if "schedule" in b and b["schedule"] is not None:
        sch = validate_schedule(b["schedule"])
        job["schedule"] = sch
        job["next_run_at"] = _iso(compute_next(sch, _now()))
        changed.append("schedule")
    if "name" in b:
        nm = str(b.get("name") or "").strip()
        if nm:
            job["name"] = nm[:60]
            changed.append("name")
    if "params" in b and isinstance(b["params"], dict):
        if job.get("action") == "summary_batch" and "limit" in b["params"]:
            try:
                lim = int(b["params"]["limit"])
            except (TypeError, ValueError):
                raise ApiError("bad_request", "limit 必须是整数", 400) from None
            job["params"] = {**(job.get("params") or {}), "limit": max(1, min(lim, 20))}
            changed.append("params")
    if changed:
        _save_jobs(core, data)
        core.log("cron_update", "修改定时任务「%s」" % job.get("name"), {"job_id": job_id, "fields": changed})
    return {"ok": True, "job": _job_view(job)}


def create_job(core, payload=None):
    b = payload if isinstance(payload, dict) else {}
    action = str(b.get("action") or "").strip()
    if action not in ACTIONS:
        raise ApiError("bad_cron_action", "动作只能是 " + " / ".join(ACTIONS), 400)
    sch = validate_schedule(b.get("schedule"))
    name = str(b.get("name") or "").strip() or ACTION_LABEL[action]
    params = {}
    if action == "summary_batch":
        try:
            params["limit"] = max(1, min(int((b.get("params") or {}).get("limit") or 5), 20))
        except (TypeError, ValueError):
            raise ApiError("bad_request", "limit 必须是整数", 400) from None
    data = ensure_jobs(core)
    jid = "job_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(2)
    job = {"id": jid, "name": name[:60], "action": action, "preset": False,
           "enabled": bool(b.get("enabled", True)), "desc": str(b.get("desc") or "")[:300],
           "schedule": sch, "params": params, "created_at": now_iso(), "last_run_at": "",
           "next_run_at": _iso(compute_next(sch, _now())), "last_run": None}
    data["jobs"].append(job)
    _save_jobs(core, data)
    core.log("cron_create", "新建定时任务「%s」" % name, {"job_id": jid, "action": action})
    return {"ok": True, "job": _job_view(job)}


def delete_job(core, job_id):
    data = ensure_jobs(core)
    job = next((j for j in data["jobs"] if j.get("id") == job_id), None)
    if not job:
        raise ApiError("cron_job_not_found", "定时任务不存在", 404)
    if job.get("preset"):
        raise ApiError("bad_request", "预设任务不能删除，可改为「停用」", 400)
    data["jobs"] = [j for j in data["jobs"] if j.get("id") != job_id]
    _save_jobs(core, data)
    core.log("cron_delete", "删除定时任务「%s」" % job.get("name"), {"job_id": job_id})
    return {"ok": True, "deleted": job_id}


# ---------------- 后台调度线程（跟随服务启动，单进程） ----------------

class Scheduler:
    def __init__(self, core, interval=20.0):
        self.core = core
        self.interval = float(interval)
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return self
        try:
            with self.core.lock:
                ensure_jobs(self.core)
        except Exception:  # noqa: BLE001
            pass
        self._thread = threading.Thread(target=self._loop, name="gx-scheduler", daemon=True)
        self._thread.start()
        return self

    def _loop(self):
        # 启动后先等一个很短的时间再首轮检查（让服务先起稳）
        if self._stop.wait(3.0):
            return
        while not self._stop.is_set():
            try:
                tick(self.core)
            except Exception as e:  # noqa: BLE001
                # v0.58：不再静默吞掉（同一循环 5 分钟内只记一次，避免刷屏）
                try:
                    from services import watchdog as _WD
                    _WD.log_worker_error(self.core, "scheduler", e)
                except Exception:  # noqa: BLE001
                    pass
            if self._stop.wait(self.interval):
                break

    def close(self):
        self._stop.set()
        t = self._thread
        if t and t.is_alive():
            t.join(timeout=2.0)
        self._thread = None


def attach_scheduler(app, core, interval=20.0, start=True):
    svc = getattr(app.state, "scheduler", None)
    if svc is None:
        svc = Scheduler(core, interval=interval)
        app.state.scheduler = svc
        if start:
            svc.start()
    return svc
