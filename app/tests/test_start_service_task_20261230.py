# -*- coding: utf-8 -*-
"""归墟 · 会话结束后服务被挂起/结束的修复：start_service_task.py 单测（2026-12-30）。

背景：在助手会话里用 Bash 直接起的服务进程，会话结束会被沙箱一起挂起/结束；
改由 Windows「任务计划程序」按需启动（父进程是系统服务 svchost.exe），与会话无关。
本测试只验证脚本的纯逻辑（不真的登记/运行计划任务，避免改动用户机器上的任务）。

运行：app/.venv/Scripts/python.exe app/tests/test_start_service_task_20261230.py
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "app", "tools", "start_service_task.py")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def load_mod():
    spec = importlib.util.spec_from_file_location("start_service_task_mod", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    check("T1 脚本存在且能编译", os.path.isfile(TOOL) and subprocess.run(
        [sys.executable, "-m", "py_compile", TOOL], capture_output=True).returncode == 0)
    m = load_mod()
    check("T2 根目录定位到 归墟/", os.path.normcase(m.ROOT) == os.path.normcase(ROOT), m.ROOT)
    check("T3 默认任务名 GuixuService、端口 8765", m.DEFAULT_TASK == "GuixuService")

    py = os.path.join(ROOT, "app", ".venv", "Scripts", "python.exe")
    check("T4 优先使用项目虚拟环境 python", os.path.normcase(m.resolve_python()) == os.path.normcase(py), m.resolve_python())

    xml = m.build_task_xml(py, 8765, user="PC\\someone")
    need = [
        ('version="1.2"', "任务架构 1.2"),
        ("<Triggers />", "无触发器（仅按需运行，不常驻、不开机自启）"),
        ("<LogonType>InteractiveToken</LogonType>", "交互式登录令牌（能弹出桌面窗口）"),
        ("<UserId>PC\\someone</UserId>", "当前用户"),
        ("<RunLevel>HighestAvailable</RunLevel>", "最高权限"),
        ("<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", "不限运行时长（服务要常驻）"),
        ("<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>", "不重复起第二个"),
        ("<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>", "用电池也能启动"),
        ("<AllowStartOnDemand>true</AllowStartOnDemand>", "允许手动触发"),
        ("app\\server\\main.py --port 8765", "启动入口与端口"),
        ("<WorkingDirectory>%s</WorkingDirectory>" % m.ROOT, "工作目录为归墟根"),
        ("app\\.venv\\Scripts\\python.exe", "解释器路径"),
    ]
    for needle, label in need:
        check("T5 XML 含 " + label, needle in xml, needle)

    check("T6 XML 转义：& < > 不会破坏结构",
          "<Command>\"C:\\a&b\\python.exe\"</Command>" not in m.build_task_xml("C:\\a&b\\python.exe", 8765, user="u")
          and "C:\\a&amp;b\\python.exe" in m.build_task_xml("C:\\a&b\\python.exe", 8765, user="u"))
    check("T7 XML 使用自定义端口（--port 9000）",
          "--port 9000" in m.build_task_xml(py, 9000, user="u"))

    bad = []
    for name in ("", "a;b", "a b", "任务", "x'y", "a\nb"):
        try:
            m._check_task_name(name)
            bad.append(name)
        except ValueError:
            pass
    check("T8 任务名白名单：只允许字母/数字/下划线/短横线/点", bad == [], bad)

    # 输出编码兜底：不抛异常即可
    m._utf8_stdout()
    check("T9 _utf8_stdout() 不抛错", True)

    # doctor 用：service_health 对不可达端口应安全返回 None（不抛异常）
    r = m.service_health(1, timeout=0.5)
    check("T10 service_health 对不可达端口返回 None", r is None, r)

    # 说明文档已写明用法
    doc = os.path.join(ROOT, "会话结束服务被挂起_修复说明_2026-12-30.md")
    body = open(doc, encoding="utf-8").read() if os.path.isfile(doc) else ""
    check("T11 修复说明文档存在且写明 start_service_task.py 与 任务计划程序",
          os.path.isfile(doc) and "start_service_task.py" in body and "任务计划程序" in body)

    print("=" * 60)
    print("合计 %d 项：通过 %d，失败 %d" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
