/* ═══════════════ 侧栏 / 总渲染 / 视图（v4.0 覆盖） ═══════════════ */
function renderSidebar() {
  const active = activeItems();
  const searching = !!state.search.trim();
  const inboxN = active.filter(i => i.category === '未分类').length;
  const recentN = state.recent.map(id => ITEMS.find(i => i.id === id)).filter(i => i && !i.deletedAt).length;
  const navDefs = [
    { view: 'all', label: '全部资料', icon: 'i-book', count: active.length },
    { view: 'inbox', label: '收件箱', icon: 'i-inbox', count: inboxN, alert: true },
    { view: 'starred', label: '收藏', icon: 'i-star', count: active.filter(i => i.starred).length },
    { view: 'recent', label: '最近查看', icon: 'i-clock', count: recentN },
    { view: 'trash', label: '回收站', icon: 'i-trash', count: ITEMS.filter(i => i.deletedAt && (i.lib || 'lib_ds') === state.library).length }
  ];
  const noNavActive = state.view === 'spec' || state.view === 'log' || state.view === 'graph' || state.view === 'ai' || searching || state.onlyWl || (state.view === 'all' && (state.category || state.tag));
  let navHtml = navDefs.map(n => {
    const on = !noNavActive && state.view === n.view;
    const badge = n.count > 0 ? `<span class="count ${n.alert ? 'pill' : ''}">${n.count}</span>` : '<span class="count"></span>';
    return `<button class="nav-item ${on ? 'active' : ''}" title="${n.label}" data-action="nav" data-view="${n.view}"><svg class="ic"><use href="#${n.icon}"/></svg><span>${n.label}</span>${badge}</button>`;
  }).join('');
  navHtml += `<button class="nav-item ${state.view === 'graph' ? 'active' : ''}" title="关键词关系谱：以关键词为中心查看关联文件" data-action="nav" data-view="graph"><svg class="ic"><use href="#i-graph"/></svg><span>关键词图谱</span><span class="count">${state.view === 'graph' && GRAPH.total ? GRAPH.total : ''}</span></button>`;
  navHtml += `<button class="nav-item ${state.view === 'ai' ? 'active' : ''}" title="智能分析：把问题交给 DeepSeek，结合库内白名单资料做跨文件判断" data-action="ai-open"><svg class="ic"><use href="#i-sparkle"/></svg><span>智能分析</span><span class="count">${isSensitive() ? '已禁用' : (AI.on && AI.connected ? '已连接' : '未连接')}</span></button>`;
  navHtml += `<button class="nav-item ${state.view === 'log' ? 'active' : ''}" title="操作日志：文件日志 + 软件日志" data-action="nav" data-view="log"><svg class="ic"><use href="#i-log"/></svg><span>操作日志</span><span class="count">${APP_LOGS.length}</span></button>`;
  navHtml += `<button class="nav-item ${state.view === 'spec' ? 'active' : ''}" title="数据格式规范" data-action="nav" data-view="spec"><svg class="ic"><use href="#i-db"/></svg><span>数据格式</span><span class="count">v4.0</span></button>`;
  navHtml += `<button class="nav-item" title="设置" data-action="settings"><svg class="ic"><use href="#i-settings"/></svg><span>设置</span></button>`;
  $('#sideNav').innerHTML = navHtml;

  const cats = CATS.filter(c => active.some(i => i.category === c.name) || state.category === c.name);
  $('#sideCats').innerHTML = cats.map(c => {
    const n = active.filter(i => i.category === c.name).length;
    const on = state.view === 'all' && !searching && state.category === c.name;
    return `<button class="nav-item ${on ? 'active' : ''}" title="${esc(c.name)}（${n}）" data-action="cat" data-cat="${esc(c.name)}"><i class="cd" style="background:${c.color}"></i><span>${esc(c.name)}</span><span class="count">${n}</span></button>`;
  }).join('');

  const tagCount = {};
  active.forEach(i => i.tags.forEach(t => { tagCount[t] = (tagCount[t] || 0) + 1; }));
  const tags = Object.keys(tagCount).sort((a, b) => tagCount[b] - tagCount[a] || a.localeCompare(b, 'zh'));
  $('#sideTags').innerHTML = tags.map(t => {
    const on = state.view === 'all' && !searching && state.tag === t;
    return `<button class="side-tag ${on ? 'active' : ''}" data-action="tag" data-tag="${esc(t)}">${esc(t)}<span class="n">${tagCount[t]}</span></button>`;
  }).join('') || '<span class="list-hint">还没有标签</span>';

  const bk = (typeof BACKUPS !== 'undefined' && BACKUPS.length) ? (BACKUPS.find(b => b.cur) || BACKUPS[0]) : null;
  $('#storageCard').innerHTML = `
    <div class="sc-top"><svg class="ic"><use href="#i-db"/></svg><span>${esc(curLib().name)}</span><b>${isSensitive() ? '敏感库' : '通用库'}</b></div>
    <div class="sc-bar"><i></i></div>
    <div class="sc-note">${active.length} 篇资料 · ${ITEMS.filter(i => i.deletedAt && (i.lib || 'lib_ds') === state.library).length} 条在回收站</div>
    <div class="sc-note"><span class="sc-ok"><svg class="ic"><use href="#i-check"/></svg>最近备份：${bk ? '今天 ' + esc(bk.at.slice(11, 16)) : '—'} · 已校验</span></div>
    <div class="sc-note dim">K:\\databack001\\归墟知识库 · 查看版本 →</div>`;
}

