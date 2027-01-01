# -*- coding: utf-8 -*-
"""中文自然词检索回退回归：临时数据，不触碰真实知识库。

运行：app/.venv/Scripts/python.exe -B app/tests/test_search_fallback_20261230.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SERVER = os.path.join(APP, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from mcp_runtime.gateway import Gateway  # noqa: E402


class SearchFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="guixu-search-fallback-")
        cls.core = Core(cls.tmp)
        cls.lib = cls.core.create_library("检索回退库A", "隔离测试")["library_id"]
        cls.other = cls.core.create_library("检索回退库B", "隔离测试")["library_id"]
        cls.a = cls.core.create_item(
            cls.lib, "《古代汉族女性服饰研究》读后笔记",
            "古代汉族女性服饰研究。服装设计重视传统纹样，古代服饰配色与海报构图也能互相借鉴。"
            "汉服与唐代服饰案例见笔记。" + "服饰配色与服饰纹样。" * 10,
            topic="服饰", tags=["服饰", "笔记"])
        cls.b = cls.core.create_item(
            cls.lib, "服装设计提示词整理",
            "服装设计提示词：服装配色、服装版型、服装摄影。" + "服装表现与服装材质。" * 8,
            topic="服装")
        cls.c = cls.core.create_item(
            cls.lib, "经济读后笔记",
            "传统" * 6 + "社会中的衣饰。服饰只是礼制的一部分，与海报图案不同。",
            topic="经济")
        cls.d = cls.core.create_item(
            cls.lib, "海报风格整理",
            "海报构图与海报字体。" + "海报配色与海报版式。" * 8,
            topic="设计")
        cls.other_item = cls.core.create_item(
            cls.other, "另一库的古代服装服饰笔记", "古代服装服装服饰海报只应属于库B。", topic="隔离")
        cls.element_parent = cls.core.create_item(
            cls.lib, "元素专用容器", "", topic="元素",
            elements=[{"type": "text", "title": "服饰细节", "body": "唐代女性衣饰与服装搭配设计。"}])
        cls.client = TestClient(create_app(cls.core, RuntimeConfig()), base_url="http://127.0.0.1")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.client.close()
            cls.core.db.close()
        finally:
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def ids(self, q, **kw):
        return [r["id"] for r in self.core.search(q, lib_id=self.lib, **kw)]

    def test_01_natural_word_recall_and_ranking(self):
        rows = self.core.search("古代服装", lib_id=self.lib)
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(rows[0]["id"], self.a["id"])
        self.assertIn(self.b["id"], [r["id"] for r in rows])
        self.assertEqual(set(rows[0]), {"id", "title", "category", "topic", "version", "updated", "snippet"})
        self.assertIn("古代", rows[0]["snippet"])
        self.assertLessEqual(len(self.core.search("古代服装", lib_id=self.lib, limit=1)), 1)

    def test_02_frequency_does_not_override_coverage(self):
        self.assertEqual(self.core.search("传统服饰", lib_id=self.lib)[0]["id"], self.a["id"])
        self.assertEqual(self.core.search("唐代服装", lib_id=self.lib)[0]["id"], self.a["id"])

    def test_03_multi_term_and_loose_word_order(self):
        top = self.core.search("古代 海报", lib_id=self.lib)[0]
        self.assertEqual(top["id"], self.a["id"])
        self.assertEqual(self.core.search("服装设计", lib_id=self.lib)[0]["id"] in (self.a["id"], self.b["id"]), True)

    def test_04_no_match_and_wildcards_are_not_expanded(self):
        for q in ("不存在甲乙丙", "%", "_", "！！？"):
            with self.subTest(q=q):
                self.assertEqual(self.core.search(q, lib_id=self.lib), [])

    def test_05_library_isolation(self):
        rows = self.core.search("古代服装", lib_id=self.lib)
        self.assertNotIn(self.other_item["id"], [r["id"] for r in rows])
        other_rows = self.core.search("古代服装", lib_id=self.other)
        self.assertEqual(other_rows[0]["id"], self.other_item["id"])

    def test_06_element_fallback_shape_and_archiving(self):
        rows = self.core.search("古代服装", lib_id=self.lib)
        els = [r for r in rows if r.get("kind") == "element"]
        self.assertEqual(len(els), 1)
        self.assertEqual(els[0]["id"], self.element_parent["id"])
        self.assertEqual(els[0]["parent_title"], "元素专用容器")
        self.assertEqual(set(els[0]), {"id", "el_id", "kind", "title", "el_type", "parent_title",
                                      "category", "topic", "version", "updated", "snippet"})
        self.core.set_archived(self.a["id"], True, actor="test", reason="检索回归")
        self.core.set_archived(self.element_parent["id"], True, actor="test", reason="检索回归")
        try:
            ids = self.ids("古代服装")
            self.assertNotIn(self.a["id"], ids)
            self.assertNotIn(self.element_parent["id"], ids)
            self.assertIn(self.b["id"], ids)
        finally:
            self.core.set_archived(self.a["id"], False, actor="test")
            self.core.set_archived(self.element_parent["id"], False, actor="test")
        self.assertEqual(self.ids("古代服装")[0], self.a["id"])

    def test_07_http_endpoint_uses_same_fallback(self):
        r = self.client.get("/api/v1/search", params={"q": "古代服装", "library_id": self.lib})
        self.assertEqual(r.status_code, 200, r.text[:300])
        body = r.json()
        self.assertGreater(body["hits"], 0)
        self.assertEqual(body["results"][0]["id"], self.a["id"])
        self.assertEqual(r.json()["results"][0].keys(), {"id", "title", "category", "topic", "version", "updated", "snippet"})

    def test_08_mcp_gateway_uses_same_fallback(self):
        gw = Gateway(self.core, start_workers=False)
        try:
            created = gw.admin_create_profile({"name": "search-fallback", "scopes": ["knowledge.read"],
                                               "library_ids": [self.lib], "max_security": "internal"})
            profile = gw.authenticate(created["token"])
            out = gw.search_knowledge(profile, {"q": "古代服装", "library_id": self.lib, "limit": 20})
            self.assertTrue(out["ok"], out)
            hits = out["data"]["hits"]
            self.assertGreater(out["data"]["count"], 0)
            self.assertEqual(hits[0]["id"], self.a["id"])
            self.assertIn("古代", hits[0]["snippet"])
        finally:
            gw.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
