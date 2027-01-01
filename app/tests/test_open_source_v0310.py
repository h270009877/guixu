# -*- coding: utf-8 -*-
"""v0.31.0 开源准备 / 第三方版权声明 / 离线使用手册 / 开发者信息 回归测试。

运行：app/.venv/Scripts/python app/tests/test_open_source_v0310.py
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SERVER)

DEV = "jimmy-白石"
DEV_URL = "https://github.com/h270009877/"
REPO_URL = "https://github.com/h270009877/guixu"
PASS, FAIL = [], []


def check(name, ok, extra=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(extra)[:300]))


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def test_license_and_notices():
    print("\n[1] 许可证 / NOTICE / 第三方清单")
    lic = read(os.path.join(ROOT, "LICENSE"))
    check("A1 LICENSE 含开发者 jimmy-白石、主页与仓库地址",
          DEV in lic and DEV_URL in lic and REPO_URL in lic, lic[:120])
    check("A2 LICENSE 保留离线个人使用与商业书面许可条款",
          "离线个人使用" in lic and "商业" in lic and "书面许可" in lic)
    notice = read(os.path.join(ROOT, "NOTICE"))
    check("A3 NOTICE 含开发者、版权年份与第三方声明摘要",
          DEV in notice and "Copyright (c) 2026-2027 jimmy-白石" in notice and "THIRD_PARTY_NOTICES.md" in notice)
    tpn = read(os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"))
    need = ["simple-mind-map", "Copyright (c) 2021-2023 The MindMap Team", "MIT",
            "book-to-skill", "Copyright (c) 2025 virgiliojr94",
            "AI-reads-books-page-by-page", "Copyright (c) 2025 echohive",
            "bookleme", "Copyright (c) 2026 BookLeme contributors",
            "LORE", "Copyright (c) 2026 Jatin Roopchandani",
            "FastAPI", "RapidOCR", "Apache-2.0", "Electron"]
    miss = [k for k in need if k not in tpn]
    check("A4 THIRD_PARTY_NOTICES 列全 5 个 GitHub 来源 + 主要运行时依赖", not miss, miss)
    check("A5 THIRD_PARTY_NOTICES 明确不含 GPL/AGPL 组件",
          "AGPL" in tpn and ("不包含 GPL" in tpn or "未收录" in tpn))
    vnotice = read(os.path.join(WEB, "vendor", "simple-mind-map", "NOTICE.md"))
    vlic = read(os.path.join(WEB, "vendor", "simple-mind-map", "LICENSE"))
    check("A6 simple-mind-map 原样保留 LICENSE（MIT + 版权行）与 NOTICE",
          "MIT License" in vlic and "Copyright (c) 2021-2023 The MindMap Team" in vlic
          and "https://github.com/wanglin2/mind-map" in vnotice)
    om = read(os.path.join(WEB, "office-mind.js"))
    check("A7 office-mind.js 头部写明 simple-mind-map 来源、MIT 与版权",
          "simple-mind-map" in om and "Copyright (c) 2021-2023 The MindMap Team" in om
          and "https://github.com/wanglin2/mind-map" in om and "MIT" in om)
    # books-kb：4 份技能 frontmatter + 许可证原文 + 引擎说明
    skills = {
        "book-to-skill": ("virgiliojr94/book-to-skill", "Copyright (c) 2025 virgiliojr94", "MIT-book-to-skill.txt"),
        "page-reader": ("echohive42/AI-reads-books-page-by-page", "Copyright (c) 2025 echohive", "MIT-AI-reads-books-page-by-page.txt"),
        "faithful-verify": ("bookleme/bookleme", "Copyright (c) 2026 BookLeme contributors", "MIT-bookleme.txt"),
        "cited-qa": ("Jatin-Roopchandani/LORE", "Copyright (c) 2026 Jatin Roopchandani", "MIT-LORE.txt"),
    }
    bad = []
    for name, (up, cr, licfile) in skills.items():
        p = os.path.join(ROOT, "plugins", "books-kb", "skills", name, "SKILL.md")
        s = read(p)
        lp = os.path.join(ROOT, "plugins", "books-kb", "LICENSES", licfile)
        if not ("upstream:" in s and up in s and "license:" in s and "MIT" in s
                and "copyright:" in s and cr in s and "## 版权与许可" in s and os.path.isfile(lp)
                and "Permission is hereby granted" in read(lp)):
            bad.append(name)
    check("A8 books-kb 四份技能：frontmatter 版权/许可 + 正文版权段 + 许可证原文齐全",
          not bad and os.path.isfile(os.path.join(ROOT, "plugins", "books-kb", "LICENSES", "UPSTREAM.md")), bad)
    eng = read(os.path.join(ROOT, "plugins", "books-kb", "engine", "books_kb.py"))
    check("A9 books-kb 引擎注明四个上游的版权与 MIT",
          all(k in eng for k in ("Copyright (c) 2025 virgiliojr94", "Copyright (c) 2025 echohive",
                                 "Copyright (c) 2026 BookLeme contributors", "Copyright (c) 2026 Jatin Roopchandani")))
    req = read(os.path.join(ROOT, "app", "requirements.txt"))
    check("A10 requirements.txt 指向第三方清单并注明宽松许可",
          "THIRD_PARTY_NOTICES.md" in req and "MIT" in req and "Apache-2.0" in req)


def test_repo_hygiene():
    print("\n[2] 仓库规范化文件与工具")
    for fn in ("CONTRIBUTING.md", "CHANGELOG.md", ".editorconfig", "docs/README.md",
               "docs/ARCHITECTURE.md", "docs/manual/使用手册.md", "tools/build_manual.py",
               "tools/check_headers.py"):
        check("B1 存在 %s" % fn, os.path.isfile(os.path.join(ROOT, fn)), fn)
    readme = read(os.path.join(ROOT, "README.md"))
    check("B2 README 含开发者信息、仓库/主页链接、手册与第三方清单入口",
          DEV in readme and DEV_URL in readme and "docs/manual/使用手册.md" in readme
          and "THIRD_PARTY_NOTICES.md" in readme and "CONTRIBUTING.md" in readme)
    for fn in ("app/server/core.py", "app/server/services/reader.py", "app/web/app.js",
               "app/web/modules/settings.js", "归墟桌面端/main.js", "tools/check_headers.py"):
        txt = read(os.path.join(ROOT, fn))
        ok = ("SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0" in txt
              and "Copyright (c) 2026-2027 jimmy-白石" in txt)
        check("B3 源码版权头：%s" % fn, ok)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "check_headers.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("B4 tools/check_headers.py --check 通过", r.returncode == 0, (r.stdout or r.stderr)[-200:])
    gignore = read(os.path.join(ROOT, ".gitignore"))
    check("B5 .gitignore 排除运行数据 故障记录/ 与临时目录", "故障记录/" in gignore and ".tmp_split/" in gignore)
    wf = read(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
    check("B6 CI 增加使用手册同步与版权头检查步骤",
          "tools/build_manual.py --check" in wf and "tools/check_headers.py --check" in wf)
    gha = read(os.path.join(ROOT, ".github", "workflows", "ci.yml"))
    w = read(os.path.join(ROOT, "docs", "manual", "使用手册.md"))
    check("B7 使用手册覆盖主要功能章节与开发者信息",
          all(k in w for k in ("## 2. 安装与启动", "## 4. 知识库与条目管理", "## 6. 阅读室",
                               "## 8. AI 能力", "## 11. 设置中心", "## 12. 帮助与手册",
                               "## 16. 开源许可、第三方组件与开发者", DEV, DEV_URL, REPO_URL)))
    check("B8 使用手册声明第三方版权（simple-mind-map 与四个 MIT 上游）",
          all(k in w for k in ("simple-mind-map", "The MindMap Team", "virgiliojr94", "echohive",
                               "BookLeme contributors", "Jatin Roopchandani")))


def test_help_page_and_entry():
    print("\n[3] 离线使用手册与顶栏帮助入口")
    # 用生成器重新生成，确认 help.html 与源文件一致
    spec = importlib.util.spec_from_file_location("gx_build_manual", os.path.join(ROOT, "tools", "build_manual.py"))
    bm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bm)
    out = os.path.join(WEB, "help.html")
    check("C1 app/web/help.html 存在", os.path.isfile(out))
    html_text = read(out)
    check("C2 help.html 与生成器输出逐字一致（自动输出、无手改漂移）", html_text == bm.generate())
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_manual.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("C3 build_manual.py --check 通过", r.returncode == 0, (r.stdout or r.stderr)[-200:])
    ver = read(os.path.join(ROOT, "VERSION")).strip()
    check("C4 help.html 内嵌版本号、开发者、主页、仓库与许可",
          ver in html_text and DEV in html_text and DEV_URL in html_text
          and REPO_URL in html_text and "离线个人使用许可" in html_text)
    check("C5 help.html 为离线单文件：不含脚本、外链样式表或外链资源",
          "<script" not in html_text.lower() and 'rel="stylesheet"' not in html_text
          and "src=\"http" not in html_text and "@import" not in html_text
          and html_text.count("<h2 ") >= 14 and 'class="toc"' in html_text)
    check("C6 help.html 含章节锚点与目录链接",
          'id="sec-1"' in html_text and 'href="#sec-1"' in html_text and "目录" in html_text)
    # 页面入口
    idx = read(os.path.join(WEB, "index.html"))
    check("C7 顶栏新增「帮助」按钮与 #i-help 图标（位于设置按钮之前）",
          'id="btnHelp"' in idx and 'id="i-help"' in idx and 'title="帮助：打开使用手册（离线内置）"' in idx
          and idx.index('id="btnHelp"') < idx.index('id="btnSettingsTop"')
          and '<meta name="author" content="jimmy-白石">' in idx)
    app_js = read(os.path.join(WEB, "app.js"))
    check("C8 顶栏按钮绑定 openHelp（独立窗口打开 /help.html，固定窗口名复用）",
          "function openHelp()" in app_js and "window.open('/help.html', 'gxHelp'" in app_js
          and "$('#btnHelp').onclick = openHelp;" in app_js)
    settings_js = read(os.path.join(WEB, "modules", "settings.js"))
    foot = settings_js[settings_js.index('class="cfg-foot"'):settings_js.index("`, 'set-modal')")]
    check("C9 设置面板底部显示开发者 jimmy-白石、主页与使用手册链接",
          DEV in foot and DEV_URL in foot and 'href="/help.html"' in foot and "使用手册" in foot, foot[:200])
    css = read(os.path.join(WEB, "app.css"))
    check("C10 设置底部开发者信息样式已定义", ".cfg-foot-dev" in css and ".cfg-foot-dev a" in css)


def test_desktop_and_exe_meta():
    print("\n[4] 桌面端关于 / 托盘 / EXE 元数据")
    pkg = json.loads(read(os.path.join(ROOT, "归墟桌面端", "package.json")))
    check("D1 桌面端 package.json：author / copyright / homepage / productName / license",
          pkg.get("author") == "%s (%s)" % (DEV, DEV_URL)
          and pkg.get("copyright") == "Copyright (c) 2026-2027 jimmy-白石"
          and pkg.get("homepage") == REPO_URL and pkg.get("productName") == "归墟"
          and pkg.get("license") == "SEE LICENSE IN ../LICENSE", pkg)
    pet = json.loads(read(os.path.join(ROOT, "卷灵桌面管家", "package.json")))
    check("D2 卷灵桌面管家 package.json 同步开发者与许可元数据",
          DEV in str(pet.get("author")) and pet.get("homepage") == REPO_URL
          and "jimmy-白石" in str(pet.get("copyright")) and "SEE LICENSE" in str(pet.get("license")), pet)
    main_js = read(os.path.join(ROOT, "归墟桌面端", "main.js"))
    about = main_js[main_js.index("function showAbout()"):main_js.index("function openDataFolder()")]
    check("D3 托盘/应用菜单「关于归墟」展示开发者与主页",
          "开发者：" in about and "DEV_NAME" in about and "DEV_URL" in about and "HOMEPAGE" in about
          and "const DEV_NAME = 'jimmy-白石';" in main_js and "const DEV_URL = 'https://github.com/h270009877/';" in main_js)
    check("D4 setAboutPanelOptions 写入应用名/版本/版权/作者/网站",
          "setAboutPanelOptions({" in main_js and "authors: [DEV_NAME]" in main_js
          and "copyright: '© ' + COPYRIGHT" in main_js and "website: HOMEPAGE" in main_js)
    check("D5 帮助窗口复用同一子窗口，菜单与托盘均提供「使用手册」入口",
          "function openHelpWindow()" in main_js and "let helpWin = null;" in main_js
          and main_js.count("{ label: '使用手册', click: openHelpWindow }") >= 2
          and "if (/\\/help\\.html(?:[?#]|$)/.test(u)) openHelpWindow();" in main_js)
    node = os.environ.get("GX_NODE") or shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", os.path.join(ROOT, "归墟桌面端", "main.js")],
                           capture_output=True, text=True, timeout=30)
        check("D6 归墟桌面端 main.js 语法通过 node --check", r.returncode == 0, (r.stderr or "")[:200])
    else:
        print("SKIP D6 本机无 node")
    win = (pkg.get("build") or {}).get("win") or {}
    ver = read(os.path.join(ROOT, "VERSION")).strip()
    check("D7 EXE 版权栏元数据：build.win 的 legalCopyright / companyName / 版本",
          DEV in str(win.get("legalCopyright")) and DEV_URL in str(win.get("legalCopyright"))
          and win.get("companyName") == DEV and win.get("fileVersion") == ver
          and win.get("productVersion") == ver, win)
    tool = os.path.join(ROOT, "tools", "set_exe_version.py")
    txt = read(tool)
    check("D8 存在 tools/set_exe_version.py：UTF-16 版本资源写入 + LegalCopyright 含开发者",
          "BeginUpdateResource" in txt and "build_version_resource" in txt
          and "LegalCopyright" in txt and DEV in txt and "LegalCopyright" in txt
          and "def check_one" in txt and "--check" in txt)
    spec2 = importlib.util.spec_from_file_location("gx_set_exe_version", tool)
    sev = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(sev)
    blob = sev.build_version_resource(ver)
    check("D9 生成的 VS_VERSION_INFO 资源为合法块（长度自洽、UTF-16 中文版权串）",
          len(blob) > 200 and int.from_bytes(blob[:2], "little") == len(blob)
          and "VS_VERSION_INFO".encode("utf-16-le") in blob
          and DEV.encode("utf-16-le") in blob and "LegalCopyright".encode("utf-16-le") in blob)


def test_help_endpoint():
    print("\n[5] 服务端静态提供 /help.html")
    from fastapi.testclient import TestClient  # noqa: E402
    from app import create_app  # noqa: E402
    from config import RuntimeConfig  # noqa: E402
    from core import Core  # noqa: E402

    tmp = tempfile.mkdtemp(prefix="gx_help_")
    try:
        core = Core(tmp)
        app = create_app(core, RuntimeConfig())
        client = TestClient(app, base_url="http://127.0.0.1")
        r = client.get("/help.html")
        check("E1 GET /help.html 返回 200 且为 HTML",
              r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html")
              and "归墟使用手册" in r.text, r.status_code)
        check("E2 响应带 CSP 且允许同源内联样式、禁止外部脚本",
              "default-src 'self'" in r.headers.get("content-security-policy", "")
              and "script-src 'self'" in r.headers.get("content-security-policy", ""))
        check("E3 静态手册 no-store 且可离线打开（不依赖 API 登录）",
              r.headers.get("cache-control") == "no-store")
        core.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    test_license_and_notices()
    test_repo_hygiene()
    test_help_page_and_entry()
    test_desktop_and_exe_meta()
    test_help_endpoint()
    print("\n==== %d 项：通过 %d，失败 %d ====" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    check("全部通过", not FAIL, FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
