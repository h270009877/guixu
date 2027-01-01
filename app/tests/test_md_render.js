const fs = require('fs'), vm = require('vm'), path = require('path');
// v0.30.0：正文渲染拆到 modules/detail.js（ES Module），esc 仍在 app.js
const appSrc = fs.readFileSync(path.join(__dirname, '..', 'web', 'app.js'), 'utf8');
const detSrc = fs.readFileSync(path.join(__dirname, '..', 'web', 'modules', 'detail.js'), 'utf8');
const a = detSrc.indexOf('/* ---------- 详情：Markdown 渲染（本地附件离线展示）');
const b = detSrc.indexOf('\nfunction renderDetail() {');
if (a < 0 || b < a) { console.log('FAIL=1'); console.log('无法定位 detail.js 渲染段'); process.exit(1); }
const src = detSrc;
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(appSrc.match(/function esc\(s\) \{[\s\S]*?\n\}/)[0], ctx);
vm.runInContext(detSrc.slice(a, b), ctx);
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : String(extra).slice(0, 400)); }
}
const ID = 'kb_1';
const enc = p => '/api/v1/items/' + ID + '/asset/' + p.split('/').map(encodeURIComponent).join('/');
const imgA = enc('附件/assets/a.png'), imgB = enc('附件/assets/b.webp'), vid = enc('附件/assets/v.mp4'), aud = enc('附件/assets/a.mp3');
let h = ctx.mdToHtml('前言\n\n![主图](附件/assets/a.png)\n\n[![外链图](附件/assets/b.webp)](https://x.test/p.html)\n\n[视频：演示.mp4](附件/assets/v.mp4)\n\n[音频：片头.mp3](附件/assets/a.mp3)\n', ID);
check('figure img', h.includes('<figure class="md-media md-figure"><img src="' + imgA + '" alt="主图" loading="lazy" decoding="async"></figure>'), h);
check('linked img', h.includes('<a href="https://x.test/p.html" target="_blank" rel="noopener noreferrer"><img src="' + imgB + '" alt="外链图"'), h);
check('video figure', h.includes('<figure class="md-media md-video"><video controls preload="metadata" playsinline src="' + vid + '"></video><figcaption>视频：演示.mp4</figcaption></figure>'), h);
check('audio figure', h.includes('<figure class="md-media md-audio"><audio controls preload="metadata" src="' + aud + '"></audio><figcaption>音频：片头.mp3</figcaption></figure>'), h);
check('no raw md link', !/!\[|\]\(/.test(h.replace(/<[^>]+>/g, '')), h);
h = ctx.mdToHtml('![图](https://img.test/x.png)', ID);
check('external img link', !h.includes('<img') && h.includes('<a class="md-ext-link" href="https://img.test/x.png"'), h);
h = ctx.mdToHtml('[![图](https://img.test/x.png)](https://page.test/p)', ID);
check('external linked img', !h.includes('<img') && h.includes('href="https://page.test/p"'), h);
h = ctx.mdToHtml('[视频：外部.mp4](https://video.test/x.mp4)', ID);
check('external video link', !h.includes('<video') && h.includes('<a href="https://video.test/x.mp4"'), h);
check('reject traversal', ctx.mdAssetUrl('附件/assets/../../清单.json', ID) === '');
check('reject other dir', ctx.mdAssetUrl('扩展/原始页面.html', ID) === '');
check('reject http', ctx.mdAssetUrl('https://x.test/a.png', ID) === '');
check('reject no id', ctx.mdAssetUrl('附件/assets/a.png', '') === '');
h = ctx.mdToHtml('![x](附件/assets/../../etc/passwd)', ID);
check('unsafe path no img', !h.includes('<img') && h.includes('chip'), h);
h = ctx.mdToHtml('!["><script>alert(1)</script>](附件/assets/a.png)\n\n[点我](javascript:alert(1))\n\n`<b>c</b>`\n\n**粗** 和 *斜*', ID);
check('xss alt escaped', !h.includes('<script>') && h.includes('&lt;script&gt;'), h);
check('js link not anchor', !h.includes('href="javascript:'), h);
check('code escaped', h.includes('<code>&lt;b&gt;c&lt;/b&gt;</code>'), h);
check('bold italic', h.includes('<strong>粗</strong>') && h.includes('<em>斜</em>'), h);
h = ctx.mdToHtml('# 标题\n\n- 项一 **粗**\n- 项二 ![小图](附件/assets/a.png)\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n> 引用', ID);
check('heading', h.includes('<h2>标题</h2>'), h);
check('list img', h.includes('<li>项一 <strong>粗</strong></li>') && h.includes('<img class="md-inline-img" src="' + imgA + '"'), h);
check('table', h.includes('<th>A</th>') && h.includes('<td>2</td>'), h);
check('quote', h.includes('<blockquote><p>引用</p></blockquote>'), h);
/* v0.14.0：采集自动写入正文开头的「来源…站点…抓取时间…」引用块不再渲染；普通引用不受影响 */
h = ctx.mdToHtml('> 来源：https://docs.python.org/zh-cn/3/tutorial/introduction.html  \n> 站点：Python documentation · 抓取时间：2026-12-25T02:55:55+08:00  \n\n# 3. Python 速览\n\n> 普通引用', ID);
check('source meta quote hidden', !h.includes('抓取时间') && !h.includes('来源：') && h.includes('<h2>3. Python 速览</h2>'), h);
check('normal quote kept', h.includes('<blockquote><p>普通引用</p></blockquote>'), h);
/* v0.14.0 代码区（Code Block）：围栏代码块 → 容器（标题栏 + 深色正文区），标题栏不属于正文 */
h = ctx.mdToHtml('```cmd\nping 127.0.0.1 -n 3\n  echo ok\n```', ID);
check('code block container', h.includes('<div class="code-block" data-language="cmd">'), h);
check('code block header label CMD', h.includes('<div class="code-block__header" contenteditable="false">') && h.includes('<span class="code-block__label" title="CMD">CMD</span>'), h);
check('code block copy button aria', h.includes('class="code-block__copy" type="button" title="复制代码" aria-label="复制 CMD 代码"'), h);
check('code block body pre/code', h.includes('<pre class="code-block__body"><code class="language-cmd">ping 127.0.0.1 -n 3\n  echo ok</code></pre>'), h);
check('header before body', h.indexOf('code-block__header') < h.indexOf('code-block__body') && h.indexOf('data-language="cmd"') < h.indexOf('code-block__header'), h);
h = ctx.mdToHtml('```\nplain <tag> & "q"\n```\n\n行内 `x < y` 仍为行内代码', ID);
check('plaintext default label text', h.includes('data-language="plaintext"') && h.includes('<span class="code-block__label" title="text">text</span>') && h.includes('aria-label="复制 text 代码"'), h);
check('code block escaped', h.includes('<code class="language-plaintext">plain &lt;tag&gt; &amp; &quot;q&quot;</code>'), h);
check('inline code unaffected', h.includes('<code>x &lt; y</code>') && h.includes('<p>行内 <code>x &lt; y</code> 仍为行内代码</p>'), h);
check('language labels', ctx.codeLabelOf('powershell') === 'PowerShell' && ctx.codeLabelOf('python-repl') === 'Python' && ctx.codeLabelOf('bash') === 'Bash' && ctx.codeLabelOf('javascript') === 'JavaScript' && ctx.codeLabelOf('json') === 'JSON' && ctx.codeLabelOf('sql') === 'SQL' && ctx.codeLabelOf('bat') === 'CMD' && ctx.codeLabelOf('sh') === 'Bash', '');
check('label override wins', ctx.codeLabelOf('cmd', '终端命令') === '终端命令' && ctx.codeLabelOf('', '自定义') === '自定义', '');
check('unknown language upper / empty text', ctx.codeLabelOf('rust') === 'RUST' && ctx.codeLabelOf('plaintext') === 'text' && ctx.codeLabelOf('') === 'text', '');
h = ctx.mdToHtml('```cmd\n```', ID);
check('empty code block disabled', h.includes('data-empty="1"') && h.includes('aria-disabled="true"') && h.includes('<code class="language-cmd"></code>'), h);
check('python-repl label Python', ctx.mdToHtml('```python-repl\n>>> 1+1\n2\n```', ID).includes('<code class="language-python-repl">&gt;&gt;&gt; 1+1\n2</code>'), '');
check('lang attr sanitized', ctx.mdToHtml('```<b>x\n1\n```', ID).includes('data-language="plaintext"') && !ctx.mdToHtml('```<b>x\n1\n```', ID).includes('data-language="<'), '');
/* v0.18.0 图片属性注释行（gx-img w/h/a/s）→ 读模式同样还原宽高 / 对齐 / 样式 / 链接 */
h = ctx.mdToHtml('<!--gx-img w=480 h=300 a=left s=round-->\n![主图](附件/assets/a.png)', ID);
check('img meta w/h', h.includes('alt="主图" style="width:480px;height:300px;max-width:100%" loading="lazy"'), h);
check('img meta align+style', h.includes('<figure class="md-media md-figure fig-st-round" style="text-align:left" data-fig-style="round"><img '), h);
check('plain img keeps exact old html', ctx.mdToHtml('![主图](附件/assets/a.png)', ID) === '<figure class="md-media md-figure"><img src="' + imgA + '" alt="主图" loading="lazy" decoding="async"></figure>', '');
h = ctx.mdToHtml('<!--gx-img a=right s=shadow-->\n[![外链图](附件/assets/b.webp)](https://x.test/p.html)', ID);
check('img meta with link', h.includes('<figure class="md-media md-figure fig-st-shadow" style="text-align:right" data-fig-style="shadow"><a href="https://x.test/p.html" target="_blank" rel="noopener noreferrer"><img src="' + imgB + '" alt="外链图"'), h);
h = ctx.mdToHtml('<!--gx-img w=99999 a=center s=<b>-->\n![图](附件/assets/a.png)', ID);
check('img meta out of range ignored', !h.includes('width:99999') && !h.includes('fig-st-') && !h.includes('style="text-align'), h);
h = ctx.mdToHtml('<!--gx-img w=100 onload=x-->\n![图](附件/assets/a.png)\n\n<!--gx-img w=120-->\n\n中间一段文字\n\n![图](附件/assets/a.png)', ID);
check('img meta only next image, no injection', !h.includes('onload') && (h.match(/style="width:/g) || []).length === 1 && !ctx.mdToHtml('<!--gx-img w=120-->', ID).includes('gx-img'), h);
/* v0.18.0 彩色文本框（gx-box）：一对独立注释行包裹普通 Markdown → div.gx-box，底色取注释里的 #RRGGBB */
h = ctx.mdToHtml('<!--gx-box #eaf6e3-->\n**重点** 内容\n- 项一\n- 项二\n<!--/gx-box-->', ID);
check('gx-box wrapper', h === '<div class="gx-box" data-box-color="#EAF6E3" style="background-color:#EAF6E3"><p><strong>重点</strong> 内容</p>\n<ul><li>项一</li><li>项二</li></ul></div>', h);
h = ctx.mdToHtml('前文\n\n<!--gx-box #FDECEC-->\n<!--/gx-box-->\n\n后文', ID);
check('gx-box empty + around paragraphs', h === '<p>前文</p>\n<div class="gx-box" data-box-color="#FDECEC" style="background-color:#FDECEC"><p><br></p></div>\n<p>后文</p>', h);
h = ctx.mdToHtml('<!--gx-box #E8F2FC-->\n> 引用一行\n<!--/gx-box-->', ID);
check('gx-box quote inside', h.includes('<div class="gx-box" data-box-color="#E8F2FC"') && h.includes('<blockquote><p>引用一行</p></blockquote></div>'), h);
h = ctx.mdToHtml('<!--gx-box #12345678-->\n正文\n<!--/gx-box-->', ID);
check('gx-box bad color treated as plain text (no box)', !h.includes('class="gx-box"') && h.includes('正文'), h);
h = ctx.mdToHtml('<!--gx-box #EAF6E3-->\n正文没有闭合\n', ID);
check('gx-box unclosed no box, text kept', !h.includes('class="gx-box"') && h.includes('正文没有闭合'), h);
h = ctx.mdToHtml('<!--gx-box #EAF6E3-->\n<script>alert(1)</script>\n<!--/gx-box-->', ID);
check('gx-box inner html escaped', h.includes('<div class="gx-box"') && !h.includes('<script>alert(1)</script>') && h.includes('&lt;script&gt;'), h);
console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
