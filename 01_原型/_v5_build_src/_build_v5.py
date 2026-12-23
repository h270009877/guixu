# -*- coding: utf-8 -*-
"""v5.0 构建：在 v4.0 原型 HTML 上叠加新皮肤（_v5.css + _v5.js + 工作台容器）。"""
import io, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # 归墟/
PROTO = os.path.dirname(HERE)                  # 归墟/01_原型/

def rd(p):
    return io.open(p, encoding='utf-8').read()

src = rd(os.path.join(PROTO, '归墟·本地知识库_界面原型_v4.0.html'))
css = rd(os.path.join(HERE, '_v5.css'))
js = rd(os.path.join(HERE, '_v5.js'))
js_note = rd(os.path.join(HERE, '_v5_note.js'))
js_imp = rd(os.path.join(HERE, '_v5_imp.js'))
js_rich = rd(os.path.join(HERE, '_v5_rich.js'))
js_sec = rd(os.path.join(HERE, '_v5_sec.js'))
js = js + '\n\n' + js_note + '\n\n' + js_imp + '\n\n' + js_rich + '\n\n' + js_sec

# 2.5) LOGO：把 _v5_logo.png 以 data URI 内联（单文件原型保持零外部依赖）
import base64
_logo = os.path.join(HERE, '_v5_logo.png')
if os.path.exists(_logo) and '__V5_LOGO__' in js:
    _b64 = base64.b64encode(open(_logo, 'rb').read()).decode('ascii')
    js = js.replace('__V5_LOGO__', 'data:image/png;base64,' + _b64)

s = src

# 1) 标题 / 副标题
s = s.replace('<title>归墟 · 本地知识库 — 界面原型 v4.0（v3.1 标签图谱 + v3.2 总结页 + v3.3 智能分析 + v3.4 白名单/库级出站）</title>',
              '<title>归墟 · 本地知识库 — 界面原型 v5.0（白色高级风 · 工作台 + 全部知识 + 图谱 + 智能分析 + 白名单）</title>')
s = s.replace('<div class="brand-sub">本地知识库 · 界面原型 v4.0</div>', '<div class="brand-sub">本地知识库 · 界面原型 v5.0</div>')
s = s.replace('本地知识库 · 界面原型 v4.0', '本地知识库 · 界面原型 v5.0')

# 2) 工作台容器：插在 ai-wrap 之后
anchor = '<section class="ai-wrap" id="aiWrap" hidden></section>'
assert anchor in s, 'aiWrap anchor missing'
if 'id="homeWrap"' not in s:
    s = s.replace(anchor, anchor + '\n\n    <!-- 工作台（v5.0 新增首页） -->\n    <section class="home-wrap" id="homeWrap"></section>\n\n    <!-- 图文知识笔记（外链 + 指令 → 多页图文笔记） -->\n    <section class="note-wrap" id="noteWrap"></section>', 1)
elif 'id="noteWrap"' not in s:
    s = s.replace('<section class="home-wrap" id="homeWrap"></section>', '<section class="home-wrap" id="homeWrap"></section>\n\n    <!-- 图文知识笔记（外链 + 指令 → 多页图文笔记） -->\n    <section class="note-wrap" id="noteWrap"></section>', 1)

# 3) 样式：插在最后一个 </style> 前
idx = s.rfind('</style>')
assert idx > 0
s = s[:idx] + '\n/* ═══ v5.0 skin ═══ */\n' + css + '\n' + s[idx:]

# 4) 脚本：插在 init(); initV4(); 之后
tail = 'init();\ninitV4();\n</script>'
assert tail in s, 'tail anchor missing'
# 注意：v5 的 const V5 在文件尾部，若先调用 init() 会触发 TDZ，故把三处 init 都挪到 v5 代码之后
s = s.replace(tail, '/* init calls moved to end (v5) */\n\n/* ═══ v5.0 skin logic ═══ */\n' + js + '\n\ninit();\ninitV4();\ninitV5();\n</script>', 1)

out = os.path.join(PROTO, '归墟·本地知识库_界面原型_v5.0.html')
io.open(out, 'w', encoding='utf-8', newline='\n').write(s)
print('written', out, len(s), 'chars', s.count('\n') + 1, 'lines')
