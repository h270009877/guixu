/* ═══════════════ 智能分析（DeepSeek，v3.3） ═══════════════ */
const AI = {
  on: false, agreed: false, connected: false, testing: false,
  config: {
    base_url: 'https://api.deepseek.com', key_hint: 'sk-••••4f2a', hasKey: true,
    model_fast: 'deepseek-chat', model_deep: 'deepseek-reasoner', default_mode: 'fast',
    confirm_policy: 'first', limit_fast: 100, limit_deep: 20
  },
  lastTest: null, testSteps: [], stage: 'idle', query: '', mode: 'fast', result: null, thread: [],
  prev: null, returnTo: false, timers: [], trusted: {}, gate: null, uses: 0,
  ledger: [
    { id: 'eg_20261223_1852_X1', at: '2026-12-23 18:52:10', purpose: 'ai_analysis', host: 'api.deepseek.com', model: 'deepseek-chat', lib: '电商视觉知识库', files: 3, tokens: '3,812 / 1,540', wl: 'wm_7K3M2Q9X、wm_B4R8T1ZV、wm_H6N2C5WD', result: 'sent' },
    { id: 'eg_20261223_0921_K7', at: '2026-12-23 09:21:44', purpose: 'ai_config_test', host: 'api.deepseek.com', model: '—', lib: '—', files: 0, tokens: '—', wl: '—', result: 'sent（软件级，不含库内容）' }
  ],
  blocked: [
    { at: '2026-12-23 19:05:02', purpose: 'ai_analysis', code: 'library_sensitive', lib: '客户合同库', detail: '敏感库禁止一切出网（未发送）' },
    { at: '2026-12-23 18:14:31', purpose: 'ai_analysis', code: 'whitelist_not_active', lib: '电商视觉知识库', detail: '候选 5 篇中 1 篇为 stale（已失效），整单拒绝并排除' }
  ]
};

const AI_REFS = {
  'A-01': { item: 'kb_20261221_0007', label: '二、三步验收法 · 段 2', excerpt: '查结构：先核对比例、门缝、Logo、按键与配件是否与原图一致，禁止“修到变形”。' },
  'A-02': { item: 'kb_20261221_0007', label: '材质一票否决清单 · 镜面行', excerpt: '镜面：反射里有环境逻辑、高光成带为通过；高光糊成“白斑”直接退回。' },
  'A-03': { item: 'kb_20261221_0007', label: '三、白底图三查 · 第 3 条', excerpt: '底灰不脏：背景 RGB 三通道均不低于 250，暗角与脏点要清干净。' },
  'A-04': { item: 'kb_20261221_0007', label: '四、交付前 30 秒自检 · 第 3 条', excerpt: '缩小到 25% 看一眼是否“干净、真、想买”；遮住标题 3 秒说出产品与卖点。' },
  'B-01': { item: 'kb_20261118_0002', label: '评判顺序 · 第 2 条', excerpt: '先判材质 → 再查能量逻辑（高光总量守恒、主光唯一、反射投影同源）→ 最后看瑕疵。' },
  'B-02': { item: 'kb_20261118_0002', label: '三类高频问题 · 镜面高光成斑', excerpt: '镜面高光成斑的修法顺序：先补环境反射带 → 再收高光边缘 → 最后动亮度。' },
  'B-03': { item: 'kb_20261118_0002', label: '材质判定表 · 镜面行', excerpt: '镜面：高光成带、反射有环境逻辑；高光成斑或反射缺失判不合格。' },
  'C-01': { item: 'kb_20261210_0004', label: '一、上架前四件套', excerpt: '上架前四件套：合规标签、认证文件、能效标识、说明书语言。' },
  'C-02': { item: 'kb_20261210_0004', label: '二、详情页禁用项', excerpt: '详情页禁用：绝对化用语、未授权对比、功效暗示。' },
  'C-03': { item: 'kb_20261210_0004', label: '三、容易被下架的三件事', excerpt: '插头电压不符、图与详情页参数不一致、认证过期或型号对不上。' }
};

const DEMO_MAIN = {
  q: '结合现有资料判断：我们新拍的镜面材质小家电白底图，本月交付 Temu 渠道，一次同时通过内部精修验收和平台上架审核的可能性有多高？',
  approxQ: false, score: 57, fileCount: 3, citeCount: 20, gapCount: 3,
  verdict: {
    band: '中等', range: '49%–65%', conf: '中', meter: 3,
    text: '按库内 3 篇资料判断，这批镜面小家电白底图“一次同时通过内部精修验收与 Temu 上架审核”的可能性为中等：修图质量这一关资料充分、风险可控；真正的变量在资质文件与图文一致性；库内缺少 Temu 对白底图规格与审核口径的直接资料。',
    refs: ['A-01', 'A-02', 'C-01', 'C-03'],
    premise: '镜面材质小家电 · 白底图 · 本月交付 Temu · 仅依据库内 3 篇资料',
    why: '2 篇规范支持（+16，含可直接执行的阈值 +6）；3 处证据缺口（−15）；无反对证据、无直接矛盾 → 证据分 57 → 中等。',
    basis: 'A/B/C 3 篇 · 20 处引用（去重 10）· 3 个缺口 · 7 个数字已核对 · 0 条直接矛盾 · 1 处口径差异'
  },
  conclusions: [
    { text: '内部精修验收这一关资料充分：A 把顺序钉死为“先材质、后光影、最后修瑕疵”，镜面有明确退回红线（高光糊成“白斑”），B 给了对应修法。', refs: ['A-01', 'A-02', 'B-02', 'B-03'], stance: '支持', claim: '事实' },
    { text: '平台审核这一关，库内资料只覆盖“资质与信息一致性”（认证文件、能效标识、图与详情页参数一致、禁用词），不覆盖白底图图片本身是否过审。', refs: ['C-01', 'C-02', 'C-03'], stance: '中性', claim: '推断' },
    { text: '两套要求不冲突且互补：A/B 管“画面怎么算合格”，C 管“上架带什么、不能说什么”，共同指向“交付前逐项核对”，而不是反复修图。', refs: ['A-04', 'C-01', 'C-02'], stance: '补充', claim: '推断' }
  ],
  files: [
    { key: 'A', title: '《精修验收 SOP：白底图与材质光学》', meta: '支持 · 自采 · 2026-12-22', view: '验收顺序“先材质、后光影、最后修瑕疵”；镜面高光成带不成斑、糊成白斑直接退回；白底三查：色温一致、边缘干净（200% 无灰边）、底灰 RGB 均 ≥ 250；交付前 30 秒自检。→ 给出了“内部验收能否一次通过”的判定标准与自检路径。', note: '未提 Temu 平台要求', refs: ['A-01', 'A-02', 'A-03', 'A-04'] },
    { key: 'B', title: '《精修材质光学评判规范 v1.0》', meta: '支持 · 自采 · 2026-12-05', view: '评判顺序：先判材质 → 再查能量逻辑（高光总量守恒、主光唯一、反射投影同源）→ 最后看瑕疵；镜面高光成斑的修法顺序：补环境反射带 → 收高光边缘 → 动亮度。', note: '白底三查阈值以 A 为准', refs: ['B-01', 'B-02', 'B-03'] },
    { key: 'C', title: '《Temu 家电类目合规要点（2026 Q4）》', meta: '中性（条件）· 自采 · 2026-12-10', view: '上架前四件套（合规标签、认证文件、能效标识、说明书语言）；详情页禁用项；易下架三件事（插头电压、图与详情页参数不一致、认证过期/型号对不上）。', note: '未涉及白底图图片规格', refs: ['C-01', 'C-02', 'C-03'] }
  ],
  matrix: {
    cols: ['A SOP', 'B 规范', 'C 合规'],
    rows: [
      { d: '修图交付质量', v: ['sup', 'sup', 'na'], s: '口径一致，判定可执行' },
      { d: '平台合规与资质', v: ['na', 'na', 'part'], s: '只覆盖“四件套”与禁用项' },
      { d: '图文信息一致性', v: ['part', 'na', 'sup'], s: '方向一致，非同一事项' }
    ]
  },
  cmp: [
    { lb: '共识', text: 'A 与 B 对镜面口径一致：高光成带不成斑，主光唯一、反射投影同源。', refs: ['A-02', 'B-01', 'B-03'] },
    { lb: '共识', text: 'A 的“查结构（比例、Logo、按键与配件与原图一致）”与 C 的“产品图参数与详情页不一致会被下架”方向一致，都指向与原始信息保持一致。', refs: ['A-01', 'C-03'] },
    { lb: '差异', text: '未见直接矛盾。1 处口径差异：A 给出白底量化底线（底灰 RGB ≥ 250、中性略偏暖）；C 未对底色提要求，只要求图与详情页一致。执行以 A 为内部标准、C 为平台底线（推断）。', refs: ['A-03', 'C-03'] },
    { lb: '互补', text: 'A 给标准（镜面：高光成带、反射有环境逻辑）；B 给修法顺序（补环境反射带 → 收高光边缘 → 动亮度）。标准 + 修法合起来才完整。', refs: ['A-02', 'B-02'] }
  ],
  gaps: [
    'Temu 该类目白底图的图片规格与近期审核尺度（库内没有直接资料）',
    '认证文件、能效标识、说明书语言的实际准备状态与有效期（C 只列了“要什么”）',
    '镜面材质小家电白底图的历史验收/驳回样本（库内无实例）'
  ],
  gapNote: '任一项为“否”都会拉低“一次通过”的概率；补齐第 1、2 项后建议重新分析。',
  actions: [
    { text: '交付前逐条过 A 的“三步验收法 + 白底图三查 + 30 秒自检”，重点看镜面。', refs: ['A-01', 'A-02', 'A-03', 'A-04'], on: false },
    { text: '镜面高光按 B 的顺序修：先补环境反射带 → 收高光边缘 → 最后动亮度。', refs: ['B-02'], on: false },
    { text: '上架前按 C 的“四件套”核对，确认认证文件型号/有效期、能效标识。', refs: ['C-01', 'C-03'], on: false },
    { text: '详情页文案过一遍 C 的禁用项（绝对化用语、未授权对比、功效暗示）。', refs: ['C-02'], on: false },
    { text: '把 Temu 白底图规格、认证文件状态补成两条资料后重新分析。', refs: [], on: false }
  ],
  refIds: ['A-01', 'A-02', 'A-03', 'A-04', 'B-01', 'B-02', 'B-03', 'C-01', 'C-02', 'C-03'],
  followups: ['如果认证文件还没齐，结论会怎么变？', 'Temu 对白底图尺寸有要求吗？', '把 A 的自检做成可勾选清单'],
  meta: { model: 'deepseek-chat', mode: '快速', inTok: '3,812', outTok: '1,540', ms: '6.4', check: '20/20', nums: '7/7', ledger: 'eg_20261223_1852_X1' }
};

