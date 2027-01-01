# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 故障记录仓库（故障记录/ 文件夹的读写、去重、检索与索引）。

只依赖标准库：启动自愈脚本 fault_heal.py 在依赖未装好、服务还没起来时也能使用。

目录结构（默认 归墟/故障记录/，可用环境变量 GX_FAULT_DIR 覆盖）：
  故障记录/
    README.md                              说明（字段、分类、自愈约定）
    索引.json                              轻量索引（摘要列表，检索/列表直读；损坏会自动从 记录/ 重建）
    记录/FR-YYYYMMDD-HHMMSS-xxxx.json      每条故障的完整记录

每条记录字段：
  id / at（首次发生时间）/ last_seen（最近一次）/ source（startup/runtime/manual/seed）
  category（分类）/ signature（归一化故障指纹，用于相似匹配与去重）
  title（标题）/ symptom（故障现象描述）/ error_log（错误日志，最多 12000 字）
  evidence（端口、PID、命令行、命中的历史案例等结构化证据）
  resolution（{type: auto/manual/seed, action, steps[], result: ok/failed/pending, notes, verified_at}）
  status（resolved / unresolved）/ occurrences（发生次数）/ attempts（自愈尝试次数）
  hits（被检索命中次数）/ tags / related（相关记录 id）
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
from datetime import datetime

try:
    import config as _C
    _REPO_DIR = _C.REPO_DIR
    _APP_VERSION = getattr(_C, "APP_VERSION", "")
except Exception:  # pragma: no cover - 脚本独立运行时
    _REPO_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
    _APP_VERSION = ""

INDEX_VERSION = 1
MAX_LOG = 12000
MAX_TEXT = 600
MAX_STEPS = 12
MAX_TAGS = 12
RECORD_ID_RE = re.compile(r"^FR-\d{8}-\d{6}-[0-9a-f]{4}$")
STATUSES = ("resolved", "unresolved")
SOURCES = ("startup", "runtime", "manual", "seed", "plugin")
CATEGORIES = ("port_occupied", "stale_service", "bat_encoding", "dependency_missing",
              "runtime_exception", "io_error", "config", "other",
              "plugin_connection", "plugin_runtime", "plugin_permission", "plugin_data",
              "plugin_asset")
MIN_SCORE = 0.16


def runtime_recording_enabled():
    """自动化测试进程默认不写故障库（避免测试夹具污染真实 故障记录/）；
    显式设置 GX_FAULT_DIR（隔离目录）或正常运行服务时写入。"""
    if os.environ.get("GX_FAULT_DIR"):
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    try:
        a0 = os.path.basename(sys.argv[0] or "").lower()
    except Exception:
        a0 = ""
    return not a0.startswith(("test_", "pytest"))


def default_fault_dir():
    env = (os.environ.get("GX_FAULT_DIR") or "").strip()
    if env:
        return os.path.abspath(env)
    return os.path.join(_REPO_DIR, "故障记录")


def now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def clip(v, n):
    s = "" if v is None else str(v)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if len(s) <= n:
        return s
    head = int(n * 0.7)
    tail = n - head - 20
    return s[:head] + "\n…（已截断）…\n" + s[-tail:]


def _slug(v, n=48):
    s = re.sub(r"[^a-zA-Z0-9_\-]+", "_", str(v or "").strip()).strip("_").lower()
    return s[:n] or "unknown"


