# -*- coding: utf-8 -*-
"""审计回归：批注 scope 隔离与前端旧响应丢弃。

运行：app/.venv/Scripts/python.exe app/tests/test_audit_20261229_round3_reader.py
"""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core  # noqa: E402
from errors import ApiError  # noqa: E402
from services import reading_annotations as ra  # noqa: E402


class AnnotationScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-audit3-ann-")
        self.core = Core(self.tmp)
        self.lib = self.core.create_library("审计阅读库")["library_id"]
        self.item = self.core.create_item(self.lib, "审计条目", "正文原句，总结原句。", topic="阅读")
        self.iid = self.item["id"]
        self.sid = ra.add_annotation(self.core, self.iid, {
            "scope": "summary", "quote": "总结原句", "note": "总结批注"})["annotation"]["id"]
        self.bid = ra.add_annotation(self.core, self.iid, {
            "scope": "body", "quote": "正文原句", "note": "正文批注"})["annotation"]["id"]

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_wrong_scope_cannot_update_or_delete(self):
        for call in (
            lambda: ra.update_annotation(self.core, self.iid, self.sid, {"note": "越界修改"}, "body"),
            lambda: ra.delete_annotation(self.core, self.iid, self.sid, "body"),
        ):
            with self.assertRaises(ApiError) as cm:
                call()
            self.assertEqual(cm.exception.code, "annotation_not_found")
        summary = ra.list_annotations(self.core, self.iid, "summary")["annotations"]
        self.assertEqual([(a["id"], a["note"]) for a in summary], [(self.sid, "总结批注")])

    def test_correct_scope_and_all_scope_keep_working(self):
        updated = ra.update_annotation(self.core, self.iid, self.sid, {"note": "总结新批注"}, "summary")
        self.assertEqual(updated["annotation"]["note"], "总结新批注")
        all_ids = {a["id"] for a in ra.list_annotations(self.core, self.iid)["annotations"]}
        self.assertEqual(all_ids, {self.sid, self.bid})
        ra.delete_annotation(self.core, self.iid, self.sid, "summary")
        self.assertEqual([a["id"] for a in ra.list_annotations(self.core, self.iid, "summary")["annotations"]], [])
        self.assertEqual([a["id"] for a in ra.list_annotations(self.core, self.iid, "body")["annotations"]], [self.bid])


class AnnotationClientRaceContractTests(unittest.TestCase):
    """JS 行为契约：保存/删除响应必须按身份与 mutation 代次校验后才写 UI 状态。"""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8") as f:
            cls.js = f.read()

    def test_mutation_epoch_and_identity_guards(self):
        self.assertIn("mutationSeq: 0", self.js)
        self.assertIn("clearArticle", self.js)
        self.assertIn("state.seq++; state.mutationSeq++;", self.js)
        self.assertGreaterEqual(self.js.count("mut !== state.mutationSeq"), 2)
        self.assertIn("art !== state.article || itemId !== state.itemId || scope !== state.scope", self.js)


class AiEditSnapshotContractTests(unittest.TestCase):
    """AI 改写只能替换发出请求时的同一份内容，不能用旧快照覆盖等待期间的新输入。"""

    def test_ai_result_is_guarded_by_fresh_source_identity(self):
        with open(os.path.join(WEB, "reading-menu.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("const fresh = window.GxReadingDoc && typeof window.GxReadingDoc.info === 'function'", js)
        self.assertIn("fresh.md === md && fresh.scope === scope && fresh.libId === c.ctx.doc.libId", js)
        self.assertIn("fresh.kind === c.ctx.doc.kind", js)
        self.assertIn("if (!sameSource) throw new Error", js)
        self.assertLess(js.index("if (!sameSource) throw new Error"), js.index("await window.GxReadingDoc.save(scope, next)"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
