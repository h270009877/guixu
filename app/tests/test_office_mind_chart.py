# -*- coding: utf-8 -*-
"""归墟 v0.12.0 · 正文内办公块新增两类：思维导图（.xmind）与图表（.xlsx 原生图表）集成测试。

覆盖：
  1) 静态断言：simple-mind-map（MIT）vendor 文件 / LICENSE / NOTICE 校验和；插入条七类（新增 图表 / 思维导图）；
     office-mind.js（按需动态 import，不内联库）/ office-chart.js / office-core.js / office.css / 附件白名单 .xmind
  2) 思维导图块：创建（.xmind ZIP 含 XMind 2020+ content.json 与 XMind 8 content.xml）→ 打开 → 保存（改结构 / 配色 / 标题 /
     节点）→ 标题与文件名同步 → 重开往返（id 不变）→ 下载 → 外部改写 content.json 后读回 → 外部改写 content.xml（仅 XMind 8）
     后读回 → 损坏 422 → 极限清洗（去标签 / 去重 id / 深度 10 / 节点 400 / 非法布局兜底）
  3) 图表块：创建 → 打开 → 保存折线图（双系列 / 无图例）→ python 重读 Excel 图表对象与单元格 → 保存饼图（单系列、百分比标签）
     → 外部改单元格后读回 → 损坏 422 → 删除
  4) 锁定只读 / 复制知识文档块独立 / 删除只影响本块 / 旧独立接口兼容（POST /items/new-file kind=mind）

运行：app/.venv/Scripts/python app/tests/test_office_mind_chart.py
"""
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient              # noqa: E402
from openpyxl import load_workbook                     # noqa: E402

from app import create_app                             # noqa: E402
from config import RuntimeConfig                       # noqa: E402
from core import Core                                  # noqa: E402
from services import office_common as OCOMN            # noqa: E402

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
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:320]) if (extra and not cond) else ""))


def ecode(r):
    try:
        return (r.json().get("error") or {}).get("code")
    except Exception:
        return None


def actions_of(events):
    return [e.get("action") for e in (events or [])]


def rd_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def rd_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def rd_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def wr_bytes(path, data):
    with open(path, "wb") as f:
        f.write(data)


