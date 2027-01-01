# -*- coding: utf-8 -*-
"""归墟 v0.28.1「卷灵随主程序自动启动 + 左上角 LOGO 唤起 + 半尺寸显示」自动化测试。

运行：app/.venv/Scripts/python.exe app/tests/test_pet_autostart_v0281.py

覆盖：
  A 静态契约：services/pet_launch.py、routers/pet.py /launch、main.py 自动启动、网页 LOGO 绑定、桌面端半尺寸
  B 启动器单元测试（不真的拉起 Electron，用假 Popen 捕获参数）：环境净化、分离进程、缺环境报错、等 ping 就绪
  C HTTP：POST /api/v1/pet/launch 成功/失败、GET 不允许、/pet-logo.js 可访问、首页引入脚本
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
PET_APP = os.path.join(ROOT, "卷灵桌面管家")
WEB = os.path.join(ROOT, "app", "web")
sys.path.insert(0, SERVER)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app                  # noqa: E402
from config import RuntimeConfig            # noqa: E402
from core import Core                       # noqa: E402
from seed import seed_if_empty              # noqa: E402
from services import pet_launch as PL       # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class FakePopen:
    calls = []

    def __init__(self, args, **kwargs):
        self.pid = 4321
        FakePopen.calls.append((args, kwargs))


def main():
    # ---------- A 静态契约 ----------
    pl_src = read(os.path.join(SERVER, "services", "pet_launch.py"))
    check("A1 pet_launch.py 导出关键函数与净化变量",
          all(k in pl_src for k in ("def launcher_status", "def launch_pet", "def autostart_after_ready",
                                    "ELECTRON_RUN_AS_NODE", "DETACHED_PROCESS", "ProxyHandler")), None)

    rp = read(os.path.join(SERVER, "routers", "pet.py"))
    check("A2 routers/pet.py 增加 POST /launch 并调用 launch_pet",
          '@router.post("/launch")' in rp and "pet_launch.launch_pet()" in rp
          and "pet_launch_failed" in rp, None)

    mp = read(os.path.join(SERVER, "main.py"))
    check("A3 main.py 在启动前挂自动拉起（默认端口、可用环境变量关闭）",
          "pet_launch.autostart_after_ready(args.port)" in mp and "GX_PET_AUTOSTART" in mp
          and ("server.run()" in mp or "uvicorn.run(app" in mp)
          and mp.index("autostart_after_ready") < mp.index("server.run()" if "server.run()" in mp else "uvicorn.run(app"), None)

    ih = read(os.path.join(WEB, "index.html"))
    check("A4 首页引入 pet-logo.js 并给 LOGO 加可点击样式",
          '<script src="/pet-logo.js' in ih and ".v5-logo { cursor: pointer" in ih and "@keyframes petLogoPulse" in ih, None)

    pl = read(os.path.join(WEB, "pet-logo.js"))
    check("A5 pet-logo.js 点击 .v5-logo → POST /api/v1/pet/launch",
          ".v5-logo" in pl and "/api/v1/pet/launch" in pl and "method: 'POST'" in pl and "toast" in pl, None)

    mj = read(os.path.join(PET_APP, "main.js"))
    check("A6 桌面端窗口宽度减半：WIN_W=170 / WIN_H 随下移气泡加高（v0.28.5 起 250）",
          re.search(r"const WIN_W = 170;", mj) is not None and re.search(r"const WIN_H = 250;", mj) is not None,
          None)
    check("A7 旧配置位置自动换算（size 代次迁移：340×440→170×220→170×250 角色原位）",
          "SIZE_GEN" in mj and "oldGen < SIZE_GEN" in mj and "340 - 170" in mj and "440 - 220" in mj
          and "OLD_STAGE_TOP_GEN2 - STAGE_TOP" in mj, None)
    check("A8 已在运行时再次唤起会发 pet:wake 让角色打招呼",
          "pet:wake" in mj and "pet:wake" in read(os.path.join(PET_APP, "preload.js"))
          and "onWake" in read(os.path.join(PET_APP, "renderer", "pet.js")), None)

    dh = read(os.path.join(PET_APP, "renderer", "index.html"))
    pm = re.search(r"#stage\s*\{[^}]*\}", dh, re.S)
    stage_css = pm.group(0) if pm else ""
    check("A9 着色画布显示 150×150（原 300 的一半；v0.28.5 起贴窗口顶部 top 2px）",
          "width: 150px; height: 150px" in stage_css and "left: 10px; top: 2px" in stage_css, stage_css[:160])
    check("A10 气泡与胶囊同步缩小，且气泡在胶囊下方（v0.28.5：bottom 3px / 胶囊 top 153px / 小字号）",
          "left: 4px; right: 4px; bottom: 3px" in dh and "top: 3px" not in dh
          and "max-width: 160px" in dh and "font-size: 10px" in dh and "top: 153px" in dh, None)

    # ---------- B 启动器单元测试 ----------
    shim_dir = None
    st = PL.launcher_status()
    if not (st.get("ok") and os.path.isfile(st.get("exe") or "")):
        # CI 没有 node_modules/electron：用占位文件满足「运行时存在」检查（真实拉起一律 FakePopen）
        shim_dir = tempfile.mkdtemp(prefix="gx_pet_electron_")
        shim_exe = os.path.join(shim_dir, "electron.exe" if os.name == "nt" else "electron")
        with open(shim_exe, "wb") as f:
            f.write(b"MZ")
        os.environ["GX_PET_ELECTRON"] = shim_exe
        st = PL.launcher_status()
    if st.get("ok") and os.path.isfile(st.get("exe") or ""):
        check("B1 桌面端与 Electron 就位（无 node_modules 时用占位）",
              st["ok"] is True and os.path.isfile(st["exe"]) and st["dir"].endswith("卷灵桌面管家"), st)
    else:
        print("SKIP B1 本机未安装 Electron（node_modules 不入库）")

    orig_popen = PL.subprocess.Popen
    orig_env_node = os.environ.get("ELECTRON_RUN_AS_NODE")
    orig_env_np = os.environ.get("NODE_PATH")
    try:
        FakePopen.calls = []
        PL.subprocess.Popen = FakePopen
        os.environ["ELECTRON_RUN_AS_NODE"] = "1"      # 模拟被污染的环境
        os.environ["NODE_PATH"] = "C:/fake/node_path"
        res = PL.launch_pet()
        args, kw = FakePopen.calls[0] if FakePopen.calls else ((), {})
        check("B2 launch_pet 拉起 electron.exe 并传桌面端目录",
              res.get("ok") is True and res.get("pid") == 4321 and len(FakePopen.calls) == 1
              and args == [st["exe"], st["dir"]], (res, args))
        env = kw.get("env") or {}
        check("B3 子进程环境清掉 ELECTRON_RUN_AS_NODE 与 NODE_PATH",
              "ELECTRON_RUN_AS_NODE" not in env and "NODE_PATH" not in env, list(env)[:5])
        check("B4 工作目录=桌面端目录、分离新进程组（DETACHED_PROCESS）",
              kw.get("cwd") == st["dir"] and kw.get("close_fds") is True
              and (int(kw.get("creationflags") or 0) & getattr(PL.subprocess, "DETACHED_PROCESS", 0)) != 0
              and (int(kw.get("creationflags") or 0) & getattr(PL.subprocess, "CREATE_NEW_PROCESS_GROUP", 0)) != 0
              if os.name == "nt" else kw.get("start_new_session") is True, kw)
    finally:
        PL.subprocess.Popen = orig_popen
        if orig_env_node is None:
            os.environ.pop("ELECTRON_RUN_AS_NODE", None)
        else:
            os.environ["ELECTRON_RUN_AS_NODE"] = orig_env_node
        if orig_env_np is None:
            os.environ.pop("NODE_PATH", None)
        else:
            os.environ["NODE_PATH"] = orig_env_np

    class BoomPopen:
        def __init__(self, *a, **k):
            raise OSError("模拟拉起失败")

    orig_popen = PL.subprocess.Popen
    try:
        PL.subprocess.Popen = BoomPopen
        r = PL.launch_pet()
        check("B5 Popen 异常 → ok=False 且带中文原因", r.get("ok") is False and "启动卷灵失败" in (r.get("reason") or ""), r)
    finally:
        PL.subprocess.Popen = orig_popen

    orig_dir = PL.pet_dir
    empty = tempfile.mkdtemp(prefix="gx_pet_nodir_")
    try:
        PL.pet_dir = lambda: __import__("pathlib").Path(empty) / "不存在目录"
        s2 = PL.launcher_status()
        r2 = PL.launch_pet()
        check("B6 桌面端/Electron 缺失时给出明确原因且不抛异常",
              s2["ok"] is False and r2["ok"] is False and "没找到" in (r2.get("reason") or ""), (s2, r2))
        check("B7 环境缺失时自动启动直接跳过（返回 None）", PL.autostart_after_ready(1) is None, None)
    finally:
        PL.pet_dir = orig_dir
        shutil.rmtree(empty, ignore_errors=True)

    orig_ping, orig_launch = PL._ping_ok, PL.launch_pet
    called = []
    try:
        PL._ping_ok = lambda port, timeout=0.8: port == 8765
        PL.launch_pet = lambda: (called.append(1), {"ok": True, "pid": 99})[1]
        th = PL.autostart_after_ready(8765, wait_max=2.0)
        if th is not None:
            th.join(timeout=3.0)
        check("B8 服务就绪（ping 通）后自动拉起一次", th is not None and called == [1], called)

        called.clear()
        PL._ping_ok = lambda port, timeout=0.8: (_ for _ in ()).throw(RuntimeError("down"))
        th2 = PL.autostart_after_ready(8765, wait_max=0.6)
        if th2 is not None:
            th2.join(timeout=3.0)
        check("B9 服务一直没就绪则不误拉起", called == [], called)
    finally:
        PL._ping_ok, PL.launch_pet = orig_ping, orig_launch

    check("B10 _ping_ok 对未监听端口返回 False 且不抛错", PL._ping_ok(1, timeout=0.3) is False, None)

    # ---------- C HTTP ----------
    data = tempfile.mkdtemp(prefix="gx_pet_launch_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())
    client = TestClient(app, base_url="http://127.0.0.1")
    orig_launch = PL.launch_pet
    try:
        with client:
            calls = []
            PL.launch_pet = lambda: (calls.append(1), {"ok": True, "pid": 2468})[1]
            r = client.post("/api/v1/pet/launch")
            j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            check("C1 POST /api/v1/pet/launch 成功 → 200 ok + pid",
                  r.status_code == 200 and j.get("ok") is True and j.get("pid") == 2468 and len(calls) == 1, r.text[:200])

            PL.launch_pet = lambda: {"ok": False, "reason": "没找到 Electron 运行环境"}
            r2 = client.post("/api/v1/pet/launch")
            j2 = r2.json()
            check("C2 拉起失败 → 500 且错误体符合 api() 约定",
                  r2.status_code == 500 and j2.get("ok") is False
                  and (j2.get("error") or {}).get("code") == "pet_launch_failed"
                  and "Electron" in ((j2.get("error") or {}).get("message") or ""), r2.text[:200])

            r3 = client.get("/api/v1/pet/launch")
            check("C3 GET /api/v1/pet/launch 不允许（404/405，不会触发拉起）",
                  r3.status_code in (404, 405) and not (r3.json().get("ok") is True
                  if r3.headers.get("content-type", "").startswith("application/json") else False), r3.status_code)

            r4 = client.get("/api/v1/pet/ping")
            check("C4 原有 /api/v1/pet/ping 不受影响", r4.status_code == 200 and r4.json().get("ok") is True, r4.text[:120])

            r5 = client.get("/pet-logo.js")
            check("C5 /pet-logo.js 可被网页正常加载",
                  r5.status_code == 200 and "/api/v1/pet/launch" in r5.text, (r5.status_code, r5.text[:100]))

            r6 = client.get("/")
            check("C6 首页 HTML 含 pet-logo.js 引用", r6.status_code == 200 and "pet-logo.js" in r6.text, r6.status_code)
    finally:
        PL.launch_pet = orig_launch
        shutil.rmtree(data, ignore_errors=True)

    if shim_dir:
        os.environ.pop("GX_PET_ELECTRON", None)
        shutil.rmtree(shim_dir, ignore_errors=True)

    print("\n==== v0.28.1 卷灵自动启动 / LOGO 唤起 / 半尺寸：%d 通过 / %d 失败 ====" % (len(PASS), len(FAIL)))
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)


if __name__ == "__main__":
    main()
