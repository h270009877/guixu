/* ═══════════════════════════════════════════════════════════════════════
   归墟·界面原型 v4.0 增补模块
   = v3.1（标签 / 关键词图谱 v1.1）+ v3.2（知识文件总结页）
   + v3.3（DeepSeek 智能分析）+ v3.4（白名单 / 库级出站管控）
   全部为原型内存演示：零真实网络请求，不改条目文件。
   ═══════════════════════════════════════════════════════════════════════ */

Object.assign(state, { library: 'lib_ds', sel: new Set(), onlyWl: false });

const LIBRARIES = [
  { id: 'lib_ds', name: '电商视觉知识库', mode: 'standard' },
  { id: 'lib_ht', name: '客户合同库', mode: 'sensitive' }
];
const curLib = () => LIBRARIES.find(l => l.id === state.library) || LIBRARIES[0];
const isSensitive = () => curLib().mode === 'sensitive';

/* ── 白名单 ─────────────────────────────────────────────── */
const WL_META = {
  none:    { t: '未标记',         cls: 'none',    d: '未加入白名单：不会被外部引擎（智能分析 / 总结页外部引擎）选为输入。' },
  active:  { t: '白名单 · 生效',   cls: 'active',  d: '已生效：可作为智能分析与总结页外部引擎的输入。' },
  stale:   { t: '白名单 · 已失效', cls: 'stale',   d: '正文在标记后被修改，白名单自动失效；需按当前内容重新确认。' },
  pending: { t: '白名单 · 待复核', cls: 'pending', d: '标记未经软件写入或事件链不完整，不生效；请重新标记。' },
  blocked: { t: '敏感库 · 不生效', cls: 'blocked', d: '当前库为敏感库：库内一切内容禁止出网，白名单在此库不生效。' }
};
const SCOPE_LABEL = { ai_analysis: '智能分析', summary_external: '总结页外部引擎' };

function wlHash(it) { return 'sha256:' + demoHash((it.title || '') + '|' + (it.tags || []).join(',') + '|' + (it.body || '')).slice(0, 16); }
function wlState(it) {
  if (isSensitive()) return 'blocked';
  return (it.wl && it.wl.state) || 'none';
}
function wlBadge(it, short) {
  const st = wlState(it), m = WL_META[st];
  if (short) return `<span class="wl-badge ${m.cls}" title="${esc(m.t)}">${esc(m.t.replace('白名单 · ', ''))}</span>`;
  return `<span class="wl-badge ${m.cls}">${esc(m.t)}</span>`;
}
function wlScopeText(scopes) { return (scopes || []).map(s => SCOPE_LABEL[s] || s).join('、'); }
function wlInfoLine(it) {
  const st = wlState(it);
  if (st === 'none' || st === 'blocked') return WL_META[st].d;
  if (st === 'pending') return WL_META.pending.d + '来源：外部修改，镜像与事件链不一致（演示）。';
  const head = st === 'stale' ? (it.wl.stale_reason || '正文在标记后被修改') + '，白名单已失效。' : WL_META.active.d;
  return head + '用途：' + wlScopeText(it.wl.scopes) + ' · 标记号 ' + it.wl.mark_id + ' · ' + (it.wl.marked_at || '');
}

