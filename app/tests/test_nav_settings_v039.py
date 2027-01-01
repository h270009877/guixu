# -*- coding: utf-8 -*-
"""v0.39.0 回归：设置 › 导航设置（侧栏入口显示/隐藏 + 自定义快捷启动软件）。

验证：
  A 接口：GET/PATCH /api/v1/nav/settings（默认全部显示；hidden 校验与落盘；shortcuts 增删改与校验；
    落盘到 设置/导航设置.json；写 nav_settings 日志）
  B 启动：POST /api/v1/nav/launch（按 id 启动已保存的快捷项 / 直接按 cmd 试启动；找不到程序给中文提示；
    未知 id 404；启动成功写 nav_shortcut_launch 日志；只直接创建进程，不走 shell）
  C 前端骨架：index.html 侧栏每个入口带 data-nav、快捷启动容器 #sideShortcuts、图标 i-eye / i-eye-off / i-launch；
    app.js 有 SET_TABS 的「导航设置」分组、navPaneHtml / bindNavPane / loadNavSettings / launchNavShortcut、
    侧栏点击处理 data-shortcut-id；app.css 有 .cfg-navlist / .cfg-eye / .cfg-sc / .v5n-shortcuts
  D 桌面端：preload.js 暴露 chooseExe，main.js 注册 gx:choose-exe（dialog.showOpenDialog 选程序文件）

运行：app/.venv/Scripts/python.exe app/tests/test_nav_settings_v039.py
"""
import io
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from routers import nav as NAV              # noqa: E402

WEB = os.path.join(ROOT, "app", "web")
DESK = os.path.join(ROOT, "归墟桌面端")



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


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-nav-")
        self.core = Core(self.tmp)
        self.app = create_app(self.core, RuntimeConfig())
        self.cli = TestClient(self.app, base_url="http://127.0.0.1")

    def tearDown(self):
        try:
            self.core.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _logs(self):
        logs = self.core.logs(limit=60)
        return logs.get("logs") if isinstance(logs, dict) else (logs or [])

    def _nav_file(self):
        return os.path.join(self.tmp, "设置", "导航设置.json")


class NavApiTests(Base):
    def test_a1_default_all_visible(self):
        r = self.cli.get("/api/v1/nav/settings")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["hidden"], [])
        self.assertEqual(d["shortcuts"], [])
        keys = [e["key"] for e in d["entries"]]
        for k in ("import", "home", "all", "inbox", "graph", "mind", "ask", "tasks", "cron", "skills",
                  "reader", "assist", "ai", "log", "trash", "spec", "settings"):
            self.assertIn(k, keys)
        self.assertEqual(len(keys), 17)
        self.assertTrue(all(e["hidden"] is False for e in d["entries"]))

    def test_a2_hidden_roundtrip_and_persist(self):
        r = self.cli.patch("/api/v1/nav/settings", json={"hidden": ["graph", "mind", "graph"]})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["hidden"], ["graph", "mind"], "去重并按入口顺序保存")
        self.assertTrue(os.path.isfile(self._nav_file()))
        ent = {e["key"]: e["hidden"] for e in d["entries"]}
        self.assertTrue(ent["graph"] and ent["mind"])
        self.assertFalse(ent["home"])
        d2 = self.cli.get("/api/v1/nav/settings").json()
        self.assertEqual(d2["hidden"], ["graph", "mind"])
        # 恢复显示
        d3 = self.cli.patch("/api/v1/nav/settings", json={"hidden": []}).json()
        self.assertEqual(d3["hidden"], [])
        acts = [x.get("action") for x in self._logs()]
        self.assertIn("nav_settings", acts)

    def test_a3_hidden_validation(self):
        r = self.cli.patch("/api/v1/nav/settings", json={"hidden": ["nope"]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("未知的导航入口", r.json()["error"]["message"])
        r = self.cli.patch("/api/v1/nav/settings", json={"hidden": "graph"})
        self.assertEqual(r.status_code, 400)
        r = self.cli.patch("/api/v1/nav/settings", json={"foo": 1})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(os.path.isfile(self._nav_file()), "校验失败不应落盘")

    def test_a4_shortcuts_crud_and_validation(self):
        exe = os.path.join(self.tmp, "cc-switch.exe")
        with open(exe, "wb") as f:
            f.write(b"MZ")
        body = {"shortcuts": [{"id": "", "name": " CC Switch ", "cmd": "  " + exe + "  ", "hidden": False}]}
        r = self.cli.patch("/api/v1/nav/settings", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        scs = r.json()["shortcuts"]
        self.assertEqual(len(scs), 1)
        s0 = scs[0]
        self.assertTrue(s0["id"].startswith("sc_"), s0)
        self.assertEqual(s0["name"], "CC Switch")
        self.assertEqual(s0["cmd"], exe)
        self.assertFalse(s0["hidden"])
        # 与 GET 一致
        self.assertEqual(self.cli.get("/api/v1/nav/settings").json()["shortcuts"], scs)
        # 重名 → 400
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [
            {"id": s0["id"], "name": "CC Switch", "cmd": exe},
            {"id": "", "name": "CC Switch", "cmd": exe}]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("重名", r.json()["error"]["message"])
        # 空名称 / 空命令 → 400
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [{"id": "", "name": " ", "cmd": exe}]})
        self.assertEqual(r.status_code, 400)
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [{"id": "", "name": "A", "cmd": "  "}]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("路径/命令", r.json()["error"]["message"])
        # 换行 / 控制字符 → 400
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [{"id": "", "name": "A", "cmd": "a\nb"}]})
        self.assertEqual(r.status_code, 400)
        # 名称过长 → 400
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [{"id": "", "name": "x" * 25, "cmd": exe}]})
        self.assertEqual(r.status_code, 400)
        # 超过上限 → 400
        many = [{"id": "", "name": "N%d" % i, "cmd": exe} for i in range(NAV.MAX_SHORTCUTS + 1)]
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": many})
        self.assertEqual(r.status_code, 400)
        # 隐藏 & 改名改命令
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [
            {"id": s0["id"], "name": "CC 切换器", "cmd": '"' + exe + '" --flag', "hidden": True}]})
        self.assertEqual(r.status_code, 200, r.text)
        s1 = r.json()["shortcuts"][0]
        self.assertEqual(s1["id"], s0["id"])
        self.assertEqual(s1["name"], "CC 切换器")
        self.assertTrue(s1["hidden"])
        # 删除清空
        d = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": []}).json()
        self.assertEqual(d["shortcuts"], [])
        self.assertEqual(self.cli.get("/api/v1/nav/settings").json()["shortcuts"], [])

    def test_a5_bad_json_file_tolerated(self):
        os.makedirs(os.path.join(self.tmp, "设置"), exist_ok=True)
        with io.open(self._nav_file(), "w", encoding="utf-8") as f:
            f.write("{ not json")
        d = self.cli.get("/api/v1/nav/settings").json()
        self.assertEqual(d["hidden"], [])
        self.assertEqual(d["shortcuts"], [])


