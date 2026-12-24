# -*- coding: utf-8 -*-
"""归墟内核：库/条目/白名单/出站判定/全文索引/哈希链日志（文件即真源）。

v0.2.0 相对 v0.1.0 的内核增量：
  · 进程内写锁收进 Core.lock（替代 main.py 全局 LOCK），便于 FastAPI 线程池与抓取服务共用
  · 条目 frontmatter 新增可选 `type`（note / web / file …）与 `source`（来源记录）
  · create_item 支持 extras（写入 扩展/ 或 附件/ 的附属文件）与附加条目事件（如 capture）
  · 设置读写（设置/设置.json）：当前仅 outbound_enabled（出站网络请求总开关，默认关）
  其余行为与 v0.1.0 完全兼容。
"""
import os, re, json, hashlib, sqlite3, shutil, secrets, string, threading
from collections import deque
from datetime import datetime

from errors import ApiError

SCHEMA_LIB = "3.1"
SCHEMA_ITEM = "2.1"
POLICY_VERSION = "library-egress@1.0.0"
WHITELIST_POLICY = "whitelist@1.0.0"
PURPOSES = ("ai_analysis", "summary_external")
GENESIS = "genesis"
SOURCE_KINDS = ("file", "url", "note", "web")
DEFAULT_SETTINGS = {"outbound_enabled": False}
EXTRA_DIRS = ("扩展", "附件")


