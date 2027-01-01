# -*- coding: utf-8 -*-
"""归墟 阅读室 · 卡死修复与强行停止 / 删除 / 编辑 回归测试（2026-12-29）。

背景：服务在扫描版 OCR 中途安全退出（04:03:23 desktop_exit），缓存库里的书停在
`status=reading`、25/121 页；重启后没有后台线程，也没有任何恢复/停止/删除入口，
卡片永远卡在「阅读中」，POST /run 还被 reader_busy 拒绝。

覆盖：
  A 静态契约：/stop 路由、取消检查点、前端停止/编辑/删除按钮与样式
  B 中断自愈：reading 但无后台线程 → 自动标成失败态 reader_interrupted，可继续读/删除
  C 强行停止（解析/OCR 阶段）：后台线程退出，状态=失败 reader_stopped，不丢既有缓存
  D 强行停止（模型调用阶段）：调用返回后不再往下走，不会把状态改回草稿
  E 强行删除运行中的书：先取消、再删记录与草稿目录，线程不会重建目录/记录
  F 停止后继续读：/run 能从失败态恢复到待审阅
  G 编辑：改书名（custom_title 优先于解析书名）/ 深度 / 目的 / 章节 / 问题 / 引擎校验；
    正在读也能改；非法值 400/409；空书名回退原书名

运行：app/.venv/Scripts/python.exe app/tests/test_reader_control_v041.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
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
from services import reader as rd           # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def parsed_payload():
    ch1 = "第一章 主图的第一秒\n\n" + "白底图的第一秒决定点击率。" * 12
    ch2 = "第二章 详情页的节奏\n\n" + "详情页不是信息越多越好，而是节奏。" * 12
    ch3 = "第三章 出海与本地化\n\n" + "家电出海要理解当地家庭的厨房尺寸。" * 12
    chapters = [{"title": "第一章 主图的第一秒", "text": ch1}, {"title": "第二章 详情页的节奏", "text": ch2},
                {"title": "第三章 出海与本地化", "text": ch3}]
    full = "\n\n".join(c["text"] for c in chapters)
    return {"format": "txt", "format_label": "纯文本", "title": "视觉小书", "author": "", "chapters": chapters,
            "fulltext": full, "chars": len(full), "pages": 0, "ocr": False, "ocr_pages": 0,
            "chapters_count": 3, "warnings": [], "stats": {}}


def _fake_gen(system, user):
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉的小书", "genre": "设计", "themes": ["视觉"],
                           "structure": [{"part": "上篇", "chapters": [1, 2, 3], "gist": "全"}],
                           "key_chapters": [1], "author_view": "", "glossary": []}, ensure_ascii=False)
    if "严谨的精读员" in system:
        return json.dumps({"gist": "讲了白底图第一秒", "points": [{"claim": "第一秒很关键", "quote": "白底图的第一秒决定点击率"}],
                           "cases": [], "quotes": [], "keywords": ["视觉"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本小书。\n\n## 一、核心内容总结\n\n讲主图与节奏。[第1章]\n\n"
                "## 二、主要结论与要点\n\n- **第一秒很关键**：「白底图的第一秒决定点击率」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 多看多练。[第2章]\n\n## 四、这本书对我的帮助\n\n- 有帮助。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做白底图**：按书里方法。\n\n"
                "## 六、金句与原文摘录\n\n- 「白底图的第一秒决定点击率」（第1章）\n\n## 七、存疑与异议\n\n- 无。\n")
    if "只重写指定" in system:
        return "重写后的内容。"
    return "## 通用回答\n\n测试用。"


def main():
    # ------------------------------------------------------------ A 静态契约
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    router_py = open(os.path.join(SERVER, "routers", "reader.py"), encoding="utf-8").read()
    check("A1 服务端：取消机制 + 中断自愈 + stop_book + 路由 /stop",
          all(k in reader_py for k in ("class _Cancelled", "def _request_cancel", "def _heal_stale", "def stop_book",
                                       'state["cancel"] = cancel', "reader_interrupted", "reader_stopped"))
          and all(k in router_py for k in ('/books/{book_id}/stop', "reader_svc.stop_book")), None)
    check("A2 前端：强行停止 / 编辑 / 删除按钮 + 模态框 + 样式",
          all(k in rjs for k in ("data-rd-stop", "data-rd-edit", "rdStop", "rdProgDiscard", "openEdit", "stopBook",
                                 "/stop", "rdMetaBtn", "rdEditMeta2", "rdEtitle"))
          and ".rd-prog-acts" in css, None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A3 node --check reader.js 语法正确", ok, None)
    else:
        check("A3 node --check（跳过：未安装 node）", True, "")

    # ------------------------------------------------------------ 夹具
    data = tempfile.mkdtemp(prefix="gx_reader_ctl_")
    core = Core(data)
    seed_if_empty(core)
    lib_id = core._registry().get("current_library_id")
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek", "ai_api_key": "sk-test"})

    started_gate = {"evt": threading.Event(), "release": threading.Event(), "block": False}

    def fake_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
        if started_gate["block"]:
            started_gate["evt"].set()
            started_gate["release"].wait(8)
        return _fake_gen(system, user)

    def fake_local(vc, system, user, max_tokens=1200):
        return _fake_gen(system, user)

    def fast_parse(data_bytes, filename, allow_ocr=True, max_chars=None, on_progress=None):
        return parsed_payload()

    def slow_parse(data_bytes, filename, allow_ocr=True, max_chars=None, on_progress=None):
        for i in range(200):
            time.sleep(0.02)
            if on_progress:
                on_progress(i + 1, 200)
        return parsed_payload()

    orig_cloud, orig_local, orig_parse = rd._chat_cloud, rd._chat_local, rd.RP.parse_document
    rd._chat_cloud, rd._chat_local, rd.RP.parse_document = fake_cloud, fake_local, fast_parse
    parse_mode = {"fn": fast_parse}

    def _parse_dispatch(*a, **kw):
        return parse_mode["fn"](*a, **kw)

    rd.RP.parse_document = _parse_dispatch

    upload_seq = [0]

    def upload(name, meta=None):
        upload_seq[0] += 1
        m = {"inline": True, "library_id": lib_id, "depth": "standard"}
        if meta:
            m.update(meta)
        body = ("第一章 测试\n\n" + "正文内容。" * 40 + "\n\n唯一标记 " + str(upload_seq[0])).encode("utf-8")
        r = c.post("/api/v1/reader/books",
                   files={"file": (name, body, "text/plain")},
                   data={"meta": json.dumps(m, ensure_ascii=False)})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        return r.json()["book"]["id"]

    def get_book(bid):
        return c.get("/api/v1/reader/books/" + bid).json()["book"]

    def wait_for(fn, timeout=6.0, step=0.03):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if fn():
                return True
            time.sleep(step)
        return False

    def log_actions():
        return {e.get("action") for e in core.logs(600)}

    try:
        # -------------------------------------------------------- B 中断自愈
        b1 = upload("中断的书.txt")
        rd._update_book(core, b1, status="reading",
                        progress={"stage": "ocr", "label": "扫描版逐页识别文字（OCR）25/121 页", "pct": 4, "done": 25, "total": 121})
        lst = c.get("/api/v1/reader/books").json()
        x1 = [x for x in lst["books"] if x["id"] == b1][0]
        check("B1 无后台线程的 reading 书被自愈为失败态 reader_interrupted（不再卡在阅读中）",
              x1["status"] == "failed" and (x1.get("error") or {}).get("code") == "reader_interrupted"
              and "中断" in (x1.get("progress") or {}).get("label", "") and lst["counts"]["reading"] == 0,
              [x1["status"], x1.get("error"), x1.get("progress")])
        check("B1b 自愈写日志 reader_interrupted", "reader_interrupted" in log_actions(), sorted(log_actions())[-8:])
        check("B1c 自愈已落盘（再次读取仍是 failed，不反复改写）",
              (rd._get_book(core, b1).get("status") == "failed"
               and len([e for e in core.logs(600) if e.get("action") == "reader_interrupted"
                        and (e.get("detail") or {}).get("book_id") == b1]) == 1), None)
        b2 = upload("中断的书二.txt")
        rd._update_book(core, b2, status="reading")
        got = get_book(b2)
        check("B2 GET /books/{id} 也会自愈（详情页不卡住）",
              got["status"] == "failed" and (got.get("error") or {}).get("code") == "reader_interrupted", got["status"])

        # -------------------------------------------------------- C 强行停止（解析/OCR 阶段）
        parse_mode["fn"] = slow_parse
        b3 = upload("卡住的书.txt")
        t3 = rd.start_book(core, b3)
        ok_live = wait_for(lambda: (lambda g: g["status"] == "reading" and (g["progress"] or {}).get("stage") == "ocr"
                                    and (g["progress"] or {}).get("done", 0) >= 2)(get_book(b3)))
        mid = c.get("/api/v1/reader/books").json()
        midx = [x for x in mid["books"] if x["id"] == b3]
        check("C1 正在跑的 reading 书不会被误判为中断（前台列表仍显示阅读中）",
              ok_live and bool(midx) and midx[0]["status"] == "reading" and mid["counts"]["reading"] == 1,
              [ok_live, midx and midx[0]["status"]])
        r = c.post("/api/v1/reader/books/%s/stop" % b3, json={})
        body = r.json() if r.status_code == 200 else {}
        check("C2 POST /stop → 200 stopped=true，状态立即变失败态 reader_stopped",
              r.status_code == 200 and body.get("ok") is True and body.get("stopped") is True
              and (body.get("book") or {}).get("status") == "failed"
              and ((body.get("book") or {}).get("error") or {}).get("code") == "reader_stopped",
              [r.status_code, body.get("stopped"), (body.get("book") or {}).get("status"), (body.get("book") or {}).get("error")])
        ok_exit = wait_for(lambda: not rd._is_running(b3) and (t3 is None or not t3.is_alive()), timeout=4)
        check("C3 后台线程真正退出（_RUNNING 清空、线程不再存活）", ok_exit, [rd._is_running(b3), t3 and t3.is_alive()])
        time.sleep(0.12)
        after = get_book(b3)
        check("C4 线程退出过程中不会把状态改回 reading / 覆盖停止提示",
              after["status"] == "failed" and (after.get("error") or {}).get("code") == "reader_stopped"
              and "停止" in (after.get("progress") or {}).get("label", ""), [after["status"], after.get("error"), after.get("progress")])
        check("C5 停止写日志 reader_stopped", "reader_stopped" in log_actions(), sorted(log_actions())[-6:])
        check("C5b 对失败态再调 /stop 幂等（stopped=false，不报错）",
              (lambda r2: r2.status_code == 200 and r2.json().get("stopped") is False)(c.post("/api/v1/reader/books/%s/stop" % b3, json={})), None)

        # -------------------------------------------------------- D 强行停止（模型调用阶段）
        parse_mode["fn"] = fast_parse
        started_gate["block"] = True
        started_gate["evt"].clear()
        started_gate["release"].clear()
        b4 = upload("模型阶段.txt")
        t4 = rd.start_book(core, b4)
        ok_call = started_gate["evt"].wait(4)
        s4 = get_book(b4)
        r = c.post("/api/v1/reader/books/%s/stop" % b4, json={})
        body4 = r.json() if r.status_code == 200 else {}
        started_gate["release"].set()
        started_gate["block"] = False
        ok4exit = wait_for(lambda: not rd._is_running(b4), timeout=4)
        time.sleep(0.12)
        a4 = get_book(b4)
        check("D1 模型调用中（骨架阶段）强行停止：立即失败态，调用返回后线程退出且不会继续成稿",
              ok_call and s4["status"] == "reading" and r.status_code == 200 and body4.get("stopped") is True
              and ok4exit and a4["status"] == "failed" and (a4.get("error") or {}).get("code") == "reader_stopped"
              and not a4.get("draft_at") and not (a4.get("sections") or []),
              [ok_call, s4.get("status"), r.status_code, ok4exit, a4.get("status"), a4.get("error"), a4.get("draft_at")])

        # -------------------------------------------------------- E 强行删除运行中的书
        parse_mode["fn"] = slow_parse
        b5 = upload("边跑边删.txt")
        t5 = rd.start_book(core, b5)
        wait_for(lambda: get_book(b5)["status"] == "reading" and (get_book(b5)["progress"] or {}).get("stage") == "ocr")
        d5 = rd._draft_dir(core, b5)
        r5 = c.delete("/api/v1/reader/books/" + b5)
        ok5exit = wait_for(lambda: not rd._is_running(b5), timeout=4)
        time.sleep(0.25)
        gone = c.get("/api/v1/reader/books/" + b5)
        rec5 = [x for x in rd._load_reg(core)["books"] if x.get("id") == b5]
        check("E1 运行中的书可强行删除：DELETE 200、记录与草稿目录移除、线程退出且不重建目录",
              r5.status_code == 200 and r5.json().get("deleted") == b5 and ok5exit and not rec5
              and not os.path.exists(d5) and gone.status_code == 404 and code_of(gone) == "book_not_found",
              [r5.status_code, ok5exit, rec5, os.path.exists(d5), gone.status_code])

        # -------------------------------------------------------- F 停止后继续读
        parse_mode["fn"] = slow_parse
        b6 = upload("停完继续读.txt")
        rd.start_book(core, b6)
        wait_for(lambda: get_book(b6)["status"] == "reading" and (get_book(b6)["progress"] or {}).get("stage") == "ocr")
        c.post("/api/v1/reader/books/%s/stop" % b6, json={})
        wait_for(lambda: not rd._is_running(b6), timeout=4)
        parse_mode["fn"] = fast_parse
        r6 = c.post("/api/v1/reader/books/%s/run" % b6, json={"fresh": False})
        ok6 = wait_for(lambda: get_book(b6)["status"] in ("draft", "failed"), timeout=8)
        b6f = get_book(b6)
        check("F1 停止后 /run 能继续读并正常产出待审阅草稿（不再 reader_busy 卡死）",
              r6.status_code == 200 and r6.json().get("started") is True and ok6 and b6f["status"] == "draft"
              and bool(b6f.get("draft_at")) and len(b6f.get("sections") or []) >= 5,
              [r6.status_code, r6.text[:120], ok6, b6f.get("status"), b6f.get("error")])

        # -------------------------------------------------------- G 编辑 / 改书名 / 改参数
        r = c.patch("/api/v1/reader/books/%s" % b6, json={
            "title": "《宦官之谜》精读", "depth": "deep", "purpose": "搞懂宦官制度", "chapters": "1-2",
            "questions": "问题一\n问题二", "engine": "cloud", "allow_cloud": True})
        g = r.json().get("book") if r.status_code == 200 else {}
        check("G1 PATCH 改书名 + 深度 + 目的 + 章节 + 问题：200 且全部生效、changed 列出",
              r.status_code == 200 and g.get("title") == "《宦官之谜》精读" and g.get("depth") == "deep"
              and g.get("purpose") == "搞懂宦官制度" and g.get("chapters_focus") == "1-2"
              and g.get("questions") == ["问题一", "问题二"]
              and {"custom_title", "depth", "purpose", "chapters", "questions"} <= set(r.json().get("changed") or []),
              [r.status_code, r.text[:200]])
        gl = [x for x in c.get("/api/v1/reader/books").json()["books"] if x["id"] == b6][0]
        check("G2 自定义书名在列表里生效且优先于解析书名（parsed_title 不覆盖）",
              gl["title"] == "《宦官之谜》精读", gl["title"])
        r = c.patch("/api/v1/reader/books/%s" % b6, json={"title": "   "})
        g2 = r.json().get("book") if r.status_code == 200 else {}
        check("G3 书名清空 = 回退到解析书名", r.status_code == 200 and g2.get("title") == "视觉小书", g2.get("title"))
        r = c.patch("/api/v1/reader/books/%s" % b6, json={"depth": "weird"})
        check("G4 非法 depth → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request", [r.status_code, r.text[:120]])
        r = c.patch("/api/v1/reader/books/%s" % b6, json={"chapters": "abc"})
        check("G4b 非法章节写法 → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request", [r.status_code, code_of(r)])
        r = c.patch("/api/v1/reader/books/%s" % b6, json={"engine": "weird"})
        check("G4c 非法 engine → 400 bad_request", r.status_code == 400 and code_of(r) == "bad_request",
              [r.status_code, code_of(r)])
        r = c.patch("/api/v1/reader/books/%s" % b6, json={"engine": "cloud", "allow_cloud": False})
        check("G4d engine=cloud 且 allow_cloud=false → 409 reader_cloud_not_allowed",
              r.status_code == 409 and code_of(r) == "reader_cloud_not_allowed", [r.status_code, code_of(r)])
        # 正在读也能改（下次继续读生效）
        parse_mode["fn"] = slow_parse
        b7 = upload("运行中改名.txt")
        rd.start_book(core, b7)
        wait_for(lambda: get_book(b7)["status"] == "reading" and (get_book(b7)["progress"] or {}).get("stage") == "ocr")
        r = c.patch("/api/v1/reader/books/%s" % b7, json={"title": "运行中的新名字", "purpose": "后台改目的"})
        g7 = r.json().get("book") if r.status_code == 200 else {}
        check("G5 正在读的书也能编辑书名 / 目的（不报 reader_busy）",
              r.status_code == 200 and g7.get("title") == "运行中的新名字" and g7.get("purpose") == "后台改目的",
              [r.status_code, r.text[:160]])
        c.post("/api/v1/reader/books/%s/stop" % b7, json={})
        wait_for(lambda: not rd._is_running(b7), timeout=4)

        # 清理
        for bid in (b1, b2, b3, b4, b6, b7):
            c.delete("/api/v1/reader/books/" + bid)
        left = c.get("/api/v1/reader/books").json()
        check("Z1 清理后阅读室为空（删除接口对失败/草稿态同样可用）",
              left["counts"]["total"] == 0, left.get("counts"))
    finally:
        rd._chat_cloud, rd._chat_local, rd.RP.parse_document = orig_cloud, orig_local, orig_parse
        try:
            started_gate["release"].set()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(data, ignore_errors=True)

    print("\n" + "=" * 60)
    print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
