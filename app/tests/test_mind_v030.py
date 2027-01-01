# -*- coding: utf-8 -*-
"""归墟 v0.30 · 活知识「越用越聪明」8 项补强测试（不联网，全部临时数据目录）。

覆盖：
  1 抽取过滤：网页壳 / 元信息 / 标签行 / 网址编码 / 短数字串不进原子；is_thinkable 同一把尺子
  2 失据治理：按来源聚合（已删除 / 改版）、一键批量归档、整体撤销、自动归档天数
  3 库存清理（同一套 archive_orphans(scope='removed')）
  4 统一问归墟：save_answer_thought（任意问答回答 → 思想卡）、ask 两种模式仍可用
  5 思想卡 → 存条目 / 转任务（幂等）；候选 → 转任务（幂等）
  6 首次引导：guide_done 开关持久化在账本
  7 夜读只挑「值得思考」的公开原子（跳过网页壳与噪声）
  8 阅读室呼应：focus=reader 定向生成「这本书和旧知识」的呼应思想卡

运行：app/.venv/Scripts/python app/tests/test_mind_v030.py
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from core import Core                                # noqa: E402
from mind import extract as ex                       # noqa: E402
from mind.gateway import GatewayError                # noqa: E402
from mind.service import MindService                 # noqa: E402
from services import item_ops                        # noqa: E402
from services import tasks as task_svc               # noqa: E402

WEB_CLIP_BODY = """> 来源：小红书
> 站点：小红书
> 抓取时间：2026-12-27

![](附件/assets/a1.jpg)

深圳/设计爱好者/8天前/4575

项目类别：品牌视觉 / 瓶型设计 / 包装设计
项目时间：2026.12.18

# 我把常用海报风格整理成了这几条

海报风格要统一：主色不超过三种，标题字重保持一级对比，留白比装饰更重要。

精修验收必须检查边缘是否干净、材质高光是否一致，再交付客户。

