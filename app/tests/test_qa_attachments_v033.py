# -*- coding: utf-8 -*-
"""v0.33 回归：提取问答归档的「生成文件附件」（HTML / PDF / MD）。

验证：附件写入 附件/ 目录（字节一致）、关联关系写入 扩展/问答附件.json 与正文「## 附件」、
校验（格式 / 大小 / 数量 / 空文件 / 缺失 / 合计上限）失败不写半截数据且带 retryable、
重复问答不重复保存附件并回传原条目附件、预检返回原条目附件数、附件名清洗与重名处理。

运行：app/.venv/Scripts/python.exe app/tests/test_qa_attachments_v033.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from services import qa_archive as QA       # noqa: E402


def _qa(q, a, **kw):
    d = {"question": q, "answer": a}
    d.update(kw)
    return d


def _att(path, name=None, **kw):
    d = {"path": path}
    if name is not None:
        d["name"] = name
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-qatt-")
        self.core = Core(self.tmp)
        self.std = self.core.create_library("全部知识", "问答附件测试", "standard")["library_id"]
        self.app = create_app(self.core, RuntimeConfig())
        self.cli = TestClient(self.app, base_url="http://127.0.0.1")
        self.files = tempfile.mkdtemp(prefix="guixu-qatt-files-")

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
            shutil.rmtree(self.files, ignore_errors=True)

    def _make(self, name, data):
        p = os.path.join(self.files, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def _archive(self, items, **kw):
        payload = {"library_id": self.std, "items": items}
        payload.update(kw)
        r = self.cli.post("/api/v1/qa/archive", json=payload)
        return r

    def _items(self):
        return self.core.list_items(self.std, limit=5000)

    def _folder(self, item_id):
        return self.core._path_of(item_id)


class AttachmentSaveTests(Base):
    def test_attachments_saved_with_association(self):
        md = self._make("报告.md", "# 拾页方案\n\n正文 A 组内容".encode("utf-8"))
        html = self._make("看板.html", "<!doctype html><html><head><title>看板</title></head><body>看板内容</body></html>".encode("utf-8"))
        pdf = self._make("手册.pdf", b"%PDF-1.4\n%fake pdf bytes for test\n1 0 obj\n<<>>\nendobj\n")
        r = self._archive([
            _qa("生成一份报告", "报告已生成，见附件。", attachments=[
                _att(md, "拾页方案.md", matched_by="filename", evidence="答案里提到了文件名「拾页方案.md」", score=82),
                _att(html, matched_by="content", evidence="内容与答案高度吻合", score=41),
                _att(pdf, "手册.pdf", matched_by="time", evidence="修改时间紧跟在回答之后", score=30),
            ]),
            _qa("没有附件的问答", "纯文本答案"),
        ])
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["summary"], {"total": 2, "saved": 2, "duplicate": 0, "failed": 0})
        s0 = d["saved"][0]
        self.assertEqual(s0["attachment_count"], 3)
        self.assertEqual([a["name"] for a in s0["attachments"]], ["拾页方案.md", "看板.html", "手册.pdf"])
        self.assertEqual([a["rel"] for a in s0["attachments"]], ["附件/拾页方案.md", "附件/看板.html", "附件/手册.pdf"])
        self.assertEqual([a["format"] for a in s0["attachments"]], ["MD", "HTML", "PDF"])
        self.assertEqual(s0["attachments"][2]["size"], os.path.getsize(pdf))
        with open(md, "rb") as fh:
            self.assertEqual(s0["attachments"][0]["sha256"], hashlib.sha256(fh.read()).hexdigest())

        full = self.core.get_item(s0["item_id"])
        folder = self._folder(s0["item_id"])
        # 附件原文件字节一致
        for name, src in (("拾页方案.md", md), ("看板.html", html), ("手册.pdf", pdf)):
            saved = os.path.join(folder, "附件", name)
            self.assertTrue(os.path.isfile(saved), saved)
            with open(src, "rb") as f1, open(saved, "rb") as f2:
                self.assertEqual(f1.read(), f2.read())
        # 关联关系随条目保存：扩展/问答附件.json
        meta_p = os.path.join(folder, "扩展", "问答附件.json")
        self.assertTrue(os.path.isfile(meta_p))
        with open(meta_p, encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["schema"], "guixu.qa_attachments@1.0")
        self.assertEqual(meta["fingerprint"], QA.fingerprint("生成一份报告", "报告已生成，见附件。"))
        self.assertEqual(len(meta["attachments"]), 3)
        a0, a1, a2 = meta["attachments"]
        self.assertEqual(a0["name"], "拾页方案.md")
        self.assertEqual(a0["format"], "MD")
        self.assertEqual(a0["matched_by"], "filename")
        self.assertIn("拾页方案.md", a0["evidence"])
        self.assertEqual(a0["score"], 82)
        self.assertEqual(a0["original_path"], os.path.abspath(md))
        self.assertEqual(a0["size"], os.path.getsize(md))
        self.assertTrue(a0["sha256"] and len(a0["sha256"]) == 64)
        self.assertTrue(a0["mtime"])
        self.assertEqual(a1["rel"], "附件/看板.html")
        self.assertEqual(a2["format"], "PDF")
        # 正文包含「## 附件」与归属依据
        body = full["body"]
        self.assertIn("## 附件", body)
        self.assertIn("**拾页方案.md**（MD", body)
        self.assertIn("归属依据：答案里提到了文件名「拾页方案.md」", body)
        self.assertIn("**手册.pdf**（PDF", body)
        self.assertIn("## 问题", body)
        self.assertIn("## 答案", body)
        # 指纹文件里记录了附件名
        with open(os.path.join(folder, "扩展", "问答指纹.json"), encoding="utf-8") as f:
            fp_meta = json.load(f)
        self.assertEqual(fp_meta["attachments"], ["拾页方案.md", "看板.html", "手册.pdf"])
        # 接口：条目详情带附件清单（归墟前端附件区可直接下载）
        it = self.cli.get("/api/v1/items/" + s0["item_id"]).json()["item"]
        names = sorted(a["name"] for a in it.get("attachments") or [])
        self.assertEqual(names, sorted(["拾页方案.md", "看板.html", "手册.pdf"]))
        # 没有附件的条目照常保存
        s1 = d["saved"][1]
        self.assertEqual(s1["attachment_count"], 0)
        self.assertNotIn("## 附件", self.core.get_item(s1["item_id"])["body"])

    def test_attachment_names_sanitized_and_deduped(self):
        p1 = self._make("a.md", b"# one\n")
        p2 = self._make("sub/evil.html", b"<h1>two</h1>")
        p3 = self._make("dir2/b.md", b"# three\n")
        r = self._archive([_qa("重名附件", "三个文件同名", attachments=[
            _att(p1, "..\\..\\报告.md"),
            _att(p2, "报告.html"),
            _att(p3, "../../报告.MD"),
        ])])
        d = r.json()
        self.assertEqual(d["summary"]["saved"], 1)
        names = [a["name"] for a in d["saved"][0]["attachments"]]
        self.assertEqual(names, ["报告.md", "报告.html", "报告_2.md"])
        folder = self._folder(d["saved"][0]["item_id"])
        # 没有写到 附件/ 之外
        self.assertFalse(os.path.exists(os.path.join(folder, "报告.md")))
        for n in names:
            self.assertTrue(os.path.isfile(os.path.join(folder, "附件", n)))
        # meta 里的 name 与文件一致
        with open(os.path.join(folder, "扩展", "问答附件.json"), encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual([a["name"] for a in meta["attachments"]], names)
        self.assertEqual([a["rel"] for a in meta["attachments"]], ["附件/" + n for n in names])


class AttachmentFailureTests(Base):
    def test_missing_file_fails_only_that_item_and_is_retryable(self):
        good = self._make("ok.md", b"# ok\n")
        r = self._archive([
            _qa("附件丢了的问答", "答案", attachments=[_att(os.path.join(self.files, "nope.pdf"), "nope.pdf")]),
            _qa("正常的问答", "答案", attachments=[_att(good)]),
        ])
        d = r.json()
        self.assertEqual(d["summary"], {"total": 2, "saved": 1, "duplicate": 0, "failed": 1})
        f = d["failed"][0]
        self.assertEqual(f["index"], 0)
        self.assertEqual(f["error"], "attachment_missing")
        self.assertIs(f["retryable"], True)
        self.assertIn("nope.pdf", f["message"])
        self.assertEqual([x["title"] for x in self._items()], ["正常的问答"])
        # 补上文件后重试 → 成功且带附件
        again = self._make("nope.pdf", b"%PDF-1.4\nretry\n")
        r2 = self._archive([_qa("附件丢了的问答", "答案", attachments=[_att(again, "nope.pdf")])])
        d2 = r2.json()
        self.assertEqual(d2["summary"]["saved"], 1)
        self.assertEqual(d2["saved"][0]["attachments"][0]["name"], "nope.pdf")
        self.assertEqual(len(self._items()), 2)

    def test_type_size_count_empty_rejected_before_write(self):
        ok = self._make("ok.md", b"# ok\n")
        exe = self._make("tool.exe", b"MZ....")
        empty = self._make("empty.md", b"")
        big = os.path.join(self.files, "big.pdf")
        with open(big, "wb") as f:
            f.truncate(QA.MAX_ATTACH_BYTES + 1)   # 稀疏文件，不占磁盘
        r = self._archive([
            _qa("类型不支持的附件", "答", attachments=[_att(exe, "tool.exe")]),
            _qa("空附件", "答", attachments=[_att(empty, "empty.md")]),
            _qa("太大的附件", "答", attachments=[_att(big, "big.pdf")]),
            _qa("附件太多", "答", attachments=[_att(ok, f"f{i}.md") for i in range(QA.MAX_ATTACHMENTS + 1)]),
            _qa("正确的", "答", attachments=[_att(ok)]),
        ])
        d = r.json()
        self.assertEqual(d["summary"], {"total": 5, "saved": 1, "duplicate": 0, "failed": 4})
        by = {f["index"]: f for f in d["failed"]}
        self.assertEqual(by[0]["error"], "attachment_type")
        self.assertIs(by[0]["retryable"], False)
        self.assertEqual(by[1]["error"], "attachment_empty")
        self.assertEqual(by[2]["error"], "attachment_too_large")
        self.assertIs(by[2]["retryable"], False)
        self.assertIn("15.00 MB", by[2]["message"])
        self.assertEqual(by[3]["error"], "too_many_attachments")
        # 只有「正确的」这一条进了库，没有半截数据
        self.assertEqual([x["title"] for x in self._items()], ["正确的"])

    def test_batch_total_limit(self):
        old = QA.MAX_ATTACH_TOTAL
        QA.MAX_ATTACH_TOTAL = 50
        try:
            a = self._make("a.md", b"x" * 40)
            b = self._make("b.md", b"y" * 40)
            r = self._archive([
                _qa("第一条", "答案", attachments=[_att(a)]),
                _qa("第二条", "答案", attachments=[_att(b)]),
            ])
            d = r.json()
            self.assertEqual(d["summary"], {"total": 2, "saved": 1, "duplicate": 0, "failed": 1})
            self.assertEqual(d["failed"][0]["index"], 1)
            self.assertEqual(d["failed"][0]["error"], "attachments_too_large")
            self.assertIs(d["failed"][0]["retryable"], False)
        finally:
            QA.MAX_ATTACH_TOTAL = old

    def test_check_and_archive_report_existing_attachments(self):
        md = self._make("方案.md", "# 方案\n".encode("utf-8"))
        r1 = self._archive([_qa("带附件的问答", "答案正文", attachments=[_att(md, "方案.md")])])
        self.assertEqual(r1.json()["summary"]["saved"], 1)
        item_id = r1.json()["saved"][0]["item_id"]
        # 预检：标为重复，并带原条目附件数
        r2 = self.cli.post("/api/v1/qa/check", json={"library_id": self.std, "items": [_qa("带附件的问答", "答案正文")]})
        res = r2.json()["results"][0]
        self.assertIs(res["duplicate"], True)
        self.assertEqual(res["existing_item_id"], item_id)
        self.assertEqual(res["existing_attachment_count"], 1)
        # 再次归档（指纹只看问答，不看附件）→ 重复跳过，不重复保存附件
        r3 = self._archive([_qa("带附件的问答", "答案正文", attachments=[_att(md, "方案.md")])])
        d = r3.json()
        self.assertEqual(d["summary"], {"total": 1, "saved": 0, "duplicate": 1, "failed": 0})
        dup = d["duplicates"][0]
        self.assertEqual(dup["existing_item_id"], item_id)
        self.assertEqual(dup["existing_attachments"], ["方案.md"])
        self.assertIn("已有 1 个附件", dup["message"])
        self.assertEqual(len(self._items()), 1)
        folder = self._folder(item_id)
        self.assertEqual(os.listdir(os.path.join(folder, "附件")).count("方案.md"), 1)
        # 同一批内的重复：第 2 条跳过并说明第 1 条带的附件
        r4 = self._archive([
            _qa("同批重复", "同批答案", attachments=[_att(md, "方案.md")]),
            _qa("同批重复", "同批答案", attachments=[_att(md, "方案.md")]),
        ])
        d4 = r4.json()
        self.assertEqual(d4["summary"], {"total": 2, "saved": 1, "duplicate": 1, "failed": 0})
        self.assertEqual(d4["duplicates"][0]["existing_attachments"], ["方案.md"])
        self.assertIn("第 1 条已带有 1 个附件", d4["duplicates"][0]["message"])

    def test_attachment_ledger_loss_still_recognized(self):
        md = self._make("x.html", b"<h1>x</h1>")
        self._archive([_qa("账本丢失测试", "答案", attachments=[_att(md)])])
        os.remove(os.path.join(self.tmp, *QA.LEDGER_REL.split("/")))
        r = self.cli.post("/api/v1/qa/check", json={"library_id": self.std, "items": [_qa("账本丢失测试", "答案")]})
        res = r.json()["results"][0]
        self.assertIs(res["duplicate"], True)
        self.assertEqual(res["existing_attachment_count"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
