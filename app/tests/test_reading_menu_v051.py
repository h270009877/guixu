# -*- coding: utf-8 -*-
"""v0.51：阅读区（正文 / 总结）右键菜单 —— 标题 H1–H6 / 加粗 / 斜体 / 删除线 / 行内代码 /
无序·有序·任务列表 / 引用 / 代码块 / AI 编辑 / 缩进（增加·减少）/ 创建副本 / 复制 / 剪切 / 删除。

覆盖：
- 后端 save_markdown：总结正文保存（升 revision、写历史归档、user_edited、结构化重解析、E0 行内标记容错）；
- 正文保存链路：PATCH 条目（expected_version 校验，升版本写快照）；
- 后端 /api/v1/ai/edit-text：参数校验、无引擎 409、云端成功、云端失败自动回退本地、失败 502；
- 前端静态接线：reading-menu.js/css、GxReadingDoc、inlineMd、任务列表渲染与还原、标题级别钳制到 H6、索引引用。

运行：app/.venv/Scripts/python app/tests/test_reading_menu_v051.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
WEB = os.path.normpath(os.path.join(SERVER, "..", "web"))
sys.path.insert(0, SERVER)

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from config import RuntimeConfig  # noqa: E402
from core import Core  # noqa: E402
from services import presentation as psvc  # noqa: E402
from services import text_edit as tesvc  # noqa: E402


def _web_js():
    """v0.30.0：app.js 拆成 ES Module（modules/*.js）后，静态契约按「入口 + 全部模块」的源码匹配。"""
    _base = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"))
    _paths = [os.path.join(_base, "app.js")]
    _mdir = os.path.join(_base, "modules")
    if os.path.isdir(_mdir):
        _paths += [os.path.join(_mdir, _f) for _f in sorted(os.listdir(_mdir)) if _f.endswith(".js")]
    return "\n".join(open(_p, encoding="utf-8").read() for _p in _paths)


PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:300]) if extra and not cond else ""))


def code(resp):
    try:
        return (resp.json().get("error") or {}).get("code")
    except Exception:
        return None


def main():
    data = tempfile.mkdtemp(prefix="gx_reading_menu_")
    try:
        core = Core(data)
        lib_id = core.create_library("右键菜单测试库")["library_id"]
        core.switch_library(lib_id)
        body0 = ("# 右键菜单测试\n\n"
                 "这是第一段正文，用来验证阅读区右键编辑保存。\n\n"
                 "## 小节\n\n"
                 "- 列表一\n- 列表二\n")
        it = core.create_item(lib_id, "右键菜单测试条目", body0, topic="阅读")
        iid = it["id"]
        folder = core._path_of(iid)
        c = TestClient(create_app(core, RuntimeConfig()), base_url="http://127.0.0.1")

        # ================= A. 正文保存链路（PATCH expected_version） =================
        r = c.get("/api/v1/items/" + iid)
        cur_v = r.json()["item"]["version"]
        r = c.patch("/api/v1/items/" + iid, json={"body": body0.replace("这是第一段正文", "**这是第一段正文**"), "expected_version": cur_v})
        check("A1 正文保存（右键加粗后的 PATCH）成功并升版本",
              r.status_code == 200 and r.json()["item"]["version"] == cur_v + 1
              and "**这是第一段正文**" in r.json()["item"]["body"], r.text[:200])
        r = c.patch("/api/v1/items/" + iid, json={"body": body0 + "\n冲突写入\n", "expected_version": cur_v})
        check("A2 旧版本号再保存被拒（409 版本冲突，不覆盖新内容）",
              r.status_code == 409 and code(r) in ("version_conflict", "item_version_conflict", "conflict"),
              (r.status_code, r.text[:200]))
        check("A3 冲突被拒后正文仍是上次保存的内容",
              "**这是第一段正文**" in c.get("/api/v1/items/" + iid).json()["item"]["body"]
              and "冲突写入" not in c.get("/api/v1/items/" + iid).json()["item"]["body"])

        # ================= B. 总结 save_markdown =================
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "generate"})
        j = r.json() if r.status_code == 200 else {}
        s0 = (j.get("summary") or {})
        md0 = s0.get("markdown") or ""
        rev0 = (s0.get("meta") or {}).get("revision")
        check("B1 生成提炼要点（E0）成功，带 revision 与 markdown",
              r.status_code == 200 and isinstance(rev0, int) and rev0 >= 1 and "## 一、内容概要" in md0, r.text[:240])

        # 模拟右键菜单改写：在内容概要里写入加粗行，并在末尾加一段引用
        new_md = md0.replace("## 一、内容概要", "## 一、内容概要\n\n**加粗概要**：右键菜单改写的概要。", 1) + "\n> 右键保存测试\n"
        r = c.post("/api/v1/items/" + iid + "/summary",
                   json={"action": "save_markdown", "markdown": new_md, "expected_revision": rev0})
        j = r.json() if r.status_code == 200 else {}
        s1 = (j.get("summary") or {})
        meta1 = s1.get("meta") or {}
        st1 = s1.get("structured") or {}
        check("B2 save_markdown 成功：revision+1、action 回执、user_edited=True",
              r.status_code == 200 and j.get("ok") is True and j.get("action") == "save_markdown"
              and meta1.get("revision") == rev0 + 1 and meta1.get("user_edited") is True, r.text[:240])
        check("B3 返回的 markdown 与结构化要点立即反映改动",
              "**加粗概要**：右键菜单改写的概要。" in (s1.get("markdown") or "")
              and "**加粗概要**" in (st1.get("overview") or ""), (s1.get("markdown") or "")[:200])
        md_file = os.path.join(folder, "总结.md")
        disk = open(md_file, encoding="utf-8").read()
        check("B4 总结.md 落盘（保留 front matter，正文为改后内容）",
              disk.startswith("---") and "**加粗概要**：右键菜单改写的概要。" in disk and "> 右键保存测试" in disk,
              disk[:160])
        hist_dir = os.path.join(folder, "扩展", "总结历史")
        hist_files = sorted(f for f in os.listdir(hist_dir) if f.endswith(".md")) if os.path.isdir(hist_dir) else []
        old_archived = any("**加粗概要**" not in open(os.path.join(hist_dir, f), encoding="utf-8").read() and "## 一、内容概要" in open(os.path.join(hist_dir, f), encoding="utf-8").read() for f in hist_files)
        check("B5 旧版总结归档到 扩展/总结历史/（保留改前内容）", len(hist_files) >= 1 and old_archived, hist_files)
        logs_now = core.logs(300)
        se = next((e for e in logs_now if e.get("action") == "summary_edit" and (e.get("detail") or {}).get("revision") == rev0 + 1), None)
        check("B6 记一条 summary_edit 日志（带 revision 与来源 reading_menu）",
              bool(se) and (se.get("detail") or {}).get("by") == "reading_menu"
              and "总结" in (se.get("summary") or ""), se)

        # 版本冲突：拿旧 revision 再提交
        r = c.post("/api/v1/items/" + iid + "/summary",
                   json={"action": "save_markdown", "markdown": md0 + "\n旧版覆盖尝试\n", "expected_revision": rev0})
        check("B7 expected_revision 过期 → 409 summary_revision_conflict（不覆盖新版）",
              r.status_code == 409 and code(r) == "summary_revision_conflict", (r.status_code, r.text[:200]))
        g = c.get("/api/v1/items/" + iid + "/summary").json()
        check("B8 冲突后磁盘与接口仍是新版内容",
              "**加粗概要**" in g["summary"]["markdown"] and "旧版覆盖尝试" not in g["summary"]["markdown"]
              and g["summary"]["meta"]["revision"] == rev0 + 1)

        # 参数校验
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "save_markdown", "markdown": "   \n", "expected_revision": rev0 + 1})
        check("B9 空 markdown → 400 bad_request", r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "save_markdown", "markdown": 123})
        check("B10 非字符串 markdown → 400 bad_request", r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "save_markdown", "markdown": "x", "expected_revision": "abc"})
        check("B11 expected_revision 非整数 → 400 bad_request", r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "save_markdown", "markdown": "字" * 200001})
        check("B12 超长 markdown（>20 万字）→ 400 bad_request", r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:120]))
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "save_markdown", "markdown": "正常内容\n"})
        check("B13 不带 expected_revision 也允许保存（兼容旧调用）", r.status_code == 200, (r.status_code, r.text[:160]))
        rev_now = r.json()["summary"]["meta"]["revision"] if r.status_code == 200 else 0
        # B13 把正文改成了「正常内容」，随后恢复为改后的完整内容，供锁定与后续步骤使用
        r = c.post("/api/v1/items/" + iid + "/summary",
                   json={"action": "save_markdown", "markdown": new_md, "expected_revision": rev_now})
        rev_now = r.json()["summary"]["meta"]["revision"] if r.status_code == 200 else rev_now

        # 锁定条目
        r = c.post("/api/v1/items/" + iid + "/lock", json={"locked": True})
        check("B14 锁定条目成功", r.status_code == 200 and (r.json().get("item") or {}).get("locked") is True, r.text[:160])
        r = c.post("/api/v1/items/" + iid + "/summary",
                   json={"action": "save_markdown", "markdown": new_md + "\n锁定后尝试\n", "expected_revision": rev_now})
        check("B15 锁定条目不可保存总结正文 → 409 item_locked", r.status_code == 409 and code(r) == "item_locked", (r.status_code, r.text[:160]))
        c.post("/api/v1/items/" + iid + "/lock", json={"locked": False})
        r = c.post("/api/v1/items/" + iid + "/summary",
                   json={"action": "save_markdown", "markdown": new_md + "\n锁定解除后保存\n", "expected_revision": rev_now})
        check("B16 解锁后 save_markdown 恢复可用", r.status_code == 200 and "锁定解除后保存" in r.json()["summary"]["markdown"], r.text[:200])
        rev_now = r.json()["summary"]["meta"]["revision"]

        r = c.post("/api/v1/items/kb_not_exist_xyz/summary", json={"action": "save_markdown", "markdown": "abc"})
        check("B17 不存在的条目 → 404", r.status_code == 404, (r.status_code, r.text[:160]))

        # 取消确认态 / 其它动作不受影响（回归）
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "bogus"})
        check("B18 未知 action 仍报 400 bad_action（白名单生效）", r.status_code == 400 and code(r) == "bad_action", (r.status_code, r.text[:160]))
        r = c.post("/api/v1/items/" + iid + "/summary", json={"action": "confirm", "expected_revision": rev_now})
        check("B19 confirm 仍正常（既有动作回归）",
              r.status_code == 200 and (r.json().get("summary") or {}).get("meta", {}).get("status") == "confirmed", r.text[:200])

        # ================= C. E0 解析对行内标记的容错 =================
        sample = ("## 一、内容概要\n\n**加粗**与<u>下划线</u>。\n\n"
                  "## 二、重点提炼\n\n### 2.1 要点\n- **粗要点**：应保留标记[c01]\n\n"
                  "### 2.2 概念\n- **术语甲**：定义一\n- 术语乙：定义二[c02]\n\n"
                  "### 2.3 结论\n\n### 2.4 可执行要点\n")
        st, _cit = psvc._parse_summary_body(sample)
        check("C1 要点里保留行内加粗标记（供页面 inlineMd 渲染）",
              len(st["viewpoints"]) == 1 and st["viewpoints"][0]["text"].startswith("**粗要点**")
              and st["viewpoints"][0]["refs"] == ["c01"], st["viewpoints"])
        check("C2 概念行加粗术语 / 普通术语都能解析（冒号不丢）",
              len(st["concepts"]) >= 2 and st["concepts"][0]["term"] == "术语甲" and st["concepts"][0]["definition"] == "定义一"
              and st["concepts"][1]["term"] == "术语乙" and st["concepts"][1]["refs"] == ["c02"], st["concepts"])
        check("C3 类型标签行等杂行不会产生空要点",
              all((x.get("text") or "").strip() for x in st["viewpoints"] + st["conclusions"]))
        sample2 = ("## 三、应用场景\n- **场景一**：适用。\n- 场景二：也用。\n\n## 四、关联提示\n")
        st2, _c2 = psvc._parse_summary_body(sample2)
        check("C4 场景行加粗标题也能解析",
              len(st2["scenarios"]) == 2 and st2["scenarios"][0]["title"] == "场景一"
              and st2["scenarios"][0]["how"] == "适用。", st2["scenarios"])

        # ================= D. POST /api/v1/ai/edit-text =================
        url = "/api/v1/ai/edit-text"
        r = c.post(url, json={})
        check("D1 未提供文字 → 400 bad_request", r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post(url, json={"text": "字" * (tesvc.MAX_TEXT + 1)})
        check("D2 文字超长（>%d）→ 400 bad_request" % tesvc.MAX_TEXT, r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post(url, json={"text": "一段话", "instruction": "改" * (tesvc.MAX_INSTRUCTION + 1)})
        check("D3 指令超长（>%d）→ 400 bad_request" % tesvc.MAX_INSTRUCTION, r.status_code == 400 and code(r) == "bad_request", (r.status_code, r.text[:160]))
        r = c.post(url, json={"text": "一段话", "library_id": "lib_not_exist_xyz"})
        check("D4 库不存在 → 404 library_not_found", r.status_code == 404 and code(r) == "library_not_found", (r.status_code, r.text[:160]))
        r = c.post(url, json={"text": "一段话", "engine": "magic"})
        check("D5 非法 engine 透传 400（复用问归墟 _pick_engine）", r.status_code == 400, (r.status_code, r.text[:160]))

        # 默认设置：云端、本地都不可用
        r = c.post(url, json={"text": "一段话", "library_id": lib_id})
        check("D6 没有可用引擎 → 409 ask_no_engine（中文说明）",
              r.status_code == 409 and code(r) == "ask_no_engine" and "没有可用的回答引擎" in r.text, (r.status_code, r.text[:200]))

        # 打开云端配置
        c.patch("/api/v1/settings", json={"ai_enabled": True, "outbound_enabled": True,
                                          "ai_provider": "deepseek", "ai_api_key": "sk-test-key",
                                          "ai_base_url": "https://api.deepseek.com/v1", "ai_model": "deepseek-chat"})
        orig_cloud, orig_local = tesvc._chat_cloud_edit, tesvc._chat_local_edit
        calls = {"cloud": 0, "local": 0, "args": None}
        try:
            def fake_cloud(ai_cfg, instruction, text, max_tokens=1600):
                calls["cloud"] += 1
                calls["args"] = (instruction, text)
                return "润色后的文字"
            tesvc._chat_cloud_edit = fake_cloud
            r = c.post(url, json={"text": "原始  文字", "instruction": "润色", "library_id": lib_id})
            j = r.json() if r.status_code == 200 else {}
            eng = j.get("engine") or {}
            check("D7 云端编辑成功：返回改写文字 + 引擎信息 + 默认指令与入参",
                  r.status_code == 200 and j.get("text") == "润色后的文字" and j.get("ok") is True
                  and j.get("instruction") == "润色" and eng.get("kind") == "cloud"
                  and eng.get("fallback_from") == "" and eng.get("provider") == "deepseek"
                  and calls["args"] == ("润色", "原始  文字") and isinstance(j.get("elapsed_ms"), int), r.text[:260])
            # 空指令使用默认指令
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id})
            check("D8 指令为空时使用默认润色指令",
                  r.status_code == 200 and r.json().get("instruction") == tesvc.DEFAULT_INSTRUCTION, r.text[:200])
            # 敏感库：拒绝走云端
            sec = c.post("/api/v1/libraries", json={"name": "右键菜单敏感库", "mode": "sensitive"}).json()
            sec_id = (sec.get("library") or {}).get("library_id") or ""
            if sec_id:
                r = c.post(url, json={"text": "敏感库文字", "library_id": sec_id, "engine": "cloud"})
                check("D9 敏感库禁止云端 AI 编辑 → 409 ask_cloud_unavailable（原因提及敏感库）",
                      r.status_code == 409 and code(r) == "ask_cloud_unavailable" and "敏感库" in r.text, (r.status_code, r.text[:200]))
                r = c.post(url, json={"text": "敏感库文字", "library_id": sec_id})
                check("D9b 敏感库 auto 且本地未就绪 → 409 ask_no_engine（含敏感库原因）",
                      r.status_code == 409 and code(r) == "ask_no_engine" and "敏感库" in r.text, (r.status_code, r.text[:200]))
            else:
                check("D9 敏感库创建（形态变化，跳过）", False, sec)

            # 云端失败且本地未就绪 → 502
            def bad_cloud(ai_cfg, instruction, text, max_tokens=1600):
                raise RuntimeError("模拟云端超时")
            tesvc._chat_cloud_edit = bad_cloud
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "auto"})
            check("D10 云端失败且本地未就绪 → 502 edit_cloud_failed（带原因）",
                  r.status_code == 502 and code(r) == "edit_cloud_failed" and "模拟云端超时" in r.text, (r.status_code, r.text[:200]))

            # 本地就绪 + auto：云端失败回退本地
            c.patch("/api/v1/settings", json={"vision_enabled": True, "vision_model": "qwen2.5vl:7b",
                                              "vision_base_url": "http://127.0.0.1:11434"})
            def fake_local(vc, instruction, text):
                calls["local"] += 1
                return "本地改写结果"
            tesvc._chat_local_edit = fake_local
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "auto"})
            j = r.json() if r.status_code == 200 else {}
            eng = j.get("engine") or {}
            check("D11 云端失败 auto 回退本地：fallback_from=cloud、kind=local、返回本地结果",
                  r.status_code == 200 and j.get("text") == "本地改写结果" and eng.get("kind") == "local"
                  and eng.get("fallback_from") == "cloud" and calls["local"] >= 1, r.text[:240])

            # 指定 cloud 时失败不回退
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "cloud"})
            check("D12 显式 engine=cloud 失败不回退本地 → 502 edit_cloud_failed",
                  r.status_code == 502 and code(r) == "edit_cloud_failed", (r.status_code, r.text[:200]))

            # 本地失败 → 502 edit_local_failed
            def bad_local(vc, instruction, text):
                raise RuntimeError("模拟 Ollama 未启动")
            tesvc._chat_local_edit = bad_local
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "local"})
            check("D13 本地失败 → 502 edit_local_failed",
                  r.status_code == 502 and code(r) == "edit_local_failed" and "模拟 Ollama 未启动" in r.text, (r.status_code, r.text[:200]))

            # 空结果 → 502 edit_empty
            tesvc._chat_cloud_edit = lambda ai_cfg, instruction, text, max_tokens=1600: "   "
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "cloud"})
            check("D14 模型返回空白 → 502 edit_empty", r.status_code == 502 and code(r) == "edit_empty", (r.status_code, r.text[:200]))

            # _normalize_answer：把【1】规范成 [1]，整段围栏剥掉
            tesvc._chat_cloud_edit = lambda ai_cfg, instruction, text, max_tokens=1600: "```\n改写【1】\n```"
            r = c.post(url, json={"text": "原始文字", "library_id": lib_id, "engine": "cloud"})
            check("D15 输出经 _normalize_answer 规范化（去围栏、引号归一）",
                  r.status_code == 200 and r.json().get("text") == "改写[1]", r.text[:200])
        finally:
            tesvc._chat_cloud_edit, tesvc._chat_local_edit = orig_cloud, orig_local
            c.patch("/api/v1/settings", json={"ai_enabled": False, "vision_enabled": False})

        # ================= E. 前端静态接线 =================
        idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        js = _web_js()
        be = open(os.path.join(WEB, "body-edit.js"), encoding="utf-8").read()
        css = open(os.path.join(WEB, "app.css"), encoding="utf-8").read()
        rm = open(os.path.join(WEB, "reading-menu.js"), encoding="utf-8").read()
        rmc = open(os.path.join(WEB, "reading-menu.css"), encoding="utf-8").read()
        ann = open(os.path.join(WEB, "reading-annotations.js"), encoding="utf-8").read()

        check("E1 样式与脚本已接入页面，且 reading-menu 在 reading-annotations 之后加载",
              "/reading-menu.css?v=1.0." in idx and "/reading-menu.js?v=1.0." in idx
              and idx.index("/reading-annotations.js") < idx.index("/reading-menu.js")
              and idx.index("/reading-annotations.css") < idx.index("/reading-menu.css"))
        acts = ['data-rm="bold"', 'data-rm="italic"', 'data-rm="strike"', 'data-rm="code"',
                'data-rm="ul"', 'data-rm="ol"', 'data-rm="task"', 'data-rm="quote"', 'data-rm="codeblock"',
                'data-rm="ai"', 'data-rm="indent-menu"', 'data-rm="indent-add"', 'data-rm="indent-sub"',
                'data-rm="dup"', 'data-rm="copy"', 'data-rm="cut"', 'data-rm="del"']
        check("E2 菜单 DOM 含全部功能项（含 H1–H6 循环生成）",
              all(a in rm for a in acts) and "[1, 2, 3, 4, 5, 6].map" in rm and 'data-rm="h\' + n + \'"' in rm)
        check("E3 菜单项文案：H1–H6 / AI 编辑 / 缩进（增加·减少）/ 创建副本 / 复制 / 剪切 / 删除 + 快捷键提示",
              all(k in rm for k in ("AI 编辑", "缩进", "增加缩进", "减少缩进", "创建副本", "复制", "剪切", "删除",
                                    "<kbd>Ctrl+C</kbd>", "<kbd>Ctrl+X</kbd>", "<kbd>Del</kbd>")))
        check("E4 右键接管：捕获阶段 contextmenu，仅在选中文字 + 命中批注文章区 + 有 md 时才接管",
              "document.addEventListener('contextmenu', onContextMenu, true)" in rm
              and "if (!art) return;" in rm and "if (!sel) return;" in rm
              and "const doc = window.GxReadingDoc && typeof window.GxReadingDoc.info === 'function' ? window.GxReadingDoc.info() : null;" in rm
              and "if (!doc || !doc.md) return;" in rm)
        check("E5 选区与文章区复用批注脚本导出（不一致则不接管）",
              "selection: () => selectionInfo()" in ann and "article: () => articleOf()" in ann
              and "RA.selection()" in rm and "RA.article()" in rm)
        check("E6 删除线按正文规范写 <s>…</s>（并识别 ~~ 旧标记）",
              "md.slice(0, ss) + '<s>' + md.slice(ss, ee) + '</s>' + md.slice(ee)" in rm
              and "md.slice(ss - 2, ss) === '~~'" in rm)
        check("E7 所有修改走 GxReadingDoc.save(scope, md) 保存（不直接改 DOM）",
              "await window.GxReadingDoc.save(scope, res.md)" in rm and "window.GxReadingDoc.save(scope, next)" in rm)
        check("E8 提炼要点（E0）限制块级操作并给出提示；锁定条目拒绝并提示",
              "const BLOCK_ACTS = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'task', 'quote', 'codeblock', 'indent-add', 'indent-sub'];" in rm
              and "if (doc.kind === 'e0' && BLOCK_ACTS.includes(act))" in rm
              and "固定七段结构" in rm and "条目已锁定：请先解锁后再编辑" in rm)
        check("E9 AI 编辑弹层：调用 /api/v1/ai/edit-text，展示错误并可重试；支持快捷指令与 Ctrl+Enter/Esc",
              "fetch('/api/v1/ai/edit-text'" in rm and "errEl.hidden = false" in rm
              and "data-rm-ai-fill=" in rm and "e.key === 'Enter' && (e.ctrlKey || e.metaKey)" in rm
              and "e.key === 'Escape'" in rm and "润色" in rm and "精简" in rm and "改成要点" in rm and "扩写" in rm)
        check("E10 菜单定位防溢出 + 缩进子菜单靠右时向左展开",
              "m.classList.toggle('sub-left'" in rm and ".read-menu .rm-subwrap.open .rm-sub { display: block; }" in rmc
              and ".read-menu.sub-left .rm-sub { left: auto; right: calc(100% + 5px); }" in rmc
              and "document.addEventListener('keydown'" in rm)
        check("E11 对外导出 GxReadingMenu（close / isOpen / isAiOpen / _locate / _plain）",
              "window.GxReadingMenu = {" in rm and "isOpen: () =>" in rm and "isAiOpen: () =>" in rm and "_locate: locateSpan" in rm)
        check("E12 退出 / 滚动 / 缩放 / 点空白会关闭菜单与弹层",
              "window.addEventListener('resize'" in rm and "window.addEventListener('scroll'" in rm
              and "closeMenu(); hideAi();" in rm)

        # GxReadingDoc
        check("E13 GxReadingDoc 识别正文 / 图文总结（xa）/ 提炼要点（e0）与锁定状态",
              "window.GxReadingDoc = {" in js and "const kind = scope === 'summary' ? (isXa ? 'xa' : 'e0') : 'body';" in js
              and "locked: !!it.locked" in js and "art.getAttribute('data-ann-scope') === 'summary' ? 'summary' : 'body'" in js)
        check("E14 正文保存：有草稿先 BodyEdit.save()，再 PATCH 带 expected_version",
              "if (window.BodyEdit && BodyEdit.isActive() && BodyEdit.isDirty())" in js
              and "if (!ok) throw new Error('正文有未保存的修改且保存失败，已取消本次右键编辑')" in js
              and "body: newMd, expected_version: cur.version" in js and "state.item = res.item;" in js)
        check("E15 总结保存：POST {action:'save_markdown'} 带 expected_revision，保存后重绘并刷新批注",
              "const payload = { action: 'save_markdown', markdown: newMd };" in js
              and "payload.expected_revision = meta.revision" in js
              and "state.summary = res;" in js and "paintSummaryTab(); paintSumBar();" in js
              and "ReadingAnnotations.refresh()" in js)
        check("E16 E0 视图用 inlineMd 渲染（加粗 / 斜体 / 删除线 / 行内代码保存后立刻生效）",
              "function inlineMd(s)" in js and js.count("inlineMd(") >= 8
              and "st.viewpoints || []).map(x => `<li>${inlineMd(x.text || x)}" in js
              and "inlineMd(st.one_liner" in js and "inlineMd(a.text || '')" in js)
        check("E17 inlineMd 先整体转义再放行固定行内标记（含 <s>/<u> 白名单还原）",
              "h = h.replace(/\\*\\*([^*]+)\\*\\*/g, '<strong>$1</strong>');" in js
              and "h = h.replace(/&lt;s&gt;([\\s\\S]*?)&lt;\\/s&gt;/g, '<s>$1</s>');" in js
              and "h = h.replace(/&lt;u&gt;([\\s\\S]*?)&lt;\\/u&gt;/g, '<u>$1</u>');" in js)
        check("E18 正文标题级别支持到 H6（H1 仍按版式归为 H2）",
              "/^#{1,6}\\s+/.test(ln)" in js and "const lvl = Math.max(2, Math.min(6, ln.match(/^#+/)[0].length));" in js
              and "Math.max(2, Math.min(6, Number(tag.charAt(1)) || 2))" in be)
        check("E19 任务列表渲染：- [ ] / - [x] → ul.md-tasks > li.md-task（方框 ☐/☑ 不参与编辑）",
              "/^\\s*[-*]\\s+\\[[ xX]\\]\\s+/.test(ln)" in js and "ul class=\"md-tasks\"" in js
              and "li class=\"md-task" in js and "md-task-box\" contenteditable=\"false\" aria-hidden=\"true\"" in js
              and ".md ul.md-tasks{" in css and ".md li.md-task.is-done{" in css and ".md .md-task-box{" in css)
        check("E20 编辑器保存时还原任务列表为 Markdown（.md-task-box 不进正文）",
              "li.classList && li.classList.contains('md-task')" in be
              and "const bx = clone.querySelector('.md-task-box'); if (bx) bx.remove();" in be
              and "lines.push('- [' + (on ? 'x' : ' ') + '] ' + tt);" in be)
        check("E21 标题 H4–H6 样式已补齐",
              ".md h4{" in css and ".md h5{" in css and ".md h6{" in css)
        check("E22 旧批注显隐开关测试同步（reading-annotations.js v=1.2.x）",
              "reading-annotations.js?v=1.2." in idx)

        print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
        if FAIL:
            raise SystemExit(1)
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
