# -*- coding: utf-8 -*-
"""2026-12-26 审计修复回归；只使用临时目录，不接触 live 数据。"""
import base64
import csv
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from core import ApiError, Core  # noqa: E402
from services import backup, item_ops, kbpack, office_create, presentation, sniff_rules  # noqa: E402

PASS, FAIL, TMP = [], [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:300]) if extra and not cond else ""))


def newcore():
    path = tempfile.mkdtemp(prefix="gx_audit26_")
    TMP.append((Core(path), path))
    return TMP[-1][0]


def raises(fn, code):
    try:
        fn()
    except ApiError as e:
        return e.code == code
    return False


def main():
    c = newcore()
    lib = c.create_library("回归库")["library_id"]
    it = c.create_item(lib, "受保护原文", "机密正文", topic="通用", tags=["回归"])
    c.mark_whitelist(it["id"], reason="test", auto=False)
    cp = item_ops.duplicate_item(c, it["id"])
    check("复制受保护条目后副本仍受保护", bool(cp.get("protected")) and cp["id"] != it["id"], cp)
    check("普通库不能占用敏感资料库保留名",
          raises(lambda: c.create_library("敏感资料库", mode="standard"), "bad_library_name"))
    pv = c.create_item(lib, "私密条目", "secret", topic="通用", security_level="private", confirm_sensitive=True)
    check("私密条目仍自动进入真正的敏感库", pv.get("security_level") == "private" and c.effective_egress(pv["library_id"])["mode"] == "sensitive")
    check("drawio 在附件下载白名单", ".drawio" in item_ops._FILE_SUFFIXES)

    # kbpack overwrite：锁保护 + 附件/元素真实替换。
    src = newcore()
    sl = src.create_library("同库")["library_id"]
    src.create_item(sl, "覆盖测试", "新正文", topic="通用", tags=["新"],
                    extras={"附件/新.bin": b"NEW-BIN", "扩展/新.txt": b"NEW-TXT"},
                    elements=[{"type": "text", "title": "新元素", "body": "新元素正文"}])
    pack = kbpack.export_pack(src, {"library_id": sl})
    dst = newcore()
    dl = dst.create_library("同库")["library_id"]
    old = dst.create_item(dl, "覆盖测试", "旧正文", topic="通用", tags=["旧"],
                          extras={"附件/旧.bin": b"OLD-BIN", "扩展/旧.txt": b"OLD-TXT"},
                          elements=[{"type": "text", "title": "旧元素", "body": "旧元素正文"}])
    result = kbpack.import_pack(dst, {"content_b64": pack["content_b64"], "conflict": "overwrite"})
    got = dst.get_item(old["id"])
    folder = dst._path_of(old["id"])
    check("overwrite 新 extras 落盘且旧 extras 被替换",
          os.path.isfile(os.path.join(folder, "附件", "新.bin"))
          and not os.path.exists(os.path.join(folder, "附件", "旧.bin")))
    check("overwrite 新 elements 生效且旧元素被替换",
          len(result["overwritten"]) == 1 and [e["title"] for e in got.get("elements", [])] == ["新元素"], got.get("elements"))
    before = dst.get_item(old["id"])["body"].rstrip("\n")
    item_ops.set_locked(dst, old["id"], True)
    locked_res = kbpack.import_pack(dst, {"content_b64": pack["content_b64"], "conflict": "overwrite"})
    after = dst.get_item(old["id"])["body"].rstrip("\n")
    check("锁定条目拒绝 overwrite 导入且正文不变",
          len(locked_res["failed"]) == 1 and locked_res["failed"][0].get("why") == "item_locked" and before == after == "新正文", locked_res["failed"])

    # 总结写操作也受锁保护；只读仍可用。
    p = newcore()
    pl = p.create_library("展示库")["library_id"]
    pi = p.create_item(pl, "总结锁定", "第一条\n第二条", topic="通用")
    try:
        presentation.summary_action(p, pi["id"], "generate", {})
        item_ops.set_locked(p, pi["id"], True)
        check("锁定后禁止确认总结", raises(lambda: presentation.summary_action(p, pi["id"], "confirm", {}), "item_locked"))
        check("锁定后仍可读取总结", bool(presentation.summary_get(p, pi["id"]).get("summary")))
    except Exception as e:
        check("总结锁回归执行", False, repr(e))

    # CSV 公式中和，同时保留严格数值。
    raw = office_create.build_csv(["名称", "值"], [["=1+1", "-12.5"], ["+CMD", "-公式"], ["@x", "safe"]]).decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(raw)))
    check("CSV 危险公式前缀被中和", rows[1][0] == "'=1+1" and rows[2][0] == "'+CMD" and rows[3][0] == "'@x", rows)
    check("CSV 严格负数保持原值而非误伤", rows[1][1] == "-12.5" and rows[2][1] == "'-公式", rows)

    # 损坏 sniff 规则字段不再触发 500。
    pub = sniff_rules._public_rule({"rule_id": "r", "site": "s", "structure_key": "k", "adopted": [], "excluded": 7})
    check("sniff 规则 excluded 损坏值容错为 0", pub.get("excluded_count") == 0 and pub.get("excluded") == [], pub)

    # verify 清单禁止 ../ 越出 files 目录。
    bdir = tempfile.mkdtemp(prefix="gx_backup26_")
    try:
        os.makedirs(os.path.join(bdir, "files"))
        with open(os.path.join(bdir, "secret.txt"), "w", encoding="utf-8") as f:
            f.write("outside")
        import json
        with open(os.path.join(bdir, backup.MANIFEST_NAME), "w", encoding="utf-8") as f:
            json.dump({"schema": backup.BACKUP_SCHEMA, "files": [{"path": "../secret.txt", "bytes": 7, "sha256": "x"}]}, f)
        bres = backup._check_version(bdir)
        check("备份校验拒绝清单 ../ 路径逃逸", any("非法路径" in b.get("why", "") for b in bres.get("bad", [])), bres.get("bad"))
    finally:
        shutil.rmtree(bdir, ignore_errors=True)

    # 单条事件超过旧的 64KiB 尾窗时，下一条仍必须接在上一条哈希之后。
    lp = os.path.join(bdir if False else tempfile.mkdtemp(prefix="gx_log26_"), "log.jsonl")
    try:
        c._append_chained(lp, {"action": "huge", "detail": {"x": "a" * 70000}})
        ev2 = c._append_chained(lp, {"action": "after_huge"})
        check("超长日志尾仍可正确接链", ev2.get("seq") == 2 and c.verify_chain(lp).get("ok"), c.verify_chain(lp))
        shutil.rmtree(os.path.dirname(lp), ignore_errors=True)
    except Exception as e:
        check("超长日志尾回归", False, repr(e))

    for cc, _ in TMP:
        try:
            cc.db.close()
        except Exception:
            pass
    for _, path in reversed(TMP):
        shutil.rmtree(path, ignore_errors=True)
    print(f"RESULT pass={len(PASS)} fail={len(FAIL)}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
