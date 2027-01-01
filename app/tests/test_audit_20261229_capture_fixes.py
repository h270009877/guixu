# -*- coding: utf-8 -*-
"""2026-12-29 捕获审计回归：预取并发有界 / URL 锁可回收 / 本地化超时取消。

不联网，全部使用假下载器或临时 Core。
运行：app/.venv/Scripts/python.exe -B app/tests/test_audit_20261229_capture_fixes.py
"""
import contextlib
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from config import RuntimeConfig                                   # noqa: E402
from core import ApiError, Core                                   # noqa: E402
from services import plugin_capture, prefetch_cache as PC         # noqa: E402
from services import sniff_rules, web_capture as WC               # noqa: E402


PNG = b"\x89PNG\r\n\x1a\n" + b"gx-audit-prefetch-bytes-" * 4
URL = "https://example.test/audit-prefetch.html"
HTML = """<!doctype html><html><head><meta charset="utf-8"><title>预取审计测试</title></head>
<body><main><article><h1>预取审计测试标题</h1>
<p>这里是正文第一段，内容足够长，用于让页面模块分析器将它识别为正文模块并默认采用。</p>
<p><img src="https://cdn.example.test/not-used.png" alt="测试"></p>
<p>这里是正文第二段，继续补充一些文字，使页面分析结果稳定可重复。</p>
</article></main></body></html>"""


