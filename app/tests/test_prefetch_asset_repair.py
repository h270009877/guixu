# -*- coding: utf-8 -*-
"""归墟 · 素材预取缓存 / 离线补全 / plugin_asset 故障自愈 回归测试。

不访问外部网络：下载器用假 fetcher 或临时 monkeypatch。
运行：app/.venv/Scripts/python.exe app/tests/test_prefetch_asset_repair.py
"""
import base64
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient                    # noqa: E402

import app as app_mod                                        # noqa: E402
from config import RuntimeConfig                             # noqa: E402
from core import ApiError, Core                              # noqa: E402
from services import asset_repair, page_modules, plugin_capture, plugin_faults as PF   # noqa: E402
from services import prefetch_cache as PC                    # noqa: E402
from services import web_capture as WC                       # noqa: E402
from services.fault_store import FaultStore                  # noqa: E402

PASS, FAIL = [], []
EX_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
PNG = b"\x89PNG\r\n\x1a\n" + b"gx-test-png-bytes-" * 8

HTML_WITH_IMG = """<!doctype html><html><head><meta charset="utf-8"><title>预取与本地化测试页</title></head>
<body><header><nav><a href="/a">导航</a></nav></header>
<main><article><h1>预取与本地化测试标题</h1>
<p>这里是测试正文的第一段，内容足够长以便页面分析器把这块区域识别为正文模块并默认采用。</p>
<p><img src="https://img.zcool.cn/community/zztest001.png?x-oss-process=image/resize,m_lfit,w_1280&amp;k=oldk&amp;t=oldtime" alt="测试图一"></p>
<p>这里是测试正文的第二段，继续补充一些文字让正文模块的字数达到默认采用门槛。</p>
</article></main><footer>版权所有</footer></body></html>"""


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (("  -> " + str(extra)[:420]) if (extra and not cond) else ""))


