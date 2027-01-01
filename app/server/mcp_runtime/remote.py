# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""P4：归墟 Streamable HTTP 远程 MCP、OAuth2.1 授权码 + PKCE 与多租户令牌。

默认只应部署在回环地址；公网必须由反向代理终止 TLS 并设置 GUIXU_MCP_REMOTE_URL。
每个 OAuth 授权绑定一个本机 MCP profile；访问令牌只缩小权限，不放大 profile 当前权限。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import re
import secrets
import sys
import traceback
from contextlib import asynccontextmanager
from urllib.parse import urlencode, urlparse

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError

from .gateway import MCP_SCOPES, MCPError
from .store import json_load, new_secret, now_iso, now_ts, token_hash


def _base_url():
    return os.environ.get("GUIXU_MCP_REMOTE_URL", "http://127.0.0.1:8765").rstrip("/")


def _jwt_key(gw):
    with gw.lock:
        key = gw.store.get_meta("oauth_jwt_secret")
        if not key:
            key = new_secret("")
            gw.store.set_meta("oauth_jwt_secret", key)
        return key.encode("utf-8")


def _fresh_profile(gw, pid, issued_scopes=None):
    row = gw.store.one("SELECT * FROM profiles WHERE id=?", (pid,))
    if not row or not row["enabled"] or (row.get("expires_at") and int(row["expires_at"]) <= now_ts()):
        return None
    out = dict(row)
    out["scopes"] = json_load(row["scopes_json"], []) or []
    out["library_ids"] = json_load(row["library_ids_json"], []) or []
    if issued_scopes is not None:
        out["scopes"] = [s for s in out["scopes"] if s in issued_scopes]
    return out


class RemoteVerifier:
    def __init__(self, gw, base_url):
        self.gw, self.base_url = gw, base_url.rstrip("/")
        self.resource = self.base_url + "/mcp"

    async def verify_token(self, token):
        try:
            claims = jwt.decode(token, _jwt_key(self.gw), algorithms=["HS256"], audience=self.resource,
                                issuer=self.base_url, options={"require": ["exp", "iat", "aud", "iss", "sub"]})
            if claims.get("token_use") != "access":
                return None
            profile = _fresh_profile(self.gw, claims["sub"], claims.get("scopes", []))
            if not profile:
                return None
            return AccessToken(token=token, client_id=claims.get("client_id", "oauth"), scopes=profile["scopes"],
                               expires_at=int(claims["exp"]), resource=self.resource, subject=claims["sub"], claims=claims)
        except Exception:
            return None


