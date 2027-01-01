// 「提取问答」静态契约检查（纯 Node，不需要 Electron）
// 校验：界面 id ↔ app.js 引用、preload 暴露 ↔ main.js 通道 ↔ 渲染层调用、资源文件存在。
// 运行：node tests/test_ui_contract.js   （在 提取问答插件 目录下）
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');

let passed = 0;
const failures = [];
function check(name, cond, detail) {
  if (cond) { passed += 1; console.log('  ok   ' + name); }
  else { failures.push(name + (detail ? ' :: ' + detail : '')); console.log('  FAIL ' + name + (detail ? ' :: ' + detail : '')); }
}
function setOf(re, text, group = 1) {
  const out = new Set();
  let m;
  while ((m = re.exec(text))) out.add(m[group]);
  return out;
}
function diff(a, b) { return Array.from(a).filter((x) => !b.has(x)); }

const html = read('renderer/index.html');
const appjs = read('renderer/app.js');
const caphtml = read('renderer/capture.html');
const preload = read('preload.js');
const mainjs = read('main.js');
const css = read('renderer/style.css');
const qaFiles = read('helper/qa_files.py');

// ---------------------------------------------------------------- 1. 页面 id ↔ app.js
console.log('[1] index.html 元素 id 与 app.js 引用');
const htmlIds = setOf(/\bid="([^"]+)"/g, html);
const usedIds = setOf(/\$\('([^']+)'\)/g, appjs);
check('app.js 引用的每个 id 都存在于 index.html', diff(usedIds, htmlIds).length === 0, '缺失：' + diff(usedIds, htmlIds).join(', '));
check('index.html 有足够的关键锚点（≥ 45 个 id）', htmlIds.size >= 45, '实际 ' + htmlIds.size);
['viewEmpty', 'viewLocked', 'btnCapture', 'searchInput', 'statusSeg', 'catChips', 'tagChips', 'list', 'listEmpty',
 'collectBar', 'btnCollect', 'libSelect', 'btnCatEdit', 'catPop', 'resultTray', 'btnRetryFailed', 'winModal', 'winList',
 'toasts', 'busy'].forEach((id) => check('关键元素 #' + id, htmlIds.has(id)));

// ---------------------------------------------------------------- 2. preload ↔ main
console.log('[2] preload 暴露 ↔ main.js IPC 通道');
const exposed = setOf(/^\s{2}(\w+):/gm, preload);
const invokeChannels = setOf(/invoke\('([^']+)'/g, preload);
const mainHandles = setOf(/ipcMain\.handle\('([^']+)'/g, mainjs);
const mainOn = setOf(/ipcMain\.on\('([^']+)'/g, mainjs);
check('preload 每个 invoke 通道都有 ipcMain.handle', diff(invokeChannels, mainHandles).length === 0, '缺：' + diff(invokeChannels, mainHandles).join(', '));
check('main 的每个 handle 都在 preload 中有入口', diff(mainHandles, invokeChannels).length === 0, '多余：' + diff(mainHandles, invokeChannels).join(', '));
const sentToMain = setOf(/ipcRenderer\.send\('([^']+)'/g, preload);
check('preload 发往主进程的通道都有 ipcMain.on', diff(sentToMain, mainOn).length === 0, '缺：' + diff(sentToMain, mainOn).join(', '));

