# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟前端发布产物分发：为现代浏览器提供指纹化、预压缩的静态资源。

app/web 下的可读源码不变；构建产物位于 app/web/dist（见 app/tools/build_frontend.py）。
仅在 dist/assets.json 存在且有效时启用。没有 Sec-Fetch-Dest 的普通 HTTP 客户端
（脚本、旧浏览器、现有契约测试）继续拿原始资源与 no-store，兼容行为不被改变。
"""
import json
import os

from starlette.responses import Response

_MIME = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
_ASSET_DESTS = {"script", "style", "worker", "sharedworker", "serviceworker"}
_IMMUTABLE = "public, max-age=31536000, immutable"
_REVALIDATE = "public, max-age=0, must-revalidate"


def _pick_encoding(header):
    weights = {}
    for part in (header or "").lower().split(","):
        bits = part.strip().split(";")
        name = bits[0].strip()
        if not name:
            continue
        q = 1.0
        for bit in bits[1:]:
            bit = bit.strip()
            if bit.startswith("q="):
                try:
                    q = max(0.0, min(1.0, float(bit[2:])))
                except ValueError:
                    q = 0.0
        weights[name] = q
    star = weights.get("*", 0.0)
    q_br, q_gz = weights.get("br", star), weights.get("gzip", star)
    if q_br > 0 and q_br >= q_gz:
        return "br"
    if q_gz > 0:
        return "gzip"
    return "identity"


def _etag_matches(header, etag):
    for tag in (header or "").split(","):
        tag = tag.strip()
        if tag == "*" or tag.removeprefix("W/") == etag:
            return True
    return False


class StaticDelivery:
    def __init__(self, web_dir):
        self.base = os.path.realpath(web_dir)
        self.dist = os.path.join(self.base, "dist")
        self.assets, self.by_url, self.html = {}, {}, None
        try:
            with open(os.path.join(self.dist, "assets.json"), "r", encoding="utf-8") as f:
                manifest = json.load(f)
            if not isinstance(manifest, dict) or manifest.get("schema") != 1:
                return
        except (OSError, ValueError):
            return
        for rel, entry in (manifest.get("assets") or {}).items():
            path = self._entry_path(entry)
            if path:
                self.assets[rel] = (entry, path)
                self.by_url[entry["url"].lstrip("/")] = (entry, path)
        html = manifest.get("html")
        path = self._entry_path(html)
        if path:
            self.html = (html, path)

    def _entry_path(self, entry):
        if not isinstance(entry, dict):
            return None
        out = entry.get("output") or ""
        if not isinstance(out, str) or out.startswith(("/", "\\")) or ".." in out.replace("\\", "/").split("/"):
            return None
        path = os.path.realpath(os.path.join(self.dist, out))
        if not path.startswith(self.dist + os.sep) or not os.path.isfile(path):
            return None
        if not entry.get("sha256") or not entry.get("url", "").startswith("/dist/"):
            return None
        return path

    def _serve(self, entry, path, request, cache):
        encoding = _pick_encoding(request.headers.get("accept-encoding", ""))
        suffix = {"br": ".br", "gzip": ".gz"}.get(encoding, "")
        if suffix and not os.path.isfile(path + suffix):
            encoding, suffix = "identity", ""
        source = path + suffix
        etag = '"%s-%s"' % (entry["sha256"][:20], encoding)
        vary = "Accept-Encoding" if cache == _IMMUTABLE else "Accept-Encoding, Sec-Fetch-Dest"
        headers = {
            "Cache-Control": cache, "Vary": vary, "ETag": etag,
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                                       "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'",
        }
        if _etag_matches(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)
        try:
            with open(source, "rb") as f:
                data = f.read()
        except OSError:
            return None
        if encoding != "identity":
            headers["Content-Encoding"] = encoding
        ctype = _MIME.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
        return Response(content=data, media_type=ctype, headers=headers)

    def index_response(self, request):
        if not self.html or request.headers.get("sec-fetch-dest", "").lower() != "document":
            return None
        return self._serve(self.html[0], self.html[1], request, "no-store")

    def asset_response(self, rel, request):
        rel = rel.lstrip("/")
        direct = self.by_url.get(rel)
        if direct:
            return self._serve(direct[0], direct[1], request, _IMMUTABLE)
        item = self.assets.get(rel)
        if not item or request.headers.get("sec-fetch-dest", "").lower() not in _ASSET_DESTS:
            return None
        return self._serve(item[0], item[1], request, _REVALIDATE)
