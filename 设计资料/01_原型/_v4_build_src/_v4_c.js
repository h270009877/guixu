/* ═══════════════ 总结页（v3.2） ═══════════════ */
const SUM = { busy: null };

function sumBadge(item) {
  const s = item.sum;
  if (!s) return '<span class="sum-badge">未生成</span>';
  if (s.status === 'confirmed') return '<span class="sum-badge ok">已确认</span>';
  if (s.status === 'stale') return '<span class="sum-badge stale">已过期</span>';
  if (s.status === 'failed') return '<span class="sum-badge fail">生成失败</span>';
  return '<span class="sum-badge draft">草稿</span>';
}

function ruleSummary(it) {
  const chunks = buildChunks(it);
  const sents = (plainText(it.body).match(/[^。；！？]+[。；！？]?/g) || []).map(x => x.trim()).filter(x => x.length >= 8);
  const sum = (it.summary && it.summary.length ? it.summary.slice() : sents.slice(0, 3)).map(x => clamp(x, 60));
  const one = clamp((it.summary && it.summary[0]) || sents[0] || it.title, 60);
  const overview = (sents.slice(0, 4).join('') || plainText(it.body)).slice(0, 220);
  const refs = chunks.slice(0, 5).map((c, i) => ({
    id: 'c' + String(i + 1).padStart(2, '0'),
    heading: (c.heading || ('第 ' + (i + 1) + ' 节')) + ' · ' + c.id,
    excerpt: plainText(c.text).slice(0, 60)
  }));
  const cRef = i => (refs[i] ? [refs[i].id] : (refs[0] ? [refs[0].id] : []));
  const lines = it.body.split('\n').map(l => l.trim())
    .filter(l => /^([-*]|\d+[.、])\s+/.test(l) && !/^\|/.test(l))
    .map(l => l.replace(/^([-*]|\d+[.、])\s+/, '').replace(/\*\*/g, '').replace(/\[([xX ])\]\s*/, '').trim())
    .filter(x => x.length >= 6).slice(0, 5);
  const concepts = chunks.slice(0, 3).filter(c => c.heading).map((c, i) => ({ term: c.heading, def: plainText(c.text).slice(0, 44) + '…', refs: cRef(i) }));
  const others = ITEMS.filter(x => x.id !== it.id && !x.deletedAt && (x.lib || 'lib_ds') === (it.lib || 'lib_ds') && x.tags.some(t => (it.tags || []).includes(t))).slice(0, 3);
  return {
    status: 'draft', rev: 1, ver: 1, version: (it.versions && it.versions.length) || 1, template: 'generic@1.0.0', engine: 'rule-e0', genAt: fmtNow(), reviewedAt: null,
    coverage: chunks.length ? (Math.min(refs.length, chunks.length) + '/' + chunks.length) : '0/0',
    one_liner: one, overview,
    views: sum.slice(0, 3).map(t => ({ text: clamp(t, 60), refs: cRef(0) })),
    concepts,
    conclusions: sents.slice(1, 3).map(t => ({ text: clamp(t, 80), refs: cRef(1) })),
    actions: (lines.length ? lines : sents.slice(0, 3).map(x => clamp(x, 48))).map(t => ({ text: clamp(t, 60), refs: cRef(2), done: false })),
    scenarios: [
      { title: '快速回顾', how: '打开这篇资料先看总结页，30 秒抓住要点；需要时点引用回原文核对。' },
      { title: '实际应用', how: '按「可执行要点」逐条打勾，边做边勾，不必回头翻全文。' }
    ],
    related: others.map(o => ({ id: o.id, rel: '同主题', why: '与本篇共享标签 #' + (o.tags.find(t => (it.tags || []).includes(t)) || '') + '。' })).slice(0, 3),
    refs
  };
}

function sumSkeleton() {
  return `<div class="sum-wrap"><div class="sum-skel"><i class="w40"></i><i class="w90"></i><i class="w70"></i><i class="w55"></i><i class="w90"></i><i class="w70"></i></div>
    <p class="code-note">正在生成本地规则总结…（原型演示 0.8 秒；正式版由本地引擎异步生成，可离开页面）</p></div>`;
}

