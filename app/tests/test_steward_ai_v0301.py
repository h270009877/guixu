# -*- coding: utf-8 -*-
"""v0.30.1 回归：设置中单独新增「智能管家 AI 大模型接入」——
  与「AI 智能分析」（ai_*）、「视觉模型」（vision_*）完全独立的一套大模型接入，
  只给活知识「待我定夺 › 管家代管」使用；三套配置互不读取、互不覆盖、预算分开计。

覆盖：
  S1 设置：steward_ai_* 默认值 / 校验（非法值 400）/ 落盘 / 脱敏返回 / 审计日志不含密钥 /
     改 steward_ai_* 不动 ai_* 与 vision_*，改 ai_* 不动 steward_ai_*。
  S2 网关档案：status("steward") 只认自己的开关与配置（不读取活知识 consent）；
     status() 仍只认活知识授权与主 AI（旧行为不变）。
  S3 预算隔离：管家用量（kind='steward'）不计入活知识 used_today；活知识预算 0 不拦管家，管家预算 0 不拦活知识。
  S4 真实调用：管家档案走 steward_ai_base_url / steward_ai_api_key / steward_ai_model，不串到主 AI。
  S5 服务：管家代管未配置独立 AI 时抛 CONSENT_REQUIRED（原因「未开启智能管家 AI」）；
     配好独立 AI 后即使主 AI 未启用/未授权也能代管；overview 返回 steward_ai。
  S6 路由：POST /api/v1/ai/steward/test、/api/v1/ai/steward/models 只读写 steward_ai_*；
     原 /api/v1/ai/test、/api/v1/ai/models 行为不变。
  S7 静态契约：设置页新节在「视觉模型」之后、「浏览器插件」之前；mind.js 管家代管读 overview.steward_ai。

运行：app/.venv/Scripts/python.exe app/tests/test_steward_ai_v0301.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
WEB = os.path.join(ROOT, "app", "web")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from mind.gateway import GatewayError       # noqa: E402
from mind.service import MindService        # noqa: E402



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-steward-ai-")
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


class SettingsTests(Base):
    def test_defaults_and_validation(self):
        s0 = self.core.get_settings()
        self.assertIs(s0.get("steward_ai_enabled"), False)
        self.assertEqual(s0.get("steward_ai_provider"), "deepseek")
        self.assertEqual(s0.get("steward_ai_base_url"), "https://api.deepseek.com")
        self.assertEqual(s0.get("steward_ai_model"), "deepseek-chat")
        self.assertEqual(s0.get("steward_ai_daily_budget"), 40000)
        self.assertIs(s0.get("steward_ai_api_key_set"), False)
        self.assertEqual(s0.get("steward_ai_api_key_masked"), "")
        self.assertNotIn("steward_ai_api_key", s0)

        bads = [
            ({"steward_ai_enabled": "yes"}, "bad_request"),
            ({"steward_ai_provider": "evil"}, "bad_provider"),
            ({"steward_ai_base_url": "ftp://x.com"}, "bad_base_url"),
            ({"steward_ai_base_url": "https://user:pw@x.com"}, "bad_base_url"),
            ({"steward_ai_model": "  "}, "bad_request"),
            ({"steward_ai_api_key": "x" * 301}, "bad_request"),
            ({"steward_ai_daily_budget": True}, "bad_request"),
            ({"steward_ai_daily_budget": -1}, "bad_request"),
            ({"steward_ai_daily_budget": "many"}, "bad_request"),
        ]
        for patch, code in bads:
            with self.assertRaises(Exception) as ctx:
                self.core.update_settings(patch)
            err = ctx.exception
            self.assertEqual(getattr(err, "code", None), code, (patch, str(err)))
        # 校验失败不落盘、不动其它字段
        self.assertFalse(self.core.get_settings()["steward_ai_enabled"])

    def test_save_masking_log_and_isolation(self):
        before = self.core.get_settings()
        secret = "sk-steward-1234567890abcd"
        out = self.core.update_settings({
            "steward_ai_enabled": True, "steward_ai_provider": "openai_compatible",
            "steward_ai_base_url": "https://steward.example.com/v1", "steward_ai_model": "steward-chat",
            "steward_ai_api_key": secret, "steward_ai_daily_budget": 23456,
        })
        self.assertIs(out["steward_ai_enabled"], True)
        self.assertEqual(out["steward_ai_provider"], "openai_compatible")
        self.assertEqual(out["steward_ai_base_url"], "https://steward.example.com/v1")
        self.assertEqual(out["steward_ai_model"], "steward-chat")
        self.assertIs(out["steward_ai_api_key_set"], True)
        self.assertEqual(out["steward_ai_api_key_masked"], "sk-****abcd")
        self.assertEqual(out["steward_ai_daily_budget"], 23456)
        self.assertNotIn(secret, json.dumps(out, ensure_ascii=False))
        self.assertNotIn("steward_ai_api_key", out)
        # 原有两个 AI 接入设置保持原值（未被覆盖）
        for k in ("ai_enabled", "ai_provider", "ai_base_url", "ai_model", "ai_api_key_set",
                  "vision_enabled", "vision_provider", "vision_base_url", "vision_model"):
            self.assertEqual(out[k], before[k], k)
        # 落盘不存明文密钥（v0.30.0 起走 DPAPI，前缀 dpapi:/plain:），日志也不含
        cfg_file = os.path.join(self.tmp, "设置", "设置.json")
        _cfg_raw = _read(cfg_file)
        self.assertNotIn(secret, _cfg_raw)
        self.assertIn('"steward_ai_api_key_enc": "dpapi:', _cfg_raw)
        self.assertNotIn('"steward_ai_api_key"', _cfg_raw)
        logs = self.core.read_logs(limit=50) if hasattr(self.core, "read_logs") else []
        logs_text = json.dumps(logs, ensure_ascii=False)
        self.assertNotIn(secret, logs_text)
        # 引擎内配置读取：get_steward_ai_config 与 get_ai_config 互不混入
        scfg = self.core.get_steward_ai_config()
        acfg = self.core.get_ai_config()
        self.assertEqual(scfg["steward_ai_api_key"], secret)
        self.assertEqual(acfg["ai_api_key"], "")
        self.assertEqual(acfg["ai_provider"], "deepseek")
        self.assertEqual(acfg["ai_base_url"], "https://api.deepseek.com")
        # 改主 AI 配置也不动 steward_ai_*
        self.core.update_settings({"ai_provider": "mock", "ai_model": "main-mock", "ai_enabled": True})
        out2 = self.core.get_settings()
        self.assertEqual(out2["steward_ai_provider"], "openai_compatible")
        self.assertEqual(out2["steward_ai_model"], "steward-chat")
        self.assertEqual(out2["steward_ai_base_url"], "https://steward.example.com/v1")
        self.assertIs(out2["steward_ai_api_key_set"], True)
        # 审计日志动作存在 (搜索 日志/软件日志.jsonl)
        log_path = os.path.join(self.tmp, "日志", "软件日志.jsonl")
        self.assertTrue(os.path.isfile(log_path), "应写入软件日志")
        txt = _read(log_path)
        self.assertIn("steward_ai_config_update", txt)
        self.assertNotIn(secret, txt)


class GatewayProfileTests(Base):
    def test_steward_status_ignores_mind_consent(self):
        gw = self.svc.gateway
        st = gw.status("steward")
        self.assertEqual(st.get("profile"), "steward")
        self.assertIs(st["can_call"], False)
        self.assertTrue(any("未开启智能管家 AI" in x for x in st["not_ready_reasons"]))
        # 活知识侧（主 AI + consent）未就绪，旧行为不变
        mind = gw.status()
        self.assertIs(mind["can_call"], False)
        self.assertTrue(any("未开启活知识 AI" in x for x in mind["not_ready_reasons"]))

        # 配好并开启管家独立 AI（mock），即使主 AI 未启用、活知识未授权，管家也能用
        self.core.update_settings({"steward_ai_enabled": True, "steward_ai_provider": "mock",
                                   "steward_ai_model": "mock-steward"})
        st = gw.status("steward")
        self.assertIs(st["can_call"], True, st)
        self.assertIs(gw.status()["can_call"], False)

        res = gw.complete([{"role": "user", "content": "hi"}], kind="steward", profile="steward", mock_response="ok-steward")
        self.assertEqual(res["text"], "ok-steward")
        self.assertTrue(res["mock"])
        self.assertEqual(res["model"], "mock-steward")
        self.assertEqual(self.svc.store.scalar("SELECT COUNT(*) FROM ai_usage WHERE kind='steward'"), 1)

        # 主 AI mock + 活知识授权：活知识就绪，管家单独开着也不受影响
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-main", "ai_enabled": True,
                                   "outbound_enabled": True})
        self.assertIs(gw.status()["can_call"], False)
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        self.assertIs(gw.status()["can_call"], True)
        self.assertIs(gw.status("steward")["can_call"], True)

        # 关掉管家开关，活知识照样可用
        self.core.update_settings({"steward_ai_enabled": False})
        self.assertIs(gw.status("steward")["can_call"], False)
        self.assertIs(gw.status()["can_call"], True)

    def test_budget_isolation(self):
        gw = self.svc.gateway
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-main", "ai_enabled": True,
                                   "outbound_enabled": True,
                                   "steward_ai_enabled": True, "steward_ai_provider": "mock",
                                   "steward_ai_model": "mock-steward", "steward_ai_daily_budget": 2000})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        r = gw.complete([{"role": "user", "content": "x" * 60}], kind="steward", profile="steward", mock_response="yes")
        self.assertGreater(r["tokens"], 0)
        self.assertEqual(gw.used_today("steward"), r["tokens"])
        self.assertEqual(gw.used_today("mind"), 0, "管家的用量不应计入活知识的每日预算")
        # 活知识预算耗尽 / 为 0 不影响管家
        self.svc.update_settings({"daily_budget": 0})
        self.assertIs(gw.status()["can_call"], False)
        self.assertTrue(any("预算" in x for x in gw.status()["not_ready_reasons"]))
        self.assertIs(gw.status("steward")["can_call"], True)
        # 管家预算为 0 不影响活知识
        self.svc.update_settings({"daily_budget": 80000})
        self.core.update_settings({"steward_ai_daily_budget": 0})
        st = gw.status("steward")
        self.assertIs(st["can_call"], False)
        self.assertTrue(any("智能管家" in x and "预算" in x for x in st["not_ready_reasons"]))
        self.assertIs(gw.status()["can_call"], True)
        with self.assertRaises(GatewayError) as ctx:
            gw.complete([{"role": "user", "content": "hi"}], kind="steward", profile="steward", mock_response="x")
        self.assertEqual(ctx.exception.code, "BUDGET_EXCEEDED")
        self.assertIn("智能管家", ctx.exception.message)

    def test_steward_real_call_uses_steward_endpoint_and_key(self):
        gw = self.svc.gateway
        self.core.update_settings({
            "ai_provider": "openai_compatible", "ai_base_url": "https://main.example.com/v1",
            "ai_model": "main-model", "ai_api_key": "sk-main-key", "ai_enabled": True, "outbound_enabled": True,
            "steward_ai_enabled": True, "steward_ai_provider": "openai_compatible",
            "steward_ai_base_url": "https://steward.example.com/v1", "steward_ai_model": "steward-model",
            "steward_ai_api_key": "sk-steward-key",
        })
        self.svc.update_consent({"enabled": False, "allow_cloud": False})
        calls = []

        def fake_transport(endpoint, headers, body):
            calls.append((endpoint, headers, body))
            return {"choices": [{"message": {"content": '{"items":[]}'}}], "usage": {"total_tokens": 33}}

        gw.transport = fake_transport
        gw._validate_endpoint = lambda url: None
        res = gw.complete([{"role": "user", "content": "ping"}], kind="steward", profile="steward")
        self.assertEqual(len(calls), 1)
        endpoint, headers, body = calls[0]
        self.assertTrue(endpoint.startswith("https://steward.example.com/v1"), endpoint)
        self.assertEqual(headers.get("Authorization"), "Bearer sk-steward-key")
        self.assertEqual(body.get("model"), "steward-model")
        self.assertEqual(res["model"], "steward-model")
        # 活知识主 AI 的请求仍走 main（需要 consent）
        with self.assertRaises(GatewayError) as ctx:
            gw.complete([{"role": "user", "content": "ping"}], kind="ask", profile="mind")
        self.assertEqual(ctx.exception.code, "CONSENT_REQUIRED")
        self.svc.update_consent({"enabled": True, "allow_cloud": True})
        mine = gw.complete([{"role": "user", "content": "ping"}], kind="ask", profile="mind")
        self.assertEqual(mine["model"], "main-model")
        self.assertEqual(calls[1][0].split("/v1")[0], "https://main.example.com")
        self.assertEqual(calls[1][1].get("Authorization"), "Bearer sk-main-key")


class ServiceAndHttpTests(Base):
    def _candidate_ready(self):
        a = self.core.create_item(self.std, "管家样本甲", "## 节\n\n所有设计稿都应当保留分层源文件，方便后续改稿。",
                                  category="测试", topic="测试")["id"]
        b = self.core.create_item(self.std, "管家样本乙", "## 节\n\n不必保留分层源文件，导出成品就够了，交付更快。",
                                  category="测试", topic="测试")["id"]
        self.svc.scan(trigger="manual")
        a_row = self.svc.store.one("SELECT atom_id FROM atoms WHERE text LIKE '所有设计稿都应当保留%'")
        b_row = self.svc.store.one("SELECT atom_id FROM atoms WHERE text LIKE '不必保留分层源文件%'")
        self.assertIsNotNone(a_row, "样本原子甲应存在")
        self.assertIsNotNone(b_row, "样本原子乙应存在")
        a_id, b_id = a_row["atom_id"], b_row["atom_id"]
        ev = self.svc._evidence_json([a_id])
        cid = self.svc._add_candidate("tension", "管家独立 AI 测试候选", "测试摘要：两种说法各有条件", "medium", 0.9, "atom",
                                      a_id, ev, before={"atom_id": a_id, "text": "应当保留分层源文件"},
                                      after={"other_atom_id": b_id, "other_text": "不必保留分层源文件", "suggestion": "review_not_rewrite"},
                                      fingerprint="steward-ai-test:%s" % time.time_ns(), related_id=b_id)
        self.assertTrue(cid)
        return cid

    def test_steward_uses_own_ai_and_overview_exposes_status(self):
        # 主 AI 配好并授权，但管家独立 AI 未开启 → 管家仍然不可调用，且原因来自管家自己的状态
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-main", "ai_enabled": True, "outbound_enabled": True})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        cid = self._candidate_ready()
        self.assertIs(self.svc.gateway.status()["can_call"], True)
        ov = self.svc.overview()
        self.assertIn("steward_ai", ov)
        self.assertIs(ov["steward_ai"]["can_call"], False)
        with self.assertRaises(GatewayError) as ctx:
            self.svc.steward([cid])
        self.assertEqual(ctx.exception.code, "CONSENT_REQUIRED")
        self.assertIn("未开启智能管家 AI", ctx.exception.message)
        # 配好管家独立 AI（mock）→ 代管成功；即便把活知识授权全关也不影响
        self.core.update_settings({"steward_ai_enabled": True, "steward_ai_provider": "mock", "steward_ai_model": "mock-steward"})
        self.svc.update_consent({"enabled": False, "allow_cloud": False, "allow_dream": False})
        ov = self.svc.overview()
        self.assertIs(ov["steward_ai"]["can_call"], True)
        self.assertIs(ov["ai"]["can_call"], False)
        res = self.svc.steward([cid], reason="管家独立 AI 测试")
        self.assertEqual(res["handled"], 1)
        self.assertTrue(res["ai"]["mock"])
        dec = self.svc.store.one("SELECT actor, reason FROM decisions WHERE candidate_id=?", (cid,))
        self.assertEqual(dec["actor"], "steward")
        self.assertTrue(dec["reason"].startswith("管家代管："))

    def test_http_routes_steward_test_models_and_settings(self):
        app = create_app(self.core, RuntimeConfig())
        app.state.mind = self.svc
        cli = TestClient(app, base_url="http://127.0.0.1")
        s0 = cli.get("/api/v1/settings").json()["settings"]
        self.assertIs(s0.get("steward_ai_enabled"), False)
        self.assertEqual(s0.get("steward_ai_daily_budget"), 40000)
        self.assertIn("steward_ai_api_key_set", s0)
        r = cli.patch("/api/v1/settings", json={"steward_ai_enabled": True, "steward_ai_provider": "mock",
                                               "steward_ai_model": "mock-steward"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIs(r.json()["settings"]["steward_ai_enabled"], True)
        # 管家自己的测试连接与模型列表（mock）
        t = cli.post("/api/v1/ai/steward/test", json={"steward_ai_provider": "mock"}).json()
        self.assertIs(t.get("ok"), True)
        self.assertIs(t.get("mock"), True)
        m = cli.post("/api/v1/ai/steward/models", json={"steward_ai_provider": "mock"}).json()
        self.assertIs(m.get("ok"), True)
        self.assertTrue(m.get("models"))
        # 原主 AI 的测试连接仍然按 ai_* 走（不受 steward_ai_* 开关影响）
        t2 = cli.post("/api/v1/ai/test", json={"ai_provider": "mock"}).json()
        self.assertIs(t2.get("ok"), True)
        m2 = cli.post("/api/v1/ai/models", json={"ai_provider": "mock"}).json()
        self.assertIs(m2.get("ok"), True)
        log_txt = _read(os.path.join(self.tmp, "日志", "软件日志.jsonl"))
        self.assertIn("steward_ai_connection_test", log_txt)
        self.assertIn("ai_connection_test", log_txt)
        # overview 也能从 HTTP 看到 steward_ai
        ov = cli.get("/api/v1/mind/overview").json()
        self.assertIn("steward_ai", ov)
        self.assertEqual(ov["steward_ai"].get("profile"), "steward")


class StaticContractTests(unittest.TestCase):
    def test_backend_contracts(self):
        core = _read(os.path.join(SERVER, "core.py"))
        gw = _read(os.path.join(SERVER, "mind", "gateway.py"))
        svc = _read(os.path.join(SERVER, "mind", "service.py"))
        rt = _read(os.path.join(SERVER, "routers", "ai.py"))
        ag = _read(os.path.join(SERVER, "services", "ai_gateway.py"))
        self.assertIn("STEWARD_AI_DEFAULTS", core)
        self.assertIn("def get_steward_ai_config", core)
        self.assertIn("steward_ai_config_update", core)
        self.assertIn('profile="mind"', gw)
        self.assertIn('if profile == "steward":', gw)
        self.assertIn("self.core.get_steward_ai_config()", gw)
        self.assertIn("kind='steward'", gw)
        self.assertIn("kind!='steward'", gw)
        self.assertIn('gw = self.gateway.status("steward")', svc)
        self.assertIn('profile="steward"', svc)
        self.assertIn('"steward_ai": steward_gw', svc)
        self.assertIn('@router.post("/steward/test")', rt)
        self.assertIn('@router.post("/steward/models")', rt)
        self.assertIn("def test_steward_connection", ag)
        self.assertIn("def list_steward_models", ag)
        self.assertIn("def test_connection(core, cfg_runtime=None, payload=None):", ag)
        self.assertIn("def list_models(core, cfg_runtime=None, payload=None):", ag)

    def test_frontend_contracts(self):
        appjs = _gx_web_js(WEB)
        mindjs = _read(os.path.join(WEB, "mind.js"))
        # 原有两个 AI 接入设置保留
        self.assertIn('id="aiEnabled"', appjs)
        self.assertIn('id="aiSave"', appjs)
        self.assertIn('id="visionEnabled"', appjs)
        self.assertIn('id="visionSave"', appjs)
        # 新节字段与按钮齐全
        for k in ('id="stewardAiEnabled"', 'id="stewardAiProvider"', 'id="stewardAiModel"',
                  'id="stewardAiModelCustom"', 'id="stewardAiBase"', 'id="stewardAiKey"',
                  'id="stewardAiBudget"', 'id="stewardAiSave"', 'id="stewardAiTest"', 'id="stewardAiTestOut"'):
            self.assertIn(k, appjs, k)
        self.assertIn("api('/ai/steward/test'", appjs)
        self.assertIn("api('/ai/steward/models'", appjs)
        self.assertIn("steward_ai_config_update", appjs)
        self.assertIn("steward_ai_connection_test", appjs)
        # 新节位于「视觉模型」之后、「浏览器插件」之前（v0.38.0 起设置弹窗分 10 组，顺序看 SET_TABS 的分组顺序）
        i_ai = appjs.index("title: 'AI 智能分析（唯一出站口）'")
        i_vis = appjs.index("title: '视觉模型（本地 Ollama · 图文总结精读）'")
        i_stw = appjs.index("title: '智能管家 AI 大模型接入'")
        i_plug = appjs.index("title: '浏览器插件'")
        self.assertTrue(i_ai < i_vis < i_stw < i_plug, (i_ai, i_vis, i_stw, i_plug))
        # 管家代管读的是独立的 steward_ai 状态，不再读 overview.ai
        seg = mindjs[mindjs.index("} else if (action === 'steward') {"):mindjs.index("} else return;", mindjs.index("} else if (action === 'steward') {"))]
        self.assertIn("M.overview && M.overview.steward_ai", seg)
        self.assertNotIn("M.overview && M.overview.ai", seg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
