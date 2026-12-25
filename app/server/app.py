# -*- coding: utf-8 -*-
"""归墟 v0.2 FastAPI 应用工厂：本机 Host / 跨站 Origin 防护 → API 路由 → 静态资源 → 统一错误格式。

接口路径、响应结构与错误格式与 v0.1.0 保持一致（原 ThreadingHTTPServer 路由已拆分到 routers/）。
"""
import os
import traceback
import urllib.parse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import config as C
from core import ApiError, Core
from routers import ai, backup, capture, compliance, egress, health, items, kbpack, libraries, logs, plugin, presentation, search, sniffer
from routers import settings as settings_router

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'")


def _json_err(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _host_name(request):
    """取 Host 头里的主机名与端口（支持 [::1]:8765 形式）。"""
    host = (request.headers.get("host") or "").strip()
    if not host:
        return None, None
    if host.startswith("["):
        end = host.find("]")
        name = host[1:end] if end > 0 else host
        rest = host[end + 1:] if end > 0 else ""
        port = int(rest[1:]) if rest.startswith(":") and rest[1:].isdigit() else None
        return name, port
    if ":" in host:
        name, _, p = host.rpartition(":")
        return name, (int(p) if p.isdigit() else None)
    return host, None


def _host_ok(request):
    """只接受本机 Host，防御 DNS Rebinding。"""
    name, _ = _host_name(request)
    return name is None or name in C.ALLOWED_HOSTS


def _origin_ok(request):
    """写请求（非 GET/HEAD/OPTIONS）若带 Origin，必须是同源本机页面。"""
    origin = request.headers.get("origin")
    if not origin:
        return True
    try:
        u = urllib.parse.urlsplit(origin)
        op = u.port
    except ValueError:
        return False
    if u.scheme != "http" or u.hostname not in C.ALLOWED_HOSTS:
        return False
    _, hp = _host_name(request)
    return (op if op is not None else 80) == (hp if hp is not None else 80)


def _is_extension_origin(request):
    """浏览器扩展页面的 Origin（chrome-extension:// / moz-extension://）。"""
    origin = request.headers.get("origin") or ""
    if not origin:
        return False
    try:
        u = urllib.parse.urlsplit(origin)
    except ValueError:
        return False
    return u.scheme in ("chrome-extension", "moz-extension")


# 允许扩展 Origin 直接写入的插件接口（全部由接口内的设备令牌鉴权；配对接口由一次性配对码保护）
_PLUGIN_EXT_PATHS = {
    "/api/v1/plugin/pair", "/api/v1/plugin/status", "/api/v1/plugin/precheck",
    "/api/v1/plugin/capture", "/api/v1/plugin/capture-document",
    "/api/v1/plugin/rules",
}


def create_app(core: Core, cfg: C.RuntimeConfig | None = None) -> FastAPI:
    app = FastAPI(title="归墟本地服务", version=C.APP_VERSION,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core = core
    app.state.cfg = cfg or C.RuntimeConfig()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if not _host_ok(request):
            return _json_err(403, "bad_host", "拒绝未知 Host 的请求")
        if request.method not in ("GET", "HEAD", "OPTIONS") and not _origin_ok(request):
            path = request.url.path
            ext_ok = _is_extension_origin(request) and (path in _PLUGIN_EXT_PATHS or path.startswith("/api/v1/plugin/rules/"))
            if not ext_ok:
                return _json_err(403, "bad_origin", "拒绝来自其它站点的写入请求")
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return _json_err(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        errs = exc.errors()
        if any(str(e.get("type")) == "json_invalid" for e in errs):
            return _json_err(400, "bad_json", "请求体不是合法 JSON")
        return _json_err(400, "bad_request", "请求参数格式不正确")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            code = "not_found"
            msg = "接口不存在" if request.url.path.startswith("/api/") else "文件不存在"
            return _json_err(404, code, msg)
        if exc.status_code == 405:
            return _json_err(405, "method_not_allowed", "请求方法不被允许")
        return _json_err(exc.status_code, "http_error", str(exc.detail or ""))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        traceback.print_exc()
        return _json_err(500, "internal_error", "服务内部错误")

    for r in (health.router, libraries.router, items.router, search.router, egress.router,
              logs.router, settings_router.router, capture.router, compliance.router, ai.router,
              presentation.router, backup.router, kbpack.router, sniffer.router, plugin.router):
        app.include_router(r)

    def _static_file(rel):
        base = os.path.realpath(app.state.cfg.web_dir)
        full = os.path.realpath(os.path.join(base, rel))
        if full != base and not full.startswith(base + os.sep):
            return _json_err(403, "forbidden", "禁止访问")
        if not os.path.isfile(full):
            return _json_err(404, "not_found", "文件不存在")
        ctype = MIME.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": CSP}
        return FileResponse(full, media_type=ctype, headers=headers)

    @app.get("/", include_in_schema=False)
    def index():
        return _static_file("index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    def static_or_api_404(full_path: str):
        if full_path.startswith("api/"):
            return _json_err(404, "not_found", "接口不存在")
        return _static_file(full_path.lstrip("/"))

    return app