const DEMO_SEED = {
  q: 'Seedream 和 Midjourney 做家电白底图哪个更适合批量出图？',
  approxQ: false, score: 46, fileCount: 2, citeCount: 6, gapCount: 2,
  verdict: {
    band: '中等', range: '40%–56%', conf: '中', meter: 2,
    text: '按库内 2 篇资料：Seedream 在“批量 + 可控参数 + 提示词三段式”上资料更充分，更适合批量白底图；Midjourney 的对照笔记只给了风格与质感侧的评价，缺少批量一致性的直接证据，因此结论为“偏向 Seedream，证据中等”。',
    refs: ['A-01', 'B-01'],
    premise: '家电白底图 · 批量出图 · 仅依据库内 2 篇资料',
    why: '1 篇直接支持（+8）；2 处证据缺口（−10）；无反对证据 → 证据分 46 → 中等。',
    basis: '2 篇 · 6 处引用（去重 4）· 2 个缺口 · 证据分 46'
  },
  conclusions: [
    { text: 'Seedream 的三段式提示词把“主体、光影、镜头”拆开写，批量出图时更容易复用同一套参数保持一致性。', refs: ['A-01', 'A-02'], stance: '支持', claim: '事实' },
    { text: 'Midjourney 对照笔记更偏风格评价，未给出批量一致性的可验证做法。', refs: ['B-01', 'B-02'], stance: '中性', claim: '推断' }
  ],
  files: [
    { key: 'A', title: '《Seedream 提示词三段式：主体、光影与镜头》', meta: '支持 · 自采 · 2026-12-19', view: '把提示词拆成主体、光影、镜头三段；同一主体换场景时只改光影段，批量一致性好复用。', note: '未涉及成本与配额', refs: ['A-01', 'A-02'] },
    { key: 'B', title: '《Midjourney 与 Seedream 对照笔记》', meta: '中性 · 自采 · 2026-12-22', view: '对照了风格倾向与质感表现；批量一致性只有定性描述（“偶有漂移”）。', note: '缺少量化对比', refs: ['B-01', 'B-02'] }
  ],
  gaps: ['批量出图的一致率与返工率数据（库内无实例）', '两个平台的成本与配额对比'],
  gapNote: '补齐一致率样本后再判断会更稳。',
  actions: [
    { text: '批量白底图先用 Seedream 跑 10 张，固定光影段模板，记录返工率。', refs: ['A-01'], on: false },
    { text: '同一主体在 Midjourney 以相同参数再跑 10 张，做一致性对照。', refs: ['B-01'], on: false },
    { text: '把返工率与成本记成一条对比资料，回填本库。', refs: [], on: false }
  ],
  refIds: ['A-01', 'A-02', 'B-01', 'B-02'],
  followups: ['如果要求 50 张同款不同色，哪个更稳？', 'Seedream 的参考图权重怎么设？'],
  meta: { model: 'deepseek-chat', mode: '快速', inTok: '2,146', outTok: '862', ms: '4.1', check: '6/6', nums: '3/3', ledger: 'eg_20261223_2012_S2' }
};
/* 短示例 B 复用 A 的引用键会指向 0007；此处改为独立键前缀，避免误指 */
DEMO_SEED.refIds = ['S-01', 'S-02', 'S-03', 'S-04'];
DEMO_SEED.verdict.refs = ['S-01', 'S-02'];
DEMO_SEED.conclusions[0].refs = ['S-01', 'S-02'];
DEMO_SEED.conclusions[1].refs = ['S-03', 'S-04'];
DEMO_SEED.files[0].refs = ['S-01', 'S-02'];
DEMO_SEED.files[1].refs = ['S-03', 'S-04'];
DEMO_SEED.actions[0].refs = ['S-01'];
DEMO_SEED.actions[1].refs = ['S-03'];
AI_REFS['S-01'] = { item: 'kb_20261219_0006', label: '三段式提示词 · 第 1 段', excerpt: '提示词分三段写：主体（产品与材质）、光影（主光方向与高光形态）、镜头（视角与焦段）。' };
AI_REFS['S-02'] = { item: 'kb_20261219_0006', label: '批量复用 · 第 2 段', excerpt: '同一主体换场景时只改光影段，主体段与镜头段保持不动。' };
AI_REFS['S-03'] = { item: 'kb_20261222_0011', label: '对照笔记 · 风格', excerpt: 'Midjourney 风格倾向更强；Seedream 参数更可控。' };
AI_REFS['S-04'] = { item: 'kb_20261222_0011', label: '对照笔记 · 一致性', excerpt: '批量一致性：Midjourney 偶有漂移（定性描述，无数值）。' };

const DEMO_LETTER = {
  q: '给顺德小家电工厂发开发信，第一句怎么写更有效？',
  approxQ: false, score: 44, fileCount: 2, citeCount: 5, gapCount: 2,
  verdict: {
    band: '中等', range: '38%–54%', conf: '中', meter: 2,
    text: '库内 2 篇资料只能给出“写法方向”（身份 + 具体产品 + 一个可验证的钩子），没有开发信的回复率数据，所以“更有效”的程度无法量化，只能判断方向较有依据。',
    refs: ['L-01', 'L-03'],
    premise: 'B 端小家电工厂 · 首封开发信 · 仅依据库内 2 篇资料',
    why: '1 篇直接支持（+8）；2 处证据缺口（−10）→ 证据分 44 → 中等。',
    basis: '2 篇 · 5 处引用（去重 4）· 2 个缺口 · 证据分 44'
  },
  conclusions: [
    { text: '第一句别寒暄：直接说清“你是谁 + 能给对方什么 + 一个具体的钩子”。', refs: ['L-01', 'L-02'], stance: '支持', claim: '事实' },
    { text: '客户画像里的关注点（交期、认证、账期）可以作为钩子的落点。', refs: ['L-03', 'L-04'], stance: '支持', claim: '推断' }
  ],
  files: [
    { key: 'A', title: '《顺德小家电 B 端客户画像与开发信模板》', meta: '支持 · 自采 · 2026-12-08', view: '客户最关心交期、认证与账期；模板首句用“我们给 X 类工厂做过 X”，并附一个可验证的数字。', note: '未给出不同行业的回信率', refs: ['L-01', 'L-02', 'L-03'] },
    { key: 'B', title: '《客户改稿的 3 句缓冲话术》', meta: '中性 · 自记 · 2026-12-23', view: '沟通中先确认对方的顾虑再提方案；与开发信首句“先给钩子”不冲突。', note: '属于沟通阶段，不是开发信阶段', refs: ['L-04'] }
  ],
  gaps: ['开发信回复率/打开率的实测数据', '不同品类（清洁电器 / 厨电）钩子的差异'],
  gapNote: '建议先做 20 封 A/B 测试并记入本库，再回来重新分析。',
  actions: [
    { text: '首句改成“身份 + 具体品类 + 一个可验证数字”，删掉寒暄句。', refs: ['L-01'], on: false },
    { text: '按客户画像把钩子落在交期或认证上。', refs: ['L-03'], on: false },
    { text: '做 20 封 A/B 并记录回复率，回填一条资料。', refs: [], on: false }
  ],
  refIds: ['L-01', 'L-02', 'L-03', 'L-04'],
  followups: ['首句举例给我 3 个版本', '如果对方是大厂采购，钩子要换吗？'],
  meta: { model: 'deepseek-chat', mode: '快速', inTok: '1,684', outTok: '640', ms: '3.2', check: '5/5', nums: '2/2', ledger: 'eg_20261223_2016_L4' }
};
AI_REFS['L-01'] = { item: 'kb_20261208_0003', label: '开发信模板 · 首句', excerpt: '首句不寒暄：我们给 {品类} 工厂做过 {可验证的事}，附上 {一个数字}。' };
AI_REFS['L-02'] = { item: 'kb_20261208_0003', label: '开发信模板 · 结构', excerpt: '首句钩子 → 一句能力 → 一个证据 → 一个低门槛请求。' };
AI_REFS['L-03'] = { item: 'kb_20261208_0003', label: '客户画像 · 关注点', excerpt: '顺德小家电工厂最关心：交期稳定、认证齐全、账期灵活。' };
AI_REFS['L-04'] = { item: 'kb_20261223_0010', label: '缓冲话术 · 第 1 句', excerpt: '先确认对方顾虑，再给方案；不急着解释。' };

