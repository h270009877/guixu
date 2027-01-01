#!/usr/bin/env python3
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""Build fingerprinted, minified, precompressed browser assets.

Usage:
  python app/tools/build_frontend.py --esbuild <esbuild-path> [--node <node-path>]

Outputs to app/web/dist (hash-named files + assets.json). The original readable
sources are never overwritten. Runtime only needs Python; esbuild and Node are
build-time prerequisites because the repository intentionally has no npm setup.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DEFAULT = os.path.realpath(os.path.join(HERE, "..", "web"))
ASSET_RE = re.compile(r'''(?:href|src)=["'](/[^"'?#]+\.(?:css|js))(?:\?[^"']*)?["']''')
QUOTED_LOCAL_RE = re.compile(r'''(["'])/([^"'?#]+\.(?:css|js))(?:\?[^"']*)?\1''')
DYNAMIC_VENDOR = "vendor/simple-mind-map/simpleMindMap.esm.min.js"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _output_name(rel, digest):
    folder, name = os.path.split(rel)
    stem, ext = os.path.splitext(name)
    stem = stem[:-4] if stem.endswith(".min") else stem
    return os.path.join(folder, "%s.%s.min%s" % (stem, digest[:12], ext)).replace(os.sep, "/")


def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, **kw)


def _resolve_exe(value):
    """允许传命令名（如 node / esbuild），也允许传相对/完整路径；统一返回绝对路径。

    注意：Windows 上 .cmd 批处理用相对路径直接交给 CreateProcess 会失败（需要绝对路径）。
    """
    if not value:
        return None
    if os.path.isfile(value):
        return os.path.abspath(value)
    found = shutil.which(value)
    return os.path.abspath(found) if found else value


