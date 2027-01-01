# -*- coding: utf-8 -*-
"""归墟 v0.7 · 展示层（M5）自动化测试：总结页 E0 / 标签 / 关系谱 / 相似推荐 / 工作台。

运行：app/.venv/Scripts/python app/tests/test_presentation.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig, APP_VERSION          # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def main():
    data = tempfile.mkdtemp(prefix="gx_pres_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        std_id = std["library_id"]
        sens = next(l for l in libs if l["mode"] == "sensitive")
        items = c.get("/api/v1/items", params={"library_id": std_id}).json()["items"]
        by_title = {it["title"]: it for it in items}
        sop = by_title["精修验收 SOP：白底图与材质光学"]
        optics = by_title["精修材质光学评判规范"]
        temu = by_title["Temu 家电类目合规要点"]

        # ---------- 版本 ----------
        h = c.get("/api/v1/health").json()
        check("health 版本与 config.APP_VERSION 一致", h["version"] == APP_VERSION, h)

        # ---------- 工作台 ----------
        wb = c.get("/api/v1/workbench").json()
        check("workbench ok 且含问候与日期", wb.get("greeting") and wb.get("date_text"), wb)
        check("workbench 当前库与统计", wb["library"]["id"] == std_id and wb["stats"]["items_in_library"] == 3, wb.get("stats"))
        check("workbench 最近条目与热门标签", len(wb["recent"]) == 3 and any(t["tag"] == "精修" and t["count"] == 2 for t in wb["tags_top"]), wb.get("tags_top"))
        check("workbench 快捷动作", {a["id"] for a in wb["quick_actions"]} == {"import", "new", "ai"}, wb.get("quick_actions"))
        check("workbench 应用模板计数初始为 0", wb["stats"]["summaries"] == 0, wb["stats"])

        # ---------- 标签索引与筛选 ----------
        tg = c.get("/api/v1/tags", params={"library_id": std_id}).json()
        tm = {g["tag"]: g for g in tg["tags"]}
        check("tags 唯一数与计数", tg["unique_tags"] == 8 and tm["精修"]["count"] == 2 and tm["材质"]["count"] == 1, tg)
        check("tags 包含条目引用", {x["id"] for x in tm["精修"]["items"]} == {sop["id"], optics["id"]}, tm["精修"])
        check("tags 排序按计数降序", tg["tags"][0]["tag"] == "精修", [g["tag"] for g in tg["tags"]])
        fi = c.get("/api/v1/items", params={"library_id": std_id, "tag": "精修"}).json()["items"]
        check("items?tag 精确筛选（大小写不敏感）", {x["id"] for x in fi} == {sop["id"], optics["id"]}, [x["title"] for x in fi])
        fi2 = c.get("/api/v1/items", params={"library_id": std_id, "tag": "精修", "security_level": "public"}).json()["items"]
        check("items?tag+security_level 组合筛选", len(fi2) == 2, fi2)
        fi3 = c.get("/api/v1/items", params={"library_id": std_id, "security_level": "confidential"}).json()["items"]
        check("items?security_level 无匹返回空", fi3 == [], fi3)

        # ---------- 关键词关系谱 ----------
        gp = c.get("/api/v1/graph", params={"library_id": std_id}).json()
        nodes = {n["id"]: n for n in gp["nodes"]}
        check("graph 标签节点计数", nodes["tag:精修"]["count"] == 2 and nodes["tag:精修"]["type"] == "tag", nodes.get("tag:精修"))
        check("graph 标签共现边", any(e["source"] == "tag:精修" and e["target"] == "tag:材质" and e["weight"] == 1 for e in gp["edges"]), gp["edges"])
        check("graph 标题关键词节点", any(n["type"] == "keyword" for n in gp["nodes"]), [n for n in gp["nodes"] if n["type"] == "keyword"])
        check("graph 统计一致", gp["stats"]["nodes"] == len(gp["nodes"]) and gp["stats"]["edges"] == len(gp["edges"]) and gp["stats"]["items"] == 3, gp["stats"])
        check("graph limit 生效", len(c.get("/api/v1/graph", params={"library_id": std_id, "limit": 5}).json()["nodes"]) <= 5)

        # ---------- 关键词关系谱（界面原型 v5：关键词 / 标签 → 星形关联条目） ----------
        gk = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "精修"}).json()
        check("关键词关系谱：命中 2 篇且中心关键词解析为标签",
              gk["mode"] == "keyword_relations" and gk["keyword"] == "精修" and gk["total"] == 2
              and gk["resolved"]["kind"] == "tag" and gk["resolved"]["tag"]["name"] == "精修", gk)
        check("关键词关系谱：标签双计数（含子标签 / 仅自身）",
              gk["counts"] == {"incl": 2, "self": 2} and gk["resolved"]["tag"]["self"] == 2, gk["counts"])
        check("关键词关系谱：命中明细字段与命次数",
              {"title_count", "tag_hit", "body_count", "only_tag", "score"} <= set(gk["hits"][0])
              and gk["hits"][0]["id"] == sop["id"] and gk["hits"][0]["title_count"] >= 1
              and gk["hits"][0]["tag_hit"] == 1, gk["hits"])
        gk2 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "材质"}).json()
        check("关键词关系谱：标签命中加权排在标题命中之上的同分项前",
              gk2["total"] == 2 and gk2["hits"][0]["id"] == optics["id"], [h["id"] for h in gk2["hits"]])
        gk3 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "不存在的词xyz"}).json()
        check("关键词关系谱：无命中 → 空 hits + 自由关键词",
              gk3["total"] == 0 and gk3["hits"] == [] and gk3["resolved"]["kind"] == "free", gk3)
        gk4 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "#精修"}).json()
        check("关键词关系谱：#标签 → 仅标签 · 含子标签范围",
              gk4["scope"] == "tag_incl" and gk4["total"] == 2 and gk4["keyword"] == "精修", gk4)
        gk5 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "精修", "scope": "title"}).json()
        check("关键词关系谱：仅标题范围",
              gk5["scope"] == "title" and gk5["total"] == 2 and all(h["title_count"] > 0 for h in gk5["hits"]), gk5)
        gk6 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "精修", "cap": 24}).json()
        check("关键词关系谱：标签表按篇数降序", gk6["tags"][0]["name"] == "精修" and gk6["tags"][0]["self"] == 2, gk6["tags"])
        check("关键词关系谱：范围文案", gk["scope_text"] == "标题 + 正文 + 标签" and gk4["scope_text"] == "仅标签 · 含子标签", [gk["scope_text"], gk4["scope_text"]])
        gk8 = c.get("/api/v1/graph", params={"library_id": std_id, "keyword": "  "}).json()
        check("关键词关系谱：空白关键词回落旧共现图", "nodes" in gk8 and "hits" not in gk8, list(gk8)[:6])

        # ---------- 相似推荐 ----------
        sm = c.get(f"/api/v1/items/{sop['id']}/similar").json()
        check("similar 返回同库候选且不含自身", all(x["id"] != sop["id"] for x in sm["similar"]) and sm["total_candidates"] == 2, sm)
        top = sm["similar"][0]
        check("similar 首选同材质光学且理由为共同标签", top["id"] == optics["id"] and top["relation"] == "same_topic" and "共同标签" in top["reason"], top)
        check("similar 分数与百分比字段", 0 < top["score"] <= 1 and 0 < top["similarity"] <= 100, top)
        check("similar limit 生效", len(c.get(f"/api/v1/items/{sop['id']}/similar", params={"limit": 1}).json()["similar"]) == 1)
        sm_sens = c.get(f"/api/v1/items/{sens['library_id']}", params={}) if False else None

        # 敏感库条目：同库内无候选
        sens_items = c.get("/api/v1/items", params={"library_id": sens["library_id"]}).json()["items"]
        check("敏感库仍有示例条目", len(sens_items) == 1, sens_items)
        sm2 = c.get(f"/api/v1/items/{sens_items[0]['id']}/similar").json()
        check("similar 敏感库内不跨库召回", sm2["similar"] == [] and sm2["total_candidates"] == 0, sm2)

        # ---------- 总结页：初始 ----------
        s0 = c.get(f"/api/v1/items/{sop['id']}/summary").json()
        check("总结初始未生成", s0["present"] is False and s0["status"] == "none" and s0["can_generate"], s0)
        r404 = c.get("/api/v1/items/kb_20990101_9999/summary")
        check("不存在的条目 404", r404.status_code == 404 and r404.json()["error"]["code"] == "item_not_found", r404.text)
        nc = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "confirm"})
        check("未生成时 confirm → 404 summary_not_found", nc.status_code == 404 and nc.json()["error"]["code"] == "summary_not_found", nc.text)
        bad = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "whatever"})
        check("非法 action → 400 bad_action", bad.status_code == 400 and bad.json()["error"]["code"] == "bad_action", bad.text)

        # ---------- 生成 ----------
        g1 = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "generate"})
        check("生成总结 200 ok", g1.status_code == 200 and g1.json().get("ok") and g1.json().get("generated"), g1.text)
        s1 = g1.json()
        meta = s1["summary"]["meta"]
        st = s1["summary"]["structured"]
        check("生成后状态 draft / v1 / r1", s1["present"] and meta["status"] == "draft" and meta["summary_version"] == 1 and meta["revision"] == 1, meta)
        check("文件头契约字段", meta["schema_version"] == "1.0" and meta["kind"] == "kb_summary" and meta["item_id"] == sop["id"]
              and meta["engine"]["kind"] == "rule" and meta["template"]["id"] == "generic" and meta["source_version"] == 1, meta)
        check("来源哈希绑定当前正文", meta["source_content_hash"] == c.get(f"/api/v1/items/{sop['id']}").json()["item"]["content_hash"], meta)
        check("一句话 ≤60 字且非空", bool(st["one_liner"]) and len(st["one_liner"]) <= 60, st.get("one_liner"))
        check("核心观点/重要结论/可执行要点含引用", len(st["viewpoints"]) >= 1 and len(st["conclusions"]) >= 2 and len(st["actions"]) >= 2,
              {"vp": st["viewpoints"], "con": st["conclusions"], "act": st["actions"]})
        check("可执行要点来自原文编号项", any("主光方向" in a["text"] or "白底 RGB" in a["text"] for a in st["actions"]), st["actions"])
        check("要点引用指向真实分块", all(r in s1["summary"]["citations"] for x in st["actions"] + st["viewpoints"] for r in x["refs"]), s1["summary"]["citations"])
        check("应用场景非空", len(st["scenarios"]) >= 1, st["scenarios"])
        check("关联提示含同主题光学条目", any(r["item_id"] == optics["id"] and r["relation"] == "same_topic" and r["why"] for r in st["related"]), st["related"])
        check("md_checksum_ok 且 record 存在", s1["md_checksum_ok"] and isinstance(s1["record"], dict) and s1["record"]["kind"] == "kb_summary_record", s1.get("record"))
        md_path = os.path.join(core._path_of(sop["id"]), "总结.md")
        rec_path = os.path.join(core._path_of(sop["id"]), "扩展", "总结记录.json")
        check("总结.md 与 总结记录.json 落盘", os.path.isfile(md_path) and os.path.isfile(rec_path))
        md_text = open(md_path, encoding="utf-8").read()
        check("总结.md 固定七段结构", all(h in md_text for h in ("# 总结：", "> 一句话：", "## 一、内容概要", "## 二、重点提炼", "### 2.1 核心观点", "### 2.2 关键概念", "### 2.3 重要结论", "### 2.4 可执行要点", "## 三、应用场景", "## 四、关联提示", "## 五、依据", "## 六、生成信息")))
        check("总结.md 含引用编号与依据", "[c01]" in md_text and "· `kb_" in md_text)
        mf = json.load(open(os.path.join(core._path_of(sop["id"]), "清单.json"), encoding="utf-8"))
        check("清单.json 登记 summary 块", mf.get("summary", {}).get("present") is True and mf["summary"]["summary_version"] == 1 and mf["summary"]["stale"] is False, mf.get("summary"))
        rec = json.load(open(rec_path, encoding="utf-8"))
        check("总结记录含 structured / citations / coverage", rec["structured"]["one_liner"] == st["one_liner"] and rec["coverage"]["chunks_total"] >= 2 and rec["md_checksum"].startswith("sha256:"), rec.get("coverage"))
        evs = open(os.path.join(core._path_of(sop["id"]), "操作日志.jsonl"), encoding="utf-8").read()
        check("条目事件链写入 summary_generate", "summary_generate" in evs)
        logs = c.get("/api/v1/logs", params={"limit": 30}).json()["logs"]
        check("软件日志写入 summary_generate", any(l["action"] == "summary_generate" and l.get("detail", {}).get("item_id") == sop["id"] for l in logs), [l["action"] for l in logs])
        wb2 = c.get("/api/v1/workbench").json()
        check("workbench 总结计数 +1", wb2["stats"]["summaries"] == 1, wb2["stats"])

        # ---------- 重新生成（版本 +1、旧版进历史） ----------
        g2 = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "generate"}).json()
        m2 = g2["summary"]["meta"]
        check("重新生成 v2 / revision+1", m2["summary_version"] == 2 and m2["revision"] >= 2, m2)
        hist = os.path.join(core._path_of(sop["id"]), "扩展", "总结历史")
        check("旧版进入 总结历史 s0001_v1.md", os.path.isdir(hist) and os.path.isfile(os.path.join(hist, "s0001_v1.md")), os.listdir(hist) if os.path.isdir(hist) else None)

        # ---------- 勾选可执行要点 ----------
        t0 = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "toggle_action", "index": 0})
        check("toggle_action 成功且 done", t0.status_code == 200 and t0.json()["done"] is True, t0.text)
        s2 = t0.json()
        check("toggle 后 user_edited 与 revision+1", s2["summary"]["meta"]["user_edited"] is True and s2["summary"]["meta"]["revision"] == m2["revision"] + 1, s2["summary"]["meta"])
        check("toggle 后 structured done 同步", s2["summary"]["structured"]["actions"][0]["done"] is True)
        md_after = open(md_path, encoding="utf-8").read()
        check("总结.md 勾选框变为 [x]", "- [x] " in md_after)
        t1 = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "toggle_action", "index": 0}).json()
        check("再次 toggle 取消勾选", t1["done"] is False and t1["summary"]["structured"]["actions"][0]["done"] is False)
        tb = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "toggle_action", "index": 999})
        check("toggle 越界 → 400", tb.status_code == 400, tb.text)
        tx = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "toggle_action", "index": "abc"})
        check("toggle 非数字 → 400", tx.status_code == 400, tx.text)

        # ---------- 确认 / 撤回 ----------
        cf = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "confirm"}).json()
        check("confirm → confirmed 且写 review", cf["status"] == "confirmed" and cf["summary"]["meta"]["review"]["reviewed_by"] == "human:owner", cf["status"])
        uf = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "unconfirm"}).json()
        check("unconfirm → draft 且清空 review", uf["status"] == "draft" and uf["summary"]["meta"]["review"]["reviewed_at"] is None, uf["status"])

        # ---------- revision 并发冲突 ----------
        cur_rev = uf["summary"]["meta"]["revision"]
        rc = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "confirm", "expected_revision": cur_rev - 1})
        check("expected_revision 不一致 → 409", rc.status_code == 409 and rc.json()["error"]["code"] == "summary_revision_conflict", rc.text)

        # ---------- 正文修改 → 总结过期 ----------
        it_now = c.get(f"/api/v1/items/{sop['id']}").json()["item"]
        upd = c.patch(f"/api/v1/items/{sop['id']}", json={"body": it_now["body"] + "\n\n## 四、补充\n\n新增一条：验收记录须保留 30 天。\n",
                                                           "expected_version": it_now["version"]})
        check("条目编辑成功", upd.status_code == 200, upd.text)
        st_get = c.get(f"/api/v1/items/{sop['id']}/summary").json()
        check("源变更后总结自动标记 stale", st_get["status"] == "stale" and st_get["stale"] is True and st_get["summary"]["meta"]["status"] == "stale", st_get.get("status"))
        check("stale 记录 stale_from=draft", (st_get.get("record") or {}).get("stale_from") == "draft", (st_get.get("record") or {}).get("stale_from"))
        mf2 = json.load(open(os.path.join(core._path_of(sop["id"]), "清单.json"), encoding="utf-8"))
        check("清单 summary.stale=true", mf2["summary"]["stale"] is True)
        st_again = c.get(f"/api/v1/items/{sop['id']}/summary").json()
        check("再次 GET 不重复升 revision", st_again["summary"]["meta"]["revision"] == st_get["summary"]["meta"]["revision"], (st_get["summary"]["meta"]["revision"], st_again["summary"]["meta"]["revision"]))
        g3 = c.post(f"/api/v1/items/{sop['id']}/summary", json={"action": "generate"}).json()
        check("过期后重新生成：恢复 draft 且版本再 +1", g3["status"] == "draft" and g3["stale"] is False and g3["summary"]["meta"]["summary_version"] == 3, g3["summary"]["meta"])
        check("重新生成覆盖新正文（引入新要点）", any("30 天" in (a["text"] if isinstance(a, dict) else a) or "保留 30 天" in str(a) for a in g3["summary"]["structured"]["actions"] + g3["summary"]["structured"]["conclusions"]),
              g3["summary"]["structured"]["actions"])

        # ---------- 移除 ----------
        rm = c.delete(f"/api/v1/items/{sop['id']}/summary")
        check("remove 成功", rm.status_code == 200 and rm.json()["present"] is False and rm.json()["removed"] is True, rm.text)
        check("remove 删除 总结.md / 记录 / 历史", not os.path.exists(md_path) and not os.path.exists(rec_path) and not os.path.isdir(hist))
        mf3 = json.load(open(os.path.join(core._path_of(sop["id"]), "清单.json"), encoding="utf-8"))
        check("remove 清掉清单 summary 块", "summary" not in mf3)
        it_after = c.get(f"/api/v1/items/{sop['id']}").json()["item"]
        check("remove 不动正文（版本保持）", it_after["version"] == upd.json()["item"]["version"] and "新增一条" in it_after["body"])
        rm2 = c.delete(f"/api/v1/items/{sop['id']}/summary")
        check("再次 remove → 404", rm2.status_code == 404 and rm2.json()["error"]["code"] == "summary_not_found", rm2.text)

        # ---------- 无 H2 的短文 ----------
        short = c.post("/api/v1/items", json={"title": "短文测试条目", "category": "项目资料", "topic": "测试",
                                              "body": "这是一段没有二级标题的短文，用于验证按段落分块的规则抽取是否可以正常工作。这里给出一个必须遵守的要点：所有交付文件都要保留原始记录。\n\n请核对交付清单并保留验收截图。"}).json()["item"]
        gs = c.post(f"/api/v1/items/{short['id']}/summary", json={"action": "generate"}).json()
        sst = gs["summary"]["structured"]
        check("无 H2 短文也能生成", gs["present"] and gs["summary"]["meta"]["coverage"]["chunks_total"] >= 1, gs["summary"]["meta"].get("coverage"))
        check("短文抽取到观点/动作", len(sst["viewpoints"]) >= 1 and len(sst["actions"]) >= 1, sst)

        # ---------- 受保护条目也能本地生成（零网络） ----------
        wl = c.post(f"/api/v1/items/{temu['id']}/whitelist", json={"reason": "测试"}).json()
        check("Temu 加入白名单", wl["item"]["protected"] is True)
        gt = c.post(f"/api/v1/items/{temu['id']}/summary", json={"action": "generate"}).json()
        check("受保护条目可本地生成总结", gt["present"] and gt["summary"]["meta"]["source_content_hash"], gt.get("status"))
        check("受保护条目仍保持受保护", c.get(f"/api/v1/items/{temu['id']}").json()["item"]["protected"] is True)

        # ---------- 损坏的总结.md ----------
        p_bad = os.path.join(core._path_of(temu["id"]), "总结.md")
        with open(p_bad, "w", encoding="utf-8") as f:
            f.write("这不是合法的总结页")
        sb = c.get(f"/api/v1/items/{temu['id']}/summary").json()
        check("损坏的总结.md → parse_ok=false 且保留原文件", sb["present"] is True and sb["parse_ok"] is False and sb["status"] == "failed", sb.get("parse_error"))
        check("损坏文件不被覆盖", open(p_bad, encoding="utf-8").read() == "这不是合法的总结页")
        c.post(f"/api/v1/items/{temu['id']}/summary", json={"action": "generate"})
        check("损坏后可重新生成修复", c.get(f"/api/v1/items/{temu['id']}/summary").json()["parse_ok"] is True)

        print("\n合计 PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
        if FAIL:
            print("FAILED:", FAIL)
            sys.exit(1)
        print("PASS 全部通过")
    finally:
        pass


if __name__ == "__main__":
    main()
