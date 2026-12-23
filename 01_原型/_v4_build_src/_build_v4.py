# -*- coding: utf-8 -*-
"""把 v3.0 原型 + v3.1~v3.4 增补模块合成为 v4.0（单文件 HTML，零外部依赖）。"""
import io, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC = os.path.join(ROOT, '归墟', '01_原型', '归墟·本地知识库_界面原型_v3.0.html')
DST = os.path.join(ROOT, '归墟', '01_原型', '归墟·本地知识库_界面原型_v4.0.html')

HERE = os.path.dirname(os.path.abspath(__file__))

def rd(p):
    return io.open(os.path.join(HERE, p), encoding='utf-8').read()

s = io.open(SRC, encoding='utf-8').read()
css = rd('_v4.css')
modals = rd('_v4_modals.html')
js = '\n'.join(rd('_v4_%s.js' % k) for k in 'abcdef')

def rep(old, new, must=True, cnt=1):
    global s
    if old not in s:
        if must:
            raise SystemExit('MISSING: ' + repr(old[:100]))
        return
    s = s.replace(old, new, cnt)

# 1) 标题与版本
rep('<title>归墟 · 本地知识库 — 界面原型 v3.0（高级灰白 · 隐形设计）</title>',
    '<title>归墟 · 本地知识库 — 界面原型 v4.0（v3.1 标签图谱 + v3.2 总结页 + v3.3 智能分析 + v3.4 白名单/库级出站）</title>')
rep('<div class="brand-sub">本地知识库 · 界面原型 v3.0</div>',
    '<div class="brand-sub">本地知识库 · 界面原型 v4.0</div>')

# 2) 搜索框：加【智能分析】与返回按钮
old_search = '''      <div class="gsearch">
        <svg class="ic"><use href="#i-search"/></svg>
        <input id="gsearch" type="text" autocomplete="off" spellcheck="false" placeholder="搜索标题、正文或标签…  试试  #精修  或  提示词">
        <button class="gclear" id="gclear" hidden title="清空搜索"><svg class="ic"><use href="#i-close"/></svg></button>
        <span class="kbd">Ctrl K</span>
      </div>'''
new_search = '''      <div class="gsearch" id="gsearchBox">
        <svg class="ic"><use href="#i-search"/></svg>
        <input id="gsearch" type="text" autocomplete="off" spellcheck="false" placeholder="搜索标题、正文或标签…  试试  #精修  或  提示词">
        <button class="gclear" id="gclear" hidden title="清空搜索"><svg class="ic"><use href="#i-close"/></svg></button>
        <button class="ai-btn" id="btnAi" disabled title="请先输入要分析的问题"><svg class="ic"><use href="#i-sparkle"/></svg><span class="ai-btn-tx">智能分析</span></button>
        <button class="ai-back" id="btnAiBack" hidden title="返回搜索（Esc）">← 返回搜索</button>
        <span class="kbd" id="gsearchKbd">Ctrl K</span>
      </div>'''
rep(old_search, new_search)

# 3) 顶栏：库切换器 + 本地状态 chip 加 id
old_chip = '''      <span class="local-chip" title="所有数据保存在本机，不联网、不上传"><i class="dot-ok"></i><span class="lc-tx">本地模式 · 无云端</span></span>'''
new_chip = '''      <div class="lib-switch" id="libSwitch"></div>
      <span class="local-chip" id="localChip" title="所有数据保存在本机，不联网、不上传"><i class="dot-ok"></i><span class="lc-tx">本地模式 · 无云端</span></span>'''
rep(old_chip, new_chip)

# 4) 敏感库横幅
rep('''  </header>

  <div class="workspace" id="workspace">''',
    '''  </header>

  <div class="lib-banner" id="libBanner" hidden></div>

  <div class="workspace" id="workspace">''')

# 5) 智能分析页骨架
rep('''    <!-- keyword graph page -->
    <section class="graph-wrap" id="graphWrap"></section>
  </div>''',
    '''    <!-- keyword graph page -->
    <section class="graph-wrap" id="graphWrap"></section>

    <!-- smart analysis page (v3.3) -->
    <section class="ai-wrap" id="aiWrap" hidden></section>
  </div>''')

# 6) 批量操作条
rep('''      <div class="list-scroll" id="listScroll"></div>
      <div class="list-foot" id="listFoot"></div>''',
    '''      <div class="list-scroll" id="listScroll"></div>
      <div class="batch-bar" id="batchBar" hidden></div>
      <div class="list-foot" id="listFoot"></div>''')

# 7) 新增弹窗
rep('<div class="backdrop" id="backdrop" hidden>',
    '<div class="backdrop" id="backdrop" hidden>\n' + modals)

# 8) 设置：插入扩展挂载点 + 改写“数据与隐私”
old_priv = '''      <div class="set-sec">
        <h4>数据与隐私</h4>
        <div class="set-row">
          <div class="txt"><div class="t">出站网络请求</div><div class="d">关闭 · 仅在你点击“抓取网页”时才联网读取该页面，其余全程离线</div></div>
          <span class="local-chip"><i class="dot-ok"></i>离线可用</span>
        </div>
      </div>'''
