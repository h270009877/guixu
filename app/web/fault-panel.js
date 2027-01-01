/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 · 启动故障扫描弹窗
 * 页面启动后自动 GET /api/v1/faults/scan；发现 unresolved 故障时列出
 * 现象、错误日志与尝试次数，用户可登记解决方法及是否允许下次自动重试。
 * v0.29.0：窗口下方左侧「自动处理」开关（检测到故障后自动交给智能体），
 *          右侧「发送给 DEEPSEEK」（自动修复并登记解决方法）与「发送给 WORKBUDDY」（生成任务单）。 */
(function () {
  'use strict';
  /* app.js 在 IIFE 内定义 api / modal 等函数；通过它显式导出的底座调用，避免跨脚本作用域失效。 */
  const ui = window.GxFaultUi || {};
  const api = ui.api, modal = ui.modal, closeModal = ui.closeModal, toast = ui.toast, appState = ui.state || {};
  const SOURCE = { startup: '启动自检', runtime: '运行期异常', manual: '人工登记', seed: '历史案例', plugin: '网页采集插件' };
  const CATEGORY = {
    port_occupied: '端口占用', stale_service: '旧服务/僵死进程', bat_encoding: '启动脚本编码',
    dependency_missing: '依赖缺失', runtime_exception: '运行期异常', io_error: '读写失败', config: '配置错误',
    other: '其他', plugin_connection: '插件连接失败', plugin_runtime: '插件运行异常',
    plugin_permission: '插件权限/页面受限', plugin_data: '插件数据异常',
  };
  const TERMINAL = { done: 1, failed: 1, error: 1, cancelled: 1, manual: 1 };
  const state = { last: null, booted: false, selId: '', autoRan: {}, job: null, pollTimer: null, progSeen: 0 };

  function h(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }
  function when(v) {
    if (!v) return '—';
    const d = new Date(v);
    if (isNaN(d.getTime())) return String(v);
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  function text(v) { const s = String(v == null ? '' : v).trim(); return s || '（未提供）'; }
  function errText(e) { return String((e && e.message) || e || '未知错误'); }
  function modalIsBusy() { return !!document.querySelector('#modalRoot .modal-mask'); }
  function isFaultModalOpen() { return !!document.querySelector('#modalRoot .fault-modal'); }
  function settings() { return (appState && appState.settings) || {}; }
  function isAutoOn() { return !!settings().fault_auto_fix; }
  function autoProvider() { return settings().fault_auto_provider === 'workbuddy' ? 'workbuddy' : 'deepseek'; }

  async function scan() {
    const d = await api('/faults/scan', { timeout: 15000 });
    state.last = d;
    return d;
  }

  async function saveFaultSettings(patch) {
    const d = await api('/settings', { method: 'PATCH', body: JSON.stringify(patch) });
    if (appState && d && d.settings) appState.settings = Object.assign({}, appState.settings || {}, d.settings);
    return (d && d.settings) || {};
  }

  async function copyText(t) {
    const s = String(t || '');
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(s); return true; }
    } catch (_) { /* 继续用降级方案 */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = s; ta.setAttribute('readonly', 'readonly');
      ta.style.position = 'fixed'; ta.style.left = '-9999px'; ta.style.top = '0';
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return !!ok;
    } catch (_) { return false; }
  }

  function openWorkBuddy() {
    const d = window.guixuDesktop;
    if (d && typeof d.openWorkBuddy === 'function') {
      try { d.openWorkBuddy(); return true; } catch (_) { /* 走提示 */ }
    }
    return false;
  }

  function recordSummary(rec, sel) {
    const res = (rec && rec.resolution) || {};
    const last = (res.result === 'failed' && res.notes)
      ? `<div class="fp-last">上次尝试（${h(res.action || '未记录动作')}）：${h(res.notes)}</div>` : '';
    return `<div class="fp-card" data-fp-id="${h(rec.id)}" tabindex="0" aria-selected="${sel ? 'true' : 'false'}">
      <div class="fp-item-head">
        <span class="fp-pick" aria-hidden="true"></span>
        <div class="fp-item-title">${h(text(rec.title))}</div>
        <span class="fp-badge">未解决</span>
        <span class="fp-badge source">${h(SOURCE[rec.source] || rec.source || '未知来源')}</span>
      </div>
      <div class="fp-item-meta">${h(rec.id)} · ${h(CATEGORY[rec.category] || rec.category || '其他')} · 首次 ${h(when(rec.at))} · 最近 ${h(when(rec.last_seen))} · 发生 ${Number(rec.occurrences) || 1} 次 · 已尝试 ${Number(rec.attempts) || 0} 次</div>
      <div class="fp-symptom">${h(text(rec.symptom))}</div>
      ${last}
      <details class="fp-details"><summary>查看错误日志</summary><pre>${h(text(rec.error_log))}</pre></details>
      <div class="fp-item-actions"><button class="btn small" type="button" data-fp-resolve="${h(rec.id)}">登记解决方法</button></div>
    </div>`;
  }

  function listItems() {
    const d = state.last || {};
    const items = Array.isArray(d.items) ? d.items : [];
    return items;
  }

  function selectedItem() {
    const items = listItems();
    if (!items.length) return null;
    return items.find(x => x.id === state.selId) || items[0];
  }

  function footerHtml() {
    const on = isAutoOn();
    const prov = autoProvider();
    return `<div class="fp-foot">
      <div class="fp-foot-l">
        <label class="fp-switch" title="检测到未解决故障后，自动发送给智能体处理">
          <input type="checkbox" id="fpAutoFix" ${on ? 'checked' : ''} aria-label="自动处理">
          <span class="fp-track"><span class="fp-knob"></span></span>
          <span class="fp-switch-lb">自动处理</span>
        </label>
        <select id="fpAutoProvider" class="fp-sel" title="自动处理交给哪个智能体" aria-label="自动处理使用的智能体">
          <option value="deepseek" ${prov === 'deepseek' ? 'selected' : ''}>DeepSeek（自动修复）</option>
          <option value="workbuddy" ${prov === 'workbuddy' ? 'selected' : ''}>WorkBuddy（任务单）</option>
        </select>
      </div>
      <div class="fp-foot-r">
        <button class="btn" type="button" id="fpSendDeepseek">发送给 DEEPSEEK</button>
        <button class="btn" type="button" id="fpSendWorkbuddy">发送给 WORKBUDDY</button>
        <button class="btn" type="button" data-close>稍后处理</button>
        <button class="btn" type="button" id="fpRescan">重新扫描</button>
      </div>
    </div>`;
  }

  function showList(data) {
    state.last = data || state.last || {};
    const d = state.last;
    const items = Array.isArray(d.items) ? d.items : [];
    const count = Number(d.count != null ? d.count : items.length) || 0;
    if (!count) return;
    if (!items.some(x => x.id === state.selId)) state.selId = items.length ? items[0].id : '';
    const stats = d.stats || {};
    const dir = stats.dir || '';
    modal(`<div class="fp-kicker">启动故障扫描</div>
      <h2>发现 ${count} 项尚未解决的故障</h2>
      <div class="fp-lead">以下故障记录来自「故障记录」文件夹。请查看现象与错误日志；解决后填写实际处理方法，系统会在下次遇到同类故障时尝试参考。主程序不会静默忽略这些记录。</div>
      <div class="fp-stats"><span>记录总数 <b>${Number(stats.total) || 0}</b></span><span>已解决 <b>${Number(stats.resolved) || 0}</b></span><span>未解决 <b>${Number(stats.unresolved != null ? stats.unresolved : count) || count}</b></span><span>本次显示 <b>${items.length}</b> 项</span></div>
      <div class="fp-list" id="fpList">${items.map(rec => recordSummary(rec, rec.id === state.selId)).join('')}</div>
      <div class="fp-note">登记时若勾选「允许自动重试一次」，该经验会以白名单动作 <code>retry_once</code> 保存；自由填写的步骤仅作排障参考，不会被当成命令执行。</div>
      ${dir ? `<div class="fp-dir">记录目录：${h(dir)}</div>` : ''}
      ${footerHtml()}`, 'fault-modal');
    bindList();
  }

  function bindList() {
    const items = listItems();
    document.querySelectorAll('#modalRoot [data-fp-resolve]').forEach(btn => {
      btn.onclick = ev => {
        if (ev) ev.stopPropagation();
        const rec = items.find(x => x.id === btn.dataset.fpResolve);
        if (rec) showResolve(rec);
      };
    });
    document.querySelectorAll('#modalRoot .fp-card[data-fp-id]').forEach(card => {
      card.classList.toggle('is-sel', card.dataset.fpId === state.selId);
      const pick = () => {
        const id = card.dataset.fpId;
        if (!id || id === state.selId) return;
        state.selId = id;
        document.querySelectorAll('#modalRoot .fp-card[data-fp-id]').forEach(c => {
          const on = c.dataset.fpId === id;
          c.classList.toggle('is-sel', on);
          c.setAttribute('aria-selected', on ? 'true' : 'false');
        });
      };
      card.onclick = pick;
      card.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); pick(); } };
    });

    const re = document.querySelector('#fpRescan');
    if (re) re.onclick = async () => {
      re.disabled = true; re.textContent = '扫描中…';
      try {
        const n = await scan();
        if (!Number(n.count) || !(n.items || []).length) { closeModal(); toast('重新扫描完成：当前没有未解决的故障'); }
        else showList(n);
      } catch (e) { re.disabled = false; re.textContent = '重新扫描'; toast('重新扫描失败：' + errText(e)); }
    };

    const sw = document.querySelector('#fpAutoFix');
    if (sw) sw.onchange = async () => {
      const want = !!sw.checked;
      try {
        await saveFaultSettings({ fault_auto_fix: want });
        if (!want) { toast('已关闭自动处理'); return; }
        if (maybeRunAuto()) toast('已开启自动处理：正在自动处理所选故障');
        else toast('已开启自动处理：当前故障本次会话已尝试过，可选中其他故障或手动点「发送给…」');
      } catch (e) { sw.checked = !want; toast('保存设置失败：' + errText(e)); }
    };

    const sel = document.querySelector('#fpAutoProvider');
    if (sel) sel.onchange = async () => {
      const want = sel.value === 'workbuddy' ? 'workbuddy' : 'deepseek';
      try {
        await saveFaultSettings({ fault_auto_provider: want });
        toast(want === 'deepseek' ? '自动处理：DeepSeek 自动修复并登记解决方法' : '自动处理：生成 WorkBuddy 任务单（半自动）');
        if (isAutoOn()) maybeRunAuto();
      } catch (e) { toast('保存设置失败：' + errText(e)); }
    };

    const dk = document.querySelector('#fpSendDeepseek');
    if (dk) dk.onclick = () => { const rec = selectedItem(); if (rec) sendTo('deepseek', rec, false); };
    const wb = document.querySelector('#fpSendWorkbuddy');
    if (wb) wb.onclick = () => { const rec = selectedItem(); if (rec) sendTo('workbuddy', rec, false); };
  }

  /* 自动处理：只在本次页面会话里对同一故障自动触发一次，避免刷新/重扫反复调用 */
  function maybeRunAuto() {
    if (!isAutoOn()) return false;
    const rec = selectedItem();
    if (!rec || state.autoRan[rec.id]) return false;
    sendTo(autoProvider(), rec, true);
    return true;
  }

  function showStartError(e, auto, rid) {
    const msg = errText(e);
    modal(`<div class="fp-kicker">智能处理</div>
      <h2>无法发送给智能体</h2>
      <div class="warn-box fp-start-err">${h(msg)}</div>
      <div class="fp-lead">${e && e.code === 'outbound_disabled' ? '请到「设置 › 出站网络请求」开启总开关后再试。' : '请到「设置 › AI 服务」检查 DeepSeek 的 API Key、模型与接口地址；也可以改用「发送给 WORKBUDDY」生成任务单。'}</div>
      <div class="foot"><button class="btn" type="button" id="fpErrBack">返回故障列表</button><button class="btn primary" type="button" data-close>关闭</button></div>`, 'fault-modal');
    const b = document.querySelector('#fpErrBack');
    if (b) b.onclick = () => { if (auto && rid) delete state.autoRan[rid]; scan().then(n => { if (Number(n.count) && (n.items || []).length) showList(n); else closeModal(); }).catch(() => { if (state.last) showList(state.last); else closeModal(); }); };
  }

  async function sendTo(provider, rec, auto) {
    if (!rec) return;
    state.autoRan[rec.id] = true;
    if (provider === 'workbuddy') { await showWorkbuddy(rec, auto); return; }
    /* 先切到进度弹窗，避免等待请求返回时界面无反应 */
    showProgressShell(provider, rec);
    try {
      const d = await api('/faults/' + encodeURIComponent(rec.id) + '/ai-fix', {
        method: 'POST', body: JSON.stringify({ provider: 'deepseek' }), timeout: 30000,
      });
      const job = d.job;
      if (!job || !job.id) throw new Error('服务未返回处理任务');
      state.job = job;
      if (TERMINAL[job.status]) { paintProgress(job); return; }
      paintProgress(job);
      pollJob(job.id);
    } catch (e) {
      showStartError(e, auto, rec.id);
    }
  }

  function stopPoll() {
    if (state.pollTimer) { clearTimeout(state.pollTimer); state.pollTimer = null; }
  }

  async function pollJob(jobId) {
    stopPoll();
    try {
      const d = await api('/faults/ai-fix/' + encodeURIComponent(jobId), { timeout: 15000 });
      const job = d.job;
      if (!job) throw new Error('任务不存在');
      state.job = job;
      paintProgress(job);
      if (TERMINAL[job.status]) { stopPoll(); onJobDone(job); return; }
    } catch (e) {
      /* 轮询失败不立即放弃（本地服务短暂重启等）：稍后再试，最多持续到用户关闭弹窗 */
      if (state.job && state.job.id === jobId) {
        try { state.pollTimer = setTimeout(() => pollJob(jobId), 1600); } catch (_) { /* 忽略 */ }
      }
      return;
    }
    if (state.job && state.job.id === jobId) state.pollTimer = setTimeout(() => pollJob(jobId), 850);
  }

  function onJobDone(job) {
    const res = job.result || {};
    const items = listItems();
    const rec = items.find(x => x.id === job.fault_id);
    if (res.resolved) toast('DeepSeek 已修复并登记解决方法');
    else if (job.status === 'cancelled') toast('已停止处理');
    else toast('DeepSeek 未能修复该故障，已记录本次尝试');
    /* 后台刷新一次列表缓存，返回列表时展示最新状态 */
    scan().then(n => { if (job.status !== 'cancelled') state.last = n; }).catch(() => {});
    if (rec) { /* 保留选中项供返回列表时定位 */ state.selId = rec.id; }
  }

  function progressShellHtml(provider, rec) {
    return `<div class="fp-kicker">智能处理 · ${provider === 'workbuddy' ? 'WorkBuddy' : 'DeepSeek'}</div>
      <h2 id="fpProgTitle">正在分析并修复故障…</h2>
      <div class="fp-lead" id="fpProgLead">故障：<b>${h(text(rec.title))}</b>（${h(rec.id)}）</div>
      <div class="fp-prog" id="fpProg">
        <div class="fp-prog-status" id="fpProgStatus"><span class="fp-spin" aria-hidden="true"></span><span id="fpProgStatusText">正在启动处理任务…</span></div>
        <ol class="fp-prog-log" id="fpProgLog"></ol>
        <div class="fp-prog-result" id="fpProgResult" hidden></div>
      </div>
      <div class="fp-foot">
        <div class="fp-foot-l"><span class="fp-prog-hint" id="fpProgHint">处理期间可点「停止」取消；关闭窗口不会中断处理。</span></div>
        <div class="fp-foot-r">
          <button class="btn" type="button" id="fpStop">停止</button>
          <button class="btn" type="button" id="fpProgBack" hidden>返回故障列表</button>
          <button class="btn" type="button" data-close>关闭</button>
        </div>
      </div>`;
  }

  function showProgressShell(provider, rec) {
    stopPoll();
    state.progSeen = 0;
    modal(progressShellHtml(provider, rec), 'fault-modal');
    const stop = document.querySelector('#fpStop');
    if (stop) stop.onclick = async () => {
      if (!state.job || !state.job.id) return;
      stop.disabled = true; stop.textContent = '正在停止…';
      try { await api('/faults/ai-fix/' + encodeURIComponent(state.job.id) + '/cancel', { method: 'POST', body: '{}' }); }
      catch (e) { stop.disabled = false; stop.textContent = '停止'; toast('停止失败：' + errText(e)); }
    };
    const back = document.querySelector('#fpProgBack');
    if (back) back.onclick = () => { stopPoll(); refreshList(); };
  }

  async function refreshList() {
    try {
      const n = await scan();
      if (Number(n.count) && (n.items || []).length) showList(n);
      else { closeModal(); toast('当前没有未解决的故障'); }
    } catch (e) { if (state.last) showList(state.last); else closeModal(); }
  }

  const KIND_LABEL = { info: '·', ai: 'AI', tool: '工具', result: '结果', error: '失败', ok: '完成' };

  function paintProgress(job) {
    const logEl = document.querySelector('#fpProgLog');
    if (!logEl) return;
    const log = Array.isArray(job.log) ? job.log : [];
    /* 追加新日志（只追加，不重绘已有节点，保持滚动位置体验） */
    for (let i = logEl.children.length; i < log.length; i++) {
      const it = log[i] || {};
      const li = document.createElement('li');
      li.className = 'fp-log-item k-' + (it.kind || 'info');
      li.innerHTML = `<span class="fp-log-k">${h(KIND_LABEL[it.kind] || '·')}</span><span class="fp-log-t">${h(it.text || '')}</span>`;
      logEl.appendChild(li);
    }
    logEl.scrollTop = logEl.scrollHeight;

    const st = job.status || '';
    const statusText = document.querySelector('#fpProgStatusText');
    const spin = document.querySelector('#fpProgStatus .fp-spin');
    const title = document.querySelector('#fpProgTitle');
    const stop = document.querySelector('#fpStop');
    const back = document.querySelector('#fpProgBack');
    const hint = document.querySelector('#fpProgHint');
    const resBox = document.querySelector('#fpProgResult');
    const running = !TERMINAL[st];
    if (spin) spin.style.display = running ? '' : 'none';
    if (statusText) {
      statusText.textContent = running ? (`进行中…（第 ${Number(job.rounds) || 1} 轮）`)
        : st === 'done' ? '处理完成：已修复并自动登记解决方法'
          : st === 'failed' ? '处理完成：未能修复，本次尝试已记录'
            : st === 'error' ? '处理失败' : st === 'cancelled' ? '已停止' : '已完成';
    }
    if (title) {
      title.textContent = running ? 'DeepSeek 正在分析并修复故障…'
        : st === 'done' ? '已修复并登记解决方法'
          : st === 'failed' ? '本次未能修复故障'
            : st === 'error' ? '处理失败' : '已停止处理';
    }
    if (stop) { stop.hidden = !running; stop.disabled = false; stop.textContent = '停止'; }
    if (back) back.hidden = running;
    if (hint) hint.textContent = running ? '处理期间可点「停止」取消；关闭窗口不会中断处理。' : '可返回故障列表查看最新状态，或关闭本窗口。';

    const res = job.result || {};
    if (resBox && !running) {
      let html = '';
      const steps = Array.isArray(res.steps) ? res.steps : [];
      if (steps.length) {
        html += '<div class="fp-res-lb">实际解决方法</div><ol class="fp-res-steps">' + steps.map(s => `<li>${h(s)}</li>`).join('') + '</ol>';
      }
      if (res.notes) html += `<div class="fp-res-notes">${h(res.notes)}</div>`;
      if (res.error) html += `<div class="fp-res-err">${h(res.error)}</div>`;
      const ch = Array.isArray(res.changes) ? res.changes : [];
      if (ch.length) html += '<div class="fp-res-chg">已自动修改：' + ch.map(x => `<code>${h(x)}</code>`).join(' ') + '（原文件已备份到 故障记录/自动修复备份/）</div>';
      if (res.resolved) html += '<div class="fp-res-tip">故障已标记为「已解决」；若修改了后端代码，重启归墟服务后生效。</div>';
      resBox.innerHTML = html;
      resBox.hidden = !html;
    }
  }

  async function showWorkbuddy(rec, auto) {
    try {
      const d = await api('/faults/' + encodeURIComponent(rec.id) + '/ai-fix', {
        method: 'POST', body: JSON.stringify({ provider: 'workbuddy' }), timeout: 20000,
      });
      const job = d.job || {};
      const res = job.result || {};
      const task = res.task_text || '';
      const copied = task ? await copyText(task) : false;
      const desktop = !!(window.guixuDesktop && typeof window.guixuDesktop.openWorkBuddy === 'function');
      modal(`<div class="fp-kicker">智能处理 · WorkBuddy</div>
        <h2>已生成 WorkBuddy 故障处理任务单</h2>
        <div class="fp-lead">WorkBuddy 客户端没有开放给外部程序直接提交任务的接口${desktop ? '' : '（浏览器打开时无法自动唤起客户端）'}，所以这里是<b>半自动</b>：任务单已${copied ? '复制到剪贴板' : '生成在下方'}，打开 WorkBuddy 新建对话后粘贴发送即可；它修好后会按任务单里的接口登记解决方法。</div>
        ${res.task_file ? `<div class="fp-dir">任务单文件：${h(res.task_file)}</div>` : ''}
        <textarea class="fp-task" id="fpTaskText" rows="12" readonly>${h(task)}</textarea>
        <div class="fp-auto-row">
          <button class="btn primary" type="button" id="fpOpenWb">打开 WorkBuddy</button>
          <button class="btn" type="button" id="fpCopyTask">${copied ? '已复制 · 再复制一次' : '复制任务单'}</button>
          <span class="fp-copy-state" id="fpCopyState">${copied ? '已复制到剪贴板，可直接 Ctrl+V 粘贴' : '未自动复制，请点「复制任务单」或手动全选复制'}</span>
        </div>
        <div class="foot"><button class="btn" type="button" id="fpWbBack">返回故障列表</button><button class="btn" type="button" data-close>稍后处理</button></div>`, 'fault-modal');
      const openBtn = document.querySelector('#fpOpenWb');
      if (openBtn) openBtn.onclick = async () => {
        if (!openWorkBuddy()) { toast('请打开 WorkBuddy 客户端，新建对话后粘贴（Ctrl+V）发送'); return; }
        toast('已打开 WorkBuddy：新建对话，粘贴（Ctrl+V）任务单发送');
      };
      const copyBtn = document.querySelector('#fpCopyTask');
      if (copyBtn) copyBtn.onclick = async () => {
        const ok = await copyText(task);
        const st = document.querySelector('#fpCopyState');
        if (st) st.textContent = ok ? '已复制到剪贴板，可直接 Ctrl+V 粘贴' : '复制失败：请在文本框内手动全选复制（Ctrl+A / Ctrl+C）';
        if (ok) toast('任务单已复制到剪贴板');
      };
      const back = document.querySelector('#fpWbBack');
      if (back) back.onclick = () => refreshList();
      if (auto) toast('自动处理：已生成 WorkBuddy 任务单' + (copied ? '并复制到剪贴板' : ''));
    } catch (e) {
      showStartError(e, auto, rec.id);
    }
  }

  function showResolve(rec) {
    const res = rec.resolution || {};
    modal(`<div class="fp-kicker">故障 ${h(rec.id)}</div>
      <h2>登记解决方法</h2>
      <div class="fp-lead">写下你实际执行并验证有效的步骤。保存后该记录会从「未解决」变为「已解决」，并在下次启动扫描时不再提示。</div>
      <div class="fp-record">
        <div class="fp-item-title">${h(text(rec.title))}</div>
        <div class="fp-symptom">${h(text(rec.symptom))}</div>
      </div>
      <form class="fp-form" id="fpResolveForm" novalidate>
        <label class="fp-label" for="fpSteps">实际解决方法（每行一个步骤，必填）</label>
        <textarea id="fpSteps" rows="4" placeholder="例如：关闭占用 8765 端口的旧进程；重新启动归墟并确认页面恢复。">${h((res.steps || []).join('\n'))}</textarea>
        <label class="fp-check"><input type="checkbox" id="fpAuto" ${res.action === 'retry_once' ? 'checked' : ''}><span>允许系统下次遇到同类故障时自动重试一次（<code>retry_once</code>）</span></label>
        <div class="fp-help">仅在「重试一次」确实能解决这类问题时勾选；不要勾选需要人工改配置、重启或重新配对的问题。</div>
        <div class="fp-err" id="fpFormErr" role="alert"></div>
        <div class="foot"><button class="btn" type="button" id="fpBack">返回列表</button><button class="btn primary" type="submit" id="fpSubmit">保存并标记已解决</button></div>
      </form>`, 'fault-modal');
    const back = document.querySelector('#fpBack');
    if (back) back.onclick = async () => {
      try { const n = await scan(); showList(n); } catch (e) { showList(state.last); }
    };
    const form = document.querySelector('#fpResolveForm');
    if (!form) return;
    form.onsubmit = async ev => {
      ev.preventDefault();
      const ta = document.querySelector('#fpSteps');
      const auto = document.querySelector('#fpAuto');
      const err = document.querySelector('#fpFormErr');
      const submit = document.querySelector('#fpSubmit');
      const steps = String((ta && ta.value) || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
      if (!steps.length) {
        if (err) err.textContent = '请先填写至少一条实际解决方法。';
        if (ta) ta.focus();
        return;
      }
      if (err) err.textContent = '';
      if (submit) { submit.disabled = true; submit.textContent = '正在保存…'; }
      try {
        await api('/faults/' + encodeURIComponent(rec.id) + '/resolve', {
          method: 'POST',
          body: JSON.stringify({
            result: 'ok', type: 'manual', action: (auto && auto.checked) ? 'retry_once' : 'manual_resolved',
            steps, notes: '用户登记已解决，实际解决方法见步骤',
          }),
        });
        toast('已保存解决方法并标记为已解决');
        const n = await scan();
        if (Number(n.count) && (n.items || []).length) showList(n);
        else { closeModal(); toast('当前没有未解决的故障'); }
      } catch (e) {
        if (err) err.textContent = '保存失败：' + errText(e);
        if (submit) { submit.disabled = false; submit.textContent = '保存并标记已解决'; }
      }
    };
  }

  async function scanOnBoot() {
    if (state.booted) return state.last;
    state.booted = true;
    try {
      /* 先刷新一次设置，保证「自动处理」开关状态来自后端最新值 */
      try {
        const sd = await api('/settings', { timeout: 8000 });
        if (appState && sd && sd.settings) appState.settings = Object.assign({}, appState.settings || {}, sd.settings);
      } catch (_) { /* 读取失败按默认关闭处理 */ }
      const d = await scan();
      if (Number(d.count) && (d.items || []).length) {
        if (!modalIsBusy() || isFaultModalOpen()) { showList(d); maybeRunAuto(); }
        else setTimeout(() => { if (!modalIsBusy()) { showList(d); maybeRunAuto(); } }, 1800);
      }
      return d;
    } catch (e) {
      try { console.warn('[归墟] 启动故障扫描失败：', e); } catch (_) { /* 忽略 */ }
      return null;
    }
  }

  window.FaultPanel = { scan, showList, showResolve, scanOnBoot, sendTo, maybeRunAuto, _state: state };
  const kick = () => setTimeout(scanOnBoot, 320);
  if (document.readyState === 'complete') kick();
  else window.addEventListener('load', kick, { once: true });
})();
