# -*- coding: utf-8 -*-
"""F2 回归：xiao_a 旧 worker 在移除/新任务之后不得再生效。

只使用临时目录与内存桩，不访问网络、不加载真实资料库。
运行：app/.venv/Scripts/python app/tests/test_audit_20261229_reader_xiao_fixes.py
"""
import copy
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock


HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from services import skills as xa_skills  # noqa: E402
from services import xiao_a as xa  # noqa: E402


ITEM = "audit-f2-item"
THREAD_NAME = "xiao-a-" + ITEM
TEXT_OK = {
    "one_liner": "可用的一句话摘要", "overview": "用于回归测试的文字轮结果。",
    "source_review": {"old_flow": "旧", "new_flow": "新", "key_insight": "洞见"},
    "viewpoints": ["要点"], "concepts": [], "conclusions": [], "actions": [], "pitfalls": [],
}
SYNTH_OK = {
    "invariants": ["规则"], "variables": ["变量"], "rule_card": {"name": "规则卡", "fields": []},
    "prompts": [{"name": "模板", "text": "完整的可复用出图提示词"}], "checklist": ["可验收"],
    "scenarios": [{"title": "场景", "how": "用于验收"}], "pitfalls": ["注意"],
}


class _FakeCore:
    def __init__(self, folder):
        self.lock = threading.RLock()
        self.folder = folder
        self.logs = []

    def _path_of(self, item_id):
        return self.folder

    def get_vision_config(self):
        return {"vision_enabled": True, "vision_provider": "ollama",
                "vision_base_url": "http://127.0.0.1:11434", "vision_model": "audit-stub",
                "vision_timeout": 5, "vision_writer": "local", "outbound_enabled": False}

    def get_item(self, item_id):
        return {"id": item_id, "title": "F2 回归", "protected": False, "security_level": "normal",
                "library_mode": "standard"}

    def _read_item(self, folder):
        return ({"id": ITEM, "title": "F2 回归", "category": "审计", "topic": "test"},
                "用于触发 xiao_a worker 的正文。", {})

    def log(self, action, summary, detail=None):
        self.logs.append((action, summary, detail))


def _synth_stub(*args, **kwargs):
    return copy.deepcopy(SYNTH_OK)


def _render_stub(folder, job_id, calls, should_fail=False):
    def render(core_arg, item_id, folder_arg, fm_item, body, cfg, text_res, img_results, synth, timings, jid,
               writer=None, writer_fallback="", total_refs=None):
        calls.append({"job_id": jid, "text_one_liner": text_res.get("one_liner")})
        if should_fail:
            raise RuntimeError("模拟当前任务的排版故障")
        os.makedirs(folder_arg, exist_ok=True)
        with open(os.path.join(folder_arg, "总结.md"), "w", encoding="utf-8") as f:
            f.write("# 当前任务的总结\n")
        return {"summary_version": 1, "attachment_names": ["总结.md"]}
    return render


class XaOldWorkerGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx_xiao_a_f2_")
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, "item")
        os.makedirs(os.path.join(self.folder, "扩展"), exist_ok=True)
        self.core = _FakeCore(self.folder)
        with xa._jobs_lock:
            self._saved_jobs = dict(xa._jobs)
            self._saved_active = dict(xa._active)
            xa._jobs.clear()
            xa._active.clear()
        self.skills_patch = mock.patch.object(xa_skills, "is_disabled", return_value=False)
        self.synthesize_patch = mock.patch.object(xa, "synthesize", side_effect=_synth_stub)
        self.skills_patch.start()
        self.synthesize_patch.start()
        self.addCleanup(self._restore_module_state)

    def _restore_module_state(self):
        # 先停掉本测试可能遗留的桩/线程，再恢复模块全局，避免影响同进程的其它测试。
        self.synthesize_patch.stop()
        self.skills_patch.stop()
        deadline = time.time() + 3
        while time.time() < deadline and any(t.name == THREAD_NAME and t.is_alive() for t in threading.enumerate()):
            time.sleep(0.02)
        with xa._jobs_lock:
            xa._jobs.clear()
            xa._jobs.update(self._saved_jobs)
            xa._active.clear()
            xa._active.update(self._saved_active)

    def _thread(self, exclude=()):
        for t in threading.enumerate():
            if t.name == THREAD_NAME and t.is_alive() and t not in exclude:
                return t
        return None

    def _snapshot_path(self):
        return os.path.join(self.folder, "扩展", "XIAO-A阶段结果.json")

    def _error_path(self):
        return os.path.join(self.folder, "扩展", "XIAO-A错误.txt")

    def _cleanup_like_router(self):
        # 生产路由本来就持有 core.lock(RLock)，cleanup 内部还会再次取同一把锁。
        with self.core.lock:
            xa.cleanup_on_remove(self.core, ITEM, self.folder)

    def _start_like_router(self):
        with self.core.lock:
            return xa.start_generate(self.core, ITEM)

    def test_stale_success_after_remove_cannot_render_snapshot_or_touch_successor(self):
        old_entered, release_old = threading.Event(), threading.Event()
        new_entered, release_new = threading.Event(), threading.Event()
        calls = []
        render_calls = []
        text_calls = []

        def analyze(cfg, title, category, body, writer=None):
            text_calls.append(1)
            which = len(text_calls)
            if which == 1:
                old_entered.set()
                self.assertTrue(release_old.wait(10), "等待释放旧 worker 超时")
                return dict(TEXT_OK, one_liner="旧 worker 的结果")
            if which == 2:
                new_entered.set()
                self.assertTrue(release_new.wait(10), "等待释放新 worker 超时")
                return dict(TEXT_OK, one_liner="新 worker 的结果")
            self.fail("不应启动第三个分析调用")

        render = _render_stub(self.folder, None, render_calls)
        old_thread = new_thread = None
        with mock.patch.object(xa, "analyze_text", side_effect=analyze), \
                mock.patch.object(xa, "_render_and_write", side_effect=render):
            try:
                job1 = self._start_like_router()
                self.assertTrue(old_entered.wait(5), "旧 worker 没有进入文字分析")
                old_thread = self._thread()
                self.assertIsNotNone(old_thread)
                with xa._jobs_lock:
                    old_token = xa._active[ITEM]["token"]

                self._cleanup_like_router()
                with xa._jobs_lock:
                    self.assertNotIn(ITEM, xa._active)
                    self.assertNotIn(ITEM, xa._jobs)
                self.assertFalse(os.path.exists(xa._job_file(self.folder)))

                time.sleep(1.05)  # 确保新 job_id 与旧的不同；真正隔离依据仍是 run token
                job2 = self._start_like_router()
                self.assertNotEqual(job1["job_id"], job2["job_id"])
                self.assertTrue(new_entered.wait(5), "新 worker 没有进入文字分析")
                new_thread = self._thread(exclude=(old_thread,))
                self.assertIsNotNone(new_thread)
                with xa._jobs_lock:
                    new_token = xa._active[ITEM]["token"]
                self.assertNotEqual(old_token, new_token)

                release_old.set()
                old_thread.join(5)
                self.assertFalse(old_thread.is_alive(), "旧 worker 在 token 被撤销后没有及时退出")
                self.assertEqual([], render_calls, "旧 worker 不应调用排版/清理或写入产物")
                self.assertEqual([], calls)
                self.assertFalse(os.path.exists(self._snapshot_path()), "旧 worker 不应写阶段快照")
                self.assertFalse(os.path.exists(self._error_path()), "被撤销的 worker 不应写错误文件")
                self.assertFalse(os.path.exists(os.path.join(self.folder, "总结.md")))
                current = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual(job2["job_id"], current["job_id"], "旧 worker 覆盖了新 job_id")
                self.assertEqual("running", current["status"])
                self.assertEqual("text", current["stage"], "旧 worker 覆盖了新任务的阶段")
                persisted = json.loads(Path(xa._job_file(self.folder)).read_text(encoding="utf-8"))
                self.assertEqual(job2["job_id"], persisted["job_id"])
                self.assertEqual("running", persisted["status"])
                self.assertEqual("text", persisted["stage"])
                self.assertEqual([], [x for x in self.core.logs if x[0] == "xiao_a_failed"])

                release_new.set()
                new_thread.join(10)
                self.assertFalse(new_thread.is_alive(), "正常的新 worker 没有完成")
                done = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual(job2["job_id"], done["job_id"])
                self.assertEqual("done", done["status"])
                self.assertEqual(1, len(render_calls))
                self.assertEqual("新 worker 的结果", render_calls[0]["text_one_liner"])
                saved = json.loads(Path(self._snapshot_path()).read_text(encoding="utf-8"))
                self.assertEqual(job2["job_id"], saved["job_id"])
                self.assertTrue(os.path.exists(os.path.join(self.folder, "总结.md")))
            finally:
                release_old.set()
                release_new.set()
                for t in (old_thread, new_thread):
                    if t is not None:
                        t.join(10)

    def test_stale_failure_after_remove_cannot_write_error_or_fail_successor(self):
        old_entered, release_old = threading.Event(), threading.Event()
        new_entered, release_new = threading.Event(), threading.Event()
        render_calls = []
        text_calls = []

        def analyze(cfg, title, category, body, writer=None):
            text_calls.append(1)
            which = len(text_calls)
            if which == 1:
                old_entered.set()
                self.assertTrue(release_old.wait(10), "等待释放旧 worker 超时")
                raise RuntimeError("模拟旧 worker 在移除后报错")
            if which == 2:
                new_entered.set()
                self.assertTrue(release_new.wait(10), "等待释放新 worker 超时")
                return dict(TEXT_OK)
            self.fail("不应启动第三个分析调用")

        render = _render_stub(self.folder, None, render_calls)
        old_thread = new_thread = None
        with mock.patch.object(xa, "analyze_text", side_effect=analyze), \
                mock.patch.object(xa, "_render_and_write", side_effect=render):
            try:
                self._start_like_router()
                self.assertTrue(old_entered.wait(5))
                old_thread = self._thread()
                self.assertIsNotNone(old_thread)
                self._cleanup_like_router()
                time.sleep(1.05)
                job2 = self._start_like_router()
                self.assertTrue(new_entered.wait(5))
                new_thread = self._thread(exclude=(old_thread,))
                self.assertIsNotNone(new_thread)

                release_old.set()
                old_thread.join(5)
                self.assertFalse(old_thread.is_alive(), "旧 worker 异常后没有及时退出")
                self.assertFalse(os.path.exists(self._error_path()), "旧 worker 仍写入了错误文件")
                self.assertEqual([], [x for x in self.core.logs if x[0] == "xiao_a_failed"])
                self.assertEqual([], render_calls)
                self.assertFalse(os.path.exists(self._snapshot_path()))
                current = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual(job2["job_id"], current["job_id"])
                self.assertEqual("running", current["status"], "旧 worker 的失败覆盖了新任务")
                self.assertEqual("text", current["stage"])

                release_new.set()
                new_thread.join(10)
                self.assertFalse(new_thread.is_alive())
                done = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual("done", done["status"])
                self.assertEqual(1, len(render_calls))
                self.assertEqual([], [x for x in self.core.logs if x[0] == "xiao_a_failed"])
            finally:
                release_old.set()
                release_new.set()
                for t in (old_thread, new_thread):
                    if t is not None:
                        t.join(10)

    def test_normal_worker_still_succeeds_and_publishes_done(self):
        entered, release = threading.Event(), threading.Event()
        render_calls = []

        def analyze(cfg, title, category, body, writer=None):
            entered.set()
            self.assertTrue(release.wait(10))
            return dict(TEXT_OK)

        render = _render_stub(self.folder, None, render_calls)
        worker = None
        with mock.patch.object(xa, "analyze_text", side_effect=analyze), \
                mock.patch.object(xa, "_render_and_write", side_effect=render):
            try:
                job = self._start_like_router()
                self.assertEqual("queued", job["status"])
                self.assertTrue(entered.wait(5), "正常 worker 没有启动")
                worker = self._thread()
                self.assertIsNotNone(worker)
                running = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual("running", running["status"])
                self.assertEqual("text", running["stage"])
                release.set()
                worker.join(10)
                self.assertFalse(worker.is_alive(), "正常 worker 没有在超时内完成")
                done = xa._get_job(self.core, ITEM, self.folder)
                self.assertEqual(job["job_id"], done["job_id"])
                self.assertEqual("done", done["status"])
                self.assertEqual("done", done["stage"])
                self.assertEqual(job["job_id"], done["job_id"])
                self.assertEqual(1, done["summary_version"])
                self.assertEqual(["总结.md"], done["attachments"])
                self.assertIsNone(done["error"])
                persisted = json.loads(Path(xa._job_file(self.folder)).read_text(encoding="utf-8"))
                self.assertEqual("done", persisted["status"])
                self.assertEqual(job["job_id"], persisted["job_id"])
                saved = json.loads(Path(self._snapshot_path()).read_text(encoding="utf-8"))
                self.assertEqual(job["job_id"], saved["job_id"])
                self.assertEqual("可用的一句话摘要", saved["text"]["one_liner"])
                self.assertEqual(1, len(render_calls))
                self.assertEqual(job["job_id"], render_calls[0]["job_id"])
                self.assertTrue(os.path.isfile(os.path.join(self.folder, "总结.md")))
                self.assertFalse(os.path.exists(self._error_path()))
                self.assertEqual([], [x for x in self.core.logs if x[0] == "xiao_a_failed"])
            finally:
                release.set()
                if worker is not None:
                    worker.join(10)

    def test_current_worker_failure_still_writes_error_and_publishes_failed(self):
        render_calls = []
        render = _render_stub(self.folder, None, render_calls, should_fail=True)
        with mock.patch.object(xa, "analyze_text", return_value=dict(TEXT_OK)), \
                mock.patch.object(xa, "_render_and_write", side_effect=render):
            job = self._start_like_router()
            deadline = time.time() + 10
            while time.time() < deadline:
                current = xa._get_job(self.core, ITEM, self.folder)
                if current and current.get("status") in ("done", "failed"):
                    break
                time.sleep(0.02)
            current = xa._get_job(self.core, ITEM, self.folder)
            self.assertEqual("failed", current["status"])
            self.assertEqual("failed", current["stage"])
            self.assertEqual(job["job_id"], current["job_id"])
            self.assertIn("模拟当前任务的排版故障", current["error"])
            self.assertTrue(os.path.isfile(self._error_path()), "当前任务真实失败仍应写错误文件")
            self.assertIn("模拟当前任务的排版故障", Path(self._error_path()).read_text(encoding="utf-8"))
            self.assertTrue(any(x[0] == "xiao_a_failed" for x in self.core.logs))
            self.assertEqual(1, len(render_calls))
            # 让线程有机会完全退出，再从模块恢复测试前的全局状态。
            worker = self._thread()
            if worker is not None:
                worker.join(5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
