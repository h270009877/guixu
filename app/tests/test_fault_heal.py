# -*- coding: utf-8 -*-
"""归墟 · 故障记录与自愈机制自动化测试（v0.20 增量）。

覆盖：
  A 故障仓库：首次建目录并写入 4 条历史案例（启动 3 + 素材签名过期 1）、记录/去重/解决/复发关联、索引损坏自动重建、坏文件跳过、
    日志截断、相似检索排序与无关联查询、best_resolved
  B 运行期异常：normalize_path 归一化、record_runtime_exception 同类去重
  C 启动自愈：残留 http.server / 旧归墟(404) / 健康归墟(不重复启动) / 其他程序(不杀、记 unresolved) /
    --no-kill / 空闲端口 / 依赖缺失登记
  D HTTP 接口：列表、筛选、详情、登记、搜索、解决、404、400、doctor、真实 500 处理器自动写记录并去重
  E 命令行与 BAT：preflight --json 退出码、BAT 已接入 fault_heal 且 GBK/CRLF 完好

运行：app/.venv/Scripts/python app/tests/test_fault_heal.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
SERVER = os.path.join(APP, "server")
WEB = os.path.join(APP, "web")
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from fastapi.routing import APIRoute                   # noqa: E402

import app as app_mod                                  # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import fault_heal as FH                  # noqa: E402
from services import fault_store as FS                 # noqa: E402
from services.fault_store import FaultStore            # noqa: E402

PASS, FAIL = [], []
HEAL_FILE = os.path.join(SERVER, "services", "fault_heal.py")
BAT_FILE = os.path.normpath(os.path.join(APP, "..", "启动归墟.bat"))


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:340]) if (extra and not cond) else ""))


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def listening(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def wait_up(port, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if listening(port):
            return True
        time.sleep(0.15)
    return False


def wait_down(port, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if not listening(port):
            return True
        time.sleep(0.15)
    return False


def kill_proc(p):
    try:
        if p is None or p.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/PID", str(p.pid)], capture_output=True, timeout=10)
        else:
            p.kill()
        try:
            p.wait(timeout=5)
        except Exception:
            pass
    except Exception:
        pass


def spawn(args, cwd=None):
    return subprocess.Popen(args, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class HealthHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/api/v1/health":
            raw = json.dumps({"ok": True, "name": "归墟", "version": "0.9.0"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_response(404)
            self.end_headers()


STALE_MAIN = (
    "import http.server, socketserver, sys\n"
    "port = int(sys.argv[1])\n"
    "class H(http.server.BaseHTTPRequestHandler):\n"
    "    def log_message(self, *a): pass\n"
    "    def do_GET(self):\n"
    "        self.send_response(404); self.end_headers(); self.wfile.write(b'old guxu')\n"
    "socketserver.TCPServer.allow_reuse_address = True\n"
    "socketserver.TCPServer(('127.0.0.1', port), H).serve_forever()\n"
)

FOREIGN_CODE = (
    "import socket, time\n"
    "s = socket.socket()\n"
    "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
    "s.bind(('127.0.0.1', %d))\n"
    "s.listen(16)\n"
    "time.sleep(90)\n"
)


def section_a():
    print("\n== A 故障仓库 ==")
    tmp = tempfile.mkdtemp(prefix="gx_fs_a_")
    try:
        store = FaultStore(tmp)
        check("A1 首次使用自动建 记录/、README.md、索引.json",
              os.path.isdir(os.path.join(tmp, "记录")) and os.path.isfile(os.path.join(tmp, "README.md"))
              and os.path.isfile(os.path.join(tmp, "索引.json")))
        rows = store.list()
        check("A2 写入 4 条历史案例（启动 3 + 素材签名过期 1）且均已解决",
              len(rows) == 4 and all(r["status"] == "resolved" for r in rows)
              and {r["signature"] for r in rows} == {"stale_guxu_instance", "bat_encoding_broken", "port_occupied_foreign",
                                                    "asset_expired_signature_img_zcool_cn"},
              [(r["id"], r["signature"], r["status"]) for r in rows])
        ids = {r["id"] for r in rows}
        rec = store.get("FR-20261226-194800-a003")
        check("A3 历史案例字段完整（时间/现象/日志/解决方法）",
              bool(rec) and rec["at"].startswith("2026-12-26T19:48") and "Directory listing" in rec["error_log"]
              and len(rec["resolution"]["steps"]) >= 4 and rec["resolution"]["result"] == "ok"
              and len(rec["symptom"]) > 30 and "145824" in rec["error_log"])
        check("A4 非法/穿越 id 取不到记录", store.get("../索引") is None and store.get("FR-x") is None
              and store.get("../../etc/passwd") is None)

        # 新增未解决 + 去重
        r1 = store.record(source="startup", category="port_occupied", signature="port_occupied_other",
                          title="端口 8877 被其他程序占用", symptom="其他程序占用 8877", error_log="first log line",
                          resolution={"type": "manual", "action": "manual_release_port", "steps": ["关闭占用程序"], "result": "pending"})
        r2 = store.record(source="startup", category="port_occupied", signature="port_occupied_other",
                          title="再次出现", symptom="又占了 8877", error_log="second log line")
        check("A5 同指纹未解决故障合并：同 id、occurrences=2、日志累积",
              r1["id"] == r2["id"] and r2["occurrences"] == 2 and "first log line" in r2["error_log"]
              and "second log line" in r2["error_log"] and r2["status"] == "unresolved",
              (r1["id"], r2.get("id"), r2.get("occurrences")))
        check("A6 新记录 id 规范且落盘文件存在",
              bool(FS.RECORD_ID_RE.match(r1["id"])) and os.path.isfile(os.path.join(tmp, "记录", r1["id"] + ".json")))
        up = store.update_resolution(r1["id"], {"action": "kill_pid_9999", "steps": ["结束进程 9999"], "notes": "人工处理", "result": "ok"})
        check("A7 登记解决方法后标记 resolved 并写 verified_at",
              up["status"] == "resolved" and up["resolution"]["result"] == "ok"
              and up["resolution"]["action"] == "kill_pid_9999" and bool(up["resolution"]["verified_at"])
              and up["attempts"] >= 1)
        r3 = store.record(source="startup", category="port_occupied", signature="port_occupied_other",
                          title="修复后再次复发", symptom="8877 又被占", error_log="third log")
        check("A8 已解决后同指纹再复发 → 新记录且 related 指向上次已解决记录",
              r3["id"] != r1["id"] and r1["id"] in r3["related"] and r3["occurrences"] == 1,
              (r3["id"], r3.get("related")))
        check("A9 list 支持 status/category 过滤与 limit",
              all(x["status"] == "unresolved" for x in store.list(status="unresolved"))
              and len(store.list(limit=2)) == 2 and len(store.list(category="bat_encoding")) == 1)

        # 日志截断
        big = "X" * 30000
        rb = store.record(source="manual", category="io_error", signature="io_truncate_test", title="超长日志",
                          symptom="超长日志测试", error_log=big)
        check("A10 超长错误日志被截断并保留结尾", len(rb["error_log"]) <= FS.MAX_LOG + 40
              and "已截断" in rb["error_log"] and rb["error_log"].rstrip().endswith("XXXX"))

        # 索引损坏/丢失自动重建
        with open(os.path.join(tmp, "索引.json"), "w", encoding="utf-8") as f:
            f.write("{broken json")
        s2 = FaultStore(tmp)
        rows2 = s2.list()
        check("A11 索引损坏自动从 记录/ 重建", s2.index_rebuilt and len(rows2) == len(store.list(limit=500))
              and len(rows2) >= 6, (s2.index_rebuilt, len(rows2)))
        check("A12 重建后索引文件为合法 JSON", isinstance(FS.read_json_file(os.path.join(tmp, "索引.json")), dict))
        os.remove(os.path.join(tmp, "索引.json"))
        s3 = FaultStore(tmp)
        check("A13 索引丢失同样自动重建", len(s3.list()) == len(rows2) and os.path.isfile(os.path.join(tmp, "索引.json")))
        with open(os.path.join(tmp, "记录", "bad-file.json"), "w", encoding="utf-8") as f:
            f.write("not json at all")
        rb2 = s3.rebuild_index()
        check("A14 重建跳过损坏记录文件并报告", rb2["total"] == len(rows2) and "bad-file.json" in rb2["bad_files"])
        os.remove(os.path.join(tmp, "记录", "bad-file.json"))
        s3.rebuild_index()

        # 相似检索
        m1 = store.search(text="8765 端口 被 python -m http.server 占用 浏览器显示 Directory listing for / 目录列表")
        check("A15 检索『http.server 目录列表』→ 命中历史案例 a003 且得分最高",
              bool(m1) and m1[0]["record"]["id"] == "FR-20261226-194800-a003" and m1[0]["score"] >= 0.55,
              [(m["record"]["id"], m["score"]) for m in m1[:3]])
        m2 = store.search(text="旧代码 旧进程 新接口 404 stale 重启", signature="stale_guxu_instance")
        check("A16 指纹匹配『旧归墟进程 404』→ 命中 a001", bool(m2) and m2[0]["record"]["id"] == "FR-20261226-165700-a001")
        m3 = store.search(text="cmd 报 '环境' is not recognized 乱码 编码 GBK")
        check("A17 检索中文乱码/BAT 编码 → 命中 a002",
              bool(m3) and any(m["record"]["id"] == "FR-20261226-170400-a002" for m in m3[:2]),
              [(m["record"]["id"], m["score"]) for m in m3[:3]])
        m4 = store.search(text="端口 8877 其他程序 占用 kill_pid_9999")
        check("A18 检索端口占用 → 命中自定义记录且含解决步骤",
              bool(m4) and any(x["record"]["id"] in (r1["id"], r3["id"]) for x in m4)
              and bool(m4[0]["record"]["resolution"]["steps"]))
        m5 = store.search(text="zzzqqq 完全无关的词 xyzzy plugh")
        check("A19 无关查询不返回结果", m5 == [])
        hit_before = store.get("FR-20261226-194800-a003")["hits"]
        check("A20 被检索命中的记录 hits 递增", hit_before >= 1)
        best = store.best_resolved(text="8765 被 http.server 占用 目录列表", signature="port_occupied_foreign")
        check("A21 best_resolved 返回已解决历史案例", bool(best) and best["record"]["status"] == "resolved")
        check("A22 错误指纹/非法参数不抛异常", store.best_resolved(text="", signature="nope") is None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def section_b():
    print("\n== B 运行期异常记录 ==")
    check("B1 normalize_path 归一化实体 id",
          FH.normalize_path("/api/v1/items/itm_20261226_abc123def/children") == "/api/v1/items/:id/children"
          and FH.normalize_path("/api/v1/items/12345") == "/api/v1/items/:id"
          and FH.normalize_path("/api/v1/faults/search") == "/api/v1/faults/search"
          and FH.normalize_path("/api/v1/items/0e1f2a3b4c5d") == "/api/v1/items/:id")
    tmp = tempfile.mkdtemp(prefix="gx_fs_b_")
    try:
        store = FaultStore(tmp)
        n0 = len(store.list(limit=500))
        tb = "Traceback (most recent call last):\n  File \"x.py\", line 1, in f\nRuntimeError: boom-b"
        a = FH.record_runtime_exception(store, "GET", "/api/v1/items/itm_111aaa222bbb", RuntimeError("boom-b"), tb)
        b = FH.record_runtime_exception(store, "GET", "/api/v1/items/itm_333ccc444ddd", RuntimeError("boom-b"), tb)
        check("B2 同路径模板+同异常类型 → 同一指纹合并，occurrences=2",
              a["id"] == b["id"] and b["occurrences"] == 2 and a["category"] == "runtime_exception"
              and a["signature"].startswith("runtime_runtimeerror_"), (a["id"], b["id"], b.get("occurrences")))
        check("B3 记录保留堆栈与证据、状态 unresolved、带处理步骤",
              "boom-b" in a["error_log"] and "Traceback" in a["error_log"]
              and a["evidence"]["norm_path"] == "/api/v1/items/:id" and a["status"] == "unresolved"
              and len(a["resolution"]["steps"]) >= 2 and a["source"] == "runtime")
        c = FH.record_runtime_exception(store, "GET", "/api/v1/items/itm_111aaa222bbb", ValueError("other"), "tb2")
        check("B4 同路径不同异常类型 → 新记录", c["id"] != a["id"] and c["signature"].startswith("runtime_valueerror_"))
        check("B5 运行期记录已写入索引并可按分类过滤",
              len(store.list(category="runtime_exception", limit=500)) == 2 and len(store.list(limit=500)) == n0 + 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def section_c():
    print("\n== C 启动自检与自愈 ==")
    tmp = tempfile.mkdtemp(prefix="gx_fs_c_")
    store = FaultStore(tmp)
    procs = []
    try:
        # C1 空闲端口
        p_free = free_port()
        n0 = len(store.list(limit=500))
        r0 = FH.heal_startup(p_free, store, check_deps=False)
        check("C1 空闲端口 → code 0 / free，不写故障记录",
              r0["code"] == 0 and r0["state"] == "free" and not r0["healed"]
              and len(store.list(limit=500)) == n0 and r0["record_id"] == "", r0)

        # C2 残留 http.server 占用 → 按历史案例 a003 自愈
        p_http = free_port()
        ph = spawn([sys.executable, "-m", "http.server", str(p_http), "--bind", "127.0.0.1"])
        procs.append(ph)
        up = wait_up(p_http)
        pr = FH.probe_port(p_http)
        check("C2a 假 http.server 占用：探测为 unresponsive 且 health 非归墟（404 或非 JSON）",
              up and pr["state"] == "unresponsive" and pr["health"]["ok"] is False
              and ("404" in pr["health"]["error"] or "JSON" in pr["health"]["error"]), pr)
        r1 = FH.heal_startup(p_http, store, check_deps=False)
        rec1 = store.get(r1["record_id"]) if r1["record_id"] else None
        check("C2b 自动自愈：code 11 / healed / 端口已释放 / 进程已结束",
              r1["code"] == 11 and r1["state"] == "healed" and r1["healed"] and wait_down(p_http, 2)
              and ph.poll() is not None, (r1.get("code"), r1.get("state"), ph.poll()))
        check("C2c 命中历史案例 a003（http.server 目录列表）",
              bool(r1["history"]) and r1["history"][0]["id"] == "FR-20261226-194800-a003"
              and r1["history"][0]["status"] == "resolved", r1.get("history"))
        check("C2d 生成已解决记录：auto / terminate_foreign_listener / ok，含 PID 与历史引用",
              bool(rec1) and rec1["status"] == "resolved" and rec1["category"] == "port_occupied"
              and rec1["signature"] == "port_occupied_foreign" and rec1["resolution"]["type"] == "auto"
              and rec1["resolution"]["action"] == "terminate_foreign_listener" and rec1["resolution"]["result"] == "ok"
              and isinstance(rec1["evidence"].get("pid"), int) and rec1["evidence"]["pid"] > 0
              and "http.server" in (rec1["evidence"].get("cmdline") or "")
              and rec1["source"] == "startup" and len(rec1["resolution"]["steps"]) >= 4, rec1 and rec1.get("resolution"))

        # C3 健康归墟已在运行 → 不重复启动、不杀、不写记录
        srv = ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler)
        p_ok = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            okp = FH.probe_port(p_ok)
            n_before = len(store.list(limit=500))
            r2 = FH.heal_startup(p_ok, store, check_deps=False)
            check("C3 健康归墟（ok+name=归墟）→ code 10 / guxu_running，零记录、不结束进程",
                  okp["state"] == "guxu_ok" and r2["code"] == 10 and r2["state"] == "guxu_running"
                  and not r2["healed"] and len(store.list(limit=500)) == n_before
                  and listening(p_ok) and srv is not None, (okp, r2.get("code")))
        finally:
            srv.shutdown()
            srv.server_close()

        # C4 其他程序占用（非白名单）→ 不杀、记录 unresolved、code 1
        p_for = free_port()
        pf = spawn([sys.executable, "-c", FOREIGN_CODE % p_for])
        procs.append(pf)
        upf = wait_up(p_for)
        kr = FH.classify_process(pf.pid)
        r3 = FH.heal_startup(p_for, store, check_deps=False)
        rec3 = store.get(r3["record_id"]) if r3["record_id"] else None
        check("C4a 非白名单进程被识别为 other", upf and kr["kind"] == "other", kr)
        check("C4b 其他程序占用 → code 1 / blocked，不结束进程、端口仍被占",
              r3["code"] == 1 and r3["state"] == "blocked" and not r3["healed"] and pf.poll() is None
              and listening(p_for), (r3.get("code"), r3.get("state"), pf.poll()))
        check("C4c 写入 unresolved 记录：manual / pending，建议含结束程序与 --port 9000",
              bool(rec3) and rec3["status"] == "unresolved" and rec3["category"] == "port_occupied"
              and rec3["signature"] == "port_occupied_other" and rec3["resolution"]["type"] == "manual"
              and rec3["resolution"]["result"] == "pending"
              and any("9000" in s for s in rec3["resolution"]["steps"])
              and isinstance(rec3["evidence"].get("pid"), int) and rec3["evidence"]["pid"] > 0
              and "other" in json.dumps(rec3["evidence"]["processes"]),
              rec3 and rec3.get("resolution"))
        kill_proc(pf)
        wait_down(p_for)

        # C5 残留 http.server 但 --no-kill → 只记录不杀
        p_nk = free_port()
        pn = spawn([sys.executable, "-m", "http.server", str(p_nk), "--bind", "127.0.0.1"])
        procs.append(pn)
        wait_up(p_nk)
        r4 = FH.heal_startup(p_nk, store, allow_kill=False, check_deps=False)
        rec4 = store.get(r4["record_id"]) if r4["record_id"] else None
        check("C5 --no-kill：不结束进程，记录 unresolved 且沿用 port_occupied_foreign 指纹",
              r4["code"] == 1 and pn.poll() is None and listening(p_nk)
              and bool(rec4) and rec4["status"] == "unresolved" and rec4["signature"] == "port_occupied_foreign"
              and "--no-kill" in rec4["symptom"], (r4.get("code"), rec4 and rec4.get("signature")))
        kill_proc(pn)
        wait_down(p_nk)

        # C6 旧归墟进程（命令行 app/server/main.py，端口无健康响应）→ 按历史案例 a001 自愈
        stale_dir = os.path.join(tmp, "stale_root")
        os.makedirs(os.path.join(stale_dir, "app", "server"), exist_ok=True)
        stale_main = os.path.join(stale_dir, "app", "server", "main.py")
        with open(stale_main, "w", encoding="utf-8") as f:
            f.write(STALE_MAIN)
        p_stale = free_port()
        ps = spawn([sys.executable, stale_main, str(p_stale)], cwd=stale_dir)
        procs.append(ps)
        ups = wait_up(p_stale)
        ks = FH.classify_process(ps.pid)
        r5 = FH.heal_startup(p_stale, store, check_deps=False)
        rec5 = store.get(r5["record_id"]) if r5["record_id"] else None
        check("C6a 旧归墟 main.py 被识别为 guxu 白名单", ups and ks["kind"] == "guxu", ks)
        check("C6b 旧归墟进程自愈：code 11、进程结束、端口释放",
              r5["code"] == 11 and r5["healed"] and wait_down(p_stale, 2) and ps.poll() is not None,
              (r5.get("code"), ps.poll()))
        check("C6c 记录 stale_service / terminate_stale_guxu_and_restart，命中历史 a001",
              bool(rec5) and rec5["status"] == "resolved" and rec5["category"] == "stale_service"
              and rec5["signature"] == "stale_guxu_instance"
              and rec5["resolution"]["action"] == "terminate_stale_guxu_and_restart"
              and rec5["resolution"]["result"] == "ok"
              and any(h["id"] == "FR-20261226-165700-a001" for h in r5["history"]),
              (rec5 and rec5.get("signature"), r5.get("history")))
        check("C6d 记录含进程命令行、PID 与历史命中",
              bool(rec5) and isinstance(rec5["evidence"].get("pid"), int) and rec5["evidence"]["pid"] > 0
              and "main.py" in (rec5["evidence"].get("cmdline") or "").lower()
              and "FR-20261226-165700-a001" in rec5["evidence"].get("history_matches", []),
              rec5 and rec5.get("evidence"))

        # C7 依赖缺失登记（不真的 pip install）
        old_mods = FH.DEP_MODULES
        try:
            FH.DEP_MODULES = ("no_such_module_gx_test_xyz",)
            miss = FH.missing_dependencies()
            dep = FH.ensure_dependencies(store, auto_install=False)
            recd = store.get(dep["record_id"]) if dep["record_id"] else None
            check("C7a missing_dependencies 检出缺失模块",
                  miss == ["no_such_module_gx_test_xyz"] and dep["ok"] is False and dep["installed"] is False)
            check("C7b 依赖缺失登记 unresolved：dependency_missing / pip_install_requirements",
                  bool(recd) and recd["category"] == "dependency_missing" and recd["signature"] == "dependency_missing"
                  and recd["status"] == "unresolved" and recd["resolution"]["action"] == "pip_install_requirements"
                  and "no_such_module_gx_test_xyz" in recd["symptom"], recd and recd.get("resolution"))
            dep2 = FH.ensure_dependencies(store, auto_install=False)
            check("C7c 同指纹依赖故障再次发生合并 occurrences", dep2["record_id"] == dep["record_id"]
                  and store.get(dep["record_id"])["occurrences"] == 2)
        finally:
            FH.DEP_MODULES = old_mods
        check("C8 依赖齐全时 ensure_dependencies 直接通过",
              FH.missing_dependencies() == [] and FH.ensure_dependencies(store)["ok"] is True)
    finally:
        for p in procs:
            kill_proc(p)
        shutil.rmtree(tmp, ignore_errors=True)


def section_d():
    print("\n== D HTTP 接口与 500 自动记录 ==")
    tmp_data = tempfile.mkdtemp(prefix="gx_fd_data_")
    tmp_fault = tempfile.mkdtemp(prefix="gx_fd_fault_")
    old_env = os.environ.get("GX_FAULT_DIR")
    os.environ["GX_FAULT_DIR"] = tmp_fault
    core = None
    try:
        core = Core(tmp_data)
        app = app_mod.create_app(core, RuntimeConfig())
        check("D1 create_app 挂载故障仓库（指向 GX_FAULT_DIR 且有 4 条历史，测试隔离目录下允许写运行期记录）",
              app.state.fault_store.base_dir == os.path.abspath(tmp_fault)
              and len(app.state.fault_store.list()) == 4
              and app.state.fault_record_runtime is True)
        old_env_d1 = os.environ.pop("GX_FAULT_DIR", None)
        try:
            check("D1b 普通测试进程（未设 GX_FAULT_DIR）不把模拟异常写进真实 故障记录/",
                  app_mod._fault_runtime_recording_enabled() is False)
        finally:
            if old_env_d1 is not None:
                os.environ["GX_FAULT_DIR"] = old_env_d1
        cl = TestClient(app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
        r = cl.get("/api/v1/faults")
        j = r.json()
        check("D2 GET /api/v1/faults → 200 列表 + stats", r.status_code == 200 and j["ok"] is True
              and len(j["records"]) == 4 and j["stats"]["total"] == 4 and j["stats"]["resolved"] == 4
              and j["dir"] == os.path.abspath(tmp_fault))
        check("D3 GET /api/v1/faults?status=unresolved → 空", cl.get("/api/v1/faults?status=unresolved").json()["records"] == [])
        r = cl.post("/api/v1/faults", json={"title": "磁盘空间不足", "symptom": "保存附件时报 no space left on device",
                                            "category": "io_error", "error_log": "OSError: [Errno 28] No space left on device",
                                            "tags": ["磁盘"]})
        rec = r.json()["record"]
        check("D4 POST /api/v1/faults 人工登记 → 落盘 file + 默认 unresolved",
              r.status_code == 200 and bool(FS.RECORD_ID_RE.match(rec["id"])) and rec["status"] == "unresolved"
              and rec["source"] == "manual" and os.path.isfile(os.path.join(tmp_fault, "记录", rec["id"] + ".json")))
        check("D5 GET /api/v1/faults/{id} 详情一致", cl.get("/api/v1/faults/" + rec["id"]).json()["record"]["title"] == "磁盘空间不足")
        check("D6 非法/不存在 id → 404 not_found",
              cl.get("/api/v1/faults/FR-00000000-000000-0000").status_code == 404
              and cl.get("/api/v1/faults/FR-00000000-000000-0000").json()["error"]["code"] == "not_found"
              and cl.get("/api/v1/faults/..%2F..%2Fetc").status_code == 404)
        check("D7 空 body 登记 → 400 bad_request",
              cl.post("/api/v1/faults", json={}).status_code == 400)
        r = cl.post("/api/v1/faults/search", json={"text": "no space left on device 磁盘空间不足"})
        ms = r.json()["matches"]
        check("D8 POST /api/v1/faults/search 命中刚登记记录且带 resolution",
              r.status_code == 200 and bool(ms) and ms[0]["id"] == rec["id"] and ms[0]["title"] == "磁盘空间不足"
              and "resolution" in ms[0] and ms[0]["score"] > 0.2, ms[:2])
        r = cl.post("/api/v1/faults/search", json={"text": "8765 端口 http.server Directory listing 目录列表"})
        check("D9 检索历史端口故障 → 命中 a003", r.json()["matches"][0]["id"] == "FR-20261226-194800-a003")
        r = cl.post("/api/v1/faults/" + rec["id"] + "/resolve",
                    json={"action": "clean_temp_dir", "steps": ["清理 临时/ 目录", "释放 2GB 空间"], "notes": "人工清理", "result": "ok"})
        rr = r.json()["record"]
        check("D10 POST /{id}/resolve 登记解决方法 → resolved + verified_at + 日志记录",
              r.status_code == 200 and rr["status"] == "resolved" and rr["resolution"]["action"] == "clean_temp_dir"
              and rr["resolution"]["result"] == "ok" and bool(rr["resolution"]["verified_at"])
              and any(x.get("action") == "fault_resolved" for x in core.logs(20)), rr.get("resolution"))
        check("D11 resolve 不存在记录 → 404",
              cl.post("/api/v1/faults/FR-00000000-000000-0000/resolve", json={"result": "ok"}).status_code == 404)
        p_free = free_port()
        r = cl.get("/api/v1/faults/doctor?port=%d" % p_free)
        j = r.json()
        check("D12 GET /api/v1/faults/doctor 只读诊断（空闲端口 free）",
              r.status_code == 200 and j["ok"] is True and j["probe"]["state"] == "free"
              and j["store"]["total"] >= 4 and j["fault_dir"] == os.path.abspath(tmp_fault))

        # 真实 500：插入会抛异常的路由，验证 app._unhandled 写故障记录并去重
        def _boom():
            raise RuntimeError("fault-probe-boom-42")
        app.router.routes.insert(len(app.router.routes) - 2, APIRoute("/api/v1/_fault_probe_boom", _boom, methods=["GET"]))
        r = cl.get("/api/v1/_fault_probe_boom")
        check("D13 未捕获异常仍返回 500 internal_error 标准格式",
              r.status_code == 500 and r.json()["error"]["code"] == "internal_error", r.status_code)
        cl.get("/api/v1/_fault_probe_boom")
        rts = [x for x in app.state.fault_store.list(category="runtime_exception", limit=50)]
        full = app.state.fault_store.get(rts[0]["id"]) if rts else None
        check("D14 500 自动写入故障记录：runtime_exception，同类两次合并 occurrences=2",
              len(rts) == 1 and bool(full) and full["occurrences"] == 2 and full["status"] == "unresolved"
              and full["title"].startswith("服务内部错误：RuntimeError") and "RuntimeError" in full["error_log"]
              and "fault-probe-boom-42" in full["error_log"]
              and full["evidence"].get("norm_path") == "/api/v1/_fault_probe_boom", (rts, full and full.get("occurrences")))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        if old_env is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_env
        shutil.rmtree(tmp_data, ignore_errors=True)
        shutil.rmtree(tmp_fault, ignore_errors=True)


def section_e():
    print("\n== E 命令行与启动 BAT ==")
    tmp = tempfile.mkdtemp(prefix="gx_fe_")
    procs = []
    try:
        env = dict(os.environ, GX_FAULT_DIR=tmp, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        p_free = free_port()
        r = subprocess.run([sys.executable, HEAL_FILE, "preflight", "--port", str(p_free), "--json"],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=40)
        j = json.loads(r.stdout.strip().splitlines()[-1])
        check("E1 CLI preflight 空闲端口 → 退出码 0 + 可解析 JSON + 建好 4 条历史",
              r.returncode == 0 and j["code"] == 0 and j["state"] == "free"
              and len(os.listdir(os.path.join(tmp, "记录"))) == 4, (r.returncode, r.stdout[:200], r.stderr[:200]))
        p_http = free_port()
        p = spawn([sys.executable, "-m", "http.server", str(p_http), "--bind", "127.0.0.1"])
        procs.append(p)
        wait_up(p_http)
        r = subprocess.run([sys.executable, HEAL_FILE, "preflight", "--port", str(p_http), "--json"],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        j = json.loads(r.stdout.strip().splitlines()[-1])
        check("E2 CLI preflight 残留 http.server → 退出码 11 自愈成功、端口释放、记录已写",
              r.returncode == 11 and j["code"] == 11 and j["healed"] is True and wait_down(p_http, 2)
              and p.poll() is not None and len(os.listdir(os.path.join(tmp, "记录"))) == 5,
              (r.returncode, r.stdout[:240], r.stderr[:200]))
        r = subprocess.run([sys.executable, HEAL_FILE, "list", "--json"], capture_output=True, text=True,
                           encoding="utf-8", env=env, timeout=30)
        jl = json.loads(r.stdout.strip().splitlines()[-1])
        check("E3 CLI list --json 列出 5 条记录", r.returncode == 0 and len(jl["records"]) == 5)
        r = subprocess.run([sys.executable, HEAL_FILE, "search", "8765", "Directory", "listing", "--json"],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
        js = json.loads(r.stdout.strip().splitlines()[-1])
        check("E4 CLI search 命中 a003", r.returncode == 0 and bool(js["matches"])
              and js["matches"][0]["id"] == "FR-20261226-194800-a003", js.get("matches", [])[:1])
    finally:
        for p in procs:
            kill_proc(p)
        shutil.rmtree(tmp, ignore_errors=True)

    if not os.path.isfile(BAT_FILE):
        check("E5 启动归墟.bat 存在", False, BAT_FILE)
        return
    raw = open(BAT_FILE, "rb").read()
    try:
        txt = raw.decode("gbk")
        dec_ok = True
    except UnicodeDecodeError:
        txt, dec_ok = "", False
    check("E5 启动归墟.bat 为 GBK 可解码且无替换字符", dec_ok and "\ufffd" not in txt)
    check("E6 启动归墟.bat 已接入 fault_heal 预检与退出码分支",
          "app\\server\\fault_heal.py preflight --port 8765" in txt and "HEALRC" in txt
          and ":already_running" in txt and ":preflight_blocked" in txt and "skip_preflight" in txt
          and "--port 9000" in txt)
    check("E7 启动归墟.bat 行尾为 CRLF 且无 BOM",
          raw[:3] != b"\xef\xbb\xbf" and b"\r\n" in raw and raw.replace(b"\r\n", b"").count(b"\n") == 0)
    check("E8 启动归墟.bat 保留依赖检查与自动安装", "-r app\\requirements.txt" in txt and "启动归墟服务" in txt)


def main():
    section_a()
    section_b()
    section_c()
    section_d()
    section_e()
    print("\n===== 故障记录与自愈测试：PASS %d / FAIL %d =====" % (len(PASS), len(FAIL)))
    if FAIL:
        for f in FAIL:
            print("  FAIL:", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