def zip_names(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.namelist()


def zip_read(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name)


def rewrite_zip(data, replace=None, drop=None):
    """重写 .xmind / .xlsx：替换或删掉指定条目，其余原样保留（模拟外部软件改写）。"""
    replace = replace or {}
    drop = set(drop or [])
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            if n in drop:
                continue
            zout.writestr(n, replace.get(n, zin.read(n)))
    return buf.getvalue()


def count_nodes(node):
    n = 1
    for c in node.get("children") or []:
        n += count_nodes(c)
    return n


def max_depth(node, d=0):
    m = d
    for c in node.get("children") or []:
        m = max(m, max_depth(c, d + 1))
    return m


def all_ids(node, out=None):
    out = [] if out is None else out
    out.append(node.get("id"))
    for c in node.get("children") or []:
        all_ids(c, out)
    return out


def main():
    data_dir = tempfile.mkdtemp(prefix="gx_mc_test_")
    core = None
    try:
        core = Core(data_dir)
        lib_id = core.create_library("导图图表测试库")["library_id"]
        core.switch_library(lib_id)
        app = create_app(core, RuntimeConfig())
        c = TestClient(app, base_url="http://127.0.0.1")

        # ================= 0) 静态断言 =================
        idx = rd_text(os.path.join(WEB, "index.html"))
        js = _gx_web_js(WEB)
        ocs = rd_text(os.path.join(WEB, "office-core.js"))
        ocm = rd_text(os.path.join(WEB, "office-mind.js"))
        occ = rd_text(os.path.join(WEB, "office-chart.js"))
        ocss = rd_text(os.path.join(WEB, "office.css"))
        router_src = rd_text(os.path.join(SERVER, "routers", "items.py"))
        ops_src = rd_text(os.path.join(SERVER, "services", "item_ops.py"))
        vdir = os.path.join(WEB, "vendor", "simple-mind-map")
        vendor_js = rd_bytes(os.path.join(vdir, "simpleMindMap.esm.min.js"))
        vendor_css = rd_text(os.path.join(vdir, "simpleMindMap.esm.min.css"))
        lic = rd_text(os.path.join(vdir, "LICENSE"))
        notice = rd_text(os.path.join(vdir, "NOTICE.md"))
        sha = hashlib.sha256(vendor_js).hexdigest()

        check("开源库 simple-mind-map 0.14.0-fix.3（MIT）已原样放入 vendor/：JS 1.6MB 自包含 + 配套 CSS（Quill 节点富文本样式；导图主体样式由库运行时注入）",
              len(vendor_js) > 1_500_000 and b"smm-mind-map-container" in vendor_js and b"smm-node-edit-wrap" in vendor_js
              and b"createElement(\"style\")" in vendor_js and ".ql-container" in vendor_css and ".ql-editor" in vendor_css,
              (len(vendor_js), len(vendor_css)))
        check("许可证已核实：LICENSE 为 MIT 原文（The MindMap Team，允许免费商用 / 修改 / 再分发）",
              all(k in lic for k in ("The MIT License (MIT)", "Copyright (c) 2021-2023 The MindMap Team",
                                     "without restriction", "without limitation the rights", "sublicense")), "")
        check("NOTICE 记录版本 / 仓库 / 许可证 / 依赖许可证 / 文件校验和，且与 vendor 文件实际 SHA-256 一致",
              all(k in notice for k in ("0.14.0-fix.3", "https://github.com/wanglin2/mind-map", "MIT License",
                                        "允许免费商用", "BSD-3-Clause", "sha256".replace("sha256", "SHA-256")))
              and sha in notice and hashlib.sha256(vendor_css.encode("utf-8")).hexdigest() in notice, sha)
        check("首页 v0.20.0：引入思维导图 vendor 样式 + office-chart.js / office-mind.js / office-board.js；新增 i-chart / i-mind / i-board 图标",
              all(k in idx for k in ('v=0.20.0', 'href="/vendor/simple-mind-map/simpleMindMap.esm.min.css?v=0.20.0"',
                                     'src="/office-chart.js?v=0.20.0"', 'src="/office-mind.js?v=0.20.0"',
                                     'src="/office-board.js?v=0.20.0"',
                                     'id="i-chart"', 'id="i-mind"', 'id="i-board"'))
              and idx.index("/office-canvas.js") < idx.index("/office-chart.js") < idx.index("/office-mind.js") < idx.index("/office-board.js"), "")
        check("app.js：正文插入八类（doc / sheet / chart / draw / table / mind / board / ppt），卡片兼容文案区分 .xmind 与 .drawio",
              all(k in js for k in ("chart: { label: '图表', ext: '.xlsx', icon: 'i-chart'",
                                    "mind: { label: '思维导图', ext: '.xmind', icon: 'i-mind'",
                                    "board: { label: '画板', ext: '.drawio', icon: 'i-board'",
                                    "kindCompat", "标准 XMind 原件（.xmind），XMind / WPS 思维导图可打开",
                                    "标准 draw.io 画板原件（.drawio），draw.io / diagrams.net 可打开"))
              and js.index("doc: { label: '文档', ext: '.docx'") < js.index("sheet: { label: '表格', ext: '.xlsx'")
              < js.index("chart: { label: '图表', ext: '.xlsx'") < js.index("draw: { label: '画图', ext: '.pptx'")
              < js.index("table: { label: '数据表', ext: '.xlsx'") < js.index("mind: { label: '思维导图', ext: '.xmind'")
              < js.index("board: { label: '画板', ext: '.drawio'") < js.index("ppt: { label: 'PPT', ext: '.pptx'"), "")
        check("office-mind.js：OE.mind，按需动态 import vendor 的 simpleMindMap.esm.min.js（不内联 1.6MB 库）",
              all(k in ocm for k in ("OE.mind", "import(SRC)", "/vendor/simple-mind-map/simpleMindMap.esm.min.js",
                                     "canonToSmm", "smmToCanon", "setThemeConfig", "enableShortcutOnlyWhenMouseInSvg: false",
                                     "O.afterChange", "updateHeader".replace("updateHeader", "isShowTextEdit")))
              and len(ocm) < 90000 and len(ocm) < 200000, len(ocm))
        check("office-mind.js：结构 / 配色预设 / 编辑器契约（getModel / setModel / beforeSave / onEscape / destroy / 只读）",
              all(k in ocm for k in ("LAYOUTS", "THEMES", "logicalStructure", "organizationStructure", "timeline", "fishbone",
                                     "amber", "indigo", "function getModel", "function setModel", "beforeSave", "onEscape", "destroy",
                                     "readonly: ro")), "")
        check("office-chart.js：OE.chart，六种图表类型 + SVG 实时预览 + 数据表格编辑（加类别 / 系列、删行、饼图单系列提示）",
              all(k in occ for k in ("OE.chart", "function chartSvg", "'barH'", "'line'", "'area'", "'pie'", "'doughnut'",
                                     "addCat", "addSeries", "delSeries", "delCat", "getModel", "setModel", "readonly")), "")
        check("office-core.js：图标表加入 mind / chart，顶栏与保存提示区分 .xmind 与 Office 兼容说明",
              all(k in ocs for k in ("mind: 'i-mind'", "chart: 'i-chart'", "compatOf", "标准 .xmind 文件，XMind / WPS 思维导图可打开",
                                     "XMind / WPS 思维导图可直接打开")), "")
        check("office.css：思维导图（.oe-mind / .mm-stage / .mm-tb）与图表（.oe-chart / .ch-grid / .ch-prev）样式 + 类型色",
              all(k in ocss for k in (".oe-mind", ".mm-stage", ".mm-tb", ".mm-canvas", ".oe-chart", ".ch-grid", ".ch-svg",
                                      ".ch-prev", ".oe-badge.k-mind", ".oe-badge.k-chart", ".of-block.k-mind", ".of-block.k-chart")), "")
        check("附件白名单：.xmind 可下载（items.py _FILE_MIME）并列入附件清单（item_ops._FILE_SUFFIXES）",
              '".xmind": "application/vnd.xmind.workbook"' in router_src and '".xmind"' in ops_src, "")
        check("后端 KINDS：mind → .xmind（label 思维导图 / format xmind）；chart → .xlsx（label 图表 / format xlsx-chart）",
              OCOMN.KINDS["mind"]["ext"] == ".xmind" and OCOMN.KINDS["mind"]["label"] == "思维导图"
              and OCOMN.KINDS["mind"]["format"] == "xmind" and OCOMN.KINDS["chart"]["ext"] == ".xlsx"
              and OCOMN.KINDS["chart"]["label"] == "图表" and OCOMN.KINDS["chart"]["format"] == "xlsx-chart", "")

        # ================= 1) 建知识文档 =================
        r = c.post("/api/v1/items", json={"title": "2026 年度规划", "body": "## 背景\n\n顺德家电出海年度规划。\n\n## 目标\n\n营收翻倍。",
                                          "topic": "通用", "category": "项目资料"})
        it0 = (r.json() or {}).get("item") or {}
        doc_id = it0.get("id", "")
        check("建知识文档（普通条目）201：type=note、office=None、office_blocks=[]",
              r.status_code == 201 and bool(doc_id) and it0.get("type") == "note" and it0.get("office") is None
              and it0.get("office_blocks") == [], (r.status_code, r.text[:160]))
        folder = core._path_of(doc_id)

        # ================= 2) 新建思维导图块 =================
        r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "mind", "title": "2026 年度规划"})
        jb = r.json() if r.status_code == 201 else {}
        mb = jb.get("block") or {}
        bid = mb.get("id", "")
        check("新建思维导图块 201：kind=mind、label=思维导图、ext=.xmind、文件名 块-xxxx.xmind、预览含中心/分支主题",
              r.status_code == 201 and mb.get("kind") == "mind" and mb.get("label") == "思维导图" and mb.get("ext") == ".xmind"
              and str(mb.get("filename", "")).startswith("块-") and str(mb.get("filename", "")).endswith(".xmind")
              and "2026 年度规划" in (mb.get("preview") or "") and "分支主题 1" in (mb.get("preview") or ""), (r.status_code, r.text[:200]))
        it1 = (jb.get("item") or {})
        mpath = os.path.join(folder, "附件", mb.get("filename", ""))
        x1 = rd_bytes(mpath) if os.path.isfile(mpath) else b""
        names = zip_names(x1) if x1 else []
        check("原件是标准 .xmind（ZIP）：同时含 XMind 2020+（content.json / metadata.json / manifest.json）与 XMind 8（content.xml / meta.xml / META-INF/manifest.xml）",
              all(n in names for n in ("content.json", "metadata.json", "manifest.json", "content.xml", "meta.xml", "META-INF/manifest.xml")), names)
        cj = json.loads(zip_read(x1, "content.json").decode("utf-8")) if x1 else []
        rt = (cj[0] or {}).get("rootTopic", {}) if cj else {}
        check("content.json：根主题 = 块标题、class=topic、structureClass=org.xmind.ui.map.unbalanced、3 个 attached 子主题",
              (cj[0].get("class") == "sheet" and rt.get("title") == "2026 年度规划" and rt.get("class") == "topic"
               and rt.get("structureClass") == "org.xmind.ui.map.unbalanced"
               and len((rt.get("children") or {}).get("attached") or []) == 3
               and (rt.get("children") or {}).get("attached")[0].get("title") == "分支主题 1"), rt.get("title"))
        x1_txt = zip_read(x1, "content.xml").decode("utf-8") if x1 else ""
        check("content.xml（XMind 8）：xmap-content 命名空间 + sheet + 根 topic（structure-class）+ 子 topics；与 content.json 标题一致",
              'xmlns="urn:xmind:xmap:xmlns:content:2.0"' in x1_txt and '<topic id=' in x1_txt
              and 'structure-class="org.xmind.ui.map.unbalanced"' in x1_txt and "<title>2026 年度规划</title>" in x1_txt
              and '<topics type="attached">' in x1_txt, x1_txt[:120])
        check("新建后：知识文档仍是 note、标题不变、版本 +1、正文末尾含占位标记、附件清单出现 .xmind 原件",
              it1.get("type") == "note" and it1.get("title") == "2026 年度规划" and it1.get("version", 0) > it0.get("version", 1)
              and f"<!--office-block:{bid}-->" in (it1.get("body") or "")
              and any(a.get("name") == mb.get("filename") for a in (it1.get("attachments") or [])), (it1.get("type"), it1.get("title")))
        logs_now = actions_of(core.logs(600))
        check("软件日志记录 office_block_create（思维导图，新增动作，非 office_block_save）",
              "office_block_create" in logs_now and "office_block_save" not in logs_now, logs_now[-6:])

        # ================= 3) 打开 → 修改 → 保存 → 重开 =================
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        d1 = r.json() if r.status_code == 200 else {}
        m1 = d1.get("model") or {}
        check("打开思维导图块 200：model = {title, layout=mindMap, theme=default, root}；readonly=false；file_sig 64 位；office.kind=mind",
              r.status_code == 200 and d1.get("block_id") == bid and d1.get("owner_title") == "2026 年度规划"
              and m1.get("layout") == "mindMap" and m1.get("theme") == "default"
              and (m1.get("root") or {}).get("title") == "2026 年度规划"
              and len((m1.get("root") or {}).get("children") or []) == 3 and d1.get("readonly") is False
              and len(str(d1.get("file_sig") or "")) == 64 and (d1.get("office") or {}).get("kind") == "mind"
              and (d1.get("office") or {}).get("label") == "思维导图", (r.status_code, r.text[:200]))
        m2 = json.loads(json.dumps(m1))
        m2["layout"] = "logicalStructure"
        m2["theme"] = "amber"
        m2["root"]["title"] = "2026 年度规划（修订）"
        m2["root"]["children"][0]["title"] = "增长目标"
        m2["root"]["children"][0]["children"].append({"id": "n_sub0001", "title": "新客 1000", "children": []})
        m2["root"]["children"].append({"id": "n_new0002", "title": "渠道拓展", "children": []})
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}", json={"model": m2, "expected_version": d1.get("version"), "file_sig": d1.get("file_sig")})
        j2 = r.json() if r.status_code == 200 else {}
        nb = j2.get("block") or {}
        new_name = nb.get("filename", "")
        new_path = os.path.join(folder, "附件", new_name)
        check("保存思维导图块 200：块版本 2、块标题与文件名随根主题同步（旧文件清理）、预览更新、知识文档标题/类型不变",
              r.status_code == 200 and j2.get("version") == 2 and j2.get("title") == "2026 年度规划（修订）"
              and nb.get("title") == "2026 年度规划（修订）" and new_name != mb.get("filename")
              and "修订" in new_name and os.path.isfile(new_path) and not os.path.exists(mpath)
              and "增长目标" in (nb.get("preview") or "") and "渠道拓展" in (nb.get("preview") or "")
              and (j2.get("item") or {}).get("type") == "note" and (j2.get("item") or {}).get("title") == "2026 年度规划",
              (r.status_code, r.text[:240]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        d2 = r.json() if r.status_code == 200 else {}
        mm2 = d2.get("model") or {}
        exp_root = m2["root"]
        check("重新打开：结构 logicalStructure、配色 amber（元数据 guxuTheme 往返）、节点树与提交一致（含子节点 id n_sub0001）",
              d2.get("readonly") is False and mm2.get("layout") == "logicalStructure" and mm2.get("theme") == "amber"
              and json.dumps(mm2.get("root"), ensure_ascii=False, sort_keys=True) == json.dumps(exp_root, ensure_ascii=False, sort_keys=True),
              json.dumps(mm2, ensure_ascii=False)[:200])
        got = c.get(f"/api/v1/items/{doc_id}/file/附件/{new_name}")
        gb = got.content if got.status_code == 200 else b""
        gj = json.loads(zip_read(gb, "content.json").decode("utf-8")) if gb else [{}]
        grt = (gj[0] or {}).get("rootTopic", {}) if gj else {}
        gatt = (grt.get("children") or {}).get("attached") or []
        gtxt = zip_read(gb, "content.xml").decode("utf-8") if gb else ""
        gmeta = json.loads(zip_read(gb, "metadata.json").decode("utf-8")) if gb else {}
        check("下载原件 200：attachment + application/vnd.xmind.workbook + ZIP；content.json 结构改为 logic.right、4 个一级主题、含「新客 1000」",
              got.status_code == 200 and "attachment" in (got.headers.get("content-disposition") or "")
              and "application/vnd.xmind.workbook" in (got.headers.get("content-type") or "") and gb[:2] == b"PK"
              and grt.get("structureClass") == "org.xmind.ui.logic.right" and len(gatt) == 4
              and gatt[0].get("title") == "增长目标" and (gatt[0].get("children") or {}).get("attached", [{}])[0].get("title") == "新客 1000"
              and gatt[3].get("title") == "渠道拓展", (got.status_code, len(gb)))
        check("同一份 .xmind 里的 XMind 8 content.xml 也同步为新结构（logic.right / 修订标题 / 新节点）且 guxuTheme=amber",
              'structure-class="org.xmind.ui.logic.right"' in gtxt and "<title>2026 年度规划（修订）</title>" in gtxt
              and "新客 1000" in gtxt and "渠道拓展" in gtxt and gmeta.get("guxuTheme") == "amber", gmeta)

        # ================= 4) 外部软件改写 .xmind 后读回 =================
        ext = json.loads(zip_read(gb, "content.json").decode("utf-8"))
        ert = ext[0]["rootTopic"]
        ert["title"] = "外部改的标题（XMind）"
        if not ert["children"]["attached"][1].get("children"):
            ert["children"]["attached"][1]["children"] = {"attached": []}
        ert["children"]["attached"][1]["children"]["attached"].append({"id": "ext_node01", "class": "topic", "title": "外部加的节点"})
        ext_bytes = rewrite_zip(gb, replace={"content.json": json.dumps(ext, ensure_ascii=False).encode("utf-8")})
        wr_bytes(new_path, ext_bytes)
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        de = r.json() if r.status_code == 200 else {}
        me = de.get("model") or {}
        kids_e = (me.get("root") or {}).get("children") or []
        check("模拟 XMind 外部改写 content.json（改根标题、加节点）→ 重新打开直接读回最新内容（含 28 位以上 file_sig 变化）",
              r.status_code == 200 and (me.get("root") or {}).get("title") == "外部改的标题（XMind）"
              and me.get("layout") == "logicalStructure" and any(k.get("title") == "外部加的节点" for k in (kids_e[1].get("children") or []))
              and de.get("file_sig") != d2.get("file_sig"), json.dumps(me, ensure_ascii=False)[:160])
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}", json={"model": me, "expected_version": de.get("version"), "file_sig": de.get("file_sig")})
        check("把外部改写后的内容再保存（版本 3）成功：块标题跟随为「外部改的标题（XMind）」",
              r.status_code == 200 and (r.json() or {}).get("version") == 3 and (r.json() or {}).get("title") == "外部改的标题（XMind）",
              (r.status_code, r.text[:160]))
        mb3 = (r.json() or {}).get("block") or {}
        path3 = os.path.join(folder, "附件", mb3.get("filename", ""))
        x3 = rd_bytes(path3) if os.path.isfile(path3) else b""
        # 仅保留 XMind 8 的 content.xml（删掉 content.json / metadata.json），并改标题
        x3_txt = zip_read(x3, "content.xml").decode("utf-8").replace("外部改的标题（XMind）", "XMind8 改的标题")
        x8 = rewrite_zip(x3, replace={"content.xml": x3_txt.encode("utf-8")}, drop=["content.json", "metadata.json"])
        wr_bytes(path3, x8)
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        d8 = r.json() if r.status_code == 200 else {}
        m8 = d8.get("model") or {}
        check("只有 XMind 8 content.xml 的 .xmind（无 content.json）也能读回：标题 = XMind8 改的标题、结构 logicalStructure、4 个一级主题",
              r.status_code == 200 and (m8.get("root") or {}).get("title") == "XMind8 改的标题" and m8.get("layout") == "logicalStructure"
              and len((m8.get("root") or {}).get("children") or []) == 4 and m8.get("theme") == "default", json.dumps(m8, ensure_ascii=False)[:160])

        # 损坏文件 → 422 → 恢复
        good_bytes = rd_bytes(path3)
        wr_bytes(path3, b"this is not a zip at all")
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        check("原件损坏（不是 ZIP）→ GET 422 office_parse_failed", r.status_code == 422 and ecode(r) == "office_parse_failed", (r.status_code, r.text[:120]))
        wr_bytes(path3, good_bytes)

        # ================= 5) 保存时的极限清洗（去 HTML / id 去重 / 深度 10 / 节点 400 / 非法布局兜底） =================
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        dd = r.json()
        chain = {"id": "dup_id", "title": "层层深入", "children": []}
        cur = chain
        for i in range(14):
            nxt = {"id": "dup_id", "title": "第 %d 层" % (i + 2), "children": []}
            cur["children"].append(nxt)
            cur = nxt
        big = {"id": "dup_id", "title": "<b>清洗后</b>的标题", "children": [chain]}
        for i in range(430):
            big["children"].append({"id": "dup_id", "title": "并列 %d" % (i + 1), "children": []})
        crazy = {"title": "ignored", "layout": "weirdLayout", "theme": "neon", "root": big}
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}", json={"model": crazy, "expected_version": dd.get("version"), "file_sig": dd.get("file_sig")})
        jc = r.json() if r.status_code == 200 else {}
        mc = jc.get("model") or {}
        cr = mc.get("root") or {}
        cids = all_ids(cr)
        check("极限模型保存成功（版本 4）：HTML 标签被清洗、非法布局/配色回退 mindMap/default、节点截到 400、深度截到 10、节点 id 全部唯一合法",
              r.status_code == 200 and jc.get("version") == 4 and cr.get("title") == "清洗后的标题"
              and mc.get("layout") == "mindMap" and mc.get("theme") == "default"
              and count_nodes(cr) == 400 and max_depth(cr) == 10 and len(cids) == len(set(cids))
              and all(isinstance(x, str) and 1 <= len(x) <= 48 for x in cids), (r.status_code, r.text[:200], count_nodes(cr), max_depth(cr)))
        check("保存后块标题同步为清洗后的根主题「清洗后的标题」", jc.get("title") == "清洗后的标题" and (jc.get("block") or {}).get("title") == "清洗后的标题", jc.get("title"))

        # ================= 6) 图表块 =================
        r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "chart", "title": "月度销售图表"})
        jb2 = r.json() if r.status_code == 201 else {}
        cb = jb2.get("block") or {}
        cid = cb.get("id", "")
        cpath = os.path.join(folder, "附件", cb.get("filename", ""))
        check("新建图表块 201：kind=chart、label=图表、ext=.xlsx、预览「柱状图 · 6 个类别 · 1 个系列 / 销售额：12、18…」",
              r.status_code == 201 and cb.get("kind") == "chart" and cb.get("label") == "图表" and cb.get("ext") == ".xlsx"
              and str(cb.get("filename", "")).startswith("块-") and str(cb.get("filename", "")).endswith(".xlsx")
              and "柱状图" in (cb.get("preview") or "") and "销售额" in (cb.get("preview") or "")
              and "12" in (cb.get("preview") or ""), (r.status_code, r.text[:200]))
        xl = rd_bytes(cpath) if os.path.isfile(cpath) else b""
        wb = load_workbook(io.BytesIO(xl)) if xl else None
        if wb is not None:
            ws = wb["图表"]
            ch0 = ws._charts[0] if ws._charts else None
            check("原件是标准 .xlsx：可见「图表」表（A1 类别 / B1 销售额 / H2 锚定原生柱状图）+ 隐藏「归墟图表配置」表",
                  wb["图表"].sheet_state == "visible" and wb["归墟图表配置"].sheet_state == "hidden"
                  and ws["A1"].value == "类别" and ws["B1"].value == "销售额" and ws["A2"].value == "1月" and ws["B2"].value == 12
                  and ch0 is not None and type(ch0).__name__ == "BarChart" and ch0.type == "col", type(ch0).__name__ if ch0 else None)
        else:
            check("原件是标准 .xlsx（可被 openpyxl 读出）", False, "not xlsx")
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        dc = r.json() if r.status_code == 200 else {}
        mch = dc.get("model") or {}
        check("打开图表块 200：model = {title=月度销售图表, type=bar, showLegend=true, 6 类别, 1 系列 销售额 [12,18,15,24,20,28]}",
              r.status_code == 200 and mch.get("type") == "bar" and mch.get("title") == "月度销售图表" and mch.get("showLegend") is True
              and mch.get("categories") == ["1月", "2月", "3月", "4月", "5月", "6月"]
              and mch.get("series") == [{"name": "销售额", "values": [12, 18, 15, 24, 20, 28]}], json.dumps(mch, ensure_ascii=False)[:180])
        cm2 = {"title": "月度销售趋势", "type": "line", "showLegend": False, "categories": ["Q1", "Q2", "Q3", "Q4"],
               "series": [{"name": "销售额", "values": [120, 150, 180, 210]}, {"name": "成本", "values": [80, 90, 100, 125]}]}
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{cid}", json={"model": cm2, "expected_version": dc.get("version"), "file_sig": dc.get("file_sig")})
        jc2 = r.json() if r.status_code == 200 else {}
        cb2 = jc2.get("block") or {}
        cpath2 = os.path.join(folder, "附件", cb2.get("filename", ""))
        check("保存折线图（版本 2）：块标题与文件名同步为「月度销售趋势」；预览「折线图 · 4 个类别 · 2 个系列」",
              r.status_code == 200 and jc2.get("version") == 2 and jc2.get("title") == "月度销售趋势"
              and cb2.get("filename", "").endswith(".xlsx") and "趋势" in cb2.get("filename", "") and os.path.isfile(cpath2)
              and not os.path.exists(cpath) and "折线图" in (cb2.get("preview") or "") and "2 个系列" in (cb2.get("preview") or ""),
              (r.status_code, r.text[:200]))
        wb2 = load_workbook(io.BytesIO(rd_bytes(cpath2))) if os.path.isfile(cpath2) else None
        if wb2 is not None:
            ws2 = wb2["图表"]
            c2 = ws2._charts[0] if ws2._charts else None
            cfg2 = json.loads(wb2["归墟图表配置"]["A1"].value)
            check("python 重读折线图 .xlsx：LineChart、legend=None（隐藏图例）、单元格 A2..A5=Q1..Q4 / B1=销售额 / C1=成本 / C5=125、隐藏配置 type=line",
                  c2 is not None and type(c2).__name__ == "LineChart" and c2.legend is None
                  and [ws2.cell(row=r_, column=1).value for r_ in range(2, 6)] == ["Q1", "Q2", "Q3", "Q4"]
                  and ws2["B1"].value == "销售额" and ws2["C1"].value == "成本" and ws2["C5"].value == 125
                  and cfg2.get("type") == "line" and cfg2.get("showLegend") is False and cfg2.get("title") == "月度销售趋势",
                  (type(c2).__name__ if c2 else None, cfg2))
            check("折线图系列配色：两条系列分别使用归墟色板（2E4642 / B8863B）",
                  str(getattr(c2.series[0].graphicalProperties.line.solidFill, "srgbClr", "")).upper() == "2E4642"
                  and str(getattr(c2.series[1].graphicalProperties.line.solidFill, "srgbClr", "")).upper() == "B8863B",
                  (c2.series[0].graphicalProperties.line.solidFill, c2.series[1].graphicalProperties.line.solidFill))
        else:
            check("python 重读折线图 .xlsx", False, "load failed")
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        dr = r.json()
        mr = dr.get("model") or {}
        check("重开折线图块：type=line、showLegend=false、4 类别、2 系列数值一致",
              r.status_code == 200 and mr.get("type") == "line" and mr.get("showLegend") is False
              and mr.get("categories") == ["Q1", "Q2", "Q3", "Q4"]
              and mr.get("series") == cm2["series"], json.dumps(mr, ensure_ascii=False)[:180])

        # 饼图（提交 2 个系列 → 只保留第 1 个）
        cm3 = {"title": "渠道占比", "type": "pie", "showLegend": False, "categories": ["天猫", "京东", "抖音"],
               "series": [{"name": "占比", "values": [45, 30, 25]}, {"name": "应被丢弃", "values": [1, 2, 3]}]}
        r = c.put(f"/api/v1/items/{doc_id}/office-blocks/{cid}", json={"model": cm3, "expected_version": dr.get("version"), "file_sig": dr.get("file_sig")})
        jc3 = r.json() if r.status_code == 200 else {}
        mp3 = jc3.get("model") or {}
        cb3 = jc3.get("block") or {}
        cpath3 = os.path.join(folder, "附件", cb3.get("filename", ""))
        check("保存饼图（版本 3）：服务端只保留第 1 个系列（系列数 1）、标题/文件名同步为「渠道占比」",
              r.status_code == 200 and jc3.get("version") == 3 and len(mp3.get("series") or []) == 1
              and mp3["series"][0]["name"] == "占比" and mp3["series"][0]["values"] == [45, 30, 25]
              and "占比" in cb3.get("filename", "") and "饼图" in (cb3.get("preview") or ""), (r.status_code, r.text[:160]))
        wb3 = load_workbook(io.BytesIO(rd_bytes(cpath3))) if os.path.isfile(cpath3) else None
        if wb3 is not None:
            c3 = wb3["图表"]._charts[0] if wb3["图表"]._charts else None
            check("python 重读饼图 .xlsx：PieChart + 数据标签显示百分比（showPercent）+ 隐藏配置 type=pie、showLegend=false",
                  c3 is not None and type(c3).__name__ == "PieChart" and c3.dataLabels is not None
                  and c3.dataLabels.showPercent is True
                  and json.loads(wb3["归墟图表配置"]["A1"].value).get("type") == "pie",
                  type(c3).__name__ if c3 else None)
            # 外部改单元格：openpyxl 读出 → 改 B2 为 99 → 另存（图表对象会丢，仅剩数据 + 隐藏配置）
            ws3 = wb3["图表"]
            ws3["B2"] = 99
            buf = io.BytesIO()
            wb3.save(buf)
            wr_bytes(cpath3, buf.getvalue())
            r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
            dx = r.json() if r.status_code == 200 else {}
            mx = dx.get("model") or {}
            check("外部软件改单元格（B2 45 → 99）后重新打开：读回 99，其余数据不变；图表对象缺失时按隐藏配置回退 type=pie / 标题",
                  r.status_code == 200 and mx.get("type") == "pie" and mx.get("title") == "渠道占比"
                  and mx.get("categories") == ["天猫", "京东", "抖音"] and mx["series"][0]["values"] == [99, 30, 25],
                  json.dumps(mx, ensure_ascii=False)[:160])
        # 损坏 → 422 → 恢复
        good_x = rd_bytes(cpath3)
        wr_bytes(cpath3, b"not an xlsx")
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        check("图表原件损坏（不是 xlsx）→ GET 422 office_parse_failed", r.status_code == 422 and ecode(r) == "office_parse_failed", (r.status_code, r.text[:120]))
        wr_bytes(cpath3, good_x)

        # ================= 7) 锁定只读 / 复制独立 / 删除 / 旧接口 =================
        r = c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": True})
        check("锁定知识文档 200", r.status_code == 200, (r.status_code, r.text[:120]))
        rm = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        rmm = rm.json() if rm.status_code == 200 else {}
        rc = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        rcc = rc.json() if rc.status_code == 200 else {}
        check("锁定后打开：思维导图块与图表块均 readonly=true（可查看 / 下载，不可修改）",
              rm.status_code == 200 and rmm.get("readonly") is True and rc.status_code == 200 and rcc.get("readonly") is True, "")
        r1 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{bid}", json={"model": rmm.get("model"), "expected_version": rmm.get("version"), "file_sig": rmm.get("file_sig")})
        r2 = c.put(f"/api/v1/items/{doc_id}/office-blocks/{cid}", json={"model": rcc.get("model"), "expected_version": rcc.get("version"), "file_sig": rcc.get("file_sig")})
        r3 = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "mind", "title": "锁定中新建"})
        r4 = c.delete(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        check("锁定后保存 / 新建 / 删除均 409 item_locked", all(x.status_code == 409 and ecode(x) == "item_locked" for x in (r1, r2, r3, r4)),
              [(x.status_code, ecode(x)) for x in (r1, r2, r3, r4)])
        c.post(f"/api/v1/items/{doc_id}/lock", json={"locked": False})
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        check("解锁后恢复可编辑（readonly=false）", r.status_code == 200 and r.json().get("readonly") is False, "")

        # 复制知识文档：块与原件随副本复制，改副本不影响原本
        r0 = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        m0_before = (r0.json() if r0.status_code == 200 else {}).get("model") or {}
        check("复制前基准：重新打开原本思维导图块，内容 = 最近一次保存的清洗结果（根主题「清洗后的标题」）",
              r0.status_code == 200 and (m0_before.get("root") or {}).get("title") == "清洗后的标题" and count_nodes(m0_before.get("root") or {}) == 400,
              (r0.status_code, (m0_before.get("root") or {}).get("title")))
        orig_mind_bytes = rd_bytes(os.path.join(folder, "附件", (c.get(f"/api/v1/items/{doc_id}").json()["item"]["office_blocks"][0]).get("filename") or "x"))
        r = c.post(f"/api/v1/items/{doc_id}/duplicate")
        dup = (r.json() or {}).get("item") or {}
        dup_id = dup.get("id", "")
        dfolder = core._path_of(dup_id) if dup_id else ""
        dmind = next((b for b in (dup.get("office_blocks") or []) if b.get("kind") == "mind"), {})
        dchart = next((b for b in (dup.get("office_blocks") or []) if b.get("kind") == "chart"), {})
        dfiles = os.listdir(os.path.join(dfolder, "附件")) if dfolder and os.path.isdir(os.path.join(dfolder, "附件")) else []
        check("复制知识文档 201：副本 office_blocks 含 mind + chart，原件复制到副本自己的 附件/（独立文件）",
              r.status_code == 201 and bool(dup_id) and dmind.get("id") == bid and dchart.get("id") == cid
              and dmind.get("filename") in dfiles and dchart.get("filename") in dfiles, (r.status_code, dfiles))
        r = c.get(f"/api/v1/items/{dup_id}/office-blocks/{bid}")
        ddup = r.json() if r.status_code == 200 else {}
        mdup = ddup.get("model") or {}
        check("打开副本里的思维导图块：初始内容与原本一致（继承最近一次保存的版本）",
              r.status_code == 200 and json.dumps(mdup, ensure_ascii=False, sort_keys=True) == json.dumps(m0_before, ensure_ascii=False, sort_keys=True),
              (r.status_code, r.text[:120]))
        mdup["root"]["title"] = "副本改的标题"
        r = c.put(f"/api/v1/items/{dup_id}/office-blocks/{bid}", json={"model": mdup, "expected_version": ddup.get("version"), "file_sig": ddup.get("file_sig")})
        check("保存副本思维导图块成功（块版本在原值上 +1、副本块标题跟随为「副本改的标题」）",
              r.status_code == 200 and (r.json() or {}).get("version") == (ddup.get("version") or 0) + 1
              and (r.json() or {}).get("title") == "副本改的标题",
              (r.status_code, r.text[:160]))
        r_orig = c.get(f"/api/v1/items/{doc_id}/office-blocks/{bid}")
        mo = r_orig.json() if r_orig.status_code == 200 else {}
        mo_model = mo.get("model") or {}
        check("保存副本块不影响原本：原本根主题仍为「清洗后的标题」、原本原件字节未变",
              r_orig.status_code == 200 and (mo_model.get("root") or {}).get("title") == "清洗后的标题"
              and rd_bytes(os.path.join(folder, "附件", dmind.get("filename", ""))) == orig_mind_bytes, (r_orig.status_code, r_orig.text[:120]))

        # 删除图表块：只删这一块
        r = c.delete(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        itd = (r.json() or {}).get("item") or {}
        check("删除图表块 200：正文标记移除、清单只剩思维导图块、.xlsx 原件删除、知识文档保留",
              r.status_code == 200 and f"<!--office-block:{cid}-->" not in (itd.get("body") or "")
              and [b.get("kind") for b in (itd.get("office_blocks") or [])] == ["mind"]
              and not os.path.exists(cpath3) and itd.get("type") == "note" and itd.get("title") == "2026 年度规划", (r.status_code, r.text[:160]))
        r = c.get(f"/api/v1/items/{doc_id}/office-blocks/{cid}")
        check("再打开已删除的图表块 → 404 office_block_missing", r.status_code == 404 and ecode(r) == "office_block_missing", (r.status_code, r.text[:120]))

        # 非法类型提示包含新增两类
        r = c.post(f"/api/v1/items/{doc_id}/office-blocks", json={"kind": "video", "title": "非法类型"})
        emsg = ((r.json() or {}).get("error") or {}).get("message") or ""
        check("非法块类型 400 bad_kind，提示里列出 chart（图表）与 mind（思维导图）",
              r.status_code == 400 and ecode(r) == "bad_kind" and "chart（图表）" in emsg and "mind（思维导图）" in emsg, (r.status_code, emsg[:120]))

        # 旧独立接口兼容新建 mind / chart
        r = c.post("/api/v1/items/new-file", json={"kind": "mind", "title": "独立导图条目", "topic": "通用"})
        lone = (r.json() or {}).get("item") or {}
        ro_ = c.get(f"/api/v1/items/{lone.get('id')}/office") if lone.get("id") else None
        check("旧独立接口 POST /items/new-file kind=mind 仍可用（201，type=mind，GET /office 返回思维导图模型）",
              r.status_code == 201 and lone.get("type") == "mind" and ro_ is not None and ro_.status_code == 200
              and (ro_.json().get("model") or {}).get("layout") == "mindMap", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/new-file", json={"kind": "chart", "title": "旧版柱状图条目", "content": "1月,1200\n2月,1850", "topic": "通用"})
        lone2 = (r.json() or {}).get("item") or {}
        ro2 = c.get(f"/api/v1/items/{lone2.get('id')}/office") if lone2.get("id") else None
        check("旧独立接口 POST /items/new-file kind=chart 仍保留 v0.9.1 语义（201，type=chart，PNG 柱状图附件，无 office 指针），不被新图表抢占",
              r.status_code == 201 and lone2.get("type") == "chart" and lone2.get("office") is None
              and any(a.get("name", "").endswith(".png") for a in (lone2.get("attachments") or []))
              and ro2 is not None and ro2.status_code == 400, (r.status_code, ro2.status_code if ro2 is not None else None, r.text[:160]))

        # 统计
        total = len(PASS) + len(FAIL)
        print("\n合计 %d 项：PASS %d / FAIL %d" % (total, len(PASS), len(FAIL)))
        if FAIL:
            print("失败项：" + "；".join(FAIL))
            sys.exit(1)
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
