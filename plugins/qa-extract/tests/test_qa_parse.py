# -*- coding: utf-8 -*-
"""「提取问答」解析器单元测试（不依赖真实桌面窗口）。

运行：<归墟>/app/.venv/Scripts/python.exe tests/test_qa_parse.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.normpath(os.path.join(HERE, ".."))
HELPER = os.path.join(PLUGIN, "helper")
if HELPER not in sys.path:
    sys.path.insert(0, HELPER)

import qa_parse  # noqa: E402


def blk(i, t, l=10, tp=None, w=400, h=20, ct="Text"):
    return {"i": i, "ct": ct, "t": t, "l": l, "tp": (i * 30 if tp is None else tp), "w": w, "h": h}


class MarkerTests(unittest.TestCase):
    def test_markers_basic_and_inline(self):
        blocks = [
            blk(0, "产品说明"),
            blk(1, "问：归墟是什么？"),
            blk(2, "答：归墟是一个本地知识库软件。"),
            blk(3, "它把资料存在本地磁盘上。"),
            blk(4, "问：怎么备份？"),
            blk(5, "答：设置 → 备份中心。"),
            blk(6, "问3：支持 Mac 吗？"),
            blk(7, "A: 目前主要支持 Windows。"),
            blk(8, "Q：单块写法的？答：也能识别。"),
        ]
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["method"], "markers")
        self.assertGreaterEqual(len(res["pairs"]), 4)
        self.assertEqual(res["pairs"][0]["question"], "归墟是什么？")
        self.assertIn("归墟是一个本地知识库软件。", res["pairs"][0]["answer"])
        self.assertIn("它把资料存在本地磁盘上。", res["pairs"][0]["answer"])
        self.assertEqual(res["pairs"][2]["question"], "支持 Mac 吗？")
        self.assertIn("Windows", res["pairs"][2]["answer"])
        self.assertEqual(res["pairs"][3]["question"], "单块写法的？")
        self.assertIn("也能识别", res["pairs"][3]["answer"])

    def test_marker_with_noise_and_multiline(self):
        blocks = [
            blk(0, "复制"), blk(1, "问题：第一行"),
            blk(2, "第二行还是问题"), blk(3, "答案：第一段"),
            blk(4, "12月26日 22:50"), blk(5, "第二段"),
        ]
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["method"], "markers")
        self.assertEqual(len(res["pairs"]), 1)
        p = res["pairs"][0]
        self.assertIn("第一行", p["question"]); self.assertIn("第二行还是问题", p["question"])
        self.assertIn("第一段", p["answer"]); self.assertIn("第二段", p["answer"])
        self.assertNotIn("12月26日", p["answer"])


class ChatLayoutTests(unittest.TestCase):
    def _col(self, items, base_l=300, base_r=1000):
        """生成聊天列文本块：用户气泡靠右（r=base_r），答案靠左（l=base_l）。"""
        out, i = [], 0
        for kind, text, top in items:
            if kind == "q":
                w = 8 * min(len(text), 30)
                out.append(blk(i, text, l=base_r - 40 - w, tp=top, w=w, h=40))
            elif kind == "a":
                out.append(blk(i, text, l=base_l, tp=top, w=600, h=20))
            elif kind == "t":
                out.append(blk(i, text, l=base_r - 100, tp=top, w=90, h=16))
            elif kind == "ui":
                out.append(blk(i, text, l=base_l, tp=top, w=40, h=20))
            i += 1
        return out

    def test_chat_bubbles_with_timestamps(self):
        blocks = self._col([
            ("q", "第一个问题？", 100), ("t", "12月26日 10:00", 150),
            ("ui", "复制", 180), ("ui", "已完成", 200),
            ("a", "第一个答案第一段。", 230), ("a", "第一个答案第二段。", 260),
            ("q", "第二个问题？", 400), ("t", "12月26日 10:05", 450),
            ("a", "第二个答案。", 500),
            # 侧栏 + 噪声
        ])
        blocks.append(blk(99, "侧栏会话一", l=20, tp=100, w=120))
        blocks.append(blk(100, "侧栏会话二", l=20, tp=140, w=120))
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["method"], "chat")
        self.assertEqual(len(res["pairs"]), 2)
        self.assertEqual(res["pairs"][0]["question"], "第一个问题？")
        self.assertIn("第一个答案第一段。", res["pairs"][0]["answer"])
        self.assertIn("第一个答案第二段。", res["pairs"][0]["answer"])
        self.assertNotIn("复制", res["pairs"][0]["answer"])
        self.assertEqual(res["pairs"][1]["question"], "第二个问题？")
        self.assertIn("第二个答案。", res["pairs"][1]["answer"])

    def test_inline_fragments_joined_without_newline(self):
        blocks = [
            blk(0, "问题一", l=700, tp=100, w=200, h=40),
            blk(1, "12月26日 10:00", l=850, tp=150, w=90, h=16),
            blk(2, "已按“", l=300, tp=200, w=50, h=20),
            blk(3, "单人开发", l=352, tp=200, w=80, h=20),
            blk(4, "”重新设计了方案：", l=434, tp=200, w=150, h=20),
            blk(5, "核心结论", l=300, tp=240, w=100, h=20),
            blk(6, "问题二", l=700, tp=300, w=200, h=40),
            blk(8, "12月26日 10:05", l=850, tp=350, w=90, h=16),
            blk(7, "答案二", l=300, tp=380, w=200, h=20),
        ]
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["method"], "chat")
        self.assertEqual(res["pairs"][0]["answer"].split("\n")[0], "已按“单人开发”重新设计了方案：")

    def test_right_side_decoy_not_treated_as_question_when_timestamps_exist(self):
        blocks = [
            blk(0, "真问题一", l=700, tp=100, w=200, h=40),
            blk(1, "12月26日 10:00", l=850, tp=150, w=90, h=16),
            blk(2, "答案开头", l=300, tp=200, w=200, h=20),
            blk(3, "答案里的靠右卡片", l=700, tp=240, w=200, h=60),   # 没有时间戳跟随
            blk(4, "答案结尾", l=300, tp=320, w=200, h=20),
            blk(5, "真问题二", l=700, tp=400, w=200, h=40),
            blk(6, "12月26日 10:05", l=850, tp=450, w=90, h=16),
            blk(7, "答案二", l=300, tp=500, w=200, h=20),
        ]
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(len(res["pairs"]), 2)
        self.assertIn("靠右卡片", res["pairs"][0]["answer"])

    def test_contained_duplicate_text_removed(self):
        blocks = [
            blk(0, "问题一", l=700, tp=100, w=200, h=40),
            blk(1, "12月26日 10:00", l=850, tp=150, w=90, h=16),
            # 列表项大块 + 里面重复的标题小块
            {"i": 2, "ct": "ListItem", "t": "架构定型：采用原始证据层", "l": 300, "tp": 200, "w": 500, "h": 48},
            {"i": 3, "ct": "Text", "t": "架构定型：", "l": 300, "tp": 202, "w": 70, "h": 19},
            blk(4, "问题二", l=700, tp=400, w=200, h=40),
            blk(5, "12月26日 10:05", l=850, tp=450, w=90, h=16),
            blk(6, "答案二", l=300, tp=500, w=200, h=20),
        ]
        res = qa_parse.parse_blocks(blocks)
        a1 = res["pairs"][0]["answer"]
        self.assertEqual(a1.count("架构定型："), 1)
        self.assertIn("采用原始证据层", a1)

    def test_no_qa_returns_none(self):
        blocks = [blk(0, "记事本", l=10, tp=0, w=300),
                  blk(1, "今天天气不错，适合出门散步。", l=10, tp=40, w=300),
                  blk(2, "顺便买点水果回来。", l=10, tp=70, w=300),
                  blk(3, "第三行文字。", l=10, tp=100, w=300),
                  blk(4, "第四行文字。", l=10, tp=130, w=300)]
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["method"], "none")
        self.assertEqual(res["pairs"], [])

    def test_single_question_without_answer_dropped(self):
        blocks = self._col([
            ("q", "只有问题没有回答", 100), ("t", "12月26日 10:00", 150),
        ])
        res = qa_parse.parse_blocks(blocks)
        self.assertEqual(res["pairs"], [])


class HelperProcessTests(unittest.TestCase):
    """helper 子进程协议（ping / drag_probe），不抽取真实窗口。"""

    def test_ping_and_drag_probe(self):
        proc = subprocess.Popen([sys.executable, os.path.join(HELPER, "qa_helper.py")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", bufsize=1)
        try:
            proc.stdin.write(json.dumps({"id": 1, "cmd": "ping"}) + "\n"); proc.stdin.flush()
            r1 = json.loads(proc.stdout.readline())
            self.assertTrue(r1["ok"] and r1["pong"] and r1["id"] == 1)
            proc.stdin.write(json.dumps({"id": 2, "cmd": "drag_probe", "exclude_pids": [os.getpid()]}) + "\n")
            proc.stdin.flush()
            r2 = json.loads(proc.stdout.readline())
            self.assertTrue(r2["ok"])
            self.assertIsInstance(r2["cursor"], list); self.assertEqual(len(r2["cursor"]), 2)
            self.assertIsInstance(r2["button_down"], bool)
            self.assertIsInstance(r2["windows"], list)
            for w in r2["windows"]:
                for k in ("hwnd", "title", "x", "y", "w", "h", "pid", "app"):
                    self.assertIn(k, w)
                self.assertGreater(w["w"], 0); self.assertGreater(w["h"], 0)
            # 未知命令 / 坏参数要返回可读错误而不是崩掉
            proc.stdin.write(json.dumps({"id": 3, "cmd": "nope"}) + "\n"); proc.stdin.flush()
            r3 = json.loads(proc.stdout.readline())
            self.assertFalse(r3["ok"]); self.assertEqual(r3["error"], "unknown_cmd")
            proc.stdin.write(json.dumps({"id": 4, "cmd": "extract_qa"}) + "\n"); proc.stdin.flush()
            r4 = json.loads(proc.stdout.readline())
            self.assertFalse(r4["ok"]); self.assertEqual(r4["error"], "bad_args")
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
            proc.terminate()


if __name__ == "__main__":
    unittest.main(verbosity=2)
