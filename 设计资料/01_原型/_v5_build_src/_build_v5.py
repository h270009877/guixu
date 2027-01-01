# -*- coding: utf-8 -*-
"""v5.0 构建：在 v4.0 原型 HTML 上叠加新皮肤（_v5.css + 多个 v5 逻辑脚本）。

用法：python _build_v5.py
输入：01_原型/归墟·本地知识库_界面原型_v4.0.html、_v5*.css、_v5*.js、_v5_logo.png
输出：01_原型/归墟·本地知识库_界面原型_v5.0.html（单文件、零外部依赖）
"""
import base64
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
OUT_NAME = '归墟·本地知识库_界面原型_v5.0.html'
BASE_NAME = '归墟·本地知识库_界面原型_v4.0.html'

# 样式拼接顺序：_v5.css（皮肤）→ 布局与交互 → 白名单=受软件保护 → 智能分析占位池
CSS_PARTS = ('_v5.css', '_v5_layout.css', '_v5_protect.css', '_v5_aipool.css')

# 拼接顺序即覆盖顺序：后加载者覆盖同名函数（在 init 之前执行）
JS_PARTS = ('_v5.js', '_v5_note.js', '_v5_imp.js', '_v5_rich.js', '_v5_sec.js')

# init 之后执行（与布局调整草图 v4 的独立 <script> 等价）：
# 布局与交互（页面标签/多选框/分类入口）、白名单=受软件保护、智能分析占位池
TAIL_PARTS = ('_v5_layout.js', '_v5_protect.js', '_v5_aipool.js')

TITLE_OLD = '<title>归墟 · 本地知识库 — 界面原型 v4.0（v3.1 标签图谱 + v3.2 总结页 + v3.3 智能分析 + v3.4 白名单/库级出站）</title>'
TITLE_NEW = '<title>归墟 · 本地知识库 — 界面原型 v5.0（白色高级风 · 工作台 + 全部知识 + 图谱 + 智能分析 + 白名单）</title>'
AI_ANCHOR = '<section class="ai-wrap" id="aiWrap" hidden></section>'
HOME_BLOCK = ('\n\n    <!-- 工作台（v5.0 新增首页） -->\n    <section class="home-wrap" id="homeWrap"></section>'
              '\n\n    <!-- 图文知识笔记（外链 + 指令 → 多页图文笔记） -->\n'
              '    <section class="note-wrap" id="noteWrap"></section>')
NOTE_BLOCK = ('\n\n    <!-- 图文知识笔记（外链 + 指令 → 多页图文笔记） -->\n'
              '    <section class="note-wrap" id="noteWrap"></section>')
TAIL_OLD = 'init();\ninitV4();\n</script>'
TAIL_NEW = ('/* init calls moved to end (v5) */\n\n/* ═══ v5.0 skin logic ═══ */\n%s\n\n'
            'init();\ninitV4();\ninitV5();\n\n'
            '/* ═══ v5.0 layout / whitelist-protect / ai-pool (after init) ═══ */\n%s\n</script>')


def read_text(path):
    with io.open(path, encoding='utf-8') as f:
        return f.read()


def write_text(path, text):
    """原子写出：先写临时文件再替换，避免中断留下半成品。"""
    tmp = path + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_css():
    parts = []
    for name in CSS_PARTS:
        p = os.path.join(HERE, name)
        if not os.path.isfile(p):
            raise SystemExit('缺少样式：' + p)
        parts.append('/* ── ' + name + ' ── */\n' + read_text(p))
    return '\n\n'.join(parts)


def load_js(names=JS_PARTS):
    parts = []
    for name in names:
        p = os.path.join(HERE, name)
        if not os.path.isfile(p):
            raise SystemExit('缺少脚本：' + p)
        parts.append(read_text(p))
    js = '\n\n'.join(parts)
    logo = os.path.join(HERE, '_v5_logo.png')
    if os.path.isfile(logo) and '__V5_LOGO__' in js:
        with open(logo, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode('ascii')
        js = js.replace('__V5_LOGO__', 'data:image/png;base64,' + b64)
    return js


def inject_home(s):
    if 'id="homeWrap"' in s:
        if 'id="noteWrap"' not in s:
            s = s.replace('<section class="home-wrap" id="homeWrap"></section>',
                          '<section class="home-wrap" id="homeWrap"></section>' + NOTE_BLOCK, 1)
        return s
    if AI_ANCHOR not in s:
        raise SystemExit('未找到工作台插入锚点：' + AI_ANCHOR)
    return s.replace(AI_ANCHOR, AI_ANCHOR + HOME_BLOCK, 1)


def main():
    src = read_text(os.path.join(PROTO, BASE_NAME))
    css = load_css()
    js = load_js(JS_PARTS)
    tail_js = load_js(TAIL_PARTS)
    s = src

    # 1) 标题 / 副标题
    s = s.replace(TITLE_OLD, TITLE_NEW)
    s = s.replace('本地知识库 · 界面原型 v4.0', '本地知识库 · 界面原型 v5.0')

    # 2) 工作台与图文笔记容器
    s = inject_home(s)

    # 3) 样式：插在最后一个 </style> 之前
    idx = s.rfind('</style>')
    if idx < 0:
        raise SystemExit('未找到 </style>')
    s = s[:idx] + '\n/* ═══ v5.0 skin ═══ */\n' + css + '\n' + s[idx:]

    # 4) 脚本：初始化调用挪到 v5 代码之后，避免访问尚未声明的 const V5（TDZ）；
    #    布局/白名单受保护/智能分析占位池的覆盖脚本放在 initV5 之后执行
    if TAIL_OLD not in s:
        raise SystemExit('未找到初始化尾部锚点：init(); initV4();')
    s = s.replace(TAIL_OLD, TAIL_NEW % (js, tail_js), 1)

    out = os.path.join(PROTO, OUT_NAME)
    write_text(out, s)
    print('written %s  %d chars  %d lines' % (out, len(s), s.count('\n') + 1))


if __name__ == '__main__':
    sys.exit(main())
