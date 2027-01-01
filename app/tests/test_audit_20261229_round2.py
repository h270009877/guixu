# -*- coding: utf-8 -*-
"""2026-12-29 第二轮审计回归：自动化工具不得读取/处置非公开候选。

运行：app/.venv/Scripts/python.exe app/tests/test_audit_20261229_round2.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core                              # noqa: E402
from mind.service import MindService               # noqa: E402
from services import item_ops                      # noqa: E402
from services.automation import AutomationService  # noqa: E402


class AutomationReviewBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-audit2-auto-")
        self.core = Core(self.tmp)
        self.mind = MindService(self.core)
        self.lib = self.core.create_library("审计通用库", "审计", "standard")["library_id"]
        self.auto = AutomationService(self.core, self.mind)

    def tearDown(self):
        try:
            self.mind.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    def _orphan_candidate(self, text, security="public", title="审计资料"):
        item = self.core.create_item(self.lib, title, "## 条款\n\n" + text, category="审计",
                                     topic="审计", security_level=security, confirm_sensitive=True)
        self.mind.scan("manual")
        item_ops.delete_item(self.core, item["id"])
        self.mind.scan("manual")
        for row in self.mind.store.all("SELECT id,target_id FROM candidates WHERE kind='archive_atom' AND status='pending'"):
            atom = self.mind.store.one("SELECT text FROM atoms WHERE atom_id=?", (row["target_id"],))
            if atom and atom["text"] == text:
                return row["id"], row["target_id"]
        self.fail("未生成失据归档候选")

    def test_list_review_never_exposes_private_candidate(self):
        secret = "并购底价不得外传：星河项目最高报价八千万元。"
        cid, _ = self._orphan_candidate(secret, security="private", title="星河机密")
        # 人工列表仍可见（原功能不变），但自动化工具只能看到公开候选。
        self.assertIn(cid, [c["id"] for c in self.mind.list_candidates(status="pending")])
        ok, res = self.auto.call_tool("list_review", {"limit": 20})
        self.assertTrue(ok, res)
        self.assertNotIn(cid, [x["id"] for x in res["items"]])
        self.assertNotIn("星河项目最高报价", json.dumps(res, ensure_ascii=False))
        self.assertEqual(res["pending_total"], 0, "非公开候选的数量也不应暴露给自动化")

    def test_decide_review_refuses_private_candidate_without_side_effects(self):
        secret = "高级客户名单不得外传：杏花、青鸟两家尚未公开。"
        cid, atom_id = self._orphan_candidate(secret, security="private", title="客户机密")
        ok, res = self.auto.call_tool("decide_review", {"ids": [cid], "action": "accept", "reason": "审计"})
        self.assertTrue(ok, res)
        self.assertEqual(res["done"], 0)
        self.assertEqual([x["code"] for x in res["failed"]], ["NOT_PUBLIC"])
        self.assertEqual(self.mind.store.one("SELECT status FROM candidates WHERE id=?", (cid,))["status"], "pending")
        self.assertEqual(self.mind.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom_id,))["status"], "orphaned")
        self.assertEqual(self.mind.store.scalar("SELECT COUNT(*) FROM decisions"), 0)

    def test_public_candidate_still_visible_and_decidable(self):
        text = "所有对外交付文件必须保留版本号与审批人，发布前由项目负责人复核。"
        cid, _ = self._orphan_candidate(text, security="public", title="公开流程")
        ok, res = self.auto.call_tool("list_review", {"limit": 20})
        self.assertTrue(ok, res)
        self.assertIn(cid, [x["id"] for x in res["items"]])
        self.assertEqual(res["pending_total"], 1)
        ok, res = self.auto.call_tool("decide_review", {"ids": [cid], "action": "dismiss", "reason": "公开候选演练"})
        self.assertTrue(ok, res)
        self.assertEqual((res["done"], res["failed"]), (1, []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
