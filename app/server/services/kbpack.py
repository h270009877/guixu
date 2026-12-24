# -*- coding: utf-8 -*-
"""归墟 v0.7 知识包 `.kbpack` 导出 / 导入（M6）。

.kbpack 本质是一个 zip：
  manifest.json           guixu.kbpack/1.0：格式/版本/库表/条目索引（含每条 entry_sha256 与 items_root 哈希链）/排除清单
  README.txt              格式说明
  data/items/<id>.json    每个条目的规范 JSON（标题/正文/分类/主题/标签/来源/附属文件 base64/元素/安全属性）

安全约定：
  · 导出默认跳过受保护白名单 / 敏感库 / 私密·机密条目（记录在 manifest.excluded）；
    显式 include_sensitive=true 且 confirm_sensitive=true 才打包；
  · 导入校验 entry 文件 sha256 与 items_root 哈希链，任何不一致一律 400 kbpack_corrupt，不写入半成品；
  · 知识包含敏感条目时，导入必须 confirm_sensitive=true（否则 409 confirm_required）；
  · 冲突策略 conflict = skip（默认）/ rename / overwrite。
"""
import base64
import hashlib
import io
import json
import os
import zipfile
from datetime import datetime

from core import ApiError, canon, now_iso, parse_md, sha256_hex
from config import APP_VERSION

PACK_SCHEMA = "guixu.kbpack/1.0"
SENSITIVE_LEVELS = ("private", "confidential")
_SEC_LEVELS = ("public", "internal", "private", "confidential")
_CONFLICTS = ("skip", "rename", "overwrite")
_MAX_PACK_B64 = 300 * 1024 * 1024

_PACK_README = """归墟知识包（.kbpack）格式说明
================================
schema: guixu.kbpack/1.0
本文件是一个 zip 压缩包，包含：
  manifest.json         格式版本、导出时间、知识库表、条目索引、排除清单、条目索引哈希链（items_root）
  data/items/<id>.json  每个条目的规范 JSON（UTF-8），其 sha256 记录在 manifest.items_index[].entry_sha256
  README.txt            本说明
校验方法：
  1) 对每个 data/items/*.json 计算 sha256，与 items_index[].entry_sha256 比对；
  2) 以 canon([[entry_file, entry_sha256], ...]) 计算 sha256，与 manifest.items_root 比对。
导入：POST /api/v1/kbpack/import（conflict = skip | rename | overwrite，可选 dry_run=true 预览）。
"""


def _b64e(raw):
    return base64.b64encode(raw).decode("ascii")


def _corrupt(msg):
    return ApiError("kbpack_corrupt", msg, 400)


def _entry_sensitive(entry, lib_meta):
    lm = lib_meta.get(str(entry.get("library_name") or "")) or {}
    return bool(entry.get("sensitive")) or bool(entry.get("protected")) \
        or str(entry.get("security_level") or "") in SENSITIVE_LEVELS \
        or str(lm.get("mode") or "") == "sensitive" or bool(lm.get("sensitive"))