function sumPanel(item, isTrash) {
  const s = item.sum;
  if (SUM.busy === item.id) return sumSkeleton();
  if (!s) {
    if (isTrash) return '<p class="code-note">回收站中的资料不生成总结页；还原后可继续生成。</p>';
    return `<div class="sum-empty">
      <h3>这篇还没有总结页</h3>
      <p>总结页从正文提炼一句话、内容概要、核心观点、关键概念、重要结论、可执行要点、应用场景与关联提示，存放在条目文件夹根目录的 <code>总结.md</code>，<b>正文保持原样</b>。</p>
      <button class="btn btn-soft" data-action="sum-gen"><svg class="ic"><use href="#i-sparkle"/></svg>生成总结页（本地规则 E0 · 演示）</button>
      <p class="code-note" style="margin-top:10px">默认引擎：本机规则 / 本地模型，不联网、不出站；外部引擎（E2）默认关闭。</p>
    </div>`;
  }
  const st = s.status;
  const cite = (refs) => (refs || []).map(r => {
    const rf = (s.refs || []).find(x => x.id === r);
    return `<button class="sum-cite" data-action="sum-cite" data-cite="${r}" title="${esc(rf ? rf.excerpt : r)}">${r}</button>`;
  }).join('');
  const noteHtml = st === 'draft'
    ? `<div class="sum-note"><span>这是一份由本地规则 / 模型生成的草稿，尚未确认。</span><span class="acts"><button class="btn btn-soft sm" data-action="sum-confirm">确认这份总结</button></span></div>`
    : st === 'stale'
      ? `<div class="sum-note warn"><span>${esc(s.stale_from || '正文已更新')}，总结可能过期。</span><span class="acts"><button class="btn btn-soft sm" data-action="sum-regen">重新生成</button><button class="btn btn-ghost sm" data-action="tab" data-tab="body">查看原文</button></span></div>`
      : '';
  const acts = s.actions || [];
  const doneN = acts.filter(a => a.done).length;
  const topActs = st === 'confirmed'
    ? `<button class="btn btn-ghost sm" data-action="sum-revert">撤回确认</button><button class="btn btn-ghost sm" data-action="sum-regen">重新生成</button>`
    : st === 'draft'
      ? `<button class="btn btn-soft sm" data-action="sum-confirm">确认</button><button class="btn btn-ghost sm" data-action="sum-regen">重新生成</button>`
      : `<button class="btn btn-soft sm" data-action="sum-regen">重新生成</button>`;

  const views = (s.views || []).map(v => `<li>${esc(v.text)}${cite(v.refs)}</li>`).join('') || '<li class="list-hint">（这份总结没有单独列出核心观点）</li>';
  const concepts = (s.concepts || []).map(c => `<li><b>${esc(c.term)}</b>：${esc(c.def)}${cite(c.refs)}</li>`).join('') || '<li class="list-hint">（未抽取到术语定义）</li>';
  const cons = (s.conclusions || []).map(c => `<li>${esc(c.text)}${cite(c.refs)}</li>`).join('') || '<li class="list-hint">（未抽取到独立结论）</li>';
  const actHtml = acts.map((a, i) => `<button class="sum-chk ${a.done ? 'on' : ''}" data-action="sum-chk" data-idx="${i}"><span class="box"><svg class="ic"><use href="#i-check"/></svg></span><span class="tx">${esc(a.text)}${cite(a.refs)}</span></button>`).join('') || '<p class="list-hint">（正文没有可提炼为动作的条目）</p>';
  const scens = (s.scenarios || []).map(sc => `<li><b>${esc(sc.title)}</b>：${esc(sc.how)}</li>`).join('');
  const rels = (s.related || []).map(r => {
    const t = ITEMS.find(i => i.id === r.id);
    return `<button class="sum-rel" data-action="rel-open" data-id="${r.id}">
      <div class="sr-top"><span>${esc(t ? t.title : r.id)}</span><span class="sr-tag">${esc(r.rel)}</span></div>
      <div class="sr-meta">${esc(r.id)} · ${esc(t ? t.category : '—')}</div>
      <div class="sr-why">${esc(r.why)}</div>
    </button>`;
  }).join('') || '<p class="list-hint">（未找到可关联的条目）</p>';
  const refs = (s.refs || []).map(r => `<li><b>[${r.id}]</b> ${esc(r.heading)}</li>`).join('');
  const engTxt = s.engine === 'rule-e0' ? '本地规则 E0' : ('本地模型 ' + esc(s.engine || 'local-4b-q4'));

  return `<div class="sum-wrap">
    <div class="sum-head">
      <div>
        <h2>总结：${esc(item.title)}</h2>
        <div class="sum-meta">总结 v${s.ver || 1} · 基于正文 v${s.version || 1} · ${engTxt} · 生成于 ${esc(s.genAt || '—')} · 覆盖 ${esc(s.coverage || '—')} 块 · 模板 ${esc(s.template || 'generic@1.0.0')}</div>
      </div>
      <div class="sum-h-r">${sumBadge(item)}${topActs}<button class="btn btn-ghost sm" data-action="sum-remove">移除</button></div>
    </div>
    ${noteHtml}
    <div class="sum-grid">
      <div class="sum-main">
        <p class="sum-oneliner"><span class="lb">一句话</span>${esc(s.one_liner)}</p>
        <section class="sum-sec" id="sum-o"><h3>一、内容概要</h3><p>${esc(s.overview)}</p></section>
        <section class="sum-sec" id="sum-p"><h3>二、重点提炼</h3>
          <h4>2.1 核心观点</h4><ul class="sum-list">${views}</ul>
          <h4>2.2 关键概念</h4><ul class="sum-list">${concepts}</ul>
          <h4>2.3 重要结论</h4><ul class="sum-list">${cons}</ul>
          <h4>2.4 可执行要点<span class="sum-count" id="sumActCount">${doneN}/${acts.length}</span></h4>
          <div class="sum-acts">${actHtml}</div>
        </section>
        <section class="sum-sec" id="sum-s"><h3>三、应用场景</h3><ul class="sum-list">${scens}</ul></section>
        <section class="sum-sec" id="sum-r"><h3>四、关联提示</h3>${rels}</section>
        <section class="sum-sec" id="sum-b"><h3>五、依据</h3><ul class="sum-refs">${refs}</ul></section>
        <section class="sum-sec" id="sum-g"><h3>六、生成信息</h3>
          <div class="sum-gen">
            · 总结 v${s.ver || 1} · ${s.status === 'confirmed' ? '已确认（' + esc(s.reviewedAt || '') + '）' : s.status === 'stale' ? '已过期' : '草稿（待确认）'} · 生成于 ${esc(s.genAt || '—')}<br>
            · 引擎：${engTxt} · 模板 ${esc(s.template || 'generic@1.0.0')}<br>
            · 基于正文 v${s.version || 1}（sha256:${demoHash(item.id + item.title).slice(0, 12)}…）· 覆盖 ${esc(s.coverage || '—')} 分块<br>
            · 提示：由本地引擎辅助提炼，要点可经引用回查原文；如有出入以正文为准。
          </div>
        </section>
      </div>
      <aside class="sum-side">
        <div class="ss-blk"><div class="ss-t">本页目录</div>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-o">一、内容概要</a>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-p">二、重点提炼</a>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-s">三、应用场景</a>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-r">四、关联提示<span class="n">${(s.related || []).length}</span></a>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-b">五、依据</a>
          <a href="javascript:void 0" data-action="sum-jump" data-jump="sum-g">六、生成信息</a>
        </div>
        <div class="ss-blk"><div class="ss-t">状态</div>
          <div style="font-size:12px;color:var(--ink-2);line-height:1.7">${st === 'confirmed' ? '已确认 · 未过期' : st === 'stale' ? '已过期 · 正文已变化' : '草稿 · 待确认'}<br>可执行要点 ${doneN}/${acts.length}</div>
        </div>
        <div class="ss-blk"><div class="ss-t">来源</div>
          <div style="font-size:12px;color:var(--ink-2);line-height:1.7">正文 v${s.version || 1} · ${esc(s.coverage || '—')} 个分块<br>sha256:${demoHash(item.id + item.title).slice(0, 12)}…</div>
        </div>
      </aside>
    </div>
  </div>`;
}

