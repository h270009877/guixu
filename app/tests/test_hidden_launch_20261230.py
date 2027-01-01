# -*- coding: utf-8 -*-
"""归墟 · 隐藏黑窗启动修复回归测试（2026-12-30）。

背景：服务由任务计划程序以 python.exe 启动时，交互式会话里会弹出一个常驻黑色控制台窗口。
修复：任务计划改用 pythonw.exe（GUI 子系统，不分配控制台）；无控制台时 main.py 把
stdout/stderr 重定向到 <数据目录>/日志/服务控制台.log；其它可能弹窗的子进程补 CREATE_NO_WINDOW。

运行：app/.venv/Scripts/python.exe app/tests/test_hidden_launch_20261230.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "app", "tools", "start_service_task.py")
REVIVE = os.path.join(ROOT, "app", "tools", "watchdog_revive.py")
MAIN_PY = os.path.join(ROOT, "app", "server", "main.py")
PYW = os.path.join(ROOT, "app", ".venv", "Scripts", "pythonw.exe")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    m = load_mod(TOOL, "sst_hidden")
    pyw = m.resolve_pythonw()
    check("H1 找到虚拟环境 pythonw.exe（无黑窗解释器）", bool(pyw) and os.path.isfile(pyw) and pyw.lower().endswith("pythonw.exe"), pyw)
    check("H2 resolve_launch_exe() 优先 pythonw.exe",
          os.path.normcase(m.resolve_launch_exe()) == os.path.normcase(pyw), m.resolve_launch_exe())
    xml = m.build_service_task_xml(8765, user="PC\\someone")
    cmd = xml.split("<Command>", 1)[1].split("</Command>", 1)[0] if "<Command>" in xml else ""
    check("H3 正式登记用的任务 XML 命令为 pythonw.exe（不会弹黑窗）",
          "pythonw.exe" in cmd.lower() and "app\\server\\main.py --port 8765" in xml, cmd)
    check("H4 仍保留交互式登录 + 最高权限（桌面窗口能弹出）",
          "<LogonType>InteractiveToken</LogonType>" in xml and "<RunLevel>HighestAvailable</RunLevel>" in xml)

    src_main = open(MAIN_PY, encoding="utf-8").read()
    check("H5 main.py 先在导入 uvicorn 之前接管无控制台 stdio",
          0 < src_main.find("_STDIO_FILE = _ensure_stdio()") < src_main.find("import uvicorn"),)
    check("H6 main.py 日志落到 <数据目录>\\日志\\服务控制台.log，且支持 GX_CONSOLE_LOG 覆盖",
          "服务控制台.log" in src_main and "GX_CONSOLE_LOG" in src_main and "2 * 1024 * 1024" in src_main)

    src_revive = open(REVIVE, encoding="utf-8").read()
    check("H7 看门狗复活直启也优先 pythonw.exe",
          'for name in ("pythonw.exe", "python.exe")' in src_revive)
    src_ai = open(os.path.join(ROOT, "app", "server", "services", "fault_ai.py"), encoding="utf-8").read()
    src_xa = open(os.path.join(ROOT, "app", "server", "services", "xiao_a.py"), encoding="utf-8").read()
    check("H8 可能弹窗的子进程（fault_ai 跑测试 / xiao_a 无头打印）已补 CREATE_NO_WINDOW",
          "stderr=subprocess.STDOUT, timeout=TEST_TIMEOUT_S,\n                           creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0))" in src_ai
          and "creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0))  # 无控制台服务下也不弹窗" in src_xa)

    # H9 真实用 pythonw（无任何标准句柄，模拟任务计划）导入 main.py：print 不报错且写入日志文件
    tmp = tempfile.mkdtemp(prefix="gx_hidden_")
    try:
        logp = os.path.join(tmp, "服务控制台.log")
        res = os.path.join(tmp, "result.txt")
        script = os.path.join(tmp, "probe.py")
        srv = os.path.join(ROOT, "app", "server")
        code = (
            "import sys\n"
            "sys.path.insert(0, r'" + srv + "')\n"
            "pre = (sys.stdout, sys.stderr)\n"
            "import main\n"
            "print('STDOUT_MARKER 中文')\n"
            "print('STDERR_MARKER', file=sys.stderr)\n"
            "sys.stdout.flush(); sys.stderr.flush()\n"
            "open(r'" + res + "', 'w', encoding='utf-8').write('%r|%r' % (pre, sys.stdout is None))\n"
        )
        open(script, "w", encoding="utf-8").write(code)
        env = os.environ.copy()
        env["GX_CONSOLE_LOG"] = logp
        env["PYTHONUTF8"] = "1"
        p = subprocess.Popen([pyw, script], env=env, close_fds=True)
        rc = p.wait(timeout=90)
        txt = open(logp, encoding="utf-8").read() if os.path.isfile(logp) else ""
        rtxt = open(res, encoding="utf-8").read() if os.path.isfile(res) else ""
        check("H9 pythonw 无控制台导入 main.py 正常退出、print 自动写入 服务控制台.log",
              rc == 0 and "(None, None)" in rtxt and "STDOUT_MARKER 中文" in txt and "STDERR_MARKER" in txt,
              (rc, rtxt[:120], txt[:200]))
        # H10 日志超过 2 MB 自动滚动为 .1
        try:
            with open(logp, "a", encoding="utf-8") as f:
                f.write("x" * (2 * 1024 * 1024 + 10))
            p2 = subprocess.Popen([pyw, script], env=env, close_fds=True)
            rc2 = p2.wait(timeout=90)
            check("H10 服务控制台.log 超过 2 MB 自动滚动为 .1",
                  rc2 == 0 and os.path.isfile(logp + ".1") and os.path.getsize(logp) < 2 * 1024 * 1024,
                  (rc2, os.path.isdir(tmp) and os.listdir(tmp)))
        except Exception as e:  # noqa: BLE001
            check("H10 服务控制台.log 超过 2 MB 自动滚动为 .1", False, repr(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 60)
    print("合计 %d 项：通过 %d，失败 %d" % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