new_priv = '''      <div id="setExtraMount"></div>
      <div class="set-sec">
        <h4>数据与隐私</h4>
        <div class="set-row">
          <div class="txt"><div class="t">出站网络请求</div><div class="d">默认关闭 · 仅在显式开启外部引擎（DeepSeek 智能分析 / 总结页 E2 / 网页抓取）并经你确认后才出站；<b>敏感库永不出站</b>；全软件唯一出站口 <code>egress.gateway</code></div></div>
          <span class="local-chip"><i class="dot-ok"></i>默认离线</span>
        </div>
        <div class="set-row">
          <div class="txt"><div class="t">出站台账 · 拦截记录</div><div class="d">每次实际出站与每次拒绝都留痕；台账只记规模、目的主机与条目 / 白名单 ID，不记正文与密钥</div></div>
          <button class="btn btn-ghost sm" data-action="egress-open">查看台账</button>
        </div>
      </div>'''
rep(old_priv, new_priv)

# 9) CSS 追加
rep('</style>', '\n' + css + '\n</style>')

# 10) JS：基础补丁
rep('const activeItems = () => ITEMS.filter(i => !i.deletedAt);',
    "const activeItems = () => ITEMS.filter(i => !i.deletedAt && (i.lib || 'lib_ds') === state.library);")
rep("const GRAPH_SCOPE_TXT = { all: '标题 + 正文 + 标签', title: '仅标题', tag: '仅标签' };",
    "const GRAPH_SCOPE_TXT = { all: '标题 + 正文 + 标签', title: '仅标题', tag_incl: '仅标签 · 含子标签', tag_self: '仅标签 · 仅自身', tag: '仅标签' };")
rep("const line = graphSvgEl('line', { class: 'gedge', x1:",
    "const line = graphSvgEl('line', { class: 'gedge' + (ed.dashed ? ' dashed' : ''), x1:")
rep('let idCounter = 12;', 'let idCounter = 30;')

# 10.5) 统一操作日志：补齐 v4 新增动作的中文徽标
rep("""  integrity_alert: { label: '完整性告警', cls: 'delete' }, log_anchor_mismatch: { label: '日志锚点异常', cls: 'delete' }, error: { label: '错误', cls: 'delete' }
};""",
"""  integrity_alert: { label: '完整性告警', cls: 'delete' }, log_anchor_mismatch: { label: '日志锚点异常', cls: 'delete' }, error: { label: '错误', cls: 'delete' },
  whitelist_mark: { label: '加入白名单', cls: 'modify' }, whitelist_reconfirm: { label: '重新确认白名单', cls: 'modify' },
  whitelist_unmark: { label: '移出白名单', cls: 'delete' }, whitelist_batch_mark: { label: '批量标记白名单', cls: 'modify' },
  summary_generate: { label: '生成总结页', cls: 'create' }, summary_edit: { label: '编辑总结页', cls: 'modify' },
  summary_confirm: { label: '确认总结页', cls: 'modify' }, summary_restore: { label: '撤回总结确认', cls: 'modify' },
  summary_remove: { label: '移除总结页', cls: 'delete' }, summary_batch_finish: { label: '批量回填总结页', cls: 'create' },
  summary_cite_open: { label: '总结页查看引用', cls: 'read' },
  ai_config_save: { label: '保存 AI 配置', cls: 'modify' }, ai_config_test: { label: '测试 AI 连接', cls: 'read' },
  ai_key_set: { label: '设置 API 密钥', cls: 'modify' }, ai_analysis_start: { label: '开始智能分析', cls: 'create' },
  ai_analysis_done: { label: '智能分析完成', cls: 'create' }, ai_analysis_cancel: { label: '取消智能分析', cls: 'delete' },
  ai_analysis_followup: { label: '智能分析追问', cls: 'create' }, ai_citation_open: { label: '智能分析查看引用', cls: 'read' },
  ai_analysis_save_item: { label: '分析结果存为条目', cls: 'create' }, ai_analysis_export: { label: '导出分析结果', cls: 'export' },
  library_switch: { label: '切换资料库', cls: 'read' }, library_egress_change: { label: '变更库出站策略', cls: 'modify' },
  egress_blocked: { label: '出站被拦截', cls: 'delete' }, graph_export: { label: '导出图谱', cls: 'export' },
  graph_tag_new: { label: '新建标签', cls: 'create' }, graph_tag_alias: { label: '标签别名命中', cls: 'read' }
};""")

# 11) JS 模块插入 + 调用 initV4
old_tail = "init();\n</script>"
rep(old_tail, js + "\n\ninit();\ninitV4();\n</script>")

io.open(DST, 'w', encoding='utf-8', newline='\n').write(s)
print('written', DST, len(s), 'bytes', s.count('\n') + 1, 'lines')
