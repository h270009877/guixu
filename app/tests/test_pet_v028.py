# -*- coding: utf-8 -*-
"""归墟 v0.28「卷灵桌面管家联动桥」自动化测试。

运行：app/.venv/Scripts/python.exe app/tests/test_pet_v028.py

覆盖：
  A 静态契约：services/pet.py、routers/pet.py、app.py 挂接、Electron 桌面端文件
  B 忙碌分类 classify_busy：只读/自身/各类写请求
  C 日志翻译 map_log_entry：各类 action 与边界（未检索到、引用条数、cron 失败/备份过滤、mind_scan 待定夺）
  D PetBridge：首次不重放旧日志、增量只翻一次、半行缓冲、计数刷新、快照 since 语义、busy 生命周期
  E HTTP：/api/v1/pet/ping、/api/v1/pet/state 首连与增量、写请求不残留 busy、真实操作产生事件、shutdown 收线程
"""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
PET_APP = os.path.normpath(os.path.join(HERE, "..", "..", "卷灵桌面管家"))
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from seed import seed_if_empty              # noqa: E402
from services.pet import (PetBridge, classify_busy, map_log_entry,  # noqa: E402
                          MAX_EVENTS)

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def ev(action, summary="", detail=None):
    return {"seq": 1, "at": "2026-12-28T10:00:00", "action": action, "summary": summary, "detail": detail or {}}