[#AI](https://www.xiaohongshu.com/search_result?keyword=AI&type=54&source=web_note_detail) [#海报](https://www.xiaohongshu.com/search_result?keyword=%25E6%25B5%25B7%25E6%258A%25A5) [#设计](https://x.com/s?keyword=PS)

https://www.xiaohongshu.com/explore/abc?xsec_token=xyz&utm_source=copy

收藏
正在参与：2026 年度设计大赛
<!--gx-cap {"x":1,"note":"网页图注"}
第二行图注也别抽出来
-->

1234567890123456789012345678
"""


class V030Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mind-v030-")
        self.core = Core(self.tmp)
        self.svc = MindService(self.core)
        self.std = self.core.create_library("测试通用库", "自动化测试", "standard")["library_id"]

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    def item(self, title, body, category="测试", topic="测试", source=None, security_level="public"):
        return self.core.create_item(self.std, title, body, category=category, topic=topic,
                                     source=source, security_level=security_level,
                                     confirm_sensitive=True)["id"]

    def scan(self):
        return self.svc.scan(trigger="manual")

    def _mock_ready(self):
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-model",
                                   "ai_enabled": True, "outbound_enabled": True})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        self.assertTrue(self.svc.gateway.status()["can_call"])

    def _assertGatewayError(self, code, fn, *args, **kwargs):
        with self.assertRaises(GatewayError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class ExtractFilterTests(V030Base):
    """项1：网页壳、元信息、标签行、编码串与短数字句不进原子。"""

    def _web_clip_atoms(self):
        iid = self.item("我把常用海报风格整理成了这几条", WEB_CLIP_BODY, category="网页剪藏", topic="海报",
                        source={"kind": "url", "label": "小红书 · 海报风格", "url": "https://www.xiaohongshu.com/explore/abc"})
        ext = ex.extract_atoms(self.core.get_item(iid))
        texts = [a["text"] for a in ext["atoms"]]
        return ext, texts

    def test_web_clip_keeps_only_real_knowledge(self):
        ext, texts = self._web_clip_atoms()
        joined = "\n".join(texts)
        self.assertTrue(any("主色不超过三种" in t for t in texts), joined)
        self.assertTrue(any("精修验收必须检查边缘" in t for t in texts), joined)
        for bad in ("深圳/设计爱好者/8天前/4575", "项目类别：品牌视觉", "项目时间：2026.12.18", "收藏",
                    "正在参与", "keyword=", "xsec_token", "第二行图注", "1234567890123456789012345678", "![", "[#AI]"):
            self.assertNotIn(bad, joined, "不应抽到噪声：" + bad)
        for a in ext["atoms"]:
            self.assertIn(a["quote"], ext["content"], "原子引用必须来自原文")

    def test_web_clip_ignores_lines_before_first_h1(self):
        body = WEB_CLIP_BODY + "\n前面还有一句不在标题下的话也应该被跳过，因为它不是正文。\n"
        # 把一句话放在 H1 之前
        body = body.replace("# 我把常用海报风格整理成了这几条",
                            "这是一句在正文标题之前、属于站点推荐位的文字不该被抽到。\n\n# 我把常用海报风格整理成了这几条")
        iid = self.item("网页剪藏标题", body, category="网页剪藏", topic="海报",
                        source={"kind": "url", "label": "小红书 · 海报风格", "url": "https://www.xiaohongshu.com/explore/abc"})
        texts = [a["text"] for a in ex.extract_atoms(self.core.get_item(iid))["atoms"]]
        joined = "\n".join(texts)
        self.assertNotIn("站点推荐位", joined)
        self.assertIn("主色不超过三种", joined)

    def test_plain_note_not_treated_as_web_clip(self):
        # 普通笔记（非网页剪藏）仍按段落抽取，不被网页过滤误伤
        iid = self.item("采购验收规范", "采购验收必须同时核对到货批次、检验报告和发票金额，三者一致后进入付款流程并由仓库主管签字归档。",
                        category="工作规范", topic="采购")
        texts = [a["text"] for a in ex.extract_atoms(self.core.get_item(iid))["atoms"]]
        self.assertTrue(any("采购验收必须同时核对到货批次" in t for t in texts))

    def test_is_thinkable_rules(self):
        self.assertTrue(ex.is_thinkable("海报风格要统一：主色不超过三种，标题字重保持一级对比，留白比装饰更重要。", "rule"))
        self.assertFalse(ex.is_thinkable("收藏", "claim"))
        self.assertFalse(ex.is_thinkable("深圳/设计爱好者/8天前/4575", "fact"))
        self.assertFalse(ex.is_thinkable("项目类别：品牌视觉 / 瓶型设计 / 包装设计", "fact"))
        self.assertFalse(ex.is_thinkable("太短的句子。", "claim"))
        self.assertFalse(ex.is_thinkable("2026.12.18 2026.12.19 2026.12.20 2026.12.21", "fact"))

    def test_real_scan_stores_no_page_shell(self):
        self.item("我把常用海报风格整理成了这几条", WEB_CLIP_BODY, category="网页剪藏", topic="海报",
                  source={"kind": "url", "label": "小红书 · 海报风格"})
        self.scan()
        active = self.svc.list_atoms(status="active", limit=100)["items"]
        texts = "\n".join(a["text"] for a in active)
        self.assertIn("主色不超过三种", texts)
        self.assertNotIn("收藏", [a["text"] for a in active])
        self.assertNotIn("keyword=", texts)


class OrphanGovernanceTests(V030Base):
    """项2 + 项3：失据聚合、批量归档、整体撤销与自动归档天数。"""

    def _orphan_by_delete(self):
        a = "采购验收必须同时核对到货批次、检验报告和发票金额，三者一致后进入付款流程。"
        b = "供应商年度评估应当同时参考交付准时率、质量退货率与配合响应速度。"
        iid = self.item("采购与供应商规范", "## 验收\n\n" + a + "\n\n## 评估\n\n" + b, category="工作规范")
        self.scan()
        item_ops.delete_item(self.core, iid)
        self.scan()
        return iid

    def test_overview_groups_and_batch_archive_with_undo(self):
        self._orphan_by_delete()
        ov = self.svc.overview()
        self.assertEqual(ov["counts"]["atoms_orphaned"], 2)
        self.assertEqual(ov["counts"]["atoms_orphaned_removed"], 2)
        self.assertEqual(ov["counts"]["atoms_orphaned_changed"], 0)
        agg = self.svc.orphaned_overview()
        self.assertEqual(agg["total"], 2)
        self.assertEqual([g["key"] for g in agg["groups"]], ["removed_source", "source_changed"])
        self.assertEqual(agg["groups"][0]["count"], 2)
        self.assertEqual(agg["groups"][1]["count"], 0)
        self.assertEqual(len(agg["groups"][0]["items"]), 2)
        self.assertTrue(agg["groups"][0]["items"][0]["source_title"])
        # 既有待复核 archive_atom 候选
        cands = self.svc.list_candidates(status="pending", kind="archive_atom")
        self.assertEqual(len(cands), 2)
        # 一键归档（来自己删除来源）
        res = self.svc.archive_orphans("removed", "测试清理库存")
        self.assertEqual(res["archived"], 2)
        self.assertTrue(res["decision_id"])
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned"], 0)
        self.assertEqual(self.svc.overview()["counts"]["atoms_archived"], 2)
        self.assertEqual(self.svc.orphaned_overview()["total"], 0)
        self.assertEqual(self.svc.list_candidates(status="pending", kind="archive_atom"), [])
        # 再次调用安全：没有可归档的
        again = self.svc.archive_orphans("removed")
        self.assertEqual(again["archived"], 0)
        # 整体撤销
        undo = self.svc.undo_decision(res["decision_id"], reason="恢复失据")
        self.assertTrue(undo["undone"])
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned"], 2)
        self.assertEqual(self.svc.overview()["counts"]["atoms_archived"], 0)
        self.assertEqual(len(self.svc.list_candidates(status="pending", kind="archive_atom")), 2)
        # 已撤销的决定不能再撤销
        self._assertGatewayError("ALREADY_UNDONE", self.svc.undo_decision, res["decision_id"])
        # 决定历史里能看到批量归档记录
        decs = [d for d in self.svc.list_decisions(limit=50) if d["action"] == "archive_orphans"]
        self.assertTrue(decs and decs[0]["undone"] == 1)

    def test_changed_source_group_separate_from_removed(self):
        a = "详情页首屏必须在一屏内说清核心卖点、适用人群与价格理由。"
        iid = self.item("详情页规则", "## 首屏\n\n" + a, category="工作规范")
        b = "素材归档命名统一用小写英文加日期，避免中文空格在跨系统拷贝时损坏。"
        iid2 = self.item("素材命名", "## 命名\n\n" + b, category="工作规范")
        self.scan()
        # 改版：a 句仍在 + 新增一句；b 句仍在但 iid 删除
        self.core.update_item(iid, {"body": "## 首屏\n\n" + a + "\n\n## 第二屏\n\n第二屏用真实使用场景承接首屏卖点，并给出一个可验证的证据点。"})
        item_ops.delete_item(self.core, iid2)
        self.scan()
        ov = self.svc.overview()
        self.assertEqual(ov["counts"]["atoms_orphaned_removed"], 1)
        self.assertEqual(ov["counts"]["atoms_orphaned_changed"], 0)  # a 句仍被新版支持
        # 把 a 句从新版拿掉 → 进入「来源改版后不再出现」
        self.core.update_item(iid, {"body": "## 第二屏\n\n第二屏用真实使用场景承接首屏卖点，并给出一个可验证的证据点。"})
        self.scan()
        ov2 = self.svc.overview()
        self.assertGreaterEqual(ov2["counts"]["atoms_orphaned_changed"], 1)
        agg = self.svc.orphaned_overview()
        changed = [g for g in agg["groups"] if g["key"] == "source_changed"][0]
        removed = [g for g in agg["groups"] if g["key"] == "removed_source"][0]
        self.assertEqual(removed["count"], 1)
        self.assertTrue(any("详情页首屏" in x["text"] for x in changed["items"]))
        # 只归档改版组：删除来源的 1 条保持失据
        res = self.svc.archive_orphans("changed")
        self.assertEqual(res["archived"], changed["count"])
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned_removed"], 1)
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned_changed"], 0)

    def test_auto_archive_days_setting_and_scan(self):
        # 校验
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"auto_archive_days": "很多"})
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"auto_archive_days": True})
        before = self.svc.settings()["watch_interval"]
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"watch_interval": 77, "auto_archive_days": "坏"})
        self.assertEqual(self.svc.settings()["watch_interval"], before, "校验失败时不能写入半套设置")
        self.assertEqual(self.svc.settings()["auto_archive_days"], 0)
        # 默认关闭：自动归档是空操作
        self._orphan_by_delete()
        self.assertEqual(self.svc._auto_archive_orphans(), 0)
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned"], 2)
        # 开启：按 now 判断超期
        s = self.svc.update_settings({"auto_archive_days": 7})
        self.assertEqual(s["auto_archive_days"], 7)
        # 当前刚失据，不满 7 天
        self.assertEqual(self.svc._auto_archive_orphans(), 0)
        # 把失据时间改到 30 天前 → 超期
        self.svc.store.run("UPDATE atoms SET stale_at='2026-01-01T00:00:00Z' WHERE status='orphaned'")
        n = self.svc._auto_archive_orphans(now="2026-02-01T00:00:00Z")
        self.assertEqual(n, 2)
        self.assertEqual(self.svc.overview()["counts"]["atoms_archived"], 2)
        auto_decs = [d for d in self.svc.list_decisions(limit=50) if d["actor"] == "auto"]
        self.assertTrue(auto_decs and auto_decs[0]["undo"]["kind"] == "restore_atom_statuses")
        # 撤销自动归档也有效
        self.svc.undo_decision(auto_decs[0]["id"])
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned"], 2)
        # 扫描时自动归档（stats 字段）
        self.svc.update_settings({"auto_archive_days": 1})
        self.svc.store.run("UPDATE atoms SET stale_at='2000-01-01T00:00:00Z' WHERE status='orphaned'")
        st = self.scan()
        self.assertGreaterEqual(st["atoms_auto_archived"], 2)
        self.assertEqual(self.svc.overview()["counts"]["atoms_orphaned"], 0)


class UnifiedAskAndExitTests(V030Base):
    """项4 统一问归墟出口 + 项5 思想卡 / 候选的出口。"""

    def test_save_answer_thought_from_any_qa(self):
        t = self.svc.save_answer_thought({
            "question": "海报主色应该控制在几种？",
            "answer": "依据公开原子：海报主色不超过三种，标题字重保持一级对比。",
            "sources": [{"item_id": "kb_1", "item_title": "我把常用海报风格整理成了这几条"}],
            "provider": "docs", "engine_label": "本地检索"})
        self.assertTrue(t["thought_id"])
        self.assertFalse(t["already_saved"])
        th = self.svc.get_thought(t["thought_id"])
        self.assertEqual(th["kind"], "answer")
        self.assertEqual(th["origin"], "ask")
        self.assertEqual(th["status"], "kept")
        self.assertEqual(th["bucket"], "my")
        self.assertEqual(th["title"], "海报主色应该控制在几种？")
        self.assertTrue(th["premises"] and "我把常用海报风格" in th["premises"][0]["text"])
        self.assertIn("saved_item_id", th)
        self.assertEqual(th["saved_item_id"], "")
        # 重复保存幂等
        t2 = self.svc.save_answer_thought({"question": "海报主色应该控制在几种？",
                                           "answer": "依据公开原子：海报主色不超过三种，标题字重保持一级对比。"})
        self.assertTrue(t2["already_saved"])
        self.assertEqual(t2["thought_id"], t["thought_id"])
        self._assertGatewayError("BAD_REQUEST", self.svc.save_answer_thought, {"question": "", "answer": "x"})
        self._assertGatewayError("BAD_REQUEST", self.svc.save_answer_thought, {"question": "x", "answer": ""})

    def test_thought_to_item_and_task_idempotent(self):
        t = self.svc.save_answer_thought({
            "question": "素材命名有什么规则？",
            "answer": "素材归档命名统一用小写英文加日期，避免中文空格在跨系统拷贝时损坏。",
            "sources": [{"item_id": "kb_2", "item_title": "素材命名"}]})
        tid = t["thought_id"]
        self.svc.set_thought(tid, {"note": "先在自己的项目里试运行两周"})
        r1 = self.svc.save_thought_as_item(tid, {"library_id": self.std})
        self.assertTrue(r1["ok"] and r1["item_id"])
        self.assertFalse(r1["already_saved"])
        item = self.core.get_item(r1["item_id"])
        self.assertEqual(item["title"], "素材命名有什么规则？")
        self.assertEqual(item["category"], "思想卡")
        self.assertEqual(item["topic"], "活知识")
        self.assertIn("思想卡", item["tags"])
        self.assertEqual(item["source"]["kind"], "ai")
        self.assertIn("素材归档命名统一用小写英文加日期", item["body"])
        self.assertIn("## 我的批注", item["body"])
        self.assertIn("先在自己的项目里试运行两周", item["body"])
        items_before = len(self.core.list_items(self.std))
        r2 = self.svc.save_thought_as_item(tid, {"library_id": self.std})
        self.assertTrue(r2["already_saved"])
        self.assertEqual(r2["item_id"], r1["item_id"])
        self.assertEqual(len(self.core.list_items(self.std)), items_before, "幂等：不能重复建条目")
        self.assertEqual(self.svc.get_thought(tid)["saved_item_id"], r1["item_id"])
        # 转任务
        k1 = self.svc.save_thought_as_task(tid)
        self.assertTrue(k1["task_id"])
        self.assertFalse(k1["already_created"])
        tasks = task_svc.list_tasks(self.core)["tasks"]
        task = [x for x in tasks if x["id"] == k1["task_id"]][0]
        self.assertEqual(task["status"], "draft")
        self.assertTrue(task["title"].startswith("跟进："))
        self.assertIn("素材归档命名统一用小写英文加日期", task["goal"])
        self.assertEqual(task["source"]["section"], "思想卡")
        k2 = self.svc.save_thought_as_task(tid)
        self.assertTrue(k2["already_created"])
        self.assertEqual(len(task_svc.list_tasks(self.core)["tasks"]), len(tasks))

    def test_candidate_to_task_idempotent(self):
        a = "详情页首屏必须在一屏内说清核心卖点、适用人群与价格理由。"
        iid = self.item("详情页规则", "## 首屏\n\n" + a, category="工作规范")
        self.scan()
        item_ops.delete_item(self.core, iid)
        self.scan()
        cand = self.svc.list_candidates(status="pending", kind="archive_atom")[0]
        res = self.svc.candidate_to_task(cand["id"])
        self.assertTrue(res["task_id"])
        self.assertFalse(res["already_created"])
        task = [x for x in task_svc.list_tasks(self.core)["tasks"] if x["id"] == res["task_id"]][0]
        self.assertEqual(task["status"], "draft")
        self.assertTrue(task["title"].startswith("跟进："))
        self.assertIn("详情页首屏", task["goal"])
        self.assertEqual(task["source"]["section"], "活知识 · 待我定夺")
        self.assertTrue(task["source"]["quote"])
        # 候选本身保持待复核
        self.assertTrue([c for c in self.svc.list_candidates(status="pending") if c["id"] == cand["id"]])
        again = self.svc.candidate_to_task(cand["id"])
        self.assertTrue(again["already_created"])
        self.assertEqual(len([x for x in task_svc.list_tasks(self.core)["tasks"] if x["title"].startswith("跟进：")]), 1)
        self._assertGatewayError("NOT_FOUND", self.svc.candidate_to_task, "cnd_not_exist")


class GuideAndDreamTests(V030Base):
    """项6 首次引导开关 + 项7 夜读筛选 + 项8 阅读室呼应。"""

    def test_guide_done_persisted(self):
        ov = self.svc.overview()
        self.assertIs(ov["guide_done"], False)
        r = self.svc.set_guide({"done": True})
        self.assertTrue(r["guide_done"])
        self.assertIs(self.svc.overview()["guide_done"], True)
        self.svc.set_guide({"done": False})
        self.assertIs(self.svc.overview()["guide_done"], False)

    def _seed_rule_items(self):
        self.item("海报规则", "## 规则一\n\n海报主色不超过三种，标题字重保持一级对比，留白比装饰更重要。\n\n## 规则二\n\n交付前必须逐条对照验收清单，看不清的细节宁可放大三遍也不要猜。",
                  category="工作规范")
        self.item("素材规则", "## 命名\n\n素材归档命名统一用小写英文加日期，避免中文空格在跨系统拷贝时损坏。\n\n## 备份\n\n每周必须把项目源文件完整备份到离线硬盘，云端同步不能当作唯一备份。",
                  category="工作规范")

    def _inject_legacy_noise_atom(self):
        """模拟旧版抽取遗留的网页壳原子（来自公开来源，避免被公开尺子挡住）。"""
        src = self.svc.store.one("SELECT source_id FROM sources WHERE status='active' LIMIT 1")
        now = ex.utcnow()
        for i, (text, kind) in enumerate([("收藏", "claim"), ("深圳/设计爱好者/8天前/4575", "fact")]):
            aid = "atm_legacy_noise_%d" % i
            self.svc.store.run(
                "INSERT INTO atoms(atom_id,text,normalized,kind,layer,status,topic,tags_json,created_at,updated_at,last_seen_at) VALUES(?,?,?,?,?, 'active', '', '[]', ?,?,?)",
                (aid, text, ex.normalize_atom_text(text), kind, "source", now, now, now))
            self.svc.store.run(
                "INSERT INTO atom_sources(atom_id,source_id,source_version,content_hash,quote,char_start,char_end,heading,active,seen_at) VALUES(?,?,?,?,?,0,0,'',1,?)",
                (aid, src["source_id"], 1, "x", text, now))
        return ["atm_legacy_noise_0", "atm_legacy_noise_1"]

    def test_dream_uses_only_thinkable_public_atoms(self):
        self._mock_ready()
        self._seed_rule_items()
        # 一个网页剪藏噪声条目（真实抽取已过滤）+ 一条敏感资料
        self.item("网页剪藏", WEB_CLIP_BODY, category="网页剪藏", topic="海报", source={"kind": "url", "label": "小红书"})
        self.item("敏感合同", "## 保密\n\n报价与交付清单不得外发，不接入任何外部引擎，违者按合同追责。", category="合同", security_level="private")
        self.scan()
        noise_ids = self._inject_legacy_noise_atom()
        pub = self.svc._thinkable_public_atoms(limit=20)
        ids = {a["atom_id"] for a in pub}
        texts = "\n".join(a["text"] for a in pub)
        self.assertTrue(any("海报主色不超过三种" in a["text"] for a in pub))
        self.assertNotIn("收藏", texts)
        self.assertNotIn("深圳/设计爱好者", texts)
        self.assertNotIn("报价与交付清单", texts)
        for nid in noise_ids:
            self.assertNotIn(nid, ids)
        res = self.svc.dream({})
        self.assertGreaterEqual(res["created"], 1)
        for th in res["thoughts"]:
            for p in th["premises"]:
                self.assertNotIn(p["atom_id"], noise_ids)
                self.assertTrue(ex.is_thinkable(p["text"]))
            self.assertEqual(th["origin"], "ai")
        # 第二轮 mock 同样内容会被去重吞掉，不会重复刷屏
        res2 = self.svc.dream({})
        self.assertEqual(res2["created"], 0)

    def test_reader_echo_dream_premises_span_new_and_old(self):
        self._mock_ready()
        self._seed_rule_items()
        new_id = self.item(
            "《设计中的设计》阅读心得",
            "## 一句话读懂\n\n设计的本质不是制造新奇造型，而是把复杂问题整理成让人一眼明白的秩序。\n\n## 对我的启发\n\n做详情页时先整理信息层级，再谈视觉风格，层级清楚了风格才有落点。",
            category="阅读心得", topic="设计")
        self.scan()
        res = self.svc.dream({"focus": "reader", "item_id": new_id, "trigger": "reader"})
        self.assertGreaterEqual(res["created"], 1)
        self.assertEqual(res["focus"], "reader")
        self.assertEqual(res["item_id"], new_id)
        new_atom_ids = {a["atom_id"] for a in self.svc._atoms_for_item(new_id)}
        self.assertTrue(new_atom_ids)
        for th in res["thoughts"]:
            self.assertEqual(th["origin"], "reader")
            self.assertEqual(th["bucket"], "reading")
            pids = {p["atom_id"] for p in th["premises"]}
            self.assertTrue(pids & new_atom_ids, "至少要有一条前提来自刚入库的阅读心得")
            self.assertTrue(pids - new_atom_ids, "至少要有一条前提来自其它旧知识")
        # 重复调用不会重复生成
        res_again = self.svc.dream({"focus": "reader", "item_id": new_id})
        self.assertEqual(res_again["created"], 0)
        # 校验：缺 item_id / 无原子条目
        self._assertGatewayError("BAD_REQUEST", self.svc.dream, {"focus": "reader"})
        empty_id = self.item("空阅读心得", "", category="阅读心得", topic="设计")
        msg = self.svc.dream({"focus": "reader", "item_id": empty_id})
        self.assertEqual(msg["created"], 0)
        self.assertIn("message", msg)

    def test_reader_focus_requires_ai_ready(self):
        # 未授权时夜间思考 / 阅读呼应都走同一个闸门
        self._assertGatewayError("CONSENT_REQUIRED", self.svc.dream, {"focus": "reader", "item_id": "x"})


class StaticContractTests(unittest.TestCase):
    """前端与路由静态契约（不启动服务）。"""

    @classmethod
    def setUpClass(cls):
        cls.mj = open(os.path.join(WEB, "mind.js"), encoding="utf-8").read()
        cls.mc = open(os.path.join(WEB, "mind.css"), encoding="utf-8").read()
        cls.ask = open(os.path.join(WEB, "ask.js"), encoding="utf-8").read()
        cls.html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        cls.rd = open(os.path.join(WEB, "reader.js"), encoding="utf-8").read()
        cls.routes = open(os.path.join(SERVER, "routers", "mind.py"), encoding="utf-8").read()
        cls.ex = open(os.path.join(SERVER, "mind", "extract.py"), encoding="utf-8").read()

    def test_extract_contract(self):
        for k in ("def is_thinkable", "_WEB_UI_EXACT", "_META_LABEL", "_is_tag_line", "_is_web_clip", "in_comment", "_digit_dominant"):
            self.assertIn(k, self.ex)

    def test_routes_contract(self):
        for k in ('@router.get("/orphans")', '@router.post("/orphans/archive")', '@router.post("/guide")',
                  '@router.post("/thoughts/save-answer")', '@router.post("/thoughts/{thought_id}/save-item")',
                  '@router.post("/thoughts/{thought_id}/to-task")', '@router.post("/candidates/{candidate_id}/to-task")'):
            self.assertIn(k, self.routes)

    def test_mind_js_contract(self):
        for k in ("function renderGuide", "data-mx-action=\"guide-consent\"", "data-mx-action=\"guide-budget\"",
                  "data-mx-action=\"guide-dream\"", "data-mx-action=\"orphans-archive\"", "function orphansPanelHtml",
                  "async function archiveOrphans", "'/mind/orphans?limit=5'", "'/mind/orphans/archive'", "'/mind/guide'",
                  "data-mx-action=\"thought-save-item\"", "data-mx-action=\"thought-to-task\"",
                  "data-mx-action=\"candidate-to-task\"", "'/save-item'", "'/to-task'", "async function candidateToTask",
                  "auto_archive_days", "mxSetting_auto_archive_days", "openTab: openMindTab", "data-mx-action=\"open-unified-ask\"",
                  "来自阅读室", "mx-ask-unified-hint"):
            self.assertIn(k, self.mj, k)

    def test_mind_css_contract(self):
        for k in (".mx-guide-card", ".mx-guide-steps", ".mx-orphan-panel", ".mx-orphan-samples", ".mx-thought-exits", ".mx-origin-reader"):
            self.assertIn(k, self.mc, k)

    def test_ask_js_and_index_contract(self):
        for k in ("data-ask-mode=\"docs\"", "data-ask-mode=\"atoms\"", "askScopeWrap", "askEngineWrap", "askAtomModeWrap",
                  "id=\"askAtomMode\"", "askModeAtoms"):
            self.assertIn(k, self.html, k)
        for k in ("原子精答", "/mind/ask", "/mind/thoughts/save-answer", "data-ask-thought", "存为思想卡",
                  "function normalizeAtomData", "function loadAtomStatus", "function setMode", "ask_source"):
            self.assertIn(k, self.ask, k)

    def test_reader_js_contract(self):
        for k in ("rdEchoBtn", "echoDream", "focus: 'reader'", "/mind/scan", "让新知识与旧知识对话", "openTab('thoughts')"):
            self.assertIn(k, self.rd, k)


if __name__ == "__main__":
    unittest.main(verbosity=2)
