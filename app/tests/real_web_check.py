# -*- coding: utf-8 -*-
"""归墟 v0.2 · M1 真实联网验证（可选，不纳入默认回归；需要外网）。

用法：app/.venv/Scripts/python app/tests/real_web_check.py [URL] [数据目录]
默认抓取一个公开中文网页 → 抽取正文 → 入库到临时数据目录，并核对落盘文件、日志链与检索。
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient      # noqa: E402

from app import create_app                     # noqa: E402
from config import RuntimeConfig               # noqa: E402
from core import Core                          # noqa: E402
from seed import seed_if_empty                 # noqa: E402

DEFAULT_URL = "https://www.ruanyifeng.com/blog/2024/01/weekly-issue-285.html"


def main():
    url = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else DEFAULT_URL
    keep = len(sys.argv) > 2 and sys.argv[2]
    data = sys.argv[2] if keep else tempfile.mkdtemp(prefix="gx_real_")
    core = Core(data)
    seed_if_empty(core)
    app = create_app(core, RuntimeConfig())           # 生产配置：内网/本机地址一律拒绝
    c = TestClient(app, base_url="http://127.0.0.1")
    try:
        c.patch("/api/v1/settings", json={"outbound_enabled": True})
        lib = next(l for l in c.get("/api/v1/libraries").json()["libraries"] if l["mode"] == "standard")
        r = c.post("/api/v1/capture/web", json={
            "url": url, "library_id": lib["library_id"],
            "category": "阅读剪藏", "topic": "真实抓取验证", "tags": "真实抓取, 网页剪藏"})
        print("HTTP", r.status_code)
        if r.status_code != 201:
            print(r.text[:600])
            return 1
        d = r.json()
        it, cap = d["item"], d["capture"]
        print(json.dumps({k: it[k] for k in ("id", "title", "type", "source", "category", "topic", "tags", "folder")},
                         ensure_ascii=False, indent=2))
        print(json.dumps({k: cap[k] for k in ("url", "final_url", "http_status", "encoding_used", "bytes",
                                              "elapsed_ms", "char_count", "extractor", "snapshot_file")},
                         ensure_ascii=False, indent=2))
        md = it["body"]
        print("BODY_HEAD:", md[:240].replace("\n", " | "))
        print("BODY_TAIL:", md[-200:].replace("\n", " | "))
        folder = os.path.join(data, *it["folder"].split("/"))
        for rel in ("正文.md", "清单.json", "版本/v0001.md", "操作日志.jsonl", "扩展/原始页面.html", "扩展/抓取信息.json"):
            p = os.path.join(folder, *rel.split("/"))
            print("FILE", rel, os.path.getsize(p) if os.path.isfile(p) else "MISSING")
        logs = c.get("/api/v1/logs?limit=30").json()["logs"]
        print("LOGS_HEAD:", [x["action"] for x in logs[:8]])
        lv = c.get("/api/v1/logs/verify").json()
        print("CHAIN_OK:", lv["software_log"]["ok"], "ITEM_BAD:", lv["item_logs_bad"])
        q = (it["title"] or "")[:5]
        sr = c.get("/api/v1/search", params={"q": q, "library_id": lib["library_id"]}).json()
        print("SEARCH", repr(q), "hits", sr["hits"], "found_new", any(h["id"] == it["id"] for h in sr["results"]))
        print("DATA_DIR:", data)
        return 0
    finally:
        core.close()
        if not keep:
            shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
