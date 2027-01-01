# -*- coding: utf-8 -*-
"""归墟 2026-12-27 审计回归测试（锁定本轮修复与优化，不联网）：

  A 静态契约：
     A1 mind edit_atom 撤销不再键冲突（atom_kind），死分支已删，get_candidate 走主键查询
     A2 presentation 增加 _as_int / _rev_int，expected_revision 非法值 → 400
     A3 xiao_a _strip_thinking 只剥离开头的思考块，不误删正文尖括号文本；vision_status 遵守出站开关
     A4 列表补齐 _enrich 支持请求内复用读盘；core.list_items 支持 ctx 缓存
     A5 整个服务端源码无重复字面量字典键（AST 扫描）
  B 行为：
     B1 mind edit_atom 接受 → 撤销：文本 / normalized / kind 恢复、候选回到 pending；dismiss 仍不可撤销
     B2 mind 候选超过 1000 条时 get_candidate 仍可查到老候选；不存在 → 404
     B3 presentation expected_revision：abc / true / 1.5 / 列表 → 400；不等 → 409；数字字符串 / 整数值浮点 / null 正常
     B4 xiao_a _strip_thinking / _parse_json_loose 保留提示词里的 HTML 标签，正常剥离  与代码围栏
     B5 xiao_a vision_status：非本机地址 + 出站开关关闭 → 不发请求、reachable=False、文案含「出站」；
        本机地址照常连接；出站开启时非本机地址照常连接（mock httpx，不联网）
  C 列表接口优化：
     C1 返回字段与旧逐项读取完全一致（含锁定 / 附件 / 外链图离线状态）
     C2 每个条目只读一遍 正文.md+清单.json、只定位一次目录（_read_item / _path_of 各 N 次）

运行：app/.venv/Scripts/python.exe app/tests/test_audit_fixes_20261227.py
"""
import ast
import inspect
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from seed import seed_if_empty                         # noqa: E402
from mind.service import MindService, GatewayError     # noqa: E402
from routers import items as items_router              # noqa: E402
from services import item_ops, office_blocks, office_service  # noqa: E402
from services import xiao_a as xa                      # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def _src(rel):
    with open(os.path.join(SERVER, rel), encoding="utf-8") as f:
        return f.read()


def _dup_dict_keys(root):
    """扫描目录下所有 .py，返回重复字面量字典键 [(路径, 行号, 键)]。"""
    bad = []
    for dp, _dns, fns in os.walk(root):
        if "__pycache__" in dp:
            continue
        for fn in fns:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(dp, fn)
            with open(p, encoding="utf-8") as f:
                tree = ast.parse(f.read(), p)
            for n in ast.walk(tree):
                if isinstance(n, ast.Dict):
                    seen = set()
                    for k in n.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, (str, int)):
                            if k.value in seen:
                                bad.append((os.path.relpath(p, root), n.lineno, k.value))
                            seen.add(k.value)
    return bad


