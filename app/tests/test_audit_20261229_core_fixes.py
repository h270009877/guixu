# -*- coding: utf-8 -*-
"""归墟 2026-12-29 核心审计修复回归测试（F1/F2/F4/F5/F6/F7/F8；F3 由 lead 负责）。

只使用临时目录、进程内 TestClient 与内存/本地伪造数据，不访问网络、不触碰真实数据。
运行：app/.venv/Scripts/python.exe -B app/tests/test_audit_20261229_core_fixes.py
"""
import base64
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient                    # noqa: E402

from app import create_app                                   # noqa: E402
from config import RuntimeConfig                             # noqa: E402
from core import ApiError, Core                              # noqa: E402
from routers import items as items_router                    # noqa: E402
from services import asset_repair, item_ops, versions         # noqa: E402
from services import prefetch_cache as PC                    # noqa: E402
from services import web_capture as WC                       # noqa: E402

PASS, FAIL = [], []
PNG = b"\x89PNG\r\n\x1a\n" + b"gx-audit29-core-fixes-" * 8


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name
          + (("  -> " + str(extra)[:420]) if (extra and not cond) else ""))


def ecode(r):
    try:
        return ((r.json() or {}).get("error") or {}).get("code")
    except Exception:
        return None


def raises_api(fn):
    """断言抛 ApiError，返回 (code, message, status)；未抛出返回 (None, '', None)。"""
    try:
        fn()
    except ApiError as e:
        return getattr(e, "code", None), getattr(e, "message", ""), getattr(e, "status", None)
    return None, "", None


def manifest_of(core, item_id):
    return core._read_item(core._path_of(item_id))[2]


def last_hash(core, item_id):
    evs = core.item_events(item_id)
    return (evs[-1].get("event_hash") if evs else None), evs


