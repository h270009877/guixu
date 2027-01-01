# -*- coding: utf-8 -*-
"""归墟 · 活知识系统（Mind）自动化测试。

全部使用临时数据目录与 mock 模型，不联网。覆盖：
  * 首次扫描入账、原文变更、删除孤儿与自动归档候选；
  * 扫描失败/半途写入时不推进观察水位，恢复后能补齐；
  * 近似重复候选 → 合并 → 撤销 → 再次扫描不复活已合并原子；
  * 合并/移出/恢复后的原子与证据可追溯；
  * 公开资料可调用 mock AI，敏感资料被阻止出网且不能沉淀为思想；
  * 本地模式可读敏感资料，完成的本地回答可以沉淀为思想卡；
  * 今日预算、授权设置与输入校验。

运行：app/.venv/Scripts/python -m unittest app.tests.test_mind -v
（也可直接运行 app/.venv/Scripts/python app/tests/test_mind.py）
"""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core                                # noqa: E402
from mind.gateway import GatewayError                # noqa: E402
from mind.service import MindService                 # noqa: E402
from services import item_ops                        # noqa: E402


class MindTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mind-test-")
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

    def item(self, title, body, lib_id=None, security_level="public"):
        return self.core.create_item(lib_id or self.std, title, body, category="测试", topic="测试",
                                     security_level=security_level, confirm_sensitive=True)["id"]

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


