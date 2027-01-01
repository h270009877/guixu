# -*- coding: utf-8 -*-
"""v0.32 回归：归墟后端「提取问答」归档接口（去重 / 批内去重 / 逐条失败隔离 / 重试）。

运行：app/.venv/Scripts/python.exe app/tests/test_qa_archive_v032.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import ApiError, Core             # noqa: E402
from services import qa_archive as QA       # noqa: E402


def _qa(q, a, **kw):
    d = {"question": q, "answer": a}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-qa-")
        self.core = Core(self.tmp)
        self.std = self.core.create_library("全部知识", "问答归档测试", "standard")["library_id"]
        self.app = create_app(self.core, RuntimeConfig())
        self.cli = TestClient(self.app, base_url="http://127.0.0.1")

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _archive(self, items, **kw):
        payload = {"library_id": self.std, "items": items}
        payload.update(kw)
        return self.cli.post("/api/v1/qa/archive", json=payload)

    def _items(self):
        return self.core.list_items(self.std, limit=5000)

    def _ledger(self):
        p = os.path.join(self.tmp, *QA.LEDGER_REL.split("/"))
        if not os.path.isfile(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)


class TargetsTests(Base):
    def test_targets_defaults_and_sensitive_filtered(self):
        self.core.create_library("客户合同库", "敏感库", "sensitive")
        r = self.cli.get("/api/v1/qa/targets")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertIs(d["ok"], True)
        names = [x["name"] for x in d["libraries"]]
        self.assertIn("全部知识", names)
        self.assertNotIn("客户合同库", names)
        self.assertEqual(d["default_library_id"], self.std)
        self.assertEqual(d["default_category"], "问答归档")
        self.assertEqual(d["default_topic"], "问答归档")


class ArchiveTests(Base):
    def test_archive_writes_full_qa_and_ledger(self):
        q1 = "如何在归墟里新建一个知识库？\n第二行补充说明"
        a1 = "点左侧「知识库」→ 新建，填名字即可。\n\n要点：\n1. 名字不能有空字符\n2. 建完自动切换"
        r = self._archive([
            _qa(q1, a1, category="问答归档/使用技巧", tags=["归墟", "新建"], source={"window_title": "DeepSeek", "app": "Chrome"}),
            _qa("第二个问题", "第二个答案", title="自定义标题"),
        ])
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["summary"], {"total": 2, "saved": 2, "duplicate": 0, "failed": 0})
        items = self._items()
        self.assertEqual(len(items), 2)
        by_title = {x["title"]: x for x in items}
        t1 = QA.derive_title(q1)
        self.assertIn(t1, by_title)
        full = self.core.get_item(by_title[t1]["id"])
        body = full["body"]
        # 问题与答案完整写入（不截断、分行保留）
        self.assertIn("如何在归墟里新建一个知识库？\n第二行补充说明", body)
        self.assertIn(a1, body)
        self.assertIn("## 问题", body)
        self.assertIn("## 答案", body)
        self.assertIn("DeepSeek", body)
        self.assertEqual(full["security_level"], "internal")
        self.assertIn("问答归档", full["tags"])
        self.assertIn("归墟", full["tags"])
        self.assertEqual(full["category"], "问答归档/使用技巧")
        # 指纹文件 + 账本
        folder = self.core._path_of(full["id"])
        fp_file = os.path.join(folder, "扩展", "问答指纹.json")
        self.assertTrue(os.path.isfile(fp_file))
        with open(fp_file, encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["fingerprint"], QA.fingerprint(q1, a1))
        led = self._ledger()
        self.assertIn(QA.fingerprint(q1, a1), led["items"])
        # 自定义标题 / 默认分类
        t2 = by_title["自定义标题"]
        self.assertEqual(self.core.get_item(t2["id"])["category"], "问答归档")

    def test_second_archive_skips_duplicates(self):
        r1 = self._archive([_qa("问题A", "答案A"), _qa("问题B", "答案B")])
        self.assertEqual(r1.json()["summary"]["saved"], 2)
        n_before = len(self._items())
        r2 = self._archive([_qa("问题A", "答案A"), _qa("问题C", "答案C")])
        d = r2.json()
        self.assertEqual(d["summary"], {"total": 2, "saved": 1, "duplicate": 1, "failed": 0})
        dup = d["duplicates"][0]
        self.assertEqual(dup["index"], 0)
        self.assertTrue(dup["existing_item_id"])
        self.assertIn("已跳过", dup["message"])
        self.assertEqual(len(self._items()), n_before + 1)
        # 空白差异不影响指纹
        r3 = self._archive([_qa("  问题A\n", "答案A   ")])
        self.assertEqual(r3.json()["summary"]["duplicate"], 1)

    def test_batch_duplicate_within_same_request(self):
        r = self._archive([_qa("重复问", "重复答"), _qa("重复问", "重复答")])
        d = r.json()
        self.assertEqual(d["summary"], {"total": 2, "saved": 1, "duplicate": 1, "failed": 0})
        self.assertEqual(d["duplicates"][0]["index"], 1)
        self.assertEqual(d["duplicates"][0]["existing_index"], 0)
        self.assertEqual(len(self._items()), 1)

    def test_duplicate_detected_even_if_ledger_lost(self):
        self._archive([_qa("账本丢了也要认出来", "答案内容")])
        os.remove(os.path.join(self.tmp, *QA.LEDGER_REL.split("/")))
        r = self._archive([_qa("账本丢了也要认出来", "答案内容")])
        d = r.json()
        self.assertEqual(d["summary"]["duplicate"], 1)
        self.assertTrue(d["duplicates"][0]["existing_item_id"])
        # 自愈：账本被补回
        led = self._ledger()
        self.assertIn(QA.fingerprint("账本丢了也要认出来", "答案内容"), led["items"])

    def test_failed_items_do_not_block_others_and_can_retry(self):
        r = self._archive([
            _qa("正常一", "答案一"),
            _qa("", "没有问题的空条目"),
            _qa("没有答案", "   "),
            _qa("正常二", "答案二"),
        ])
        d = r.json()
        self.assertEqual(d["summary"], {"total": 4, "saved": 2, "duplicate": 0, "failed": 2})
        codes = {f["index"]: f for f in d["failed"]}
        self.assertEqual(codes[1]["error"], "empty_question")
        self.assertEqual(codes[2]["error"], "empty_answer")
        self.assertIs(codes[2]["retryable"], False)
        self.assertEqual(len(self._items()), 2)

        # 单条写库抛错 → 只失败这一条，其它照常；错误标为可重试
        real_create = self.core.create_item

        def flaky(lib_id, title, *a, **kw):
            if title == QA.derive_title("会失败的一条"):
                raise ApiError("disk_busy", "写入繁忙", 503)
            return real_create(lib_id, title, *a, **kw)

        with mock.patch.object(self.core, "create_item", side_effect=flaky):
            r2 = self._archive([
                _qa("会失败的一条", "答案X", source={"window_title": "flag-me"}),
                _qa("不受影响的一条", "答案Y"),
            ])
        d2 = r2.json()
        self.assertEqual(d2["summary"], {"total": 2, "saved": 1, "duplicate": 0, "failed": 1})
        fail = d2["failed"][0]
        self.assertIs(fail["retryable"], True)
        self.assertEqual(fail["error"], "disk_busy")
        self.assertIn("写入繁忙", fail["message"])
        # 失败的没进账本 / 没写库 → 重试可成功且只写一次
        r3 = self._archive([_qa("会失败的一条", "答案X", source={"window_title": "flag-me"})])
        self.assertEqual(r3.json()["summary"]["saved"], 1)

    def test_too_long_rejected_not_truncated(self):
        long_a = "字" * (QA.MAX_ANSWER + 10)
        r = self._archive([_qa("超长答案", long_a), _qa("正常", "ok")])
        d = r.json()
        self.assertEqual(d["summary"]["saved"], 1)
        self.assertEqual(d["failed"][0]["error"], "answer_too_long")
        self.assertIs(d["failed"][0]["retryable"], False)

    def test_validation_and_sensitive_library(self):
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": self.std, "items": "not-array"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_items")
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": self.std, "items": []})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "empty_items")
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": self.std, "items": [_qa("q", "a")] * (QA.MAX_ITEMS + 1)})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "too_many_items")
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": "lib_nope", "items": [_qa("q", "a")]})
        self.assertEqual(r.status_code, 404)
        sens = self.core.create_library("敏感资料库", "s", "sensitive")["library_id"]
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": sens, "items": [_qa("q", "a")]})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "library_sensitive")
        # 非法分类退回默认
        r = self._archive([_qa("分类非法", "退回默认", category="a/b/c/d/e")])
        self.assertEqual(r.json()["summary"]["saved"], 1)
        self.assertEqual(self.core.get_item(r.json()["saved"][0]["item_id"])["category"], "问答归档")

    def test_tolerates_malformed_items(self):
        r = self._archive(["not-a-dict", _qa("ok问题", "ok答案")])
        d = r.json()
        self.assertEqual(d["summary"]["saved"], 1)
        self.assertEqual(d["failed"][0]["error"], "empty_question")

    def test_log_action_recorded_without_content(self):
        self._archive([_qa("日志检查问题", "日志检查答案", tags=["x"])])
        logp = os.path.join(self.tmp, "日志", "软件日志.jsonl")
        with open(logp, encoding="utf-8") as f:
            lines = [json.loads(ln) for ln in f if ln.strip()]
        acts = [x for x in lines if x.get("action") == "qa_archive"]
        self.assertEqual(len(acts), 1)
        self.assertIn("成功 1 条", acts[0]["summary"])
        self.assertNotIn("日志检查答案", json.dumps(acts[0], ensure_ascii=False))


class CheckTests(Base):
    def test_check_marks_duplicates_without_writing(self):
        self._archive([_qa("已经存在的问题", "已经存在的答案")])
        before = len(self._items())
        r = self.cli.post("/api/v1/qa/check", json={"library_id": self.std, "items": [
            _qa("已经存在的问题", "已经存在的答案"),
            _qa("全新的问题", "全新的答案"),
            _qa("全新的问题", "全新的答案"),
        ]})
        self.assertEqual(r.status_code, 200, r.text)
        res = r.json()["results"]
        self.assertEqual(len(res), 3)
        self.assertIs(res[0]["duplicate"], True)
        self.assertTrue(res[0]["existing_item_id"])
        self.assertIs(res[1]["duplicate"], False)
        self.assertIs(res[2]["duplicate"], True)
        self.assertEqual(r.json()["summary"]["duplicate"], 2)
        self.assertEqual(len(self._items()), before)   # 只读，不写库

    def test_check_validation(self):
        r = self.cli.post("/api/v1/qa/check", json={"library_id": self.std, "items": []})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