def _wait_until(predicate, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class _FakeCore:
    def __init__(self, root):
        self.root = root
        self.logs = []

    def get_settings(self):
        return {"outbound_enabled": True}

    def current_library(self):
        return "audit-standard"

    def effective_egress(self, lib_id):
        return {"mode": "standard"}

    def log(self, *args):
        self.logs.append(args)


class _FakePM:
    def __init__(self, markdown):
        self._markdown = markdown

    def select(self, ids):
        return ([{"id": "m01"}], [])

    def markdown(self, ids):
        return self._markdown


class PrefetchBoundsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-audit-prefetch-")
        self.core = _FakeCore(self.tmp)
        self.old_env = os.environ.get("GX_PREFETCH")
        os.environ["GX_PREFETCH"] = "1"
        self.collect = mock.patch.object(PC.page_modules, "collect")
        self.collect_mock = self.collect.start()
        self.addCleanup(self.collect.stop)

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("GX_PREFETCH", None)
        else:
            os.environ["GX_PREFETCH"] = self.old_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _images_md(self, prefix, count):
        return "\n".join("![审计图](https://cdn.example.test/%s-%d.png)" % (prefix, i)
                         for i in range(count))

    def test_per_page_window_releases_worker_result_before_next_batch(self):
        window = PC.MAX_INFLIGHT_PER_PAGE
        total = window * 3 + 1
        self.collect_mock.return_value = _FakePM(self._images_md("window", total))
        guard = threading.Lock()
        state = {"next": 0}
        released = []
        batch_starts = []

        class TrackedBytes(bytes):
            def __new__(cls, value, idx):
                obj = super().__new__(cls, value)
                obj.idx = idx
                return obj

            def __del__(self):
                released.append(self.idx)

        def fetch(url, base_url, allow_private):
            with guard:
                idx = state["next"]
                state["next"] += 1
            raw = TrackedBytes(PNG + ("-%d" % idx).encode(), idx)
            with guard:
                if idx > 0 and idx % window == 0:
                    batch_starts.append(
                        (idx, sum(1 for old_idx in range(idx) if old_idx not in released)))
            return raw, "image/png"

        rep = PC.prefetch_page(self.core, url=URL, html="<html></html>", module_ids=["m01"],
                               source="audit", fetcher=fetch)
        self.assertTrue(rep.get("ok"), rep)
        self.assertEqual(rep.get("downloaded"), total, rep)
        self.assertEqual(rep.get("failed"), 0, rep)
        self.assertGreaterEqual(len(batch_starts), 2, batch_starts)
        self.assertTrue(all(alive == 0 for _idx, alive in batch_starts),
                        "上一批 Future 的 raw 仍存活到下一批启动：%r / released=%r"
                        % (batch_starts, released))

    def test_global_live_page_jobs_and_fetch_workers_are_bounded(self):
        total = PC.MAX_INFLIGHT_PER_PAGE + 1

        def collect(html, norm):
            page = norm.rsplit("/page-", 1)[1].split(".html", 1)[0]
            return _FakePM(self._images_md("page-" + page, total))

        self.collect_mock.side_effect = collect
        release = threading.Event()
        guard = threading.Lock()
        state = {"active": 0, "peak": 0, "calls": 0}
        expected_parallel = min(PC.MAX_WORKERS,
                                PC.MAX_ACTIVE_PAGES * PC.MAX_INFLIGHT_PER_PAGE)

        def fetch(url, base_url, allow_private):
            with guard:
                state["active"] += 1
                state["calls"] += 1
                state["peak"] = max(state["peak"], state["active"])
            release.wait(5.0)
            with guard:
                state["active"] -= 1
            return PNG, "image/png"

        count = PC.MAX_ACTIVE_PAGES + 2
        reports = [None] * count

        def run(index):
            reports[index] = PC.prefetch_page(
                self.core, url="https://example.test/page-%d.html" % index,
                html="<html></html>", module_ids=["m01"], source="audit", fetcher=fetch)

        threads = [threading.Thread(target=run, args=(i,), daemon=True) for i in range(count)]
        try:
            for thread in threads:
                thread.start()
            self.assertTrue(_wait_until(lambda: state["calls"] >= expected_parallel),
                            (state, reports))
            time.sleep(0.12)
            self.assertEqual(state["peak"], expected_parallel, state)
            self.assertLessEqual(state["peak"], PC.MAX_WORKERS)
        finally:
            release.set()
            for thread in threads:
                thread.join(5.0)
        self.assertFalse(any(t.is_alive() for t in threads))
        busy = [r for r in reports if isinstance(r, dict) and r.get("reason") == "busy"]
        self.assertEqual(len(busy), count - PC.MAX_ACTIVE_PAGES, reports)
        self.assertTrue(all(isinstance(r, dict) and
                            (r.get("ok") or r.get("reason") == "busy") for r in reports), reports)

    def test_schedule_prefetch_does_not_spawn_unbounded_jobs_and_recovers(self):
        def collect(html, norm):
            page = norm.rsplit("/page-", 1)[1].split(".html", 1)[0]
            return _FakePM(self._images_md("sched-" + page, PC.MAX_INFLIGHT_PER_PAGE + 1))

        self.collect_mock.side_effect = collect
        release = threading.Event()
        guard = threading.Lock()
        state = {"active": 0, "peak": 0, "calls": 0}
        expected_parallel = min(PC.MAX_WORKERS,
                                PC.MAX_ACTIVE_PAGES * PC.MAX_INFLIGHT_PER_PAGE)

        def fetch(url, base_url="", allow_private=False):
            with guard:
                state["active"] += 1
                state["calls"] += 1
                state["peak"] = max(state["peak"], state["active"])
            release.wait(5.0)
            with guard:
                state["active"] -= 1
            return PNG, "image/png"

        def args(i):
            return dict(url="https://example.test/page-%d.html" % i,
                        html="<html></html>", module_ids=["m01"], source="audit")

        with mock.patch.object(PC, "_default_fetcher", side_effect=fetch):
            count = PC.MAX_ACTIVE_PAGES + 3
            accepted = []
            try:
                for i in range(count):
                    accepted.append(PC.schedule_prefetch(self.core, **args(i)))
                self.assertEqual(sum(bool(x) for x in accepted), PC.MAX_ACTIVE_PAGES,
                                 accepted)
                self.assertTrue(_wait_until(lambda: state["calls"] >= expected_parallel),
                                state)
                time.sleep(0.12)
                self.assertLessEqual(state["peak"], PC.MAX_WORKERS, state)
                self.assertLessEqual(len(PC._INFLIGHT), PC.MAX_ACTIVE_PAGES)
            finally:
                release.set()
            self.assertTrue(_wait_until(
                lambda: (not PC._INFLIGHT) and state["active"] == 0, 5.0), (PC._INFLIGHT, state))
            self.assertTrue(PC.schedule_prefetch(self.core, **args(0)))
            self.assertTrue(_wait_until(
                lambda: (not PC._INFLIGHT) and state["active"] == 0, 5.0), (PC._INFLIGHT, state))


class CaptureLockAndCancelTests(unittest.TestCase):
    def test_url_lock_shared_after_hash_table_full_and_all_entries_reclaimed(self):
        held = contextlib.ExitStack()
        overflow = "https://example.test/lock-overflow"
        entered = threading.Event()
        errors = []

        def waiter():
            try:
                with plugin_capture._capture_url_lock(overflow):
                    entered.set()
            except BaseException as exc:                          # pragma: no cover
                errors.append(exc)

        thread = None
        try:
            # 原实现表满 512 项后，新 URL 每次都创建不共享的锁。
            for i in range(512):
                held.enter_context(plugin_capture._capture_url_lock("https://example.test/k-%d" % i))
            held.enter_context(plugin_capture._capture_url_lock(overflow))
            thread = threading.Thread(target=waiter, daemon=True)
            thread.start()
            self.assertFalse(entered.wait(0.25),
                             "锁表满后，第 513 个 URL 的并发采集没有互斥")
        finally:
            held.close()
            if thread is not None:
                thread.join(3.0)
        self.assertFalse(errors, errors)
        self.assertTrue(entered.is_set(), "释放锁后等待线程没有继续")
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(plugin_capture._CAPTURE_LOCKS), 0,
                         "没有在途/等待调用后仍残留 URL 锁")

    def test_localize_budget_signals_cancel_and_running_worker_observes_it(self):
        started = threading.Event()
        finished = threading.Event()
        passed = []

        def fake_fetch(url, **kw):
            event = getattr(WC._ASSET_CANCEL_LOCAL, "event", None)
            passed.append(event)
            started.set()
            try:
                if event is None:
                    # 兼容旧实现：没有取消信号，模拟慢下载自然超时后重试。
                    time.sleep(0.45)
                else:
                    event.wait(1.5)
                if event is not None and event.is_set():
                    raise ApiError("fetch_cancelled", "资源下载已取消", 504)
                raise ApiError("fetch_timeout", "资源下载超时", 504)
            finally:
                finished.set()

        markdown = "正文\n\n![慢图](https://cdn.example.test/very-slow.png)\n"
        with mock.patch.object(WC, "_fetch_asset", side_effect=fake_fetch):
            t0 = time.monotonic()
            new_md, extras, report = WC.localize_markdown_images(
                markdown, "https://example.test/article.html", allow_private=True, budget_s=0.08)
            cost = time.monotonic() - t0
            self.assertLess(cost, 0.5)
            self.assertTrue(started.wait(0.5), "假下载器没有启动")
            self.assertTrue(finished.wait(1.0), "预算耗尽后运行中的下载线程未及时取消")
        self.assertEqual(new_md, markdown)
        self.assertEqual(extras, {})
        self.assertEqual(report.get("budget_exceeded"), 1, report)
        self.assertEqual(len(passed), 1, "取消后的下载不应重试")
        self.assertIsNotNone(passed[0], "未向运行中的下载任务传递 cancel_event")
        self.assertTrue(passed[0].is_set())

    def test_plugin_capture_rechecks_duplicate_before_rule_save_or_commit(self):
        tmp = tempfile.mkdtemp(prefix="gx-audit-plugin-dup-")
        core = None
        original_extract = WC._extract_by_modules
        try:
            core = Core(tmp)
            lib_id = core.create_library("捕获审计通用库")["library_id"]
            core.switch_library(lib_id)
            core.update_settings({"outbound_enabled": True})
            norm = "http://127.0.0.1/audit-plugin-recheck.html"
            inserted = {}

            def extract_then_competing_writer(page, selected_ids, allow_private=False):
                article, module_report = original_extract(
                    page, selected_ids, allow_private=allow_private)
                with core.lock:
                    if not core.find_by_url(norm):
                        item = core.create_item(
                            lib_id, "并发已入库的同链接条目", "正文",
                            "阅读剪藏", "example.test", [], type="web",
                            source={"kind": "url", "label": norm, "url": norm,
                                    "site": "example.test"})
                        inserted["id"] = item["id"]
                return article, module_report

            WC._extract_by_modules = extract_then_competing_writer
            rules_before = len(sniff_rules.list_rules(core))
            result = plugin_capture.plugin_capture(
                core, RuntimeConfig(allow_private_fetch=True), url=norm, html=HTML,
                library_id=lib_id, localize_images=False, save_rule=True,
                rule_name="重复采集不应保存的规则")
            hits = core.find_by_url(norm)
            self.assertEqual(result.get("status"), "skipped", result)
            self.assertEqual((result.get("existing") or {}).get("id"), inserted.get("id"))
            self.assertEqual([h.get("id") for h in hits], [inserted.get("id")],
                             "抽取期间并发入库后，插件又提交了重复条目")
            self.assertEqual(len(sniff_rules.list_rules(core)), rules_before,
                             "重复复检发生在保存站点规则之后")
        finally:
            WC._extract_by_modules = original_extract
            if core is not None:
                core.close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
