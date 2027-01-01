# -*- coding: utf-8 -*-
"""「提取问答」生成文件检测与归属（helper/qa_files.py）单元测试。

运行：app/.venv/Scripts/python.exe tests/test_qa_files.py
（测试只用临时目录：GX_QA_SCAN_ONLY=1 + GX_QA_SCAN_ROOTS=<临时目录>，不读真实用户目录）
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.normpath(os.path.join(HERE, "..", "helper"))
if HELPER not in sys.path:
    sys.path.insert(0, HELPER)

import qa_files as QF  # noqa: E402


def _mini_pdf(text):
    """生成一个能被 pypdf 读出文字的最小单页 PDF（Helvetica，仅 ASCII）。"""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = ("BT /F1 12 Tf 72 720 Td (" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj ET").encode("latin-1")
    objs[3] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    out = b"%PDF-1.4\n"
    offs = [0]
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += str(i).encode() + b" 0 obj\n" + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objs) + 1).encode() + b"\n0000000000 65535 f \n"
    for off in offs[1:]:
        out += ("%010d 00000 n \n" % off).encode()
    out += b"trailer\n<< /Size " + str(len(objs) + 1).encode() + b" /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-qafiles-")
        self._old_env = {k: os.environ.get(k) for k in ("GX_QA_SCAN_ROOTS", "GX_QA_SCAN_ONLY")}
        os.environ["GX_QA_SCAN_ROOTS"] = self.tmp
        os.environ["GX_QA_SCAN_ONLY"] = "1"
        QF._HINT_CACHE.update({"at": 0.0, "dirs": []})

    def tearDown(self):
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def w(self, rel, text, mtime=None):
        p = os.path.join(self.tmp, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        with open(p, "wb") as f:
            f.write(data)
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def detect(self, pairs, window=None):
        res = QF.detect({"pairs": pairs, "window": window or {"title": "测试窗口", "app": "Test"}})
        self.assertIs(res.get("ok"), True)
        return res


class AttributionTests(Base):
    def test_filename_path_and_stem_mentions(self):
        f1 = self.w("deliverables/2026电商视觉趋势报告.md",
                    "# 2026 电商视觉趋势报告\n\n主图要突出材质，详情页强调配色与构图，渲染光线要统一。")
        f2 = self.w("out/chart.html", "<!doctype html><html><head><title>转化率看板</title></head><body>转化率 看板 数据</body></html>")
        f3 = self.w("notes/季度复盘要点.md", "# 季度复盘要点\n\n本季度完成 12 个项目，回款 80 万。")
        now = time.time()
        os.utime(f1, (now - 600, now - 600))
        os.utime(f3, (now - 600, now - 600))
        res = self.detect([
            {"question": "出一份电商视觉趋势报告", "answer": "已生成《2026电商视觉趋势报告.md》，重点讲主图与详情页。"},
            {"question": "把看板做个网页", "answer": "看板已生成：完整路径 " + f2},
            {"question": "帮我整理季度复盘", "answer": "已按季度复盘要点整理完成，本季度完成 12 个项目，回款 80 万。"},
            {"question": "随便聊聊", "answer": "好的，今天天气不错。"},
        ])
        by = res["by_index"]
        self.assertEqual([a["name"] for a in by[0]], ["2026电商视觉趋势报告.md"])
        self.assertEqual(by[0][0]["matched_by"], "filename")
        self.assertIn("2026电商视觉趋势报告.md", by[0][0]["evidence"])
        self.assertEqual(by[0][0]["format"], "MD")
        self.assertEqual(by[0][0]["size"], os.path.getsize(f1))
        self.assertEqual(by[0][0]["aid"], "a1")
        self.assertEqual([a["name"] for a in by[1]], ["chart.html"])
        self.assertEqual(by[1][0]["matched_by"], "path")
        self.assertEqual(by[2][0]["name"], "季度复盘要点.md")
        self.assertEqual(by[2][0]["matched_by"], "stem")
        self.assertEqual(by[3], [])
        self.assertEqual(res["stats"]["matched"], 3)
        self.assertEqual(res["stats"]["matched_pairs"], 3)

    def test_duplicate_names_resolved_by_sibling_and_session_dir(self):
        good = self.w("bundle/交付包/README.md", "# 交付包入口\n\n归墟活知识 3.0 交付包：操作指南、验收报告、运维手册。")
        self.w("other/README.md", "# 另一个项目\n\n这是完全无关的说明书，讲的是咖啡机保养。")
        self.w("bundle/交付包/03_验收报告_P0-P5.md", "# 03 验收报告\n\nP0–P5 验收范围与结果。")
        self.w("bundle/交付包/02_运维与备份恢复手册.md", "# 运维与备份恢复\n\n启动、备份、恢复。")
        res = self.detect([
            {"question": "交付包做好了吗？",
             "answer": "已交付：03_验收报告_P0-P5.md、02_运维与备份恢复手册.md、README.md（交付包入口）。"},
        ])
        lst = res["by_index"][0]
        self.assertEqual(sorted(a["name"] for a in lst), ["02_运维与备份恢复手册.md", "03_验收报告_P0-P5.md", "README.md"])
        readme = next(a for a in lst if a["name"] == "README.md")
        self.assertEqual(readme["dir"], os.path.dirname(good))
        self.assertIn("README.md", readme["evidence"])
        self.assertEqual(readme["matched_by"], "filename")

    def test_ambiguous_same_name_not_forced(self):
        now = time.time()
        self.w("a/报告.md", "# 报告\n\n内容完全一样的第一份报告。", mtime=now)
        self.w("b/报告.md", "# 报告\n\n内容完全一样的第二份报告。", mtime=now)
        res = QF.detect({"pairs": [{"question": "给我报告", "answer": "报告.md 已生成，请查收。"}],
                         "window": {"title": "t"}})
        self.assertEqual(res["by_index"], [[]])
        self.assertTrue(any("未自动归属" in n for n in res["notes"]), res["notes"])
        self.assertTrue(any(u["name"] == "报告.md" for u in res["unmatched"]))

    def test_unmentioned_file_by_content_and_time(self):
        # 未归属提示只列「最近 3 天内」的文件：用相对当前时间的时间戳，避免测试随日期推移失效
        t_pair = time.time() - 3600
        self.w("out/复盘资料.md",
               "# 复盘资料\n\n本季度投放预算 80 万，ROI 2.4，信息流和搜索贡献最大；下季度建议把预算向短视频倾斜。",
               mtime=t_pair + 180)
        self.w("out/购物清单.md", "# 购物清单\n\n牛奶、鸡蛋、面包、咖啡豆。", mtime=t_pair + 60)
        res = self.detect([
            {"question": "帮我做一下投放复盘",
             "answer": "复盘结论：本季度投放预算 80 万，ROI 2.4，信息流和搜索贡献最大；下季度建议把预算向短视频倾斜。",
             "time": datetime.fromtimestamp(t_pair).astimezone().isoformat(timespec="seconds")},
        ])
        lst = res["by_index"][0]
        self.assertEqual([a["name"] for a in lst], ["复盘资料.md"])
        self.assertEqual(lst[0]["matched_by"], "content")
        self.assertIn("紧跟在回答之后", lst[0]["evidence"])
        names = [u["name"] for u in res["unmatched"]]
        self.assertIn("购物清单.md", names)
        self.assertNotIn("复盘资料.md", names)

    def test_missing_ref_is_reported(self):
        self.w("real/真实附件.md", "# 真实附件\n\n里有内容。")
        res = self.detect([
            {"question": "把分析报告发我", "answer": "见 不存在的分析报告.pdf 以及 真实附件.md。"},
        ])
        self.assertEqual([a["name"] for a in res["by_index"][0]], ["真实附件.md"])
        miss = {(m["index"], m["name"]) for m in res["missing"]}
        self.assertIn((0, "不存在的分析报告.pdf"), miss)

    def test_pdf_and_html_supported_image_ignored(self):
        t_pair = datetime(2026, 12, 28, 16, 0, 0).timestamp()
        pdf = self.w("out/q3-sales-report.pdf",
                     _mini_pdf("Quarterly Sales Report Q3 revenue 12 million growth 18 percent driven by enterprise sales"),
                     mtime=t_pair + 120)
        # 图片不在支持范围：既不归属，也不出现在未归属
        self.w("out/preview.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, mtime=t_pair + 60)
        res = self.detect([
            {"question": "Summarize the quarterly sales report",
             "answer": "Q3 revenue was 12 million, growth 18 percent driven by enterprise sales.",
             "time": datetime.fromtimestamp(t_pair).astimezone().isoformat(timespec="seconds")},
        ])
        lst = res["by_index"][0]
        self.assertEqual([a["name"] for a in lst], ["q3-sales-report.pdf"])
        self.assertEqual(lst[0]["format"], "PDF")
        self.assertEqual(lst[0]["size"], os.path.getsize(pdf))
        self.assertNotIn("preview.png", [u["name"] for u in res["unmatched"]])

    def test_txt_json_bat_attributed(self):
        t_pair = datetime(2026, 12, 28, 16, 30, 0).timestamp()
        self.w("out/操作清单.txt", "操作清单\n1. 打开设置\n2. 导出报表\n", mtime=t_pair + 30)
        self.w("out/运行配置.json", '{"name": "采集任务", "steps": 3}\n', mtime=t_pair + 40)
        bat = self.w("out/一键启动.bat",
                     "@echo off\r\nchcp 936 >nul\r\necho 启动服务\r\n".encode("gb18030"), mtime=t_pair + 50)
        self.w("out/截图.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, mtime=t_pair + 60)
        res = self.detect([
            {"question": "把操作清单、运行配置和一键启动脚本整理给我",
             "answer": "已生成 操作清单.txt、运行配置.json、一键启动.bat，直接双击即可。",
             "time": datetime.fromtimestamp(t_pair).astimezone().isoformat(timespec="seconds")},
        ])
        lst = res["by_index"][0]
        names = sorted(a["name"] for a in lst)
        self.assertEqual(names, sorted(["操作清单.txt", "运行配置.json", "一键启动.bat"]))
        by = {a["name"]: a for a in lst}
        self.assertEqual(by["操作清单.txt"]["format"], "TXT")
        self.assertEqual(by["运行配置.json"]["format"], "JSON")
        self.assertEqual(by["一键启动.bat"]["format"], "BAT")
        self.assertEqual(by["一键启动.bat"]["size"], os.path.getsize(bat))
        for n in ("操作清单.txt", "运行配置.json", "一键启动.bat"):
            self.assertEqual(by[n]["matched_by"], "filename")
            self.assertIn(n, by[n]["evidence"])
        self.assertNotIn("截图.png", [u["name"] for u in res["unmatched"]])

    def test_max_ten_files_per_pair(self):
        names = []
        for i in range(12):
            n = f"批量产物_{i:02d}.md"
            self.w("batch/" + n, f"# 批量产物 {i}\n\n内容 {i}")
            names.append(n)
        res = self.detect([{"question": "批量生成 12 个文件", "answer": "已生成：" + "、".join(names) + "。"}])
        self.assertEqual(len(res["by_index"][0]), QF.MAX_PER_PAIR)
        self.assertEqual([a["aid"] for a in res["by_index"][0]], ["a%d" % k for k in range(1, QF.MAX_PER_PAIR + 1)])

    def test_oversize_and_empty_files_excluded(self):
        p = self.w("big/huge.md", "x" * 32)
        old = QF.MAX_FILE_BYTES
        QF.MAX_FILE_BYTES = 16
        try:
            self.w("big/empty.md", "")
            res = self.detect([{"question": "看看 huge.md 和 empty.md", "answer": "见 huge.md 与 empty.md"}])
            self.assertEqual(res["by_index"], [[]])
            self.assertEqual(res["stats"]["skipped"], 2)
        finally:
            QF.MAX_FILE_BYTES = old
        self.assertTrue(os.path.isfile(p))

    def test_no_pairs(self):
        res = QF.detect({"pairs": [], "window": {}})
        self.assertEqual(res["by_index"], [])
        self.assertEqual(res["stats"]["matched"], 0)


class TimeParseTests(unittest.TestCase):
    def test_parse_various_time_texts(self):
        now = datetime.now()
        ts = QF._parse_time("14:12")
        self.assertIsInstance(ts, float)
        self.assertEqual(datetime.fromtimestamp(ts).hour, 14)
        self.assertIsInstance(QF._parse_time("昨天 09:30"), float)
        self.assertIsInstance(QF._parse_time("12月28日 14:12"), float)
        self.assertIsInstance(QF._parse_time("2026-12-28 14:12"), float)
        self.assertIsInstance(QF._parse_time("2026-12-28T14:12:00+08:00"), float)
        ts2 = QF._parse_time(f"{now.year}年{now.month}月{now.day}日 08:05")
        self.assertIsInstance(ts2, float)
        self.assertEqual(datetime.fromtimestamp(ts2).hour, 8)
        self.assertIsNone(QF._parse_time("不是时间"))
        self.assertIsNone(QF._parse_time(""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
