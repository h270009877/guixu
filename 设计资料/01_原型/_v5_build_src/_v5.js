/* ═══════════════════════════════════════════════════════════════
   v5.0 · 新皮肤逻辑层（覆盖渲染入口 + 新增「工作台」）
   不修改 v4 的任何业务模块，只在其上重新挂渲染与视图。
   ═══════════════════════════════════════════════════════════════ */
const V5 = { chrome: false, pendingLink: null, linkRun: null, note: null, noteIdx: 0, noteTab: 'single', TREND: [9, 12, 11, 14, 13, 17, 15, 12, 10, 13, 16, 21, 18, 15, 19, 24, 22, 18, 21, 27, 33, 30, 26, 22, 25, 31, 38, 35, 32, 39, 44] };

function v5Greeting() {
  const h = new Date().getHours();
  return h < 6 ? '夜深了' : h < 12 ? '上午好' : h < 14 ? '中午好' : h < 18 ? '下午好' : '晚上好';
}

function v5Stats() {
  const act = activeItems();
  const all = ITEMS.filter(i => !i.deletedAt);
  const sensId = {};
  LIBRARIES.forEach(l => { if (l.mode === 'sensitive') sensId[l.id] = 1; });
  const sensN = all.filter(i => sensId[i.lib || 'lib_ds']).length;
  const hasSum = act.filter(i => i.sum && i.sum.one_liner || i.sum && i.sum.overview);
  const withSum = act.filter(i => i.sum);
  const draft = act.filter(i => i.sum && i.sum.status === 'draft').length;
  const stale = act.filter(i => i.sum && i.sum.status === 'stale').length;
  const pendingN = draft + stale;
  const wlActive = act.filter(i => wlState(i) === 'active').length;
  const wlOther = act.filter(i => { const s = wlState(i); return s === 'stale' || s === 'pending'; }).length;
  const cov = act.length ? Math.round(withSum.length / act.length * 100) : 0;
  return { total: act.length, sensN, withSumN: withSum.length, draft, stale, pendingN, confN: act.filter(i => i.sum && i.sum.status === 'confirmed').length, wlActive, wlOther, cov };
}

/* ── AI 已连接 → 金色高阶态（顶栏「智能分析」/ 工作台「开始分析」/ 侧栏图标） ── */
function v5SyncAiLinked() {
  const on = typeof AI !== 'undefined' && !!AI.connected;
  const app = document.querySelector('.app');
  if (app) app.classList.toggle('ai-linked', on);
  /* 设置弹窗挂在 .app 之外的 #backdrop 里：同步类名，让弹窗内按钮跟随连接态变金色 */
  const bd = document.getElementById('backdrop');
  if (bd) bd.classList.toggle('ai-linked', on);
}

/* ── 顶栏大标题 ── */
function syncTop() {
  const t = $('#v5Title'), s = $('#v5Sub'); if (!t || !s) return;
  const st = v5Stats();
  const v = state.view;
  const q = (state.search || '').trim();
  let title = '工作台', sub = '';
  if (q && ['all', 'inbox', 'starred', 'recent', 'trash'].includes(v)) {
    const cur = currentList();
    title = '搜索「' + clamp(q, 16) + '」';
    sub = '共 ' + cur.items.length + ' 条结果 · 支持 #标签 与 wl:active';
  } else if (v === 'home') {
    title = '工作台';
    sub = v5Greeting() + '，' + (st.pendingN > 0 ? '今天有 ' + st.pendingN + ' 条总结待确认' : '总结都已确认，去看看最近更新');
  } else if (v === 'all') {
    title = '全部知识';
    sub = (state.category ? '分类：' + state.category + ' · ' : state.tag ? '标签 #' + state.tag + ' · ' : '') + '共 ' + activeItems().length + ' 篇 · ' + curLib().name + (state.onlyWl ? ' · 仅看白名单' : '');
  } else if (v === 'inbox') { title = '收件箱'; sub = '待归类的资料先落在这里'; }
  else if (v === 'starred') { title = '收藏'; sub = '标星的常用条目'; }
  else if (v === 'recent') { title = '最近查看'; sub = '按你最近打开的顺序'; }
  else if (v === 'trash') { title = '回收站'; sub = '保留 30 天，可还原或彻底删除'; }
  else if (v === 'graph') { title = '关键词图谱'; sub = '以关键词为中心，看它关联了哪些条目'; }
  else if (v === 'ai') { title = '智能分析'; sub = isSensitive() ? '当前为敏感库 · 已禁用外部引擎' : v5AiProvName() + ' · 仅白名单内的资料可出网'; }
  else if (v === 'log') { title = '操作日志'; sub = '文件日志 + 软件日志 · 哈希链校验'; }
  else if (v === 'spec') { title = '数据格式规范'; sub = '条目 / 总结页 / 白名单 字段说明'; }
  else if (v === 'note') { title = '图文知识笔记'; sub = V5.note ? '《' + clamp(V5.note.title, 22) + '》· ' + V5.note.pages.length + ' 页 · ' + V5.note.source.site + ' · 可导出 PDF / HTML' : '在顶栏输入「链接 + 生成知识笔记」'; }
  t.textContent = title; s.textContent = sub;
  if (v === 'home') {
    const gi = $('#gsearch');
    const ui = v5LinkInput(gi ? gi.value : '');
    if (ui) s.textContent = '已识别链接 · ' + ui.host + (ui.mode === 'note' ? ' · 回车生成图文笔记（' + (/xiaohongshu|xhslink/i.test(ui.host) ? 16 : 12) + ' 页）' : ' · 回车抓取入库 · 加指令可生成笔记');
  }
  v5SyncLinkUI();
}

/* ── 外壳：把侧栏提为窗口第一列，注入 logo 与顶栏标题 ── */
function v5EnsureChrome() {
  const app = document.querySelector('.app'), sb = document.querySelector('.sidebar'), tb = document.querySelector('.titlebar');
  if (!app || !sb || !tb) return;
  if (!V5.chrome) {
    V5.chrome = true;
    if (sb.parentElement !== app) app.insertBefore(sb, tb);
    if (!$('#v5Title')) {
      const h = document.createElement('div'); h.className = 'v5-head';
      h.innerHTML = '<h1 id="v5Title">工作台</h1><p id="v5Sub"></p>';
      const c = tb.querySelector('.tb-center');
      tb.insertBefore(h, c);
    }
    const sprite = document.querySelector('svg[aria-hidden="true"]');
    if (sprite && !document.getElementById('i-grid')) {
      const sy = document.createElementNS('http://www.w3.org/2000/svg', 'symbol');
      sy.setAttribute('id', 'i-grid'); sy.setAttribute('viewBox', '0 0 24 24');
      sy.innerHTML = '<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><rect x="13" y="13" width="7" height="7" rx="2"/>';
      sprite.appendChild(sy);
    }
    /* 外链抓取 / 出站确认弹窗骨架 */
    v5EnsureLinkModals();
    /* 图文知识笔记：样式注入 + 视图容器 + 缩放预览层 */
    if (typeof v5NoteInit === 'function') v5NoteInit();
  }
  if (!$('.v5-nhead') && sb) {
    const head = document.createElement('div'); head.className = 'v5-nhead';
    head.title = '归墟 · 本地知识库';
    head.innerHTML = '<div class="v5-logo"><img src="__V5_LOGO__" alt="归墟 Logo" draggable="false"></div><div class="v5-nname">归墟</div>';
    sb.insertBefore(head, sb.firstChild);
    const foot = document.createElement('div'); foot.className = 'v5-nfoot';
    foot.innerHTML = '<button class="v5-add" data-action="import" title="导入资料（文档 / 网页 / 粘贴文本）" aria-label="导入资料"><svg class="ic"><use href="#i-plus"/></svg></button><div class="v5-avatar" title="本地账户 · 归">归</div>';
    sb.appendChild(foot);
  }
  const hw = $('#homeWrap');
  if (hw && hw.hidden) hw.hidden = false;
  const ws = $('#workspace');
  if (ws && hw && !ws.contains(hw)) ws.appendChild(hw);
}

/* ── 左侧图标栏 ── */
function renderSidebar() {
  const nav = $('#sideNav'); if (!nav) return;
  const active = activeItems();
  const v = state.view;
  const inboxN = active.filter(i => i.category === '未分类').length;
  const sens = isSensitive();
  const searching = !!state.search.trim();
  const navOn = (view) => (v === view || (v === 'note' && view === 'home')) && !searching && !state.onlyWl && !(view === 'all' && (state.category || state.tag));
  const b = (view, icon, title, dot) => `<button class="v5n-item ${navOn(view) ? 'on' : ''}" data-view="${view}" data-action="${view === 'ai' ? 'ai-open' : 'nav'}" title="${title}" aria-label="${title}"><svg class="ic"><use href="#${icon}"/></svg>${dot ? '<i class="v5n-dot"></i>' : ''}</button>`;
  nav.innerHTML =
    b('home', 'i-grid', '工作台') +
    b('all', 'i-book', '全部知识') +
    b('inbox', 'i-inbox', '收件箱' + (inboxN ? '（' + inboxN + ' 待整理）' : ''), inboxN > 0) +
    b('graph', 'i-graph', '关键词图谱') +
    b('ai', 'i-sparkle', '智能分析' + (sens ? '（敏感库已禁用）' : ''), sens) +
    b('log', 'i-log', '操作日志') +
    `<button class="v5n-item" data-action="settings" title="设置" aria-label="设置"><svg class="ic"><use href="#i-settings"/></svg></button>`;
  const c = $('#sideCats'), tg = $('#sideTags'), sc = $('#storageCard');
  if (c) c.innerHTML = ''; if (tg) tg.innerHTML = ''; if (sc) sc.innerHTML = '';
}

/* ── 列表栏：分类 / 标签 胶囊筛选（替代旧侧栏入口） ── */
function v5ListChips() {
  const f = $('#listFilters'); if (!f) return;
  const searching = !!state.search.trim();
  if (searching || state.view !== 'all') return;
  const active = activeItems();
  const cats = (typeof CATS !== 'undefined' ? CATS : []).filter(c => active.some(i => i.category === c.name));
  const tc = {}; active.forEach(i => (i.tags || []).forEach(t => { tc[t] = (tc[t] || 0) + 1; }));
  const tags = Object.keys(tc).sort((a, b) => tc[b] - tc[a] || a.localeCompare(b, 'zh')).slice(0, 6);
  let h = '<div class="v5-chips">';
  h += `<button class="v5-chip ${!state.category && !state.tag ? 'on' : ''}" data-action="clearFilter">全部<i>${active.length}</i></button>`;
  h += cats.map(c => `<button class="v5-chip ${state.category === c.name ? 'on' : ''}" data-action="cat" data-cat="${esc(c.name)}">${esc(c.name)}<i>${active.filter(i => i.category === c.name).length}</i></button>`).join('');
  h += tags.map(t => `<button class="v5-chip ${state.tag === t ? 'on' : ''}" data-action="tag" data-tag="${esc(t)}">#${esc(t)}<i>${tc[t]}</i></button>`).join('');
  h += '</div>';
  f.innerHTML += h; f.hidden = false;
}

/* ── 视图切换（含新增 home） ── */
function setView(view) {
  if (view !== 'ai' && state.view === 'ai') exitAi(true);
  state.view = view; state.category = null; state.tag = null; clearSearchUI(); state.detailTab = 'body'; state.onlyWl = false; state.sel = new Set();
  if (view === 'log') { state.logQuery = ''; state.logScope = ''; }
  const ws = $('#workspace');
  ws.classList.toggle('single', view === 'spec');
  ws.classList.toggle('log-mode', view === 'log');
  ws.classList.toggle('graph-mode', view === 'graph');
  ws.classList.toggle('home-mode', view === 'home');
  ws.classList.toggle('note-mode', view === 'note');
  ws.classList.remove('ai-mode');
  const aw = $('#aiWrap'); if (aw) aw.hidden = true;
  if (view === 'graph') {
    graphEnter();
    pushAppLog('graph_view', '打开关键词关系谱：当前关键词「' + GRAPH.kw + '」', { method: 'ui_click', feature: 'graph', silent: true, details: { keyword: GRAPH.kw, scope: GRAPH.scope } });
    renderSidebar(); updateChip(); renderLibBanner(); syncTop();
    return;
  }
  renderAll();
  if (view === 'log') { pushAppLog('log_view', '打开操作日志中心', { method: 'ui_click', feature: 'log', silent: true }); renderLogs(); const lw = $('#logWrap'); if (lw) lw.scrollTop = 0; }
  else if (view === 'spec') { const sp = $('#specWrap'); if (sp) sp.scrollTop = 0; }
  else if (view === 'home') { const hw = $('#homeWrap'); if (hw) hw.scrollTop = 0; }
  else { const dp = $('#detailPane'), ls = $('#listScroll'); if (dp) dp.scrollTop = 0; if (ls) ls.scrollTop = 0; }
}

