/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.25 任务看板（B02）：四列看板 + 任务详情（编辑 / 评论 / 清单 / 阻塞 / 来源回跳）
   依赖 app.js 的全局函数与变量：api / state / esc / toast / modal / closeModal / openItem / switchView / fmtTime / refreshItems */
'use strict';
(function () {
  let data = null;
  let busy = false;
  const COLS = ['todo', 'doing', 'review', 'done'];
  const COL_TITLE = { todo: '待办', doing: '进行中', review: '待验收', done: '完成' };

  function $(s, r) { return (r || document).querySelector(s); }
  function taskById(id) { return ((data || {}).tasks || []).find(t => t.id === id) || null; }
  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }

  async function refreshBadge() {
    try {
      const d = await api('/tasks');
      data = d;
      const c = d.counts || {};
      const el = document.getElementById('taskCount');
      if (el) {
        el.hidden = !(c.open > 0);
        el.textContent = String(c.open || 0);
        el.title = `未完成 ${c.open || 0} 个（阻塞 ${c.blocked || 0} · 逾期 ${c.overdue || 0}）`;
      }
      if (state.view === 'tasks') render();
      return d;
    } catch (e) { return null; }
  }

  async function open() {
    const box = document.getElementById('tasksWrap');
    if (box && !data) box.innerHTML = '<div class="tk-empty">正在读取任务…</div>';
    await refreshBadge();
    if (!data && box) box.innerHTML = `<div class="tk-empty">读取任务失败：${esc((arguments[0] && arguments[0].message) || '请重试')}</div>`;
  }

  function srcHtml(t) {
    const s = t.source || {};
    if (!s.item_title && !s.quote && !s.item_id) return '';
    const q = s.quote ? `「${esc(clip(s.quote, 46))}」` : '';
    const mid = [s.item_title || s.item_id || '', s.section || ''].filter(Boolean).join(' · ');
    return `<button class="tk-src" type="button" data-tk-src="${esc(t.id)}" title="回到来源条目并高亮原句">↩ 来源：${esc(mid || '问归墟对话')}${q ? ' ' + q : ''}</button>`;
  }

  function cardHtml(t) {
    const doneN = (t.checklist || []).filter(x => x.done).length;
    const totN = (t.checklist || []).length;
    const cls = ['tk-card', 'st-' + t.status, t.blocked ? 'is-blocked' : '', t.overdue ? 'is-overdue' : ''].join(' ');
    const acts = [];
    if (t.status === 'draft') acts.push(`<button class="tk-btn tk-btn-pri" type="button" data-tk-move="${esc(t.id)}" data-to="todo">确认入列</button>`);
    else if (t.next_status) acts.push(`<button class="tk-btn tk-btn-pri" type="button" data-tk-move="${esc(t.id)}" data-to="${esc(t.next_status)}">${esc(t.next_label || '下一步')}</button>`);
    if (t.status === 'review') acts.push(`<button class="tk-btn" type="button" data-tk-move="${esc(t.id)}" data-to="doing">打回</button>`);
    return `<article class="${cls}" data-tk-id="${esc(t.id)}">
      <div class="tk-card-top">
        ${t.status === 'draft' ? '<span class="tk-badge draft">草案</span>' : ''}
        ${t.priority === 'high' ? '<span class="tk-badge p-high">高优</span>' : ''}
        ${t.overdue ? `<span class="tk-badge od">逾期 ${esc(t.due)}</span>` : (t.due ? `<span class="tk-badge due">截止 ${esc(t.due)}</span>` : '')}
        ${t.blocked ? `<span class="tk-badge blk" title="${esc(t.blocked_reason || '')}">阻塞${t.blocked_reason ? '：' + esc(clip(t.blocked_reason, 12)) : ''}</span>` : ''}
      </div>
      <button class="tk-title" type="button" data-tk-open="${esc(t.id)}">${esc(t.title)}</button>
      ${t.goal ? `<div class="tk-goal">${esc(clip(t.goal, 90))}</div>` : ''}
      ${totN ? `<div class="tk-chk"><span class="tk-chk-bar"><i style="width:${Math.round(doneN / totN * 100)}%"></i></span><span class="tk-chk-n">清单 ${doneN}/${totN}</span></div>` : ''}
      ${srcHtml(t)}
      <div class="tk-card-foot">
        ${acts.join('')}
        <button class="tk-btn tk-btn-ghost" type="button" data-tk-open="${esc(t.id)}">详情${(t.comments || []).length ? ' · 评论 ' + t.comments.length : ''}</button>
      </div>
    </article>`;
  }

  function colHtml(col, tasks) {
    let list = tasks.filter(t => t.status === col);
    if (col === 'todo') {
      const drafts = tasks.filter(t => t.status === 'draft');
      list = drafts.concat(list);   /* 草案排在待办列顶部，带「草案」标 */
    }
    const c = (data.counts || {});
    const extra = col === 'todo' && c.draft ? `<span class="tk-col-sub">含草案 ${c.draft}</span>` : '';
    return `<section class="tk-col" data-col="${col}">
      <header class="tk-col-head"><span class="tk-col-dot ${col}"></span><b>${COL_TITLE[col]}</b><span class="tk-col-n">${list.length}</span>${extra}</header>
      <div class="tk-col-body">${list.length ? list.map(cardHtml).join('') : '<div class="tk-col-empty">暂无任务</div>'}</div>
    </section>`;
  }

  function render() {
    const box = document.getElementById('tasksWrap');
    if (!box || !data) return;
    const c = data.counts || {};
    const tasks = data.tasks || [];
    box.innerHTML = `<div class="tk-page">
      <div class="tk-head">
        <div class="tk-head-l">
          <h2>任务看板</h2>
          <p>共 ${c.total || 0} 个任务 · 未完成 ${c.open || 0}（草案 ${c.draft || 0} · 待办 ${c.todo || 0} · 进行中 ${c.doing || 0} · 待验收 ${c.review || 0}）· 已完成 ${c.done || 0}${c.blocked ? ' · <b class="tk-red">阻塞 ' + c.blocked + '</b>' : ''}${c.overdue ? ' · <b class="tk-red">逾期 ' + c.overdue + '</b>' : ''}</p>
        </div>
        <div class="tk-head-acts">
          <button class="btn-black" id="tkNew" type="button">＋ 新建任务</button>
          <button class="btn-line" id="tkRefresh" type="button">刷新</button>
        </div>
      </div>
      <div class="tk-cols">${COLS.map(x => colHtml(x, tasks)).join('')}</div>
      <div class="tk-tip">小提示：总结页「验收清单」每行、问归墟回答底部都能「转任务」；任务卡片上的「↩ 来源」点了会跳回原条目并高亮原句。</div>
    </div>`;
    const nb = $('#tkNew', box); if (nb) nb.onclick = () => openNew({});
    const rb = $('#tkRefresh', box); if (rb) rb.onclick = () => refreshBadge();
    box.querySelectorAll('[data-tk-open]').forEach(b => b.onclick = () => openDetail(b.dataset.tkOpen));
    box.querySelectorAll('[data-tk-src]').forEach(b => b.onclick = (e) => { e.stopPropagation(); goSource(taskById(b.dataset.tkSrc)); });
    box.querySelectorAll('[data-tk-move]').forEach(b => b.onclick = (e) => { e.stopPropagation(); moveTask(b.dataset.tkMove, b.dataset.to, b); });
  }

  function goSource(t) {
    const s = (t && t.source) || {};
    if (!s.item_id) { toast('这条任务没有关联的来源条目'); return; }
    if (!itemById(s.item_id)) { toast('来源条目已不在当前库（可能被移入回收站或删除）'); return; }
    switchView('library');
    openItem(s.item_id, { highlight: s.quote || '' });
  }

  async function moveTask(id, to, btn) {
    if (busy) return; busy = true; if (btn) btn.disabled = true;
    try {
      const r = await api('/tasks/' + encodeURIComponent(id) + '/move', { method: 'POST', body: JSON.stringify({ status: to }) });
      const t = r.task || {};
      toast(`「${clip(t.title, 16)}」→ ${t.status_label || to}`);
      await refreshBadge();
    } catch (e) { toast(e.message); if (btn) btn.disabled = false; }
    finally { busy = false; }
  }

  /* ---------- 新建 / 转任务 ---------- */
  function openNew(pre, title) {
    const p = pre || {};
    modal(`<div class="modal-head"><div><div class="modal-title">${esc(title || '新建任务')}</div><div class="modal-sub">任务会落在对应状态列；来源固定记录「条目名 · 小节 · 原句」，卡片上常驻可回跳。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>标题 <input id="tkfTitle" type="text" maxlength="120" placeholder="一句话说清要做什么" value="${esc(p.title || '')}"></label>
        <label>目标 <textarea id="tkfGoal" rows="3" placeholder="要达成什么结果（可留空）">${esc(p.goal || '')}</textarea></label>
        <div class="tkf-row">
          <label>交付物 <input id="tkfDeliverable" type="text" maxlength="300" placeholder="交付什么（文件 / 链接 / 结论）" value="${esc(p.deliverable || '')}"></label>
          <label>截止日期 <input id="tkfDue" type="date" value="${esc(p.due || '')}"></label>
        </div>
        <div class="tkf-row">
          <label>状态 <select id="tkfStatus">${['draft', 'todo', 'doing', 'review'].map(s => `<option value="${s}"${(p.status || 'todo') === s ? ' selected' : ''}>${{ draft: '草案（先放着，确认后入列）', todo: '待办', doing: '进行中', review: '待验收' }[s]}</option>`).join('')}</select></label>
          <label>优先级 <select id="tkfPriority"><option value="normal">普通</option><option value="high">高</option><option value="low">低</option></select></label>
        </div>
        ${p.source ? `<div class="tkf-src"><b>来源</b>：${esc([p.source.item_title || '', p.source.section || ''].filter(Boolean).join(' · ') || '—')}${p.source.quote ? `<div class="tkf-quote">「${esc(clip(p.source.quote, 120))}」</div>` : ''}</div>` : ''}
      </div>
      <div class="modal-foot"><span class="hint">来源条目 ID：${esc((p.source || {}).item_id || '—')}</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="tkfSave" type="button">保存任务</button></div></div>`);
    const save = $('#tkfSave');
    if (p.priority) { const ps = $('#tkfPriority'); if (ps) ps.value = p.priority; }
    save.onclick = async () => {
      const body = {
        title: ($('#tkfTitle').value || '').trim(), goal: ($('#tkfGoal').value || '').trim(),
        deliverable: ($('#tkfDeliverable').value || '').trim(), due: ($('#tkfDue').value || '').trim(),
        status: $('#tkfStatus').value, priority: $('#tkfPriority').value, source: p.source || null,
        checklist: p.checklist || []
      };
      if (!body.title) { toast('请填写任务标题'); return; }
      save.disabled = true;
      try {
        const r = await api('/tasks', { method: 'POST', body: JSON.stringify(body) });
        closeModal();
        toast(`已保存任务「${clip(r.task.title, 18)}」（${r.task.status_label}）`);
        await refreshBadge();
      } catch (e) { toast(e.message); save.disabled = false; }
    };
    setTimeout(() => { const t = $('#tkfTitle'); if (t && !t.value) t.focus(); }, 30);
  }

  function quickFrom(src) {
    const s = src || {};
    const text = String(s.text || '').trim();
    openNew({
      title: clip(text, 60), goal: '', status: 'todo',
      source: { item_id: s.item_id || '', item_title: s.item_title || '', section: s.section || '', quote: text }
    }, '转成任务');
  }

  /* ---------- 详情弹窗 ---------- */
  function openDetail(id) {
    const t = taskById(id);
    if (!t) { toast('任务不存在（可能已被删除）'); refreshBadge(); return; }
    const s = t.source || {};
    const srcLine = (s.item_title || s.quote || s.item_id)
      ? `<div class="tkd-src"><div class="tkd-src-l"><b>来源</b>：${esc([s.item_title || s.item_id || '', s.section || ''].filter(Boolean).join(' · '))}</div>${s.quote ? `<div class="tkd-quote">「${esc(s.quote)}」</div>` : ''}${s.item_id ? `<button class="tk-btn" type="button" id="tkdGo">回到来源条目并高亮</button>` : ''}</div>` : '<div class="tkd-src tkd-nosrc">这条任务没有来源条目（手动新建）</div>';
    const chk = (t.checklist || []).map((x, i) => `<label class="tkd-chk"><input type="checkbox" data-tkd-chk="${i}"${x.done ? ' checked' : ''}><span>${esc(x.text)}</span></label>`).join('');
    const cmts = (t.comments || []).map(c => `<div class="tkd-cmt"><div class="tkd-cmt-meta">${esc(c.by || 'owner')} · ${esc(fmtTime(c.at))}</div><div class="tkd-cmt-tx">${esc(c.text)}</div></div>`).join('');
    modal(`<div class="modal-head"><div><div class="modal-title">任务详情 <span class="muted">${esc(t.id)}</span></div><div class="modal-sub">状态历史：${(t.status_history || []).map(h => esc(h.to === 'draft' ? '草案' : ({ todo: '待办', doing: '进行中', review: '待验收', done: '完成' }[h.to] || h.to))).join(' → ')}</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>标题 <input id="tkdTitle" type="text" maxlength="120" value="${esc(t.title)}"></label>
        <div class="tkf-row">
          <label>状态 <select id="tkdStatus">${['draft', 'todo', 'doing', 'review', 'done'].map(x => `<option value="${x}"${t.status === x ? ' selected' : ''}>${{ draft: '草案', todo: '待办', doing: '进行中', review: '待验收', done: '完成' }[x]}</option>`).join('')}</select></label>
          <label>优先级 <select id="tkdPriority">${[['normal', '普通'], ['high', '高'], ['low', '低']].map(x => `<option value="${x[0]}"${t.priority === x[0] ? ' selected' : ''}>${x[1]}</option>`).join('')}</select></label>
          <label>截止 <input id="tkdDue" type="date" value="${esc(t.due || '')}"></label>
        </div>
        <label>目标 <textarea id="tkdGoal" rows="2">${esc(t.goal || '')}</textarea></label>
        <label>交付物 <textarea id="tkdDel" rows="2">${esc(t.deliverable || '')}</textarea></label>
        <div class="tkd-block"><label class="tkd-blk-l"><input id="tkdBlocked" type="checkbox"${t.blocked ? ' checked' : ''}> 阻塞</label><input id="tkdBlockedWhy" type="text" maxlength="300" placeholder="阻塞原因（可选）" value="${esc(t.blocked_reason || '')}"></div>
        ${srcLine}
        ${chk ? `<div class="tkd-sec"><b>验收清单</b><div class="tkd-chks">${chk}</div></div>` : ''}
        <div class="tkd-sec"><b>评论（${(t.comments || []).length}）</b><div class="tkd-cmts">${cmts || '<div class="tkd-empty">还没有评论</div>'}</div>
          <div class="tkd-addc"><textarea id="tkdComment" rows="2" placeholder="写一条评论…"></textarea><button class="btn-soft sm" id="tkdAddComment" type="button">发表评论</button></div></div>
      </div>
      <div class="modal-foot"><button class="tk-btn tk-btn-danger" id="tkdDel" type="button">删除任务</button><div class="acts"><button class="btn" type="button" data-close>关闭</button><button class="btn primary" id="tkdSave" type="button">保存修改</button></div></div>`, 'lg');
    $('#tkdGo').onclick = () => { closeModal(); goSource(t); };
    $('#tkdSave').onclick = async () => {
      const btn = $('#tkdSave'); if (btn.disabled) return; btn.disabled = true;
      try {
        await api('/tasks/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify({
          title: ($('#tkdTitle').value || '').trim(), goal: ($('#tkdGoal').value || '').trim(),
          deliverable: ($('#tkdDel').value || '').trim(), due: ($('#tkdDue').value || '').trim(),
          priority: $('#tkdPriority').value, blocked: $('#tkdBlocked').checked, blocked_reason: ($('#tkdBlockedWhy').value || '').trim()
        }) });
        if ($('#tkdStatus').value !== t.status) {
          await api('/tasks/' + encodeURIComponent(id) + '/move', { method: 'POST', body: JSON.stringify({ status: $('#tkdStatus').value }) });
        }
        toast('任务已保存');
        await refreshBadge();
        closeModal(); openDetail(id);
      } catch (e) { toast(e.message); btn.disabled = false; }
    };
    document.querySelectorAll('[data-tkd-chk]').forEach(cb => cb.onchange = async () => {
      try { await api('/tasks/' + encodeURIComponent(id) + '/checklist/' + cb.dataset.tkdChk + '/toggle', { method: 'POST', body: '{}' }); await refreshBadge(); }
      catch (e) { toast(e.message); cb.checked = !cb.checked; }
    });
    $('#tkdAddComment').onclick = async () => {
      const tx = ($('#tkdComment').value || '').trim(); if (!tx) { toast('请先写评论内容'); return; }
      try { await api('/tasks/' + encodeURIComponent(id) + '/comments', { method: 'POST', body: JSON.stringify({ text: tx }) }); await refreshBadge(); closeModal(); openDetail(id); toast('评论已发表'); }
      catch (e) { toast(e.message); }
    };
    $('#tkdDel').onclick = () => confirmBox('删除任务', `确认删除任务「${clip(t.title, 30)}」？删除后不可恢复（只删任务，不影响来源条目）。`, '确认删除', async () => {
      try { await api('/tasks/' + encodeURIComponent(id), { method: 'DELETE' }); closeModal(); toast('任务已删除'); await refreshBadge(); }
      catch (e) { toast(e.message); }
    });
  }

  window.GxTasks = { open, refreshBadge, quickFrom, openNew };
})();
