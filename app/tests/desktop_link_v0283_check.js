// v0.28.3 卷灵 → 主程序（归墟独立窗口）联动逻辑单测（不弹窗、不起真进程）。
// 由 app/tests/test_single_main_v0283.py 调用：node desktop_link_v0283_check.js <临时根目录> <desktop-link.js 路径>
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

function writeMarker(obj) {
  fs.mkdirSync(ud, { recursive: true });
  fs.writeFileSync(path.join(ud, 'running.json'), typeof obj === 'string' ? obj : JSON.stringify(obj), 'utf8');
}

function stubSpawn(captured, opts) {
  const o = opts || {};
  return function (cmd, args, options) {
    captured.push({ cmd, args, options });
    if (o.throwErr) throw new Error('boom');
    return {
      on() { return this; },
      unref() { return this; },
    };
  };
}

(async () => {
  // 目录还没搭：缺桌面端
  const miss1 = link.desktopMissingReason(appDir, 'win32');
  check('T1 缺桌面端目录 → 给出明确原因', miss1.includes('没找到归墟桌面窗口目录'), miss1);

  fs.mkdirSync(path.join(deskDir, 'node_modules', 'electron', 'dist'), { recursive: true });
  fs.mkdirSync(ud, { recursive: true });
  const exePath = path.join(deskDir, 'node_modules', 'electron', 'dist', 'electron.exe');

  const miss2 = link.desktopMissingReason(appDir, 'win32');
  check('T2 缺 Electron 运行时 → 给出明确原因', miss2.includes('运行环境'), miss2);
  fs.writeFileSync(exePath, '');
  const miss3 = link.desktopMissingReason(appDir, 'win32');
  check('T3 缺 main.js → 给出明确原因', miss3.includes('main.js'), miss3);
  fs.writeFileSync(path.join(deskDir, 'main.js'), '// stub\n');
  check('T3b 就位后无缺失原因', link.desktopMissingReason(appDir, 'win32') === '', link.desktopMissingReason(appDir, 'win32'));

  // userData 定位
  check('T4 默认桌面端数据目录 = %APPDATA%/guixu-desktop',
    link.userDataDir({ APPDATA: 'C:\\X' }, 'win32') === path.join('C:\\X', 'guixu-desktop'),
    link.userDataDir({ APPDATA: 'C:\\X' }, 'win32'));
  check('T4b GX_DESKTOP_USERDATA 优先（测试隔离）',
    link.userDataDir({ APPDATA: 'C:\\X', GX_DESKTOP_USERDATA: ud }, 'win32') === path.resolve(ud), '');

  // 是否已打开：running.json + pid 存活
  const alive = () => true;
  const dead = () => { const e = new Error('nope'); e.code = 'ESRCH'; throw e; };
  const eperm = () => { const e = new Error('denied'); e.code = 'EPERM'; throw e; };

  check('T5 没有 running.json → 未打开（0）', link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: alive }) === 0);

  writeMarker({ pid: 4242 });
  check('T6 有标记且进程活着 → 视为已打开（返回 pid）',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: alive }) === 4242);
  check('T7 标记里的进程已不存在（ESRCH，崩溃残留）→ 未打开（0）',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: dead }) === 0);
  check('T8 进程存在但无权限发信号（EPERM）→ 仍视为已打开',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: eperm }) === 4242);

  writeMarker('{坏 json');
  check('T9 running.json 损坏 → 未打开（0）',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: alive }) === 0);
  writeMarker({ pid: process.pid });
  check('T9b 标记 pid 是当前进程自身 → 不算已打开（防御）',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: alive }) === 0);
  writeMarker({ pid: 'abc' });
  check('T9c 标记 pid 非法 → 未打开（0）',
    link.runningPid({ env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', killFn: alive }) === 0);

  // openMainWindow：未打开
  fs.unlinkSync(path.join(ud, 'running.json'));
  {
    const cap = [];
    const envIn = { GX_DESKTOP_USERDATA: ud, ELECTRON_RUN_AS_NODE: '1', NODE_PATH: 'junk' };
    const r = await link.openMainWindow({ appDir, env: envIn, platform: 'win32', spawnFn: stubSpawn(cap), killFn: alive });
    const c = cap[0] || { args: [], options: {} };
    check('T10 未打开 → 启动桌面端且 already=false', r.ok === true && r.already === false, r);
    check('T11 启动参数：electron.exe + 桌面端目录 + cwd=桌面端目录',
      cap.length === 1 && c.cmd === exePath && Array.isArray(c.args) && c.args[0] === deskDir && c.options.cwd === deskDir,
      cap);
    check('T12 子进程环境清掉 ELECTRON_RUN_AS_NODE / NODE_PATH（不改入参对象）',
      cap.length === 1 && !('ELECTRON_RUN_AS_NODE' in c.options.env) && !('NODE_PATH' in c.options.env)
      && c.options.detached === true && c.options.stdio === 'ignore'
      && envIn.ELECTRON_RUN_AS_NODE === '1');
  }

  // openMainWindow：已打开
  writeMarker({ pid: 4242 });
  {
    const cap = [];
    const r = await link.openMainWindow({ appDir, env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', spawnFn: stubSpawn(cap), killFn: alive });
    check('T13 已打开 → already=true 且带原窗口 pid', r.ok === true && r.already === true && r.pid === 4242, r);
    check('T14 已打开时仍发起一次启动（靠桌面端单实例锁把已有窗口提到最前，绝不产生第二个窗口）', cap.length === 1, cap.length);
  }

  // 失败与异常
  {
    const cap = [];
    const r = await link.openMainWindow({ appDir, env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', spawnFn: stubSpawn(cap, { throwErr: true }), killFn: alive });
    check('T15 启动抛异常 → ok=false 带原因不崩溃', r.ok === false && String(r.reason || '').includes('启动归墟失败'), r);
  }
  {
    const cap = [];
    const r = await link.openMainWindow({ appDir: path.join(root, '不存在', '卷灵桌面管家'), env: { GX_DESKTOP_USERDATA: ud }, platform: 'win32', spawnFn: stubSpawn(cap), killFn: alive });
    check('T16 桌面端缺失 → ok=false 且不尝试启动', r.ok === false && cap.length === 0 && String(r.reason || '').includes('没找到'), r);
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