/* ── 总渲染入口 ── */
function renderAll() {
  v5EnsureChrome();
  v5SyncAiLinked();
  /* v4 的导入/合规入库等代码会直接改 state.view 再调 renderAll：在此统一同步视图 class，避免残留 home-mode */
  const __ws = $('#workspace');
  if (__ws) {
    __ws.classList.toggle('home-mode', state.view === 'home');
    __ws.classList.toggle('ai-mode', state.view === 'ai');
    __ws.classList.toggle('log-mode', state.view === 'log');
    __ws.classList.toggle('graph-mode', state.view === 'graph');
    __ws.classList.toggle('note-mode', state.view === 'note');
    __ws.classList.toggle('single', state.view === 'spec');
  }
  if (state.view === 'home' && (state.search || '').trim()) {
    state.view = 'all';
    const ws = $('#workspace'); if (ws) ws.classList.remove('home-mode');
  }
  renderSidebar(); updateChip(); renderLibBanner();
  if (state.view === 'home') { renderHome(); syncTop(); return; }
  if (state.view === 'log') { renderLogs(); syncTop(); return; }
  if (state.view === 'graph') { renderGraphView(); syncTop(); return; }
  if (state.view === 'ai') { renderAi(); syncTop(); return; }
  if (state.view === 'note') { v5NoteRender(); syncTop(); return; }
  renderList(); v5ListChips(); renderDetail(); syncTop();
}

/* ── 工作台 ── */
function v5SmoothPath(pts) {
  let d = 'M ' + pts[0][0].toFixed(1) + ' ' + pts[0][1].toFixed(1);
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ' C ' + c1x.toFixed(1) + ' ' + c1y.toFixed(1) + ', ' + c2x.toFixed(1) + ' ' + c2y.toFixed(1) + ', ' + p2[0].toFixed(1) + ' ' + p2[1].toFixed(1);
  }
  return d;
}
/* 工作台 · 关键词图谱（标签共现网络；点节点直达该标签的图谱） */
function v5GraphCard() {
  const act = activeItems();
  const tc = {};
  act.forEach(i => (i.tags || []).forEach(t => { const k = String(t).trim(); if (k) tc[k] = (tc[k] || 0) + 1; }));
  const all = Object.keys(tc).sort((a, b) => tc[b] - tc[a] || a.localeCompare(b, 'zh'));
  if (!all.length) {
    return `<div class="hm-card hm-graph-card">
      <div class="hm-card-head"><span class="hm-h">关键词图谱</span><button class="pill" data-action="v5-graph-go">打开图谱 ↗</button></div>
      <div class="hm-gempty">还没有标签。在「全部知识」里给条目打上标签后，这里会显示关键词之间的关联网络。<br><span class="link" data-action="v5-graph-go">打开关键词图谱 →</span></div>
    </div>`;
  }
  const top = all.slice(0, 9);
  const inTop = {}; top.forEach(t => { inTop[t] = 1; });
  /* 共现：同一篇条目里同时出现的标签对 */
  const co = {};
  act.forEach(i => {
    const ts = Array.from(new Set((i.tags || []).map(t => String(t).trim()).filter(t => t && inTop[t])));
    for (let x = 0; x < ts.length; x++) for (let y = x + 1; y < ts.length; y++) {
      const k = ts[x] < ts[y] ? ts[x] + '|' + ts[y] : ts[y] + '|' + ts[x];
      co[k] = (co[k] || 0) + 1;
    }
  });
  const deg = {}; top.forEach(t => { deg[t] = 0; });
  Object.keys(co).forEach(k => { const q = k.split('|'); deg[q[0]] += co[k]; deg[q[1]] += co[k]; });
  const centerName = top.slice().sort((a, b) => deg[b] - deg[a] || tc[b] - tc[a])[0];
  const ordered = [centerName].concat(top.filter(t => t !== centerName));
  const W = 760, H = 244, cx = W / 2, cy = 104, rx = 260, ry = 80;
  const maxN = tc[top[0]] || 1;
  const nodes = ordered.map((t, i) => {
    if (i === 0) return { name: t, n: tc[t], x: cx, y: cy, center: true, r: 0 };
    const m = ordered.length - 1;
    const ang = -Math.PI / 2 + (i - 1) * (2 * Math.PI / m);
    return { name: t, n: tc[t], x: cx + rx * Math.cos(ang), y: cy + ry * Math.sin(ang), center: false, r: 7 + 8 * (tc[t] / maxN) };
  });
  const pos = {}; nodes.forEach(n => { pos[n.name] = n; });
  const pairs = Object.keys(co).sort((a, b) => co[b] - co[a]);
  let edges = '';
  pairs.forEach(k => {
    const q = k.split('|'), a = pos[q[0]], b = pos[q[1]]; if (!a || !b) return;
    const isC = a.center || b.center;
    const w = isC ? 1.3 + Math.min(2.4, co[k] * 0.8) : 1 + Math.min(1.6, co[k] * 0.5);
    edges += '<line x1="' + a.x.toFixed(1) + '" y1="' + a.y.toFixed(1) + '" x2="' + b.x.toFixed(1) + '" y2="' + b.y.toFixed(1) + '" stroke="' + (isC ? 'rgba(20,21,24,.26)' : 'rgba(20,21,24,.11)') + '" stroke-width="' + w.toFixed(1) + '" stroke-linecap="round"/>';
  });
  const hot = ordered.slice(1).sort((a, b) => tc[b] - tc[a])[0];
  let svgNodes = '';
  nodes.forEach(nd => {
    const nm = esc(nd.name);
    if (nd.center) {
      const w = Math.max(70, nd.name.length * 14 + 36);
      svgNodes += '<g class="hm-gnode is-center" data-action="v5-graph-go" data-tag="' + nm + '"><title>#' + nm + ' · ' + nd.n + ' 篇条目 · 点击打开图谱</title>'
        + '<rect x="' + (cx - w / 2).toFixed(1) + '" y="' + (cy - 19).toFixed(1) + '" width="' + w + '" height="38" rx="19" fill="url(#v5gg)"/>'
        + '<text x="' + cx + '" y="' + (cy + 4.5).toFixed(1) + '" text-anchor="middle" font-size="13" font-weight="700" fill="#fff">#' + nm + '</text></g>';
      return;
    }
    const isHot = nd.name === hot;
    let lx = nd.x, ly = nd.y + 4, anchor = 'middle';
    if (nd.x > cx + 40) { lx = nd.x + nd.r + 7; anchor = 'start'; }
    else if (nd.x < cx - 40) { lx = nd.x - nd.r - 7; anchor = 'end'; }
    else { ly = nd.y < cy ? nd.y - nd.r - 7 : nd.y + nd.r + 16; }
    svgNodes += '<g class="hm-gnode" data-action="v5-graph-go" data-tag="' + nm + '"><title>#' + nm + ' · ' + nd.n + ' 篇条目 · 点击打开图谱</title>'
      + '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + nd.r.toFixed(1) + '" fill="' + (isHot ? '#141518' : '#fff') + '" stroke="#141518" stroke-width="1.6"/>'
      + (isHot ? '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + (nd.r * 0.36).toFixed(1) + '" fill="#fff" pointer-events="none"/>' : '')
      + '<text x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="' + anchor + '" font-size="11.5" font-weight="600" fill="#3A3D45">#' + nm + '</text></g>';
  });
  const svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="font-family:inherit" role="img" aria-label="关键词图谱：' + esc(ordered.slice(0, 5).map(t => '#' + t).join('、')) + '">'
    + '<defs><linearGradient id="v5gg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E3BC6A"/><stop offset=".5" stop-color="#C08C46"/><stop offset="1" stop-color="#7A4A22"/></linearGradient></defs>'
    + edges + svgNodes + '</svg>';
  const more = all.length > top.length ? ' · 仅展示前 ' + top.length + ' 个' : '';
  return `<div class="hm-card hm-graph-card">
    <div class="hm-card-head"><span class="hm-h">关键词图谱</span><button class="pill hm-graph-open" data-action="v5-graph-go" title="打开完整的关键词关系谱">打开图谱 ↗</button></div>
    <div class="hm-net">${svg}</div>
    <div class="hm-gfoot"><span>共 ${all.length} 个标签 · ${pairs.length} 组共现${more}</span><span>点节点可直达该标签的图谱</span></div>
  </div>`;
}

function renderHome() {
  const box = $('#homeWrap'); if (!box) return;
  const ws = $('#workspace'); if (ws && !ws.classList.contains('home-mode')) ws.classList.add('home-mode');
  const st = v5Stats();
  const act = activeItems();
  const lib = curLib();
  const allSens = LIBRARIES.some(l => l.mode === 'sensitive');
  const aiReady = AI.on && AI.connected;
  const aiSens = isSensitive();

  /* 最近更新 4 条 */
  const recent = act.slice().sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || ''))).slice(0, 4);
  const rowsHtml = recent.length ? recent.map(it => {
    const T = TYPES[it.type] || TYPES.md;
    return `<button class="hm-row" data-action="v5-open" data-id="${it.id}">
      <span class="type-ic"><svg class="ic"><use href="#${T.icon}"/></svg></span>
      <span class="hm-row-t">${esc(it.title)}</span>
      <span class="li-tag">${T.label}</span>
      <span class="hm-row-d">${shortDate(it.updatedAt)}</span>
    </button>`;
  }).join('') : '<div class="hm-row" style="color:#8E939C">还没有条目，点左下角「＋」导入第一条资料</div>';

  /* 条目类型分布（真实计数，前 4） */
  const tcount = {};
  act.forEach(i => { const k = i.type || 'md'; tcount[k] = (tcount[k] || 0) + 1; });
  const tlist = Object.keys(tcount).sort((a, b) => tcount[b] - tcount[a]).slice(0, 4);
  const tmax = tlist.length ? tcount[tlist[0]] : 1;
  const typeRows = tlist.map((t, i) => {
    const name = (TYPES[t] || TYPES.md).label;
    return `<div class="hm-type-row"><span class="hm-type-name">${esc(name)}</span><span class="hm-bar"><i style="width:${Math.max(8, Math.round(tcount[t] / tmax * 100))}%"></i></span><span class="hm-type-n">${tcount[t]}</span></div>`;
  }).join('') || '<div class="list-hint">暂无条目</div>';

  /* 总结覆盖率环形 */
  const R = 50, C = 2 * Math.PI * R, dash = (C * Math.min(100, st.cov) / 100).toFixed(1);

  box.innerHTML = `
  <div class="hm-grid">
    <div class="hm-main">
      <div class="hm-stats">
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">条目总数</span><span class="hm-more">···</span></div>
          <div class="hm-num">${st.total.toLocaleString()}</div>
          <div class="hm-sub">${allSens ? '其中 ' + st.sensN + ' 条属于敏感库' : '当前库 · ' + esc(lib.name)}</div>
          <div class="hm-actions">
            <button class="btn-black" data-action="import"><svg class="ic"><use href="#i-plus"/></svg>导入资料</button>
            <button class="btn-line" data-action="nav" data-view="all">查看全部</button>
          </div>
        </div>
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">待复核总结</span><span class="hm-more">···</span></div>
          <div class="hm-num">${st.pendingN}</div>
          <div class="hm-sub">草稿 ${st.draft} · 已过期 ${st.stale} · 已确认 ${st.confN}</div>
          <div class="hm-actions">
            <button class="btn-black" data-action="v5-go-review">去处理</button>
            <button class="btn-line" data-action="nav" data-view="all">全部条目</button>
          </div>
        </div>
        <div class="hm-stat">
          <div class="hm-stat-top"><span class="hm-k">白名单条目</span><span class="hm-more">···</span></div>
          <div class="hm-num">${st.wlActive}</div>
          <div class="hm-sub">生效中 ${st.wlActive} · 已失效或待复核 ${st.wlOther}</div>
          <div class="hm-actions">
            <button class="btn-black" data-action="v5-go-wl">管理</button>
            <button class="btn-line" data-action="nav" data-view="log">日志</button>
          </div>
        </div>
      </div>

      <div class="hm-card hm-recent">
        <div class="hm-card-head"><span class="hm-h">最近更新</span><span class="pill" title="按更新时间倒序">排序 ▾</span></div>
        ${rowsHtml}
      </div>
    </div>

    <aside class="hm-side">
      <div class="hm-side-head"><span class="hm-k">知识库概况</span><span class="hm-more">···</span></div>
      <div class="hm-black">
        <div>
          <div class="hm-big">${st.cov}%</div>
          <div class="hm-bsub">已生成总结</div>
          <small>${st.withSumN} / ${st.total} 篇</small>
        </div>
        <svg class="hm-ring" viewBox="0 0 120 120" aria-hidden="true">
          <defs>
            <linearGradient id="v5gold" x1="0" y1="1" x2="1" y2="0">
              <stop offset="0" stop-color="#7A4A22"/><stop offset=".55" stop-color="#B98A45"/><stop offset="1" stop-color="#DDB358"/>
            </linearGradient>
          </defs>
          <circle class="trk" cx="60" cy="60" r="${R}"/>
          <circle class="arc" cx="60" cy="60" r="${R}" stroke-dasharray="${dash} ${C.toFixed(1)}" transform="rotate(-90 60 60)"/>
        </svg>
      </div>

      <div class="hm-card hm-ai">
        <div class="hm-card-head"><span class="hm-h">智能分析</span><span class="hm-more">···</span></div>
        ${aiSens ? `
        <div class="hm-ai-box is-off">
          <svg class="ic"><use href="#i-shield"/></svg>
          <input type="text" disabled placeholder="敏感库已禁用外部引擎">
        </div>
        <div class="hm-ai-go is-off"><svg class="ic"><use href="#i-sparkle"/></svg>敏感库 · 禁止出网</div>
        <div class="hm-ai-note">当前为敏感库「${esc(lib.name)}」：本地搜索、阅读、E0/E1 总结、图谱与备份不受影响。<br><span class="link" data-action="lib-policy">查看库策略 →</span></div>` : `
        <div class="hm-ai-box">
          <svg class="ic"><use href="#i-search"/></svg>
          <input id="homeAiInput" type="text" autocomplete="off" spellcheck="false" placeholder="问问你的知识库，或粘贴链接…">
          <span class="hm-chip-tag">深度</span>
        </div>
        <div class="hm-ai-sugs">
          <button class="hm-sug" data-action="ai-ask" data-q="Seedream 还是 Midjourney？">Seedream 还是 Midjourney？</button>
          <button class="hm-sug" data-action="ai-ask" data-q="精修验收标准有哪些">精修验收标准有哪些</button>
        </div>
        <button class="btn-black hm-ai-go" data-action="v5-ai-run"><svg class="ic"><use href="#i-sparkle"/></svg>开始分析</button>
        ${aiReady
      ? `<div class="hm-ai-note">${esc(v5AiProvName())} 已连接 · 仅白名单可出网</div>`
      : `<div class="hm-ai-note link" data-action="settings" title="打开设置 → AI 大模型接入">${esc(v5AiProvName())} 未连接 · 点击去设置 / 连接测试</div>`}
        ${V5.note ? `<button class="hm-note-link" type="button" data-v5act="note-reopen"><svg class="ic"><use href="#i-note"/></svg><span>最近生成：图文知识笔记《${esc(clamp(V5.note.title, 16))}》· ${V5.note.pages.length} 页</span></button>` : ''}`}
      </div>

      <div class="hm-card hm-types">
        <div class="hm-card-head"><span class="hm-h">条目类型分布</span><span class="hm-more">···</span></div>
        ${typeRows}
      </div>
    </aside>
  </div>`;
}

