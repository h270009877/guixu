# -*- coding: utf-8 -*-
"""归墟 v0.9.0 · 嗅探规则库（站点规则记忆 + 管理）。

用途：把一次嗅探的「采用 / 排除」模块选择，按「站点 + 页面结构指纹（structure_key）」记成规则；
      下次同一站点遇到相同结构时自动套用（默认勾选 = 规则里的采用集），实现「一次勾选、反复复用」。

存储：数据目录 `设置/嗅探规则库.json`（随备份一起备份；原子写入；不放在排除备份的 嗅探/ 目录里）。
结构：
  {
    "schema": "guixu.sniff.rules/1.0",
    "updated_at": "2026-...",
    "rules": [
      {"rule_id": "sr_xxxxxxxx", "name": "站酷-作品正文提取", "site": "zcool.com.cn", "site_name": "站酷",
       "host": "www.zcool.com.cn", "structure_key": "ab12...", "key_version": 2,
       "page_type": {"key": "gallery", "label": "..."},
       "adopted": ["m02","m03"], "excluded": ["m01"], "module_count": 8, "enabled": True,
       "example_url": "https://...", "created_at": "...", "updated_at": "...", "used_count": 0,
       "last_used_at": "", "updated_count": 0}
    ]
  }
同一 (site, structure_key) 只保留一条（再次录入覆盖采用 / 排除与名称，并重新启用）。
v0.9.0：规则可停用（enabled=false 时不参与命中）；支持改名 / 删除 / 列表 / 使用计数；
        结构指纹升级为 v2（见 page_modules.STRUCTURE_KEY_VERSION），旧规则保留但不再命中，重新保存即可升级。
"""
import json
import os
import secrets
import threading

from core import ApiError, now_iso

RULES_SCHEMA = "guixu.sniff.rules/1.0"
RULES_FILE_NAME = "嗅探规则库.json"
MAX_RULES = 100
MAX_NAME_LEN = 80
CURRENT_KEY_VERSION = 2    # 仅 key_version=2 的规则参与命中；旧版指纹（1）保留展示但不命中

_io_lock = threading.RLock()


def rules_path(core):
    return os.path.join(core.root, "设置", RULES_FILE_NAME)


def _default():
    return {"schema": RULES_SCHEMA, "updated_at": "", "rules": []}


def _load_raw(core):
    path = rules_path(core)
    if not os.path.isfile(path):
        return _default()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return _default()
    if not isinstance(data, dict) or data.get("schema") != RULES_SCHEMA or not isinstance(data.get("rules"), list):
        return _default()
    rows = []
    for r in data["rules"]:
        if not isinstance(r, dict):
            continue
        if not (isinstance(r.get("rule_id"), str) and isinstance(r.get("site"), str)
                and isinstance(r.get("structure_key"), str) and isinstance(r.get("adopted"), list)):
            continue
        rows.append(r)
    return {"schema": RULES_SCHEMA, "updated_at": data.get("updated_at") or "", "rules": rows[:MAX_RULES]}


def _save(core, data):
    path = rules_path(core)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
        try:
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def _norm_name(name):
    s = " ".join(str(name or "").replace("\r", " ").replace("\n", " ").split())
    return s[:MAX_NAME_LEN]


def load_rules(core):
    """读取规则库（容错：文件缺失 / 损坏 → 空库，不阻断嗅探）。"""
    return _load_raw(core)


def list_rules(core):
    d = _load_raw(core)
    return d["rules"]


def find_rule(core, site, structure_key):
    """按 (site, structure_key) 精确匹配启用的规则；没有或已停用则返回 None。"""
    site = str(site or "").strip().lower()
    sk = str(structure_key or "").strip()
    if not site or not sk:
        return None
    for r in _load_raw(core)["rules"]:
        if r.get("enabled") is False:
            continue
        if int(r.get("key_version") or 1) != CURRENT_KEY_VERSION:
            continue
        if str(r.get("site") or "").lower() == site and str(r.get("structure_key") or "") == sk:
            return r
    return None


