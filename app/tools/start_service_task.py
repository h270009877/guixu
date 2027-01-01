# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""把归墟服务交给 Windows「任务计划程序」启动（脱离当前会话的进程树）。

为什么需要它
------------
在 WorkBuddy 等助手会话里用 Bash 直接起的 python 进程，属于会话沙箱的「作业对象」；
会话一结束，这些子进程会被一起挂起（线程全部 Suspend，端口还在监听但不响应）
或直接结束 —— 表现就是「刚才还能用，过一会儿页面打不开 / 一直转圈」。

任务计划程序启动的进程挂在系统服务 svchost.exe 下面，与会话无关，
所以会话结束后服务照常运行。

用法（在归墟根目录执行）
-----------------------
    app\\.venv\\Scripts\\python.exe app\\tools\\start_service_task.py            # 确保服务在跑（已在跑则什么都不做）
    app\\.venv\\Scripts\\python.exe app\\tools\\start_service_task.py --status   # 只看状态，不启动
    app\\.venv\\Scripts\\python.exe app\\tools\\start_service_task.py --delete   # 删除登记的任务（先停服务）
    app\\.venv\\Scripts\\python.exe app\\tools\\start_service_task.py --port 8765 --task-name GuixuService

说明
----
- 只登记并立即运行一个「按需任务」（无触发器，不开机自启、不常驻），与双击 启动归墟.bat 等价；
- 启动的就是 app\\server\\main.py，就绪后同样会自动拉起卷灵与「归墟」桌面窗口；
- 若 8765 已经有健康的归墟在跑（不管是谁起的），本脚本直接报告「已在运行」并退出 0。
"""
import argparse
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))          # 归墟 根目录
DEFAULT_TASK = "GuixuService"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ---------------------------------------------------------------- 探测
def _http_json(port, path, timeout=3.0):
    """直接走 http.client，绕开系统代理；连不上返回 None。"""
    conn = None
    try:
        conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
        conn.request("GET", path)
        r = conn.getresponse()
        body = r.read()
        if r.status != 200:
            return None
        return json.loads(body.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


def service_health(port, timeout=3.0):
    """返回 /api/v1/health 的 JSON（ok=True 才算健康），否则 None。"""
    d = _http_json(port, "/api/v1/health", timeout=timeout)
    if isinstance(d, dict) and d.get("ok"):
        return d
    return None


def wait_health(port, timeout=60.0, interval=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        d = service_health(port, timeout=8.0)
        if d:
            return d
        time.sleep(interval)
    return None


# ---------------------------------------------------------------- 计划任务
def current_user():
    """DOMAIN\\user（任务计划程序要的写法）。"""
    dom = os.environ.get("USERDOMAIN") or ""
    usr = os.environ.get("USERNAME") or ""
    return ("%s\\%s" % (dom, usr)) if dom and usr else usr


def resolve_python():
    """优先用项目虚拟环境的 python（与双击 启动归墟.bat 一致）。"""
    cand = os.path.join(ROOT, "app", ".venv", "Scripts", "python.exe")
    if os.path.isfile(cand):
        return cand
    return sys.executable


def resolve_pythonw():
    """无黑窗解释器 pythonw.exe（GUI 子系统，不分配控制台窗口）。找不到返回空串。"""
    cand = os.path.join(ROOT, "app", ".venv", "Scripts", "pythonw.exe")
    return cand if os.path.isfile(cand) else ""


def resolve_launch_exe():
    """任务计划实际执行的程序：有 pythonw.exe 用它（隐藏黑窗），否则退回 python.exe。"""
    return resolve_pythonw() or resolve_python()


def _xml_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def build_task_xml(python_exe, port, task_name=DEFAULT_TASK, user=None, root=ROOT):
    """生成任务计划程序的 XML（UTF-16 文本，Task Scheduler 1.2 架构）。"""
    user = user or current_user()
    args = "app\\server\\main.py --port %d" % int(port)
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\r\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
        '  <RegistrationInfo>\r\n'
        '    <Description>%s</Description>\r\n'
        '  </RegistrationInfo>\r\n'
        '  <Triggers />\r\n'
        '  <Principals>\r\n'
        '    <Principal id="Author">\r\n'
        '      <UserId>%s</UserId>\r\n'
        '      <LogonType>InteractiveToken</LogonType>\r\n'
        '      <RunLevel>HighestAvailable</RunLevel>\r\n'
        '    </Principal>\r\n'
        '  </Principals>\r\n'
        '  <Settings>\r\n'
        '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n'
        '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n'
        '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n'
        '    <AllowHardTerminate>true</AllowHardTerminate>\r\n'
        '    <StartWhenAvailable>false</StartWhenAvailable>\r\n'
        '    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n'
        '    <IdleSettings>\r\n'
        '      <StopOnIdleEnd>false</StopOnIdleEnd>\r\n'
        '      <RestartOnIdle>false</RestartOnIdle>\r\n'
        '    </IdleSettings>\r\n'
        '    <AllowStartOnDemand>true</AllowStartOnDemand>\r\n'
        '    <Enabled>true</Enabled>\r\n'
        '    <Hidden>false</Hidden>\r\n'
        '    <RunOnlyIfIdle>false</RunOnlyIfIdle>\r\n'
        '    <WakeToRun>false</WakeToRun>\r\n'
        '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\r\n'
        '    <Priority>7</Priority>\r\n'
        '  </Settings>\r\n'
        '  <Actions Context="Author">\r\n'
        '    <Exec>\r\n'
        '      <Command>"%s"</Command>\r\n'
        '      <Arguments>%s</Arguments>\r\n'
        '      <WorkingDirectory>%s</WorkingDirectory>\r\n'
        '    </Exec>\r\n'
        '  </Actions>\r\n'
        '</Task>\r\n'
        % (_xml_escape("归墟本地服务（按需启动；由 start_service_task.py 登记）"),
           _xml_escape(user), _xml_escape(python_exe), _xml_escape(args), _xml_escape(root))
    )



def build_service_task_xml(port, task_name=DEFAULT_TASK, user=None):
    """正式登记用的任务 XML：用无黑窗解释器（pythonw.exe，缺失才退回 python.exe）。"""
    return build_task_xml(resolve_launch_exe(), port, task_name=task_name, user=user)

def _run(argv, timeout=30):
    return subprocess.run(argv, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)


def _ps(script, timeout=30):
    """执行一段 PowerShell（用 Windows 自带的任务计划 cmdlet，不依赖 schtasks.exe）。"""
    return _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-Command", script], timeout=timeout)


def _check_task_name(task_name):
    if not task_name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-." for c in task_name):
        raise ValueError("计划任务名只能包含字母、数字、下划线、短横线和点：%r" % (task_name,))
    return task_name


def register_task(task_name, xml_text):
    """登记（或覆盖）计划任务；返回 (ok, 输出)。"""
    _check_task_name(task_name)
    fd, path = tempfile.mkstemp(suffix=".xml", prefix="guixu_task_")
    try:
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            f.write(xml_text)
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            "$xml=[IO.File]::ReadAllText('%s', [Text.Encoding]::Unicode); "
            "Register-ScheduledTask -TaskName '%s' -Xml $xml -Force | Out-Null; "
            "Write-Output 'REGISTERED'" % (path.replace("'", "''"), task_name)
        )
        r = _ps(script)
        out = _decode(r.stdout) + _decode(r.stderr)
        return ("REGISTERED" in out), out.strip()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def run_task(task_name):
    _check_task_name(task_name)
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Start-ScheduledTask -TaskName '%s'; Write-Output 'STARTED'" % task_name
    )
    r = _ps(script)
    out = _decode(r.stdout) + _decode(r.stderr)
    return ("STARTED" in out), out.strip()


def delete_task(task_name):
    _check_task_name(task_name)
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Unregister-ScheduledTask -TaskName '%s' -Confirm:$false; Write-Output 'DELETED'" % task_name
    )
    r = _ps(script)
    out = _decode(r.stdout) + _decode(r.stderr)
    return ("DELETED" in out), out.strip()


def query_task(task_name):
    """已登记返回 True。"""
    _check_task_name(task_name)
    script = (
        "$t=Get-ScheduledTask -TaskName '%s' -ErrorAction SilentlyContinue; "
        "if ($t) { Write-Output 'FOUND' } else { Write-Output 'MISSING' }" % task_name
    )
    r = _ps(script)
    return "FOUND" in _decode(r.stdout)


def _decode(b):
    if not b:
        return ""
    for enc in ("gbk", "utf-8", "mbcs"):
        try:
            return b.decode(enc)
        except Exception:  # noqa: BLE001
            continue
    return b.decode("utf-8", "replace")


def _utf8_stdout():
    """避免在 GBK 控制台打印中文/特殊符号时报 UnicodeEncodeError。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- 主流程