def main():
    # ---------- A 静态契约 ----------
    check("A1 services/pet.py 导出关键符号",
          all(k in open(os.path.join(SERVER, "services", "pet.py"), encoding="utf-8").read()
              for k in ("class PetBridge", "def classify_busy", "def map_log_entry", "def snapshot", "def install")), None)
    rp = open(os.path.join(SERVER, "routers", "pet.py"), encoding="utf-8").read()
    check("A2 routers/pet.py 定义 /ping 与 /state",
          'prefix="/api/v1/pet"' in rp and '@router.get("/ping")' in rp and '@router.get("/state")' in rp, None)
    ap = open(os.path.join(SERVER, "app.py"), encoding="utf-8").read()
    check("A3 app.py 挂接联动桥与路由",
          "PetBridge(core, app)" in ap and "app.state.pet.install(app)" in ap and "pet_router.router" in ap, None)
    rj = os.path.join(PET_APP, "renderer", "pet.js")
    check("A4 桌面端文件存在（main.js / preload.js / renderer/index.html / renderer/pet.js）",
          all(os.path.isfile(os.path.join(PET_APP, x)) for x in
              ("main.js", "preload.js", os.path.join("renderer", "index.html"), os.path.join("renderer", "pet.js"))), None)
    if os.path.isfile(rj):
        js = open(rj, encoding="utf-8").read()
        mj = open(os.path.join(PET_APP, "main.js"), encoding="utf-8").read()
        check("A5 桌面端含轮询 / 抠像 / 状态表",
              "/api/v1/pet/state" in mj and "hello=1" in mj and "setIgnoreMouseEvents" in mj
              and all(k in js for k in ("getImageData", "IDL-1", "GRT-1", "THK-1", "WRK-1", "WRK-2", "ALR-1", "DON-1", "ERR-1")), None)

    # ---------- B 忙碌分类 ----------
    cases = [
        ("GET", "/api/v1/items", None),
        ("HEAD", "/api/v1/items", None),
        ("OPTIONS", "/api/v1/items", None),
        ("POST", "/api/v1/pet/state", None),
        ("GET", "/api/v1/pet/state", None),
        ("POST", "/api/v1/health/check", None),
        ("POST", "/health", None),
        ("POST", "/api/v1/ask", ("think", "托腮想答案中…")),
        ("POST", "/api/v1/ask/stream", ("think", "托腮想答案中…")),
        ("POST", "/api/v1/reader/upload", ("read", "研读书稿中…")),
        ("POST", "/api/v1/mind/scan", ("read", "翻书检索中…")),
        ("POST", "/api/v1/mind/decision/1", ("work", "整理知识中…")),
        ("POST", "/api/v1/capture/url", ("read", "翻书查阅中…")),
        ("POST", "/api/v1/ocr/parse", ("read", "翻书查阅中…")),
        ("POST", "/api/v1/search/web", ("read", "翻书查阅中…")),
        ("POST", "/api/v1/items", ("work", "写入知识库中…")),
        ("PATCH", "/api/v1/items/kb_1", ("work", "写入知识库中…")),
        ("POST", "/api/v1/backup/run", ("work", "写入知识库中…")),
        ("POST", "/api/v1/summary/gen", ("think", "托腮推算中…")),
        ("POST", "/api/v1/ai/chat", ("think", "托腮推算中…")),
        ("POST", "/api/v1/tasks", ("work", "打理事务中…")),
        ("POST", "/api/v1/whatever", ("work", "处理事务中…")),
    ]
    bad = [(m, p, classify_busy(m, p), want) for m, p, want in cases if classify_busy(m, p) != want]
    check("B1 classify_busy 全部分支（%d 条）" % len(cases), not bad, bad)

    # ---------- C 日志翻译 ----------
    c0 = {"pending_candidates": 0, "orphan_atoms": 0, "unresolved_faults": 0}
    e1 = map_log_entry(ev("ask_query", "问归墟「白底图」：引用 3 条知识作答"), c0)
    check("C1 ask_query 带引用条数 → done",
          len(e1) == 1 and e1[0]["type"] == "done" and e1[0]["state"] == "done" and "3 条" in e1[0]["say"], e1)
    e2 = map_log_entry(ev("ask_query", "问归墟「不存在的词」：未检索到相关内容"), c0)
    check("C2 ask_query 未检索到 → info",
          len(e2) == 1 and e2[0]["type"] == "info" and e2[0]["state"] is None and "没翻到" in e2[0]["say"], e2)
    e3 = map_log_entry(ev("ask_query", "问归墟「白底图」：已作答"), c0)
    check("C3 ask_query 无引用条数 → 不乱引原文",
          len(e3) == 1 and "没敢乱引" in e3[0]["say"], e3)
    e4 = map_log_entry(ev("ask_append", "答案已追加到「白底图精修 SOP」"), c0)
    check("C4 ask_append 摘要带书名号",
          len(e4) == 1 and "白底图精修 SOP" in e4[0]["say"], e4)
    e5 = map_log_entry(ev("mind_scan", "扫描 12 个条目，新增 4 条候选"), {"pending_candidates": 4})
    check("C5 mind_scan 有待定夺 → alert",
          len(e5) == 1 and e5[0]["type"] == "alert" and e5[0]["state"] == "alert" and "4 条" in e5[0]["say"], e5)
    e6 = map_log_entry(ev("mind_scan", "扫描完成"), c0)
    check("C6 mind_scan 无待定夺 → done",
          len(e6) == 1 and e6[0]["type"] == "done" and e6[0]["state"] == "done", e6)
    for act, typ, st in [("mind_decision", "done", "done"), ("mind_batch_accept", "done", "doneParty"),
                         ("mind_batch_dismiss", "done", "done"), ("mind_batch_delete", "done", "done"),
                         ("mind_steward", "done", "done"), ("item_create", "done", "done"),
                         ("item_edit", "info", None), ("item_delete", "info", None),
                         ("import_commit", "done", "done"), ("plugin_capture", "done", "done"),
                         ("note_capture_done", "done", "done"), ("reader_upload", "info", None),
                         ("reader_draft", "done", "done"), ("reader_confirm", "done", "done"),
                         ("summary_generate", "done", "done"), ("summary_confirm", "done", "done"),
                         ("summary_remove", "info", None), ("ai_response", "done", "done"),
                         ("backup_run", "done", "done"), ("fault_resolved", "done", "done"),
                         ("skill_trial", "done", "done")]:
        r = map_log_entry(ev(act, "「某条目」"), c0)
        check("C7 %s → %s/%s" % (act, typ, st),
              len(r) == 1 and r[0]["type"] == typ and r[0]["state"] == st, r)
    for act in ("reader_failed", "sniff_failed", "asset_fault", "egress_blocked"):
        r = map_log_entry(ev(act, "x"), c0)
        check("C8 %s → error" % act, len(r) == 1 and r[0]["type"] == "error" and r[0]["state"] == "error", r)
    r = map_log_entry(ev("cron_run", "定时任务「每日备份」", {"job_id": "backup_daily", "status": "ok"}), c0)
    check("C9 cron_run 备份任务成功 → 不打扰", r == [], r)
    r = map_log_entry(ev("cron_run", "定时任务「每日体检」", {"job_id": "job_checkup", "status": "ok"}), c0)
    check("C10 cron_run 普通任务成功 → done",
          len(r) == 1 and r[0]["type"] == "done" and "跑完了" in r[0]["say"] and "每日体检" in r[0]["say"], r)
    r = map_log_entry(ev("cron_run", "定时任务「每日体检」", {"job_id": "job_checkup", "status": "failed"}), c0)
    check("C11 cron_run 失败 → error（备份也提示）",
          len(r) == 1 and r[0]["type"] == "error", r)
    r = map_log_entry(ev("cron_run", "定时任务「每日备份」", {"job_id": "backup_daily", "status": "failed"}), c0)
    check("C12 cron_run 备份失败 → error（不因 backup 过滤）", len(r) == 1 and r[0]["type"] == "error", r)
    r = map_log_entry(ev("library_switch", "切换知识库到「敏感库」"), c0)
    check("C13 library_switch → info", len(r) == 1 and r[0]["type"] == "info" and "敏感库" in r[0]["say"], r)
    r = map_log_entry(ev("unknown_action_xyz", "x"), c0)
    check("C14 未知 action → 无事件", r == [], r)
    r = map_log_entry({"action": "ask_query", "summary": "引用 1 条"}, None)
    check("C15 counts 为 None 不崩", len(r) == 1 and "1 条" in r[0]["say"], r)

    # ---------- D PetBridge ----------
    data = tempfile.mkdtemp(prefix="gx_pet_")
    logdir = os.path.join(data, "日志")
    os.makedirs(logdir, exist_ok=True)
    logfile = os.path.join(logdir, "软件日志.jsonl")
    # 预置旧日志：启动后不得重放
    with open(logfile, "w", encoding="utf-8") as f:
        f.write(json.dumps(ev("item_create", "旧条目「老数据」", {}), ensure_ascii=False) + "\n")
    core = Core(data)
    seed_if_empty(core)
    bridge = PetBridge(core, None)   # 不 install，避免线程

    s0 = bridge.snapshot(0)
    check("D1 快照基础字段", s0.get("ok") is True and s0.get("name") == "卷灵" and isinstance(s0.get("seq"), int)
          and "server" in s0 and "alerts" in s0 and "busy" in s0, s0)
    check("D2 启动不重放旧日志（seq=0，事件空）", s0["seq"] == 0 and s0["events"] == [], s0)
    check("D3 首次扫描旧文件不产生事件", bridge.scan_log_once() == 0 and bridge.snapshot(0)["seq"] == 0, None)

    def append(entry):
        with open(logfile, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    append(ev("ask_query", "问归墟「白底图」：引用 2 条知识", {}))
    n1 = bridge.scan_log_once()
    check("D4 追加一行只翻一次 → 1 条事件", n1 == 1 and bridge.snapshot(0)["seq"] == 1, (n1, bridge.snapshot(0)))
    check("D5 重复扫描不重复产生", bridge.scan_log_once() == 0 and bridge.snapshot(0)["seq"] == 1, None)
    e = None
    # since / hello 语义
    check("D6 hello=1 首连不返回事件（只对齐游标）",
          bridge.snapshot(0, hello=True)["events"] == [] and bridge.snapshot(0, hello=True)["seq"] == 1, None)
    check("D6b 不带 hello、since=0 → 返回缓冲事件（供游标从 0 起步的客户端）",
          len(bridge.snapshot(0)["events"]) == 1 and bridge.snapshot(0)["events"][0]["seq"] == 1, bridge.snapshot(0)["events"])
    check("D6c since=当前 seq → 无新事件", bridge.snapshot(1)["events"] == [], None)
    raw = bridge.snapshot(1)
    check("D8 since 大于服务端 seq（重启场景）→ 空事件", bridge.snapshot(99)["events"] == [], raw)
    # 手工取事件验证字段
    with bridge._lock:
        evs = [dict(x) for x in bridge._events]
    check("D9 事件字段完整（seq/ts/at/type/state/title/say/action/log_summary/log_seq）",
          len(evs) == 1 and all(k in evs[0] for k in ("seq", "ts", "at", "type", "state", "title", "say", "action", "log_summary", "log_seq"))
          and evs[0]["action"] == "ask_query" and evs[0]["type"] == "done", evs)
    evs[0]["say"] = "被客户端篡改"
    with bridge._lock:
        check("D10 快照事件是拷贝，不污染内部缓冲", bridge._events[0]["say"] != "被客户端篡改", None)

    # 半行缓冲：先写半条，再补全
    line = json.dumps(ev("item_create", "新条目「顺德家电出海」", {}), ensure_ascii=False) + "\n"
    half = len(line) // 2
    with open(logfile, "a", encoding="utf-8") as f:
        f.write(line[:half])
    n2 = bridge.scan_log_once()
    with open(logfile, "a", encoding="utf-8") as f:
        f.write(line[half:])
    n3 = bridge.scan_log_once()
    check("D11 半行先缓冲不解析、补全后恰好 1 条", n2 == 0 and n3 == 1 and bridge.snapshot(0)["seq"] == 2, (n2, n3))
    inc = bridge.snapshot(1)["events"]
    check("D7 增量取回：since 小于当前 seq → 只返回之后的事件",
          len(inc) == 1 and inc[0]["seq"] == 2 and inc[0]["action"] == "item_create" and "顺德家电出海" in inc[0]["say"], inc)
    check("D12 日志截断/轮转（size < offset）不崩且不重复旧事件",
          (lambda: (open(logfile, "w", encoding="utf-8").close(), bridge.scan_log_once(), bridge.snapshot(0)["seq"])[-1] == 2)(), None)
    # 多事件 action（mind_scan 刷新计数）与坏行容忍
    with open(logfile, "a", encoding="utf-8") as f:
        f.write("not-json-line\n")
    check("D13 坏行被跳过", bridge.scan_log_once() == 0, None)
    append(ev("mind_scan", "扫描 5 条，新增 2 条候选", {}))
    _orig_counts = bridge._collect_counts
    bridge._collect_counts = lambda: _orig_counts() and (bridge._counts.update({"pending_candidates": 2}) or bridge._counts)
    n4 = bridge.scan_log_once()
    bridge._collect_counts = _orig_counts
    check("D14 mind_scan 后有待定夺 → alert 事件", n4 == 1 and bridge._events[-1]["type"] == "alert" and bridge._events[-1]["state"] == "alert", bridge._events[-1])

    # busy 生命周期
    check("D15 空闲无 busy", bridge.snapshot(0)["busy"] is None, None)
    t1 = bridge.begin("think", "托腮想答案中…", "/api/v1/ask")
    b = bridge.snapshot(0)["busy"]
    check("D16 begin 后 busy 可见", b and b["kind"] == "think" and b["label"] == "托腮想答案中…"
          and b["path"] == "/api/v1/ask" and isinstance(b.get("busy_ms"), int), b)
    t2 = bridge.begin("work", "写入知识库中…", "/api/v1/items")
    b2 = bridge.snapshot(0)["busy"]
    check("D17 并发取最新一个 busy", b2 and b2["kind"] == "work", b2)
    bridge.end(t1, 200)
    check("D18 结束一个仍显示另一个", (bridge.snapshot(0)["busy"] or {}).get("kind") == "work", bridge.snapshot(0)["busy"])
    bridge.end(t2, 200)
    check("D19 全部结束 busy=None 且无错误事件", bridge.snapshot(0)["busy"] is None and all(x["type"] != "error" for x in bridge._events), None)
    seq_before = bridge.snapshot(0)["seq"]
    t3 = bridge.begin("work", "写入知识库中…", "/api/v1/items")
    bridge.end(t3, 502)
    check("D20 5xx 结束 → error 事件", bridge.snapshot(0)["seq"] == seq_before + 1 and bridge._events[-1]["type"] == "error"
          and bridge._events[-1]["state"] == "error", bridge._events[-1])
    bridge.end(99999, 200)   # 不存在的 token 不崩
    check("D21 未知 token 结束不崩", True, None)

    # 环形缓冲上限
    for i in range(MAX_EVENTS + 15):
        bridge._push({"type": "info", "state": None, "title": "t", "say": str(i), "at": "", "ts": 0})
    check("D22 事件环形缓冲上限 200 且 seq 连续", len(bridge._events) == MAX_EVENTS and bridge.snapshot(0)["seq"] == bridge._events[-1]["seq"], len(bridge._events))

    # ---------- E HTTP ----------
    app = create_app(core, RuntimeConfig())
    client = TestClient(app, base_url="http://127.0.0.1")
    with client:
        r = client.get("/api/v1/pet/ping")
        check("E1 GET /api/v1/pet/ping 200", r.status_code == 200 and r.json().get("ok") is True and r.json().get("name") == "卷灵", r.text[:200])
        r = client.get("/api/v1/pet/state?hello=1")
        j = r.json()
        check("E2 GET /api/v1/pet/state?hello=1 200 且首连无事件", r.status_code == 200 and j.get("ok") is True
              and j.get("events") == [] and isinstance(j.get("seq"), int), r.text[:300])
        check("E3 快照含 server.version / library / alerts 四项",
              ("version" in (j.get("server") or {})) and ("library" in (j.get("server") or {}))
              and all(k in (j.get("alerts") or {}) for k in ("pending_candidates", "orphan_atoms", "unresolved_faults", "updated_at")), j)
        check("E4 托管在 app.state.pet 且线程在跑", getattr(app.state, "pet", None) is not None and app.state.pet._watcher is not None
              and app.state.pet._watcher.is_alive(), None)
        seq = j["seq"]
        # 真实写请求：建条目 → 日志出现 item_create → 轮询拿到事件
        libs = client.get("/api/v1/libraries").json()["libraries"]
        lib_id = next(l for l in libs if l["mode"] == "standard")["library_id"]
        r = client.post("/api/v1/items", json={"library_id": lib_id, "title": "卷灵联动测试条目",
                                               "body": "# 卷灵联动测试条目\n\n- 轮询增量事件\n", "category": "视觉规范", "topic": "联动"})
        check("E5 建条目成功（写请求穿过联动中间件）", r.status_code in (200, 201), r.text[:200])
        check("E6 请求结束后不残留 busy", (client.get("/api/v1/pet/state?since=0").json().get("busy")) is None, None)
        got = []
        jj = {}
        for _ in range(35):
            jj = client.get("/api/v1/pet/state?since=%d" % seq).json()
            got = jj.get("events") or []
            if got:
                break
            seq = jj.get("seq", seq)
            time.sleep(0.15)
        check("E7 写条目后轮询到 item_create 事件（游标从 hello 的 seq 起步）",
              any(x.get("action") == "item_create" and x.get("type") == "done" for x in got), got)
        seq = jj.get("seq", seq)
        r = client.post("/api/v1/ask/query", json={"library_id": lib_id, "question": ""})
        # 空问题应 400（或校验失败），但无论状态码，中间件都应结束 busy
        check("E8 失败的 ask 请求后 busy 归零", (client.get("/api/v1/pet/state?since=0").json().get("busy")) is None, r.status_code)
        if got:
            jj2 = client.get("/api/v1/pet/state?since=%d" % seq).json()
            check("E9 用上次游标再轮询不重复旧事件", jj2.get("events") == [], jj2)
            check("E10 since 超过服务端 seq（服务重启场景）→ 空事件不报错",
                  client.get("/api/v1/pet/state?since=%d" % (seq + 99999)).status_code == 200
                  and client.get("/api/v1/pet/state?since=%d" % (seq + 99999)).json().get("events") == [], None)
        rs1 = client.get("/api/v1/pet/state?since=-1")
        rs2 = client.get("/api/v1/pet/state?since=abc")
        check("E11 非法 since 负数被拒（400/422）", rs1.status_code in (400, 422), rs1.text[:120])
        check("E12 非法 since 字符串被拒（400/422）", rs2.status_code in (400, 422), rs2.text[:120])
    br = app.state.pet
    deadline = time.time() + 2.0
    while br._watcher is not None and br._watcher.is_alive() and time.time() < deadline:
        time.sleep(0.05)
    check("E13 应用关闭后巡检线程退出", br._watcher is None or not br._watcher.is_alive(), None)

    shutil.rmtree(data, ignore_errors=True)

    print("\n==== v0.28 pet 联动桥：%d 通过 / %d 失败 ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)


if __name__ == "__main__":
    main()