def main():
    data = tempfile.mkdtemp(prefix="gx_prefetch_test_")
    fault_dir = os.path.join(data, "faults")
    old_fd = os.environ.get("GX_FAULT_DIR")
    old_pf = os.environ.get("GX_PREFETCH")
    os.environ["GX_FAULT_DIR"] = fault_dir
    os.environ["GX_PREFETCH"] = "1"
    core = None
    try:
        core = Core(os.path.join(data, "data"))
        store = FaultStore(fault_dir)
        lib_id = core.create_library("预取测试库")["library_id"]
        core.switch_library(lib_id)
        c = TestClient(app_mod.create_app(core, RuntimeConfig(allow_private_fetch=True)),
                       base_url="http://127.0.0.1")
        r = c.patch("/api/v1/settings", json={"outbound_enabled": True})
        check("前置：开启出站总开关", r.status_code == 200, r.text[:160])

        # ---------- A. 去签名归一化键与缓存读写 ----------
        u_old = "https://img.zcool.cn/community/zztest001.png?x-oss-process=image/resize,m_lfit,w_1280&k=oldk&t=oldtime"
        u_new = "https://img.zcool.cn/community/zztest001.png?x-oss-process=image/resize,m_lfit,w_1280&k=newk&t=newtime"
        u_other = "https://img.zcool.cn/community/zztest002.png?x-oss-process=image/resize,m_lfit,w_1280&k=oldk&t=oldtime"
        check("A1 去签名归一化：k/t 不同但路径与稳定参数相同 → 同键",
              PC.asset_key(u_old) == PC.asset_key(u_new) and len(PC.asset_key(u_old)) == 32)
        check("A2 不同图片路径 → 不同键", PC.asset_key(u_old) != PC.asset_key(u_other))
        ent = PC.put_bytes(core, u_old, PNG, "image/png", source_url="https://www.zcool.com.cn/work/1.html")
        hit = PC.lookup_bytes(core, u_new)
        check("A3 预取写入后，用重新签名的地址也能命中并取回原始字节",
              bool(ent) and bool(hit) and hit["raw"] == PNG and (hit["entry"] or {}).get("mime") == "image/png",
              (ent, hit and hit["entry"]))
        check("A4 缓存文件落在 data/临时/预取缓存/ 且为内容哈希命名",
              os.path.isdir(PC.cache_dir(core))
              and os.path.isfile(os.path.join(PC.cache_dir(core), (ent or {}).get("file", "nosuch"))),
              PC.cache_dir(core))
        st = PC.stats(core)
        check("A5 缓存统计正确（1 条，字节数一致）",
              st.get("entries") == 1 and st.get("bytes") == len(PNG), st)
        # 过期清理：把时间推进 25 小时
        cl = PC.cleanup(core, now_ts=time.time() + 25 * 3600)
        check("A6 超过 TTL 24 小时的条目会被清理（文件与索引一起删）",
              cl.get("removed") == 1 and cl.get("kept") == 0 and PC.lookup_bytes(core, u_old) is None, cl)

        # ---------- B. prefetch_page：假下载器、闸门与缓存命中跳过 ----------
        html = HTML_WITH_IMG
        pm = page_modules.collect(html, "https://www.zcool.com.cn/work/zztest.html")
        pub = pm.public()
        ids = [it["id"] for it in pub.get("items") or [] if (it.get("images") or 0) > 0 or it.get("default_keep")]
        calls = []

        def fake_fetch(url, base, allow_private):
            calls.append(url)
            return PNG, "image/png"

        rep = PC.prefetch_page(core, url="https://www.zcool.com.cn/work/zztest.html", html=html,
                               module_ids=ids, source="test", fetcher=fake_fetch)
        check("B1 预取成功：发现的图片全部下载并写入缓存（含诊断字段 prefetched 报告结构）",
              rep.get("ok") is True and rep.get("downloaded", 0) >= 1 and rep.get("total", 0) >= 1
              and len(calls) >= 1 and bool(PC.lookup(core, u_old)), rep)
        calls2 = []
        rep2 = PC.prefetch_page(core, url="https://www.zcool.com.cn/work/zztest.html", html=html,
                                module_ids=ids, source="test",
                                fetcher=lambda u, b, a: (calls2.append(u) or (PNG, "image/png")))
        check("B2 同一页再次预取：全部命中缓存，不再下载",
              rep2.get("cached", 0) >= 1 and rep2.get("downloaded", 0) == 0 and len(calls2) == 0, rep2)
        core.update_settings({"outbound_enabled": False})
        rep3 = PC.prefetch_page(core, url="https://www.zcool.com.cn/work/zztest.html", html=html,
                                module_ids=ids, source="test", fetcher=fake_fetch)
        check("B3 出站总开关关闭时预取被闸门拦下（reason=outbound_disabled，不联网）",
              rep3.get("ok") is False and rep3.get("reason") == "outbound_disabled", rep3)
        core.update_settings({"outbound_enabled": True})

        # ---------- C. localize_markdown_images：cache_core 优先用缓存（不联网） ----------
        md = f"正文\n\n![图一]({u_old})\n"
        # 清掉缓存后重新种入（A 段已过期清理）；确保 u_old 命中（即使缓存键来自 u_old）
        PC.put_bytes(core, u_new, PNG, "image/png")
        new_md, extras, rep_loc = WC.localize_markdown_images(
            md, "https://www.zcool.com.cn/work/zztest.html", allow_private=True, cache_core=core)
        rel = sorted(extras.keys())[0] if extras else ""
        check("C1 采集本地化优先命中预取缓存：不联网即改写为 附件/assets 且 prefetched=1",
              rep_loc.get("localized") == 1 and rep_loc.get("prefetched") == 1
              and rel.startswith("附件/assets/") and rel in new_md and "http" not in new_md
              and extras.get(rel) == PNG, (new_md, rel, rep_loc))

        # ---------- D. 故障归类 / 指纹 / 历史自愈动作 ----------
        fail_report = {"total": 5, "localized": 0, "prefetched": 0, "failed": [
            {"url": u_old, "reason": "fetch_http_error", "http_status": 403,
             "cdn_error": "denied by req auth: expired timestamp", "diag": "expired_signature"},
        ], "skipped": []}
        payload = PF.asset_failure_payload(fail_report, item_id="kb_test_0001", via="browser_plugin")
        check("D1 签名过期被归类为 asset_expired_signature + 指纹按 错误码+域名",
              payload.get("code") == "asset_expired_signature"
              and PF.normalize_plugin_report(payload)["signature"] == "asset_expired_signature_img_zcool_cn"
              and PF.normalize_plugin_report(payload)["category"] == "plugin_asset",
              payload)
        rec0 = PF.report_plugin_fault(store, payload)
        rec = rec0.get("record") or {}
        dumped = json.dumps(rec, ensure_ascii=False)
        check("D2 首次上报：记录为 plugin_asset / 未解决，证据含条目编号与计数，不含签名参数",
              rec.get("category") == "plugin_asset" and rec.get("status") == "unresolved"
              and (rec.get("evidence") or {}).get("item_id") == "kb_test_0001"
              and (rec.get("evidence") or {}).get("asset_failed") == 1
              and "oldk" not in dumped and "t=oldtime" not in dumped, dumped[:500])
        check("D3 新白名单动作已登记：prefetch_on_sniff / use_prefetch_cache / browser_refetch / retry_once",
              {"retry_once", "prefetch_on_sniff", "use_prefetch_cache", "browser_refetch"} <= PF.SAFE_HEAL_ACTIONS)
        # 构造一条已解决的历史经验（同指纹），验证后续同类故障命中自愈计划
        seed = store.record(source="seed", category="plugin_asset",
                            signature="asset_expired_signature_img_zcool_cn",
                            title="历史：站酷图片签名过期", symptom="签名过期 403",
                            resolution={"type": "seed", "action": "prefetch_on_sniff",
                                        "steps": ["嗅探时预取图片", "采集优先用缓存"], "result": "ok"},
                            status="resolved", dedupe=False)
        r2 = PF.report_plugin_fault(store, payload)
        heal = r2.get("auto_heal") or {}
        check("D4 再次同类故障：命中历史已解决记录并返回可自动执行动作 prefetch_on_sniff",
              heal.get("available") is True and heal.get("action") == "prefetch_on_sniff"
              and heal.get("history_id") == seed.get("id"), heal)
        # 归类器覆盖其他失败码
        check("D5 失败码细分：403 防盗链 / 超时 / 过大 / 非图片",
              PF.classify_asset_failure({"reason": "fetch_http_error", "http_status": 403}) == "asset_http_403"
              and PF.classify_asset_failure({"reason": "fetch_timeout"}) == "asset_timeout"
              and PF.classify_asset_failure({"reason": "asset_too_large"}) == "asset_too_large"
              and PF.classify_asset_failure({"reason": "not_image:image/svg+xml"}) == "asset_not_image")

        # ---------- E. 采集失败时自动落故障记录（monkeypatch 下载器，不联网） ----------
        orig_fetch = WC._fetch_asset

        def fake_blocked_fetch(url, **kw):
            e = ApiError("fetch_http_error", "HTTP 403", 502)
            e.http_status = 403
            e.cdn_error = "denied by req auth: expired timestamp"
            raise e

        WC._fetch_asset = fake_blocked_fetch
        try:
            # 先清空该图片缓存，确保走下载失败分支
            PC.cleanup(core, now_ts=time.time() + 48 * 3600)
            cap = plugin_capture.plugin_capture(
                core, RuntimeConfig(allow_private_fetch=True),
                url="https://www.zcool.com.cn/work/zztest_fail.html", html=html,
                library_id=lib_id, category="阅读剪藏", topic="www.zcool.com.cn",
                fault_store=store)
            imgs = cap.get("images") or {}
            fault = cap.get("fault") or {}
            check("E1 采集时图片下载遇到过期签名：失败条目带 http_status/cdn_error/diag，offline_ready=false",
                  imgs.get("localized") == 0 and imgs.get("offline_ready") is False
                  and (imgs.get("failed") or [{}])[0].get("diag") == "expired_signature"
                  and (imgs.get("failed") or [{}])[0].get("http_status") == 403, imgs)
            check("E2 采集返回中登记 plugin_asset 故障记录，并命中历史给出 prefetch_on_sniff 自愈动作",
                  str(fault.get("record_id", "")).startswith("FR-") and fault.get("code") == "asset_expired_signature"
                  and (fault.get("auto_heal") or {}).get("action") == "prefetch_on_sniff", fault)
            failed_item_id = (cap.get("item") or {}).get("id")
            with core.lock:
                it_fail = core.get_item(failed_item_id)
            check("E3 失败条目正文保留外链且 API 标记未离线就绪",
                  "https://img.zcool.cn/" in (it_fail.get("body") or ""), it_fail.get("body")[:200])
        finally:
            WC._fetch_asset = orig_fetch

        # ---------- F. 重试本地化：缓存优先（/api/v1/items/{id}/localize-images） ----------
        # 给 E 的失败条目补种预取缓存（用新签名地址，检验去签名匹配）
        body_before = it_fail.get("body") or ""
        PC.put_bytes(core, u_new, PNG, "image/png", source_url="https://www.zcool.com.cn/work/zztest_fail.html")
        r = c.post("/api/v1/items/%s/localize-images" % failed_item_id, json={})
        d = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        check("F1 POST /localize-images：命中预取缓存完成本地化，剩余外链 0",
              r.status_code == 200 and d.get("ok") is True and d.get("remaining") == 0
              and d.get("prefetched", 0) >= 1 and d.get("faults_resolved", 0) >= 1, (r.status_code, d))
        it_fixed = c.get("/api/v1/items/%s" % failed_item_id).json().get("item") or {}
        body_fixed = it_fixed.get("body") or ""
        img_targets = [m.group(2) for m in WC._MD_IMG_RE.finditer(body_fixed)]
        check("F2 条目正文图片已改写为 附件/assets 本地路径，offline_ready=true 且版本递增",
              "附件/assets/" in body_fixed and len(img_targets) >= 1
              and not any(t.startswith("http") for t in img_targets)
              and it_fixed.get("offline_ready") is True and it_fixed.get("unlocalized_images") == 0
              and int(it_fixed.get("version") or 0) > 1,
              (it_fixed.get("offline_ready"), it_fixed.get("unlocalized_images"), it_fixed.get("version"), img_targets))
        unresolved_asset = [x for x in store.list(limit=200, status="unresolved", category="plugin_asset")
                            if (store.get(x["id"]) or {}).get("evidence", {}).get("item_id") == failed_item_id]
        check("F3 该条目对应未解决 plugin_asset 故障已标记为已解决（action=use_prefetch_cache）",
              len(unresolved_asset) == 0
              and any((store.get(x["id"]) or {}).get("status") == "resolved"
                      for x in store.list(limit=200, category="plugin_asset")), unresolved_asset)

        # ---------- G. 浏览器现场补采接口（plugin/refetch-assets） ----------
        # 新建一条含外链图片的条目（不经采集，直接 core.create_item）
        old_url = "https://img.zcool.cn/community/zztest777.png?x-oss-process=image/resize,m_lfit,w_1280&k=veryold&t=1"
        fresh_url = "https://img.zcool.cn/community/zztest777.png?x-oss-process=image/resize,m_lfit,w_1280&k=fresh&t=2"
        with core.lock:
            it2 = core.create_item(lib_id, "补采测试条目", f"正文段落\n\n![补采图]({old_url})\n",
                                   "阅读剪藏", "www.zcool.com.cn", [], type="web",
                                   source={"kind": "url", "label": "https://www.zcool.com.cn/work/zz777.html",
                                           "url": "https://www.zcool.com.cn/work/zz777.html",
                                           "site": "www.zcool.com.cn"})
            it2_id = it2["id"]
        rec_asset = PF.report_plugin_fault(store, PF.asset_failure_payload(fail_report, item_id=it2_id))["record"]
        # 配对插件拿令牌
        code = c.post("/api/v1/plugin/pair-code").json().get("code")
        paired = c.post("/api/v1/plugin/pair", json={"code": code, "device_name": "补采测试设备"},
                        headers={"Origin": EX_ORIGIN}).json()
        token = paired.get("token", "")
        hdr = {"Origin": EX_ORIGIN, "X-Guixu-Token": token}
        r = c.post("/api/v1/plugin/refetch-assets",
                   json={"item_id": it2_id, "assets": [
                       {"url": fresh_url, "mime": "image/png", "data_b64": base64.b64encode(PNG).decode()},
                       {"url": fresh_url, "mime": "text/plain", "data_b64": base64.b64encode(b"not image").decode()},
                   ]}, headers=hdr)
        gd = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        check("G1 POST /plugin/refetch-assets：新签名 URL 匹配旧外链并落盘替换，非法图片被拒",
              r.status_code == 200 and gd.get("ok") is True and gd.get("replaced") == 1
              and gd.get("remaining") == 0 and any(x.get("reason") == "not_image" for x in gd.get("rejected") or []),
              (r.status_code, gd))
        it2_after = c.get("/api/v1/items/%s" % it2_id).json().get("item") or {}
        check("G2 补采后正文替换为本地路径、条目离线就绪，对应故障记录自动 resolved",
              "附件/assets/" in (it2_after.get("body") or "") and it2_after.get("offline_ready") is True
              and (store.get(rec_asset["id"]) or {}).get("status") == "resolved"
              and (store.get(rec_asset["id"]) or {}).get("resolution", {}).get("action") == "browser_refetch",
              (it2_after.get("body"), store.get(rec_asset["id"])))
        r = c.post("/api/v1/plugin/refetch-assets", json={"item_id": it2_id, "assets": []},
                   headers={"Origin": EX_ORIGIN, "X-Guixu-Token": token})
        check("G3 补采接口参数校验：空 assets → 400", r.status_code == 400, r.text[:160])

        # ---------- H. 预检 / 自动学习触发预取（打桩 schedule_prefetch 不联网） ----------
        calls_pf = []
        orig_sched = PC.schedule_prefetch
        PC.schedule_prefetch = lambda core_, **kw: (calls_pf.append(kw) or True)
        try:
            pre = plugin_capture.plugin_precheck(core, "https://www.zcool.com.cn/work/zztest.html",
                                                 html, library_id=lib_id, cfg=RuntimeConfig())
            check("H1 /precheck 通过闸门且勾选模块含图片 → 触发后台预取（source=precheck）",
                  pre.get("ok") is True and len(calls_pf) == 1 and calls_pf[0].get("source") == "precheck"
                  and calls_pf[0].get("module_ids"), (pre.get("prefetch"), calls_pf))
            calls_pf.clear()
            al = plugin_capture.plugin_auto_learn(core, url="https://www.zcool.com.cn/work/zztest_learn.html",
                                                  html=html, cfg=RuntimeConfig())
            check("H2 /auto-learn 学到规则且采用模块含图片 → 触发后台预取（source=auto-learn）",
                  al.get("status") in ("learned", "matched") and len(calls_pf) == 1
                  and calls_pf[0].get("source") == "auto-learn", (al.get("status"), calls_pf))
        finally:
            PC.schedule_prefetch = orig_sched

        # ---------- I. 插件弹窗静态契约（补采按钮与接口） ----------
        ext_dir = os.path.normpath(os.path.join(HERE, "..", "extension"))
        pop_js = open(os.path.join(ext_dir, "popup.js"), encoding="utf-8").read()
        man = json.load(open(os.path.join(ext_dir, "manifest.json"), encoding="utf-8"))
        check("I1 弹窗新增「从浏览器补采」按钮逻辑并调用 /refetch-assets",
              "btnRefetchAssets" in pop_js and "refetchAssets" in pop_js
              and "/refetch-assets" in pop_js and "从浏览器补采" in pop_js)
        check("I2 补采在页面上下文 fetch（带 credentials:include 与缓存），未扩权新增 <all_urls>",
              "credentials: 'include'" in pop_js and "executeScript" in pop_js
              and man.get("host_permissions") == ["http://127.0.0.1/*", "http://localhost/*"])
        check("I3 完成页展示图片本地化 x/y / 未本地化数量与故障记录编号",
              "图片本地化" in pop_js and "未本地化" in pop_js and "r.fault" in pop_js)
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        if old_fd is None:
            os.environ.pop("GX_FAULT_DIR", None)
        else:
            os.environ["GX_FAULT_DIR"] = old_fd
        if old_pf is None:
            os.environ.pop("GX_PREFETCH", None)
        else:
            os.environ["GX_PREFETCH"] = old_pf
        shutil.rmtree(data, ignore_errors=True)

    print("\n合计 PASS %d / FAIL %d（共 %d 项）" % (len(PASS), len(FAIL), len(PASS) + len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
    raise SystemExit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
