# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""活知识推理网关：所有云端调用的唯一出口。

与既有 AI 候选分析共享安全底线：仅 TLS、禁止 URL 凭据、不跟随重定向、DNS 固定、
私网防护、响应上限。另加三道"活知识"闸门：用户显式同意、当天 token 预算、敏感来源永不出网。
即使调用方误传敏感标记，网关在读取配置或发请求前就会拒绝。
"""
import json
import math
import re
import secrets
import time
from contextlib import nullcontext
from urllib.parse import urlsplit

import httpx

from errors import ApiError
from services.ai_gateway import check_host
from services.web_capture import pinned_http_client

from .extract import utcnow

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_DAILY_BUDGET = 80000
MAX_USAGE_TOKENS = 1000000000
CONSENT_DEFAULTS = {
    "enabled": False,          # 允许后台整理/提问使用 AI（仍受下面两项约束）
    "allow_cloud": False,     # 显式允许把选中的公开原文摘录发给 AI 服务
    "allow_dream": True,      # 允许夜间思考（仍需 enabled + allow_cloud）
    "allow_proactive": False,  # 允许主动弹出机会（默认只做站内提示，不弹打扰）
}


class GatewayError(Exception):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class MindGateway:
    def __init__(self, store, core, transport=None, timeout=35.0, allow_private=False):
        self.store = store
        self.core = core
        self.transport = transport
        self.timeout = timeout
        self.allow_private = allow_private

    # ---------- 设置/同意/预算 ----------
    def _core_lock(self):
        """读取宿主设置/配置时复用 Core 的共享连接锁，避免与原有请求并发。"""
        lock = getattr(self.core, "lock", None)
        return lock if lock is not None else nullcontext()

    def consent(self):
        import json
        row = self.store.one("SELECT value FROM kv WHERE key='consent'")
        data = dict(CONSENT_DEFAULTS)
        if row:
            try:
                data.update(json.loads(row["value"]))
            except Exception:
                pass
        for k in CONSENT_DEFAULTS:
            data[k] = bool(data.get(k))
        return data

    def daily_budget(self, profile="mind"):
        if profile == "steward":
            # 智能管家独立预算（设置在 设置/设置.json 的 steward_ai_daily_budget），与活知识每日预算分开。
            cfg = self._config("steward")
            try:
                return max(0, min(10000000, int(cfg.get("steward_budget") or 0)))
            except (TypeError, ValueError):
                return 0
        try:
            return max(0, min(10000000, int(self.store.scalar("SELECT value FROM kv WHERE key='daily_budget'", default=DEFAULT_DAILY_BUDGET))))
        except (TypeError, ValueError):
            return DEFAULT_DAILY_BUDGET

    def used_today(self, profile="mind"):
        day = utcnow()[:10]
        if profile == "steward":
            total = int(self.store.scalar("SELECT COALESCE(SUM(CASE WHEN total_tokens>0 THEN total_tokens ELSE 0 END),0) FROM ai_usage WHERE day=? AND kind='steward'", (day,)))
        else:
            total = int(self.store.scalar("SELECT COALESCE(SUM(CASE WHEN total_tokens>0 THEN total_tokens ELSE 0 END),0) FROM ai_usage WHERE day=? AND kind!='steward'", (day,)))
        # 历史损坏行可能为负数；逐行忽略负值，不能用它冲减正常用量、变相放大预算。
        return max(0, total)

    def _ensure_budget_table(self):
        """预算预留与调用账本同库存放，用 SQLite 写事务串行化进程内外的准入。"""
        if getattr(self, "_budget_table_ready", False):
            return
        self.store.run("""
            CREATE TABLE IF NOT EXISTS ai_budget_pending (
                id TEXT PRIMARY KEY,
                day TEXT NOT NULL,
                profile TEXT NOT NULL,
                kind TEXT NOT NULL,
                run_id TEXT NOT NULL DEFAULT '',
                amount INTEGER NOT NULL CHECK(amount >= 0),
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        self.store.run("CREATE INDEX IF NOT EXISTS idx_budget_pending_day ON ai_budget_pending(day, profile)")
        self.store.run("CREATE INDEX IF NOT EXISTS idx_budget_pending_expiry ON ai_budget_pending(expires_at)")
        self._budget_table_ready = True

    def reserved_today(self, profile="mind"):
        self._ensure_budget_table()
        self.store.run("DELETE FROM ai_budget_pending WHERE expires_at <= ?", (time.time(),))
        return int(self.store.scalar(
            "SELECT COALESCE(SUM(amount),0) FROM ai_budget_pending WHERE day=? AND profile=?",
            (utcnow()[:10], profile),
        ))

    def _reserve_budget(self, day, profile, kind, run_id, amount, budget):
        """在事务中检查已记账+未过期预留并占位，避免并发调用同时看到同一份余额。"""
        self._ensure_budget_table()
        rid = "reserve_" + secrets.token_hex(12)
        now = time.time()
        # 预留必须覆盖一次上游调用的最长等待；正常完成/失败会在 finally 中立即释放。
        ttl = max(60.0, float(self.timeout or 35.0) * 2.0 + 30.0)
        with self.store.transaction() as con:
            con.execute("DELETE FROM ai_budget_pending WHERE expires_at <= ?", (now,))
            if profile == "steward":
                row = con.execute("SELECT COALESCE(SUM(CASE WHEN total_tokens>0 THEN total_tokens ELSE 0 END),0) FROM ai_usage WHERE day=? AND kind='steward'", (day,)).fetchone()
            else:
                row = con.execute("SELECT COALESCE(SUM(CASE WHEN total_tokens>0 THEN total_tokens ELSE 0 END),0) FROM ai_usage WHERE day=? AND kind!='steward'", (day,)).fetchone()
            used = max(0, int(row[0] or 0))
            held = int(con.execute(
                "SELECT COALESCE(SUM(amount),0) FROM ai_budget_pending WHERE day=? AND profile=?", (day, profile)
            ).fetchone()[0] or 0)
            if budget <= 0 or used + held + int(amount) > budget:
                if profile == "steward":
                    raise GatewayError("BUDGET_EXCEEDED", f"智能管家今日 AI 预算不足（已用 {used} / 上限 {budget} tokens），明天再试或在设置中调整", 429)
                raise GatewayError("BUDGET_EXCEEDED", f"今日 AI 预算不足（已用 {used} / 上限 {budget} tokens），明天再试或在设置中调整", 429)
            con.execute(
                "INSERT INTO ai_budget_pending(id,day,profile,kind,run_id,amount,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (rid, day, profile, kind, run_id or "", int(amount), now, now + ttl),
            )
        return rid

    def _release_reservation(self, reservation_id):
        if reservation_id:
            self.store.run("DELETE FROM ai_budget_pending WHERE id=?", (reservation_id,))

    @staticmethod
    def _usage_count(value):
        """把供应商 usage 清洗为非负整数；布尔、负数、NaN/Inf、非数字一律视为缺失。"""
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            number = value
        elif isinstance(value, float):
            if not math.isfinite(value) or not value.is_integer():
                return None
            number = int(value)
        elif isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
            try:
                number = int(value.strip())
            except ValueError:
                return None
        else:
            return None
        if number < 0:
            return None
        return min(number, MAX_USAGE_TOKENS)

    def _config(self, profile="mind"):
        steward = profile == "steward"
        try:
            with self._core_lock():
                if steward:
                    cfg = dict(self.core.get_steward_ai_config() or {})
                else:
                    cfg = dict(self.core.get_ai_config() or {})
        except Exception:
            cfg = {}
        if steward:
            return {
                "provider": (cfg.get("steward_ai_provider") or "deepseek").strip(),
                "base_url": (cfg.get("steward_ai_base_url") or "").strip(),
                "model": (cfg.get("steward_ai_model") or "").strip(),
                "api_key": (cfg.get("steward_ai_api_key") or "").strip(),
                "ai_enabled": bool(cfg.get("steward_ai_enabled")),
                "steward_budget": cfg.get("steward_ai_daily_budget"),
            }
        return {
            "provider": (cfg.get("ai_provider") or "deepseek").strip(),
            "base_url": (cfg.get("ai_base_url") or "").strip(),
            "model": (cfg.get("ai_model") or "").strip(),
            "api_key": (cfg.get("ai_api_key") or "").strip(),
            "ai_enabled": bool(cfg.get("ai_enabled")),
        }

    def status(self, profile="mind"):
        cfg = self._config(profile)
        try:
            with self._core_lock():
                outbound = bool(self.core.get_settings().get("outbound_enabled"))
        except Exception:
            outbound = False
        provider = cfg["provider"]
        is_mock = provider == "mock"
        key_set = bool(cfg["api_key"])
        configured = is_mock or (key_set and bool(cfg["base_url"]) and bool(cfg["model"]))
        budget = self.daily_budget(profile)
        used = self.used_today(profile)
        reserved = self.reserved_today(profile)
        reasons = []
        if profile == "steward":
            # 智能管家（管家代管）独立档案：只认自己的开关、模型、接口与预算；
            # 不读取活知识 AI 授权（consent），也不占用活知识的每日预算。
            if not cfg["ai_enabled"]:
                reasons.append("未开启智能管家 AI")
            if not is_mock:
                if not outbound:
                    reasons.append("未开启外部数据出口")
                if not key_set:
                    reasons.append("未配置 API Key")
                if not cfg["base_url"]:
                    reasons.append("未配置 AI 接口地址")
                if not cfg["model"]:
                    reasons.append("未配置 AI 模型")
            if budget <= 0 or used + reserved >= budget:
                reasons.append("智能管家今日 AI 预算已用完")
            return {
                "profile": "steward",
                "provider": provider, "model": cfg["model"], "base_url_host": self._host(cfg["base_url"]),
                "configured": configured, "key_set": key_set, "ai_enabled": bool(cfg["ai_enabled"]),
                "outbound_enabled": outbound, "is_mock": is_mock,
                "daily_budget": budget, "used_today": used, "reserved_today": reserved,
                "remaining_today": max(0, budget - used - reserved),
                "can_call": not reasons, "not_ready_reasons": reasons,
                "sensitive_cloud_allowed": False,
            }
        consent = self.consent()
        if not consent["enabled"]:
            reasons.append("未开启活知识 AI")
        if not consent["allow_cloud"]:
            reasons.append("未同意云端推理")
        if not is_mock:
            # mock 只在本机生成固定文本，不读取模型配置、不发起网络请求；
            # 因此不应被真实供应商才需要的开关阻挡。真实调用则与 complete()
            # 使用同一组前置条件，避免状态页显示"就绪"而实际调用被拒。
            if not cfg["ai_enabled"]:
                reasons.append("归墟设置中 AI 未启用")
            if not outbound:
                reasons.append("未开启外部数据出口")
            if not key_set:
                reasons.append("未配置 API Key")
            if not cfg["base_url"]:
                reasons.append("未配置 AI Base URL")
            if not cfg["model"]:
                reasons.append("未配置 AI 模型")
        if budget <= 0 or used + reserved >= budget:
            reasons.append("今日 AI 预算已用完")
        return {
            "provider": provider, "model": cfg["model"], "base_url_host": self._host(cfg["base_url"]),
            "configured": configured, "key_set": key_set, "ai_enabled": cfg["ai_enabled"],
            "outbound_enabled": outbound, "is_mock": is_mock, **consent,
            "daily_budget": budget, "used_today": used, "reserved_today": reserved,
            "remaining_today": max(0, budget - used - reserved),
            "can_call": not reasons, "not_ready_reasons": reasons,
            "sensitive_cloud_allowed": False,
        }

    @staticmethod
    def _host(base_url):
        try:
            return urlsplit(base_url).hostname or ""
        except Exception:
            return ""

    # ---------- 唯一调用入口 ----------
    def complete(self, messages, *, kind="ask", source_security="public", sensitive=False,
                 temperature=0.2, max_tokens=1400, run_id="", prompt_version="",
                 mock_response=None, allow_no_outbound_for_mock=True, profile="mind",
                 tools=None, tool_choice=None, timeout=None, disable_thinking=False):
        """返回 {text, provider, model, tokens, usage, mock, tool_calls}。失败抛 GatewayError 并记账。

        timeout：本次请求的读取超时（秒）；None 用网关默认 35 秒。思考型模型（先输出
        reasoning 再输出正文）单次可能思考 30 秒以上，长输出的调用（夜读）需要显式放大。
        disable_thinking：请求体附带 thinking={"type":"disabled"}，让思考型模型跳过思考、
        直接出正文（夜读用：思考过程会吃光输出额度导致正文为空）；若服务端返回 HTTP 400
        （不认识该字段）则去掉该字段自动重试一次，兼容非思考模型/其它供应商。

        profile='mind'（默认）：活知识问答 / 夜读 / 阅读呼应等，读取归墟「AI 智能分析」配置与活知识授权/预算；
        profile='steward'：给「管家代管」与「自动化」用，读取独立的「智能管家 AI」配置与独立预算，
        不读取也不消耗活知识 AI 的授权与预算，两套模型互不接管。
        tools / tool_choice：仅「自动化」的工具调用使用（OpenAI 兼容 function calling），
        返回里的 tool_calls 是模型原样给出的工具调用数组；普通调用保持为空数组、行为不变。
        """
        # 1) 数据分级闸门：无论用户如何授权、无论 mock 或真实，敏感标记一律先拒绝。
        if sensitive or (source_security or "public").lower() not in ("public", "normal", "low"):
            raise GatewayError("SENSITIVE_BLOCKED", "受保护或敏感来源不进入 AI 推理，请在本地规则层处理", 403)
        steward = profile == "steward"
        cfg = self._config(profile)
        provider = cfg["provider"]
        is_mock = provider == "mock"
        if steward:
            if not cfg["ai_enabled"]:
                raise GatewayError("AI_NOT_CONFIGURED", "尚未开启智能管家 AI（设置 › 智能管家 AI 大模型接入）", 409)
        else:
            consent = self.consent()
            if not consent["enabled"] or not consent["allow_cloud"]:
                raise GatewayError("CONSENT_REQUIRED", "尚未开启活知识 AI 或同意云端推理，请先在设置中明确授权", 409)
        if not is_mock:
            if not cfg["ai_enabled"] or not cfg["base_url"] or not cfg["model"] or not cfg["api_key"]:
                raise GatewayError("AI_NOT_CONFIGURED", "智能管家 AI 参数不完整（需要在设置 › 智能管家 AI 大模型接入中启用 AI 并配置模型与 API Key）" if steward
                                   else "AI 参数不完整（需要在归墟设置中启用 AI 并配置模型与 API Key）", 409)
            try:
                with self._core_lock():
                    outbound = bool(self.core.get_settings().get("outbound_enabled"))
            except Exception:
                outbound = False
            if not outbound:
                raise GatewayError("OUTBOUND_DISABLED", "归墟的外部数据出口未开启，不会发起云端请求", 409)
            self._validate_endpoint(cfg["base_url"])
        day = utcnow()[:10]
        budget = self.daily_budget(profile)
        prompt_chars = sum(len(m.get("content") or "") for m in messages)
        prompt_est = max(1, int(prompt_chars / 1.6) + 24)
        if is_mock:
            text = mock_response if mock_response is not None else "（本地演练）当前为 mock 提供方，未发起任何网络请求。"
            pt = prompt_est
            ct = max(1, int(len(text) / 1.6))
            tok = pt + ct
            rid = self._reserve_budget(day, profile, kind, run_id, tok, budget)
            settled = False
            try:
                self._record(day, kind, run_id, provider, cfg["model"], pt, ct, tok, True, "mock", reservation_id=rid)
                settled = True
            finally:
                if not settled:
                    self._release_reservation(rid)
            return {"text": text, "provider": provider, "model": cfg["model"], "tokens": tok,
                    "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": tok},
                    "mock": True, "tool_calls": []}
        body = {"model": cfg["model"], "messages": messages, "temperature": temperature,
                "max_tokens": max_tokens, "stream": False}
        if disable_thinking:
            body["thinking"] = {"type": "disabled"}
        if tools:
            body["tools"] = tools
            if tool_choice:
                body["tool_choice"] = tool_choice
        endpoint = cfg["base_url"].rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
        try:
            output_reserve = min(MAX_USAGE_TOKENS, max(0, int(max_tokens or 0)))
        except (TypeError, ValueError):
            raise GatewayError("BAD_REQUEST", "max_tokens 必须是非负整数", 400) from None
        rid = self._reserve_budget(day, profile, kind, run_id, prompt_est + output_reserve, budget)
        settled = False
        t0 = time.monotonic()
        try:
            try:
                try:
                    data = self._send(endpoint, headers, body, timeout=timeout)
                except GatewayError as e:
                    # 不认识 thinking 字段的服务端会报 HTTP 400：去掉该字段重试一次再判定
                    if disable_thinking and body.get("thinking") and e.code == "AI_HTTP_ERROR" and "HTTP 400" in e.message:
                        body = {k: v for k, v in body.items() if k != "thinking"}
                        data = self._send(endpoint, headers, body, timeout=timeout)
                    else:
                        raise
                try:
                    choice = data["choices"][0]
                    message = choice["message"]
                    text = message.get("content") or ""
                    if not isinstance(text, str):
                        text = str(text)
                    tool_calls = message.get("tool_calls") or []
                    if not isinstance(tool_calls, list):
                        tool_calls = []
                    if not text.strip() and not tool_calls:
                        # 思考型模型（如 deepseek-v4-pro）：思考过程会占用输出额度，
                        # 额度太小会 finish_reason=length 且正文为空。
                        if choice.get("finish_reason") == "length" and str(message.get("reasoning_content") or "").strip():
                            raise GatewayError("AI_THINKING_EXHAUSTED", "AI 的思考过程用完了本次输出上限，没有留下正文；请调高输出上限或换用非思考模型", 502)
                        raise ValueError("empty content")
                except GatewayError:
                    raise
                except Exception:
                    raise GatewayError("AI_BAD_RESPONSE", "AI 服务返回了无法解析的内容", 502)
                raw_usage = data.get("usage")
                usage = raw_usage if isinstance(raw_usage, dict) else {}
                pt = self._usage_count(usage.get("prompt_tokens"))
                ct = self._usage_count(usage.get("completion_tokens"))
                tok = self._usage_count(usage.get("total_tokens"))
                estimated = False
                if not pt:
                    pt = prompt_est
                    estimated = True
                if not ct:
                    completion_text = len(text) + len(json.dumps(tool_calls, ensure_ascii=False)) * (1 if tool_calls else 0)
                    ct = max(1, int(completion_text / 1.6))
                    estimated = True
                if not tok:
                    tok = pt + ct
                    estimated = True
            except GatewayError as e:
                if e.code != "AI_BAD_RESPONSE":
                    self._record(day, kind, run_id, provider, cfg["model"], 0, 0, 0, True, e.code, reservation_id=rid)
                    settled = True
                raise
            except Exception as e:
                self._record(day, kind, run_id, provider, cfg["model"], 0, 0, 0, True, "transport_error", reservation_id=rid)
                settled = True
                raise GatewayError("AI_REQUEST_FAILED", f"AI 请求失败：{e.__class__.__name__}", 502)
            elapsed = int((time.monotonic() - t0) * 1000)
            self._record(day, kind, run_id, provider, cfg["model"], pt, ct, tok, estimated, "ok", reservation_id=rid)
            settled = True
            return {"text": text, "provider": provider, "model": cfg["model"], "tokens": tok,
                    "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": tok},
                    "mock": False, "elapsed_ms": elapsed, "tool_calls": tool_calls}
        finally:
            if not settled:
                self._release_reservation(rid)

    def _validate_endpoint(self, base_url):
        try:
            u = urlsplit(base_url)
            host, port = u.hostname, u.port
        except Exception:
            raise GatewayError("BAD_BASE_URL", "AI 服务地址配置不正确", 400)
        if not u or u.scheme != "https" or not host:
            raise GatewayError("BAD_BASE_URL", "AI 服务地址必须使用 https 完整地址", 400)
        if u.username or u.password:
            raise GatewayError("BAD_BASE_URL", "AI 服务地址不允许携带账号密码", 400)
        try:
            check_host(host, port or 443, self.allow_private)
        except ApiError as e:
            raise GatewayError("PRIVATE_ADDRESS" if e.code == "private_address" else "BAD_BASE_URL", str(e), 403)

    def _send(self, endpoint, headers, body, timeout=None):
        if self.transport is not None:
            return self.transport(endpoint, headers, body)
        try:
            with pinned_http_client(self.allow_private, timeout=(timeout or self.timeout), follow_redirects=False) as client:
                with client.stream("POST", endpoint, headers=headers, json=body) as r:
                    status = r.status_code
                    raw = bytearray()
                    for chunk in r.iter_bytes():
                        if len(raw) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise GatewayError("AI_RESPONSE_TOO_LARGE", "AI 响应超过大小上限，已停止读取", 502)
                        raw.extend(chunk)
        except GatewayError:
            raise
        except httpx.TimeoutException:
            raise GatewayError("AI_TIMEOUT", "AI 服务响应超时，请稍后重试", 504)
        except httpx.HTTPError as e:
            raise GatewayError("AI_REQUEST_FAILED", f"AI 请求失败：{e.__class__.__name__}", 502)
        if status in (401, 403):
            raise GatewayError("AI_AUTH_FAILED", f"AI 服务拒绝认证（HTTP {status}），请检查 API Key", 502)
        if status >= 400:
            detail = ""
            try:
                detail = (json.loads(bytes(raw)).get("error") or {}).get("message") or ""
            except Exception:
                detail = bytes(raw).decode("utf-8", "replace")[:120]
            raise GatewayError("AI_HTTP_ERROR", f"AI 服务返回错误（HTTP {status}）" + (f"：{str(detail)[:160]}" if detail else ""), 502)
        try:
            return json.loads(bytes(raw))
        except Exception:
            raise GatewayError("AI_BAD_RESPONSE", "AI 服务返回了无法解析的响应", 502)

    def _record(self, day, kind, run_id, provider, model, pt, ct, tok, estimated, status, reservation_id=None):
        sql = "INSERT INTO ai_usage(day,ts,kind,run_id,provider,model,prompt_tokens,completion_tokens,total_tokens,estimated,status,chars) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"
        args = (day, utcnow(), kind, run_id or "", provider, model, pt, ct, tok, 1 if estimated else 0, status, pt + ct)
        if reservation_id:
            # 用量入账和删除预留同一事务：并发者要么看到完整用量，要么仍看到预留，不会出现空窗。
            with self.store.transaction() as con:
                con.execute("DELETE FROM ai_budget_pending WHERE id=?", (reservation_id,))
                con.execute(sql, args)
        else:
            self.store.run(sql, args)
