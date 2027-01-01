# -*- coding: utf-8 -*-
"""归墟 · 设置页「测试连接」（POST /api/v1/ai/test）自动化测试。

不联网：本机起 OpenAI 兼容夹具（127.0.0.1 随机端口），覆盖：
  总开关关闭零请求 / AI 未启用也能测 / 缺模型缺密钥 / 非法地址与服务商 /
  表单临时覆盖不落盘不进日志 / 测试成功只发 ping（无资料、无台账、日志 ai_connection_test 不含密钥）/
  401 认证失败 / 500 上游错误 / 非 OpenAI 兼容响应 / 重定向 / 超大响应 / 服务不可达 / mock 零请求 /
  https 与私网拦截（非 allow_private_fetch 模式）/ 前端与路由静态断言。

运行：app/.venv/Scripts/python app/tests/test_ai_test_connection.py
"""
import json
import os
import shutil
import socket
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
CHAT_REQS = []
REQ_LOCK = threading.Lock()
SECRET_KEY = "sk-test-1234567890abcd"
TMP_KEY = "sk-tmp-9999888877776666"


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


class ChatHandler(BaseHTTPRequestHandler):
    server_version = "GuixuTestConnFixture/1.0"

    def log_message(self, fmt, *args):
        pass

    def _json(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}
        auth = self.headers.get("Authorization") or ""
        with REQ_LOCK:
            CHAT_REQS.append({"path": self.path, "auth": auth, "body": body,
                              "ctype": self.headers.get("Content-Type") or ""})
        if self.path != "/chat/completions":
            return self._json(404, {"error": {"message": "not found"}})
        model = body.get("model") or ""
        if "wrong" in auth or model == "auth-model":
            return self._json(401, {"error": {"message": "invalid api key"}})
        if model == "err-model":
            return self._json(500, {"error": {"message": "upstream boom"}})
        if model == "nonopenai":
            return self._json(200, {"hello": "world"})
        if model == "redir":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1/other")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        content = "pong"
        if model == "plain-model":
            content = "pong（普通文本）"
        elif model == "huge-model":
            content = "x" * 300000
        return self._json(200, {"id": "chatcmpl-fixture", "object": "chat.completion", "model": model,
                                "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                             "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}})


def chat_count():
    with REQ_LOCK:
        return len(CHAT_REQS)


