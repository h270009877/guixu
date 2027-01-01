# -*- coding: utf-8 -*-
"""v0.38.0 回归：设置弹窗改为「左侧分组导航 + 右侧单组面板」（参考 Eagle 偏好设置）。

验证（静态契约 + 轻量结构解析）：
  A SET_TABS 定义：11 组（general / nav / download / network / ai / vision / steward / plugin / rules / backup / library），
    每组都有 label（左栏文字）、icon（SVG symbol id 必须存在于 index.html）、title（右侧面板标题）、sub（副标题）
  B openSettingsModal 结构：cfg-nav 左栏 + cfg-main 右栏（cfg-head / cfg-panes / cfg-foot）；
    11 个 pane（paneGeneral…paneLibrary + v0.39 的 paneNav）都有实际内容；panes 映射齐全；
    单小节组不再保留重复 h3，多小节组（备份与迁移 / 知识库管理）保留组内 h3 并用 <hr> 分隔
  C 所有原有设置控件仍存在于对应 pane 内（没有在拆分时丢失）；
    dlSettingsFormHtml('set') 与 bindDlSettings($('#modalRoot'), 'set') 保留（v0.28.9 契约）
  D 切换行为契约：点 data-set-tab → settingsTab 记住、active / aria-selected 更新、pane hidden 切换、
    #setTitle / #setSub 文本更新、滚动区回到顶部；不重建 DOM（只切 hidden）
  E 文案：设置弹窗里不再出现「上方」这类依赖旧单列顺序的方位词；#ruleCount 位于 paneRules 内（切 tab 不丢）
  F CSS：.modal-mask>.modal.set-modal 两栏弹窗样式、左栏固定宽、选中项高亮、窄屏媒体查询；
    静态资源由服务端统一带 Cache-Control: no-store，无需改 index.html 的 ?v=（历史测试断言 v=0.30.0 保持通过）

运行：app/.venv/Scripts/python.exe app/tests/test_settings_tabs_v038.py
"""
import io
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
WEB = os.path.join(ROOT, "app", "web")

TAB_IDS = ["general", "nav", "download", "network", "ai", "vision", "steward", "mcp", "plugin", "rules", "backup", "library"]



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def _read(name):
    with io.open(os.path.join(WEB, name), "r", encoding="utf-8") as f:
        return f.read()


class SettingsTabsStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _gx_web_js(WEB)
        cls.css = _read("app.css")
        cls.html = _read("index.html")
        # openSettingsModal 函数体（从函数头到下一个顶层函数 loadBackupList 之前）
        i0 = cls.js.index("function openSettingsModal() {")
        i1 = cls.js.index("async function loadBackupList()", i0)
        cls.fn = cls.js[i0:i1]
        cls.panes = {}
        for m in re.finditer(r"  const (pane[A-Z]\w*) = `\n", cls.fn):
            name = m.group(1)
            mm = re.search(r"\n\s*`;", cls.fn[m.end():])
            end = m.end() + mm.start()
            cls.panes[name] = cls.fn[m.end():end]

    # ---------- A ----------
    def test_a1_set_tabs_ten_groups(self):
        m = re.search(r"const SET_TABS = \[(.*?)\n\];", self.js, re.S)
        self.assertIsNotNone(m, "SET_TABS 定义缺失")
        body = m.group(1)
        ids = re.findall(r"id: '([a-z]+)'", body)
        self.assertEqual(ids, TAB_IDS, "SET_TABS 分组 id 与顺序应为 12 组：%r" % (ids,))
        rows = re.findall(r"\{ id: '[a-z]+', label: '([^']+)', icon: '([^']+)', title: '([^']+)', sub: '([^']+)' \}", body)
        self.assertEqual(len(rows), 12, "SET_TABS 每行都应含 label / icon / title / sub：%d" % len(rows))
        symbols = set(re.findall(r'<symbol id="(i-[a-z0-9-]+)"', self.html))
        for label, icon, title, sub in rows:
            self.assertTrue(label.strip() and title.strip() and sub.strip(), "组 %s 文案为空" % label)
            self.assertIn(icon, symbols, "图标 #%s 不在 index.html 的 SVG sprite 里" % icon)

    def test_a2_settings_tab_state_declared_before_fn(self):
        self.assertIn("let settingsTab = 'general';", self.js)
        self.assertLess(self.js.index("let settingsTab = 'general';"), self.js.index("function openSettingsModal() {"))
        self.assertIn("SET_TABS.some(t => t.id === settingsTab) ? settingsTab : 'general'", self.fn)
        self.assertIn("settingsTab = id;", self.fn)

    # ---------- B ----------
    def test_b1_two_column_markup(self):
        for token in ['modal(`<div class="cfg-2col">', '<aside class="cfg-nav">', '<div class="cfg-nav-title">偏好设置</div>',
                      'class="cfg-main"', 'class="cfg-head"', 'id="setTitle"', 'id="setSub"', 'class="cfg-x"',
                      'id="setPanes"', 'class="cfg-foot"', "`, 'set-modal');"]:
            self.assertIn(token, self.fn, "缺少两栏结构片段：%s" % token)
        self.assertIn('data-set-tab="${t.id}"', self.fn)
        self.assertIn('data-set-pane="${t.id}"', self.fn)
        self.assertIn('role="tablist"', self.fn)
        self.assertIn('role="tabpanel"', self.fn)
        self.assertIn('role="tab"', self.fn)

    def test_b2_ten_pane_vars_non_empty(self):
        expect = {
            "paneGeneral": ["setZoom"],
            "paneDownload": ["dlSettingsFormHtml('set')"],
            "paneNetwork": ["swOutbound"],
            "paneAi": ["aiEnabled", "aiSave", "aiTest"],
            "paneVision": ["visionEnabled", "visionSave", "aiVisionTest"],
            "paneSteward": ["stewardAiEnabled", "stewardAiSave", "stewardAiTest"],
            "paneMcp": ["mcpSetRoot", "mcpSetConnect", "mcpSetDisconnect"],
            "panePlugin": ["pairGen", "devList"],
            "paneRules": ["ruleMgr", "ruleCount"],
            "paneBackup": ["bkRun", "bkVerify"],
            "paneLibrary": ["nlSave"],
        }
        for name, tokens in expect.items():
            self.assertIn(name, self.panes, "缺少 pane 变量：%s" % name)
            body = self.panes[name]
            # paneDownload 的主体由 dlSettingsFormHtml('set') 生成，源码里只有这一行调用
            self.assertGreater(len(body.strip()), 10 if name == "paneDownload" else 60, "%s 内容过少" % name)
            for t in tokens:
                self.assertIn(t, body, "%s 缺少 %s" % (name, t))
        self.assertEqual(len(self.panes), 11, "11 个模板字面量 pane + paneNav（v0.39 由 navPaneHtml() 生成）")

    def test_b2b_nav_pane_delegates_to_builder(self):
        # v0.39.0：导航设置面板由 navPaneHtml() 生成（含 15 个入口的睁眼/闭眼行与快捷启动表单）
        self.assertIn("const paneNav = navPaneHtml();", self.fn)
        self.assertIn("function navPaneHtml()", self.js)
        for token in ("navEyeList", "navScList", "navNewName", "navNewCmd", "navNewAdd", "data-nav-eye="):
            self.assertIn(token, self.js, "navPaneHtml 缺少 %s" % token)

    def test_b3_panes_mapping_complete(self):
        m = re.search(r"const panes = \{([^}]+)\};", self.fn)
        self.assertIsNotNone(m, "panes 映射缺失")
        pairs = dict(re.findall(r"(\w+): (pane\w+)", m.group(1)))
        self.assertEqual(sorted(pairs.keys()), sorted(TAB_IDS))
        expect_map = {
            "general": "paneGeneral", "download": "paneDownload", "network": "paneNetwork", "ai": "paneAi",
            "vision": "paneVision", "steward": "paneSteward", "plugin": "panePlugin", "rules": "paneRules",
            "backup": "paneBackup", "library": "paneLibrary", "nav": "paneNav", "mcp": "paneMcp",
        }
        self.assertEqual(pairs, expect_map)

    def test_b4_single_section_groups_have_no_duplicate_h3(self):
        for name in ("paneGeneral", "paneDownload", "paneNetwork", "paneAi", "paneVision", "paneSteward", "panePlugin", "paneRules"):
            self.assertNotIn("<h3>", self.panes[name], "%s 不应再有 h3（组名已由右侧面板头部显示）" % name)
        for name in ("paneBackup", "paneLibrary"):
            self.assertEqual(self.panes[name].count("<h3>"), 2, "%s 应保留两个组内小节标题" % name)
            self.assertEqual(self.panes[name].count("<hr>"), 1, "%s 两个小节之间应有 1 条 <hr>" % name)

    # ---------- C ----------
    def test_c1_all_controls_preserved(self):
        ids = ["setZoom", "swOutbound", "aiEnabled", "aiProvider", "aiModel", "aiModelCustom", "aiBase", "aiKey",
               "aiSave", "aiTest", "aiTestOut", "visionEnabled", "visionBase", "visionModel", "visionModelCustom",
               "visionTimeout", "visionWriter", "visionSave", "aiVisionTest", "visionTestOut", "stewardAiEnabled",
               "stewardAiProvider", "stewardAiModel", "stewardAiBase", "stewardAiKey", "stewardAiBudget",
               "stewardAiSave", "stewardAiTest", "stewardAiTestOut", "pairGen", "pairOut", "devCount", "devList",
               "ruleMgr", "ruleCount", "bkRun", "bkVerify", "bkOut", "kpScope", "kpConflict", "kpSens", "kpExport",
               "kpFile", "kpDry", "kpImport", "nlName", "nlDesc", "nlMode", "nlSave"]
        for cid in ids:
            self.assertIn('id="%s"' % cid, self.fn, "设置控件丢失：%s" % cid)
        # 依赖当前库模式二选一的按钮（模板三元表达式里）
        self.assertIn("egToSens", self.fn)
        self.assertIn("egToStd", self.fn)
        self.assertIn("egReason", self.fn)
        self.assertIn("egConfirm", self.fn)

    def test_c2_download_settings_contract_kept(self):
        self.assertIn("dlSettingsFormHtml('set')", self.fn)
        self.assertIn("bindDlSettings($('#modalRoot'), 'set')", self.fn)
        self.assertIn("openDownloadSettingsModal", self.js)  # 附件区齿轮入口不受影响

    def test_c3_bindings_still_after_modal(self):
        # 所有原绑定仍紧跟 modal(...) 调用之后（同一函数作用域内）
        for token in ["$('#setZoom').onchange", "if ($('#aiSave'))", "if ($('#stewardAiSave'))",
                      "if ($('#visionSave'))", "bindDlSettings($('#modalRoot'), 'set')", "bindPluginSettings();",
                      "bindRuleManager();", "if ($('#swOutbound'))", "$('#nlSave').onclick"]:
            self.assertIn(token, self.fn, "绑定缺失：%s" % token)
        # modal(...) 必须在这些绑定之前
        self.assertLess(self.fn.index("`, 'set-modal');"), self.fn.index("$('#setZoom').onchange"))

    # ---------- D ----------
    def test_d1_tab_switch_behavior_contract(self):
        sw = self.fn[self.fn.index("const setActiveTab = id => {"):self.fn.index("document.querySelectorAll('#modalRoot .cfg-nav-item').forEach(b => { b.onclick")]
        self.assertIn("if (!panes[id]) return;", sw)
        self.assertIn("b.classList.toggle('active', on);", sw)
        self.assertIn("b.setAttribute('aria-selected', on ? 'true' : 'false');", sw)
        self.assertIn("p.hidden = p.dataset.setPane !== id;", sw)
        self.assertIn("tt.textContent = t.title;", sw)
        self.assertIn("sb.textContent = t.sub || '';", sw)
        self.assertIn("ps.scrollTop = 0;", sw)
        self.assertNotIn("innerHTML", sw, "切换只改 hidden / 文本，不应重建 components")

    def test_d2_save_rerender_keeps_tab(self):
        # 保存成功后重新打开设置弹窗会按 settingsTab 停在原分组
        self.assertIn("const active = SET_TABS.some(t => t.id === settingsTab) ? settingsTab : 'general';", self.fn)
        self.assertIn("t.id === active ? ' active' : ''", self.fn)
        self.assertIn("t.id === active ? '' : ' hidden'", self.fn)

    # ---------- E ----------
    def test_e1_no_stale_direction_words(self):
        body = self.fn[self.fn.index("const paneGeneral = `"):self.fn.index("const active = SET_TABS.some")]
        self.assertNotIn("上方", body, "分组后旧方位词「上方」已失效，应改成页签名")
        self.assertNotIn("上面的", body, "分组后旧方位词「上面的」已失效，应改成页签名")

    def test_e2_rule_count_inside_pane_rules(self):
        self.assertIn('id="ruleCount"', self.panes["paneRules"])
        self.assertNotIn('id="ruleCount"', self.fn[:self.fn.index("const paneGeneral = `")], "#ruleCount 不应放在会随切换重写的头部")
        self.assertIn('class="cfg-lead"', self.panes["paneRules"])

    def test_e3_cross_tab_references_use_tab_names(self):
        self.assertIn("「网络与出站」", self.panes["panePlugin"])
        self.assertIn("「网络与出站」", self.panes["paneLibrary"])
        self.assertIn("「AI 智能分析」", self.panes["paneVision"])
        self.assertIn("「AI 智能分析」「视觉模型」", self.panes["paneSteward"])

    # ---------- F ----------
    def test_f1_css_two_column_and_active_style(self):
        for token in [".modal-mask>.modal.set-modal{", ".modal.set-modal .cfg-2col{", ".modal.set-modal .cfg-nav{",
                      ".modal.set-modal .cfg-nav-item.active{", ".modal.set-modal .cfg-main{",
                      ".modal.set-modal .cfg-panes{", ".modal.set-modal .cfg-foot{", "@media (max-width:760px){"]:
            self.assertIn(token, self.css, "缺少样式：%s" % token)
        seg = self.css[self.css.index("v0.38.0 设置弹窗"):]
        self.assertIn("flex:0 0 206px", seg)
        self.assertIn("height:min(78vh,720px)", seg)
        self.assertIn("overflow-y:auto", seg)

    def test_f2_static_assets_no_store(self):
        app_py = io.open(os.path.join(ROOT, "app", "server", "app.py"), "r", encoding="utf-8").read()
        self.assertIn('"Cache-Control": "no-store"', app_py, "静态资源必须 no-store，改了 app.js / app.css 才能立刻生效")
        self.assertIn('/app.css?v=', self.html)
        self.assertIn('/app.js?v=', self.html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
