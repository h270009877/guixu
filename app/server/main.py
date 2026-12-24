# -*- coding: utf-8 -*-
"""归墟 v0.1.0 本地服务：仅绑定 127.0.0.1，标准库实现，无任何外部网络调用。
用法：python 归墟/app/server/main.py [--port 8765] [--data <data目录>] [--no-seed]
"""
import os, sys, json, argparse, threading, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import Core, ApiError, now_iso  # noqa: E402

APP_NAME = "归墟"
APP_VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.normpath(os.path.join(HERE, "..", "web"))
REPO_DIR = os.path.normpath(os.path.join(HERE, "..", ".."))
DATA_DIR = os.path.join(REPO_DIR, "data")
MAX_BODY = 8 * 1024 * 1024
ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1")
LOCK = threading.RLock()
CORE = None

SEED = [
    ("电商视觉知识库", "设计规范、项目资料与客户经验的日常工作库", "standard", [
        ("精修验收 SOP：白底图与材质光学", "设计规范", "精修验收", ["精修", "SOP", "验收"],
         "## 一、适用范围\n本 SOP 用于电商白底图精修后的验收判定，覆盖金属、玻璃、塑料三类材质。\n\n## 二、检查项\n1. 主光方向与投影方向一致，投影不得朝多个方向散开。\n2. 材质高光连续，不允许出现断点或涂抹带。\n3. 白底 RGB 不低于 250，主体边缘不允许灰边。\n\n## 三、一票否决\n出现结构变形、虚假反射或与实物不符的颜色，直接退回返工。\n"),
        ("精修材质光学评判规范", "设计规范", "材质光学", ["精修", "材质", "光学"],
         "## 一、镜面与漫反射\n金属以镜面反射为主，塑料以漫反射为主，评判前先分清材质再谈高光。\n\n## 二、能量守恒\n补光不能让暗部亮过受光面，阴影区不得出现比高光更亮的白点。\n\n## 三、常见错误\n玻璃件缺少环境反射、金属件高光死白、塑料件高光拖尾，均判不合格。\n"),
        ("Temu 家电类目合规要点", "项目资料", "出海合规", ["Temu", "合规", "家电"],
         "## 一、必填资质\n家电类目需提供 CE / FCC 对应证明与能效标签，缺失会被下架。\n\n## 二、图文要求\n主图不得出现夸大功效的文字，说明书须含额定电压与功率。\n\n## 三、风险提示\n带加热功能的小家电需额外温控保护说明。\n"),
    ]),
    ("客户合同库", "客户合同、报价与往来（敏感库：禁止一切出网）", "sensitive", [
        ("某客户年度框架合同要点", "客户与报价", "客户A", ["合同", "保密"],
         "## 一、合作范围\n年度设计服务框架，含 12 次精修与 4 次拍摄。\n\n## 二、保密条款\n报价与交付清单不得外发，不接入任何外部引擎。\n"),
    ]),
]


def seed_if_empty(core):
    if core._registry().get("libraries"):
        core.reindex()
        return
    for name, desc, mode, items in SEED:
        entry = core.create_library(name, desc, mode)
        for title, cat, topic, tags, body in items:
            core.create_item(entry["library_id"], title, body, cat, topic, tags)
    core.reindex()
    core.log("vault_open", "首次启动：已初始化示例知识库", {"libraries": len(SEED)})