# ---------------------------------------------------------------- A 静态契约
def test_static():
    mind_src = _src(os.path.join("mind", "service.py"))
    check("A1a mind edit_atom 撤销改存 atom_kind", '"atom_kind": a["kind"]' in mind_src)
    check("A1b mind 撤销按 atom_kind 恢复 kind", 'undo.get("atom_kind") or "claim"' in mind_src)
    check("A1c mind 死分支已删除", 'elif kind in ("tension", "near_duplicate")' not in mind_src)
    fn_src = mind_src[mind_src.index("def get_candidate"):mind_src.index("def _move_evidence")]
    check("A1d get_candidate 按主键查询", 'SELECT * FROM candidates WHERE id=?' in fn_src and "list_candidates" not in fn_src)

    pres_src = _src(os.path.join("services", "presentation.py"))
    check("A2a presentation 有 _as_int / _rev_int", "def _as_int(" in pres_src and "def _rev_int(" in pres_src)
    check("A2b expected_revision 文案", '"expected_revision 必须是整数"' in pres_src and "_rev_int(exp)" in pres_src)

    xa_src = _src(os.path.join("services", "xiao_a.py"))
    st_src = inspect.getsource(xa._strip_thinking)
    check("A3a _strip_thinking 只剥离开头思考块（锚定 ^，成对/残缺标签分别处理，不再全局剥尖括号）",
          r"\x3cthink\x3e" in st_src and r"\x3c/think\x3e" in st_src and "<.*?>" not in st_src
          and st_src.lstrip().find("def _strip_thinking") == 0 and st_src.count("re.sub") == 3, st_src)
    vs_src = inspect.getsource(xa.vision_status)
    check("A3b vision_status 有出站闸门", "_is_loopback(base)" in vs_src and 'cfg.get("outbound_enabled")' in vs_src
          and "出站" in vs_src)
    imp_line = next((ln for ln in xa_src.splitlines() if ln.startswith("from core import")), "")
    check("A3c xiao_a 不再导入未用的 sha256_hex", "sha256_hex" not in imp_line, imp_line)

    items_src = _src(os.path.join("routers", "items.py"))
    core_src = _src("core.py")
    check("A4a _enrich 支持 preloaded 复用", "def _enrich(core, it, preloaded=None)" in items_src
          and 'preloaded=cached.get(it.get("id"))' in items_src)
    check("A4b core.list_items / get_item 支持 ctx 缓存原始条目",
          'ctx.setdefault("_items", {})' in core_src
          and "def list_items(self, lib_id=None, limit=500, tag=None, security_level=None, ctx=None)" in core_src)

    dups = _dup_dict_keys(SERVER)
    check("A5 服务端源码无重复字面量字典键", not dups, dups[:5])