def ensure_service(port=8765, task_name=DEFAULT_TASK, timeout=120.0, log=print):
    """确保服务在跑：已健康→直接返回；否则登记并按需运行计划任务，等健康。返回 (ok, 说明)。"""
    h = service_health(port)
    if h:
        return True, "服务已在运行（http://127.0.0.1:%d/，版本 %s）" % (port, h.get("version", "?"))
    if os.name != "nt":
        return False, "本脚本只支持 Windows 任务计划程序"
    # v0.58.1：任务计划用 pythonw.exe 启动，不再弹出黑色控制台窗口
    # （无控制台时 main.py 会把 print 输出重定向到 data\日志\服务控制台.log）
    xml = build_service_task_xml(port, task_name=task_name)
    ok, out = register_task(task_name, xml)
    if not ok:
        return False, "登记计划任务失败：%s" % out
    log("已登记计划任务 %s，正在启动…" % task_name)
    ok, out = run_task(task_name)
    if not ok:
        return False, "运行计划任务失败：%s" % out
    h = wait_health(port, timeout=timeout)
    if not h:
        return False, "已触发启动，但 %.0f 秒内 http://127.0.0.1:%d/ 未就绪，请查看 data\\日志\\服务启动.log" % (timeout, port)
    return True, "服务已由计划任务 %s 拉起并在运行（http://127.0.0.1:%d/，版本 %s）" % (task_name, port, h.get("version", "?"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="把归墟服务挂到 Windows 任务计划程序启动（脱离会话进程树）")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--task-name", default=DEFAULT_TASK)
    ap.add_argument("--timeout", type=float, default=120.0, help="等待服务就绪的秒数（冷启动/杀毒扫描慢时放宽）")
    ap.add_argument("--status", action="store_true", help="只查看状态，不启动")
    ap.add_argument("--delete", action="store_true", help="删除登记的计划任务（不会自动停服务）")
    ap.add_argument("--print-xml", action="store_true", help="只打印将登记的任务 XML，不执行")
    args = ap.parse_args(argv)

    if args.print_xml:
        _utf8_stdout()
        print(build_task_xml(resolve_python(), args.port, task_name=args.task_name))
        return 0

    _utf8_stdout()
    if args.delete:
        if os.name != "nt":
            print("只支持 Windows")
            return 1
        ok, out = delete_task(args.task_name)
        print(("已删除计划任务 %s" % args.task_name) if ok else ("删除失败：%s" % out))
        return 0 if ok else 1

    if args.status:
        h = service_health(args.port)
        print("服务：%s" % ("运行中（版本 %s）" % h.get("version", "?") if h else "未响应"))
        if os.name == "nt":
            print("计划任务 %s：%s" % (args.task_name, "已登记" if query_task(args.task_name) else "未登记"))
        return 0 if h else 2

    ok, msg = ensure_service(args.port, args.task_name, args.timeout)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