def get_rule(core, rule_id):
    """按 rule_id 读取规则；不存在返回 None。"""
    rid = str(rule_id or "").strip()
    if not rid:
        return None
    for r in _load_raw(core)["rules"]:
        if r.get("rule_id") == rid:
            return r
    return None


def _public_rule(r):
    out = dict(r)
    out["enabled"] = r.get("enabled") is not False
    out["key_version"] = int(r.get("key_version") or 1)
    out["adopted_count"] = len(r.get("adopted") or [])
    out["excluded_count"] = len(r.get("excluded") or [])
    out["used_count"] = int(r.get("used_count") or 0)
    out["updated_count"] = int(r.get("updated_count") or 0)
    return out


def list_rules_public(core, site=None, q=None):
    """列出规则（按更新时间倒序）：可按站点精确过滤、按名称 / 站点关键字模糊搜索。"""
    site_f = str(site or "").strip().lower()
    kw = str(q or "").strip().lower()
    rows = []
    for r in _load_raw(core)["rules"]:
        if site_f and str(r.get("site") or "").lower() != site_f:
            continue
        if kw:
            hay = " ".join(str(r.get(k) or "") for k in ("name", "site", "site_name", "host", "example_url")).lower()
            if kw not in hay:
                continue
        rows.append(_public_rule(r))
    rows.sort(key=lambda x: (x.get("updated_at") or "", x.get("created_at") or ""), reverse=True)
    return rows


def update_rule(core, rule_id, *, name=None, enabled=None):
    """修改规则：改名 / 启停（至少给一项）。返回 (rule, total)。"""
    rid = str(rule_id or "").strip()
    if name is None and enabled is None:
        raise ApiError("bad_request", "请提供要修改的字段（name 或 enabled）", 400)
    new_name = None
    if name is not None:
        if not isinstance(name, str):
            raise ApiError("bad_request", "规则名称必须是字符串", 400)
        new_name = _norm_name(name)
        if not new_name:
            raise ApiError("bad_request", "规则名称不能为空", 400)
    new_enabled = None
    if enabled is not None:
        if not isinstance(enabled, bool):
            raise ApiError("bad_request", "enabled 必须是 true / false", 400)
        new_enabled = enabled
    with core.lock:
        with _io_lock:
            d = _load_raw(core)
            rule = next((r for r in d["rules"] if r.get("rule_id") == rid), None)
            if rule is None:
                raise ApiError("rule_not_found", "站点规则不存在（可能已被删除）", 404)
            changed = []
            if new_name is not None and new_name != rule.get("name"):
                rule["name"] = new_name
                changed.append("name")
            if new_enabled is not None and bool(rule.get("enabled") is not False) != new_enabled:
                rule["enabled"] = new_enabled
                changed.append("enabled")
            if not changed:
                return _public_rule(rule), len(d["rules"])
            ts = now_iso()
            rule["updated_at"] = ts
            d["updated_at"] = ts
            _save(core, d)
            core.log("sniff_rule_update",
                     f"修改站点规则「{rule.get('name') or rid}」：" + "、".join("改名" if c == "name" else ("启用" if new_enabled else "停用") for c in changed),
                     {"rule_id": rid, "name": rule.get("name"), "enabled": rule.get("enabled") is not False,
                      "changed": changed, "rules_count": len(d["rules"])})
            return _public_rule(rule), len(d["rules"])


def delete_rule(core, rule_id):
    """删除一条规则。返回 (deleted_rule, total)。"""
    rid = str(rule_id or "").strip()
    with core.lock:
        with _io_lock:
            d = _load_raw(core)
            rule = next((r for r in d["rules"] if r.get("rule_id") == rid), None)
            if rule is None:
                raise ApiError("rule_not_found", "站点规则不存在（可能已被删除）", 404)
            d["rules"] = [r for r in d["rules"] if r.get("rule_id") != rid]
            ts = now_iso()
            d["updated_at"] = ts
            _save(core, d)
            core.log("sniff_rule_delete", f"删除站点规则「{rule.get('name') or rid}」",
                     {"rule_id": rid, "name": rule.get("name"), "site": rule.get("site"),
                      "structure_key": rule.get("structure_key"), "rules_count": len(d["rules"])})
            return _public_rule(rule), len(d["rules"])


