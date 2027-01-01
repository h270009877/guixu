# -*- coding: utf-8 -*-
"""归墟 v0.24「问归墟 + 一键入库」自动化测试。

运行：app/.venv/Scripts/python.exe app/tests/test_ask_v024.py

覆盖：
  A 静态契约：前端抽屉 / 模块 / 样式 / 后端服务与路由标记
  B 引擎可用性：默认无引擎 → 云端就绪 → 本地就绪 → 敏感库禁云端
  C 参数校验：空问题 400 / 非法 engine 400 / 库不存在 404 / scope=items 缺 ids 400 / 超长 400
  D 本地模型作答（mock _chat_local）：引用编号 / used_citations / notice / 未写云端台账
  E 云端作答（mock _chat_cloud）：台账写入 / 历史消息透传 / 引用与答案归一化
  F 密级与受保护条目：云端不外发（withheld）；全部被扣下时退化为仅本地检索
  G 云端失败：auto 回退本地；显式 cloud → 502 且台账记失败
  H 追加到条目（一键入库）：正文追加「问归墟补充」+ 问题 + 参考条目，版本 +1；锁定条目 409
  I 技能门控：停用「问归墟」→ 409 skill_disabled；软件日志 ask_query / ask_append
"""
import os
import shutil
import sys
import tempfile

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
from services import ask as ask_svc         # noqa: E402
from services import item_ops               # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _err(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


