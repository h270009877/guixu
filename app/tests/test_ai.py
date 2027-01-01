# -*- coding: utf-8 -*-
"""归墟 v0.5 · AI 智能分析（M4）自动化测试。

不联网：本机起 OpenAI 兼容夹具（/chat/completions），覆盖
  设置 ai_*（类型/取值校验、密钥脱敏返回、日志不含密钥）/
  状态 / 候选筛选（排除敏感库、受保护、私密机密）/
  上下文包（security_level + 密级提示段）/ 确认卡 /
  发送前五道闸门（拒绝时零请求 + 台账 blocked）/
  真实 HTTP 出站成功（请求头/请求体/解析/记录/台账/日志链）/
  非 JSON 输出、上游 500、认证失败、mock provider（零网络）。

运行：app/.venv/Scripts/python app/tests/test_ai.py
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
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import ai_gateway as gw                  # noqa: E402

PASS, FAIL = [], []
CHAT_REQS = []
REQ_LOCK = threading.Lock()
SECRET_KEY = "sk-test-1234567890abcd"


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def body_of(title, extra=""):
    return (f"## 一、适用范围\n\n{title} 的第一段正文，包含足够的字数用于构造上下文与分析。{extra}\n\n"
            f"## 二、要点\n\n- 要点一：{title} 的色温一致性与反射结构需要同时达标。\n- 要点二：验收时保留记录。\n")


class ChatHandler(BaseHTTPRequestHandler):
    server_version = "GuixuChatFixture/1.0"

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
        with REQ_LOCK:
            CHAT_REQS.append({"path": self.path, "auth": self.headers.get("Authorization") or "",
                              "ctype": self.headers.get("Content-Type") or "", "body": body})
        if self.path != "/chat/completions":
            return self._json(404, {"error": {"message": "not found"}})
        model = body.get("model") or ""
        if model == "err-model":
            return self._json(500, {"error": {"message": "upstream boom"}})
        if model == "auth-model":
            return self._json(401, {"error": {"message": "invalid api key"}})
        if model == "plain-model":
            content = "这不是 JSON，只是一段普通文字结论。"
        elif model == "huge-model":
            content = "x" * 8192
        else:
            content = json.dumps({
                "summary": "夹具模型分析结果",
                "conclusions": [{"text": "依据资料 [1] 的结论：色温一致性需同时满足反射结构", "citations": [1]}],
                "gaps": [], "actions": ["复核验收记录"],
            }, ensure_ascii=False)
        return self._json(200, {"id": "chatcmpl-fixture", "object": "chat.completion", "model": model,
                                "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                             "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200}})


def chat_count():
    with REQ_LOCK:
        return len(CHAT_REQS)


def last_chat():
    with REQ_LOCK:
        return CHAT_REQS[-1] if CHAT_REQS else None


def read_json_file(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ChatHandler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    data = tempfile.mkdtemp(prefix="gx_ai_test_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig(allow_private_fetch=True))   # 仅测试：允许本机夹具作为 AI 服务地址
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")
        std_id = std["library_id"]
        sens_id = next(l for l in libs if l["mode"] == "sensitive")["library_id"]

        def mk(title, body=None, lib=None, **kw):
            payload = {"library_id": lib or std_id, "title": title, "topic": "AI测试",
                       "body": body or body_of(title), "tags": "AI测试, 验收"}
            payload.update(kw)
            r = c.post("/api/v1/items", json=payload)
            assert r.status_code == 201, r.text
            return r.json()["item"]

        A = mk("资料A-白底图验收", body_of("白底图验收", "资料A独有词：色卡比对。"))
        B = mk("资料B-内部报价口径", body_of("内部报价口径", "资料B独有词：内部底价。"), security_level="internal")
        C = mk("资料C-受保护条目", body_of("受保护条目", "资料C独有词：受保护内容。"))
        r = c.post(f"/api/v1/items/{C['id']}/whitelist", json={"reason": "AI 测试受保护"})
        check("准备：条目C加入受保护白名单", r.status_code == 200 and r.json()["item"]["protected"] is True, r.text[:120])
        D = mk("资料D-私密条目", body_of("私密条目"), security_level="private", confirm_sensitive=True)
        vault_id = D["library_id"]
        check("准备：私密条目自动归入敏感库（非通用库）", vault_id != std_id, (vault_id, std_id))

        # ---------- 1) 设置默认值与校验 ----------
        s0 = c.get("/api/v1/settings").json()["settings"]
        check("AI 设置默认值（未启用 / deepseek / 默认地址与模型 / 无密钥）",
              s0.get("ai_enabled") is False and s0.get("ai_provider") == "deepseek"
              and s0.get("ai_base_url") == "https://api.deepseek.com" and s0.get("ai_model") == "deepseek-chat"
              and s0.get("ai_api_key_set") is False and s0.get("ai_api_key_masked") == ""
              and "ai_api_key" not in s0, s0)
        bads = [
            ({"ai_provider": "bad"}, 400, "bad_provider", "非法 provider"),
            ({"ai_base_url": "ftp://x.com"}, 400, "bad_base_url", "非 http(s) 地址"),
            ({"ai_base_url": "https://user:pw@x.com"}, 400, "bad_base_url", "地址带账号密码"),
            ({"ai_model": "  "}, 400, "bad_request", "空模型名"),
            ({"ai_enabled": "yes"}, 400, "bad_request", "ai_enabled 非布尔"),
            ({"whatever": 1}, 400, "bad_request", "未知设置项"),
        ]
        for patch, st, code, nm in bads:
            r = c.patch("/api/v1/settings", json=patch)
            check(f"AI 设置校验：{nm} → {st} {code}",
                  r.status_code == st and r.json()["error"]["code"] == code, (r.status_code, r.text[:140]))

        logs_before = len(c.get("/api/v1/logs?limit=200").json()["logs"])
        r = c.patch("/api/v1/settings", json={
            "ai_provider": "openai_compatible", "ai_base_url": base, "ai_model": "test-model", "ai_api_key": SECRET_KEY})
        s1 = r.json().get("settings") or {}
        check("保存 AI 服务配置成功且密钥脱敏返回",
              r.status_code == 200 and s1.get("ai_provider") == "openai_compatible" and s1.get("ai_base_url") == base
              and s1.get("ai_model") == "test-model" and s1.get("ai_api_key_set") is True
              and s1.get("ai_api_key_masked") == "sk-****abcd" and SECRET_KEY not in r.text, (r.status_code, s1))
        cfg_file = os.path.join(data, "设置", "设置.json")
        cfg_raw = read_text(cfg_file)
        check("设置落盘：密钥不再以明文保存（v0.30.0 起为 DPAPI 密文 ai_api_key_enc，配置项仍在）",
              SECRET_KEY not in cfg_raw and "ai_enabled" in cfg_raw
              and ('"ai_api_key_enc": "dpapi:' in cfg_raw or '"ai_api_key_enc": "plain:' in cfg_raw))
        logs = c.get("/api/v1/logs?limit=200").json()["logs"]
        check("配置变更写入 ai_config_update 且日志不含密钥",
              any(x["action"] == "ai_config_update" for x in logs)
              and SECRET_KEY not in json.dumps(logs, ensure_ascii=False), [x["action"] for x in logs[:6]])
        s2 = c.get("/api/v1/settings").json()["settings"]
        check("GET 设置不回传原始密钥", SECRET_KEY not in json.dumps(s2, ensure_ascii=False) and s2["ai_api_key_set"] is True, s2)

        # ---------- 2) 状态 ----------
        st = c.get("/api/v1/ai/status").json()
        check("AI 状态：未启用 + 总开关关闭 → can_send=false 且原因齐全",
              st.get("enabled") is False and st.get("configured") is True and st.get("outbound_enabled") is False
              and st.get("can_send") is False and st.get("blocked_reasons") == ["ai_disabled", "outbound_disabled"]
              and st.get("api_key_masked") == "sk-****abcd" and (st.get("ledger") or {}).get("chain", {}).get("ok") is True, st)

        # ---------- 3) 候选筛选 ----------
        cand = c.get("/api/v1/ai/candidates?library_id=" + std_id).json()
        by_id = {x["id"]: x for x in cand["candidates"]}
        check("候选：通用库普通/内部条目可选",
              by_id.get(A["id"], {}).get("selectable") is True and by_id.get(B["id"], {}).get("selectable") is True
              and by_id.get(B["id"], {}).get("security_level") == "internal", by_id.get(B["id"]))
        check("候选：受保护条目排除（protected_whitelist）",
              by_id.get(C["id"], {}).get("selectable") is False and by_id.get(C["id"], {}).get("reason") == "protected_whitelist",
              by_id.get(C["id"]))
        check("候选：私密条目不在通用库候选里", D["id"] not in by_id and cand["library_sensitive"] is False)
        cand_v = c.get("/api/v1/ai/candidates?library_id=" + vault_id).json()
        check("候选：敏感库整库不可选（library_sensitive）",
              cand_v["library_sensitive"] is True and cand_v["selectable"] == 0
              and all(x["selectable"] is False and x["reason"] == "library_sensitive" for x in cand_v["candidates"])
              and any(x["id"] == D["id"] for x in cand_v["candidates"]), cand_v.get("library_mode"))
        cand_q = c.get("/api/v1/ai/candidates?library_id=" + std_id + "&q=%E6%8A%A5%E4%BB%B7").json()
        check("候选：关键词过滤命中资料B",
              any(x["id"] == B["id"] for x in cand_q["candidates"]), cand_q.get("candidates"))

        # ---------- 4) 上下文包 ----------
        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [A["id"], B["id"]], "direction": "对比验收口径"})
        ctx = (r.json().get("context") or {}) if r.status_code == 200 else {}
        check("上下文包：含 security_level=internal 与密级提示段",
              r.status_code == 200 and ctx.get("security_level") == "internal"
              and "内部" in (ctx.get("security_notice") or "") and ctx["text"].startswith("## 密级提示")
              and "对比验收口径" in ctx["text"] and "资料 [1]" in ctx["text"] and "资料 [2]" in ctx["text"]
              and A["title"] in ctx["text"] and B["title"] in ctx["text"]
              and (ctx.get("totals") or {}).get("items") == 2 and ctx.get("network") == "none", r.text[:260])
        r = c.post("/api/v1/ai/context", json={"library_id": std_id, "item_ids": [A["id"]]})
        ctx_pub = (r.json().get("context") or {}) if r.status_code == 200 else {}
        check("上下文包：仅公开条目无密级提示段",
              r.status_code == 200 and ctx_pub.get("security_level") == "public"
              and ctx_pub.get("security_notice") == "" and "## 密级提示" not in ctx_pub.get("text", ""), r.text[:200])

        def ctx_err(payload, code, http, name):
            rr = c.post("/api/v1/ai/context", json=payload)
            ok = rr.status_code == http and rr.json()["error"]["code"] == code
            check(name, ok, (rr.status_code, rr.text[:140]))

        ctx_err({"library_id": std_id, "item_ids": [C["id"]]}, "protected_whitelist", 403, "上下文拒绝受保护条目 → 403 protected_whitelist")
        ctx_err({"library_id": vault_id, "item_ids": [D["id"]]}, "library_sensitive", 403, "上下文拒绝敏感库 → 403 library_sensitive")
        ctx_err({"library_id": std_id, "item_ids": [D["id"]]}, "item_not_in_library", 400, "跨库条目 → 400 item_not_in_library")
        ctx_err({"library_id": std_id, "item_ids": []}, "no_items", 400, "未选条目 → 400 no_items")
        ctx_err({"library_id": std_id, "item_ids": ["kb_NOTEXIST"]}, "item_not_found", 404, "条目不存在 → 404 item_not_found")
        big_lib = c.post("/api/v1/libraries", json={"name": "AI批量库", "mode": "standard"}).json()["library"]
        big_ids = [mk(f"批量{i}", lib=big_lib["library_id"])["id"] for i in range(9)]
        ctx_err({"library_id": big_lib["library_id"], "item_ids": big_ids}, "too_many_items", 400, "超过 8 条 → 400 too_many_items")

        # ---------- 5) 确认卡与发送闸门（必须零请求） ----------
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"], B["id"]], "direction": "对比验收口径"})
        cf = r.json() if r.status_code == 200 else {}
        card = cf.get("confirm_card") or {}
        token = cf.get("confirm_token") or ""
        check("确认卡：令牌/条数/密级/警告齐全且未发送任何请求",
              r.status_code == 200 and token.startswith("cf_") and card.get("counts", {}).get("items") == 2
              and card.get("security_level") == "internal" and card.get("provider") == "openai_compatible"
              and card.get("model") == "test-model" and len(card.get("warnings") or []) >= 2
              and "未启用" in "；".join(card.get("warnings") or []) and chat_count() == 0, (r.status_code, card.get("warnings"), chat_count()))
        check("确认后仍零请求（确认卡不发网络）", chat_count() == 0, chat_count())

        def send_err(tok, code, http, name, confirm=True):
            rr = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": confirm})
            ok = rr.status_code == http and rr.json()["error"]["code"] == code
            check(name, ok and chat_count() == 0, (rr.status_code, rr.text[:160], chat_count()))

        send_err(token, "confirm_required", 409, "未确认 confirm=false → 409 confirm_required", confirm=False)
        send_err("bad-token", "bad_confirm_token", 400, "令牌格式非法 → 400 bad_confirm_token")
        send_err("cf_0000000000000000", "confirm_not_found", 404, "令牌不存在 → 404 confirm_not_found")
        send_err(token, "ai_disabled", 403, "闸门1：AI 未启用 → 403 ai_disabled（零请求）")
        c.patch("/api/v1/settings", json={"ai_enabled": True})
        send_err(token, "outbound_disabled", 403, "闸门2：出站总开关关闭 → 403 outbound_disabled（零请求）")
        c.patch("/api/v1/settings", json={"outbound_enabled": True})
        c.patch("/api/v1/settings", json={"ai_api_key": ""})
        send_err(token, "ai_not_configured", 403, "闸门3：清空密钥 → 403 ai_not_configured（零请求）")
        c.patch("/api/v1/settings", json={"ai_api_key": SECRET_KEY})

        # 闸门4：确认后条目被加入受保护
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]], "direction": "单条分析"})
        tok_prot = r.json()["confirm_token"]
        c.post(f"/api/v1/items/{A['id']}/whitelist", json={"reason": "确认后加保护"})
        send_err(tok_prot, "protected_whitelist", 403, "闸门4：确认后条目受保护 → 403 protected_whitelist（零请求）")
        c.delete(f"/api/v1/items/{A['id']}/whitelist", params={"new_security_level": "public"})

        # 闸门5：确认后内容变更 → 需重新确认
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [B["id"]], "direction": "单条分析"})
        tok_chg = r.json()["confirm_token"]
        rr = c.patch(f"/api/v1/items/{B['id']}", json={"body": body_of("内部报价口径", "确认后新增内容。"), "expected_version": 1})
        check("准备：PATCH 修改资料B成功", rr.status_code == 200, rr.text[:140])
        send_err(tok_chg, "context_changed", 409, "确认后内容变化 → 409 context_changed（零请求）")

        # 闸门：确认后所在库改为敏感库
        tmp_lib = c.post("/api/v1/libraries", json={"name": "AI测试库", "mode": "standard"}).json()["library"]
        T = mk("临库条目", lib=tmp_lib["library_id"])
        r = c.post("/api/v1/ai/confirm", json={"library_id": tmp_lib["library_id"], "item_ids": [T["id"]], "direction": "单条分析"})
        tok_lib = r.json()["confirm_token"]
        rr = c.post(f"/api/v1/libraries/{tmp_lib['library_id']}/egress", json={"mode": "sensitive", "reason": "AI 测试"})
        send_err(tok_lib, "library_sensitive", 403, "确认后库改为敏感库 → 403 library_sensitive（零请求）")
        rr = c.post(f"/api/v1/libraries/{tmp_lib['library_id']}/egress", json={"mode": "standard", "confirm_name": "AI测试库"})
        check("准备：临时库恢复通用库", rr.status_code == 200, rr.text[:140])

        led = c.get("/api/v1/ai/ledger?limit=100").json()
        blocked = [e for e in led["entries"] if e.get("status") == "blocked"]
        reasons = {e.get("reason") for e in blocked}
        check("被拒绝请求均写入台账（blocked）且软件日志含 ai_blocked",
              {"ai_disabled", "outbound_disabled", "ai_not_configured", "protected_whitelist",
               "context_changed", "library_sensitive"} <= reasons
              and any(x["action"] == "ai_blocked" for x in c.get("/api/v1/logs?limit=100").json()["logs"])
              and led.get("chain", {}).get("ok") is True, (reasons, led.get("chain")))
        check("所有闸门拒绝期间夹具零请求（未发出任何 AI 请求）", chat_count() == 0, chat_count())

        # ---------- 6) 成功发送（真实 HTTP 到夹具） ----------
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"], B["id"]], "direction": "对比验收口径"})
        token_ok = r.json()["confirm_token"]
        r = c.post("/api/v1/ai/send", json={"confirm_token": token_ok, "confirm": True})
        res = r.json() if r.status_code == 200 else {}
        parsed = (res.get("result") or {}).get("parsed") or {}
        check("成功发送返回 200（解析 JSON / usage / 密级）",
              r.status_code == 200 and res.get("ok") is True and str(res.get("analysis_id", "")).startswith("ai_")
              and parsed.get("summary") == "夹具模型分析结果" and len(parsed.get("conclusions") or []) == 1
              and (res.get("usage") or {}).get("total_tokens") == 200
              and res.get("provider") == "openai_compatible" and res.get("model") == "test-model"
              and res.get("context", {}).get("security_level") == "internal"
              and str(res.get("ledger", "")).startswith("sha256:"), r.text[:300])
        check("夹具收到恰好 1 次请求（路径/鉴权/模型正确）",
              chat_count() == 1 and (last_chat() or {}).get("path") == "/chat/completions"
              and (last_chat() or {}).get("auth") == "Bearer " + SECRET_KEY
              and (last_chat() or {}).get("body", {}).get("model") == "test-model"
              and len((last_chat() or {}).get("body", {}).get("messages") or []) == 2,
              (chat_count(), (last_chat() or {}).get("path"), (last_chat() or {}).get("auth")))
        msgs = (last_chat() or {}).get("body", {}).get("messages") or [{}]
        user_msg = msgs[1].get("content", "") if len(msgs) > 1 else ""
        check("发送的上下文含密级提示段与资料标题",
              msgs[0].get("role") == "system" and "## 密级提示" in user_msg and "对比验收口径" in user_msg
              and "资料 [1]" in user_msg and A["title"] in user_msg and B["title"] in user_msg, user_msg[:160])
        aid = res.get("analysis_id", "")
        rec_path = os.path.join(data, "AI", "记录", f"{aid}.json")
        led_path = os.path.join(data, "AI", "台账.jsonl")
        check("分析记录落盘 AI/记录/<analysis_id>.json 且不含密钥",
              os.path.isfile(rec_path) and read_json_file(rec_path).get("schema") == gw.RECORD_SCHEMA
              and read_json_file(rec_path).get("response", {}).get("parsed", {}).get("summary") == "夹具模型分析结果"
              and SECRET_KEY not in read_text(rec_path))
        check("台账 AI/台账.jsonl 追加成功记录且整链校验通过、不含密钥",
              os.path.isfile(led_path) and core.verify_chain(led_path)["ok"] is True
              and SECRET_KEY not in read_text(led_path), core.verify_chain(led_path) if os.path.isfile(led_path) else None)
        pending = os.path.join(data, "AI", "待确认", token_ok + ".json")
        check("确认令牌一次性核销（待确认文件已删除）", not os.path.exists(pending))
        r2 = c.post("/api/v1/ai/send", json={"confirm_token": token_ok, "confirm": True})
        check("同一令牌二次发送 → 404 confirm_not_found", r2.status_code == 404 and r2.json()["error"]["code"] == "confirm_not_found", r2.text[:140])
        logs = c.get("/api/v1/logs?limit=100").json()["logs"]
        acts = [x["action"] for x in logs]
        ok_resp = next((x for x in logs if x["action"] == "ai_response" and x.get("detail", {}).get("ok") is True), None)
        check("软件日志含 ai_request / ai_response(ok) 且不含密钥",
              "ai_request" in acts and bool(ok_resp) and ok_resp["detail"].get("analysis_id") == aid
              and SECRET_KEY not in json.dumps(logs, ensure_ascii=False), (acts[:8], ok_resp))

        # ---------- 7) 非 JSON 输出 / 上游 500 / 认证失败 / 超时类 ----------
        c.patch("/api/v1/settings", json={"ai_model": "plain-model"})
        tok = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]], "direction": "单条分析"}).json()["confirm_token"]
        r = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": True})
        res = r.json() if r.status_code == 200 else {}
        check("模型输出非 JSON：仍成功并保留原文（parsed=null + parse_note）",
              r.status_code == 200 and (res.get("result") or {}).get("parsed") is None
              and "JSON" in ((res.get("result") or {}).get("parse_note") or "")
              and "不是 JSON" in ((res.get("result") or {}).get("raw_text") or ""), r.text[:220])

        c.patch("/api/v1/settings", json={"ai_model": "err-model"})
        tok = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]], "direction": "单条分析"}).json()["confirm_token"]
        n0 = chat_count()
        r = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": True})
        led2 = c.get("/api/v1/ai/ledger?limit=5").json()
        check("上游 500 → 502 ai_http_error，台账记 error，确认文件保留可重试",
              r.status_code == 502 and r.json()["error"]["code"] == "ai_http_error" and chat_count() == n0 + 1
              and led2["entries"][0].get("status") == "error" and led2["entries"][0].get("reason") == "ai_http_error"
              and os.path.exists(os.path.join(data, "AI", "待确认", tok + ".json")), (r.status_code, r.text[:160]))
        logs = c.get("/api/v1/logs?limit=30").json()["logs"]
        check("失败响应写入 ai_response(ok=false)",
              any(x["action"] == "ai_response" and x.get("detail", {}).get("ok") is False
                  and x["detail"].get("error") == "ai_http_error" for x in logs), [x["action"] for x in logs[:8]])

        c.patch("/api/v1/settings", json={"ai_model": "auth-model"})
        tok = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]], "direction": "单条分析"}).json()["confirm_token"]
        r = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": True})
        check("认证失败 401 → 502 ai_auth_failed", r.status_code == 502 and r.json()["error"]["code"] == "ai_auth_failed", r.text[:140])

        old_limit = gw.MAX_AI_RESPONSE_BYTES
        gw.MAX_AI_RESPONSE_BYTES = 1024
        try:
            c.patch("/api/v1/settings", json={"ai_model": "huge-model"})
            tok = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]],
                                                      "direction": "单条分析"}).json()["confirm_token"]
            n0 = chat_count()
            r = c.post("/api/v1/ai/send", json={"confirm_token": tok, "confirm": True})
            led_huge = c.get("/api/v1/ai/ledger?limit=3").json()
            check("AI 响应体超过硬上限 → 502 ai_response_too_large，台账记 error，确认文件保留可重试",
                  r.status_code == 502 and r.json()["error"]["code"] == "ai_response_too_large"
                  and chat_count() == n0 + 1
                  and (led_huge.get("entries") or [{}])[0].get("reason") == "ai_response_too_large"
                  and os.path.exists(os.path.join(data, "AI", "待确认", tok + ".json")),
                  (r.status_code, r.text[:160], chat_count()))
        finally:
            gw.MAX_AI_RESPONSE_BYTES = old_limit
            c.patch("/api/v1/settings", json={"ai_model": "test-model"})

        # ---------- 8) mock provider（零网络） ----------
        r = c.patch("/api/v1/settings", json={"ai_provider": "mock", "ai_model": "mock-model"})
        check("切换 provider=mock", r.status_code == 200 and r.json()["settings"]["ai_provider"] == "mock", r.text[:160])
        n0 = chat_count()
        r = c.post("/api/v1/ai/confirm", json={"library_id": std_id, "item_ids": [A["id"]], "direction": "离线演示"})
        cfm = r.json()
        r = c.post("/api/v1/ai/send", json={"confirm_token": cfm["confirm_token"], "confirm": True})
        res = r.json() if r.status_code == 200 else {}
        mp = (res.get("result") or {}).get("parsed") or {}
        check("mock provider 发送成功且零网络请求（夹具计数不变）",
              r.status_code == 200 and res.get("provider") == "mock" and chat_count() == n0
              and mp.get("mock") is True and "离线模拟" in (mp.get("summary") or "")
              and "离线演示" in (mp.get("summary") or ""), (r.status_code, r.text[:200], n0, chat_count()))
        led3 = c.get("/api/v1/ai/ledger?limit=50").json()
        check("mock 记录同样入台账且链完整",
              led3["entries"][0].get("status") == "ok" and led3["entries"][0].get("provider") == "mock"
              and led3.get("chain", {}).get("ok") is True, led3["entries"][0])

        # ---------- 9) 台账接口与总校验 ----------
        led_all = c.get("/api/v1/ai/ledger?limit=200").json()
        check("台账条目倒序返回且链校验通过",
              led_all.get("chain", {}).get("ok") is True and led_all.get("count", 0) >= 8
              and led_all["entries"][0].get("at", "") >= led_all["entries"][-1].get("at", "")
              and SECRET_KEY not in json.dumps(led_all, ensure_ascii=False), led_all.get("chain"))
        check("台账文件不含任何密钥片段", "sk-test" not in read_text(led_path))
        check("全部通过", not FAIL, FAIL)
    finally:
        srv.shutdown()
        srv.server_close()
        core.close()
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
