/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 归墟 v0.24 问归墟（B01）+ v0.30 统一入口 + v0.52 总归墟整页导航页
   原为右侧 440px 悬浮抽屉（长回答被裁切「出画」），现改为主程序内独立导航页面「总归墟」：switchView('ask') → #askWrap。
   两种模式：条目检索（整库条目 → 摘录 → 模型作答，POST /ask）/ 原子精答（活知识活跃原子 → 证据原句，POST /mind/ask）
   回答底部统一出口：存为新条目（/capture/note）/ 追加到某条（/ask/append）/ 转成任务（/tasks，草案）/ 存为思想卡（/mind/asks/:id/save 或 /mind/thoughts/save-answer）
   依赖 app.js 全局：api / state / esc / toast / modal / closeModal / openItem / switchView / itemById / refreshItems / copyText / fmtTime */
'use strict';
(function () {
  const A = { msgs: [], busy: false, status: null, inited: false, mode: 'docs', mind: null, thoughtBusy: false };
  function $(s, r) { return (r || document).querySelector(s); }
  function clip(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function page() { return document.getElementById('askDrawer'); }
  function isOpen() { return !!(page() && state.view === 'ask'); }

  /* ---------- 文本 → 安全 HTML（轻量 Markdown + [n] 引用可点） ---------- */
  function inlineMd(s, cits) {
    let t = esc(s);
    t = t.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
    t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
    t = t.replace(/\[(\d{1,2})\]/g, (m, n) => {
      const i = parseInt(n, 10);
      const c = (cits || []).find(x => x.no === i);
      return c ? `<button class="ask-cite" type="button" data-ask-open="${esc(c.item_id)}" title="打开来源条目：${esc(c.title)}">[${i}]</button>` : m;
    });
    return t;
  }
  function mdLite(text, cits) {
    const lines = String(text || '').split(/\r?\n/);
    const out = [];
    let buf = null, tag = '';
    let code = null;
    const flush = () => { if (buf) { out.push(`<${tag}>${buf.join('')}</${tag}>`); buf = null; tag = ''; } };
    const isTblSep = (s) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(s);
    const cells = (s) => s.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(x => x.trim());
    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i];
      const ln = raw.replace(/\s+$/, '');
      /* 围栏代码块 ```...```：整段保留原样（横向滚动），不再被拆成段落 / 吞掉缩进 */
      if (code !== null) {
        if (/^\s*```/.test(ln)) { out.push(`<pre class="ask-pre"><code>${esc(code.join('\n'))}</code></pre>`); code = null; }
        else code.push(raw);
        continue;
      }
      if (/^\s*```/.test(ln)) { flush(); code = []; continue; }
      if (!ln.trim()) { flush(); continue; }
      /* GFM 表格：表头行 + 分隔行 → 可横向滚动的表格（长单元格自动换行，不撑出页面） */
      if (ln.includes('|') && i + 1 < lines.length && isTblSep(lines[i + 1])) {
        flush();
        const head = cells(ln);
        const rows = [];
        let j = i + 2;
        for (; j < lines.length; j++) {
          const r = lines[j];
          if (!r.trim() || !r.includes('|')) break;
          rows.push(cells(r.replace(/\s+$/, '')));
        }
        out.push(`<div class="ask-tbl"><table><thead><tr>${head.map(c => `<th>${inlineMd(c, cits)}</th>`).join('')}</tr></thead>`
          + (rows.length ? `<tbody>${rows.map(r => `<tr>${head.map((_, k) => `<td>${inlineMd(r[k] || '', cits)}</td>`).join('')}</tr>`).join('')}</tbody>` : '')
          + `</table></div>`);
        i = j - 1;
        continue;
      }
      let m;
      if ((m = ln.match(/^\s*[-*•]\s+(.*)$/))) { if (tag !== 'ul') { flush(); tag = 'ul'; buf = []; } buf.push(`<li>${inlineMd(m[1], cits)}</li>`); continue; }
      if ((m = ln.match(/^\s*\d+[.、)]\s+(.*)$/))) { if (tag !== 'ol') { flush(); tag = 'ol'; buf = []; } buf.push(`<li>${inlineMd(m[1], cits)}</li>`); continue; }
      flush();
      if ((m = ln.match(/^#{1,4}\s+(.*)$/))) { out.push(`<h4 class="ask-h">${inlineMd(m[1], cits)}</h4>`); continue; }
      if (/^\s*---+\s*$/.test(ln)) { out.push('<hr class="ask-hr">'); continue; }
      if ((m = ln.match(/^\s*>\s?(.*)$/))) { out.push(`<blockquote>${inlineMd(m[1], cits)}</blockquote>`); continue; }
      out.push(`<p>${inlineMd(ln, cits)}</p>`);
    }
    if (code !== null) out.push(`<pre class="ask-pre"><code>${esc(code.join('\n'))}</code></pre>`);
    flush();
    return out.join('');
  }

  function answerWithSources(d) {
    let t = String((d && d.answer) || '').trim();
    const cits = (d && d.citations) || [];
    if (cits.length) t += '\n\n---\n\n**引用条目**\n' + cits.map(c => `- [${c.no}] 《${c.title}》（${c.item_id}）`).join('\n');
    const eng = (d && d.engine && d.engine.label) || '';
    t += `\n\n> 来源：问归墟 · ${eng || '本地检索'} · ${fmtTime(d && d.at)}` + (d && d.question ? `\n> 问题：${d.question}` : '');
    return t;
  }

  function assistantHtml(m, idx) {
    if (m.error) {
      return `<div class="ask-m ask-a"><div class="ask-bubble ask-err"><div class="ask-err-h"><svg class="ic"><use href="#i-warn"></use></svg><b>没能回答</b></div><div class="ask-err-tx">${esc(m.error)}</div>
        ${m.code === 'ask_no_engine' ? '<div class="ask-err-tip">无密钥 / 未启用云端时，可到设置勾选启用本机 Ollama 视觉模型，再把引擎切到「本机 Ollama 模型」。</div>' : ''}${m.code === 'CONSENT_REQUIRED' ? '<div class="ask-err-tip">原子精答的 AI 模式需要先在「活知识」里开启 AI 总授权、同意云端推理并留足每日预算；也可以把「回答」切到「本地检索（不调用 AI）」，或者去「活知识 › 今日」按三步引导开启。</div>' : ''}</div></div>`;
    }
    const d = m.data || {};
    const cits = d.citations || [];
    const eng = d.engine || {};
    const kind = eng.kind || 'retrieval';
    const isAtoms = d.ask_source === 'atoms';
    const withheld = (d.withheld || []);
    const canThought = !!String(d.answer || '').trim();
    return `<div class="ask-m ask-a"><div class="ask-bubble">
      <div class="ask-meta"><span class="ask-eng ${esc(kind)}">${esc(eng.label || '仅本地检索')}</span><span class="ask-notice">${esc(d.notice || '')}</span></div>
      <div class="ask-ans">${mdLite(d.answer || '', cits)}</div>
      ${withheld.length ? `<details class="ask-wh"><summary>${withheld.length} 条命中未外发（密级 / 受保护）</summary>${withheld.map(w => `<div>· 《${esc(w.title)}》：${esc(w.reason)}</div>`).join('')}</details>` : ''}
      ${cits.length ? `<div class="ask-cits"><span class="ask-cits-h">${isAtoms ? '证据原句 · 可回原文' : '引用条目'}</span>${cits.map(c => `<button class="ask-cit" type="button" data-ask-open="${esc(c.item_id || '')}" title="${isAtoms ? '打开证据原句所在的条目' : '打开条目'}">[${esc(c.no)}] ${esc(clip(c.title || c.item_title || '未知来源', 22))}</button>`).join('')}</div>` : ''}
      <div class="ask-acts">
        <button class="ask-act ask-act-pri" type="button" data-ask-save="${idx}" title="把这次回答存成一条新的 AI 问答条目（可改标题 / 分类 / 标签）"><svg class="ic"><use href="#i-plus"></use></svg>存为新条目</button>
        <button class="ask-act" type="button" data-ask-append="${idx}" title="把回答追加到已有条目的正文末尾（生成新版本）"><svg class="ic"><use href="#i-move"></use></svg>追加到某条</button>
        <button class="ask-act" type="button" data-ask-task="${idx}" title="把这次问题转成任务草案（任务看板 › 待办列顶部）"><svg class="ic"><use href="#i-board"></use></svg>转成任务</button>
        ${canThought ? (d.saved_thought_id
          ? `<button class="ask-act" type="button" disabled title="这次回答已经存为活知识思想卡"><svg class="ic"><use href="#i-sparkle"></use></svg>已存为思想卡</button>`
          : `<button class="ask-act" type="button" data-ask-thought="${idx}" title="把这次回答存为活知识思想卡（可在 活知识 › 思想卡 查看）"><svg class="ic"><use href="#i-sparkle"></use></svg>存为思想卡</button>`) : ''}
        <button class="ask-act ask-act-ghost" type="button" data-ask-copy="${idx}" title="复制回答（含引用来源）"><svg class="ic"><use href="#i-copy"></use></svg>复制</button>
      </div>
    </div></div>`;
  }

  function render() {
    const box = $('#askMsgs'); if (!box) return;
    const atoms = A.mode === 'atoms';
    if (!A.msgs.length) {
      box.innerHTML = `<div class="ask-empty"><div class="ask-empty-ico"><svg class="ic"><use href="#i-sparkle"></use></svg></div>
        <b>${atoms ? '问一问你的活知识原子' : '问点什么？'}</b><p>${atoms ? '只查「活知识」账本里的<b>活跃原子</b>：本地检索直接列出证据原句；AI 精答只读公开原子，并标出 [1] 这类可点引用。' : '我会先在<b>本机</b>检索知识库里的相关条目，再把摘录交给回答引擎；回答里的 <span class="ask-cite-demo">[1]</span> 可以点回原条目。'}</p>
        <div class="ask-sugs"><button type="button" class="ask-sug" data-ask-q="我的知识库里关于精修验收标准有哪些要点？">精修验收标准有哪些要点？</button><button type="button" class="ask-sug" data-ask-q="总结一下最近导入的内容，列出 3 条可执行建议">总结最近导入的内容</button></div></div>`;
    } else {
      box.innerHTML = A.msgs.map((m, i) => m.role === 'user' ? `<div class="ask-m ask-u"><div class="ask-bubble">${esc(m.content)}</div></div>` : assistantHtml(m, i)).join('')
        + (A.busy ? `<div class="ask-m ask-a" id="askLoading"><div class="ask-bubble ask-loading"><span class="xa-spin"></span>${atoms ? '正在活知识原子里查找证据…' : '正在本地检索并作答…'}</div></div>` : '');
    }
    box.scrollTop = box.scrollHeight;
  }

  /* ---------- v0.30 统一入口：条目检索 / 原子精答 两种模式 ---------- */
  function syncModeUI() {
    const atoms = A.mode === 'atoms';
    document.querySelectorAll('[data-ask-mode]').forEach(b => { const on = b.dataset.askMode === A.mode; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    const sw = $('#askScopeWrap'), ew = $('#askEngineWrap'), aw = $('#askAtomModeWrap');
    if (sw) sw.hidden = atoms;
    if (ew) ew.hidden = atoms;
    if (aw) aw.hidden = !atoms;
    const sub = $('#askSub'); if (sub) sub.textContent = atoms ? '原子精答：只查活知识里的活跃原子，证据可回原文' : '先检索本库，再作答 · 回答带可点引用';
    const inp = $('#askInput'); if (inp) inp.placeholder = atoms ? '问关于活知识原子的问题…（Enter 发送，Shift+Enter 换行）' : '问点关于知识库的问题…（Enter 发送，Shift+Enter 换行）';
  }
  function atomHint() {
    const hint = $('#askHint'); if (!hint) return;
    const st = A.mind;
    if (!st) { hint.className = 'ask-hint'; hint.textContent = '原子精答：从活知识账本里检索证据原句。'; return; }
    const ai = st.ai || {}; const c = st.counts || {};
    if (ai.can_call) {
      hint.className = 'ask-hint ok';
      hint.innerHTML = `原子精答：活跃原子 <b>${Number(c.atoms_active) || 0}</b> 条；AI 可用 <b>${esc(ai.provider || '')}${ai.model ? ' / ' + esc(ai.model) : ''}</b>${ai.is_mock ? '（mock 演练，不访问网络）' : ''}。只发送公开原子，受保护 / 敏感资料不会出网。`;
    } else {
      const why = (ai.not_ready_reasons || []).join('；') || '尚未在活知识里完成 AI 授权';
      hint.className = 'ask-hint fail';
      hint.innerHTML = `原子精答：AI 暂不可用（${esc(why)}），可把「回答」切到「本地检索（不调用 AI）」，或到 <button type="button" class="link-mini" id="askGoCfg2">活知识设置</button> 完成授权。`;
      const g = $('#askGoCfg2'); if (g) g.onclick = () => { if (window.GxMind && typeof window.GxMind.openTab === 'function') { if (typeof switchView === 'function') switchView('mind'); window.GxMind.openTab('today'); } else openSettingsModal(); };
    }
  }
  async function loadAtomStatus() {
    const hint = $('#askHint');
    if (hint) { hint.className = 'ask-hint'; hint.textContent = '正在读取活知识状态…'; }
    try { A.mind = await api('/mind/status', { timeout: 15000 }); }
    catch (e) { A.mind = null; if (hint) { hint.className = 'ask-hint fail'; hint.textContent = '读取活知识状态失败：' + (e.message || '请稍后重试'); } return; }
    if (A.mode === 'atoms') atomHint();
  }
  function refreshStatus() { if (A.mode === 'atoms') loadAtomStatus(); else loadStatus(); }
  function setMode(mode) {
    if (mode !== 'docs' && mode !== 'atoms') return;
    A.mode = mode; syncModeUI(); refreshStatus();
  }
  function normalizeAtomData(d) {
    d = d || {};
    const ai = d.mode === 'ai';
    const out = Object.assign({}, d);
    out.ask_source = 'atoms';
    out.citations = (d.citations || []).map((c, i) => Object.assign({}, c, { no: i + 1, title: c.title || c.item_title || '未知来源' }));
    const provider = d.provider || ''; const model = d.model || '';
    const label = ai ? ('原子精答 · ' + (provider === 'mock' ? 'mock 演练' : (provider ? (provider + (model ? ' / ' + model : '')) : 'AI 未完成'))) : '本地原子检索';
    out.engine = Object.assign({}, out.engine || {}, { kind: ai ? 'cloud' : 'retrieval', label: label });
    out.notice = d.warning || (ai ? 'AI 只读取公开原子；引用可回原文核对' : '本地词面检索，未调用 AI');
    out.at = d.created_at || d.updated_at || new Date().toISOString();
    return out;
  }

  function fillScope() {
    const sel = $('#askScope'); if (!sel) return;
    const cur = sel.value || 'library';
    let html = '<option value="library">当前库全部条目</option>';
    if (state.item && state.item.id) html += `<option value="items:${esc(state.item.id)}">仅当前条目：${esc(clip(state.item.title, 20))}</option>`;
    sel.innerHTML = html;
    if (cur.startsWith('items:') && state.item && cur === 'items:' + state.item.id) sel.value = cur;
  }

  async function loadStatus() {
    const hint = $('#askHint');
    try {
      const st = await api('/ask/status?library_id=' + encodeURIComponent(state.curLib || ''));
      A.status = st;
      const eng = $('#askEngine');
      if (eng) {
        const cur = eng.value || 'auto';
        const autoTxt = st.cloud_ready ? '自动（云端优先：' + st.cloud_label + '；失败回退本地）' : (st.local_ready ? '自动（本机 Ollama）' : '自动（暂无可用引擎）');
        eng.innerHTML = `<option value="auto">${esc(autoTxt)}</option>`
          + `<option value="cloud">云端文字模型${st.cloud_ready ? '（' + esc(st.cloud_label) + '）' : '（未就绪：' + esc(st.cloud_reason) + '）'}</option>`
          + `<option value="local">本机 Ollama 模型${st.local_ready ? '（' + esc(st.local_label) + '）' : '（未就绪：' + esc(st.local_reason) + '）'}</option>`;
        eng.value = cur;
      }
      if (hint) {
        if (st.cloud_ready || st.local_ready) {
          hint.className = 'ask-hint ok';
          hint.innerHTML = `可用引擎：${st.cloud_ready ? '云端 <b>' + esc(st.cloud_label) + '</b>' : ''}${st.cloud_ready && st.local_ready ? ' · ' : ''}${st.local_ready ? '本地 <b>' + esc(st.local_label) + '</b>' : ''}${st.library_mode !== 'standard' ? ' · 当前为敏感库：仅本地模型可用，云端不出网' : ''}`;
        } else {
          hint.className = 'ask-hint fail';
          hint.innerHTML = `没有可用回答引擎：${esc(st.hint || '')} <button type="button" class="link-mini" id="askGoCfg">去设置</button>`;
          const g = $('#askGoCfg'); if (g) g.onclick = () => openSettingsModal();
        }
      }
    } catch (e) {
      if (hint) { hint.className = 'ask-hint fail'; hint.textContent = '读取回答引擎状态失败：' + e.message; }
    }
  }

  /* 整页视图：switchView('ask') 时由 app.js 调用，同步界面并读取引擎状态 */
  function enter() {
    if (!page()) return;
    if (A.mode !== 'docs' && A.mode !== 'atoms') A.mode = 'docs';
    syncModeUI();
    fillScope();
    render();
    refreshStatus();
    const inp = $('#askInput');
    if (inp) setTimeout(() => { try { if (state.view === 'ask') inp.focus(); } catch (e) { /* ignore */ } }, 60);
  }

  /* 外部入口（顶栏「问归墟」/ 工作台 / 活知识）：切到「总归墟」整页；带问题则直接提问 */
  function open(q, mode) {
    if (mode === 'atoms' || mode === 'docs') A.mode = mode;
    if (state.view !== 'ask' && typeof switchView === 'function') switchView('ask');
    else enter();
    if (q) { const inp = $('#askInput'); if (inp) inp.value = String(q); send(); }
  }

  /* 整页视图没有「关闭」：离开即切到其它导航页；保留函数以兼容旧调用 */
  function close() { /* no-op */ }

  async function send() {
    if (A.busy) return;
    const inp = $('#askInput'); if (!inp) return;
    const q = (inp.value || '').trim();
    if (!q) { toast('先输入问题'); return; }
    const atoms = A.mode === 'atoms';
    let body;
    if (atoms) {
      body = { question: q, mode: ($('#askAtomMode') || {}).value === 'ai' ? 'ai' : 'local' };
    } else {
      const hist = A.msgs.slice(-6).map(m => m.role === 'user' ? { role: 'user', content: m.content } : { role: 'assistant', content: (m.data && m.data.answer) || '' }).filter(x => x.content);
      const scopeVal = ($('#askScope') || {}).value || 'library';
      const isItems = scopeVal.startsWith('items:');
      body = { question: q, library_id: state.curLib, scope: isItems ? 'items' : 'library', engine: ($('#askEngine') || {}).value || 'auto', history: hist };
      if (isItems) body.item_ids = [scopeVal.slice(6)];
    }
    A.msgs.push({ role: 'user', content: q });
    inp.value = '';
    A.busy = true;
    const sb = $('#askSend'); if (sb) sb.disabled = true;
    render();
    try {
      let data;
      if (atoms) data = normalizeAtomData(await api('/mind/ask', { method: 'POST', body: JSON.stringify(body), timeout: 150000 }));
      else { data = await api('/ask', { method: 'POST', body: JSON.stringify(body), timeout: 150000 }); data.ask_source = 'docs'; }
      A.msgs.push({ role: 'assistant', data });
      A.busy = false;
      render(); refreshStatus();
    } catch (e) {
      A.busy = false;
      A.msgs.push({ role: 'assistant', error: e.message || '请求失败', code: e.code || '' });
      render();
    } finally {
      if (sb) sb.disabled = false;
    }
  }

  /* ---------- 四个出口：存为新条目 / 追加到某条 / 转成任务 / 存为思想卡 ---------- */
  function msgData(idx) { const m = A.msgs[idx]; return m && m.data ? m.data : null; }

  async function saveThought(idx) {
    const d = msgData(idx); if (!d || A.thoughtBusy) return;
    if (!String(d.answer || '').trim()) { toast('这次没有可沉淀的回答'); return; }
    A.thoughtBusy = true; render();
    try {
      let r;
      if (d.ask_source === 'atoms' && d.id) {
        r = await api('/mind/asks/' + encodeURIComponent(d.id) + '/save', { method: 'POST', body: JSON.stringify({}) });
      } else {
        const eng = d.engine || {};
        const sources = (d.citations || []).map(c => ({ item_id: c.item_id || '', item_title: c.title || c.item_title || '' }));
        r = await api('/mind/thoughts/save-answer', { method: 'POST', body: JSON.stringify({ question: d.question || '', answer: d.answer || '', sources: sources, provider: eng.provider || eng.kind || 'docs', model: eng.model || '', engine_label: eng.label || '' }) });
      }
      d.saved_thought_id = r.thought_id;
      A.thoughtBusy = false;
      toast(r.already_saved ? '这次回答已经存为思想卡了' : '已存为思想卡 · 可在「活知识 › 思想卡」查看');
      render();
    } catch (e) {
      A.thoughtBusy = false;
      toast('未能存为思想卡：' + (e.message || '请稍后重试'));
      render();
    }
  }

  function saveModal(idx) {
    const d = msgData(idx); if (!d) return;
    const defTitle = clip((d.question || '问归墟回答').replace(/\s+/g, ' '), 36);
    modal(`<div class="modal-head"><div><div class="modal-title">存为新条目 <span class="muted">AI 问答 · 一键入库</span></div><div class="modal-sub">复用文本入库接口（${'POST /api/v1/capture/note'}，来源 = AI 问答）；原文另存到 扩展/AI问答原文.txt，引用来源会附在正文末尾。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>标题 <input id="asTitle" type="text" maxlength="120" value="${esc(defTitle)}"></label>
        <div class="tkf-row"><label>分类 <input id="asCat" type="text" maxlength="40" value="AI 问答"></label><label>主题 <input id="asTopic" type="text" maxlength="40" value="AI 问答"></label></div>
        <div class="tkf-row"><label>标签（逗号分隔） <input id="asTags" type="text" value="AI 问答, 问归墟"></label><label>安全级别 <select id="asSec"><option value="public">公开</option><option value="internal">内部</option></select></label></div>
        <div class="as-prev">${esc(clip(d.answer || '', 260))}</div>
      </div>
      <div class="modal-foot"><span class="hint">入库位置：当前知识库「${esc(curLibObj().name || '')}」</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="asSave" type="button">存为条目</button></div></div>`);
    const btn = $('#asSave');
    btn.onclick = async () => {
      const title = ($('#asTitle').value || '').trim();
      if (!title) { toast('请填写标题'); return; }
      btn.disabled = true;
      try {
        const tags = ($('#asTags').value || '').split(/[，,]/).map(x => x.trim()).filter(Boolean);
        const r = await api('/capture/note', { method: 'POST', body: JSON.stringify({
          text: answerWithSources(d), title, source_kind: 'ai', source_label: '问归墟对话结果',
          category: ($('#asCat').value || '').trim() || 'AI 问答', topic: ($('#asTopic').value || '').trim() || 'AI 问答',
          tags, library_id: state.curLib, security_level: $('#asSec').value
        }) });
        closeModal();
        toast(`已存为新条目「${clip(r.item.title, 20)}」（可在「全部知识」里查看）`);
        try { await refreshItems(); if (state.view === 'home') loadWorkbench(true); } catch (e2) { /* ignore */ }
      } catch (e) { toast(e.message); btn.disabled = false; }
    };
  }

  function appendModal(idx) {
    const d = msgData(idx); if (!d) return;
    const seen = {};
    const opts = [];
    const push = (it, tag) => { if (!it || !it.id || seen[it.id]) return; seen[it.id] = 1; opts.push({ id: it.id, title: it.title || it.id, tag }); };
    (d.citations || []).forEach(c => push({ id: c.item_id, title: c.title }, '引用'));
    if (state.item) push(state.item, '当前');
    (state.allItems || []).forEach(it => push(it, '库内'));
    const def = ((d.citations || [])[0] || {}).item_id || (state.item ? state.item.id : (opts[0] || {}).id) || '';
    modal(`<div class="modal-head"><div><div class="modal-title">追加到某条 <span class="muted">写入正文末尾 · 生成新版本</span></div><div class="modal-sub">会在目标条目正文末尾追加「## 问归墟补充 · 时间 + 问题 + 回答 + 参考条目」；锁定条目不能追加。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>目标条目 <select id="aaItem">${opts.map(o => `<option value="${esc(o.id)}"${o.id === def ? ' selected' : ''}>【${o.tag}】${esc(clip(o.title, 44))}</option>`).join('')}</select></label>
        <div class="as-prev">${esc(clip(d.answer || '', 360))}</div>
      </div>
      <div class="modal-foot"><span class="hint">追加后该条目的总结页会按规则标记为「已过期」</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="aaSave" type="button">追加</button></div></div>`);
    const btn = $('#aaSave');
    btn.onclick = async () => {
      const target = $('#aaItem').value; if (!target) { toast('没有可追加的目标条目'); return; }
      btn.disabled = true;
      try {
        const r = await api('/ask/append', { method: 'POST', body: JSON.stringify({ item_id: target, answer: d.answer || '', question: d.question || '', sources: d.citations || [] }) });
        closeModal();
        toast(`已追加到《${clip(r.item_title || '', 18)}》（v${r.version || '?'}）`);
        try {
          await refreshItems();
          if (state.item && state.item.id === target) await reloadLatestItem(target);
        } catch (e2) { /* ignore */ }
      } catch (e) { toast(e.message); btn.disabled = false; }
    };
  }

  function taskModal(idx) {
    const d = msgData(idx); if (!d) return;
    const first = (d.citations || [])[0] || {};
    modal(`<div class="modal-head"><div><div class="modal-title">转成任务 <span class="muted">先落为草案</span></div><div class="modal-sub">保存后出现在「任务看板」待办列顶部，带「草案」标；确认入列后才进入正常工作流，来源记录这次的问题原句。</div></div><button class="icon-btn" type="button" data-close><svg class="ic"><use href="#i-close"></use></svg></button></div>
      <div class="modal-body tk-form">
        <label>标题 <input id="atTitle" type="text" maxlength="120" value="${esc(clip('跟进：' + (d.question || ''), 60))}"></label>
        <label>目标 <textarea id="atGoal" rows="4">${esc(clip(d.answer || '', 3000))}</textarea></label>
        <div class="tkf-row"><label>交付物 <input id="atDel" type="text" maxlength="300" placeholder="可留空"></label><label>截止日期 <input id="atDue" type="date"></label></div>
        <div class="tkf-src"><b>来源</b>：${esc(first.item_title || first.title || '问归墟对话')} · 问归墟对话${d.question ? `<div class="tkf-quote">「${esc(clip(d.question, 120))}」</div>` : ''}</div>
      </div>
      <div class="modal-foot"><span class="hint">状态：草案（可到看板卡片上点「确认入列」）</span><div class="acts"><button class="btn" type="button" data-close>取消</button><button class="btn primary" id="atSave" type="button">存为任务草案</button></div></div>`);
    const btn = $('#atSave');
    btn.onclick = async () => {
      const title = ($('#atTitle').value || '').trim();
      if (!title) { toast('请填写任务标题'); return; }
      btn.disabled = true;
      try {
        await api('/tasks', { method: 'POST', body: JSON.stringify({
          title, goal: ($('#atGoal').value || '').trim(), deliverable: ($('#atDel').value || '').trim(),
          due: ($('#atDue').value || '').trim(), status: 'draft', priority: 'normal',
          source: { item_id: first.item_id || '', item_title: first.item_title || first.title || '', section: '问归墟对话', quote: d.question || '' }
        }) });
        closeModal();
        toast('已转为任务草案（任务看板 › 待办列顶部）');
        if (window.GxTasks) window.GxTasks.refreshBadge();
      } catch (e) { toast(e.message); btn.disabled = false; }
    };
  }

  function init() {
    if (A.inited) return;
    A.inited = true;
    const b = $('#btnAsk'); if (b) b.onclick = () => open('');
    document.querySelectorAll('[data-ask-mode]').forEach(b => { b.onclick = () => { if (A.mode === b.dataset.askMode) return; setMode(b.dataset.askMode); const inp = $('#askInput'); if (inp) inp.focus(); }; });
    const f = $('#askForm'); if (f) f.onsubmit = (e) => { e.preventDefault(); send(); };
    const inp = $('#askInput');
    if (inp) inp.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } };
    const msgs = $('#askMsgs');
    if (msgs) msgs.onclick = (e) => {
      const sg = e.target.closest('[data-ask-q]'); if (sg) { const i = $('#askInput'); if (i) i.value = sg.dataset.askQ || ''; send(); return; }
      const op = e.target.closest('[data-ask-open]');
      if (op) {
        const id = op.dataset.askOpen;
        if (!itemById(id)) { toast('来源条目不在当前库（可能属于其它库或已被移入回收站）'); return; }
        switchView('library'); openItem(id); return;
      }
      const sv = e.target.closest('[data-ask-save]'); if (sv) { saveModal(parseInt(sv.dataset.askSave, 10)); return; }
      const ap = e.target.closest('[data-ask-append]'); if (ap) { appendModal(parseInt(ap.dataset.askAppend, 10)); return; }
      const tk = e.target.closest('[data-ask-task]'); if (tk) { taskModal(parseInt(tk.dataset.askTask, 10)); return; }
      const th = e.target.closest('[data-ask-thought]'); if (th) { saveThought(parseInt(th.dataset.askThought, 10)); return; }
      const cp = e.target.closest('[data-ask-copy]'); if (cp) { const d = msgData(parseInt(cp.dataset.askCopy, 10)); if (d) copyText(answerWithSources(d), '已复制回答（含引用来源）'); }
    };
    /* 整页视图：Esc 不再关闭（离开请切换左侧导航）；小屏时页面自动收窄，由 CSS 处理 */
  }

  window.GxAsk = { open, close, enter, init, setMode };
})();
