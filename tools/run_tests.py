#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 统一测试入口（本地 / CI 同款）。

用法（仓库根目录，建议用项目虚拟环境 python）：
  app/.venv/Scripts/python tools/run_tests.py                # 跑全部单元/契约测试（test_*.py，不含 e2e）
  app/.venv/Scripts/python tools/run_tests.py -k fault       # 只跑文件名含 fault 的测试
  app/.venv/Scripts/python tools/run_tests.py --e2e          # 追加端到端测试（e2e_*.py，需 Electron / 图形环境）
  app/.venv/Scripts/python tools/run_tests.py --list         # 只列出会跑哪些文件与分类
  app/.venv/Scripts/python tools/run_tests.py --timeout 600 --report reports

特性：
  · 每个测试文件是独立脚本（自研 check() 风格，末尾打印「==== N 项：通过 X ====」）；
    本入口逐个执行、带超时、解析通过/失败数量，汇总为 reports/test-report.md 与 .json；
  · 只要任何一个文件退出码非 0 或出现 FAIL 行，整体退出码为 1（方便 CI 判定）；
  · 测试脚本均自带临时数据目录 / TestClient，不依赖本机 8765 服务；e2e_*.py 才需要真实 Electron。
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.join(ROOT, "app", "tests")
PLUGIN_TESTS = [
    os.path.join(ROOT, "plugins", "qa-extract", "tests"),
]

SUMMARY_RE = re.compile(r"====\s*(\d+)\s*项[：:]\s*通过\s*(\d+)(?:[，,]\s*失败\s*(\d+))?")
ALT_SUMMARY_RE = re.compile(r"(\d+)\s+passed,\s*(\d+)\s+failed")
DEFAULT_TIMEOUT = 300


def _rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def discover(include_e2e=False):
    """返回 [(相对路径, 绝对路径, 分类)]；分类：unit / live / e2e。"""
    out = []
    dirs = [TESTS_DIR] + [d for d in PLUGIN_TESTS if os.path.isdir(d)]
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not name.endswith(".py"):
                continue
            full = os.path.join(d, name)
            is_e2e = name.startswith("e2e_") or name.startswith("real_")
            if not (name.startswith("test_") or is_e2e or name == "smoke_test.py"):
                continue
            if is_e2e and not include_e2e:
                continue
            kind = "e2e" if is_e2e else "unit"
            try:
                text = open(full, "r", encoding="utf-8", errors="ignore").read()
            except OSError:
                text = ""
            out.append((_rel(full), full, kind))
    return out


def run_one(item, timeout):
    rel, full, kind = item
    started = time.time()
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    # 测试进程不应继承「把 Electron 当普通 Node 跑」的环境（会让 e2e 静默退出）
    env.pop("ELECTRON_RUN_AS_NODE", None)
    try:
        proc = subprocess.run(
            [sys.executable, full],
            cwd=ROOT, env=env, capture_output=True, timeout=timeout,
        )
        out = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
        code = proc.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") + (exc.stderr or b"").decode("utf-8", "replace")
        code, timed_out = -1, True
    dur = round(time.time() - started, 1)

    fail_lines = [ln for ln in out.splitlines() if ln.startswith("FAIL ")]
    m = SUMMARY_RE.findall(out)
    alt = ALT_SUMMARY_RE.findall(out)          # 形如「28 passed, 0 failed」
    if m:
        total, passed, failed = (int(m[-1][0]), int(m[-1][1]), int(m[-1][2] or 0))
        failed = max(failed, total - passed)
    elif alt:
        passed, failed = int(alt[-1][0]), int(alt[-1][1])
        total = passed + failed
    else:
        # 兜底：按 PASS / FAIL 行计数（许多测试脚本自己打印逐条结果）
        pl = [ln for ln in out.splitlines() if ln.startswith(("PASS ", "PASS:"))]
        total, passed, failed = len(pl) + len(fail_lines), len(pl), len(fail_lines)
    ok = (code == 0) and (failed == 0) and not timed_out and (len(fail_lines) == 0)
    tail = "\n".join(out.strip().splitlines()[-25:]) if not ok else ""
    return {
        "file": rel, "kind": kind, "ok": ok, "exit_code": code, "timeout": timed_out,
        "total": total, "passed": passed, "failed": max(failed, len(fail_lines)),
        "duration_s": dur, "fail_detail": "\n".join(fail_lines[:20]), "tail": tail,
    }