def _atomic_write(path, text):
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp-" + os.urandom(3).hex()
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        # Windows 上 os.replace 偶发 WinError 5（杀软/索引服务瞬时占用目标文件），
        # 短期重试即可，不改变「先写临时文件再原子替换」的语义。
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def read_json_file(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


_TOKEN_RE = re.compile(r"[a-z0-9_./\\:\-]+|[\u4e00-\u9fff]+")
_STOP = {"the", "and", "for", "not", "with", "this", "that", "error", "null"}


def tokenize(text):
    """中英混合分词：英文按词（含端口号/接口路径），中文按二元组；供相似检索用。"""
    out = set()
    for m in _TOKEN_RE.findall(str(text or "").lower()):
        if "\u4e00" <= m[0] <= "\u9fff":
            if len(m) == 1:
                out.add(m)
            else:
                for i in range(len(m) - 1):
                    out.add(m[i:i + 2])
        else:
            t = m.strip("._-:/\\")
            if len(t) >= 2 and t not in _STOP:
                out.add(t)
    return out


def _norm_resolution(res, default_type="manual"):
    r = res if isinstance(res, dict) else {}
    steps = r.get("steps") if isinstance(r.get("steps"), list) else []
    steps = [clip(s, 300) for s in steps if str(s or "").strip()][:MAX_STEPS]
    result = str(r.get("result") or "pending").strip().lower()
    if result not in ("ok", "failed", "pending"):
        result = "pending"
    rtype = str(r.get("type") or default_type).strip().lower()
    if rtype not in ("auto", "manual", "seed"):
        rtype = default_type
    return {
        "type": rtype,
        "action": _slug(r.get("action") or "", 48) if r.get("action") else "",
        "steps": steps,
        "result": result,
        "notes": clip(r.get("notes") or "", 1000),
        "verified_at": str(r.get("verified_at") or ""),
    }


def _norm_record(rec):
    """把任意输入整理成完整记录（不改 id 以外的身份字段）。"""
    r = dict(rec or {})
    at = str(r.get("at") or now_iso())
    res = _norm_resolution(r.get("resolution"), "seed" if r.get("source") == "seed" else "manual")
    status = str(r.get("status") or "").strip().lower()
    if status not in STATUSES:
        status = "resolved" if res["result"] == "ok" else "unresolved"
    try:
        occurrences = max(1, int(r.get("occurrences") or 1))
    except Exception:
        occurrences = 1
    try:
        attempts = max(0, int(r.get("attempts") or 0))
    except Exception:
        attempts = 0
    try:
        hits = max(0, int(r.get("hits") or 0))
    except Exception:
        hits = 0
    tags = r.get("tags") if isinstance(r.get("tags"), list) else []
    tags = [clip(t, 30) for t in tags if str(t or "").strip()][:MAX_TAGS]
    related = r.get("related") if isinstance(r.get("related"), list) else []
    related = [str(x) for x in related if str(x or "").strip()][:10]
    source = str(r.get("source") or "manual").strip().lower()
    if source not in SOURCES:
        source = "manual"
    category = str(r.get("category") or "other").strip().lower()
    if category not in CATEGORIES:
        category = "other"
    ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
    out = {
        "id": str(r.get("id") or ""),
        "at": at,
        "last_seen": str(r.get("last_seen") or at),
        "source": source,
        "category": category,
        "signature": _slug(r.get("signature") or category),
        "title": clip(r.get("title") or "", 160),
        "symptom": clip(r.get("symptom") or "", MAX_TEXT),
        "error_log": clip(r.get("error_log") or "", MAX_LOG),
        "evidence": ev,
        "resolution": res,
        "status": status,
        "occurrences": occurrences,
        "attempts": attempts,
        "hits": hits,
        "tags": tags,
        "related": related,
        "app_version": str(r.get("app_version") or _APP_VERSION),
    }
    if not out["title"]:
        out["title"] = out["signature"]
    return out


def summarize(rec):
    r = _norm_record(rec)
    res = r["resolution"]
    return {
        "id": r["id"],
        "at": r["at"],
        "last_seen": r["last_seen"],
        "source": r["source"],
        "category": r["category"],
        "signature": r["signature"],
        "title": r["title"],
        "status": r["status"],
        "occurrences": r["occurrences"],
        "resolution": {"type": res["type"], "action": res["action"], "result": res["result"]},
        "tags": r["tags"],
    }


README_TEXT = """# 归墟 · 故障记录

本文件夹保存归墟（启动、运行、自愈）遇到的**全部故障案例**，既是故障档案，也是软件自动自愈时的“经验库”。

## 目录结构

| 路径 | 作用 |
|---|---|
| `记录/FR-YYYYMMDD-HHMMSS-xxxx.json` | 每条故障的完整记录（时间、现象、错误日志、解决方法、证据） |
| `索引.json` | 轻量索引（列表/检索直接读取；损坏或丢失时会自动从 `记录/` 重建） |
| `README.md` | 本说明 |

## 记录字段

| 字段 | 含义 |
|---|---|
| `id` | 记录编号（`FR-日期-时间-随机`），文件名与编号一致 |
| `at` / `last_seen` | 首次发生时间 / 最近一次发生时间 |
| `source` | 来源：`startup` 启动自检、`runtime` 运行期异常、`manual` 人工登记、`seed` 历史案例、`plugin` 浏览器插件自动上报 |
| `category` | 分类：`port_occupied` 端口占用、`stale_service` 旧服务/僵死进程、`bat_encoding` 启动脚本编码、`dependency_missing` 依赖缺失、`runtime_exception` 运行期异常、`io_error` 读写失败、`config` 配置错误、`plugin_connection` 插件连接失败、`plugin_runtime` 插件运行异常、`plugin_permission` 插件权限/页面受限、`plugin_data` 插件请求或响应数据异常、`plugin_asset` 插件采集的素材（图片 / 视频）未能本地化、`other` 其他 |
| `signature` | 归一化故障指纹（相似故障归为同一指纹，未解决时重复出现只累加 `occurrences`） |
| `title` / `symptom` | 标题 / 故障现象描述 |
| `error_log` | 原始错误日志（最多 12000 字，超出保留首尾） |
| `evidence` | 结构化证据：端口、PID、进程命令行、命中的历史记录 id 等 |
| `resolution` | 解决方法：`type`（auto 自动 / manual 手动 / seed 历史）、`action` 动作标识、`steps` 处理步骤、`result`（ok / failed / pending）、`notes`、`verified_at` |
| `status` | `resolved` 已解决 / `unresolved` 未解决 |
| `occurrences` / `attempts` / `hits` | 发生次数 / 自愈尝试次数 / 被检索命中次数 |
| `tags` / `related` | 标签 / 关联记录 |

## 自动自愈范围（安全边界）

启动前自检 `app/server/fault_heal.py preflight` 会先检索本文件夹中的相似历史案例，只对**白名单进程**自动执行历史成功做法：

1. 残留的静态文件服务器：命令行含 `-m http.server`（典型现象：浏览器打开 8765 显示 `Directory listing for /`）；
2. 旧版本/僵死的归墟进程：命令行含 `app\\server\\main.py` 且 `/api/v1/health` 未返回归墟健康信息。

其他程序占用端口时**不会**自动结束，只写入一条 `unresolved` 记录并提示人工处理（关闭占用程序或 `启动归墟.bat --port 9000` 换端口）。

## 浏览器插件故障经验

- 插件运行失败时自动写入 `source=plugin` 的记录，并只上报阶段、错误码、状态码、宿主名、消息与堆栈；**不读取或上报页面正文 / HTML / 查询参数**。
- 记录时检索相似历史；只有已解决且 `resolution.action` 属于白名单的历史才会返回为自动修复指令（当前白名单：`retry_once` 接口失败重试一次、`prefetch_on_sniff` 嗅探时预取图片、`use_prefetch_cache` 采集优先使用预取缓存、`browser_refetch` 由插件在页面现场补采素材）。自由文本步骤仅供提示，不会执行。
- 素材本地化失败（`category=plugin_asset`）：采集完成仍有图片未本地化时自动写入记录，错误码如 `asset_expired_signature`（图片 CDN 签名过期，HTTP 403 + `X-Tengine-Error: expired timestamp`）、`asset_http_403`、`asset_timeout`、`asset_too_large`、`asset_not_image`、`asset_max_images`、`asset_incomplete`；指纹按“错误码 + 图片域名”归并。补采 / 重试本地化成功后会把对应记录登记为 `resolved`。
- 自动重试成功会把记录标记为 `resolved`，失败则保留 `unresolved` 并累计尝试次数；主程序启动扫描到未解决记录时，网页端会弹窗提示。

## 手动登记与查询

- 命令行：`python app/server/fault_heal.py list` / `search <关键词>` / `doctor` / `preflight`
- 接口：`GET /api/v1/faults`、`GET /api/v1/faults/{id}`、`POST /api/v1/faults/search`、`POST /api/v1/faults/{id}/resolve`
- 启动扫描：`GET /api/v1/faults/scan`（返回全部未解决故障详情；网页端启动时自动检查并提示）
"""


class FaultStore:
    """故障记录仓库：线程安全；所有写操作先写临时文件再原子替换。"""

    def __init__(self, base_dir=None):
        self.base_dir = os.path.abspath(base_dir or default_fault_dir())
        self.records_dir = os.path.join(self.base_dir, "记录")
        self.index_path = os.path.join(self.base_dir, "索引.json")
        self.readme_path = os.path.join(self.base_dir, "README.md")
        self.lock = threading.RLock()
        self.recovered = 0          # 最近一次加载时索引损坏重建的次数（诊断用）
        self.index_rebuilt = False  # 最近一次操作是否触发索引重建
        self._ensure_layout()

    # ---------------- 布局与索引 ----------------
    def _ensure_layout(self):
        os.makedirs(self.records_dir, exist_ok=True)
        if not os.path.isfile(self.readme_path):
            try:
                _atomic_write(self.readme_path, README_TEXT)
            except OSError:
                pass
        if not os.path.isfile(self.index_path):
            idx_ok = False
        else:
            idx = read_json_file(self.index_path, None)
            idx_ok = (isinstance(idx, dict) and isinstance(idx.get("records"), list)
                      and all(isinstance(x, dict) and x.get("id") for x in idx["records"]))
            if not idx_ok:
                self.index_rebuilt = True
        self._seed_history_if_empty()
        if not idx_ok:
            self.rebuild_index()

    def _record_files(self):
        try:
            names = sorted(os.listdir(self.records_dir))
        except OSError:
            return []
        return [os.path.join(self.records_dir, n) for n in names if n.endswith(".json") and not n.startswith(".")]

    def _seed_history_if_empty(self):
        if self._record_files():
            return
        try:
            from services.fault_history import HISTORY_RECORDS
        except Exception:
            return
        for raw in HISTORY_RECORDS:
            rec = _norm_record(raw)
            if not RECORD_ID_RE.match(rec["id"]):
                continue
            path = os.path.join(self.records_dir, rec["id"] + ".json")
            if not os.path.exists(path):
                _atomic_write(path, json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
        if self._record_files():
            self.rebuild_index()

    def _scan_summaries_locked(self):
        out = []
        bad = []
        for p in self._record_files():
            rec = read_json_file(p, None)
            if not isinstance(rec, dict) or not rec.get("id"):
                bad.append(os.path.basename(p))
                continue
            out.append(summarize(rec))
        out.sort(key=lambda s: (s.get("last_seen") or s.get("at") or "", s.get("id") or ""), reverse=True)
        return out, bad

    def _write_index_locked(self, summaries):
        idx = {"version": INDEX_VERSION, "updated_at": now_iso(), "total": len(summaries),
               "records": summaries}
        _atomic_write(self.index_path, json.dumps(idx, ensure_ascii=False, indent=1) + "\n")

    def rebuild_index(self):
        with self.lock:
            sums, bad = self._scan_summaries_locked()
            self._write_index_locked(sums)
            return {"ok": True, "total": len(sums), "bad_files": bad}

    def _index_locked(self):
        idx = read_json_file(self.index_path, None)
        if not (isinstance(idx, dict) and isinstance(idx.get("records"), list)):
            self.index_rebuilt = True
            sums, _ = self._scan_summaries_locked()
            self._write_index_locked(sums)
            return sums
        return idx["records"]

    def _upsert_index_locked(self, rec):
        sums = [s for s in self._index_locked() if s.get("id") != rec["id"]]
        sums.append(summarize(rec))
        sums.sort(key=lambda s: (s.get("last_seen") or s.get("at") or "", s.get("id") or ""), reverse=True)
        self._write_index_locked(sums)

    def _write_record_locked(self, rec):
        path = os.path.join(self.records_dir, rec["id"] + ".json")
        _atomic_write(path, json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
        return path

    def _new_id_locked(self, at):
        try:
            dt = datetime.fromisoformat(at)
        except Exception:
            dt = datetime.now().astimezone()
        base = "FR-" + dt.strftime("%Y%m%d-%H%M%S") + "-"
        for _ in range(20):
            fid = base + hashlib.sha1(os.urandom(16)).hexdigest()[:4]
            if not os.path.exists(os.path.join(self.records_dir, fid + ".json")):
                return fid
        return base + hashlib.sha1(os.urandom(32)).hexdigest()[:4]

    # ---------------- 写入 ----------------
    def _find_open_locked(self, signature):
        cands = []
        for p in self._record_files():
            rec = read_json_file(p, None)
            if isinstance(rec, dict) and rec.get("signature") == signature and rec.get("status") == "unresolved":
                cands.append(rec)
        cands.sort(key=lambda r: r.get("last_seen") or "", reverse=True)
        return cands[0] if cands else None

    def _last_resolved_locked(self, signature):
        cands = []
        for p in self._record_files():
            rec = read_json_file(p, None)
            if isinstance(rec, dict) and rec.get("signature") == signature and rec.get("status") == "resolved":
                cands.append(rec)
        cands.sort(key=lambda r: r.get("last_seen") or r.get("at") or "", reverse=True)
        return cands[0]["id"] if cands else ""

    def record(self, *, source="runtime", category="other", signature="", title="", symptom="",
               error_log="", evidence=None, resolution=None, status=None, tags=None, at=None,
               dedupe=True, related=None, record_id=None):
        """新增或合并一条故障记录；未解决的相同指纹只累加发生次数并保留最新日志。"""
        with self.lock:
            at = str(at or now_iso())
            sig = _slug(signature or category)
            if dedupe:
                ex = self._find_open_locked(sig)
                if ex is not None:
                    ex["occurrences"] = int(ex.get("occurrences") or 1) + 1
                    ex["last_seen"] = at
                    if error_log:
                        ex["error_log"] = clip((ex.get("error_log") or "") + "\n--- 再次发生 ---\n" + str(error_log), MAX_LOG)
                    if isinstance(evidence, dict) and evidence:
                        merged = dict(ex.get("evidence") or {})
                        merged.update(evidence)
                        ex["evidence"] = merged
                    if symptom and symptom != ex.get("symptom"):
                        prev = ex.get("symptom") or ""
                        if symptom not in prev:
                            ex["symptom"] = clip(prev + "\n（复发）" + symptom, MAX_TEXT)
                    if resolution:
                        nr = _norm_resolution(resolution)
                        if nr["result"] == "ok":
                            ex["resolution"] = nr
                            ex["status"] = "resolved"
                            ex["attempts"] = int(ex.get("attempts") or 0) + 1
                    if tags:
                        ex["tags"] = list(dict.fromkeys((ex.get("tags") or []) + list(tags)))[:MAX_TAGS]
                    self._write_record_locked(ex)
                    self._upsert_index_locked(ex)
                    return ex
            rec = _norm_record({
                "id": record_id or "",
                "at": at, "last_seen": at, "source": source, "category": category,
                "signature": sig, "title": title or symptom[:48], "symptom": symptom,
                "error_log": error_log, "evidence": evidence or {},
                "resolution": resolution or {"type": "manual", "action": "", "steps": [],
                                             "result": "pending", "notes": ""},
                "status": status, "tags": tags or [], "related": related or [],
                "occurrences": 1, "attempts": 1 if (resolution or {}).get("result") == "ok" else 0,
            })
            if not rec["id"] or not RECORD_ID_RE.match(rec["id"]) or os.path.exists(
                    os.path.join(self.records_dir, rec["id"] + ".json")):
                rec["id"] = self._new_id_locked(at)
            if not rec["related"]:
                prev_id = self._last_resolved_locked(sig)
                if prev_id:
                    rec["related"] = [prev_id]
            self._write_record_locked(rec)
            self._upsert_index_locked(rec)
            return rec

    def update_resolution(self, fid, resolution):
        """人工/自愈登记解决方法：ok 则标记 resolved，否则保持 unresolved。"""
        with self.lock:
            rec = self.get(fid)
            if rec is None:
                return None
            old = rec.get("resolution") or {}
            new = _norm_resolution({**(old if isinstance(old, dict) else {}), **(resolution or {})}, "manual")
            rec["resolution"] = new
            rec["attempts"] = int(rec.get("attempts") or 0) + (1 if new["result"] != "pending" else 0)
            if new["result"] == "ok":
                new["verified_at"] = new["verified_at"] or now_iso()
                rec["status"] = "resolved"
            elif new["result"] == "failed":
                rec["status"] = "unresolved"
            rec["last_seen"] = rec.get("last_seen") or rec.get("at")
            self._write_record_locked(rec)
            self._upsert_index_locked(rec)
            return rec

    def bump_hits(self, ids):
        with self.lock:
            for fid in ids or []:
                rec = self.get(fid)
                if rec is None:
                    continue
                rec["hits"] = int(rec.get("hits") or 0) + 1
                self._write_record_locked(rec)
                self._upsert_index_locked(rec)

    # ---------------- 读取 ----------------
    def list(self, limit=100, status=None, category=None, signature=None):
        with self.lock:
            sums = self._index_locked()
        out = []
        for s in sums:
            if status and s.get("status") != status:
                continue
            if category and s.get("category") != category:
                continue
            if signature and s.get("signature") != signature:
                continue
            out.append(s)
        try:
            limit = max(1, min(500, int(limit)))
        except Exception:
            limit = 100
        return out[:limit]

    def get(self, fid):
        fid = str(fid or "").strip()
        if not RECORD_ID_RE.match(fid):
            return None
        rec = read_json_file(os.path.join(self.records_dir, fid + ".json"), None)
        if not isinstance(rec, dict) or rec.get("id") != fid:
            return None
        return rec

    def stats(self):
        with self.lock:
            sums = self._index_locked()
        by_cat = {}
        resolved = 0
        for s in sums:
            if s.get("status") == "resolved":
                resolved += 1
            c = s.get("category") or "other"
            by_cat[c] = by_cat.get(c, 0) + 1
        return {"dir": self.base_dir, "total": len(sums), "resolved": resolved,
                "unresolved": len(sums) - resolved, "by_category": by_cat,
                "index_rebuilt": bool(self.index_rebuilt)}

    # ---------------- 相似检索 ----------------
    def search(self, text="", category=None, signature=None, error_log="", limit=5, min_score=MIN_SCORE):
        """按故障指纹与文本相似度检索历史案例；返回 [{record(完整), summary, score, matched_terms}]，按得分降序。"""
        with self.lock:
            sums = self._index_locked()
        query_text = " ".join([str(text or ""), str(error_log or "")[:3000]])
        q = tokenize(query_text)
        sig = _slug(signature) if signature else ""
        cat = str(category or "").strip().lower()
        scored = []
        for s in sums:
            fid = s.get("id")
            rec = self.get(fid)
            if rec is None:
                continue
            hay_parts = [rec.get("signature"), rec.get("category"), rec.get("title"), rec.get("symptom"),
                         rec.get("error_log"), " ".join(rec.get("tags") or []), rec.get("resolution", {}).get("action")]
            rt = tokenize(" ".join(str(x or "") for x in hay_parts))
            overlap = q & rt
            if q and rt:
                cov = len(overlap) / max(1, min(len(q), 40))
                prec = len(overlap) / max(1, min(len(rt), 80))
                score = 0.72 * cov + 0.28 * prec
            else:
                score = 0.0
            bonus = 0.0
            if sig and rec.get("signature") == sig:
                bonus += 0.55
            if cat and rec.get("category") == cat:
                bonus += 0.18
            score = min(1.0, score + bonus)
            if rec.get("status") == "resolved":
                score = min(1.0, score * 1.12)
            if score < min_score and not (sig and rec.get("signature") == sig):
                continue
            scored.append({"record": rec, "summary": s, "score": round(score, 4),
                           "matched_terms": sorted(overlap)[:12]})
        scored.sort(key=lambda m: (m["score"], m["record"].get("status") == "resolved",
                                   m["record"].get("last_seen") or ""), reverse=True)
        try:
            limit = max(1, min(20, int(limit)))
        except Exception:
            limit = 5
        top = scored[:limit]
        ids = [m["record"]["id"] for m in top[:3]]
        if ids:
            try:
                self.bump_hits(ids)
            except Exception:
                pass
        return top

    def best_resolved(self, text="", category=None, signature=None, error_log=""):
        """取最相似的已解决案例（供自愈参考）；没有则返回 None。"""
        for m in self.search(text=text, category=category, signature=signature,
                             error_log=error_log, limit=6):
            if m["record"].get("status") == "resolved" and m["record"].get("resolution", {}).get("result") == "ok":
                return m
        return None
