# -*- coding: utf-8 -*-
"""v0.40.0 回归：启动「提取问答」不再隐藏归墟主界面。

验证：
  A 前端 body-edit.js：「提取问答」按钮标题改为「不隐藏 / 关闭后刷新」；qaExtractStart 只做
    「保存正文 → launch → 提示 → 轮询 launch-status」，不再调用 hideForExtract、没有 qaAwaiting /
    隐藏失败提示；完成事件 gx:qa-extract-done 与导出 qa: { start, polling } 不变
  B 前端 app.js：完成回调提示改为「已刷新列表与当前正文」，不再是「已返回归墟主界面」；
    仍监听 gx:qa-extract-done 并保留桌面端 onExtractDone 兼容桥
  C 桌面端：hide-for-extract IPC 保留作兼容（旧页面若调用仍按原流程隐藏 / 返回），代码未被删掉
  D 服务端：launch / launch-status 接口契约不变（reused 时同样返回 ok + pid，前端轮询可正常收尾）

运行：app/.venv/Scripts/python.exe app/tests/test_extract_no_hide_v040.py
"""
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
WEB = os.path.join(ROOT, "app", "web")
DESK = os.path.join(ROOT, "归墟桌面端")
SERVER = os.path.join(ROOT, "app", "server")


def _gx_ensure_electron_shim():
    """CI 没有 node_modules/electron：用占位文件满足「运行时存在」检查（只做 launch dry-run）。"""
    if SERVER not in sys.path:
        sys.path.insert(0, SERVER)
    from services import skills as _SK
    if _SK.qa_plugin_electron():
        return
    import atexit
    import shutil
    import tempfile
    d = tempfile.mkdtemp(prefix="gx_electron_")
    exe = os.path.join(d, "electron.exe" if os.name == "nt" else "electron")
    with open(exe, "wb") as f:
        f.write(b"MZ")
    os.environ["GX_QA_ELECTRON"] = exe
    atexit.register(shutil.rmtree, d, True)


_gx_ensure_electron_shim()



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def _read(p):
    with io.open(p, "r", encoding="utf-8") as f:
        return f.read()


class FrontendBodyEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read(os.path.join(WEB, "body-edit.js"))
        i0 = cls.js.index("async function qaExtractStart()")
        i1 = cls.js.index("/* =====", i0)
        cls.fn = cls.js[i0:i1]

    def test_a1_button_title_no_hide(self):
        i = self.js.index('id="beQaExtract"')
        title = self.js[i:i + 400].split('title="', 1)[1].split('"', 1)[0]
        self.assertIn("提取问答", title)
        self.assertIn("不隐藏", title, "按钮提示要说明启动时主界面不隐藏")
        self.assertIn("刷新", title, "按钮提示要说明关闭插件窗口后会刷新")
        self.assertNotIn("自动隐藏", title)
        self.assertNotIn("自动返回", title)

    def test_a2_no_hide_call_anywhere(self):
        self.assertNotIn("hideForExtract", self.js, "body-edit.js 不应再调用桌面端隐藏接口")
        self.assertNotIn("hide-for-extract", self.js)
        self.assertNotIn("qaAwaiting", self.js)
        self.assertNotIn("隐藏主界面失败", self.js)
        self.assertNotIn("No handler registered", self.js)
        self.assertNotIn("桌面程序还是旧版本", self.js)

    def test_a3_start_flow_keeps_save_launch_poll(self):
        fn = self.fn
        self.assertIn("save()", fn, "仍要先保存未保存的正文")
        self.assertIn("'/skills/qa_extract/launch'", fn)
        self.assertIn("qaPollPlugin(r.pid)", fn, "启动后仍要轮询 launch-status")
        self.assertIn("if (qaStarting) return;", fn, "连点防重仍由 qaStarting 守住")
        self.assertIn("qaStarting = false;", fn)
        self.assertNotIn("desk.hideForExtract", fn)
        self.assertNotIn("window.guixuDesktop", fn, "启动流程不再依赖桌面桥")

    def test_a4_toast_says_not_hidden(self):
        self.assertIn("主界面不会隐藏", self.fn)
        self.assertIn("r.reused", self.fn, "已打开时提示复用窗口，不再重复开窗")
        self.assertIn("关闭插件窗口后这里会自动刷新", self.fn)

    def test_a5_done_event_and_export(self):
        self.assertIn("gx:qa-extract-done", self.js)
        self.assertIn("qa: { start: qaExtractStart, polling: function () { return !!qaPollTimer; } }", self.js)
        self.assertIn("qaEmitDone({ pid: pid, via: 'browser' })", self.js)


class FrontendAppJsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _gx_web_js(WEB)

    def test_b1_done_toast_text(self):
        self.assertIn("toast('提取问答已完成，已刷新列表与当前正文')", self.js)
        self.assertNotIn("已返回归墟主界面", self.js)

    def test_b2_done_handler_still_refreshes(self):
        i = self.js.index("async function onQaExtractDone(d)")
        fn = self.js[i:i + 700]
        self.assertIn("refreshItems()", fn)
        self.assertIn("reloadLatestItem(state.item.id)", fn)
        self.assertIn("window.addEventListener('gx:qa-extract-done'", self.js)
        self.assertIn("guixuDesktop.onExtractDone", self.js)

    def test_b3_no_hide_bridge_call(self):
        self.assertNotIn("hideForExtract(", self.js)
        self.assertNotIn(".hideForExtract", self.js)


class DesktopCompatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = _read(os.path.join(DESK, "main.js"))
        cls.pre = _read(os.path.join(DESK, "preload.js"))

    def test_c1_hide_ipc_kept_for_compat(self):
        self.assertIn("ipcMain.handle('gx:hide-for-extract'", self.main)
        self.assertIn("hideForExtract: (opts) => ipcRenderer.invoke('gx:hide-for-extract'", self.pre)
        self.assertIn("onExtractDone", self.pre)

    def test_c2_v040_comments_mark_it_compat(self):
        self.assertIn("v0.40.0", self.main)
        self.assertIn("v0.40.0", self.pre)
        self.assertIn("兼容", self.main)


class ServerContractTests(unittest.TestCase):
    """服务端接口契约不变：launch 返回 pid，launch-status 可查（前端轮询依赖它收尾）。"""

    def setUp(self):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="guixu-v040-")
        server = os.path.join(ROOT, "app", "server")
        if server not in sys.path:
            sys.path.insert(0, server)
        from fastapi.testclient import TestClient
        from app import create_app
        from config import RuntimeConfig
        from core import Core
        from services import skills as SK
        self.tmp = tmp
        self._scan = SK._SCAN_WINDOWS
        SK._SCAN_WINDOWS = False
        self._env = os.environ.get("GX_QA_LAUNCH_DRY")
        os.environ["GX_QA_LAUNCH_DRY"] = "1"
        self.core = Core(tmp)
        self.cli = TestClient(create_app(self.core, RuntimeConfig()), base_url="http://127.0.0.1")

    def tearDown(self):
        import shutil
        from services import skills as SK
        SK._SCAN_WINDOWS = self._scan
        if self._env is None:
            os.environ.pop("GX_QA_LAUNCH_DRY", None)
        else:
            os.environ["GX_QA_LAUNCH_DRY"] = self._env
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_d1_launch_dry_run_and_status(self):
        r = self.cli.post("/api/v1/skills/qa_extract/launch", json={})
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d.get("ok"))
        self.assertTrue(d.get("dry_run"))
        self.assertIn("command", d)
        st = self.cli.get("/api/v1/skills/qa_extract/launch-status")
        self.assertEqual(st.status_code, 200)
        sd = st.json()
        self.assertTrue(sd.get("ok"))
        self.assertIn("running", sd)

    def test_d2_static_no_hide_in_server_launch(self):
        """启动插件本身与桌面端隐藏无关：服务端 launch 代码里不应出现 hide 主窗口逻辑。"""
        py = _read(os.path.join(ROOT, "app", "server", "services", "skills.py"))
        i0 = py.index("def launch_skill(")
        fn = py[i0:i0 + 6000]
        self.assertNotIn("hide", fn.lower().replace("hidden", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
