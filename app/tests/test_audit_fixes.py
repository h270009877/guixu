# -*- coding: utf-8 -*-
"""归墟 2026-12-25 审计回归测试（锁定本轮修复，不联网）：

  BUG-01（P2）AI 确认令牌并发双发：同一确认令牌并发 send 只放行 1 次，另一次 409 confirm_in_use；
              台账只记 1 条 ok；顺序复用 → 404 confirm_not_found；失败后重试仍可用（行为不变）。
  BUG-02（P3）规则库损坏 key_version 导致 GET /sniff/rules 500：容错按旧版 1 展示，不命中、不报错。
  BUG-03（P3）嗅探落盘非原子：_write_json / sniff_rules._save 改为唯一临时名 + fsync + 失败清理；
              成功与失败后均无残留 .tmp 文件。
  BUG-04（P3）7 处 open(...).read() 未关闭句柄：源码扫描锁定不再出现该写法（核心读取改 with / _read_text）。
  BUG-05（P3）规则重复读盘：find_rule(rules=...) 支持传入已读规则，_apply_rule 一次嗅探只读一次规则库。

运行：app/.venv/Scripts/python.exe app/tests/test_audit_fixes.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import ApiError, Core                        # noqa: E402
from services import ai_gateway as gw                  # noqa: E402
from services import sniff_rules                       # noqa: E402
from services import sniffer                           # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def _ai_settings(core, outbound=True):
    with core.lock:
        core.update_settings({"outbound_enabled": outbound, "ai_enabled": True, "ai_provider": "mock",
                              "ai_base_url": "https://api.example.com", "ai_model": "audit-mock",
                              "ai_api_key": "sk-audit"})


def test_key_version_tolerated(c):
    """BUG-02：规则文件里 key_version 损坏（非数字）时，列表 / 匹配均不得 500。"""
    path = sniff_rules.rules_path(c.app.state.core)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"schema": sniff_rules.RULES_SCHEMA, "updated_at": "", "rules": [
            {"rule_id": "sr_bad", "name": "坏版本规则", "site": "a.example", "structure_key": "kb",
             "adopted": ["m01"], "excluded": [], "key_version": "abc", "enabled": True},
            {"rule_id": "sr_ok", "name": "正常规则", "site": "a.example", "structure_key": "kgood",
             "adopted": ["m01"], "excluded": [], "key_version": 2, "enabled": True},
        ]}, f, ensure_ascii=False)
    r = c.get("/api/v1/sniff/rules?site=a.example")
    check("BUG-02 损坏 key_version 的规则列表返回 200", r.status_code == 200, r.text[:160])
    rows = r.json().get("rules") or [] if r.status_code == 200 else []
    by_id = {x.get("rule_id"): x for x in rows}
    check("BUG-02 损坏版本按旧版 1 展示（不 500、不命中）",
          by_id.get("sr_bad", {}).get("key_version") == 1 and by_id.get("sr_ok", {}).get("key_version") == 2,
          by_id)
    core = c.app.state.core
    check("BUG-02 find_rule 跳过损坏规则并命中正常规则",
          sniff_rules.find_rule(core, "a.example", "kb") is None
          and (sniff_rules.find_rule(core, "a.example", "kgood") or {}).get("rule_id") == "sr_ok")


def test_find_rule_with_preloaded_rules(c):
    """BUG-05：find_rule(rules=...) 使用调用方已读列表，不再二次读盘。"""
    core = c.app.state.core
    rows = sniff_rules.load_rules(core).get("rules") or []
    rules = list(rows) + [{"rule_id": "sr_mem", "name": "内存规则", "site": "mem.example",
                           "structure_key": "kmem", "adopted": ["m01"], "key_version": 2, "enabled": True}]
    hit = sniff_rules.find_rule(core, "mem.example", "kmem", rules=rules)
    check("BUG-05 传入 rules 列表即可命中（无需再次读盘）", (hit or {}).get("rule_id") == "sr_mem")
    check("BUG-05 默认参数保持原行为（读盘命中）",
          (sniff_rules.find_rule(core, "a.example", "kgood") or {}).get("rule_id") == "sr_ok")
    check("BUG-05 传入空列表不会回退读盘", sniff_rules.find_rule(core, "a.example", "kgood", rules=[]) is None)

    # _apply_rule 一次调用只读一次规则库（先落盘一条 mem.example 规则，_apply_rule 只从规则库匹配）
    sniff_rules.upsert_rule(core, name="内存站规则", site="mem.example", structure_key="kmem",
                            adopted=["m01"], excluded=["m02"], module_count=2)
    mod_pub = {"structure_key": "kmem", "site": "mem.example", "site_label": "内存站",
               "items": [{"id": "m01", "keep": False}, {"id": "m02", "keep": True}], "kept": 1, "excluded": 1}
    calls = {"n": 0}
    orig_load = sniff_rules.load_rules

    def counting_load(core_):
        calls["n"] += 1
        return orig_load(core_)

    with mock.patch.object(sniff_rules, "load_rules", side_effect=counting_load):
        info = sniffer._apply_rule(core, mod_pub, "https://mem.example/x", "https://mem.example/x")
    check("BUG-05 _apply_rule 单次调用只读一次规则库", calls["n"] == 1, calls)
    check("BUG-05 _apply_rule 按命中规则覆盖 keep 并重算计数",
          info.get("matched") is True and mod_pub.get("kept") == 1 and info.get("rules_count") == 3
          and mod_pub["items"][0]["keep"] is True and mod_pub["items"][1]["keep"] is False, info)


def test_atomic_writes():
    """BUG-03：_write_json 与规则库 _save 原子写、失败不留临时文件。"""
    d = tempfile.mkdtemp(prefix="gx_audit_atomic_")
    try:
        p = os.path.join(d, "嗅探", "sn_audit.json")
        sniffer._write_json(p, {"schema": sniffer.SNIFF_SCHEMA, "v": 1})
        files = os.listdir(os.path.dirname(p))
        with open(p, encoding="utf-8") as f:
            txt = f.read()
        check("BUG-03 _write_json 成功落盘且无临时文件残留",
              files == ["sn_audit.json"] and json.loads(txt).get("v") == 1 and txt.endswith("\n"), files)

        core = Core(os.path.join(d, "data"))
        try:
            sniff_rules.upsert_rule(core, name="原子写规则", site="w.example", structure_key="kw",
                                    adopted=["m01"], excluded=[], module_count=1)
            rp = sniff_rules.rules_path(core)
            d2 = os.path.dirname(rp)
            names = os.listdir(d2)
            check("BUG-03 规则库 _save 成功落盘且无临时文件残留",
                  os.path.basename(rp) in names and not any(n.endswith(".tmp") for n in names), names)
            with open(rp, encoding="utf-8") as f:
                raw = f.read()
            check("BUG-03 规则库文件格式保持（缩进 2 + 末尾换行 + 可解析）",
                  raw.endswith("\n") and "\n  \"schema\"" in raw and json.loads(raw)["rules"][0]["name"] == "原子写规则")
        finally:
            core.close()

        # 模拟替换失败：临时文件必须被清理、目标文件不被破坏
        p2 = os.path.join(d, "嗅探", "sn_fail.json")
        with mock.patch("core.os.replace", side_effect=OSError("disk full")):
            try:
                sniffer._write_json(p2, {"x": 1})
                raised = False
            except OSError:
                raised = True
        left = os.listdir(os.path.dirname(p2))
        check("BUG-03 写入失败向上抛出且清理临时文件、不生成目标文件",
              raised and left == ["sn_audit.json"] and not os.path.exists(p2), left)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_ai_confirm_single_use(c):
    """BUG-01：确认令牌并发只放行一次；顺序复用 404；失败后重试依然可用。"""
    core = c.app.state.core
    _ai_settings(core, True)
    it = core.create_item(core.current_library(), "令牌并发测试", "用于确认令牌并发核销测试的正文内容。",
                          "阅读剪藏", "通用", ["测试"])
    tok = gw.prepare_confirm(core, core.current_library(), [it["id"]], "提炼要点")["confirm_token"]

    orig = gw._mock_response

    def slow(ctx):
        time.sleep(0.4)
        return orig(ctx)

    results = []
    lock = threading.Lock()

    def go():
        try:
            r = gw.send(core, RuntimeConfig(), tok, confirm=True)
            out = ("ok", r.get("analysis_id"))
        except ApiError as e:
            out = ("err", e.code, e.status)
        except Exception as e:                                    # pragma: no cover
            out = ("exc", repr(e))
        with lock:
            results.append(out)

    with mock.patch.object(gw, "_mock_response", side_effect=slow):
        ts = [threading.Thread(target=go) for _ in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    ok = [x for x in results if x[0] == "ok"]
    err = [x for x in results if x[0] == "err"]
    check("BUG-01 同一令牌并发两次发送：恰好 1 次成功", len(ok) == 1 and len(results) == 2, results)
    check("BUG-01 另一次返回 409 confirm_in_use", len(err) == 1 and err[0][1:] == ("confirm_in_use", 409), results)

    led = gw.read_ledger(core, 50)
    mine = [e for e in led["entries"]
            if e.get("confirm_token") == tok and e.get("kind") == "ai_request" and e.get("status") == "ok"]
    check("BUG-01 台账只记录 1 条成功 ai_request（未重复出站）", len(mine) == 1, led.get("count"))
    rec_dir = os.path.join(core.root, "AI", "记录")
    same_token = []
    for fn in (os.listdir(rec_dir) if os.path.isdir(rec_dir) else []):
        try:
            with open(os.path.join(rec_dir, fn), encoding="utf-8") as f:
                if json.load(f).get("confirm_token") == tok:
                    same_token.append(fn)
        except Exception:
            pass
    check("BUG-01 分析记录文件只有 1 份对应此令牌", len(same_token) == 1, same_token)

    try:
        gw.send(core, RuntimeConfig(), tok, confirm=True)
        reuse = None
    except ApiError as e:
        reuse = (e.code, e.status)
    check("BUG-01 成功后再用同一令牌：仍为 confirm_not_found 404（顺序行为不变）", reuse == ("confirm_not_found", 404), reuse)

    # 失败后重试：保留原行为（闸门拦截不核销确认卡，开启后可重试成功）
    tok2 = gw.prepare_confirm(core, core.current_library(), [it["id"]], "重试测试")["confirm_token"]
    _ai_settings(core, False)
    try:
        gw.send(core, RuntimeConfig(), tok2, confirm=True)
        blocked = None
    except ApiError as e:
        blocked = (e.code, e.status)
    _ai_settings(core, True)
    retry = gw.send(core, RuntimeConfig(), tok2, confirm=True)
    check("BUG-01 闸门拦截未核销确认卡，开启后同一令牌可重试成功（行为不变）",
          blocked == ("outbound_disabled", 403) and retry.get("ok") is True, (blocked, bool(retry)))


def test_no_unclosed_open_read():
    """BUG-04：服务端源码不再出现 open(...).read() 非 with 写法（句柄必关闭）。"""
    bad = []
    pat = re.compile(r"open\([^)]*\)\s*\.read\(\)")
    for dp, dns, fns in os.walk(SERVER):
        if "__pycache__" in dp:
            continue
        for fn in fns:
            if not fn.endswith(".py"):
                continue
            fp = os.path.join(dp, fn)
            with open(fp, encoding="utf-8") as f:
                for i, ln in enumerate(f, 1):
                    if pat.search(ln) and "with open" not in ln:
                        bad.append(f"{os.path.relpath(fp, SERVER)}:{i}")
    check("BUG-04 服务端无 open(...).read() 未关闭写法", not bad, bad)


def test_handle_paths_still_work(c):
    """BUG-04 回归：被改写的读取路径（总结生成/过期/确认/移除、导出笔记、备份校验）功能正常。"""
    core = c.app.state.core
    with core.lock:
        core.update_settings({"outbound_enabled": True})
    it = core.create_item(core.current_library(), "读取路径回归", "## 一、要点\n\n- 必须核对尺寸与色差\n- 保留原始记录\n",
                          "设计规范", "通用", ["回归"])
    iid = it["id"]
    r1 = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate"})
    check("总结页生成成功", r1.status_code == 200 and r1.json().get("present") is True, r1.text[:160])
    r2 = c.get(f"/api/v1/items/{iid}/summary")
    check("读取总结页（含 md 文本解析）成功", r2.status_code == 200 and r2.json().get("parse_ok") is True)
    # 源正文被修改 → 读取时标记 stale（走第二次 _read_text 分支）
    r3 = c.patch(f"/api/v1/items/{iid}", json={"body": "## 一、要点\n\n- 必须复核尺寸与色差（已修改）\n"})
    check("修改正文成功", r3.status_code == 200, r3.text[:120])
    r4 = c.get(f"/api/v1/items/{iid}/summary")
    j4 = r4.json() if r4.status_code == 200 else {}
    check("总结页读取时自动标记过期 stale（_read_text 重读分支）",
          r4.status_code == 200 and j4.get("stale") is True and j4.get("status") == "stale", j4.get("status"))
    r5 = c.post(f"/api/v1/items/{iid}/summary", json={"action": "generate"})
    check("重新生成（先归档历史再写新总结）成功", r5.status_code == 200 and r5.json().get("present") is True, r5.text[:160])
    r6 = c.post(f"/api/v1/items/{iid}/summary", json={"action": "confirm"})
    check("确认总结成功", r6.status_code == 200 and r6.json().get("status") == "confirmed", r6.text[:120])
    note = c.get(f"/api/v1/items/{iid}/note?format=html")
    check("导出图文笔记成功（含读取 总结.md 的新写法）",
          note.status_code == 200 and "图文知识笔记" in (note.json().get("content") or ""), note.text[:120])
    b1 = c.post("/api/v1/backup/run", json={"reason": "audit-test"})
    ver = (b1.json().get("backup_version") if b1.status_code == 201 else None)
    b2 = c.post("/api/v1/backup/verify", json={"backup_version": ver} if ver else {})
    bj = b2.json() if b2.status_code == 200 else {}
    check("备份 + 校验成功（校验清单读取已闭合句柄）",
          b1.status_code == 201 and b2.status_code == 200 and bj.get("ok") is True
          and not bj.get("files_bad") and not bj.get("missing") and not bj.get("extra")
          and int(bj.get("files_checked") or 0) > 0,
          (b1.status_code, b2.status_code, json.dumps(bj)[:160]))
    r7 = c.request("DELETE", f"/api/v1/items/{iid}/summary")
    check("移除总结页成功", r7.status_code == 200 and r7.json().get("removed") is True, r7.text[:120])


def main():
    data = tempfile.mkdtemp(prefix="gx_audit_fix_")
    core = None
    try:
        core = Core(data)
        with core.lock:
            core.create_library("审计测试库", "本轮审计回归用", "standard")
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        test_key_version_tolerated(c)
        test_find_rule_with_preloaded_rules(c)
        test_atomic_writes()
        test_ai_confirm_single_use(c)
        test_handle_paths_still_work(c)
        test_no_unclosed_open_read()
        # 日志哈希链完好
        h = c.get("/api/v1/health").json()
        check("健康检查正常且日志链校验通过",
              h.get("ok") is True and h["stats"]["log_chain"]["ok"] is True, h.get("stats"))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