class ScanAndCandidateTests(MindTestBase):
    def test_scan_change_remove_and_review_candidate(self):
        text = "采购验收必须同时核对到货批次、检验报告和发票金额，三者一致后进入付款流程并由仓库主管签字归档。"
        iid = self.item("采购验收规范", "## 验收\n\n" + text)
        s1 = self.scan()
        self.assertEqual(s1["new"], 1)
        self.assertEqual(s1["updated"], 0)
        self.assertEqual(s1["errors"], [])
        self.assertGreaterEqual(s1["atoms_added"], 1)
        digest1 = self.svc._kv_get("watch.digest")
        self.assertTrue(digest1)
        active1 = self.svc.list_atoms(limit=100)["items"]
        self.assertTrue(any(text[:16] in a["text"] for a in active1))

        # 同一版本再次扫描不会重复入账，也不会新增原子。
        s2 = self.scan()
        self.assertEqual((s2["new"], s2["updated"], s2["unchanged"]), (0, 0, 1))
        self.assertEqual(s2["atoms_added"], 0)

        # 真实变更 → 新版本；旧的证据失活，新文本成为活跃原子。
        changed = text + "若金额不一致，暂停付款并提交财务复核。"
        self.core.update_item(iid, {"body": "## 验收\n\n" + changed})
        s3 = self.scan()
        self.assertEqual(s3["updated"], 1)
        self.assertGreaterEqual(s3["atoms_added"], 1)
        active3 = self.svc.list_atoms(limit=100)["items"]
        self.assertTrue(any("暂停付款" in a["text"] for a in active3))
        self.assertFalse(any(a["text"] == text for a in active3))

        # 删除资料 → 证据失活 → 无证据原子进入 orphaned，并生成自动归档候选。
        item_ops.delete_item(self.core, iid)
        s4 = self.scan()
        self.assertEqual(s4["removed"], 1)
        self.assertGreaterEqual(s4["atoms_orphaned"], 1)
        orphans = self.svc.store.all("SELECT * FROM atoms WHERE status='orphaned'")
        self.assertTrue(orphans)
        cands = [c for c in self.svc.list_candidates(status="pending", kind="archive_atom")]
        self.assertTrue(cands)
        c = cands[0]
        result = self.svc.decide(c["id"], "accept", reason="测试归档")
        target = self.svc.store.one("SELECT * FROM atoms WHERE atom_id=?", (c["target_id"],))
        self.assertEqual(target["status"], "archived")
        dec = result["decision"]
        self.svc.undo_decision(dec["id"], reason="测试撤销归档")
        target2 = self.svc.store.one("SELECT * FROM atoms WHERE atom_id=?", (c["target_id"],))
        self.assertEqual(target2["status"], "orphaned")
        # 曾被 superseded 的归档候选，在原子复活后再次出现时应当重新打开。
        self.assertTrue(self.svc.store.one("SELECT id FROM candidates WHERE id=?", (c["id"],)))

    def test_failed_scan_does_not_advance_watermark(self):
        iid = self.item("观察水位", "## 规则\n\n观察水位只在完整成功并确认扫描期间没有新写入时推进，失败后下一轮必须自动补齐。")
        self.scan()
        old_digest = self.svc._kv_get("watch.digest")
        self.core.update_item(iid, {"body": "## 规则\n\n观察水位失败后必须补齐。\n\n新增一条独立事实：巡检记录要保留原始签名文件。"})
        self.assertTrue(self.svc.watch_tick(), "内容变化后 watch_tick 应检测到差异")

        original = self.svc._ingest_item

        def boom(*_args, **_kwargs):
            raise RuntimeError("模拟写入失败")
        self.svc._ingest_item = boom
        try:
            bad = self.scan()
        finally:
            self.svc._ingest_item = original
        self.assertTrue(bad["errors"])
        self.assertEqual(self.svc._kv_get("watch.digest"), old_digest, "失败扫描绝不能推进水位")
        self.assertTrue(self.svc.watch_tick(), "失败后下一轮 watch_tick 仍应发现差异")

        good = self.scan()
        self.assertEqual(good["errors"], [])
        self.assertEqual(good["updated"], 1)
        self.assertNotEqual(self.svc._kv_get("watch.digest"), old_digest)
        self.assertFalse(self.svc.watch_tick(), "补齐并推进水位后不应继续报警")

    def test_near_duplicate_merge_undo_and_no_resurrection(self):
        sentence = "周会纪要必须在会后二十四小时内上传，并由项目负责人核对行动项、负责人和截止日期，确认无误后抄送全体参会成员。"
        a = self.item("周会纪要一", "## 要求\n\n" + sentence)
        sentence_b = "周会纪要必须在会后二十四小时内上传，由项目负责人核对行动项、责任人及截止日期，确认之后抄送全体参会成员。"
        b = self.item("周会纪要二", "## 要求\n\n" + sentence_b)
        s = self.scan()
        self.assertEqual(s["new"], 2)
        cands = [c for c in self.svc.list_candidates(status="pending", kind="near_duplicate")]
        self.assertTrue(cands, "两篇资料中相同的长句应生成近似重复候选")
        c = cands[0]
        src = c["after"]["source_atom"]
        tgt = c["after"]["target_atom"]
        result = self.svc.decide(c["id"], "accept")
        src_row = self.svc.store.one("SELECT * FROM atoms WHERE atom_id=?", (src,))
        self.assertEqual(src_row["status"], "merged")
        self.assertEqual(src_row["merged_into"], tgt)
        self.assertEqual(self.svc.store.scalar("SELECT COUNT(*) FROM atom_sources WHERE atom_id=? AND active=1", (src,)), 0)
        self.assertGreaterEqual(self.svc.store.scalar("SELECT COUNT(*) FROM atom_sources WHERE atom_id=? AND active=1", (tgt,)), 2)

        # 再次扫描原文，被合并的原子不能复活；来源映射到保留下来的原子。
        again = self.scan()
        self.assertEqual(again["errors"], [])
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (src,))["status"], "merged")
        self.assertEqual(self.svc.store.scalar("SELECT COUNT(*) FROM atoms WHERE status='active'"), 1)

        dec = result["decision"]
        self.svc.undo_decision(dec["id"])
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (src,))["status"], "active")
        self.assertGreaterEqual(self.svc.store.scalar("SELECT COUNT(*) FROM atom_sources WHERE atom_id=? AND active=1", (src,)), 1)
        c_after = self.svc.store.one("SELECT status FROM candidates WHERE id=?", (c["id"],))
        self.assertEqual(c_after["status"], "pending")

        # 撤销后，两边原文仍然存在，核心数据未被合并改写。
        self.assertTrue(self.core.get_item(a)["title"] == "周会纪要一")
        self.assertTrue(self.core.get_item(b)["title"] == "周会纪要二")

    def test_superseded_candidate_reopens_when_still_relevant(self):
        sentence = "所有供应商报价必须由采购与财务两个岗位分别留存，禁止只保留聊天记录，最终归档到合同目录并设置查阅权限。"
        self.item("报价留档一", "## 留档\n\n" + sentence)
        self.item("报价留档二", "## 留档\n\n" + sentence.replace("禁止只保留", "不可仅保留").replace("并设置", "并设置好"))
        self.scan()
        c = [x for x in self.svc.list_candidates(status="pending", kind="near_duplicate")][0]
        self.svc.store.run("UPDATE candidates SET status='superseded',updated_at=? WHERE id=?", ("2020-01-01T00:00:00Z", c["id"]))
        added = self.svc._add_candidate("near_duplicate", c["title"], c["summary"], c["risk"], c["confidence"],
                                        c["target_type"], c["target_id"], c["evidence"], before=c["before"], after=c["after"],
                                        fingerprint=c["fingerprint"], run_id="run_reopen", related_id=c["related_id"])
        self.assertIsNotNone(added)
        c2 = self.svc.get_candidate(c["id"])
        self.assertEqual(c2["status"], "pending")
        self.assertEqual(c2["run_id"], "run_reopen")
        self.assertEqual(c2["decided_by"], "")