# ---------------------------------------------------------------- B1/B2 mind 行为
def test_mind():
    data = tempfile.mkdtemp(prefix="gx_audit_mind_")
    core = None
    try:
        core = Core(data)
        svc = MindService(core)
        st = svc.store
        now = "2026-12-27T00:00:00Z"

        def add_atom(aid, text, kind):
            st.run("INSERT INTO atoms(atom_id,text,normalized,kind,layer,status,topic,tags_json,created_at,updated_at,last_seen_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (aid, text, text, kind, "source", "active", "", "[]", now, now, now))

        def add_cand(cid, title, after="{}", origin="rule", run_id="run1"):
            st.run("INSERT INTO candidates(id,kind,title,summary,risk,confidence,status,target_type,target_id,evidence_json,"
                   "before_json,after_json,fingerprint,origin,run_id,created_at,updated_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (cid, "edit_atom", title, "", "medium", 0.8, "pending", "atom", "atom_v1", "[]", "{}", after, "fp_" + cid, origin, run_id, now, now))

        add_atom("atom_v1", "原始文本", "claim")
        add_cand("cand_v1", "纠错候选 v1", json.dumps({"new_text": "改写后的文本", "kind": "rule"}, ensure_ascii=False))
        dec = svc.decide("cand_v1", "accept", "验证", "tester")
        did = dec["decision"]["id"]
        a = svc.get_atom("atom_v1")
        check("B1a 接受纠错候选后文本与 kind 生效", a["text"] == "改写后的文本" and a["kind"] == "rule", a)
        check("B1b 决定 undo 同时保留 restore_atom_text 与旧 atom_kind",
              dec["decision"]["undo"].get("kind") == "restore_atom_text" and dec["decision"]["undo"].get("atom_kind") == "claim",
              dec["decision"]["undo"])
        u = svc.undo_decision(did)
        a2 = svc.get_atom("atom_v1")
        check("B1c 撤销成功且文本 / normalized / kind 全部恢复",
              u.get("undone") is True and a2["text"] == "原始文本" and a2["normalized"] == "原始文本" and a2["kind"] == "claim", a2)
        check("B1d 撤销后候选回到 pending", svc.get_candidate("cand_v1")["status"] == "pending")

        add_cand("cand_v2", "纠错候选 v2")
        d2 = svc.decide("cand_v2", "dismiss", "", "tester")
        try:
            svc.undo_decision(d2["decision"]["id"])
            ok = False
        except GatewayError as e:
            ok = e.code == "NOT_REVERSIBLE"
        check("B1e 仅核对型决定仍不可撤销（NOT_REVERSIBLE）", ok)

        # 候选超过 1000 条后查老候选
        with st.transaction():
            for i in range(1006):
                add_cand("cand_x%04d" % i, "批量候选", origin="bulk", run_id="run2")
        got = svc.get_candidate("cand_v1")
        check("B2a 1000+ 候选时仍能查老候选", got["id"] == "cand_v1" and isinstance(got["evidence"], list), got.get("id"))
        try:
            svc.get_candidate("cand_not_exist")
            ok = False
        except GatewayError as e:
            ok = e.code == "NOT_FOUND"
        check("B2b 不存在的候选仍 404 NOT_FOUND", ok)
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)


# ---------------------------------------------------------------- B3 presentation
def test_presentation():
    data = tempfile.mkdtemp(prefix="gx_audit_pres_")
    core = None
    try:
        core = Core(data)
        seed_if_empty(core)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")
        libs = c.get("/api/v1/libraries").json()["libraries"]
        std = next(l for l in libs if l["mode"] == "standard")["library_id"]
        items = c.get("/api/v1/items", params={"library_id": std}).json()["items"]
        sop = next(it for it in items if it["title"] == "精修验收 SOP：白底图与材质光学")
        url = f"/api/v1/items/{sop['id']}/summary"

        def post(**kw):
            return c.post(url, json=kw)

        g = post(action="generate")
        check("B3a 生成总结 200", g.status_code == 200, g.text[:160])
        rev = g.json()["summary"]["meta"]["revision"]
        check("B3b 初始 revision=1", rev == 1, rev)

        for bad_val, label in (("abc", "abc"), (True, "true"), (1.5, "1.5"), ([1], "列表"), ({"x": 1}, "对象")):
            r = post(action="confirm", expected_revision=bad_val)
            check(f"B3c expected_revision={label} → 400 bad_request",
                  r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text[:160])
        r409 = post(action="confirm", expected_revision=rev - 1)
        check("B3d expected_revision 不一致 → 409 summary_revision_conflict",
              r409.status_code == 409 and r409.json()["error"]["code"] == "summary_revision_conflict", r409.text[:160])
        r_float = post(action="confirm", expected_revision=float(rev))
        check("B3e expected_revision 整数值浮点（1.0）→ 200 confirmed",
              r_float.status_code == 200 and r_float.json()["status"] == "confirmed", r_float.text[:200])
        r_un = post(action="unconfirm")
        check("B3f unconfirm 200 draft", r_un.status_code == 200 and r_un.json()["status"] == "draft", r_un.text[:160])
        rev2 = r_un.json()["summary"]["meta"]["revision"]
        r_str = post(action="confirm", expected_revision=str(rev2))
        check("B3g expected_revision 数字字符串 → 200",
              r_str.status_code == 200 and r_str.json()["status"] == "confirmed", r_str.text[:200])
        r_none = post(action="unconfirm", expected_revision=None)
        check("B3h expected_revision=null 跳过校验 → 200", r_none.status_code == 200, r_none.text[:160])
        cur_rev = r_none.json()["summary"]["meta"]["revision"]
        check("B3i 非法 expected_revision 未改动状态，正常校验仍生效（不一致 → 409）",
              post(action="confirm", expected_revision=cur_rev - 1).status_code == 409)

        # 总结页头部 revision 被手改成非数字：旧代码 int("abc") 抛 ValueError → 500；现在按容错整数处理
        mdp = os.path.join(core._path_of(sop["id"]), "总结.md")
        with open(mdp, encoding="utf-8") as f:
            md_txt = f.read()
        md_bad = re.sub(r"(?m)^revision:.*$", "revision: abc", md_txt, count=1)
        check("B3j0 测试夹具：已把总结页头 revision 改成非数字", md_bad != md_txt and "revision: abc" in md_bad)
        with open(mdp, "w", encoding="utf-8") as f:
            f.write(md_bad)
        r_bad_head = post(action="confirm")
        meta_bh = ((r_bad_head.json() or {}).get("summary") or {}).get("meta") or {}
        check("B3j 总结页头 revision 损坏时 confirm 仍 200（不再 500），revision 回落为安全整数",
              r_bad_head.status_code == 200 and isinstance(meta_bh.get("revision"), int), r_bad_head.text[:220])
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)


