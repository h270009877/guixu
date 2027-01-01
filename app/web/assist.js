/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 外部协助 · 手写原生 JS，无外部依赖。
   WorkBuddy：只做诚实的桌面接力（复制任务→粘贴发送→带回回答）；
   已配置的 Agent Hub MCP 智能体：归墟后台直接调用并自动沉淀待核验知识。 */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const h = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const S = { inited: false, engines: [], workbuddy: {}, saveLib: null, loaded: false, loading: false,
    busy: false, relay: null, task: null, taskEngine: '', polling: false, pollFails: 0, timer: null, loadError: '' };
  const STATUS = {
    queued: '已排队，等待外部助手接单…', dispatched: '任务已派发给外部助手…', running: '外部助手正在处理，请稍候…',
    retry_wait: '上次调用暂时失败，稍后会自动重试…', result_received: '已收到外部助手的回答…',
    validating: '正在校验回答与来源…', ingesting: '回答已收到，正在写入知识库…',
    ingested: '已完成，回答已自动保存为待核验知识。', rejected: '任务未通过校验，没有写入知识库。',
    failed: '外部助手执行失败，未生成知识。', timed_out: '外部助手响应超时，结果未完成。',
    outcome_unknown: '连接中断，无法确认外部助手是否已完成，请先核对再重试。',
    cancel_requested: '正在请求停止任务…', cancelled: '任务已停止。', ingest_failed: '回答已收到，但写入知识库失败。'
  };

  function makeKey() {
    const a = new Uint8Array(12);
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(a);
    else for (let i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256);
    return 'gx-assist-' + Array.from(a, x => x.toString(16).padStart(2, '0')).join('');
  }
  function engineObj() { return S.engines.find(e => e.id === ($('#assistEngine') || {}).value) || S.engines[0] || null; }
  function isRelay(e) { return !!e && e.kind === 'relay'; }

  function skeleton(root) {
    root.innerHTML = `
      <div class="assist-page">
        <header class="assist-hero">
          <div class="assist-hero-copy">
            <div class="assist-kicker">EXTERNAL ASSIST · 外部协助</div>
            <h2 class="assist-title">把难题交给外部助手，把结果留在归墟。</h2>
            <p class="assist-lead">写下你的问题，选一个 MCP 引擎发送。外部回答先给你看；值得留下的内容，一键变成等待核验的知识文件。</p>
          </div>
          <div class="assist-conn" id="assistConn"><i></i><span>读取 MCP 状态…</span></div>
        </header>
        <div class="assist-layout">
          <div class="assist-main">
            <section class="assist-card" aria-label="输入外部协助任务">
              <div class="assist-card-head">
                <div class="assist-card-title"><svg class="ic" aria-hidden="true"><use href="#i-sparkle"></use></svg><span>要请外部助手做什么？</span></div>
                <span class="assist-soft-tag">Ctrl + Enter 发送</span>
              </div>
              <textarea class="assist-input" id="assistPrompt" maxlength="8000" spellcheck="false" placeholder="输入对话，例如：&#10;帮我分析 HTTP://WWW.BAIDU.COM 的网站结构及搜索解析理论；&#10;把上述反馈整理成一份知识文件。"></textarea>
              <div class="assist-controls">
                <label class="assist-engine-field" for="assistEngine"><span>引擎 · 选择 MCP 连接的智能体</span>
                  <select class="assist-select" id="assistEngine" disabled><option>正在读取可用引擎…</option></select>
                </label>
                <div class="assist-send-area">
                  <span class="assist-hint" id="assistEngineHint"></span>
                  <button class="assist-btn primary" id="assistSend" type="button" disabled>发送 <span aria-hidden="true">→</span></button>
                </div>
              </div>
              <div class="assist-footnote"><svg class="ic" aria-hidden="true"><use href="#i-check"></use></svg><span>发送只会复制你输入的任务文本；不会自动读取或上传整个知识库。外部回答默认是未经核验的参考，请核对事实与引用。</span></div>
            </section>
            <section class="assist-flow" id="assistFlow" aria-live="polite" aria-label="外部协助进展与结果"></section>
          </div>
          <aside class="assist-guide" aria-label="外部协助怎么用">
            <div class="assist-guide-head"><svg class="ic" aria-hidden="true"><use href="#i-link"></use></svg><span>三步完成一次协助</span></div>
            <div class="assist-step"><span class="assist-num">1</span><div><b>写下要办的事</b><p>说清目的、范围与想要的格式，就像交代一位同事。</p></div></div>
            <div class="assist-step"><span class="assist-num">2</span><div><b>选对引擎发送</b><p>WorkBuddy 用桌面接力；已配置的自动智能体会在后台执行。</p></div></div>
            <div class="assist-step"><span class="assist-num">3</span><div><b>把成果留在归墟</b><p>带回回答后生成知识文件，自动标为待核验，不覆盖旧内容。</p></div></div>
            <div class="assist-guide-note">WorkBuddy 接力：发送后切到 WorkBuddy 新对话，粘贴（Ctrl+V）并发送。拿到答复后回这里粘贴，再点「生成知识文件」。</div>
          </aside>
        </div>
      </div>`;
    $('#assistPrompt', root).addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); send(); } });
    $('#assistSend', root).addEventListener('click', send);
    $('#assistEngine', root).addEventListener('change', renderEngineHint);
    $('#assistFlow', root).addEventListener('click', onFlowClick);
    $('#assistFlow', root).addEventListener('input', e => { if (e.target && e.target.id === 'assistReply' && S.relay) S.relay.reply = e.target.value; });
  }

  function renderConn() {
    const el = $('#assistConn'); if (!el) return;
    const connected = !!(S.workbuddy && S.workbuddy.connected);
    el.classList.toggle('on', connected); el.classList.toggle('bad', !connected && !S.loading && !S.loadError);
    $('span', el).textContent = S.loading ? '读取 MCP 状态…' : connected ? 'WorkBuddy 已连接' : S.loadError ? 'MCP 状态暂不可用' : 'WorkBuddy 未连接';
  }
  function renderEngineHint() {
    const e = engineObj(), hint = $('#assistEngineHint'), btn = $('#assistSend');
    if (!hint || !btn) return;
    if (!e) { hint.textContent = S.loadError ? '暂时读不到引擎；请点下方重试。' : '正在读取可用的 MCP 智能体…'; btn.disabled = true; return; }
    if (isRelay(e)) hint.textContent = e.description || '复制任务到剪贴板，在 WorkBuddy 新对话中粘贴发送，再把回答带回来。';
    else hint.textContent = e.description || '归墟后台会调用这个 MCP 智能体，结果自动保存为待核验知识。';
    btn.disabled = S.busy || !S.loaded;
    btn.innerHTML = S.busy ? '正在发送…' : (isRelay(e) ? '发送 <span aria-hidden="true">↗</span>' : '发送 <span aria-hidden="true">→</span>');
  }
  function fillEngineSelect() {
    const sel = $('#assistEngine'); if (!sel) return;
    const old = sel.value;
    sel.innerHTML = '';
    if (!S.engines.length) { const o = document.createElement('option'); o.value = ''; o.textContent = S.loadError ? '引擎读取失败' : '没有可用引擎'; sel.appendChild(o); sel.disabled = true; renderEngineHint(); return; }
    S.engines.forEach(e => { const o = document.createElement('option'); o.value = e.id; o.textContent = e.name + ' · ' + (e.badge || (e.connected ? '可用' : '桌面接力')); sel.appendChild(o); });
    sel.value = S.engines.some(e => e.id === old) ? old : S.engines[0].id;
    sel.disabled = S.busy || S.loading;
    renderEngineHint();
  }
  async function loadEngines() {
    if (S.loading) return;
    S.loading = true; S.loadError = ''; renderConn(); const sel = $('#assistEngine'); if (sel) sel.disabled = true;
    try {
      const r = await api('/mcp/ui/assist/engines', { timeout: 12000 });
      const d = (r && r.data) || {};
      S.engines = Array.isArray(d.engines) ? d.engines : []; S.workbuddy = d.workbuddy || {}; S.saveLib = d.save_library || null;
      S.loaded = true; S.loading = false; fillEngineSelect(); renderConn(); renderFlow();
    } catch (e) {
      S.loading = false; S.loaded = false; S.loadError = e.message || '读取 MCP 状态失败'; fillEngineSelect(); renderConn(); renderFlow();
    }
  }
  function engineName(id) { const e = S.engines.find(x => x.id === id); return e ? e.name : 'MCP 智能体'; }

  function renderFlow() {
    const box = $('#assistFlow'); if (!box) return;
    if (!S.loaded) {
      box.innerHTML = `<div class="assist-empty"><span class="assist-empty-mark"><svg class="ic"><use href="#i-link"></use></svg></span><div><b>正在连接归墟的 MCP 能力…</b><p>${S.loadError ? h(S.loadError) : '稍等片刻，马上就能选择外部助手。'}</p>${S.loadError ? '<div class="assist-retry-row"><button class="assist-btn ghost" data-aact="reload" type="button">重新读取引擎</button></div>' : ''}</div></div>`;
      return;
    }
    if (S.task) { renderTask(box); return; }
    if (S.relay) {
      const r = S.relay, copyText = r.copied ? '已复制到剪贴板，去 WorkBuddy 新建对话并粘贴发送。' : '自动复制未成功，请在下方展开任务文本手动复制。';
      box.innerHTML = `<div class="assist-flow-head"><div><div class="assist-flow-title">下一步：把回答带回归墟</div><div class="assist-flow-sub">${h(copyText)} 回到这里后，把 WorkBuddy 的完整回答粘贴到下方，再点「生成知识文件」。</div></div><span class="assist-status-badge wait">等待回答</span></div>
        <div class="assist-relay-actions"><button class="assist-btn ghost" type="button" data-aact="copy"><svg class="ic"><use href="#i-copy"></use></svg>再次复制任务</button>${(window.guixuDesktop && typeof window.guixuDesktop.openWorkBuddy === 'function') ? '<button class="assist-btn ghost" type="button" data-aact="open">打开 WorkBuddy ↗</button>' : ''}<span class="assist-copy-tip">没看到 WorkBuddy？请从桌面或托盘打开它。</span></div>
        <details class="assist-task-preview"><summary>查看要交给 WorkBuddy 的任务</summary><pre>${h(r.prompt)}</pre></details>
        <label class="assist-reply-label" for="assistReply">WorkBuddy 的回答</label><textarea class="assist-reply" id="assistReply" maxlength="200000" placeholder="把 WorkBuddy 的完整回答粘贴到这里…">${h(r.reply || '')}</textarea>
        <div class="assist-save-row"><div class="assist-dest"><b>保存到：${S.saveLib ? h(S.saveLib.name) : '未找到可用的通用知识库'}</b><span>保存为「外部协助」· WorkBuddy 产出 · 待核验 · 不覆盖旧知识</span></div><button class="assist-btn primary" id="assistSave" type="button" data-aact="save" ${(!S.saveLib || S.busy) ? 'disabled' : ''}>${S.busy ? '正在保存…' : '生成知识文件'}</button></div>
        ${r.error ? `<div class="assist-error" role="alert">${h(r.error)}</div>` : ''}`;
      return;
    }
    if (S.taskIdleMessage) {
      box.innerHTML = `<div class="assist-empty"><span class="assist-empty-mark"><svg class="ic"><use href="#i-check"></use></svg></span><div><b>${h(S.taskIdleMessage.title || '这次协助已结束')}</b><p>${h(S.taskIdleMessage.text || '')}</p>${S.taskIdleMessage.itemId ? `<div class="assist-item-chip"><svg class="ic"><use href="#i-book"></use></svg><span>${h(S.taskIdleMessage.itemTitle || '知识文件')}</span><button type="button" class="assist-item-link" data-aact="open-item" data-id="${h(S.taskIdleMessage.itemId)}">打开知识文件 →</button><button type="button" class="assist-item-link" data-aact="new">再做一件 →</button></div>` : ''}</div></div>`;
      return;
    }
    box.innerHTML = `<div class="assist-empty"><span class="assist-empty-mark"><svg class="ic"><use href="#i-sparkle"></use></svg></span><div><b>结果会出现在这里</b><p>选好引擎，写下任务后点「发送」。WorkBuddy 的回答需要你粘贴回来；自动 MCP 智能体则会在后台处理并保存。</p></div></div>`;
  }

  function renderTask(box) {
    const t = S.task || {}, st = t.status || 'queued', terminal = !!t.terminal || ['ingested','rejected','failed','outcome_unknown','cancelled','ingest_failed'].includes(st);
    const name = h(S.taskEngine || engineName(t.engine_id) || 'MCP 智能体');
    if (st === 'ingested') {
      const item = t.item || {}, title = t.reply_title || item.title || '外部协助结果';
      box.innerHTML = `<div class="assist-success"><span class="assist-success-mark"><svg class="ic"><use href="#i-check"></use></svg></span><div class="assist-saved-card"><div class="assist-saved-title">${h(title)}</div><div class="assist-saved-meta">来自 ${name} · 已自动保存为待核验知识 · 版本 v${h(item.version || 1)}${item.library_name ? ' · ' + h(item.library_name) : ''}</div></div><span class="assist-status-badge">已完成</span></div>
        ${t.reply ? `<pre class="assist-reply-box" aria-label="外部助手回答">${h(t.reply)}</pre>` : '<p class="assist-muted" style="margin-top:10px">外部助手已返回结果并入库；任务没有可预览的纯文本。</p>'}
        <div class="assist-item-chip"><svg class="ic"><use href="#i-book"></use></svg><span>已保存为待核验知识，请核对事实与引用后再使用。</span>${item.id ? `<button type="button" class="assist-item-link" data-aact="open-item" data-id="${h(item.id)}">打开知识文件 →</button>` : ''}</div>
        <div class="assist-success-actions"><button class="assist-btn soft" type="button" data-aact="new">开始新的协助</button></div>`;
      return;
    }
    if (terminal) {
      const err = t.error, msg = typeof err === 'string' ? err : (err && (err.message || err.code)) || t.message || STATUS[st] || '这次协助没有完成。';
      box.innerHTML = `<div class="assist-flow-head"><div><div class="assist-flow-title">${h(name)} · ${h(STATUS[st] || '任务未完成')}</div><div class="assist-flow-sub">没有生成知识文件。你可以核对下面原因后重新发送。</div></div><span class="assist-status-badge bad">${h(st === 'cancelled' ? '已停止' : '未完成')}</span></div>${err ? `<div class="assist-error" role="alert">${h(msg)}</div>` : ''}${t.reply ? `<pre class="assist-reply-box">${h(t.reply)}</pre>` : ''}<div class="assist-success-actions"><button class="assist-btn soft" type="button" data-aact="new">重新发送</button></div>`;
      return;
    }
    box.innerHTML = `<div class="assist-flow-head"><div><div class="assist-run-status"><span class="assist-spinner" aria-hidden="true"></span><span>${h(STATUS[st] || '外部助手正在处理…')}</span></div><div class="assist-flow-sub" style="margin-top:6px">已交给「${name}」。处理完成后，回答会自动保存为待核验知识，不需要你再复制粘贴。</div></div><span class="assist-status-badge wait">自动调用</span></div>
      <div class="assist-progress" aria-hidden="true"></div>
      <div class="assist-run-meta"><span>任务编号：${h(t.task_id || t.id || '—')}</span>${t.attempt ? `<span>已尝试 ${h(t.attempt)} 次</span>` : ''}${S.pollFails ? `<span>状态刷新暂时失败，正在重试（${S.pollFails}/3）…</span>` : ''}${t.error ? `<span>${h(typeof t.error === 'string' ? t.error : t.error.message || '')}</span>` : ''}</div>
      <div class="assist-run-actions"><span class="assist-muted">可以离开本页；任务仍在后台继续，回来后会自动接着显示。</span><div style="display:flex;gap:7px">${S.pollFails >= 3 ? '<button class="assist-btn ghost" type="button" data-aact="retry-poll">重新查询</button>' : ''}<button class="assist-btn ghost danger" type="button" data-aact="cancel" ${S.busy ? 'disabled' : ''}>${S.busy ? '正在停止…' : '停止任务'}</button></div></div>`;
  }

  async function fallbackCopy(text) {
    const ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0'; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch (_) { ok = false; } ta.remove(); return !!ok;
  }
  async function copyTask(text) {
    try { if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return true; } } catch (_) { /* 尝试兼容老浏览器 */ }
    return fallbackCopy(text);
  }
  function openWorkBuddy() { const d = window.guixuDesktop; if (d && typeof d.openWorkBuddy === 'function') { try { d.openWorkBuddy(); return true; } catch (_) { return false; } } return false; }
  async function copyAndOpen() {
    const r = S.relay; if (!r) return false;
    r.copied = await copyTask(r.prompt);
    if (!r.copied) toast('自动复制失败，请展开任务文本手动复制');
    if (window.guixuDesktop && typeof window.guixuDesktop.openWorkBuddy === 'function') openWorkBuddy();
    renderFlow(); return r.copied;
  }

  async function send() {
    if (S.busy || !S.loaded) return;
    const ta = $('#assistPrompt'), e = engineObj();
    if (!ta || !e) return;
    const prompt = ta.value.trim();
    if (!prompt) { toast('先写下你要请外部助手做什么'); ta.focus(); return; }
    if (prompt.length > 8000) { toast('任务不能超过 8000 个字符'); return; }
    if (isRelay(e)) {
      if (S.relay && (S.relay.reply || '').trim() && !S.relay.saved && !window.confirm('已有一份 WorkBuddy 回答还没保存，重新发送会替换它。继续吗？')) return;
      S.task = null; S.taskIdleMessage = null; S.taskEngine = e.id; S.pollFails = 0;
      S.relay = { prompt, reply: '', copied: false, key: makeKey(), error: '', saved: false };
      S.busy = true; renderFlow();
      try { await copyAndOpen(); } finally { S.busy = false; renderFlow(); }
      return;
    }
    S.busy = true; S.relay = null; S.taskIdleMessage = null; S.taskEngine = e.id; S.pollFails = 0; S.task = null; renderEngineHint(); renderFlow();
    try {
      const r = await api('/mcp/ui/assist/dispatch', { method: 'POST', timeout: 20000, body: JSON.stringify({ engine_id: e.id, prompt, idempotency_key: makeKey() }) });
      S.task = (r && r.data) || null;
      if (!S.task || !S.task.task_id) throw new Error('服务器没有返回任务编号');
    } catch (err) {
      S.taskIdleMessage = { title: '没有发送成功', text: (err && err.message) || '请稍后重试。' }; S.task = null;
    } finally { S.busy = false; renderEngineHint(); renderFlow(); }
    if (S.task) pollTask();
  }

  function schedulePoll(delay) {
    clearTimeout(S.timer); S.timer = null;
    S.timer = setTimeout(() => { S.timer = null; pollTask(); }, delay == null ? 900 : delay);
  }
  async function pollTask() {
    if (!S.task || S.polling) return; const id = S.task.task_id; if (!id) return;
    S.polling = true;
    try {
      const r = await api('/mcp/ui/assist/tasks/' + encodeURIComponent(id), { timeout: 12000 });
      if (!S.task || S.task.task_id !== id) return; // 已开启新任务，丢弃旧回包
      S.task = (r && r.data) || S.task; S.pollFails = 0; renderFlow();
      if (!S.task.terminal) schedulePoll(900);
    } catch (err) {
      if (!S.task || S.task.task_id !== id) return;
      if (err && err.code === 'task_not_found') { S.taskIdleMessage = { title: '找不到这次协助任务', text: err.message || '任务可能尚未正确创建，请重新发送。' }; S.task = null; renderFlow(); return; }
      S.pollFails += 1; renderFlow();
      if (S.pollFails < 3) schedulePoll(1500); else toast('状态暂时读取不到；稍后会自动重试，或点「重新查询」');
    } finally { S.polling = false; }
  }

  async function saveRelay(btn) {
    const r = S.relay; if (!r || S.busy) return;
    const reply = (r.reply || '').trim();
    if (!reply) { toast('请先把 WorkBuddy 的回答粘贴到输入框'); const ta = $('#assistReply'); if (ta) ta.focus(); return; }
    S.busy = true; r.error = ''; renderFlow();
    try {
      const res = await api('/mcp/ui/assist/save', { method: 'POST', timeout: 25000, body: JSON.stringify({ prompt: r.prompt, reply, library_id: S.saveLib ? S.saveLib.id : null, idempotency_key: r.key }) });
      const item = (res && res.data) || {}; r.saved = true; r.item = item;
      S.busy = false;
      S.taskIdleMessage = { title: res && res.data && res.data.duplicate ? '这份知识已经生成过，没有重复创建' : '知识文件已生成，等待你核验', text: '保存在「外部协助」分类，来源标记为 WorkBuddy，默认密级为内部。核对事实和引用后再作为正式知识使用。', itemId: item.id, itemTitle: item.title || '外部协助结果' };
      S.relay = null; renderFlow();
      toast('已生成知识文件，等待核验');
    } catch (err) { r.error = (err && err.message) || '生成知识文件失败，请保留回答后重试'; S.busy = false; renderFlow(); }
  }

  async function cancelTask(btn) {
    if (!S.task || S.busy) return; const id = S.task.task_id;
    S.busy = true; renderFlow();
    try { await api('/mcp/ui/assist/tasks/' + encodeURIComponent(id) + '/cancel', { method: 'POST', timeout: 15000, body: '{}' }); toast('已请求停止任务'); }
    catch (err) { toast((err && err.message) || '停止任务失败'); }
    finally { S.busy = false; if (S.task && S.task.task_id === id) { if (!S.task.terminal) pollTask(); else renderFlow(); } }
  }

  async function onFlowClick(e) {
    const b = e.target.closest('[data-aact]'); if (!b) return;
    const a = b.dataset.aact;
    if (a === 'reload') loadEngines();
    else if (a === 'copy') { if (S.relay) { S.relay.copied = await copyTask(S.relay.prompt); renderFlow(); if (!S.relay.copied) toast('自动复制失败，请展开任务文本手动复制'); } }
    else if (a === 'open') { if (!openWorkBuddy()) toast('请从桌面或托盘打开 WorkBuddy'); }
    else if (a === 'save') saveRelay(b);
    else if (a === 'cancel') cancelTask(b);
    else if (a === 'new') { S.task = null; S.taskIdleMessage = null; S.pollFails = 0; renderFlow(); const ta = $('#assistPrompt'); if (ta) ta.focus(); }
    else if (a === 'retry-poll') { S.pollFails = 0; if (S.task) pollTask(); }
    else if (a === 'open-item') { if (window.openItem) openItem(b.dataset.id); }
  }

  function open() {
    const box = $('#assistWrap'); if (!box) return;
    if (!S.inited) { skeleton(box); S.inited = true; }
    loadEngines();
    if (!S.task && !S.relay && !S.taskIdleMessage) renderFlow();
    if (S.task && !S.task.terminal && !S.polling && !S.timer) schedulePoll(300);
  }
  window.GxAssist = { open, refresh: loadEngines, _state: S };
})();
