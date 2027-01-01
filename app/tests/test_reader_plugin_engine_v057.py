# -*- coding: utf-8 -*-
"""归墟 阅读室 · 插件引擎 books-kb 接入回归测试（v0.57，2026-12-30）。

需求：把 4 个 MIT 技能加进 plugins/books-kb，并在阅读室「电子书分析引擎」下拉里加插件选项；
确认方案：① 下拉 1 个合并选项（内部走完 4 步）② 顶部「阅读模型」也加 ③ 技能中心挂 4 张卡。

覆盖：
  A 静态契约：服务端常量/函数、路由 /pack、reader.js 两处引擎下拉 + 顶部模型下拉 + 提示/胶囊/知识包预览、
    v027.css 样式、技能中心 4 张卡、插件清单与四技能/许可证文件、node --check
  B 列表与选择：status 的插件字段、/reader/models 的 plugins（models 保持原样）、POST /reader/model 选插件、
    非法插件 400、插件缺失时自动回退 auto 且不再列出
  C 流水线（engine=plugin:books_kb）：走云端模型 + 写出知识包 5 个文件 + 断点 done + 回验统计 + SKILL.md 内容 +
    章节文件锚点/未核验降级 + 知识包预览接口 /pack + 非法 engine 400
  D 断点续跑：把断点退回第 1 章并删掉第 2 章缓存 → 继续读只重读第 2 章（缓存命中），断点/回验恢复完整
  E 回退：插件目录不可用 → 上传不报死错、流水线按云端跑完、warnings 写回退原因、plugin 为空、/pack 404
  F 顶部选插件：上传 engine=auto 也走插件流程；切回 auto 后不再走插件

运行：app/.venv/Scripts/python.exe app/tests/test_reader_plugin_engine_v057.py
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
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
PLUGIN = os.path.join(ROOT, "plugins", "books-kb")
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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:360]) if (extra and not cond) else ""))


def code_of(r):
    try:
        return (r.json() or {}).get("error", {}).get("code", "")
    except Exception:  # noqa: BLE001
        return ""


CH1 = ("第一章 主图的第一秒\n\n"
       "白底图的第一秒决定点击率。主图要在一秒内说清卖点。\n\n"
       "详情页的节奏比信息量更重要。")
CH2 = "第二章 详情页的节奏\n\n详情页不是信息越多越好，而是节奏。"


def parsed_payload():
    chapters = [{"title": "第一章 主图的第一秒", "text": CH1}, {"title": "第二章 详情页的节奏", "text": CH2}]
    full = "\n\n".join(c["text"] for c in chapters)
    return {"format": "txt", "format_label": "纯文本", "title": "视觉小书", "author": "测试作者",
            "chapters": chapters, "fulltext": full, "chars": len(full), "pages": 0, "ocr": False,
            "ocr_pages": 0, "chapters_count": 2, "warnings": [], "stats": {}}


def _fake_gen(system, user):
    """假模型：骨架 / 章节卡（含 2 处核不上的假引文）/ 成稿。"""
    if "图书拆解专家" in system:
        return json.dumps({"one_line": "一本讲电商视觉的小书", "genre": "设计", "themes": ["视觉", "详情页"],
                           "structure": [{"part": "上篇", "chapters": [1, 2], "gist": "全"}],
                           "key_chapters": [1], "author_view": "",
                           "glossary": [{"term": "白底图", "meaning": "纯白背景的商品主图"}]}, ensure_ascii=False)
    if "严谨的精读员" in system:
        if "详情页不是信息越多越好" in user:
            return json.dumps({"gist": "详情页靠节奏",
                               "points": [{"claim": "节奏比信息量重要", "quote": "详情页不是信息越多越好，而是节奏"},
                                          {"claim": "每屏都要放满卖点", "quote": "详情页每屏都要放满卖点"}],   # 核不上
                               "cases": [], "quotes": ["详情页不是信息越多越好，而是节奏"],
                               "keywords": ["节奏"]}, ensure_ascii=False)
        return json.dumps({"gist": "主图第一秒决定点击率",
                           "points": [{"claim": "第一秒很关键", "quote": "白底图的第一秒决定点击率"},
                                      {"claim": "节奏比信息量重要", "quote": "详情页的节奏，比信息量更重要"}],  # 只差标点 → 核上
                           "cases": ["某家电主图改白底后点击率提升"],
                           "quotes": ["主图要在一秒内说清卖点", "这句不是原文里的话"],                      # 第 2 句核不上
                           "keywords": ["白底图", "点击率"]}, ensure_ascii=False)
    if "前半部分" in system:
        return ("## 一句话读懂\n\n一本讲电商视觉的小书。\n\n## 一、核心内容总结\n\n"
                "白底图的第一秒决定点击率。讲主图与节奏。[第1章]\n\n"
                "## 二、主要结论与要点\n\n- **第一秒很关键**：「白底图的第一秒决定点击率」\n")
    if "后半部分" in system:
        return ("## 三、读书心得\n\n- 多看多练。[第2章]\n\n## 四、这本书对我的帮助\n\n- 有帮助。[第1章]\n\n"
                "## 五、马上能做的 3 件事\n\n1. **重做白底图**：按书里方法重拍。\n\n"
                "## 六、金句与原文摘录\n\n- 「主图要在一秒内说清卖点」（第1章）\n\n## 七、存疑与异议\n\n- 无。\n")
    return "## 通用回答\n\n测试用。"


def main():
    # ------------------------------------------------------------ A 静态契约
    reader_py = open(os.path.join(SERVER, "services", "reader.py"), encoding="utf-8").read()
    router_py = open(os.path.join(SERVER, "routers", "reader.py"), encoding="utf-8").read()
    skills_py = open(os.path.join(SERVER, "services", "skills.py"), encoding="utf-8").read()
    rjs = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
    css = open(os.path.join(WEB, "v027.css"), encoding="utf-8").read()

    check("A1 服务端：插件常量 / 自检 / 加载 / 选项 / 流水线挂钩 / 知识包预览齐全",
          all(k in reader_py for k in ('BOOKS_KB_ENGINE = "plugin:books_kb"', "def books_kb_info(", "def books_kb_module(",
                                       "def plugin_choices(", "def _plugin_begin(", "def _plugin_unit(", "def _plugin_finish(",
                                       "def get_pack(", "def _auto_resolve(", "plugin=plugin_meta or {}",
                                       '"plugins": plugins', "plugin_fallback", "BOOKS_KB_ENGINE)")), None)
    check("A2 路由：GET /api/v1/reader/books/{book_id}/pack",
          all(k in router_py for k in ('@router.get("/books/{book_id}/pack")', "reader_svc.get_pack")), None)
    check("A3 前端：两处阅读引擎下拉走 engineOptsHtml（含插件分组）+ 顶部模型下拉加插件项 + 插件胶囊 + 知识包条与预览",
          all(k in rjs for k in ("function engineOptsHtml(", "function pluginOptsHtml(", "function modelOptsHtml(",
                                 "engineOptsHtml('auto')", "engineOptsHtml(curEngine)", "plugin:books_kb",
                                 "插件引擎 · 电子书分析智能体", "插件 · 书→可检索知识（Book-Skill 知识化）",
                                 "st.plugin_ready", "rd-chip plugin", "plugin_chip", "function pluginHtml(",
                                 "rdPackBtn", "async function openPack(", "/pack'", "plugins: d.plugins",
                                 "upHint(engSel.value)", "插件引擎不可用")), None)
    check("A4 样式：插件胶囊 / 知识包条 / 预览代码块",
          all(k in css for k in (".rd-chip.plugin{", ".rd-chip.plugin.is-cur{", ".rd-plugin{", ".rd-plugin-h{",
                                 ".rd-plugin-l{", ".rd-pack-pre{")), None)
    check("A5 技能中心：4 张 books-kb 能力卡 + 依赖自检 + 试跑 + 上游/许可标注",
          all(k in skills_py for k in ('"id": "book_to_skill"', '"id": "page_reader"', '"id": "faithful_verify"',
                                       '"id": "cited_qa"', "BOOKS_KB_SKILL_IDS", '"plugin": "plugins/books-kb"',
                                       "def _trial_books_kb(", "virgiliojr94/book-to-skill（MIT）",
                                       "echohive42/AI-reads-books-page-by-page（MIT）", "bookleme/bookleme（MIT）",
                                       "Jatin-Roopchandani/LORE（MIT）")), None)
    man = json.load(open(os.path.join(PLUGIN, "plugin.json"), encoding="utf-8"))
    check("A6 插件包：清单 id/value/四步齐全 + 四份 SKILL.md + LICENSE 原文 + 引擎入口 + README",
          man.get("id") == "books_kb" and (man.get("engine") or {}).get("value") == "plugin:books_kb"
          and len(man.get("steps") or []) == 4
          and all(os.path.isfile(os.path.join(PLUGIN, "skills", d, "SKILL.md"))
                  for d in ("book-to-skill", "page-reader", "faithful-verify", "cited-qa"))
          and all(os.path.isfile(os.path.join(PLUGIN, "LICENSES", f))
                  for f in ("UPSTREAM.md", "MIT-book-to-skill.txt", "MIT-AI-reads-books-page-by-page.txt",
                            "MIT-bookleme.txt", "MIT-LORE.txt"))
          and os.path.isfile(os.path.join(PLUGIN, "engine", "books_kb.py"))
          and os.path.isfile(os.path.join(PLUGIN, "README.md"))
          and os.path.isfile(os.path.join(PLUGIN, "tests", "test_books_kb_engine.py")), None)
    node = shutil.which("node")
    if node:
        ok = subprocess.run([node, "--check", os.path.join(WEB, "reader.js")], capture_output=True).returncode == 0
        check("A7 node --check reader.js 语法正确", ok, None)
    else:
        check("A7 node --check（跳过：未安装 node）", True, "")

    # ------------------------------------------------------------ 夹具
    data = tempfile.mkdtemp(prefix="gx_reader_plugin_")
    core = Core(data)
    seed_if_empty(core)
    lib_id = core._registry().get("current_library_id")
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.patch("/api/v1/settings", json={
        "ai_enabled": True, "outbound_enabled": True, "ai_provider": "deepseek",
        "ai_base_url": "https://api.deepseek.com", "ai_model": "deepseek-chat", "ai_api_key": "sk-main",
    })
    assert r.status_code == 200, r.text[:300]

    orig_parse = rd.RP.parse_document
    orig_cloud, orig_local = rd._chat_cloud, rd._chat_local
    CALLS = []

    def fake_cloud(ai_cfg, system, user, max_tokens=3000, json_mode=False):
        CALLS.append({"who": "cloud", "model": ai_cfg.get("model"), "sys": system})
        return _fake_gen(system, user)

    def fake_local(vc, system, user, max_tokens=1200):
        CALLS.append({"who": "local", "model": vc.get("vision_model"), "sys": system})
        return _fake_gen(system, user)

    rd.RP.parse_document = lambda *a, **kw: parsed_payload()
    rd._chat_cloud = fake_cloud
    rd._chat_local = fake_local

    def upload(name, meta, body=None):
        return c.post("/api/v1/reader/books",
                      files={"file": (name, body or (name + " unique body " * 20).encode("utf-8"), "text/plain")},
                      data={"meta": json.dumps(dict({"inline": True, "library_id": lib_id, "depth": "standard"},
                                                    **meta), ensure_ascii=False)})

    def draft_dir(bid):
        return os.path.join(core.root, "阅读室", "草稿", bid)

    try:
        # ------------------------------------------------------------ B 列表与选择
        st = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("B1 status 带插件字段：plugin_ready / plugin_chip / plugin_version / plugin_engine，默认未选插件",
              st.get("plugin_ready") is True and st.get("plugin_chip") == "插件就绪：books-kb v0.1.0"
              and st.get("plugin_version") == "0.1.0" and st.get("plugin_engine") == "plugin:books_kb"
              and st.get("plugin_id") == "books_kb" and st.get("model_plugin") == ""
              and st.get("model_selected") == "auto" and st.get("default_engine") == "cloud",
              [st.get("plugin_ready"), st.get("plugin_chip"), st.get("model_selected"), st.get("default_engine")])

        md = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
        ids = [m["id"] for m in md.get("models") or []]
        plugs = md.get("plugins") or []
        check("B2 /reader/models：models 仍是 auto + 云端（不混入插件）；plugins 单独给出 plugin:books_kb",
              ids == ["auto", "cloud:main:deepseek-chat"] and len(plugs) == 1
              and plugs[0]["id"] == "plugin:books_kb" and plugs[0]["kind"] == "plugin"
              and plugs[0]["label"] == "插件 · 书→可检索知识（Book-Skill 知识化）" and plugs[0]["ready"] is True
              and plugs[0]["version"] == "0.1.0", [ids, plugs])

        r = c.post("/api/v1/reader/model", json={"model": "plugin:books_kb", "library_id": lib_id})
        d = r.json() if r.status_code == 200 else {}
        saved = json.load(open(os.path.join(core.root, "阅读室", "模型选择.json"), encoding="utf-8"))
        check("B3 POST /reader/model 选插件：200，selected/selected_label/plugins 都对，落盘，日志写 reader_model",
              r.status_code == 200 and d.get("selected") == "plugin:books_kb"
              and "书→可检索知识" in (d.get("selected_label") or "")
              and any(p.get("id") == "plugin:books_kb" for p in d.get("plugins") or [])
              and saved.get("model") == "plugin:books_kb"
              and '"action": "reader_model"' in _logs_text(data), [r.status_code, d.get("selected"), saved])

        st_p = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        md_p = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
        check("B4 选插件后状态：model_selected=plugin:books_kb / model_plugin=books_kb / 默认通道仍是云端 / 列表回显选中",
              st_p.get("model_selected") == "plugin:books_kb" and st_p.get("model_plugin") == "books_kb"
              and "插件" in (st_p.get("model_label") or "") and st_p.get("default_engine") == "cloud"
              and md_p.get("selected") == "plugin:books_kb"
              and "书→可检索知识" in (md_p.get("selected_label") or ""),
              [st_p.get("model_selected"), st_p.get("model_plugin"), md_p.get("selected")])

        r_bad = c.post("/api/v1/reader/model", json={"model": "plugin:unknown"})
        check("B5 未知插件标识 400 bad_request，且不覆盖已保存选择",
              r_bad.status_code == 400 and code_of(r_bad) == "bad_request"
              and json.load(open(os.path.join(core.root, "阅读室", "模型选择.json"), encoding="utf-8")).get("model") == "plugin:books_kb",
              [r_bad.status_code, code_of(r_bad)])

        # 切回 auto，后面用显式 engine 测流水线
        r = c.post("/api/v1/reader/model", json={"model": "auto", "library_id": lib_id})
        st_a = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
        check("B6 切回 auto：model_plugin 清空，默认引擎仍云端",
              r.status_code == 200 and st_a.get("model_selected") == "auto" and st_a.get("model_plugin") == ""
              and st_a.get("default_engine") == "cloud", [r.status_code, st_a.get("model_selected"), st_a.get("model_plugin")])

        # ------------------------------------------------------------ C 流水线：engine=plugin:books_kb
        CALLS.clear()
        r = upload("插件引擎书.txt", {"engine": "plugin:books_kb", "allow_cloud": True})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid = r.json()["book"]["id"]
        rd.process_book(core, bid)
        b = c.get("/api/v1/reader/books/" + bid).json()["book"]
        p = b.get("plugin") or {}
        ddir = draft_dir(bid)
        paths = [f["path"] for f in ((p.get("pack") or {}).get("files") or [])]
        want_paths = ["chapters/001-第一章 主图的第一秒.md", "chapters/002-第二章 详情页的节奏.md",
                      "glossary.md", "patterns.md", "cheatsheet.md", "SKILL.md"]
        check("C1 读完：草稿入库，plugin.id=books_kb，知识包 6 个文件（2 章 + 3 张表 + SKILL.md），全走云端模型（骨架 1 + 章节卡 2 + 成稿 2 + 补段 1）",
              b.get("status") == "draft" and p.get("id") == "books_kb" and p.get("version") == "0.1.0"
              and paths == want_paths and len(CALLS) == 6 and all(x["who"] == "cloud" for x in CALLS)
              and len([x for x in CALLS if "严谨的精读员" in x["sys"]]) == 2,
              [b.get("status"), p.get("id"), paths, len(CALLS), [x["sys"][:12] for x in CALLS]])
        disk = {rel: os.path.isfile(os.path.join(ddir, *rel.split("/"))) for rel in want_paths}
        ck = json.load(open(os.path.join(ddir, "reading-checkpoint.json"), encoding="utf-8"))
        check("C2 文件真写到 阅读室/草稿/<id>/ 下；断点 stage=done、2/2 段、read_until=2、无上锁章节",
              all(disk.values()) and ck.get("schema") == "guixu.books-kb.checkpoint@1"
              and ck.get("stage") == "done" and ck.get("units_done") == 2 and ck.get("units_total") == 2
              and ck.get("read_until") == 2 and ck.get("book_id") == bid
              and (p.get("checkpoint") or {}).get("locked") == []
              and (p.get("checkpoint") or {}).get("read_until") == 2, [disk, {k: ck.get(k) for k in ("stage", "units_done", "read_until")}])

        f = p.get("faithful") or {}
        check("C3 引文回验：7 处引文（4 论点引文 + 3 金句），5 处核上、2 处未核验，比例 0.714",
              f.get("total") == 7 and f.get("ok") == 5 and f.get("unverified_count") == 2 and f.get("rate") == 0.714
              and sorted(x["quote"] for x in (f.get("unverified") or [])) == sorted(["详情页每屏都要放满卖点", "这句不是原文里的话"]),
              f)
        skill_md = open(os.path.join(ddir, "SKILL.md"), encoding="utf-8").read()
        check("C4 SKILL.md：frontmatter + 章节索引链接 + 防剧透（已读至第 2 章 / 已读到最后一章）+ 回验 5/7 + 文件清单",
              "engine: books_kb" in skill_md and "engine_version: 0.1.0" in skill_md
              and "[第 1 章 第一章 主图的第一秒](chapters/001-第一章 主图的第一秒.md)" in skill_md
              and "[第 2 章 第二章 详情页的节奏](chapters/002-第二章 详情页的节奏.md)" in skill_md
              and "已读至：第 2 章（共 2 章）" in skill_md and "已上锁：无（已读到最后一章）" in skill_md
              and "共 7 处引文" in skill_md and "**5 处**可在原文逐字核对" in skill_md and "**2 处未核验**" in skill_md
              and "`reading-checkpoint.json`" in skill_md, skill_md[:500])
        ch1_md = open(os.path.join(ddir, "chapters", "001-第一章 主图的第一秒.md"), encoding="utf-8").read()
        check("C5 第 1 章章节文件：核上的带（第1章·第2段 / 第3段）锚点；假引文降级标「（未核验）」",
              "✓ 原文依据（第1章·第2段）" in ch1_md and "✓ 原文依据（第1章·第3段）" in ch1_md
              and "「这句不是原文里的话」（未核验：原文第 1 章没找到这句，疑似改写）" in ch1_md,
              ch1_md[:400])
        pat = open(os.path.join(ddir, "patterns.md"), encoding="utf-8").read()
        gl = open(os.path.join(ddir, "glossary.md"), encoding="utf-8").read()
        cs = open(os.path.join(ddir, "cheatsheet.md"), encoding="utf-8").read()
        check("C6 patterns / glossary / cheatsheet：已核验与未核验分节；术语带章节；速查表含金句与马上能做",
              "## 一、可照着做的模式（引文已回查原文）" in pat and "## 二、待核对的说法（未核验 / 没给直接引文）" in pat
              and "**第一秒很关键** —— 原文「白底图的第一秒决定点击率」✓ 原文依据（第1章·第2段）" in pat
              and "**每屏都要放满卖点**（第2章）—— 引文「详情页每屏都要放满卖点」未能在原文逐字核对" in pat
              and "| 白底图 | 纯白背景的商品主图 | 第 1 章 |" in gl and "**点击率**：第 1 章" in gl
              and "## 未核验要点（用前请回原文确认）" in cs and "## 马上能做（摘自读后稿" in cs
              and "「主图要在一秒内说清卖点」✓ 原文依据（第1章·第2段）" in cs, [pat[:200], gl[:200], cs[:200]])
        eng_v = b.get("engine") or {}
        check("C7 书上的引擎记录：kind=cloud、模型 deepseek-chat、plugin 子对象（books-kb）、无 plugin_fallback",
              eng_v.get("kind") == "cloud" and eng_v.get("model") == "deepseek-chat"
              and (eng_v.get("plugin") or {}).get("id") == "books_kb"
              and (eng_v.get("plugin") or {}).get("label") == "插件引擎 · 书→可检索知识（books-kb）"
              and not eng_v.get("plugin_fallback"), eng_v)

        pk = c.get("/api/v1/reader/books/%s/pack" % bid)
        pkd = pk.json() if pk.status_code == 200 else {}
        check("C8 GET /books/<id>/pack：200，返回 6 个文件清单 + SKILL.md 正文 + 2 个章节正文 + 回验与断点",
              pk.status_code == 200 and len(pkd.get("files") or []) == 6
              and "可检索知识包" in (pkd.get("skill_md") or "") and len(pkd.get("chapters") or []) == 2
              and (pkd.get("faithful") or {}).get("total") == 7
              and (pkd.get("plugin") or {}).get("version") == "0.1.0"
              and (pkd.get("checkpoint") or {}).get("stage") == "done", [pk.status_code, len(pkd.get("files") or []), len(pkd.get("chapters") or [])])

        r_badeng = c.patch("/api/v1/reader/books/%s" % bid, json={"engine": "plugin:nope"})
        check("C9 PATCH 非法 engine 400 bad_request；engine 仍保持 plugin:books_kb",
              r_badeng.status_code == 400 and code_of(r_badeng) == "bad_request"
              and c.get("/api/v1/reader/books/" + bid).json()["book"].get("engine_requested") == "plugin:books_kb",
              [r_badeng.status_code, code_of(r_badeng)])

        # ------------------------------------------------------------ D 断点续跑
        ckp = os.path.join(ddir, "reading-checkpoint.json")
        ck2 = json.load(open(ckp, encoding="utf-8"))
        ck2["units"] = {"1:0": ck2["units"]["1:0"]}
        ck2["units_done"] = 1
        ck2["read_until"] = 1
        ck2["stage"] = "cards"
        with open(ckp, "w", encoding="utf-8") as fh:
            json.dump(ck2, fh, ensure_ascii=False)
        os.remove(os.path.join(ddir, "cards", "002.json"))
        CALLS.clear()
        rr = rd.restart_book(core, bid, {"fresh": False})
        rd.process_book(core, bid)
        b2 = c.get("/api/v1/reader/books/" + bid).json()["book"]
        card_calls = [x for x in CALLS if "严谨的精读员" in x["sys"]]
        ck3 = json.load(open(ckp, encoding="utf-8"))
        check("D1 断点退回第 1 章 + 删第 2 章缓存后「继续读」：只重读第 2 章（第 1 章命中缓存，共 5 次调用），断点恢复到 2/2、read_until=2、回验仍 5/7",
              rr.get("ok") is True and b2.get("status") == "draft" and len(card_calls) == 1
              and len(CALLS) == 5 and ck3.get("units_done") == 2 and ck3.get("read_until") == 2
              and ck3.get("stage") == "done" and (b2.get("plugin") or {}).get("faithful", {}).get("total") == 7
              and (b2.get("plugin") or {}).get("faithful", {}).get("ok") == 5,
              [b2.get("status"), len(card_calls), len(CALLS), ck3.get("units_done"), ck3.get("read_until")])
        check("D2 续读日志写了 reader_plugin_resume（断点续跑有据可查）",
              '"action": "reader_plugin_resume"' in _logs_text(data), None)

        # ------------------------------------------------------------ E 插件缺失 → 回退
        old_env = os.environ.get("GX_BOOKS_KB_DIR")
        os.environ["GX_BOOKS_KB_DIR"] = os.path.join(data, "no_such_plugin_dir")
        try:
            st_off = c.get("/api/v1/reader/status", params={"library_id": lib_id}).json()
            md_off = c.get("/api/v1/reader/models", params={"library_id": lib_id}).json()
            r_m = c.post("/api/v1/reader/model", json={"model": "plugin:books_kb"})
            check("E1 插件目录不存在：status plugin_ready=False / chip 未就绪 / plugins 为空 / 选插件 400",
                  st_off.get("plugin_ready") is False and st_off.get("plugin_chip") == "插件未就绪"
                  and "插件目录不存在" in (st_off.get("plugin_note") or "")
                  and (md_off.get("plugins") or []) == []
                  and r_m.status_code == 400 and code_of(r_m) == "bad_request",
                  [st_off.get("plugin_ready"), st_off.get("plugin_chip"), md_off.get("plugins"), r_m.status_code])
            CALLS.clear()
            r_fb = upload("回退书.txt", {"engine": "plugin:books_kb", "allow_cloud": True}, body=b"fallback book " * 30)
            check("E2 插件缺失时上传 engine=plugin:books_kb 不报错（201），resolve_engine 给出回退原因",
                  r_fb.status_code == 201, [r_fb.status_code, r_fb.text[:200]])
            bid_fb = r_fb.json()["book"]["id"]
            ek, av_fb = rd.resolve_engine(core, lib_id, "plugin:books_kb", True)
            rd.process_book(core, bid_fb)
            b3 = c.get("/api/v1/reader/books/" + bid_fb).json()["book"]
            warn = " ".join(b3.get("warnings") or [])
            check("E3 回退后照云端引擎读完（status=draft），warnings 写明回退原因，plugin 为空、engine 记 plugin_fallback",
                  ek == "cloud" and "插件目录不存在" in (av_fb.get("plugin_fallback") or "")
                  and b3.get("status") == "draft" and "插件引擎不可用" in warn and "已自动回退到云端引擎" in warn
                  and (b3.get("plugin") or {}) == {}
                  and (b3.get("engine") or {}).get("kind") == "cloud"
                  and "插件目录不存在" in ((b3.get("engine") or {}).get("plugin_fallback") or ""),
                  [ek, b3.get("status"), warn, b3.get("plugin"), (b3.get("engine") or {}).get("plugin_fallback")])
            pk_fb = c.get("/api/v1/reader/books/%s/pack" % bid_fb)
            check("E4 没有知识包的书请求 /pack → 404 pack_not_found",
                  pk_fb.status_code == 404 and code_of(pk_fb) == "pack_not_found", [pk_fb.status_code, code_of(pk_fb)])
            check("E5 回退有日志 reader_plugin_fallback", '"action": "reader_plugin_fallback"' in _logs_text(data), None)
        finally:
            if old_env is None:
                os.environ.pop("GX_BOOKS_KB_DIR", None)
            else:
                os.environ["GX_BOOKS_KB_DIR"] = old_env

        # ------------------------------------------------------------ F 顶部选插件 → 自动也走插件
        r = c.post("/api/v1/reader/model", json={"model": "plugin:books_kb", "library_id": lib_id})
        CALLS.clear()
        r = upload("顶部插件书.txt", {"engine": "auto", "allow_cloud": True}, body=b"top plugin book " * 30)
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid2 = r.json()["book"]["id"]
        rd.process_book(core, bid2)
        b4 = c.get("/api/v1/reader/books/" + bid2).json()["book"]
        p4 = b4.get("plugin") or {}
        check("F1 顶部选插件 + 上传选 auto：同样走插件流程（知识包 + 回验 + 断点），生成模型仍是云端 deepseek-chat",
              r.status_code == 201 and b4.get("status") == "draft" and p4.get("id") == "books_kb"
              and len((p4.get("pack") or {}).get("files") or []) == 6
              and (p4.get("faithful") or {}).get("total") == 7
              and (b4.get("engine") or {}).get("model") == "deepseek-chat"
              and (b4.get("engine") or {}).get("plugin", {}).get("id") == "books_kb",
              [b4.get("status"), p4.get("id"), (b4.get("engine") or {}).get("model")])

        r = c.post("/api/v1/reader/model", json={"model": "auto", "library_id": lib_id})
        CALLS.clear()
        r = upload("普通书.txt", {"engine": "auto", "allow_cloud": True}, body=b"plain book " * 30)
        assert r.status_code == 201, (r.status_code, r.text[:300])
        bid3 = r.json()["book"]["id"]
        rd.process_book(core, bid3)
        b5 = c.get("/api/v1/reader/books/" + bid3).json()["book"]
        check("F2 切回 auto 后普通上传：不生成知识包（plugin 为空），行为与改造前一致",
              r.status_code == 201 and b5.get("status") == "draft" and (b5.get("plugin") or {}) == {}
              and not (b5.get("engine") or {}).get("plugin")
              and not os.path.isfile(os.path.join(draft_dir(bid3), "SKILL.md")),
              [b5.get("status"), b5.get("plugin"), (b5.get("engine") or {}).get("plugin")])
    finally:
        rd.RP.parse_document = orig_parse
        rd._chat_cloud, rd._chat_local = orig_cloud, orig_local
        shutil.rmtree(data, ignore_errors=True)

    print("=" * 60)
    print("合计 %d 项：通过 %d，失败 %d" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


def _logs_text(data_dir):
    for root, _dirs, files in os.walk(data_dir):
        if "软件日志.jsonl" in files:
            try:
                return open(os.path.join(root, "软件日志.jsonl"), encoding="utf-8", errors="replace").read()
            except OSError:
                return ""
    return ""


if __name__ == "__main__":
    main()