def main():
    ap = argparse.ArgumentParser(description="构建归墟前端指纹化压缩产物（不修改可读源码）")
    ap.add_argument("--web-dir", default=WEB_DEFAULT)
    ap.add_argument("--esbuild", default=os.environ.get("GX_ESBUILD") or shutil.which("esbuild"))
    ap.add_argument("--node", default=os.environ.get("GX_NODE") or shutil.which("node"))
    args = ap.parse_args()
    args.esbuild = _resolve_exe(args.esbuild)
    args.node = _resolve_exe(args.node)
    web = os.path.realpath(args.web_dir)
    if not args.esbuild or not os.path.isfile(args.esbuild):
        ap.error("需要 esbuild 可执行文件：用 --esbuild 指定，或放入 PATH / 设置 GX_ESBUILD")
    if not args.node or not os.path.isfile(args.node):
        ap.error("需要 Node（生成 br/gzip）：用 --node 指定，或放入 PATH / 设置 GX_NODE")
    index_path = os.path.join(web, "index.html")
    with open(index_path, "r", encoding="utf-8", newline="") as f:
        html = f.read()
    refs = []
    for m in ASSET_RE.finditer(html):
        rel = m.group(1).lstrip("/")
        if rel not in refs:
            refs.append(rel)
    html_ref_count = len(refs)
    if DYNAMIC_VENDOR not in refs:
        refs.append(DYNAMIC_VENDOR)
    # The vendor module is loaded dynamically. Build it first so office-mind.js
    # can point its SRC constant at the fingerprinted URL.
    refs.sort(key=lambda x: (x != DYNAMIC_VENDOR, x))
    dist = os.path.join(web, "dist")
    if os.path.exists(dist):
        if not os.path.isfile(os.path.join(dist, "assets.json")):
            raise SystemExit("拒绝清理非本工具生成的 dist 目录（缺少 assets.json）")
        shutil.rmtree(dist)
    os.makedirs(dist)
    entries = {}
    vendor_url = ""
    for rel in refs:
        src = os.path.realpath(os.path.join(web, rel))
        if not src.startswith(web + os.sep) or not os.path.isfile(src):
            raise SystemExit("资源不存在或越界: " + rel)
        raw = open(src, "rb").read()
        vendor_min = rel.endswith(".min.js") or rel.endswith(".min.css")
        if vendor_min:
            out = raw
            minified = False
        else:
            text = raw.decode("utf-8")
            if rel == "office-mind.js":
                old = "'/" + DYNAMIC_VENDOR + "'"
                new = "'" + vendor_url + "'"
                if text.count(old) != 1:
                    raise SystemExit("office-mind.js 的动态 vendor 引用发生变化，拒绝盲目替换")
                text = text.replace(old, new)
                cmd = [args.esbuild, "--loader=js", "--sourcefile=" + src,
                       "--charset=utf8", "--legal-comments=eof", "--log-level=warning"]
                cmd += ["--minify-whitespace", "--minify-syntax"]
                out = _run(cmd, input=text.encode("utf-8")).stdout
                minified = True
                digest = _sha(out)
                output = _output_name(rel, digest)
                url = "/dist/" + output
                dst = os.path.join(dist, output)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                open(dst, "wb").write(out)
                entries[rel] = {"url": url, "output": output, "sha256": digest,
                                "source_bytes": len(raw), "output_bytes": len(out), "minified": minified}
                continue
            cmd = [args.esbuild, src, "--charset=utf8", "--legal-comments=eof", "--log-level=warning"]
            if rel == "app.js":
                # v0.30.0：app.js 已拆成 ES Module（modules/*.js）→ 入口整体打包成一个 ESM 产物；
                # dist 的 HTML 仍以 <script type="module"> 加载它。
                cmd += ["--bundle", "--format=esm", "--target=es2022"]
            cmd += ["--minify"] if rel.endswith(".css") else ["--minify-whitespace", "--minify-syntax"]
            out = _run(cmd).stdout
            minified = True
        digest = _sha(out)
        output = _output_name(rel, digest)
        url = "/dist/" + output
        dst = os.path.join(dist, output)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "wb").write(out)
        entries[rel] = {"url": url, "output": output, "sha256": digest,
                        "source_bytes": len(raw), "output_bytes": len(out), "minified": minified}
        if rel == DYNAMIC_VENDOR:
            vendor_url = url
    # Rewrite browser HTML to immutable, hash-named assets. The source index
    # remains byte-for-byte unchanged for non-browser clients and old tests.
    def repl(m):
        rel = m.group(2)
        if rel in entries:
            return m.group(1) + entries[rel]["url"] + m.group(1)
        return m.group(0)
    optimized_html = QUOTED_LOCAL_RE.sub(repl, html)
    if optimized_html.count("/dist/") != html_ref_count:
        raise SystemExit("HTML 资源引用重写不完整")
    html_bytes = optimized_html.encode("utf-8")
    html_hash = _sha(html_bytes)[:12]
    html_out = "index.%s.html" % html_hash
    open(os.path.join(dist, html_out), "wb").write(html_bytes)
    helper = os.path.join(HERE, "precompress_assets.mjs")
    stats = json.loads(_run([args.node, helper, dist]).stdout.decode("utf-8"))
    for rel, entry in entries.items():
        s = stats.get(entry["output"], {})
        entry["br_bytes"] = s.get("br")
        entry["gzip_bytes"] = s.get("gzip")
    html_entry = {"url": "/dist/" + html_out, "output": html_out, "sha256": _sha(html_bytes), "source_bytes": len(html.encode("utf-8")),
                  "output_bytes": len(html_bytes), "br_bytes": stats.get(html_out, {}).get("br"),
                  "gzip_bytes": stats.get(html_out, {}).get("gzip")}
    manifest = {"schema": 1, "assets": entries, "html": html_entry}
    tmp = os.path.join(dist, "assets.json.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, os.path.join(dist, "assets.json"))
    total_raw = sum(v["output_bytes"] for v in entries.values())
    total_br = sum(v["br_bytes"] or 0 for v in entries.values())
    total_gz = sum(v["gzip_bytes"] or 0 for v in entries.values())
    print(json.dumps({"assets": len(entries), "html": html_entry["output"],
                      "minified_bytes": total_raw, "br_bytes": total_br, "gzip_bytes": total_gz},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
