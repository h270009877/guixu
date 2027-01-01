// v0.28.4 卷灵 → 「退出归墟」逻辑单测（不弹窗、不起真进程）。
// 由 app/tests/test_quit_main_v0284.py 调用：node desktop_link_v0284_check.js <临时根目录> <desktop-link.js 路径>
'use strict';

const fs = require('fs');
const path = require('path');

const root = process.argv[2];
const linkPath = process.argv[3];
const link = require(linkPath);

const results = [];
function check(name, ok, extra) {
  results.push({ name, ok: !!ok, extra: extra === undefined ? '' : JSON.stringify(extra) });
}

const appDir = path.join(root, '卷灵桌面管家');
const deskDir = path.join(root, '归墟桌面端');
const ud = path.join(root, 'ud');
const back = path.join(root, 'backup_link');

function writeMarker(pid) {
  fs.mkdirSync(ud, { recursive: true });
  fs.writeFileSync(path.join(ud, 'running.json'), JSON.stringify({ pid }), 'utf8');
}

function stubSpawn(captured, onSpawn) {
  return function (cmd, args, options) {
    captured.push({ cmd, args, options });
    if (onSpawn) onSpawn(cmd, args, options);
    return { on() { return this; }, unref() { return this; } };
  };
}

(async () => {
  // 目录/运行时就位
  fs.mkdirSync(path.join(deskDir, 'node_modules', 'electron', 'dist'), { recursive: true });
  fs.mkdirSync(ud, { recursive: true });
  const exePath = path.join(deskDir, 'node_modules', 'electron', 'dist', 'electron.exe');
  fs.writeFileSync(exePath, '');
  fs.writeFileSync(path.join(deskDir, 'main.js'), '// stub\n');

  check("T0 导出 QUIT_ARG = '--gx-quit' 与 closeMainWindow", link.QUIT_ARG === '--gx-quit' && typeof link.closeMainWindow === 'function');

  const alive = () => true;
  const dead = () => { const e = new Error('nope'); e.code = 'ESRCH'; throw e; };

  // 1) 主窗口没打开：不启动任何东西
  {
    const cap = [];
    const r = await link.closeMainWindow({
      appDir, env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32',
      spawnFn: stubSpawn(cap), killFn: dead, waitMs: 50, pollMs: 5, sleepFn: () => Promise.resolve(),
    });
    check('T1 主窗口没打开 → ok=true / running=false / closed=false，且不拉起任何进程',
      r.ok === true && r.running === false && r.closed === false && cap.length === 0, r);
  }

  // 2) 主窗口在运行 → 带 --gx-quit 拉起一次，进程退出后返回 closed=true
  writeMarker(4242);
  {
    const cap = [];
    let isAlive = true;
    const killFn = () => { if (isAlive) return alive(); return dead(); };
    // 模拟：新进程拉起后，已有窗口收到退出请求并退出（pid 4242 消失）
    const spawnFn = stubSpawn(cap, () => { isAlive = false; });
    const envIn = { GX_DESKTOP_USERDATA: ud, ELECTRON_RUN_AS_NODE: '1', NODE_PATH: 'junk' };
    const r = await link.closeMainWindow({
      appDir, env: envIn, platform: 'win32', spawnFn, killFn,
      waitMs: 500, pollMs: 5, sleepFn: () => Promise.resolve(),
    });
    const c = cap[0] || { args: [], options: {} };
    check('T2 主窗口在运行 → 优雅退出成功（ok=true / running=true / closed=true / 原 pid）',
      r.ok === true && r.running === true && r.closed === true && r.pid === 4242, r);
    check('T3 退出请求 = electron.exe + 桌面端目录 + --gx-quit，cwd=桌面端目录',
      cap.length === 1 && c.cmd === exePath && Array.isArray(c.args)
      && c.args[0] === deskDir && c.args.includes('--gx-quit') && c.options.cwd === deskDir, cap);
    check('T4 子进程环境清掉 ELECTRON_RUN_AS_NODE / NODE_PATH（不改入参对象）+ detached/stdio ignore',
      cap.length === 1 && !('ELECTRON_RUN_AS_NODE' in c.options.env) && !('NODE_PATH' in c.options.env)
      && c.options.detached === true && c.options.stdio === 'ignore'
      && envIn.ELECTRON_RUN_AS_NODE === '1', '');
  }

  // 3) 主窗口不响应（进程一直在）→ 超时返回失败与提示，不蛮力杀进程
  writeMarker(4242);
  {
    const cap = [];
    let ticks = 0;
    const r = await link.closeMainWindow({
      appDir, env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32',
      spawnFn: stubSpawn(cap), killFn: alive,
      waitMs: 40, pollMs: 5, sleepFn: () => { ticks += 1; return Promise.resolve(); },
    });
    check('T5 主窗口一直不退出 → 超时后 ok=false / closed=false，并给出「没有响应」原因',
      r.ok === false && r.running === true && r.closed === false && r.pid === 4242
      && String(r.reason || '').includes('没有响应'), r);
    check('T5b 等待期间确实做了轮询（多次检查 pid 存活）', ticks >= 1, ticks);
  }

  // 4) 拉起退出进程抛异常
  writeMarker(4242);
  {
    const cap = [];
    const throwingSpawn = () => { throw new Error('boom'); };
    const r = await link.closeMainWindow({
      appDir, env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32',
      spawnFn: throwingSpawn, killFn: alive, waitMs: 40, pollMs: 5, sleepFn: () => Promise.resolve(),
    });
    check('T6 拉起退出进程抛异常 → ok=false 并带「退出归墟失败」原因，不崩溃',
      r.ok === false && r.running === true && r.closed === false
      && String(r.reason || '').includes('退出归墟失败'), r);
  }

  // 5) 桌面端目录缺失（但标记里进程还活着）→ 不尝试拉起，给出原因
  writeMarker(4242);
  {
    const cap = [];
    const r = await link.closeMainWindow({
      appDir: path.join(root, '不存在', '卷灵桌面管家'),
      env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32',
      spawnFn: stubSpawn(cap), killFn: alive, waitMs: 40, pollMs: 5, sleepFn: () => Promise.resolve(),
    });
    check('T7 桌面端缺失 → ok=false 且不尝试拉起（cap=0），原因写明「没找到」',
      r.ok === false && cap.length === 0 && String(r.reason || '').includes('没找到'), r);
  }

  // 6) 退出不改动调用方传入的 env 对象（子进程用的是副本）
  writeMarker(4242);
  {
    const envIn = { GX_DESKTOP_USERDATA: ud, ELECTRON_RUN_AS_NODE: '1', NODE_PATH: 'junk' };
    let isAlive = true;
    const r = await link.closeMainWindow({
      appDir, env: envIn, platform: 'win32', spawnFn: stubSpawn([], () => { isAlive = false; }),
      killFn: () => (isAlive ? alive() : dead()), waitMs: 100, pollMs: 5, sleepFn: () => Promise.resolve(),
    });
    check('T8 调用方传入的 env 对象未被修改（子进程用的是副本）',
      r.closed === true && envIn.ELECTRON_RUN_AS_NODE === '1' && envIn.NODE_PATH === 'junk', envIn);
  }

  for (const x of results) {
    process.stdout.write((x.ok ? 'PASS ' : 'FAIL ') + x.name + (x.ok ? '' : ' -> ' + x.extra) + '\n');
  }
  const bad = results.filter((x) => !x.ok).length;
  process.stdout.write('==== JS ' + results.length + ' 项：通过 ' + (results.length - bad) + '，失败 ' + bad + ' ====\n');
  process.exit(bad ? 1 : 0);
})().catch((e) => {
  process.stdout.write('FAIL 脚本异常 -> ' + ((e && e.stack) || e) + '\n');
  process.exit(2);
});