def last_chat():
    with REQ_LOCK:
        return CHAT_REQS[-1] if CHAT_REQS else None


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ChatHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    dead_port = dead.getsockname()[1]
    dead.close()

    data = tempfile.mkdtemp(prefix="gx_ai_test_conn_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))   # 仅测试：允许本机夹具作为 AI 服务地址
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        def post_test(payload=None):
            r = c.post("/api/v1/ai/test", json=(payload if payload is not None else {}))
            assert r.status_code == 200, r.text
            return r.json()

        def logs_now():
            return c.get("/api/v1/logs?limit=400").json()["logs"]

        def patch_settings(patch):
            r = c.patch("/api/v1/settings", json=patch)
            assert r.status_code == 200, r.text
            return r.json()

        cfg_file = os.path.join(data, "设置", "设置.json")
        ledger_file = os.path.join(data, "AI", "台账.jsonl")

        # ---------- 1) 出站总开关关闭：零请求 ----------
        n0 = chat_count()
        r = post_test({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_model": "test-model",
                       "ai_api_key": SECRET_KEY})
        check("总开关关闭：测试连接被拒绝 outbound_disabled 且零请求",
              r.get("ok") is False and r.get("code") == "outbound_disabled" and chat_count() == n0
              and "总开关" in (r.get("message") or ""), r)
        logs = logs_now()
        ev = next((x for x in logs if x.get("action") == "ai_connection_test"), None)
        check("拒绝也写软件日志 ai_connection_test（ok=false / code=outbound_disabled，不含密钥）",
              ev is not None and (ev.get("detail") or {}).get("ok") is False
              and (ev.get("detail") or {}).get("code") == "outbound_disabled"
              and SECRET_KEY not in json.dumps(logs, ensure_ascii=False), ev)

        # ---------- 2) 保存配置（保持 ai_enabled=false）后测试：不要求先启用 ----------
        patch_settings({"outbound_enabled": True, "ai_provider": "openai_compatible", "ai_base_url": base,
                        "ai_model": "test-model", "ai_api_key": SECRET_KEY})
        n0 = chat_count()
        r = post_test({})
        lc = last_chat()
        check("已保存配置直接测试成功（AI 未启用也可测）：ok / HTTP 200 / 耗时 / 脱敏",
              r.get("ok") is True and r.get("code") == "ok" and r.get("http_status") == 200
              and isinstance(r.get("elapsed_ms"), int) and r.get("elapsed_ms") >= 0
              and r.get("provider") == "openai_compatible" and r.get("model") == "test-model"
              and r.get("base_url_host") == "127.0.0.1" and r.get("mock") is False
              and r.get("api_key_masked") == "sk-****abcd" and r.get("api_key_source") == "saved"
              and SECRET_KEY not in json.dumps(r, ensure_ascii=False)
              and "连接成功" in (r.get("message") or "") and "ping" in (r.get("notice") or ""), r)
        check("测试请求：只发一条 ping（无资料），Bearer 用已保存密钥，max_tokens 极小",
              chat_count() == n0 + 1 and lc is not None and lc["path"] == "/chat/completions"
              and lc["auth"] == "Bearer " + SECRET_KEY and lc["body"].get("model") == "test-model"
              and lc["body"].get("messages") == [{"role": "user", "content": "ping"}]
              and lc["body"].get("max_tokens") == 8 and lc["body"].get("stream") is False
              and "资料" not in json.dumps(lc["body"], ensure_ascii=False), lc)
        check("测试连接不写分析台账、不生成分析记录",
              not os.path.exists(ledger_file) and not os.path.isdir(os.path.join(data, "AI", "记录"))
              and c.get("/api/v1/ai/ledger").json().get("count") == 0, os.path.exists(ledger_file))
        logs = logs_now()
        ev = next((x for x in logs if x.get("action") == "ai_connection_test"), None)
        check("成功写软件日志 ai_connection_test（ok / elapsed_ms / host，不含密钥）",
              ev is not None and (ev.get("detail") or {}).get("ok") is True
              and (ev.get("detail") or {}).get("code") == "ok"
              and (ev.get("detail") or {}).get("base_url_host") == "127.0.0.1"
              and (ev.get("detail") or {}).get("api_key_source") == "saved"
              and "测试 AI 服务连接成功" in (ev.get("summary") or "")
              and SECRET_KEY not in json.dumps(logs, ensure_ascii=False), ev)
        st = c.get("/api/v1/ai/status").json()
        check("状态接口不受测试影响（未启用仍 can_send=false）",
              st.get("can_send") is False and st.get("enabled") is False, st)

        # ---------- 3) 表单临时覆盖：不落盘、不进日志 ----------
        cfg_before = read_text(cfg_file)
        n0 = chat_count()
        r = post_test({"ai_provider": "openai_compatible", "ai_base_url": base, "ai_model": "tmp-model",
                       "ai_api_key": TMP_KEY})
        lc = last_chat()
        check("表单临时覆盖测试成功（模型/密钥用本次值，api_key_source=input，响应与日志不含临时密钥）",
              r.get("ok") is True and r.get("model") == "tmp-model" and r.get("api_key_source") == "input"
              and chat_count() == n0 + 1 and lc["body"].get("model") == "tmp-model"
              and lc["auth"] == "Bearer " + TMP_KEY
              and TMP_KEY not in json.dumps(r, ensure_ascii=False)
              and TMP_KEY not in json.dumps(logs_now(), ensure_ascii=False), r)
        check("临时覆盖不落盘：设置文件与已保存值不变",
              read_text(cfg_file) == cfg_before
              and c.get("/api/v1/settings").json()["settings"].get("ai_model") == "test-model"
              and c.get("/api/v1/settings").json()["settings"].get("ai_api_key_masked") == "sk-****abcd")

        # ---------- 4) 配置不完整 ----------
        n0 = chat_count()
        r = post_test({"ai_model": "  "})
        check("模型为空：ai_not_configured 且零请求",
              r.get("ok") is False and r.get("code") == "ai_not_configured" and chat_count() == n0, r)
        r = post_test({"ai_base_url": ""})
        check("接口地址为空：bad_base_url 且零请求",
              r.get("ok") is False and r.get("code") == "bad_base_url" and chat_count() == n0, r)
        r = post_test({"ai_api_key": ""})
        check("API Key 留空：回退使用已保存 key（测试成功）",
              r.get("ok") is True and r.get("api_key_source") == "saved" and chat_count() == n0 + 1, r)
        patch_settings({"ai_api_key": ""})
        n0 = chat_count()
        r = post_test({})
        check("没有任何 key 且表单未填：ai_not_configured 且零请求",
              r.get("ok") is False and r.get("code") == "ai_not_configured" and chat_count() == n0
              and "API Key" in (r.get("message") or ""), r)
        patch_settings({"ai_api_key": SECRET_KEY})

        # ---------- 5) 非法参数 ----------
        n0 = chat_count()
        for payload, code, nm in [
            ({"ai_base_url": "ftp://x.com"}, "bad_base_url", "非 http(s) 地址"),
            ({"ai_base_url": "https://user:pw@x.com"}, "bad_base_url", "地址带账号密码"),
            ({"ai_base_url": "https://a b.com"}, "bad_base_url", "地址含空白"),
            ({"ai_base_url": "https://x.com:bad"}, "bad_base_url", "端口非数字"),
            ({"ai_base_url": 123}, "bad_base_url", "地址非字符串"),
            ({"ai_provider": "evil"}, "bad_provider", "非法服务商"),
        ]:
            rr = post_test(payload)
            check(f"参数校验：{nm} → ok=false {code} 且零请求",
                  rr.get("ok") is False and rr.get("code") == code and chat_count() == n0, rr)

        # ---------- 6) 上游各类失败 ----------
        r = post_test({"ai_api_key": "sk-wrong-0000000000"})
        check("认证失败：401 → ok=false ai_auth_failed（含 HTTP 401 提示）",
              r.get("ok") is False and r.get("code") == "ai_auth_failed" and r.get("http_status") == 401
              and "401" in (r.get("message") or ""), r)
        n0 = chat_count()
        r = post_test({"ai_model": "err-model"})
        check("上游 500：ok=false ai_http_error（带服务端错误消息）",
              r.get("ok") is False and r.get("code") == "ai_http_error" and r.get("http_status") == 500
              and "upstream boom" in (r.get("message") or "") and chat_count() == n0 + 1, r)
        r = post_test({"ai_model": "nonopenai"})
        check("非 OpenAI 兼容响应：ok=false ai_bad_response",
              r.get("ok") is False and r.get("code") == "ai_bad_response" and r.get("http_status") == 200, r)
        r = post_test({"ai_model": "redir"})
        check("302 重定向不跟随：ok=false ai_http_error（提示重定向）",
              r.get("ok") is False and r.get("code") == "ai_http_error" and r.get("http_status") == 302
              and "重定向" in (r.get("message") or ""), r)
        r = post_test({"ai_model": "huge-model"})
        check("超大响应截断：ok=false ai_response_too_large",
              r.get("ok") is False and r.get("code") == "ai_response_too_large", r)
        n0 = chat_count()
        r = post_test({"ai_model": "plain-model"})
        check("普通文本回复也算连通（不要求分析 JSON）",
              r.get("ok") is True and r.get("http_status") == 200 and chat_count() == n0 + 1, r)
        r = post_test({"ai_base_url": f"http://127.0.0.1:{dead_port}", "ai_model": "test-model"})
        check("服务不可达：ok=false ai_request_failed",
              r.get("ok") is False and r.get("code") == "ai_request_failed", r)

        # ---------- 7) mock 零请求 ----------
        patch_settings({"outbound_enabled": False})
        n0 = chat_count()
        r = post_test({"ai_provider": "mock"})
        check("mock 本地模拟：ok=true / mock=true / 零请求（总开关关闭时也不出网）",
              r.get("ok") is True and r.get("mock") is True and r.get("http_status") == 200
              and r.get("elapsed_ms") == 0 and chat_count() == n0
              and "mock" in (r.get("message") or ""), r)
        patch_settings({"outbound_enabled": True})

        # ---------- 8) 生产默认模式：https 强制 + 私网拦截（直调网关） ----------
        n0 = chat_count()
        strict = RuntimeConfig()
        r = gw.test_connection(core, strict, {"ai_provider": "openai_compatible", "ai_base_url": base,
                                              "ai_model": "test-model", "ai_api_key": SECRET_KEY})
        check("生产模式：http 地址被拒 bad_base_url 且零请求",
              r.get("ok") is False and r.get("code") == "bad_base_url"
              and "https" in (r.get("message") or "") and chat_count() == n0, r)
        r = gw.test_connection(core, strict, {"ai_provider": "openai_compatible",
                                              "ai_base_url": f"https://127.0.0.1:{port}",
                                              "ai_model": "test-model", "ai_api_key": SECRET_KEY})
        check("生产模式：私网地址被拒 private_address 且零请求",
              r.get("ok") is False and r.get("code") == "private_address" and chat_count() == n0, r)

        # ---------- 9) 前端与路由静态断言 ----------
        appjs = _web_js()
        appcss = read_text(os.path.join(WEB, "app.css"))
        router = read_text(os.path.join(SERVER, "routers", "ai.py"))
        gwpy = read_text(os.path.join(SERVER, "services", "ai_gateway.py"))
        check("前端：保存按钮旁有「测试连接」按钮 + 结果区",
              'id="aiTest"' in appjs and "测试连接" in appjs and 'id="aiTestOut"' in appjs
              and 'class="ai-test-out"' in appjs
              and 0 <= appjs.index('id="aiSave"') < appjs.index('id="aiTest"'))
        check("前端：点击调用 POST /ai/test（超时 30s），展示成功/失败/测试中与 toast",
              "api('/ai/test'" in appjs and "timeout: 30000" in appjs
              and "ai-test-out ok" in appjs and "ai-test-out fail" in appjs and "ai-test-out testing" in appjs
              and "ai_connection_test: 'AI 连接测试'" in appjs and "AI 服务连接正常" in appjs)
        check("样式：结果行（成功绿 / 失败红 / 测试中）与按钮行",
              ".ai-test-out.ok{" in appcss and ".ai-test-out.fail{" in appcss
              and ".ai-test-out.testing{" in appcss and ".ai-acts{" in appcss)
        check("路由与网关：POST /ai/test → gw.test_connection；唯一出站口内实现",
              '@router.post("/test")' in router and "gw.test_connection(core, cfg" in router
              and "def test_connection(core, cfg_runtime=None, payload=None)" in gwpy
              and 'core.log("ai_connection_test"' in gwpy)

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