function renderLibBanner() {
  const el = $('#libBanner'); if (!el) return;
  const lib = curLib();
  if (lib.mode !== 'sensitive') { el.hidden = true; el.innerHTML = ''; return; }
  el.hidden = false;
  el.innerHTML = `<svg class="ic"><use href="#i-shield"/></svg><span>当前为<b>敏感库「${esc(lib.name)}」</b>：库内全部内容禁止触发任何出网请求（智能分析 / 总结页外部引擎 / 网页抓取 / 邮箱 / 外链）。本地搜索、阅读、E0/E1 总结、图谱、备份照常。</span><button data-action="lib-policy">查看库策略</button>`;
}

function updateChip() {
  const chip = $('#localChip'); if (!chip) return;
  const sens = isSensitive(), ai = AI.on && AI.connected;
  chip.className = 'local-chip' + (sens ? ' sens' : '');
  let tx;
  if (sens) tx = '敏感库 · 禁止出网' + (ai ? '（DeepSeek 已连接，本库不可用）' : '');
  else tx = ai ? '智能分析 · DeepSeek 已连接' : '本地模式 · 无云端';
  chip.innerHTML = '<i class="dot-ok"></i><span class="lc-tx">' + esc(tx) + '</span>';
  chip.title = sens ? '当前知识库为敏感库：任何内容禁止触发出网请求' : (ai ? '已连接 DeepSeek：仅在确认卡点「开始分析」后才发送白名单内的资料' : '所有数据保存在本机，不联网、不上传');
  renderLibSwitch();
  syncAiBtn();
}
function renderLibSwitch() {
  const box = $('#libSwitch'); if (!box) return;
  const lib = curLib();
  box.innerHTML = '<select id="libSel" title="切换知识库">' + LIBRARIES.map(l => '<option value="' + l.id + '"' + (l.id === state.library ? ' selected' : '') + '>' + esc(l.name) + '</option>').join('') + '</select>' +
    '<span class="lib-badge' + (lib.mode === 'sensitive' ? ' sens' : '') + '">' + (lib.mode === 'sensitive' ? '敏感库' : '通用库') + '</span>';
}
function syncAiBtn() {
  const b = $('#btnAi'); if (!b) return;
  const q = ($('#gsearch').value || '').trim();
  const sens = isSensitive();
  b.classList.toggle('off', sens);
  if (state.view === 'ai') { b.disabled = false; b.title = sens ? '敏感库已禁用外部引擎（点击查看说明）' : (AI.stage === 'done' ? '把输入框里的话作为追问发给 DeepSeek' : '继续分析'); return; }
  b.disabled = !q && !sens;
  b.title = sens ? '敏感库已禁用外部引擎（点击查看说明）' : (!q ? '请先输入要分析的问题' : '把搜索词交给 DeepSeek，结合库内白名单资料做跨文件分析');
}

function renderAll() {
  renderSidebar();
  updateChip();
  renderLibBanner();
  if (state.view === 'log') { renderLogs(); return; }
  if (state.view === 'graph') { renderGraphView(); return; }
  if (state.view === 'ai') { renderAi(); return; }
  renderList();
  renderDetail();
}

