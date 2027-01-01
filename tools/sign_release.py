#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟发布包代码签名工具（Authenticode / signtool）。

用途：对「发布包」里的可执行文件（归墟桌面端 exe、Electron 主程序、便携版 runtime 等）做
Windows 代码签名，或查看当前签名状态。需要本机有 Windows SDK 的 signtool.exe，以及一张
代码签名证书（.pfx + 密码，或已导入证书存储的指纹，或 Azure Trusted Signing）。

用法：
  # 1) 查看签名状态（不需要证书；任意 exe/dll 都可）
  python tools/sign_release.py --check 发布/归墟便携版/归墟桌面端/归墟.exe

  # 2) 用 .pfx 证书签名（示例）
  python tools/sign_release.py --sign --pfx cert.pfx --password *** \
      --timestamp http://timestamp.digicert.com  path/to/app.exe path/to/helper.dll

  # 3) 用证书存储里的指纹签名
  python tools/sign_release.py --sign --thumbprint 0123456789ABCDEF... path/to/app.exe

  # 4) 签名并立即校验
  python tools/sign_release.py --sign --pfx cert.pfx --password *** --verify path/to/app.exe

说明：
  - 只对 PE 文件（.exe / .dll / .msi / .sys）签名；.zip 压缩包本身不能做 Authenticode 签名，
    正确顺序是「先给解压目录里的 exe/dll 签名，再打成 zip」，压缩包完整性可用 SHA256 清单核对
    （见 --sha256）。
  - signtool 默认在 PATH 或 Windows Kits 目录里找；也可用 --signtool 指定完整路径。
  - 没有证书时脚本不会伪造签名，只会如实报告「未签名」并以码 2 退出，提醒先申请证书。
"""
import argparse
import glob
import hashlib
import os
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PE_EXT = (".exe", ".dll", ".msi", ".sys", ".ps1", ".cab")


def find_signtool(explicit=None):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    for name in ("signtool.exe", "signtool"):
        for p in os.environ.get("PATH", "").split(os.pathsep):
            cand = os.path.join(p, name)
            if os.path.isfile(cand):
                return cand
    roots = [r"C:\Program Files (x86)\Windows Kits\10\bin", r"C:\Program Files\Windows Kits\10\bin"]
    found = []
    for root in roots:
        found += glob.glob(os.path.join(root, "*", "x64", "signtool.exe"))
    if not found:
        return None
    # 取版本号最大的（按路径排序即可，10.0.22621.0 < 10.0.26100.0）
    found.sort(key=lambda p: [int(x) if x.isdigit() else 0 for x in os.path.dirname(os.path.dirname(p)).replace("\\", "/").split("/")[-1].split(".")])
    return found[-1]


def is_pe(path):
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode, out.strip()


def status(signtool, path):
    if signtool:
        rc, out = _run([signtool, "verify", "/pa", "/v", path])
        if rc == 0:
            return True, out.splitlines()[0] if out else "已签名"
        msg = "未签名" if ("No signature" in out or "没有签名" in out or "0x800b0100" in out) else "签名校验未通过"
        return False, msg
    # 没有 signtool 时的兜底：只判断 PE 有没有证书表（非常粗）
    return False, "未找到 signtool，无法判断签名状态"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sign_one(signtool, path, args):
    cmd = [signtool, "sign", "/fd", "sha256"]
    if args.timestamp:
        cmd += ["/tr", args.timestamp, "/td", "sha256"]
    if args.pfx:
        cmd += ["/f", args.pfx]
        if args.password:
            cmd += ["/p", args.password]
    elif args.thumbprint:
        cmd += ["/sha1", args.thumbprint]
    else:
        raise SystemExit("缺少证书参数：--pfx/--password 或 --thumbprint（先申请代码签名证书）")
    cmd.append(path)
    return _run(cmd)


def main():
    ap = argparse.ArgumentParser(description="归墟发布包代码签名 / 签名状态检查")
    ap.add_argument("files", nargs="*", help="要处理的可执行文件（exe/dll/msi…），可传多个或目录")
    ap.add_argument("--check", action="store_true", help="只检查签名状态，不签名")
    ap.add_argument("--sign", action="store_true", help="执行 Authenticode 签名")
    ap.add_argument("--verify", action="store_true", help="签名后立即校验")
    ap.add_argument("--pfx", help=".pfx/.p12 代码签名证书路径")
    ap.add_argument("--password", help=".pfx 证书密码")
    ap.add_argument("--thumbprint", help="证书存储中的证书 SHA1 指纹")
    ap.add_argument("--timestamp", default="http://timestamp.digicert.com",
                    help="RFC3161 时间戳服务地址（建议带时间戳，证书过期后签名仍有效）")
    ap.add_argument("--signtool", help="signtool.exe 完整路径（默认自动查找）")
    ap.add_argument("--sha256", action="store_true", help="顺便输出文件 SHA256（用于压缩包分发核对）")
    args = ap.parse_args()

    files = []
    for f in args.files:
        if os.path.isdir(f):
            for root, _dirs, names in os.walk(f):
                files += [os.path.join(root, n) for n in names if n.lower().endswith(PE_EXT)]
        elif os.path.isfile(f):
            files.append(f)
    if not files:
        ap.error("请指定要处理的文件或目录")

    signtool = find_signtool(args.signtool)
    if args.check or (not args.sign):
        bad = 0
        for f in files:
            if not is_pe(f):
                print("[跳过] %s（不是 PE 文件；zip 请用 --sha256 核对）" % f)
                continue
            ok, msg = status(signtool, f)
            print(("[已签名] " if ok else "[未签名] ") + "%s  %s" % (f, msg))
            if args.sha256:
                print("         SHA256: " + sha256_of(f))
            bad += 0 if ok else 1
        if not signtool:
            print("\n未找到 signtool.exe：请安装 Windows SDK（含 Signing Tools）或用 --signtool 指定。")
        if bad:
            print("\n共 %d 个文件未签名。代码签名需要有效的代码签名证书（见 说明文档/工程化改造说明_v0.30.0.md）。" % bad)
            return 2
        return 0

    if not signtool:
        raise SystemExit("未找到 signtool.exe：请安装 Windows SDK 或用 --signtool 指定")
    failed = 0
    for f in files:
        if not is_pe(f):
            print("[跳过] %s（不是 PE 文件）" % f)
            continue
        rc, out = sign_one(signtool, f, args)
        print(("[OK] " if rc == 0 else "[失败] ") + f)
        if rc != 0:
            print("    " + out[:400])
            failed += 1
            continue
        if args.verify:
            ok, msg = status(signtool, f)
            print("    校验：" + ("通过" if ok else "未通过 - " + msg))
            failed += 0 if ok else 1
    if args.sha256:
        print("\nSHA256：")
        for f in files:
            print("  %s  %s" % (sha256_of(f), f))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
