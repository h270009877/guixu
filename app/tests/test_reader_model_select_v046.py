# -*- coding: utf-8 -*-
"""归墟 阅读室 · 顶部「阅读模型」选择回归测试（2026-12-29）。

需求：阅读室顶部「云端就绪 / 本机就绪」位置提供模型选择，可选主程序已连接的全部大模型
（主 AI 云端文字模型 / 智能管家云端模型 / 本机 Ollama 已装模型 / 自动）。

覆盖：
  A 静态契约：服务端模型清单与切换函数、路由 GET /reader/models + POST /reader/model、
     resolve_engine / _mk_state / 跨书对照接入所选模型、前端下拉与切换、CSS 样式、node --check
  B 接口与行为：模型列表（云端 / 管家 / 本机已装 / 自动）、选择与落盘、校验与未知模型、日志、
     停用配置后自动回退 auto 且恢复后保留选择、resolve_engine 按所选模型走引擎、
     真实流水线用所选本机模型 / 管家云端模型、重生成用所选主云端模型、跨书对照用所选模型

运行：app/.venv/Scripts/python.exe app/tests/test_reader_model_select_v046.py
"""
import json
import os
import shutil
import subprocess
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
from services import ai_gateway as gw       # noqa: E402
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
    chapters = [{"title": "第一章 主图的第一秒", "text": ch1}, {"title": "第二章 详情页的节奏", "text": ch2}]
    full = "\n\n".join(c["text"] for c in chapters)
    return {"format": "txt", "format_label": "纯文本", "title": "视觉小书", "author": "",
            "chapters": chapters, "fulltext": full, "chars": len(full), "pages": 0, "ocr": False,
            "ocr_pages": 0, "chapters_count": 2, "warnings": [], "stats": {}}