def mark_rule_used(core, rule_id):
    """规则被实际套用采集时记一次使用（used_count + 1，更新 last_used_at，不改 updated_at）。"""
    rid = str(rule_id or "").strip()
    if not rid:
        return None
    with core.lock:
        with _io_lock:
            d = _load_raw(core)
            rule = next((r for r in d["rules"] if r.get("rule_id") == rid), None)
            if rule is None:
                return None
            rule["used_count"] = int(rule.get("used_count") or 0) + 1
            rule["last_used_at"] = now_iso()
            d["updated_at"] = rule["last_used_at"]
            _save(core, d)
            return _public_rule(rule)


def upsert_rule(core, *, name, site, site_name="", host="", structure_key, page_type=None,
                adopted=None, excluded=None, module_count=0, example_url="", dry=False, key_version=2):
    """新增 / 覆盖一条规则（同 site + structure_key 覆盖）。返回 (rule, replaced, total)。"""
    name = _norm_name(name)
    site = str(site or "").strip().lower()
    structure_key = str(structure_key or "").strip()
    if not site or not structure_key:
        raise ApiError("bad_request", "缺少站点或页面结构指纹，无法录入规则", 400)
    if not name:
        raise ApiError("bad_request", "规则名称不能为空", 400)
    adopted = [str(x) for x in (adopted or []) if str(x)]
    excluded = [str(x) for x in (excluded or []) if str(x)]
    if not adopted and not excluded:
        raise ApiError("bad_request", "规则至少要包含一个采用或排除的模块", 400)

    with core.lock:
        with _io_lock:
            d = _load_raw(core)
            ts = now_iso()
            existing = next((r for r in d["rules"]
                             if str(r.get("site") or "").lower() == site
                             and str(r.get("structure_key") or "") == structure_key), None)
            if existing is not None:
                existing.update({
                    "name": name, "site_name": site_name or existing.get("site_name") or "",
                    "host": host or existing.get("host") or "", "page_type": page_type or existing.get("page_type") or {},
                    "adopted": adopted, "excluded": excluded, "module_count": int(module_count or 0),
                    "example_url": example_url or existing.get("example_url") or "",
                    "key_version": int(key_version or 2), "enabled": True, "updated_at": ts,
                })
                existing["updated_count"] = int(existing.get("updated_count") or 0) + 1
                rule, replaced = existing, True
            else:
                rule = {
                    "rule_id": "sr_" + secrets.token_hex(4),
                    "name": name, "site": site, "site_name": site_name or "", "host": host or "",
                    "structure_key": structure_key, "key_version": int(key_version or 2),
                    "page_type": page_type or {},
                    "adopted": adopted, "excluded": excluded, "module_count": int(module_count or 0),
                    "example_url": example_url or "", "created_at": ts, "updated_at": ts,
                    "used_count": 0, "updated_count": 0, "last_used_at": "", "enabled": True,
                }
                d["rules"].insert(0, rule)
                replaced = False
                if len(d["rules"]) > MAX_RULES:
                    # 超出上限：丢掉最久未使用 / 最旧的规则
                    drop = sorted(d["rules"], key=lambda r: (r.get("updated_at") or "", r.get("created_at") or ""))[:-MAX_RULES]
                    drop_ids = {r.get("rule_id") for r in drop}
                    d["rules"] = [r for r in d["rules"] if r.get("rule_id") not in drop_ids]
            d["updated_at"] = ts
            if not dry:
                _save(core, d)
            total = len(d["rules"])
            if not dry:
                core.log("sniff_rule_save",
                         f"嗅探规则入库：「{name}」（{site} · 采用 {len(adopted)} / 排除 {len(excluded)}）",
                         {"rule_id": rule.get("rule_id"), "name": name, "site": site,
                          "structure_key": structure_key, "adopted": len(adopted), "excluded": len(excluded),
                          "replaced": replaced, "rules_count": total})
            return rule, replaced, total