/* 写入 / 移出 / 重新确认：只改元数据，不升版本、不写快照（演示为内存） */
function wlApply(it, scopes, note, action) {
  it.wl = {
    state: 'active', mark_id: 'wm_' + randCode(8), scopes: scopes.slice(), note: note || '',
    marked_at: fmtNow(), bound_hash: wlHash(it), bound_version: (it.versions && it.versions.length) || 1
  };
  logItem(it, 'modify', '写入白名单标记 ' + it.wl.mark_id + '（仅元数据；不升版本、不写版本快照）', {
    method: 'ui_click', details: { whitelist_mark_id: it.wl.mark_id, whitelist_scopes: it.wl.scopes, bound_content_hash: it.wl.bound_hash, note: it.wl.note }
  });
  pushAppLog(action || 'whitelist_mark', (action === 'whitelist_reconfirm' ? '按当前内容重新确认白名单：' : '加入白名单：') + it.id + '「' + it.title + '」（用途 ' + wlScopeText(it.wl.scopes) + '，标记 ' + it.wl.mark_id + '）', {
    feature: 'whitelist', silent: true, details: { item_id: it.id, whitelist_mark_id: it.wl.mark_id, whitelist_scopes: it.wl.scopes, bound_content_hash: it.wl.bound_hash }
  });
}
function wlClear(it) {
  const mid = it.wl && it.wl.mark_id;
  it.wl = null;
  logItem(it, 'modify', '移出白名单' + (mid ? '（原标记 ' + mid + '）' : ''), { method: 'ui_click', details: { whitelist_mark_id: mid || null } });
  pushAppLog('whitelist_unmark', '移出白名单：' + it.id + '「' + it.title + '」' + (mid ? '（原标记 ' + mid + '）' : ''), { feature: 'whitelist', silent: true, details: { item_id: it.id, whitelist_mark_id: mid || null } });
}