class NavLaunchTests(Base):
    def test_b1_split_cmd(self):
        self.assertEqual(NAV.split_cmd('"C:\\Program Files\\CC Switch\\cc-switch.exe" --min'),
                         ["C:\\Program Files\\CC Switch\\cc-switch.exe", "--min"])
        self.assertEqual(NAV.split_cmd("'C:\\A B\\x.exe' arg1"), ["C:\\A B\\x.exe", "arg1"])
        self.assertEqual(NAV.split_cmd("notepad.exe"), ["notepad.exe"])
        self.assertEqual(NAV.split_cmd('   '), [])
        self.assertEqual(NAV.split_cmd('"C:\\A B\\x.exe"'), ["C:\\A B\\x.exe"])

    def test_b2_launch_missing_program(self):
        r = self.cli.post("/api/v1/nav/launch", json={"cmd": os.path.join(self.tmp, "no-such-thing.exe")})
        self.assertEqual(r.status_code, 400)
        msg = r.json()["error"]["message"]
        self.assertIn("找不到要启动的程序", msg)
        self.assertIn("选择…", msg)
        r = self.cli.post("/api/v1/nav/launch", json={})
        self.assertEqual(r.status_code, 400)
        r = self.cli.post("/api/v1/nav/launch", json={"id": "sc_deadbeef"})
        self.assertEqual(r.status_code, 404)
        self.assertIn("找不到这个快捷启动项", r.json()["error"]["message"])

    def test_b3_launch_by_id_runs_process(self):
        marker = os.path.join(self.tmp, "launched.txt")
        py = sys.executable.replace("\\", "/")
        code = "open(r'%s','w',encoding='utf-8').write('ok')" % marker.replace("\\", "/")
        cmd = '"%s" -c "%s"' % (py, code)
        r = self.cli.patch("/api/v1/nav/settings", json={"shortcuts": [{"id": "", "name": "打标测试", "cmd": cmd}]})
        self.assertEqual(r.status_code, 200, r.text)
        sid = r.json()["shortcuts"][0]["id"]
        r = self.cli.post("/api/v1/nav/launch", json={"id": sid})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertIn("已启动", d["message"])
        self.assertIn("打标测试", d["message"])
        self.assertGreater(d["pid"], 0)
        ok = False
        for _ in range(80):
            if os.path.isfile(marker):
                ok = True
                break
            time.sleep(0.1)
        self.assertTrue(ok, "启动的进程应真正执行并写出标记文件")
        acts = [(x.get("action"), x.get("summary")) for x in self._logs()]
        self.assertTrue(any(a == "nav_shortcut_launch" and "打标测试" in (s or "") for a, s in acts), acts[:5])

    def test_b4_launch_by_cmd_direct(self):
        marker = os.path.join(self.tmp, "direct.txt")
        py = sys.executable.replace("\\", "/")
        code = "open(r'%s','w',encoding='utf-8').write('1')" % marker.replace("\\", "/")
        r = self.cli.post("/api/v1/nav/launch", json={"cmd": '"%s" -c "%s"' % (py, code), "name": "临时试启动"})
        self.assertEqual(r.status_code, 200, r.text)
        ok = False
        for _ in range(80):
            if os.path.isfile(marker):
                ok = True
                break
            time.sleep(0.1)
        self.assertTrue(ok, "直接传 cmd 也应真正启动")

    def test_b5_no_shell_true_in_launcher(self):
        src = _read(os.path.join(SERVER, "routers", "nav.py"))
        self.assertNotIn("shell=True", src.split('"""')[2], "启动器不能传 shell=True")
        self.assertNotIn("os.system", src)
        self.assertIn("DETACHED_PROCESS", src)
        self.assertIn("CREATE_NO_WINDOW", src)


