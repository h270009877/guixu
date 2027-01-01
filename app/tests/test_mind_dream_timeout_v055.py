# -*- coding: utf-8 -*-
"""夜读（自动夜间思考）修复回归 v0.55：

背景：夜读使用思考型模型（如 deepseek-v4-pro，先输出 reasoning 再输出正文）。
旧参数 max_tokens=1500 / 网关默认 35 秒超时，导致「思考过程耗尽输出额度、正文为空」
或「响应超时」，自动夜读从未成功。修复：夜读 max_tokens=6000、timeout=240 秒；
网关支持按次 timeout，并对「思考耗尽额度」给出可读错误。

全部使用临时数据目录与假 transport，不联网。
"""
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

from core import Core  # noqa: E402
from mind.gateway import GatewayError  # noqa: E402
from mind.service import MindService  # noqa: E402


class DreamTimeoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mind-dream-")
        self.core = Core(self.tmp)
        self.svc = MindService(self.core)
        self.gw = self.svc.gateway
        self.gw._validate_endpoint = lambda url: None
        self.core.update_settings({
            "outbound_enabled": True, "ai_enabled": True,
            "ai_provider": "openai_compatible", "ai_base_url": "https://ai.example.com/v1",
            "ai_model": "thinking-model", "ai_api_key": "sk-test",
        })
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    def test_static_dream_uses_large_output_and_long_timeout(self):
        with open(os.path.join(ROOT, "app", "server", "mind", "service.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("max_tokens=6000, run_id=run_id", src, "夜读 max_tokens 应提升到 6000（思考过程会占用额度）")
        self.assertIn("mock_response=mock_json, timeout=240,", src, "夜读超时应放宽到 240 秒")
        self.assertIn("disable_thinking=True)", src, "夜读应关闭思考，避免思考过程吃光输出额度")

    def test_static_gateway_supports_per_call_timeout(self):
        with open(os.path.join(ROOT, "app", "server", "mind", "gateway.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("tools=None, tool_choice=None, timeout=None, disable_thinking=False):", src, "complete 应支持按次 timeout 与关闭思考")
        self.assertIn("data = self._send(endpoint, headers, body, timeout=timeout)", src, "应把 timeout 传给 _send")
        self.assertIn("def _send(self, endpoint, headers, body, timeout=None):", src)
        self.assertIn("timeout=(timeout or self.timeout)", src, "未指定时沿用网关默认超时")
        self.assertIn('body["thinking"] = {"type": "disabled"}', src, "禁用思考时请求体应带 thinking 字段")
        self.assertIn('if disable_thinking and body.get("thinking") and e.code == "AI_HTTP_ERROR"', src, "服务端不认识该字段时应自动回退重试")

    def test_disable_thinking_sends_flag_and_falls_back_on_http_400(self):
        bodies = []

        def fake_send(endpoint, headers, body, timeout=None):
            bodies.append(dict(body))
            if len(bodies) == 1:
                raise GatewayError("AI_HTTP_ERROR", "AI 服务返回错误（HTTP 400）：unknown field thinking", 502)
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}

        self.gw._send = fake_send
        res = self.gw.complete([{"role": "user", "content": "hi"}], kind="dream",
                               max_tokens=6000, timeout=240, disable_thinking=True)
        self.assertEqual(res["text"], "ok")
        self.assertEqual(len(bodies), 2, "首次 400 后应自动重试一次")
        self.assertEqual(bodies[0].get("thinking"), {"type": "disabled"})
        self.assertNotIn("thinking", bodies[1], "回退重试时请求体应去掉 thinking 字段")

    def test_disable_thinking_flag_carried_in_normal_request(self):
        seen = {}

        def fake_send(endpoint, headers, body, timeout=None):
            seen["thinking"] = body.get("thinking")
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}

        self.gw._send = fake_send
        self.gw.complete([{"role": "user", "content": "hi"}], kind="dream",
                         max_tokens=6000, timeout=240, disable_thinking=True)
        self.assertEqual(seen["thinking"], {"type": "disabled"})

    def test_without_disable_thinking_body_has_no_thinking_field(self):
        seen = {}

        def fake_send(endpoint, headers, body, timeout=None):
            seen["has"] = "thinking" in body
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}

        self.gw._send = fake_send
        self.gw.complete([{"role": "user", "content": "hi"}], kind="ask", max_tokens=100)
        self.assertFalse(seen["has"], "未要求禁用思考时不应擅自添加 thinking 字段")

    def test_dream_passes_timeout_and_max_tokens_to_send(self):
        seen = {}

        def fake_send(endpoint, headers, body, timeout=None):
            seen.update(timeout=timeout, max_tokens=body.get("max_tokens"), model=body.get("model"))
            return {"choices": [{"message": {"content": "{\"thoughts\":[]}"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}

        self.gw._send = fake_send
        res = self.gw.complete([{"role": "user", "content": "hi"}], kind="dream", max_tokens=6000, timeout=240)
        self.assertEqual(seen["timeout"], 240)
        self.assertEqual(seen["max_tokens"], 6000)
        self.assertEqual(res["text"], "{\"thoughts\":[]}")

    def test_default_timeout_remains_35s(self):
        seen = {}

        def fake_send(endpoint, headers, body, timeout=None):
            seen["timeout"] = timeout
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}

        self.gw._send = fake_send
        self.gw.complete([{"role": "user", "content": "hi"}], kind="ask", max_tokens=100)
        self.assertIsNone(seen["timeout"], "未指定 timeout 时应交给 _send 使用默认 35 秒")
        self.assertTrue(self.gw.timeout == 35.0)

    def test_empty_content_when_thinking_exhausts_limit_is_readable(self):
        def transport(endpoint, headers, body):
            return {"choices": [{"message": {"content": "", "reasoning_content": "思考中……"},
                                 "finish_reason": "length"}], "usage": {"completion_tokens": 1500}}

        self.gw.transport = transport
        with self.assertRaises(GatewayError) as ctx:
            self.gw.complete([{"role": "user", "content": "hi"}], kind="dream", max_tokens=1500)
        self.assertEqual(ctx.exception.code, "AI_THINKING_EXHAUSTED")
        self.assertIn("思考过程", ctx.exception.message)
        self.assertIn("输出上限", ctx.exception.message)

    def test_empty_content_without_reasoning_still_bad_response(self):
        def transport(endpoint, headers, body):
            return {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}], "usage": {}}

        self.gw.transport = transport
        with self.assertRaises(GatewayError) as ctx:
            self.gw.complete([{"role": "user", "content": "hi"}], kind="dream", max_tokens=6000)
        self.assertEqual(ctx.exception.code, "AI_BAD_RESPONSE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
