# -*- coding: utf-8 -*-
"""v0.30.0 工程化回归：版本号统一 / 密钥 DPAPI 加密 / 前端 ES Module 拆分 / 许可证与 CI。

运行：app/.venv/Scripts/python app/tests/test_engineering_v0300.py
"""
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

import config  # noqa: E402
from core import Core  # noqa: E402
from services import secret_store  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, extra=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(extra)[:300]))


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def test_version():
    print("\n[1] 版本号单一来源")
    ver = read(os.path.join(ROOT, "VERSION")).strip()
    check("V1 VERSION 符合 主.次.修 格式", bool(re.match(r"^\d+\.\d+\.\d+$", ver)), ver)
    check("V2 config.APP_VERSION 与 VERSION 一致", config.APP_VERSION == ver, config.APP_VERSION)
    check("V3 SERVER_VERSION 跟随版本号", config.SERVER_VERSION == "Guixu/" + ver, config.SERVER_VERSION)
    pkg = json.loads(read(os.path.join(ROOT, "归墟桌面端", "package.json")))
    check("V4 桌面端 package.json 版本一致", pkg.get("version") == ver, pkg.get("version"))
    check("V5 Electron 依赖精确锁定（无 ^ / ~）", re.match(r"^\d+\.\d+\.\d+$", str(pkg.get("devDependencies", {}).get("electron", ""))), pkg.get("devDependencies"))
    idx = read(os.path.join(WEB, "index.html"))
    assets = all(('?v=%s"' % ver) in idx for _n in (1,)) and all(
        re.search(r'(?:href|src)="/%s\?v=%s"' % (re.escape(name), re.escape(ver)), idx)
        for name in ("app.css", "app.js", "fault-panel.css", "fault-panel.js"))
    check("V6 index.html 核心资源 ?v= 与版本号一致", bool(assets), "")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "bump_version.py"), "--check"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("V7 tools/bump_version.py --check 通过", r.returncode == 0, (r.stdout or r.stderr)[-200:])


def test_license():
    print("\n[2] 许可证与使用条款")
    lic = read(os.path.join(ROOT, "LICENSE"))
    check("L1 LICENSE 存在并声明离线个人使用", "离线个人使用" in lic and "个人" in lic)
    check("L2 明确商业使用需书面许可", "商业" in lic and "书面许可" in lic)
    check("L3 保留第三方开源依赖各自许可证的说明", "开源许可证" in lic)
    check("L4 无担保与责任限制声明", "现状" in lic and "不承担" in lic)


