/* ═══════════════════════════════════════════════════════════════
   v5.0 · 新皮肤逻辑层（覆盖渲染入口 + 新增「工作台」）
   不修改 v4 的任何业务模块，只在其上重新挂渲染与视图。
   ═══════════════════════════════════════════════════════════════ */
const V5 = { chrome: false, TREND: [9, 12, 11, 14, 13, 17, 15, 12, 10, 13, 16, 21, 18, 15, 19, 24, 22, 18, 21, 27, 33, 30, 26, 22, 25, 31, 38, 35, 32, 39, 44] };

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
  else if (v === 'ai') { title = '智能分析'; sub = isSensitive() ? '当前为敏感库 · 已禁用外部引擎' : 'DeepSeek · 仅白名单内的资料可出网'; }
  else if (v === 'log') { title = '操作日志'; sub = '文件日志 + 软件日志 · 哈希链校验'; }
  else if (v === 'spec') { title = '数据格式规范'; sub = '条目 / 总结页 / 白名单 字段说明'; }
  t.textContent = title; s.textContent = sub;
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
  }
  if (!$('.v5-nhead') && sb) {
    const head = document.createElement('div'); head.className = 'v5-nhead';
    head.title = '归墟 · 本地知识库';
    head.innerHTML = '<div class="v5-logo"><svg viewBox="0 0 24 24"><path d="M4 17.5c2.7-6.6 5.4-9.9 8-9.9s5.3 3.3 8 9.9"/><path d="M7.6 17.5c1.7-3.5 3.1-5.3 4.4-5.3s2.7 1.8 4.4 5.3"/></svg></div><div class="v5-nname">归墟</div>';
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
  const navOn = (view) => v === view && !searching && !state.onlyWl && !(view === 'all' && (state.category || state.tag));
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
  if (state.view === 'home' && (state.search || '').trim()) {
    state.view = 'all';
    const ws = $('#workspace'); if (ws) ws.classList.remove('home-mode');
  }
  renderSidebar(); updateChip(); renderLibBanner();
  if (state.view === 'home') { renderHome(); syncTop(); return; }
  if (state.view === 'log') { renderLogs(); syncTop(); return; }
  if (state.view === 'graph') { renderGraphView(); syncTop(); return; }
  if (state.view === 'ai') { renderAi(); syncTop(); return; }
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
function v5TrendSvg() {
  const V = V5.TREND, W = 760, H = 214, L = 10, R = 10, T = 34, B = 28;
  const max = 54, n = V.length;
  const pts = V.map((v, i) => [L + i * (W - L - R) / (n - 1), T + (1 - v / max) * (H - T - B)]);
  const line = v5SmoothPath(pts);
  const area = line + ' L ' + pts[n - 1][0].toFixed(1) + ' ' + (H - B) + ' L ' + pts[0][0].toFixed(1) + ' ' + (H - B) + ' Z';
  const pk = 26; // 视觉峰值点（次高点，气泡不贴边）
  const px = pts[pk][0], py = pts[pk][1];
  const today = new Date(); const days = [];
  for (let i = 0; i < 6; i++) {
    const d = new Date(today.getTime() - (30 - 5 - i * 5) * 86400000);
    days.push({ x: L + (5 + i * 5) * (W - L - R) / 29, t: (d.getMonth() + 1) + '/' + d.getDate() });
  }
  const dk = new Date(today.getTime() - (29 - pk) * 86400000);
  const kl = (dk.getMonth() + 1) + '/' + dk.getDate();
  const tipLeft = (px / W * 100).toFixed(2), tipTop = (py / H * 100).toFixed(2);
  const tipShift = (px / W) > 0.62 ? 'transform:translate(-100%,-100%);margin-left:14px' : '';
  return `
  <div class="hm-chart" data-tip-l="${tipLeft}" data-tip-t="${tipTop}">
    <svg viewBox="0 0 ${W} ${H}" style="font-family:inherit">
      <defs>
        <linearGradient id="v5area" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#141518" stop-opacity=".20"/>
          <stop offset=".55" stop-color="#141518" stop-opacity=".07"/>
          <stop offset="1" stop-color="#141518" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <line x1="${L}" y1="${H - B}" x2="${W - R}" y2="${H - B}" stroke="#EDEFF4" stroke-width="1"/>
      <path d="${area}" fill="url(#v5area)"/>
      <path d="${line}" fill="none" stroke="#141518" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>
      <line x1="${px.toFixed(1)}" y1="${(py + 6).toFixed(1)}" x2="${px.toFixed(1)}" y2="${H - B}" stroke="#141518" stroke-opacity=".42" stroke-width="1.2" stroke-dasharray="3 4"/>
      <circle cx="${px.toFixed(1)}" cy="${(py + 6).toFixed(1)}" r="5" fill="#fff" stroke="#141518" stroke-width="3"/>
      ${days.map(d => `<text x="${d.x.toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#9CA0AA">${d.t}</text>`).join('')}
    </svg>
    <div class="hm-tip" style="left:${tipLeft}%;top:${tipTop}%;${tipShift}">${kl} · 新增 ${V[pk]} 条<small>峰值 · 最近 30 天</small></div>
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
  const tcol = ['#141518', '#3E4148', '#6A6E78', '#9CA0AA'];
  const typeRows = tlist.map((t, i) => {
    const name = (TYPES[t] || TYPES.md).label;
    return `<div class="hm-type-row"><span class="hm-type-name">${esc(name)}</span><span class="hm-bar"><i style="width:${Math.max(8, Math.round(tcount[t] / tmax * 100))}%;background:${tcol[i] || '#B3B7C0'}"></i></span><span class="hm-type-n">${tcount[t]}</span></div>`;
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

      <div class="hm-card hm-trend">
        <div class="hm-card-head"><span class="hm-h">近 30 天入库趋势</span><button class="pill" title="演示数据">近 30 天 ▾</button></div>
        ${v5TrendSvg()}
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
          <input id="homeAiInput" type="text" autocomplete="off" spellcheck="false" placeholder="问问你的知识库…">
          <span class="hm-chip-tag">深度</span>
        </div>
        <div class="hm-ai-sugs">
          <button class="hm-sug" data-action="ai-ask" data-q="Seedream 还是 Midjourney？">Seedream 还是 Midjourney？</button>
          <button class="hm-sug" data-action="ai-ask" data-q="精修验收标准有哪些">精修验收标准有哪些</button>
        </div>
        <button class="btn-black hm-ai-go" data-action="v5-ai-run"><svg class="ic"><use href="#i-sparkle"/></svg>开始分析</button>
        ${aiReady
      ? `<div class="hm-ai-note">DeepSeek 已连接 · 仅白名单可出网</div>`
      : `<div class="hm-ai-note link" data-action="settings" title="打开设置 → AI 服务">DeepSeek 未连接 · 点击去设置 / 连接测试</div>`}`}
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
  const gs = $('#gsearch'); if (gs) gs.value = q;
  const gc = $('#gclear'); if (gc) gc.hidden = false;
  if (state.view !== 'ai') enterAiMode();
  aiBegin(q);
}

function initV5() {
  v5EnsureChrome();
  document.addEventListener('click', function (e) {
    const el = e.target && e.target.closest ? e.target.closest('[data-action]') : null; if (!el) return;
    const a = el.dataset.action;
    if (a === 'v5-open') { e.preventDefault(); e.stopPropagation(); v5OpenItem(el.dataset.id); }
    else if (a === 'v5-go-review') { e.preventDefault(); e.stopPropagation(); v5GoReview(); }
    else if (a === 'v5-go-wl') { e.preventDefault(); e.stopPropagation(); setView('all'); state.onlyWl = true; renderAll(); }
    else if (a === 'v5-ai-run') { e.preventDefault(); e.stopPropagation(); v5HomeAiRun(); }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target && e.target.id === 'homeAiInput') { e.preventDefault(); e.stopPropagation(); v5HomeAiRun(); }
  }, true);

  state.view = 'home';
  const ws = $('#workspace');
  if (ws) {
    ws.classList.remove('single', 'log-mode', 'graph-mode', 'ai-mode');
    ws.classList.add('home-mode');
  }
  renderAll();
}
