# -*- coding: utf-8 -*-
"""归墟 v0.23.3 · 活知识「待我定夺」多选 + 批量处理 + 管家代管（静态契约检查，不联网）：

  B1 批量工具条（mind.js）：计数 / 全选 / 取消选择 / 反选 / 全部通过 / 全部忽略 / 全部删除 / 管家代管，
     初始与选中态的禁用逻辑（noPick / noList）
  B2 候选卡片：标题行顺序「复选框 → 两位序号 → 标题」，勾选态 is-picked 高亮，aria-label 便于读屏
  B3 勾选状态管理：checked 在切换范围 / 类型 / 刷新后清理失效项；change 事件委托 + syncReviewPickUI 同步计数与禁用
  B4 runReviewBatch：四种动作各有确认弹窗（删除为危险确认、管家说明公开来源 / mock / 可撤销），
     AI 未就绪时直接提示不弹窗；POST /mind/candidates/batch；完成后清选中并重载
  B5 决定历史：actor=steward 显示「由管家代管（AI）」，ai 显示「由 AI 生成」
  B6 mind.css：批量工具条 / 选择框 / 序号 / 选中高亮 / AI 按钮样式存在
  B7 后端契约：/candidates/batch 路由四动作映射；service 批量与管家（限额、同意校验、公开来源过滤、actor=steward）
  B8 E2E 脚本与验收产物存在（验收截图_v0.23.3/）

运行：app/.venv/Scripts/python.exe app/tests/test_mind_batch_ui_v0233.py
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, ".."))
WEB = os.path.join(APP, "web")
ROOT = os.path.normpath(os.path.join(APP, "..", ".."))
mj = open(os.path.join(WEB, "mind.js"), encoding="utf-8").read()
mc = open(os.path.join(WEB, "mind.css"), encoding="utf-8").read()
svc = open(os.path.join(APP, "server", "mind", "service.py"), encoding="utf-8").read()
rt = open(os.path.join(APP, "server", "routers", "mind.py"), encoding="utf-8").read()

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""))


def seg(text, start, end):
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    if i < 0 or j < 0:
        return ""
    return text[i:j]


def main():
    # B1 批量工具条
    bar = seg(mj, "function reviewBatchBarHtml() {", "function candidateCardHtml(c, idx) {")
    check("B1a 工具条容器 #mxReviewBatch + 计数 #mxBatchCount「已选 n / total」",
          'id="mxReviewBatch"' in bar and 'id="mxBatchCount">已选 <b>' in bar and "'</b> / ' + total" in bar, bar[:300])
    check("B1b 三个选择按钮：全选 / 取消选择 / 反选",
          all(k in bar for k in ('data-mx-action="review-pick-all"', '>全选</button>',
                                 'data-mx-action="review-pick-none"', '>取消选择</button>',
                                 'data-mx-action="review-pick-invert"', '>反选</button>')), bar[:600])
    check("B1c 四个批量按钮：全部通过 / 全部忽略 / 全部删除 / 管家代管（data-batch 动作名正确）",
          all(k in bar for k in ('data-mx-action="review-batch" data-batch="accept"', "'全部通过'",
                                 'data-mx-action="review-batch" data-batch="dismiss"', "'全部忽略'",
                                 'data-mx-action="review-batch" data-batch="delete"', "'全部删除'",
                                 'data-mx-action="review-batch" data-batch="steward"', "'管家代管'",
                                 "I('sparkle')")), bar[600:])
    check("B1d 禁用逻辑：批量按钮未选中或处理中禁用；取消选择未选中禁用；全选 / 反选无列表或处理中禁用",
          "var noPick = busy || !picked;" in bar and "var noList = busy || !total;" in bar
          and bar.count("(noPick ? ' disabled' : '')") == 4
          and "(noList ? ' disabled' : '')" in bar and "(busy || !picked ? ' disabled' : '')" in bar, "")
    check("B1e 处理中显示 spinner 文案（处理中… / 管家代管中…）",
          "busy === 'accept' ? spinner() + '处理中…'" in bar and "busy === 'steward' ? spinner() + '管家代管中…'" in bar
          and bar.count("spinner() + '处理中…'") == 3, "")

    # B2 候选卡片
    card = seg(mj, "function candidateCardHtml(c, idx) {", "function decisionCardHtml(dec) {")
    check("B2a 两位序号按列表位置生成（01/02/…，≥10 不加前导零）",
          "var no = (idx + 1 < 10 ? '0' : '') + (idx + 1);" in card and "s.items.map(function (c, i) { return candidateCardHtml(c, i); })" in mj, card[:300])
    h3 = card[card.find("'<h3>"):card.find("'<p class=\"mx-review-summary\">")]
    check("B2b 标题行顺序：label.mx-review-pick（checkbox）→ span.mx-review-no → span.mx-review-title-tx",
          0 <= h3.find('class="mx-review-pick"') < h3.find('type="checkbox" data-mx-pick=')
          < h3.find('class="mx-review-no"') < h3.find('class="mx-review-title-tx"'), h3[:400])
    check("B2c 复选框带勾选态 / 处理中禁用 / 读屏标签「选中第 0N 条：标题」",
          "aria-label=\"选中第 ' + no + ' 条：" in h3 and "(picked ? ' checked' : '')" in h3
          and "(M.review.batchBusy ? ' disabled' : '')" in h3, h3[:500])
    check("B2d 选中卡片加 is-picked 类；单条操作按钮在批量处理中也锁定",
          "(picked ? ' is-picked' : '')" in card and "var locked = busy || !!M.review.batchBusy;" in mj, "")

    # B3 勾选状态管理
    check("B3a 状态含 checked / batchBusy；切换范围、类型、回到待复核时清空选中",
          "checked: {}, batchBusy: ''" in mj and "s.checked = {}; s.batchBusy = '';" in mj, "")
    load = seg(mj, "async function loadReview(", "function reviewPickedIds() {")
    check("B3b 刷新列表后清理已不在列表里的勾选（validPick）",
          "var validPick = {};" in load and "if (!validPick[k]) delete s.checked[k];" in load, load[-400:])
    check("B3c 事件委托：勾选 / 取消勾选走 toggleReviewPick；工具条三按钮与 review-batch 接入 handleMindAction",
          "if (t.matches && t.matches('input[data-mx-pick]')) { toggleReviewPick(t.getAttribute('data-mx-pick'), t.checked); return; }" in mj
          and "case 'review-pick-all': setReviewPicks('all'); break;" in mj
          and "case 'review-pick-none': setReviewPicks('none'); break;" in mj
          and "case 'review-pick-invert': setReviewPicks('invert'); break;" in mj
          and "case 'review-batch': return runReviewBatch(ds.batch || '');" in mj, "")
    sync = seg(mj, "function syncReviewPickUI() {", "function toggleReviewPick(id, on) {")
    check("B3d syncReviewPickUI：同步复选框、卡片高亮、计数文字，并在非处理中时刷新按钮禁用态",
          all(k in sync for k in ("cb.checked = on;", "card.classList.toggle('is-picked', on);",
                                  "cnt.innerHTML = '已选 <b>' + picked + '</b> / ' + items.length;",
                                  "if (bar && !s.batchBusy)", "btn.disabled = !picked;")), sync[:500])
    picks = seg(mj, "function setReviewPicks(mode) {", "function batchKindCounts(list) {")
    check("B3e 全选 / 取消选择 / 反选 三种模式的集合运算；处理中忽略点击",
          all(k in picks for k in ("if (mode === 'all')", "else if (mode === 'invert')", "s.checked = next;", "if (s.batchBusy) return;")), picks)

    # B4 runReviewBatch
    rb = seg(mj, "async function runReviewBatch(action) {", "// ------------------------------------------------------------------ 问问归墟")
    check("B4a 未勾选时提示；四种动作各有确认弹窗与确认按钮文案",
          "if (!ids.length) { notify('请先勾选要处理的候选条目'); return; }" in rb
          and "'全部通过选中的 ' + nPick + ' 条候选？'" in rb and "'全部通过（' + nPick + ' 条）'" in rb
          and "'全部忽略选中的 ' + nPick + ' 条建议？'" in rb and "'全部忽略（' + nPick + ' 条）'" in rb
          and "'删除选中的 ' + nPick + ' 条待复核建议？'" in rb and "confirmText: '全部删除（' + nPick + ' 条）', danger: true" in rb
          and "'让管家（AI）代管这 ' + nPick + ' 条？'" in rb and "'开始代管（' + nPick + ' 条）'" in rb, rb[:600])
    check("B4b 全部通过弹窗按类型说明动作（合并 / 归档 / 纠错 / 核对）；删除弹窗写明只删建议、不动原子与原文",
          all(k in rb for k in ("if (cnt.near_duplicate) bits.push('合并近重复 '", "if (cnt.archive_atom) bits.push('归档失据原子 '",
                                "if (cnt.edit_atom) bits.push('应用纠错 '", "if (cnt.tension) bits.push('核对张力 '",
                                "只把建议从待复核列表移除，不会删除或改写任何原子与原文")), "")
    check("B4c 管家代管：AI 未就绪 → toast 提示原因并返回（不弹窗）；就绪时说明公开来源才出网 / mock 演练 / 可撤销",
          "if (!ai.can_call) {" in rb and "notify('管家需要调用 AI，但当前不可调用：' + why + '。可到设置中完成授权与配置');" in rb
          and "只有公开来源的候选才会发给 AI，受保护或非公开来源会自动跳过" in rb
          and "(ai.is_mock ? '（当前为 mock 演练，不访问网络）' : '')" in rb and "AI 做出的每次决定都会记入决定历史，可撤销" in rb, rb[600:1800])
    check("B4d 请求：POST /mind/candidates/batch，body {ids, action, reason?}，超时 180s",
          "var res = await api('/mind/candidates/batch', 'POST', payload, 180000);" in rb
          and "payload.action = 'accept'; payload.reason = answer.reason || '';" in rb
          and "payload.action = 'dismiss'; payload.reason = answer.reason || '';" in rb
          and "payload.action = 'delete';" in rb and "payload.action = 'steward';" in rb, "")
    check("B4e 完成文案：全部通过 / 全部忽略 / 删除 / 管家（处理 N 条，接受 a、忽略 d，mock 演练，决定已记入账本）",
          all(k in rb for k in ("'管家已处理 ' + n(res.handled) + ' 条（接受 ' + n(res.accepted) + '、忽略 ' + n(res.dismissed) + '）'",
                                "'（mock 演练，未联网）'", "'已删除 ' + n(res.deleted) + ' 条待复核建议（未改动任何原子与原文）'",
                                "(action === 'accept' ? '已全部通过 ' : '已全部忽略 ') + d + ' 条候选'")), "")
    check("B4f 完成后：清掉已处理的勾选、重载列表与总览；失败时恢复按钮并提示",
          "ids.forEach(function (id) { delete s.checked[id]; });" in rb
          and "await loadReview();" in rb and "await loadOverview();" in rb
          and "notify('批量处理失败：' + errMsg(e));" in rb, rb[-700:])

    # B5 决定历史 actor 文案
    check("B5 决定历史 actor 显示：steward → 由管家代管（AI），ai → 由 AI 生成，human → 由你决定",
          "(dec.actor === 'steward' ? '由管家代管（AI）' : (dec.actor === 'ai' ? '由 AI 生成'" in mj
          and "dec.actor === 'human' ? '由你决定'" in mj, "")

    # B6 CSS
    check("B6a mind.css：工具条行 .mx-review-tools 与批量条 .mx-batch / 计数 / 按钮态（is-ok / is-danger / is-ai / :disabled）",
          all(k in mc for k in (".mx-review-tools {", ".mx-batch {", ".mx-batch-count {", ".mx-batch-btn {",
                                ".mx-batch-btn:disabled {", ".mx-batch-btn.is-ok {", ".mx-batch-btn.is-danger {",
                                ".mx-batch-btn.is-ai {")), "")
    check("B6b mind.css：勾选控件 .mx-review-pick（accent-color）、序号 .mx-review-no、标题 .mx-review-title-tx、选中高亮 is-picked",
          all(k in mc for k in (".mx-review-pick {", "accent-color: var(--mx-green", ".mx-review-no {",
                                ".mx-review-card.is-picked .mx-review-no {", ".mx-review-title-tx {",
                                ".mx-review-card.is-picked {")), "")

    # B7 后端契约
    check("B7a 路由 /candidates/batch：accept/dismiss → batch_decide(…, 'human')，delete → batch_delete，steward → steward，其余 400",
          '@router.post("/candidates/batch")' in rt
          and 'if action in ("accept", "dismiss"):' in rt and "return _call(mind.batch_decide, ids, action," in rt
          and 'if action == "delete":' in rt and "return _call(mind.batch_delete, ids)" in rt
          and 'if action == "steward":' in rt and "return _call(mind.steward, ids," in rt
          and 'raise ApiError("BAD_REQUEST", "action 只能是 accept / dismiss / delete / steward", 400)' in rt, "")
    check("B7b 服务常量与参数校验：BATCH_MAX=500 / STEWARD_MAX=60 / STEWARD_CHUNK=10；ids 必须数组且非空；管家超限 400",
          all(k in svc for k in ("BATCH_MAX = 500", "STEWARD_MAX = 60", "STEWARD_CHUNK = 10",
                                 'raise GatewayError("BAD_REQUEST", "ids 必须是候选编号数组", 400)',
                                 'raise GatewayError("BAD_REQUEST", "请先勾选要处理的候选条目", 400)',
                                 '"管家代管一次最多处理 %d 条，请分批勾选" % self.STEWARD_MAX')), "")
    bd = seg(svc, "def batch_decide(self, ids", "def batch_delete(self, ids):")
    check("B7c batch_decide：逐条 decide，失败收进 failed 不中断；多于 1 条记 episode + 审计 batch_<action>",
          all(k in bd for k in ("r = self.decide(cid, action, reason, actor, public_only=public_only)", "except GatewayError as e:",
                                "failed.append({\"id\": cid, \"code\": e.code, \"message\": e.message})",
                                "if len(done) > 1:", 'self._audit("batch_" + action,')), bd)
    bdel = seg(svc, "def batch_delete(self, ids):", "def _candidate_source_rows(self, c):")
    check("B7d batch_delete：只删 status='pending' 的候选，不写 decisions 账本；已处理 / 不存在进 skipped；审计 batch_delete",
          "DELETE FROM candidates WHERE status='pending' AND id IN" in bdel and "decisions" not in bdel
          and "只有待复核的候选可以删除" in bdel and 'self._audit("batch_delete",' in bdel
          and "未改动知识" in bdel, bdel[:400])
    st = seg(svc, "def steward(self, ids, reason=\"\", actor=\"steward\"):", "def list_decisions(self")
    check("B7e steward：先校验网关可调用（CONSENT_REQUIRED）；不存在 / 非待复核 / 非公开来源留在 left 不发 AI",
          all(k in st for k in ('raise GatewayError("CONSENT_REQUIRED", "管家需要调用 AI，但当前不可调用："',
                                '"code": "not_found"', '"code": "not_pending"', '"code": "not_public"',
                                "if not self._candidate_is_public(c):")), st[:600])
    check("B7f steward：按 10 条分批调用 gateway.complete(kind='steward')，skip / 缺项 / 坏 JSON 都留在 left，决定由服务端以 actor='steward' 记账",
          all(k in st for k in ('self.gateway.complete(', 'kind="steward"', "self.STEWARD_CHUNK", 'mock_response=mock_json',
                                'if dec == "skip":', '"code": "no_decision"', '"code": "ai_skip"',
                                'base_note = ("管家代管：" + why)', "self.decide(c[\"id\"], dec, base_note[:300], actor)",
                                '"code": "no_decision"')), "")
    check("B7g 公开来源判断与原子同一把尺子：受保护 / 非标准库 / 安全级别非公开 / 带敏感标记都算非公开；无来源按敏感",
          "def _candidate_is_public(self, c):" in svc and "if not rows:\n            return False" in svc
          and 'not in ("public", "normal", "low")' in svc and '("protected", "sensitive", "export_blocked")' in svc
          and "def _candidate_source_rows(self, c):" in svc, "")
    check("B7h 审计标签：管家代管 / 批量删除 / 批量接受 / 批量忽略",
          '"steward": "管家（AI）代管处理候选"' in svc and '"batch_delete": "批量删除待复核候选"' in svc
          and '"batch_accept": "批量接受候选"' in svc and '"batch_dismiss": "批量忽略候选"' in svc, "")

    # B8 E2E 产物
    e2e_dir = os.path.join(ROOT, ".workbuddy", "_e2e_v020")
    script = os.path.join(e2e_dir, "mind_batch_e2e.mjs")
    res = os.path.join(ROOT, "【备份BK】", "旧验收截图", "验收截图_v0.23.3", "验收结果_v0.23.3_mind_batch.json")
    if os.path.isdir(e2e_dir) and os.path.isdir(os.path.dirname(res)):
        check("B8 E2E 脚本与验收结果文件存在（验收截图_v0.23.3/）",
              os.path.isfile(script) and os.path.isfile(res), (script, res))
    else:
        print("SKIP B8 私有验收产物（.workbuddy/_e2e_v020、【备份BK】/旧验收截图）不入库，跳过")

    print("\nPASS=%d FAIL=%d" % (len(PASS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
