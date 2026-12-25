const fs = require('fs'), vm = require('vm');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'web', 'app.js'), 'utf8');
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(src.match(/function esc\(s\) \{[\s\S]*?\n\}/)[0], ctx);
vm.runInContext(src.match(/function versionLineDiff\(a, b\) \{[\s\S]*?\n\}/)[0], ctx);
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : String(extra).slice(0, 500)); }
}
let r = ctx.versionLineDiff('a\nb\nc\n', 'a\nb\nc\n');
check('相同正文：0 增 0 删 + 提示内容相同', r.adds === 0 && r.dels === 0 && r.html.includes('两个版本内容相同'), JSON.stringify(r).slice(0, 200));
r = ctx.versionLineDiff('第一行\n旧内容\n第三行\n', '第一行\n新内容\n第三行\n');
check('替换一行：+1 / -1，新增行 vd-add、删除行 vd-del、未变行 vd-same', r.adds === 1 && r.dels === 1
  && r.html.includes('<div class="vd-line vd-del"><span class="vd-sig">-</span><span class="vd-tx">旧内容</span></div>')
  && r.html.includes('<div class="vd-line vd-add"><span class="vd-sig">+</span><span class="vd-tx">新内容</span></div>')
  && r.html.includes('<div class="vd-line vd-same"><span class="vd-sig"> </span><span class="vd-tx">第一行</span></div>'), r.html);
r = ctx.versionLineDiff('a\n', 'a\nb\nc\n');
check('只增两行：+2 / -0', r.adds === 2 && r.dels === 0 && r.html.includes('vd-tx">b</span>') && r.html.includes('vd-tx">c</span>'), JSON.stringify(r).slice(0, 300));
r = ctx.versionLineDiff('a\nb\nc\n', 'a\n');
check('只删两行：+0 / -2', r.adds === 0 && r.dels === 2 && r.html.includes('vd-tx">b</span>') && r.html.includes('vd-tx">c</span>'), JSON.stringify(r).slice(0, 300));
r = ctx.versionLineDiff('a\r\nb\r\n', 'a\nb\n');
check('CRLF 与 LF 归一化后视为相同', r.adds === 0 && r.dels === 0, JSON.stringify(r).slice(0, 200));
r = ctx.versionLineDiff('', '');
check('两个空版本：内容相同', r.adds === 0 && r.dels === 0 && r.html.includes('两个版本内容相同'), JSON.stringify(r).slice(0, 200));
r = ctx.versionLineDiff('x < y\n', 'x < z\n');
check('差异行 HTML 转义（< 不产生标签）', r.adds === 1 && r.dels === 1 && r.html.includes('x &lt; z') && r.html.includes('x &lt; y') && !r.html.includes('<z>'), r.html);
// 超大文档走退化分支：首尾相同 + 中段删增
const bigA = ['head']; for (let i = 0; i < 4200; i++) bigA.push('line ' + i); bigA.push('tail');
const bigB = bigA.slice(); bigB[2100] = 'line CHANGED';
r = ctx.versionLineDiff(bigA.join('\n') + '\n', bigB.join('\n') + '\n');
check('超大文档（>4000 行）退化分支：单行替换仍得到 +1 / -1', r.adds === 1 && r.dels === 1 && r.html.includes('line CHANGED') && r.html.includes('line 2099'), (r.adds + '/' + r.dels));
console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
