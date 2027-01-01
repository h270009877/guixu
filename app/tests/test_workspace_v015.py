# -*- coding: utf-8 -*-
"""归墟 v0.15.0 · 工作区体验加固回归测试（P0-1 闸门 / P0-2 守卫与冲突三选一 / P0-3 请求令牌 / P1-1 历史版本）。

运行：app/.venv/Scripts/python app/tests/test_workspace_v015.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core, write_text_atomic              # noqa: E402

PASS, FAIL = [], []



def _gx_web_js(web_dir):
    """v0.30.0：前端拆为 app.js + modules/*.js（ES Module），契约串在合并文本中查找。"""
    paths = [os.path.join(web_dir, "app.js")]
    mdir = os.path.join(web_dir, "modules")
    if os.path.isdir(mdir):
        paths += [os.path.join(mdir, _f) for _f in sorted(os.listdir(mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in paths)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def ecode(r):
    try:
        return (r.json().get("error") or {}).get("code")
    except Exception:
        return None


def rd(fn):
    return open(fn, encoding="utf-8").read()


def main():
    data = tempfile.mkdtemp(prefix="gx_ws_v015_test_")
    try:
        core = Core(data)
        lib_id = core.create_library("工作区加固测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        idx = rd(os.path.join(WEB, "index.html"))
        js = _gx_web_js(WEB)
        be = rd(os.path.join(WEB, "body-edit.js"))
        oc = rd(os.path.join(WEB, "office-core.js"))
        oi = rd(os.path.join(WEB, "office-inline.js"))
        om = rd(os.path.join(WEB, "office-mind.js"))
        acss = rd(os.path.join(WEB, "app.css"))
        items_py = rd(os.path.join(SERVER, "routers", "items.py"))
        ver_py = rd(os.path.join(SERVER, "services", "versions.py"))

        # ================= 0) 静态断言：P0-1 闸门 / P0-2 / P0-3 / P1-1 =================
        check("首页：静态资源版本参数与副标题同步（当前版本）",
              'v=0.20.0' in idx and '本地知识库 · v0.20.0' in idx and 'v=0.14.1' not in idx, "")

        seg = js[js.index("if (act === 'ctx')"):]
        seg = seg[:seg.index("/* 关闭嵌入的办公编辑器后")]
        check("P0-1：正文菜单「复制为 AI 上下文」先看 export_blocked 再复制；拦截提示写明白名单 / 敏感库；未保存时提示「编辑中内容」；仍保留 /export 回退",
              "if (it.export_blocked)" in seg and "禁止复制为 AI 上下文" in seg
              and "受软件保护" in seg and "敏感库" in seg and "编辑中内容，尚未保存" in seg
              and seg.index("if (it.export_blocked)") < seg.index("BodyEdit.getMarkdown()")
              and "/export?format=md" in seg, seg[:300])
        check("P0-1：顶栏 #btnCtx 仍走 /export 接口（服务端闸门与日志不变）；导出 Markdown / 图文笔记逻辑未改",
              "const d = await api('/items/' + encodeURIComponent(it.id) + '/export?format=md'); copyText(d.content" in js
              and "if (!it.export_blocked) exportItem();" in js and "if (!it.export_blocked) exportNoteHtml();" in js, "")

        lib_seg = js[js.index("$('#libSelect').onchange = e => {"):]
        lib_seg = lib_seg[:lib_seg.index("/* 顶栏：胶囊搜索 */")]
        check("P0-2：切换知识库前先守卫（办公嵌入 → closeEmbed；正文 dirty → unsavedBox「并切换知识库」），先恢复下拉显示、确认后才切库",
              "OfficeUI.closeEmbed(() => { go(); })" in lib_seg
              and "BodyEdit.unsavedBox(() => { go(); }, '并切换知识库')" in lib_seg
              and "sel.value = prev || ''" in lib_seg and "const target = sel.value, prev = state.curLib;" in lib_seg,
              lib_seg[:300])
        check("P0-2：切库开始时作废在途详情请求（invalidateDetailRequests）",
              "invalidateDetailRequests()" in lib_seg and "function invalidateDetailRequests()" in js, "")

        check("P0-2：BodyEdit 捕获 version_conflict 弹三选一（继续编辑「data-close」/ 复制我的修改 #cfCopy / 重新加载最新 #cfReload）",
              "function conflictBox(inst, after, info)" in be and 'id="cfCopy"' in be and 'id="cfReload"' in be
              and "conflictBox(inst, after, { savedCount: inlineSaved }); return false;" in be
              and "async function save(after)" in be and "save(after)" in be and "closeModal(); if (after) after();" in be, "")
        check("P0-2：冲突框选择后不静默丢字 —— 继续编辑保持 dirty（data-close）、复制取编辑区当前 Markdown、重新加载先清 dirty/草稿再 reloadLatestItem，失败回 dirty",
              "data-close>继续编辑</button><button class=\"btn\" id=\"cfCopy\"" in be
              and "editHtmlToMd(inst.article, inst.item.id)" in be
              and "OfficeInline.recoverySnapshot(inst.item.id)" in be
              and "inst.dirty = false;" in be and "if (!ok && cur === inst) { inst.dirty = true; setState('dirty'); }" in be
              and "function reloadLatestItem(id, after)" in js and "if (state.bodyDraft && state.bodyDraft.itemId === id) state.bodyDraft = null;" in js, "")
        check("P0-2：状态可读 —— #beState 带 role=status aria-live=polite；#oeState 与嵌入态 #oeTailState 同样播报",
              'id="beState" role="status" aria-live="polite" aria-atomic="true"' in be
              and 'id="oeState" role="status" aria-live="polite" aria-atomic="true"' in oc
              and 'id="oeTailState" role="status" aria-live="polite" aria-atomic="true"' in oc, "")
        check("内联审查回归：导图快捷键只放行当前内联块（焦点作用域 + vendor 过滤器），画板/导图/多导图不串键",
              "let activeScopeNode = null;" in oi and "function noteScope(target)" in oi
              and "document.addEventListener('pointerdown', (e) => noteScope(e.target), true);" in oi
              and "document.addEventListener('focusin', (e) => noteScope(e.target), true);" in oi
              and "return !st.dead && st.node === activeScopeNode;" in oi
              and "const shortcutGuard = typeof ctx.shortcutGuard === 'function' ? ctx.shortcutGuard : null;" in om
              and "customCheckEnableShortcut: shortcutGuard ? function (e) {" in om
              and "if (!shortcutGuard()) return false;" in om, "")
        check("内联审查回归：hydrate 后重新绑定办公块按钮（正文 undo/redo 重绘后独立打开/删除不失效）",
              "if (typeof bindBodyOfficeActs === 'function')" in oi
              and "bindBodyOfficeActs((stt && stt.item) || item);" in oi, "")
        check("内联审查回归：多块保存逐块携带 expected_item_version，前块成功后沿用返回的新版本，防跨窗口覆盖正文",
              "async function saveAll(itemId, opts)" in oi
              and "if (expectedItemVersion != null) payload.expected_item_version = expectedItemVersion;" in oi
              and "if (d.item_version != null) expectedItemVersion = d.item_version;" in oi
              and "else if (d.item && d.item.version != null) expectedItemVersion = d.item.version;" in oi
              and "savedCount: savedBlocks.length, savedBlocks: savedBlocks.slice(), itemVersion: expectedItemVersion" in oi, "")
        check("内联审查回归：部分保存冲突文案准确，复制恢复包含未保存块的 JSON 快照",
              "本次已先保存了 ${savedCount} 个内联办公块" in be
              and "OfficeInline.recoverySnapshot(inst.item.id)" in be
              and "format: 'guixu-inline-blocks-v1'" in be
              and "function recoverySnapshot(itemId)" in oi
              and "out.push({ blockId: st.bid, kind: st.kind, title: st.title || '未命名', version: st.version, model: clone(model) });" in oi, "")

        open_fn = js[js.index("async function openItem(id, opts = {})"):js.index("function itemById(id)")]
        check("P0-3：openItem 领自增令牌；响应回来若令牌过期直接丢弃（不写 state.item / 不弹旧错误）；自动打开办公编辑器定时器同样校验",
              "const openTok = reqToken('open');" in open_fn
              and "if (reqStale('open', openTok)) return;" in open_fn
              and "catch (e) { if (!reqStale('open', openTok)) toast(e.message); }" in open_fn
              and "if (reqStale('open', openTok)) return;\n      if (!state.item || state.item.id !== id" in open_fn, "")
        check("P0-3：loadSummary / loadSimilar / 操作日志 / 版本列表 均带令牌，旧响应不覆盖新条目",
              all(k in js for k in ("const tok = reqToken('summary');", "if (reqStale('summary', tok) || !state.item || state.item.id !== id) return;",
                                    "const tok = reqToken('similar');", "if (reqStale('similar', tok) || !state.item || state.item.id !== id) return;",
                                    "const logTok = reqToken('events');", "if (reqStale('events', logTok) || !state.item || state.item.id !== it.id) return;",
                                    "const tok = reqToken('versions');", "if (reqStale('versions', tok) || !state.item || state.item.id !== it.id) return;")),
              "")

        check("P1-1 前端：版本页签先读 /versions；失败时回退原静态「当前版本」页（renderVerLegacy，与旧版一致）",
              "api('/items/' + encodeURIComponent(it.id) + '/versions')" in js
              and "function renderVerLegacy(it)" in js and "renderVerLegacy(it); return;" in js
              and "state.versions = { itemId: it.id, itemVersion: it.version, ok: false }" in js, "")
        check("P1-1 前端：列表 / 查看 / 对比差异 / 恢复按钮齐全；恢复走 POST /versions/{v}/restore 带 expected_version，先弹确认",
              all(k in js for k in ("function paintVersions()", "function bindVersionTab(it, st)", "data-ver-view", "data-ver-restore",
                                    "id=\"verDiffBtn\"", "function versionLineDiff(a, b)", "function versionRestorePrompt(it, ver)",
                                    "function doRestoreVersion(itemId, ver)", "/versions/' + encodeURIComponent(ver) + '/restore'",
                                    "expected_version: curV", "恢复为此版本", "旧版本快照（v1 … v${curV}）都会保留")), "")
        check("P1-1 样式：差异面板（新增 / 删除 / 未变）与原文本查看样式已加入 app.css",
              all(k in acss for k in (".ver-history .ver-tools", ".ver-diff", ".vd-add", ".vd-del", ".vd-same", ".ver-history .ver-md")), "")
        check("P1-1 后端：路由已注册 GET /versions、GET /versions/{version}、POST /versions/{version}/restore；新服务独立成 services/versions.py",
              '@router.get("/{item_id}/versions")' in items_py and '@router.get("/{item_id}/versions/{version}")' in items_py
              and '@router.post("/{item_id}/versions/{version}/restore")' in items_py
              and "def list_versions(core, item_id):" in ver_py and "def get_version(core, item_id, version):" in ver_py
              and "def restore_version(core, item_id, version, expected_version=None):" in ver_py, "")

        # ================= 1) 准备条目：3 个版本 =================
        r = c.post("/api/v1/items", json={"title": "版本历史测试", "body": "v1 第一版\n", "category": "未分类", "topic": "通用", "tags": ["初始"]})
        check("准备：新建条目成功 v1", r.status_code == 201, r.text[:120])
        iid = r.json()["item"]["id"]
        r = c.patch("/api/v1/items/" + iid, json={"body": "v2 第二版\n新增一行\n", "expected_version": 1})
        check("准备：保存第二版", r.status_code == 200 and r.json()["item"]["version"] == 2, r.text[:120])
        r = c.patch("/api/v1/items/" + iid, json={"body": "v3 第三版\n", "expected_version": 2})
        check("准备：保存第三版", r.status_code == 200 and r.json()["item"]["version"] == 3, r.text[:120])

        # ================= 2) P1-1 列表 / 读取 =================
        r = c.get("/api/v1/items/" + iid + "/versions")
        d = r.json()
        vs = d.get("versions") or []
        check("GET /versions：200，倒序 3 条（v3 当前 / v2 / v1）",
              r.status_code == 200 and d.get("ok") is True and d.get("current_version") == 3 and d.get("count") == 3
              and [v["version"] for v in vs] == [3, 2, 1] and [v["current"] for v in vs] == [True, False, False], d)
        check("VersionEntry 字段齐全：version / updated_at / chars / sha256 / current；字数为去空白字符数（v1=5、v2=9、v3=5）",
              all(set(v) >= {"version", "updated_at", "chars", "sha256", "current"} for v in vs)
              and [v["chars"] for v in vs] == [5, 9, 5]
              and all(re_ok(v["sha256"], v["updated_at"]) for v in vs), vs)

        r = c.get("/api/v1/items/" + iid + "/versions/1")
        d = r.json()
        check("GET /versions/1：返回 v1 正文（不含 YAML 头）、current=false、chars=5",
              r.status_code == 200 and d.get("markdown") == "v1 第一版\n" and d.get("current") is False and d.get("chars") == 5, d)
        r = c.get("/api/v1/items/" + iid + "/versions/3")
        check("GET /versions/3（当前版）：markdown 与当前正文一致、current=true",
              r.status_code == 200 and r.json().get("markdown") == "v3 第三版\n" and r.json().get("current") is True, r.text[:200])
        for bad in ("99", "abc", "0", "-1"):
            r = c.get("/api/v1/items/" + iid + "/versions/" + bad)
            check(f"GET /versions/{bad} → 404 version_not_found", r.status_code == 404 and ecode(r) == "version_not_found", (r.status_code, r.text[:120]))
        r = c.get("/api/v1/items/kb_not_exist_999/versions")
        check("GET /versions（不存在的条目）→ 404 item_not_found", r.status_code == 404 and ecode(r) == "item_not_found", (r.status_code, r.text[:120]))

        # 当前版本快照缺失时用 正文.md 兜底补出当前版本一条
        snap3 = os.path.join(core._path_of(iid), "版本", "v0003.md")
        os.remove(snap3)
        r = c.get("/api/v1/items/" + iid + "/versions")
        d = r.json()
        check("当前版本快照缺失：列表仍含当前版（用正文.md 兜底，chars=5、current=true）",
              r.status_code == 200 and d.get("count") == 3 and d["versions"][0]["version"] == 3
              and d["versions"][0]["current"] is True and d["versions"][0]["chars"] == 5, d)
        write_text_atomic(snap3, rd(os.path.join(core._path_of(iid), "正文.md")))

        # ================= 3) P1-1 恢复校验 =================
        r = c.post("/api/v1/items/" + iid + "/versions/1/restore", json={})
        check("恢复：缺 expected_version → 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:120]))
        r = c.post("/api/v1/items/" + iid + "/versions/1/restore", json={"expected_version": "x"})
        check("恢复：expected_version 非整数 → 400 bad_request", r.status_code == 400 and ecode(r) == "bad_request", (r.status_code, r.text[:120]))
        r = c.post("/api/v1/items/" + iid + "/versions/1/restore", json={"expected_version": 2})
        check("恢复：expected_version 过期 → 409 version_conflict（正文不变）",
              r.status_code == 409 and ecode(r) == "version_conflict" and c.get("/api/v1/items/" + iid).json()["item"]["body"] == "v3 第三版\n",
              (r.status_code, r.text[:120]))
        r = c.post("/api/v1/items/" + iid + "/versions/3/restore", json={"expected_version": 3})
        check("恢复：目标就是当前版本 → 400 same_version", r.status_code == 400 and ecode(r) == "same_version", (r.status_code, r.text[:120]))
        r = c.post("/api/v1/items/" + iid + "/versions/99/restore", json={"expected_version": 3})
        check("恢复：目标版本不存在 → 404 version_not_found", r.status_code == 404 and ecode(r) == "version_not_found", (r.status_code, r.text[:120]))

        # ================= 4) P1-1 恢复成功 =================
        r = c.post("/api/v1/items/" + iid + "/versions/1/restore", json={"expected_version": 3})
        d = r.json()
        check("恢复 v1 → 200：新版本 v4，restored_from=1，item.body 变为 v1 正文",
              r.status_code == 200 and d.get("ok") is True and d.get("version") == 4 and d.get("restored_from") == 1
              and d["item"]["version"] == 4 and d["item"]["body"] == "v1 第一版\n", d if r.status_code != 200 else (d.get("version"), d.get("restored_from")))
        r = c.get("/api/v1/items/" + iid + "/versions")
        d = r.json()
        check("恢复后：列表 4 条（v4 当前 / v3 / v2 / v1），旧快照一份不删且顺序不倒挂",
              d.get("count") == 4 and [v["version"] for v in d["versions"]] == [4, 3, 2, 1]
              and d["versions"][0]["current"] is True and sum(1 for v in d["versions"] if v["current"]) == 1, d)
        vdir = os.path.join(core._path_of(iid), "版本")
        check("磁盘：版本/v0001..v0004.md 都在（旧快照保留），当前正文.md 与 v4 快照一致",
              all(os.path.isfile(os.path.join(vdir, f"v{n:04d}.md")) for n in (1, 2, 3, 4))
              and rd(os.path.join(core._path_of(iid), "正文.md")) == rd(os.path.join(vdir, "v0004.md")), "")
        evs = c.get("/api/v1/items/" + iid + "/events").json()["events"]
        last2 = [(e["action"], e["detail"]) for e in evs[-2:]]
        check("事件：恢复追加 version_restore（detail.version=4 / restored_from=1 / via=version），紧跟 update_item 的 edit 事件",
              last2[-1][0] == "version_restore" and last2[-1][1] == {"version": 4, "restored_from": 1, "via": "version"}
              and last2[0][0] == "edit" and last2[0][1] == {"version": 4}, last2)
        # 哈希链完整性（事件 seq 连续递增）
        seqs = [e["seq"] for e in evs]
        check("事件链：seq 连续递增，version_restore 已接入条目哈希链", seqs == sorted(seqs) and len(seqs) == len(set(seqs)), seqs)

        # 恢复只还原正文：标题 / 分类 / 主题 / 标签保持当前值
        r = c.post("/api/v1/items", json={"title": "元数据保持测试", "body": "旧正文 A\n", "category": "未分类", "topic": "通用", "tags": ["旧"]})
        iid2 = r.json()["item"]["id"]
        c.patch("/api/v1/items/" + iid2, json={"body": "新正文 B\n", "expected_version": 1})
        r = c.patch("/api/v1/items/" + iid2, json={"title": "元数据保持测试（改名）", "category": "设计规范", "topic": "命名", "tags": ["新1", "新2"]})
        newver = r.json()["item"]["version"]
        r = c.post("/api/v1/items/" + iid2 + "/versions/1/restore", json={"expected_version": newver})
        it2 = r.json().get("item") or {}
        check("恢复只还正文：标题 / 分类 / 主题 / 标签保持当前值不变，正文回到 v1",
              r.status_code == 200 and it2.get("title") == "元数据保持测试（改名）" and it2.get("category") == "设计规范"
              and it2.get("topic") == "命名" and it2.get("tags") == ["新1", "新2"] and it2.get("body") == "旧正文 A\n",
              (r.status_code, {k: it2.get(k) for k in ("title", "category", "topic", "tags", "body")}))

        # 锁定条目拒绝恢复
        r = c.post("/api/v1/items/" + iid2 + "/lock", json={"locked": True})
        r = c.post("/api/v1/items/" + iid2 + "/versions/2/restore", json={"expected_version": 4})
        check("锁定条目恢复历史版本 → 409 item_locked", r.status_code == 409 and ecode(r) == "item_locked", (r.status_code, r.text[:120]))

        # ================= 5) P0-1 涉及的闸门数据口径 =================
        r = c.post("/api/v1/items", json={"title": "受保护条目", "body": "受保护正文\n", "category": "未分类", "topic": "通用"})
        pid = r.json()["item"]["id"]
        c.post("/api/v1/items/" + pid + "/whitelist", json={"reason": "测试保护"})
        itp = c.get("/api/v1/items/" + pid).json()["item"]
        check("P0-1 数据口径：受保护条目的详情带 export_blocked=true / export_blocked_reason=protected_whitelist（正文菜单据此拦截）",
              itp.get("export_blocked") is True and itp.get("export_blocked_reason") == "protected_whitelist", (itp.get("export_blocked"), itp.get("export_blocked_reason")))
        r = c.get("/api/v1/items/" + pid + "/export?format=md")
        check("P0-1：受保护条目 /export 仍 403 export_blocked（顶栏复制走接口被拦，未被绕过）",
              r.status_code == 403 and ecode(r) == "export_blocked", (r.status_code, r.text[:120]))
        sens = core.create_library("工作区敏感测试库", mode="sensitive")["library_id"]
        s_it = core.create_item(sens, "敏感库条目", "敏感正文\n", "未分类", "通用")
        its = c.get("/api/v1/items/" + s_it["id"]).json()["item"]
        check("P0-1 数据口径：敏感库条目的详情带 export_blocked=true / export_blocked_reason=library_sensitive",
              its.get("export_blocked") is True and its.get("export_blocked_reason") == "library_sensitive", (its.get("export_blocked"), its.get("export_blocked_reason")))

    finally:
        try:
            core.close()
        except Exception:
            pass

    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {len(PASS) + len(FAIL)} 项）")
    if FAIL:
        print("失败项：")
        for f in FAIL:
            print("  - " + f)
        return 1
    print("全部通过")
    return 0


def re_ok(sha, updated_at):
    import re
    return isinstance(sha, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", sha) is not None and bool(updated_at)


if __name__ == "__main__":
    sys.exit(main())