function setView(view) {
  if (view !== 'ai' && state.view === 'ai') exitAi(true);
  state.view = view; state.category = null; state.tag = null; clearSearchUI(); state.detailTab = 'body'; state.onlyWl = false; state.sel = new Set();
  if (view === 'log') { state.logQuery = ''; state.logScope = ''; }
  const ws = $('#workspace');
  ws.classList.toggle('single', view === 'spec');
  ws.classList.toggle('log-mode', view === 'log');
  ws.classList.toggle('graph-mode', view === 'graph');
  ws.classList.remove('ai-mode');
  { const aw = $('#aiWrap'); if (aw) aw.hidden = true; }
  if (view === 'graph') {
    graphEnter();
    pushAppLog('graph_view', '打开关键词关系谱：当前关键词「' + GRAPH.kw + '」', { method: 'ui_click', feature: 'graph', silent: true, details: { keyword: GRAPH.kw, scope: GRAPH.scope } });
    renderSidebar(); updateChip(); renderLibBanner();
    return;
  }
  renderAll();
  if (view === 'log') { pushAppLog('log_view', '打开操作日志中心', { method: 'ui_click', feature: 'log', silent: true }); renderLogs(); $('#logWrap').scrollTop = 0; }
  else if (view === 'spec') $('#specWrap').scrollTop = 0;
  else $('#detailPane').scrollTop = 0;
  $('#listScroll').scrollTop = 0;
}

function openItem(id) {
  const it = ITEMS.find(i => i.id === id);
  if (it && !it.deletedAt) {
    logItem(it, 'read', '在详情页打开阅读（v' + ((it.versions && it.versions.length) || 1) + '）', { method: 'ui_click', details: { view: 'detail', source_page: state.view === 'log' ? 'log' : state.view } });
    pushAppLog('item_open', '打开条目 ' + id + '「' + it.title + '」（同时写入该文件日志 read）', { silent: true, details: { item_id: id } });
  }
  state.selectedId = id;
  state.detailTab = (it && it.sum) ? 'summary' : 'body';
  state.recent = [id, ...state.recent.filter(x => x !== id)].slice(0, 12);
  renderAll();
  $('#detailPane').scrollTop = 0;
}

/* ── 切换知识库 ── */
function switchLib(id) {
  if (state.library === id) return;
  const lib = LIBRARIES.find(l => l.id === id); if (!lib) return;
  if (state.view === 'ai') exitAi(true);
  state.library = id; state.category = null; state.tag = null; clearSearchUI();
  state.sel = new Set(); state.onlyWl = false; state.selectedId = null; state.detailTab = 'body';
  pushAppLog('library_switch', '切换知识库 →「' + lib.name + '」（' + (lib.mode === 'sensitive' ? '敏感库' : '通用库') + '）', { feature: 'library', silent: true, details: { library_id: id, library_mode: lib.mode } });
  if (state.view === 'graph') { GRAPH.inited = false; }
  renderAll();
  if (state.view === 'graph') { GRAPH.bound = false; $('#graphWrap').innerHTML = ''; graphEnter(); renderAll(); }
  toast('已切换到「' + lib.name + '」· ' + (lib.mode === 'sensitive' ? '敏感库：任何内容禁止出网' : '通用库'));
}

