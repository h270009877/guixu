/* ═══════════════ 动作分发 / 弹窗 / 初始化（v4.0 覆盖） ═══════════════ */
const curItem = () => ITEMS.find(i => i.id === state.selectedId);

function handleAction(el) {
  const a = el.dataset.action;
  switch (a) {
    /* ── v4.0 新增 ── */
    case 'ai-open': aiSidebarOpen(); return;
    case 'ai-ask': { const q = el.dataset.q || ''; const gs = $('#gsearch'); if (gs) gs.value = q; AI.query = q; if (state.view !== 'ai') enterAiMode(); aiBegin(q); return; }
    case 'ai-cancel': aiCancel(); return;
    case 'ai-exit': exitAi(false); return;
    case 'ai-retry': aiBegin(AI.query || DEMO_MAIN.q); return;
    case 'ai-ref': aiOpenRef(el.dataset.ref); return;
    case 'ai-act': { const i = +el.dataset.idx; const d = AI.result; if (d && d.actions && d.actions[i]) { d.actions[i].on = !d.actions[i].on; renderAi(); } return; }
    case 'ai-copy': { if (AI.result) copyText(aiResultMarkdown(), '已复制结论（Markdown）'); return; }
    case 'ai-export': {
      const d = AI.result; if (!d) return;
      const name = '智能分析_' + (d.meta.ledger || 'export') + '.md';
      downloadBlob(new Blob([aiResultMarkdown()], { type: 'text/markdown;charset=utf-8' }), name);
      pushAppLog('ai_analysis_export', '导出智能分析结果为 ' + name, { feature: 'ai', silent: true, details: { ledger: d.meta.ledger } });
      toast('已导出 ' + name); return;
    }
    case 'ai-save-item': aiSaveItem(); return;
    case 'ai-follow-chip': { const q = el.dataset.q || ''; const gs = $('#gsearch'); if (gs) gs.value = q; aiFollowup(q); return; }
    case 'ai-follow-send': { const gs = $('#gsearch'); aiFollowup(gs ? gs.value : ''); return; }
    case 'ai-goset': openModal('settings'); return;
    case 'ai-demo-on': { AI.on = true; AI.agreed = true; AI.connected = true; AI.lastTest = { ok: true, ms: 842 }; updateChip(); aiBegin(AI.query || DEMO_MAIN.q); return; }
    case 'ai-return': { AI.returnTo = false; enterAiMode(); renderAll(); return; }
    case 'lib-policy': { openModal('settings'); setTimeout(() => { const m = $('#setLibMount'); if (m && m.scrollIntoView) m.scrollIntoView({ block: 'start' }); }, 90); return; }
    case 'lib-set': libSetMode(el.dataset.lib, el.dataset.mode); return;
    case 'lib-switch-other': { const o = LIBRARIES.find(l => l.id !== state.library); if (o) switchLib(o.id); return; }
    case 'egress-open': openModal('egress'); return;
    case 'sel': { const id = el.dataset.id; if (state.sel.has(id)) state.sel.delete(id); else state.sel.add(id); renderList(); return; }
    case 'onlywl': state.onlyWl = !state.onlyWl; renderAll(); return;
    case 'batch-add': batchWhitelist(true); return;
    case 'batch-rm': batchWhitelist(false); return;
    case 'batch-clear': state.sel = new Set(); renderList(); return;
    case 'wl-add': { const it = curItem(); if (it) openWlDlg(it, false); return; }
    case 'wl-relabel': { const it = curItem(); if (it) openWlDlg(it, true); return; }
    case 'wl-rm': { const it = curItem(); if (it) wlRemove(it); return; }
    case 'wl-reconfirm': { const it = curItem(); if (it) wlReconfirm(it); return; }
    case 'sum-gen': { const it = curItem(); if (it) sumGenerate(it, false); return; }
    case 'sum-regen': { const it = curItem(); if (it) sumGenerate(it, true); return; }
    case 'sum-confirm': { const it = curItem(); if (it) sumConfirm(it); return; }
    case 'sum-revert': { const it = curItem(); if (it) sumRevert(it); return; }
    case 'sum-remove': { const it = curItem(); if (it) sumRemove(it); return; }
    case 'sum-chk': {
      const it = curItem(); const i = +el.dataset.idx;
      if (it && it.sum && it.sum.actions && it.sum.actions[i]) {
        const a2 = it.sum.actions[i]; a2.done = !a2.done;
        renderDetail();
        const done = it.sum.actions.filter(x => x.done).length;
        const c = $('#sumActCount'); if (c) c.textContent = done + '/' + it.sum.actions.length;
        pushAppLog('summary_edit', '勾选可执行要点（' + done + '/' + it.sum.actions.length + '）：' + it.id, { feature: 'summary', silent: true, details: { item_id: it.id, done: done } });
      }
      return;
    }
    case 'sum-cite': {
      const it = curItem(); const c = el.dataset.cite;
      const rf = (it && it.sum ? (it.sum.refs || []) : []).find(x => x.id === c);
      if (rf) {
        pushAppLog('summary_cite_open', '查看总结页引用 ' + c + ' → ' + it.id + '（' + rf.heading.split(' · ')[0] + '）', { feature: 'summary', silent: true, details: { item_id: it.id, ref: c } });
        toast('引用 ' + c + ' · ' + rf.heading.split(' · ')[0] + '：' + clamp(rf.excerpt, 30) + '（原型不打开原文抽屉）');
      }
      return;
    }
    case 'sum-jump': { const t = $('#' + el.dataset.jump); if (t && t.scrollIntoView) t.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    case 'rel-open': {
      const id = el.dataset.id; const t = ITEMS.find(i => i.id === id);
      if (t) { pushAppLog('item_open', '从总结页关联提示打开 ' + id + '「' + t.title + '」', { silent: true, details: { item_id: id, from: 'summary_related' } }); openItem(id); }
      else toast('关联条目不存在或已删除');
      return;
    }
    /* ── 既有 ── */
    case 'nav': setView(el.dataset.view); break;
    case 'settings': openModal('settings'); break;
    case 'backup': openModal('backup'); break;
    case 'import': openModal('import'); break;
    case 'cat':
      clearSearchUI(); state.view = 'all'; state.tag = null; state.category = state.category === el.dataset.cat ? null : el.dataset.cat;
      state.detailTab = 'body'; $('#workspace').classList.remove('single'); renderAll(); $('#listScroll').scrollTop = 0; break;
    case 'tag':
      clearSearchUI(); state.view = 'all'; state.category = null; state.tag = state.tag === el.dataset.tag ? null : el.dataset.tag;
      state.detailTab = 'body'; $('#workspace').classList.remove('single'); renderAll(); $('#listScroll').scrollTop = 0; break;
    case 'clearFilter': state.category = null; state.tag = null; renderAll(); break;
    case 'open': openItem(el.dataset.id); break;
    case 'tab': state.detailTab = el.dataset.tab; renderDetail(); break;
    case 'star': toggleStar(); break;
    case 'ctx': openModal('context'); break;
    case 'export': exportMd(); break;
    case 'delete': deleteItem(); break;
    case 'restore': restoreItem(); break;
    case 'purge': purgeItem(); break;
    case 'untag': removeTag(el.dataset.tag); break;
    case 'regen': toast('已重新生成本地摘要与要点（原型演示）'); break;
    case 'copy-json': {
      const it = ITEMS.find(i => i.id === state.selectedId);
      if (it) copyText(JSON.stringify(buildStructured(it), null, 2), '已复制结构化 JSON');
      break;
    }
    case 'copy-code': {
      const pre = el.closest('.code-panel') && el.closest('.code-panel').querySelector('pre');
      if (pre) copyText(pre.textContent, '已复制示例 JSON');
      break;
    }
    case 'log-open-file-hit': openLogCenter(el.dataset.q, 'file'); break;
    case 'log-open-app-hit': openLogCenter(el.dataset.q, 'app'); break;
    case 'log-open-item': openItemFromLog(el.dataset.id); break;
    case 'logtab': state.logScope = el.dataset.scope || ''; renderLogResults(); break;
    case 'log-chip': openLogCenter(el.dataset.q, ''); break;
    case 'log-clear': {
      state.logQuery = ''; state.logScope = '';
      const li = $('#logSearch'); if (li) { li.value = ''; li.focus(); }
      renderLogResults(); break;
    }
  }
}

function openModal(name) {
  state.modal = name;
  $('#backdrop').hidden = false;
  const ids = ['import', 'context', 'settings', 'tags', 'compliance', 'backup', 'wl', 'confirm', 'egress'];
  ids.forEach(m => { const el = $('#modal-' + m); if (el) el.hidden = (m !== name); });
  if (name === 'import') { if (isSensitive() && state.importTab === 'url') setImpTab('file'); else syncImpTabLock(); renderImpFiles(); renderImpPreview(); }
  if (name === 'tags') renderTagsModal();
  if (name === 'context') fillContextModal();
  if (name === 'backup') renderBackup();
  if (name === 'settings') renderSettingsExtra();
  if (name === 'egress') renderEgress();
}

function syncImpTabLock() {
  $$('#impTabs .seg-btn').forEach(b => {
    if (b.dataset.itab !== 'url') return;
    const dis = isSensitive();
    b.classList.toggle('dis', dis);
    b.setAttribute('aria-disabled', dis ? 'true' : 'false');
    b.title = dis ? '敏感库已禁用网页抓取（会联网出站）；本地文件与粘贴文本不受影响' : '';
  });
}
function setImpTab(tab) {
  if (isSensitive() && tab === 'url') { toast('敏感库已禁用外部采集入口（网页抓取）；本地文件与粘贴文本不受影响'); return; }
  state.importTab = tab;
  $$('#impTabs .seg-btn').forEach(b => b.classList.toggle('active', b.dataset.itab === tab));
  syncImpTabLock();
  ['file', 'url', 'text'].forEach(t => { $('#impPane-' + t).hidden = (t !== tab); });
  renderImpPreview();
}

/* ── 最小批量回填（演示） ── */
function runSumBatch() {
  const todo = activeItems().filter(i => !i.sum);
  const box = $('#sumBatchState'); if (!box) return;
  if (!todo.length) { box.textContent = '当前库所有条目都已有总结页，无需回填。'; return; }
  let i = 0;
  box.textContent = '准备回填 ' + todo.length + ' 篇…';
  const step = () => {
    if (i >= todo.length) {
      box.textContent = '批量回填完成：' + todo.length + '/' + todo.length + ' 篇（均已生成草稿；可在各条目「总结」页签确认）。';
      pushAppLog('summary_batch_finish', '总结页批量回填完成：' + todo.length + ' 篇草稿（本地规则 E0）', { feature: 'summary', silent: true, details: { total: todo.length, engine: 'rule_e0' } });
      renderAll(); toast('批量回填完成：' + todo.length + ' 篇总结草稿已生成');
      return;
    }
    const it = todo[i++]; it.sum = ruleSummary(it);
    box.textContent = '总结 ' + i + '/' + todo.length + ' · ' + it.title + '（可关闭设置，后台继续）';
    if (state.modal === 'settings') setTimeout(step, 280);
  };
  step();
}

/* ═══════════════ 事件绑定（v4.0 增补） ═══════════════ */
function initV4() {
  const gs = $('#gsearch');
  gs.addEventListener('input', e => {
    if (state.view === 'ai') { e.stopImmediatePropagation(); return; }
    updateChip();
  }, true);
  gs.addEventListener('keydown', e => {
    if (state.view === 'ai' && e.key === 'Enter' && !e.isComposing) { e.preventDefault(); e.stopImmediatePropagation(); onAiClick(); return; }
    if (state.view !== 'ai' && (e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); onAiClick(); }
  }, true);
  $('#btnAi').addEventListener('click', () => onAiClick());
  $('#btnAiBack').addEventListener('click', () => exitAi(true));

  /* 图谱：导出与上限由 v4 接管（graphWrap 为常驻节点，用事件委托） */
  $('#graphWrap').addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-gact]');
    if (b && (b.dataset.gact === 'export-svg' || b.dataset.gact === 'export-png')) graphExport(b.dataset.gact === 'export-svg' ? 'svg' : 'png');
  });
  $('#graphWrap').addEventListener('change', e => {
    if (e.target && e.target.id === 'graphCap') { G.cap = +e.target.value || 24; graphRun(GRAPH.kw, GRAPH.scope, { silentRun: true, raw: GRAPH.rawKw }); toast('图谱显示上限已设为 ' + G.cap + ' 个'); }
  });

  /* 全局委托：新增按钮与控件 */
  document.addEventListener('click', e => {
    const t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('#btnAiGo')) { e.preventDefault(); const tr = $('#aiTrust'); if (tr && tr.checked) { AI.trusted[state.library] = true; toast('本库将不再询问（可在设置里恢复）'); } aiConfirmGo(); return; }
    if (t.closest('#btnAiTest')) { aiRunTest(); return; }
    if (t.closest('#btnAiSave')) { aiSaveConfig(); return; }
    if (t.closest('#wlOk')) { wlDlgOk(); return; }
    if (t.closest('#btnSumBatch')) { runSumBatch(); return; }
    if (t.closest('#cfOk')) {
      const inp = $('#cfReq');
      if (DLG.req && (!inp || inp.value.trim() !== DLG.req)) { toast('请输入库名「' + DLG.req + '」以确认（需完全一致）'); if (inp) inp.focus(); return; }
      const cb = DLG.cb; DLG.cb = null; DLG.req = '';
      closeModal(); if (cb) cb();
      return;
    }
  });

  /* 设置里的开关：总开关 / 知情同意 */
  document.addEventListener('click', e => {
    const t = e.target; if (!t || !t.closest) return;
    const sw = t.closest('#swAi');
    if (sw) {
      const on = sw.classList.contains('on');
      if (on && !AI.agreed) { sw.classList.remove('on'); AI.on = false; toast('请先勾选知情同意，再打开总开关'); }
      else { AI.on = on; if (on && !AI.connected) toast('总开关已开：还需要「测试连接」成功后才能分析'); }
      updateChip();
      return;
    }
    const libSet = t.closest('[data-action="lib-set"]');
    if (libSet) return;   /* 由 handleAction 统一处理 */
  });

  document.addEventListener('change', e => {
    const t = e.target; if (!t) return;
    if (t.id === 'aiAgree') {
      AI.agreed = !!t.checked;
      if (!AI.agreed && AI.on) { AI.on = false; const sw = $('#swAi'); if (sw) sw.classList.remove('on'); toast('已关闭总开关（未勾选知情同意）'); }
      updateChip();
    }
    if (t.id === 'libSel') switchLib(t.value);
  });

  /* AI 模式下的 Esc：取消 / 返回；敏感库外链惰性化 */
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && state.view === 'ai' && !state.modal) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (['retrieving', 'packing', 'calling', 'verifying'].includes(AI.stage)) aiCancel();
      else exitAi(true);
    }
  }, true);
  document.addEventListener('click', e => {
    if (!isSensitive()) return;
    const a = e.target.closest && e.target.closest('a[href]');
    if (a && !a.dataset.action && /^https?:/i.test(a.getAttribute('href') || '')) { e.preventDefault(); e.stopPropagation(); toast('敏感库内不打开外部链接（外链已惰性化）'); }
  }, true);

  /* 首屏同步：有总结页的条目默认停在「总结」页签 */
  updateChip();
  renderLibBanner();
  const sel0 = curItem();
  if (sel0 && sel0.sum) { state.detailTab = 'summary'; renderAll(); }
}
