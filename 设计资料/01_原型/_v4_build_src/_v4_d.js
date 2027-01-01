/* ═══════════════ 关键词关系谱 v1.1（标签结构化匹配 / 四档范围 / 虚线边 / 双计数 / 导出） ═══════════════ */
const G = { cap: 24 };
const GTAG = { list: [], byKey: {} };
const GTAG_ALIAS = { '验收标准': '验收', '修图': '精修' };

function graphTagTable() {
  const m = {};
  activeItems().forEach(it => (it.tags || []).forEach(t => {
    const name = String(t).trim(); const key = name.toLowerCase();
    if (!m[key]) m[key] = { key, name, id: 'tg_' + demoHash(key).toUpperCase().slice(0, 6), self: 0 };
    m[key].self++;
  }));
  GTAG.list = Object.values(m).sort((a, b) => b.self - a.self || a.name.localeCompare(b.name, 'zh'));
  GTAG.byKey = m;
  return GTAG.list;
}
function graphResolveKw(raw) {
  let s = String(raw || '').trim(), scope = '', kw = s;
  if (/^tag:=/.test(s)) { scope = 'tag_self'; kw = s.slice(5); }
  else if (/^tag:/.test(s)) { scope = 'tag_incl'; kw = s.slice(4); }
  else if (/^title:/.test(s)) { scope = 'title'; kw = s.slice(6); }
  else if (/^#/.test(s)) { scope = 'tag_incl'; kw = s.slice(1); }
  kw = kw.trim().replace(/\s+/g, ' ').slice(0, 24);
  const table = graphTagTable();
  const lk = kw.toLowerCase();
  let tag = table.find(t => t.key === lk) || null, alias = false;
  if (!tag && GTAG_ALIAS[kw]) { tag = table.find(t => t.key === GTAG_ALIAS[kw].toLowerCase()) || null; if (tag) alias = true; }
  return { kw, scope, tag, kind: tag ? 'tag' : 'free', alias };
}
function graphScopeText(s) {
  return ({ all: '标题 + 正文 + 标签', title: '仅标题', tag_incl: '仅标签 · 含子标签', tag_self: '仅标签 · 仅自身', tag: '仅标签 · 含子标签' })[s] || '标题 + 正文 + 标签';
}
function graphSearch(kw, scope) {
  const r = graphResolveKw(kw);
  const q = r.kw.toLowerCase(); if (!q) return [];
  const eff = r.scope || (scope === 'tag' ? 'tag_incl' : (scope || 'all'));
  const out = [];
  activeItems().forEach(it => {
    const title = String(it.title || ''); const tl = title.toLowerCase();
    const tags = (it.tags || []).map(String);
    const tagMatch = r.tag ? tags.filter(t => t.toLowerCase() === r.tag.key || (eff === 'tag_incl' && t.toLowerCase().startsWith(r.tag.key + '/'))) : [];
    const tagHit = tagMatch.length;
    const titleCount = tl.split(q).length - 1;
    const body = (it.body || '') + '\n' + (it.summary || []).join('\n') + '\n' + ((it.sum && it.sum.one_liner) || '');
    const bodyCount = body.toLowerCase().split(q).length - 1;
    let hit = false;
    if (eff === 'title') hit = titleCount > 0;
    else if (eff === 'tag_incl' || eff === 'tag_self') hit = tagHit > 0;
    else hit = titleCount > 0 || tagHit > 0 || bodyCount > 0;
    if (!hit) return;
    const onlyTag = tagHit > 0 && titleCount === 0 && bodyCount === 0;
    const score = (titleCount > 0 ? 3 : 0) + Math.min(tagHit, 5) * 2 + Math.min(bodyCount, 10) * 0.4;
    out.push({ it, inTitle: titleCount > 0, titleCount, tagHit, tagNames: tagMatch, bodyCount, score, onlyTag });
  });
  out.sort((a, b) => b.score - a.score || String(b.it.updatedAt || '').localeCompare(String(a.it.updatedAt || '')) || String(a.it.id).localeCompare(String(b.it.id)));
  return out;
}

function graphSkeleton() {
  return `
  <div class="graph-head">
    <div class="graph-head-l">
      <h1 class="graph-title">关键词关系谱</h1>
      <p class="graph-sub">以关键词或标签为中心节点，放射状连接包含它的文件；<b>虚线边</b>＝仅标签命中（标题与正文都没出现）。输入 <code>#标签</code> / <code>tag:标签</code> / <code>tag:=标签</code> / <code>title:词</code> 可指定匹配方式。</p>
    </div>
    <div class="graph-form">
      <div class="graph-kw">
        <svg class="ic"><use href="#i-hash"/></svg>
        <input id="graphKw" maxlength="30" placeholder="关键词或 #标签，如：精修 / #验收" autocomplete="off" spellcheck="false" aria-label="关键词">
        <button class="gclear" id="graphKwClear" hidden title="清空"><svg class="ic"><use href="#i-close"/></svg></button>
      </div>
      <select class="graph-scope" id="graphScope" title="检索范围" aria-label="检索范围">
        <option value="all">标题 + 正文 + 标签</option>
        <option value="title">仅标题</option>
        <option value="tag_incl">仅标签 · 含子标签</option>
        <option value="tag_self">仅标签 · 仅自身</option>
      </select>
      <button class="btn btn-soft" id="graphGo"><svg class="ic"><use href="#i-graph"/></svg><span>生成图谱</span></button>
    </div>
  </div>
  <div class="graph-bar"><span class="g-label">试试</span><span id="graphChips" style="display:contents"></span><span class="graph-match" id="graphMatch"></span>
    <span class="g-label" style="margin-left:auto">显示上限</span>
    <select id="graphCap" class="graph-scope" style="height:26px" title="图谱节点显示上限（24–60）">
      <option value="24">24 个</option><option value="36">36 个</option><option value="60">60 个</option>
    </select>
  </div>
  <div class="graph-stage" id="graphStage" aria-label="关键词关系谱画布">
    <svg class="graph-svg" id="graphSvg" role="img" aria-label="关键词关系谱"><g id="gViewport"><g id="gEdges"></g><g id="gNodes"></g></g></svg>
    <div class="graph-tools">
      <button class="gtool wide" data-gact="fit" title="适应画布（双击空白处同效）"><svg class="ic"><use href="#i-search"/></svg>适应</button>
      <button class="gtool wide" data-gact="relayout" title="重新按放射状均匀布局"><svg class="ic"><use href="#i-refresh"/></svg>重新布局</button>
      <button class="gtool wide" data-gact="export-svg" title="把当前图谱导出为矢量 SVG"><svg class="ic"><use href="#i-download"/></svg>导出 SVG</button>
      <button class="gtool wide" data-gact="export-png" title="把当前图谱导出为 2x 位图 PNG"><svg class="ic"><use href="#i-download"/></svg>导出 PNG</button>
    </div>
    <div class="graph-zoom">
      <button data-gact="zoom-out" title="缩小（−）" aria-label="缩小">−</button>
      <span id="graphZoomTxt">100%</span>
      <button data-gact="zoom-in" title="放大（+）" aria-label="放大">+</button>
    </div>
    <div class="graph-status" id="graphStatus"></div>
    <div class="graph-empty" id="graphEmpty" hidden></div>
    <div class="graph-tip" id="graphTip" hidden></div>
  </div>`;
}

function renderGraphView() {
  const wrap = $('#graphWrap'); if (!wrap) return;
  if (!GRAPH.bound) { wrap.innerHTML = graphSkeleton(); GRAPH.bound = true; bindGraphWrap(); }
  const input = $('#graphKw'); if (input) input.value = GRAPH.rawKw || GRAPH.kw || '';
  const scopeSel = $('#graphScope'); if (scopeSel) scopeSel.value = (GRAPH.scope === 'tag' ? 'tag_incl' : GRAPH.scope) || 'all';
  const capSel = $('#graphCap'); if (capSel) capSel.value = String(G.cap);
  renderGraphChips();
  graphDraw();
  updateGraphMatch();
  const clr = $('#graphKwClear'); if (clr) clr.hidden = !(GRAPH.kw || '');
  const st = $('#graphStatus'), r = GRAPH.resolved;
  if (st && r) {
    if (r.kind === 'tag' && r.tag) st.insertAdjacentHTML('beforeend', '<span class="sep"></span><span>标签 <b>#' + esc(r.tag.name) + '</b> · 含子标签 <b>' + (GRAPH.cntIncl || 0) + '</b> 篇 · 仅自身 <b>' + (GRAPH.cntSelf || 0) + '</b> 篇' + (r.alias ? ' · 经别名' : '') + '</span>');
    else st.insertAdjacentHTML('beforeend', '<span class="sep"></span><span>自由关键词（尚未建为标签）</span>');
  }
}

function graphRun(kw, scope, opt) {
  opt = opt || {};
  const r = graphResolveKw(kw);
  if (r.scope) scope = r.scope;
  const hits = graphSearch(kw, scope);
  GRAPH.kw = r.kw || kw; GRAPH.scope = scope; GRAPH.rawKw = opt.raw || kw;
  GRAPH.resolved = { kind: r.kind, tag: r.tag, alias: r.alias };
  GRAPH.total = hits.length; GRAPH.truncated = hits.length > G.cap;
  GRAPH.cntIncl = hits.length;
  GRAPH.cntSelf = r.tag ? activeItems().filter(it => (it.tags || []).some(t => String(t).toLowerCase() === r.tag.key)).length : 0;
  const list = hits.slice(0, G.cap);
  const centerTitle = r.kind === 'tag' && r.tag ? '#' + r.tag.name : GRAPH.kw;
  GRAPH.nodes = [{ id: 'kw', kind: 'kw', label: centerTitle, title: centerTitle, x: 0, y: 0, r: 30 }];
  list.forEach(h => GRAPH.nodes.push({ id: h.it.id, kind: 'file', label: h.it.title, title: h.it.title, x: 0, y: 0, r: 11, type: h.it.type || 'md', meta: h }));
  GRAPH.edges = list.map(h => ({ a: 'kw', b: h.it.id, dashed: !!h.onlyTag }));
  GRAPH.view = { k: 1, tx: 0, ty: 0 }; GRAPH.hover = null;
  renderGraphView(); renderSidebar(); updateChip(); renderLibBanner();
  const scopeTxt = graphScopeText(scope);
  const details = { keyword: GRAPH.kw, scope, resolved_kind: r.kind, tag_id: r.tag ? r.tag.id : null, tag_mode: scope === 'tag_self' ? 'self' : (scope === 'tag_incl' ? 'incl' : null), counts: { cnt_incl: GRAPH.cntIncl, cnt_self: GRAPH.cntSelf }, via_suggest: false, hits: hits.length, truncated: GRAPH.truncated };
  if (opt.isNew) {
    pushAppLog('graph_new_kw', '新建关键词「' + GRAPH.kw + '」：关联 ' + hits.length + ' 个文件（' + scopeTxt + '）' + (hits.length ? '，已生成星形关系图并刷新图谱' : '，图谱给出无关联提示'), { method: 'ui_click', feature: 'graph', details: Object.assign({ kind: 'new_keyword' }, details) });
  } else if (!opt.silentRun) {
    pushAppLog('graph_query', '关键词关系谱检索「' + GRAPH.kw + '」：命中 ' + hits.length + ' 个文件（' + scopeTxt + '）' + (hits.length ? '' : '，无关联文件'), { method: 'ui_click', feature: 'graph', silent: true, details: details });
  }
}

function graphSubmit() {
  const input = $('#graphKw');
  const raw = input ? input.value : '';
  const r = graphResolveKw(raw);
  if (!r.kw) { toast('请输入一个关键词或标签（如 #精修）'); if (input) input.focus(); return; }
  const selScope = ($('#graphScope') && $('#graphScope').value) || 'all';
  const scope = r.scope || selScope;
  const seen = GRAPH.seen || (GRAPH.seen = new Set());
  const key = r.kw.toLowerCase();
  const isNew = !r.tag && !seen.has(key);
  seen.add(key);
  if (r.scope && $('#graphScope')) $('#graphScope').value = r.scope;
  if (isNew) {
    GRAPH.custom = (GRAPH.custom || []).filter(c => c.kw.toLowerCase() !== key);
    GRAPH.custom.unshift({ kw: r.kw, at: fmtNow() });
    if (GRAPH.custom.length > 8) GRAPH.custom.length = 8;
  }
  graphRun(r.kw, scope, { isNew: isNew, raw: String(raw || '').trim() });
  if (input) input.blur();
}

function graphChipsList() {
  const table = graphTagTable();
  const out = [];
  (GRAPH.custom || []).forEach(c => out.push({ kw: c.kw, isNew: true, cnt: null }));
  table.slice(0, 12).forEach(t => out.push({ kw: t.name, cnt: t.self, tag: true }));
  ['白底图', '净饮机', 'Seedream'].forEach(k => { if (!out.some(x => x.kw.toLowerCase() === k.toLowerCase())) out.push({ kw: k, cnt: null }); });
  return out.slice(0, 18);
}
function renderGraphChips() {
  const box = $('#graphChips'); if (!box) return;
  const cur = String(GRAPH.kw || '').toLowerCase();
  box.innerHTML = graphChipsList().map(c => '<button class="gchip' + (c.kw.toLowerCase() === cur ? ' on' : '') + '" data-gkw="' + esc(c.kw) + '" title="' + (c.tag ? '标签 · 含子标签 ' + c.cnt + ' 篇 · 仅自身 ' + c.cnt + ' 篇' : (c.isNew ? '本次会话新建的关键词（尚未建为标签）' : '自由关键词')) + '">' + (c.tag ? '#' : '') + esc(c.kw) + (c.tag ? '<span class="new">' + c.cnt + '</span>' : '') + (c.isNew ? '<span class="new">新建</span>' : '') + '</button>').join('');
}

function updateGraphMatch() {
  const input = $('#graphKw'), m = $('#graphMatch'); if (!m) return;
  const raw = input ? input.value : '';
  const clr = $('#graphKwClear'); if (clr) clr.hidden = !raw;
  const r = graphResolveKw(raw);
  if (!r.kw) { m.textContent = ''; return; }
  const scope = r.scope || ($('#graphScope') && $('#graphScope').value) || 'all';
  const hits = graphSearch(raw, scope);
  let txt = hits.length ? '找到 ' + hits.length + ' 个匹配「' + r.kw + '」的文件' + (hits.length > G.cap ? '，图谱显示前 ' + G.cap + ' 个' : '') : '没有文件匹配「' + r.kw + '」（' + graphScopeText(scope) + '）';
  if (r.kind === 'tag') txt += ' · 标签 #' + r.tag.name + (r.alias ? '（别名解析）' : '');
  else if (r.scope) txt += ' · 未建为标签，按自由词匹配';
  m.textContent = txt;
}

/* ── 导出 SVG / PNG ── */
function graphSvgString() {
  const st = $('#graphStage'); if (!st) return '';
  const w = st.clientWidth || 900, h = st.clientHeight || 600;
  const nodes = GRAPH.nodes || []; const byId = {}; nodes.forEach(n => byId[n.id] = n);
  const escXml = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let s = '<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" font-family="Microsoft YaHei, Segoe UI, sans-serif">';
  s += '<rect width="' + w + '" height="' + h + '" fill="#F9F9F7"/>';
  (GRAPH.edges || []).forEach(ed => {
    const a = byId[ed.a], b = byId[ed.b]; if (!a || !b) return;
    const p = graphEdgeXY(a, b);
    s += '<line x1="' + p.x1.toFixed(1) + '" y1="' + p.y1.toFixed(1) + '" x2="' + p.x2.toFixed(1) + '" y2="' + p.y2.toFixed(1) + '" stroke="' + (ed.dashed ? '#9C9C94' : '#CFCFC9') + '" stroke-width="1.1"' + (ed.dashed ? ' stroke-dasharray="4 3"' : '') + '/>';
  });
  nodes.forEach(nd => {
    if (nd.kind === 'kw') {
      s += '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + (nd.r + 13) + '" fill="none" stroke="#D3DAD8"/><circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + nd.r + '" fill="#2E4642"/>';
      s += '<text x="' + nd.x.toFixed(1) + '" y="' + (nd.y + nd.r + 24).toFixed(1) + '" text-anchor="middle" font-size="14" font-weight="600" fill="#1B1B19">' + escXml(graphTruncate(nd.title, 12)) + '</text>';
    } else {
      const lp = graphLabelPos(nd, w, h);
      s += '<circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="' + nd.r + '" fill="#FFFFFF" stroke="#CFCFC9"/><circle cx="' + nd.x.toFixed(1) + '" cy="' + nd.y.toFixed(1) + '" r="3.4" fill="#54544E"/>';
      s += '<text x="' + (nd.x + lp.x).toFixed(1) + '" y="' + (nd.y + lp.y).toFixed(1) + '" text-anchor="' + lp.anchor + '" font-size="12" fill="#33332F">' + escXml(graphTruncate(nd.title, 14)) + '</text>';
    }
  });
  s += '</svg>';
  return s;
}
function downloadBlob(blob, name) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function graphExport(kind) {
  const nodes = GRAPH.nodes || [];
  if (!nodes.some(n => n.kind === 'file')) { toast('当前图谱没有可导出的节点'); return; }
  const svg = graphSvgString();
  const fname = '归墟图谱_' + String(GRAPH.kw || '关键词').replace(/[\\/:*?"<>|#]/g, '_') + (GRAPH.scope !== 'all' ? '_' + (GRAPH.scope === 'title' ? '仅标题' : GRAPH.scope === 'tag_self' ? '仅标签自身' : '仅标签') : '') + '.' + kind;
  if (kind === 'svg') {
    downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), fname);
    pushAppLog('graph_export', '导出关键词关系谱 SVG：' + fname + '（' + (nodes.length - 1) + ' 个文件节点）', { feature: 'graph', silent: true, details: { keyword: GRAPH.kw, format: 'svg', nodes: nodes.length - 1 } });
    toast('已导出 ' + fname); return;
  }
  const img = new Image();
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }));
  img.onload = () => {
    const st = $('#graphStage'); const w = st.clientWidth || 900, h = st.clientHeight || 600, sc = 2;
    const cv = document.createElement('canvas'); cv.width = w * sc; cv.height = h * sc;
    const cx = cv.getContext('2d'); cx.fillStyle = '#F9F9F7'; cx.fillRect(0, 0, cv.width, cv.height); cx.scale(sc, sc); cx.drawImage(img, 0, 0);
    URL.revokeObjectURL(url);
    try {
      cv.toBlob(b => {
        if (b) { downloadBlob(b, fname); pushAppLog('graph_export', '导出关键词关系谱 PNG：' + fname + '（2x）', { feature: 'graph', silent: true, details: { keyword: GRAPH.kw, format: 'png', nodes: nodes.length - 1 } }); toast('已导出 ' + fname); }
        else toast('导出失败：浏览器不支持画布导出');
      }, 'image/png');
    } catch (e) { toast('导出 PNG 失败：' + e.message); }
  };
  img.onerror = () => { URL.revokeObjectURL(url); toast('导出 PNG 失败'); };
  img.src = url;
}
