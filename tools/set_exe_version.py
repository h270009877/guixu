#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 把开发者 / 许可信息写进 Windows EXE 版本资源（EXE 版权栏）。

用法（在仓库根目录执行）：
  python tools/set_exe_version.py --check <exe>       # 读取并核对版本资源，不修改文件
  python tools/set_exe_version.py <exe> [<exe> ...]   # 写入版本资源
  python tools/set_exe_version.py --dir 发布/归墟便携版 # 自动找两个 electron.exe
  python tools/set_exe_version.py --check --dir 发布/归墟便携版

实现：优先用 pywin32 的 BeginUpdateResource / UpdateResource 写 UTF-16LE 版本资源
（中文开发者名无损）；pywin32 不可用时回退 rcedit（MIT，electron/node-rcedit，
npm install --no-save --no-package-lock rcedit@4.0.1，可用 --rcedit / GX_RCEDIT 指定）。

注意：改写版本资源会使已有的 Authenticode 签名失效，因此打包顺序应为
  build_frontend.py → 打包便携版 → set_exe_version.py → sign_release.py --sign
"""
import argparse
import glob
import json
import os
import shutil
import struct
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV = "jimmy-白石"
DEV_URL = "https://github.com/h270009877/"
REPO_URL = "https://github.com/h270009877/guixu"
COPYRIGHT = "Copyright (c) 2026-2027 jimmy-白石"
LANG_ID = 0x0409          # 英语(美国)：版本资源语言项
CODEPAGE = 0x04B0         # 1200 = Unicode (UTF-16LE)：保证中文字符串无损
TABLE_KEY = "%04x%04x" % (LANG_ID, CODEPAGE)

# Windows 版本资源的标准字符串键；Comments 指向离线个人使用许可条款。
STRINGS = {
    "CompanyName": DEV,
    "FileDescription": "归墟 · 本地知识库",
    "InternalName": "归墟",
    "LegalCopyright": "%s · %s" % (COPYRIGHT, DEV_URL),
    "OriginalFilename": "归墟.exe",
    "ProductName": "归墟",
    "Comments": "离线个人使用许可，详见 LICENSE；项目仓库 %s" % REPO_URL,
}


def version():
    with open(os.path.join(ROOT, "VERSION"), "r", encoding="utf-8") as f:
        return f.read().strip()


def find_rcedit(explicit=None):
    candidates = [
        explicit,
        os.environ.get("GX_RCEDIT"),
        os.path.join(ROOT, "node_modules", "rcedit", "bin", "rcedit-x64.exe"),
        os.path.join(ROOT, "node_modules", "rcedit", "bin", "rcedit.exe"),
        shutil.which("rcedit"),
        shutil.which("rcedit-x64"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def discover(directory):
    out = []
    for p in glob.glob(os.path.join(directory, "**", "node_modules", "electron", "dist", "electron.exe"),
                       recursive=True):
        if p not in out:
            out.append(p)
    return out


# ---------- VS_VERSION_INFO 二进制构造（WinVer.h） ----------

def _pad4(data):
    return data + b"\0" * ((-len(data)) % 4)


def _node(key, value_len, wtype, value=b"", children=b""):
    head = _pad4(struct.pack("<HHH", 0, value_len, wtype) + key.encode("utf-16-le") + b"\0\0")
    body = _pad4(value) + children
    total = len(head) + len(body)
    return struct.pack("<H", total) + head[2:] + body


def _fixed_file_info(ver):
    nums = [int(x) for x in ver.split(".")[:3]] + [0]
    while len(nums) < 4:
        nums.append(0)
    ms, ls = (nums[0] << 16) | nums[1], (nums[2] << 16) | nums[3]
    return struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls,
                       0x3F, 0, 0x00040004, 0x1, 0, 0, 0)


def build_version_resource(ver):
    strings = b""
    for key, val in STRINGS.items():
        vb = val.encode("utf-16-le") + b"\0\0"
        strings += _node(key, len(val) + 1, 1, vb)   # wValueLength = WCHAR 数（含结尾 null）
    table = _node(TABLE_KEY, 0, 1, children=strings)
    sfi = _node("StringFileInfo", 0, 1, children=table)
    var = _node("Translation", 4, 0, struct.pack("<HH", LANG_ID, CODEPAGE))
    vfi = _node("VarFileInfo", 0, 1, children=var)
    return _node("VS_VERSION_INFO", 52, 0, _fixed_file_info(ver), sfi + vfi)


def pywin32_api():
    try:
        import win32api
        import win32con
        return win32api, win32con
    except ImportError:
        return None, None


def check_one(exe, rcedit=None):
    api, _ = pywin32_api()
    if api:
        try:
            got = str(api.GetFileVersionInfo(os.path.abspath(exe),
                                             "\\StringFileInfo\\%s\\LegalCopyright" % TABLE_KEY))
        except Exception as e:
            got = ""
            print("  读取失败：%s" % e)
        ok = DEV in got and "Copyright" in got
        print("%s %s | LegalCopyright: %s" % ("OK  " if ok else "FAIL", exe, got or "(空)"))
        return ok
    r = subprocess.run([rcedit, exe, "--get-version-string", "LegalCopyright"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    got = (r.stdout or "").strip()
    ok = r.returncode == 0 and DEV in got and "Copyright" in got
    print("%s %s | LegalCopyright: %s" % ("OK  " if ok else "FAIL", exe, got or "(空)"))
    return ok


def write_one(exe, ver, rcedit=None):
    api, con = pywin32_api()
    if api:
        try:
            exe = os.path.abspath(exe)
            h = api.BeginUpdateResource(exe, False)
            try:
                api.UpdateResource(h, con.RT_VERSION, 1, build_version_resource(ver), LANG_ID)
            finally:
                api.EndUpdateResource(h, False)
            print("已写入 %s（FileVersion/ProductVersion %s，共 %d 个版本字符串，UTF-16）"
                  % (exe, ver, len(STRINGS)))
            return True
        except Exception as e:
            print("写入失败 %s：%s" % (exe, e))
            return False
    args = [rcedit, exe, "--set-file-version", ver, "--set-product-version", ver]
    for k, v in STRINGS.items():
        args += ["--set-version-string", k, v]
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("写入失败 %s：%s" % (exe, (r.stderr or r.stdout or "").strip()[:300]))
        return False
    print("已写入 %s（rcedit 回退路径；非 ASCII 字符串可能受系统代码页影响）" % exe)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="写入 / 校验 EXE 版本资源中的开发者与许可信息")
    ap.add_argument("exe", nargs="*", help="待处理的 exe（可多个）")
    ap.add_argument("--dir", help="在该目录下自动查找 electron.exe")
    ap.add_argument("--check", action="store_true", help="只读取核对，不修改")
    ap.add_argument("--rcedit", help="rcedit-x64.exe 路径（pywin32 不可用时的回退）")
    ap.add_argument("--version", help="覆盖版本号（默认读 VERSION）")
    args = ap.parse_args(argv)

    files = list(args.exe)
    if args.dir:
        files += discover(args.dir)
    files = [os.path.abspath(p) for p in dict.fromkeys(files)]
    missing = [p for p in files if not os.path.isfile(p)]
    if missing:
        print("未找到 EXE：", *missing, sep="\n  ")
        return 2
    if not files:
        print("请指定 exe，或用 --dir 指定便携版目录")
        return 2

    api, _ = pywin32_api()
    rcedit = find_rcedit(args.rcedit)
    if not api and not rcedit:
        print("既无 pywin32 也无 rcedit，无法读写 EXE 版本资源。")
        print("安装：pip install pywin32，或 npm install --no-save --no-package-lock rcedit@4.0.1")
        return 2
    print("写入方式：%s" % ("pywin32 (UTF-16LE)" if api else "rcedit: " + rcedit))
    if args.check:
        results = [check_one(p, rcedit) for p in files]
        print("EXE 版权栏核对：%d/%d 通过" % (sum(results), len(results)))
        return 0 if all(results) else 1
    ver = args.version or version()
    print("版本：%s" % ver)
    results = [write_one(p, ver, rcedit) for p in files]
    print("提示：改写版本资源后原签名失效，请随后运行 tools/sign_release.py --sign")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