# ---------------------------------------------------------------- B4/B5 xiao_a
def test_xiao_a():
    html_val = '写一个 <div class="card">标题</div> 布局'
    TO, TC = "\x3cthink\x3e", "\x3c/think\x3e"          # 思考块开闭标签（用转义写，源码不出现字面标签）
    raw = TO + "先想想用户要什么" + TC + "\n" + json.dumps({"one_liner": "保留尖括号", "prompts": [html_val]}, ensure_ascii=False) + "\n"
    stripped = xa._strip_thinking(raw)
    check("B4a0 开头的思考块被完整剥掉", stripped.startswith("{") and TO not in stripped and TC not in stripped, stripped[:40])
    parsed = xa._parse_json_loose(raw)
    check("B4a 开头思考块剥离后 JSON 正常解析", isinstance(parsed, dict) and parsed.get("one_liner") == "保留尖括号", parsed)
    parsed_bad = xa._parse_json_loose("先想想用户要什么\n" + '{"a": 1}')
    check("B4a2 没有思考块标签时也不误删正文", isinstance(parsed_bad, dict) and parsed_bad.get("a") == 1, parsed_bad)
    check("B4b 提示词里的 HTML 标签完整保留", isinstance(parsed, dict) and parsed.get("prompts") == [html_val], parsed)
    fenced = '```json\n{"a": "1 < 2 且 <b>粗</b>"}\n```'
    p2 = xa._parse_json_loose(fenced)
    check("B4c 代码围栏与正文尖括号并存时正常解析", isinstance(p2, dict) and p2.get("a") == "1 < 2 且 <b>粗</b>", p2)
    plain = xa._strip_thinking('{"a":"<span>x</span>"}')
    check("B4d 无思考块的纯 JSON 原样保留", "<span>x</span>" in plain and plain.startswith("{"), plain)

    data = tempfile.mkdtemp(prefix="gx_audit_xa_")
    core = None
    orig_client = xa.httpx.Client
    try:
        core = Core(data)
        calls = []
        boom = []

        class BoomClient:
            def __init__(self, *a, **k):
                boom.append(1)
                raise AssertionError("出站关闭时不应创建 HTTP 客户端")

        class FakeResp:
            def __init__(self, data):
                self._data = data
                self.status_code = 200
                self.text = json.dumps(data)

            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get(self, url):
                calls.append(url)
                return FakeResp({"models": [{"name": "qwen2.5vl:7b", "size": 4700000000,
                                             "details": {"parameter_size": "7B", "family": "qwen2"},
                                             "capabilities": ["vision"]}]})

        xa.httpx.Client = BoomClient
        out = xa.vision_status(core, {"vision_base_url": "http://192.0.2.10:11434", "vision_model": "qwen2.5vl:7b"})
        check("B5a 非本机地址 + 出站关闭：不发请求且 reachable=False / ok=False",
              out["reachable"] is False and out["ok"] is False and not out["model_found"], out)
        check("B5b 提示文案说明出站开关原因", "出站" in out["message"] and "不是本机" in out["message"], out["message"])
        check("B5c 非本机地址 + 出站关闭时未创建任何 HTTP 客户端", not boom, boom)

        xa.httpx.Client = FakeClient
        calls.clear()
        loc = xa.vision_status(core, {"vision_base_url": "http://127.0.0.1:11434", "vision_model": "qwen2.5vl:7b"})
        check("B5d 本机地址在出站关闭时仍可测试连接",
              loc["reachable"] is True and loc["ok"] is True and loc["model_found"] is True
              and calls == ["http://127.0.0.1:11434/api/tags"], (loc, calls))

        with core.lock:
            core.update_settings({"outbound_enabled": True})
        calls.clear()
        ext = xa.vision_status(core, {"vision_base_url": "http://192.0.2.10:11434", "vision_model": "qwen2.5vl:7b"})
        check("B5e 出站开启后非本机地址照常测试连接",
              ext["reachable"] is True and calls == ["http://192.0.2.10:11434/api/tags"], (ext, calls))
    finally:
        xa.httpx.Client = orig_client
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)


