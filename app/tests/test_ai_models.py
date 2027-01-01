# -*- coding: utf-8 -*-
"""归墟 · 设置页「模型」下拉接口（POST /api/v1/ai/models）自动化测试。

不联网：本机起 OpenAI 兼容夹具（127.0.0.1 随机端口，GET /models），覆盖：
  总开关关闭零请求 + 内置候选兜底 / 正常读取模型列表 / 缺 Key 给内置候选 /
  401 认证失败 / mock 零请求 / 非法服务商 / 生产模式私网拦截 /
  不写 AI 台账 / 前端与路由静态断言。

运行：app/.venv/Scripts/python app/tests/test_ai_models.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import ai_gateway as gw                  # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []
GET_REQS = []
REQ_LOCK = threading.Lock()
SECRET_KEY = "sk-test-models-1234567890"


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


class ModelsHandler(BaseHTTPRequestHandler):
    server_version = "GuixuModelsFixture/1.0"

    def log_message(self, fmt, *args):
        pass

    def _json(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        auth = self.headers.get("Authorization") or ""
        with REQ_LOCK:
            GET_REQS.append({"path": self.path, "auth": auth})
        if self.path != "/models":
            return self._json(404, {"error": {"message": "not found"}})
        if "wrong" in auth:
            return self._json(401, {"error": {"message": "invalid api key"}})
        return self._json(200, {"object": "list", "data": [
            {"id": "model-a", "object": "model"},
            {"id": "model-b", "object": "model"},
            {"id": "model-a", "object": "model"},
            {"id": "x" * 81, "object": "model"},
            {"nope": True},
        ]})


def req_count():
    with REQ_LOCK:
        return len(GET_REQS)


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ModelsHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    data = tempfile.mkdtemp(prefix="gx_ai_models_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))   # 仅测试：允许本机夹具
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        def post_models(payload=None):
            r = c.post("/api/v1/ai/models", json=(payload if payload is not None else {}))
            assert r.status_code == 200, r.text
            return r.json()

        def patch_settings(patch):
            r = c.patch("/api/v1/settings", json=patch)
            assert r.status_code == 200, r.text
            return r.json()

        # 1) 出站总开关关闭：零请求 + 内置候选兜底
        n0 = req_count()
        r = post_models({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_api_key": SECRET_KEY})
        check("总开关关闭：拒绝 outbound_disabled、零请求", r.get("ok") is False and r.get("code") == "outbound_disabled" and req_count() == n0, r)
        r = post_models({"ai_provider": "deepseek"})
        check("总开关关闭：deepseek 也给内置候选（deepseek-chat / deepseek-reasoner）",
              r.get("ok") is False and r.get("suggested") == ["deepseek-chat", "deepseek-reasoner"] and r.get("models") == [], r)

        patch_settings({"outbound_enabled": True})

        # 2) 正常读取 OpenAI 兼容 /models
        n1 = req_count()
        r = post_models({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_api_key": SECRET_KEY})
        check("正常读取：模型 id 去重 + 过滤超长/坏项", r.get("ok") is True and r.get("models") == ["model-a", "model-b"], r)
        with REQ_LOCK:
            last = GET_REQS[-1] if GET_REQS else {}
        check("请求 GET /models 且带 Bearer Key", req_count() == n1 + 1 and last.get("path") == "/models"
              and last.get("auth") == "Bearer " + SECRET_KEY, last)

        # 3) base 以 /chat/completions 结尾也能拼出 /models
        r = post_models({"ai_provider": "openai_compatible", "ai_base_url": base + "/chat/completions",
                         "ai_api_key": SECRET_KEY})
        check("base 带 /chat/completions 也能读列表", r.get("ok") is True and r.get("models") == ["model-a", "model-b"], r)

        # 4) 缺 Key：拒绝且带内置候选
        r = post_models({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_api_key": ""})
        check("缺 Key：ai_not_configured 且零请求", r.get("ok") is False and r.get("code") == "ai_not_configured", r)
        r = post_models({"ai_provider": "deepseek"})
        check("缺 Key：deepseek 内置候选仍在", r.get("suggested") == ["deepseek-chat", "deepseek-reasoner"], r)

        # 5) 401 认证失败
        n2 = req_count()
        r = post_models({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_api_key": "wrong-key-123"})
        check("401：ai_auth_failed 且提示检查 API Key", r.get("ok") is False and r.get("code") == "ai_auth_failed"
              and "API Key" in (r.get("message") or "") and req_count() == n2 + 1, r)

        # 6) mock：零请求
        n3 = req_count()
        r = post_models({"ai_provider": "mock"})
        check("mock：零请求、返回内置候选", r.get("ok") is True and r.get("models") == ["mock-chat"]
              and req_count() == n3, r)

        # 7) 非法服务商
        r = post_models({"ai_provider": "evil"})
        check("非法服务商：bad_provider", r.get("ok") is False and r.get("code") == "bad_provider", r)

        # 8) 生产模式（不允许私网）：https 私网地址被拦，零请求
        strict = RuntimeConfig(allow_private_fetch=False)
        n4 = req_count()
        r = gw.list_models(core, strict, {"ai_provider": "openai_compatible",
                                          "ai_base_url": f"https://127.0.0.1:{port}",
                                          "ai_api_key": SECRET_KEY})
        check("生产模式：私网地址被拒 private_address 且零请求",
              r.get("ok") is False and r.get("code") == "private_address" and req_count() == n4, r)

        # 9) 不写 AI 台账
        ledger = os.path.join(data, "AI", "台账.jsonl")
        check("读取模型列表不写 AI 台账", (not os.path.exists(ledger)) or os.path.getsize(ledger) == 0, ledger)

        # 10) 前端 / 路由 / 网关静态断言
        appjs = _web_js()
        router = read_text(os.path.join(SERVER, "routers", "ai.py"))
        gwpy = read_text(os.path.join(SERVER, "services", "ai_gateway.py"))
        check("前端：AI 模型改下拉（select + 自定义兜底 + 刷新 + 读 /ai/models）",
              '<select id="aiModel"' in appjs and 'id="aiModelCustom"' in appjs and 'id="aiModelRefresh"' in appjs
              and "api('/ai/models'" in appjs and "aiModelValue()" in appjs
              and "($('#aiModel').value || '').trim()" not in appjs)
        check("路由与网关：POST /ai/models → gw.list_models",
              '@router.post("/models")' in router and "gw.list_models(core, cfg" in router
              and "def list_models(core, cfg_runtime=None, payload=None)" in gwpy)

        check("全部通过", not FAIL, FAIL)
    finally:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