/* ── 进入 / 退出分析模式 ── */
function enterAiMode() {
  if (state.view !== 'ai') {
    const v = ['spec', 'log', 'graph'].includes(state.view) ? 'all' : state.view;
    AI.prev = { view: v, search: state.search, category: state.category, tag: state.tag };
  }
  state.view = 'ai';
  const ws = $('#workspace'); ws.classList.remove('single', 'log-mode', 'graph-mode'); ws.classList.add('ai-mode');
  $('#gsearchBox').classList.add('ai-on');
  $('#btnAiBack').hidden = false;
  $('#gsearchKbd').hidden = true;
  const tx = $('#btnAi .ai-btn-tx'); if (tx) tx.textContent = '追问';
  const gi = $('#gsearch'); if (gi) gi.placeholder = '继续追问…（回车发送；Esc 返回搜索）';
  renderSidebar(); updateChip(); renderLibBanner();
}
function exitAi(keepResult) {
  if (state.view !== 'ai') return;
  aiClearTimers();
  const p = AI.prev || { view: 'all', search: '', category: null, tag: null };
  state.view = p.view || 'all'; state.category = p.category || null; state.tag = p.tag || null;
  state.search = p.search || '';
  const gs = $('#gsearch'); if (gs) { gs.value = state.search; gs.placeholder = '搜索标题、正文或标签…  试试  #精修  或  提示词'; }
  const gc = $('#gclear'); if (gc) gc.hidden = !state.search;
  $('#workspace').classList.remove('ai-mode');
  const aw = $('#aiWrap'); if (aw) aw.hidden = true;
  $('#gsearchBox').classList.remove('ai-on');
  $('#btnAiBack').hidden = true; $('#gsearchKbd').hidden = false;
  const tx = $('#btnAi .ai-btn-tx'); if (tx) tx.textContent = '智能分析';
  if (!keepResult) { AI.stage = 'idle'; AI.result = null; AI.thread = []; }
  AI.prev = null;
  renderAll();
}
function aiClearTimers() { (AI.timers || []).forEach(t => clearTimeout(t)); AI.timers = []; }
function aiTimer(fn, ms) { AI.timers.push(setTimeout(fn, ms)); }

function onAiClick() {
  const q = ($('#gsearch').value || '').trim();
  if (isSensitive()) { AI.stage = 'sensitive'; enterAiMode(); renderAll(); return; }
  if (state.view === 'ai') {
    if (AI.stage === 'done') {
      if (!q) { toast('在搜索框输入追问内容，或点下面的建议问题'); return; }
      aiFollowup(q); return;
    }
    if (['calling', 'verifying', 'retrieving', 'packing'].includes(AI.stage)) { toast('分析进行中，请稍候…'); return; }
    if (!q) { toast('请先在搜索框输入要分析的问题'); return; }
    aiBegin(q); return;
  }
  if (!q) { toast('请先在搜索框输入要分析的问题'); $('#gsearch').focus(); return; }
  AI.query = q; enterAiMode(); aiBegin(q);
}
function aiSidebarOpen() {
  if (isSensitive()) { AI.stage = 'sensitive'; enterAiMode(); renderAll(); return; }
  const q = ($('#gsearch').value || '').trim();
  if (q) { onAiClick(); return; }
  enterAiMode(); AI.stage = 'idle'; renderAll();
}

function aiGate() {
  const all = activeItems();
  const act = all.filter(it => wlState(it) === 'active');
  const q = AI.query || '';
  const words = q.replace(/[，。？：、,.:?!！\s]+/g, ' ').split(' ').filter(w => w.length >= 2);
  const scored = act.map(it => {
    const hay = (it.title + ' ' + it.tags.join(' ') + ' ' + it.body).toLowerCase();
    let sc = 0; words.forEach(w => { if (hay.includes(w.toLowerCase())) sc++; });
    if (it.tags.some(t => q.includes(t))) sc += 2;
    return { it, sc };
  }).sort((a, b) => b.sc - a.sc || String(b.it.updatedAt).localeCompare(String(a.it.updatedAt)));
  const ok = scored.slice(0, 8).map(x => x.it);
  let chunks = 0; ok.forEach(it => { chunks += buildChunks(it).length; });
  const tokens = Math.min(9000, Math.round(ok.reduce((n, it) => n + estTokens(it.body || ''), 0) + ok.length * 120));
  return { ok, chunks: Math.min(24, chunks), tokens, mask: 3 + ok.length, excluded: all.length - ok.length };
}

