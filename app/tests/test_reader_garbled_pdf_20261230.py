# -*- coding: utf-8 -*-
"""阅读室 PDF 坏文字层 → 本机 OCR 自动重建 回归（不联网）。

运行：app/.venv/Scripts/python.exe app/tests/test_reader_garbled_pdf_20261230.py
覆盖：真实乱码样本的判定特征、健康中英/俄文不误报、自动 OCR、禁用 OCR 时保持原行为、
      依赖缺失不破坏原抽取、其他 OCR 错误不吞、坏文字层 OCR 时保留 PDF 书签。
"""
import io
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from services import reader_parse as RP  # noqa: E402
from core import ApiError  # noqa: E402


# 对应实际坏书的特征，不包含用户原文：控制字符映射出来的多语种字母、重复字节乱码。
CID_GARBLED = "ጙᎠЃᄋཫႬ䫁ᘽᎠЃᄋ" * 12
ASCII_GARBLED = ("0 v}N慭EN(https://baiyunju.cc 0ettN\x8eQ~Ü\n" * 20)
GOOD_ZH = "第一章 可读的原文\n" + ("白底图的第一秒决定点击率。产品摄影需要干净背景与稳定光线。" * 12)


class _Page:
    def __init__(self, text):
        self.text = text

    def extract_text(self):
        return self.text


class _Reader:
    def __init__(self, pages):
        self.pages = [_Page(t) for t in pages]
        self.metadata = {"/Title": "测试 PDF", "/Author": "测试"}
        self.outline = []
        self.is_encrypted = False


def _parse(pages, ocr, **kw):
    reader = _Reader(pages)
    fake_pypdf = types.SimpleNamespace(PdfReader=lambda _: reader)
    warnings = []
    with mock.patch.dict(sys.modules, {"pypdf": fake_pypdf}), \
            mock.patch.object(RP, "_pdf_ocr", ocr):
        result = RP._pdf_parse(b"%PDF-test", warnings, **kw)
    return result, warnings


class GarbledPdfTests(unittest.TestCase):
    def test_detector_recognises_cid_and_ascii_garbled_layers(self):
        self.assertTrue(RP._pdf_text_layer_garbled([CID_GARBLED]))
        self.assertTrue(RP._pdf_text_layer_garbled([ASCII_GARBLED]))

    def test_detector_does_not_flag_healthy_text(self):
        en = ("The quick brown fox jumps over the lazy dog and keeps searching "
              "for knowledge in every corner of a long and quiet library. ") * 4
        ru = ("Это длинная книга о путешествиях, знаниях и внимательном чтении "
              "старых писем и заметок. ") * 8
        zh_mixed = ("归墟阅读室会把 OCR 结果写入 parsed.json，并对 API、JavaScript "
                    "和 SQLite 进行一致性与稳定性检查。" * 8)
        for text in (GOOD_ZH, en, ru, zh_mixed, "短的正常文字"):
            self.assertFalse(RP._pdf_text_layer_garbled([text]), text[:30])

    def test_bad_layer_automatically_uses_ocr_and_keeps_outline(self):
        def fake_ocr(data, warnings, **kwargs):
            warnings.append("已按扫描版逐页 OCR 识别（2 页）：识别可能有错字")
            return [GOOD_ZH, "第二章\n" + GOOD_ZH]
        ocr = mock.Mock(side_effect=fake_ocr)
        outline = [(0, "第一章 可读的原文", 0)]
        with mock.patch.object(RP, "_flatten_outline", return_value=outline) as flatten:
            result, warnings = _parse([CID_GARBLED, CID_GARBLED], ocr, allow_ocr=True)
        ocr.assert_called_once()
        self.assertTrue(result["ocr"])
        self.assertEqual(result["ocr_pages"], 2)
        self.assertEqual(result["pages"], 2)
        self.assertTrue(result["outline"])
        flatten.assert_called_once()
        self.assertIn("文字层编码异常", " ".join(warnings))
        self.assertIn("已用本机 OCR 逐页重建文字层", " ".join(warnings))
        self.assertNotIn("已按扫描版逐页 OCR", " ".join(warnings))
        self.assertIn("白底图的第一秒", "".join(c["text"] for c in result["chapters"]))

    def test_healthy_pdf_never_calls_ocr(self):
        ocr = mock.Mock(side_effect=AssertionError("健康 PDF 不应触发 OCR"))
        result, warnings = _parse([GOOD_ZH, GOOD_ZH], ocr, allow_ocr=True)
        ocr.assert_not_called()
        self.assertFalse(result["ocr"])
        self.assertFalse(any("文字层编码异常" in w for w in warnings))

    def test_disabled_ocr_keeps_original_extraction_behaviour(self):
        ocr = mock.Mock(side_effect=AssertionError("关闭 OCR 不应被调用"))
        result, warnings = _parse([CID_GARBLED, CID_GARBLED], ocr, allow_ocr=False)
        ocr.assert_not_called()
        self.assertFalse(result["ocr"])
        self.assertFalse(any("文字层编码异常" in w for w in warnings))

    def test_missing_local_ocr_keeps_layer_and_warns_instead_of_breaking(self):
        ocr = mock.Mock(side_effect=ApiError("ocr_dep_missing", "缺少 OCR", 400))
        result, warnings = _parse([CID_GARBLED, CID_GARBLED], ocr, allow_ocr=True)
        ocr.assert_called_once()
        self.assertFalse(result["ocr"])
        self.assertIn("本机 OCR 暂不可用", " ".join(warnings))
        self.assertIn("文字层编码异常", " ".join(warnings))

    def test_unexpected_ocr_error_is_not_swallowed(self):
        ocr = mock.Mock(side_effect=ApiError("ocr_failed", "OCR 进程失败", 500))
        with self.assertRaises(ApiError) as cm:
            _parse([CID_GARBLED, CID_GARBLED], ocr, allow_ocr=True)
        self.assertEqual(cm.exception.code, "ocr_failed")

    def test_recovery_limit_covers_this_1042_page_book(self):
        self.assertGreaterEqual(RP.MAX_OCR_PAGES, 1042)


if __name__ == "__main__":
    unittest.main(verbosity=2)