class GatewayAdapter:
    """把 SDk 的已认证请求接到同一 Gateway；工具 schema 复用 stdio 版本。"""
    def __init__(self, gw):
        self.gw = gw

    def call(self, tool, args=None):
        tok = get_access_token()
        if tok is None:
            raise ToolError("[unauthorized] 缺少有效的 OAuth2.1 access token")
        profile = _fresh_profile(self.gw, tok.subject, tok.scopes)
        if not profile:
            raise ToolError("[unauthorized] 授权主体已撤销或过期")
        rid = "req_" + secrets.token_hex(8)
        try:
            self.gw.rate_limit(profile)
            fn = getattr(self.gw, tool)
            result = fn(profile, rid) if tool == "get_workspace_context" else fn(profile, args or {}, rid)
            self.gw.record_audit(rid, profile["id"], "remote:" + tool, "{}", "ok", 200, 0)
            return result
        except MCPError as e:
            self.gw.record_audit(rid, profile["id"], "remote:" + tool, "{}", e.code, e.status, 0)
            raise ToolError(f"[{e.code}] {e.message}")
        except Exception as e:
            self.gw.record_audit(rid, profile["id"], "remote:" + tool, "{}", "internal_error", 500, 0)
            print(f"[mcp-remote] {tool} internal error: {type(e).__name__}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            raise ToolError("[internal_error] 工具执行失败，请稍后重试")


def _oauth_error(error, desc=None, status=400):
    out = {"error": error}
    if desc:
        out["description"] = desc
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def build_oauth_router(gw, base_url):
    api = APIRouter()
    def admin_ok(request, form_token=None):
        return gw.store.verify_admin(form_token or request.headers.get("x-mcp-admin", ""))

    @api.post("/oauth/clients")
    async def register_client(request: Request):
        if not admin_ok(request):
            return JSONResponse({"error": "admin_required"}, 401)
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid_request"}, 400)
        name = body.get("client_name", "") if isinstance(body, dict) else ""
        uris = body.get("redirect_uris", []) if isinstance(body, dict) else []
        if not isinstance(name, str) or not 1 <= len(name) <= 80 or not isinstance(uris, list) or not uris or len(uris) > 10:
            return JSONResponse({"error": "invalid_client_metadata"}, 400)
        for u in uris:
            try:
                p = urlparse(u)
                if not p.scheme or not p.netloc or p.fragment or p.username or p.password:
                    raise ValueError
                if p.scheme not in ("https", "http"):
                    raise ValueError
                if p.scheme == "http" and p.hostname not in ("127.0.0.1", "localhost", "::1"):
                    raise ValueError
                if "*" in u:
                    raise ValueError
            except Exception:
                return JSONResponse({"error": "invalid_redirect_uri"}, 400)
        cid = "gxc_" + secrets.token_hex(10)
        gw.store.run("INSERT INTO oauth_clients(client_id,client_name,redirect_uris_json,created_at) VALUES(?,?,?,?)",
                     (cid, name, __import__("mcp_runtime.store", fromlist=["json_dump"]).json_dump(uris), now_iso()))
        return JSONResponse({"client_id": cid, "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none",
                             "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}, 201)

    @api.get("/oauth/clients")
    def list_clients(request: Request):
        if not admin_ok(request):
            return JSONResponse({"error": "admin_required"}, 401)
        rows = gw.store.query("SELECT client_id,client_name,redirect_uris_json,created_at FROM oauth_clients ORDER BY created_at")
        for r in rows:
            r["redirect_uris"] = json_load(r.pop("redirect_uris_json"), [])
        return {"clients": rows}

    @api.get("/oauth/authorize")
    async def authorize_get(request: Request):
        params = dict(request.query_params)
        adm = admin_ok(request)
        if not adm:
            return _consent_page(gw, params)
        return _authorize(gw, base_url, params, True)

    @api.post("/oauth/authorize")
    async def authorize_post(request: Request):
        ct = request.headers.get("content-type", "")
        if "application/json" in ct:
            params = await request.json()
            adm = admin_ok(request)
        else:
            form = await request.form()
            params = dict(form)
            adm = admin_ok(request, str(params.get("admin_token", "")))
            params.pop("admin_token", None)
        if not adm:
            return _consent_page(gw, params, "管理员令牌无效或授权主体不存在。")
        return _authorize(gw, base_url, params, True)

    @api.post("/oauth/token")
    async def token_endpoint(request: Request):
        form = dict(await request.form())
        grant = form.get("grant_type")
        cid = form.get("client_id", "")
        row = gw.store.one("SELECT * FROM oauth_clients WHERE client_id=?", (cid,))
        if not row:
            return _oauth_error("invalid_client", status=401)
        if grant == "authorization_code":
            raw = form.get("code", "")
            verifier = form.get("code_verifier", "")
            redirect = form.get("redirect_uri", "")
            if not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier or ""):
                return _oauth_error("invalid_grant", "PKCE code_verifier 无效")
            with gw.lock:
                c = gw.store.one("SELECT * FROM oauth_codes WHERE code_hash=?", (token_hash(raw),))
                if not c or c["used"] or c["expires_at"] < now_ts() or c["client_id"] != cid or c["redirect_uri"] != redirect:
                    return _oauth_error("invalid_grant")
                expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
                if not hmac.compare_digest(expected, c["code_challenge"]):
                    return _oauth_error("invalid_grant", "PKCE 校验失败")
                changed = gw.store.run("UPDATE oauth_codes SET used=1 WHERE code_hash=? AND used=0", (token_hash(raw),))
                if changed != 1:
                    return _oauth_error("invalid_grant")
                return _issue(gw, base_url, c["profile_id"], cid, c["scope"].split())
        if grant == "refresh_token":
            raw = form.get("refresh_token", "")
            with gw.lock:
                r = gw.store.one("SELECT * FROM oauth_refresh WHERE token_hash=?", (token_hash(raw),))
                if not r or r["revoked"] or r["expires_at"] < now_ts() or r["client_id"] != cid:
                    return _oauth_error("invalid_grant")
                if gw.store.run("UPDATE oauth_refresh SET revoked=1 WHERE token_hash=? AND revoked=0", (token_hash(raw),)) != 1:
                    return _oauth_error("invalid_grant")
                return _issue(gw, base_url, r["profile_id"], cid, r["scope"].split())
        return _oauth_error("unsupported_grant_type")

    return api


def _authorize(gw, base_url, params, is_admin):
    cid, redirect, challenge = params.get("client_id", ""), params.get("redirect_uri", ""), params.get("code_challenge", "")
    if params.get("response_type") != "code":
        return _oauth_error("unsupported_response_type")
    if params.get("code_challenge_method") != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge or ""):
        return _oauth_error("invalid_request", "必须使用 PKCE S256")
    client = gw.store.one("SELECT * FROM oauth_clients WHERE client_id=?", (cid,))
    if not client or redirect not in (json_load(client["redirect_uris_json"], []) or []):
        return _oauth_error("invalid_client")
    pid = params.get("profile_id", "")
    profile = _fresh_profile(gw, pid)
    if not profile:
        return _oauth_error("access_denied", "授权主体不存在或已停用")
    requested = [x for x in (params.get("scope") or "").split() if x]
    issued = [x for x in requested if x in profile["scopes"]] if requested else list(profile["scopes"])
    if not issued:
        return _oauth_error("invalid_scope", "请求的 scope 无可用权限")
    resource = params.get("resource")
    if resource and resource.rstrip("/") != base_url.rstrip("/") + "/mcp":
        return _oauth_error("invalid_target")
    raw = new_secret("gxc_")
    gw.store.run("INSERT INTO oauth_codes(code_hash,client_id,profile_id,redirect_uri,scope,code_challenge,expires_at,used) VALUES(?,?,?,?,?,?,?,0)",
                 (token_hash(raw), cid, pid, redirect, " ".join(issued), challenge, now_ts() + 300))
    q = {"code": raw}
    if params.get("state") is not None:
        q["state"] = params["state"]
    sep = "&" if "?" in redirect else "?"
    return RedirectResponse(redirect + sep + urlencode(q), status_code=302, headers={"Cache-Control": "no-store"})


def _consent_page(gw, params, error=""):
    esc = lambda s: html.escape(str(s or ""))
    profiles = gw.store.query("SELECT id,name,scopes_json FROM profiles WHERE enabled=1 ORDER BY created_at")
    opts = "".join(f"<option value='{esc(p['id'])}'>{esc(p['name'])} ({esc(p['id'])})</option>" for p in profiles)
    body = f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>归墟远程 MCP 授权</title>
<style>body{{font-family:system-ui;max-width:680px;margin:40px auto;color:#153c32}}code{{background:#eef3ef;padding:2px 5px}}</style>
<h2>授权远程 AI 访问归墟知识库</h2><p>仅在你信任的本机客户端上继续。批准后，该客户端会以你选择的 MCP 配置权限访问。</p>
<p>客户端：<code>{esc(params.get('client_id'))}</code>；请求权限：<code>{esc(params.get('scope') or '(配置默认)')}</code></p>
<p style='color:#a33'>{esc(error)}</p><form method='post'>
<input type='hidden' name='response_type' value='code'><input type='hidden' name='client_id' value='{esc(params.get('client_id'))}'>
<input type='hidden' name='redirect_uri' value='{esc(params.get('redirect_uri'))}'><input type='hidden' name='scope' value='{esc(params.get('scope'))}'>
<input type='hidden' name='state' value='{esc(params.get('state'))}'><input type='hidden' name='code_challenge' value='{esc(params.get('code_challenge'))}'>
<input type='hidden' name='code_challenge_method' value='S256'><input type='hidden' name='resource' value='{esc(params.get('resource'))}'>
<p>授权给 MCP 配置：<select name='profile_id'>{opts}</select></p><p>本机管理员令牌：<input type='password' name='admin_token' size='55' autocomplete='off' required></p>
<button type='submit'>我已知晓并批准此次授权</button></form></html>"""
    return HTMLResponse(body, status_code=403 if error else 200, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})


def _issue(gw, base_url, pid, cid, scopes):
    profile = _fresh_profile(gw, pid, scopes)
    if not profile:
        return _oauth_error("invalid_grant", "授权主体已撤销")
    now = now_ts()
    access = jwt.encode({"iss": base_url.rstrip("/"), "sub": pid, "aud": base_url.rstrip("/") + "/mcp", "client_id": cid,
                         "scope": " ".join(profile["scopes"]), "scopes": profile["scopes"], "iat": now, "exp": now + 900,
                         "jti": secrets.token_hex(12), "token_use": "access"}, _jwt_key(gw), algorithm="HS256")
    refresh = new_secret("gxr_")
    gw.store.run("INSERT INTO oauth_refresh(token_hash,client_id,profile_id,scope,expires_at,revoked,created_at) VALUES(?,?,?,?,?,0,?)",
                 (token_hash(refresh), cid, pid, " ".join(profile["scopes"]), now + 30 * 86400, now))
    return JSONResponse({"access_token": access, "token_type": "Bearer", "expires_in": 900, "refresh_token": refresh,
                         "scope": " ".join(profile["scopes"])}, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def install_remote(app, gw):
    if os.environ.get("GUIXU_MCP_REMOTE_ENABLED", "1") not in ("1", "true", "yes"):
        return None
    base = _base_url()
    verifier = RemoteVerifier(gw, base)
    auth = AuthSettings(issuer_url=base, resource_server_url=base + "/mcp", required_scopes=[],
                        scopes_supported=list(MCP_SCOPES), validate_token_resource=False)
    from .bridge import build_server
    mcp = build_server(GatewayAdapter(gw), token_verifier=verifier, auth=auth)
    inner = mcp.streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True,
                                    transport_security=None, host="127.0.0.1", max_request_body_size=2_000_000, max_sessions=1000)
    # 将 SDK 的受保护资源/路由都挂在 /mcp；生命周期纳入主应用。
    orig = app.router.lifespan_context

    @asynccontextmanager
    async def combined(app_):
        async with orig(app_) as state:
            async with inner.router.lifespan_context(inner):
                yield state
    app.router.lifespan_context = combined
    app.include_router(build_oauth_router(gw, base))
    # Starlette Mount("/mcp") 只匹配带尾斜杠的子路径；为规范资源 URL `/mcp`
    # 保留同源 307/308，由 MCP 官方客户端在应用内跟随（不会把令牌带到别源）。
    @app.api_route("/mcp", methods=["GET", "HEAD", "POST", "DELETE", "OPTIONS"], include_in_schema=False)
    async def mcp_trailing_slash(request: Request):
        target = base + "/mcp/"
        if request.url.query:
            target += "?" + request.url.query
        return RedirectResponse(target, status_code=308 if request.method in ("GET", "HEAD") else 307)

    app.mount("/mcp", inner)
    app.state.mcp_remote = {"base_url": base, "resource": base + "/mcp"}

    @app.get("/.well-known/oauth-authorization-server")
    def auth_metadata():
        return {"issuer": base, "authorization_endpoint": base + "/oauth/authorize", "token_endpoint": base + "/oauth/token",
                "client_registration_endpoint": base + "/oauth/clients", "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"], "token_endpoint_auth_methods_supported": ["none"],
                "code_challenge_methods_supported": ["S256"], "scopes_supported": list(MCP_SCOPES),
                "authorization_response_iss_parameter_supported": False}

    @app.get("/.well-known/oauth-protected-resource/mcp")
    def resource_metadata():
        return {"resource": base + "/mcp", "authorization_servers": [base], "scopes_supported": list(MCP_SCOPES),
                "bearer_methods_supported": ["header"]}
    return inner
