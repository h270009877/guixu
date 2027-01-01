/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.26 定时巡检（B03）：4 个预设任务（启停 / 改时间 / 立即运行）+ 运行记录 + 导航红点提醒
   依赖 app.js 全局：api / state / esc / toast / fmtTime / modal / closeModal */
'use strict';
(function () {
  let data = null;
  let running = false;
  const TRIG = { schedule: '定时', manual: '手动', catchup: '错过补跑' };
  const WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];

  function $(s, r) { return (r || document).querySelector(s); }
  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function fmt(iso) { return iso ? fmtTime(iso) : '—'; }

  function jobCard(j) {
    const last = j.last_run;
    return `<article class="cr-card${j.enabled ? '' : ' is-off'}">
      <div class="cr-card-head">
        <div class="cr-name"><b>${esc(j.name)}</b>${j.preset ? '<span class="cr-tag">预设</span>' : '<span class="cr-tag is-custom">自定义</span>'}<span class="cr-act">${esc(j.action_label || j.action)}</span></div>
        <label class="cr-sw" title="启用 / 停用"><input type="checkbox" data-cr-toggle="${esc(j.id)}"${j.enabled ? ' checked' : ''}><span></span></label>
      </div>
      <p class="cr-desc">${esc(j.desc || '')}</p>
      <div class="cr-meta">
        <div><span class="cr-k">日程</span><b>${esc(j.schedule_text || '—')}</b></div>
        <div><span class="cr-k">下次运行</span><b>${j.enabled ? esc(fmt(j.next_run_at)) : '已停用'}</b></div>
        <div><span class="cr-k">上次运行</span><b class="${last && last.status !== 'ok' ? 'cr-fail' : ''}">${last ? esc(fmt(last.at)) + ' · ' + (last.status === 'ok' ? '成功' : '失败') + (last.trigger === 'manual' ? '（手动）' : last.trigger === 'catchup' ? '（错过补跑）' : '') : '还没有运行过'}</b></div>
      </div>
      ${last ? `<div class="cr-last${last.status !== 'ok' ? ' cr-last-fail' : ''}">${esc(last.summary || '')}</div>` : ''}
      <div class="cr-acts">
        <button class="btn-black sm" type="button" data-cr-run="${esc(j.id)}"${running ? ' disabled' : ''}>立即运行</button>
        <button class="btn-line sm" type="button" data-cr-edit="${esc(j.id)}">改日程</button>
        ${j.action === 'summary_batch' ? `<span class="cr-param">每次最多 ${esc((j.params || {}).limit || 5)} 条</span>` : ''}
      </div>
    </article>`;
  }

  function runsHtml(runs) {
    if (!runs || !runs.length) return '<div class="cr-empty">还没有运行记录。可以点某个任务的「立即运行」试一次。</div>';
    return `<table class="cr-runs"><thead><tr><th>时间</th><th>任务</th><th>触发</th><th>结果</th><th>耗时</th><th>摘要</th></tr></thead><tbody>${runs.map(r => `<tr>
      <td class="cr-mono">${esc(fmt(r.finished_at))}</td><td>${esc(r.job_name || r.job_id)}</td>
      <td>${esc(TRIG[r.trigger] || r.trigger || '')}${r.catchup ? ' <span class="cr-tag is-warn">补跑</span>' : ''}</td>
      <td><span class="cr-st ${r.status === 'ok' ? 'ok' : 'fail'}">${r.status === 'ok' ? '成功' : '失败'}</span></td>
      <td class="cr-mono">${esc(r.elapsed_ms != null ? (r.elapsed_ms >= 1000 ? (r.elapsed_ms / 1000).toFixed(1) + ' s' : r.elapsed_ms + ' ms') : '—')}</td>
      <td class="cr-sum">${esc(r.summary || r.error || '')}</td></tr>`).join('')}</tbody></table>`;
  }

  function render() {
    const box = document.getElementById('cronWrap');
    if (!box || !data) return;
    const jobs = data.jobs || [];
    box.innerHTML = `<div class="cr-page">
      <div class="cr-head">
        <div><h2>定时巡检</h2><p>内置调度线程跟随服务启动（每 20 秒检查一次，单进程防重入）；服务停机或电脑休眠错过的时间点，下次启动只补跑一次。只有<b>成功 / 失败</b>会写进运行记录，失败也会进操作日志。</p></div>
        <div class="cr-head-acts"><span class="cr-sum2">启用 ${esc(data.enabled)} / ${esc(data.total)} 个 · 下一个 ${esc(fmt(data.next_run_at))}</span><button class="btn-line" id="crRefresh" type="button">刷新</button></div>
      </div>
      <div class="cr-grid">${jobs.map(jobCard).join('')}</div>
      <section class="cr-hist"><div class="cr-hist-h"><b>运行记录</b><span class="muted">最近 ${(data.runs || []).length} 条（最多保留约 300 条）</span></div>${runsHtml(data.runs || [])}</section>
      <div class="cr-tip">预设 4 项：每日备份并校验、每周知识体检（只报告不改条目）、每周备份有效性复验、批量总结队列（给没有总结的条目补 E0 提炼要点，每次最多 5 条）。</div>
    </div>`;
    const rb = $('#crRefresh', box); if (rb) rb.onclick = () => open();
    box.querySelectorAll('[data-cr-toggle]').forEach(cb => cb.onchange = async () => {
      try {
        await api('/cron/jobs/' + encodeURIComponent(cb.dataset.crToggle), { method: 'PATCH', body: JSON.stringify({ enabled: cb.checked }) });
        toast(cb.checked ? '已启用' : '已停用');
        await open();
      } catch (e) { toast(e.message); cb.checked = !cb.checked; }
    });
    box.querySelectorAll('[data-cr-run]').forEach(b => b.onclick = () => runNow(b.dataset.crRun, b));
    box.querySelectorAll('[data-cr-edit]').forEach(b => b.onclick = () => editJob(b.dataset.crEdit));
  }

  async function open() {
    const box = document.getElementById('cronWrap');
    if (box && !data) box.innerHTML = '<div class="cr-empty">正在读取定时任务…</div>';
    try {
      data = await api('/cron/jobs');
      render();
      markSeen();
      await refreshSkillCount();
    } catch (e) {
      if (box) box.innerHTML = `<div class="cr-empty">读取定时任务失败：${esc(e.message)}</div>`;
    }
  }

  function markSeen() {
    const lastAt = (data && data.last_run_at) || '';
    if (lastAt) { try { localStorage.setItem('gx_cron_seen', lastAt); } catch (e) { /* ignore */ } }
    const dot = document.getElementById('cronDot'); if (dot) dot.hidden = true;
  }

  async function refreshSkillCount() { /* 定时巡检视图不显示技能数，这里保持占位便于以后扩展 */ }

  async function runNow(id, btn) {
    if (running) return;
    const job = ((data && data.jobs) || []).find(j => j.id === id) || {};
    if (job.action === 'backup_and_verify') {
      confirmBox('立即运行：' + (job.name || '定时任务'), '将马上执行一次备份并校验（数据大时可能要几十秒到几分钟），期间按钮不可重复点击。确认运行？', '开始运行', () => doRun(id, btn));
      return;
    }
    doRun(id, btn);
  }

  async function doRun(id, btn) {
    running = true;
    if (btn) { btn.disabled = true; btn.textContent = '运行中…'; }
    document.querySelectorAll('[data-cr-run]').forEach(b => { b.disabled = true; });
    try {
      const r = await api('/cron/jobs/' + encodeURIComponent(id) + '/run', { method: 'POST', body: '{}', timeout: 180000 });
      const run = r.run || {};
      toast((run.status === 'ok' ? '运行成功：' : '运行失败：') + (run.summary || ''));
      await open();
    } catch (e) {
      toast('运行失败：' + e.message);
      await open();
    } finally {
      running = false;
    }
  }

  function editJob(id) {
    const j = ((data && data.jobs) || []).find(x => x.id === id); if (!j) return;
    const sch = j.schedule || { kind: 'daily', time: '03:30' };
    const wd = sch.weekday != null ? sch.weekday : 0;
    modal(`<div class="modal-head"><div><div class="modal-title">改日程 · ${esc(j.name)}</div><div class="modal-sub">日程按本机时间计算；保存后下次运行时间立即重算。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>重复方式 <select id="crfKind"><option value="daily"${sch.kind === 'daily' ? ' selected' : ''}>每天</option><option value="weekly"${sch.kind === 'weekly' ? ' selected' : ''}>每周</option></select></label>
        <label id="crfWdWrap"${sch.kind === 'weekly' ? '' : ' hidden'}>星期几 <select id="crfWd">${WD.map((w, i) => `<option value="${i}"${i === wd ? ' selected' : ''}>每${w}</option>`).join('')}</select></label>
        <label>时间（24 小时制） <input id="crfTime" type="time" value="${esc(sch.time || '03:30')}"></label>
        ${j.action === 'summary_batch' ? `<label>每次最多补几条总结（1–20） <input id="crfLimit" type="number" min="1" max="20" value="${esc((j.params || {}).limit || 5)}"></label>` : ''}
      </div>
      <div class="modal-foot"><span class="hint">用「立即运行」可随时手动触发一次</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="crfSave" type="button">保存日程</button></div></div>`);
    const kindSel = $('#crfKind');
    kindSel.onchange = () => { const w = $('#crfWdWrap'); if (w) w.hidden = kindSel.value !== 'weekly'; };
    $('#crfSave').onclick = async () => {
      const kind = kindSel.value;
      const schedule = { kind, time: ($('#crfTime').value || '').trim() };
      if (kind === 'weekly') schedule.weekday = parseInt($('#crfWd').value, 10) || 0;
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(schedule.time)) { toast('时间格式应为 HH:MM，例如 03:30'); return; }
      const body = { schedule };
      if (j.action === 'summary_batch') body.params = { limit: parseInt($('#crfLimit').value, 10) || 5 };
      try {
        await api('/cron/jobs/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(body) });
        closeModal(); toast('日程已更新');
        await open();
      } catch (e) { toast(e.message); }
    };
  }

  /* 导航红点：boot 后拉一次；之后每 60 秒检查一次是否有新运行结果（页面开着时） */
  async function checkNotif(quiet) {
    try {
      const d = await api('/cron/jobs');
      const lastAt = d.last_run_at || '';
      let seen = '';
      try { seen = localStorage.getItem('gx_cron_seen') || ''; } catch (e) { /* ignore */ }
      const dot = document.getElementById('cronDot');
      if (lastAt && lastAt !== seen) {
        if (dot) dot.hidden = false;
        if (!quiet) {
          const r = (d.runs || [])[0];
          if (r) { data = d; if (state.view === 'cron') { render(); markSeen(); } else toast(`定时巡检有新结果：${r.job_name} · ${r.status === 'ok' ? '成功' : '失败'}`); }
        }
      } else if (dot) { dot.hidden = true; }
      if (state.view === 'cron') { data = d; render(); }
    } catch (e) { /* 静默：不打扰使用 */ }
  }

  function watch() {
    checkNotif(false);
    if (watch._t) clearInterval(watch._t);
    watch._t = setInterval(() => { if (!document.hidden) checkNotif(false); }, 60000);
  }

  window.GxCron = { open, watch, checkNotif };
})();