/* ═══════════════ 列表（v4.0 覆盖：白名单标记 / 多选 / 一句话摘要） ═══════════════ */
function currentList() {
  const active = activeItems();
  const q = state.search.trim();
  if (q) {
    const tokens = q.split(/\s+/).filter(Boolean);
    const wlTok = tokens.find(t => /^wl:/i.test(t));
    const wlv = wlTok ? wlTok.slice(3).toLowerCase() : '';
    const kw = tokens.filter(t => t !== wlTok).map(t => t.replace(/^#/, '').toLowerCase());
    let res = active.filter(it => {
      if (wlv && wlState(it) !== wlv) return false;
      const one = (it.sum && it.sum.one_liner) || '';
      const hay = (it.title + ' ' + it.category + ' ' + it.tags.join(' ') + ' ' + (it.summary || []).join(' ') + ' ' + one + ' ' + it.body).toLowerCase();
      return kw.every(w => hay.includes(w));
    });
    if (state.onlyWl) res = res.filter(it => wlState(it) === 'active');
    return { title: `搜索「${clamp(q, 6)}」`, items: res, kind: 'search' };
  }
  if (state.view === 'trash') return { title: '回收站', items: ITEMS.filter(i => i.deletedAt && (i.lib || 'lib_ds') === state.library), kind: 'trash' };
  if (state.view === 'inbox') return { title: '收件箱', items: active.filter(i => i.category === '未分类'), kind: 'inbox' };
  if (state.view === 'starred') return { title: '收藏', items: active.filter(i => i.starred), kind: 'starred' };
  if (state.view === 'recent') {
    const seen = new Set(), arr = [];
    state.recent.forEach(id => { const it = ITEMS.find(i => i.id === id); if (it && !it.deletedAt && (it.lib || 'lib_ds') === state.library && !seen.has(id)) { seen.add(id); arr.push(it); } });
    return { title: '最近查看', items: arr, kind: 'recent' };
  }
  let items = active;
  if (state.category) items = items.filter(i => i.category === state.category);
  if (state.tag) items = items.filter(i => i.tags.includes(state.tag));
  if (state.onlyWl) items = items.filter(it => wlState(it) === 'active');
  const title = state.category ? state.category : state.tag ? '#' + state.tag : (state.onlyWl ? '白名单生效' : '全部资料');
  return { title, items, kind: 'all' };
}

function renderList() {
  const cur = currentList();
  const items = sortItems(cur.items);
  if (!items.some(i => i.id === state.selectedId)) {
    state.selectedId = items.length ? items[0].id : null;
    state.detailTab = (items[0] && items[0].sum) ? 'summary' : 'body';
  }
  const searching = !!state.search.trim();
  $('#listTitle').textContent = cur.title;
  $('#listCount').textContent = cur.kind === 'trash' ? `${items.length} 条` : searching ? `${items.length} 条` : `共 ${items.length} 篇`;

  const f = $('#listFilters');
  let fh = '';
  const hints = {
    inbox: '还没归类的资料先落在这里；补好分类与标签后自动归档。',
    trash: '删除的资料保留 30 天，可还原或彻底删除。',
    starred: '标星的资料，随时调用的常用件。',
    recent: '按你最近打开的顺序排列。',
    search: `在全部资料中找到 ${items.length} 条 · 支持 #标签、wl:active/stale/pending/none 与多词检索`
  };
  if (cur.kind === 'all') {
    const chips = [];
    if (state.category) chips.push(`<span class="filter-chip">分类：${esc(state.category)}<button data-action="clearFilter" title="移除筛选"><svg class="ic"><use href="#i-close"/></svg></button></span>`);
    if (state.tag) chips.push(`<span class="filter-chip">#${esc(state.tag)}<button data-action="clearFilter" title="移除筛选"><svg class="ic"><use href="#i-close"/></svg></button></span>`);
    if (state.onlyWl) chips.push(`<span class="filter-chip">白名单生效<button data-action="onlywl" title="移除筛选"><svg class="ic"><use href="#i-close"/></svg></button></span>`);
    if (!searching) chips.push(`<button class="chip-toggle ${state.onlyWl ? 'on' : ''}" data-action="onlywl" title="只显示白名单生效的条目">仅看白名单</button>`);
    fh = chips.join('');
  } else if (hints[cur.kind]) {
    fh = `<span class="list-hint">${hints[cur.kind]}</span>`;
  }
  f.hidden = !fh; f.innerHTML = fh;
  renderListLogHint(searching ? state.search.replace(/wl:\w+/ig, '').trim() : '', items.length);

  const box = $('#listScroll');
  if (!items.length) {
    const map = {
      inbox: ['i-inbox', '收件箱是空的', '导入或随手记下的资料会先放这里，整理好再归档。'],
      starred: ['i-star', '还没有收藏', '在资料详情右上角点星标，常用的就会出现在这里。'],
      trash: ['i-trash', '回收站是空的', '删掉的资料会在这里保留 30 天。'],
      recent: ['i-clock', '还没有查看记录', '打开任意一篇资料后，它会出现在这里。'],
      search: ['i-search', '没有找到相关资料', '换个关键词试试；也可只输入标签，如 #精修；或按白名单筛选，如 wl:active。']
    };
    const e = map[cur.kind] || ['i-book', '还没有资料', state.onlyWl ? '当前库还没有白名单生效的条目；打开条目 → 白名单 → 加入白名单。' : '把文档、网页或笔记导入进来，开始建立你的本地知识库。'];
    box.innerHTML = `<div class="empty"><div class="em-ic"><svg class="ic"><use href="#${e[0]}"/></svg></div><h3>${e[1]}</h3><p>${e[2]}</p>${cur.kind === 'all' && !state.onlyWl ? '<button class="btn btn-primary sm" data-action="import" style="height:32px;padding:0 13px"><svg class="ic"><use href="#i-plus"/></svg>导入资料</button>' : ''}</div>`;
  } else {
    box.innerHTML = items.map(it => {
      const T = TYPES[it.type] || TYPES.md; const on = it.id === state.selectedId;
      const hasSum = !!(it.sum && it.sum.one_liner);
      const snippet = hasSum ? it.sum.one_liner : (it.summary && it.summary.length ? it.summary[0] : plainText(it.body).slice(0, 80));
      const tags = it.tags; const wst = wlState(it);
      const selOn = state.sel.has(it.id);
      return `<div class="list-row">
        <button class="li-check ${selOn ? 'on' : ''}" data-action="sel" data-id="${it.id}" title="选择以批量标记白名单" aria-label="选择"><svg class="ic"><use href="#i-check"/></svg></button>
        <button class="list-item ${on ? 'active' : ''}" data-action="open" data-id="${it.id}">
        <div class="li-top">
          <span class="type-ic" style="background:${T.bg};color:${T.color}"><svg class="ic"><use href="#${T.icon}"/></svg></span>
          <span class="li-title">${esc(it.title)}</span>
          ${it.starred ? '<svg class="ic star-mark"><use href="#i-star-fill"/></svg>' : ''}
        </div>
        <p class="li-snippet">${esc(snippet)}</p>
        <div class="li-meta">
          ${(it.category === '未分类' && cur.kind !== 'inbox' && cur.kind !== 'trash') ? '<span class="mini-flag">待整理</span>' : ''}
          ${wst !== 'none' ? `<span class="li-wl ${wst}" title="${esc(WL_META[wst].t)}">${wst === 'active' ? '白名单' : '白名单·' + esc(WL_META[wst].t.replace('白名单 · ', ''))}</span>` : ''}
          ${(it.sum) ? '<span class="li-sum" title="已有总结页">总结</span>' : ''}
          ${tags.slice(0, 2).map(t => `<span class="li-tag">#${esc(t)}</span>`).join('')}
          ${tags.length > 2 ? `<span class="li-tag more">+${tags.length - 2}</span>` : ''}
          <span class="li-date">${shortDate(it.updatedAt)}</span>
        </div>
        </button>
      </div>`;
    }).join('');
  }
  renderBatchBar();
  $('#listFoot').innerHTML = items.length
    ? `<span>已显示 ${items.length} 条 · 仅本机</span><span>${WL_META && activeItems().some(i => wlState(i) === 'active') ? '白名单 ' + activeItems().filter(i => wlState(i) === 'active').length + ' 篇' : '索引 0.03 s'}</span>`
    : '<span>仅本机 · 无需联网</span><span>本地索引</span>';
}

function renderBatchBar() {
  const bar = $('#batchBar'); if (!bar) return;
  const n = state.sel.size;
  if (!n) { bar.hidden = true; bar.innerHTML = ''; return; }
  bar.hidden = false;
  bar.innerHTML = `<span class="bb-n">已选 <b>${n}</b> 篇</span>
    <button class="btn btn-soft sm" data-action="batch-add"><svg class="ic"><use href="#i-shield"/></svg>加入白名单</button>
    <button class="btn btn-ghost sm" data-action="batch-rm">移出白名单</button>
    <button class="link-mini" data-action="batch-clear">取消选择</button>`;
}

function batchWhitelist(add) {
  const ids = [...state.sel];
  let ok = 0, skip = 0, fail = 0;
  if (isSensitive()) { toast('敏感库中白名单不生效，已取消批量操作'); return; }
  ids.forEach(id => {
    const it = ITEMS.find(i => i.id === id); if (!it) { fail++; return; }
    const st = (it.wl && it.wl.state) || 'none';
    if (add) {
      if (st === 'active') { skip++; return; }
      wlApply(it, ['ai_analysis', 'summary_external'], '', 'whitelist_batch_mark'); ok++;
    } else {
      if (!it.wl) { skip++; return; }
      wlClear(it); ok++;
    }
  });
  state.sel = new Set();
  pushAppLog('whitelist_batch_mark', '批量' + (add ? '加入' : '移出') + '白名单：成功 ' + ok + '、跳过 ' + skip + '、失败 ' + fail, { feature: 'whitelist', silent: true, details: { op: add ? 'add' : 'remove', ok, skip, fail } });
  renderAll();
  toast((add ? '批量加入白名单' : '批量移出白名单') + '：成功 ' + ok + '、跳过 ' + skip + '、失败 ' + fail);
}

/* ═══════════════ 通用确认弹窗 ═══════════════ */
const DLG = { cb: null, req: '' };
function confirmDlg(o) {
  DLG.cb = o.onOk || null; DLG.req = o.reqText || '';
  $('#cfTitle').textContent = o.title || '请确认';
  $('#cfDesc').textContent = o.desc || '';
  $('#cfBody').innerHTML = o.html || '';
  const ok = $('#cfOk'); ok.textContent = o.okLabel || '确认';
  ok.className = 'btn ' + (o.danger ? 'btn-danger-soft' : 'btn-primary');
  openModal('confirm');
  const inp = $('#cfReq'); if (inp) setTimeout(() => inp.focus(), 60);
}

/* ═══════════════ 详情（v4.0 覆盖：白名单行 / 总结页签 / 返回分析条） ═══════════════ */
function renderDetail() {
  const box = $('#detail');
  const item = ITEMS.find(i => i.id === state.selectedId);
  if (!item) {
    box.innerHTML = `<div class="detail-empty"><svg class="ic"><use href="#i-book"/></svg><span>从左侧选一篇资料开始阅读</span></div>`;
    return;
  }
  const T = TYPES[item.type] || TYPES.md;
  const isTrash = !!item.deletedAt;
  const chunks = buildChunks(item);
  const chars = plainChars(item.body);
  let tab = state.detailTab;
  if (!['summary', 'body', 'json', 'ver', 'log'].includes(tab)) tab = item.sum ? 'summary' : 'body';
  const catOpts = CATS.map(c => `<option value="${esc(c.name)}" ${c.name === item.category ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
  const tagChips = item.tags.map(t => `<span class="tag-chip">#${esc(t)}${isTrash ? '' : `<button data-action="untag" data-tag="${esc(t)}" title="移除标签">×</button>`}</span>`).join('');

  /* 一行摘要条（有总结）或旧 AI 摘要卡（无总结） */
  let sumBar = '';
  if (!isTrash && item.sum) {
    sumBar = `<div class="sum-bar">
      <span class="sb-lb">总结</span>
      <span class="sb-tx"><b>一句话：</b>${esc(item.sum.one_liner)}</span>
      ${sumBadge(item)}
      <button class="link-mini" data-action="tab" data-tab="summary">查看总结页 →</button>
    </div>`;
  } else if (!isTrash && item.summary && item.summary.length) {
    sumBar = `<div class="ai-card">
      <div class="ai-head">
        <span class="ai-title"><svg class="ic"><use href="#i-sparkle"/></svg>本地摘要</span>
        <span class="ai-sub">本机规则生成 · 可作为检索入口</span>
        <button class="link-mini" data-action="sum-gen" title="生成结构化总结页"><svg class="ic"><use href="#i-note"/></svg>生成总结页</button>
      </div>
      <ul>${item.summary.map(s => `<li>${esc(s)}</li>`).join('')}</ul>
    </div>`;
  }

  /* 白名单行 */
  const wst = wlState(item);
  let wlBtns = '';
  if (wst === 'none') wlBtns = `<button class="btn btn-soft sm" data-action="wl-add"><svg class="ic"><use href="#i-shield"/></svg>加入白名单</button>`;
  else if (wst === 'active') wlBtns = `<button class="btn btn-ghost sm" data-action="wl-rm">移出白名单</button>`;
  else if (wst === 'stale') wlBtns = `<button class="btn btn-soft sm" data-action="wl-reconfirm">按当前内容重新确认</button><button class="btn btn-ghost sm" data-action="wl-rm">移出</button>`;
  else if (wst === 'pending') wlBtns = `<button class="btn btn-soft sm" data-action="wl-relabel">重新标记</button><button class="btn btn-ghost sm" data-action="wl-rm">移出</button>`;
  else wlBtns = `<button class="btn btn-ghost sm" data-action="lib-policy">查看库策略</button>`;
  const wlRow = isTrash ? '' : `<div class="wl-row">${wlBadge(item)}<div class="wl-txt">${esc(wlInfoLine(item))}</div><div class="wl-acts">${wlBtns}</div></div>`;

  const aiReturn = (AI.returnTo && !isTrash) ? `<div class="sum-note" style="margin-top:0;margin-bottom:12px"><span>来自智能分析 · 你正在核对被引用的原文</span><span class="acts"><button class="btn btn-soft sm" data-action="ai-return">返回分析</button></span></div>` : '';

  const actions = isTrash ? `
      <button class="btn btn-soft sm" data-action="restore"><svg class="ic"><use href="#i-restore"/></svg>还原</button>
      <button class="btn btn-danger-soft sm" data-action="purge"><svg class="ic"><use href="#i-trash"/></svg>彻底删除</button>` : `
      <button class="icon-btn ${item.starred ? 'star-on' : ''}" data-action="star" title="${item.starred ? '取消收藏' : '收藏'}"><svg class="ic"><use href="#${item.starred ? 'i-star-fill' : 'i-star'}"/></svg></button>
      <button class="btn btn-soft sm" data-action="ctx" title="复制为 AI 上下文：打包成 AI 可直接读取的格式"><svg class="ic"><use href="#i-sparkle"/></svg><span class="btn-tx">复制为 AI 上下文</span></button>
      <button class="icon-btn" data-action="export" title="导出为 Markdown 文件"><svg class="ic"><use href="#i-download"/></svg></button>
      <button class="icon-btn danger-hover" data-action="delete" title="移入回收站"><svg class="ic"><use href="#i-trash"/></svg></button>`;

  let tabBody;
  if (tab === 'summary') tabBody = sumPanel(item, isTrash);
  else if (tab === 'json') tabBody = jsonPanel(item);
  else if (tab === 'ver') tabBody = verPanel(item);
  else if (tab === 'log') tabBody = logPanel(item);
  else tabBody = `<article class="md">${mdToHtml(item.body)}</article>`;

  const sumTag = item.sum ? (item.sum.status === 'confirmed' ? '已确认' : item.sum.status === 'stale' ? '已过期' : '草稿') : '未生成';

  box.innerHTML = `
    <div class="detail-top">
      <div class="crumbs"><span>${isTrash ? '回收站' : esc(curLib().name)}</span><i>›</i><span>${esc(item.category)}</span><i>›</i><span class="cur">${esc(item.title)}</span></div>
      <div class="detail-actions">${actions}</div>
    </div>
    <div class="detail-inner">
      ${aiReturn}
      ${isTrash ? `<div class="trash-banner"><svg class="ic"><use href="#i-trash"/></svg><span>此资料于 ${esc(item.deletedAt)} 移入回收站，30 天后自动清理；期间可随时还原。</span></div>` : ''}
      <h1 class="doc-title">${esc(item.title)}</h1>
      <div class="doc-meta">
        <span class="badge" style="color:${T.color};background:${T.bg}">${T.label}</span>
        <span class="meta-cat">分类
          <span class="sel-wrap"><select data-role="category" ${isTrash ? 'disabled' : ''}>${catOpts}</select><svg class="ic"><use href="#i-chevron-down"/></svg></span>
        </span>
        <span class="sep">·</span>
        <span>来源 <b class="src">${esc(item.source.label)}</b></span>
        <span class="sep">·</span>
        <span>导入 ${esc(item.createdAt.slice(0, 10))}</span>
        <span class="sep">·</span>
        <span>${chars} 字 · ${chunks.length} 个分块</span>
      </div>
      <div class="tag-row">${tagChips}${isTrash ? '' : '<input class="tag-input" id="tagInput" placeholder="＋ 标签，回车" maxlength="14" autocomplete="off">'}</div>
      <div class="doc-path">存放位置 <code>data/知识库/${esc(curLib().name)}/${esc(item.id)}/</code></div>
      ${wlRow}
      ${sumBar}
      <div class="detail-tabs">
        <button class="dtab ${tab === 'summary' ? 'active' : ''}" data-action="tab" data-tab="summary">总结<span class="mono-n">${sumTag}</span></button>
        <button class="dtab ${tab === 'body' ? 'active' : ''}" data-action="tab" data-tab="body">正文</button>
        <button class="dtab ${tab === 'json' ? 'active' : ''}" data-action="tab" data-tab="json">结构化数据<span class="mono-n">JSON</span></button>
        <button class="dtab ${tab === 'ver' ? 'active' : ''}" data-action="tab" data-tab="ver">版本<span class="mono-n">${item.versions.length}</span></button>
        <button class="dtab ${tab === 'log' ? 'active' : ''}" data-action="tab" data-tab="log">操作日志<span class="mono-n">${getItemLogs(item).length}</span></button>
      </div>
      <div class="tab-body">${tabBody}</div>
    </div>`;
}

/* ── 白名单弹窗与动作 ── */
let WL_TARGET = null;
function openWlDlg(it, relabel) {
  WL_TARGET = it.id;
  const sc = (it.wl && it.wl.scopes) || ['ai_analysis', 'summary_external'];
  const st = wlState(it);
  if (st === 'blocked') { toast('敏感库中白名单不生效，无法标记'); return; }
  $('#wlTitle').textContent = relabel ? '重新标记白名单' : '加入白名单';
  $('#wlSub').textContent = '「' + it.title + '」 · ' + it.id;
  $('#wlBody').innerHTML = `
    <p class="code-note" style="margin-top:0">白名单 = 内容出站白名单：只有标记生效的条目，才会被外部引擎（DeepSeek 智能分析、总结页外部引擎）选为输入。标记随 <code>正文.md</code> frontmatter 持久保存；<b>不升版本、不写版本快照</b>；绑定内容指纹，正文一改即自动失效。</p>
    <div class="set-row"><div class="txt"><div class="t">受信任范围（可多选）</div><div class="d">用途不匹配时仍不会出站</div></div></div>
    <label class="ai-check-row"><input type="checkbox" id="wlScAi" ${sc.includes('ai_analysis') ? 'checked' : ''}> 智能分析（DeepSeek 跨文件判断）</label>
    <label class="ai-check-row"><input type="checkbox" id="wlScSum" ${sc.includes('summary_external') ? 'checked' : ''}> 总结页外部引擎（E2）</label>
    <div class="ai-field" style="margin-top:6px"><span class="lb">备注（选填）</span><input type="text" id="wlNote" maxlength="40" placeholder="例如：精修验收主标准" value="${esc((it.wl && it.wl.note) || '')}"></div>
    <p class="code-note">不会发生的事：不修改正文内容、不改变版本号、不出现在版本快照里；只有「生效」状态才会放行。</p>`;
  openModal('wl');
}
function wlDlgOk() {
  const it = ITEMS.find(i => i.id === WL_TARGET); if (!it) return;
  const sc = [];
  if ($('#wlScAi') && $('#wlScAi').checked) sc.push('ai_analysis');
  if ($('#wlScSum') && $('#wlScSum').checked) sc.push('summary_external');
  if (!sc.length) { toast('请至少勾选一个受信任范围'); return; }
  const note = ($('#wlNote') && $('#wlNote').value || '').trim();
  const relabel = wlState(it) === 'pending';
  wlApply(it, sc, note, 'whitelist_mark');
  closeModal();
  renderAll();
  toast(relabel ? '已重新标记白名单（' + it.wl.mark_id + '）' : '已加入白名单（' + it.wl.mark_id + '）· 不升版本');
}
function wlRemove(it) {
  confirmDlg({
    title: '移出白名单', desc: '「' + it.title + '」', okLabel: '移出白名单', danger: true,
    html: `<p class="code-note" style="margin-top:0">移出后该条目不参与任何外部引擎输入；只清标记，<b>不动正文、不升版本</b>。事件写入操作日志（哈希链）。</p>`,
    onOk: () => { wlClear(it); renderAll(); toast('已移出白名单'); }
  });
}
function wlReconfirm(it) {
  const sc = (it.wl && it.wl.scopes) || ['ai_analysis', 'summary_external'];
  wlApply(it, sc, (it.wl && it.wl.note) || '', 'whitelist_reconfirm');
  renderAll();
  toast('已按当前内容重新确认（' + it.wl.mark_id + '）');
}