class AskPrivacyTests(MindTestBase):
    def setUp(self):
        super().setUp()
        self.pub_token = "公开灯塔协议要求每周五核对航标灯电池电量"
        self.sec_token = "机密翡翠路线只在每月第三个周二由值守人打开"
        self.item("公开灯塔手册", "## 巡检\n\n" + self.pub_token + "，并在巡检簿上记录签名。")
        self.sens = self.core.create_library("敏感资料库", "隐私测试", "sensitive")["library_id"]
        self.item("秘密行程", "## 行程\n\n" + self.sec_token + "。", lib_id=self.sens, security_level="private")
        s = self.scan()
        self.assertEqual(s["errors"], [])
        self._mock_ready()

    def test_public_ai_answer_and_save_thought(self):
        r = self.svc.ask({"question": self.pub_token, "mode": "ai"})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["provider"], "mock")
        self.assertTrue(r["citations"])
        saved = self.svc.save_ask(r["id"])
        self.assertFalse(saved["already_saved"])
        self.assertTrue(saved["thought_id"])
        again = self.svc.save_ask(r["id"])
        self.assertTrue(again["already_saved"])
        self.assertEqual(again["thought_id"], saved["thought_id"])

    def test_sensitive_never_reaches_ai_and_blocked_answer_cannot_be_saved(self):
        r = self.svc.ask({"question": self.sec_token, "mode": "ai"})
        self.assertEqual(r["status"], "blocked")
        self.assertEqual(r["provider"], "")
        self.assertTrue(r["citations"])
        self.assertIn("不会发送给云端模型", r["answer"])
        # mock provider 若被调用会返回"（本地演练）…"；这里必须是安全提示，而非模型回答。
        self.assertNotIn("本地演练", r["answer"])
        self.assertEqual(self.svc.store.scalar("SELECT COUNT(*) FROM ai_usage"), 0)
        self._assertGatewayError("BAD_STATE", self.svc.save_ask, r["id"])

        local = self.svc.ask({"question": self.sec_token, "mode": "local"})
        self.assertEqual(local["status"], "ok")
        self.assertEqual(local["provider"], "local")
        self.assertIn("翡翠路线", local["answer"])
        self.assertTrue(local["citations"])
        saved = self.svc.save_ask(local["id"])
        self.assertTrue(saved["thought_id"])
        # 本地沉淀的思想卡可以继续服务本地检索，但绝不能进入 AI 出网排序。
        ai_again = self.svc.ask({"question": self.sec_token, "mode": "ai"})
        self.assertEqual(ai_again["status"], "blocked")
        self.assertEqual(ai_again["provider"], "")

    def test_no_hit_is_not_blocked_and_uses_no_model(self):
        r = self.svc.ask({"question": "完全不存在的外星植物学名词XYZQWERTY", "mode": "ai"})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["provider"], "")
        self.assertEqual(r["citations"], [])
        self.assertIn("没有找到", r["answer"])
        self.assertEqual(self.svc.store.scalar("SELECT COUNT(*) FROM ai_usage"), 0)


