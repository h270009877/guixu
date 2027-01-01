# -*- coding: utf-8 -*-
"""归墟 v1.1.0 · 浏览器插件后台自动学习 / 规则来源 / 淘汰策略 回归测试。

运行：app/.venv/Scripts/python.exe app/tests/test_plugin_autolearn.py
不访问外部网络：只调用本机 TestClient 与规则库文件。
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import page_modules, plugin_capture, sniff_rules   # noqa: E402

PASS, FAIL = [], []
EX_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"

LEARN_HTML = """<!doctype html><html><head><meta charset="utf-8">
<title>插件自动学习测试页</title><meta name="description" content="自动学习夹具">
<meta property="og:site_name" content="自动学习测试站"></head><body>
<header><nav><a href="/a">导航一</a><a href="/b">导航二</a></nav></header>
<main><article><h1>自动学习测试标题</h1>
<p>这里是自动学习测试正文第一段，包含足够多的文字用于被识别成默认采用的正文模块。</p>
<p>这里是自动学习测试正文第二段，也包含足够多的文字用于被识别成默认采用的正文模块。</p>
</article></main><footer>版权所有 © 自动学习测试站</footer></body></html>"""

LEARN_HTML_CHANGED_TEXT = LEARN_HTML.replace("自动学习测试正文第一段", "正文第一段文字已更新但骨架不变")
OTHER_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>手工保存夹具</title></head><body>
<main><article><h1>手工保存标题</h1>
<p>手工保存测试的正文第一段，包含足够多的文字，确保标题与正文模块能够被页面分析器识别并采用。</p>
<p>手工保存测试的正文第二段，同样包含足够多的文字，供模块清单与保存规则测试使用。</p>
</article></main></body></html>"""
NAV_ONLY_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>只有导航</title></head><body>
<header><nav><a href="/a">导航一</a><a href="/b">导航二</a></nav></header></body></html>"""


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:360]) if (extra and not cond) else ""))


def get_logs(c):
    return c.get("/api/v1/logs?limit=200").json().get("logs") or []


def make_core():
    d = tempfile.mkdtemp(prefix="gx_autolearn_test_")
    return Core(d), d


def main():
    core = data = None
    core2 = core3 = None
    data2 = data3 = None
    old_max = sniff_rules.MAX_RULES
    try:
        core, data = make_core()
        std_id = core.create_library("自动学习测试库")["library_id"]
        core.switch_library(std_id)
        c = TestClient(create_app(core, RuntimeConfig(allow_private_fetch=True)), base_url="http://127.0.0.1")

        def h(token=None, origin=EX_ORIGIN):
            d = {"Origin": origin} if origin else {}
            if token:
                d["X-Guixu-Token"] = token
            return d

        pc = c.post("/api/v1/plugin/pair-code").json()
        pr = c.post("/api/v1/plugin/pair", json={"code": pc["code"], "device_name": "自动学习测试设备"},
                    headers=h()).json()
        token = pr.get("token", "")
        check("自动学习测试前置：设备配对成功", bool(token) and token.startswith("gxp_"), pr)

        # ---------- 入口守卫 ----------
        r = c.post("/api/v1/plugin/auto-learn", json={"url": "https://learn.example/article", "html": LEARN_HTML})
        check("POST /auto-learn 无令牌 → 401", r.status_code == 401, r.text[:160])
        r = c.post("/api/v1/plugin/auto-learn", json={"url": "https://learn.example/article", "html": LEARN_HTML},
                   headers=h(token, "https://evil.example"))
        check("POST /auto-learn 非扩展 Origin → 403 bad_origin",
              r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", r.text[:160])
        r = c.post("/api/v1/plugin/auto-learn", json={"url": "https://learn.example/article", "html": ""},
                   headers=h(token))
        check("POST /auto-learn 空 HTML → 422 extract_failed",
              r.status_code == 422 and r.json()["error"]["code"] == "extract_failed", r.text[:160])

        # ---------- 首次自动学习：只写规则、source=auto、不抓取不入库 ----------
        n_items0 = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        url_learn = "https://learn.example/article"
        r = c.post("/api/v1/plugin/auto-learn", json={"url": url_learn, "html": LEARN_HTML},
                   headers=h(token))
        a1 = r.json() if r.status_code == 200 else {}
        rule1 = a1.get("rule") or {}
        check("首次自动学习 → 200 / learned / saved / 未抓取标记",
              r.status_code == 200 and a1.get("status") == "learned" and a1.get("saved") is True
              and a1.get("via") == "browser_plugin" and a1.get("content_captured") is False
              and a1.get("rules_count") == 1 and a1.get("saved_rule") is not None, a1)
        check("自动学习采用默认 keep 模块，排除其余模块，规则来源 auto",
              rule1.get("source") == "auto" and a1.get("selected_count", 0) >= 2
              and a1.get("selected_count", 0) + a1.get("excluded_count", 0) == a1.get("module_count")
              and rule1.get("enabled") is True, a1)
        rl = c.get("/api/v1/plugin/rules", headers=h(token)).json()
        check("规则库落盘 1 条且公开字段 source=auto",
              rl.get("count") == 1 and (rl.get("rules") or [{}])[0].get("source") == "auto", rl)
        n_items1 = len(c.get(f"/api/v1/items?library_id={std_id}").json().get("items") or [])
        settings = c.get("/api/v1/settings").json().get("settings") or {}
        check("自动学习不新建条目、不开启出站总开关、不调用采集",
              n_items1 == n_items0 and settings.get("outbound_enabled") is False, (n_items0, n_items1, settings))
        logs = get_logs(c)
        auto_logs = [x for x in logs if x.get("action") == "plugin_auto_learn"]
        cap_logs = [x for x in logs if x.get("action") in ("plugin_capture", "plugin_save_rule")]
        check("写 plugin_auto_learn 日志（source=auto / 未抓取 / 不含 item_id），不写采集日志",
              len(auto_logs) == 1 and (auto_logs[0].get("detail") or {}).get("source") == "auto"
              and (auto_logs[0].get("detail") or {}).get("content_captured") is False
              and "item_id" not in (auto_logs[0].get("detail") or {})
              and "未抓取内容" in (auto_logs[0].get("summary") or "") and not cap_logs,
              (auto_logs, cap_logs))

        # ---------- 再打开同结构：命中已有规则，不重复写 ----------
        r = c.post("/api/v1/plugin/auto-learn", json={"url": url_learn, "html": LEARN_HTML_CHANGED_TEXT},
                   headers=h(token))
        a2 = r.json() if r.status_code == 200 else {}
        check("再次自动学习同结构 → matched / saved False / 同一规则 / 规则数仍 1",
              r.status_code == 200 and a2.get("status") == "matched" and a2.get("saved") is False
              and a2.get("rules_count") == 1 and (a2.get("rule") or {}).get("rule_id") == rule1.get("rule_id"), a2)
        rl = c.get("/api/v1/plugin/rules", headers=h(token)).json()
        check("同结构自动学习不重复建规则、不改名、不增加数据",
              rl.get("count") == 1 and (rl.get("rules") or [{}])[0].get("name") == rule1.get("name")
              and len([x for x in get_logs(c) if x.get("action") == "plugin_auto_learn"]) == 1, rl)
        pre = c.post("/api/v1/plugin/precheck", json={"url": url_learn, "html": LEARN_HTML, "library_id": std_id},
                     headers=h(token)).json()
        check("自动学习保存的规则可直接被预检命中（无需先采集）",
              (pre.get("rule") or {}).get("matched") is True and (pre.get("rule") or {}).get("rule_id") == rule1.get("rule_id"),
              pre.get("rule"))

        # ---------- 用户停用后尊重停用 ----------
        r = c.patch("/api/v1/plugin/rules/" + rule1["rule_id"], json={"enabled": False}, headers=h(token))
        check("停用自动学习规则成功", r.status_code == 200 and (r.json().get("rule") or {}).get("enabled") is False, r.text[:160])
        r = c.post("/api/v1/plugin/auto-learn", json={"url": url_learn, "html": LEARN_HTML}, headers=h(token))
        a3 = r.json() if r.status_code == 200 else {}
        check("停用规则的同结构页面 → skipped / rule_disabled，不重建不重写",
              r.status_code == 200 and a3.get("status") == "skipped" and a3.get("reason") == "rule_disabled"
              and a3.get("saved") is False and a3.get("rules_count") == 1
              and (a3.get("rule") or {}).get("enabled") is False, a3)
        rl = c.get("/api/v1/plugin/rules", headers=h(token)).json()
        check("停用状态保持，规则来源仍 auto",
              rl.get("count") == 1 and (rl.get("rules") or [{}])[0].get("enabled") is False
              and (rl.get("rules") or [{}])[0].get("source") == "auto", rl)

        # ---------- 手动保存来源 manual；随后自动学习命中但不覆盖人工选择 ----------
        url_other = "https://manual.example/post"
        pm = page_modules.collect(OTHER_HTML, url_other).public()
        keep = [x["id"] for x in pm["items"] if x.get("default_keep", True)][:1]
        r = c.post("/api/v1/plugin/rules", json={"url": url_other, "html": OTHER_HTML, "module_ids": keep,
                                                  "rule_name": "手动选择的规则"}, headers=h(token))
        mr = r.json() if r.status_code == 200 else {}
        check("手动只保存规则 → source=manual",
              r.status_code == 200 and (mr.get("rule") or {}).get("source") == "manual"
              and mr.get("rules_count") == 2, r.text[:240])
        manual_rid = ((mr.get("rule") or {}).get("rule_id")) or ""
        r = c.post("/api/v1/plugin/auto-learn", json={"url": url_other, "html": OTHER_HTML}, headers=h(token))
        a4 = r.json() if r.status_code == 200 else {}
        check("已有手动规则时自动学习 → matched，不覆盖人工选择",
              r.status_code == 200 and a4.get("status") == "matched"
              and (a4.get("rule") or {}).get("rule_id") == manual_rid
              and (a4.get("rule") or {}).get("source") == "manual"
              and (a4.get("rule") or {}).get("adopted_count") == len(keep), a4)
        rl = c.get("/api/v1/plugin/rules", headers=h(token)).json()
        mrow = next((x for x in rl.get("rules") or [] if x.get("rule_id") == manual_rid), {})
        check("手动规则仍只有人工采用的模块且规则总数 2",
              rl.get("count") == 2 and sorted(mrow.get("adopted") or []) == sorted(keep), mrow)

        # ---------- 默认采用为空：跳过 ----------
        r = c.post("/api/v1/plugin/auto-learn", json={"url": "https://navonly.example/x", "html": NAV_ONLY_HTML},
                   headers=h(token))
        a5 = r.json() if r.status_code == 200 else {}
        check("页面没有任何默认采用模块 → skipped / no_adopted_modules，不写规则",
              r.status_code == 200 and a5.get("status") == "skipped"
              and a5.get("reason") == "no_adopted_modules" and a5.get("saved") is False
              and a5.get("rules_count") == 2, a5)

        # ---------- 容量满：只淘汰自动规则；全是人工规则时跳过 ----------
        sniff_rules.MAX_RULES = 3
        core2, data2 = make_core()
        manual2, _, _ = sniff_rules.upsert_rule(core2, name="人工保留", site="manual2.example",
                                                structure_key="1" * 16, adopted=["m01"], module_count=1, source="manual")
        auto_old, _, _ = sniff_rules.upsert_rule(core2, name="自动旧", site="old.example",
                                                 structure_key="2" * 16, adopted=["m01"], module_count=1, source="auto")
        auto_new, _, _ = sniff_rules.upsert_rule(core2, name="自动新", site="new.example",
                                                 structure_key="3" * 16, adopted=["m01"], module_count=1, source="auto")
        raw = sniff_rules._load_raw(core2)
        stamps = {manual2["rule_id"]: "2026-01-03T00:00:00Z",
                  auto_old["rule_id"]: "2026-01-01T00:00:00Z",
                  auto_new["rule_id"]: "2026-01-02T00:00:00Z"}
        for row in raw["rules"]:
            row["updated_at"] = stamps.get(row["rule_id"], row.get("updated_at"))
            row["created_at"] = stamps.get(row["rule_id"], row.get("created_at"))
        sniff_rules._save(core2, raw)
        out = plugin_capture.plugin_auto_learn(core2, url="https://evict.example/p", html=LEARN_HTML)
        names = [x.get("name") for x in sniff_rules.list_rules(core2)]
        check("容量已满自动学习 → 仅回收最旧 auto 规则并写入新 auto 规则",
              out.get("status") == "learned" and out.get("saved") is True
              and (out.get("auto_evicted") or {}).get("rule_id") == auto_old["rule_id"]
              and "人工保留" in names and "自动旧" not in names and "自动新" in names and len(names) == 3,
              (out, names))
        rule_by_name = {x.get("name"): x for x in sniff_rules.list_rules(core2)}
        check("人工规则保留且 source 不变，新规则 source=auto",
              (rule_by_name.get("人工保留") or {}).get("source") == "manual"
              and (next((x for x in sniff_rules.list_rules(core2) if x.get("rule_id") == out["rule"]["rule_id"]), {})
                   .get("source") == "auto"), names)

        core3, data3 = make_core()
        for i in range(3):
            sniff_rules.upsert_rule(core3, name=f"人工满{i}", site=f"full{i}.example", structure_key=f"{i}" * 16,
                                    adopted=["m01"], module_count=1, source="manual")
        out3 = plugin_capture.plugin_auto_learn(core3, url="https://another.example/p", html=LEARN_HTML)
        check("容量已满且全是人工规则 → skipped / rule_limit，人工规则一条不删",
              out3.get("status") == "skipped" and out3.get("reason") == "rule_limit"
              and out3.get("saved") is False and len(sniff_rules.list_rules(core3)) == 3, out3)
        # upsert 兜底：手工保存导致溢出时也先淘汰最旧 auto，不挤掉最近人工规则
        core5, data5 = make_core()
        try:
            for i in range(2):
                sniff_rules.upsert_rule(core5, name=f"人工兜底{i}", site=f"m{i}.example", structure_key=f"{i+4}" * 16,
                                        adopted=["m01"], module_count=1, source="manual")
            old_auto, _, _ = sniff_rules.upsert_rule(core5, name="可回收自动", site="reclaim.example",
                                                     structure_key="6" * 16, adopted=["m01"], module_count=1, source="auto")
            raw5 = sniff_rules._load_raw(core5)
            for row in raw5["rules"]:
                if row["rule_id"] == old_auto["rule_id"]:
                    row["updated_at"] = "2020-01-01T00:00:00Z"
                    row["created_at"] = "2020-01-01T00:00:00Z"
            sniff_rules._save(core5, raw5)
            added, _, _ = sniff_rules.upsert_rule(core5, name="新手工兜底", site="m3.example", structure_key="7" * 16,
                                                  adopted=["m01"], module_count=1, source="manual")
            names5 = [x.get("name") for x in sniff_rules.list_rules(core5)]
            check("upsert 容量兜底：手工新增溢出时只淘汰旧 auto，保留人工与新增规则",
                  "可回收自动" not in names5 and "新手工兜底" in names5 and len(names5) == 3
                  and names5.count("人工兜底0") == 1 and names5.count("人工兜底1") == 1, names5)
        finally:
            core5.close(); shutil.rmtree(data5, ignore_errors=True)
    finally:
        sniff_rules.MAX_RULES = old_max
        for cc, dd in ((core, data), (core2, data2), (core3, data3)):
            if cc is not None:
                try:
                    cc.close()
                except Exception:
                    pass
            if dd:
                shutil.rmtree(dd, ignore_errors=True)

    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
