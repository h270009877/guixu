# -*- coding: utf-8 -*-
"""归墟 v0.23.3 · 活知识「待我定夺」多选与批量处理 / 管家代管（AI 自动处理）测试（不联网）：

  A 批量忽略 / 批量接受：逐条记账、原子状态正确、可撤销；重复处理逐条报错不中断
  B 批量删除：只删待复核候选，不动原子与原文，不产生决定记录；已处理 / 不存在跳过
  C 参数校验：空 ids / 非数组 / 超上限 / 非法 action / 管家 AI 未就绪
  D 管家代管（mock 演练）：只对公开来源候选调用 AI；归档与张力自动接受、结构修改留给人；
    决定 actor=steward、理由带「管家代管：」；可撤销；AI 用量按 kind=steward 入账
  E 管家代管（假 AI 响应）：解析 accept / dismiss / skip / 缺失 / 坏 JSON；分批 10 条一组；
    请求体只含公开候选且内容截断；决定与理由正确落账
  F 隐私闸门：敏感 / 受保护 / 非公开来源的候选绝不调用 AI，保留在待复核；混合选择时公开照常处理
  G 路由映射：/candidates/batch 对四种 action 与非法 action 的分发

运行：app/.venv/Scripts/python.exe app/tests/test_mind_batch_v0233.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "server"))
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)

from core import Core                                # noqa: E402
from errors import ApiError                          # noqa: E402
from mind.gateway import GatewayError                # noqa: E402
from mind.service import MindService                 # noqa: E402
from routers import mind as mind_router              # noqa: E402
from services import item_ops                        # noqa: E402


class BatchBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guixu-mind-batch-")
        self.core = Core(self.tmp)
        self.svc = MindService(self.core)
        self.std = self.core.create_library("测试通用库", "自动化测试", "standard")["library_id"]

    def tearDown(self):
        try:
            self.svc.close()
        finally:
            try:
                self.core.close()
            finally:
                shutil.rmtree(self.tmp, ignore_errors=True)

    def item(self, title, body, lib_id=None, security_level="public"):
        return self.core.create_item(lib_id or self.std, title, body, category="测试", topic="测试",
                                     security_level=security_level, confirm_sensitive=True)["id"]

    def scan(self):
        return self.svc.scan(trigger="manual")

    def mock_ready(self):
        # v0.30.1：管家代管走独立的「智能管家 AI」配置（steward_ai_*），不再借用主 AI 与活知识授权
        self.core.update_settings({"ai_provider": "mock", "ai_model": "mock-model",
                                   "ai_enabled": True, "outbound_enabled": True,
                                   "steward_ai_provider": "mock", "steward_ai_model": "mock-model",
                                   "steward_ai_enabled": True})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        self.assertTrue(self.svc.gateway.status()["can_call"])
        self.assertTrue(self.svc.gateway.status("steward")["can_call"])

    def public_atom(self, text, title="资料"):
        iid = self.item(title, "## 节\n\n" + text)
        self.scan()
        row = self.svc.store.one("SELECT atom_id FROM atoms WHERE text=?", (text,))
        self.assertIsNotNone(row, "扫描后应存在原子：" + text[:20])
        return row["atom_id"], iid

    def direct_candidate(self, kind, atom_id, suffix, before=None, after=None, related_id=""):
        ev = self.svc._evidence_json([atom_id])
        cid = self.svc._add_candidate(kind, "测试候选 %s：%s" % (suffix, kind), "测试用候选摘要，公开来源。", "medium", 0.9,
                                      "atom", atom_id, ev, before=before or {"text": "测试原文"}, after=after or {},
                                      fingerprint="test:%s:%s:%s" % (kind, suffix, time.time_ns()), related_id=related_id)
        self.assertTrue(cid)
        return cid

    def orphan_archive_candidate(self, text, lib_id=None, security_level="public", title="待失据资料"):
        iid = self.item(title, "## 节\n\n" + text, lib_id=lib_id, security_level=security_level)
        self.scan()
        item_ops.delete_item(self.core, iid)
        self.scan()
        rows = self.svc.store.all("SELECT id,kind,status,target_id FROM candidates WHERE kind='archive_atom' AND status='pending'")
        for r in rows:
            atom = self.svc.store.one("SELECT text FROM atoms WHERE atom_id=?", (r["target_id"],))
            if atom and atom["text"] == text:
                return r["id"], r["target_id"]
        self.fail("未生成失据归档候选")

    def count_decisions(self):
        return int(self.svc.store.scalar("SELECT COUNT(*) FROM decisions"))


class BatchDecideTests(BatchBase):
    def test_batch_dismiss_and_accept_with_undo(self):
        a1 = self.public_atom("周会纪要必须记录行动项、负责人与截止日期，并在会后二十四小时内发给全体参会成员。", "周会规则")
        a2 = self.public_atom("采购付款前必须同时核对到货批次、检验报告与发票金额，三者一致后由财务复核签字。", "付款规则")
        c1 = self.direct_candidate("archive_atom", a1[0], "d1")
        c2 = self.direct_candidate("tension", a2[0], "d2")
        before_dec = self.count_decisions()
        r = self.svc.batch_decide([c1, c2], "dismiss", reason="批量测试忽略")
        self.assertEqual((r["requested"], r["done"]), (2, 2))
        self.assertEqual(r["failed"], [])
        self.assertEqual(r["items"][0]["status"], "dismissed")
        self.assertEqual(self.count_decisions(), before_dec + 2)
        for cid in (c1, c2):
            row = self.svc.store.one("SELECT status,decided_by,decision_reason FROM candidates WHERE id=?", (cid,))
            self.assertEqual((row["status"], row["decided_by"], row["decision_reason"]), ("dismissed", "human", "批量测试忽略"))
            self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (a1[0] if cid == c1 else a2[0],))["status"], "active")
        # 已处理过的再批量：逐条报错但不中断
        again = self.svc.batch_decide([c1, c2], "dismiss")
        self.assertEqual((again["done"], len(again["failed"])), (0, 2))
        self.assertEqual({x["code"] for x in again["failed"]}, {"ALREADY_DECIDED"})

        # 批量接受：失据原子归档 + 可撤销；其中一条失败不影响另一条
        hid, atom_id = self.orphan_archive_candidate("失据以后仍然完整的知识句子：所有交付文档必须保留版本号和审批记录。")
        t_atom = self.public_atom("张力测试句子：团队应当每周同步一次进度，并在纪要里写明阻塞项。", "张力句")[0]
        t_cid = self.direct_candidate("tension", t_atom, "t1", before={"atom_id": t_atom, "text": "团队应当每周同步一次进度"},
                                      after={"other_atom_id": a2[0], "other_text": "团队每周同步进度", "suggestion": "review_not_rewrite"}, related_id=a2[0])
        acc = self.svc.batch_decide([hid, t_cid], "accept", reason="批量测试接受")
        self.assertEqual((acc["requested"], acc["done"], len(acc["failed"])), (2, 2, 0))
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom_id,))["status"], "archived")
        dec_rows = self.svc.store.all("SELECT * FROM decisions WHERE candidate_id=? AND action='accepted'", (hid,))
        self.assertEqual(len(dec_rows), 1)
        self.assertEqual(json.loads(dec_rows[0]["undo_json"])["kind"], "restore_atom_status")
        self.svc.undo_decision(dec_rows[0]["id"], reason="批量撤销")
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom_id,))["status"], "orphaned")
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (hid,))["status"], "pending")

    def test_batch_delete_only_removes_pending_suggestions(self):
        atom = self.public_atom("删除测试用原子：所有报销单必须附上电子发票原件，并在月底前提交财务。", "报销规则")[0]
        c1 = self.direct_candidate("archive_atom", atom, "del1")
        c2 = self.direct_candidate("tension", atom, "del2")
        c3 = self.direct_candidate("archive_atom", atom, "del3")
        self.svc.decide(c3, "dismiss")
        dec_before = self.count_decisions()
        r = self.svc.batch_delete([c1, c2, c3, "cnd_missing_xyz"])
        self.assertEqual((r["requested"], r["deleted"]), (4, 2))
        codes = {x["id"]: x for x in r["skipped"]}
        self.assertEqual(codes[c3]["status"], "dismissed")
        self.assertEqual(codes["cnd_missing_xyz"]["status"], "")
        self.assertIsNone(self.svc.store.one("SELECT id FROM candidates WHERE id=?", (c1,)))
        self.assertIsNone(self.svc.store.one("SELECT id FROM candidates WHERE id=?", (c2,)))
        self.assertIsNotNone(self.svc.store.one("SELECT id FROM candidates WHERE id=?", (c3,)))
        self.assertEqual(self.count_decisions(), dec_before, "删除建议不应产生决定记录")
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom,))["status"], "active")
        self.assertTrue(self.svc.store.one("SELECT id FROM episodes WHERE summary LIKE '删除 %'"), "应记入操作轨迹")

    def test_validation(self):
        for bad in ([], None, "cnd_1", [""], ["  "]):
            with self.assertRaises(GatewayError) as ctx:
                self.svc.batch_decide(bad, "dismiss")
            self.assertEqual(ctx.exception.code, "BAD_REQUEST")
        with self.assertRaises(GatewayError) as ctx:
            self.svc.batch_delete([])
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")
        with self.assertRaises(GatewayError) as ctx:
            self.svc.batch_decide(["cnd_x"], "archive")
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")
        with self.assertRaises(GatewayError) as ctx:
            self.svc.steward(["cnd_x"])
        self.assertEqual(ctx.exception.code, "CONSENT_REQUIRED")
        self.mock_ready()
        many = ["cnd_%d" % i for i in range(self.svc.STEWARD_MAX + 1)]
        with self.assertRaises(GatewayError) as ctx:
            self.svc.steward(many)
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")
        self.assertIn("最多处理", ctx.exception.message)


class StewardMockTests(BatchBase):
    def test_steward_mock_rules_actor_and_undo(self):
        hid, atom_id = self.orphan_archive_candidate("失据后仍完整：每次发布前都要跑一遍回归测试并留存日志。")
        dup_atom, _ = self.public_atom("周会纪要必须在会后二十四小时内上传，并由项目负责人核对行动项、负责人和截止日期，确认无误后抄送全体参会成员。", "纪要一")
        dup_cid = self.direct_candidate("near_duplicate", dup_atom, "dup1", before={"keep": dup_atom, "merge": dup_atom, "texts": ["甲句", "乙句"]},
                                        after={"source_atom": dup_atom, "target_atom": dup_atom})
        t_atom, _ = self.public_atom("张力句：所有设计稿都应当保留分层源文件，方便后续改稿。", "张力资源")
        t_cid = self.direct_candidate("tension", t_atom, "ten1", before={"atom_id": t_atom, "text": "应当保留分层源文件"},
                                      after={"other_atom_id": dup_atom, "other_text": "不必保留分层源文件", "suggestion": "review_not_rewrite"}, related_id=dup_atom)
        self.mock_ready()
        res = self.svc.steward([hid, dup_cid, t_cid])
        self.assertEqual(res["requested"], 3)
        self.assertEqual((res["handled"], res["accepted"], res["dismissed"]), (2, 2, 0))
        self.assertEqual([x["id"] for x in res["left"]], [dup_cid])
        self.assertEqual(res["left"][0]["code"], "ai_skip")
        self.assertTrue(res["ai"]["mock"])
        self.assertEqual(res["failed"], [])
        # 归档候选被接受并记录 actor=steward + 理由带「管家代管：」
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom_id,))["status"], "archived")
        dec = self.svc.store.one("SELECT * FROM decisions WHERE candidate_id=? AND action='accepted'", (hid,))
        self.assertEqual(dec["actor"], "steward")
        self.assertTrue(dec["reason"].startswith("管家代管："))
        # 张力候选：接受只是核对，不改写原子
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (t_cid,))["status"], "accepted")
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (t_atom,))["status"], "active")
        # 近重复候选未动，仍是 pending
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (dup_cid,))["status"], "pending")
        # AI 用量按 kind=steward 入账；批量轨迹可查
        self.assertTrue(self.svc.store.one("SELECT id FROM ai_usage WHERE kind='steward'"))
        self.assertTrue(self.svc.store.one("SELECT id FROM episodes WHERE summary LIKE '管家代管：%'"))
        # 管家决定可撤销（恢复待复核）
        self.svc.undo_decision(dec["id"], actor="human", reason="管家误判，撤销")
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (atom_id,))["status"], "orphaned")
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (hid,))["status"], "pending")
        # 再管家一次（已处理项会被跳过）
        res2 = self.svc.steward([hid, t_cid, "cnd_missing"])
        self.assertEqual(res2["handled"], 1)
        codes = {x["id"]: x["code"] for x in res2["left"]}
        self.assertEqual(codes.get(t_cid), "not_pending")
        self.assertEqual(codes.get("cnd_missing"), "not_found")


class StewardAiTests(BatchBase):
    def _ai_ready(self, transport):
        self.core.update_settings({"ai_provider": "deepseek", "ai_base_url": "https://api.example.com/v1",
                                   "ai_model": "steward-test", "ai_api_key": "sk-test",
                                   "ai_enabled": True, "outbound_enabled": True,
                                   "steward_ai_provider": "deepseek", "steward_ai_base_url": "https://api.example.com/v1",
                                   "steward_ai_model": "steward-test", "steward_ai_api_key": "sk-test",
                                   "steward_ai_enabled": True})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        self.svc.gateway.transport = transport
        self.svc.gateway._validate_endpoint = lambda url: None
        self.assertTrue(self.svc.gateway.status()["can_call"])
        self.assertTrue(self.svc.gateway.status("steward")["can_call"])

    def test_steward_parses_ai_decisions_and_chunks(self):
        atom_a, _ = self.public_atom("真实 AI 测试甲：所有合同必须由法务和财务分别审核后再签署盖章。", "合同审核")
        atom_b, _ = self.public_atom("真实 AI 测试乙：每周一上午十点前提交上周客户跟进记录和下周计划。", "周报规则")
        hid, h_atom = self.orphan_archive_candidate("真实 AI 测试失据句：交付文档必须包含版本号、审批人与变更说明。")
        dup_cid = self.direct_candidate("near_duplicate", atom_a, "dup", before={"keep": atom_a, "merge": atom_b, "texts": ["合同需法务财务审核", "合同由法务审核"]},
                                        after={"source_atom": atom_b, "target_atom": atom_a})
        edit_cid = self.direct_candidate("edit_atom", atom_b, "edit", before={"text": "每周一提交客户跟进记录"},
                                         after={"new_text": "每周一上午十点前提交客户跟进记录", "kind": "rule"})
        # 共 11 条待处理 → 验证按 10 条一批调用两次
        extra = [self.direct_candidate("tension", atom_a, "x%d" % i, before={"atom_id": atom_a, "text": "说法甲"},
                                       after={"other_atom_id": atom_b, "other_text": "说法乙", "suggestion": "review_not_rewrite"}, related_id=atom_b) for i in range(8)]
        all_ids = [hid, dup_cid, edit_cid] + extra
        calls = []

        def fake_transport(endpoint, headers, body):
            payload = json.loads(body["messages"][1]["content"])
            cands = payload["candidates"]
            calls.append({"endpoint": endpoint, "ids": [c["id"] for c in cands], "chars": len(body["messages"][1]["content"])})
            items = []
            for c in cands:
                if c["id"] == dup_cid:
                    items.append({"id": c["id"], "decision": "dismiss", "reason": "条件不同，不算重复"})
                elif c["id"] == edit_cid:
                    items.append({"id": c["id"], "decision": "skip", "reason": "需要人工确认原意"})
                else:
                    items.append({"id": c["id"], "decision": "accept", "reason": "句子完整，可正式归档"})
            content = json.dumps({"items": items}, ensure_ascii=False)
            return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}}

        self._ai_ready(fake_transport)
        res = self.svc.steward(all_ids, reason="用户确认代管")
        self.assertEqual(len(calls), 2, "11 条候选应分成两批（10 + 1）")
        self.assertEqual(sorted(len(c["ids"]) for c in calls), [1, 10])
        self.assertEqual(res["requested"], 11)
        self.assertEqual(res["accepted"], 9)   # 1 失据 + 8 extra
        self.assertEqual(res["dismissed"], 1)  # dup
        self.assertEqual(res["handled"], 10)
        self.assertFalse(res["ai"]["mock"])
        self.assertEqual(res["ai"]["provider"], "deepseek")
        self.assertEqual(res["failed"], [])
        left = {x["id"]: x for x in res["left"]}
        self.assertEqual(list(left.keys()), [edit_cid])
        self.assertEqual(left[edit_cid]["code"], "ai_skip")
        # 决定落账：理由带 AI 建议 + 用户备注，actor=steward
        d_dup = self.svc.store.one("SELECT * FROM decisions WHERE candidate_id=? AND action='dismissed'", (dup_cid,))
        self.assertEqual(d_dup["actor"], "steward")
        self.assertIn("条件不同，不算重复", d_dup["reason"])
        self.assertIn("用户确认代管", d_dup["reason"])
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (edit_cid,))["status"], "pending")
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (h_atom,))["status"], "archived")
        # 请求只发公开候选的截断摘要，包含 id / kind / summary，不含数据库内部字段
        sent_text = json.dumps(calls)
        self.assertIn(hid, sent_text)
        self.assertNotIn("fingerprint", sent_text)
        self.assertNotIn("sk-test", sent_text)
        self.assertTrue(self.svc.store.one("SELECT id FROM ai_usage WHERE kind='steward'"))

    def test_steward_handles_unparseable_and_missing_ai_answers(self):
        atom, _ = self.public_atom("坏响应测试用原子：每次盘点后必须由仓库主管和财务共同签字确认差异。", "盘点规则")
        other, _ = self.public_atom("坏响应测试对照句：库存差异超过五百元时应在当天提交书面说明。", "差异说明")
        c1 = self.direct_candidate("tension", atom, "bad1", before={"atom_id": atom, "text": "说法甲"},
                                   after={"other_atom_id": other, "other_text": "说法乙", "suggestion": "review_not_rewrite"}, related_id=other)
        c2 = self.direct_candidate("tension", atom, "bad2", before={"atom_id": atom, "text": "说法甲"},
                                   after={"other_atom_id": other, "other_text": "说法乙", "suggestion": "review_not_rewrite"}, related_id=other)

        def bad_transport(endpoint, headers, body):
            return {"choices": [{"message": {"content": "抱歉，我无法给出判断。"}}], "usage": {"total_tokens": 20}}

        self._ai_ready(bad_transport)
        res = self.svc.steward([c1, c2])
        self.assertEqual((res["handled"], res["accepted"], res["dismissed"]), (0, 0, 0))
        self.assertEqual({x["id"]: x["code"] for x in res["left"]}, {c1: "no_decision", c2: "no_decision"})
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (c1,))["status"], "pending")

        # 只返回其中一条：另一条记「AI 没有给出明确建议」，不猜测
        def partial_transport(endpoint, headers, body):
            payload = json.loads(body["messages"][1]["content"])
            first = payload["candidates"][0]["id"]
            content = json.dumps({"items": [{"id": first, "decision": "accept", "reason": "完整"}]}, ensure_ascii=False)
            return {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 30}}

        self.svc.gateway.transport = partial_transport
        res2 = self.svc.steward([c1, c2])
        self.assertEqual(res2["accepted"], 1)
        self.assertEqual(res2["left"][0]["code"], "no_decision")
        self.assertEqual(res2["left"][0]["id"], c2)
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (c2,))["status"], "pending")


class StewardPrivacyTests(BatchBase):
    def test_sensitive_candidates_never_sent_to_ai(self):
        pub_atom, _ = self.public_atom("公开隐私测试句：售后工单必须在二十四小时内首次响应并记录处理人。", "售后规则")
        other_atom, _ = self.public_atom("公开隐私测试对照句：工单超时后需要主管复核并通知客户。", "售后升级")
        pub_cid = self.direct_candidate("tension", pub_atom, "pub", before={"atom_id": pub_atom, "text": "二十四小时内响应"},
                                        after={"other_atom_id": other_atom, "other_text": "超时需主管复核", "suggestion": "review_not_rewrite"}, related_id=other_atom)
        sens = self.core.create_library("敏感资料库", "隐私测试", "sensitive")["library_id"]
        hid, h_atom = self.orphan_archive_candidate("机密翡翠路线只在每月第三个周二由值守人打开并登记。", lib_id=sens, security_level="private", title="秘密路线")
        # 即使 AI 配置为真实可达，也不应收到敏感候选
        calls = []

        def fake_transport(endpoint, headers, body):
            calls.append(body["messages"][1]["content"])
            payload = json.loads(body["messages"][1]["content"])
            content = json.dumps({"items": [{"id": c["id"], "decision": "accept", "reason": "可归档"} for c in payload["candidates"]]}, ensure_ascii=False)
            return {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 50}}

        self.core.update_settings({"ai_provider": "deepseek", "ai_base_url": "https://api.example.com/v1",
                                   "ai_model": "steward-test", "ai_api_key": "sk-test",
                                   "ai_enabled": True, "outbound_enabled": True,
                                   "steward_ai_provider": "deepseek", "steward_ai_base_url": "https://api.example.com/v1",
                                   "steward_ai_model": "steward-test", "steward_ai_api_key": "sk-test",
                                   "steward_ai_enabled": True})
        self.svc.update_consent({"enabled": True, "allow_cloud": True, "allow_dream": True})
        self.svc.gateway.transport = fake_transport
        self.svc.gateway._validate_endpoint = lambda url: None
        # 直接查：敏感候选不算公开
        cand = self.svc.get_candidate(hid)
        self.assertFalse(self.svc._candidate_is_public(cand))
        res = self.svc.steward([hid, pub_cid])
        self.assertEqual(res["accepted"], 1)
        self.assertEqual(res["handled"], 1)
        left = {x["id"]: x for x in res["left"]}
        self.assertEqual(left[hid]["code"], "not_public")
        self.assertEqual(len(calls), 1)
        self.assertNotIn("翡翠路线", calls[0])
        self.assertIn(pub_cid, calls[0])
        self.assertEqual(self.svc.store.one("SELECT status FROM atoms WHERE atom_id=?", (h_atom,))["status"], "orphaned")
        self.assertEqual(self.svc.store.one("SELECT status FROM candidates WHERE id=?", (hid,))["status"], "pending")
        # 仅敏感候选时，完全不调用 AI，也不产生 ai_usage 记录
        usage_before = int(self.svc.store.scalar("SELECT COUNT(*) FROM ai_usage"))
        res2 = self.svc.steward([hid])
        self.assertEqual((res2["handled"], len(res2["left"])), (0, 1))
        self.assertEqual(res2["left"][0]["code"], "not_public")
        self.assertEqual(int(self.svc.store.scalar("SELECT COUNT(*) FROM ai_usage")), usage_before)

    def test_router_batch_dispatch(self):
        atom, _ = self.public_atom("路由测试用原子：所有归档记录必须保留原始创建时间与修改人。", "路由规则")
        other, _ = self.public_atom("路由测试对照原子：修改记录时要同时写明原因与审批人。", "路由对照")
        c1 = self.direct_candidate("tension", atom, "r1", before={"atom_id": atom, "text": "保留创建时间"},
                                   after={"other_atom_id": other, "other_text": "写明原因与审批人", "suggestion": "review_not_rewrite"}, related_id=other)
        c2 = self.direct_candidate("tension", atom, "r2", before={"atom_id": atom, "text": "保留创建时间"},
                                   after={"other_atom_id": other, "other_text": "写明原因与审批人", "suggestion": "review_not_rewrite"}, related_id=other)
        out = mind_router.batch_candidates({"action": "dismiss", "ids": [c1, c2], "reason": "路由"}, mind=self.svc)
        self.assertEqual((out["action"], out["done"]), ("dismiss", 2))
        c3 = self.direct_candidate("tension", atom, "r3", before={"atom_id": atom, "text": "保留创建时间"},
                                   after={"other_atom_id": other, "other_text": "写明原因与审批人", "suggestion": "review_not_rewrite"}, related_id=other)
        out2 = mind_router.batch_candidates({"action": "delete", "ids": [c3]}, mind=self.svc)
        self.assertEqual(out2["deleted"], 1)
        self.mock_ready()
        c4 = self.direct_candidate("tension", atom, "r4", before={"atom_id": atom, "text": "保留创建时间"},
                                   after={"other_atom_id": other, "other_text": "写明原因与审批人", "suggestion": "review_not_rewrite"}, related_id=other)
        out3 = mind_router.batch_candidates({"action": "steward", "ids": [c4]}, mind=self.svc)
        self.assertEqual((out3["action"], out3["accepted"]), ("steward", 1))
        with self.assertRaises(ApiError) as ctx:
            mind_router.batch_candidates({"action": "merge_all", "ids": [c4]}, mind=self.svc)
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")
        with self.assertRaises(ApiError) as ctx:
            mind_router.batch_candidates({"action": "delete", "ids": []}, mind=self.svc)
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")


if __name__ == "__main__":
    unittest.main(verbosity=2)
