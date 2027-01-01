# -*- coding: utf-8 -*-
"""归墟 v0.43 · 网页采集防卡死回归测试。

背景：浏览器插件采集时，正文图片 / 音视频同步下载没有总时长上限（单页最多 2000 张、单张多次超时重试），
遇到慢图或大量图片时请求会卡在「写入知识库」很久；弹窗 120 秒超时后旧逻辑还会自动重试一次，
并发抓同一 URL 导致重复入库。

覆盖：
  A. localize_markdown_images 总预算：慢图超时被跳过并保留原链接，快图照常本地化，整次调用按预算返回；
  B. 默认预算常量与报告字段；
  C. plugin_capture 端到端：预算耗尽不卡死，条目仍入库、慢图保留原链接；
  D. 同一 URL 并发采集串行化：第二次等待后命中重复（skipped），只创建一个条目；
  E. popup.js 防卡死：采集请求不自动重试、防连点、已用秒数提示、超时文案；
  F. 源码契约：预算等待 / 不等待收尾线程 / 同 URL 锁。

运行：app/.venv/Scripts/python app/tests/test_capture_antihang_v043.py
"""
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from services import plugin_capture                    # noqa: E402
from services import web_capture as wc                 # noqa: E402

PASS, FAIL = [], []

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")

SLOW_DELAY = 2.0


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        p = urllib.parse.urlsplit(self.path).path
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8")
        if p == "/img/fast.png":
            return self._send(200, PNG, "image/png")
        if p == "/img/slow.png":
            time.sleep(SLOW_DELAY)
            return self._send(200, PNG, "image/png")
        if p == "/p":
            return self._send(200, PAGE_HTML, "text/html; charset=utf-8")
        return self._send(404, "not found", "text/plain; charset=utf-8")