def test_secret_store():
    print("\n[3] 密钥保险箱（DPAPI / 降级）")
    plain = "sk-gx-test-0123456789abcdef"
    enc = secret_store.protect(plain)
    check("S1 空串保持空串", secret_store.protect("") == "" and secret_store.unprotect("") == "")
    check("S2 加密结果不是明文且带算法前缀", enc and plain not in enc and enc.startswith(("dpapi:", "plain:")), enc[:16])
    check("S3 解密往返一致", secret_store.unprotect(enc) == plain)
    if sys.platform == "win32" and os.environ.get("GX_SECRET_STORE", "").lower() != "plain":
        check("S4 Windows 下默认使用 DPAPI 密文", enc.startswith("dpapi:") and secret_store.backend() == "dpapi", enc[:12])
    check("S5 历史明文原样兼容读取", secret_store.unprotect("sk-legacy-plain") == "sk-legacy-plain")
    check("S6 篡改密文解不开时返回空串（不抛异常）", secret_store.unprotect("dpapi:AAAA") == "")
    check("S7 is_protected 仅识别 DPAPI 密文", secret_store.is_protected(enc) == enc.startswith("dpapi:"))

    tmp = tempfile.mkdtemp(prefix="gx-secret-")
    try:
        sdir = os.path.join(tmp, "设置")
        os.makedirs(sdir, exist_ok=True)
        spath = os.path.join(sdir, "设置.json")
        with open(spath, "w", encoding="utf-8") as f:
            json.dump({"ai_enabled": True, "ai_provider": "deepseek", "ai_model": "deepseek-chat",
                       "ai_api_key": plain, "steward_ai_api_key": plain + "-steward"}, f)
        core = Core(tmp)
        raw = json.loads(read(spath))
        check("S8 启动迁移：明文密钥字段被移除", "ai_api_key" not in raw and "steward_ai_api_key" not in raw, list(raw))
        check("S9 迁移后写入密文字段", str(raw.get("ai_api_key_enc", "")).startswith(("dpapi:", "plain:"))
              and str(raw.get("steward_ai_api_key_enc", "")).startswith(("dpapi:", "plain:")))
        check("S10 迁移不改值：内部仍能读回明文密钥",
              core.get_ai_config().get("ai_api_key") == plain
              and core.get_steward_ai_config().get("steward_ai_api_key") == plain + "-steward")
        pub = core.get_settings()
        check("S11 对外接口不泄露密钥（只给已设置 + 脱敏）",
              "ai_api_key" not in pub and pub["ai_api_key_set"] is True and plain not in json.dumps(pub, ensure_ascii=False))
        core.update_settings({"ai_api_key": "sk-new-000000000000"})
        raw2 = json.loads(read(spath))
        check("S12 保存设置后仍只落密文", "ai_api_key" not in raw2 and "sk-new-000000000000" not in read(spath)
              and core.get_ai_config().get("ai_api_key") == "sk-new-000000000000")
        core.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_frontend_modules():
    print("\n[4] 前端 ES Module 拆分")
    app_js = read(os.path.join(WEB, "app.js"))
    mods = ["detail.js", "settings.js", "attachments.js", "faults.js"]
    check("M1 modules 四个模块文件齐全", all(os.path.isfile(os.path.join(WEB, "modules", m)) for m in mods), mods)
    index = read(os.path.join(WEB, "index.html"))
    check("M2 index.html 以 type=module 加载 app.js", '<script type="module" src="/app.js?v=' in index)
    check("M3 app.js 顶部使用原生 import 引入四个模块",
          all(("'./modules/%s'" % m) in app_js for m in mods) and app_js.count("import * as __gx") == 4)
    check("M4 条目详情已移出入口（renderDetail / mdToHtml 在 detail.js）",
          "function renderDetail(" not in app_js and "function mdToHtml(" not in app_js
          and "function renderDetail(" in read(os.path.join(WEB, "modules", "detail.js"))
          and "function mdToHtml(" in read(os.path.join(WEB, "modules", "detail.js")))
    check("M5 设置中心已移出入口（openSettingsModal 在 settings.js）",
          "function openSettingsModal(" not in app_js
          and "function openSettingsModal(" in read(os.path.join(WEB, "modules", "settings.js")))
    att = read(os.path.join(WEB, "modules", "attachments.js"))
    check("M6 附件与下载设置已移出入口（下载/附件函数在 attachments.js）",
          "function dlSettingsFormHtml(" not in app_js and "function downloadAllAttachments(" not in app_js
          and "function dlSettingsFormHtml(" in att and "function downloadAllAttachments(" in att
          and "function tfHeadHtml(" in att)
    faults = read(os.path.join(WEB, "modules", "faults.js"))
    check("M7 故障面板桥接独立成 faults.js（GxFaultUi + 动作标签）",
          "GxFaultUi" in faults and "FAULT_ACTION_LABELS" in faults and "installFaultBridge" in faults
          and "installFaultBridge({ api, modal, closeModal, toast, state })" in app_js
          and "window.GxFaultUi =" not in app_js.replace("window.GxFaultUi = ui", ""))
    check("M8 全局桥接保留经典脚本兼容（Object.assign(window, ..., 四个命名空间)）",
          "Object.assign(window, own, __gxDetail, __gxAttachments, __gxSettings, __gxFaults);" in app_js)
    check("M9 模块对外导出齐全（三个大模块末尾统一 export {...}；faults.js 用具名 export）",
          all(re.search(r"export \{ [^}]+ \};", read(os.path.join(WEB, "modules", m))) for m in mods[:3])
          and "export const FAULT_ACTION_LABELS" in faults and "export function installFaultBridge" in faults)
    build = read(os.path.join(ROOT, "app", "tools", "build_frontend.py"))
    check("M10 构建脚本对 app.js 启用 --bundle 打包 ES Module", '"--bundle"' in build and '"--format=esm"' in build)
    # 语法检查（有 node 时）
    node = os.environ.get("GX_NODE") or shutil.which("node")
    if node:
        bad = []
        for f in [os.path.join(WEB, "app.js")] + [os.path.join(WEB, "modules", m) for m in mods]:
            if subprocess.run([node, "--check", f], capture_output=True).returncode != 0:
                bad.append(os.path.basename(f))
        check("M11 node --check 入口与四个模块语法通过", not bad, bad)


def test_ci_and_tools():
    print("\n[5] 工程质量工具链")
    ruff_toml = read(os.path.join(ROOT, "ruff.toml"))
    check("T1 ruff 配置固定目标版本与规则集", 'target-version = "py3' in ruff_toml and "select" in ruff_toml and "ignore" in ruff_toml)
    wf = os.path.join(ROOT, ".github", "workflows", "ci.yml")
    check("T2 存在 GitHub Actions 流水线", os.path.isfile(wf))
    if os.path.isfile(wf):
        w = read(wf)
        check("T3 流水线覆盖：版本检查 / ruff / JS 语法 / 构建前端 / 统一测试 / 报告上传",
              all(k in w for k in ("bump_version.py --check", "ruff check", "check_js.py", "build_frontend.py", "run_tests.py", "upload-artifact")))
    runner = os.path.join(ROOT, "tools", "run_tests.py")
    check("T4 统一测试入口存在且可列出测试", os.path.isfile(runner)
          and subprocess.run([sys.executable, runner, "--list", "-k", "test_engineering_v0300"], capture_output=True).returncode == 0)
    check("T5 JS 语法检查脚本存在", os.path.isfile(os.path.join(ROOT, "tools", "check_js.py")))
    gitignore = read(os.path.join(ROOT, ".gitignore"))
    check("T6 .gitignore 排除大体积目录与构建产物",
          all(k in gitignore for k in ("node_modules/", "发布/", "第三方工具/", "app/web/dist/", "data/")))


def main():
    test_version()
    test_license()
    test_secret_store()
    test_frontend_modules()
    test_ci_and_tools()
    print("\n==== %d 项：通过 %d，失败 %d ====" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    check("全部通过", not FAIL, FAIL)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