def main():
    old_env = {k: os.environ.get(k) for k in ("GX_NO_PLUGIN_SCAN", "GX_PET_AUTOSTART", "GX_FAULT_DIR")}
    tmp = tempfile.mkdtemp(prefix="gx_audit29_core_fixes_")
    os.environ["GX_NO_PLUGIN_SCAN"] = "1"
    os.environ["GX_PET_AUTOSTART"] = "0"
    os.environ["GX_FAULT_DIR"] = os.path.join(tmp, "faults")
    core = None
    app = None
    try:
        core = Core(os.path.join(tmp, "data"))
        lib = core.create_library("审计核心修复库", "x")
        lib_id = lib["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False)
        cfg = RuntimeConfig(allow_private_fetch=True)

        # ---------- A. 共享附件映射 ----------
        check("A1 routers._FILE_MIME 与 item_ops.ATTACHMENT_MIME 是同一个共享映射",
              items_router._FILE_MIME is item_ops.ATTACHMENT_MIME
              and tuple(item_ops.ATTACHMENT_MIME.keys()) == item_ops._FILE_SUFFIXES,
              (items_router._FILE_MIME is item_ops.ATTACHMENT_MIME,))
        check("A2 新增白名单后缀 .epub/.yaml 与既有 .docx 均由同一映射提供类型",
              item_ops.ATTACHMENT_MIME.get(".epub") == "application/epub+zip"
              and str(item_ops.ATTACHMENT_MIME.get(".yaml", "")).startswith("text/plain")
              and item_ops.ATTACHMENT_MIME.get(".docx", "").startswith("application/vnd.openxmlformats"),
              item_ops.ATTACHMENT_MIME.get(".epub"))
        check("A3 可执行后缀保持 octet-stream 且列入 open 禁用集合",
              all(item_ops.ATTACHMENT_MIME.get(x) == "application/octet-stream"
                  for x in (".bat", ".cmd", ".ps1", ".sh"))
              and set(item_ops.ATTACHMENT_OPEN_BLOCKED) == {".bat", ".cmd", ".ps1", ".sh"},
              item_ops.ATTACHMENT_OPEN_BLOCKED)

        # ---------- B. F4 事件链 log_head 不再漂移 ----------
        it_a = core.create_item(lib_id, "日志头测试", "v1 正文", topic="主题")
        iid_a = it_a["id"]
        h0, _ = last_hash(core, iid_a)
        check("B1 新建条目 log_head == 最后事件 event_hash", manifest_of(core, iid_a).get("log_head") == h0)
        up = core.update_item(iid_a, {"body": "v2 正文"})
        h1, evs1 = last_hash(core, iid_a)
        m1 = manifest_of(core, iid_a)
        check("B2 core.update_item 追加 edit 后 manifest.log_head 指向最后 edit 事件",
              up.get("version") == 2 and evs1 and evs1[-1].get("action") == "edit"
              and m1.get("log_head") == h1 and h1 != h0, (m1.get("log_head"), h1, evs1[-1:]))
        rr = versions.restore_version(core, iid_a, "1", expected_version=2)
        h2, evs2 = last_hash(core, iid_a)
        m2 = manifest_of(core, iid_a)
        check("B3 versions.restore_version 追加 version_restore 后 log_head == 最后事件",
              rr.get("version") == 3 and evs2 and evs2[-1].get("action") == "version_restore"
              and m2.get("log_head") == h2 and h2 != h1, (m2.get("log_head"), h2, evs2[-1:]))
        it_b = core.create_item(lib_id, "移出白名单日志头", "正文", topic="主题")
        iid_b = it_b["id"]
        core.set_security_level(iid_b, "internal")
        core.mark_whitelist(iid_b, reason="审计测试")
        core.clear_whitelist(iid_b, new_security_level="public")
        hb, evsb = last_hash(core, iid_b)
        mb = manifest_of(core, iid_b)
        check("B4 clear_whitelist 同时记录 security_level_change 时 log_head 也指向最后事件",
              [e.get("action") for e in evsb[-2:]] == ["whitelist_clear", "security_level_change"]
              and mb.get("log_head") == hb, ([e.get("action") for e in evsb], mb.get("log_head"), hb))

        # ---------- C. F5 布尔校验（不做真值强制）----------
        code, _m, _s = raises_api(lambda: core.create_item(
            lib_id, "布尔创建拦截", "正文", topic="主题", confirm_sensitive="false"))
        check("C1 core.create_item confirm_sensitive='false' → 400 bad_request", code == "bad_request", code)
        it_c = core.create_item(lib_id, "布尔校验条目", "正文", topic="主题")
        iid_c = it_c["id"]
        code, _m, _s = raises_api(lambda: core.set_security_level(iid_c, "private", confirm="false"))
        within = core.get_item(iid_c)
        check("C2 core.set_security_level confirm='false' → 400 且未改级别/未移库",
              code == "bad_request" and within.get("security_level") != "private"
              and within.get("library_id") == lib_id, (code, within.get("security_level"), within.get("library_id")))
        r = c.post(f"/api/v1/items/{iid_c}/security", json={"level": "private", "confirm": "false"})
        check("C3 POST /security confirm='false' → 400 bad_request",
              r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))
        for bad in ("false", 0, 1, None):
            r = c.post(f"/api/v1/items/{iid_c}/lock", json={"locked": bad})
        check("C4 POST /lock locked=%r 非布尔 → 400 bad_request" % (bad,),
                  r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:120]))
        m_c = manifest_of(core, iid_c)
        check("C5 非法锁定值不会改变条目状态",
              not m_c.get("locked") and m_c.get("locked_at") is None,
              (m_c.get("locked"), m_c.get("locked_at")))
        r = c.post(f"/api/v1/items/{iid_c}/lock", json={"locked": True})
        j = r.json() if r.status_code == 200 else {}
        check("C6 POST /lock locked=true 布尔值仍正常锁定",
              r.status_code == 200 and (j.get("item") or {}).get("locked") is True, (r.status_code, r.text[:160]))
        r = c.post(f"/api/v1/items/{iid_c}/lock", json={"locked": False})
        j = r.json() if r.status_code == 200 else {}
        check("C7 POST /lock locked=false 布尔值仍正常解锁",
              r.status_code == 200 and (j.get("item") or {}).get("locked") is False, (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items", json={"title": "布尔创建接口", "body": "正文", "topic": "主题",
                                          "security_level": "private", "confirm_sensitive": "true"})
        check("C8 POST /items confirm_sensitive='true' 字符串 → 400 bad_request（原会被当真）",
              r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/capture/note", json={
            "text": "布尔敏感确认测试正文", "security_level": "private", "confirm_sensitive": "false"})
        check("C9 POST /capture/note confirm_sensitive='false' 字符串 → 400 bad_request（notes 不得 bool() 宽转）",
              r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:160]))

        # ---------- D. F6/F7 共享附件映射 + 可执行附件只读下载 ----------
        it_f = core.create_item(lib_id, "附件映射测试", "正文", topic="主题")
        iid_f = it_f["id"]
        att_dir = os.path.join(core._path_of(iid_f), "附件")
        os.makedirs(att_dir, exist_ok=True)
        files = {
            "书.epub": b"EPUB-AUDIT-BYTES",
            "启动.bat": b"@echo off\r\necho audit\r\n",
            "停止.cmd": b"@echo off\r\n",
            "脚本.ps1": b"Write-Host audit\r\n",
            "run.sh": b"#!/bin/sh\necho audit\n",
            "设置.yaml": b"mode: audit\n",
            "报告.docx": b"PK\x03\x04docx-audit-bytes",
        }
        for name, data in files.items():
            with open(os.path.join(att_dir, name), "wb") as f:
                f.write(data)
        got = c.get(f"/api/v1/items/{iid_f}")
        atts = {a.get("name") for a in ((got.json().get("item") or {}).get("attachments") or [])}
        check("D1 attachments 清单列出原先缺失的 .epub/.yaml 与可执行后缀",
              set(files.keys()).issubset(atts), (atts, set(files.keys()) - atts))
        for name, data in files.items():
            r = c.get(f"/api/v1/items/{iid_f}/file/附件/{name}")
            ct = (r.headers.get("content-type") or "").lower()
            check("D2 可下载：" + name,
                  r.status_code == 200 and r.content == data and "attachment" in (r.headers.get("content-disposition") or "").lower(),
                  (r.status_code, ct, len(r.content)))
        r_epub = c.get(f"/api/v1/items/{iid_f}/file/附件/书.epub")
        r_yaml = c.get(f"/api/v1/items/{iid_f}/file/附件/设置.yaml")
        r_docx = c.get(f"/api/v1/items/{iid_f}/file/附件/报告.docx")
        check("D3 .epub / .yaml 走共享映射返回对应 MIME",
              "application/epub+zip" in (r_epub.headers.get("content-type") or "").lower()
              and "text/plain" in (r_yaml.headers.get("content-type") or "").lower(),
              (r_epub.headers.get("content-type"), r_yaml.headers.get("content-type")))
        check("D4 既有 .docx 正常下载 MIME 未被改变",
              r_docx.status_code == 200
              and "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in (r_docx.headers.get("content-type") or "").lower(),
              r_docx.headers.get("content-type"))
        opened, revealed = [], []
        orig_launch = items_router._launch_default_app
        orig_reveal = items_router._reveal_in_folder
        items_router._launch_default_app = lambda full: opened.append(full)
        items_router._reveal_in_folder = lambda full: revealed.append(full)
        try:
            for name in ("启动.bat", "停止.cmd", "脚本.ps1", "run.sh"):
                r = c.post(f"/api/v1/items/{iid_f}/file/open", json={"rel": f"附件/{name}"})
                check("D5 /file/open 禁止可执行附件：" + name,
                      r.status_code == 403 and ecode(r) == "open_blocked" and not opened,
                      (r.status_code, ecode(r), opened))
            r_down = c.get(f"/api/v1/items/{iid_f}/file/附件/启动.bat")
            check("D6 .bat 仍可下载，但固定为安全 application/octet-stream + attachment",
                  r_down.status_code == 200
                  and "application/octet-stream" in (r_down.headers.get("content-type") or "").lower()
                  and "attachment" in (r_down.headers.get("content-disposition") or "").lower()
                  and r_down.content == files["启动.bat"],
                  (r_down.status_code, r_down.headers.get("content-type"), r_down.headers.get("content-disposition")))
            r = c.post(f"/api/v1/items/{iid_f}/file/open", json={"rel": "附件/报告.docx"})
            check("D7 普通 .docx 的 /file/open 仍允许并调用默认程序",
                  r.status_code == 200 and len(opened) == 1, (r.status_code, r.text[:160], opened))
            r = c.post(f"/api/v1/items/{iid_f}/file/reveal", json={"rel": "附件/启动.bat"})
            check("D8 可执行附件仍可定位文件位置（仅禁止默认程序打开）",
                  r.status_code == 200 and len(revealed) == 1, (r.status_code, r.text[:160], revealed))
        finally:
            items_router._launch_default_app = orig_launch
            items_router._reveal_in_folder = orig_reveal

        # ---------- E. F1 锁定条目不能重试本地化；CAS 防旧正文覆盖并发编辑 ----------
        u_lock = "https://img.example.test/audit/lock-retry.png"
        it_lock = core.create_item(lib_id, "锁定重试本地化", f"旧正文\n\n![图]({u_lock})\n", topic="主题")
        iid_lock = it_lock["id"]
        item_ops.set_locked(core, iid_lock, True)
        r = c.post(f"/api/v1/items/{iid_lock}/localize-images", json={})
        check("E1 锁定条目 POST /localize-images → 409 item_locked",
              r.status_code == 409 and ecode(r) == "item_locked", (r.status_code, r.text[:160]))
        code, _m, _s = raises_api(lambda: asset_repair.retry_item_images(core, cfg, iid_lock))
        cur_lock = core.get_item(iid_lock)
        check("E2 锁定条目 retry_item_images 服务层也拒绝且正文/版本不变",
              code == "item_locked" and cur_lock.get("body") == it_lock["body"]
              and cur_lock.get("version") == 1, (code, cur_lock.get("version")))

        u_race = "https://img.example.test/audit/race-retry.png"
        it_r = core.create_item(lib_id, "重试并发编辑", f"原始旧正文\n\n![图]({u_race})\n", topic="主题")
        iid_r = it_r["id"]
        PC.put_bytes(core, u_race, PNG, "image/png")
        orig_localize = WC.localize_markdown_images

        def race_localize(*args, **kwargs):
            out = orig_localize(*args, **kwargs)
            core.update_item(iid_r, {"body": "用户并发编辑后的新正文"})
            return out

        WC.localize_markdown_images = race_localize
        try:
            code, msg, st = raises_api(lambda: asset_repair.retry_item_images(core, cfg, iid_r))
        finally:
            WC.localize_markdown_images = orig_localize
        cur_r = core.get_item(iid_r)
        assets_r = os.path.join(core._path_of(iid_r), "附件", "assets")
        no_assets_r = (not os.path.isdir(assets_r)) or not os.listdir(assets_r)
        check("E3 下载期间条目被并发编辑 → retry_item_images 抛 409 version_conflict",
              code == "version_conflict" and st == 409, (code, st, msg))
        check("E4 并发冲突时新正文未被旧正文覆盖、版本保留并发编辑结果、未落盘旧资产",
              (cur_r.get("body") or "").strip() == "用户并发编辑后的新正文" and cur_r.get("version") == 2 and no_assets_r,
              (cur_r.get("body"), cur_r.get("version"), no_assets_r))

        # ---------- F. F2 锁定条目不能浏览器补采；提交用新目录 + CAS ----------
        u_l2 = "https://img.example.test/audit/lock-refetch.png"
        it_l2 = core.create_item(lib_id, "锁定浏览器补采", f"旧正文\n\n![图]({u_l2})\n", topic="主题")
        iid_l2 = it_l2["id"]
        item_ops.set_locked(core, iid_l2, True)
        b64_png = base64.b64encode(PNG).decode("ascii")
        code, _m, _s = raises_api(lambda: asset_repair.apply_browser_assets(
            core, iid_l2, [{"url": u_l2, "mime": "image/png", "data_b64": b64_png}]))
        cur_l2 = core.get_item(iid_l2)
        check("F1 锁定条目 apply_browser_assets → 400 前先抛 409 item_locked，正文/版本不变",
              code == "item_locked" and cur_l2.get("body") == it_l2["body"]
              and cur_l2.get("version") == 1, (code, cur_l2.get("version")))

        u_ok = "https://img.example.test/audit/ok-refetch.png"
        it_ok = core.create_item(lib_id, "浏览器补采新实现", f"正文\n\n![图]({u_ok})\n", topic="主题")
        iid_ok = it_ok["id"]
        res_ok = asset_repair.apply_browser_assets(
            core, iid_ok, [{"url": u_ok, "mime": "image/png", "data_b64": b64_png}])
        cur_ok = core.get_item(iid_ok)
        assets_ok = os.path.join(core._path_of(iid_ok), "附件", "assets")
        ok_files = os.listdir(assets_ok) if os.path.isdir(assets_ok) else []
        check("F2 未锁定条目补采 200 路径：replaced=1/remaining=0/版本递增",
              res_ok.get("ok") is True and res_ok.get("replaced") == 1
              and res_ok.get("remaining") == 0 and res_ok.get("received") == 1
              and res_ok.get("version") == 2 and cur_ok.get("version") == 2, res_ok)
        check("F3 补采正文改写到 附件/assets 且新目录确有资产文件",
              "附件/assets/" in (cur_ok.get("body") or "") and "https://" not in (cur_ok.get("body") or "")
              and len(ok_files) == 1, (cur_ok.get("body"), ok_files))

        u_f2r = "https://img.example.test/audit/race-refetch.png"
        it_f2r = core.create_item(lib_id, "补采并发编辑", f"原始旧正文\n\n![图]({u_f2r})\n", topic="主题")
        iid_f2r = it_f2r["id"]
        orig_decode = asset_repair.base64.b64decode
        flag = {"done": False}

        def race_decode(data, *args, **kwargs):
            out = orig_decode(data, *args, **kwargs)
            if not flag["done"]:
                flag["done"] = True
                core.update_item(iid_f2r, {"body": "补采期间用户并发编辑后的新正文"})
            return out

        asset_repair.base64.b64decode = race_decode
        try:
            code, msg, st = raises_api(lambda: asset_repair.apply_browser_assets(
                core, iid_f2r, [{"url": u_f2r, "mime": "image/png", "data_b64": b64_png}]))
        finally:
            asset_repair.base64.b64decode = orig_decode
        cur_f2r = core.get_item(iid_f2r)
        assets_f2r = os.path.join(core._path_of(iid_f2r), "附件", "assets")
        no_assets_f2r = (not os.path.isdir(assets_f2r)) or not os.listdir(assets_f2r)
        check("F4 补采校验期间条目被并发编辑 → 409 version_conflict",
              code == "version_conflict" and st == 409, (code, st, msg))
        check("F5 补采冲突时未覆盖并发编辑正文、版本保留、未落盘新资产",
              (cur_f2r.get("body") or "").strip() == "补采期间用户并发编辑后的新正文"
              and cur_f2r.get("version") == 2 and no_assets_f2r,
              (cur_f2r.get("body"), cur_f2r.get("version"), no_assets_f2r))

        # ---------- G. F7 损坏版本快照统一转为 ApiError version_corrupt ----------
        it_v = core.create_item(lib_id, "损坏版本测试", "v1 正文", topic="主题")
        iid_v = it_v["id"]
        core.update_item(iid_v, {"body": "v2 正文"})
        folder_v = core._path_of(iid_v)
        with open(os.path.join(folder_v, "版本", "v0001.md"), "wb") as f:
            f.write(b"\xff\xfe\x00bad-utf8-snapshot-audit")
        code, msg, st = raises_api(lambda: versions.get_version(core, iid_v, "1"))
        check("G1 get_version 读取非 UTF-8 损坏快照 → ApiError version_corrupt（不再抛裸 UnicodeDecodeError）",
              code == "version_corrupt" and st == 500, (code, st, msg))
        full_v2 = core.get_item(iid_v)
        code, msg, st = raises_api(lambda: versions.restore_version(core, iid_v, "1", expected_version=2))
        after_v = core.get_item(iid_v)
        mh, evv = last_hash(core, iid_v)
        check("G2 restore_version 遇非 UTF-8 损坏快照 → ApiError version_corrupt",
              code == "version_corrupt" and st == 500, (code, st, msg))
        check("G3 恢复失败不改正文/版本/日志头，也不产生新版本文件",
              after_v.get("body") == full_v2.get("body") and after_v.get("version") == 2
              and manifest_of(core, iid_v).get("log_head") == mh
              and not os.path.exists(os.path.join(folder_v, "版本", "v0003.md")),
              (after_v.get("version"), after_v.get("body")))
        r = c.get(f"/api/v1/items/{iid_v}/versions/1")
        check("G4 HTTP 读取损坏快照返回 500 version_corrupt 而非内部错误",
              r.status_code == 500 and ecode(r) == "version_corrupt", (r.status_code, r.text[:160]))

        # ---------- H. F8 补采总量超限后回退字节计数，不连坐后续较小图片 ----------
        ua = "https://img.example.test/audit/batch-a.png"
        ub = "https://img.example.test/audit/batch-b.png"
        uc = "https://img.example.test/audit/batch-c.png"
        it_h = core.create_item(lib_id, "批量上限测试",
                                f"正文\n\n![a]({ua})\n![b]({ub})\n![c]({uc})\n", topic="主题")
        iid_h = it_h["id"]
        small_png = b"\x89PNG\r\n\x1a\nsmall-image-bytes"   # 有效 PNG 签名头，长度明显小于 PNG
        orig_max = asset_repair.MAX_BROWSER_BYTES
        asset_repair.MAX_BROWSER_BYTES = len(PNG) + 30
        try:
            res_h = asset_repair.apply_browser_assets(core, iid_h, [
                {"url": ua, "mime": "image/png", "data_b64": b64_png},
                {"url": ub, "mime": "image/png", "data_b64": base64.b64encode(PNG + b"xx").decode("ascii")},
                {"url": uc, "mime": "image/png", "data_b64": base64.b64encode(small_png).decode("ascii")},
            ])
        finally:
            asset_repair.MAX_BROWSER_BYTES = orig_max
        cur_h = core.get_item(iid_h)
        check("H1 第一张 ok、第二张超总量被拒、第三张较小图片仍被接收并替换",
              res_h.get("ok") is True and res_h.get("received") == 2 and res_h.get("replaced") == 2
              and res_h.get("remaining") == 1
              and any(x.get("reason") == "batch_too_large" for x in (res_h.get("rejected") or []))
              and cur_h.get("body", "").count("附件/assets/") == 2 and ub in cur_h.get("body", ""),
              (res_h, cur_h.get("body")))
        check("H2 超限被拒不写成资产，接收的两张已落盘到新目录",
              len(os.listdir(os.path.join(core._path_of(iid_h), "附件", "assets"))) == 2,
              os.listdir(os.path.join(core._path_of(iid_h), "附件", "assets")))

    finally:
        try:
            if app is not None and getattr(app.state, "pet", None) is not None:
                app.state.pet.close()
        except Exception:
            pass
        try:
            if core is not None:
                core.close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    print("\n==== 核心审计修复回归：%d 通过 / %d 失败 ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for n in FAIL:
            print("  -", n)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