def export_pack(core, payload=None):
    b = payload or {}
    lib_id = b.get("library_id") or None
    inc_s = bool(b.get("include_sensitive"))
    conf_s = bool(b.get("confirm_sensitive"))
    if inc_s and not conf_s:
        raise ApiError("confirm_required",
                       "知识包将包含敏感条目（受保护/敏感库/私密·机密）：请确认后重新提交（confirm_sensitive=true）", 409)
    label = str(b.get("label") or "").strip()[:120]
    note = str(b.get("note") or "").strip()[:300]
    reg = core._registry()
    libs = list(reg.get("libraries", []))
    if lib_id:
        libs = [e for e in libs if e.get("library_id") == lib_id]
        if not libs:
            raise ApiError("library_not_found", "知识库不存在", 404)
    lib_out, items_index, entries, excluded = [], [], {}, []
    for le in libs:
        lid = le["library_id"]
        eff = core.effective_egress(lid)
        lib_sensitive = eff["mode"] != "standard"
        lib_out.append({"name": le["name"], "mode": eff["mode"], "sensitive": lib_sensitive})
        for row in core.list_items(lid, limit=2000):
            iid = row["id"]
            try:
                it = core.get_item(iid)
            except ApiError:
                continue
            protected = bool(it.get("protected"))
            level = str(it.get("security_level") or "public")
            sensitive = lib_sensitive or protected or level in SENSITIVE_LEVELS
            if sensitive and not (inc_s and conf_s):
                reason = "protected_whitelist" if protected else ("library_sensitive" if lib_sensitive else "security_level")
                excluded.append({"id": iid, "title": it["title"], "library": le["name"], "reason": reason})
                continue
            folder = core._path_of(iid)
            extras = {}
            for sub in ("扩展", "附件"):
                base = os.path.join(folder, sub)
                if not os.path.isdir(base):
                    continue
                for dp, _dns, fns in os.walk(base):
                    for fn in sorted(fns):
                        full = os.path.join(dp, fn)
                        rel = os.path.relpath(full, folder).replace("\\", "/")
                        try:
                            with open(full, "rb") as f:
                                extras[rel] = _b64e(f.read())
                        except OSError:
                            continue
            elements = []
            for el in (it.get("elements") or []):
                p = os.path.join(folder, *str(el.get("path") or "").split("/"))
                if not os.path.isfile(p):
                    continue
                try:
                    with open(p, encoding="utf-8") as f:
                        efm, ebody = parse_md(f.read())
                except Exception:
                    continue
                elements.append({"type": el.get("type") or efm.get("type") or "text",
                                 "title": el.get("title") or efm.get("title") or "",
                                 "body": ebody,
                                 "language": efm.get("language") or None})
            entry = {
                "title": it["title"], "body": it["body"], "category": it.get("category") or "",
                "topic": it.get("topic") or "通用", "tags": it.get("tags") or [],
                "type": it.get("type") or "note", "security_level": level,
                "source": it.get("source") if isinstance(it.get("source"), dict) else None,
                "created": it.get("created"), "updated": it.get("updated"),
                "content_hash": it.get("content_hash"), "library_name": le["name"],
                "sensitive": bool(sensitive), "protected": bool(protected),
                "extras": extras, "elements": elements,
            }
            etext = canon(entry)
            ebytes = etext.encode("utf-8")
            ef = f"data/items/{iid}.json"
            entries[ef] = ebytes
            items_index.append({"id": iid, "title": it["title"], "library": le["name"],
                                "entry_file": ef, "entry_sha256": "sha256:" + hashlib.sha256(ebytes).hexdigest(),
                                "bytes": len(ebytes)})
    items_root = "sha256:" + sha256_hex(canon([[x["entry_file"], x["entry_sha256"]] for x in items_index]))
    manifest = {
        "schema": PACK_SCHEMA, "kind": "kbpack", "app_version": APP_VERSION, "exported_at": now_iso(),
        "label": label, "note": note,
        "options": {"include_sensitive": inc_s, "library_id": lib_id, "libraries": [x["name"] for x in lib_out]},
        "stats": {"libraries": len(lib_out), "items": len(items_index), "excluded": len(excluded),
                  "files": len(entries), "bytes": sum(len(v) for v in entries.values())},
        "libraries": lib_out, "excluded": excluded, "items_index": items_index, "items_root": items_root,
        "checksum_alg": "sha256(canon UTF-8)",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        z.writestr("README.txt", _PACK_README)
        for ef in sorted(entries):
            z.writestr(ef, entries[ef])
    raw = buf.getvalue()
    sha = "sha256:" + hashlib.sha256(raw).hexdigest()
    filename = "归墟知识包_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".kbpack"
    detail = {"items": len(items_index), "excluded": len(excluded), "libraries": len(lib_out),
              "size": len(raw), "sha256": sha, "include_sensitive": inc_s, "label": label,
              "items_root": items_root}
    core.log("kbpack_export",
             f"导出知识包（{len(items_index)} 个条目，跳过 {len(excluded)} 个敏感/受保护条目）", detail)
    return {
        "ok": True, "format": "kbpack", "schema": PACK_SCHEMA, "filename": filename,
        "mime": "application/zip", "size": len(raw), "sha256": sha,
        "content_b64": _b64e(raw),
        "manifest": {k: manifest[k] for k in ("schema", "kind", "app_version", "exported_at", "label", "note",
                                              "options", "stats", "libraries", "items_root")},
        "items": [{"id": x["id"], "title": x["title"], "library": x["library"]} for x in items_index],
        "excluded": excluded,
    }


def import_pack(core, payload=None):
    b = payload or {}
    b64 = b.get("content_b64")
    if not b64 or not isinstance(b64, str):
        raise ApiError("bad_request", "content_b64（.kbpack 文件的 base64）必填", 400)
    if len(b64) > _MAX_PACK_B64:
        raise ApiError("bad_request", "知识包过大（上限 300MB base64）", 400)
    try:
        raw = base64.b64decode(b64.encode("ascii"), validate=False)
    except Exception:
        raise ApiError("bad_request", "content_b64 不是合法的 base64", 400)
    if not raw:
        raise ApiError("bad_request", "content_b64 解码后为空", 400)
    conflict = str(b.get("conflict") or "skip").strip().lower()
    if conflict not in _CONFLICTS:
        raise ApiError("bad_conflict", "conflict 只能是 skip / rename / overwrite", 400)
    dry = bool(b.get("dry_run"))
    conf_s = bool(b.get("confirm_sensitive"))
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError):
        raise _corrupt("不是合法的 .kbpack 文件（zip 解析失败）")
    with zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise _corrupt("知识包缺少 manifest.json")
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except Exception:
            raise _corrupt("manifest.json 不是合法 JSON")
        if not isinstance(manifest, dict) or manifest.get("schema") != PACK_SCHEMA:
            raise _corrupt("知识包格式不符（schema 应为 guixu.kbpack/1.0）")
        idx = manifest.get("items_index")
        if not isinstance(idx, list):
            raise _corrupt("manifest.items_index 缺失或不是数组")
        entries = []
        for x in idx:
            if not isinstance(x, dict) or not x.get("entry_file") or not x.get("entry_sha256"):
                raise _corrupt("manifest.items_index 存在不完整的条目")
            ef = str(x["entry_file"])
            if ef not in names:
                raise _corrupt(f"知识包缺少条目文件：{ef}")
            eb = zf.read(ef)
            calc = "sha256:" + hashlib.sha256(eb).hexdigest()
            if calc != x.get("entry_sha256"):
                raise _corrupt(f"条目文件哈希不符（疑似被篡改）：{ef}")
            try:
                entry = json.loads(eb.decode("utf-8"))
            except Exception:
                raise _corrupt(f"条目文件不是合法 JSON：{ef}")
            if not isinstance(entry, dict) or not str(entry.get("title") or "").strip():
                raise _corrupt(f"条目文件缺少标题：{ef}")
            entries.append(entry)
        root_calc = "sha256:" + sha256_hex(canon([[x["entry_file"], x["entry_sha256"]] for x in idx]))
        if root_calc != manifest.get("items_root"):
            raise _corrupt("条目索引哈希链校验失败（items_root 不符）")
    lib_meta = {}
    for lm in (manifest.get("libraries") or []):
        if isinstance(lm, dict) and lm.get("name"):
            lib_meta[str(lm["name"])] = lm
    if any(_entry_sensitive(e, lib_meta) for e in entries) and not conf_s:
        raise ApiError("confirm_required",
                       "知识包含有敏感条目（受保护/敏感库/私密·机密）：请确认后重新提交（confirm_sensitive=true）", 409)

    reg = core._registry()
    libs_by_name = {e["name"]: e for e in reg.get("libraries", [])}
    imported, skipped, renamed, conflicts, failed, overwritten, created_libs = [], [], [], [], [], [], []
    planned_libs = set()
    existing_cache = {}

    def existing_of(lid):
        if lid not in existing_cache:
            m = {}
            for row in core.list_items(lid, limit=2000):
                try:
                    it2 = core.get_item(row["id"])
                except ApiError:
                    continue
                m[it2["id"]] = it2
            existing_cache[lid] = m
        return existing_cache[lid]

    for entry in entries:
        title = str(entry.get("title") or "").strip()[:120]
        lib_name = str(entry.get("library_name") or "收件箱").strip() or "收件箱"
        lm = lib_meta.get(lib_name) or {}
        lib_entry = libs_by_name.get(lib_name)
        if not lib_entry:
            plan_mode = "sensitive" if (lm.get("sensitive") or lm.get("mode") == "sensitive") else "standard"
            if dry:
                if lib_name not in planned_libs:
                    planned_libs.add(lib_name)
                    created_libs.append({"name": lib_name, "mode": plan_mode, "planned": True})
                imported.append({"title": title, "library_name": lib_name, "planned": True, "reason": "new_library"})
                continue
            try:
                new_e = core.create_library(lib_name, description=str(lm.get("description") or ""), mode=plan_mode)
                libs_by_name[lib_name] = new_e
                created_libs.append({"name": lib_name, "mode": plan_mode, "library_id": new_e["library_id"]})
                target_lib_id = new_e["library_id"]
            except ApiError as e:
                if e.code == "library_exists":
                    reg = core._registry()
                    libs_by_name = {e2["name"]: e2 for e2 in reg.get("libraries", [])}
                    lib_entry = libs_by_name.get(lib_name)
                    if not lib_entry:
                        failed.append({"title": title, "why": "library_error", "message": e.message})
                        continue
                    target_lib_id = lib_entry["library_id"]
                else:
                    failed.append({"title": title, "why": e.code, "message": e.message})
                    continue
        else:
            target_lib_id = lib_entry["library_id"]
        ex = existing_of(target_lib_id)
        same, why = None, None
        for it2 in ex.values():
            if entry.get("content_hash") and it2.get("content_hash") == entry.get("content_hash"):
                same, why = it2, "content_hash"
                break
        if same is None:
            for it2 in ex.values():
                if str(it2.get("title") or "").strip().casefold() == title.casefold():
                    same, why = it2, "title"
                    break
        final_title = title
        renamed_from = None
        if same is not None:
            conflicts.append({"title": title, "existing_id": same["id"], "existing_title": same["title"],
                              "why": why, "policy": conflict})
            if conflict == "skip":
                skipped.append({"title": title, "existing_id": same["id"], "library_name": lib_name, "why": why})
                continue
            if conflict == "rename":
                base = title[:110]
                n = 2
                titles_in_lib = {str(v.get("title") or "").strip().casefold() for v in ex.values()}
                while True:
                    cand = f"{base}（导入 {n}）"
                    if cand.casefold() not in titles_in_lib:
                        break
                    n += 1
                renamed_from = title
                final_title = cand
                renamed.append({"from": title, "to": final_title, "library_name": lib_name,
                                "existing_id": same["id"], "why": why})
            elif conflict == "overwrite":
                if dry:
                    overwritten.append({"item_id": same["id"], "title": title, "library_name": lib_name,
                                        "planned": True})
                    continue
                if same.get("protected"):
                    failed.append({"title": title, "why": "existing_protected",
                                   "message": "已存在条目受保护，不能覆盖"})
                    continue
                try:
                    upd = core.update_item(same["id"], {
                        "title": final_title, "body": entry.get("body") or "",
                        "category": entry.get("category") or "",
                        "topic": str(entry.get("topic") or "").strip() or "通用",
                        "tags": entry.get("tags") or []})
                except ApiError as e:
                    failed.append({"title": title, "why": e.code, "message": e.message})
                    continue
                ex[same["id"]] = upd
                overwritten.append({"item_id": same["id"], "title": final_title, "library_name": lib_name,
                                    "version": upd.get("version")})
                continue
        if dry:
            imported.append({"title": final_title, "library_name": lib_name, "planned": True,
                             "renamed_from": renamed_from})
            continue
        extras = {}
        bad_extra = None
        for rel, b64s in (entry.get("extras") or {}).items():
            try:
                extras[str(rel)] = base64.b64decode(str(b64s).encode("ascii"))
            except Exception:
                bad_extra = str(rel)
                break
        if bad_extra:
            raise _corrupt(f"条目「{title}」的附属文件不是合法 base64：{bad_extra}")
        elements = None
        el_raw = entry.get("elements") or []
        if isinstance(el_raw, list) and el_raw:
            elements = [{"type": e2.get("type") or "text", "title": e2.get("title") or "",
                         "body": e2.get("body") or "", "language": e2.get("language")}
                        for e2 in el_raw if isinstance(e2, dict)][:100] or None
        level = str(entry.get("security_level") or "public")
        if level not in _SEC_LEVELS:
            level = "public"
        try:
            it3 = core.create_item(
                target_lib_id, final_title, entry.get("body") or "",
                str(entry.get("category") or ""), str(entry.get("topic") or "").strip() or "通用",
                entry.get("tags") or [], type=entry.get("type") or "note",
                source=entry.get("source") if isinstance(entry.get("source"), dict) else None,
                extras=extras or None, event_action="kbpack_import",
                event_detail={"pack_exported_at": manifest.get("exported_at"),
                              "pack_label": manifest.get("label") or "",
                              "renamed_from": renamed_from, "pack_items_root": manifest.get("items_root")},
                security_level=level, confirm_sensitive=(level in SENSITIVE_LEVELS), elements=elements)
        except ApiError as e:
            failed.append({"title": final_title, "why": e.code, "message": e.message})
            continue
        if entry.get("protected") and not it3.get("protected"):
            try:
                it3 = core.mark_whitelist(it3["id"], reason="知识包导入：原条目受保护（白名单）")
            except ApiError:
                pass
        ex[it3["id"]] = it3
        if it3.get("library_id") and it3.get("library_id") != target_lib_id:
            existing_of(it3["library_id"])[it3["id"]] = it3
        imported.append({"item_id": it3["id"], "title": it3["title"], "library_id": it3["library_id"],
                         "library_name": it3.get("library_name"), "security_level": level,
                         "elements": len(it3.get("elements") or []), "renamed_from": renamed_from})
    if not dry:
        try:
            core.reindex()
        except Exception:
            pass
        detail = {"items_total": len(entries), "imported": len(imported), "skipped": len(skipped),
                  "renamed": len(renamed), "overwritten": len(overwritten), "failed": len(failed),
                  "libraries_created": len(created_libs), "conflict": conflict,
                  "pack_items_root": manifest.get("items_root"), "pack_label": manifest.get("label") or "",
                  "pack_exported_at": manifest.get("exported_at")}
        core.log("kbpack_import",
                 f"导入知识包：入库 {len(imported)} 条、跳过 {len(skipped)} 条、改名 {len(renamed)} 条、"
                 f"覆盖 {len(overwritten)} 条、失败 {len(failed)} 条", detail)
    stats = {"items_total": len(entries), "imported": len(imported), "skipped": len(skipped),
             "renamed": len(renamed), "overwritten": len(overwritten), "failed": len(failed),
             "conflicts": len(conflicts), "libraries_created": len(created_libs)}
    return {
        "ok": True, "format": "kbpack", "dry_run": dry, "conflict": conflict,
        "manifest": {k: manifest.get(k) for k in ("schema", "kind", "app_version", "exported_at", "label",
                                                  "note", "items_root", "stats")},
        "stats": stats, "imported": imported, "skipped": skipped, "renamed": renamed,
        "overwritten": overwritten, "conflicts": conflicts, "failed": failed,
        "libraries_created": created_libs,
    }
