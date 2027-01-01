# -*- coding: utf-8 -*-
"""v0.34 回归：提取问答插件归入归墟项目 + 技能中心登记 / 打开插件 + 附件格式扩展（TXT / JSON / BAT 等）。

验证：
  A 插件归位：<归墟>/plugins/qa-extract 含 plugin.json 与必需文件；风格与主界面同源（style.css 用主界面变量值）
  B 技能中心：/api/v1/skills 出现第 11 张能力卡 qa_extract（采集组 / 可启动 / 依赖就绪）；试跑通过并回写
  C 打开插件：POST /api/v1/skills/qa_extract/launch（演练命令 = [electron.exe, 插件目录]；真实调用走 Popen；
    停用 409；不可启动技能 400；插件目录缺失 409 plugin_not_ready）
  D 附件新格式：归档 TXT / JSON / BAT / CSV / YAML 等，格式标签、字节一致、meta、item.attachments、正文小节；
    不在白名单的格式仍被拒绝且不写库

运行：app/.venv/Scripts/python.exe app/tests/test_qa_plugin_v034.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from services import qa_archive as QA       # noqa: E402
from services import skills as SK           # noqa: E402

PLUGIN_DIR = os.path.join(ROOT, "plugins", "qa-extract")


def _gx_ensure_electron_shim():
    """CI 没有 node_modules/electron：用占位文件满足「运行时存在」检查（真实拉起一律 mock）。"""
    if SK.qa_plugin_electron():
        return
    d = tempfile.mkdtemp(prefix="gx_qa_electron_")
    exe = os.path.join(d, "electron.exe" if os.name == "nt" else "electron")
    with open(exe, "wb") as f:
        f.write(b"MZ")
    os.environ["GX_QA_ELECTRON"] = exe


_gx_ensure_electron_shim()


def _qa(q, a, **kw):
    d = {"question": q, "answer": a}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-qplug-")
        SK._LAUNCH_STATE.clear()
        self.core = Core(self.tmp)
        self.std = self.core.create_library("全部知识", "插件与附件格式测试", "standard")["library_id"]
        self.app = create_app(self.core, RuntimeConfig())
        self.cli = TestClient(self.app, base_url="http://127.0.0.1")
        self.files = tempfile.mkdtemp(prefix="guixu-qplug-files-")

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
            shutil.rmtree(self.files, ignore_errors=True)

    def _make(self, name, data):
        p = os.path.join(self.files, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def _card(self, sid="qa_extract"):
        sk = self.cli.get("/api/v1/skills").json()
        return next((x for x in (sk.get("builtin") or []) if x.get("id") == sid), None)


class PluginProjectTests(Base):
    def test_plugin_in_project_tree(self):
        self.assertTrue(os.path.isdir(PLUGIN_DIR), PLUGIN_DIR)
        for rel in ("plugin.json", "main.js", "preload.js", "package.json", "README.md",
                    "renderer/index.html", "renderer/app.js", "renderer/style.css", "renderer/capture.html",
                    "helper/qa_helper.py", "helper/qa_parse.py", "helper/qa_files.py",
                    "tests/test_ui_contract.js", "tests/test_qa_files.py", "tests/test_qa_parse.py"):
            self.assertTrue(os.path.isfile(os.path.join(PLUGIN_DIR, *rel.split("/"))), rel)
        with open(os.path.join(PLUGIN_DIR, "plugin.json"), encoding="utf-8") as f:
            man = json.load(f)
        self.assertEqual(man["schema"], "guixu.plugin@1.0")
        self.assertEqual(man["id"], "qa_extract")
        self.assertEqual(man["name"], "提取问答")
        self.assertEqual(man["kind"], "desktop")
        self.assertEqual(man["runtime"], "electron")
        self.assertIn("/api/v1/qa/archive", man["requires"]["api"])
        self.assertEqual(SK.qa_plugin_dir(), PLUGIN_DIR)
        self.assertTrue(os.path.isfile(SK.qa_plugin_electron()), SK.qa_plugin_electron())

    def test_style_synced_with_main_ui(self):
        css = open(os.path.join(PLUGIN_DIR, "renderer", "style.css"), encoding="utf-8").read()
        # 主界面 app.css 的变量值（配色 / 字体）必须出现在插件样式里
        for token in ("#F2F2F0", "#ECECE9", "#FFFFFF", "#1B1B19", "#54544E", "#2E4642", "#223431",
                      "#E4E4DF", "#CFCFC9", "#8C6A30", "#9C4A3D", "#42705A",
                      "Microsoft YaHei UI", "Segoe UI"):
            self.assertIn(token, css, token)
        # 暖米纸旧底色与旧墨绿不应再作为主色
        self.assertNotIn("#F2F0E9", css)
        self.assertNotIn("#244B3E", css)
        # 标题栏换成主界面式「归墟」印章 + 品牌名
        html = open(os.path.join(PLUGIN_DIR, "renderer", "index.html"), encoding="utf-8").read()
        self.assertIn("brand-name\">归墟", html)
        self.assertIn("提取问答", html)
        # 主界面技能中心有「打开插件」入口
        sjs = open(os.path.join(ROOT, "app", "web", "skills.js"), encoding="utf-8").read()
        self.assertIn("data-sk-launch", sjs)
        self.assertIn("/launch", sjs)


class SkillCardTests(Base):
    def test_card_registered(self):
        c = self._card()
        self.assertIsNotNone(c)
        self.assertEqual(c["name"], "提取问答")
        self.assertEqual(c["group"], "采集")
        self.assertEqual(c["ver"], "v0.34")
        self.assertTrue(c["launchable"])
        self.assertEqual(c["plugin"], "plugins/qa-extract")
        self.assertIn("plugins/qa-extract", c["deps_detail"])
        self.assertEqual(c["status"], "ready", c.get("deps_detail"))

    def test_trial_passes(self):
        r = self.cli.post("/api/v1/skills/qa_extract/trial")
        self.assertEqual(r.status_code, 200, r.text)
        tr = r.json()["trial"]
        self.assertTrue(tr["ok"], tr)
        self.assertIn("提取问答插件 v", tr["message"])
        self.assertIn("可归档", tr["message"])
        self.assertIn("v", self._card().get("trial", {}).get("message", ""))

    def test_launch_dry_run_builds_command(self):
        with mock.patch.dict(os.environ, {"GX_QA_LAUNCH_DRY": "1"}):
            r = self.cli.post("/api/v1/skills/qa_extract/launch")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"] and d["dry_run"])
        self.assertEqual(d["command"], [SK.qa_plugin_electron(), PLUGIN_DIR])
        self.assertEqual(d["plugin"]["id"], "qa_extract")
        self.assertEqual(d["plugin"]["name"], "提取问答")
        self.assertIn("打开「提取问答」插件窗口", d["message"])

    def test_launch_calls_popen_with_clean_env(self):
        fake = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2,
                                     Popen=mock.MagicMock(return_value=types.SimpleNamespace(pid=4242, poll=lambda: None)))
        with mock.patch.object(SK, "subprocess", fake), \
                mock.patch.dict(os.environ, {"ELECTRON_RUN_AS_NODE": "1", "NODE_PATH": "x"}):
            r = self.cli.post("/api/v1/skills/qa_extract/launch")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["pid"], 4242)
        self.assertIn("pid", d)
        args, kw = fake.Popen.call_args
        self.assertEqual(args[0], [SK.qa_plugin_electron(), PLUGIN_DIR])
        self.assertEqual(kw["cwd"], PLUGIN_DIR)
        self.assertNotIn("ELECTRON_RUN_AS_NODE", kw["env"])
        self.assertNotIn("NODE_PATH", kw["env"])
        self.assertNotEqual(kw["stdout"], -3)   # stdout 落到 data/日志/插件启动.log，便于排查打不开的原因
        self.assertEqual(kw["stderr"], -2)
        self.assertTrue(os.path.isfile(os.path.join(self.core.root, "日志", "插件启动.log")))
        logs = self.core.logs(limit=20)
        acts = [x.get("action") for x in (logs.get("logs") if isinstance(logs, dict) else logs or [])]
        self.assertIn("skill_launch", acts)

    def test_launch_instant_exit_reports_reason(self):
        fake = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2,
                                     Popen=mock.MagicMock(return_value=types.SimpleNamespace(pid=4243, poll=lambda: 5)))
        with mock.patch.object(SK, "subprocess", fake), mock.patch.object(SK, "LAUNCH_SETTLE_S", 0.05):
            r = self.cli.post("/api/v1/skills/qa_extract/launch")
        self.assertEqual(r.status_code, 500, r.text)
        err = r.json()["error"]
        self.assertEqual(err["code"], "plugin_launch_failed")
        self.assertIn("退出码 5", err["message"])
        self.assertIn("插件启动.log", err["message"])
        logs = self.core.logs(limit=20)
        acts = [x.get("action") for x in (logs.get("logs") if isinstance(logs, dict) else logs or [])]
        self.assertIn("skill_launch_failed", acts)

    def test_launch_disabled_409(self):
        self.cli.patch("/api/v1/skills/qa_extract", json={"enabled": False})
        r = self.cli.post("/api/v1/skills/qa_extract/launch")
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(r.json()["error"]["code"], "skill_disabled")
        self.cli.patch("/api/v1/skills/qa_extract", json={"enabled": True})

    def test_launch_not_launchable_400(self):
        r = self.cli.post("/api/v1/skills/tasks/launch")
        self.assertEqual(r.status_code, 400, r.text)
        self.assertEqual(r.json()["error"]["code"], "skill_not_launchable")

    def test_launch_status_idle_running_exited(self):
        """v0.35：launch-status 用于主界面隐藏后判断插件是否已关闭（idle → running → exited，按 pid 归属）。"""
        SK._LAUNCH_STATE.clear()
        d = self.cli.get("/api/v1/skills/qa_extract/launch-status").json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["state"], "idle")
        self.assertFalse(d["running"])
        self.assertIsNone(d["pid"])
        state = {"rc": None}
        proc = types.SimpleNamespace(pid=5252, poll=lambda: state["rc"])
        fake = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2, Popen=mock.MagicMock(return_value=proc))
        with mock.patch.object(SK, "subprocess", fake):
            self.assertEqual(self.cli.post("/api/v1/skills/qa_extract/launch").status_code, 200)
        d = self.cli.get("/api/v1/skills/qa_extract/launch-status").json()
        self.assertEqual(d["state"], "running")
        self.assertTrue(d["running"])
        self.assertEqual(d["pid"], 5252)
        self.assertIsNone(d["exit_code"])
        self.assertEqual(d["plugin"]["name"], "提取问答")
        self.assertIsNotNone(d["started_at"])
        state["rc"] = 0
        d = self.cli.get("/api/v1/skills/qa_extract/launch-status").json()
        self.assertEqual(d["state"], "exited")
        self.assertFalse(d["running"])
        self.assertEqual(d["pid"], 5252)
        self.assertEqual(d["exit_code"], 0)
        self.assertGreaterEqual(d["elapsed_s"], 0)
        # 启动失败（秒退被拦下）后不保留旧进程记录
        SK._LAUNCH_STATE.clear()
        fake2 = types.SimpleNamespace(DEVNULL=-3, STDOUT=-2,
                                      Popen=mock.MagicMock(return_value=types.SimpleNamespace(pid=5253, poll=lambda: 7)))
        with mock.patch.object(SK, "subprocess", fake2), mock.patch.object(SK, "LAUNCH_SETTLE_S", 0.05):
            self.assertEqual(self.cli.post("/api/v1/skills/qa_extract/launch").status_code, 500)
        d = self.cli.get("/api/v1/skills/qa_extract/launch-status").json()
        self.assertEqual(d["state"], "idle")
        self.assertFalse(d["running"])

    def test_plugin_missing_degrades(self):
        empty = tempfile.mkdtemp(prefix="guixu-qplug-empty-")
        try:
            with mock.patch.dict(os.environ, {"GX_QA_PLUGIN_DIR": empty}):
                c = self._card()
                self.assertEqual(c["status"], "needs_config")
                self.assertIn("plugin.json", c["deps_detail"])
                tr = self.cli.post("/api/v1/skills/qa_extract/trial").json()["trial"]
                self.assertFalse(tr["ok"])
                r = self.cli.post("/api/v1/skills/qa_extract/launch")
                self.assertEqual(r.status_code, 409, r.text)
                self.assertEqual(r.json()["error"]["code"], "plugin_not_ready")
        finally:
            shutil.rmtree(empty, ignore_errors=True)


class AttachmentFormatV034Tests(Base):
    def _items(self):
        return self.core.list_items(self.std, limit=5000)

    def test_txt_json_bat_and_other_text_formats(self):
        txt = self._make("清单.txt", "第一行：素材清单\n第二行：主图 3 张\n".encode("utf-8"))
        js = self._make("配置.json", json.dumps({"name": "采集", "steps": [1, 2, 3]}, ensure_ascii=False).encode("utf-8"))
        bat = self._make("启动服务.bat", "@echo off\r\nchcp 936 >nul\r\necho 启动归墟\r\n".encode("gb18030"))
        csv = self._make("数据.csv", "名称,数量\n主图,3\n".encode("utf-8-sig"))
        yml = self._make("设置.yaml", "theme: light\nlang: zh-CN\n".encode("utf-8"))
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": self.std, "items": [
            _qa("把清单和启动脚本整理出来", "已生成 清单.txt、配置.json、启动服务.bat 等文件。", attachments=[
                {"path": txt, "matched_by": "filename", "evidence": "答案里提到了文件名「清单.txt」", "score": 82},
                {"path": js, "matched_by": "filename", "evidence": "答案里提到了文件名「配置.json」", "score": 80},
                {"path": bat, "matched_by": "path", "evidence": "问答里给出了完整路径", "score": 100},
                {"path": csv, "matched_by": "stem", "evidence": "文件名主题词出现在问答里", "score": 60},
                {"path": yml, "matched_by": "content", "evidence": "内容与回答高度吻合", "score": 40},
            ]),
        ]})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["summary"]["saved"], 1, d)
        s0 = d["saved"][0]
        self.assertEqual(s0["attachment_count"], 5)
        self.assertEqual([a["format"] for a in s0["attachments"]], ["TXT", "JSON", "BAT", "CSV", "YAML"])
        self.assertEqual([a["name"] for a in s0["attachments"]], ["清单.txt", "配置.json", "启动服务.bat", "数据.csv", "设置.yaml"])
        folder = self.core._path_of(s0["item_id"])
        for name, src in (("清单.txt", txt), ("配置.json", js), ("启动服务.bat", bat), ("数据.csv", csv), ("设置.yaml", yml)):
            saved = os.path.join(folder, "附件", name)
            self.assertTrue(os.path.isfile(saved), saved)
            with open(src, "rb") as f1, open(saved, "rb") as f2:
                self.assertEqual(f1.read(), f2.read())
        with open(os.path.join(folder, "扩展", "问答附件.json"), encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual([a["format"] for a in meta["attachments"]], ["TXT", "JSON", "BAT", "CSV", "YAML"])
        self.assertEqual(meta["attachments"][2]["ext"], "bat")
        self.assertEqual(meta["attachments"][2]["sha256"], hashlib.sha256(open(bat, "rb").read()).hexdigest())
        full = self.core.get_item(s0["item_id"])
        body = full.get("body") or ""
        self.assertIn("## 附件", body)
        for name in ("清单.txt", "配置.json", "启动服务.bat", "数据.csv"):
            self.assertIn(name, body)
        self.assertIn("BAT", body)
        atts = (self.cli.get("/api/v1/items/" + s0["item_id"]).json().get("item") or {}).get("attachments") or []
        self.assertEqual(sorted(a["name"] for a in atts), sorted(["清单.txt", "配置.json", "启动服务.bat", "数据.csv", "设置.yaml"]))
        self.assertEqual(len(self._items()), 1)

    def test_unsupported_format_still_rejected_without_partial_write(self):
        ok_file = self._make("说明.txt", "正常文本".encode("utf-8"))
        bad = self._make("图片.png", b"\x89PNG\r\n\x1a\nfake")
        r = self.cli.post("/api/v1/qa/archive", json={"library_id": self.std, "items": [
            _qa("带一个不支持的附件", "见附件。", attachments=[{"path": ok_file}, {"path": bad}]),
        ]})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["summary"], {"total": 1, "saved": 0, "duplicate": 0, "failed": 1})
        f = d["failed"][0]
        self.assertEqual(f["error"], "attachment_type")
        self.assertFalse(f["retryable"])
        self.assertIn("TXT", f["message"])
        self.assertEqual(len(self._items()), 0)
        self.assertFalse(os.path.isdir(os.path.join(self.core.root, "知识库", "全部知识", "问答归档")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
