# -*- coding: utf-8 -*-
"""2026-12-25 审计修复回归：核心存储、AI 确认、知识包导入导出、抓取限额。

仅操作临时数据目录与本地内存夹具，不连接运行中的服务或互联网。
运行：app/.venv/Scripts/python app/tests/test_regressions_2026_12_25.py
"""
import base64
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

import httpx  # noqa: E402

from config import RuntimeConfig  # noqa: E402
from core import ApiError, Core, _parse_scalar, canon, read_json, sha256_hex, write_json_atomic  # noqa: E402
from services import ai_gateway as gw  # noqa: E402
from services import kbpack  # noqa: E402
from services import page_modules, sniff_rules, web_capture as wc  # noqa: E402

PASS, FAIL = [], []
_TMP = []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:400]) if (extra and not cond) else ""))


def temp_core(prefix):
    path = tempfile.mkdtemp(prefix=prefix)
    _TMP.append(path)
    return Core(path), path


def cleanup():
    for path in reversed(_TMP):
        # SQLite 连接不关闭时 Windows 上会占用文件；逐个忽略已释放的对象。
        shutil.rmtree(path, ignore_errors=True)


def api_error(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ApiError as e:
        return e
    return None


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _resign(raw, mutate):
    """修改包内条目并重算其 sha256 与 items_root（只用于构造回归攻击包）。"""
    zin = zipfile.ZipFile(io.BytesIO(raw))
    names = zin.namelist()
    files = {n: zin.read(n) for n in names}
    zin.close()
    manifest = json.loads(files["manifest.json"].decode("utf-8"))
    for item in manifest["items_index"]:
        ef = item["entry_file"]
        entry = json.loads(files[ef].decode("utf-8"))
        if mutate(entry):
            eb = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            files[ef] = eb
            item["entry_sha256"] = "sha256:" + __import__("hashlib").sha256(eb).hexdigest()
            item["bytes"] = len(eb)
    manifest["items_root"] = "sha256:" + sha256_hex(canon([[x["entry_file"], x["entry_sha256"]]
                                                           for x in manifest["items_index"]]))
    files["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(n, files[n])
    return _b64(out.getvalue())


def export_source(libname, title, body, tags=None):
    src, _ = temp_core("gx_reg_src_")
    lid = src.create_library(libname)["library_id"]
    it = src.create_item(lid, title, body, topic="通用", tags=tags or ["来源"])
    pk = kbpack.export_pack(src, {"library_id": lid})
    return src, base64.b64decode(pk["content_b64"]), it


def test_core():
    # 1) 标签含逗号/引号，经 dump_md→文件→parse_md 往返不拆分、不丢字。
    c, _ = temp_core("gx_reg_core_")
    std = c.create_library("核心测试库")["library_id"]
    tags = ["甲,乙", '带"引号', "含 空格"]
    it = c.create_item(std, "标签往返", "正文", topic="通用", tags=tags)
    got = c.get_item(it["id"])
    check("核心：含逗号/引号的标签完整往返", got["tags"] == tags, got.get("tags"))
    with open(os.path.join(c._path_of(it["id"]), "正文.md"), encoding="utf-8") as f:
        raw = f.read()
    check("核心：落盘标签采用可逆 JSON 数组格式且仍能读取",
          '"甲,乙"' in raw and c.get_item(it["id"])["body"].rstrip("\n") == "正文")
    check("核心：旧式非 JSON 方括号标签仍按逗号兼容解析",
          _parse_scalar("[旧标签, 另一个]") == ["旧标签", "另一个"], _parse_scalar("[旧标签, 另一个]"))
    c.db.close()

    # 2) 注册表镜像 generation 损坏：fail-closed，不 500；所有者可显式修复为通用。
    c, _ = temp_core("gx_reg_mirror_")
    first_lid = c.create_library("镜像策略测试库")["library_id"]
    lib = next(x for x in c.libraries() if x["library_id"] == first_lid)
    lid, lname = lib["library_id"], lib["name"]
    c.create_item(lid, "策略降级锁", "内部正文", topic="通用")
    reg = c._registry()
    entry = next(e for e in reg["libraries"] if e["library_id"] == lid)
    entry["egress"]["generation"] = "坏数据"
    write_json_atomic(c.registry_path, reg)
    try:
        libs = c.libraries()
        mode_after = next(e for e in libs if e["library_id"] == lid)
        ok_list = (mode_after["mode"] == "sensitive" and mode_after["verified"] is False
                   and mode_after["generation"] == 1)
        exp_err = api_error(c.export_item, c.list_items(lid)[0]["id"])
        ok_export = exp_err is not None and exp_err.code == "export_blocked"
    except Exception as e:
        ok_list, ok_export = False, False
        libs = f"{type(e).__name__}: {e}"
    check("核心：镜像 generation 损坏按敏感库处理且列表不报错", ok_list, libs)
    check("核心：镜像损坏期间导出被拦截", ok_export, exp_err.code if exp_err else "未拦截/其他异常")
    try:
        c.set_egress(lid, "standard", confirm_name=lname)
        fixed = next(e for e in c.libraries() if e["library_id"] == lid)
        ok_fix = fixed["mode"] == "standard" and fixed["verified"] is True and fixed["generation"] == 2
    except Exception as e:
        ok_fix = False
        fixed = f"{type(e).__name__}: {e}"
    check("核心：所有者可显式修复损坏镜像（generation 单调递增到 2）", ok_fix, fixed)
    c.db.close()

    # 3) Windows 设备保留名：条目可入库可读；库名仍按既有规则拒绝。
    c, _ = temp_core("gx_reg_names_")
    std = c.create_library("设备名测试库")["library_id"]
    ok_items = True
    detail = ""
    for title, topic in [("设备名主题", "CON"), ("NUL", "通用"), ("COM1.txt", "通用")]:
        try:
            it = c.create_item(std, title, "设备名不应导致建目录失败", topic=topic)
            if c.get_item(it["id"])["title"] != title or not os.path.isfile(os.path.join(c._path_of(it["id"]), "正文.md")):
                ok_items, detail = False, (title, topic)
        except Exception as e:
            ok_items, detail = False, f"{type(e).__name__}: {e}"
    check("核心：CON/NUL/COM1 作为条目名或主题可安全入库并读回", ok_items, detail)
    bad_names = [api_error(c.create_library, n) for n in ("CON", "NUL.txt", "带尾点.")]
    check("核心：库名 CON/NUL.txt/尾点仍明确拒绝（不改变既有校验）",
          all(e is not None and e.code == "bad_library_name" for e in bad_names), bad_names)
    c.db.close()

    # 4) 设置 PATCH 混入未知键：整体拒绝，不能先落盘部分有效字段。
    c, _ = temp_core("gx_reg_settings_")
    c.update_settings({"ai_model": "before-model"})
    before = c.get_ai_config()
    err = api_error(c.update_settings, {"ai_model": "should-not-stick", "not_a_setting": 1})
    after = c.get_ai_config()
    check("核心：设置含未知键整体拒绝且不产生部分更新",
          err is not None and err.code == "bad_request" and before == after, (err.code if err else None,
                                                                           before.get("ai_model"), after.get("ai_model")))
    c.db.close()


def test_ai():
    c, _ = temp_core("gx_reg_ai_")
    std = c.create_library("AI测试库")["library_id"]
    it = c.create_item(std, "AI确认绑定", "供模型总结的本地测试正文", topic="通用")
    c.update_settings({"ai_enabled": True, "outbound_enabled": True,
                       "ai_provider": "mock", "ai_model": "mock-model-a"})
    first = gw.prepare_confirm(c, std, [it["id"]], "")
    token = first["confirm_token"]
    c.update_settings({"ai_model": "mock-model-b"})
    err = api_error(gw.send, c, RuntimeConfig(), token, confirm=True)
    check("AI：确认后仅修改模型名也被拒绝（config_changed，不发送）",
          err is not None and err.code == "config_changed" and err.status == 409,
          (getattr(err, "code", None), getattr(err, "status", None)))
    second = gw.prepare_confirm(c, std, [it["id"]], "")
    try:
        res = gw.send(c, RuntimeConfig(), second["confirm_token"], confirm=True)
        ok = isinstance(res, dict)
        # mock 成功路径不包含真实网络出站字段也需要标记 mock；只验证返回结构可用。
        detail = list(res.keys()) if isinstance(res, dict) else type(res).__name__
    except Exception as e:
        ok, detail = False, f"{type(e).__name__}: {e}"
    check("AI：重新确认后 mock 本地成功，修复不阻断正常流程", ok, detail)
    c.db.close()


def test_kbpack():
    # 5) 默认导出排除敏感项：响应、manifest 与包内均不带标题/编号。
    c, _ = temp_core("gx_reg_export_")
    lid = c.create_library("可公开库")["library_id"]
    c.create_item(lid, "公开正常项", "公开正文", topic="通用", tags=["公开"])
    secret_title = "绝密收购代号朱雀"
    secret = c.create_item(lid, secret_title, "绝密正文标识青龙", topic="通用",
                           security_level="confidential", confirm_sensitive=True)
    pk = kbpack.export_pack(c, {})
    raw = base64.b64decode(pk["content_b64"])
    zin = zipfile.ZipFile(io.BytesIO(raw))
    raw_text = "\n".join(zin.read(n).decode("utf-8", "ignore") for n in zin.namelist())
    raw_manifest = json.loads(zin.read("manifest.json").decode("utf-8"))
    zin.close()
    excluded_shape = pk["excluded"] == raw_manifest["excluded"] and all(set(x) == {"reason"} for x in pk["excluded"])
    leak = any(x in json.dumps(pk, ensure_ascii=False) or x in raw_text or x in [n for n in []]
               for x in (secret_title, secret["id"], "绝密正文标识青龙"))
    check("知识包：默认导出 excluded 只保留原因且响应不泄密", excluded_shape and not leak,
          pk.get("excluded"))
    check("知识包：包内不包含被排除敏感条目的标题/编号/正文", not leak, "泄露")
    c.db.close()

    # 6) 损坏 extras：预检先于任何库/条目写入，dry_run 与真实导入均无半成品。
    src, raw, _ = export_source("原子校验源库", "有效条目", "有效正文")
    payload = {"content_b64": _resign(raw, lambda e: e.update({"extras": {"扩展/坏.txt": "%%%不是base64"}}) or True),
               "conflict": "skip", "confirm_sensitive": True}
    ok_all = True
    detail = []
    for dry in (True, False):
        dst, _ = temp_core("gx_reg_badzip_")
        before = dst._registry()
        err = api_error(kbpack.import_pack, dst, {"content_b64": payload["content_b64"], "dry_run": dry})
        after = dst._registry()
        ok = err is not None and err.code == "kbpack_corrupt" and not after["libraries"] and before == after
        ok_all = ok_all and ok
        detail.append((dry, getattr(err, "code", None), len(after["libraries"])))
        dst.db.close()
    check("知识包：坏 extras 在写入前拒绝，dry_run 与导入都不建库/不半写入", ok_all, detail)
    src.db.close()

    # 7) manifest 解压炸弹：压缩比/上限校验返回 413 kbpack_too_large，不解析巨型 JSON。
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", "A" * (kbpack._MAX_ZIP_MANIFEST + 1))
    dst, _ = temp_core("gx_reg_bomb_")
    err = api_error(kbpack.import_pack, dst, {"content_b64": _b64(buf.getvalue())})
    check("知识包：超限/高压缩比 manifest 被拒绝为 413 kbpack_too_large",
          err is not None and err.code == "kbpack_too_large" and err.status == 413,
          (getattr(err, "code", None), getattr(err, "status", None)))
    dst.db.close()

    # 8) overwrite 升级密级：公开→机密必须迁移到敏感库并自动受保护；不能写回原通用库。
    src, raw, _ = export_source("覆盖目标库", "待覆盖条目", "安全旧正文")
    def _to_conf(e):
        if e.get("title") != "待覆盖条目":
            return False
        e.update({"body": "绝密新正文", "security_level": "confidential", "protected": True})
        return True
    b64 = _resign(raw, _to_conf)
    dst, _ = temp_core("gx_reg_overwrite_")
    target = dst.create_library("覆盖目标库")
    tid = target["library_id"]
    old = dst.create_item(tid, "待覆盖条目", "安全旧正文", topic="通用")
    res = kbpack.import_pack(dst, {"content_b64": b64, "conflict": "overwrite", "confirm_sensitive": True})
    upd = dst.get_item(old["id"])
    check("知识包：覆盖为机密后密级提升、自动保护、迁入敏感库且正文为新内容",
          res["stats"]["overwritten"] == 1 and upd["security_level"] == "confidential" and upd["protected"] is True
          and upd["library_id"] != tid and upd["body"].rstrip("\n") == "绝密新正文",
          (res.get("stats"), tid, upd.get("library_id"), upd.get("library_name"), upd.get("security_level"),
           upd.get("protected"), upd.get("body")))
    check("知识包：已升级到敏感库的覆盖条目不再出现在原通用库且外部导出被拦截",
          all(x["id"] != old["id"] for x in dst.list_items(tid)) and api_error(dst.export_item, old["id"]) is not None)
    # 再用一份声称 public 的同标题包覆盖：已机密/受保护不能被降级。
    try:
        low_res = kbpack.import_pack(dst, {"content_b64": _b64(raw), "conflict": "overwrite", "confirm_sensitive": True})
        low_err = None
    except ApiError as e:
        low_res, low_err = None, (e.code, e.message, e.status)
    after = dst.get_item(old["id"])
    check("知识包：受保护/机密条目不能被低密级包覆盖（不降级、正文不变，低密级包只作新条目）",
          after["security_level"] == "confidential" and after["protected"] is True
          and after["body"].rstrip("\n") == "绝密新正文"
          and low_err is None and bool(low_res) and low_res.get("stats", {}).get("imported") == 1,
          (after.get("security_level"), after.get("protected"), (low_res or {}).get("stats"), low_err))
    src.db.close()
    dst.db.close()

    # 9) overwrite 不能借低密级包把私密库中已有条目正文替换后流出：私密属性/库保持不变。
    src, raw, _ = export_source("公开来源库", "私密覆盖目标", "公开包里的替换正文")
    dst, _ = temp_core("gx_reg_downgrade_")
    std = dst.create_library("降级测试通用库")["library_id"]
    priv = dst.create_item(std, "私密覆盖目标", "私密原正文", topic="通用", security_level="private",
                           confirm_sensitive=True)
    vault_name = next(x["name"] for x in dst.libraries() if x["library_id"] == priv["library_id"])
    b64 = _resign(raw, lambda e: e.update({"library_name": vault_name}) or True)
    try:
        res2 = kbpack.import_pack(dst, {"content_b64": b64, "conflict": "overwrite", "confirm_sensitive": True})
    except ApiError as e:
        res2 = {"stats": {}, "error": e.code}
    held = dst.get_item(priv["id"])
    check("知识包：用公开包 overwrite 私密条目后仍是私密、仍留敏感库且导出仍被拦截",
          held["security_level"] == "private" and held["library_id"] == priv["library_id"]
          and api_error(dst.export_item, priv["id"]) is not None, (held.get("security_level"), held.get("library_id"), res2.get("stats")))
    src.db.close()
    dst.db.close()


class _DripHandler(__import__("http.server").server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "5")
        self.end_headers()
        for _ in range(5):
            import time
            time.sleep(0.12)
            try:
                self.wfile.write(b"x")
                self.wfile.flush()
            except OSError:
                break

    def log_message(self, *a):
        pass


def test_capture():
    # 10) 慢滴响应：总 deadline 生效，不能靠每块很小拖过 timeout。
    from http.server import ThreadingHTTPServer
    import threading, time
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _DripHandler)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    t0 = time.monotonic()
    err = api_error(wc.fetch_url, base + "/drip", allow_private=True, max_bytes=100, timeout=0.30)
    elapsed = time.monotonic() - t0
    t_asset = time.monotonic()
    err_asset = api_error(wc._fetch_asset, base + "/drip", allow_private=True, max_bytes=100, timeout=0.30)
    asset_elapsed = time.monotonic() - t_asset
    srv.shutdown()
    srv.server_close()
    check("抓取：慢滴响应在总时限附近抛 fetch_timeout",
          err is not None and err.code == "fetch_timeout" and elapsed < 2.0,
          (getattr(err, "code", None), round(elapsed, 3)))
    check("抓取：附件资源下载同样受总时限约束",
          err_asset is not None and err_asset.code == "fetch_timeout" and asset_elapsed < 2.0,
          (getattr(err_asset, "code", None), round(asset_elapsed, 3)))

    # 11) robots 重定向：必须沿同源跳转读取规则，而不是把 3xx 当作无规则。
    class _Robots(__import__("http.server").server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/robots.txt":
                self.send_response(302)
                self.send_header("Location", "/rules/robots.txt")
                self.end_headers()
            elif self.path == "/rules/robots.txt":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"User-agent: *\nDisallow: /private\n")
            elif self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/private")
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body>PRIVATE-SECRET</body></html>")

        def log_message(self, *a):
            pass
    s2 = ThreadingHTTPServer(("127.0.0.1", 0), _Robots)
    s2.daemon_threads = True
    threading.Thread(target=s2.serve_forever, daemon=True).start()
    b2 = f"http://127.0.0.1:{s2.server_address[1]}"
    try:
        allowed = wc.robots_allowed(b2 + "/private", allow_private=True)
        err2 = api_error(wc.fetch_url, b2 + "/start", allow_private=True, max_bytes=10000, timeout=2.0)
        ok_redirect = allowed is False and err2 is not None and err2.code == "robots_disallowed"
    except Exception as e:
        allowed, err2, ok_redirect = None, None, False
    finally:
        s2.shutdown()
        s2.server_close()
    check("抓取：robots.txt 同源重定向被跟随，HTTP 跳转到 /private 被每跳复查拦截",
          ok_redirect, (allowed, getattr(err2, "code", None)))

    # 12) 嗅探统计非法内部字段不应抛出未预期异常（纯函数）。
    try:
        v = sniff_rules._count("无效计数")
        v2 = sniff_rules._count(3)
        ok_cnt = v == 0 and v2 == 3
    except Exception:
        ok_cnt = False
    check("嗅探：损坏计数按 0 容错，正常值保留", ok_cnt, (globals().get("v"), globals().get("v2")))

    # 16) DNS 两次解析结果不同：真实连接必须固定到 check_host 当次返回的公网 IP，不能再次解析。
    import socket
    import time

    rebound_hits = []

    class _RebindHandler(__import__("http.server").server.BaseHTTPRequestHandler):
        def do_GET(self):
            rebound_hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *a):
            pass

    s3 = ThreadingHTTPServer(("127.0.0.1", 0), _RebindHandler)
    s3.daemon_threads = True
    threading.Thread(target=s3.serve_forever, daemon=True).start()
    real_getaddrinfo = socket.getaddrinfo
    lookups = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        name = host.decode("ascii", "ignore") if isinstance(host, bytes) else host
        if name == "rebind.test":
            lookups.append(int(port or 80))
            ip = "93.184.216.34" if len(lookups) == 1 else "127.0.0.1"
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, int(port or 80)))]
        return real_getaddrinfo(host, port, *args, **kwargs)

    wc.reset_runtime_cache()
    socket.getaddrinfo = fake_getaddrinfo
    try:
        rebind_err = api_error(wc._fetch_asset, f"http://rebind.test:{s3.server_address[1]}/x",
                               allow_private=False, timeout=2.0)
    finally:
        socket.getaddrinfo = real_getaddrinfo
        s3.shutdown()
        s3.server_close()
    check("抓取：DNS rebinding 连接阶段复验并固定已校验 IP，第二次解析为内网也不得命中本地站",
          rebind_err is not None and rebind_err.code == "private_address"
          and len(lookups) == 2 and not rebound_hits,
          (getattr(rebind_err, "code", None), lookups, rebound_hits[:2]))

    # 17) robots.txt 慢滴：必须受剩余总时限约束，不能先等 5 秒后仍继续访问正文。
    robots_page_hits = []
    robots_drip_hits = []

    class _RobotsDrip(__import__("http.server").server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/robots.txt":
                robots_drip_hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", "20")
                self.end_headers()
                for _ in range(5):
                    time.sleep(0.12)
                    try:
                        self.wfile.write(b"Use\n")
                        self.wfile.flush()
                    except OSError:
                        break
                return
            robots_page_hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    s4 = ThreadingHTTPServer(("127.0.0.1", 0), _RobotsDrip)
    s4.daemon_threads = True
    threading.Thread(target=s4.serve_forever, daemon=True).start()
    wc.reset_runtime_cache()
    r_t0 = time.monotonic()
    try:
        robots_drip_err = api_error(wc.fetch_url, f"http://127.0.0.1:{s4.server_address[1]}/page",
                                    allow_private=True, timeout=0.30)
    except Exception as e:
        robots_drip_err = e
    finally:
        r_elapsed = time.monotonic() - r_t0
        wc.reset_runtime_cache()
        s4.shutdown()
        s4.server_close()
    check("抓取：robots.txt 慢滴受请求剩余总时限约束，且不会在超时后继续访问正文",
          isinstance(robots_drip_err, ApiError) and robots_drip_err.code == "fetch_timeout"
          and r_elapsed < 1.5 and bool(robots_drip_hits) and not robots_page_hits,
          (getattr(robots_drip_err, "code", None), round(r_elapsed, 3), len(robots_drip_hits), robots_page_hits[:1]))


def test_formats():
    # 13) URL 规范化不能让编码的保留字符变成另一种语义。
    cases = {
        "files/report%20(final).pdf": "https://example.com/a/files/report%20(final).pdf",
        "files%2Fsecret.pdf": "https://example.com/a/files%2Fsecret.pdf",
        "report.pdf?token=a%26b%3Dc": "https://example.com/a/report.pdf?token=a%26b%3Dc",
    }
    got = {href: page_modules._abs("https://example.com/a/", href) for href in cases}
    check("页面模块：URL 编码的保留字符与签名参数保持不变", got == cases, got)

    # 14) XLSX 稀疏列：按 r="C1" 定位，不能把 C 列挤到 B 列。
    from types import SimpleNamespace
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    cells = [("A1", "产品名称"), ("C1", "库存规格"), ("A2", "苹果手机"),
             ("C2", "128GB 黑色"), ("A3", "华为手机"), ("C3", "256GB 白色")]
    rows = {}
    for ref, value in cells:
        rows.setdefault(ref[1:], []).append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
    sheet = f'<?xml version="1.0" encoding="UTF-8"?><worksheet {ns}><sheetData>' + "".join(
        f'<row r="{r}">{"".join(cs)}</row>' for r, cs in rows.items()) + "</sheetData></worksheet>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet.encode("utf-8"))
    page = SimpleNamespace(raw=buf.getvalue(), final_url="https://example.com/stock.xlsx",
                           title="库存表", filename="stock.xlsx")
    try:
        art = wc.extract_xlsx(page)
        md = art.markdown
        ok_xlsx = ("| 产品名称 |  | 库存规格 |" in md and "| 苹果手机 |  | 128GB 黑色 |" in md
                   and "| 华为手机 |  | 256GB 白色 |" in md)
    except Exception as e:
        md, ok_xlsx = repr(e), False
    check("Office：XLSX 稀疏表保留空列和原始列坐标", ok_xlsx, md[-500:])

    # 15) Office ZIP 炸弹：高压缩比 XML 必须在解压前被拒绝。
    doc = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{"A" * (3 * 1024 * 1024)}</w:t></w:r></w:p></w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", doc.encode("utf-8"))
    raw = buf.getvalue()
    err = api_error(wc.extract_docx, SimpleNamespace(raw=raw))
    check("Office：高压缩比 DOCX 成员被 422 拒绝且不展开巨量文本",
          len(raw) < 100 * 1024 and err is not None and err.code == "extract_failed" and err.status == 422,
          (len(raw), getattr(err, "code", None), getattr(err, "status", None)))


def main():
    failed = []
    try:
        for fn in (test_core, test_ai, test_kbpack, test_capture, test_formats):
            try:
                fn()
            except Exception as e:
                import traceback
                traceback.print_exc()
                failed.append(f"{fn.__name__}: {type(e).__name__}: {e}")
                check(f"{fn.__name__} 未异常中止", False, failed[-1])
    finally:
        cleanup()
    print(f"\nRESULT pass={len(PASS)} fail={len(FAIL)} pass_tests={len(PASS)}")
    if FAIL or failed:
        print("FAILED:", FAIL, failed)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