// app.js 里 call('xxx') 必须在 preload 暴露
const callNames = setOf(/\bcall\('([^']+)'/g, appjs);
check('app.js 调用的方法都已由 preload 暴露', diff(callNames, exposed).length === 0, '缺：' + diff(callNames, exposed).join(', '));
['targets', 'lock', 'refresh', 'activate', 'listWindows', 'check', 'archive', 'beginCapture', 'appInfo'].forEach((n) => check('app.js 用到 ' + n, callNames.has(n)));
check('app.js 订阅 onCaptureResult', /qa\.onCaptureResult\s*\(/.test(appjs) && exposed.has('onCaptureResult'));
check('app.js 未直接使用 ipcRenderer / require', !/require\(['"]electron['"]\)/.test(appjs) && !/ipcRenderer/.test(appjs));

// 渲染层监听的广播（main → renderer）
const mainSends = setOf(/webContents\.send\('([^']+)'/g, mainjs);
const preloadListens = setOf(/ipcRenderer\.on\('([^']+)'/g, preload);
check('main 广播的通道都有 preload 监听', diff(mainSends, preloadListens).length === 0, '缺：' + diff(mainSends, preloadListens).join(', '));
check('preload 监听的通道都被 main 使用', diff(preloadListens, mainSends).length === 0, '多余：' + diff(preloadListens, mainSends).join(', '));
['qa:hover', 'qa:capture-result'].forEach((c) => check('广播通道存在：' + c, mainSends.has(c)));
check('capture.html 使用 onHover / overlayReady / overlayCancel / overlayDblclick',
  ['onHover', 'overlayReady', 'overlayCancel', 'overlayDblclick'].every((k) => new RegExp('qa\\.' + k + '\\b').test(caphtml)));

// ---------------------------------------------------------------- 3. 资源文件存在
console.log('[3] 入口与资源文件');
['main.js', 'preload.js', 'package.json', 'renderer/index.html', 'renderer/app.js', 'renderer/style.css', 'renderer/capture.html',
 'helper/qa_helper.py', 'helper/qa_parse.py', 'helper/qa_files.py', 'helper/uia_worker.py'].forEach((f) => {
  check('文件存在：' + f, fs.existsSync(path.join(ROOT, f)));
});
check('index.html 引入 style.css 与 app.js', /href="style\.css"/.test(html) && /src="app\.js"/.test(html));
check('capture.html 不引用外部脚本/样式', !/<script[^>]+src=/.test(caphtml) && !/<link[^>]+href=/.test(caphtml));
check('main.js 环境变量可覆盖归墟地址', /GX_QA_BASE/.test(mainjs));
check('preload 开启 contextIsolation、未开 nodeIntegration', /contextIsolation:\s*true/.test(mainjs) && /nodeIntegration:\s*false/.test(mainjs));

// ---------------------------------------------------------------- 4. 关键交互在源码里成对出现
console.log('[4] 关键流程的关键词自检');
check('捕捉：overlay 加载 capture.html 并有 70ms 轮询', /capture\.html/.test(mainjs) && /setInterval\(tick,\s*70\)/.test(mainjs));
check('捕捉：短拖 / 未命中 / 超时 都有明确错误码', ['short_drag', 'no_window', 'timeout', 'window_gone'].every((c) => mainjs.includes("'" + c + "'")));
check('收集：按 100 条分批归档', /chunk\(items,\s*100\)/.test(appjs));
check('收集：失败可重试（retryFailed / retryByQids）', /function retryFailed\(/.test(appjs) && /function retryByQids\(/.test(appjs));
check('收集：重复预检走 /api/v1/qa/check 的桥接方法 check', /call\('check'/.test(appjs));
check('收集：归档走 call(\'archive\')', /call\('archive'/.test(appjs));
check('分类路径校验与后端同规则（4 层 / 20 字 / 禁字符）', /parts\.length > 4/.test(appjs) && /seg\.length > 20/.test(appjs) && appjs.includes("seg === '未分类'") && appjs.includes('分类名不能包含'));
check('结果托盘标题覆盖 成功 / 重复 / 部分失败 / 全失败', ['部分完成', '收集失败', '跳过重复', '已收集'].every((k) => appjs.includes(k)));

// ---------------------------------------------------------------- 5. 生成文件检测与附件归属
console.log('[5] 生成文件检测（HTML / PDF / MD）与附件归属');
check('助手协议包含 detect_files 命令', /cmd == "detect_files"/.test(read('helper/qa_helper.py')) && /detect_files/.test(mainjs));
check('main.js 有 detectFiles 并在锁定后调用', /async function detectFiles\(/.test(mainjs) && /await detectFiles\(pairs,\s*win\)/.test(mainjs));
check('解析器只收 HTML / PDF / MD 三种格式', /ATTACH_EXTS|\.pdf|\.html/.test(qaFiles) && /['"]\.md['"]|\.md\b/.test(qaFiles) && /pdf/.test(qaFiles));
check('检测算法含四轮归属依据（路径 / 文件名 / 主题 / 推断）', ['path', 'filename', 'stem', 'title', 'content', 'sibling'].every((k) => qaFiles.includes("'" + k + "'") || qaFiles.includes('"' + k + '"')));
check('检测支持 GX_QA_SCAN_ROOTS / GX_QA_SCAN_ONLY 环境变量', /GX_QA_SCAN_ROOTS/.test(qaFiles) && /GX_QA_SCAN_ONLY/.test(qaFiles));
check('每对问答附件上限与单文件上限常量存在', /MAX_PER_PAIR\s*=\s*10/.test(qaFiles) && /MAX_FILE_BYTES\s*=\s*15\s*\*\s*1024\s*\*\s*1024/.test(qaFiles));
check('解析器每对问答带时间戳 time', /\["time"\]\s*=/.test(read('helper/qa_parse.py')) && /p\.time/.test(mainjs) && /time: String\(p && p\.time/.test(mainjs));
check('渲染层有 fileBoxHtml / data-att / setAttachmentSelected / selAtts', /function fileBoxHtml\(/.test(appjs) && /data-att="/.test(appjs) && /function setAttachmentSelected\(/.test(appjs) && /function selAtts\(/.test(appjs));
check('渲染层归属标签覆盖 路径 / 答案 / 主题 / 标题 / 内容 / 名称 / 时间 / 同目录', ['路径命中', '答案提及', '主题提及', '标题提及', '内容吻合', '名称相似', '时间吻合', '同目录归组'].every((k) => appjs.includes(k)));
check('收集时只带已勾选附件（selAtts → attachments）', /selAtts\(p\)\.map\(/.test(appjs) && /attachments:\s*atts/.test(appjs) && /function toArchiveItem\(p\)/.test(appjs));
check('归档结果回填已存附件（archivedAttachments），区分「已收录 / 知识库已有」', /p\.archivedAttachments\s*=/.test(appjs) && appjs.includes("archivedVia === 'existing'") && appjs.includes('existing_attachments'));
check('附件区样式存在（.filebox / .fitem / .ftag / .fcheck / .fwhy）', ['.filebox', '.fitem', '.ftag', '.fcheck', '.fwhy'].every((s) => css.includes(s)));
check('三种格式徽标有独立配色（.ftag.md / .ftag.html / .ftag.pdf）', css.includes('.ftag.md') && (css.includes('.ftag.html') || css.includes('.ftag.htm')) && css.includes('.ftag.pdf'));
check('窗口条显示生成文件统计与缺失提醒', appjs.includes('生成文件 ') && appjs.includes('个提及文件未找到'));
check('index.html 文案提到同步找出 HTML / PDF / MD 附件', /HTML/.test(html) && /PDF/.test(html) && /MD|Markdown/.test(html));

console.log('\n结果：' + passed + ' 项通过，' + failures.length + ' 项失败');
if (failures.length) { console.log(failures.join('\n')); process.exit(1); }