class Handler(BaseHTTPRequestHandler):
    server_version = "Guixu/0.1"

    def log_message(self, fmt, *args):
        if os.environ.get("GX_ACCESS_LOG"):
            sys.stderr.write("[gx] " + fmt % args + "\n")

    # ---------- helpers ----------
    def _json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _err(self, status, code, message):
        self._json({"error": {"code": code, "message": message}}, status)

    def _body(self):
        raw_len = self.headers.get("Content-Length")
        if raw_len in (None, ""):
            return {}
        try:
            n = int(raw_len)
        except (TypeError, ValueError):
            raise ApiError("bad_length", "Content-Length 非法", 400)
        if n < 0:
            raise ApiError("bad_length", "Content-Length 非法", 400)
        if n == 0:
            return {}
        if n > MAX_BODY:
            self.close_connection = True
            raise ApiError("payload_too_large", "请求体过大", 413)
        raw = self.rfile.read(n)
        if len(raw) < n:
            raise ApiError("bad_request", "请求体不完整", 400)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ApiError("bad_json", "请求体不是合法 JSON", 400)
        if not isinstance(obj, dict):
            raise ApiError("bad_json", "请求体必须是 JSON 对象", 400)
        return obj

    def _host_name(self):
        host = (self.headers.get("Host") or "").strip()
        if not host:
            return None
        if host.startswith("["):
            return host[1:].split("]")[0]
        return host.rsplit(":", 1)[0] if ":" in host else host

    def _host_ok(self):
        """只接受本机 Host，防御 DNS Rebinding（攻击者域名解析到 127.0.0.1 后绕过 Origin 同源判断）。"""
        name = self._host_name()
        return name is None or name in ALLOWED_HOSTS

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        try:
            u = urllib.parse.urlsplit(origin)
            port = u.port
        except ValueError:
            return False
        if u.scheme != "http" or u.hostname not in ALLOWED_HOSTS:
            return False
        return port == self.server.server_port

    def _static(self, rel):
        rel = rel.lstrip("/")
        base = os.path.realpath(WEB_DIR)
        full = os.path.realpath(os.path.join(base, rel))
        if full != base and not full.startswith(base + os.sep):
            self._err(403, "forbidden", "禁止访问")
            return
        if not os.path.isfile(full):
            self._err(404, "not_found", "文件不存在")
            return
        ctype = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
                 ".json": "application/json"}.get(os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def _route(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        path, qs = parsed.path, urllib.parse.parse_qs(parsed.query)
        q = lambda k, d=None: (qs.get(k) or [d])[0]
        try:
            if not self._host_ok():
                raise ApiError("bad_host", "拒绝未知 Host 的请求", 403)
            if method == "GET" and not path.startswith("/api/"):
                return self._static("index.html" if path in ("/", "/index.html") else path.lstrip("/"))
            if not path.startswith("/api/v1/"):
                return self._err(404, "not_found", "接口不存在")
            if method != "GET" and not self._origin_ok():
                return self._err(403, "bad_origin", "拒绝来自其它站点的写入请求")
            # 关键：只在锁内做数据读写；网络写出放到锁外，慢客户端不会阻塞其他请求
            with LOCK:
                status, payload = self._api(method, path[len("/api/v1/"):], q, qs)
            return self._json(payload, status)
        except ApiError as e:
            self._err(e.status, e.code, e.message)
        except Exception:
            traceback.print_exc()
            self._err(500, "internal_error", "服务内部错误")

    @staticmethod
    def _limit(q, default=200, lo=1, hi=1000):
        raw = q("limit", str(default))
        try:
            val = int(raw if raw is not None else default)
        except (TypeError, ValueError):
            raise ApiError("bad_request", "limit 必须为整数", 400)
        if val < lo:
            raise ApiError("bad_request", "limit 必须大于 0", 400)
        return min(val, hi)

    def _api(self, method, p, q, qs):
        seg = [urllib.parse.unquote(s) for s in p.split("/") if s]
        c = CORE
        # health
        if method == "GET" and seg == ["health"]:
            return 200, {"ok": True, "name": APP_NAME, "version": APP_VERSION, "stats": c.stats(), "at": now_iso()}
        # libraries
        if seg == ["libraries"] and method == "GET":
            return 200, {"libraries": c.libraries(), "current_library_id": c.current_library()}
        if seg == ["libraries"] and method == "POST":
            b = self._body()
            e = c.create_library(b.get("name", ""), b.get("description", ""), b.get("mode", "standard"))
            return 201, {"ok": True, "library": e, "libraries": c.libraries()}
        if seg == ["libraries", "current"] and method == "POST":
            b = self._body()
            return 200, {"ok": True, "libraries": c.switch_library(b.get("library_id", ""))}
        if len(seg) == 3 and seg[0] == "libraries" and seg[2] == "egress" and method == "POST":
            b = self._body()
            libs = c.set_egress(seg[1], b.get("mode", ""), b.get("reason", ""), b.get("confirm_name"))
            return 200, {"ok": True, "libraries": libs}
        # items
        if seg == ["items"] and method == "GET":
            return 200, {"items": c.list_items(q("library_id")), "current_library_id": c.current_library()}
        if seg == ["items"] and method == "POST":
            b = self._body()
            lib_id = b.get("library_id") or c.current_library()
            it = c.create_item(lib_id, b.get("title", ""), b.get("body", ""), b.get("category", ""), b.get("topic", ""), b.get("tags"))
            return 201, {"ok": True, "item": it}
        if len(seg) == 2 and seg[0] == "items" and method == "GET":
            return 200, {"item": c.get_item(seg[1])}
        if len(seg) == 2 and seg[0] == "items" and method == "PATCH":
            b = self._body()
            it = c.update_item(seg[1], b, b.get("expected_version"))
            return 200, {"ok": True, "item": it}
        if len(seg) == 3 and seg[0] == "items" and seg[2] == "whitelist":
            if method == "POST":
                b = self._body()
                return 200, {"ok": True, "item": c.mark_whitelist(seg[1], b.get("scopes"), b.get("reason", ""))}
            if method == "DELETE":
                return 200, {"ok": True, "item": c.clear_whitelist(seg[1])}
        # search
        if seg == ["search"] and method == "GET":
            qq = q("q", "") or ""
            rows = c.search(qq, q("library_id"))
            return 200, {"q": qq, "hits": len(rows), "results": rows}
        # egress check
        if seg == ["egress", "check"] and method == "POST":
            b = self._body()
            res = c.check_egress(b.get("library_id"), b.get("item_ids"), b.get("purpose", "ai_analysis"))
            return 200, res
        # logs
        if seg == ["logs"] and method == "GET":
            return 200, {"logs": c.logs(self._limit(q))}
        if seg == ["logs", "verify"] and method == "GET":
            chain = c.verify_chain(c.log_path)
            bad_items = []
            for dp, dns, fns in os.walk(os.path.join(c.root, "知识库")):
                if "操作日志.jsonl" in fns:
                    r = c.verify_chain(os.path.join(dp, "操作日志.jsonl"))
                    if not r.get("ok"):
                        bad_items.append({"path": os.path.relpath(dp, c.root).replace("\\", "/"), **r})
            return 200, {"software_log": chain, "item_logs_bad": bad_items}
        raise ApiError("not_found", "接口不存在", 404)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PATCH(self):
        self._route("PATCH")

    def do_DELETE(self):
        self._route("DELETE")


def main():
    global CORE
    ap = argparse.ArgumentParser(description="归墟本地服务")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default=DATA_DIR)
    ap.add_argument("--no-seed", action="store_true")
    ap.add_argument("--reindex", action="store_true")
    args = ap.parse_args()
    if not (1 <= args.port <= 65535):
        ap.error("--port 必须在 1–65535 之间")
    CORE = Core(args.data)
    if args.no_seed:
        CORE.reindex()
    else:
        seed_if_empty(CORE)
    if args.reindex:
        CORE.reindex()
    CORE.log("app_start", f"归墟 v{APP_VERSION} 启动", {"port": args.port, "bind": "127.0.0.1"})
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        CORE.close()
        print(f"启动失败：无法监听 127.0.0.1:{args.port}（{e}）", file=sys.stderr)
        return 1
    srv.daemon_threads = True
    print(f"归墟 v{APP_VERSION} 已启动：http://127.0.0.1:{args.port}/  （数据目录：{CORE.root}）")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        srv.server_close()
        CORE.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