/* ── v5 交互（新增 action 用 capture 先行处理） ── */
function v5OpenItem(id) {
  const it = ITEMS.find(i => i.id === id); if (!it) return;
  setView('all'); openItem(id);
}
function v5GoReview() {
  const it = activeItems().find(i => i.sum && (i.sum.status === 'draft' || i.sum.status === 'stale'));
  if (!it) { toast('当前库没有待复核的总结'); return; }
  setView('all'); openItem(it.id);
}
function v5HomeAiRun() {
  const inp = $('#homeAiInput'); const q = ((inp && inp.value) || '').trim();
  if (!q) { toast('先输入你想问的问题，或点下面的建议问题'); if (inp) inp.focus(); return; }
  const li = v5LinkInput(q);
  if (li) { v5LinkStart(li); return; }
  const gs = $('#gsearch'); if (gs) gs.value = q;
  const gc = $('#gclear'); if (gc) gc.hidden = false;
  if (state.view !== 'ai') enterAiMode();
  aiBegin(q);
}

function v5OpenGraph(tag) {
  if (tag) {
    const kw = '#' + tag;
    GRAPH.inited = true;
    GRAPH.seen = GRAPH.seen || new Set();
    GRAPH.seen.add(kw.toLowerCase());
    graphRun(kw, 'all', { raw: kw, silentRun: true });
  }
  setView('graph');
}

function initV5() {
  v5EnsureChrome();
  if (typeof v5ImpEnsureDom === 'function') v5ImpEnsureDom();
  /* 导入 / 合规弹窗：只允许右上角 × 与底部取消按钮关闭；点遮罩、Esc、Ctrl/⌘+K → 窗口抖动 5 秒警示 */
  document.addEventListener('mousedown', function (e) {
    const bd = $('#backdrop');
    if (bd && !bd.hidden && e.target === bd && v5ModalGuardOn()) {
      e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
      v5ModalGuardWarn();
    }
  }, true);
  document.addEventListener('click', function (e) {
    const bd = $('#backdrop');
    if (bd && !bd.hidden && e.target === bd && v5ModalGuardOn()) {
      e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (!v5ModalGuardOn()) return;
    const k = String(e.key || '').toLowerCase();
    if (k === 'escape' || ((e.ctrlKey || e.metaKey) && k === 'k')) {
      e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
      v5ModalGuardWarn();
    }
  }, true);
  document.addEventListener('click', function (e) {
    const t = e.target;
    /* 打开设置时若来自 AI 入口（工作台「未连接」提示 / 智能分析页），滚动到 AI 接入区 */
    const setTrig = t && t.closest ? t.closest('[data-action="settings"], [data-action="ai-goset"]') : null;
    if (setTrig) V5.aiFocus = true;
    /* 网页结构规则库：新结构确认弹窗 / 规则库入口与规则管理 */
    const stBtn = t && t.closest ? t.closest('[data-v5struct]') : null;
    if (stBtn) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5StructAct(stBtn.dataset.v5struct, stBtn); return; }
    const rulesBtn = t && t.closest ? t.closest('#btnStructRules') : null;
    if (rulesBtn) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5StructOpenRules(); return; }
    /* 导入资料 · 网页链接：抓取正文 / 检查并导入 / 示例与重新检测（先行拦截旧实现） */
    const impAct = t && t.closest ? t.closest('[data-v5imp]') : null;
    if (impAct) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5ImpAct(impAct.dataset.v5imp, impAct); return; }
    const fetchBtn = t && t.closest ? t.closest('#btnFetch') : null;
    if (fetchBtn) { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5ImpFetchClick(); return; }
    const impGo = t && t.closest ? t.closest('#btnDoImport') : null;
    if (impGo && state.importTab === 'url') { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); v5ImpDoImport(); return; }
    /* 外链弹窗主按钮（出站确认卡） + 设置里 AI 接入区的自管控件 */
    const va = t && t.closest ? t.closest('[data-v5act]') : null;
    if (va) {
      const act = va.dataset.v5act;
      if (act === 'link-gate-ok') { e.preventDefault(); e.stopPropagation(); v5LinkGateOk(); }
      else if (act.indexOf('ai-') === 0) { e.preventDefault(); e.stopPropagation(); v5AiAct(act, va); }
      else if (act.indexOf('note-') === 0) { e.preventDefault(); e.stopPropagation(); v5NoteAct(act, va); }
      return;
    }
    /* 顶栏「智能分析」按钮：输入框里是链接时改为「抓取入库」 */
    const aiBtn = t && t.closest ? t.closest('#btnAi') : null;
    if (aiBtn && state.view !== 'ai') {
      const info = v5LinkInput(($('#gsearch') || {}).value || '');
      if (info) { e.preventDefault(); e.stopPropagation(); v5LinkStart(info); return; }
    }
    const el = t && t.closest ? t.closest('[data-action]') : null; if (!el) return;
    const a = el.dataset.action;
    if (a === 'v5-open') { e.preventDefault(); e.stopPropagation(); v5OpenItem(el.dataset.id); }
    else if (a === 'v5-go-review') { e.preventDefault(); e.stopPropagation(); v5GoReview(); }
    else if (a === 'v5-go-wl') { e.preventDefault(); e.stopPropagation(); setView('all'); state.onlyWl = true; renderAll(); }
    else if (a === 'v5-ai-run') { e.preventDefault(); e.stopPropagation(); v5HomeAiRun(); }
    else if (a === 'v5-graph-go') { e.preventDefault(); e.stopPropagation(); v5OpenGraph(el.dataset.tag || ''); }
  }, true);
  /* 顶栏搜索框：输入的是链接时不当搜索词，保持当前视图并提示「抓取入库」 */
  document.addEventListener('input', function (e) {
    const t = e.target;
    if (!t || t.id !== 'gsearch' || state.view === 'ai') return;
    if (v5LinkInput(t.value)) {
      e.stopImmediatePropagation();
      if (state.search) { state.search = ''; renderAll(); }
      else { const gc = $('#gclear'); if (gc) gc.hidden = false; updateChip(); syncTop(); }
      v5SyncLinkUI();
      return;
    }
    setTimeout(v5SyncLinkUI, 0);
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || e.isComposing || !e.target || e.target.id !== 'gsearch' || state.view === 'ai') return;
    const info = v5LinkInput(e.target.value);
    if (!info) return;
    e.preventDefault(); e.stopImmediatePropagation();
    v5LinkStart(info);
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target && e.target.id === 'homeAiInput') { e.preventDefault(); e.stopPropagation(); v5HomeAiRun(); }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target && e.target.id === 'impUrl') { e.preventDefault(); e.stopPropagation(); v5ImpFetchClick(); }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (state.modal) return;
    const lb = $('#noteLight');
    if (lb && !lb.hidden) { if (e.key === 'Escape') { lb.hidden = true; e.preventDefault(); } return; }
    if (state.view !== 'note' || !V5.note) return;
    const tag = (e.target && e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); v5NoteAct('note-prev', null); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); v5NoteAct('note-next', null); }
  });
  /* 设置 · AI 接入：接口地址输入时实时更新「实际请求」预览与所选服务商 */
  document.addEventListener('input', function (e) {
    const t = e.target;
    if (!t || t.id !== 'aiBase') return;
    v5AiSyncPeek();
    v5AiSyncProvChips();
  });

  state.view = 'home';
  const ws = $('#workspace');
  if (ws) {
    ws.classList.remove('single', 'log-mode', 'graph-mode', 'ai-mode');
    ws.classList.add('home-mode');
  }
  renderAll();
}

/* ═══════════════════════════════════════════════════════════════
   外链识别与入库（顶栏搜索框 / 智能分析输入框 粘贴链接）
   链接 → 出站确认（总开关关闭时）→ 抓取分析（原型为示例解析）→
   生成条目草案 → 16 项合规检查 → 重构预览 → 确认入库
   ═══════════════════════════════════════════════════════════════ */
const V5_ALL_MODALS = ['import', 'context', 'settings', 'tags', 'compliance', 'backup', 'wl', 'confirm', 'egress', 'linkgate', 'linkrun', 'struct'];
/* ── 导入 / 合规弹窗关闭防护：仅右上角 × 与底部取消可关闭 ───────── */
const V5_GUARD_MODALS = {
  import: '请点击右上角 × 或底部「取消」关闭窗口',
  compliance: '请点击右上角 × 或底部「取消导入」关闭窗口'
};
let v5GuardShakeTimer = null, v5GuardTipTimer = null;
function v5ModalGuardOn() { return !!(state.modal && V5_GUARD_MODALS[state.modal]); }
function v5ModalGuardClear() {
  ['import', 'compliance'].forEach(function (m) { const el = $('#modal-' + m); if (el) el.classList.remove('v5-guard-shake'); });
  const tip = $('#v5GuardTip'); if (tip) tip.classList.remove('on');
  clearTimeout(v5GuardShakeTimer); clearTimeout(v5GuardTipTimer);
}
function v5ModalGuardWarn() {
  if (!v5ModalGuardOn()) return;
  const el = $('#modal-' + state.modal); if (!el) return;
  el.classList.remove('v5-guard-shake');
  void el.offsetWidth;
  el.classList.add('v5-guard-shake');
  clearTimeout(v5GuardShakeTimer);
  v5GuardShakeTimer = setTimeout(function () { el.classList.remove('v5-guard-shake'); }, 5000);
  let tip = $('#v5GuardTip');
  if (!tip) {
    tip = document.createElement('div'); tip.id = 'v5GuardTip'; tip.className = 'v5-guard-tip'; tip.setAttribute('role', 'alert');
    const bd = $('#backdrop'); if (bd) bd.appendChild(tip);
  }
  tip.innerHTML = '<svg class="ic"><use href="#i-shield"/></svg><span></span>';
  tip.querySelector('span').textContent = V5_GUARD_MODALS[state.modal];
  tip.classList.add('on');
  clearTimeout(v5GuardTipTimer);
  v5GuardTipTimer = setTimeout(function () { tip.classList.remove('on'); }, 5000);
}
/* 关闭弹窗时清理残余抖动与警示 */
const V5_baseCloseModal = closeModal;
closeModal = function () {
  v5ModalGuardClear();
  const was = state.modal;
  const r = V5_baseCloseModal.apply(this, arguments);
  if (typeof v5StructModalClosed === 'function') v5StructModalClosed(was);
  return r;
};
const V5_SITES = [
  { id: 'wechat', re: /(^|\.)mp\.weixin\.qq\.com$/i, kind: '图文文章', site: '微信公众号', tag: '公众号', fallback: '把知识管成第二大脑：一套能长期坚持的本地知识库方法' },
  { id: 'zhihu', re: /(^|\.)zhihu\.com$/i, kind: '图文文章', site: '知乎专栏', tag: '知乎', fallback: '为什么建议你建一个本地知识库：从收藏到复用的完整思路' },
  { id: 'xhs', re: /(^|\.)(xiaohongshu\.com|xhslink\.com)$/i, kind: '图文笔记', site: '小红书', tag: '小红书', fallback: '从参考到首稿：6 张产品海报的视觉拆解' },
  { id: 'video', re: /(^|\.)(bilibili\.com|bilibili\.tv|youtube\.com|youtu\.be|v\.qq\.com|iqiyi\.com|douyin\.com)$/i, kind: '视频页', site: '视频平台', tag: '视频', fallback: '视频笔记：搭建个人知识库的 5 个关键步骤' },
  { id: 'code', re: /(^|\.)(github\.com|gitee\.com|gitlab\.com)$/i, kind: '代码仓库', site: '代码托管', tag: '开源', fallback: '开源项目 README 与快速上手' },
  { id: 'docs', re: /(^|\.)(docs\.qq\.com|feishu\.cn|yuque\.com|notion\.so|wikipedia\.org)$/i, kind: '在线文档', site: '在线文档', tag: '文档', fallback: '在线文档：要点摘录与结构整理' }
];
const V5_LINK_PH = '搜索标题、正文或标签…  粘贴链接，或「链接 + 生成知识笔记」';