function aiBegin(q) {
  aiClearTimers();
  AI.query = q; AI.result = null; AI.thread = []; AI.mode = AI.config.default_mode || 'fast';
  if (!AI.on || !AI.connected) { AI.stage = 'offline'; renderAll(); return; }
  const gs = $('#gsearch'); if (gs) gs.value = q;
  if (q.length < 2 || /不存在/.test(q)) { AI.stage = 'insufficient'; renderAll(); return; }
  const g = aiGate(); AI.gate = g;
  if (!g.ok.length) { AI.stage = 'nowl'; renderAll(); return; }
  AI.stage = 'retrieving'; renderAll();
  aiTimer(() => {
    AI.stage = 'packing'; renderAll();
    aiTimer(() => {
      const needConfirm = !AI.trusted[state.library] || (q.length > 60 && AI.config.confirm_policy !== 'never');
      if (needConfirm) { AI.stage = 'confirm'; renderAll(); }
      else aiConfirmGo();
    }, 420);
  }, 520);
}
function aiConfirmGo() {
  aiClearTimers();
  AI.stage = 'calling'; renderAll();
  aiTimer(() => {
    if (isSensitive()) { aiAbortForSensitive(); return; }
    AI.stage = 'verifying'; renderAll();
    aiTimer(() => {
      if (isSensitive()) { aiAbortForSensitive(); return; }
      const d = Object.assign({}, aiPickDemo(AI.query));
      const host = (AI.config.base_url || 'https://api.deepseek.com').replace(/^https?:\/\//, '').split('/')[0];
      const egId = 'eg_' + nowCompact().date + '_' + nowCompact().time.replace(/:/g, '') + '_' + randCode(2);
      d.meta = Object.assign({}, d.meta, { model: AI.mode === 'deep' ? AI.config.model_deep : AI.config.model_fast, mode: AI.mode === 'deep' ? '深度' : '快速', ledger: egId });
      d.fileCount = (AI.gate && AI.gate.ok.length) || d.fileCount;
      AI.result = d; AI.stage = 'done';
      const g = AI.gate || { ok: [], tokens: 0 };
      AI.ledger.unshift({ id: egId, at: fmtNow(), purpose: 'ai_analysis', host, model: d.meta.model, lib: curLib().name, files: d.fileCount, tokens: d.meta.inTok + ' / ' + d.meta.outTok, wl: g.ok.map(i => (i.wl && i.wl.mark_id) || '').filter(Boolean).join('、'), result: 'sent' });
      AI.uses++;
      pushAppLog('ai_analysis_start', '智能分析开始：' + clamp(AI.query, 24) + ' · 依据 ' + d.fileCount + ' 篇白名单资料 · ' + d.meta.model + ' · 台账 ' + egId, { feature: 'ai', silent: true, details: { analysis_id: 'ar_' + egId, files: d.fileCount, tokens_in: d.meta.inTok, egress_record_id: egId } });
      pushAppLog('ai_analysis_done', '智能分析完成：可能性 ' + d.verdict.band + '（' + d.verdict.range + '）· 置信度 ' + d.verdict.conf + ' · 证据分 ' + d.score + ' · 校验 ' + d.meta.check, { feature: 'ai', silent: true, details: { analysis_id: 'ar_' + egId, band: d.verdict.band, confidence: d.verdict.conf, score: d.score } });
      renderAll();
    }, 560);
  }, 1300);
}
function aiAbortForSensitive() {
  aiClearTimers();
  AI.stage = 'sensitive'; AI.result = null; AI.thread = [];
  AI.blocked.unshift({ at: fmtNow(), purpose: 'ai_analysis', code: 'library_sensitive', lib: curLib().name, detail: '在途请求已中止，许可与确认令牌作废（未发送）' });
  pushAppLog('library_egress_change', '当前库设为敏感库：已中止在途智能分析，作废确认令牌与许可', { feature: 'library', silent: true, details: { library_id: state.library } });
  pushAppLog('egress_blocked', '拦截出网：库已切换为敏感库（library_sensitive）', { feature: 'egress', silent: true, details: { reason_code: 'library_sensitive', purpose: 'ai_analysis' } });
  renderAll();
  toast('已中止：当前库已设为敏感库，在途请求作废，未发送任何数据');
}
function aiCancel() {
  aiClearTimers();
  AI.stage = 'cancelled';
  pushAppLog('ai_analysis_cancel', '取消智能分析（未发送任何数据）', { feature: 'ai', silent: true });
  renderAll();
}
function aiPickDemo(q) {
  if (/seedream|midjourney/i.test(q)) return DEMO_SEED;
  if (/开发信|第一句/.test(q)) return DEMO_LETTER;
  if (/镜面|temu|验收|上架|白底图/.test(q)) return DEMO_MAIN;
  return Object.assign({}, DEMO_MAIN, { approxQ: true, q: q });
}

function aiFollowup(q) {
  q = String(q || '').trim(); if (!q) { toast('请输入追问内容'); return; }
  if (AI.thread.length >= 5) { toast('本次分析最多追问 5 轮'); return; }
  let a, changed = false, refs = ['A-01'];
  if (/认证|文件还没齐|没齐/.test(q)) { changed = true; a = '如果认证文件、能效标识与说明书语言还没准备好，平台审核这一关会从“条件支持”变成硬缺口：可能性下调为较低（36%–48%），置信度中；建议先把四件套补齐再做图文一致性核对，然后再提交审核。'; refs = ['C-01', 'C-03']; }
  else if (/尺寸|规格|要求/.test(q)) { a = '库内没有 Temu 对白底图尺寸/规格的直接资料，无法给出确定数字；建议补一条「Temu 家电类目图片规格」资料后重新分析。当前只能确认 A 的白底图三查（色温、边缘、底灰 RGB ≥ 250）是内部标准。'; refs = ['A-03', 'A-04']; }
  else if (/清单|自检/.test(q)) { a = '已把 A 的「交付前 30 秒自检」整理为 4 条可勾选清单：① 缩到 25% 第一眼是否干净/真/想买；② 遮住标题 3 秒说出产品与卖点；③ 白底三查全过；④ 按命名规则交付。'; refs = ['A-03', 'A-04']; }
  else { a = '在现有资料范围内，这个问题没有更直接的材料；回答仍以上面的综合判断为准（中等，49%–65%）。建议补充对应资料后重新分析。'; refs = ['A-01']; }
  AI.thread.push({ q: q, a: a, changed: changed, refs: refs });
  pushAppLog('ai_analysis_followup', '智能分析追问（第 ' + AI.thread.length + ' 轮）：' + clamp(q, 24), { feature: 'ai', silent: true, details: { round: AI.thread.length } });
  const gs = $('#gsearch'); if (gs) gs.value = '';
  if (changed) { AI.result = Object.assign({}, AI.result, { verdict: Object.assign({}, AI.result.verdict, { band: '较低', range: '36%–48%', meter: 1 }) }); }
  renderAll();
  toast('已收到追问回答（' + AI.thread.length + '/5）' + (changed ? ' · 综合结论已更新' : ''));
}
function aiOpenRef(ref) {
  const rf = AI_REFS[ref]; if (!rf) { toast('引用 ' + ref + ' 不在演示数据中'); return; }
  const it = ITEMS.find(i => i.id === rf.item);
  if (!it) { toast('来源条目已不存在：' + rf.item); return; }
  pushAppLog('ai_citation_open', '从智能分析引用打开原文：' + ref + ' → ' + it.id + '「' + it.title + '」', { feature: 'ai', silent: true, details: { ref: ref, item_id: it.id } });
  exitAi(true);
  AI.returnTo = true;
  state.view = 'all'; state.category = null; state.tag = null;
  clearSearchUI();
  renderAll();
  openItem(it.id);
  toast('已定位到 ' + ref + ' · ' + rf.label + '（摘要段落：' + clamp(rf.excerpt, 22) + '）');
}
function aiResultMarkdown() {
  const d = AI.result; if (!d) return '';
  const L = ['# 智能分析：' + d.q, '', '## 综合判断', '', '可能性：**' + d.verdict.band + '（' + d.verdict.range + '）** · 置信度 ' + d.verdict.conf, '', d.verdict.text, '', '> 前提：' + d.verdict.premise, '', '## 判断依据'];
  (d.conclusions || []).forEach((c, i) => L.push((i + 1) + '. ' + c.text + ' [' + (c.refs || []).join(' ') + ']（' + c.claim + ' · 立场 ' + c.stance + '）'));
  (d.gaps || []).length && (L.push('', '## 证据缺口'), d.gaps.forEach(g => L.push('- ' + g)));
  (d.actions || []).length && (L.push('', '## 建议动作'), d.actions.forEach(a => L.push('- [ ] ' + a.text + ' [' + (a.refs || []).join(' ') + ']')));
  L.push('', '## 引用来源', (d.refIds || []).map(r => '- [' + r + '] ' + ((AI_REFS[r] || {}).label || '')).join('\n'));
  L.push('', '---', '模型 ' + (d.meta.model) + ' · 输入 ' + d.meta.inTok + ' / 输出 ' + d.meta.outTok + ' tokens · 台账 ' + d.meta.ledger + ' · 可能性为基于资料的主观估计，非统计概率。');
  return L.join('\n');
}
function aiSaveItem() {
  const d = AI.result; if (!d) return;
  const date = nowCompact().date;
  const id = 'kb_' + date + '_' + String(idCounter++).padStart(4, '0');
  if (isSensitive()) { toast('敏感库内不保存分析结果（原型演示）'); return; }
  const it = {
    id: id, type: 'note', lib: state.library, title: '分析：' + clamp(d.q.replace(/^结合现有资料判断：?/, ''), 22),
    category: '未分类', tags: ['智能分析'], starred: false, createdAt: fmtNow(), updatedAt: fmtNow(), deletedAt: null,
    source: { kind: 'ai_analysis', label: 'DeepSeek 智能分析' },
    summary: [clamp('可能性 ' + d.verdict.band + '（' + d.verdict.range + '），置信度 ' + d.verdict.conf + '：' + d.verdict.text, 60)],
    versions: [{ label: 'v1', time: fmtNow(), note: '由智能分析结果存入' }],
    body: aiResultMarkdown(), wl: null
  };
  ITEMS.unshift(it);
  pushAppLog('ai_analysis_save_item', '把智能分析结果存为条目 ' + id + '（收件箱 · source.kind=ai_analysis）', { feature: 'ai', silent: true, details: { item_id: id, analysis_id: d.meta.ledger } });
  renderAll();
  toast('已存为条目（收件箱 · 来源：智能分析）', '打开', () => { exitAi(true); openItem(id); });
}

/* ── 分析页渲染 ── */
function aiStepsHtml(cur, allDone) {
  const steps = ['本地检索', '整理证据', 'DeepSeek 分析', '引用校验', '结论'];
  return '<ol class="ai-steps">' + steps.map((t, i) => {
    const done = allDone || i < cur, on = !allDone && i === cur;
    return '<li class="' + (done ? 'done' : on ? 'cur' : '') + '"><span class="dot"><svg class="ic"><use href="#i-check"/></svg></span>' + t + '</li>';
  }).join('') + '</ol>';
}
function aiRefChips(refs) {
  return (refs || []).map(r => {
    const rf = AI_REFS[r] || {};
    return '<button class="ref-chip" data-action="ai-ref" data-ref="' + r + '" title="' + esc(r + ' · ' + (rf.label || '') + '：' + (rf.excerpt || '')) + '">' + r + '</button>';
  }).join('');
}
function aiTopHtml(title, sub, extra) {
  return `<div class="ai-top">
    <div><h1>${title}</h1>${sub ? '<div class="ai-sub">' + sub + '</div>' : ''}</div>
    <div class="ai-acts">${extra || ''}<button class="btn btn-ghost sm" data-action="ai-exit">← 返回搜索（Esc）</button></div>
  </div>`;
}
function aiIdleHtml() {
  const chips = [DEMO_MAIN.q, DEMO_SEED.q, DEMO_LETTER.q];
  return `${aiTopHtml('智能分析', '把问题交给 DeepSeek：先在本地检索白名单资料，再由你确认后发送，结论带引用可回原文核对。')}
    <div class="ai-empty">
      <div class="em-ic"><svg class="ic"><use href="#i-sparkle"/></svg></div>
      <h3>在顶部搜索框输入问题，然后点「智能分析」</h3>
      <p>${AI.on && AI.connected ? '已连接 DeepSeek（' + esc(AI.config.model_fast) + '）。输入问题后会自动检索白名单资料、生成确认卡；你点「开始分析」才会真正发出数据。' : '当前未连接：点击顶部【智能分析】或在设置 → AI 服务里配置并测试连接。'}</p>
      <div class="ai-chips">${chips.map((q, i) => '<button class="ai-chip" data-action="ai-ask" data-q="' + esc(q) + '"><span class="k">试试 ' + (i + 1) + '</span>' + esc(q) + '</button>').join('')}</div>
      <p class="code-note" style="margin-top:12px">原型演示：不发起任何真实网络请求；分析数据为内置示例。</p>
    </div>`;
}
function aiProgressHtml() {
  const cur = AI.stage === 'retrieving' ? 0 : AI.stage === 'packing' ? 1 : AI.stage === 'calling' ? 2 : 3;
  const labels = { retrieving: '正在本地检索白名单资料（尚未出站）', packing: '正在整理证据包：分块、脱敏、估算 tokens（尚未出站）', calling: '正在请求 DeepSeek · ' + (AI.mode === 'deep' ? AI.config.model_deep : AI.config.model_fast) + '（已确认，可取消）', verifying: '正在做引用校验：引用存在 / 引文可查 / 数字可查 / 推断立场' };
  return `${aiTopHtml('智能分析 · ' + esc(clamp(AI.query, 30)), esc(AI.query), '')}
    ${aiStepsHtml(cur, false)}
    <div class="ai-card">
      <div class="ai-check-row" style="margin-top:0"><b style="font-weight:650;color:var(--ink)">${esc(labels[AI.stage] || '')}</b></div>
      <div class="ai-skel"><i class="w30"></i><i class="blk"></i><i class="w60"></i><i class="w85"></i><i class="w45"></i></div>
      <div style="display:flex;gap:8px;align-items:center"><button class="btn btn-ghost sm" data-action="ai-cancel">取消</button><span class="ai-premise" style="margin:0">${AI.stage === 'calling' ? '正在等待模型返回；取消会中止请求并作废许可。' : '本地处理中；只有到确认卡并点「开始分析」后才会发送数据。'}</span></div>
    </div>`;
}
function aiConfirmHtml() {
  const g = AI.gate || { ok: [], chunks: 0, tokens: 0, mask: 0, excluded: 0 };
  const host = (AI.config.base_url || 'https://api.deepseek.com').replace(/^https?:\/\//, '').split('/')[0];
  const model = AI.mode === 'deep' ? AI.config.model_deep : AI.config.model_fast;
  return `${aiTopHtml('智能分析 · 发送前确认', esc(AI.query))}
    ${aiStepsHtml(1, false)}
    <div class="ai-card ai-confirm">
      <h3 style="font-size:15px;font-weight:650">发送前确认：把下面这些内容发给 DeepSeek</h3>
      <div class="ac-grid">
        <div class="ac-stat"><b>${g.ok.length}</b><span>篇白名单资料</span></div>
        <div class="ac-stat"><b>${g.chunks}</b><span>个分块（≤ 24）</span></div>
        <div class="ac-stat"><b>${g.tokens}</b><span>tokens（≤ 9,000）</span></div>
        <div class="ac-stat"><b>${g.mask}</b><span>处脱敏</span></div>
      </div>
      <div style="margin-top:6px">
        ${g.ok.map(it => '<div class="ac-row"><span class="dot"></span><span>' + esc(it.title) + '</span><span class="mk">' + esc((it.wl && it.wl.mark_id) || '') + ' · ' + esc(wlScopeText(it.wl && it.wl.scopes)) + '</span></div>').join('') || '<div class="ac-row"><span class="dot off"></span><span>（没有白名单生效的条目）</span></div>'}
      </div>
      <div class="ac-note" style="margin-top:8px">发送目标：<b>${esc(host)}</b> · 模型 <b>${esc(model)}</b> · 用途 智能分析。已排除 <b>${g.excluded}</b> 篇（未标白名单 / 已失效 / 待复核）；它们<b>不会</b>出现在发送内容里，也不会显示在本卡片上。</div>
      <div class="ac-note">不会发送：API 密钥、本地路径、操作日志、其它库的内容；正文以外的文件一律不发。</div>
      <div class="ac-acts">
        <label><input type="checkbox" id="aiTrust"> 本库不再询问（之后直接分析；可在设置里恢复）</label>
        <button class="btn btn-ghost sm" data-action="ai-cancel">取消</button>
        <button class="btn btn-primary sm" id="btnAiGo">开始分析（发送 ${g.tokens} tokens）</button>
      </div>
    </div>`;
}
function aiSensitiveHtml() {
  return `<div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-shield"/></svg></div>
    <h3>敏感库已禁用外部引擎</h3>
    <p>当前库「${esc(curLib().name)}」被设为敏感库：库内<b>所有内容</b>禁止触发任何出网请求——DeepSeek 智能分析、总结页外部引擎、网页抓取、邮箱抓取、外链打开一律拒绝；没有“仍然发送”的入口，白名单在此库也不生效。<br>本地搜索、阅读、E0/E1 总结、图谱、备份照常可用。</p>
    <div class="acts"><button class="btn btn-ghost" data-action="lib-policy">查看库策略</button><button class="btn btn-soft" data-action="lib-switch-other">切换到其他库</button></div>
  </div>`;
}
function aiOfflineHtml() {
  return `${aiTopHtml('智能分析 · 未连接', '')}
  <div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-sparkle"/></svg></div>
    <h3>还没有连接 DeepSeek</h3>
    <p>需要两步：① 在「设置 → AI 服务」填写 API 地址与密钥并「测试连接」；② 打开总开关并勾选知情同意。分析只在你于确认卡点「开始分析」后才会出站，且只发送白名单生效的条目。</p>
    <div class="acts"><button class="btn btn-primary" data-action="ai-goset">打开 AI 服务设置</button><button class="btn btn-ghost" data-action="ai-demo-on">原型演示：一键连接（仅内存）</button></div>
    <p class="code-note" style="margin-top:12px">知识库当前为「${esc(curLib().name)}」· ${isSensitive() ? '敏感库' : '通用库'}</p>
  </div>`;
}
function aiNoWlHtml() {
  const all = activeItems();
  return `${aiTopHtml('智能分析 · 没有可用的白名单资料', esc(clamp(AI.query, 40)))}
  <div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-shield"/></svg></div>
    <h3>没有可用的白名单资料</h3>
    <p>本次本地检索覆盖 ${all.length} 篇，其中白名单生效的 0 篇：未标记 ${all.filter(i => wlState(i) === 'none').length} 篇、已失效 ${all.filter(i => wlState(i) === 'stale').length} 篇、待复核 ${all.filter(i => wlState(i) === 'pending').length} 篇。没有合格资料时不会调用 DeepSeek，以免编造结论。</p>
    <div class="acts"><button class="btn btn-soft" data-action="show-excluded">查看这 ${all.length} 篇（带原因标注）</button><button class="btn btn-ghost" data-action="ai-exit">返回列表</button></div>
  </div>`;
}
function aiInsuffHtml() {
  return `${aiTopHtml('智能分析 · 证据不足', esc(clamp(AI.query, 40)))}
  <div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-info"/></svg></div>
    <h3>问题太短，或库内没有相关资料</h3>
    <p>证据不足（少于 2 篇白名单资料，或检索不到相关内容）时默认不调用模型，也不给出“可能性”数字。请把问题写具体一些（对象 + 场景 + 你想判断什么），或先补资料再分析。</p>
    <div class="acts"><button class="btn btn-soft" data-action="ai-exit">返回搜索</button></div>
  </div>`;
}
function aiCancelledHtml() {
  return `${aiTopHtml('智能分析 · 已取消', esc(clamp(AI.query, 40)))}
  <div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-close"/></svg></div>
    <h3>已取消分析</h3>
    <p>没有发送任何数据，也没有生成结论。你可以修改问题后重新发起。</p>
    <div class="acts"><button class="btn btn-soft" data-action="ai-retry">重新分析</button><button class="btn btn-ghost" data-action="ai-exit">返回搜索</button></div>
  </div>`;
}
function aiResultHtml() {
  const d = AI.result; if (!d) return aiIdleHtml();
  const v = d.verdict, m = d.meta || {};
  const concl = (d.conclusions || []).map((c, i) => `<div class="ai-k"><span class="no">${'①②③④⑤'[i] || '·'}</span><div class="tx">${esc(c.text)} ${aiRefChips(c.refs)}<div class="meta"><span class="ai-tag ${c.claim === '推断' ? 'infer' : ''}">${c.claim === '推断' ? '（推断）' : '事实'}</span><span class="ai-tag">立场 ${esc(c.stance)}</span></div></div></div>`).join('');
  const files = (d.files || []).map(f => `<div class="ai-file">
      <div class="af-top"><span class="af-key">${esc(f.key)}</span><span class="af-title">${esc(f.title)}</span><span class="af-meta">立场：${esc(f.meta)}</span></div>
      <div class="af-view">${esc(f.view)} ${aiRefChips(f.refs)}</div>
      <div class="af-note">注意：${esc(f.note)}</div>
    </div>`).join('');
  const matrix = d.matrix ? `<div class="ai-sec-h">交叉比对</div>
    <div class="ai-card">
      <table class="ai-matrix"><thead><tr><th>维度</th>${d.matrix.cols.map(c => '<th>' + esc(c) + '</th>').join('')}<th>小结</th></tr></thead>
      <tbody>${d.matrix.rows.map(r => '<tr><td>' + esc(r.d) + '</td>' + r.v.map(x => '<td class="c ' + (x === 'sup' ? 'g-sup' : x === 'part' ? 'g-part' : 'g-na') + '">' + (x === 'sup' ? '● 支持' : x === 'part' ? '◐ 间接' : '○ 未涉及') + '</td>').join('') + '<td class="sum">' + esc(r.s) + '</td></tr>').join('')}</tbody></table>
      <div style="margin-top:10px">${(d.cmp || []).map(c => '<div class="ai-cmp"><span class="lb">' + esc(c.lb) + '</span>' + esc(c.text) + ' ' + aiRefChips(c.refs) + '</div>').join('')}</div>
    </div>` : '';
  const gaps = `<div class="ai-sec-h">证据缺口 <span class="n">${(d.gaps || []).length} 处</span></div>
    <div class="ai-card">${(d.gaps || []).map(g => '<div class="ai-gap"><span class="b"></span><span>' + esc(g) + '</span></div>').join('')}<div class="ai-premise">${esc(d.gapNote || '')}</div></div>`;
  const actHtml = `<div class="ai-sec-h">建议动作</div>
    <div class="ai-card">${(d.actions || []).map((a, i) => '<div class="ai-act ' + (a.on ? 'on' : '') + '" data-action="ai-act" data-idx="' + i + '"><span class="box"><svg class="ic"><use href="#i-check"/></svg></span><span class="tx">' + esc(a.text) + ' ' + aiRefChips(a.refs) + '</span></div>').join('')}</div>`;
  const refsBox = `<div class="ai-sec-h">引用来源 <span class="n">${d.citeCount || 0} 处 · 去重 ${(d.refIds || []).length}</span></div>
    <div class="ai-card" style="padding:10px 16px"><div class="ai-refs">${(d.refIds || []).map(r => { const rf = AI_REFS[r] || {}; return '<button class="ai-ref-item" data-action="ai-ref" data-ref="' + r + '" title="' + esc(rf.excerpt || '') + '"><span class="id">' + r + '</span><span>' + esc(rf.label || '') + '</span></button>'; }).join('')}</div></div>`;
  const thread = AI.thread.map(t => `<div class="ai-card ai-follow"><div class="ai-follow-q">追问：${esc(t.q)}</div><div class="ai-follow-a">${t.changed ? '<span class="chg">结论已更新</span>' : ''}${esc(t.a)} ${aiRefChips(t.refs)}</div></div>`).join('');
  const ask = `<div class="ai-ask">
      <div class="aq-chips">${(d.followups || []).map(q => '<button class="aq-chip" data-action="ai-follow-chip" data-q="' + esc(q) + '">' + esc(q) + '</button>').join('')}</div>
      <div class="aq-row"><span class="aq-n" style="flex:1">在顶部搜索框输入追问后按回车或点右侧「追问」· 已追问 ${AI.thread.length}/5（最多 5 轮）</span><button class="btn btn-soft sm" data-action="ai-follow-send">追问</button></div>
    </div>`;
  const foot = `<div class="ai-foot">
      <span>${esc(m.model || '')} · ${esc(m.mode || '快速')} · 输入 ${esc(m.inTok || '—')} / 输出 ${esc(m.outTok || '—')} tokens · 耗时 ${esc(m.ms || '—')} s · 校验 ${esc(m.check || '—')} · 数字 ${esc(m.nums || '—')} · 证据分 ${esc(d.score || '—')} · 台账 ${esc(m.ledger || '—')}</span>
      <span class="acts"><button class="btn btn-ghost sm" data-action="ai-copy">复制结论</button><button class="btn btn-ghost sm" data-action="ai-export">导出</button><button class="btn btn-soft sm" data-action="ai-save-item">存为条目</button></span>
    </div>
    <div class="ai-premise">AI 生成，请点引用核对原文；可能性为基于资料的主观估计，非统计概率。</div>`;

  return `${aiTopHtml('智能分析 · ' + esc(clamp(d.q, 34)), esc(d.q), '<span class="ai-tag">' + esc(m.mode || '快速') + ' · ' + esc(m.model || '') + '</span>')}
    ${aiStepsHtml(0, true)}
    ${d.approxQ ? '<div class="sum-note"><span>演示数据 · 该问题未内置示例，以下沿用「镜面小家电白底图」示例结果展示版式（原型不联网）。</span></div>' : ''}
    <div class="ai-card">
      <div class="ai-verdict-top">
        <div class="vt-l"><div class="vt-t">综合判断</div><div class="vt-tx">${esc(v.text)} ${aiRefChips(v.refs)}</div></div>
        <div class="ai-verdict-side">
          <div class="vt-t">可能性</div>
          <div class="ai-band">${esc(v.band)}</div>
          <div class="ai-meter">${[0, 1, 2, 3, 4].map(i => '<i class="' + (i < v.meter ? 'on' : '') + '"></i>').join('')}</div>
          <div class="ai-range">${esc(v.range)}</div>
          <div style="margin-top:6px"><span class="ai-conf">置信度 ${esc(v.conf)}</span></div>
        </div>
      </div>
      <div class="ai-premise">前提：${esc(v.premise)}</div>
      <div class="ai-why">为什么是这个档：${esc(v.why)}</div>
      <div class="ai-basis"><span>${esc(v.basis)}</span><span class="r">可能性为基于资料的主观估计，非统计概率</span></div>
    </div>
    <div class="ai-sec-h">判断依据</div>
    <div class="ai-card" style="padding:6px 18px">${concl}</div>
    <div class="ai-sec-h">分文件视角 <span class="n">${(d.files || []).length} 篇</span></div>
    ${files}
    ${matrix}
    ${gaps}
    ${actHtml}
    ${refsBox}
    ${thread}
    ${ask}
    ${foot}`;
}
function renderAi() {
  const wrap = $('#aiWrap'); if (!wrap) return;
  wrap.hidden = false;
  const st = AI.stage;
  let html;
  if (st === 'retrieving' || st === 'packing' || st === 'calling' || st === 'verifying') html = aiProgressHtml();
  else if (st === 'confirm') html = aiConfirmHtml();
  else if (st === 'done') html = aiResultHtml();
  else if (st === 'sensitive') html = aiSensitiveHtml();
  else if (st === 'offline') html = aiOfflineHtml();
  else if (st === 'nowl') html = aiNoWlHtml();
  else if (st === 'insufficient') html = aiInsuffHtml();
  else if (st === 'cancelled') html = aiCancelledHtml();
  else html = aiIdleHtml();
  wrap.innerHTML = '<div class="ai-inner" id="aiInner">' + html + '</div>';
}

/* ── 设置：AI 服务 / 总结页 / 知识库出站策略（渲染进 #setExtraMount） ── */
function aiTestBoxHtml() {
  const steps = AI.testSteps && AI.testSteps.length ? AI.testSteps : [
    { t: '地址格式检查', s: '', ms: '' }, { t: '网络与证书（TLS 握手）', s: '', ms: '' },
    { t: '密钥鉴权（GET /models）', s: '', ms: '' }, { t: '最小推理探针（1 token 往返）', s: '', ms: '' }
  ];
  const ico = s => s === 'ok' ? '<svg class="ic"><use href="#i-check"/></svg>' : s === 'fail' ? '<svg class="ic"><use href="#i-close"/></svg>' : '';
  return '<ol>' + steps.map(s => '<li class="' + (s.s || '') + '"><span class="st">' + ico(s.s) + '</span>' + esc(s.t) + (s.ms ? '<span class="ms">' + esc(s.ms) + '</span>' : '') + '</li>').join('') + '</ol>' +
    '<div class="at-note">测试只访问你填写的地址，不发送任何库内内容；测试成功不会自动开启总开关。</div>';
}
function renderAiSettings() {
  const c = AI.config;
  const sel = (id, opts, val) => '<select id="' + id + '">' + opts.map(o => '<option value="' + o[0] + '"' + (o[0] === val ? ' selected' : '') + '>' + o[1] + '</option>').join('') + '</select>';
  return `<div class="set-sec">
    <h4>AI 服务（DeepSeek）</h4>
    <div class="set-row">
      <div class="txt"><div class="t">总开关</div><div class="d">默认关闭 · 关闭后保留配置但不发送任何请求 · 每次开启都要勾选知情同意</div></div>
      <button class="switch ${AI.on ? 'on' : ''}" id="swAi" aria-label="AI 服务总开关"></button>
    </div>
    <label class="ai-check-row"><input type="checkbox" id="aiAgree" ${AI.agreed ? 'checked' : ''}> 我已知情：开启后，<b>白名单生效</b>的资料会在确认后发送至下方 API 地址；敏感库永不出站。</label>
    <div class="ai-field"><span class="lb">API 地址</span><input type="text" id="aiBase" value="${esc(c.base_url)}" placeholder="https://api.deepseek.com" spellcheck="false"></div>
    <div class="ai-field"><span class="lb">API 密钥</span><input type="password" id="aiKey" placeholder="${esc(c.key_hint || 'sk-…')}（留空＝沿用已存）" autocomplete="off"><span class="unit">只写不读 · DPAPI</span></div>
    <div class="ai-field"><span class="lb">快速模型</span>${sel('aiFast', [['deepseek-chat', 'deepseek-chat'], ['deepseek-v3', 'deepseek-v3']], c.model_fast)}<span class="unit">默认</span></div>
    <div class="ai-field"><span class="lb">深度模型</span>${sel('aiDeep', [['deepseek-reasoner', 'deepseek-reasoner'], ['deepseek-r1', 'deepseek-r1']], c.model_deep)}<span class="unit">深度模式（默认关）</span></div>
    <div class="ai-field"><span class="lb">默认模式</span>${sel('aiMode', [['fast', '快速（deepseek-chat）'], ['deep', '深度（deepseek-reasoner）']], c.default_mode)}</div>
    <div class="ai-field"><span class="lb">确认策略</span>${sel('aiPolicy', [['first', '每个库首次确认；大包必确认（推荐）'], ['every', '每次都确认'], ['never', '仅首次，永不询问（不推荐）']], c.confirm_policy)}</div>
    <div class="ai-field"><span class="lb">每日上限</span><input type="number" id="aiLimit" value="${c.limit_fast}" min="1" max="500"><span class="unit">次 / 天（快速）· 深度 20</span></div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap">
      <button class="btn btn-soft sm" id="btnAiTest">测试连接</button>
      <button class="btn btn-primary sm" id="btnAiSave">保存</button>
      <span class="hint" id="aiTestHint" style="font-size:11px;color:var(--ink-3)">${AI.connected ? '已连接 · ' + (AI.lastTest && AI.lastTest.ms ? AI.lastTest.ms + ' ms' : '') : '尚未测试'}</span>
    </div>
    <div class="ai-test" id="aiTestBox">${aiTestBoxHtml()}</div>
  </div>`;
}
function renderSummarySettings() {
  const all = activeItems();
  const withSum = all.filter(i => i.sum).length;
  return `<div class="set-sec" id="setSumMount">
    <h4>总结页</h4>
    <div class="set-row"><div class="txt"><div class="t">总结引擎</div><div class="d">本地规则 E0（即时）· 本地模型 E1（默认，可选）· 外部 API E2（默认关，需白名单 + 通用库）</div></div><span class="ai-tag">E0 / E1</span></div>
    <div class="set-row"><div class="txt"><div class="t">入库自动生成</div><div class="d">导入完成后自动排队生成草稿（不阻塞入库）</div></div><button class="switch on" data-sw aria-label="入库自动生成"></button></div>
    <div class="set-row"><div class="txt"><div class="t">打开条目先看总结页</div><div class="d">有 <code>总结.md</code> 时默认停在「总结」页签；关闭则始终先看正文</div></div><button class="switch on" data-sw aria-label="默认总结页签"></button></div>
    <div class="set-row"><div class="txt"><div class="t">批量回填</div><div class="d">当前库 ${all.length} 篇，已有总结 ${withSum} 篇；对未总结条目模拟队列生成（可暂停/继续）</div></div><button class="btn btn-ghost sm" id="btnSumBatch">最小批量回填</button></div>
    <div id="sumBatchState" class="ai-premise"></div>
  </div>`;
}
function renderLibSettings() {
  const rows = LIBRARIES.map(l => {
    const n = ITEMS.filter(i => !i.deletedAt && (i.lib || 'lib_ds') === l.id).length;
    const sens = l.mode === 'sensitive';
    return `<div class="set-row"><div class="txt"><div class="t">${esc(l.name)} <span class="lib-badge ${sens ? 'sens' : ''}" style="margin-left:4px">${sens ? '敏感库' : '通用库'}</span></div><div class="d">${n} 篇 · ${sens ? '库内一切内容禁止出网（智能分析 / E2 / 网页 / 邮箱 / 外链）；回环引擎默认禁用' : '允许在确认后向外部引擎发送白名单生效的条目'}</div></div><button class="btn ${sens ? 'btn-ghost' : 'btn-ghost'} sm" data-action="lib-set" data-lib="${l.id}" data-mode="${sens ? 'standard' : 'sensitive'}">${sens ? '切回通用库' : '设为敏感库'}</button></div>`;
  }).join('');
  return `<div class="set-sec" id="setLibMount">
    <h4>知识库 · 出站策略</h4>
    ${rows}
    <p class="code-note">双源校验：<code>库信息.json</code> 与 <code>库清单.json</code> 的 generation / policy_hash 不一致、缺失或损坏时一律按敏感库处理（fail-closed）。敏感库 → 通用库须输入库名确认，且不会自动发送任何数据。</p>
  </div>`;
}
function renderSettingsExtra() {
  const mount = $('#setExtraMount'); if (!mount) return;
  mount.innerHTML = renderAiSettings() + renderSummarySettings() + renderLibSettings();
}

/* ── 连接测试（演示：4 步，逐步点亮；不发真实请求） ── */
function renderTestBox() {
  const box = $('#aiTestBox'); if (box) box.innerHTML = aiTestBoxHtml();
}
function aiRunTest() {
  if (AI.testing) return;
  const url = ($('#aiBase') && $('#aiBase').value || '').trim();
  const okUrl = /^https:\/\/[^\s/]+(\/.*)?$/.test(url) || /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/.*)?$/.test(url);
  const host = url.replace(/^https?:\/\//, '').split('/')[0] || '—';
  AI.testSteps = [
    { t: '地址格式检查', s: '', ms: '' }, { t: '网络与证书（TLS 握手）', s: '', ms: '' },
    { t: '密钥鉴权（GET /models）', s: '', ms: '' }, { t: '最小推理探针（1 token 往返）', s: '', ms: '' }
  ];
  AI.testing = true; AI.connected = false; renderTestBox();
  const hint = $('#aiTestHint'); if (hint) hint.textContent = '测试中…';
  if (!okUrl) {
    AI.testSteps[0] = { t: '地址格式检查', s: 'fail', ms: '2 ms' };
    AI.testing = false; renderTestBox();
    if (hint) hint.textContent = '地址不合法';
    toast('地址不合法：公网地址必须使用 https://（仅本机回环地址允许 http://）');
    pushAppLog('ai_config_test', '测试连接失败：地址不合法（' + clamp(url, 40) + '）', { feature: 'ai', silent: true, details: { step: 'url', ok: false } });
    return;
  }
  const seq = [[0, 18, 'ok'], [1, 221, 'ok'], [2, 318, 'ok'], [3, 285, 'ok']];
  let i = 0;
  const next = () => {
    if (i >= seq.length) {
      AI.testing = false; AI.connected = true; AI.lastTest = { ok: true, ms: 842 };
      renderTestBox();
      if (hint) hint.textContent = '已连接 · 842 ms · ' + host;
      AI.ledger.unshift({ id: 'eg_' + nowCompact().date + '_' + nowCompact().time.replace(/:/g, '') + '_' + randCode(2), at: fmtNow(), purpose: 'ai_config_test', host: host, model: '—', lib: '—', files: 0, tokens: '—', wl: '—', result: 'sent（软件级，不含库内容）' });
      pushAppLog('ai_config_test', '测试连接成功：' + host + '（4 步全部通过，842 ms；软件级请求，不含库内容）', { feature: 'ai', silent: true, details: { host: host, steps: 4, ok: true } });
      updateChip();
      return;
    }
    const [idx, ms, st] = seq[i++];
    AI.testSteps[idx] = Object.assign({}, AI.testSteps[idx], { s: st, ms: ms + ' ms' });
    renderTestBox();
    AI.timers.push(setTimeout(next, 260));
  };
  next();
}
function aiSaveConfig() {
  const g = id => { const el = $('#' + id); return el ? el.value : ''; };
  const url = (g('aiBase') || '').trim();
  if (!/^https:\/\/[^\s/]+/.test(url) && !/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?/.test(url)) { toast('API 地址不合法：必须 https://（本机回环可用 http://）'); return; }
  AI.config.base_url = url;
  const k = (g('aiKey') || '').trim();
  if (k) { AI.config.hasKey = true; AI.config.key_hint = 'sk-••••' + k.slice(-4); }
  AI.config.model_fast = g('aiFast') || 'deepseek-chat';
  AI.config.model_deep = g('aiDeep') || 'deepseek-reasoner';
  AI.config.default_mode = g('aiMode') || 'fast';
  AI.config.confirm_policy = g('aiPolicy') || 'first';
  AI.config.limit_fast = Math.max(1, +g('aiLimit') || 100);
  AI.agreed = !!( $('#aiAgree') && $('#aiAgree').checked );
  const sw = $('#swAi'); const wantOn = !!(sw && sw.classList.contains('on'));
  if (wantOn && !AI.agreed) { AI.on = false; sw.classList.remove('on'); toast('开启总开关前请先勾选知情同意'); }
  else AI.on = wantOn;
  pushAppLog('ai_config_save', '保存 AI 服务配置：地址 ' + AI.config.base_url + ' · 模型 ' + AI.config.model_fast + ' · 总开关' + (AI.on ? '开' : '关') + ' · 确认策略 ' + AI.config.confirm_policy, { feature: 'ai', silent: true, details: { base_url: AI.config.base_url, model_fast: AI.config.model_fast, on: AI.on } });
  if (k) pushAppLog('ai_key_set', '设置 API 密钥（只显示掩码 ' + AI.config.key_hint + '，不读回原文）', { feature: 'ai', silent: true, details: { key_hint: AI.config.key_hint } });
  const hint = $('#aiTestHint'); if (hint && AI.connected) hint.textContent = '已连接 · ' + (AI.lastTest ? AI.lastTest.ms + ' ms' : '');
  updateChip();
  renderAiSettings && null;
  toast('已保存到 data/设置/AI服务.json（原型演示）');
}

/* ── 出站台账抽屉 ── */
function renderEgress() {
  const body = $('#egBody'); if (!body) return;
  const PL = { ai_analysis: '智能分析', ai_config_test: '连接测试', summary_external: '总结页外部引擎(E2)', web_fetch: '网页抓取', mail_fetch: '邮箱抓取' };
  const pn = p => PL[p] ? PL[p] + ' · ' + p : p;
  const row = e => '<tr><td class="mono">' + esc(e.at) + '</td><td>' + esc(pn(e.purpose)) + '</td><td class="mono">' + esc(e.host) + '</td><td>' + esc(e.files) + '</td><td class="mono">' + esc(e.tokens) + '</td><td class="wide">' + esc(e.lib) + '</td><td class="mono wrap">' + esc(e.wl) + '</td><td>' + esc(e.result) + '</td></tr>';
  body.innerHTML = `<p class="code-note" style="margin-top:0">台账只记规模、用途、目的主机、条目 ID 与白名单标记号，<b>不记正文、不记密钥</b>；拦截记录只记原因码。原型演示数据。</p>
    <div class="eg-sec-h">出站台账（${AI.ledger.length}）</div>
    <table class="eg-table"><thead><tr><th>时间</th><th>用途</th><th>目的主机</th><th>文件</th><th>tokens</th><th>库</th><th>白名单标记</th><th>结果</th></tr></thead><tbody>${AI.ledger.map(row).join('')}</tbody></table>
    <div class="eg-sec-h">拦截记录（${AI.blocked.length}）</div>
    <table class="eg-table"><thead><tr><th>时间</th><th>用途</th><th>原因码</th><th>库</th><th class="wrap">说明</th></tr></thead><tbody>${AI.blocked.map(b => '<tr><td class="mono">' + esc(b.at) + '</td><td>' + esc(pn(b.purpose)) + '</td><td class="mono">' + esc(b.code) + '</td><td>' + esc(b.lib) + '</td><td class="wrap">' + esc(b.detail) + '</td></tr>').join('')}</tbody></table>`;
}

/* ── 库策略切换（带确认） ── */
function libSetMode(id, mode) {
  const lib = LIBRARIES.find(l => l.id === id); if (!lib) return;
  if (lib.mode === mode) { toast('已是该策略'); return; }
  const toSens = mode === 'sensitive';
  const n = ITEMS.filter(i => !i.deletedAt && (i.lib || 'lib_ds') === id).length;
  if (toSens) {
    confirmDlg({
      title: '把「' + lib.name + '」设为敏感库？', desc: '该库 ' + n + ' 篇资料将禁止一切出网请求', okLabel: '设为敏感库', danger: true,
      html: `<p class="code-note" style="margin-top:0">生效后：智能分析、总结页外部引擎（E2）、网页抓取、邮箱抓取、外链打开一律拒绝；白名单在该库不生效；<b>在途请求立即中止</b>且不会重发。本地搜索、阅读、E0/E1 总结、图谱、备份不受影响。</p>`,
      onOk: () => applyLibMode(id, mode)
    });
  } else {
    confirmDlg({
      title: '把「' + lib.name + '」切回通用库', desc: '需要输入库名确认（防止误操作把敏感库放出网）', okLabel: '切回通用库',
      html: `<p class="code-note" style="margin-top:0">切回通用库后，该库中<b>白名单生效</b>的条目才可以在你确认后发送给外部引擎；不会自动发送任何数据。请输入库名「<b>${esc(lib.name)}</b>」以确认：</p>
        <div class="ai-field"><span class="lb">库名</span><input type="text" id="cfReq" placeholder="输入完整库名" autocomplete="off" spellcheck="false"></div>`,
      reqText: lib.name,
      onOk: () => applyLibMode(id, mode)
    });
  }
}
function applyLibMode(id, mode) {
  const lib = LIBRARIES.find(l => l.id === id); if (!lib) return;
  lib.mode = mode;
  pushAppLog('library_egress_change', '库出站策略变更：「' + lib.name + '」→ ' + (mode === 'sensitive' ? '敏感库（禁止一切出网）' : '通用库（白名单生效后可出站）') + ' · generation+1 · 双源已同步', { feature: 'library', silent: true, details: { library_id: id, mode: mode, generation: (lib.gen = (lib.gen || 1) + 1) } });
  if (mode === 'sensitive' && state.view === 'ai' && ['retrieving', 'packing', 'calling', 'verifying', 'confirm'].includes(AI.stage)) aiAbortForSensitive();
  AI.trusted[id] = false;
  if (state.modal === 'settings') renderSettingsExtra();
  renderAll();
  if (state.view === 'ai' && mode === 'sensitive') { /* 已由 renderAll→renderAi 重绘 */ }
  toast(mode === 'sensitive' ? '「' + lib.name + '」已设为敏感库：该库所有内容禁止出网（立即生效）' : '「' + lib.name + '」已切回通用库（不会自动发送任何数据）');
}