def now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def sha256_hex(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def rand_code(n=4):
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def write_text_atomic(path, text, newline="\n"):
    """原子写：同目录临时文件 → fsync → os.replace；任何失败都清理临时文件。"""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def write_json_atomic(path, obj):
    write_text_atomic(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


# ---------------- 正文.md（YAML 头 + Markdown 正文） ----------------

def _yaml_scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_yaml_scalar(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def _parse_scalar(s):
    s = s.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        out = []
        for part in inner.split(","):
            part = part.strip()
            if len(part) >= 2 and part[0] == part[-1] == '"':
                try:
                    out.append(json.loads(part))
                except Exception:
                    out.append(part)
            else:
                out.append(part)
        return out
    if s.startswith('"'):
        try:
            return json.loads(s)
        except Exception:
            return s.strip('"')
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def dump_md(fm, body):
    lines = ["---"]
    order = ["id", "title", "type", "created", "updated", "category", "topic", "tags", "version", "content_hash"]
    for k in order:
        if k in fm and fm[k] is not None and fm[k] != "":
            lines.append(f"{k}: {_yaml_scalar(fm[k])}")
    src = fm.get("source")
    if isinstance(src, dict) and src:
        lines.append("source:")
        for k in ("kind", "label", "url", "site", "author", "published_at", "captured_at"):
            if src.get(k) not in (None, ""):
                lines.append(f"  {k}: {_yaml_scalar(src[k])}")
    wl = fm.get("whitelist")
    if wl:
        lines.append("whitelist:")
        for k in ("mark_id", "scopes", "bound_content_hash", "marked_at", "marked_by", "policy_version", "reason"):
            if k in wl and wl[k] not in (None, ""):
                lines.append(f"  {k}: {_yaml_scalar(wl[k])}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.rstrip("\n") + "\n"


def parse_md(text):
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ApiError("bad_markdown", "正文.md 缺少 YAML 文件头", 500)
    end = text.find("\n---", 4)
    if end < 0:
        raise ApiError("bad_markdown", "正文.md 的 YAML 文件头未闭合", 500)
    head = text[4:end]
    body = text[end + 5:]
    body = body[1:] if body.startswith("\n") else body
    fm, nested = {}, None
    for raw in head.split("\n"):
        if not raw.strip():
            continue
        if raw.startswith("  ") and nested:
            k, _, v = raw.strip().partition(":")
            fm[nested][k.strip()] = _parse_scalar(v)
            continue
        k, _, v = raw.partition(":")
        k = k.strip()
        if not v.strip():
            nested = k
            fm[k] = {}
        else:
            nested = None
            fm[k] = _parse_scalar(v)
    fm["tags"] = fm.get("tags") or []
    return fm, body


def content_hash(fm, body):
    """绑定正文 + 标题/分类/主题/标签；不含 whitelist / 时间戳 / 版本号。"""
    core = {
        "title": fm.get("title", ""),
        "category": fm.get("category", ""),
        "topic": fm.get("topic", ""),
        "tags": fm.get("tags", []),
        "body": body.rstrip("\n").replace("\r\n", "\n"),
    }
    return "sha256:" + sha256_hex(canon(core))


def norm_tags(v):
    """把标签统一成去空白字符串列表：接受数组或逗号分隔字符串（修复 PATCH 传字符串被逐字符拆开的问题）。"""
    if v is None:
        return []
    if isinstance(v, str):
        parts = re.split(r"[,，、]+", v)
    elif isinstance(v, (list, tuple)):
        parts = v
    else:
        raise ApiError("bad_tags", "tags 必须是字符串数组或逗号分隔字符串", 400)
    out = []
    for t in parts:
        s = "" if t is None else str(t).strip()
        if s:
            out.append(s)
    return out[:30]


def clean_title(title, n=24):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title or "").strip().rstrip(". ")
    return (t[:n] or "未命名").strip()


# ---------------- Core ----------------

class Core:
    def __init__(self, data_root):
        self.root = os.path.abspath(data_root)
        self.lock = threading.RLock()      # 进程内写锁：同一时刻只允许一个核心写操作
        for d in ("知识库", "索引", "日志", "临时", "设置"):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        self.registry_path = os.path.join(self.root, "库清单.json")
        self.log_path = os.path.join(self.root, "日志", "软件日志.jsonl")
        self.settings_path = os.path.join(self.root, "设置", "设置.json")
        self.db_path = os.path.join(self.root, "索引", "全文", "ft.sqlite")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, library_id TEXT, title TEXT, body TEXT, tags TEXT, category TEXT, topic TEXT, version INTEGER, path TEXT, updated TEXT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(id UNINDEXED, title, body, tags, tokenize='trigram')")
        self.db.commit()
        self._chain_cache = {}

    def close(self):
        try:
            self.db.close()
        except Exception:
            pass

    # ---- 设置（设置/设置.json） ----
    def get_settings(self):
        """读取用户设置；缺失或损坏时回落到默认值（出站网络请求总开关默认关闭）。"""
        data = read_json(self.settings_path, None)
        out = dict(DEFAULT_SETTINGS)
        if isinstance(data, dict):
            for k in DEFAULT_SETTINGS:
                if isinstance(data.get(k), bool):
                    out[k] = data[k]
            if isinstance(data.get("updated_at"), str):
                out["updated_at"] = data["updated_at"]
        return out

    def update_settings(self, patch):
        """只接受已知布尔开关；有变化才落盘并写软件日志。"""
        if not isinstance(patch, dict):
            raise ApiError("bad_request", "settings 必须是 JSON 对象", 400)
        cur = self.get_settings()
        changed = []
        for k in DEFAULT_SETTINGS:
            if k in patch:
                v = patch[k]
                if not isinstance(v, bool):
                    raise ApiError("bad_request", f"{k} 必须是 true / false", 400)
                if bool(cur.get(k)) != v:
                    cur[k] = v
                    changed.append(k)
        unknown = [k for k in patch if k not in DEFAULT_SETTINGS]
        if unknown and not changed:
            raise ApiError("bad_request", "未知设置项：" + "、".join(map(str, unknown[:5])), 400)
        if not changed:
            return {k: cur[k] for k in cur if k != "updated_at"}
        ts = now_iso()
        out = {k: cur[k] for k in DEFAULT_SETTINGS}
        out["updated_at"] = ts
        write_json_atomic(self.settings_path, out)
        if "outbound_enabled" in changed:
            on = bool(out["outbound_enabled"])
            self.log("ai_switch_on" if on else "ai_switch_off",
                     "开启出站网络请求总开关" if on else "关闭出站网络请求总开关",
                     {"switch": "outbound", "value": on})
        return {k: out[k] for k in out if k != "updated_at"}

    # ---- paths ----
    def lib_root(self, lib_id):
        reg = self._registry()
        for e in reg.get("libraries", []):
            if e.get("library_id") == lib_id:
                d = os.path.join(self.root, *e["path"].split("/"))
                if os.path.isdir(d):
                    return d
        raise ApiError("library_not_found", "知识库不存在", 404)

    def _registry(self):
        return read_json(self.registry_path, None) or {"schema_version": SCHEMA_LIB, "rule_id": "library-registry@3.1.0", "current_library_id": None, "updated_at": None, "libraries": []}

    # ---- 软件日志（哈希链） ----
    @staticmethod
    def _tail_event(path):
        """只读文件尾部取最后一条有效事件（O(1) 而非读整文件）；尾部损坏返回 None。"""
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
        if size <= 0:
            return None
        try:
            with open(path, "rb") as f:
                if size > 65536:
                    f.seek(size - 65536)
                    data = f.read()
                    cut = data.find(b"\n")
                    data = data[cut + 1:] if cut >= 0 else data
                else:
                    data = f.read()
        except OSError:
            return None
        for raw in reversed(data.decode("utf-8", errors="replace").splitlines()):
            raw = raw.strip()
            if not raw:
                continue
            try:
                ev = json.loads(raw)
            except Exception:
                continue          # 跳过损坏行，继续向前找最后一条有效事件
            if isinstance(ev, dict):
                return ev
            continue
        return None

    def _append_chained(self, path, fields):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        prev, seq = GENESIS, 1
        last = self._tail_event(path)
        if last:
            try:
                seq = int(last.get("seq", 0)) + 1
                prev = str(last.get("event_hash") or GENESIS)
            except (TypeError, ValueError):
                prev, seq = GENESIS, 1
        ev = {"seq": seq, "at": now_iso(), "actor": "human:owner"}
        ev.update(fields)
        ev["prev_hash"] = prev
        ev["event_hash"] = "sha256:" + sha256_hex(prev + "\n" + canon({k: v for k, v in ev.items() if k != "event_hash"}))
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
            f.flush()
        return ev

    def log(self, action, summary, detail=None):
        fields = {"action": action, "summary": summary}
        if detail is not None:
            fields["detail"] = detail
        return self._append_chained(self.log_path, fields)

    def logs(self, limit=200):
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 1000))
        out = []
        if os.path.isfile(self.log_path):
            tail = deque(maxlen=limit)
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.strip():
                        tail.append(line)
            for line in reversed(tail):
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
        return out

    @staticmethod
    def _chain_ok(events):
        """校验已读入的事件序列哈希链（不重复读盘）。"""
        prev, seq = GENESIS, 1
        for ev in events:
            if not isinstance(ev, dict):
                return False
            body = {k: v for k, v in ev.items() if k != "event_hash"}
            calc = "sha256:" + sha256_hex(str(ev.get("prev_hash", "")) + "\n" + canon(body))
            if ev.get("prev_hash") != prev or ev.get("event_hash") != calc or ev.get("seq") != seq:
                return False
            prev, seq = ev["event_hash"], seq + 1
        return True

    @staticmethod
    def verify_chain(path):
        prev, seq, n = GENESIS, 1, 0
        ok, bad = True, None
        if not os.path.isfile(path):
            return {"ok": True, "events": 0}
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if not line.strip():
                    continue
                n += 1
                try:
                    ev = json.loads(line)
                except Exception:
                    ok, bad = False, {"line": i, "why": "坏行"}; break
                if not isinstance(ev, dict):
                    ok, bad = False, {"line": i, "why": "坏行"}; break
                body = {k: v for k, v in ev.items() if k != "event_hash"}
                calc = "sha256:" + sha256_hex(str(ev.get("prev_hash", "")) + "\n" + canon(body))
                if ev.get("prev_hash") != prev or ev.get("event_hash") != calc or ev.get("seq") != seq:
                    ok, bad = False, {"line": i, "why": "链断裂或哈希不符", "seq": ev.get("seq")}; break
                prev, seq = ev["event_hash"], seq + 1
        return {"ok": ok, "events": n, "bad": bad}

    def _verify_chain_cached(self, path):
        """按 (mtime, size) 缓存校验结果，避免每次 /health 整文件重算。"""
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            return {"ok": True, "events": 0}
        hit = self._chain_cache.get(path)
        if hit and hit[0] == key:
            return hit[1]
        res = self.verify_chain(path)
        self._chain_cache[path] = (key, res)
        return res

    # ---- 库 ----
    def _lib_info(self, entry, ctx=None):
        """读库信息.json；同一请求内（ctx）按库缓存，避免 list_items 等循环重复读盘。"""
        lib_id = entry.get("library_id")
        cache = ctx.setdefault("info", {}) if ctx is not None else None
        if cache is not None and lib_id in cache:
            return cache[lib_id]
        info = read_json(os.path.join(self.root, *entry["path"].split("/"), "库信息.json"), None)
        if cache is not None:
            cache[lib_id] = info
        return info

    def effective_egress(self, lib_id, reg=None, ctx=None):
        """双源一致才生效；任何不一致/缺失/损坏一律按敏感库（fail-closed）。"""
        if ctx is not None:
            cache = ctx.setdefault("eff", {})
            if lib_id in cache:
                return cache[lib_id]
            res = self._effective_egress(lib_id, reg, ctx)
            cache[lib_id] = res
            return res
        return self._effective_egress(lib_id, reg, None)

    def _effective_egress(self, lib_id, reg, ctx):
        reg = reg or (ctx or {}).get("reg") or self._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            return {"mode": "sensitive", "raw_mode": None, "verified": False, "reason": "library_unregistered", "generation": 0}
        info = self._lib_info(entry, ctx)
        eg = (info or {}).get("egress") or {}
        try:
            mode, gen, pv, upd = eg["mode"], int(eg["generation"]), eg["policy_version"], eg["updated_at"]
        except Exception:
            return {"mode": "sensitive", "raw_mode": None, "verified": False, "reason": "policy_unverified", "generation": 0}
        if mode not in ("standard", "sensitive") or gen < 1 or pv != POLICY_VERSION:
            return {"mode": "sensitive", "raw_mode": None, "verified": False, "reason": "policy_unverified", "generation": 0}
        if info.get("library_id") != lib_id:
            return {"mode": "sensitive", "raw_mode": None, "verified": False, "reason": "policy_unverified", "generation": 0}
        mirror = entry.get("egress") or {}
        h = self.policy_hash(lib_id, mode, gen, upd)
        if not (mirror.get("mode") == mode and int(mirror.get("generation", -1)) == gen and mirror.get("updated_at") == upd and mirror.get("policy_hash") == h):
            return {"mode": "sensitive", "raw_mode": mode, "verified": False, "reason": "policy_unverified", "generation": gen}
        return {"mode": mode, "raw_mode": mode, "verified": True, "reason": "verified", "generation": gen}

    @staticmethod
    def policy_hash(lib_id, mode, generation, updated_at):
        s = f"{POLICY_VERSION}\n{lib_id}\n{mode}\n{generation}\n{updated_at}"
        return "sha256:" + sha256_hex(s)

    def libraries(self):
        reg = self._registry()
        ctx = {"reg": reg}
        out = []
        for e in reg.get("libraries", []):
            eff = self.effective_egress(e["library_id"], reg, ctx)
            out.append({"library_id": e["library_id"], "name": e["name"], "path": e["path"],
                        "mode": eff["mode"], "raw_mode": eff["raw_mode"], "verified": eff["verified"],
                        "reason": eff["reason"], "generation": eff["generation"],
                        "current": e["library_id"] == reg.get("current_library_id"),
                        "item_count": self._count_items(e["library_id"])})
        return out

    def _count_items(self, lib_id):
        try:
            return int(self.db.execute("SELECT COUNT(*) FROM docs WHERE library_id=?", (lib_id,)).fetchone()[0])
        except sqlite3.Error:
            return 0

    def current_library(self):
        reg = self._registry()
        return reg.get("current_library_id")

    def switch_library(self, lib_id):
        reg = self._registry()
        entry = next((e for e in reg["libraries"] if e["library_id"] == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        reg["current_library_id"] = lib_id
        entry["last_opened_at"] = now_iso()
        reg["updated_at"] = now_iso()
        write_json_atomic(self.registry_path, reg)
        self.log("library_switch", f"切换到知识库「{entry['name']}」", {"library_id": lib_id})
        return self.libraries()

    def create_library(self, name, description="", mode="standard"):
        name = ("" if name is None else str(name)).strip()
        description = "" if description is None else str(description)
        if not name or re.search(r'[\\/:*?"<>|]', name) or name in (".", ".."):
            raise ApiError("bad_library_name", "库名不能为空，且不能包含 \\ / : * ? \" < > |", 400)
        reg = self._registry()
        if any(e["name"] == name for e in reg["libraries"]):
            raise ApiError("library_exists", "同名知识库已存在", 409)
        if mode not in ("standard", "sensitive"):
            raise ApiError("bad_mode", "mode 只能是 standard 或 sensitive", 400)
        lib_id = "lib_" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
        while any(e.get("library_id") == lib_id for e in reg["libraries"]):
            lib_id = "lib_" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
        ts = now_iso()
        d = os.path.join(self.root, "知识库", name)
        os.makedirs(d, exist_ok=True)
        eg = {"mode": mode, "generation": 1, "policy_version": POLICY_VERSION,
              "change_id": "egc_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + rand_code(),
              "updated_at": ts, "updated_by": "human:owner", "reason": "创建知识库"}
        info = {"schema_version": SCHEMA_LIB, "library_id": lib_id, "name": name, "description": description,
                "created_at": ts, "timezone": "Asia/Shanghai", "egress": eg}
        write_json_atomic(os.path.join(d, "库信息.json"), info)
        entry = {"library_id": lib_id, "name": name, "path": "知识库/" + name,
                 "egress": {"mode": mode, "generation": 1, "policy_hash": self.policy_hash(lib_id, mode, 1, ts), "updated_at": ts},
                 "registered_at": ts, "last_opened_at": ts}
        reg["libraries"].append(entry)
        if not reg.get("current_library_id"):
            reg["current_library_id"] = lib_id
        reg["updated_at"] = ts
        write_json_atomic(self.registry_path, reg)
        self.log("library_create", f"创建知识库「{name}」（{'敏感库' if mode == 'sensitive' else '通用库'}）", {"library_id": lib_id, "mode": mode})
        return entry

    def set_egress(self, lib_id, mode, reason="", confirm_name=None):
        if mode not in ("standard", "sensitive"):
            raise ApiError("bad_mode", "mode 只能是 standard 或 sensitive", 400)
        reg = self._registry()
        entry = next((e for e in reg["libraries"] if e["library_id"] == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        ldir = os.path.join(self.root, *entry["path"].split("/"))
        info = read_json(os.path.join(ldir, "库信息.json"), None)
        if not info:
            raise ApiError("library_info_missing", "库信息.json 缺失，无法修改策略", 500)
        eff_before = self.effective_egress(lib_id, reg)
        if eff_before["mode"] == "sensitive" and mode == "standard":
            if ("" if confirm_name is None else str(confirm_name)).strip() != entry["name"]:
                raise ApiError("confirm_name_required", "把敏感库改回通用库需要输入库名确认", 400)
        old_eg = info.get("egress") or {}
        if old_eg.get("mode") == mode and eff_before["verified"]:
            raise ApiError("same_mode", "当前已是该策略", 400)
        gen = int(old_eg.get("generation", 0) or 0) + 1
        ts = now_iso()
        change_id = "egc_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + rand_code()
        info["egress"] = {"mode": mode, "generation": gen, "policy_version": POLICY_VERSION,
                          "change_id": change_id, "updated_at": ts, "updated_by": "human:owner", "reason": str(reason or "")[:100]}
        write_json_atomic(os.path.join(ldir, "库信息.json"), info)
        entry["egress"] = {"mode": mode, "generation": gen, "policy_hash": self.policy_hash(lib_id, mode, gen, ts), "updated_at": ts}
        reg["updated_at"] = ts
        write_json_atomic(self.registry_path, reg)
        self.log("library_egress_change", f"知识库「{entry['name']}」出站策略改为{'敏感库' if mode == 'sensitive' else '通用库'}",
                 {"library_id": lib_id, "from": old_eg.get("mode"), "to": mode, "generation": gen, "change_id": change_id})
        return self.libraries()

    # ---- 条目路径 ----
    def _category_dir(self, lib_dir, category):
        category = (category or "").strip()
        if not category or category == "未分类":
            return "00_收件箱"
        existing = {}
        for name in os.listdir(lib_dir):
            m = re.match(r"^(\d{2})_(.+)$", name)
            if os.path.isdir(os.path.join(lib_dir, name)) and m and m.group(1) not in ("99",):
                existing.setdefault(m.group(2), name)
        if category in existing:
            return existing[category]
        used = set()
        for name in os.listdir(lib_dir):
            m = re.match(r"^(\d{2})_", name)
            if m:
                used.add(int(m.group(1)))
        n = 1
        while n in used:
            n += 1
        return f"{n:02d}_{clean_title(category, 20)}"

    def _item_dir(self, lib_dir, lib_name, fm):
        cat = self._category_dir(lib_dir, fm.get("category"))
        topic = clean_title(fm.get("topic") or "通用", 24)
        date = (fm.get("created") or now_iso())[:10].replace("-", "")
        folder = f"{date}_{clean_title(fm.get('title', ''), 24)}__{fm['id']}"
        return os.path.join(lib_dir, cat, topic, folder)

    # ---- 索引 ----
    def _index_put(self, lib_id, fm, body, path, meta=None):
        tags = " ".join(fm.get("tags") or [])
        self.db.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (fm["id"], lib_id, fm.get("title", ""), body, tags, fm.get("category", ""),
                         fm.get("topic", ""), int(fm.get("version", 1)), path, fm.get("updated", "")))
        self.db.execute("DELETE FROM docs_fts WHERE id=?", (fm["id"],))
        self.db.execute("INSERT INTO docs_fts(id,title,body,tags) VALUES(?,?,?,?)",
                        (fm["id"], fm.get("title", ""), body, tags))
        self.db.commit()

    def _index_drop(self, item_id):
        self.db.execute("DELETE FROM docs WHERE id=?", (item_id,))
        self.db.execute("DELETE FROM docs_fts WHERE id=?", (item_id,))
        self.db.commit()

    def reindex(self):
        self.db.execute("DELETE FROM docs")
        self.db.execute("DELETE FROM docs_fts")
        self.db.commit()
        reg = self._registry()
        for e in reg.get("libraries", []):
            ldir = os.path.join(self.root, *e["path"].split("/"))
            if not os.path.isdir(ldir):
                continue
            for dp, dns, fns in os.walk(ldir):
                if "正文.md" in fns:
                    p = os.path.join(dp, "正文.md")
                    try:
                        with open(p, "r", encoding="utf-8") as f:
                            fm, body = parse_md(f.read())
                        self._index_put(e["library_id"], fm, body, os.path.relpath(dp, self.root).replace("\\", "/"))
                    except Exception:
                        pass

    def _path_of(self, item_id):
        row = self.db.execute("SELECT path FROM docs WHERE id=?", (item_id,)).fetchone()
        if row:
            return os.path.join(self.root, *row[0].split("/"))
        for dp, dns, fns in os.walk(os.path.join(self.root, "知识库")):
            if os.path.basename(dp).endswith("__" + item_id) and "正文.md" in fns:
                return dp
        raise ApiError("item_not_found", "条目不存在", 404)

    def _lib_of_path(self, item_dir, ctx=None):
        rel = os.path.relpath(item_dir, self.root).replace("\\", "/")
        parts = rel.split("/")
        if len(parts) < 4 or parts[0] != "知识库":
            raise ApiError("item_lost", "条目不在知识库目录内", 500)
        name = parts[1]
        reg = (ctx or {}).get("reg") or self._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("name") == name), None)
        if entry:
            return entry.get("library_id"), name
        info = read_json(os.path.join(self.root, "知识库", name, "库信息.json"), {}) or {}
        return info.get("library_id"), name

    # ---- 条目 ----
    def _next_item_id(self, lib_dir, lib_name, fm):
        """当日顺序号：先取索引里当日最大号，再确认目录未被占用（不遍历整库）。"""
        d = datetime.now().strftime("%Y%m%d")
        base = f"kb_{d}_"
        row = self.db.execute("SELECT MAX(id) FROM docs WHERE id LIKE ?", (base + "%",)).fetchone()
        n = 1
        if row and row[0]:
            try:
                n = int(str(row[0])[-4:]) + 1
            except (TypeError, ValueError):
                n = 1
        while True:
            fm["id"] = base + f"{n:04d}"
            if not os.path.exists(self._item_dir(lib_dir, lib_name, fm)):
                return fm["id"]
            n += 1

    def _read_item(self, folder):
        with open(os.path.join(folder, "正文.md"), "r", encoding="utf-8") as f:
            fm, body = parse_md(f.read())
        manifest = read_json(os.path.join(folder, "清单.json"), {}) or {}
        return fm, body, manifest

    def _events(self, folder):
        p = os.path.join(folder, "操作日志.jsonl")
        evs = []
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            evs.append(json.loads(line))
                        except Exception:
                            evs.append(None)
        return evs, p

    def _item_event(self, folder, action, detail=None):
        fields = {"action": action}
        if detail is not None:
            fields["detail"] = detail
        return self._append_chained(os.path.join(folder, "操作日志.jsonl"), fields)

    def whitelist_state(self, fm, manifest, cur_hash, folder):
        base = {"state": "unmarked", "scopes": [], "mark_id": None, "bound_content_hash": None, "marked_at": None}
        block = fm.get("whitelist")
        if not block:
            return base
        if not isinstance(block, dict) or not block.get("mark_id") or not isinstance(block.get("scopes"), list):
            return {**base, "state": "pending", "mark_id": (block or {}).get("mark_id") if isinstance(block, dict) else None}
        mirror = (manifest or {}).get("whitelist") or {}
        if mirror.get("mark_id") != block.get("mark_id") or list(mirror.get("scopes") or []) != list(block.get("scopes") or []):
            return {**base, "state": "pending", "mark_id": block.get("mark_id")}
        evs, path = self._events(folder)
        if not evs or not self._chain_ok(evs):
            return {**base, "state": "pending", "mark_id": block.get("mark_id")}
        last = None
        for ev in reversed(evs):
            if ev.get("action") in ("whitelist_set", "whitelist_clear"):
                last = ev
                break
        if not last or last.get("action") != "whitelist_set" or (last.get("detail") or {}).get("mark_id") != block.get("mark_id"):
            return {**base, "state": "pending", "mark_id": block.get("mark_id")}
        scopes = [s for s in block.get("scopes") or [] if s in PURPOSES]
        res = {**base, "scopes": scopes, "mark_id": block.get("mark_id"),
               "bound_content_hash": block.get("bound_content_hash"), "marked_at": block.get("marked_at")}
        if block.get("bound_content_hash") != cur_hash:
            res["state"] = "stale"
        else:
            res["state"] = "active"
        return res

    def get_item(self, item_id, ctx=None):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if not fm.get("id") or not fm.get("title"):
            raise ApiError("bad_markdown", "正文.md 缺少 id 或 title", 500)
        cur = content_hash(fm, body)
        wl = self.whitelist_state(fm, manifest, cur, folder)
        lib_id, lib_name = self._lib_of_path(folder, ctx)
        eff = self.effective_egress(lib_id, (ctx or {}).get("reg"), ctx)
        wl["library_blocked"] = eff["mode"] != "standard"
        src = fm.get("source")
        return {"id": fm["id"], "title": fm["title"], "type": fm.get("type") or "note",
                "source": src if isinstance(src, dict) else None,
                "category": fm.get("category", ""), "topic": fm.get("topic", ""),
                "tags": fm.get("tags", []), "version": fm.get("version", 1), "created": fm.get("created"),
                "updated": fm.get("updated"), "content_hash": cur, "body": body,
                "library_id": lib_id, "library_name": lib_name, "library_mode": eff["mode"],
                "whitelist": wl, "folder": os.path.relpath(folder, self.root).replace("\\", "/")}

    def list_items(self, lib_id=None, limit=500):
        reg = self._registry()
        if not lib_id:
            lib_id = reg.get("current_library_id")
        try:
            limit = max(1, min(int(limit), 2000))
        except (TypeError, ValueError):
            limit = 500
        rows = self.db.execute("SELECT id FROM docs WHERE library_id=? ORDER BY updated DESC LIMIT ?", (lib_id or "", limit)).fetchall()
        ctx = {"reg": reg}   # 同一请求内缓存库信息与策略判定，避免逐条重复读盘
        out = []
        for (iid,) in rows:
            try:
                it = self.get_item(iid, ctx=ctx)
            except (ApiError, OSError, sqlite3.Error):
                continue
            out.append({k: it[k] for k in ("id", "title", "type", "source", "category", "topic", "tags", "version", "updated", "whitelist", "library_id")})
        return out

    @staticmethod
    def _norm_source(source):
        """来源记录：{kind, label, url?, site?, author?, published_at?, captured_at?}。"""
        if source is None:
            return None
        if not isinstance(source, dict):
            raise ApiError("bad_source", "source 必须是对象", 400)
        kind = str(source.get("kind") or "").strip()
        if kind not in SOURCE_KINDS:
            raise ApiError("bad_source", "source.kind 只能是 file / url / note / web", 400)
        out = {"kind": kind}
        label = str(source.get("label") or "").strip()[:120]
        url = str(source.get("url") or "").strip()
        if url:
            if len(url) > 2048 or not re.match(r"^https?://", url, re.I):
                raise ApiError("bad_source", "source.url 必须是 http/https 完整地址", 400)
            out["url"] = url
            label = label or url[:120]
        if not label:
            raise ApiError("bad_source", "source.label 必填", 400)
        out["label"] = label
        for k in ("site", "author", "published_at", "captured_at"):
            v = source.get(k)
            if v not in (None, ""):
                out[k] = str(v).strip()[:120 if k in ("site", "author") else 40]
        return out

    @staticmethod
    def _norm_extras(extras):
        """附属文件：只允许写入 扩展/ 或 附件/ 目录，防止路径穿越。"""
        if not extras:
            return []
        if not isinstance(extras, dict):
            raise ApiError("bad_extras", "extras 必须是 {相对路径: 内容} 对象", 400)
        out = []
        for rel, data in extras.items():
            rel = str(rel or "").replace("\\", "/").lstrip("/")
            parts = [p for p in rel.split("/") if p]
            if len(parts) < 2 or parts[0] not in EXTRA_DIRS or any(p in (".", "..") for p in parts) or ":" in rel:
                raise ApiError("bad_extras", "附属文件只能写入 扩展/ 或 附件/ 目录", 400)
            if isinstance(data, str):
                data = data.encode("utf-8")
            elif isinstance(data, (bytes, bytearray)):
                data = bytes(data)
            else:
                raise ApiError("bad_extras", "附属文件内容必须是字符串或字节", 400)
            out.append(("/".join(parts), data))
        return out

    def create_item(self, lib_id, title, body, category="", topic="", tags=None,
                    type=None, source=None, extras=None, event_action=None, event_detail=None):
        title = ("" if title is None else str(title)).strip()
        category = ("" if category is None else str(category)).strip()
        topic = ("" if topic is None else str(topic)).strip()
        if not title:
            raise ApiError("title_required", "标题必填", 400)
        if not topic:
            raise ApiError("topic_required", "主题必填（决策 45-B：导入时必填主题）", 400)
        body = "" if body is None else body
        if not isinstance(body, str):
            raise ApiError("bad_body", "正文必须是字符串", 400)
        reg = self._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        lib_dir = os.path.join(self.root, *entry["path"].split("/"))
        ts = now_iso()
        tags = norm_tags(tags)
        source_n = self._norm_source(source)
        extra_files = self._norm_extras(extras)
        fm = {"id": "", "title": title, "created": ts, "updated": ts, "category": category,
              "topic": topic, "tags": tags, "version": 1}
        if type:
            fm["type"] = str(type).strip()
        if source_n:
            fm["source"] = source_n
        self._next_item_id(lib_dir, entry["name"], fm)
        h = content_hash(fm, body)
        fm["content_hash"] = h
        final = self._item_dir(lib_dir, entry["name"], fm)
        tmp = os.path.join(self.root, "临时", fm["id"])
        try:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp)
            for sub in ("版本", "附件", "扩展"):
                os.makedirs(os.path.join(tmp, sub), exist_ok=True)
            md = dump_md(fm, body)
            write_text_atomic(os.path.join(tmp, "正文.md"), md)
            write_text_atomic(os.path.join(tmp, "版本", "v0001.md"), md)
            for rel, data in extra_files:
                p = os.path.join(tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            manifest = {"schema_version": SCHEMA_ITEM, "id": fm["id"], "title": title, "version": 1, "content_hash": h,
                        "created": ts, "updated": ts, "category": fm["category"], "topic": fm["topic"], "tags": tags,
                        "type": fm.get("type") or "note", "source": source_n,
                        "whitelist": None, "log_head": None}
            write_json_atomic(os.path.join(tmp, "清单.json"), manifest)
            ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"), {"action": "create", "detail": {"title": title}})
            if event_action:
                ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"),
                                          {"action": str(event_action), "detail": event_detail or {}})
            manifest["log_head"] = ev["event_hash"]
            write_json_atomic(os.path.join(tmp, "清单.json"), manifest)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            shutil.move(tmp, final)
        except Exception:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)   # 失败不留半成品
            raise
        self._index_put(lib_id, fm, body, os.path.relpath(final, self.root).replace("\\", "/"))
        self.log("item_create", f"新建条目「{title}」", {"item_id": fm["id"], "library_id": lib_id})
        return self.get_item(fm["id"])

    def update_item(self, item_id, fields, expected_version=None):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if expected_version is not None:
            try:
                exp = int(expected_version)
            except (TypeError, ValueError):
                raise ApiError("bad_request", "expected_version 必须为整数", 400)
            if exp != int(fm.get("version", 1)):
                raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
        lib_id, _ = self._lib_of_path(folder)
        reg = self._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        lib_dir = os.path.join(self.root, *entry["path"].split("/"))
        old_folder = folder
        for k in ("title", "category", "topic"):
            if k in fields and fields[k] is not None:
                fm[k] = str(fields[k]).strip()
        if "tags" in fields and fields["tags"] is not None:
            fm["tags"] = norm_tags(fields["tags"])
        if "body" in fields and fields["body"] is not None:
            if not isinstance(fields["body"], str):
                raise ApiError("bad_body", "正文必须是字符串", 400)
            body = fields["body"]
        if not fm.get("title"):
            raise ApiError("title_required", "标题必填", 400)
        if not fm.get("topic"):
            raise ApiError("topic_required", "主题必填", 400)
        fm["version"] = int(fm.get("version", 1)) + 1
        fm["updated"] = now_iso()
        new_hash = content_hash(fm, body)
        fm["content_hash"] = new_hash
        target = self._item_dir(lib_dir, entry["name"], fm)
        md = dump_md(fm, body)
        write_text_atomic(os.path.join(folder, "正文.md"), md)
        write_text_atomic(os.path.join(folder, "版本", f"v{fm['version']:04d}.md"), md)
        manifest.update({"title": fm["title"], "category": fm.get("category", ""), "topic": fm.get("topic", ""),
                         "tags": fm.get("tags", []), "version": fm["version"], "updated": fm["updated"], "content_hash": new_hash})
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self._item_event(folder, "edit", {"version": fm["version"]})
        if os.path.normcase(target) != os.path.normcase(old_folder):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.move(old_folder, target)
            folder = target
        self._index_put(lib_id, fm, body, os.path.relpath(folder, self.root).replace("\\", "/"))
        self.log("item_edit", f"编辑条目「{fm['title']}」到 v{fm['version']}", {"item_id": item_id, "version": fm["version"]})
        return self.get_item(item_id)

    # ---- 白名单 ----
    def mark_whitelist(self, item_id, scopes, reason=""):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        scopes = scopes if isinstance(scopes, (list, tuple)) else ([scopes] if isinstance(scopes, str) else [])
        seen = set()
        clean = []
        for s in (scopes or ["ai_analysis", "summary_external"]):
            if s in PURPOSES and s not in seen:
                seen.add(s); clean.append(s)
        scopes = clean
        if not scopes:
            raise ApiError("bad_scopes", "至少选择一个受信任范围（ai_analysis / summary_external）", 400)
        cur = content_hash(fm, body)
        if fm.get("content_hash") and fm.get("content_hash") != cur:
            fm["content_hash"] = cur
        mark_id = "wl_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + rand_code()
        ts = now_iso()
        block = {"mark_id": mark_id, "scopes": scopes, "bound_content_hash": cur, "marked_at": ts,
                 "marked_by": "human:owner", "policy_version": WHITELIST_POLICY}
        if reason:
            block["reason"] = str(reason)[:100]
        fm["whitelist"] = block
        write_text_atomic(os.path.join(folder, "正文.md"), dump_md(fm, body))
        manifest["whitelist"] = {"mark_id": mark_id, "scopes": scopes, "bound_content_hash": cur, "marked_at": ts}
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        ev = self._item_event(folder, "whitelist_set", {"mark_id": mark_id, "scopes": scopes, "bound_content_hash": cur})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self.log("whitelist_mark", f"条目加入白名单（{'、'.join(scopes)}）", {"item_id": item_id, "mark_id": mark_id, "scopes": scopes})
        return self.get_item(item_id)

    def clear_whitelist(self, item_id):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if not fm.get("whitelist"):
            raise ApiError("not_whitelisted", "该条目未标记白名单", 400)
        old_id = fm["whitelist"].get("mark_id")
        fm.pop("whitelist", None)
        write_text_atomic(os.path.join(folder, "正文.md"), dump_md(fm, body))
        manifest["whitelist"] = None
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        ev = self._item_event(folder, "whitelist_clear", {"mark_id": old_id})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self.log("whitelist_unmark", "条目移出白名单", {"item_id": item_id, "mark_id": old_id})
        return self.get_item(item_id)

    # ---- 检索 ----
    def search(self, q, lib_id=None, limit=50):
        q = (q or "").strip()
        reg = self._registry()
        if not lib_id:
            lib_id = reg.get("current_library_id")
        if not q:
            return []
        try:
            limit = max(1, min(int(limit), 200))
        except (TypeError, ValueError):
            limit = 50
        rows = []
        if len(q) >= 3:
            fq = '"' + q.replace('"', '""') + '"'
            try:
                cur = self.db.execute(
                    "SELECT d.id, d.title, d.category, d.topic, d.version, d.updated, snippet(docs_fts, 2, '⟦', '⟧', '…', 14) "
                    "FROM docs_fts JOIN docs d ON d.id = docs_fts.id "
                    "WHERE docs_fts MATCH ? AND d.library_id = ? LIMIT ?",
                    (fq, lib_id or "", limit))
                rows = [{"id": r[0], "title": r[1], "category": r[2], "topic": r[3], "version": r[4],
                         "updated": r[5], "snippet": r[6] or ""} for r in cur.fetchall()]
            except sqlite3.Error:
                rows = []
        if not rows:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            cur = self.db.execute(
                "SELECT id,title,category,topic,version,updated,substr(body, max(1,instr(body,?)-30), 140) FROM docs "
                "WHERE library_id=? AND (title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\') LIMIT ?",
                (q, lib_id or "", like, like, like, limit))
            rows = [{"id": r[0], "title": r[1], "category": r[2], "topic": r[3], "version": r[4],
                     "updated": r[5], "snippet": (r[6] or "").replace("\n", " ")} for r in cur.fetchall()]
        if lib_id:
            self.log("search", f"检索「{q}」命中 {len(rows)} 条", {"q": q, "hits": len(rows), "library_id": lib_id})
        return rows

    # ---- 出站判定（MVP：本地判定，不存在任何真实外部调用） ----
    def check_egress(self, lib_id, item_ids, purpose, dry=True):
        lib_id = lib_id or self.current_library()
        item_ids = self._norm_ids(item_ids)
        eff = self.effective_egress(lib_id)
        base = {"library_id": lib_id, "effective_mode": eff["mode"], "policy_verified": eff["verified"],
                "purpose": purpose, "network": "none", "note": "v0.1.0 未接入任何真实外部引擎；本接口只做出站判定"}
        if eff["mode"] != "standard":
            self.log("egress_blocked", "出站被拒绝：当前库为敏感库", {"library_id": lib_id, "reason": "library_sensitive", "item_ids": item_ids})
            return {**base, "allowed": False, "reason": "library_sensitive", "items": []}
        if purpose not in PURPOSES:
            return {**base, "allowed": False, "reason": "invalid_purpose", "items": []}
        items = []
        allowed = True
        for iid in item_ids:
            try:
                it = self.get_item(iid)
            except (ApiError, OSError):
                items.append({"id": iid, "ok": False, "reason": "item_not_found"}); allowed = False; continue
            wl = it["whitelist"]
            if it["library_id"] != lib_id:
                items.append({"id": iid, "ok": False, "reason": "item_not_in_library"}); allowed = False
            elif wl["state"] != "active":
                reason = "whitelist_" + wl["state"]
                items.append({"id": iid, "ok": False, "reason": reason}); allowed = False
            elif purpose not in wl["scopes"]:
                items.append({"id": iid, "ok": False, "reason": "scope_mismatch"}); allowed = False
            else:
                items.append({"id": iid, "ok": True, "reason": "ok", "mark_id": wl["mark_id"]})
        if allowed:
            self.log("egress_allowed", f"出站判定通过（{purpose}，{len(items)} 条）", {"library_id": lib_id, "purpose": purpose, "item_ids": item_ids})
            return {**base, "allowed": True, "reason": "allowed_local_simulation", "items": items}
        self.log("egress_blocked", "出站被拒绝：白名单未生效", {"library_id": lib_id, "purpose": purpose, "item_ids": item_ids})
        return {**base, "allowed": False, "reason": "whitelist_not_effective", "items": items}

    @staticmethod
    def _norm_ids(item_ids):
        if item_ids is None:
            return []
        if isinstance(item_ids, str):
            item_ids = [x.strip() for x in item_ids.split(",") if x.strip()]
        if not isinstance(item_ids, (list, tuple)):
            raise ApiError("bad_request", "item_ids 必须是条目 id 数组", 400)
        if len(item_ids) > 200:
            raise ApiError("bad_request", "item_ids 数量过多（上限 200）", 400)
        return [str(x) for x in item_ids if x is not None and str(x).strip()]

    # ---- 新建内容自动检索入口用 ----
    def stats(self):
        reg = self._registry()
        return {"libraries": len(reg.get("libraries", [])), "current_library_id": reg.get("current_library_id"),
                "items": self.db.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
                "log_chain": self._verify_chain_cached(self.log_path)}