class SettingsAndGatewayTests(MindTestBase):
    def test_mock_gateway_requires_consent_and_budget(self):
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-model",
                                   "ai_enabled": True, "outbound_enabled": True})
        gw = self.svc.gateway.status()
        self.assertTrue(gw["is_mock"])
        self.assertFalse(gw["can_call"])
        self.assertTrue(any("未开启活知识 AI" in x for x in gw["not_ready_reasons"]))
        self.svc.update_consent({"enabled": True, "allow_cloud": True})
        self.assertTrue(self.svc.gateway.status()["can_call"])
        self.svc.update_settings({"daily_budget": 0})
        low = self.svc.gateway.status()
        self.assertFalse(low["can_call"])
        self.assertTrue(any("预算" in x for x in low["not_ready_reasons"]))

    def test_update_consent_rejects_unknown_and_non_bool(self):
        before = self.svc.consent()
        self._assertGatewayError("BAD_REQUEST", self.svc.update_consent, {"enabled": "yes"})
        self._assertGatewayError("BAD_REQUEST", self.svc.update_consent, {"enabled": True, "allow_magic": True})
        self.assertEqual(self.svc.consent(), before)

    def test_update_settings_is_atomic_and_validated(self):
        before = self.svc.settings()
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"watcher_enabled": True, "dream_time": "27:99"})
        after = self.svc.settings()
        self.assertEqual(after["watcher_enabled"], before["watcher_enabled"], "校验失败时不应只写入前半套设置")
        self.assertEqual(after["dream_time"], before["dream_time"])
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"watch_interval": "很多"})
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"auto_dream": 1})
        self._assertGatewayError("BAD_REQUEST", self.svc.update_settings, {"daily_budget": True})
        ok = self.svc.update_settings({"watcher_enabled": True, "watch_interval": 9, "dream_time": "3:05", "daily_budget": 123})
        self.assertTrue(ok["watcher_enabled"])
        self.assertEqual(ok["watch_interval"], 9)
        self.assertEqual(ok["dream_time"], "03:05")
        self.assertEqual(ok["daily_budget"], 123)


class _CountingLock:
    """Delegates to the host's real RLock and counts critical-section entries."""
    def __init__(self, inner):
        self.inner = inner
        self.entries = 0

    def __enter__(self):
        self.entries += 1
        return self.inner.__enter__()

    def __exit__(self, *exc):
        return self.inner.__exit__(*exc)


class CoreConcurrencyTests(MindTestBase):
    def test_mind_core_calls_share_host_lock(self):
        # Production bug: a background watcher read through Core's shared
        # sqlite connection without core.lock and made GET /items fail with
        # sqlite3.InterfaceError while the original GUI was loading.
        probe = _CountingLock(self.core.lock)
        self.core.lock = probe
        self.item("并发边界", "并发读取与后台观察必须和归墟宿主请求共用同一把可重入锁。")

        before = probe.entries
        self.svc._watch_snapshot()
        self.assertGreater(probe.entries, before, "watcher snapshot must use core.lock")

        before = probe.entries
        self.svc.gateway.status()
        self.assertGreater(probe.entries, before, "gateway config reads must use core.lock")

        before = probe.entries
        self.svc.overview()
        self.assertGreater(probe.entries, before, "overview must use core.lock")

        before = probe.entries
        self.svc._audit("probe_test")
        self.assertGreater(probe.entries, before, "host audit logging must use core.lock")

        before = probe.entries
        result = self.svc.scan(trigger="manual")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["new"], 1)
        self.assertGreater(probe.entries, before, "scan reads must use core.lock")


if __name__ == "__main__":
    unittest.main(verbosity=2)