function sumGenerate(it, regen) {
  if (SUM.busy) { toast('正在生成中，请稍候'); return; }
  SUM.busy = it.id;
  if (regen && it.sum && it.sum.status === 'confirmed') {
    confirmDlg({
      title: '重新生成总结页', desc: '「' + it.title + '」', okLabel: '重新生成（v' + ((it.sum.ver || 1) + 1) + '）',
      html: `<p class="code-note" style="margin-top:0">将生成新版本 v${(it.sum.ver || 1) + 1}，当前版本存入 <code>扩展/总结历史/</code>；只替换 <code>总结.md</code> 与记录，<b>不动正文</b>。</p>`,
      onOk: () => { doSumGenerate(it, true); }
    });
    SUM.busy = null;
    return;
  }
  doSumGenerate(it, regen);
}
function doSumGenerate(it, regen) {
  SUM.busy = it.id;
  state.detailTab = 'summary';
  renderDetail();
  setTimeout(() => {
    const old = it.sum;
    const s = ruleSummary(it);
    if (regen && old) { s.ver = (old.ver || 1) + 1; s.rev = (old.rev || 1) + 1; }
    it.sum = s;
    SUM.busy = null;
    pushAppLog('summary_generate', '生成总结页：' + it.id + '「' + it.title + '」· 本地规则 E0 · 草稿（正文未改动）', { feature: 'summary', silent: true, details: { item_id: it.id, engine: 'rule_e0', status: 'draft', summary_version: s.ver } });
    logItem(it, 'modify', '生成总结页 总结.md（新增产物，正文、版本号与校验值不变）', { method: 'ui_click', details: { purpose: 'summary_generate', engine: 'rule_e0', status: 'draft' } });
    renderAll();
    toast(regen ? '已重新生成（v' + s.ver + ' · 草稿）' : '已生成总结页（草稿）· 本地规则 E0');
  }, 820);
}
function sumConfirm(it) {
  if (!it.sum) return;
  it.sum.status = 'confirmed'; it.sum.rev = (it.sum.rev || 1) + 1; it.sum.reviewedAt = fmtNow();
  pushAppLog('summary_confirm', '确认总结页：' + it.id + '「' + it.title + '」（revision ' + it.sum.rev + '）', { feature: 'summary', silent: true, details: { item_id: it.id, revision: it.sum.rev } });
  renderAll();
  toast('已确认 · 总结页标记为已确认');
}
function sumRevert(it) {
  if (!it.sum) return;
  it.sum.status = 'draft'; it.sum.rev = (it.sum.rev || 1) + 1; it.sum.reviewedAt = null;
  pushAppLog('summary_edit', '撤回确认：' + it.id + '（回到草稿）', { feature: 'summary', silent: true, details: { item_id: it.id } });
  renderAll();
  toast('已撤回确认，回到草稿');
}
function sumRemove(it) {
  confirmDlg({
    title: '移除总结页', desc: '「' + it.title + '」', okLabel: '移除总结页', danger: true,
    html: `<p class="code-note" style="margin-top:0">只删除总结产物（<code>总结.md</code> 与记录），<b>正文不受影响</b>；历史版本一并移除。</p>`,
    onOk: () => {
      delete it.sum;
      pushAppLog('summary_remove', '移除总结页：' + it.id + '「' + it.title + '」（正文未改动）', { feature: 'summary', silent: true, details: { item_id: it.id } });
      if (state.detailTab === 'summary') state.detailTab = 'body';
      renderAll(); toast('已移除总结页（正文不受影响）');
    }
  });
}
