# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟内核：库/条目/白名单/出站判定/全文索引/哈希链日志（文件即真源）。

v0.2.0 相对 v0.1.0 的内核增量：
  · 进程内写锁收进 Core.lock（替代 main.py 全局 LOCK），便于 FastAPI 线程池与抓取服务共用
  · 条目 frontmatter 新增可选 `type`（note / web / file …）与 `source`（来源记录）
  · create_item 支持 extras（写入 扩展/ 或 附件/ 的附属文件）与附加条目事件（如 capture）
  · 设置读写（设置/设置.json）：当前仅 outbound_enabled（出站网络请求总开关，默认关）
  其余行为与 v0.1.0 完全兼容。
"""
import os, re, json, hashlib, sqlite3, shutil, secrets, string, threading, time
from collections import deque
from datetime import datetime
from urllib.parse import urlsplit

from errors import ApiError

try:
    from services import secret_store
except Exception:                                  # 极端情况下（单文件拷贝）退回原样读写密钥
    secret_store = None

# v0.30.0：敏感设置字段 → 落盘只写 `<字段>_enc`（Windows DPAPI 密文），不再写明文
SECRET_SETTING_FIELDS = ("ai_api_key", "steward_ai_api_key")


def _protect_secret(value):
    text = "" if value is None else str(value)
    if not text or secret_store is None:
        return ""
    try:
        return secret_store.protect(text)
    except Exception:
        return ""


def _unprotect_secret(stored):
    if secret_store is None or not isinstance(stored, str) or not stored:
        return ""
    try:
        return secret_store.unprotect(stored)
    except Exception:
        return ""

SCHEMA_LIB = "3.1"
SCHEMA_ITEM = "2.1"
POLICY_VERSION = "library-egress@1.0.0"
WHITELIST_POLICY = "whitelist-protect@1.0.0"      # v0.3 起：白名单 = 受软件保护（scopes 固定 protect）
PURPOSES = ("ai_analysis", "summary_external")    # 外部用途（仅用于判定与记录；受保护条目一律不参与）
PROTECT_SCOPE = "protect"
SEC_LEVELS = ("public", "internal", "private", "confidential")
SEC_LEVEL_LABEL = {"public": "公开", "internal": "内部", "private": "私密", "confidential": "机密"}
SENSITIVE_VAULT_NAME = "敏感资料库"               # 私密 / 机密条目自动归入的敏感库（缺失时自动创建）
GENESIS = "genesis"
SOURCE_KINDS = ("file", "url", "note", "web", "clipboard", "ai")
DEFAULT_SETTINGS = {"outbound_enabled": False}

# v0.58：哈希链日志的追加（读尾事件 → 算哈希 → 追加）必须串行，否则并发写入会撞 seq / prev_hash
_LOG_CHAIN_LOCK = threading.RLock()
AI_PROVIDERS = ("deepseek", "openai_compatible", "mock")
AI_DEFAULTS = {
    "ai_enabled": False,
    "ai_provider": "deepseek",
    "ai_base_url": "https://api.deepseek.com",
    "ai_model": "deepseek-chat",
    "ai_api_key": "",
}
# 视觉模型（v0.21.0 · 图文总结（精读））：只接本机 Ollama，不走云端；与上面的 DeepSeek 文字分析配置互不影响。
VISION_PROVIDERS = ("ollama",)
VISION_DEFAULTS = {
    "vision_enabled": False,
    "vision_provider": "ollama",
    "vision_base_url": "http://127.0.0.1:11434",
    "vision_model": "qwen2.5vl:7b",
    "vision_timeout": 300,
    "vision_writer": "auto",   # 文字归纳（复盘 + 归纳）用谁写：auto=有可用文字模型（DeepSeek）就用它 / local=只用本地视觉模型
}
# 下载文件设置（v0.28.9 · 全局参数；附件区齿轮弹窗与设置页共用同一份）：
#   download_mode：ask=每次弹系统「另存为」/ folder=直接保存到 download_dir（留空=系统默认下载文件夹）
#   download_conflict：rename=同名自动加 (1)(2)… / overwrite=覆盖同名文件
#   download_open：下载完成后打开所在文件夹
DOWNLOAD_MODES = ("ask", "folder")
DOWNLOAD_CONFLICTS = ("rename", "overwrite")
DOWNLOAD_DEFAULTS = {
    "download_mode": "ask",
    "download_dir": "",
    "download_conflict": "rename",
    "download_open": False,
}
# 故障自动处理（v0.29.0 · 故障处理窗口「自动处理」开关）：
#   fault_auto_fix：true=检测到未解决故障后自动发送给智能体处理；false=只在手动点「发送给…」时处理
#   fault_auto_provider：自动处理交给谁：deepseek=自动修复并登记解决方法 / workbuddy=生成任务单（半自动）
FAULT_PROVIDERS = ("deepseek", "workbuddy")
FAULT_DEFAULTS = {
    "fault_auto_fix": False,
    "fault_auto_provider": "deepseek",
}
# 智能管家 AI 大模型接入（v0.30.1 · 设置页独立一节，仅用于活知识「待我定夺 › 管家代管」）：
# 与 AI_DEFAULTS（AI 智能分析）和 VISION_DEFAULTS（视觉模型）完全分开保存、互不读取、互不覆盖；
# 改这里不会动到其它 AI 的配置，其它 AI 的开关/密钥也不会接管管家。每日 token 上限单独计。
STEWARD_AI_DEFAULTS = {
    "steward_ai_enabled": False,
    "steward_ai_provider": "deepseek",
    "steward_ai_base_url": "https://api.deepseek.com",
    "steward_ai_model": "deepseek-chat",
    "steward_ai_api_key": "",
    "steward_ai_daily_budget": 40000,
}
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
        # v0.20.6：Windows 下刚写出的 tmp 可能被杀软 / 索引器短暂占用，os.replace 报 WinError 5；短暂重试即可
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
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
        try:
            val = json.loads(s)
            if isinstance(val, list):
                return val
        except (TypeError, ValueError):
            pass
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
    order = ["id", "title", "type", "security_level", "created", "updated", "category", "topic", "tags", "version", "content_hash"]
    for k in order:
        if k in fm and fm[k] is not None and fm[k] != "":
            lines.append(f"{k}: {_yaml_scalar(fm[k])}")
    # 可选软归档元数据：旧数据没有这些字段，旧客户端可忽略；正文与版本照常保留。
    for k in ("archived", "archived_at", "archived_by", "archive_reason", "archive_expected_version"):
        if k in fm and fm[k] not in (None, ""):
            lines.append(f"{k}: {_yaml_scalar(fm[k])}")
    src = fm.get("source")
    if isinstance(src, dict) and src:
        lines.append("source:")
        for k in ("kind", "label", "url", "site", "author", "published_at", "captured_at", "via", "plugin_device"):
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


_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | \
    {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def clean_title(title, n=24):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title or "").strip().rstrip(". ")
    if t.split(".", 1)[0].rstrip(" ").upper() in _WINDOWS_RESERVED:
        t = "_" + t
    return (t[:n] or "未命名").strip()


def strict_int(v):
    """严格整数解析：整数 / 值为整数的浮点 / 纯整数字符串 → int；布尔、小数、非数字 → None。

    用于 expected_version 这类「版本号必须精确」的入参，避免 true→1、1.5→1 被误判为合法版本。"""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else None
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+\s*", v):
        return int(v)
    return None


# ---------------- 元素（混合内容按章节拆分后的子条目，v0.4 起） ----------------

EL_TYPE_CN = {"text": "文字", "code": "代码", "image": "图片", "table": "表格",
              "link": "链接", "file": "文件", "video": "视频", "audio": "音频"}
_EL_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_el_id():
    """元素 ID：el_ + 8 位 Crockford Base32 随机码（避免多端/重试撞号，全局唯一）。"""
    return "el_" + "".join(secrets.choice(_EL_ALPHABET) for _ in range(8))


def dump_element_md(el):
    """元素 内容.md：YAML 元信息 + 可读正文（对齐《外部采集与混合内容拆分设计方案》§9.4 的 M3 子集）。"""
    lines = ["---", 'schema_version: "3.1"', f"el_id: {el['el_id']}", f"parent_id: {el['parent_id']}",
             f"type: {el['type']}", f"order: {el['order']}", f"title: {_yaml_scalar(el.get('title') or '')}"]
    if el.get("language"):
        lines.append(f"language: {_yaml_scalar(el['language'])}")
    if el.get("tags"):
        lines.append(f"tags: {_yaml_scalar(el['tags'])}")
    if el.get("created_at"):
        lines.append(f"created_at: {_yaml_scalar(el['created_at'])}")
    if el.get("updated_at"):
        lines.append(f"updated_at: {_yaml_scalar(el['updated_at'])}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + (el.get("body") or "").rstrip("\n") + "\n"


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
        # v0.30.0：旧版明文密钥就地迁移为 DPAPI 密文（失败不影响启动）
        try:
            self._migrate_plaintext_secrets()
        except Exception:
            pass
        self.db_path = os.path.join(self.root, "索引", "全文", "ft.sqlite")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        # v0.58：busy timeout 从默认 5 秒放宽到 15 秒，减少多进程/并发写入时偶发 "database is locked"
        self.db = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, library_id TEXT, title TEXT, body TEXT, tags TEXT, category TEXT, topic TEXT, version INTEGER, path TEXT, updated TEXT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(id UNINDEXED, title, body, tags, tokenize='trigram')")
        self.db.execute("CREATE TABLE IF NOT EXISTS elements(el_id TEXT PRIMARY KEY, parent_id TEXT, library_id TEXT, order_no INTEGER, type TEXT, title TEXT, body TEXT, path TEXT, updated TEXT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS elements_fts USING fts5(el_id UNINDEXED, parent_id UNINDEXED, title, body, tokenize='trigram')")
        self.db.commit()
        self._chain_cache = {}

    def close(self):
        try:
            self.db.close()
        except Exception:
            pass

    # ---- 设置（设置/设置.json） ----
    @staticmethod
    def mask_key(key):
        k = str(key or "")
        if not k:
            return ""
        if len(k) <= 8:
            return "*" * len(k)
        return k[:3] + "****" + k[-4:]

    def _read_settings_raw(self):
        """内部读取完整设置（含原始 API Key）；缺失或损坏时回落到默认值。"""
        data = read_json(self.settings_path, None)
        out = {**DEFAULT_SETTINGS, **AI_DEFAULTS, **VISION_DEFAULTS, **DOWNLOAD_DEFAULTS, **FAULT_DEFAULTS, **STEWARD_AI_DEFAULTS}
        if isinstance(data, dict):
            for k in DEFAULT_SETTINGS:
                if isinstance(data.get(k), bool):
                    out[k] = data[k]
            if isinstance(data.get("ai_enabled"), bool):
                out["ai_enabled"] = data["ai_enabled"]
            prov = data.get("ai_provider")
            if isinstance(prov, str) and prov in AI_PROVIDERS:
                out["ai_provider"] = prov
            for k in ("ai_base_url", "ai_model", "ai_api_key"):
                v = data.get(k)
                if isinstance(v, str):
                    out[k] = v
            # v0.21.0：视觉模型（本地 Ollama）配置
            if isinstance(data.get("vision_enabled"), bool):
                out["vision_enabled"] = data["vision_enabled"]
            vprov = data.get("vision_provider")
            if isinstance(vprov, str) and vprov in VISION_PROVIDERS:
                out["vision_provider"] = vprov
            for k in ("vision_base_url", "vision_model"):
                v = data.get(k)
                if isinstance(v, str) and v.strip():
                    out[k] = v
            vt = data.get("vision_timeout")
            if isinstance(vt, int) and not isinstance(vt, bool) and 30 <= vt <= 600:
                out["vision_timeout"] = vt
            vw = data.get("vision_writer")
            if isinstance(vw, str) and vw in ("auto", "local"):
                out["vision_writer"] = vw
            # v0.28.9：下载文件设置（全局参数）
            if isinstance(data.get("download_mode"), str) and data["download_mode"] in DOWNLOAD_MODES:
                out["download_mode"] = data["download_mode"]
            if isinstance(data.get("download_dir"), str):
                out["download_dir"] = data["download_dir"][:500]
            if isinstance(data.get("download_conflict"), str) and data["download_conflict"] in DOWNLOAD_CONFLICTS:
                out["download_conflict"] = data["download_conflict"]
            if isinstance(data.get("download_open"), bool):
                out["download_open"] = data["download_open"]
            # v0.29.0：故障自动处理设置
            if isinstance(data.get("fault_auto_fix"), bool):
                out["fault_auto_fix"] = data["fault_auto_fix"]
            if isinstance(data.get("fault_auto_provider"), str) and data["fault_auto_provider"] in FAULT_PROVIDERS:
                out["fault_auto_provider"] = data["fault_auto_provider"]
            # v0.30.1：智能管家 AI 大模型接入（独立配置，仅管家代管使用）
            if isinstance(data.get("steward_ai_enabled"), bool):
                out["steward_ai_enabled"] = data["steward_ai_enabled"]
            sprov = data.get("steward_ai_provider")
            if isinstance(sprov, str) and sprov in AI_PROVIDERS:
                out["steward_ai_provider"] = sprov
            for k in ("steward_ai_base_url", "steward_ai_model", "steward_ai_api_key"):
                v = data.get(k)
                if isinstance(v, str):
                    out[k] = v
            sb = data.get("steward_ai_daily_budget")
            if isinstance(sb, int) and not isinstance(sb, bool) and 0 <= sb <= 10000000:
                out["steward_ai_daily_budget"] = sb
            if isinstance(data.get("updated_at"), str):
                out["updated_at"] = data["updated_at"]
            # v0.30.0：密钥落盘只存 `<字段>_enc`（DPAPI 密文）。有密文以密文为准（旧明文仍兼容读取，
            # 下次保存时迁移为密文）；密文解不开（换电脑 / 换账户）按「未配置」处理。
            for sk in SECRET_SETTING_FIELDS:
                enc = data.get(sk + "_enc")
                if isinstance(enc, str) and enc:
                    out[sk] = _unprotect_secret(enc)
        return out

    def _migrate_plaintext_secrets(self):
        """v0.30.0：启动时把 config 里残留的明文 API Key 迁移为 DPAPI 密文（只改存储，不改值）。"""
        data = read_json(self.settings_path, None)
        if not isinstance(data, dict):
            return False
        changed = False
        for sk in SECRET_SETTING_FIELDS:
            if sk in data:
                plain = data.get(sk)
                if isinstance(plain, str) and plain and not data.get(sk + "_enc"):
                    data[sk + "_enc"] = _protect_secret(plain)
                data.pop(sk, None)
                changed = True
        if changed:
            try:
                write_json_atomic(self.settings_path, data)
            except OSError:
                return False
        return changed

    def get_settings(self):
        """公开读取设置：不回传原始 API Key（只给是否已设置 + 脱敏串）。"""
        raw = self._read_settings_raw()
        out = {k: raw[k] for k in ("outbound_enabled", "ai_enabled", "ai_provider", "ai_base_url", "ai_model")}
        out["ai_api_key_set"] = bool(raw.get("ai_api_key"))
        out["ai_api_key_masked"] = self.mask_key(raw.get("ai_api_key"))
        for k in VISION_DEFAULTS:
            out[k] = raw.get(k, VISION_DEFAULTS[k])
        for k in DOWNLOAD_DEFAULTS:
            out[k] = raw.get(k, DOWNLOAD_DEFAULTS[k])
        for k in FAULT_DEFAULTS:
            out[k] = raw.get(k, FAULT_DEFAULTS[k])
        for k in ("steward_ai_enabled", "steward_ai_provider", "steward_ai_base_url", "steward_ai_model", "steward_ai_daily_budget"):
            out[k] = raw.get(k, STEWARD_AI_DEFAULTS[k])
        out["steward_ai_api_key_set"] = bool(raw.get("steward_ai_api_key"))
        out["steward_ai_api_key_masked"] = self.mask_key(raw.get("steward_ai_api_key"))
        if isinstance(raw.get("updated_at"), str):
            out["updated_at"] = raw["updated_at"]
        return out

    def get_ai_config(self):
        """供 services/ai_gateway 使用：含原始 API Key 的内部配置（不得直接回传前端/日志）。"""
        raw = self._read_settings_raw()
        out = {k: raw.get(k, v) for k, v in AI_DEFAULTS.items()}
        out["outbound_enabled"] = bool(raw.get("outbound_enabled"))
        return out

    def get_steward_ai_config(self):
        """供活知识网关的「智能管家」档案使用：与 get_ai_config 完全独立的一套大模型接入配置。
        含原始 API Key，仅内部调用（不得直接回传前端/日志）。"""
        raw = self._read_settings_raw()
        out = {k: raw.get(k, v) for k, v in STEWARD_AI_DEFAULTS.items()}
        out["outbound_enabled"] = bool(raw.get("outbound_enabled"))
        return out

    def get_vision_config(self):
        """供 services/xiao_a 使用：本地视觉模型（Ollama）内部配置（无密钥，可直接读）。"""
        raw = self._read_settings_raw()
        out = {k: raw.get(k, v) for k, v in VISION_DEFAULTS.items()}
        out["outbound_enabled"] = bool(raw.get("outbound_enabled"))
        return out

    def update_settings(self, patch):
        """更新设置：布尔开关 + AI 服务配置（ai_provider/base_url/model/api_key）。
        校验类型与取值；有变化才落盘并写软件日志（日志与返回值均不含原始 API Key）。"""
        if not isinstance(patch, dict):
            raise ApiError("bad_request", "settings 必须是 JSON 对象", 400)
        unknown = [k for k in patch if k not in DEFAULT_SETTINGS and k not in AI_DEFAULTS
                   and k not in VISION_DEFAULTS and k not in DOWNLOAD_DEFAULTS and k not in FAULT_DEFAULTS
                   and k not in STEWARD_AI_DEFAULTS]
        if unknown:
            raise ApiError("bad_request", "未知设置项：" + "、".join(map(str, unknown[:5])), 400)
        cur = self._read_settings_raw()
        changed = []
        for k in DEFAULT_SETTINGS:
            if k in patch:
                v = patch[k]
                if not isinstance(v, bool):
                    raise ApiError("bad_request", f"{k} 必须是 true / false", 400)
                if bool(cur.get(k)) != v:
                    cur[k] = v
                    changed.append(k)
        if "ai_enabled" in patch:
            v = patch["ai_enabled"]
            if not isinstance(v, bool):
                raise ApiError("bad_request", "ai_enabled 必须是 true / false", 400)
            if bool(cur.get("ai_enabled")) != v:
                cur["ai_enabled"] = v
                changed.append("ai_enabled")
        if "ai_provider" in patch:
            v = patch["ai_provider"]
            if not isinstance(v, str) or v.strip() not in AI_PROVIDERS:
                raise ApiError("bad_provider", "ai_provider 只能是 deepseek / openai_compatible / mock", 400)
            v = v.strip()
            if cur.get("ai_provider") != v:
                cur["ai_provider"] = v
                changed.append("ai_provider")
        if "ai_base_url" in patch:
            v = patch["ai_base_url"]
            if v is None:
                v = ""
            if not isinstance(v, str):
                raise ApiError("bad_base_url", "ai_base_url 必须是字符串", 400)
            v = v.strip()
            if not v:
                v = AI_DEFAULTS["ai_base_url"]
            if len(v) > 500 or re.search(r"[\s\x00-\x1f]", v):
                raise ApiError("bad_base_url", "ai_base_url 格式不正确（≤500 字符，不能含空白）", 400)
            u = None
            try:
                u = urlsplit(v)
            except Exception:
                u = None
            if not u or u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
                raise ApiError("bad_base_url", "ai_base_url 必须是 http/https 完整地址，且不能携带账号密码", 400)
            if cur.get("ai_base_url") != v:
                cur["ai_base_url"] = v
                changed.append("ai_base_url")
        if "ai_model" in patch:
            v = patch["ai_model"]
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > 80:
                raise ApiError("bad_request", "ai_model 必须是 1–80 字符的模型名", 400)
            v = v.strip()
            if cur.get("ai_model") != v:
                cur["ai_model"] = v
                changed.append("ai_model")
        if "ai_api_key" in patch:
            v = patch["ai_api_key"]
            if v is not None:
                if not isinstance(v, str):
                    raise ApiError("bad_request", "ai_api_key 必须是字符串", 400)
                v = v.strip()
                if len(v) > 300:
                    raise ApiError("bad_request", "ai_api_key 过长（上限 300 字符）", 400)
                if cur.get("ai_api_key") != v:
                    cur["ai_api_key"] = v
                    changed.append("ai_api_key")
        # ---- v0.21.0 视觉模型（本地 Ollama） ----
        if "vision_enabled" in patch:
            v = patch["vision_enabled"]
            if not isinstance(v, bool):
                raise ApiError("bad_request", "vision_enabled 必须是 true / false", 400)
            if bool(cur.get("vision_enabled")) != v:
                cur["vision_enabled"] = v
                changed.append("vision_enabled")
        if "vision_provider" in patch:
            v = patch["vision_provider"]
            if not isinstance(v, str) or v.strip() not in VISION_PROVIDERS:
                raise ApiError("bad_provider", "vision_provider 目前只支持 ollama（本地视觉模型）", 400)
            v = v.strip()
            if cur.get("vision_provider") != v:
                cur["vision_provider"] = v
                changed.append("vision_provider")
        if "vision_base_url" in patch:
            v = patch["vision_base_url"]
            if v is None:
                v = ""
            if not isinstance(v, str):
                raise ApiError("bad_base_url", "vision_base_url 必须是字符串", 400)
            v = v.strip() or VISION_DEFAULTS["vision_base_url"]
            if len(v) > 500 or re.search(r"[\s\x00-\x1f]", v):
                raise ApiError("bad_base_url", "vision_base_url 格式不正确（≤500 字符，不能含空白）", 400)
            u = None
            try:
                u = urlsplit(v)
            except Exception:
                u = None
            if not u or u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
                raise ApiError("bad_base_url", "vision_base_url 必须是 http/https 完整地址（如 http://127.0.0.1:11434），且不能携带账号密码", 400)
            if cur.get("vision_base_url") != v:
                cur["vision_base_url"] = v
                changed.append("vision_base_url")
        if "vision_model" in patch:
            v = patch["vision_model"]
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > 80:
                raise ApiError("bad_request", "vision_model 必须是 1–80 字符的模型名（如 qwen2.5vl:7b）", 400)
            v = v.strip()
            if cur.get("vision_model") != v:
                cur["vision_model"] = v
                changed.append("vision_model")
        if "vision_timeout" in patch:
            v = patch["vision_timeout"]
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ApiError("bad_request", "vision_timeout 必须是 30–600 的整数（秒）", 400)
            if isinstance(patch["vision_timeout"], bool) or not (30 <= v <= 600):
                raise ApiError("bad_request", "vision_timeout 必须是 30–600 的整数（秒）", 400)
            if int(cur.get("vision_timeout") or 0) != v:
                cur["vision_timeout"] = v
                changed.append("vision_timeout")
        if "vision_writer" in patch:
            v = patch["vision_writer"]
            if v is None:
                v = "auto"
            if not isinstance(v, str) or v.strip() not in ("auto", "local"):
                raise ApiError("bad_request", "vision_writer 只能是 auto（自动：有文字模型就用）或 local（只用本地视觉模型）", 400)
            v = v.strip()
            if cur.get("vision_writer") != v:
                cur["vision_writer"] = v
                changed.append("vision_writer")
        # ---- v0.28.9 下载文件设置（全局参数） ----
        if "download_mode" in patch:
            v = patch["download_mode"]
            if not isinstance(v, str) or v.strip() not in DOWNLOAD_MODES:
                raise ApiError("bad_request", "download_mode 只能是 ask（每次询问保存位置）或 folder（直接保存到指定文件夹）", 400)
            v = v.strip()
            if cur.get("download_mode") != v:
                cur["download_mode"] = v
                changed.append("download_mode")
        if "download_dir" in patch:
            v = patch["download_dir"]
            if v is None:
                v = ""
            if not isinstance(v, str):
                raise ApiError("bad_request", "download_dir 必须是字符串", 400)
            v = v.strip()
            if len(v) > 500 or re.search(r"[\x00-\x1f]", v):
                raise ApiError("bad_request", "download_dir 格式不正确（≤500 字符，不能含控制字符）", 400)
            if cur.get("download_dir") != v:
                cur["download_dir"] = v
                changed.append("download_dir")
        if "download_conflict" in patch:
            v = patch["download_conflict"]
            if not isinstance(v, str) or v.strip() not in DOWNLOAD_CONFLICTS:
                raise ApiError("bad_request", "download_conflict 只能是 rename（同名自动重命名）或 overwrite（覆盖同名文件）", 400)
            v = v.strip()
            if cur.get("download_conflict") != v:
                cur["download_conflict"] = v
                changed.append("download_conflict")
        if "download_open" in patch:
            v = patch["download_open"]
            if not isinstance(v, bool):
                raise ApiError("bad_request", "download_open 必须是 true / false", 400)
            if bool(cur.get("download_open")) != v:
                cur["download_open"] = v
                changed.append("download_open")
        # ---- v0.29.0 故障自动处理（故障处理窗口「自动处理」开关） ----
        if "fault_auto_fix" in patch:
            v = patch["fault_auto_fix"]
            if not isinstance(v, bool):
                raise ApiError("bad_request", "fault_auto_fix 必须是 true / false", 400)
            if bool(cur.get("fault_auto_fix")) != v:
                cur["fault_auto_fix"] = v
                changed.append("fault_auto_fix")
        if "fault_auto_provider" in patch:
            v = patch["fault_auto_provider"]
            if not isinstance(v, str) or v.strip() not in FAULT_PROVIDERS:
                raise ApiError("bad_request", "fault_auto_provider 只能是 deepseek（自动修复）或 workbuddy（生成任务单）", 400)
            v = v.strip()
            if cur.get("fault_auto_provider") != v:
                cur["fault_auto_provider"] = v
                changed.append("fault_auto_provider")
        # ---- v0.30.1 智能管家 AI 大模型接入（独立存储；与 ai_* / vision_* 互不读取、互不覆盖） ----
        if "steward_ai_enabled" in patch:
            v = patch["steward_ai_enabled"]
            if not isinstance(v, bool):
                raise ApiError("bad_request", "steward_ai_enabled 必须是 true / false", 400)
            if bool(cur.get("steward_ai_enabled")) != v:
                cur["steward_ai_enabled"] = v
                changed.append("steward_ai_enabled")
        if "steward_ai_provider" in patch:
            v = patch["steward_ai_provider"]
            if not isinstance(v, str) or v.strip() not in AI_PROVIDERS:
                raise ApiError("bad_provider", "steward_ai_provider 只能是 deepseek / openai_compatible / mock", 400)
            v = v.strip()
            if cur.get("steward_ai_provider") != v:
                cur["steward_ai_provider"] = v
                changed.append("steward_ai_provider")
        if "steward_ai_base_url" in patch:
            v = patch["steward_ai_base_url"]
            if v is None:
                v = ""
            if not isinstance(v, str):
                raise ApiError("bad_base_url", "steward_ai_base_url 必须是字符串", 400)
            v = v.strip()
            if not v:
                v = STEWARD_AI_DEFAULTS["steward_ai_base_url"]
            if len(v) > 500 or re.search(r"[\s\x00-\x1f]", v):
                raise ApiError("bad_base_url", "steward_ai_base_url 格式不正确（≤500 字符，不能含空白）", 400)
            u = None
            try:
                u = urlsplit(v)
            except Exception:
                u = None
            if not u or u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
                raise ApiError("bad_base_url", "steward_ai_base_url 必须是 http/https 完整地址，且不能携带账号密码", 400)
            if cur.get("steward_ai_base_url") != v:
                cur["steward_ai_base_url"] = v
                changed.append("steward_ai_base_url")
        if "steward_ai_model" in patch:
            v = patch["steward_ai_model"]
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > 80:
                raise ApiError("bad_request", "steward_ai_model 必须是 1–80 字符的模型名", 400)
            v = v.strip()
            if cur.get("steward_ai_model") != v:
                cur["steward_ai_model"] = v
                changed.append("steward_ai_model")
        if "steward_ai_api_key" in patch:
            v = patch["steward_ai_api_key"]
            if v is not None:
                if not isinstance(v, str):
                    raise ApiError("bad_request", "steward_ai_api_key 必须是字符串", 400)
                v = v.strip()
                if len(v) > 300:
                    raise ApiError("bad_request", "steward_ai_api_key 过长（上限 300 字符）", 400)
                if cur.get("steward_ai_api_key") != v:
                    cur["steward_ai_api_key"] = v
                    changed.append("steward_ai_api_key")
        if "steward_ai_daily_budget" in patch:
            v = patch["steward_ai_daily_budget"]
            if isinstance(v, bool):
                raise ApiError("bad_request", "steward_ai_daily_budget 必须是 0–10000000 的整数（tokens）", 400)
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ApiError("bad_request", "steward_ai_daily_budget 必须是 0–10000000 的整数（tokens）", 400)
            if v < 0 or v > 10000000:
                raise ApiError("bad_request", "steward_ai_daily_budget 必须是 0–10000000 的整数（tokens）", 400)
            if int(cur.get("steward_ai_daily_budget")) != v:
                cur["steward_ai_daily_budget"] = v
                changed.append("steward_ai_daily_budget")
        if not changed:
            return {k: v for k, v in self.get_settings().items() if k != "updated_at"}
        ts = now_iso()
        out = {k: cur.get(k, v) for k, v in {**DEFAULT_SETTINGS, **AI_DEFAULTS, **VISION_DEFAULTS, **DOWNLOAD_DEFAULTS, **FAULT_DEFAULTS, **STEWARD_AI_DEFAULTS}.items()}
        out["updated_at"] = ts
        disk = dict(out)
        for sk in SECRET_SETTING_FIELDS:          # v0.30.0：密钥只以密文落盘
            val = out.get(sk) or ""
            disk.pop(sk, None)
            disk[sk + "_enc"] = _protect_secret(val) if val else ""
        write_json_atomic(self.settings_path, disk)
        if "outbound_enabled" in changed:
            on = bool(out["outbound_enabled"])
            self.log("ai_switch_on" if on else "ai_switch_off",
                     "开启出站网络请求总开关" if on else "关闭出站网络请求总开关",
                     {"switch": "outbound", "value": on})
        ai_changed = [k for k in changed if k.startswith("ai_")]
        if ai_changed:
            try:
                host = urlsplit(out.get("ai_base_url") or "").hostname or ""
            except Exception:
                host = ""
            self.log("ai_config_update",
                     "更新 AI 服务配置：" + "、".join(("密钥" if k == "ai_api_key" else k) for k in ai_changed),
                     {"keys": ai_changed, "ai_enabled": bool(out.get("ai_enabled")), "provider": out.get("ai_provider"),
                      "model": out.get("ai_model"), "base_url_host": host, "api_key_changed": "ai_api_key" in ai_changed})
        vision_changed = [k for k in changed if k.startswith("vision_")]
        if vision_changed:
            try:
                vhost = urlsplit(out.get("vision_base_url") or "").hostname or ""
            except Exception:
                vhost = ""
            self.log("vision_config_update",
                     "更新视觉模型（本地 Ollama）配置：" + "、".join(vision_changed),
                     {"keys": vision_changed, "vision_enabled": bool(out.get("vision_enabled")),
                      "provider": out.get("vision_provider"), "model": out.get("vision_model"),
                      "base_url_host": vhost, "timeout": out.get("vision_timeout"),
                      "writer": out.get("vision_writer")})
        dl_changed = [k for k in changed if k.startswith("download_")]
        if dl_changed:
            self.log("download_config_update",
                     "更新下载文件设置（全局）：" + "、".join(dl_changed),
                     {"keys": dl_changed, "mode": out.get("download_mode"), "dir": out.get("download_dir"),
                      "conflict": out.get("download_conflict"), "open": bool(out.get("download_open"))})
        fa_changed = [k for k in changed if k.startswith("fault_auto_")]
        if fa_changed:
            self.log("fault_auto_update",
                     "更新故障自动处理设置：" + "、".join(fa_changed),
                     {"keys": fa_changed, "auto_fix": bool(out.get("fault_auto_fix")),
                      "provider": out.get("fault_auto_provider")})
        st_changed = [k for k in changed if k.startswith("steward_ai_")]
        if st_changed:
            try:
                shost = urlsplit(out.get("steward_ai_base_url") or "").hostname or ""
            except Exception:
                shost = ""
            self.log("steward_ai_config_update",
                     "更新智能管家 AI 配置：" + "、".join(("密钥" if k == "steward_ai_api_key" else k) for k in st_changed),
                     {"keys": st_changed, "steward_ai_enabled": bool(out.get("steward_ai_enabled")),
                      "provider": out.get("steward_ai_provider"), "model": out.get("steward_ai_model"),
                      "base_url_host": shost, "api_key_changed": "steward_ai_api_key" in st_changed,
                      "daily_budget": out.get("steward_ai_daily_budget")})
        return {k: v for k, v in self.get_settings().items() if k != "updated_at"}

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
        """从文件尾部向前找最后一条有效事件；单条事件超过 64KiB 时逐步扩大窗口。"""
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
        if size <= 0:
            return None
        try:
            with open(path, "rb") as f:
                pos, buf = size, b""
                while pos > 0:
                    step = min(65536, pos)
                    pos -= step
                    f.seek(pos)
                    buf = f.read(step) + buf
                    data = buf
                    if pos > 0:
                        cut = data.find(b"\n")
                        if cut < 0:
                            continue
                        data = data[cut + 1:]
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
                    if pos == 0:
                        break
        except OSError:
            return None
        return None

    def _append_chained(self, path, fields):
        with _LOG_CHAIN_LOCK:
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
        mirror = entry.get("egress")
        if not isinstance(mirror, dict):
            return {"mode": "sensitive", "raw_mode": mode, "verified": False, "reason": "policy_unverified", "generation": gen}
        h = self.policy_hash(lib_id, mode, gen, upd)
        try:
            mirror_gen = int(mirror.get("generation", -1))
        except (TypeError, ValueError):
            mirror_gen = -1
        if not (mirror.get("mode") == mode and mirror_gen == gen and mirror.get("updated_at") == upd and mirror.get("policy_hash") == h):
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
        if (not name or re.search(r'[\\/:*?"<>|\x00-\x1f]', name) or name in (".", "..")
                or name.endswith(".") or name.split(".", 1)[0].rstrip(" ").upper() in _WINDOWS_RESERVED):
            raise ApiError("bad_library_name", "库名不能为空，且不能包含 \\ / : * ? \" < > |", 400)
        reg = self._registry()
        if any(e["name"] == name for e in reg["libraries"]):
            raise ApiError("library_exists", "同名知识库已存在", 409)
        if mode not in ("standard", "sensitive"):
            raise ApiError("bad_mode", "mode 只能是 standard 或 sensitive", 400)
        if name == SENSITIVE_VAULT_NAME and mode != "sensitive":
            raise ApiError("bad_library_name", "「敏感资料库」为系统保留名称，只能以敏感模式创建", 400)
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
        old_eg = info.get("egress") if isinstance(info.get("egress"), dict) else {}
        if old_eg.get("mode") == mode and eff_before["verified"]:
            raise ApiError("same_mode", "当前已是该策略", 400)
        try:
            old_gen = int(old_eg.get("generation", 0) or 0)
        except (TypeError, ValueError):
            old_gen = 0
        gen = max(old_gen, int(eff_before.get("generation") or 0), 0) + 1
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
        key = clean_title(category.replace("/", "__"), 20)
        existing = {}
        for name in os.listdir(lib_dir):
            m = re.match(r"^(\d{2})_(.+)$", name)
            if os.path.isdir(os.path.join(lib_dir, name)) and m and m.group(1) not in ("99",):
                existing.setdefault(m.group(2), name)
        if key in existing:
            return existing[key]
        used = set()
        for name in os.listdir(lib_dir):
            m = re.match(r"^(\d{2})_", name)
            if m:
                used.add(int(m.group(1)))
        n = 1
        while n in used:
            n += 1
        return f"{n:02d}_{key}"

    def _item_dir(self, lib_dir, lib_name, fm):
        cat = self._category_dir(lib_dir, fm.get("category"))
        topic = clean_title(fm.get("topic") or "通用", 24)
        date = (fm.get("created") or now_iso())[:10].replace("-", "")
        folder = f"{date}_{clean_title(fm.get('title', ''), 24)}__{fm['id']}"
        return os.path.join(lib_dir, cat, topic, folder)

    # ---- 索引 ----
    def _index_put(self, lib_id, fm, body, path, meta=None, commit=True):
        tags = " ".join(fm.get("tags") or [])
        self.db.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (fm["id"], lib_id, fm.get("title", ""), body, tags, fm.get("category", ""),
                         fm.get("topic", ""), int(fm.get("version", 1)), path, fm.get("updated", "")))
        self.db.execute("DELETE FROM docs_fts WHERE id=?", (fm["id"],))
        self.db.execute("INSERT INTO docs_fts(id,title,body,tags) VALUES(?,?,?,?)",
                        (fm["id"], fm.get("title", ""), body, tags))
        if commit:
            self.db.commit()

    def _index_drop(self, item_id, commit=True):
        self.db.execute("DELETE FROM docs WHERE id=?", (item_id,))
        self.db.execute("DELETE FROM docs_fts WHERE id=?", (item_id,))
        self._drop_elements(item_id)
        if commit:
            self.db.commit()

    # ---- 元素索引（与条目索引同构，独立检索） ----
    def _drop_elements(self, parent_id):
        ids = [r[0] for r in self.db.execute("SELECT el_id FROM elements WHERE parent_id=?", (parent_id,)).fetchall()]
        for eid in ids:
            self.db.execute("DELETE FROM elements_fts WHERE el_id=?", (eid,))
        self.db.execute("DELETE FROM elements WHERE parent_id=?", (parent_id,))

    def _index_elements(self, lib_id, parent_id, folder, el_meta, commit=True):
        """重建某父条目的元素索引：读 元素/…/内容.md 正文写入 elements + elements_fts。"""
        self._drop_elements(parent_id)
        for el in el_meta or []:
            rel = str(el.get("path") or "")
            p = os.path.join(folder, *rel.split("/")) if rel else ""
            body_e = ""
            try:
                if p and os.path.isfile(p):
                    with open(p, "r", encoding="utf-8") as f:
                        _, body_e = parse_md(f.read())
            except Exception:
                body_e = ""
            self.db.execute(
                "INSERT OR REPLACE INTO elements(el_id,parent_id,library_id,order_no,type,title,body,path,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                (el.get("el_id"), parent_id, lib_id, int(el.get("order") or 0), el.get("type") or "text",
                 el.get("title") or "", body_e, os.path.relpath(p, self.root).replace("\\", "/") if p else "", ""))
            self.db.execute("INSERT INTO elements_fts(el_id,parent_id,title,body) VALUES(?,?,?,?)",
                            (el.get("el_id"), parent_id, el.get("title") or "", body_e))
        if commit:
            self.db.commit()

    def reindex(self):
        """从磁盘全量重建搜索索引：整轮只提交一次事务（逐条 commit 在 Windows 上每次约 0.26 秒）。"""
        self.db.execute("DELETE FROM docs")
        self.db.execute("DELETE FROM docs_fts")
        self.db.execute("DELETE FROM elements")
        self.db.execute("DELETE FROM elements_fts")
        self.db.commit()
        reg = self._registry()
        try:
            for e in reg.get("libraries", []):
                ldir = os.path.join(self.root, *e["path"].split("/"))
                if not os.path.isdir(ldir):
                    continue
                for dp, dns, fns in os.walk(ldir):
                    if "99_回收站" in dp.replace("\\", "/").split("/"):
                        dns[:] = []            # 回收站里的条目不再进索引（移入回收站 = 摘索引 + 移夹）
                        continue
                    if "正文.md" in fns:
                        p = os.path.join(dp, "正文.md")
                        try:
                            with open(p, "r", encoding="utf-8") as f:
                                fm, body = parse_md(f.read())
                            self._index_put(e["library_id"], fm, body, os.path.relpath(dp, self.root).replace("\\", "/"), commit=False)
                            mf = read_json(os.path.join(dp, "清单.json"), None)
                            if isinstance(mf, dict) and mf.get("elements"):
                                self._index_elements(e["library_id"], fm["id"], dp, mf.get("elements"), commit=False)
                        except Exception:
                            pass
        finally:
            self.db.commit()

    def _path_of(self, item_id):
        row = self.db.execute("SELECT path FROM docs WHERE id=?", (item_id,)).fetchone()
        if row:
            return os.path.join(self.root, *row[0].split("/"))
        for dp, dns, fns in os.walk(os.path.join(self.root, "知识库")):
            if "99_回收站" in dp.replace("\\", "/").split("/"):
                dns[:] = []
                continue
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

    def item_events(self, item_id):
        """M6.8：条目自身的操作日志（哈希链事件，只读）。"""
        folder = self._path_of(item_id)
        evs, _p = self._events(folder)
        out = []
        for e in evs:
            if isinstance(e, dict):
                out.append({"seq": e.get("seq"), "at": e.get("at"), "actor": e.get("actor"),
                            "action": e.get("action"), "detail": e.get("detail") or {},
                            "event_hash": e.get("event_hash")})
        return out

    def _item_event(self, folder, action, detail=None):
        fields = {"action": action}
        if detail is not None:
            fields["detail"] = detail
        return self._append_chained(os.path.join(folder, "操作日志.jsonl"), fields)

    def whitelist_state(self, fm, manifest, cur_hash, folder):
        """白名单 = 受软件保护（v0.3 起）：state != unmarked 即受保护（禁止导出、不被外部 AI 引用）。
        旧数据（scopes 为 ai_analysis / summary_external）一律按受保护处理。"""
        base = {"state": "unmarked", "scopes": [], "mark_id": None, "bound_content_hash": None, "marked_at": None, "protected": False}
        block = fm.get("whitelist")
        if not block:
            return base
        if not isinstance(block, dict) or not block.get("mark_id") or not isinstance(block.get("scopes"), list):
            return {**base, "state": "pending", "protected": True, "mark_id": (block or {}).get("mark_id") if isinstance(block, dict) else None}
        mirror = (manifest or {}).get("whitelist") or {}
        if mirror.get("mark_id") != block.get("mark_id") or list(mirror.get("scopes") or []) != list(block.get("scopes") or []):
            return {**base, "state": "pending", "protected": True, "mark_id": block.get("mark_id")}
        evs, path = self._events(folder)
        if not evs or not self._chain_ok(evs):
            return {**base, "state": "pending", "protected": True, "mark_id": block.get("mark_id")}
        last = None
        for ev in reversed(evs):
            if ev.get("action") in ("whitelist_set", "whitelist_clear"):
                last = ev
                break
        if not last or last.get("action") != "whitelist_set" or (last.get("detail") or {}).get("mark_id") != block.get("mark_id"):
            return {**base, "state": "pending", "protected": True, "mark_id": block.get("mark_id")}
        res = {**base, "scopes": [PROTECT_SCOPE], "protected": True, "mark_id": block.get("mark_id"),
               "bound_content_hash": block.get("bound_content_hash"), "marked_at": block.get("marked_at")}
        if block.get("bound_content_hash") != cur_hash:
            res["state"] = "stale"
        else:
            res["state"] = "active"
        return res

    def get_item(self, item_id, ctx=None, folder=None):
        folder = folder or self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if isinstance(ctx, dict):
            # 同一请求内已读到的条目原始数据（目录 / 头信息 / 正文 / 清单），供列表补齐等后续步骤复用，避免重复读盘
            ctx.setdefault("_items", {})[item_id] = (folder, fm, body, manifest)
        if not fm.get("id") or not fm.get("title"):
            raise ApiError("bad_markdown", "正文.md 缺少 id 或 title", 500)
        cur = content_hash(fm, body)
        wl = self.whitelist_state(fm, manifest, cur, folder)
        lib_id, lib_name = self._lib_of_path(folder, ctx)
        eff = self.effective_egress(lib_id, (ctx or {}).get("reg"), ctx)
        wl["library_blocked"] = False          # 兼容旧字段；受保护语义下白名单在敏感库内同样有效（敏感库本来就禁导出/出网）
        src = fm.get("source")
        lvl = self.security_of(fm)
        exp_blocked = None
        if wl["protected"]:
            exp_blocked = "protected_whitelist"
        elif eff["mode"] != "standard":
            exp_blocked = "library_sensitive"
        return {"id": fm["id"], "title": fm["title"], "type": fm.get("type") or "note",
                "kind": manifest.get("kind") or "single",
                "elements": manifest.get("elements") or [],
                "composition": manifest.get("composition") or None,
                "source": src if isinstance(src, dict) else None,
                "security_level": lvl, "security_label": SEC_LEVEL_LABEL[lvl],
                "protected": bool(wl["protected"]),
                "export_blocked": bool(exp_blocked), "export_blocked_reason": exp_blocked,
                "category": fm.get("category", ""), "topic": fm.get("topic", ""),
                "tags": fm.get("tags", []), "version": fm.get("version", 1), "created": fm.get("created"),
                "updated": fm.get("updated"), "content_hash": cur, "body": body,
                "library_id": lib_id, "library_name": lib_name, "library_mode": eff["mode"],
                "whitelist": wl, "folder": os.path.relpath(folder, self.root).replace("\\", "/"),
                "archived": bool(fm.get("archived")), "archived_at": fm.get("archived_at"),
                "archived_by": fm.get("archived_by"), "archive_reason": fm.get("archive_reason")}

    def _is_archived(self, item_id):
        """软归档是正交生命周期标记，不改变原目录与版本链。"""
        try:
            folder = self._path_of(item_id)
            manifest = read_json(os.path.join(folder, "清单.json"), {}) or {}
            if "archived" in manifest:
                return bool(manifest.get("archived"))
            fm, _, _ = self._read_item(folder)
            return bool(fm.get("archived"))
        except (ApiError, OSError, ValueError):
            return False

    @staticmethod
    def security_of(fm):
        v = fm.get("security_level") if isinstance(fm, dict) else None
        return v if v in SEC_LEVELS else "public"

    @staticmethod
    def norm_security_level(level, default="public"):
        if level is None or level == "":
            return default
        if level not in SEC_LEVELS:
            raise ApiError("bad_security_level", "security_level 只能是 public / internal / private / confidential", 400)
        return level

    def list_items(self, lib_id=None, limit=500, tag=None, security_level=None, ctx=None):
        reg = self._registry()
        if not lib_id:
            lib_id = reg.get("current_library_id")
        try:
            limit = max(1, min(int(limit), 2000))
        except (TypeError, ValueError):
            limit = 500
        q_limit = 2000 if (tag or security_level) else limit
        rows = self.db.execute("SELECT id FROM docs WHERE library_id=? ORDER BY updated DESC LIMIT ?", (lib_id or "", q_limit)).fetchall()
        if ctx is None:
            ctx = {}   # 同一请求内缓存库信息与策略判定，避免逐条重复读盘
        ctx.setdefault("reg", reg)
        out = []
        tf = str(tag).strip().casefold() if tag else None
        for (iid,) in rows:
            try:
                it = self.get_item(iid, ctx=ctx)
            except (ApiError, OSError, sqlite3.Error):
                continue
            if it.get("archived"):
                continue
            if tf and not any(str(t).strip().casefold() == tf for t in (it.get("tags") or [])):
                continue
            if security_level and it.get("security_level") != security_level:
                continue
            out.append({k: it[k] for k in ("id", "title", "type", "source", "category", "topic", "tags", "version", "updated",
                                           "whitelist", "library_id", "security_level", "security_label", "protected")})
            if len(out) >= limit:
                break
        return out

    def find_by_url(self, url):
        """按 source.url 精确查找已入库条目（同 URL 去重提示用）；最近的在前。"""
        if not url:
            return []
        hits = []
        for iid, title, lib_id, relpath, upd in self.db.execute(
                "SELECT id, title, library_id, path, updated FROM docs ORDER BY updated DESC").fetchall():
            folder = os.path.join(self.root, *relpath.split("/"))
            mf = read_json(os.path.join(folder, "清单.json"), None)
            if not isinstance(mf, dict):
                continue
            src = mf.get("source") or {}
            if isinstance(src, dict) and str(src.get("url") or "") == url:
                hits.append({"id": iid, "title": title, "library_id": lib_id,
                             "updated": upd or mf.get("updated"), "captured_at": src.get("captured_at"),
                             "folder": relpath})
        return hits

    @staticmethod
    def _norm_source(source):
        """来源记录：{kind, label, url?, site?, author?, published_at?, captured_at?, via?, plugin_device?}。
        via / plugin_device（v0.9.0）：非网页端静态抓取渠道（如 browser_plugin）与触发设备名。"""
        if source is None:
            return None
        if not isinstance(source, dict):
            raise ApiError("bad_source", "source 必须是对象", 400)
        kind = str(source.get("kind") or "").strip()
        if kind not in SOURCE_KINDS:
            raise ApiError("bad_source", "source.kind 只能是 file / url / note / web / clipboard / ai", 400)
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
        for k in ("site", "author", "published_at", "captured_at", "via", "plugin_device"):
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
            # Windows 文件名规则：不能含 <>:"|?* 与控制字符、不能以点/空格结尾、不能是保留设备名；
            # 这些名称会让落盘 open() 抛 OSError（接口变 500）或被子系统归一化改写路径。
            for p in parts:
                if (p != p.rstrip(" .") or re.search(r'[<>"|?*\x00-\x1f]', p)
                        or p.split(".", 1)[0].rstrip(" ").upper() in _WINDOWS_RESERVED):
                    raise ApiError("bad_extras", "附属文件路径包含不合法的文件名：" + p[:40], 400)
            if isinstance(data, str):
                data = data.encode("utf-8")
            elif isinstance(data, (bytes, bytearray)):
                data = bytes(data)
            else:
                raise ApiError("bad_extras", "附属文件内容必须是字符串或字节", 400)
            out.append(("/".join(parts), data))
        return out

    # ---- 库归属工具（敏感资料库 / 移动条目） ----
    def _ensure_sensitive_vault(self):
        """私密 / 机密条目归入的敏感库：优先已有「敏感资料库」，否则自动创建（sensitive）。"""
        reg = self._registry()
        for e in reg.get("libraries", []):
            # 不能只按名字识别：普通库恰好同名时，必须另建真正的敏感库，
            # 否则 private 条目会落进 standard 库并可被导出。
            if e.get("name") == SENSITIVE_VAULT_NAME and self.effective_egress(e["library_id"], reg)["mode"] == "sensitive":
                return e["library_id"]
        name = SENSITIVE_VAULT_NAME
        names = {e.get("name") for e in reg.get("libraries", [])}
        n = 2
        while name in names:
            name = f"{SENSITIVE_VAULT_NAME}_{n}"
            n += 1
        entry = self.create_library(name, "私密 / 机密条目自动归入（禁止导出与出网）", mode="sensitive")
        return entry["library_id"]

    def _standard_library_id(self, prefer=None):
        """找一个通用库作为「解除保护后转出敏感库」的落点：优先 prefer，其次当前库，再次首个通用库。"""
        reg = self._registry()
        libs = reg.get("libraries", [])
        for cand in (prefer, reg.get("current_library_id")):
            if cand and any(e.get("library_id") == cand for e in libs) and self.effective_egress(cand, reg)["mode"] == "standard":
                return cand
        for e in libs:
            if self.effective_egress(e["library_id"], reg)["mode"] == "standard":
                return e["library_id"]
        return None

    def _move_item_to_lib(self, item_id, target_lib_id, reason=""):
        """把条目目录移动到另一个库（保持 类别/主题/条目 相对路径），同步索引与事件链。调用方须持锁。"""
        folder = self._path_of(item_id)
        old_lib_id, _ = self._lib_of_path(folder)
        if old_lib_id == target_lib_id:
            return folder
        reg = self._registry()
        old_e = next((e for e in reg["libraries"] if e["library_id"] == old_lib_id), None)
        new_e = next((e for e in reg["libraries"] if e["library_id"] == target_lib_id), None)
        if not new_e:
            raise ApiError("library_not_found", "目标知识库不存在", 404)
        fm, body, manifest = self._read_item(folder)
        old_dir = os.path.join(self.root, *old_e["path"].split("/")) if old_e else os.path.dirname(folder)
        new_dir = os.path.join(self.root, *new_e["path"].split("/"))
        rel = os.path.relpath(folder, old_dir)
        target = os.path.join(new_dir, rel)
        if os.path.exists(target):
            target = target + "_moved_" + rand_code()
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(folder, target)
        ev = self._item_event(target, "move_library", {"from": old_lib_id, "to": target_lib_id, "reason": str(reason or "")[:100]})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(target, "清单.json"), manifest)
        self._index_drop(item_id, commit=False)
        self._index_put(target_lib_id, fm, body, os.path.relpath(target, self.root).replace("\\", "/"), commit=False)
        if manifest.get("elements"):
            self._index_elements(target_lib_id, item_id, target, manifest.get("elements"), commit=False)
        self.db.commit()
        self.log("item_move", f"条目「{fm.get('title', item_id)}」移入知识库「{new_e['name']}」",
                 {"item_id": item_id, "from": old_lib_id, "to": target_lib_id, "reason": str(reason or "")[:100]})
        return target

    def create_item(self, lib_id, title, body, category="", topic="", tags=None,
                    type=None, source=None, extras=None, event_action=None, event_detail=None,
                    security_level=None, confirm_sensitive=False, compliance_report=None, elements=None):
        if not isinstance(confirm_sensitive, bool):
            raise ApiError("bad_request", "confirm_sensitive 必须为布尔值 true/false", 400)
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
        level = self.norm_security_level(security_level)
        if level in ("private", "confidential"):
            if not confirm_sensitive:
                raise ApiError("confirm_required",
                               "「私密 / 机密」条目会自动归入敏感资料库（禁止导出与出网）；请确认后重新提交（confirm_sensitive=true）", 409)
            lib_id = self._ensure_sensitive_vault()
        reg = self._registry()
        entry = next((e for e in reg.get("libraries", []) if e.get("library_id") == lib_id), None)
        if not entry:
            raise ApiError("library_not_found", "知识库不存在", 404)
        lib_dir = os.path.join(self.root, *entry["path"].split("/"))
        ts = now_iso()
        tags = norm_tags(tags)
        source_n = self._norm_source(source)
        extra_files = self._norm_extras(extras)
        if compliance_report is not None:
            if not isinstance(compliance_report, dict):
                raise ApiError("bad_request", "compliance_report 必须是对象", 400)
            extra_files.append(("扩展/合规报告.json", (json.dumps(compliance_report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        fm = {"id": "", "title": title, "created": ts, "updated": ts, "category": category,
              "topic": topic, "tags": tags, "version": 1, "security_level": level}
        if type:
            fm["type"] = str(type).strip()
        if source_n:
            fm["source"] = source_n
        self._next_item_id(lib_dir, entry["name"], fm)
        h = content_hash(fm, body)
        fm["content_hash"] = h
        wl_block = None
        if level == "confidential":
            wl_block = {"mark_id": "wl_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + rand_code(),
                        "scopes": [PROTECT_SCOPE], "bound_content_hash": h, "marked_at": ts,
                        "marked_by": "human:owner", "policy_version": WHITELIST_POLICY,
                        "reason": "机密级自动加入受保护白名单"}
            fm["whitelist"] = wl_block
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
            el_meta = []
            if elements:
                if not isinstance(elements, list):
                    raise ApiError("bad_elements", "elements 必须是数组", 400)
                if len(elements) > 100:
                    raise ApiError("bad_elements", "元素数量过多（上限 100）", 400)
                for i, e in enumerate(elements, 1):
                    if not isinstance(e, dict):
                        raise ApiError("bad_elements", "elements 的每一项必须是对象", 400)
                    type_e = str(e.get("type") or "text").strip()
                    if type_e not in EL_TYPE_CN:
                        type_e = "text"
                    title_e = str(e.get("title") or "").strip() or f"元素 {i}"
                    el_id = new_el_id()
                    el = {"el_id": el_id, "parent_id": fm["id"], "order": i, "type": type_e, "title": title_e[:80],
                          "body": str(e.get("body") or ""), "language": e.get("language") or None,
                          "tags": tags[:6], "created_at": ts, "updated_at": ts}
                    content = dump_element_md(el)
                    folder_name = f"{i:02d}_{EL_TYPE_CN[type_e]}_{clean_title(title_e, 16)}__{el_id}"
                    p_tmp = os.path.join(tmp, "元素", folder_name)
                    os.makedirs(os.path.join(p_tmp, "版本"), exist_ok=True)
                    write_text_atomic(os.path.join(p_tmp, "内容.md"), content)
                    write_text_atomic(os.path.join(p_tmp, "版本", "v0001.md"), content)
                    self._append_chained(os.path.join(p_tmp, "操作日志.jsonl"),
                                         {"action": "el_create", "detail": {"el_id": el_id, "parent_id": fm["id"],
                                                                             "type": type_e, "title": el["title"]}})
                    el_meta.append({"order": i, "el_id": el_id, "type": type_e, "title": el["title"],
                                    "path": f"元素/{folder_name}/内容.md",
                                    "checksum": "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()})
            manifest = {"schema_version": SCHEMA_ITEM, "id": fm["id"], "title": title, "version": 1, "content_hash": h,
                        "created": ts, "updated": ts, "category": fm["category"], "topic": fm["topic"], "tags": tags,
                        "type": fm.get("type") or "note", "security_level": level, "source": source_n,
                        "whitelist": ({"mark_id": wl_block["mark_id"], "scopes": wl_block["scopes"],
                                       "bound_content_hash": h, "marked_at": ts} if wl_block else None),
                        "log_head": None}
            if el_meta:
                classes = sorted({e["type"] for e in el_meta})
                manifest["kind"] = "composite"
                manifest["elements"] = el_meta
                manifest["composition"] = {"mixed": len(el_meta) > 1, "classes": classes,
                                           "counts": {c: sum(1 for e in el_meta if e["type"] == c) for c in classes},
                                           "split_by": "h2"}
            if compliance_report is not None:
                rpt = dict(compliance_report)
                manifest["compliance"] = {"ruleset": rpt.get("ruleset"), "decision": rpt.get("decision"),
                                          "report_sha256": "sha256:" + sha256_hex(json.dumps(rpt, ensure_ascii=False, sort_keys=True))}
            write_json_atomic(os.path.join(tmp, "清单.json"), manifest)
            ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"), {"action": "create", "detail": {"title": title, "security_level": level}})
            if event_action:
                ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"),
                                          {"action": str(event_action), "detail": event_detail or {}})
            if el_meta:
                ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"),
                                          {"action": "el_add", "detail": {"count": len(el_meta),
                                                                          "el_ids": [e["el_id"] for e in el_meta]}})
            if wl_block:
                ev = self._append_chained(os.path.join(tmp, "操作日志.jsonl"),
                                          {"action": "whitelist_set", "detail": {"mark_id": wl_block["mark_id"], "scopes": [PROTECT_SCOPE],
                                                                                  "bound_content_hash": h, "auto": True, "reason": "confidential"}})
            manifest["log_head"] = ev["event_hash"]
            write_json_atomic(os.path.join(tmp, "清单.json"), manifest)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            shutil.move(tmp, final)
        except Exception:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)   # 失败不留半成品
            raise
        self._index_put(lib_id, fm, body, os.path.relpath(final, self.root).replace("\\", "/"), commit=False)
        if el_meta:
            self._index_elements(lib_id, fm["id"], final, el_meta, commit=False)
        self.db.commit()
        if el_meta:
            self.log("split_apply", f"混合内容按章节拆分为 {len(el_meta)} 个元素：「{title}」",
                     {"item_id": fm["id"], "library_id": lib_id, "elements": len(el_meta),
                      "classes": sorted({e["type"] for e in el_meta})})
        self.log("item_create", f"新建条目「{title}」", {"item_id": fm["id"], "library_id": lib_id,
                                                         "security_level": level, "protected": bool(wl_block)})
        if wl_block:
            self.log("whitelist_mark", f"条目加入受保护白名单（机密级自动加入）：「{title}」",
                     {"item_id": fm["id"], "mark_id": wl_block["mark_id"], "scopes": [PROTECT_SCOPE], "auto": True})
        return self.get_item(fm["id"])

    def update_item(self, item_id, fields, expected_version=None):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if expected_version is not None:
            exp = strict_int(expected_version)
            if exp is None:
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
        ev = self._item_event(folder, "edit", {"version": fm["version"]})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        if os.path.normcase(target) != os.path.normcase(old_folder):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.move(old_folder, target)
            folder = target
        self._index_put(lib_id, fm, body, os.path.relpath(folder, self.root).replace("\\", "/"), commit=False)
        if manifest.get("elements"):
            self._index_elements(lib_id, item_id, folder, manifest.get("elements"), commit=False)
        self.db.commit()
        self.log("item_edit", f"编辑条目「{fm['title']}」到 v{fm['version']}", {"item_id": item_id, "version": fm["version"]})
        return self.get_item(item_id)

    def set_archived(self, item_id, archived, expected_version=None, actor="", reason=""):
        """MCP 软归档/恢复：原地保留目录、正文、附件和全部历史版本。

        不经过 update_item，因为归档是独立生命周期操作，且必须保留原密级/白名单绑定。
        """
        with self.lock:
            folder = self._path_of(item_id)
            fm, body, manifest = self._read_item(folder)
            if expected_version is not None:
                exp = strict_int(expected_version)
                if exp is None:
                    raise ApiError("bad_request", "expected_version 必须为整数", 400)
                if exp != int(fm.get("version", 1)):
                    raise ApiError("version_conflict", "条目已被修改（版本不一致），请刷新后重试", 409)
            if bool(fm.get("archived")) == bool(archived):
                return self.get_item(item_id)
            ts = now_iso()
            fm["version"] = int(fm.get("version", 1)) + 1
            fm["updated"] = ts
            if archived:
                fm.update({"archived": True, "archived_at": ts, "archived_by": str(actor or "mcp")[:80],
                           "archive_reason": str(reason or "").strip()[:500],
                           "archive_expected_version": expected_version if expected_version is not None else ""})
            else:
                for k in ("archived", "archived_at", "archived_by", "archive_reason", "archive_expected_version"):
                    fm.pop(k, None)
            fm["content_hash"] = content_hash(fm, body)
            md = dump_md(fm, body)
            write_text_atomic(os.path.join(folder, "正文.md"), md)
            write_text_atomic(os.path.join(folder, "版本", f"v{fm['version']:04d}.md"), md)
            for k in ("archived", "archived_at", "archived_by", "archive_reason", "archive_expected_version"):
                if k in fm:
                    manifest[k] = fm[k]
                else:
                    manifest.pop(k, None)
            manifest.update({"version": fm["version"], "updated": ts, "content_hash": fm["content_hash"]})
            ev = self._item_event(folder, "archive" if archived else "restore",
                                  {"version": fm["version"], "reason": str(reason or "")[:500], "by": str(actor or "mcp")[:80]})
            manifest["log_head"] = ev["event_hash"]
            write_json_atomic(os.path.join(folder, "清单.json"), manifest)
            self._index_put(self._lib_of_path(folder)[0], fm, body,
                            os.path.relpath(folder, self.root).replace("\\", "/"), commit=False)
            self.db.commit()
            self.log("item_archive" if archived else "item_restore",
                     ("归档" if archived else "恢复") + f"条目「{fm.get('title', item_id)}」",
                     {"item_id": item_id, "version": fm["version"], "actor": str(actor or "mcp")[:80]})
            return self.get_item(item_id)

    # ---- 白名单（v0.3 起 = 受软件保护：禁止导出、不被外部 AI 引用/分析） ----
    def mark_whitelist(self, item_id, scopes=None, reason="", auto=False):
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        cur = content_hash(fm, body)
        if fm.get("content_hash") and fm.get("content_hash") != cur:
            fm["content_hash"] = cur
        mark_id = "wl_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + rand_code()
        ts = now_iso()
        block = {"mark_id": mark_id, "scopes": [PROTECT_SCOPE], "bound_content_hash": cur, "marked_at": ts,
                 "marked_by": "human:owner", "policy_version": WHITELIST_POLICY}
        if reason:
            block["reason"] = str(reason)[:100]
        fm["whitelist"] = block
        write_text_atomic(os.path.join(folder, "正文.md"), dump_md(fm, body))
        manifest["whitelist"] = {"mark_id": mark_id, "scopes": [PROTECT_SCOPE], "bound_content_hash": cur, "marked_at": ts}
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        ev = self._item_event(folder, "whitelist_set", {"mark_id": mark_id, "scopes": [PROTECT_SCOPE],
                                                       "bound_content_hash": cur, "auto": bool(auto)})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self.log("whitelist_mark", f"条目加入受保护白名单（受软件保护：禁止导出、不被外部 AI 引用）：「{fm.get('title', item_id)}」",
                 {"item_id": item_id, "mark_id": mark_id, "scopes": [PROTECT_SCOPE], "auto": bool(auto)})
        return self.get_item(item_id)

    def clear_whitelist(self, item_id, new_security_level=None, move_to_library_id=None):
        """移出白名单 = 解除保护：必须选择新的保密级别（默认内部）。
        公开/内部 → 自动转出敏感库（回通用库）；私密 → 仍留敏感库；机密不可直接移出（须先降级）。"""
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        if not fm.get("whitelist"):
            raise ApiError("not_whitelisted", "该条目未加入白名单", 400)
        cur_lvl = self.security_of(fm)
        if cur_lvl == "confidential":
            raise ApiError("confidential_locked", "机密级条目不能直接移出白名单：请先把保密级别降为私密或更低", 400)
        lvl = self.norm_security_level(new_security_level, default="internal")
        if lvl == "confidential":
            raise ApiError("bad_security_level", "移出白名单不能直接选择「机密」：机密级会自动加入受保护白名单", 400)
        old_id = fm["whitelist"].get("mark_id")
        fm.pop("whitelist", None)
        fm["security_level"] = lvl
        write_text_atomic(os.path.join(folder, "正文.md"), dump_md(fm, body))
        manifest["whitelist"] = None
        manifest["security_level"] = lvl
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        ev = self._item_event(folder, "whitelist_clear", {"mark_id": old_id, "new_security_level": lvl})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self.log("whitelist_unmark", f"条目移出白名单（解除保护），新保密级别：{SEC_LEVEL_LABEL[lvl]}：「{fm.get('title', item_id)}」",
                 {"item_id": item_id, "mark_id": old_id, "new_security_level": lvl})
        if cur_lvl != lvl:
            ev2 = self._item_event(folder, "security_level_change", {"from": cur_lvl, "to": lvl, "via": "whitelist_clear"})
            manifest["log_head"] = ev2["event_hash"]
            write_json_atomic(os.path.join(folder, "清单.json"), manifest)
            self.log("security_level_change", f"条目保密级别：{SEC_LEVEL_LABEL[cur_lvl]} → {SEC_LEVEL_LABEL[lvl]}",
                     {"item_id": item_id, "from": cur_lvl, "to": lvl})
        if lvl == "private":
            lib_now, _ = self._lib_of_path(folder)
            if self.effective_egress(lib_now)["mode"] != "sensitive":
                target = self._ensure_sensitive_vault()
                self._move_item_to_lib(item_id, target, reason="移出白名单时选择私密：归入敏感库")
                self.log("security_sensitive_move", f"条目「{fm.get('title', item_id)}」解除保护时选择私密，已移入敏感资料库",
                         {"item_id": item_id, "to": target, "security_level": lvl})
        if lvl in ("public", "internal"):
            lib_id, _ = self._lib_of_path(folder)
            if self.effective_egress(lib_id)["mode"] != "standard":
                target = move_to_library_id or self._standard_library_id()
                if target and self.effective_egress(target)["mode"] == "standard":
                    self._move_item_to_lib(item_id, target, reason="解除保护后转出敏感库")
                    self.log("security_sensitive_move", f"条目「{fm.get('title', item_id)}」解除保护后已转回通用库",
                             {"item_id": item_id, "to": target, "security_level": lvl})
                else:
                    self.log("security_sensitive_move", f"条目「{fm.get('title', item_id)}」解除保护，但当前没有可用的通用库，仍留在敏感库",
                             {"item_id": item_id, "to": None, "security_level": lvl})
        return self.get_item(item_id)

    # ---- 条目保密级别（security_level） ----
    def set_security_level(self, item_id, level, confirm=False):
        """改条目保密级别。私密/机密且当前不在敏感库时需 confirm；机密自动加入受保护白名单。"""
        if not isinstance(confirm, bool):
            raise ApiError("bad_request", "confirm 必须为布尔值 true/false", 400)
        lvl = self.norm_security_level(level)
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        cur_lvl = self.security_of(fm)
        lib_id, _ = self._lib_of_path(folder)
        eff_mode = self.effective_egress(lib_id)["mode"]
        if lvl == cur_lvl:
            return self.get_item(item_id)
        if lvl in ("private", "confidential") and eff_mode != "sensitive" and not confirm:
            raise ApiError("confirm_required",
                           f"改为「{SEC_LEVEL_LABEL[lvl]}」会将该条目移入敏感资料库（禁止导出与出网）；请确认后重试（confirm=true）", 409)
        fm["security_level"] = lvl
        write_text_atomic(os.path.join(folder, "正文.md"), dump_md(fm, body))
        manifest["security_level"] = lvl
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        ev = self._item_event(folder, "security_level_change", {"from": cur_lvl, "to": lvl})
        manifest["log_head"] = ev["event_hash"]
        write_json_atomic(os.path.join(folder, "清单.json"), manifest)
        self.log("security_level_change", f"条目「{fm.get('title', item_id)}」保密级别：{SEC_LEVEL_LABEL[cur_lvl]} → {SEC_LEVEL_LABEL[lvl]}",
                 {"item_id": item_id, "from": cur_lvl, "to": lvl, "confirm": bool(confirm)})
        if lvl in ("private", "confidential") and eff_mode != "sensitive":
            target = self._ensure_sensitive_vault()
            self._move_item_to_lib(item_id, target, reason=f"保密级别改为{SEC_LEVEL_LABEL[lvl]}")
            self.log("security_sensitive_move", f"条目「{fm.get('title', item_id)}」因保密级别改为{SEC_LEVEL_LABEL[lvl]}已移入敏感资料库",
                     {"item_id": item_id, "to": target, "security_level": lvl})
        if lvl == "confidential":
            cur = self.get_item(item_id)
            if cur["whitelist"]["state"] != "active":
                self.mark_whitelist(item_id, reason="机密级自动加入受保护白名单", auto=True)
        return self.get_item(item_id)

    # ---- 导出（受保护白名单 / 敏感库 一律拦截） ----
    def export_item(self, item_id, fmt="md"):
        fmt = (fmt or "md").strip().lower()
        if fmt not in ("md", "txt"):
            raise ApiError("bad_request", "format 只能是 md 或 txt", 400)
        folder = self._path_of(item_id)
        fm, body, manifest = self._read_item(folder)
        cur = content_hash(fm, body)
        wl = self.whitelist_state(fm, manifest, cur, folder)
        lib_id, lib_name = self._lib_of_path(folder)
        eff = self.effective_egress(lib_id)
        if wl["state"] != "unmarked":
            self.log("export_blocked", f"拒绝导出：条目「{fm.get('title', item_id)}」处于受保护白名单",
                     {"item_id": item_id, "code": "protected_whitelist", "format": fmt})
            raise ApiError("export_blocked",
                           "该条目处于「受软件保护」状态（白名单）：禁止导出；如需导出，请先移出白名单并选择新的保密级别", 403)
        if eff["mode"] != "standard":
            self.log("export_blocked", f"拒绝导出：条目「{fm.get('title', item_id)}」位于敏感库「{lib_name}」",
                     {"item_id": item_id, "code": "library_sensitive", "format": fmt})
            raise ApiError("export_blocked", f"该条目位于敏感库「{lib_name}」：禁止导出（可先解除保护/调整密级并移出敏感库）", 403)
        content = dump_md(fm, body) if fmt == "md" else body
        sha = "sha256:" + sha256_hex(content)
        ext = "md" if fmt == "md" else "txt"
        filename = f"{clean_title(fm.get('title', '未命名'), 48)}.{ext}"
        self.log("export_ok", f"导出条目「{fm.get('title', item_id)}」（{ext}）",
                 {"item_id": item_id, "format": ext, "library_id": lib_id, "size": len(content.encode("utf-8")), "sha256": sha})
        return {"ok": True, "item_id": item_id, "title": fm.get("title", ""), "filename": filename,
                "format": ext, "content": content, "sha256": sha, "size": len(content.encode("utf-8"))}

    # ---- 启动检查：机密级但未受保护 → 自动补标并移入敏感库 ----
    def reconcile_protection(self):
        out = {"backfilled": [], "moved": []}
        rows = [r[0] for r in self.db.execute("SELECT id FROM docs").fetchall()]
        for iid in rows:
            try:
                folder = self._path_of(iid)
                fm, body, manifest = self._read_item(folder)
                if self.security_of(fm) != "confidential":
                    continue
                lib_id, _ = self._lib_of_path(folder)
                eff_mode = self.effective_egress(lib_id)["mode"]
                if eff_mode != "sensitive":
                    target = self._ensure_sensitive_vault()
                    self._move_item_to_lib(iid, target, reason="启动检查：机密级条目应在敏感库")
                    out["moved"].append(iid)
                it = self.get_item(iid)
                if it["whitelist"]["state"] != "active":
                    self.mark_whitelist(iid, reason="启动补标：机密级条目自动受保护", auto=True)
                    self.log("whitelist_backfill", f"启动补标：机密级条目「{fm.get('title', iid)}」自动加入受保护白名单",
                             {"item_id": iid})
                    out["backfilled"].append(iid)
            except (ApiError, OSError, sqlite3.Error) as e:
                self.log("whitelist_backfill", f"启动补标跳过 {iid}：{getattr(e, 'code', e.__class__.__name__)}", {"item_id": iid})
        return out

    # ---- 检索 ----
    @staticmethod
    def _fallback_units(q):
        """把未命中的自然词拆成原词与中文二元组；只用于召回回退。"""
        units, seen = [], set()
        for token in re.findall(r"[A-Za-z0-9_]+|[\u3400-\u4dbf\u4e00-\u9fff]+", (q or "").lower()):
            parts = [token] if len(token) >= 2 else []
            if len(token) >= 3 and re.fullmatch(r"[\u3400-\u4dbf\u4e00-\u9fff]+", token):
                parts += [token[i:i + 2] for i in range(len(token) - 1)]
            for part in parts:
                if part not in seen:
                    seen.add(part)
                    units.append(part)
            if len(units) >= 96:
                break
        return units[:96]

    @staticmethod
    def _fallback_snippet(body, units):
        text = body or ""
        low = text.lower()
        positions = [pos for pos in (low.find(u) for u in units) if pos >= 0]
        if not positions:
            return text[:140].replace("\n", " ")
        pos = min(positions)
        return text[max(0, pos - 30):max(0, pos - 30) + 140].replace("\n", " ")

    def _fallback_search(self, q, lib_id, limit, kind):
        """精确 FTS/LIKE 无命中时，按原词/二元组覆盖与频次找回相关条目。

        召回后仍复用原有结果字段，不返回内部打分；范围限定为同一知识库。
        """
        units = self._fallback_units(q)
        if not units:
            return []
        table = "elements e" if kind == "element" else "docs"
        # 检索文本与既有 FTS/LIKE 的可见范围一致：条目标题/正文/标签，元素标题/正文。
        cols = ["e.title", "e.body"] if kind == "element" else ["title", "body", "coalesce(tags, '')"]
        searchable = "(lower(" + " || ' ' || ".join("coalesce(" + c + ", '')" for c in cols) + "))"
        where = " OR ".join("instr(" + searchable + ", ?) > 0" for _ in units)
        score = " + ".join("(instr(" + searchable + ", ?) > 0)" for _ in units)
        id_col = "e.el_id" if kind == "element" else "id"
        pool = min(max(limit * 8, 200), 500)
        sql = ("SELECT " + id_col + " FROM " + table + " WHERE library_id = ? AND (" + where + ") "
               "ORDER BY (" + score + ") DESC, updated DESC, " + id_col + " LIMIT ?")
        try:
            ids = [r[0] for r in self.db.execute(sql, [lib_id or ""] + units + units + [pool]).fetchall()]
        except sqlite3.Error:
            return []
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        if kind == "element":
            found = self.db.execute(
                "SELECT e.el_id, e.parent_id, e.title, e.type, e.body, d.title, d.category, d.topic, d.version, d.updated "
                "FROM elements e JOIN docs d ON d.id = e.parent_id WHERE e.el_id IN (" + marks + ")", ids).fetchall()
            details = {r[0]: r for r in found}
        else:
            found = self.db.execute(
                "SELECT id, title, category, topic, version, updated, body, coalesce(tags, '') FROM docs "
                "WHERE id IN (" + marks + ")", ids).fetchall()
            details = {r[0]: r for r in found}
        ranked = []
        for order, cid in enumerate(ids):
            r = details.get(cid)
            if not r:
                continue
            if kind == "element":
                probe = (r[2] + " " + (r[4] or "")).lower()
            else:
                probe = (r[1] + " " + (r[6] or "") + " " + (r[7] or "")).lower()
            counts = [probe.count(u) for u in units]
            matched = sum(1 for c in counts if c)
            if not matched:
                continue
            # 覆盖的不同单元数优先；同覆盖时比较封顶后的命中频次，防止高频泛词压过精确主题。
            ranked.append(((-matched, -sum(min(c, 8) for c in counts), order), cid, r))
        ranked.sort(key=lambda item: item[0])
        out = []
        for _, cid, r in ranked:
            if kind == "element":
                if self._is_archived(r[1]):
                    continue
                out.append({"id": r[1], "el_id": r[0], "kind": "element", "title": r[2], "el_type": r[3],
                            "parent_title": r[5], "category": r[6], "topic": r[7], "version": r[8],
                            "updated": r[9], "snippet": self._fallback_snippet(r[4], units)})
            else:
                if self._is_archived(cid):
                    continue
                out.append({"id": r[0], "title": r[1], "category": r[2], "topic": r[3], "version": r[4],
                            "updated": r[5], "snippet": self._fallback_snippet(r[6], units)})
            if len(out) >= limit:
                break
        return out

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
        if not rows:
            rows = self._fallback_search(q, lib_id, limit, "docs")
        # 元素命中（混合内容拆分后的子条目）：独立检索，结果带 el_id 与父条目 id
        el_rows = []
        if len(q) >= 3:
            fq = '"' + q.replace('"', '""') + '"'
            try:
                cur = self.db.execute(
                    "SELECT e.el_id, e.parent_id, e.title, e.type, d.title, d.category, d.topic, d.version, d.updated, "
                    "snippet(elements_fts, 3, '⟦', '⟧', '…', 14) FROM elements_fts "
                    "JOIN elements e ON e.el_id = elements_fts.el_id JOIN docs d ON d.id = e.parent_id "
                    "WHERE elements_fts MATCH ? AND e.library_id = ? LIMIT ?",
                    (fq, lib_id or "", limit))
                el_rows = [{"id": r[1], "el_id": r[0], "kind": "element", "title": r[2], "el_type": r[3],
                            "parent_title": r[4], "category": r[5], "topic": r[6], "version": r[7],
                            "updated": r[8], "snippet": r[9] or ""} for r in cur.fetchall()]
            except sqlite3.Error:
                el_rows = []
        if not el_rows:
            like_e = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            cur = self.db.execute(
                "SELECT e.el_id, e.parent_id, e.title, e.type, d.title, d.category, d.topic, d.version, d.updated, "
                "substr(e.body, max(1, instr(e.body, ?)-30), 140) FROM elements e JOIN docs d ON d.id = e.parent_id "
                "WHERE e.library_id=? AND (e.title LIKE ? ESCAPE '\\' OR e.body LIKE ? ESCAPE '\\') LIMIT ?",
                (q, lib_id or "", like_e, like_e, limit))
            el_rows = [{"id": r[1], "el_id": r[0], "kind": "element", "title": r[2], "el_type": r[3],
                        "parent_title": r[4], "category": r[5], "topic": r[6], "version": r[7],
                        "updated": r[8], "snippet": (r[9] or "").replace("\n", " ")} for r in cur.fetchall()]
        if not el_rows:
            el_rows = self._fallback_search(q, lib_id, limit, "element")
        rows = [r for r in (rows + el_rows) if not self._is_archived(r.get("id") or r.get("parent_id"))][:limit]
        if lib_id:
            self.log("search", f"检索「{q}」命中 {len(rows)} 条（含元素 {len(el_rows)} 条）",
                     {"q": q, "hits": len(rows), "element_hits": len(el_rows), "library_id": lib_id})
        return rows

    # ---- 出站判定（本地判定，不发任何请求；v0.3 口径：未受保护 且 通用库 且 总开关开启） ----
    def check_egress(self, lib_id, item_ids, purpose, dry=True):
        lib_id = lib_id or self.current_library()
        item_ids = self._norm_ids(item_ids)
        eff = self.effective_egress(lib_id)
        outbound = bool(self.get_settings().get("outbound_enabled"))
        base = {"library_id": lib_id, "effective_mode": eff["mode"], "policy_verified": eff["verified"],
                "outbound_enabled": outbound, "purpose": purpose, "network": "none",
                "note": "本地判定：只给出可否出站，不发任何请求（真实出站仅由 AI 网关在确认后执行）"}
        if eff["mode"] != "standard":
            self.log("egress_blocked", "出站被拒绝：当前库为敏感库", {"library_id": lib_id, "reason": "library_sensitive", "item_ids": item_ids})
            return {**base, "allowed": False, "reason": "library_sensitive", "items": []}
        if purpose not in PURPOSES:
            return {**base, "allowed": False, "reason": "invalid_purpose", "items": []}
        if not outbound:
            self.log("egress_blocked", "出站被拒绝：「出站网络请求」总开关未开启", {"library_id": lib_id, "reason": "outbound_disabled", "item_ids": item_ids})
            return {**base, "allowed": False, "reason": "outbound_disabled", "items": []}
        items = []
        allowed = True
        first_reason = None
        for iid in item_ids:
            try:
                it = self.get_item(iid)
            except (ApiError, OSError):
                items.append({"id": iid, "ok": False, "reason": "item_not_found"}); allowed = False
                first_reason = first_reason or "item_not_found"; continue
            wl = it["whitelist"]
            if it["library_id"] != lib_id:
                items.append({"id": iid, "ok": False, "reason": "item_not_in_library"}); allowed = False
                first_reason = first_reason or "item_not_in_library"
            elif wl["state"] == "active":
                items.append({"id": iid, "ok": False, "reason": "protected_whitelist"}); allowed = False
                first_reason = first_reason or "protected_whitelist"
            elif wl["state"] == "stale":
                items.append({"id": iid, "ok": False, "reason": "protected_stale"}); allowed = False
                first_reason = first_reason or "protected_stale"
            elif wl["state"] == "pending":
                items.append({"id": iid, "ok": False, "reason": "protected_pending"}); allowed = False
                first_reason = first_reason or "protected_pending"
            else:
                items.append({"id": iid, "ok": True, "reason": "ok"})
        if allowed:
            self.log("egress_allowed", f"出站候选中（{purpose}，{len(items)} 条，均可出站）", {"library_id": lib_id, "purpose": purpose, "item_ids": item_ids})
            return {**base, "allowed": True, "reason": "allowed", "items": items}
        self.log("egress_blocked", f"出站被拒绝：{first_reason}", {"library_id": lib_id, "purpose": purpose, "item_ids": item_ids, "reason": first_reason})
        return {**base, "allowed": False, "reason": first_reason or "rejected", "items": items}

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
        ids = [r[0] for r in self.db.execute("SELECT id FROM docs").fetchall()]
        active = [i for i in ids if not self._is_archived(i)]
        elements = self.db.execute("SELECT el_id, parent_id FROM elements").fetchall()
        return {"libraries": len(reg.get("libraries", [])), "current_library_id": reg.get("current_library_id"),
                "items": len(active), "elements": sum(1 for _, pid in elements if not self._is_archived(pid)),
                "log_chain": self._verify_chain_cached(self.log_path)}