function v5PrivateHost(h) {
  h = String(h || '').toLowerCase();
  if (h === 'localhost' || /\.(local|lan|internal|localhost)$/.test(h)) return true;
  if (/^(127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(h)) return true;
  const m = h.match(/^172\.(\d{1,2})\./); if (m && +m[1] >= 16 && +m[1] <= 31) return true;
  return false;
}
/* 只把"像链接的整段输入"当链接：http(s) URL 或 域名/路径；搜索词、句子、中文都不算 */
function v5UrlInfo(raw) {
  let s = String(raw || '').trim();
  if (!s || s.length > 2048 || /\s/.test(s) || /[\u4e00-\u9fff]/.test(s)) return null;
  s = s.replace(/[。，、；：！？）】》」』]+$/g, '');
  if (!s) return null;
  let cand = s;
  if (!/^[a-z][a-z0-9+.\-]*:\/\//i.test(cand)) {
    if (/^[a-z][a-z0-9+.\-]*:/i.test(cand)) return null;          /* mailto: / javascript: / tel: … 一律不算 */
    if (!/^([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?([\/?#]|$)/i.test(cand) && !/^(\d{1,3}\.){3}\d{1,3}(:\d+)?([\/?#]|$)/.test(cand)) return null;
    cand = 'https://' + cand;
  }
  let u; try { u = new URL(cand); } catch (e) { return null; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  const h = u.hostname.toLowerCase();
  const isDomain = /^([a-z0-9-]+\.)+[a-z]{2,}$/i.test(h);
  const isIp = /^(\d{1,3}\.){3}\d{1,3}$/.test(h);
  if (!isDomain && !isIp) return null;
  if (isIp && h.split('.').some(x => +x > 255)) return null;
  return { raw: s, url: u.href, host: h.replace(/^www\./, ''), fullHost: h, path: u.pathname || '/', isPrivate: v5PrivateHost(h) };
}

/* ── 链接 + 指令：整段是链接，或「http(s) 链接 + 一句指令」 ── */
const V5_NOTE_INTENT_RE = /知识笔记|笔记|图文|详细说明|拆解|海报|长图|版式|图文并茂/i;
function v5NoteIntent(text) { return V5_NOTE_INTENT_RE.test(String(text || '')); }
function v5LinkInput(raw) {
  const s = String(raw || '').trim();
  if (!s || s.length > 2400) return null;
  const whole = v5UrlInfo(s);
  if (whole) { whole.instruction = ''; whole.mode = 'entry'; return whole; }
  /* 只有「显式 http(s):// 链接 + 空白 + 指令」才拆成链接与指令（裸域名 + 文字仍按搜索处理） */
  const m = s.match(/^(https?:\/\/\S+)\s+([\s\S]{1,400})$/i);
  if (!m) return null;
  const info = v5UrlInfo(m[1]);
  if (!info) return null;
  const ins = m[2].trim();
  if (!ins) return null;
  info.raw = s;
  info.instruction = ins;
  info.mode = v5NoteIntent(ins) ? 'note' : 'entry';
  return info;
}

/* 站点 / 页面类型 / 标题 / 标签 推断（示例解析器） */
function v5LinkMeta(info) {
  const fullHost = info.fullHost;
  const hit = V5_SITES.find(x => x.re.test(fullHost)) || null;
  const segs = info.path.split('/').filter(Boolean);
  let lastRaw = segs.length ? segs[segs.length - 1] : '';
  try { lastRaw = decodeURIComponent(lastRaw); } catch (e) { /* 保留原样 */ }
  const ext = (lastRaw.match(/\.([a-z0-9]{2,5})$/i) || ['', ''])[1].toLowerCase();
  const isDoc = ['pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx'].indexOf(ext) >= 0;
  const slug = lastRaw.replace(/\.(html?|php|aspx?|jsp|md|txt|pdf|docx?|pptx?|xlsx?)$/i, '').replace(/[-_+]+/g, ' ').replace(/\s+/g, ' ').trim();
  const slugLen = Array.from(slug).length;
  const compact = slug.replace(/\s/g, '');
  const junk = /^(index|home|article|articles|post|posts|p|v|video|videos|detail|details|news|read|watch|s|share|content|page|item|a|u|b|blog|login|signin)$/i;
  const idLike = /^([a-z]{0,2}\d{4,}[a-z0-9]*|[0-9a-f]{12,}|BV[0-9A-Za-z]{8,})$/i.test(compact) || /^\d+$/.test(compact);
  const slugOK = slugLen >= 3 && slugLen <= 40 && !junk.test(compact) && !idLike;
  let brand = (info.host || fullHost).split('.')[0] || 'web';
  brand = brand.charAt(0).toUpperCase() + brand.slice(1);
  const site = hit ? hit.site : brand;
  const kind = hit ? hit.kind : (isDoc ? '文档 / PDF' : '图文文章');
  let title = '';
  if (hit && hit.id === 'code') {
    const repo = segs.length >= 2 ? segs[segs.length - 2] + '/' + lastRaw.replace(/\.git$/i, '') : '';
    title = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo) ? repo + '：README 与快速上手' : hit.fallback;
  } else if (hit && hit.id === 'video') {
    title = hit.fallback;
  } else if (slugOK) {
    title = slug.replace(/[a-z][a-z0-9']*/g, w => w.charAt(0).toUpperCase() + w.slice(1));
  } else if (hit) {
    title = hit.fallback;
  } else if (isDoc) {
    title = '文档：' + (slug || lastRaw || info.host);
  } else {
    title = site + ' 精选文章：把资料变成可复用的知识';
  }
  title = clamp(title, 44);
  const tags = ['外链剪藏', hit ? hit.tag : '网页'].filter((v, i, a) => a.indexOf(v) === i);
  return { id: hit ? hit.id : 'web', kind, site, title, core: title, tags };
}

/* 由链接内容生成的知识库条目草案（原型不联网：正文为示例解析结果，走真实合规流水线） */
function v5LinkDraft(info, meta) {
  const now = fmtNow();
  const lines = [
    '# ' + meta.title,
    '',
    '登录 | 注册 | 分享到：微信 微博',
    '',
    '> 来源：' + info.url + '  ',
    '> 站点：' + meta.site + '（' + info.host + '） · 抓取时间：' + now + '  ',
    '',
    '## 一、内容讲了什么',
    '',
    '这篇来自' + meta.site + '的' + meta.kind + '围绕「' + meta.core + '」展开，讨论的是同一件事：收藏不等于知识，能被再次找到、直接拿来用的资料才算知识。原文把过程拆成「收进来 → 理清楚 → 用得上」三段，并给出一套可以在本机长期执行的整理流程。  ',
    '',
    '## 二、核心观点',
    '',
    '1. **先收拢，再整理**：资料进来时只做最轻的归类，不急着打满标签；等真正要用的时候再补结构，维护成本最低。',
    '2. **一篇只讲一件事**：每条笔记聚焦一个主题，标题直接写结论，正文用小节和要点展开，方便日后检索与引用。',
    '3. **出处比结论更重要**：保留原文链接、站点与抓取时间；结论会过时，出处能让你随时回到源头核对。',
    '',
    '## 三、原文要点摘录',
    '',
    '原文建议把「读过的」与「要用的」分开管理：读过的资料统一放进剪藏区，按周清理；确定会反复使用的，再整理成正式条目，写清适用场景与执行步骤。这样一来，库里的每一条都能回答「它解决什么问题」，而不是一堆再也想不起来的链接。',
    '',
    '> 信息只有在被写下、被组织、被再次调用之后，才会变成你自己的东西。',
    '',
    '## 四、可以怎么用',
    '',
    '- 看到值得留下的内容先整页收进来，保留来源链接，不急着分类。',
    '- 每周固定一次整理：把本周收进来的资料合并、拆分或补上标签。',
    '- 只把确定会反复使用的资料升级为正式条目，并写清适用场景与步骤。',
    '',
    '## 五、出处与说明',
    '',
    '原文发布于' + meta.site + '（' + info.host + '）。本条目由归墟在抓取时自动抽取正文、去除导航与页脚等页面噪声后生成，正文为要点整理而非全文转载；建议在确认前对照原文核对数字与结论。',
    '',
    '扫码关注公众号，获取更多更新',
    '版权所有 © 2026 ' + meta.site
  ];
  return {
    type: 'web', kind: 'url', ext: 'html',
    label: (info.host + info.path).slice(0, 48),
    title: meta.title, body: lines.join('\n'),
    tags: meta.tags.slice(), category: '阅读剪藏', summaryOn: true, hasSummary: false
  };
}

/* ── 顶栏链接态：标记 + 按钮文案 ── */
function v5SyncLinkUI() {
  const box = $('#gsearchBox'), inp = $('#gsearch'), btn = $('#btnAi'), tx = btn && btn.querySelector('.ai-btn-tx');
  if (!box || !inp || !btn) return;
  const inAi = state.view === 'ai';
  const info = inAi ? null : v5LinkInput(inp.value);
  const sens = isSensitive();
  const note = !!(info && info.mode === 'note');
  box.classList.toggle('link-mode', !!info);
  box.classList.toggle('link-sens', !!info && sens);
  box.classList.toggle('link-note', !!info && note && !sens);
  /* 搜索图标 ↔ 链接图标（不额外占输入框宽度） */
  const first = box.firstElementChild;
  const useEl = first && first.tagName && first.tagName.toLowerCase() === 'svg' ? first.querySelector('use') : null;
  if (useEl) useEl.setAttribute('href', info ? '#i-link' : '#i-search');
  if (info) {
    if (tx) tx.textContent = sens ? '禁止抓取' : (note ? '生成笔记' : '抓取入库');
    btn.title = sens ? '敏感库禁止出网抓取：点击查看库策略'
      : (note ? '已识别为「链接 + 指令」：抓取后生成多页图文知识笔记（PDF / 可交互 HTML / 版式总览 / 封面预览）'
        : '识别为链接：抓取分析页面内容，按 16 项合规规则生成知识库条目；加一句「生成知识笔记」可产出图文笔记');
  } else if (!inAi) {
    if (tx && tx.textContent !== '智能分析') tx.textContent = '智能分析';
    if (inp.placeholder !== V5_LINK_PH) inp.placeholder = V5_LINK_PH;
  }
}

/* ── 弹窗管理（v5 自有弹窗不受 v4 openModal 的固定名单约束） ── */
function v5EnsureLinkModals() {
  const bd = $('#backdrop'); if (!bd) return;
  if (!$('#modal-linkgate')) {
    const g = document.createElement('div');
    g.className = 'modal sm'; g.id = 'modal-linkgate'; g.hidden = true;
    g.setAttribute('role', 'dialog'); g.setAttribute('aria-modal', 'true');
    g.innerHTML = '<div class="modal-head"><div><div class="modal-title" id="lgTitle">抓取链接并生成知识库条目</div><div class="modal-sub" id="lgSub">出站网络请求当前为关闭状态 · 需要你确认后才访问外部页面</div></div><button class="icon-btn" data-close title="关闭"><svg class="ic"><use href="#i-close"/></svg></button></div>'
      + '<div class="modal-body" id="lgBody"></div>'
      + '<div class="modal-foot"><span class="hint">抓取与入库全程记入软件日志</span><div class="acts"><button class="btn btn-ghost" data-close>取消</button><button class="btn btn-primary" data-v5act="link-gate-ok">开启出站并抓取</button></div></div>';
    bd.appendChild(g);
  }
  if (!$('#modal-linkrun')) {
    const m = document.createElement('div');
    m.className = 'modal sm'; m.id = 'modal-linkrun'; m.hidden = true;
    m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true');
    m.innerHTML = '<div class="modal-head"><div><div class="modal-title" id="lkTitle">正在分析链接内容</div><div class="modal-sub" id="lkSub">抓取 → 抽取正文 → 生成条目草案 → 合规检查（16 项）</div></div><button class="icon-btn" data-close title="取消"><svg class="ic"><use href="#i-close"/></svg></button></div>'
      + '<div class="modal-body"><div id="lkTarget"></div><div class="lk-prog"><i id="lkBar"></i></div><ol class="lk-steps" id="lkSteps"></ol><div class="lk-note" id="lkNote"></div></div>'
      + '<div class="modal-foot"><span class="hint" id="lkHint">原型演示不发起真实网络请求，内容为内置示例解析结果</span><div class="acts"><button class="btn btn-ghost" data-close>取消</button></div></div>';
    bd.appendChild(m);
  }
}
function v5HideMyModals() {
  ['linkgate', 'linkrun'].forEach(m => { const el = $('#modal-' + m); if (el) el.hidden = true; });
  if (state.modal === 'linkgate' || state.modal === 'linkrun') state.modal = null;
}
function v5ShowModal(name) {
  V5_ALL_MODALS.forEach(m => { const el = $('#modal-' + m); if (el) el.hidden = (m !== name); });
  $('#backdrop').hidden = false;
  state.modal = name;
}

/* ── 入口：识别 → 拦截（敏感库 / 内网）→ 出站确认（总开关关闭时）→ 抓取 ── */
function v5LinkStart(raw) {
  const info = typeof raw === 'string' ? v5UrlInfo(raw) : raw;
  if (!info) return;
  if (isSensitive()) {
    const lib = curLib();
    toast('敏感库「' + lib.name + '」禁止出网抓取：链接不会被访问；请切到通用库，或改用剪贴板 / 本地文件导入');
    pushAppLog('egress_blocked', '拒绝出站抓取：敏感库「' + lib.name + '」· 目标主机 ' + info.host + '（未访问）', { feature: 'ai', silent: true, details: { purpose: 'web_fetch', code: 'library_sensitive', host: info.host } });
    AI.stage = 'sensitive'; enterAiMode(); renderAll();
    return;
  }
  if (info.isPrivate) {
    toast('出于安全与合规，内网 / 本机地址不抓取：' + info.host);
    return;
  }
  if (!AI.on) { v5ShowLinkGate(info); return; }
  v5LinkFetch(info);
}

function v5ShowLinkGate(info) {
  v5EnsureLinkModals();
  V5.pendingLink = info;
  const body = $('#lgBody'); if (!body) return;
  const isNote = info.mode === 'note';
  const isImp = info.mode === 'import';
  const gt = $('#lgTitle'); if (gt) gt.textContent = isImp ? '抓取网页并自动排版入库' : (isNote ? '抓取链接并生成图文知识笔记' : '抓取链接并生成知识库条目');
  body.innerHTML = '<div class="lk-target"><span class="lk-ic"><svg class="ic"><use href="#i-link"/></svg></span><div class="lk-tx"><b>' + esc(info.host) + '</b><span>' + esc(info.instruction || info.url) + '</span></div></div>'
    + (isImp ? '<div class="lk-rules"><li style="list-style:none"><div><b>自动检测并排版：图 / 文 / 视频 / 代码 / PDF / Word / Excel / PPT</b><span>抽取页面正文、配图、视频字幕、代码块与文档附件，统一排版为 Markdown + YAML 元信息的知识库文件。</span></div></li></div>' : '')
    + (isNote ? '<div class="lk-rules"><li style="list-style:none"><div><b>将生成：图文知识笔记（多页）</b><span>包含封面、核心分析、逐页拆解与方法清单，并附 4 个交付文件：PDF、可交互 HTML、版式总览、封面预览。</span></div></li></div>' : '')
    + '<ul class="lk-rules">'
    + '<li><div><b>只访问这一个页面</b><span>不递归抓取站内其他链接、不登录、不绕过付费墙，遵守 robots.txt。</span></div></li>'
    + '<li><div><b>不发送库内内容</b><span>只读取公开页面正文，你的资料不会随请求上传。</span></div></li>'
    + (isImp
      ? '<li><div><b>入库前先过合规</b><span>抓取与自动排版完成后先进入 16 项合规检查、重构预览，确认后才写入知识库；敏感库始终禁止出站。</span></div></li>'
      : (isNote
        ? '<li><div><b>生成前先抓取与拆解</b><span>抓取后抽取正文与配图、逐页拆解版式并生成图文笔记；之后可随时把摘要送入 16 项合规检查再存入知识库。</span></div></li>'
        : '<li><div><b>入库前先过合规</b><span>抓取后自动去噪并生成条目草案，经 16 项合规检查、重构预览与你的确认后才写入知识库。</span></div></li>'))
    + '</ul>'
    + '<div class="lk-warn"><svg class="ic"><use href="#i-shield"/></svg><span>「出站网络请求」总开关当前为关闭状态。点「开启出站并抓取」即视为知情同意：开启后外部引擎（' + esc(v5AiProvName()) + ' 智能分析 / 总结页外部引擎 / 网页抓取）可出站；敏感库始终禁止出站。</span></div>';
  const sub = $('#lgSub'); if (sub) sub.textContent = isImp
    ? '出站网络请求当前为关闭状态 · 确认后才访问外部页面并自动排版入库'
    : (isNote ? '出站网络请求当前为关闭状态 · 确认后才访问外部页面并生成图文知识笔记' : '出站网络请求当前为关闭状态 · 需要你确认后才访问外部页面');
  v5ShowModal('linkgate');
}
function v5LinkGateOk() {
  const info = V5.pendingLink; if (!info) return;
  V5.pendingLink = null;
  if (!AI.on) {
    AI.on = true; AI.agreed = true;
    const sw = $('#swAi'); if (sw) sw.classList.add('on');
    const ag = $('#aiAgree'); if (ag) ag.checked = true;
    updateChip();
    pushAppLog('ai_switch_on', '开启出站网络请求总开关（经「链接抓取」确认卡知情同意）', { feature: 'ai', silent: true, details: { switch: 'outbound', via: 'link_fetch_gate', host: info.host } });
    toast('出站网络请求已开启：仅访问你提交的页面，可随时在设置中关闭');
  }
  if (info.mode === 'import') {
    if (typeof v5ImpGateContinue === 'function') v5ImpGateContinue(info, info._impOpts || {});
    return;
  }
  v5LinkFetch(info);
}

/* ── 抓取分析（原型：步骤动画 + 示例解析；真实版本走 web_fetch / web_extract） ── */
function v5RunPaint(run) {
  const list = $('#lkSteps'); if (!list) return;
  const words = run.words || ['检查中', '抓取中', '解析中', '生成中'];
  list.querySelectorAll('.lk-step').forEach((li, j) => {
    li.className = 'lk-step' + (j < run.i ? ' done' : j === run.i ? ' active' : '');
    const st = li.querySelector('.lk-st'); if (!st) return;
    if (j < run.i) st.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>完成';
    else if (j === run.i) st.innerHTML = '<i class="lk-spin"></i>' + (words[j] || '处理中');
    else st.textContent = '等待';
  });
  const total = run.total || 4;
  const bar = $('#lkBar'); if (bar) bar.style.width = Math.round(4 + run.i * (96 / total)) + '%';
}
function v5RunAbort(run) {
  if (!run || !run.alive) return;
  run.alive = false;
  pushAppLog('web_fetch_cancel', '取消链接抓取：' + run.info.host + '（未写入知识库，staging 草案已丢弃）', { feature: 'import', silent: true, details: { url_host: run.info.host } });
  toast('已取消链接分析，未写入任何内容');
}
function v5LinkFetch(info) {
  v5EnsureLinkModals();
  v5HideMyModals();
  const meta = v5LinkMeta(info);
  const draft = v5LinkDraft(info, meta);
  const h = demoHash(info.url);
  const kb = (42 + (parseInt(h.slice(0, 3), 16) % 90) + (parseInt(h.slice(3, 5), 16) % 10) / 10).toFixed(1);
  const ms = 280 + (parseInt(h.slice(5, 9), 16) % 460);
  const chars = plainChars(draft.body);
  const isNote = info.mode === 'note';
  const note = isNote ? v5NoteSpec(info, meta, info.instruction || '') : null;
  let steps, words, durations;
  if (isNote) {
    steps = [
      { t: '归一化链接与策略检查', d: '协议 https · robots 允许 · 非内网地址 · 单页抓取' },
      { t: '抓取页面与配图（单页 · 静态优先）', d: '200 OK · 静态 · ' + kb + ' KB · ' + ms + ' ms · 图片 ' + note.imageCount + ' 张' },
      { t: '识别页面类型并抽取正文与评论', d: meta.kind + ' · 正文 ' + chars + ' 字 · 评论 ' + note.commentCount + ' 条' },
      { t: '逐页拆解并生成插图', d: '共 ' + note.pages.length + ' 页 · 版式 / 构图 / 光影 / 配色 / 文字层级 / 复用方法' },
      { t: '生成图文知识笔记与交付文件', d: 'PDF · 可交互 HTML · ' + note.pages.length + ' 页版式总览 · 封面预览' }
    ];
    words = ['检查中', '抓取中', '抽取中', '拆解中', '生成中'];
    durations = [420, 540, 470, 640, 540];
  } else {
    steps = [
      { t: '归一化链接与策略检查', d: '协议 https · robots 允许 · 非内网地址 · 无重复记录' },
      { t: '抓取页面（单页 · 静态优先）', d: '200 OK · 静态 · ' + kb + ' KB · ' + ms + ' ms' },
      { t: '识别页面类型并抽取正文', d: meta.kind + ' · 主内容区 1 个 · 去噪 3 行 · 正文 ' + chars + ' 字' },
      { t: '生成知识库条目草案', d: '标题「' + clamp(meta.title, 20) + '」· 标签 #' + meta.tags.join(' #') + ' · 分类 阅读剪藏' }
    ];
    words = ['检查中', '抓取中', '解析中', '生成中'];
    durations = [420, 520, 460, 380];
  }
  const lkTitle = $('#lkTitle'); if (lkTitle) lkTitle.textContent = isNote ? '正在生成图文知识笔记' : '正在分析链接内容';
  const lkSub = $('#lkSub'); if (lkSub) lkSub.textContent = isNote
    ? '抓取 → 抽取正文与配图 → 逐页拆解 → 生成 ' + note.pages.length + ' 页图文笔记与交付文件'
    : '抓取 → 抽取正文 → 生成条目草案 → 合规检查（16 项）';
  $('#lkTarget').innerHTML = '<span class="lk-ic"><svg class="ic"><use href="#i-link"/></svg></span><div class="lk-tx"><b>' + esc(meta.site) + ' · ' + esc(info.host) + '</b><span>' + esc(info.instruction || info.url) + '</span></div>';
  $('#lkSteps').innerHTML = steps.map((s, i) => '<li class="lk-step"><span class="lk-no">' + (i + 1) + '</span><div class="lk-stx"><b>' + esc(s.t) + '</b><span>' + esc(s.d) + '</span></div><em class="lk-st">等待</em></li>').join('');
  $('#lkBar').style.width = '4%';
  $('#lkNote').innerHTML = isNote
    ? '生成完成后直接打开 <b>图文知识笔记</b>：核心分析 + 交付文件（PDF / 可交互 HTML / 版式总览 / 封面预览）；同时可一键送摘要进 <b>16 项合规检查</b> 存为知识库条目。'
    : '抓取完成后自动进入 <b>合规检查 → 重构预览 → 确认入库</b>；确认前不会写入知识库。';
  $('#lkHint').textContent = isNote
    ? '原型演示不发起真实网络请求：笔记内容与插图为内置示例解析结果，导出 HTML 与打印版式可真实使用'
    : '原型演示不发起真实网络请求，内容为内置示例解析结果';
  const run = { info, meta, draft, note, isNote, i: 0, total: steps.length, words, alive: true };
  V5.linkRun = run;
  v5ShowModal('linkrun');
  pushAppLog('web_fetch_start', '开始抓取外部链接：' + info.host + '（单页 · 静态优先 · 不递归）', { feature: 'import', page: 'modal-linkrun', silent: true, details: { url_host: info.host, url: info.url, mode: 'single', purpose: isNote ? 'note_generate' : 'kb_entry', instruction: info.instruction || '' } });
  const tick = (step) => {
    run.timers = run.timers || [];
    run.timers.push(setTimeout(() => {
      if (state.modal !== 'linkrun' || V5.linkRun !== run) { v5RunAbort(run); return; }
      run.i = step + 1;
      v5RunPaint(run);
      if (run.i < steps.length) { tick(step + 1); return; }
      pushAppLog('web_fetch_done', '抓取完成：' + info.host + ' · 200 OK · 静态 · ' + kb + ' KB · ' + ms + ' ms', { feature: 'import', page: 'modal-linkrun', silent: true, details: { url_host: info.host, page_type: meta.kind, bytes: Math.round(kb * 1024), render_mode: 'static', elapsed_ms: ms } });
      pushAppLog('web_extract', '正文抽取与去噪：识别为「' + meta.kind + '」· 去噪 3 行（登录 / 关注 / 版权）· 正文 ' + chars + ' 字 → 生成' + (isNote ? '图文笔记素材' : '条目草案') + '（标题 / 摘要 / 标签 / 分类）', { feature: 'import', page: 'modal-linkrun', silent: true, details: { url_host: info.host, page_type: meta.kind, chars: chars, draft_title: meta.title } });
      run.timers.push(setTimeout(() => {
        if (state.modal !== 'linkrun' || V5.linkRun !== run) { v5RunAbort(run); return; }
        run.alive = false;
        v5HideMyModals();
        if (isNote) {
          pushAppLog('note_generate', '生成图文知识笔记：' + note.title + ' · ' + note.pages.length + ' 页 · 交付 PDF / 可交互 HTML / 版式总览 / 封面预览', { feature: 'import', page: 'modal-linkrun', silent: true, details: { url_host: info.host, pages: note.pages.length, kind: note.kind, instruction: info.instruction || '' } });
          v5NoteOpen(note, 0);
          toast('图文知识笔记已生成：' + note.pages.length + ' 页 · 可预览 / 导出 PDF / 下载 HTML');
        } else {
          openCompliance([draft]);
          const cmpBox = $('#cmpBody'); if (cmpBox) cmpBox.scrollTop = 0;
          const cmpMod = $('#modal-compliance'); if (cmpMod) { const cb = cmpMod.querySelector('.modal-body'); if (cb) cb.scrollTop = 0; }
          toast('链接已解析：已生成条目草案，请核对合规检查结果');
        }
      }, isNote ? 520 : 460));
    }, durations[step]));
  };
  v5RunPaint(run);
  tick(0);
}

/* ═══════════════════════════════════════════════════════════════
   设置 · AI 大模型接入（v5 完善）
   服务商预设 / 接口地址与密钥 / 模型（可拉取）/ 调用参数 / 连通性测试 / 保存
   覆盖 v4 的 renderAiSettings / aiTestBoxHtml / aiSaveConfig / aiRunTest；
   DOM id 沿用 aiBase/aiKey/aiFast/aiDeep/aiMode/aiPolicy/aiLimit/
   aiAgree/swAi/aiTestBox/aiTestHint/btnAiTest/btnAiSave，v4 的委托事件照常生效。
   ═══════════════════════════════════════════════════════════════ */
const V5_AI_PROVIDERS = [
  { id: 'deepseek', name: 'DeepSeek', mark: 'D', base: 'https://api.deepseek.com', fast: 'deepseek-chat', deep: 'deepseek-reasoner',
    models: ['deepseek-chat', 'deepseek-reasoner'], keyAt: 'platform.deepseek.com', note: '官方 API · 默认推荐' },
  { id: 'qwen', name: '通义千问', mark: '通', base: 'https://dashscope.aliyuncs.com/compatible-mode/v1', fast: 'qwen-plus', deep: 'qwen-max',
    models: ['qwen-plus', 'qwen-max', 'qwen-turbo', 'qwen-long'], keyAt: 'bailian.console.aliyun.com', note: '阿里云百炼 · 兼容模式' },
  { id: 'kimi', name: 'Kimi', mark: 'K', base: 'https://api.moonshot.cn/v1', fast: 'moonshot-v1-8k', deep: 'kimi-k2-0905-preview',
    models: ['moonshot-v1-8k', 'moonshot-v1-32k', 'kimi-k2-0905-preview', 'kimi-k2-turbo-preview'], keyAt: 'platform.moonshot.cn', note: '月之暗面 Moonshot' },
  { id: 'glm', name: '智谱 GLM', mark: 'Z', base: 'https://open.bigmodel.cn/api/paas/v4', fast: 'glm-4-air', deep: 'glm-4-plus',
    models: ['glm-4-air', 'glm-4-plus', 'glm-4-flash', 'glm-4-long'], keyAt: 'open.bigmodel.cn', note: '智谱开放平台' },
  { id: 'doubao', name: '豆包', mark: '豆', base: 'https://ark.cn-beijing.volces.com/api/v3', fast: 'doubao-pro-32k', deep: 'doubao-1-5-pro-32k',
    models: ['doubao-pro-32k', 'doubao-1-5-pro-32k', 'doubao-lite-128k'], keyAt: 'console.volcengine.com/ark', note: '火山方舟 · 可填接入点 ID' },
  { id: 'openai', name: 'OpenAI', mark: 'O', base: 'https://api.openai.com/v1', fast: 'gpt-4.1-mini', deep: 'o4-mini',
    models: ['gpt-4.1-mini', 'gpt-4.1', 'o4-mini', 'o3'], keyAt: 'platform.openai.com', note: '官方 API' },
  { id: 'openrouter', name: 'OpenRouter', mark: 'R', base: 'https://openrouter.ai/api/v1', fast: 'deepseek/deepseek-chat', deep: 'deepseek/deepseek-r1',
    models: ['deepseek/deepseek-chat', 'deepseek/deepseek-r1', 'qwen/qwen3-235b', 'openai/gpt-4.1-mini'], keyAt: 'openrouter.ai/keys', note: '一个密钥调用多家模型' },
  { id: 'ollama', name: 'Ollama 本地', mark: '本', base: 'http://127.0.0.1:11434/v1', fast: 'qwen2.5:14b', deep: 'deepseek-r1:14b',
    models: ['qwen2.5:14b', 'qwen2.5:7b', 'deepseek-r1:14b', 'llama3.1:8b'], keyAt: '', note: '本机模型 · 不出网 · 密钥可留空', local: true },
  { id: 'custom', name: '自定义', mark: '+', base: '', fast: '', deep: '', models: [], keyAt: '', note: '任意 OpenAI 兼容接口' }
];
const V5_AI_TEST_TITLES = ['地址格式检查', '网络与证书（TLS 握手）', '密钥鉴权（GET /models）', '最小推理探针（1 token 往返）'];

function v5AiNormBase(b) { return String(b == null ? '' : b).trim().replace(/\/+$/, ''); }
function v5AiProvByBase(base) {
  const b = v5AiNormBase(base);
  const hit = V5_AI_PROVIDERS.find(p => p.base && p.base === b);
  return hit || V5_AI_PROVIDERS.find(p => p.id === 'custom');
}
function v5AiProvName() {
  const p = v5AiProvByBase(typeof AI !== 'undefined' && AI.config ? AI.config.base_url : '');
  return p.id === 'custom' ? '自定义模型' : p.name;
}
function v5AiEndpoint(base) {
  const b = v5AiNormBase(base);
  if (!b) return '—';
  return /\/chat\/completions$/.test(b) ? b : b + '/chat/completions';
}
function v5AiPeekHtml(base) {
  return '实际请求 <code>' + esc(v5AiEndpoint(base)) + '</code> · 鉴权 <code>Authorization: Bearer sk-••••</code>';
}
function v5AiTestHintText() {
  if (AI.testing) return '测试中…';
  const lt = AI.lastTest || {};
  if (AI.connected) return '已连接 · ' + (lt.ms || 842) + ' ms';
  if (lt && lt.ok === false) return '未通过 · 见下方结果';
  return '尚未测试';
}
function v5AiSummaryText() {
  const c = AI.config; const lt = AI.lastTest || {};
  if (AI.testing) return '正在测试连通性：地址格式 → TLS → 密钥鉴权 → 最小推理探针…';
  const keyTx = c.hasKey ? '密钥 ' + c.key_hint : '未保存密钥';
  if (AI.connected) return '已连接 · ' + (lt.ms || 842) + ' ms' + (lt.host ? ' · ' + lt.host : '') + (lt.at ? ' · 最近测试 ' + lt.at : '') + ' · ' + keyTx + (AI.on ? '' : ' · 总开关关闭');
  if (lt && lt.ok === false) return '测试未通过 · 原因见下方「连通性测试」';
  return keyTx + ' · 填好接口与密钥后点右侧「测试连接」';
}

function v5AiSettingsHtml() {
  const c = AI.config;
  const prov = v5AiProvByBase(c.base_url);
  const models = (c.models && c.models.length ? c.models : (prov.models || []));
  const connected = !!AI.connected;
  const temp = c.temperature == null ? 0.3 : c.temperature;
  const maxTok = c.max_tokens == null ? 1024 : c.max_tokens;
  const timeout = c.timeout_s == null ? 30 : c.timeout_s;
  const sel = (id, opts, val) => '<select id="' + id + '">' + opts.map(o => '<option value="' + o[0] + '"' + (o[0] === val ? ' selected' : '') + '>' + o[1] + '</option>').join('') + '</select>';
  const chips = V5_AI_PROVIDERS.map(p => '<button type="button" class="v5ai-p' + (p.id === prov.id ? ' on' : '') + '" data-v5act="ai-prov" data-id="' + p.id + '" title="' + esc(p.note || p.name) + '"><b>' + esc(p.mark) + '</b><span>' + esc(p.name) + '</span></button>').join('');
  const keyPh = c.hasKey ? ('已保存 ' + c.key_hint + ' · 留空沿用') : (prov.local ? '本地模型可留空' : '粘贴 API 密钥（sk-…）');
  const keyHelp = prov.keyAt && !prov.local ? ' · <button type="button" class="v5ai-link" data-v5act="ai-key-help" data-url="' + esc(prov.keyAt) + '">去 ' + esc(prov.keyAt) + ' 获取密钥 ↗</button>' : '';
  const keyState = c.hasKey
    ? '已保存密钥 <b>' + esc(c.key_hint) + '</b> · 只写不读（DPAPI）· <code>data/设置/AI服务.json</code>'
    : '尚未保存密钥 · 只写不读，保存后只显示掩码';
  return `<div class="set-sec v5ai" id="setAiMount">
    <div class="v5ai-top">
      <div><span class="v5ai-eyebrow">AI SERVICE</span><h4>AI 大模型接入</h4></div>
      <span class="v5ai-pill${connected ? ' on' : ''}${AI.testing ? ' testing' : ''}"><i></i>${AI.testing ? '测试中' : connected ? '已连接' : '未连接'}</span>
    </div>

    <div class="v5ai-card${connected ? ' is-on' : ''}">
      <span class="v5ai-ava">${esc(prov.mark)}</span>
      <div class="v5ai-cs">
        <div class="v5ai-cs-t">${esc(prov.name)} · ${esc(c.model_fast || '未选模型')}</div>
        <div class="v5ai-cs-d">${esc(v5AiSummaryText())}</div>
      </div>
      <button type="button" class="btn btn-ghost sm" id="btnAiTest">测试连接</button>
    </div>

    <div class="v5ai-gate">
      <div class="set-row">
        <div class="txt"><div class="t">总开关</div><div class="d">默认关闭 · 关闭后保留配置但不发出任何请求 · 智能分析与链接抓取都等总开关打开</div></div>
        <button type="button" class="switch ${AI.on ? 'on' : ''}" id="swAi" aria-label="AI 服务总开关"></button>
      </div>
      <label class="ai-check-row"><input type="checkbox" id="aiAgree" ${AI.agreed ? 'checked' : ''}> 我已知情：开启后，<b>白名单生效</b>的资料会在确认后发送至下方接口；敏感库永不出站。</label>
    </div>

    <div class="v5ai-sub"><span>服务商</span><em>点一下自动填入接口地址与推荐模型 · ${esc(prov.note || '')}</em></div>
    <div class="v5ai-prov" id="aiProvGrid">${chips}</div>

    <div class="v5ai-sub"><span>接口与密钥</span><em>OpenAI 兼容协议 · 经唯一出站口 egress.gateway</em></div>
    <div class="ai-field">
      <span class="lb">接口地址</span>
      <span class="v5ai-inwrap"><input type="text" id="aiBase" value="${esc(c.base_url)}" placeholder="https://api.deepseek.com/v1" spellcheck="false" autocomplete="off"></span>
      <button type="button" class="v5ai-link" data-v5act="ai-base-reset">默认</button>
    </div>
    <div class="v5ai-peek" id="aiPeek">${v5AiPeekHtml(c.base_url)}</div>
    <div class="ai-field">
      <span class="lb">API 密钥</span>
      <span class="v5ai-keywrap"><input type="password" id="aiKey" placeholder="${esc(keyPh)}" autocomplete="new-password" spellcheck="false"><button type="button" class="v5ai-eye" id="aiKeyEye" data-v5act="ai-key-eye">显示</button></span>
      <button type="button" class="v5ai-link" data-v5act="ai-key-clear"${c.hasKey ? '' : ' disabled'}>清除</button>
    </div>
    <div class="v5ai-peek"><span class="v5ai-dot${c.hasKey ? ' ok' : ''}"></span>${keyState}${keyHelp}</div>

    <div class="v5ai-sub"><span>模型</span><em>可手填模型 ID，也可从接口拉取列表</em><button type="button" class="v5ai-link v5ai-sub-r" data-v5act="ai-pull-models" id="aiPullModels">从接口拉取模型列表</button></div>
    <div class="v5ai-grid2">
      <label class="v5ai-f"><span>快速模型 <em>日常问答</em></span><input type="text" id="aiFast" list="v5AiModelList" value="${esc(c.model_fast)}" placeholder="${esc(prov.fast || 'deepseek-chat')}" spellcheck="false" autocomplete="off"></label>
      <label class="v5ai-f"><span>深度模型 <em>跨文件判断</em></span><input type="text" id="aiDeep" list="v5AiModelList" value="${esc(c.model_deep)}" placeholder="${esc(prov.deep || 'deepseek-reasoner')}" spellcheck="false" autocomplete="off"></label>
    </div>
    <datalist id="v5AiModelList">${models.map(m => '<option value="' + esc(m) + '"></option>').join('')}</datalist>

    <div class="v5ai-sub"><span>调用策略与参数</span><em>不确定就保持默认</em></div>
    <div class="v5ai-grid2">
      <label class="v5ai-f"><span>默认模式</span>${sel('aiMode', [['fast', '快速（' + (c.model_fast || '快速模型') + '）'], ['deep', '深度（' + (c.model_deep || '深度模型') + '）']], c.default_mode)}</label>
      <label class="v5ai-f"><span>确认策略</span>${sel('aiPolicy', [['first', '每库首次确认；大包必确认（推荐）'], ['every', '每次都确认'], ['never', '仅首次，永不询问（不推荐）']], c.confirm_policy)}</label>
      <label class="v5ai-f"><span>温度 <em>0–2 · 越低越稳定</em></span><input type="number" id="aiTemp" min="0" max="2" step="0.1" value="${temp}"></label>
      <label class="v5ai-f"><span>最大输出 <em>tokens</em></span><input type="number" id="aiMaxTok" min="128" max="8192" step="128" value="${maxTok}"></label>
      <label class="v5ai-f"><span>超时 <em>秒 / 次</em></span><input type="number" id="aiTimeout" min="5" max="120" step="5" value="${timeout}"></label>
      <label class="v5ai-f"><span>每日上限 <em>次 / 天 · 快速</em></span><input type="number" id="aiLimit" min="1" max="500" step="1" value="${c.limit_fast}"></label>
    </div>

    <div class="v5ai-sub"><span>连通性测试</span><em id="aiTestHint">${esc(v5AiTestHintText())}</em></div>
    <div class="ai-test v5ai-test" id="aiTestBox">${aiTestBoxHtml()}</div>

    <div class="v5ai-foot">
      <button type="button" class="btn btn-ghost sm" data-v5act="ai-reset">恢复默认</button>
      <span class="hint">保存不会自动开启总开关（测试成功且已勾选知情同意时会开启）；改动地址 / 密钥 / 模型后需重新测试连接</span>
      <button type="button" class="btn btn-primary sm" id="btnAiSave">保存配置</button>
    </div>
  </div>`;
}

/* ── 局部同步（不整块重绘，避免丢掉正在输入的密钥 / 地址） ── */
function v5AiSyncPeek() { const el = $('#aiPeek'); if (el) el.innerHTML = v5AiPeekHtml((($('#aiBase') || {}).value) || ''); }
function v5AiSyncProvChips() {
  const grid = $('#aiProvGrid'); if (!grid) return;
  const prov = v5AiProvByBase((($('#aiBase') || {}).value) || '');
  Array.prototype.forEach.call(grid.querySelectorAll('.v5ai-p'), b => b.classList.toggle('on', b.dataset.id === prov.id));
}
function v5AiSyncStatus() {
  const sec = $('#setAiMount'); if (!sec) return;
  const base = v5AiNormBase((($('#aiBase') || {}).value) || AI.config.base_url || '');
  const prov = v5AiProvByBase(base);
  const fast = String((($('#aiFast') || {}).value) || AI.config.model_fast || '').trim() || '未选模型';
  const ava = sec.querySelector('.v5ai-ava'); if (ava) ava.textContent = prov.mark;
  const t = sec.querySelector('.v5ai-cs-t'); if (t) t.textContent = prov.name + ' · ' + fast;
  const d = sec.querySelector('.v5ai-cs-d'); if (d) d.textContent = v5AiSummaryText();
  const card = sec.querySelector('.v5ai-card'); if (card) card.classList.toggle('is-on', !!AI.connected);
  const pill = sec.querySelector('.v5ai-pill');
  if (pill) {
    pill.classList.toggle('on', !!AI.connected && !AI.testing);
    pill.classList.toggle('testing', !!AI.testing);
    pill.innerHTML = '<i></i>' + (AI.testing ? '测试中' : (AI.connected ? '已连接' : '未连接'));
  }
  const hint = $('#aiTestHint'); if (hint) hint.textContent = v5AiTestHintText();
  const box = $('#aiTestBox'); if (box) box.innerHTML = aiTestBoxHtml();
  v5SyncAiLinked();
}
function v5AiRender() { try { renderSettingsExtra(); } catch (e) {} v5SyncAiLinked(); }

/* ── 覆盖 v4：测试结果盒 / 测试连接 / 保存 / 设置内容 ── */
aiTestBoxHtml = function () {
  const raw = (AI.testSteps && AI.testSteps.length) ? AI.testSteps : V5_AI_TEST_TITLES.map(t => ({ t: t, s: '', ms: '' }));
  const ico = s => s === 'ok' ? '<svg class="ic"><use href="#i-check"/></svg>' : s === 'fail' ? '<svg class="ic"><use href="#i-close"/></svg>' : '';
  const lt = AI.lastTest;
  let res = '';
  if (!AI.testing && lt) {
    if (lt.ok) res = '<div class="v5ai-tres ok"><svg class="ic"><use href="#i-check"/></svg>连接成功 · ' + esc(lt.host || '') + ' · ' + (lt.ms || 0) + ' ms · 模型 ' + esc(lt.model || '') + ' 可用</div>';
    else res = '<div class="v5ai-tres fail"><svg class="ic"><use href="#i-close"/></svg>' + esc(lt.msg || '连接失败') + '</div>';
  }
  return res + '<ol>' + raw.map(s => '<li class="' + (s.s || '') + '"><span class="st">' + ico(s.s) + '</span>' + esc(s.t) + (s.ms ? '<span class="ms">' + esc(s.ms) + '</span>' : '') + '</li>').join('') + '</ol>'
    + '<div class="at-note">测试只访问你填写的接口地址（GET /models + 最小推理探针），不发送任何库内内容；测试成功且已勾选知情同意时会自动开启总开关（未勾选则保持关闭）。</div>';
};

aiRunTest = function () {
  if (AI.testing) return;
  const url = v5AiNormBase((($('#aiBase') || {}).value) || '');
  const host = url.replace(/^https?:\/\//, '').split('/')[0] || '—';
  const keyIn = String((($('#aiKey') || {}).value) || '').trim();
  const hasKey = !!(keyIn || AI.config.hasKey);
  /* 测试快照（不保存密钥原文，只存长度 + 末 4 位用于判断「保存时配置是否仍与测试时一致」） */
  const keyFp = keyIn ? ('in:' + keyIn.length + ':' + keyIn.slice(-4)) : (AI.config.hasKey ? ('saved:' + (AI.config.key_hint || '')) : 'none');
  const isLocal = /^http:\/\/(127\.0\.0\.1|localhost)/.test(url);
  const okUrl = /^https:\/\/[^\s/]+(\/.*)?$/.test(url) || /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/.*)?$/.test(url);
  const model = String((($('#aiFast') || {}).value) || AI.config.model_fast || '').trim() || 'deepseek-chat';
  const deepVal = String((($('#aiDeep') || {}).value) || AI.config.model_deep || '').trim() || 'deepseek-reasoner';
  AI.testSteps = V5_AI_TEST_TITLES.map(t => ({ t: t, s: '', ms: '' }));
  AI.testing = true; AI.connected = false; AI.lastTest = null;
  v5AiSyncStatus();
  if (!okUrl) {
    AI.testSteps[0] = { t: V5_AI_TEST_TITLES[0], s: 'fail', ms: '2 ms' };
    AI.testing = false;
    AI.lastTest = { ok: false, msg: '接口地址不合法：公网地址必须使用 https://（仅本机回环允许 http://）' };
    v5AiSyncStatus();
    toast('接口地址不合法：公网地址必须使用 https://（仅本机回环地址允许 http://）');
    pushAppLog('ai_config_test', '测试连接失败：地址不合法（' + clamp(url, 40) + '）', { feature: 'ai', page: 'modal-settings', silent: true, details: { step: 'url', ok: false } });
    return;
  }
  const noKey = !hasKey && !isLocal;
  const seq = noKey ? [[0, 18, 'ok'], [1, 221, 'ok'], [2, 412, 'fail']] : [[0, 18, 'ok'], [1, 221, 'ok'], [2, 318, 'ok'], [3, 285, 'ok']];
  let i = 0;
  const next = () => {
    /* 测试期间地址被改掉 / 弹窗重绘：丢弃本次结果，避免把旧地址的「已连接」记到新配置上 */
    if (v5AiNormBase((($('#aiBase') || {}).value) || '') !== url) {
      AI.testing = false; AI.connected = false; AI.lastTest = null; v5AiSyncStatus();
      return;
    }
    if (i >= seq.length) {
      if (noKey) {
        AI.testing = false; AI.connected = false;
        AI.lastTest = { ok: false, msg: '密钥鉴权失败：未填写 API 密钥（GET /models 返回 401 Unauthorized）' };
        v5AiSyncStatus();
        toast('测试未通过：未填写 API 密钥（401 Unauthorized）');
        pushAppLog('ai_config_test', '测试连接失败：未填写 API 密钥（' + host + ' · 401 Unauthorized）', { feature: 'ai', page: 'modal-settings', silent: true, details: { host: host, step: 'auth', ok: false, status: 401 } });
        return;
      }
      AI.testing = false; AI.connected = true;
      const ms = 842;
      AI.lastTest = { ok: true, ms: ms, host: host, model: model, at: fmtNow().slice(5, 16), url: url, fast: model, deep: deepVal, keyFp: keyFp };
      AI.ledger.unshift({ id: 'eg_' + nowCompact().date + '_' + nowCompact().time.replace(/:/g, '') + '_' + randCode(2), at: fmtNow(), purpose: 'ai_config_test', host: host, model: model, lib: '—', files: 0, tokens: '—', wl: '—', result: 'sent（软件级，不含库内容）' });
      pushAppLog('ai_config_test', '测试连接成功：' + host + '（4 步全部通过，' + ms + ' ms · 模型 ' + model + ' 可用；软件级请求，不含库内容）', { feature: 'ai', page: 'modal-settings', silent: true, details: { host: host, model: model, steps: 4, ok: true, ms: ms } });
      /* 已勾选知情同意：测试成功即自动开启总开关（否则保持关闭，并在分析页给出「一键开启」） */
      let autoOn = false;
      if (AI.agreed && !AI.on) {
        AI.on = true; autoOn = true;
        const sw = $('#swAi'); if (sw) sw.classList.add('on');
        pushAppLog('ai_switch_on', '测试连接成功且已勾选知情同意：自动开启 AI 服务总开关', { feature: 'ai', page: 'modal-settings', silent: true, details: { switch: 'ai_service', via: 'connect_test' } });
      }
      v5AiSyncStatus();
      updateChip();
      toast('连接成功：' + host + ' · ' + ms + ' ms' + (autoOn ? ' · 总开关已开启' : (AI.on ? '' : ' · 打开「总开关」后即可分析')));
      if (state.view === 'home' || state.view === 'ai') renderAll();
      return;
    }
    const s = seq[i++];
    AI.testSteps[s[0]] = { t: V5_AI_TEST_TITLES[s[0]], s: s[2], ms: s[1] + ' ms' };
    v5AiSyncStatus();
    AI.timers.push(setTimeout(next, 260));
  };
  next();
};

aiSaveConfig = function () {
  const g = id => { const el = $('#' + id); return el ? String(el.value == null ? '' : el.value) : ''; };
  const url = v5AiNormBase(g('aiBase'));
  if (!/^https:\/\/[^\s/]+/.test(url) && !/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?/.test(url)) {
    toast('接口地址不合法：公网地址必须使用 https://（本机回环可用 http://）');
    const el = $('#aiBase'); if (el) el.focus();
    return;
  }
  const fast = g('aiFast').trim(); const deep = g('aiDeep').trim();
  if (!fast || !deep) {
    toast(!fast ? '请填写快速模型名称' : '请填写深度模型名称');
    const el = $('#' + (!fast ? 'aiFast' : 'aiDeep')); if (el) el.focus();
    return;
  }
  const c = AI.config;
  const prov = v5AiProvByBase(url);
  const key = g('aiKey').trim();
  /* 保存时是否与「测试连接」时的配置完全一致（一致则保留已连接，不再被保存误清） */
  const keyFp = key ? ('in:' + key.length + ':' + key.slice(-4)) : (c.hasKey ? ('saved:' + (c.key_hint || '')) : 'none');
  const prev = { url: v5AiNormBase(c.base_url), fast: c.model_fast, deep: c.model_deep, hasKey: !!c.hasKey };
  const wasConnected = !!AI.connected;
  c.base_url = url; c.provider = prov.id;
  if (key) { c.hasKey = true; c.key_hint = 'sk-••••' + key.slice(-4); }
  c.model_fast = fast; c.model_deep = deep;
  c.default_mode = g('aiMode') || 'fast';
  c.confirm_policy = g('aiPolicy') || 'first';
  c.temperature = Math.min(2, Math.max(0, Math.round((+g('aiTemp') || 0) * 10) / 10));
  c.max_tokens = Math.min(8192, Math.max(128, Math.round(+g('aiMaxTok') || 1024)));
  c.timeout_s = Math.min(120, Math.max(5, Math.round(+g('aiTimeout') || 30)));
  c.limit_fast = Math.min(500, Math.max(1, Math.round(+g('aiLimit') || 100)));
  AI.agreed = !!($('#aiAgree') && $('#aiAgree').checked);
  const sw = $('#swAi'); const wantOn = !!(sw && sw.classList.contains('on'));
  if (wantOn && !AI.agreed) { AI.on = false; sw.classList.remove('on'); toast('开启总开关前请先勾选知情同意'); }
  else AI.on = wantOn;
  const lt = AI.lastTest;
  const sameAsTest = !!(AI.connected && lt && lt.ok && lt.url === url && lt.fast === fast && lt.deep === deep && lt.keyFp === keyFp);
  const changed = !sameAsTest;
  if (!sameAsTest) { AI.connected = false; AI.lastTest = null; AI.testSteps = []; }
  else AI.lastTest.keyFp = 'saved:' + (c.key_hint || '');
  if (c.hasKey && c.key_hint) { V5.aiKeys = V5.aiKeys || {}; V5.aiKeys[c.base_url] = { hint: c.key_hint }; }
  pushAppLog('ai_config_save', '保存 AI 大模型接入配置：' + prov.name + ' · ' + c.base_url + ' · 模型 ' + c.model_fast + ' / ' + c.model_deep + ' · 温度 ' + c.temperature + ' · 最大输出 ' + c.max_tokens + ' tokens · 超时 ' + c.timeout_s + 's · 总开关' + (AI.on ? '开' : '关') + ' · 确认策略 ' + c.confirm_policy, { feature: 'ai', page: 'modal-settings', silent: true, details: { provider: prov.id, base_url: c.base_url, model_fast: c.model_fast, model_deep: c.model_deep, temperature: c.temperature, max_tokens: c.max_tokens, timeout_s: c.timeout_s, confirm_policy: c.confirm_policy, on: AI.on } });
  if (key) pushAppLog('ai_key_set', '设置 API 密钥（只显示掩码 ' + c.key_hint + '，不读回原文）', { feature: 'ai', page: 'modal-settings', silent: true, details: { key_hint: c.key_hint, provider: prov.id } });
  updateChip();
  v5AiRender();
  if (state.view === 'home' || state.view === 'ai') renderAll();
  if (changed && wasConnected) toast('已保存：接入信息有变更，请重新「测试连接」');
  else toast('已保存到 data/设置/AI服务.json（原型演示）' + (AI.connected ? ' · 保持已连接' : ''));
};

/* ── 交互：服务商 / 密钥 / 模型拉取 / 恢复默认 ── */
function v5AiAct(act, el) {
  if (act === 'ai-enable-go') { v5AiEnableGo(); return; }
  if (act === 'ai-prov') { v5AiPickProv(el.dataset.id); return; }
  if (act === 'ai-base-reset') { v5AiBaseReset(); return; }
  if (act === 'ai-key-clear') { v5AiKeyClear(); return; }
  if (act === 'ai-key-eye') { v5AiKeyEye(el); return; }
  if (act === 'ai-key-help') { toast('原型演示：正式版会用系统浏览器打开 ' + (el.dataset.url || '') + ' 获取 API 密钥'); return; }
  if (act === 'ai-pull-models') { v5AiPullModels(); return; }
  if (act === 'ai-reset') { v5AiReset(); return; }
}
function v5AiPickProv(id) {
  const p = V5_AI_PROVIDERS.find(x => x.id === id); if (!p) return;
  const c = AI.config;
  V5.aiKeys = V5.aiKeys || {};
  if (id === 'custom') { v5AiRender(); toast('已选「自定义」：保留当前接口地址与模型，改成任意 OpenAI 兼容地址即可'); return; }
  if (c.hasKey && c.key_hint) V5.aiKeys[v5AiNormBase(c.base_url)] = { hint: c.key_hint };
  c.base_url = p.base; c.model_fast = p.fast; c.model_deep = p.deep; c.models = (p.models || []).slice(); c.provider = p.id;
  const memo = V5.aiKeys[v5AiNormBase(p.base)];
  c.hasKey = !!(memo && memo.hint); c.key_hint = memo && memo.hint ? memo.hint : '';
  AI.connected = false; AI.lastTest = null; AI.testSteps = [];
  v5AiRender();
  toast(c.hasKey ? '已切换为「' + p.name + '」：接口与模型已填入，沿用该服务已存密钥（请重新测试连接）' : '已切换为「' + p.name + '」：接口地址与推荐模型已填入，请填写密钥后测试连接');
  if (state.view === 'home') renderAll();
}
function v5AiBaseReset() {
  const inp = $('#aiBase'); if (!inp) return;
  const p = v5AiProvByBase(inp.value);
  if (!p.base) { toast('自定义接口没有默认地址：请填写你的 OpenAI 兼容地址（通常以 /v1 结尾）'); inp.focus(); return; }
  const cur = v5AiNormBase(inp.value);
  if (cur === p.base) { toast('当前已是 ' + p.name + ' 的默认地址'); return; }
  inp.value = p.base;
  v5AiSyncPeek(); v5AiSyncProvChips();
  toast('已填回默认接口地址：' + p.base + '（记得保存并重新测试）');
}
function v5AiKeyEye(btn) {
  const inp = $('#aiKey'); if (!inp) return;
  const show = inp.type === 'password';
  inp.type = show ? 'text' : 'password';
  if (btn) btn.textContent = show ? '隐藏' : '显示';
  inp.focus();
}
function v5AiKeyClear() {
  const c = AI.config;
  if (!c.hasKey) { toast('当前没有已保存的密钥'); return; }
  const old = c.key_hint;
  c.hasKey = false; c.key_hint = '';
  if (V5.aiKeys) delete V5.aiKeys[v5AiNormBase(c.base_url)];
  AI.connected = false; AI.lastTest = null;
  const wasOn = AI.on; AI.on = false;
  pushAppLog('ai_key_clear', '清除已保存的 API 密钥（' + old + ' 已移除，需重新填写才能鉴权）', { feature: 'ai', page: 'modal-settings', silent: true, details: { provider: v5AiProvByBase(c.base_url).id } });
  v5AiRender();
  updateChip();
  toast('已清除已保存的密钥' + (wasOn ? '，并关闭了总开关' : ''));
}
function v5AiReset() {
  const c = AI.config;
  const inp = $('#aiBase');
  const p = v5AiProvByBase((inp ? inp.value : '') || c.base_url);
  const newBase = p.base || v5AiNormBase((inp ? inp.value : '') || c.base_url) || 'https://api.deepseek.com';
  const changed = newBase !== v5AiNormBase(c.base_url) || (p.fast && p.fast !== c.model_fast) || (p.deep && p.deep !== c.model_deep);
  c.base_url = newBase;
  if (p.fast) c.model_fast = p.fast;
  if (p.deep) c.model_deep = p.deep;
  if (p.models && p.models.length) c.models = p.models.slice();
  c.default_mode = 'fast'; c.confirm_policy = 'first'; c.limit_fast = 100;
  c.temperature = 0.3; c.max_tokens = 1024; c.timeout_s = 30;
  if (changed) { AI.connected = false; AI.lastTest = null; AI.testSteps = []; }
  v5AiRender();
  toast('已恢复默认参数（密钥保留，尚未保存）');
}
function v5AiPullModels() {
  const btn = $('#aiPullModels'); if (!btn || V5.aiPulling) return;
  const base = v5AiNormBase((($('#aiBase') || {}).value) || '');
  const okUrl = /^https:\/\/[^\s/]+(\/.*)?$/.test(base) || /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/.*)?$/.test(base);
  if (!okUrl) { toast('请先填写合法的接口地址，再拉取模型列表'); const el = $('#aiBase'); if (el) el.focus(); return; }
  const p = v5AiProvByBase(base);
  const host = base.replace(/^https?:\/\//, '').split('/')[0] || '—';
  V5.aiPulling = true;
  const tx0 = btn.textContent; btn.disabled = true; btn.textContent = '拉取中…';
  setTimeout(function () {
    V5.aiPulling = false;
    const b2 = $('#aiPullModels'); if (b2) { b2.disabled = false; b2.textContent = tx0; }
    if (!p.models || !p.models.length) {
      toast('该接口未返回模型列表：请确认是 OpenAI 兼容地址（通常以 /v1 结尾）且密钥可用');
      pushAppLog('ai_models_fetch', '拉取模型列表失败：' + host + ' 未返回可用模型（GET /models）', { feature: 'ai', page: 'modal-settings', silent: true, details: { host: host, ok: false } });
      return;
    }
    AI.config.models = p.models.slice();
    const dl = $('#v5AiModelList'); if (dl) dl.innerHTML = p.models.map(m => '<option value="' + esc(m) + '"></option>').join('');
    toast('已从接口获取 ' + p.models.length + ' 个模型，可在「快速模型 / 深度模型」里选择或继续手填');
    pushAppLog('ai_models_fetch', '拉取模型列表：' + host + ' · GET /models 返回 ' + p.models.length + ' 个模型（' + p.models.join('、') + '）', { feature: 'ai', page: 'modal-settings', silent: true, details: { host: host, count: p.models.length, models: p.models.slice(), ok: true } });
  }, 640);
}

/* ── 接入设置渲染入口（覆盖 v4；打开自 AI 入口时滚动到本区） ── */
renderAiSettings = function () { return v5AiSettingsHtml(); };
renderSettingsExtra = function () {
  const mount = $('#setExtraMount'); if (!mount) return;
  mount.innerHTML = v5AiSettingsHtml() + renderSummarySettings() + renderLibSettings();
  v5SyncAiLinked();
  if (V5.aiFocus) {
    V5.aiFocus = false;
    setTimeout(function () {
      const sec = $('#setAiMount');
      if (sec && sec.scrollIntoView) { try { sec.scrollIntoView({ block: 'start' }); } catch (e) { sec.scrollIntoView(); } }
    }, 60);
  }
};

/* ── 文案统一：旧文案里的「AI 服务」改称「AI 大模型接入」 ── */
(function () {
  try {
    if (typeof aiIdleHtml === 'function') { const f = aiIdleHtml; aiIdleHtml = function () { return f().replace(/设置 → AI 服务/g, '设置 → AI 大模型接入'); }; }
    if (typeof aiOfflineHtml === 'function') { const f = aiOfflineHtml; aiOfflineHtml = function () { return f().replace(/设置 → AI 服务/g, '设置 → AI 大模型接入'); }; }
    if (typeof ACTIONS === 'object' && ACTIONS) {
      ACTIONS.ai_key_clear = { label: '清除 API 密钥', cls: 'delete' };
      ACTIONS.ai_models_fetch = { label: '拉取模型列表', cls: 'read' };
    }
  } catch (e) {}
})();


/* ── 已连接 vs 总开关：区分「未连接」和「已连接但总开关未开启」 ─────────────
   旧逻辑把「总开关关闭」也归到未连接 → 智能分析页显示「还没有连接 DeepSeek」，
   且点「追问」反复回到同一页像没反应。这里拆成独立引导页并提供一键开启。
   ─────────────────────────────────────────────────────────────────────── */
function v5AiSwitchOffHtml() {
  const lt = AI.lastTest || {};
  const host = lt.host || ((AI.config.base_url || '').replace(/^https?:\/\//, '').split('/')[0] || '—');
  const ms = lt.ms || 842;
  return `${aiTopHtml('智能分析 · 总开关未开启', esc(clamp(AI.query || '', 40)))}
  <div class="ai-empty">
    <div class="em-ic"><svg class="ic"><use href="#i-sparkle"/></svg></div>
    <h3>已连接 ${esc(v5AiProvName())}，但「总开关」还没打开</h3>
    <p>连通性测试已通过（${esc(host)} · ${ms} ms · 模型 ${esc(AI.config.model_fast || '')} 可用），只差设置里的「AI 总开关」——它默认关闭，关闭时不发出任何请求。开启后只发送白名单生效条目的分块；敏感库始终禁止出站。</p>
    <div class="acts">
      <button class="btn btn-primary" data-v5act="ai-enable-go">开启总开关并开始分析</button>
      <button class="btn btn-ghost" data-action="ai-goset">打开 AI 服务设置</button>
    </div>
    <p class="code-note" style="margin-top:12px">点「开启总开关并开始分析」即视为勾选知情同意；可随时在设置里关闭总开关。知识库当前为「${esc(curLib().name)}」· ${AI.agreed ? '已勾选知情同意' : '尚未勾选知情同意'}</p>
  </div>`;
}
function v5AiEnableGo() {
  if (isSensitive()) { AI.stage = 'sensitive'; if (state.view !== 'ai') enterAiMode(); renderAll(); return; }
  if (!AI.connected) { toast('还没连接成功：请先在 设置 → AI 大模型接入 里点「测试连接」'); return; }
  if (!AI.on || !AI.agreed) {
    AI.on = true; AI.agreed = true;
    const sw = $('#swAi'); if (sw) sw.classList.add('on');
    const ag = $('#aiAgree'); if (ag) ag.checked = true;
    pushAppLog('ai_switch_on', '开启 AI 服务总开关（经「总开关未开启」引导页确认知情同意）', { feature: 'ai', silent: true, details: { switch: 'ai_service', via: 'analysis_gate' } });
  }
  updateChip();
  const q = String(AI.query || (($('#gsearch') || {}).value) || '').trim() || DEMO_MAIN.q;
  aiBegin(q);
}
const V5_baseAiOfflineHtml = aiOfflineHtml;
aiOfflineHtml = function () {
  if (AI.connected && !AI.on) return v5AiSwitchOffHtml();
  return V5_baseAiOfflineHtml.apply(this, arguments);
};
const V5_baseAiIdleHtml = aiIdleHtml;
aiIdleHtml = function () {
  const h = V5_baseAiIdleHtml.apply(this, arguments);
  if (!(AI.connected && !AI.on)) return h;
  return h.replace(/当前未连接：[^<]*/, '已连接 ' + esc(v5AiProvName()) + '，但设置里的「总开关」还没打开：点下面的示例问题或直接点顶部「追问」，会提示你一键开启。');
};

/* 日志动作标签：图文知识笔记 */
if (typeof ACTIONS !== 'undefined') {
  Object.assign(ACTIONS, {
    note_generate: { label: '生成图文笔记', cls: 'create' },
    note_export_pdf: { label: '导出笔记 PDF', cls: 'export' },
    note_export_html: { label: '下载笔记 HTML', cls: 'export' }
  });
}