PAGE_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>防卡死夹具页</title><meta name="description" content="采集防卡死测试页面">
</head><body><main><article>
<h1>防卡死夹具页</h1>
<p>这是一段用于占位的正文内容，长度足够让抽取器把它识别成文章主体。设计稿页面通常由文字说明与多张图片组成，采集时需要把图片一并保存到条目目录，离线打开也能完整还原原有排版顺序与层次关系。</p>
<figure><img src="{base}/img/fast.png" alt="快图"></figure>
<p>第二段说明文字，继续补充足够长度的正文，确保页面主体被识别为图文正文而不是导航或页脚。这里接着描述慢图与快图之间的衔接关系，方便验证下载预算耗尽时跳过慢图。</p>
<figure><img src="{base}/img/slow.png" alt="慢图"></figure>
<p>最后一段正文，讨论正文图片在本地目录中的命名方式（按内容 sha256 前 16 位命名），同一张图片出现多次只保存一份，页面再次打开时直接读取本地文件，不再依赖外网站点。</p>
</article></main></body></html>
"""


def main():
    global PAGE_HTML
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    PAGE_HTML = PAGE_HTML.replace("{base}", base)

    data = tempfile.mkdtemp(prefix="gx_antihang_")
    core = None
    try:
        # ---------- A. localize_markdown_images 总预算 ----------
        md = "\n\n".join([
            "前言",
            f"![快图]({base}/img/fast.png)",
            f"![慢图]({base}/img/slow.png)",
            "结尾",
        ])
        t0 = time.monotonic()
        new_md, extras, rep = wc.localize_markdown_images(md, base + "/p", allow_private=True, budget_s=0.8)
        cost = time.monotonic() - t0
        check("A1 图片下载按总预算（0.8s）及时返回，不等待慢图",
              cost < 1.8 and rep.get("localized") == 1 and rep.get("budget_exceeded") == 1, (round(cost, 2), rep))
        check("A2 快图已本地化改写，慢图保留原链接并记入 skipped（asset_budget_exceeded）",
              "![快图](附件/assets/" in new_md and f"![慢图]({base}/img/slow.png)" in new_md
              and any(x.get("reason") == "asset_budget_exceeded" for x in (rep.get("skipped") or []))
              and len(extras) == 1, (new_md, rep.get("skipped")))
        check("A3 报告含 offline 判定所需字段（failed / skipped / files / budget_exceeded）",
              all(k in rep for k in ("failed", "skipped", "files", "budget_exceeded", "media")), list(rep))

        # ---------- B. 默认预算常量 ----------
        check("B1 默认预算：图片 30s / 附件 15s，且 budget 参数默认取常量",
              wc.ASSET_LOCALIZE_BUDGET_S == 30.0 and wc.ATTACH_BUDGET_S == 15.0, (wc.ASSET_LOCALIZE_BUDGET_S, wc.ATTACH_BUDGET_S))

        # ---------- C. plugin_capture 端到端：预算耗尽不卡死 ----------
        seed_if_empty(core := Core(data))
        libs = core.libraries()
        std_id = next(l for l in libs if l["mode"] == "standard")["library_id"]
        with core.lock:
            core.update_settings({"outbound_enabled": True})
        cfg = RuntimeConfig(allow_private_fetch=True)
        old_budget = wc.ASSET_LOCALIZE_BUDGET_S
        try:
            wc.ASSET_LOCALIZE_BUDGET_S = 0.8
            t0 = time.monotonic()
            res = plugin_capture.plugin_capture(core, cfg, url=base + "/p", html=PAGE_HTML, library_id=std_id)
            cost = time.monotonic() - t0
            it = res.get("item") or {}
            im = (res.get("capture") or {}).get("images") or {}
            body = it.get("body") or ""
            check("C1 预算耗尽时采集仍在 5 秒内完成并入库（不卡死）",
                  res.get("status") == "created" and bool(it.get("id")) and cost < 5.0, (round(cost, 2), res.get("status")))
            check("C2 快图本地化成功，慢图保留原链接并记 skipped（budget_exceeded=1）",
                  im.get("localized") == 1 and im.get("budget_exceeded") == 1
                  and any(x.get("reason") == "asset_budget_exceeded" for x in (im.get("skipped") or []))
                  and "![快图](附件/assets/" in body and f"![慢图]({base}/img/slow.png)" in body,
                  (im, body[:400]))
            check("C3 条目记录 offline_ready=False（未完整离线，可后续补采）",
                  (res.get("capture") or {}).get("offline_ready") is False, (res.get("capture") or {}).get("offline_ready"))
        finally:
            wc.ASSET_LOCALIZE_BUDGET_S = old_budget

        # ---------- D. 同一 URL 并发采集串行化，避免重复入库 ----------
        url2 = base + "/p?dup=1"
        results, errs = [], []
        barrier = threading.Barrier(2)

        def worker():
            try:
                barrier.wait(timeout=5)
                r = plugin_capture.plugin_capture(
                    core, cfg, url=url2, html=PAGE_HTML, library_id=std_id, on_duplicate="skip")
                results.append(r)
            except Exception as e:                                  # pragma: no cover
                errs.append(repr(e))

        t0 = time.monotonic()
        ths = [threading.Thread(target=worker) for _ in range(2)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(timeout=20)
        cost2 = time.monotonic() - t0
        statuses = sorted(str(r.get("status")) for r in results)
        hits = core.find_by_url(url2)
        check("D1 同 URL 两个并发采集：一个 created、一个 skipped（等待后命中重复），无异常",
              not errs and statuses == ["created", "skipped"], (statuses, errs, cost2))
        check("D2 该 URL 在库中只存在 1 个条目（不重复入库）",
              len(hits) == 1, [(h.get("id"), h.get("title")) for h in hits])

        # ---------- E. popup.js 防卡死契约 ----------
        with open(os.path.join(ROOT, "app", "extension", "popup.js"), encoding="utf-8") as f:
            pjs = f.read()
        check("E1 采集 POST 显式禁用自动重试（noRetry: true）",
              pjs.count("noRetry: true") >= 2 and "/capture-document', { method: 'POST', timeout: 120000, body: S.pendingPayload, noRetry: true }" in pjs
              and "/capture', { method: 'POST', timeout: 120000, body: payload, noRetry: true }" in pjs, pjs.count("noRetry: true"))
        check("E2 gxApi 对 /capture* POST 不再走自动重试自愈，避免超时后二次提交",
              "const canHeal = !o.noRetry && !(method === 'POST' && /^\\/capture/.test(path));" in pjs
              and "heal.action === 'retry_once' && canHeal" in pjs)
        check("E3 防连点：S.captureBusy 进入即置位，finally 复位",
              "if (S.captureBusy) return;" in pjs and pjs.count("S.captureBusy = true") >= 2
              and pjs.count("S.captureBusy = false") >= 2 and "captureBusy: false" in pjs)
        check("E4 进度提示显示已用秒数与最长等待说明，超时文案提示勿重复点击",
              "function progressHintText(ms)" in pjs and "已用 ${sec} 秒" in pjs
              and 'id="progHint"' in pjs and "progressHintText(Date.now() - t0)" in pjs
              and "等待超时（已停止等待，防止卡死）" in pjs and "不要连续重复点击" in pjs)

        # ---------- F. 后端源码契约 ----------
        with open(os.path.join(SERVER, "services", "web_capture.py"), encoding="utf-8") as f:
            wcs = f.read()
        with open(os.path.join(SERVER, "services", "plugin_capture.py"), encoding="utf-8") as f:
            pcs = f.read()
        check("F1 图片本地化使用 wait 超时 + 取消未完成 + shutdown(wait=False, cancel_futures=True)",
              "budget_s=None" in wcs and "done, pending = wait(futs.keys(), timeout=" in wcs
              and "fut.cancel()" in wcs and "pool.shutdown(wait=False, cancel_futures=True)" in wcs
              and "asset_budget_exceeded" in wcs)
        check("F2 附件下载受总预算约束（ATTACH_BUDGET_S / attach_budget_exceeded / 剩余时间传入）",
              "att_deadline = time.monotonic() + ATTACH_BUDGET_S" in wcs and "attach_budget_exceeded" in wcs
              and "timeout=min(15.0, tmo)" in wcs)
        check("F3 plugin_capture 对外入口按 URL 加锁串行，内部实现改名 _plugin_capture_locked",
              "def plugin_capture(" in pcs and "with _capture_url_lock(key):" in pcs
              and "def _plugin_capture_locked(" in pcs)

        check("全部通过", not FAIL, FAIL)
    finally:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
    sys.exit(0 if not FAIL else 1)