# ---------------------------------------------------------------- C 列表接口优化
def _legacy_enrich(core, it):
    """优化前的逐项读取口径（对照用）。"""
    item_ops.attach_lock(core, it)
    item_ops.attach_files(core, it)
    office_service.attach_office(core, it)
    office_blocks.attach_blocks(core, it)
    try:
        _fm, _b, _man = core._read_item(core._path_of(it["id"]))
        ext = len(set(items_router._EXT_IMG_RE.findall((_b if isinstance(_b, str) else "") or "")))
        it["unlocalized_images"] = ext
        it["offline_ready"] = (ext == 0)
    except Exception:
        it["unlocalized_images"] = 0
        it["offline_ready"] = True
    return it


def test_list_enrich():
    data = tempfile.mkdtemp(prefix="gx_audit_list_")
    core = None
    try:
        core = Core(data)
        seed_if_empty(core)
        reg = core._registry()
        std_id = next(l["library_id"] for l in reg["libraries"] if (l.get("egress") or {}).get("mode") == "standard")
        with core.lock:
            new_it = core.create_item(std_id, "审计性能条目", "# 标题\n\n正文\n\n![外链](https://example.com/a.png)\n", topic="审计")
            iid = new_it["id"]
            item_ops.set_locked(core, iid, True)
            folder = core._path_of(iid)
            att = os.path.join(folder, "附件")
            os.makedirs(os.path.join(att, "assets"), exist_ok=True)
            with open(os.path.join(att, "说明.txt"), "w", encoding="utf-8") as f:
                f.write("附件内容")

        cnt = {"read": 0, "path": 0}
        orig_read, orig_path = core._read_item, core._path_of

        def w_read(folder_):
            cnt["read"] += 1
            return orig_read(folder_)

        def w_path(item_id):
            cnt["path"] += 1
            return orig_path(item_id)

        core._read_item = w_read
        core._path_of = w_path
        try:
            out = items_router.list_items(library_id=std_id, tag=None, security_level=None, core=core)
        finally:
            core._read_item, core._path_of = orig_read, orig_path
        items = out["items"]
        legacy = [ _legacy_enrich(core, dict(it)) for it in core.list_items(std_id) ]
        same = json.dumps(items, ensure_ascii=False, sort_keys=True) == json.dumps(legacy, ensure_ascii=False, sort_keys=True)
        check("C1a 列表返回与旧逐项读取口径完全一致", same,
              [k for k in (set(items[0]) | set(legacy[0])) if items[0].get(k) != legacy[0].get(k)] if items and legacy else "")
        mine = next((x for x in items if x["id"] == iid), None)
        check("C1b 锁定 / 附件 / 外链离线字段齐全且正确",
              mine is not None and mine["locked"] is True and any(a["name"] == "说明.txt" for a in mine["attachments"])
              and mine["unlocalized_images"] == 1 and mine["offline_ready"] is False, mine)
        n_items = len(items)
        check("C2a 每个条目只读一遍条目文件（_read_item 次数 = 条目数）", cnt["read"] == n_items, (cnt, n_items))
        check("C2b 每个条目只定位一次目录（_path_of 次数 = 条目数）", cnt["path"] == n_items, (cnt, n_items))
    finally:
        if core is not None:
            try:
                core.close()
            except Exception:
                pass
        shutil.rmtree(data, ignore_errors=True)


def main():
    test_static()
    test_mind()
    test_presentation()
    test_xiao_a()
    test_list_enrich()
    total = len(PASS) + len(FAIL)
    print(f"\n合计 PASS {len(PASS)} / FAIL {len(FAIL)}（共 {total} 项）")
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  - " + x)
        sys.exit(1)


if __name__ == "__main__":
    main()
