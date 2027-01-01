# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 v0.7 备份中心（M6）：
  · run_backup   : 生成一个自包含的本地备份版本（项目文件 + 备份清单.json + 校验清单.sha256 + 已校验.ok）
  · verify_backup: 回读复算 sha256 / 清单指纹 / 校验清单，更新 已校验.ok 或写 校验失败.txt
  · list_backups : 列出所有备份版本与最新指针

备份位置：<数据目录>/备份/<YYYY-MM-DD>_vNNNN/
  ├─ 项目文件/            知识库、设置、日志、库清单.json 等数据文件（排除 备份/、临时/、索引/）
  ├─ 备份清单.json        guixu.backup/1.0：逐文件 path/bytes/mtime/sha256 + 指纹 + 清单自哈希
  ├─ 校验清单.sha256      `<sha256>  <相对路径>` 列表（含 备份清单.json 与全部项目文件）
  └─ 已校验.ok            通过三级校验后写入（含备份版本号、指纹、校验时间）
辅助文件（位于 备份/ 下，不属于某个版本）：最新.json 指针、备份记录.jsonl 台账（哈希链）。
"""
import hashlib
import json
import os
import re
import secrets
import shutil
from datetime import datetime

from core import ApiError, canon, now_iso, read_json, sha256_hex, write_json_atomic, write_text_atomic
from config import APP_VERSION
from mind.store import snapshot_database as snapshot_mind_database

BACKUP_DIR_NAME = "备份"
BACKUP_SCHEMA = "guixu.backup/1.0"
OK_SCHEMA = "guixu.backup.ok/1.0"
VERIFY_FILE_OK = "已校验.ok"
VERIFY_FILE_BAD = "校验失败.txt"
MANIFEST_NAME = "备份清单.json"
CHECKSUM_NAME = "校验清单.sha256"
FILES_DIR = "项目文件"
EXCLUDED_TOP = ("备份", "临时", "索引", "嗅探")
EXCLUDED_NOTE = [
    {"path": "备份", "why": "备份目录自身不参与备份"},
    {"path": "临时", "why": "临时工作区（入库中间态）"},
    {"path": "索引", "why": "全文索引可重建（reindex）"},
    {"path": "嗅探", "why": "结构嗅探的临时结果，可随时重新嗅探"},
]
_VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_v\d{4}$")
_CHUNK = 1024 * 256
MIND_DB_REL = "活知识/mind.sqlite"
_MIND_SIDECARS = (MIND_DB_REL, MIND_DB_REL + "-wal", MIND_DB_REL + "-shm", MIND_DB_REL + "-journal")


def _backup_root(core):
    return os.path.join(core.root, BACKUP_DIR_NAME)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(_CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _version_dirs(root):
    if not os.path.isdir(root):
        return []
    out = []
    for name in os.listdir(root):
        if _VERSION_RE.match(name) and os.path.isdir(os.path.join(root, name)):
            out.append(name)
    return sorted(out)


def _next_version(root):
    date = datetime.now().strftime("%Y-%m-%d")
    prefix = date + "_v"
    seq = 1
    for name in _version_dirs(root):
        if name.startswith(prefix):
            try:
                seq = max(seq, int(name[len(prefix):]) + 1)
            except ValueError:
                pass
    return f"{date}_v{seq:04d}"


def _collect_files(core, exclude_mind=False):
    """收集数据目录下应备份的文件（排除 备份/ 临时/ 索引/ 与 .partial- 中间目录）。"""
    files = []
    for dp, dns, fns in os.walk(core.root):
        rel_dir = os.path.relpath(dp, core.root).replace("\\", "/")
        if rel_dir == ".":
            dns[:] = [d for d in dns if d not in EXCLUDED_TOP and not d.startswith(".partial-")]
        else:
            dns[:] = [d for d in dns if not d.startswith(".partial-")]
        for fn in sorted(fns):
            if fn.endswith(".partial") or ".partial-" in fn:
                continue
            full = os.path.join(dp, fn)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, core.root).replace("\\", "/")
            # WAL 模式下的三个文件不能分别拷贝；由 run_backup 用 SQLite
            # 在线备份 API 生成一致快照后，以单个 活知识/mind.sqlite 纳入清单。
            if exclude_mind and rel.replace("\\", "/") in _MIND_SIDECARS:
                continue
            st = os.stat(full)
            mtime = datetime.fromtimestamp(st.st_mtime).astimezone().replace(microsecond=0).isoformat()
            files.append({"path": rel, "bytes": st.st_size, "mtime": mtime, "sha256": "sha256:" + _sha256_file(full),
                          "_full": full})
    files.sort(key=lambda x: x["path"])
    return files


def _fingerprint(files):
    rows = [[f["path"], f["sha256"], f["bytes"]] for f in files]
    return "sha256:" + sha256_hex(canon(rows))


def _manifest_sha(manifest):
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return "sha256:" + sha256_hex(canon(body))


def _parse_checksums(text):
    out = {}
    for line in (text or "").split("\n"):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split(None, 1)
        if len(parts) != 2:
            return None
        out[parts[1].lstrip("*").strip()] = parts[0].strip().lower()
    return out


def _summary(manifest, is_latest=False):
    return {
        "backup_version": manifest.get("backup_version"),
        "app_version": manifest.get("app_version"),
        "created_at": manifest.get("created_at"),
        "reason": manifest.get("reason"),
        "label": manifest.get("label") or "",
        "file_count": manifest.get("file_count", 0),
        "total_bytes": manifest.get("total_bytes", 0),
        "fingerprint": manifest.get("fingerprint"),
        "manifest_sha256": manifest.get("manifest_sha256"),
        "parent_version": manifest.get("parent_version"),
        "is_latest": bool(is_latest),
    }


def _write_ok(vdir, manifest, verified_at, require_note=""):
    ok = {
        "schema": OK_SCHEMA,
        "backup_version": manifest.get("backup_version"),
        "fingerprint": manifest.get("fingerprint"),
        "file_count": manifest.get("file_count", 0),
        "total_bytes": manifest.get("total_bytes", 0),
        "checks": ["L1_readback", "L2_manifest_fingerprint", "L3_checksum_file"],
        "verified_at": verified_at,
    }
    if require_note:
        ok["note"] = require_note
    write_json_atomic(os.path.join(vdir, VERIFY_FILE_OK), ok)
    bad = os.path.join(vdir, VERIFY_FILE_BAD)
    if os.path.isfile(bad):
        try:
            os.remove(bad)
        except OSError:
            pass
    return ok


def _check_version(vdir, require_ok=False):
    """对单个备份版本目录做三级校验，返回结果（不写盘）。"""
    checks = {"L1_readback": False, "L2_manifest_sha256": False, "L2_fingerprint": False,
              "L3_checksum_file": False, "ok_file": False}
    bad, missing, extra = [], [], []
    manifest = read_json(os.path.join(vdir, MANIFEST_NAME), None)
    if not isinstance(manifest, dict):
        return {"ok": False, "checks": checks, "bad": [], "missing": [MANIFEST_NAME], "extra": [],
                "error": "备份清单.json 缺失或不是合法 JSON", "files_checked": 0, "manifest": None}
    if manifest.get("schema") != BACKUP_SCHEMA:
        return {"ok": False, "checks": checks, "bad": [], "missing": [], "extra": [],
                "error": f"备份清单 schema 不符（{manifest.get('schema')}）", "files_checked": 0, "manifest": manifest}
    files = manifest.get("files") if isinstance(manifest.get("files"), list) else []
    msha = _manifest_sha(manifest)
    checks["L2_manifest_sha256"] = bool(manifest.get("manifest_sha256")) and msha == manifest.get("manifest_sha256")
    checks["L2_fingerprint"] = bool(manifest.get("fingerprint")) and _fingerprint(files) == manifest.get("fingerprint")
    files_dir = os.path.join(vdir, FILES_DIR)
    files_root = os.path.realpath(files_dir)
    expected = set()
    checked = 0
    for f in files:
        if not isinstance(f, dict) or not f.get("path"):
            bad.append({"path": "?", "why": "清单条目缺 path"})
            continue
        rel = str(f["path"]).replace("\\", "/")
        expected.add(rel)
        parts = rel.split("/")
        full = os.path.realpath(os.path.join(files_dir, *parts))
        try:
            contained = (os.path.commonpath([files_root, full]) == files_root and full != files_root)
        except ValueError:
            contained = False
        if (not contained or rel.startswith("/") or ":" in rel or "\x00" in rel
                or any(p in ("", ".", "..") for p in parts)):
            bad.append({"path": rel, "why": "非法路径（越出备份目录）"})
            continue
        if not os.path.isfile(full):
            missing.append(rel)
            continue
        checked += 1
        try:
            size = os.path.getsize(full)
            sha = "sha256:" + _sha256_file(full)
        except OSError as e:
            bad.append({"path": rel, "why": f"读取失败：{e}"})
            continue
        if size != f.get("bytes"):
            bad.append({"path": rel, "why": f"大小不符（清单 {f.get('bytes')}，实际 {size}）"})
        elif sha != f.get("sha256"):
            bad.append({"path": rel, "why": "sha256 不符"})
    # 多余文件（未被清单登记）
    if os.path.isdir(files_dir):
        for dp, _dns, fns in os.walk(files_dir):
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), files_dir).replace("\\", "/")
                if rel not in expected:
                    extra.append(rel)
    checks["L1_readback"] = (not bad and not missing and not extra)
    if manifest.get("file_count") != len(files) or manifest.get("total_bytes") != sum(int(f.get("bytes") or 0) for f in files):
        checks["L1_readback"] = False
        bad.append({"path": MANIFEST_NAME, "why": "清单汇总计数与 files 不一致"})
    # 校验清单.sha256
    cpath = os.path.join(vdir, CHECKSUM_NAME)
    ctext = ""
    if os.path.isfile(cpath):
        try:
            with open(cpath, encoding="utf-8") as _f:
                ctext = _f.read()
        except OSError:
            ctext = ""
    cmap = _parse_checksums(ctext) if ctext else None
    if not cmap:
        bad.append({"path": CHECKSUM_NAME, "why": "校验清单缺失或格式错误"})
    else:
        ok_c = True
        try:
            man_sha = _sha256_file(os.path.join(vdir, MANIFEST_NAME))
        except OSError:
            man_sha = ""
        if cmap.get(MANIFEST_NAME) != man_sha:
            ok_c = False
            bad.append({"path": MANIFEST_NAME, "why": "校验清单中的清单哈希不符"})
        want = {f"{FILES_DIR}/{f.get('path')}" for f in files if isinstance(f, dict) and f.get("path")}
        if set(cmap.keys()) - {MANIFEST_NAME} != want:
            ok_c = False
            bad.append({"path": CHECKSUM_NAME, "why": "校验清单登记的文件集合与清单不一致"})
        for f in files:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            rel = str(f["path"]).replace("\\", "/")
            rec = str(f.get("sha256") or "")
            if cmap.get(f"{FILES_DIR}/{rel}") != rec.replace("sha256:", ""):
                ok_c = False
                bad.append({"path": rel, "why": "校验清单中的 sha256 与备份清单不一致"})
        checks["L3_checksum_file"] = ok_c and not bad
    okfile = read_json(os.path.join(vdir, VERIFY_FILE_OK), None)
    checks["ok_file"] = bool(isinstance(okfile, dict) and okfile.get("fingerprint") == manifest.get("fingerprint"))
    core_ok = all(v for k, v in checks.items() if k != "ok_file") and not bad and not missing and not extra
    ok = core_ok
    if require_ok and not checks["ok_file"]:
        ok = False
        bad.append({"path": VERIFY_FILE_OK, "why": "缺少 已校验.ok 或指纹不符"})
    return {"ok": ok, "checks": checks, "bad": bad, "missing": missing, "extra": extra,
            "files_checked": checked, "manifest": manifest}


def _ledger(core, action, detail):
    root = _backup_root(core)
    os.makedirs(root, exist_ok=True)
    return core._append_chained(os.path.join(root, "备份记录.jsonl"), {"action": action, "detail": detail})


def run_backup(core, payload=None):
    b = payload or {}
    reason = str(b.get("reason") or "manual").strip()[:120] or "manual"
    label = str(b.get("label") or "").strip()[:120]
    root = _backup_root(core)
    os.makedirs(root, exist_ok=True)
    version = _next_version(root)
    final = os.path.join(root, version)
    part = final + ".partial-" + secrets.token_hex(3)
    prev = None
    latest = read_json(os.path.join(root, "最新.json"), None)
    if isinstance(latest, dict):
        prev = latest.get("backup_version")
    ts = now_iso()
    size_total = 0
    count = 0
    snapshot_dir = None
    mind_snapshot = None
    try:
        snapshot_dir = os.path.join(core.root, "临时", ".mind-backup-" + secrets.token_hex(4))
        snapshot_path = snapshot_mind_database(core, os.path.join(snapshot_dir, "mind.sqlite"))
        files = _collect_files(core, exclude_mind=True)
        if snapshot_path:
            st = os.stat(snapshot_path)
            files.append({
                "path": MIND_DB_REL, "bytes": st.st_size,
                "mtime": datetime.fromtimestamp(st.st_mtime).astimezone().replace(microsecond=0).isoformat(),
                "sha256": "sha256:" + _sha256_file(snapshot_path), "_full": snapshot_path,
            })
            files.sort(key=lambda x: x["path"])
            mind_snapshot = "sqlite_online_backup"
        os.makedirs(os.path.join(part, FILES_DIR), exist_ok=True)
        recs = []
        for f in files:
            rel = f["path"]
            dst = os.path.join(part, FILES_DIR, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(f["_full"], "rb") as src, open(dst, "wb") as out:
                while True:
                    chunk = src.read(_CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            try:
                st = os.stat(f["_full"])
                os.utime(dst, (st.st_atime, st.st_mtime))
            except OSError:
                pass
            recs.append({"path": rel, "bytes": f["bytes"], "mtime": f["mtime"], "sha256": f["sha256"]})
            size_total += int(f["bytes"])
            count += 1
        manifest = {
            "schema": BACKUP_SCHEMA,
            "backup_version": version,
            "app_version": APP_VERSION,
            "reason": reason,
            "label": label,
            "created_at": ts,
            "source_root": core.root,
            "data_dir_name": os.path.basename(core.root.rstrip("\\/")),
            "parent_version": prev,
            "file_count": count,
            "total_bytes": size_total,
            "fingerprint": _fingerprint(recs),
            "checksum_file": CHECKSUM_NAME,
            "ok_file": VERIFY_FILE_OK,
            "verified": True,
            "verified_at": ts,
            "excluded": EXCLUDED_NOTE + ([
                {"path": "活知识/mind.sqlite-wal", "why": "WAL/共享内存不是独立数据文件；已由 SQLite 在线备份生成一致的单文件快照"},
            ] if mind_snapshot else []),
            "mind_snapshot": mind_snapshot,
            "files": recs,
        }
        manifest["manifest_sha256"] = _manifest_sha(manifest)
        mtext = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        mbytes = mtext.encode("utf-8")
        with open(os.path.join(part, MANIFEST_NAME), "wb") as f:
            f.write(mbytes)
            f.flush()
            os.fsync(f.fileno())
        lines = [f"{hashlib.sha256(mbytes).hexdigest()}  {MANIFEST_NAME}"]
        lines += [f"{r['sha256'].replace('sha256:', '')}  {FILES_DIR}/{r['path']}" for r in recs]
        write_text_atomic(os.path.join(part, CHECKSUM_NAME), "\n".join(lines) + "\n")
        chk = _check_version(part, require_ok=False)
        if not chk["ok"]:
            raise ApiError("backup_verify_failed", "备份自检未通过：" + json.dumps(
                {"bad": chk["bad"][:5], "missing": chk["missing"][:5], "extra": chk["extra"][:5],
                 "checks": chk["checks"]}, ensure_ascii=False), 500)
        _write_ok(part, manifest, ts)
        os.replace(part, final)
    except Exception as e:
        if os.path.isdir(part):
            shutil.rmtree(part, ignore_errors=True)
        detail = {"backup_version": version, "reason": reason, "error": getattr(e, "message", None) or str(e)}
        try:
            core.log("backup_run_failed", f"本地备份失败（{version}）：{detail['error']}", detail)
            _ledger(core, "backup_run_failed", detail)
        except Exception:
            pass
        if isinstance(e, ApiError):
            raise
        raise ApiError("backup_failed", f"备份写入失败：{e}", 500)
    finally:
        if snapshot_dir and os.path.isdir(snapshot_dir):
            shutil.rmtree(snapshot_dir, ignore_errors=True)
    write_json_atomic(os.path.join(root, "最新.json"), {
        "backup_version": version, "created_at": ts, "fingerprint": manifest["fingerprint"],
        "file_count": count, "total_bytes": size_total, "updated_at": now_iso(),
    })
    _ledger(core, "backup_run", {"backup_version": version, "reason": reason, "label": label,
                                 "file_count": count, "total_bytes": size_total,
                                 "fingerprint": manifest["fingerprint"], "parent_version": prev})
    core.log("backup_run", f"完成本地备份 {version}（{count} 个文件，{size_total} 字节，{reason}）",
             {"backup_version": version, "reason": reason, "label": label, "file_count": count,
              "total_bytes": size_total, "fingerprint": manifest["fingerprint"], "parent_version": prev})
    return {"ok": True, "status": "created", "backup_version": version,
            "backup": _summary(manifest, is_latest=True),
            "checks": ["L1_readback", "L2_manifest_fingerprint", "L3_checksum_file"],
            "location": f"{BACKUP_DIR_NAME}/{version}"}


def verify_backup(core, payload=None):
    b = payload or {}
    root = _backup_root(core)
    dirs = _version_dirs(root)
    if not dirs:
        raise ApiError("backup_not_found", "尚无备份版本，请先运行一次备份", 404)
    version = str(b.get("backup_version") or b.get("version") or "").strip()
    if not version:
        latest = read_json(os.path.join(root, "最新.json"), None)
        if isinstance(latest, dict) and latest.get("backup_version"):
            version = str(latest["backup_version"])
        else:
            version = dirs[-1]
    if not _VERSION_RE.match(version) or version not in dirs:
        raise ApiError("backup_not_found", f"备份版本不存在：{version}", 404)
    vdir = os.path.join(root, version)
    ts = now_iso()
    res = _check_version(vdir, require_ok=False)
    checks = res["checks"]
    if res["ok"]:
        old = read_json(os.path.join(vdir, VERIFY_FILE_OK), None)
        prev_n = int(old.get("verify_count", 0)) if isinstance(old, dict) else 0
        _write_ok(vdir, res["manifest"], ts, require_note="复验通过")
        if prev_n >= 0:
            cur = read_json(os.path.join(vdir, VERIFY_FILE_OK), None) or {}
            cur["verify_count"] = prev_n + 1
            write_json_atomic(os.path.join(vdir, VERIFY_FILE_OK), cur)
    else:
        lines = [f"备份版本：{version}", f"校验时间：{ts}", "校验结果：未通过",
                 "失败项："]
        for x in res["bad"]:
            lines.append(f"  - {x.get('path')}：{x.get('why')}")
        for p in res["missing"]:
            lines.append(f"  - 缺失：{p}")
        for p in res["extra"]:
            lines.append(f"  - 多余未登记：{p}")
        if res.get("error"):
            lines.append(f"  - {res['error']}")
        write_text_atomic(os.path.join(vdir, VERIFY_FILE_BAD), "\n".join(lines) + "\n")
        okp = os.path.join(vdir, VERIFY_FILE_OK)
        if os.path.isfile(okp):
            try:
                os.remove(okp)
            except OSError:
                pass
    man = res.get("manifest") or {}
    detail = {"backup_version": version, "ok": bool(res["ok"]), "files_checked": res["files_checked"],
              "files_bad": len(res["bad"]), "missing": len(res["missing"]), "extra": len(res["extra"]),
              "checks": checks, "fingerprint": man.get("fingerprint")}
    _ledger(core, "backup_verify", detail)
    if res["ok"]:
        core.log("backup_verify", f"备份 {version} 校验通过（{res['files_checked']} 个文件）", detail)
    else:
        core.log("backup_verify", f"备份 {version} 校验未通过：{len(res['bad'])} 项异常、{len(res['missing'])} 个缺失", detail)
    return {"ok": bool(res["ok"]), "backup_version": version, "verified_at": ts,
            "files_checked": res["files_checked"], "files_bad": res["bad"], "missing": res["missing"],
            "extra": res["extra"], "checks": checks, "error": res.get("error"),
            "fingerprint": man.get("fingerprint"),
            "backup": _summary(man, is_latest=(version == _latest_version(root))) if man else None}


def _latest_version(root):
    latest = read_json(os.path.join(root, "最新.json"), None)
    if isinstance(latest, dict) and latest.get("backup_version"):
        return str(latest["backup_version"])
    dirs = _version_dirs(root)
    return dirs[-1] if dirs else None


def list_backups(core):
    root = _backup_root(core)
    latest = _latest_version(root)
    dirs = _version_dirs(root)
    out = []
    total = 0
    for v in reversed(dirs):
        vdir = os.path.join(root, v)
        man = read_json(os.path.join(vdir, MANIFEST_NAME), None)
        if not isinstance(man, dict):
            out.append({"backup_version": v, "valid": False, "is_latest": v == latest,
                        "verified": os.path.isfile(os.path.join(vdir, VERIFY_FILE_OK)),
                        "failed": os.path.isfile(os.path.join(vdir, VERIFY_FILE_BAD)),
                        "error": "备份清单缺失或损坏"})
            continue
        item = _summary(man, is_latest=(v == latest))
        item.update({
            "valid": True,
            "verified": os.path.isfile(os.path.join(vdir, VERIFY_FILE_OK)),
            "failed": os.path.isfile(os.path.join(vdir, VERIFY_FILE_BAD)),
            "excluded": man.get("excluded") or [],
        })
        total += int(man.get("total_bytes") or 0)
        out.append(item)
    return {"ok": True, "backup_root": BACKUP_DIR_NAME, "count": len(out), "latest": latest,
            "total_bytes": total, "backups": out}