class NavFrontendContractTests(unittest.TestCase):
    def test_c1_index_html_sidebar_hooks(self):
        html = _read(os.path.join(WEB, "index.html"))
        for k in ("import", "home", "all", "inbox", "graph", "mind", "ask", "tasks", "cron", "skills",
                  "reader", "assist", "ai", "log", "trash", "spec", "settings"):
            self.assertIn('data-nav="%s"' % k, html, "侧栏缺 data-nav=%s" % k)
        self.assertIn('id="sideShortcuts"', html)
        self.assertIn('id="sideShortcuts" hidden', html)
        for ic in ('id="i-eye"', 'id="i-eye-off"', 'id="i-launch"'):
            self.assertIn(ic, html)

    def test_c2_app_js_nav_settings(self):
        js = _gx_web_js(WEB)
        for token in ("{ id: 'nav', label: '导航设置', icon: 'i-grid'",
                      "const paneNav = navPaneHtml();",
                      "const panes = { general: paneGeneral, nav: paneNav,",
                      "function navPaneHtml()", "function bindNavPane()", "function loadNavSettings()",
                      "function applyNavSettings()", "function renderSideShortcuts()",
                      "function launchNavShortcut(", "function patchNavSettings(",
                      "await loadSettings(); await loadNavSettings(); await loadLibs();",
                      "bindNavPane();", "data-nav-eye=", "data-sc-eye=", "data-sc-name=", "data-sc-cmd=",
                      "data-sc-pick=", "data-sc-run=", "data-sc-del=", "data-shortcut-id",
                      "id=\"navNewName\"", "id=\"navNewCmd\"", "id=\"navNewAdd\"", "id=\"navNewPick\"",
                      "/nav/settings", "/nav/launch", "nav: { hidden: [], shortcuts: [] }"):
            self.assertIn(token, js, "app.js 缺少：%s" % token)
        # 侧栏点击优先拦截快捷启动
        i_sc = js.index("const scBtn = e.target.closest('[data-shortcut-id]');")
        i_nav = js.index("const nav = e.target.closest('.v5n-item[data-view]');", i_sc)
        self.assertLess(i_sc, i_nav)
        # 隐藏后写回 el.hidden（全局 [hidden]{display:none!important}）
        self.assertIn("el.hidden = hid.has(el.dataset.nav)", js)

    def test_c3_css_styles(self):
        css = _read(os.path.join(WEB, "app.css"))
        for token in (".v5n-shortcuts{", ".modal.set-modal .cfg-navlist{", ".modal.set-modal .cfg-navrow{",
                      ".modal.set-modal .cfg-eye{", ".modal.set-modal .cfg-eye.is-off{",
                      ".modal.set-modal .cfg-scs{", ".modal.set-modal .cfg-sc-row input{",
                      ".modal.set-modal .cfg-sc-add{"):
            self.assertIn(token, css)

    def test_d_desktop_choose_exe(self):
        pre = _read(os.path.join(DESK, "preload.js"))
        main = _read(os.path.join(DESK, "main.js"))
        self.assertIn("chooseExe: () => ipcRenderer.invoke('gx:choose-exe')", pre)
        self.assertIn("ipcMain.handle('gx:choose-exe'", main)
        seg = main[main.index("ipcMain.handle('gx:choose-exe'"):]
        seg = seg[:seg.index("});", seg.index("return { ok: true, path: r.filePaths[0] }")) + 3]
        for k in ("showOpenDialog", "'openFile'", "exe", "lnk", "bat", "cmd"):
            self.assertIn(k, seg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