def _fake_gen(system, user):
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉的小书", "genre": "设计", "themes": ["视觉"],
                           "structure": [{"part": "上篇", "chapters": [1, 2], "gist": "全"}],
                           "key_chapters": [1], "author_view": "", "glossary": []}, ensure_ascii=False)
    if "严谨的精读员" in system:
        return json.dumps({"gist": "讲了白底图第一秒", "points": [{"claim": "第一秒很关键", "quote": "白底图的第一秒决定点击率"}],
                           "cases": [], "quotes": [], "keywords": ["视觉"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本小书。\n\n## 一、核心内容总结\n\n"
                "白底图的第一秒决定点击率。讲主图与节奏。白底图的第一秒决定点击率。[第1章]\n\n"
                "## 二、主要结论与要点\n\n- **第一秒很关键**：「白底图的第一秒决定点击率」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 多看多练。[第2章]\n\n## 四、这本书对我的帮助\n\n- 有帮助。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做白底图**：按书里方法。\n\n"
                "## 六、金句与原文摘录\n\n- 「白底图的第一秒决定点击率」（第1章）\n\n## 七、存疑与异议\n\n- 无。\n")
    return "## 通用回答\n\n测试用。"


def main():
    # ------------------------------------------------------------ A 静态契约
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    router_py = open(os.path.join(SERVER, "routers", "reader.py"), encoding="utf-8").read()

    check("A1 服务端：模型选择持久化 / 解析标识 / 云端与本机模型清单 / 切换函数 / 状态返回选中项",
          all(k in reader_py for k in ("MODEL_SEL_REL = \"阅读室/模型选择.json\"", "def _parse_model_id",
                                       "def _cloud_cfg", "def _cloud_configured", "def _selected_valid",
                                       "def _effective_chat_cfg", "def _ollama_installed", "def _model_choices",
                                       "def list_models", "def set_model", "\"reader_model\"",
                                       "cloud:main:", "cloud:steward:", "/api/tags",
                                       "\"model_selected\": sel[\"id\"]", "def _av_for_selection",
                                       "def _auto_engine_for")), None)
    check("A2 服务端：引擎选择与调用链接入所选模型（resolve_engine / _mk_state / _used_engine_meta / 台账 / 跨书对照）",
          all(k in reader_py for k in ("def _used_engine_meta", "mc = _effective_chat_cfg(core, engine_kind)",
                                       "lcf = _effective_chat_cfg(core, \"local\")",
                                       "if sel[\"kind\"] == \"local\":", "\"model_label\": mc[\"label\"]",
                                       "\"provider\": state.get(\"ai_provider\")", "state.get(\"ai_base_url\")")), None)
    check("A3 路由：GET /api/v1/reader/models 与 POST /api/v1/reader/model",
          all(k in router_py for k in ('@router.get("/models")', '@router.post("/model")',
                                       "reader_svc.list_models", "reader_svc.set_model")), None)
    check("A4 前端 reader.js：加载模型列表 / 顶部「阅读模型」下拉 / 切换调用 / 刷新状态 / 就绪标签显示具体模型并标注当前使用",
          all(k in rjs for k in ("function modelSelectHtml(", "function ctxChips(", "function onModelChange(",
                                 "rd-chip-model", "rdModelSel", "阅读模型", "/reader/models", "/reader/model",
                                 "R.models", "selected_label", "x.note", "onchange = onModelChange",
                                 "ctxChips() + '", "云端就绪：", "本机就绪：", "当前使用", "is-cur")), None)
    check("A5 样式 v027.css：模型选择胶囊 + 下拉去原生边框 + 悬浮 / 聚焦高亮 + 当前使用徽标",
          all(k in css for k in (".rd-chip-model{", ".rd-chip-model:hover{", ".rd-chip-model:focus-within{",
                                 ".rd-chip-model .rd-model-k{", ".rd-chip-model select{", "appearance:none",
                                 "background-image:url(\"data:image/svg+xml",
                                 ".rd-chip.is-cur{", ".rd-chip .rd-cur{",
                                 ".rd-chips{display:flex;gap:6px;flex-wrap:wrap;align-items:center")), None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A6 node --check reader.js 语法正确", ok, None)
    else:
        check("A6 node --check（跳过：未安装 node）", True, "")

    # ------------------------------------------------------------ 夹具
    data = tempfile.mkdtemp(prefix="gx_reader_model_")
    core = Core(data)
    seed_if_empty(core)
    lib_id = core._registry().get("current_library_id")
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.patch("/api/v1/settings", json={
        "ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek",
        "ai_base_url": "https://api.deepseek.com", "ai_model": "deepseek-chat", "ai_api_key": "sk-main",
        "vision_enabled": True, "vision_base_url": "http://127.0.0.1:11434", "vision_model": "gemma3:12b",
        "steward_ai_enabled": True, "steward_ai_provider": "deepseek",
        "steward_ai_base_url": "https://api.deepseek.com", "steward_ai_model": "deepseek-reasoner",
        "steward_ai_api_key": "sk-steward",
    })
    assert r.status_code == 200, r.text[:300]

    orig_parse = rd.RP.parse_document
    orig_cloud, orig_local = rd._chat_cloud, rd._chat_local
    orig_ollama = rd._ollama_installed
    CALLS = []

    def fake_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
        CALLS.append({"who": "cloud", "model": ai_cfg.get("model"), "key": ai_cfg.get("api_key"),
                      "base": ai_cfg.get("base_url"), "sys": system})
        return _fake_gen(system, user)

    def fake_local(vc, system, user, max_tokens=1200):
        CALLS.append({"who": "local", "model": vc.get("vision_model"), "base": vc.get("vision_base_url"),
                      "sys": system})
        return _fake_gen(system, user)

    rd.RP.parse_document = lambda *a, **kw: parsed_payload()
    rd._chat_cloud = fake_cloud
    rd._chat_local = fake_local
    rd._ollama_installed = lambda c0: (True, [
        {"name": "gemma3:12b", "vision": True},
        {"name": "qwen3-vl:8b", "vision": True},
        {"name": "deepseek-r1:8b", "vision": False},
    ])

    def ledger_events():
        p = gw.ledger_path_of(core)
        evs = []
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.strip():
                        try:
                            evs.append(json.loads(line))
                        except Exception:  # noqa: BLE001
                            pass
        return evs

    def logs_text():
        for root, _dirs, files in os.walk(data):
            if "软件日志.jsonl" in files:
                return open(os.path.join(root, "软件日志.jsonl"), encoding="utf-8", errors="replace").read()
        return ""

    def post_model(mid, lib=None):
        body = {"model": mid}
        if lib:
            body["library_id"] = lib
        return c.post("/api/v1/reader/model", json=body)

    try:
        # ------------------------------------------------------------ B 模型列表
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("B1 初始状态：模型选中 auto，状态带 model_selected / model_label，默认引擎仍为 cloud",
              st.get("model_selected") == "auto" and "自动" in (st.get("model_label") or "")
              and st.get("default_engine") == "cloud" and st.get("cloud_ready") is True and st.get("local_ready") is True,
              [st.get("model_selected"), st.get("default_engine")])

        md = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
        ids = [m["id"] for m in md.get("models") or []]
        by_id = {m["id"]: m for m in md.get("models") or []}
        check("B2 模型列表 = 自动 + 主云端 + 管家云端 + 本机 Ollama 已装模型（按默认/视觉优先排序）",
              md.get("ok") is True and ids == ["auto", "cloud:main:deepseek-chat", "cloud:steward:deepseek-reasoner",
                                                "local:gemma3:12b", "local:qwen3-vl:8b", "local:deepseek-r1:8b"]
              and md.get("selected") == "auto" and md.get("default_engine") == "cloud", ids)
        m_main, m_stew = by_id.get("cloud:main:deepseek-chat", {}), by_id.get("cloud:steward:deepseek-reasoner", {})
        m_gem, m_qwen, m_ds = by_id.get("local:gemma3:12b", {}), by_id.get("local:qwen3-vl:8b", {}), by_id.get("local:deepseek-r1:8b", {})
        check("B3 选项信息正确：云端/管家/本机标签与来源、视觉标记、就绪状态、无多余提示",
              "deepseek-chat" in m_main.get("label", "") and m_main.get("kind") == "cloud"
              and m_main.get("source") == "main" and m_main.get("ready") is True and m_main.get("note") == ""
              and "智能管家" in m_stew.get("label", "") and "deepseek-reasoner" in m_stew.get("label", "")
              and m_stew.get("source") == "steward" and m_stew.get("ready") is True
              and m_gem.get("vision") is True and m_gem.get("installed") is True and m_gem.get("note") == ""
              and m_qwen.get("vision") is True and "（视觉）" in m_qwen.get("label", "")
              and m_ds.get("vision") is False and "（视觉）" not in m_ds.get("label", "")
              and m_qwen.get("note") == "" and m_ds.get("note") == "", [m_main, m_stew, m_qwen, m_ds])

        # ------------------------------------------------------------ B 选择与持久化
        r = post_model("local:qwen3-vl:8b", lib_id)
        d = r.json() if r.status_code == 200 else {}
        sel_path = os.path.join(core.root, "阅读室", "模型选择.json")
        saved = json.load(open(sel_path, encoding="utf-8")) if os.path.isfile(sel_path) else {}
        check("B4 选择本机模型：200 返回选中项 / 标签 / 刷新后的模型列表；落盘「阅读室/模型选择.json」；写 reader_model 日志",
              r.status_code == 200 and d.get("selected") == "local:qwen3-vl:8b"
              and "qwen3-vl:8b" in (d.get("selected_label") or "")
              and any(m.get("id") == "local:qwen3-vl:8b" for m in d.get("models") or [])
              and saved.get("model") == "local:qwen3-vl:8b" and bool(saved.get("updated_at"))
              and '"action": "reader_model"' in logs_text(), [r.status_code, d.get("selected"), saved])

        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        md2 = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
        check("B5 切换后状态同步：model_selected / model_label / local_label 都指向所选模型，默认引擎变为 local",
              st.get("model_selected") == "local:qwen3-vl:8b" and "qwen3-vl:8b" in (st.get("model_label") or "")
              and "qwen3-vl:8b" in (st.get("local_label") or "") and st.get("default_engine") == "local"
              and md2.get("selected") == "local:qwen3-vl:8b" and md2.get("default_engine") == "local",
              [st.get("model_selected"), st.get("default_engine"), st.get("local_label")])

        # resolve_engine：选本机时 auto 直接走本机；显式 cloud / local 仍按单本设置
        e = []
        for req, ac in (("auto", True), ("auto", False), ("cloud", True), ("local", False)):
            try:
                e.append(rd.resolve_engine(core, lib_id, req, ac)[0])
            except Exception as ex:  # noqa: BLE001
                e.append("ERR:" + getattr(ex, "code", str(ex)))
        check("B6 选本机模型：auto（允许云端）也走 local；auto 不允许云端→local；显式 cloud→cloud；显式 local→local",
              e == ["local", "local", "cloud", "local"], e)

        # ------------------------------------------------------------ B 校验
        bad_cases = [
            ("空 model", ""),
            ("未知标识", "nope"),
            ("主云端模型名不对", "cloud:main:other-model"),
            ("管家云端模型名不对", "cloud:steward:deepseek-chat"),
            ("本机模型名带空格", "local:bad model"),
        ]
        bad_res = []
        for nm, mid in bad_cases:
            rr = post_model(mid, lib_id)
            if not (rr.status_code == 400 and code_of(rr) == "bad_request"):
                bad_res.append((nm, rr.status_code, code_of(rr)))
        saved_after = json.load(open(sel_path, encoding="utf-8"))
        check("B7 非法选择全部 400 bad_request，且不覆盖已保存的有效选择",
              not bad_res and saved_after.get("model") == "local:qwen3-vl:8b", [bad_res, saved_after.get("model")])

        # ------------------------------------------------------------ B 配置停用后回退
        c.patch("/api/v1/settings", json={"vision_enabled": False})
        st_off = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        md_off = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
        r_off = post_model("local:gemma3:12b", lib_id)
        check("B8 停用本机模型：保存的本机选择自动回退 auto（不报错），列表不再出现本机模型，选本机被 400 拒绝",
              st_off.get("model_selected") == "auto" and st_off.get("default_engine") == "cloud"
              and all(not str(m.get("id")).startswith("local:") for m in md_off.get("models") or [])
              and r_off.status_code == 400 and code_of(r_off) == "bad_request",
              [st_off.get("model_selected"), [m.get("id") for m in md_off.get("models") or []], r_off.status_code])

        c.patch("/api/v1/settings", json={"vision_enabled": True})
        st_on = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("B9 重新启用本机模型：文件里的选择恢复生效（仍是 local:qwen3-vl:8b）",
              st_on.get("model_selected") == "local:qwen3-vl:8b" and st_on.get("default_engine") == "local",
              st_on.get("model_selected"))

        # ------------------------------------------------------------ B 真实流水线：本机所选模型
        CALLS.clear()
        r = c.post("/api/v1/reader/books", files={"file": ("模型本机书.txt", b"local model book body " * 20, "text/plain")},
                   data={"meta": json.dumps({"inline": True, "library_id": lib_id, "depth": "standard",
                                             "engine": "auto", "allow_cloud": True}, ensure_ascii=False)})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid_local = r.json()["book"]["id"]
        rd.process_book(core, bid_local)
        b1 = c.get("/api/v1/reader/books/" + bid_local).json()["book"]
        card1 = open(os.path.join(core.root, "阅读室", "草稿", bid_local, "card.html"), encoding="utf-8").read()
        check("B10 选本机 qwen3-vl:8b 后上传 engine=auto：流水线全部走本机 qwen3-vl:8b，不调云端、不写台账，读书卡标注该模型",
              b1.get("status") == "draft" and len(CALLS) >= 4 and all(x["who"] == "local" for x in CALLS)
              and all(x["model"] == "qwen3-vl:8b" for x in CALLS)
              and b1["engine"]["kind"] == "local" and b1["engine"]["model"] == "qwen3-vl:8b"
              and "qwen3-vl:8b" in b1["engine"]["label"] and b1.get("ledger") == ""
              and len(ledger_events()) == 0 and "qwen3-vl:8b" in card1,
              [b1.get("status"), len(CALLS), b1.get("engine"), b1.get("ledger")])

        # ------------------------------------------------------------ B 管家云端模型
        r = post_model("cloud:steward:deepseek-reasoner", lib_id)
        st_s = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        mc = rd._effective_chat_cfg(core, "cloud")
        check("B11 选择智能管家云端 deepseek-reasoner：状态标签与 effective 配置都用管家那套密钥 / 模型",
              r.status_code == 200 and st_s.get("model_selected") == "cloud:steward:deepseek-reasoner"
              and "智能管家" in (st_s.get("model_label") or "") and "deepseek-reasoner" in (st_s.get("cloud_label") or "")
              and st_s.get("default_engine") == "cloud"
              and mc["ai_cfg"]["model"] == "deepseek-reasoner" and mc["ai_cfg"]["api_key"] == "sk-steward"
              and mc["provider"] == "deepseek" and "智能管家" in mc["label"], [st_s.get("model_label"), mc["ai_cfg"]["model"]])

        CALLS.clear()
        l0 = len(ledger_events())
        r = c.post("/api/v1/reader/books", files={"file": ("模型管家书.txt", b"steward model book body " * 20, "text/plain")},
                   data={"meta": json.dumps({"inline": True, "library_id": lib_id, "depth": "standard",
                                             "engine": "auto", "allow_cloud": True}, ensure_ascii=False)})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid_cloud = r.json()["book"]["id"]
        rd.process_book(core, bid_cloud)
        b2 = c.get("/api/v1/reader/books/" + bid_cloud).json()["book"]
        new_led = [e for e in ledger_events()[l0:] if e.get("kind") == "reader_request"]
        check("B12 选管家云端模型后上传 engine=auto：流水线全部走云端 deepseek-reasoner（管家密钥），引擎与台账都记该模型",
              b2.get("status") == "draft" and len(CALLS) >= 4 and all(x["who"] == "cloud" for x in CALLS)
              and all(x["model"] == "deepseek-reasoner" and x["key"] == "sk-steward" for x in CALLS)
              and b2["engine"]["kind"] == "cloud" and b2["engine"]["provider"] == "deepseek"
              and b2["engine"]["model"] == "deepseek-reasoner" and "智能管家" in b2["engine"]["label"]
              and len(new_led) == 1 and new_led[0].get("provider") == "deepseek"
              and new_led[0].get("model") == "deepseek-reasoner" and str(b2.get("ledger") or "").startswith("sha256:"),
              [b2.get("status"), len(CALLS), b2.get("engine"), new_led[:1]])

        # ------------------------------------------------------------ B 主云端模型 + 重生成
        r = post_model("cloud:main:deepseek-chat", lib_id)
        st_m = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        CALLS.clear()
        rg = c.post("/api/v1/reader/books/%s/regenerate" % bid_cloud, json={"section": "tldr"})
        regen_cloud = [x for x in CALLS if x["who"] == "cloud"]
        check("B13 切回主云端 deepseek-chat：状态更新；重生成段落改用主云端模型与主密钥",
              r.status_code == 200 and st_m.get("model_selected") == "cloud:main:deepseek-chat"
              and "deepseek-chat" in (st_m.get("model_label") or "")
              and rg.status_code == 200 and len(regen_cloud) == 1
              and regen_cloud[0]["model"] == "deepseek-chat" and regen_cloud[0]["key"] == "sk-main",
              [r.status_code, st_m.get("model_selected"), rg.status_code, regen_cloud[:1]])

        # ------------------------------------------------------------ B 跨书对照用所选模型
        post_model("local:qwen3-vl:8b", lib_id)
        id1 = core.create_item(lib_id, "对照书甲", "这是一本讲电商视觉方法论的书。" * 12, category="阅读心得", topic="阅读", tags=["读书笔记"]).get("id")
        id2 = core.create_item(lib_id, "对照书乙", "这是另一本讲详情页节奏的书。" * 12, category="阅读心得", topic="阅读", tags=["读书笔记"]).get("id")
        CALLS.clear()
        l0 = len(ledger_events())
        cp = c.post("/api/v1/reader/compare", json={"item_ids": [id1, id2], "engine": "auto", "allow_cloud": True})
        cd = cp.json() if cp.status_code == 200 else {}
        check("B14 跨书对照 engine=auto 跟随所选本机模型：调用本机 qwen3-vl:8b、不写云端台账、返回引擎标注该模型",
              cp.status_code == 200 and cd.get("ok") is True and len(CALLS) == 1
              and CALLS[0]["who"] == "local" and CALLS[0]["model"] == "qwen3-vl:8b"
              and cd["engine"]["kind"] == "local" and "qwen3-vl:8b" in (cd["engine"].get("label") or "")
              and "qwen3-vl:8b" in (cd.get("notice") or "") and len(ledger_events()) == l0,
              [cp.status_code, CALLS[:1], cd.get("engine")])

        # ------------------------------------------------------------ B 切回自动
        r = post_model("auto", lib_id)
        st_a = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        e1, _ = rd.resolve_engine(core, lib_id, "auto", True)
        e2, _ = rd.resolve_engine(core, lib_id, "auto", False)
        check("B15 切回 auto：状态回到「自动选择」，auto+允许云端→cloud、auto+不允许云端→local，行为与改造前一致",
              r.status_code == 200 and st_a.get("model_selected") == "auto"
              and st_a.get("default_engine") == "cloud" and (e1, e2) == ("cloud", "local"),
              [r.status_code, st_a.get("model_selected"), e1, e2])
    finally:
        rd.RP.parse_document = orig_parse
        rd._chat_cloud, rd._chat_local = orig_cloud, orig_local
        rd._ollama_installed = orig_ollama
        shutil.rmtree(data, ignore_errors=True)

    print("=" * 60)
    print("合计 %d 项：通过 %d，失败 %d" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