/* ── 种子数据：敏感库示例、待复核白名单示例、白名单标记、示例总结 ── */
(function seedV4() {
  CATS.push({ name: '客户合同', color: '#8A8A84' });
  const ht = (o) => Object.assign({
    lib: 'lib_ht', type: 'pdf', category: '客户合同', starred: false, deletedAt: null,
    versions: [{ label: 'v1', time: '2026-12-05 10:12', note: '初次导入' }], wl: null
  }, o);
  ITEMS.push(
    ht({
      id: 'kb_20261205_0101', title: '2026 年度框架供货合同（盖章扫描件）', tags: ['合同', '框架'],
      createdAt: '2026-12-05 10:12', updatedAt: '2026-12-05 10:12', source: { kind: 'file', label: '年度框架合同_扫描.pdf' },
      summary: ['甲方：佛山某电器有限公司；乙方：本司。年度框架，按单结算。', '付款条件：月结 60 天；质保期 18 个月。'],
      body: '## 一、合同主体\n\n甲方（采购方）：佛山某电器有限公司；乙方（供货方）：本司。\n\n## 二、结算与付款\n\n按单结算，月结 60 天；质保期 18 个月，自到货验收之日起算。\n\n## 三、保密条款\n\n双方对价格、客户信息与订单数据负有保密义务，期限为合同终止后三年。'
    }),
    ht({
      id: 'kb_20261208_0102', title: 'Q3 报价单（含阶梯价与账期）', tags: ['报价', '价格'], type: 'md',
      createdAt: '2026-12-08 15:20', updatedAt: '2026-12-08 15:20', source: { kind: 'file', label: 'Q3报价单.xlsx' },
      summary: ['500 件以内为单价 A，500–2000 件为单价 B，2000 件以上另议。', '账期与合同一致：月结 60 天。'],
      body: '## 一、阶梯价\n\n- 500 件以内：单价 A\n- 500–2000 件：单价 B\n- 2000 件以上：另议\n\n## 二、账期\n\n与年度框架合同一致，月结 60 天。'
    }),
    ht({
      id: 'kb_20261212_0103', title: '客户往来邮件：交期与验货安排', tags: ['邮件', '交期'], type: 'note',
      createdAt: '2026-12-12 09:05', updatedAt: '2026-12-12 09:05', versions: [{ label: 'v1', time: '2026-12-12 09:05', note: '存档' }],
      source: { kind: 'imap', label: '邮箱抓取' },
      summary: ['客户要求在 12 月 28 日前完成验货，验货地点为佛山仓库。', '客户提出改包装：外箱加印防潮标识。'],
      body: '## 需求\n\n客户要求在 12 月 28 日前完成验货，验货地点为佛山仓库。\n\n## 变更\n\n外箱加印防潮标识，其余按原样。'
    })
  );

  /* 新增：通用库一条“待复核”白名单示例（演示外部修改） */
  ITEMS.push({
    id: 'kb_20261215_0012', type: 'note', title: '外部修改的白名单标记（演示）', category: '设计规范',
    tags: ['精修', '验收'], starred: false, createdAt: '2026-12-15 11:30', updatedAt: '2026-12-23 19:20', deletedAt: null,
    lib: 'lib_ds', source: { kind: 'note', label: '手记' },
    versions: [{ label: 'v1', time: '2026-12-15 11:30', note: '新建' }],
    summary: ['本条用于演示：白名单块被外部手改后，与操作日志事件链不一致，判定为「待复核」且不生效。'],
    body: '## 演示说明\n\n这条记录的 `whitelist` 块被外部编辑器手改过：`清单.json` 镜像与 `操作日志.jsonl` 的事件链对不上，判定为「待复核」，不会被外部引擎当作输入。\n\n点「重新标记」后，软件会写入新的标记号并记事件，状态恢复「生效」。',
    wl: { state: 'pending', mark_id: 'wm_EXT00001', scopes: ['ai_analysis'], marked_at: '2026-12-23 19:20', note: '外部手改（演示）', bound_hash: 'sha256:pending', external_change: true }
  });

  /* 白名单种子（通用库） */
  const mark = (id, st, mid, at, extra) => {
    const it = ITEMS.find(i => i.id === id); if (!it) return;
    it.wl = Object.assign({ state: st, mark_id: mid, scopes: ['ai_analysis', 'summary_external'], marked_at: at, note: '', bound_hash: wlHash(it) }, extra || {});
  };
  mark('kb_20261221_0007', 'active', 'wm_7K3M2Q9X', '2026-12-23 19:10', { note: '精修验收主标准' });
  mark('kb_20261118_0002', 'active', 'wm_B4R8T1ZV', '2026-12-23 19:12');
  mark('kb_20261210_0004', 'active', 'wm_H6N2C5WD', '2026-12-23 19:13', { scopes: ['ai_analysis'] });
  mark('kb_20261208_0003', 'stale', 'wm_P9X4J7LF', '2026-12-20 11:05', { stale_reason: '正文在标记后被修改（v2 → v3）' });

  /* 示例总结 ①：精修验收 SOP（已确认，真实示例全文口径） */
  const sop = ITEMS.find(i => i.id === 'kb_20261221_0007');
  if (sop) sop.sum = {
    status: 'confirmed', rev: 2, ver: 1, version: 3, template: 'sop@1.0.0', engine: 'local-4b-q4', genAt: '2026-12-23 18:20', reviewedAt: '2026-12-23 18:41', coverage: '5/5',
    one_liner: '把“修得好不好”变成能逐条打勾的验收——先材质、后光影、最后修瑕疵，一票否决项命中即退回。',
    overview: '这是白底图、场景图精修交付前的自检与验收标准，适用于冰箱、洗衣机、清洁电器与小家电类目。全文按“三步验收法（查结构 → 查光路 → 查材质）→ 材质一票否决清单 → 白底图三查 → 交付前 30 秒自检”展开，目标是把主观的“修得好不好”变成可逐条打勾的判断，并给出交付命名与验收结论的统一写法。',
    views: [
      { text: '验收顺序是“先材质、后光影、最后修瑕疵”，顺序反了会越修越脏。', refs: ['c02'] },
      { text: '全图只允许一个主光方向，高光、反射与投影必须同向，投影落地处最实、边缘渐虚。', refs: ['c02'] },
      { text: '判断标准要落到可勾选的清单上，而不是凭感觉。', refs: ['c01'] }
    ],
    concepts: [
      { term: '三步验收法', def: '依次查结构（比例、门缝、Logo、按键、配件与原图一致）、查光路（单一主光方向）、查材质（按四类材质对照清单）。', refs: ['c02'] },
      { term: '一票否决清单', def: '按镜面、拉丝金属、玻璃、塑料四类列出的“直接退回”情形，命中任一条即退回。', refs: ['c03'] },
      { term: '白底图三查', def: '色温一致、边缘干净、底灰不脏三项白底图检查。', refs: ['c04'] }
    ],
    conclusions: [
      { text: '出现任一“直接退回”情形（如镜面高光糊成白斑、拉丝纹理被磨平或出现摩尔纹、玻璃通透感丢失、塑料磨成镜面），都不进入下一环节。', refs: ['c03'] },
      { text: '白底背景 RGB 三通道均不低于 250，暗角与脏点必须清干净；产品与背景不得一冷一暖。', refs: ['c04'] },
      { text: '交付结论只有三种写法：通过 / 改后复核 / 退回重做；交付文件按 {项目}_{渠道}_{视角}_{版本} 命名。', refs: ['c05'] }
    ],
    actions: [
      { text: '核对比例、门缝、Logo、按键与配件是否与原图一致，避免“修到变形”。', refs: ['c02'], done: false },
      { text: '按镜面、拉丝金属、玻璃、塑料四类逐一对照材质清单，命中任一项直接退回。', refs: ['c03'], done: true },
      { text: '白底图放大到 200% 检查灰边、锯齿与色晕；确认背景 RGB 三通道均不低于 250。', refs: ['c04'], done: false },
      { text: '交付前把图缩小到 25% 看一眼：第一眼是否“干净、真、想买”；遮住标题能否 3 秒说出产品与卖点。', refs: ['c05'], done: false },
      { text: '按 {项目}_{渠道}_{视角}_{版本} 命名交付文件，并写明验收结论（通过 / 改后复核 / 退回重做）。', refs: ['c05'], done: false }
    ],
    scenarios: [
      { title: '外包精修验收', how: '外包或修图师交回成图后，按“可执行要点”逐条打勾，命中一票否决项直接退回重做。' },
      { title: '新人培训', how: '带新同事先过“三步验收法”与材质清单，再用一张真实退图做对照练习。' },
      { title: '交付前自检', how: '修图师提交前按“白底图三查 + 30 秒自检”自查，减少返工。' }
    ],
    related: [
      { id: 'kb_20261118_0002', rel: '前置依据', why: '本篇的材质判定标准来自这篇规范，验收前先读它。' },
      { id: 'kb_20261219_0006', rel: '互补', why: '出图阶段的主体、光影与镜头控制，决定精修验收时的光路是否好修。' },
      { id: 'kb_20261216_0008', rel: '互补', why: '出图参数与参考图权重会影响材质与光影的一致性，可与本篇对照使用。' }
    ],
    refs: [
      { id: 'c01', heading: '一、适用范围 · kb_20261221_0007#c01', excerpt: '本篇是白底图、场景图精修交付前的自检与验收标准，适用于冰箱、洗衣机、清洁电器与小家电类目。' },
      { id: 'c02', heading: '二、三步验收法 · kb_20261221_0007#c02', excerpt: '1. 查结构…… 2. 查光路：全图只允许一个主光方向…… 3. 查材质：按镜面、拉丝金属、玻璃、塑料四类逐一对照。' },
      { id: 'c03', heading: '材质一票否决清单 · kb_20261221_0007#c03', excerpt: '镜面：高光糊成“白斑”直接退回；拉丝金属：纹理被磨平或出现摩尔纹直接退回……' },
      { id: 'c04', heading: '三、白底图三查 · kb_20261221_0007#c04', excerpt: '色温一致；边缘干净（放大到 200%）；底灰不脏（背景 RGB 三通道均不低于 250）。' },
      { id: 'c05', heading: '四、交付前 30 秒自检 · kb_20261221_0007#c05', excerpt: '缩小到 25% 看一眼；遮住标题能否 3 秒说出产品与卖点；按命名规则交付。' }
    ]
  };

  /* 示例总结 ②：光学规范（草稿） */
  const opt = ITEMS.find(i => i.id === 'kb_20261118_0002');
  if (opt) opt.sum = {
    status: 'draft', rev: 1, ver: 1, version: 1, template: 'spec@1.0.0', engine: 'local-4b-q4', genAt: '2026-12-23 18:22', reviewedAt: null, coverage: '3/3',
    one_liner: '先判材质，再查能量逻辑，最后看瑕疵：镜面、拉丝金属、玻璃、塑料各有“能不能过”的物理依据。',
    overview: '这是一份精修材质的评判规范：按“先判材质 → 再查能量逻辑（高光总量守恒、主光唯一、反射投影同源）→ 最后看瑕疵”的顺序给出判定方法与三类高频问题的修法。',
    views: [
      { text: '评判顺序固定：先判材质 → 再查能量（高光守恒、主光唯一、反射投影同源）→ 最后看瑕疵。', refs: ['c01'] },
      { text: '材质判错，后面修得再细也是错位。', refs: ['c01'] }
    ],
    concepts: [
      { term: '能量逻辑', def: '高光总量守恒、主光唯一、反射与投影同源。', refs: ['c02'] },
      { term: '材质判定表', def: '镜面 / 拉丝金属 / 玻璃 / 塑料四类的通过标准与典型错误。', refs: ['c03'] }
    ],
    conclusions: [
      { text: '镜面高光成斑的修法顺序：先补环境反射带 → 再收高光边缘 → 最后动亮度。', refs: ['c02'] },
      { text: '白底图三查的量化阈值以《精修验收 SOP》为准，本篇只给判定原则。', refs: ['c03'] }
    ],
    actions: [
      { text: '拿到图先判材质（镜面 / 拉丝金属 / 玻璃 / 塑料），再动手修。', refs: ['c01'], done: false },
      { text: '镜面高光成斑时按“补环境反射带 → 收高光边缘 → 动亮度”的顺序修。', refs: ['c02'], done: false },
      { text: '对照材质判定表逐项检查，命中典型错误即回退。', refs: ['c03'], done: false }
    ],
    scenarios: [
      { title: '返修定位', how: '成图被退回时，先核对是材质判错还是能量逻辑错，避免在错误方向上反复修。' },
      { title: '新人教学', how: '用同一张图按判定表逐格讲解“为什么这张不行”。' }
    ],
    related: [
      { id: 'kb_20261221_0007', rel: '下游执行', why: '本篇给原则，SOP 给可勾选的量化标准与交付流程。' },
      { id: 'kb_20261219_0006', rel: '互补', why: '光影与镜头控制在出图阶段决定，材质判断在精修阶段发生。' }
    ],
    refs: [
      { id: 'c01', heading: '评判顺序 · kb_20261118_0002#c01', excerpt: '先判材质 → 再查能量逻辑 → 最后看瑕疵。' },
      { id: 'c02', heading: '能量逻辑 · kb_20261118_0002#c02', excerpt: '高光总量守恒、主光唯一、反射投影同源；镜面高光成斑先补环境反射带。' },
      { id: 'c03', heading: '材质判定表 · kb_20261118_0002#c03', excerpt: '镜面 / 拉丝金属 / 玻璃 / 塑料四类的通过标准与典型错误。' }
    ]
  };

  /* 示例总结 ③：客户画像（已过期 — 正文在总结后被改过） */
  const kh = ITEMS.find(i => i.id === 'kb_20261208_0003');
  if (kh) {
    const s = ruleSummary(kh);
    s.status = 'stale'; s.stale_from = '正文已更新（总结基于 v2，当前 v3）';
    kh.sum = s;
  }
})();
