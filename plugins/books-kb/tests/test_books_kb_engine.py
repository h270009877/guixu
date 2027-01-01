# -*- coding: utf-8 -*-
"""plugins/books-kb 引擎单测（不启动归墟服务、不联网、只用标准库）。

覆盖：
  A 模块常量与入口齐全（与 plugin.json 的 engine.value 对齐）
  B 引用锚定：段落切分 / 段锚点 / 引文归一化核对（标点差异算核上、改写算未核验）
  C 断点续跑：新鲜断点 / 读一段记一段 / 失败段保留 / read_until / 重载 / 换书重置 / done
  D 结论回验：verify_cards 统计与明细（points[].quote 与 quotes[] 都核）
  E 知识包：build_pack 写出 SKILL.md / chapters/*.md / glossary.md / patterns.md / cheatsheet.md，
    未核验引文降级标「（未核验）」、防剧透上锁章节、重跑清旧章节文件

运行：app/.venv/Scripts/python.exe plugins/books-kb/tests/test_books_kb_engine.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.normpath(os.path.join(HERE, ".."))
ENGINE_PATH = os.path.join(PLUGIN_DIR, "engine", "books_kb.py")

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def load_engine():
    spec = importlib.util.spec_from_file_location("books_kb_under_test", ENGINE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CH1 = "第一章 主图的第一秒\n\n白底图的第一秒决定点击率。主图要在一秒内说清卖点。\n\n详情页的节奏比信息量更重要。"
CH2 = "第二章 详情页的节奏\n\n详情页不是信息越多越好，而是节奏。"

CHAPTERS = [{"title": "第一章 主图的第一秒", "text": CH1},
            {"title": "第二章 详情页的节奏", "text": CH2}]

CARD_1 = {
    "chapter": 1, "title": "第一章 主图的第一秒", "part": 0, "parts": 1,
    "gist": "主图第一秒决定点击率",
    "points": [
        {"claim": "第一秒很关键", "quote": "白底图的第一秒决定点击率"},
        {"claim": "节奏比信息量更重要", "quote": "详情页的节奏，比信息量更重要"},   # 只差标点 → 算核上
        {"claim": "用红黄配色更好卖", "quote": "做详情页一定要用红黄配色"},           # 原文没有 → 未核验
        {"claim": "没有引文的说法", "quote": ""},
    ],
    "cases": ["某家电主图改白底后点击率提升"],
    "quotes": ["主图要在一秒内说清卖点", "这句根本不是原文里的话"],
    "keywords": ["白底图", "点击率"],
}

SKEL = {"one_line": "一本讲电商视觉的小书", "themes": ["视觉", "详情页"],
        "glossary": [{"term": "白底图", "meaning": "纯白背景的商品主图"}], "structure": [], "key_chapters": [1]}

SECTIONS = {"tldr": "一本讲电商视觉的小书",
            "actions": "1. **重做白底图**：按书里方法重拍主图 → 验收：点击率提升。",
            "quotes": "- 「主图要在一秒内说清卖点」（第1章）"}


def main():
    mod = load_engine()
    man = json.load(open(os.path.join(PLUGIN_DIR, "plugin.json"), encoding="utf-8"))

    # ------------------------------------------------------------ A 常量与入口
    check("A1 引擎常量与 plugin.json 对齐（id / value / 版本 / 入口文件存在）",
          mod.ENGINE_ID == "books_kb" and mod.ENGINE_VALUE == "plugin:books_kb"
          and man.get("id") == mod.ENGINE_ID and man.get("version") == mod.VERSION
          and (man.get("engine") or {}).get("value") == mod.ENGINE_VALUE
          and os.path.isfile(os.path.join(PLUGIN_DIR, *str(man.get("entry")).split("/"))),
          [mod.ENGINE_ID, man.get("id"), man.get("version"), mod.VERSION])
    check("A2 入口函数齐全（断点 / 回验 / 锚点 / 知识包 / 防剧透）",
          all(callable(getattr(mod, n, None)) for n in (
              "checkpoint_load", "checkpoint_mark", "checkpoint_write", "checkpoint_done", "locked_chapters",
              "verify_cards", "quote_anchor", "find_anchor", "anchor_label", "split_paragraphs", "norm_text",
              "build_pack")), None)
    check("A3 四份技能说明与四份许可证原文都在",
          all(os.path.isfile(os.path.join(PLUGIN_DIR, "skills", d, "SKILL.md"))
              for d in ("book-to-skill", "page-reader", "faithful-verify", "cited-qa"))
          and all(os.path.isfile(os.path.join(PLUGIN_DIR, "LICENSES", f))
                  for f in ("UPSTREAM.md", "MIT-book-to-skill.txt", "MIT-AI-reads-books-page-by-page.txt",
                            "MIT-bookleme.txt", "MIT-LORE.txt")), None)
    lic = open(os.path.join(PLUGIN_DIR, "LICENSES", "MIT-book-to-skill.txt"), encoding="utf-8").read()
    up = open(os.path.join(PLUGIN_DIR, "LICENSES", "UPSTREAM.md"), encoding="utf-8").read()
    check("A4 LICENSE 是 MIT 原文且 UPSTREAM 写明四个上游仓库",
          "MIT License" in lic and "Permission is hereby granted" in lic
          and all(k in up for k in ("virgiliojr94/book-to-skill", "echohive42/AI-reads-books-page-by-page",
                                    "bookleme/bookleme", "Jatin-Roopchandani/LORE", "MIT")), None)

    # ------------------------------------------------------------ B 引用锚定
    paras = mod.split_paragraphs(CH1)
    check("B1 段落切分：三个段落（标题 / 两句 / 一句）", len(paras) == 3 and paras[1].startswith("白底图的第一秒"), paras)
    a = mod.find_anchor("详情页的节奏比信息量更重要", CH1)
    a2 = mod.find_anchor("白底图的第一秒决定点击率", CH1)
    a3 = mod.find_anchor("原文里根本没有这句话", CH1)
    check("B2 段锚点：第 2 段 / 第 3 段 / 找不到返回 0",
          a.get("para") == 3 and a2.get("para") == 2 and a3.get("para") == 0, [a, a2, a3])
    v1, p1 = mod.quote_anchor("白底图的第一秒决定点击率", CH1)
    v2, p2 = mod.quote_anchor("详情页的节奏，比信息量更重要。", CH1)   # 多逗号句号 → 归一化后一致
    v3, p3 = mod.quote_anchor("做详情页一定要用红黄配色", CH1)
    check("B3 引文回查：逐字核上 / 标点差异也算核上 / 改写核不上",
          v1 is True and p1 == 2 and v2 is True and p2 == 3 and v3 is False and p3 == 0, [v1, p1, v2, p2, v3, p3])
    check("B4 锚点标签：核上写「✓ 原文依据（第N章·第P段）」，未核上只给章号",
          mod.anchor_label(1, 2, True) == "✓ 原文依据（第1章·第2段）" and mod.anchor_label(1, 2, False) == "（第1章）",
          [mod.anchor_label(1, 2, True), mod.anchor_label(1, 2, False)])
    check("B5 norm_text 与归墟 norm_for_quote 同口径（去空白标点、转小写）",
          mod.norm_text("「A B，c。」") == "abc" and mod.norm_text(None) == "", [mod.norm_text("「A B，c。」")])

    # ------------------------------------------------------------ C 断点续跑
    tmp = tempfile.mkdtemp(prefix="gx_bk_")
    try:
        ck = mod.checkpoint_load(tmp, "bk_001", 2)
        check("C1 空目录：给出全新断点（stage=cards，0 段）",
              ck["book_id"] == "bk_001" and ck["stage"] == "cards" and ck["units_done"] == 0
              and ck["chapters_total"] == 2 and ck["read_until"] == 0, ck)
        mod.checkpoint_mark(ck, 1, 0, 1, 100, ok=True, title="第一章", total=3)
        mod.checkpoint_mark(ck, 2, 0, 1, 80, ok=False, error="超时", title="第二章")
        check("C2 读一段记一段：完成 1 / 失败 1，units_total 用计划总数，read_until=1",
              ck["units_done"] == 1 and ck["units_total"] == 3 and ck["read_until"] == 1
              and ck["units"]["2:0"]["status"] == "failed" and ck["units"]["2:0"]["error"] == "超时", ck.get("units"))
        mod.checkpoint_write(tmp, ck)
        ck2 = mod.checkpoint_load(tmp, "bk_001", 2)
        check("C3 重载断点：进度 / 状态 / 计划总数都还在",
              ck2["units_done"] == 1 and ck2["units_total"] == 3 and ck2["read_until"] == 1
              and ck2["units"]["1:0"]["status"] == "done" and ck2["units"]["2:0"]["status"] == "failed", ck2.get("units"))
        ck3 = mod.checkpoint_load(tmp, "bk_other", 2)
        check("C4 换了一本书（book_id 不同）→ 不用旧断点，返回全新断点",
              ck3["book_id"] == "bk_other" and ck3["units_done"] == 0 and not ck3["units"], ck3.get("units"))
        mod.checkpoint_mark(ck2, 2, 0, 1, 80, ok=True, title="第二章")
        mod.checkpoint_mark(ck2, 1, 0, 1, 100, ok=True, title="第一章")
        check("C5 失败段补读成功后 read_until 推进到 2，上锁章节为空",
              ck2["read_until"] == 2 and ck2["units_done"] == 2 and mod.locked_chapters(ck2, 2) == [], [ck2["read_until"], ck2["units_done"]])
        mod.checkpoint_mark(ck, 2, 0, 1, 80, ok=True)   # ck：第 1、2 章都补成 done → read_until=2
        mod.checkpoint_write(tmp, ck)
        ck_locked = mod.checkpoint_load(tmp, "bk_001", 4)
        mod.checkpoint_done(ck_locked)
        check("C6 读完第 1–2 章、全书 4 章 → locked_chapters=[3,4]；checkpoint_done 改 stage=done",
              mod.locked_chapters(ck_locked, 4) == [3, 4] and ck_locked["stage"] == "done" and bool(ck_locked.get("finished_at")),
              [mod.locked_chapters(ck_locked, 4), ck_locked.get("stage")])
        bad = os.path.join(tmp, "reading-checkpoint.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{不是 json")
        ck4 = mod.checkpoint_load(tmp, "bk_001", 2)
        check("C7 断点文件损坏 → 不抛错，退回全新断点", ck4["units_done"] == 0 and ck4["schema"] == mod.CHECKPOINT_SCHEMA, ck4)

        # ------------------------------------------------------------ D 结论回验
        #   CARD_1 里：3 条带引文的论点（2 核上、1 核不上）+ 1 条无引文论点（不参与回验）
        #            2 条金句（1 核上、1 核不上）→ total 5 / ok 3 / unverified 2
        vf = mod.verify_cards([CARD_1], CHAPTERS)
        kinds = [x["kind"] for x in vf["items"]]
        bads = sorted(x["quote"] for x in vf["unverified"])
        check("D1 verify_cards 统计：5 处引文 / 3 处核上 / 2 处未核验（比例 0.6）",
              vf["total"] == 5 and vf["ok"] == 3 and vf["unverified_count"] == 2 and vf["rate"] == 0.6,
              [vf["total"], vf["ok"], vf["unverified_count"], vf["rate"]])
        check("D2 明细：论点与金句都核；未核验的是那两句改写/不存在的话；核上的带段锚点",
              kinds.count("point") == 3 and kinds.count("quote") == 2
              and bads == sorted(["做详情页一定要用红黄配色", "这句根本不是原文里的话"])
              and any(x["verified"] and x["para"] == 2 and x["kind"] == "point" for x in vf["items"])
              and all(x["para"] == 0 for x in vf["unverified"]), [kinds, bads])
        vf_empty = mod.verify_cards([], CHAPTERS)
        vf_err = mod.verify_cards([{"chapter": 1, "error": "模型超时"}], CHAPTERS)
        check("D3 空卡片 / 失败卡片：0 处引文不抛错，比例 0.0",
              vf_empty["total"] == 0 and vf_empty["rate"] == 0.0 and vf_err["total"] == 0, [vf_empty, vf_err])

        # ------------------------------------------------------------ E 知识包
        ddir = os.path.join(tmp, "draft")
        ck_pack = mod.checkpoint_load(ddir, "bk_pack", 2)
        mod.checkpoint_mark(ck_pack, 1, 0, 1, len(CH1), ok=True, title="第一章 主图的第一秒", total=2)
        mod.checkpoint_write(ddir, ck_pack)
        pk = mod.build_pack(ddir, {"id": "bk_pack", "title": "视觉小书", "author": "测试作者"},
                            CHAPTERS, SKEL, [CARD_1], SECTIONS, vf, ck_pack, sel_idx=[1, 2])
        paths = [f["path"] for f in pk["files"]]
        skill_p = os.path.join(ddir, "SKILL.md")
        ch_files = [f for f in os.listdir(os.path.join(ddir, "chapters"))] if os.path.isdir(os.path.join(ddir, "chapters")) else []
        check("E1 build_pack 写出 SKILL.md / chapters/001-*.md / glossary.md / patterns.md / cheatsheet.md",
              paths == ["chapters/001-第一章 主图的第一秒.md", "glossary.md", "patterns.md", "cheatsheet.md", "SKILL.md"]
              and os.path.isfile(skill_p) and len(ch_files) == 1 and ch_files[0].startswith("001-")
              and all(os.path.isfile(os.path.join(ddir, *p.split("/"))) for p in paths)
              and pk["chapters_read"] == 1 and pk["chapters_total"] == 2, [paths, ch_files])
        skill = open(skill_p, encoding="utf-8").read()
        check("E2 SKILL.md：frontmatter 字段 + 章节索引指向章节文件 + 文件清单",
              "engine: books_kb" in skill and "engine_version: %s" % mod.VERSION in skill
              and "chapters_total: 2" in skill and "chapters_read: 1" in skill and "read_until: 1" in skill
              and "[第 1 章 第一章 主图的第一秒](chapters/001-第一章 主图的第一秒.md)" in skill
              and "`glossary.md` · `patterns.md` · `cheatsheet.md`" in skill, skill[:400])
        check("E3 SKILL.md 防剧透：读到第 1 章 → 第 2 章上锁；回验摘要写 3/5 与未核验数",
              "已读至：第 1 章（共 2 章）" in skill and "已上锁：第 2 章" in skill
              and "第 2 章 第二章 详情页的节奏（🔒 未读到，防剧透已上锁）" in skill
              and "共 5 处引文" in skill and "**3 处**可在原文逐字核对" in skill and "**2 处未核验**" in skill,
              skill)
        check("E4 manifest：上锁章节 [2]、论点 4 条（2 核上 2 未核验）、章节索引带论点/原句计数",
              pk["locked"] == [2] and pk["points"] == {"total": 4, "verified": 2, "unverified": 2}
              and pk["chapters"][0]["points"] == 4 and pk["chapters"][0]["quotes"] == 2
              and pk["read_until"] == 1 and pk["schema"] == mod.PACK_SCHEMA, [pk.get("locked"), pk.get("points"), pk.get("chapters")])

        ch_md = open(os.path.join(ddir, *paths[0].split("/")), encoding="utf-8").read()
        check("E5 章节文件：核上的引文带锚点（第1章·第2段 / 第3段），未核验的引文降级标「（未核验）」",
              "原文「白底图的第一秒决定点击率」✓ 原文依据（第1章·第2段）" in ch_md
              and "✓ 原文依据（第1章·第3段）" in ch_md
              and "用红黄配色更好卖**（未核验）" in ch_md
              and "「这句根本不是原文里的话」（未核验：原文第 1 章没找到这句，疑似改写）" in ch_md
              and "没有引文的说法**（本章未给直接引文）" in ch_md, ch_md)
        pat = open(os.path.join(ddir, "patterns.md"), encoding="utf-8").read()
        check("E6 patterns.md：一节只放已回查原文的模式；未核验/无引文进「待核对」一节",
              "## 一、可照着做的模式（引文已回查原文）" in pat and "## 二、待核对的说法（未核验 / 没给直接引文）" in pat
              and "1. **第一秒很关键** —— 原文「白底图的第一秒决定点击率」✓ 原文依据（第1章·第2段）" in pat
              and "**用红黄配色更好卖**（第1章）—— 引文「做详情页一定要用红黄配色」未能在原文逐字核对" in pat
              and "**没有引文的说法**（第1章）—— 没有附直接引文" in pat, pat)
        gl = open(os.path.join(ddir, "glossary.md"), encoding="utf-8").read()
        cs = open(os.path.join(ddir, "cheatsheet.md"), encoding="utf-8").read()
        check("E7 glossary.md：骨架术语带出现章节 + 关键词索引来自章节卡",
              "| 白底图 | 纯白背景的商品主图 | 第 1 章 |" in gl and "**点击率**：第 1 章" in gl
              and "**白底图**：第 1 章" in gl, gl)
        check("E8 cheatsheet.md：一句话 / 已回查要点 / 已回查金句 / 未核验要点 / 马上能做",
              "## 一句话" in cs and "一本讲电商视觉的小书" in cs
              and "**第一秒很关键**（第1章·第2段）" in cs
              and "「主图要在一秒内说清卖点」✓ 原文依据（第1章·第2段）" in cs
              and "## 未核验要点（用前请回原文确认）" in cs and "## 马上能做（摘自读后稿" in cs, cs)

        # 重读：删掉第二张卡（只剩第 1 章）再 build_pack，旧的章节文件不应残留
        ddir_tmp_file = os.path.join(ddir, "chapters", "999-old.md")
        with open(ddir_tmp_file, "w", encoding="utf-8") as f:
            f.write("old")
        pk2 = mod.build_pack(ddir, {"id": "bk_pack", "title": "视觉小书", "author": "测试作者"},
                             CHAPTERS, SKEL, [CARD_1], SECTIONS, vf, ck_pack, sel_idx=[1, 2])
        ch_files2 = sorted(os.listdir(os.path.join(ddir, "chapters")))
        check("E9 重跑 build_pack：清掉上一次的旧章节文件，只留本次章节",
              ch_files2 == ["001-第一章 主图的第一秒.md"] and pk2["chapters_read"] == 1, ch_files2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n===== %d passed, %d failed =====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