def main():
    # ---------- A 静态契约 ----------
    for fn in ("ask.js", "tasks.js", "cron.js", "skills.js", "v026.css"):
        check("A0 前端文件存在：" + fn, os.path.isfile(os.path.join(WEB, fn)), fn)
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
    check("A1 index 含总归墟整页视图（原问归墟抽屉）与入口",
          'id="askWrap"' in html and 'id="askDrawer"' in html and 'id="btnAsk"' in html and 'id="btnAskNav"' in html
          and 'data-view="ask"' in html and "/ask.js" in html and '总归墟' in html, None)
    check("A2 index 含任务/巡检/技能容器与入口",
          all(k in html for k in ('id="tasksWrap"', 'id="cronWrap"', 'id="skillsWrap"', 'id="btnTasks"', 'id="btnCron"', 'id="btnSkills"')),
          None)
    askjs = open(os.path.join(WEB, "ask.js"), encoding="utf-8").read()
    check("A3 ask.js 接入 /ask、/ask/append、/tasks、/capture/note",
          all(k in askjs for k in ("/ask/status", "'/ask'", "/ask/append", "/tasks", "/capture/note")), None)
    appjs = _web_js()
    check("A4 app.js 含高亮回跳 flashBodyText / 视图切换 / 总结转任务",
          all(k in appjs for k in ("function flashBodyText", "GxAsk.open", "GxTasks.quickFrom", "highlight: qs.get('highlight')")), None)

    data = tempfile.mkdtemp(prefix="gx_ask_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        lib_id = std["library_id"]

        # ---------- B 可用性 ----------
        st = c.get("/api/v1/ask/status", params={"library_id": lib_id}).json()
        check("B1 默认云端/本地都不可用", st.get("cloud_ready") is False and st.get("local_ready") is False
              and st.get("default_engine") == "" and "没有可用" in st.get("hint", ""), st)
        r = c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True,
                                              "ai_provider": "deepseek", "ai_api_key": "sk-test-key"})
        check("B2 打开云端 AI 设置成功", r.status_code == 200, r.text[:200])
        st = c.get("/api/v1/ask/status", params={"library_id": lib_id}).json()
        check("B3 云端就绪后默认引擎为 cloud", st.get("cloud_ready") is True and st.get("default_engine") == "cloud"
              and "deepseek" in st.get("cloud_label", ""), st)
        c.patch("/api/v1/settings", json={"ai_enabled": False})
        c.patch("/api/v1/settings", json={"vision_enabled": True, "vision_model": "qwen2.5vl:7b",
                                          "vision_base_url": "http://127.0.0.1:11434"})
        st = c.get("/api/v1/ask/status", params={"library_id": lib_id}).json()
        check("B4 云端关闭、本地视觉模型开启 → 本地就绪且默认 local",
              st.get("cloud_ready") is False and st.get("local_ready") is True and st.get("default_engine") == "local", st)
        # 敏感库：即使云端配置齐全，也不能用云端
        sec = c.post("/api/v1/libraries", json={"name": "问归墟敏感库", "mode": "sensitive"}).json()
        sec_id = (sec.get("library") or {}).get("library_id") or ""
        c.patch("/api/v1/settings", json={"ai_enabled": True})
        if sec_id:
            st2 = c.get("/api/v1/ask/status", params={"library_id": sec_id}).json()
            check("B5 敏感库禁止云端作答（cloud_ready=False 且原因提及敏感库）",
                  st2.get("cloud_ready") is False and "敏感库" in st2.get("cloud_reason", ""), st2)
        else:
            check("B5 敏感库创建（接口形态变化，跳过）", False, sec)

        # ---------- C 参数校验 ----------
        c.patch("/api/v1/settings", json={"ai_enabled": False})
        r = c.post("/api/v1/ask", json={"question": "", "library_id": lib_id})
        check("C1 空问题 400 question_required", r.status_code == 400 and _err(r) == "question_required", r.text[:200])
        r = c.post("/api/v1/ask", json={"question": "测试", "library_id": lib_id, "engine": "magic"})
        check("C2 非法 engine 400", r.status_code == 400, r.text[:200])
        r = c.post("/api/v1/ask", json={"question": "测试", "library_id": "lib_not_exist_xxx"})
        check("C3 库不存在 404 library_not_found", r.status_code == 404 and _err(r) == "library_not_found", r.text[:200])
        r = c.post("/api/v1/ask", json={"question": "测试", "library_id": lib_id, "scope": "items"})
        check("C4 scope=items 缺 item_ids 400", r.status_code == 400, r.text[:200])
        r = c.post("/api/v1/ask", json={"question": "字" * 2001, "library_id": lib_id})
        check("C5 问题超长 400", r.status_code == 400, r.text[:200])
        st = c.get("/api/v1/ask/status", params={"library_id": lib_id}).json()
        check("C6 本地仍就绪（后续走本地）", st.get("default_engine") == "local", st)

        # 建两条素材（本地引擎：不扣密级）
        it1 = c.post("/api/v1/items", json={"library_id": lib_id, "title": "精修验收标准",
                                            "body": "# 精修验收标准\n\n出图后按三步验收：先看主标题是否超过两行，再看卖点是否量化，最后检查细节锐度。\n",
                                            "category": "视觉规范", "topic": "验收", "tags": ["精修", "验收"]}).json()["item"]
        it2 = c.post("/api/v1/items", json={"library_id": lib_id, "title": "海报排版经验",
                                            "body": "海报排版要先定网格；精修验收标准里主标题最多两行，超出应缩短文案。\n",
                                            "category": "视觉规范", "topic": "排版", "tags": ["海报"]}).json()["item"]

        # ---------- D 本地模型作答 ----------
        calls = []

        def fake_local(vc, question, prompt):
            calls.append({"q": question, "prompt": prompt})
            return "精修验收标准分三步：主标题不超两行、卖点要量化、细节查锐度[1]。排版时先定网格[2]。"
        orig_local, orig_cloud = ask_svc._chat_local, ask_svc._chat_cloud
        ask_svc._chat_local = fake_local
        try:
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id})
            d = r.json()
            check("D1 本地作答 200", r.status_code == 200 and d.get("ok") is True, r.text[:240])
            check("D2 引擎为 local 且 label 含模型名", (d.get("engine") or {}).get("kind") == "local"
                  and "qwen2.5vl:7b" in (d.get("engine") or {}).get("label", ""), d.get("engine"))
            check("D3 本地检索命中并带引用", d.get("context_count", 0) >= 1 and len(d.get("citations") or []) == d.get("context_count"), d.get("citations"))
            check("D4 used_citations 解析出 [1] [2]", d.get("used_citations") == [1, 2], d.get("used_citations"))
            check("D5 notice 说明命中/发送/模型", "本地检索命中" in d.get("notice", "") and "发送给模型" in d.get("notice", ""), d.get("notice"))
            check("D6 本地作答不写云端台账", d.get("ledger") == "", d.get("ledger"))
            check("D7 提示词含【资料 1】编号、问题与引用要求",
                  calls and "【资料 1】" in calls[0]["prompt"] and "【问题】精修验收标准是什么" in calls[0]["prompt"]
                  and "引用时用 [编号] 标注" in calls[0]["prompt"], calls[:1])
            check("D8 未外发 withheld 为空", d.get("withheld") == [], d.get("withheld"))
            ans = d.get("answer") or ""
            check("D9 答案原文含引用标记", "[1]" in ans and "[2]" in ans, ans)

            # 指定条目范围
            r = c.post("/api/v1/ask", json={"question": "主标题两行", "library_id": lib_id,
                                            "scope": "items", "item_ids": [it1["id"]]})
            d2 = r.json()
            check("D10 scope=items 只在指定条目中检索", r.status_code == 200 and [x.get("item_id") for x in (d2.get("citations") or [])] == [it1["id"]], d2.get("citations"))
            check("D11 scope=items 回显 item_ids", d2.get("scope") == "items" and d2.get("item_ids") == [it1["id"]], d2.get("item_ids"))

            # 未命中：空库里没有任何候选 → 仅本地检索、不调用模型
            n0 = len(calls)
            empty_lib = c.post("/api/v1/libraries", json={"name": "空库", "mode": "standard"}).json()
            eid = (empty_lib.get("library") or {}).get("library_id") or ""
            if eid:
                r = c.post("/api/v1/ask", json={"question": "任意问题", "library_id": eid})
                de = r.json()
                check("D12 库里没有任何可发送资料 → 仅本地检索不调模型",
                      r.status_code == 200 and (de.get("engine") or {}).get("kind") == "retrieval"
                      and de.get("context_count") == 0 and de.get("citations") == [] and len(calls) == n0, de)
            else:
                check("D12 空库创建（接口形态变化，跳过）", False, empty_lib)

            # ---------- E 云端作答 ----------
            c.patch("/api/v1/settings", json={"ai_enabled": True})
            cloud_calls = []

            def fake_cloud(cfg, question, prompt, history, max_tokens=1400):
                cloud_calls.append({"cfg": dict(cfg), "q": question, "prompt": prompt, "history": history})
                return "```\n根据资料，主标题不得超两行【1】，卖点需量化[1]。\n```"
            ask_svc._chat_cloud = fake_cloud
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id,
                                            "history": [{"role": "user", "content": "上一问"}, {"role": "assistant", "content": "上一答"}]})
            dc = r.json()
            check("E1 云端作答 200 且引擎 cloud", r.status_code == 200 and (dc.get("engine") or {}).get("kind") == "cloud", r.text[:240])
            check("E2 云端透传 api_key/base_url/model 与历史消息",
                  cloud_calls and cloud_calls[0]["cfg"].get("api_key") == "sk-test-key"
                  and cloud_calls[0]["cfg"].get("base_url") == "https://api.deepseek.com"
                  and len(cloud_calls[0]["history"]) == 2, cloud_calls[:1])
            check("E3 答案归一化：【1】→[1] 且剥掉整段代码围栏", "【1】" not in dc.get("answer", "") and "```" not in dc.get("answer", "")
                  and "[1]" in dc.get("answer", ""), dc.get("answer"))
            check("E4 云端写入台账哈希", bool(dc.get("ledger")), dc.get("ledger"))
            check("E5 sent_items 与 citations 一致", len(dc.get("sent_items") or []) == len(dc.get("citations") or []) >= 1, dc.get("sent_items"))
            logs = c.get("/api/v1/logs", params={"limit": 20}).json().get("logs", [])
            check("E6 软件日志记录 ask_query", any(l.get("action") == "ask_query" for l in logs), [l.get("action") for l in logs][:8])

            # ---------- F 受保护 / 私密不外发 ----------
            core.mark_whitelist(it1["id"], reason="测试保护")
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id})
            dw = r.json()
            check("F1 云端模式下受保护条目被扣下（withheld 含 it1）",
                  r.status_code == 200 and any(w.get("item_id") == it1["id"] for w in (dw.get("withheld") or []))
                  and all(s.get("item_id") != it1["id"] for s in (dw.get("sent_items") or [])), dw.get("withheld"))
            check("F2 notice 写明未外发条数", "未外发" in dw.get("notice", ""), dw.get("notice"))
            # 两种未命中形态：a) 本库有命中但全是受保护条目 → 仅本地检索
            core.mark_whitelist(it2["id"], reason="测试保护")
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id,
                                            "scope": "items", "item_ids": [it1["id"], it2["id"]]})
            dr = r.json()
            check("F3 命中全部为受保护条目 → 退化为仅本地检索并说明原因",
                  (dr.get("engine") or {}).get("kind") == "retrieval" and len(dr.get("withheld") or []) == 2
                  and dr.get("context_count") == 0 and "不发送给云端" in dr.get("answer", ""), dr)
            # 本地模式不受限（protected 仍可用本地模型）
            ask_svc._chat_cloud = orig_cloud
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id, "engine": "local"})
            dl = r.json()
            check("F4 本地模型可用受保护条目（不外发）", r.status_code == 200 and (dl.get("engine") or {}).get("kind") == "local"
                  and dl.get("withheld") == [], dl.get("withheld"))
            core.clear_whitelist(it1["id"], new_security_level="public")
            core.clear_whitelist(it2["id"], new_security_level="public")

            # ---------- G 云端失败 ----------
            def boom_cloud(cfg, question, prompt, history, max_tokens=1400):
                raise RuntimeError("模拟网络中断")
            ask_svc._chat_cloud = boom_cloud
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id, "engine": "auto"})
            df = r.json()
            check("G1 auto 下云端失败自动回退本地", r.status_code == 200 and (df.get("engine") or {}).get("kind") == "local"
                  and (df.get("engine") or {}).get("fallback_from") == "cloud", df.get("engine"))
            check("G2 回退说明写进 notice", "云端失败已回退本地" in df.get("notice", ""), df.get("notice"))
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id, "engine": "cloud"})
            check("G3 显式 cloud 失败 → 502 ask_cloud_failed", r.status_code == 502 and _err(r) == "ask_cloud_failed", r.text[:200])

            # ---------- H 追加到条目 ----------
            r = c.post("/api/v1/ask/append", json={"item_id": it2["id"], "question": "精修验收标准是什么",
                                                   "answer": "三步验收：标题、卖点、锐度[1]。",
                                                   "sources": [{"item_id": it1["id"], "title": it1["title"]}]})
            da = r.json()
            check("H1 追加成功且版本 +1", r.status_code == 200 and da.get("version") == it2["version"] + 1, r.text[:240])
            body2 = core.get_item(it2["id"]).get("body") or ""
            check("H2 正文末尾含「问归墟补充」+ 问题 + 答案 + 参考条目",
                  "## 问归墟补充 ·" in body2 and "> 问题：精修验收标准是什么" in body2
                  and "三步验收：标题、卖点、锐度[1]。" in body2 and "**参考条目：**" in body2
                  and "《精修验收标准》" in body2, body2[-300:])
            check("H3 原有正文保留", "海报排版要先定网格" in body2, None)
            r = c.post("/api/v1/ask/append", json={"item_id": it2["id"], "answer": "   "})
            check("H4 空追加内容 400", r.status_code == 400, r.text[:200])
            item_ops.set_locked(core, it2["id"], True)
            r = c.post("/api/v1/ask/append", json={"item_id": it2["id"], "answer": "锁定后再追加"})
            check("H5 锁定条目追加 → 409 item_locked", r.status_code == 409 and _err(r) == "item_locked", r.text[:200])
            item_ops.set_locked(core, it2["id"], False)
            logs2 = c.get("/api/v1/logs", params={"limit": 30}).json().get("logs", [])
            check("H6 日志记录 ask_append", any(l.get("action") == "ask_append" for l in logs2), [l.get("action") for l in logs2][:8])

            # ---------- I 技能门控 ----------
            r = c.patch("/api/v1/skills/ask", json={"enabled": False})
            check("I1 停用问归墟技能成功", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id})
            check("I2 停用后问归墟 → 409 skill_disabled", r.status_code == 409 and _err(r) == "skill_disabled", r.text[:200])
            r = c.patch("/api/v1/skills/ask", json={"enabled": True})
            r = c.post("/api/v1/ask", json={"question": "精修验收标准是什么", "library_id": lib_id, "engine": "local"})
            check("I3 重新启用后恢复", r.status_code == 200, r.text[:200])
        finally:
            ask_svc._chat_local, ask_svc._chat_cloud = orig_local, orig_cloud
    finally:
        c.close()
        shutil.rmtree(data, ignore_errors=True)

    print("\n==== 问归墟 v0.24 测试：PASS %d / FAIL %d ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
