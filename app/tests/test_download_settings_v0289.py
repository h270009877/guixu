# -*- coding: utf-8 -*-
"""v0.28.9 回归：下载文件设置（全局参数）+ 附件「全部下载」+ 设置页同款入口。

用法（在 归墟/ 目录）：
    ./.venv/Scripts/python.exe app/tests/test_download_settings_v0289.py

覆盖：
  静态契约：附件区标题行含「全部下载」「下载设置 ⚙」（右侧附件模块 + 窄屏正文底部附件条）；
           设置弹窗与附件区齿轮弹窗共用 dlSettingsFormHtml / bindDlSettings 同一套表单；
           CSS（.tf-head / .tf-act / .df-all / .dl-dir-row / tabbed 下仅隐藏「附件：」文字、按钮仍在）；
           桌面端 preload（setDownloadPrefs / chooseFolder）与主进程 will-download 按设置保存；
           静态资源版本 v=0.28.9、桌面端版本 0.28.9。
  后端：GET/PATCH /api/v1/settings 的 download_mode / download_dir / download_conflict / download_open
         校验（非法值 400 / 默认值 / 落盘持久化 / 写软件日志 download_config_update 不含密钥问题）；
       GET /api/v1/items/{id}/attachments.zip 打包全部白名单附件（排除非白名单与 assets 子目录）、
         Content-Disposition 文件名 = <标题>_附件.zip；无附件 404；不存在的条目 404。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import urllib.parse
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SERVER = os.path.join(ROOT, "app", "server")
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient   # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402


import os as _os
_ver = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "VERSION"), "r", encoding="utf-8").read().strip()


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


checks = []


def check(name, ok, extra=""):
    checks.append((name, bool(ok), str(extra)))
    print(("PASS " if ok else "FAIL ") + name + (f" -> {extra}" if extra and not ok else ""))


def summary():
    failed = [x[0] for x in checks if not x[1]]
    print(f"==== {len(checks)} 项：通过 {len(checks) - len(failed)}，失败 {len(failed)} ====")
    for n in failed:
        print("  FAILED:", n)
    return 1 if failed else 0


def main():
    web = os.path.join(ROOT, "app", "web")
    desk = os.path.join(ROOT, "归墟桌面端")
    idx = open(os.path.join(web, "index.html"), encoding="utf-8").read()
    js = _web_js()
    css = open(os.path.join(web, "app.css"), encoding="utf-8").read()
    preload = open(os.path.join(desk, "preload.js"), encoding="utf-8").read()
    dmain = open(os.path.join(desk, "main.js"), encoding="utf-8").read()
    pkg = json.load(open(os.path.join(desk, "package.json"), encoding="utf-8"))

    # ---------- A 前端静态 ----------
    check("A1 首页静态资源版本升到 v=0.28.9（app.css / app.js）",
          'href="/app.css?v=' + _ver + '"' in idx and 'src="/app.js?v=' + _ver + '"' in idx, "")
    check("A2 附件标题行：tfHeadHtml 生成「附件：」+「全部下载」+「下载设置 ⚙」（data-att-act=all / settings；空附件不显示全部下载）",
          all(k in js for k in ("function tfHeadHtml", "tf-head", "tf-acts", "data-att-act=\"all\"", "data-att-act=\"settings\"",
                                "全部下载", "下载文件设置（全局参数）", "hasFiles ?", "#i-settings"))
          and "sideFilesHtml(it)" in js and "tfHeadHtml(false)" in js and "tfHeadHtml(true)" in js, "")
    check("A3 sideFilesHtml 使用 tfHeadHtml(true) 且不再有旧的内联 tf-lb 行",
          "tfHeadHtml(true) + '<ol class=\"tf-list\">'" in js
          and "'<div class=\"toc-files\"><div class=\"tf-lb\">附件：</div>" not in js, "")
    check("A4 窄屏正文底部附件条也加「全部下载」按钮（.df-all，data-att-act=all）",
          'class="df-all" type="button" data-att-act="all"' in js and "全部下载</button></div>`" in js, "")
    check("A5 点击委托：bindLocalOpen 先处理 [data-att-act] → all=downloadAllAttachments / settings=openDownloadSettingsModal",
          all(k in js for k in ("const act = e.target.closest('[data-att-act]')",
                                "act.dataset.attAct === 'all'", "downloadAllAttachments(item)",
                                "act.dataset.attAct === 'settings'", "openDownloadSettingsModal()",
                                "e.preventDefault();")))
    check("A6 全部下载走 /items/{id}/attachments.zip（attAllHref + 打包提示 + 无附件提示）",
          all(k in js for k in ("function attAllHref", "'/attachments.zip'", "function downloadAllAttachments",
                                "正在打包下载全部附件", "这篇条目没有可下载的附件")))
    check("A7 下载文件设置（全局参数）共用表单：DL_DEFAULTS 四个参数 + dlSettingsFormHtml 三档控件 + 保存按钮",
          all(k in js for k in ("const DL_DEFAULTS = { download_mode: 'ask', download_dir: '', download_conflict: 'rename', download_open: false }",
                                "function dlSettingsFormHtml", "download_mode", "download_dir", "download_conflict", "download_open",
                                "每次下载时询问保存位置", "直接保存到指定文件夹", "自动重命名，保留两份", "覆盖已有同名文件",
                                "下载完成后打开所在文件夹", "保存下载设置", "全局参数", "浏览器自身的下载设置")))
    check("A8 两处入口：设置弹窗内嵌入 dlSettingsFormHtml('set') 并 bindDlSettings(…,'set')；附件区齿轮按钮打开 openDownloadSettingsModal（'dlm'）",
          "dlSettingsFormHtml('set')" in js and "bindDlSettings($('#modalRoot'), 'set')" in js
          and "function openDownloadSettingsModal" in js and "dlSettingsFormHtml('dlm')" in js
          and "bindDlSettings($('#modalRoot'), 'dlm')" in js
          and "title: '下载文件设置（全局参数）'" in js, "")  # v0.38.0：设置弹窗改左侧分组导航，组名改由右侧面板头部（SET_TABS.title）显示
    check("A9 保存后 PATCH /settings 并更新 state.settings + 同步桌面端 + 提示；选择文件夹调用 guixuDesktop.chooseFolder；非桌面隐藏选文件夹按钮",
          all(k in js for k in ("api('/settings', { method: 'PATCH', body: JSON.stringify(patch) })", "下载设置已保存（全局生效）",
                                "window.guixuDesktop.chooseFolder()", "pick.hidden = !hasBridge",
                                "function syncDesktopDownloadPrefs", "setDownloadPrefs", "syncDesktopDownloadPrefs();   /* v0.28.9",
                                "syncDesktopDownloadPrefs();")))
    check("A10 日志动作映射包含 download_config_update（下载文件设置）",
          "download_config_update: '下载文件设置'" in js)
    check("A11 样式：.tf-head / .tf-acts / .tf-act / .df-all / .dl-dir-row；tabbed 模式只隐藏「附件：」文字，保留全部下载与设置按钮",
          all(k in css for k in (".tf-head{", ".tf-acts{", ".tf-act{", ".tf-act:hover{", ".tf-act-set{", ".df-all{",
                                 ".dl-set .field{", ".dl-dir-row{", ".md-toc.is-tabbed .tf-head .tf-lb{display:none}"))
          and ".md-toc.is-tabbed .tf-lb{display:none}" not in css, "")
    check("A12 measureSideToc 改用 .tf-head 测附件模块自然高度（标题行含按钮后高度仍正确）",
          "toc.querySelector('.tf-head')" in js and "fhead.offsetHeight" in js)

    # ---------- B 桌面端静态 ----------
    check("B1 preload 暴露 setDownloadPrefs / chooseFolder（桥到 gx:download-prefs / gx:choose-folder）",
          "setDownloadPrefs: (prefs) => ipcRenderer.invoke('gx:download-prefs', prefs)" in preload
          and "chooseFolder: () => ipcRenderer.invoke('gx:choose-folder')" in preload)
    check("B2 主进程 whenReady 注册 session.defaultSession.on('will-download', …) → handleWillDownload(item)",
          "session.defaultSession.on('will-download', (_event, item) => handleWillDownload(item))" in dmain)
    check("B3 will-download 处理：folder 模式 setSavePath 到 download_dir（留空=系统下载文件夹）+ mkdirSync；ask 模式保持默认另存为；重名 rename 自动加 (1)(2)… / overwrite 覆盖；done 完成后 showItemInFolder",
          all(k in dmain for k in ("function normalizeDlPrefs", "function dlTargetPath", "function handleWillDownload",
                                   "item.setSavePath(target)", "fs.mkdirSync(dir, { recursive: true })",
                                   "app.getPath('downloads')", "stem + ' (' + i + ')' + ext",
                                   "item.once('done'", "shell.showItemInFolder(saved)",
                                   "p.mode === 'folder'", "download → ask dialog")))
    check("B4 IPC：gx:download-prefs 归一化保存并打日志；gx:choose-folder 弹系统目录选择框（openDirectory + createDirectory）",
          all(k in dmain for k in ("ipcMain.handle('gx:download-prefs'", "dlPrefs = normalizeDlPrefs(prefs)",
                                   "ipcMain.handle('gx:choose-folder'", "'openDirectory', 'createDirectory'",
                                   "选择下载保存文件夹")))
    check("B5 桌面端版本 v0.28.9（package.json 与文件头）",
          str(pkg.get("version") or "") == _ver and "v0.28.9" in dmain and "v0.28.9" in preload, pkg.get("version"))

    # ---------- C 后端 ----------
    data = tempfile.mkdtemp(prefix="gx_dlset_test_")
    core = None
    try:
        core = Core(data)
        lib = core.create_library("下载设置测试库")
        core.switch_library(lib["library_id"])
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        d0 = c.get("/api/v1/settings").json()["settings"]
        check("C1 默认下载设置：ask / 空目录 / rename / 不打开文件夹",
              d0.get("download_mode") == "ask" and d0.get("download_dir") == ""
              and d0.get("download_conflict") == "rename" and d0.get("download_open") is False, d0)

        for bad, why in [
            ({"download_mode": "auto"}, "非法 download_mode"),
            ({"download_conflict": "skip"}, "非法 download_conflict"),
            ({"download_open": "yes"}, "download_open 非布尔"),
            ({"download_dir": "a" * 501}, "download_dir 超长"),
            ({"download_dir": "D:\\x\ny"}, "download_dir 含控制字符"),
            ({"download_dir": 123}, "download_dir 非字符串"),
            ({"download_xxx": 1}, "未知设置项"),
        ]:
            r = c.patch("/api/v1/settings", json=bad)
            check("C2 非法设置 400：" + why, r.status_code == 400, (r.status_code, r.text[:120]))

        r = c.patch("/api/v1/settings", json={
            "download_mode": "folder", "download_dir": "D:\\归墟下载", "download_conflict": "overwrite", "download_open": True,
        })
        s1 = (r.json() or {}).get("settings") or {}
        check("C3 PATCH 合法下载设置 200 且回传新值",
              r.status_code == 200 and s1.get("download_mode") == "folder" and s1.get("download_dir") == "D:\\归墟下载"
              and s1.get("download_conflict") == "overwrite" and s1.get("download_open") is True, (r.status_code, r.text[:200]))

        s2 = c.get("/api/v1/settings").json()["settings"]
        check("C4 GET 再读仍为保存后的值（落盘持久化）",
              s2.get("download_mode") == "folder" and s2.get("download_dir") == "D:\\归墟下载"
              and s2.get("download_conflict") == "overwrite" and s2.get("download_open") is True, s2)
        disk = json.load(open(core.settings_path, encoding="utf-8"))
        check("C5 设置文件包含 download_* 四项",
              all(k in disk for k in ("download_mode", "download_dir", "download_conflict", "download_open")), list(disk.keys()))

        logs = core.logs(limit=20)
        dl_log = [e for e in logs if e.get("action") == "download_config_update"]
        check("C6 软件日志记 download_config_update（动作名 + 变更项）",
              bool(dl_log) and "download_mode" in (dl_log[0].get("summary") or ""), logs[:2])

        # 改回默认（ask / rename / 不打开），确认幂等 & 空改动也能正常回包
        r = c.patch("/api/v1/settings", json={"download_mode": "ask", "download_conflict": "rename", "download_open": False, "download_dir": ""})
        check("C7 改回默认成功", r.status_code == 200 and r.json()["settings"]["download_mode"] == "ask", r.text[:160])

        # ---------- D 全部下载 ZIP ----------
        title = "打包测试条目"
        r = c.post("/api/v1/items", json={"title": title, "body": "# 打包测试\n\n正文。\n", "category": "测试", "topic": "附件"})
        it = (r.json() or {}).get("item") or {}
        iid = it.get("id", "")
        check("D0 创建条目 201", r.status_code == 201 and bool(iid), r.text[:200])
        folder = core._path_of(iid)
        att = os.path.join(folder, "附件")
        os.makedirs(os.path.join(att, "assets"), exist_ok=True)
        files = {"说明.txt": "hello 说明\n".encode("utf-8"), "数据.csv": "a,b\n1,2\n".encode("utf-8"),
                 "图.png": b"\x89PNG\r\n\x1a\nfake"}
        for n, b in files.items():
            open(os.path.join(att, n), "wb").write(b)
        open(os.path.join(att, "assets", "正文图.png"), "wb").write(b"\x89PNG\r\n\x1a\nasset")
        open(os.path.join(att, "拒绝.exe"), "wb").write(b"MZ")

        r = c.get(f"/api/v1/items/{iid}/attachments.zip")
        ok_zip = r.status_code == 200 and "application/zip" in (r.headers.get("content-type") or "")
        check("D1 GET /items/{id}/attachments.zip → 200 application/zip", ok_zip, (r.status_code, r.headers.get("content-type")))
        cd = r.headers.get("content-disposition") or ""
        cd_name = urllib.parse.unquote(cd)
        check("D2 Content-Disposition 文件名 = <标题>_附件.zip 且为 attachment",
              "attachment" in cd and f"{title}_附件.zip" in cd_name, cd)
        names, contents = [], {}
        if ok_zip:
            zf = zipfile.ZipFile(io.BytesIO(r.content))
            names = sorted(zf.namelist())
            contents = {n: zf.read(n) for n in names}
        check("D3 ZIP 仅含白名单顶层附件（排除 assets 子目录与非白名单 .exe），按名称排序",
              names == sorted(files.keys()), names)
        check("D4 ZIP 内文件内容与磁盘一致",
              all(contents.get(n) == b for n, b in files.items()), list(contents.keys()))

        # 无附件条目 → 404
        r2 = c.post("/api/v1/items", json={"title": "无附件条目", "topic": "附件", "body": "# 空\n\n没有附件。\n"})
        eid = ((r2.json() or {}).get("item") or {}).get("id", "")
        check("D4b 无附件条目创建成功", r2.status_code == 201 and bool(eid), (r2.status_code, r2.text[:120]))
        r3 = c.get(f"/api/v1/items/{eid}/attachments.zip")
        check("D5 无附件的条目 → 404 not_found（提示没有可下载的附件）",
              r3.status_code == 404 and "没有可下载的附件" in r3.text, (r3.status_code, r3.text[:120]))

        r4 = c.get("/api/v1/items/not-exists-id/attachments.zip")
        check("D6 不存在的条目 → 404", r4.status_code == 404, (r4.status_code, r4.text[:120]))

        # 单个附件下载仍正常（未受新增路由影响）
        r5 = c.get(f"/api/v1/items/{iid}/file/附件/说明.txt")
        check("D7 单个附件下载路由未受影响（200 + 原内容）",
              r5.status_code == 200 and r5.content == files["说明.txt"], (r5.status_code, r5.text[:80]))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)

    return summary()


if __name__ == "__main__":
    sys.exit(main())