def write_report(results, started_at, elapsed, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    total_files = len(results)
    ok_files = sum(1 for r in results if r["ok"])
    checks = sum(r["total"] for r in results)
    passed_checks = sum(r["passed"] for r in results)
    summary = {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "started_at": started_at, "elapsed_s": round(elapsed, 1),
        "files": total_files, "files_ok": ok_files, "files_failed": total_files - ok_files,
        "checks": checks, "checks_passed": passed_checks, "checks_failed": checks - passed_checks,
        "results": results,
    }
    with open(os.path.join(out_dir, "test-report.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    lines = [
        "# 归墟 · 测试汇总报告",
        "",
        "- 生成时间：%s（耗时 %.0f 秒）" % (summary["generated_at"], elapsed),
        "- 环境：Python %s / %s" % (summary["python"], summary["platform"]),
        "- 结果：**%d / %d 个测试文件通过**，断言 **%d / %d 通过**" % (
            ok_files, total_files, passed_checks, checks) if total_files else "- 未运行任何测试",
        "",
        "## 失败清单" if total_files != ok_files else "## 失败清单（无）",
        "",
    ]
    if total_files != ok_files:
        lines += ["| 测试文件 | 分类 | 失败断言 | 耗时(秒) | 说明 |", "|---|---|---|---|---|"]
        for r in results:
            if not r["ok"]:
                note = "超时" if r["timeout"] else "退出码 %s" % r["exit_code"]
                lines.append("| `%s` | %s | %s | %s | %s |" % (r["file"], r["kind"], r["failed"], r["duration_s"], note))
        for r in results:
            if not r["ok"]:
                lines += ["", "### `%s`" % r["file"], "", "```", (r["fail_detail"] or r["tail"])[:3000], "```"]
        lines.append("")
    lines += ["## 全部结果", "", "| 测试文件 | 分类 | 结果 | 断言（通过/总数） | 耗时(秒) |", "|---|---|---|---|---|"]
    for r in results:
        lines.append("| `%s` | %s | %s | %d / %d | %s |" % (
            r["file"], r["kind"], "通过" if r["ok"] else "**失败**", r["passed"], r["total"], r["duration_s"]))
    md_path = os.path.join(out_dir, "test-report.md")
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return md_path, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="归墟统一测试入口")
    ap.add_argument("-k", "--filter", default="", help="只跑路径包含该关键字的测试文件")
    ap.add_argument("--e2e", action="store_true", help="追加 e2e_*.py（需要 Electron 与桌面环境）")
    ap.add_argument("--only-e2e", action="store_true", help="只跑 e2e_*.py")
    ap.add_argument("-j", "--workers", type=int, default=1, help="并发进程数（默认 1，保证互不干扰）")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="单个测试文件超时秒数")
    ap.add_argument("--list", action="store_true", help="只列出将运行的测试文件")
    ap.add_argument("--report", default=os.path.join(ROOT, "reports"), help="报告输出目录")
    args = ap.parse_args(argv)

    items = discover(include_e2e=args.e2e or args.only_e2e)
    if args.only_e2e:
        items = [it for it in items if it[2] == "e2e"]
    elif not args.e2e:
        items = [it for it in items if it[2] != "e2e"]
    if args.filter:
        items = [it for it in items if args.filter.lower() in it[0].lower()]
    if args.list:
        for rel, _full, kind in items:
            print("%-5s %s" % (kind, rel))
        print("共 %d 个测试文件" % len(items))
        return 0
    if not items:
        print("没有匹配的测试文件")
        return 2

    started_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.time()
    results = []
    if args.workers > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(run_one, it, args.timeout): it for it in items}
            for fut in concurrent.futures.as_completed(futures):
                r = fut.result()
                results.append(r)
                _echo(r, len(results), len(items))
        order = {rel: i for i, (rel, _f, _k) in enumerate(items)}
        results.sort(key=lambda r: order.get(r["file"], 1e9))
    else:
        for it in items:
            r = run_one(it, args.timeout)
            results.append(r)
            _echo(r, len(results), len(items),
                  flush=True)
    md_path, summary = write_report(results, started_at, time.time() - t0, args.report)
    print("")
    print("==== 汇总：%d / %d 个测试文件通过，断言 %d / %d 通过，耗时 %.0f 秒 ====" % (
        summary["files_ok"], summary["files"], summary["checks_passed"], summary["checks"], summary["elapsed_s"]))
    print("报告：%s" % _rel(md_path))
    return 0 if summary["files_failed"] == 0 else 1


def _echo(r, i, n, flush=False):
    flag = "PASS" if r["ok"] else "FAIL"
    line = "[%d/%d] %s %-52s %s 通过 %s/%s  %.1fs" % (
        i, n, flag, r["file"], r["kind"], r["passed"], r["total"], r["duration_s"])
    print(line, flush=True)


if __name__ == "__main__":
    sys.exit(main())
