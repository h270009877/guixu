/* Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
 * SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0 */
/* 卷灵桌面管家 · 渲染进程（v0.28）
 * 1) 把 卷灵管家/assets/*.mp4（绿幕底）实时色度抠像画到透明 canvas；
 * 2) 按归墟联动桥 /api/v1/pet/state 的 busy / events / alerts 驱动动效与气泡；
 * 3) 鼠标命中角色像素才接管点击（其余区域点击穿透），可拖动、双击/右键打开归墟。
 */
'use strict';

(function () {
  // ------------------------------------------------------------ 动效素材表（编号 → 文件）
  const CLIPS = {
    IDL: { file: 'IDL-1.mp4', loop: true },   // 待机 · 纸页呼吸
    GRT: { file: 'GRT-1.mp4', loop: false },  // 问候 · 挥笔招手（一次性）
    THK: { file: 'THK-1.mp4', loop: true },   // 思考 · 托腮望天
    WRK1: { file: 'WRK-1.mp4', loop: true },  // 执行 · 翻书检索（读书 / 检索）
    WRK2: { file: 'WRK-2.mp4', loop: true },  // 执行 · 展卷书写（写入 / 整理）
    ALR: { file: 'ALR-1.mp4', loop: false },  // 提醒 · 击卷传讯（一次性）
    DON: { file: 'DON-1.mp4', loop: false },  // 完成 · 落印为凭（一次性）
    ERR: { file: 'ERR-1.mp4', loop: false },  // 出错 · 挠头问号（一次性）
  };
  const FALLBACK = { IDL: '', GRT: 'IDL', THK: 'IDL', WRK1: 'IDL', WRK2: 'IDL', ALR: 'GRT', DON: 'GRT', ERR: 'THK' };
  const META = {
    IDL: { label: '待机' }, GRT: { label: '问候' }, THK: { label: '思考' }, WRK1: { label: '翻书检索' },
    WRK2: { label: '展卷书写' }, ALR: { label: '提醒' }, DON: { label: '完成' }, ERR: { label: '出错' },
  };

  const WORK = 360;                 // 抠像内部工作分辨率（v0.28.1 起显示 150，超采样更清晰且省 CPU）
  const KEY_R = 0.19 * 255, KEY_G = 0.63 * 255, KEY_B = 0.20 * 255;

  const stage = document.getElementById('stage');
  const ctx = stage.getContext('2d', { willReadFrequently: true });
  const bubble = document.getElementById('bubble');
  const bTitle = document.getElementById('bTitle');
  const bSay = document.getElementById('bSay');
  const pill = document.getElementById('pill');
  const pillText = document.getElementById('pillText');
  const pillBadge = document.getElementById('pillBadge');

  let cfg = { muted: false, clickThrough: true, showPill: true };
  let assetsUrl = '';
  const videos = {};
  const failed = {};
  const alphaOut = new Uint8Array(WORK * WORK);

  let currentKey = '';
  let overrideKey = null;           // 正在播的一次性动效
  let overrideTimer = null;
  let offline = true;
  let st = null;
  let lastPending = null;
  let lastOnlineAt = 0;
  let lastOfflineHint = 0;
  let lastIdleGreet = Date.now();
  let offlineGreeted = false;
  let offlineHintTimer = null;
  let idleNextAt = Date.now() + 45000 + Math.random() * 20000;
  let bootedOnce = false;

  // ------------------------------------------------------------ 气泡队列
  const bq = [];
  let curBubble = null;
  let bubbleTimer = null;

  function say(title, text, kind, force) {
    if ((cfg.muted && !force) || !text) return;
    if (bq.length >= 4) bq.shift();
    bq.push({ title: title || '', text: String(text), kind: kind || 'done' });
    pumpBubble();
  }

  function pumpBubble() {
    if (curBubble || !bq.length) return;
    const m = bq.shift();
    curBubble = m;
    bTitle.textContent = m.title;
    bTitle.className = m.title ? ('show ' + m.kind) : '';
    bSay.textContent = m.text;
    bubble.classList.add('show');
    const dur = Math.max(2800, Math.min(6800, 1900 + m.text.length * 95));
    if (bubbleTimer) clearTimeout(bubbleTimer);
    bubbleTimer = setTimeout(() => {
      bubble.classList.remove('show');
      curBubble = null;
      bubbleTimer = setTimeout(pumpBubble, 200);
    }, dur);
  }

  function hideBubbles() {
    bq.length = 0;
    if (bubbleTimer) { clearTimeout(bubbleTimer); bubbleTimer = null; }
    curBubble = null;
    bubble.classList.remove('show');
  }

  // ------------------------------------------------------------ 视频池
  function buildVideos() {
    for (const key of Object.keys(CLIPS)) {
      const def = CLIPS[key];
      const v = document.createElement('video');
      v.muted = true;
      v.defaultMuted = true;
      v.playsInline = true;
      v.preload = 'auto';
      v.loop = !!def.loop;
      v.style.display = 'none';
      v.addEventListener('ended', () => {
        if (overrideKey === key) endOverride();
      });
      v.addEventListener('error', () => {
        failed[key] = true;
        if (overrideKey === key) endOverride();
        else refreshBase(true);
      });
      v.src = assetsUrl + def.file;
      document.body.appendChild(v);
      videos[key] = v;
    }
  }

  function resolveKey(key) {
    let k = key;
    let guard = 0;
    while (k && failed[k] && guard++ < 6) k = FALLBACK[k] || '';
    return k || '';
  }

  function playClip(key, isOverride) {
    const k = resolveKey(key);
    if (!k || !videos[k]) return;
    const v = videos[k];
    if (isOverride) {
      overrideKey = k;
      if (overrideTimer) clearTimeout(overrideTimer);
      const dur = (Number.isFinite(v.duration) && v.duration > 0.2 ? v.duration : 5.3) * 1000;
      overrideTimer = setTimeout(() => {
        if (overrideKey === k) endOverride();
      }, dur + 480);
    }
    if (currentKey === k) {
      if (isOverride) { try { v.currentTime = 0; } catch (_) {} }
      if (v.paused) v.play().catch(() => {});
      return;
    }
    const prev = videos[currentKey];
    if (prev && prev !== v) { try { prev.pause(); } catch (_) {} }
    currentKey = k;
    try { v.currentTime = 0; } catch (_) {}
    v.play().catch(() => {});
  }

  function playOnce(key) {
    const k = resolveKey(key);
    if (k) playClip(k, true);
  }

  function endOverride() {
    if (overrideTimer) { clearTimeout(overrideTimer); overrideTimer = null; }
    overrideKey = null;
    playClip(baseKey(), false);
  }

  function baseKey() {
    if (offline || !st) return 'IDL';
    const b = st.busy;
    if (b && b.kind === 'think') return 'THK';
    if (b && b.kind === 'read') return 'WRK1';
    if (b && b.kind === 'work') return 'WRK2';
    return 'IDL';
  }

  function refreshBase(force) {
    const k = baseKey();
    if (overrideKey) return;                          // 一次性动效播完会自己回到 baseKey
    if (!force && k === currentKey) return;
    playClip(k, false);
  }

  // ------------------------------------------------------------ 抠像与渲染
  function keyPixels(d) {
    const n = d.length;
    let ai = 0;
    for (let i = 0; i < n; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2];
      const mx = r > b ? r : b;
      const gx = (g - mx) / 255;
      let a;
      if (gx <= 0.06) a = 1;
      else if (gx >= 0.18) a = 0;
      else { const t = (gx - 0.06) / 0.12; a = 1 - t * t * (3 - 2 * t); }
      if (a < 0.04) { d[i + 3] = 0; alphaOut[ai++] = 0; continue; }
      if (a < 1) {
        const inv = 1 / a;
        const oma = 1 - a;
        let nr = (r - oma * KEY_R) * inv;
        let ng = (g - oma * KEY_G) * inv;
        let nb = (b - oma * KEY_B) * inv;
        const mg = nr > nb ? nr : nb;
        if (ng > mg + 5) ng = mg + 5;
        d[i] = nr < 0 ? 0 : (nr > 255 ? 255 : nr);
        d[i + 1] = ng < 0 ? 0 : (ng > 255 ? 255 : ng);
        d[i + 2] = nb < 0 ? 0 : (nb > 255 ? 255 : nb);
        const a8 = (a * 255 + 0.5) | 0;
        d[i + 3] = a8;
        alphaOut[ai++] = a8;
      } else {
        if (g > mx + 5) d[i + 1] = mx + 5;          // 去溢色（轻度）
        d[i + 3] = 255;
        alphaOut[ai++] = 255;
      }
    }
  }

  let lastDraw = 0;
  function loop(ts) {
    requestAnimationFrame(loop);
    if (ts - lastDraw < 30) return;                 // ≈ 30fps 上限，视频本身 24fps
    const v = videos[currentKey];
    if (!v || v.readyState < 2 || !v.videoWidth) return;
    lastDraw = ts;
    ctx.drawImage(v, 0, 0, WORK, WORK);
    const img = ctx.getImageData(0, 0, WORK, WORK);
    keyPixels(img.data);
    ctx.putImageData(img, 0, 0);
  }

  // ------------------------------------------------------------ 归墟状态
  function onState(s) {
    if (!s) return;
    if (s.offline) { handleOffline(s); return; }
    const wasOffline = offline;
    offline = false;
    offlineGreeted = false;
    if (offlineHintTimer) { clearTimeout(offlineHintTimer); offlineHintTimer = null; }
    lastOnlineAt = Date.now();
    st = s;

    refreshBase(false);

    const lib = (s.server && s.server.library) || null;
    const busy = s.busy;

    if (!bootedOnce || wasOffline) {
      bootedOnce = true;
      if (wasOffline && lastOfflineHint) {
        say('归墟连上了', (lib && lib.name ? '当前知识库「' + lib.name + '」，' : '') + '卷灵在，有事叫我。', 'done');
        playOnce('GRT');
      } else {
        say('卷灵在', (lib && lib.name ? '归墟 · ' + lib.name + '，' : '归墟开着，') + '点我打开。', 'done');
        playOnce('GRT');
      }
    }

    // 增量事件
    const evs = Array.isArray(s.events) ? s.events : [];
    for (const ev of evs) handleEvent(ev);

    // 待办计数
    checkAlerts(s.alerts || {}, s);

    updatePill(s, busy, lib);
  }

  function handleEvent(ev) {
    if (!ev) return;
    const type = ev.type || 'info';
    const kind = type === 'done' ? 'done' : (type === 'alert' ? 'alert' : (type === 'error' ? 'error' : 'info'));
    if (ev.state === 'done' || ev.state === 'doneParty') playOnce('DON');
    else if (ev.state === 'alert' || type === 'alert') playOnce('ALR');
    else if (ev.state === 'error' || type === 'error') playOnce('ERR');
    else if (ev.state === 'greet') playOnce('GRT');
    say(ev.title || '', ev.say || ev.title || '', kind);
  }

  function checkAlerts(a, s) {
    const pending = Number(a.pending_candidates || 0);
    const prev = lastPending === null ? 0 : lastPending;
    lastPending = pending;
    if (pending > prev) {
      playOnce('ALR');
      say('活知识 · 等你定夺', '有 ' + pending + ' 条候选等你定夺，点我打开归墟处理。', 'alert');
    }
  }

  let pending = 0;
  function handleOffline(s) {
    offline = true;
    st = null;
    refreshBase(false);
    updatePill(null, null, null);
    const host = ((s && s.baseUrl) || '127.0.0.1:8765').replace(/^https?:\/\//, '');
    if (!offlineGreeted) {
      offlineGreeted = true;
      if (offlineHintTimer) clearTimeout(offlineHintTimer);
      offlineHintTimer = setTimeout(() => {
        offlineHintTimer = null;
        if (offline) {
          lastOfflineHint = Date.now();
          say('没连上归墟', '归墟好像没开着（' + host + '），我先在这儿等着。', 'info');
        }
      }, 2500);
    } else if (Date.now() - lastOfflineHint > 45000) {
      lastOfflineHint = Date.now();
      say('没连上归墟', '归墟好像没开着（' + host + '），我先在这儿等着。', 'info');
    }
  }

  // ------------------------------------------------------------ 底部状态胶囊
  function updatePill(s, busy, lib) {
    if (!cfg.showPill) { pill.classList.remove('show'); return; }
    pill.classList.add('show');
    pill.classList.remove('offline', 'busy');
    if (offline || !s) {
      pill.classList.add('offline');
      pillText.textContent = '归墟未连接 · 点我打开';
      pillBadge.style.display = 'none';
      return;
    }
    if (busy && busy.label) {
      pill.classList.add('busy');
      pillText.textContent = '卷灵 · ' + busy.label;
    } else if (lib && lib.name) {
      pillText.textContent = '卷灵 · ' + lib.name;
    } else {
      pillText.textContent = '卷灵 · 已连接';
    }
    const a = s.alerts || {};
    const pendingNum = Number(a.pending_candidates || 0);
    const faults = Number(a.unresolved_faults || 0);
    if (pendingNum > 0) {
      pillBadge.textContent = '待定夺 ' + pendingNum;
      pillBadge.style.background = '';
      pillBadge.style.display = 'inline-block';
    } else if (faults > 0) {
      pillBadge.textContent = '故障 ' + faults;
      pillBadge.style.display = 'inline-block';
      pillBadge.style.background = 'var(--seal)';
    } else {
      pillBadge.style.display = 'none';
    }
  }

  function appTitle(s) {
    if (offline || !s) return '卷灵 · 归墟未连接';
    const b = s.busy;
    if (b && b.label) return '卷灵 · ' + b.label;
    if (b && b.kind) return '卷灵 · ' + b.kind;
    const base = baseKey();
    return '卷灵 · ' + ((META[base] && META[base].label) || '待机');
  }

  // ------------------------------------------------------------ 鼠标：穿透 / 拖动 / 点击 / 右键
  let ptr = null;
  let lastIgnore = null;
  let down = null;
  let draggingNow = false;

  function overRect(el, x, y) {
    if (!el) return false;
    const cls = el.classList;
    if (!cls.contains('show')) return false;
    const r = el.getBoundingClientRect();
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  }

  function overInteractive(x, y) {
    if (overRect(pill, x, y) || overRect(bubble, x, y)) return true;
    const r = stage.getBoundingClientRect();
    if (x < r.left || x > r.right || y < r.top || y > r.bottom) return false;
    const u = Math.floor((x - r.left) / r.width * WORK);
    const v = Math.floor((y - r.top) / r.height * WORK);
    if (u < 0 || v < 0 || u >= WORK || v >= WORK) return false;
    return alphaOut[v * WORK + u] > 24;
  }

  function setIgnore(ignore) {
    if (ignore === lastIgnore) return;
    lastIgnore = ignore;
    window.gxPet.setIgnore(ignore);
  }

  function syncIgnore(force) {
    if (!cfg.clickThrough) { setIgnore(false); return; }
    if (draggingNow) return;
    const over = ptr ? overInteractive(ptr.x, ptr.y) : false;
    if (force || !over !== lastIgnore) setIgnore(!over);
  }

  function bindPointer() {
    document.addEventListener('mousemove', (e) => {
      ptr = { x: e.clientX, y: e.clientY };
      if (down && !draggingNow) {
        const dx = e.clientX - down.x, dy = e.clientY - down.y;
        if (dx * dx + dy * dy > 25) {
          draggingNow = true;
          window.gxPet.dragStart();
        }
      }
      syncIgnore(false);
    });
    document.addEventListener('mouseleave', () => {
      ptr = null;
      syncIgnore(false);
    });
    document.addEventListener('mousedown', (e) => {
      if (e.button !== 0) return;
      if (e.target === stage || (e.target && e.target.closest && e.target.closest('#stage'))) {
        down = { x: e.clientX, y: e.clientY, t: Date.now() };
        e.preventDefault();
      }
    });
    document.addEventListener('mouseup', (e) => {
      if (e.button !== 0 || !down) return;
      const d = down;
      down = null;
      if (draggingNow) {
        draggingNow = false;
        window.gxPet.dragEnd();
        setTimeout(() => syncIgnore(true), 30);
        return;
      }
      if (Date.now() - d.t < 650) {
        // 单击角色：问候一声
        playOnce('GRT');
        const lines = ['我在呢，要翻哪本书？', '要点什么，直说。', '书页都给你留着。', '嗯？找归墟有事？'];
        say('', lines[Math.floor(Math.random() * lines.length)], 'info');
        pauseIdle();
      }
    });
    document.addEventListener('dblclick', (e) => {
      if (e.target === stage || (e.target && e.target.closest && e.target.closest('#stage'))) openMain();
    });
    document.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      window.gxPet.menu();
    });
    pill.addEventListener('click', () => openMain());
    bubble.addEventListener('click', () => openMain());
  }

  function openMain() {
    const lib = st && st.server && st.server.library;
    return window.gxPet.openMain(lib && lib.id ? lib.id : '');
  }

  function pauseIdle() {
    idleNextAt = Date.now() + 50000 + Math.random() * 25000;
  }

  // ------------------------------------------------------------ 配置变更
  function applyCfg(c) {
    cfg = Object.assign({}, cfg, c || {});
    if (!cfg.showPill) pill.classList.remove('show');
    else if (st) updatePill(st, st.busy, st.server && st.server.library);
    if (!cfg.clickThrough) { setIgnore(false); }
    else if (lastIgnore !== true) { lastIgnore = null; syncIgnore(true); }
  }

  // ------------------------------------------------------------ 启动
  async function main() {
    let boot = null;
    try { boot = await window.gxPet.boot(); } catch (e) { boot = null; }
    if (boot) {
      cfg = Object.assign({}, cfg, boot.cfg || {});
      assetsUrl = boot.assetsUrl || '';
    }
    buildVideos();
    playClip('IDL', false);
    if (cfg.showPill) pill.classList.add('show');

    window.gxPet.onState(onState);
    window.gxPet.onCfg(applyCfg);
    if (window.gxPet.onWake) {
      // 已在运行时又被唤起（点了归墟左上角 LOGO 或重复启动）：招手报到
      window.gxPet.onWake(() => {
        if (offline || !st) return;
        playOnce('GRT');
        say('卷灵在', '我在这儿呢，没走远。', 'done');
        pauseIdle();
      });
    }
    if (window.gxPet.onNotice) {
      // v0.28.3：双击卷灵/点胶囊打开主程序后的反馈（主程序全局只有一个窗口）。
      // 这些都是用户主动操作后的直接反馈，即使勾了「静音气泡」也要提示（force=true）。
      window.gxPet.onNotice((n) => {
        if (!n) return;
        if (n.kind === 'already') {
          hideBubbles();
          playOnce('GRT');
          say('归墟已打开', '软件已打开，已把现有窗口提到最前面。', 'done', true);
          pauseIdle();
        } else if (n.kind === 'opening') {
          say('', '正在打开归墟…', 'info', true);
        } else if (n.kind === 'failed') {
          say('打不开归墟', n.reason || '没找到归墟桌面窗口程序，请用「启动归墟.bat」打开。', 'alert', true);
        } else if (n.kind === 'quitting') {
          // v0.28.4：右键菜单「退出归墟」
          say('', '正在退出归墟…', 'info', true);
        } else if (n.kind === 'quit') {
          hideBubbles();
          say('已退出归墟', '归墟主窗口已关闭，后台服务仍在运行；双击卷灵可再次打开。', 'done', true);
        } else if (n.kind === 'quit-none') {
          hideBubbles();
          say('归墟没有打开', '归墟主窗口现在没有运行，不用退出。', 'info', true);
        } else if (n.kind === 'quit-failed') {
          hideBubbles();
          say('退不出归墟', n.reason || '归墟没有响应退出请求，请手动关闭窗口。', 'alert', true);
        } else if (n.kind === 'starting') {
          // v0.41.0：右键菜单「启动归墟」
          say('', '正在启动归墟主程序…', 'info', true);
        } else if (n.kind === 'started') {
          hideBubbles();
          playOnce('GRT');
          say('归墟已启动', '主程序已拉起，桌面窗口马上就出来。', 'done', true);
          pauseIdle();
        } else if (n.kind === 'start-failed') {
          say('启动归墟失败', n.reason || '没能连上本地服务，请双击项目目录里的「启动归墟.bat」。', 'alert', true);
        } else if (n.kind === 'service-online') {
          // v0.54.0：右键菜单「启动服务」（服务本来就在线）
          hideBubbles();
          say('服务已经在线', '归墟本地服务本来就开着，不用再启动。', 'info', true);
        } else if (n.kind === 'service-starting') {
          say('', '正在启动归墟服务…', 'info', true);
        } else if (n.kind === 'service-started') {
          hideBubbles();
          playOnce('GRT');
          say('服务已启动', '归墟本地服务起来了，卷灵已重新连上。', 'done', true);
          pauseIdle();
        } else if (n.kind === 'service-failed') {
          hideBubbles();
          say('启动服务失败', n.reason || '服务没有启动起来，请双击项目目录里的「启动归墟.bat」。', 'alert', true);
        } else if (n.kind === 'quitting-all') {
          // v0.54.0：右键菜单「全部退出」
          say('', '正在全部退出…', 'info', true);
        } else if (n.kind === 'restarting') {
          // v0.54.0：右键菜单「重新启动」
          say('', '正在重新启动归墟与卷灵…', 'info', true);
        } else if (n.kind === 'restarting-boot') {
          say('', '卷灵已就位，正在重新拉起归墟…', 'info', true);
        } else if (n.kind === 'restarted') {
          hideBubbles();
          playOnce('GRT');
          say('已重新启动', '归墟与卷灵都重新起来了。', 'done', true);
          pauseIdle();
        } else if (n.kind === 'restart-failed') {
          hideBubbles();
          say('重启失败', n.reason || '归墟服务没有起来，请双击项目目录里的「启动归墟.bat」。', 'alert', true);
        }
      });
    }
    requestAnimationFrame(loop);
    bindPointer();

    if (cfg.clickThrough) { lastIgnore = null; setIgnore(true); }

    setInterval(() => {
      syncIgnore(false);
      document.title = appTitle(st);
    }, 400);

    setInterval(() => {
      // 空闲时偶尔主动招个手（不打扰：只在待机且没有气泡/一次性动效时）
      if (offline || overrideKey || curBubble || !st) return;
      if (baseKey() !== 'IDL' || Date.now() < idleNextAt) return;
      idleNextAt = Date.now() + 65000 + Math.random() * 35000;
      playOnce('GRT');
      if (Math.random() < 0.55) {
        const lines = ['翻翻今天的活知识？', '有要我查的，点我问归墟。', '书都理好了。', '嗯，我在。'];
        say('', lines[Math.floor(Math.random() * lines.length)], 'info');
      }
    }, 1500);
  }

  main();
})();
