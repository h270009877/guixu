const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(require('path').join(__dirname, '..', 'web', 'app.js'), 'utf8');
const a = src.indexOf('/* ---------- 详情：Markdown 渲染（本地附件离线展示）');
const b = src.indexOf('const SUM_ST = { draft:');
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(src.match(/function esc\(s\) \{[\s\S]*?\n\}/)[0], ctx);
vm.runInContext(src.slice(a, b), ctx);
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
/* v0.13.9：采集自动写入正文开头的「来源…站点…抓取时间…」引用块不再渲染；普通引用不受影响 */
h = ctx.mdToHtml('> 来源：https://docs.python.org/zh-cn/3/tutorial/introduction.html  \n> 站点：Python documentation · 抓取时间：2026-12-25T02:55:55+08:00  \n\n# 3. Python 速览\n\n> 普通引用', ID);
check('source meta quote hidden', !h.includes('抓取时间') && !h.includes('来源：') && h.includes('<h2>3. Python 速览</h2>'), h);
check('normal quote kept', h.includes('<blockquote><p>普通引用</p></blockquote>'), h);
console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
