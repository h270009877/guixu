# 归墟 · 本地知识库

> 个人本地知识库软件。策划阶段已收口（全部 162 条决策已定，见 `00_策划与规范/归墟知识库_决策记录_v1.0.md`）。
> 画板：架构图 / 流程图 / 自由布局（2026-12-26，v0.19.0）：**新增「画板」办公类型（标准 `.drawio` 原件）** —— 后端 `office_board.py` 读写未压缩 draw.io XML（`mxfile host="Guixu"`、`compressed="false"`、节点 / 连线 / 折点 / 自由端点 / 样式 / 标签；兼容读取压缩 diagram 与 `<object>/<UserObject>` 包装），`office_common / office_service / office_blocks` 接入类型注册、模型净化、预览摘要、正文办公块与磁盘原件；前端 `office-board.js` 纯 SVG 编辑器：三套模板（三层架构图 / 审批流程图 / 自由布局便签）、11 种节点（含容器分组）、4 端口连线（正交折线 / 直线 / 曲线、标签、双端箭头、折点）、四角缩放手柄、20 格吸附、容器拖动带动子节点、框选 / 多选、撤销重做、快捷键、双击节点 / 连线标签原位编辑、右侧属性面板（节点 / 连线 / 混合 / 画布）、缩放平移 / 适应画布、导出 SVG 与 2× PNG；首页「＋」八类新建 + 正文「＋插入 → 画板」新建画板块（嵌入蓝工具栏），锁定条目只读打开（可看可导出不可编辑）。`index.html` 升 `0.19.0`；`test_office_board_v019.py` 69 项 + `test_board_geom.js` 45 项；无头 Chrome 实测 53 项全过（`验收截图_v0.19.0/` 25 张 + `验收结果_v0.19.0.json`）。
> 上一版：思维导图节点能力补齐（2026-12-26，v0.18.0）：**把「备注 / 链接 → 标记图标 → 多节点概要 → 节点 / 分支样式」做透** —— 选中节点浮出白底圆角操作条（子节点 / 同级 / 父节点 / 编辑 / 删除 + 备注 / 链接 / 标记 / 概要 / 样式，已设置的项带小绿点），备注（多行 ≤4000 字）、链接（仅 http/https ≤2048 字，节点上出现图标可点开）、标记图标（内置 61 个分 4 组、同组互斥最多 12 个）、概要（单节点 / 按住 Ctrl 多选同级节点生成多节点概要，文字可改可删）、节点 / 分支样式（形状、填充色、文字色、边框色 / 粗细 / 线型、分支连线色 / 线型、加粗斜体下划线、恢复默认）；全部写入归墟模型并随 `.xmind` 往返保真（标准 `href / notes / markers / style / summaries` + `metadata.json` 的 `guxuMind.ext`）；新增工具栏「复制大纲 / 导出大纲」Markdown；顺带新增正文彩色文本框（`<!--gx-box #RRGGBB-->`）与「＋插入 → 思维导图」正文内新建导图块入口。`index.html` 升 `0.18.0`；`office_mind.py` 重写净化 / 映射，无头 Chrome 实测 63 项全过（`验收截图_v0.18.0/` 26 张 + `验收结果_v0.18.0.json`）。
> 图片工具栏升级（2026-12-26，v0.17.0）：**语雀风图片悬浮工具条 + 工具栏去重 + 图片上限 100 MB + 「描述」原位编辑框** —— 选中图片后图片上方居中浮出白底圆角条（裁剪 · 旋转 · 宽高 | 链接 · 描述 | 对齐 · 样式 · 更多）；工具栏删重复的表格 / 图片 / 分隔线 / 代码区按钮，统一进「＋ 插入」；图片上限 2 MB → 100 MB；点「描述」改为图片下方居中编辑框（灰色占位「添加图片描述」）。`index.html` 升 `0.17.0`；无头 Chrome 35 项全过，截图 `验收截图_v0.17.0/` 10 张。
> 界面修复（2026-12-26，v0.16.1）：**修复「信息区 · 保密级别」整块参数排版错乱** —— v0.14.1 把信息区包进 `#detailInfo` 后，该行样式 `.detail-inner > .sec-row`（直接子元素选择器）匹配不到，横排布局丢失，盾牌图标 / 「保密级别 + 徽标」/ 说明 / 四个级别按钮竖着堆在一起；现改为后代选择器 `.detail-inner .sec-row`，恢复「图标在左 · 标题徽标与说明居中 · 公开/内部/私密/机密 四按钮靠右」一行横排（窄屏按钮整组折到下一行不溢出）。`index.html` 版本升 `0.16.1`；`test_workspace_v016.py` 加 1 条静态回归；无头 Chrome 实测 11 项全过，截图 `验收截图_v0.16.1/` 4 张。
> 界面修正与体验增强（2026-12-26，v0.16.0）：**按《归墟对比语雀与功能追加复述模板》7 项全做 + 1 项暂缓** —— ① 总结引用小标签（`c01/c02`）点击回跳正文同名小节并黄底高亮 2.6 秒；② 菜单「快捷键」只读浮层，按 5 组列真实可用键位；③ 统一「＋ 插入 ⌄」下拉（表格 / 图片 / 分隔线 / 代码块，与旧按钮走同一批命令），空段落输入 `/` 唤出 8 项斜杠菜单（↑↓ / Enter / Esc）；④ 正文粘贴 / 拖入图片（沿用 ≤ 2 MB 与 data URL 类型校验，非图片拦下提示）；⑤ 本机收藏 / 置顶（`localStorage.gx_fav_v1_<库>`，按库分开，不联网不改后台）；⑥ 页内查找 Ctrl+F（仅焦点在详情区域时接管，只扫当前页签、CSS Highlights 全部标黄、Enter / Shift+Enter / Esc）；⑦ 高亮（`<mark>`，Ctrl+Shift+H）/ 清除格式 / 格式刷（仅做 Markdown 能往返的行内格式）。工具栏按钮变多后改为自动换行（1440 宽两行全部可见，不再裁掉「代码区 / ＋插入 / 引用」）。`index.html` 与 8 套测试升 0.16.0；新增 `test_workspace_v016.py` 32 项；全量 19 套 Python 1398 项 + 渲染 / 差异 45 项 + 无头 Chrome 62 项全过 + 截图 `验收截图_v0.16.0/` 12 张。详见下文「对照语雀的体验补充（v0.16.0）」。
> 界面修正（2026-12-26，v0.15.0）：**按顺序补齐 P0-1 / P0-2 / P0-3 / P1-1 四项** —— ① **P0-1 安全闸门**：正文蓝工具栏「菜单 ▾ → 复制为 AI 上下文」统一读服务端 `export_blocked / export_blocked_reason`，受保护白名单 / 敏感库条目直接弹中文拒绝提示、不写剪贴板；编辑中未保存时改读 `BodyEdit.getMarkdown()` 并提示「已复制 AI 上下文（编辑中内容，尚未保存）」。② **P0-2 切库拦截 + 保存冲突三选一 + aria-live**：`#libSelect` 切库前若正文有未保存修改 → 三选一（继续编辑不切库、下拉框恢复原库 / 放弃修改 / 保存并切换知识库）；保存遇 409 `version_conflict` → `conflictBox` 三选一（继续编辑 / 复制我的修改 / 重新加载最新（放弃我的修改）），选「重新加载最新」经 `reloadLatestItem(id, after)` 重拉后仍继续原动作（打开 / 切库）；`#beState`、`#oeState`、`#oeTailState` 补 `role="status" aria-live="polite" aria-atomic="true"`。③ **P0-3 请求令牌防串条**：`state.reqSeq` + `reqToken / reqStale / invalidateDetailRequests` 覆盖打开条目、总结、相似、日志、版本列表 5 类在途请求，切库 / 切条目后旧响应一律丢弃。④ **P1-1 版本历史**：新增 `app/server/services/versions.py` + 3 个接口（`GET /items/{id}/versions`、`GET /items/{id}/versions/{n}`、`POST /items/{id}/versions/{n}/restore`），恢复 = 旧快照正文存为新版本（旧快照不删、元数据不变、写 `version_restore` 事件）；前端版本页签渲染列表 / 懒加载查看 / LCS 行级差异对比 / 确认恢复，接口不可用时回退原静态「当前版本」页。`index.html` 与 8 套测试升 0.15.0；新增 `test_workspace_v015.py` 42 项 + `test_workspace_diff.js` 8 项；无头 Chrome 实测 35 项全过 + 截图 `验收截图_v0.15.0/` 01–15。详见下文「安全闸门 · 切库守卫 · 请求令牌 · 历史版本（v0.15.0）」。
> 上一版（v0.14.1）：**折叠 / 展开信息区的按钮从页签栏右端移到标题后面（标题行最右端），折叠只收起信息区、不再收起标题（用户一张批注截图：红框圈住标题，右侧红框「将按钮放在标题后面 折叠信息区不包含标题，信息区」，红色箭头从原「折叠信息区」按钮指向标题右侧）** —— `renderDetail` 把标题包进 `.doc-title-row`（`h1#docTitle` + `#btnInfoFold.tabs-fold`，`aria-controls="detailInfo"`），`#detailTabs` 只留五个页签；标题以下全部内容包进 `#detailInfo`（`.detail-info`），`#detail.info-folded` 只隐藏 `#detailInfo`，标题与按钮始终保留；`app.css` 折叠段改为标题行样式（flex、按钮垂直对齐标题第一行、仍为胶囊圆角 26px / 浅绿折叠态 / 箭头翻转）。`test_item_ops.py` 断言同步（102 项不变）；无头 Chrome 实测 28 项全过 + 截图 `验收截图_v0.14.1/` 01–04。详见下文「折叠按钮移到标题后面（v0.14.1）」。
> 上一版（v0.14.0）：**正文蓝工具栏新增「代码区 ⌄」菜单，按规格 v1.1 实现代码区 / 代码块（Code Block）（用户一张批注截图：红框「代码区」画在「分隔线」与「保存」之间）** —— 工具栏「分隔线」后新增 `#beCodeBtn.tb-code-btn`（下拉 `#beCodePop.code-pop`：包裹选区为代码区 / 插入代码区 / 取消代码区 + 语言胶囊 text · CMD · PowerShell · Bash · Python · JSON · SQL，按光标与选区自动启用 / 置灰，记住上次语言）；`mdToHtml` 把 ```` ``` ```` 围栏渲染为 `.code-block[data-language]` 节点（标题栏高 36px 浅灰 `#F4F4F5`、左侧无衬线标签、右侧 28×28 复制按钮；正文 `<pre class="code-block__body"><code class="language-xxx">` 深色 `#1E1E1E`、`max-height:480px` 仅正文内部滚动，超长行横向滚动；空态占位「输入代码…」+ 复制禁用；深色主题变量），`BodyEdit` 新增 `code` 模块（`cbWrap / cbInsert / cbUnwrap / cbSetLang / cbCopyPlain / cbPasteCodeInfo / cbSync` 等）：部分选中拆 pre 块 + 新代码块 + post 块、跨块合并以 `\n` 衔接、继承 language；取消转 `<p>` + `<br>` 100% 保留文字并尽量保持光标原位；代码区内 Enter 换行 / Tab 两空格 / Shift+Tab 退两格 / 块首 Backspace 取消；粘贴 `<pre><code>` 识别为代码区（只取代码正文）、代码区内粘贴一律纯文本；标题栏 `contenteditable=false` + `user-select:none`，不进选区 / 复制 / Markdown（`editHtmlToMd` 只序列化围栏，正文含 ```` ``` ```` 时外层用四个反引号）；复制三级降级（Clipboard API → 隐藏 textarea `execCommand('copy')` → 提示「复制失败，请手动选择代码复制」），成功切对勾 1.5s + `aria-live` 播报。`test_body_workbench.py` 42 → 50 项、`test_md_render.js` 23 → 37 项，全量 18 套 1400 项 + 渲染 37 项全过。详见下文「代码区 / 代码块（v0.14.0）」。
> 上一版（v0.13.9）：**详情页签栏最右侧新增「折叠信息区 / 展开信息区」按钮，点击即可把上方信息区（标题、分类·主题·来源·字数、标签、存放位置、白名单、保密级别、一句话总结）整块收起或展开（用户一张批注截图：蓝框圈住上方信息区，红字「点击后可以折叠与展开上面的信息区」+ 箭头指向页签栏右端蓝框「展开/折叠信息区」）** —— `renderDetail` 在 `#detailTabs` 五个页签之后追加 `#btnInfoFold.tabs-fold`（`margin-left:auto` 贴右、胶囊圆角、箭头随状态翻转）；点击 `toggleInfoFold()` 给 `#detail` 切 `.info-folded`（`#detailHead` 隐藏、页签栏上移贴顶，按钮变浅绿并改为「展开信息区」）；折叠偏好存 `localStorage.gx_info_fold`，换条目 / 刷新页面后保持。
> 上一版（v0.13.8）：**网页采集条目正文顶部不再显示「来源 / 站点 / 抓取时间」灰底引用块；编辑区最外圈不再出现黑色框（用户一张批注截图：蓝叉划掉顶部灰底来源块，红字「编辑区不要最外的黑色选择状态，去除来源（上方灰底白字）不再显示」，蓝框「不要这种边界框」）** —— ① 来源块：`mdToHtml` 的引用块分支跳过采集自动写入的固定格式（`来源：` 开头 + `站点：` + `抓取时间：`，≤400 字），普通 `> 引用` 照常渲染；保存正文时该块随之从正文.md 去掉（来源信息仍保留在条目元数据 `source.url / site / captured_at`、详情头部「来源」与正文底部「来源链接」）。② 编辑区黑框：虽然 v0.13.5 已给 `#mdArticle` 挂 `.md-edit` 去掉 `:focus` 的 outline，但 `:focus-visible` 等其它聚焦状态或旧缓存仍可能画整圈外框；`app.css` 末尾新增强规则 `#mdArticle, #mdArticle:focus, #mdArticle:focus-visible, #mdArticle:focus-within, .md.md-edit, .md.md-edit:focus, .md.md-edit:focus-visible, .md.md-edit:focus-within{outline:none !important;border:0 !important;box-shadow:none !important}`，任何状态都不给编辑区画外框，点正文 = 直接落光标。`index.html` 与 8 套测试版本号升 0.13.8（强制刷新旧缓存资源）；`test_body_workbench.py` 41 → 42 项、`test_md_render.js` 21 → 23 项。记录见决策记录「v0.13.8 正文去来源块 + 编辑区无黑框」。
> 上一版（v0.13.7）：**独立办公文件「正文」里的文档底色改成白色，与中间工作区一致（用户批注截图：蓝箭头指向文档四周的灰色底，蓝字「底色为白色，与中间工作区颜色一致，不要特殊标示」）** —— 独立办公文件打开后编辑器嵌入正文（v0.13.4），文档编辑器原本沿用「灰色画布 + 白色纸张卡片（820px 居中、1px 边框、投影、54/70px 内边距）」样式，在白色工作区里像一张单独摆放的纸，四周露出一圈 `#F1F0EC` 灰色。`office.css` 末尾新增 v0.13.7 段：嵌入态 `.oe.is-embed` / `.oe-main` / `.doc-scroll` 全部改 `#fff`，`.doc-paper` 去掉 `max-width:820px` / 边框 / 圆角 / 投影 / 大内边距（只留左右各 6px 给正文块 `.db-in` 的 `margin:0 -6px` 负边距，避免横向滚动条）；`app.css` 里 `#tabBody.of-only .body-stage` 底色也由 `#FAF9F6` 改 `#fff`。全屏编辑器（非嵌入旧入口）纸张样式不变。纯样式改动（`office.css` / `app.css`），JS 与后端零改动；`index.html` 与 8 套测试版本号升 0.13.7；`test_body_workbench.py` 40 → 41 项。记录见决策记录「v0.13.7 文档正文底色与工作区一致」。
> 上一版（v0.13.6）：**扩展弹窗模块列表：标题下方小字改成「内容统计」+ 每个模块行加「瞄准」定位小图标（用户批注截图）** —— 批注 ①（蓝框圈住模块行标题下的小字，箭头指向右侧列表）：蓝字「标题下方小字显示内容统计：如：图2张，文字3333字，PDF1件，等」→ `modulesHtml` 每行标题下改为 `itemStats(it)` 统计：`图 N 张 · 文字 N 字 · PDF N 件`，并按模块类型补 `表格 N 行` / `共 N 项` / `链接 N 个` / `视频 / 音频 / 嵌入 N 个`；原始内容摘要（含「默认排除」）移到该行的悬停提示，不再直接显示。批注 ②（红框圈住模块行右侧，蓝字）：「每个标题后建议加个瞄准小图标，点击后，左侧页面自动跳到对应标题的位置，另外可以在页面对应位置外侧添加不断闪烁的蓝光来强调突出显示」→ 每行最右加 `.v5loc-btn`（瞄准镜 SVG，`data-loc=模块 id`），点它不切换采用 / 排除：`locateOnPage(mid)` 通过 `chrome.scripting.executeScript` 注入 `gxLocateModule(selector, title, summary)` → 平滑滚动到该元素（屏幕中间）→ 在元素外侧 8px 画一圈 1 秒一闪的蓝色光圈（`border 2px #2F7BFF` + `box-shadow` 呼吸动画 `gxLocBlink`）+ 左上角蓝色模块名标签，9 秒后自动消失；同名选择器命中多个元素（如很多段落都叫 `.translated`）时，按模块摘要里的文字 / 链接 / alt 在候选里挑对得上的那个，对不上才用第一个可见元素；页面里找不到时行内提示「页面上没有找到这个区域…」，被点的行与图标短暂变蓝。纯扩展改动（`popup.js` / `popup.css`），后端零改动；`index.html` 与 8 套测试版本号升 0.13.6；`test_plugin.py` 152 → 157 项。记录见决策记录「v0.13.6 插件模块行内容统计 + 瞄准定位闪烁蓝框」。
> 上一版（v0.13.5）：**正文「点哪改哪」两处修正 + 扩展弹窗底部按钮拆分（两张批注）** —— ① 用户批注截图（网页采集条目「原创餐饮品牌设计｜滇味美学直接拿捏」正文，蓝字：「错了，中间点击后是一个整体，无法直接编辑；我要的是：点击后像 WORD 一样想改哪里改哪里」）：根因是 v0.13.0 起 `BodyEdit.mount` 漏给 `#mdArticle` 挂 `.md-edit` 类，`.md.md-edit:focus{outline:none}` 不生效，点正文就出现 Chrome 默认 `:focus-visible` 整圈 2px 黑框（像整篇被选中成一个整体）；图片 `figure.md-figure` 是 `contenteditable=false` 死区，点图片既不移光标也不能换图。修复：`mount` 加 `md-edit` 类、`destroy` 移除 `md-edit` / `is-ro`（整篇黑框消失，光标色 / 选区色 / 表格最小列宽生效）；编辑态图片成为可选中的「图片对象」—— 点图片即选中（只框图片 `img`，绿色 2px 外框），浮条「替换图片 / 说明文字 / 删除」，选中后 Delete / Backspace 删图、Esc 取消、撤销/重做快照不保存高亮类；点正文左右留白 / 底部空白也能落光标（放到纵向最近一段末尾）。② 扩展弹窗「归墟 · 网页采集」未命中规则视图（红框圈住原二合一长按钮，蓝框两个按钮，红字「将长按钮拆分成两个功能两个按钮」，蓝字「取消勾选『同时保存为站点规则』→ 按钮变为『仅本次抓取（不存规则）』」）：底部改为「取消 | 保存规则 | 抓取入库」，取消勾选后右按钮变「仅本次抓取（不存规则）」；后端新增 `POST /api/v1/plugin/rules`（`plugin_capture.plugin_save_rule`，只存规则不抓取不入库，日志 `plugin_save_rule`），点「保存规则」后进入「站点规则已保存」回执（可直接点「抓取入库」按当前勾选采集，不再重复写规则）。`index.html` 与 8 套测试版本号升 0.13.5；`test_body_workbench.py` 37 → 40 项、`test_plugin.py` 140 → 152 项。记录见决策记录「v0.13.5 正文点哪改哪 + 插件保存规则拆分」。
> 上一版（v0.13.4）：**独立办公文件条目的「正文」就是编辑器本身 —— 打开文档就能像 Word 一样点哪改哪** —— 用户批注（红框圈住「文档 · Word (.docx)」卡片，蓝框圈住只读预览，蓝字：修改时要通点红框的「打开编辑器」才能编辑，这是错的；要的是直接在画面中编辑，像 Word 一样，点哪里直接修改，不要通过「打开编辑器」才能操作）。实现：`app.js` 的 `renderTabBody` 对 `it.office.editable` 的独立办公文件条目不再渲染 `#ofHero`「打开编辑器」卡片与只读 Markdown 预览（`ofHero` / `btnOpenOffice` 已删除），`#tabBody` 加 `.of-only` 只留 `#bodyStage` 编辑器舞台并自动进入嵌入编辑器（打开条目 / 从其它页签切回「正文」都会自动打开；`_officeFail` 标记失败避免死循环，失败时舞台给出提示可切页签或重开条目重试）。嵌入态右侧动作组对独立办公文件只显示「标题 · 状态 · 下载 · 保存」，**隐藏「关闭」按钮**（`office-core.js` `refreshTail` 对 `st.embed && !st.blockId` 设 `bk.hidden`，`O.close` 对该状态直接返回，Esc 也不再关闭）；从该页签离开（切页签 / 换条目）仍走 `closeEmbed` 三选一（文案「保存并离开 / 放弃修改 / 继续编辑」）。知识文档正文里的办公块卡片（「打开编辑」）与图文编辑模式不变。`index.html` 与 8 套测试版本号升 0.13.4；`test_body_workbench.py` 36 → 37 项。记录见决策记录「v0.13.4 独立办公文件正文即编辑器」。
> 上一版（v0.13.3）：**删除正文蓝工具栏右侧的「插入 ▾」** —— 用户批注（红叉标在「插入 ▾」上）「删除这个插入」。`body-edit.js` 移除 `#beInsDd`（`#beIns` 按钮 + `#beInsPop` 七类办公块下拉）及其只读禁用、点击与 `buildPops` 逻辑；`app.css` 移除 `.bb-btn.ins` 样式；图文工具栏右侧只剩「已保存 · 保存 · 菜单 ▾」。正文「菜单 ▾」（6 项）、图文编辑、嵌入编辑器（蓝栏换工具条 + `.oe-tail` 返回正文）、列表栏「＋」新建独立办公文件均不受影响。`app.js` 底层 `insertOfficeBlock` / `openNewFileModal(forItemId)` 代码保留但当前无 UI 入口（正文里不再能新增办公块，已有办公块卡片照常可打开编辑 / 下载 / 删除）；「新建知识文档」弹窗提示文案同步改为指向列表栏「＋」新建独立办公文件。`index.html` 与 8 套测试版本号升 0.13.3；`test_body_workbench.py` 断言改为「#beIns / #beInsPop / data-bk / .bb-btn.ins 不再存在」。记录见决策记录「v0.13.3 删除正文蓝工具栏「插入」按钮」。
> 上一版（v0.13.2）：**列表栏「＋」改为弹出菜单** —— 用户批注：原来点「＋」直接弹「新建知识文档」弹窗，改为与正文「插入到正文」同款的下拉菜单，**第一项就是「新建知识文档」**，其后是七类**独立办公文件**：文档（.docx）/ 表格（.xlsx）/ 图表（.xlsx）/ 画图（.pptx）/ 数据表（.xlsx）/ 思维导图（.xmind）/ PPT（.pptx）。选「新建知识文档」→ 原「新建知识文档」弹窗（创建并打开）；选任一办公文件 →「新建独立办公文件」弹窗（填标题 / 可填分类与主题）→ `POST /items/new-file` 在本库生成一条**独立办公文件条目**并直接打开嵌入编辑器。菜单固定定位跟随「＋」按钮、下方放不下自动向上展开，点空白 / Esc / 滚动自动收起。记录见决策记录「v0.13.2 列表栏 ＋ 弹出菜单」。
> 上一版（v0.13.1）：**正文资料区按比例显示** —— 用户批注：资料区与顶部（蓝工具栏下沿）距离为 **X**、左右两边空白各为 **3X**、中间为正文宽度（居中）；右侧「**大纲与附件**」区贴详情面板右缘、顶部与资料区对齐。实现：`--doc-x: clamp(20px, 2.2vw, 40px)`，`.md-main` 内边距 `顶部 X / 左右各 3X`，正文页签的 `.detail-body` 左右 36px 与 `#tabBody` 顶部 18px 归零（其余页签不变）；嵌入的办公编辑器舞台同样按 X / 3X / 3X 留白并在进入时对齐到蓝工具栏下方 X；右侧大纲栏吸顶位置与高度跟随吸顶栏（顶栏 + 页签 + 蓝工具栏 48px + X）。记录见决策记录「v0.13.1 正文资料区显示比例」。
> 上一版（v0.13.0）：**正文工作台** —— ① 详情面板不再 780px 居中，正文铺满整栏；② 页签栏固定在顶部（红框：上下浏览正文时一直在）；③ 页签正下方新增一条**固定的蓝工具栏**（蓝框）——打开什么正文就显示什么编辑工具：默认 / 初始是知识文档的**图文编辑模式**（撤销 / 重做 / 段落样式 / 加粗斜体下划线删除线 / 文字颜色 / 左中右对齐 / 项目符号 / 编号 / 引用 / 插入表格 / 插入图片 / 分隔线，右侧「保存」「插入 ▾」「菜单 ▾」），点正文里的办公块卡片或打开独立办公文件（如整张表格）时，蓝工具栏自动换成该编辑器自带的工具条（表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT / 文档），右侧变为「标题 · 已保存 · 下载 · 保存 · 返回正文」；④ 删除正文内旧插入条 `#ofIns`，改为蓝工具栏右侧「**插入 ▾**」下拉（＋ 文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT 七类）与「**菜单 ▾**」下拉（保存正文 / 撤销 / 重做 / 查看历史版本 / 复制为 AI 上下文 / 导出 Markdown 文件）；⑤ 图文编辑为所见即所得，保存回 Markdown 正文（`PATCH /items/{id}` 带 `expected_version`，同样受锁定 / 版本冲突保护），离开未保存时有「继续编辑 / 放弃修改 / 保存并离开」三选一。详见下文「正文工作台（v0.13.0）」。记录见决策记录「v0.13.0 正文工作台」。
> 上一版（v0.12.0）：**正文内办公块新增「图表」与「思维导图」** —— 插入条由五类扩为七类：文档 / 表格 / **图表** / 画图 / 数据表 / **思维导图** / PPT。**图表**：柱状图 / 条形图 / 折线图 / 面积图 / 饼图 / 环形图，左侧 SVG 实时预览 + 右侧表格改数据，保存为标准 `.xlsx`（真实 Excel 原生图表对象 + 数据表，WPS 表格 / Microsoft Excel 可继续编辑）；**思维导图**：复用开源库 **simple-mind-map 0.14.0-fix.3（MIT License，已核实允许免费商用；直接依赖全部为 MIT / BSD-3-Clause）** 做画布渲染与交互（打开时才按需动态加载），保存为标准 `.xmind`（同时写 XMind 2020+ `content.json` 与 XMind 8 `content.xml`，XMind / WPS 思维导图可打开）。详见下文「图表与思维导图（v0.12.0）」。接口 `POST|GET|PUT|DELETE /items/{item_id}/office-blocks` 的 `kind` 增加 `chart|mind`。记录见决策记录「v0.12.0 正文办公块新增图表与思维导图」。
> 上一版（v0.11.1）：界面优化 —— 正文右侧「附件」每行右侧新增**独立下载按钮**（小方按钮，`#i-download` 图标，直链原件）；**点文件名改为用本机默认关联程序打开**（后端 `POST /api/v1/items/{id}/file/open` → Windows `os.startfile` / macOS `open` / Linux `xdg-open`，以独立窗口打开，WPS / Office / 播放器 / 解压软件都按系统默认程序），成功 / 失败都有 toast 提示；窄屏正文底部「附件文件」条同样如此。记录见决策记录「v0.11.1 附件行下载按钮与本机打开」。
> 更早（v0.11.0）：**知识文档正文内办公块** —— 新建办公类文件改为「**长在知识文档正文里**」：知识文档仍是普通条目（圈不变），在其【正文】页签顶部的「正文内办公块」插入条里选 **文档（.docx）/ 表格（.xlsx）/ 画图（单页 .pptx 画布）/ 数据表（.xlsx）/ PPT（.pptx）**，块以卡片形式嵌在正文中，可单独「打开编辑 / 下载 / 删除」；保存只更新该块与所属知识文档的版本、正文预览，**不新建条目、不替换知识文档**。标准 OOXML 原件放在这篇知识文档自己的 `附件/块-标题-xxxx.<后缀>` 里，WPS Office 与 Microsoft Office 可直接打开、编辑、再保存；详见下文「知识文档正文内办公块（v0.11.0）」。列表左上「新建文件」改为「新建知识文档」；v0.10.0 的独立办公文件接口保留兼容，历史独立办公条目原样保留。记录见决策记录「v0.11.0 知识文档正文内办公块」。
> 上一版：**v0.10.0（新建办公文件五类）** —— 「新建文件」直接创建 文档（.docx）/ 表格（.xlsx）/ 画图 / 数据表（.xlsx）/ PPT（.pptx）五类独立条目，内置编辑器（参考语雀体验）写回条目 `附件/` 里的标准 OOXML 原件（详见下文「旧版：独立办公文件条目（v0.10.0，保留兼容）」）。记录见决策记录「v0.10.0 新建办公文件五类」。
> 基础版本：**v0.9.0（M1–M6 + 页面结构嗅探器 + 页面模块清单 / 站点规则库 + 浏览器采集插件 / 规则管理）** —— FastAPI 本地服务 + 原生 JS 界面 + Chrome/Edge 轻量采集插件；覆盖「浏览器采集 / 结构嗅探 → 模块勾选 → 采集 → 合规 → 密级/保护 → 检索 → 展示（工作台/总结页/标签/关系谱/相似推荐）→ AI 智能分析 → 图文笔记导出 → 本地备份与 `.kbpack` 迁移」完整闭环。
> 实测（2026-12-25）：已用真实数据跑通全链路——文本入库、合规校验/重构/新建、总结页闭环、DeepSeek 真实分析（台账 1 条）、图文笔记与知识包导出、嗅探规则 + 按模块抓取、PDF/TXT 文档抓取、白名单保护、备份/校验（最新 `2026-12-25_v0003`，86 文件）；电商视觉知识库 10 条 · 4 条已确认总结。记录见决策记录「v0.9.0 全链路真实数据实测」。
> 修正（2026-12-25）：「关键词图谱」页按原型 v5.0「关键词关系谱」1:1 重做（标题/说明、关键词输入 + 四档范围、试试标签、显示上限、星形放射画布（中心关键词 + 文件节点、仅标签命中为虚线）、适应/重新布局/导出 SVG·PNG、缩放、状态条、空态与悬停提示），数据走 `GET /api/v1/graph?keyword=…` 本地计算。记录见决策记录「v0.9.0 关键词图谱按原型 v5.0 修正」。
> 界面优化（2026-12-25，前端 v0.9.1）：列表条目紧凑化（标题单行省略、悬停出现导出 / 复制 / 锁定 / 删除快捷按钮）、条目右键菜单（打开 / 重命名·编辑 / 复制为新条目 / 导出 Markdown / 导出图文笔记 / 锁定 / 删除移入回收站）、新建文件（Word 图文文档 / Excel 表格含柱状图 / CSV 数据表 / 图表 PNG，零依赖生成并存入条目 `附件/`）、正文页签右侧大纲（点击跳转 + 滚动高亮 + 可收起）、侧栏导航行距收紧。记录见决策记录「v0.9.1 界面优化」。
> 界面优化（2026-12-25，前端 v0.9.2）：详情页签栏（标题模块）延展到详情面板左右两侧、白底吸顶；删除列表悬停快捷图标；右键菜单改语雀式分组（图标 + 文字 + 分隔线，保留锁定条目 / 导出图文笔记（HTML）/ 导出 Markdown）；正文右侧栏在大纲下方新增「附件」模块、与面板底部对齐（有附件编号列出可下载，无附件显示「附件：无」；窄屏回退正文底部「附件文件」条）；附件下载白名单扩展 PDF / MP3 / MP4 / PPT 等常见媒体与办公旧格式。记录见决策记录「v0.9.2 界面优化」。
> 界面优化（2026-12-25，前端 v0.9.3）：正文右侧栏「大纲 / 附件」——当大纲或附件任一模块的内容高度超过右侧栏总高度的 50% 时，顶部自动改为「大纲 | 附件 ▾」切换标签（点击标签或下拉箭头在两个模块间切换，选中项占满栏内高度并各自内部滚动，记住上次选择）；内容均不超过 50% 时保持原有上下排布（大纲在上、附件贴底）。记录见决策记录「v0.9.3 界面优化」。
> 路线、差异盘点与验收记录见 `00_策划与规范/归墟知识库_开发计划与v0.2迭代清单_v1.0.md`。

## 里程碑

| 里程碑 | 版本 | 提交 | 内容 |
|---|---|---|---|
| M0 | v0.1.0 | `83df868` | 内核：多库 / 条目 / 白名单 / 出站判定 / FTS5 / 哈希链日志 / 灰白界面 |
| M1 | v0.2.0 | — | FastAPI 骨架（旧接口 100% 兼容）、设置（出站总开关）、`POST /capture/web` 真实网页抓取入库 |
| M2 | v0.3.0 | `b36ec18` | 白名单反转为「受软件保护」、条目四档密级、导出拦截、16 项合规规则引擎 + 重构器 + 预览确认 |
| M3 | v0.4.0 | `9038018` | 多类型采集（HTML/PDF/Office/TXT）、图片本地化、同 URL 去重、批量队列、混合内容按章节拆为元素 |
| M4 | v0.5.0 | `51e93df` | AI 智能分析网关：候选筛选 / 上下文包 / 确认卡 / 唯一出站口 / 台账哈希链 / mock 离线模拟 |
| M5 | v0.6.0 | `c140b5c` | 工作台、总结页（E0 规则抽取 + 历史/确认/勾选/过期/移除）、标签索引与筛选、关键词关系谱、相似推荐（TF-IDF） |
| M6 | v0.7.0 | `57da8ba` | 剪贴板 / AI 问答入库、外链图文知识笔记导出（自包含 HTML）、备份中心、`.kbpack` 导出/导入、启动脚本 |
| M6.5 | v0.8.0 | `29b6bac` | 页面结构嗅探器（采集前置）：页面类型 / 布局 / 内容区块 / 导航结构 / 图片文本分布 / 结构预览 SVG / 采集范围建议 / 可复用接口 |
| M6.6 | v0.8.0 | `9d46703` | 页面模块清单（分组 / 默认采用排除 / 逐项可勾 / 内嵌 PDF·Markdown 默认采用 / 结构指纹）· 按勾选抓取（`module_ids`）· 站点嗅探规则库（`POST /sniff/rules`，`设置/嗅探规则库.json`）· 导入弹窗「检测到新页面结构」+ 取消 / 仅本次跳过 / 录入规则库并抓取 |
| M6.7 | v0.9.0 | 历史提交 | 浏览器采集插件（MV3，`app/extension/`，Chrome/Edge 开发者模式加载）：只读当前页已渲染 HTML → 本机预检 / 按模块采集 / 文档直采；配对码 + 设备令牌（`设置/插件令牌.json` 只存 sha256）· 规则库管理（列表 / 改名 / 启停 / 删除 + 设置页面板，`/plugin/rules` 与 `/sniff/rules` 增补）· 结构指纹 v2（仅资料主体默认采用模块骨架，旧规则保留不命中）· 修复 R2（网页端导入弹窗不再隐式开启出站总开关，改为显式按钮）· 版本升 v0.9.0 |
| M6.8 | v0.10.0 | 本提交 | **新建办公文件五类**（文档 .docx / 表格 .xlsx / 画图 单页 .pptx / 数据表 .xlsx / PPT .pptx）：语雀式内置编辑器（文档富文本 + 表格、表格公式求值 + 单元格样式、数据表字段/视图/筛选搜索、画布图形 9 工具 + 自由画笔 + 图片、多页 PPT + 版式 + 缩略图 + 备注 + 放映）；OOXML 原件存条目 `附件/`，WPS / Microsoft Office 兼容；`POST /items/new-file` 五类 + `GET|PUT /items/{id}/office`；开源基础：python-docx（MIT）/ openpyxl（MIT）/ python-pptx（MIT）/ Pillow（MIT-CMU），全部允许免费商用 |
| M6.9 | v0.11.0 | 本提交 | **知识文档正文内办公块**（概念更正：办公文件长在知识文档正文里，不是独立文档，也不替换知识文档）：`POST|GET|PUT|DELETE /items/{item_id}/office-blocks`（`kind=doc|sheet|draw|table|ppt`）；正文标记行 `<!--office-block:blk_xxxxxxxx-->` + 卡片 `.of-block`（打开编辑 / 下载 / 删除）；块原件存知识文档自己的 `附件/块-标题-xxxx.<后缀>`，清单 `清单.json` 增 `office_blocks` 摘要数组；保存只更新块与所属知识文档版本 / 正文预览，不新增条目；锁定知识文档 → 块只读；复制知识文档 → 块与原件随副本独立复制；新增 `test_office_blocks.py` 80 项 + 浏览器实测 43 项；列表「新建文件」改为新建知识文档，旧独立接口保留兼容 |
| M6.10 | v0.11.1 | 历史 | 附件行交互：正文右侧「附件」每行右侧新增**下载按钮**（`a.tf-dl[download]` + `#i-download` 图标），**点文件名改为用本机默认程序打开**（`POST /items/{id}/file/open` → `os.startfile` / `open` / `xdg-open`，白名单与防穿越同下载接口，失败 500 `open_failed`，`GUXU_OPEN_NOOP=1` 供测试不真正拉起）；窄屏底部「附件文件」条同步；`test_item_ops.py` 86 → 100 项；界面实测 18 项 + 真实拉起记事本验证 |
| M6.11 | v0.12.0 | 历史 | **正文内办公块新增图表 / 思维导图（五类 → 七类）**：`chart` → `.xlsx` Excel 原生图表（openpyxl 生成 Bar / Bar 横向 / Line / Area / Pie / Doughnut + 可见数据表「图表」+ 隐藏配置表「归墟图表配置」）；`mind` → `.xmind`（ZIP 同时写 XMind 2020+ `content.json` + `metadata.json` 与 XMind 8 `content.xml` + `meta.xml`）；前端新增 `office-chart.js`（SVG 预览 + 数据表编辑）、`office-mind.js`（复用 simple-mind-map 0.14.0-fix.3，MIT 许可证，vendor 原样引入并核验依赖许可）；新增 `test_office_mind_chart.py` 55 项 + 浏览器实测 26 项；`test_item_ops.py` / `test_office.py` / `test_office_blocks.py` 静态断言同步七类；旧 `POST /items/new-file` 的 `kind=chart`（PNG 柱状图）语义保持不变 |
| M6.12 | v0.13.0 | 历史 | **正文工作台**：正文铺满详情面板（取消 780px 居中）；页签栏 + 页签下方固定蓝工具栏 `#bodyBar` 双态（默认图文编辑模式 `body-edit.js`，打开办公块 / 独立办公文件时由 `office-core.js` 把该编辑器自带工具条搬进蓝工具栏 + `.oe-tail` 动作组）；`#ofIns` 旧插入条移除，改为「插入 ▾」（七类办公块）与「菜单 ▾」（保存 / 撤销 / 重做 / 历史版本 / 复制为 AI 上下文 / 导出 Markdown）；图文编辑所见即所得并保存回 Markdown（PATCH 带 `expected_version`，锁定 / 冲突保护）；未保存离开三选一；重渲染不打断嵌入编辑（`OfficeUI.detachEmbed/reattachEmbed`、`BodyEdit.destroy` 暂存草稿 `{itemId, md, html}`）；嵌入后自动把舞台滚到吸顶栏下方；新增 `test_body_workbench.py` 33 项 + 浏览器实测；`test_item_ops` / `test_office_blocks` 静态断言同步，版本号升 v0.13.0 |
| M6.13 | v0.13.1 | 历史 | **正文资料区显示比例（用户批注：顶部 X、左右各 3X、右侧大纲与附件区）**：`--doc-x:clamp(20px,2.2vw,40px)`；正文页签 `.detail-body` 左右内边距归零、`#tabBody` 顶部 18px 归零；`.md-main` 内边距 `X / 3X / 3X`；`.md-toc` 吸顶 `--bar-top + 48px + X`、高度按吸顶占位重算（`sizeSideToc`）；嵌入舞台同比例留白（`margin: X 3X 0`，高度 `100vh − 吸顶占位 − X`），`revealStage` 按舞台 margin-top 解析 X 对齐；其它页签不变；`test_body_workbench.py` 33 → 36 项，8 套测试版本号升 0.13.1 |
| M6.14 | v0.13.2 | 历史 | **列表栏「＋」改为弹出菜单（用户批注：第一项新建知识文档，其后七类独立办公文件）**：`#btnNewFile` 外包 `#newFileDd` + `#newFilePop`（`.bb-pop.new-pop` 固定定位）；`buildNewFilePop/openNewFilePop/toggleNewFilePop/closeNewFilePop/onNewFilePick`；第一项 `data-nnew="knowledge"`，其余 7 项 `data-nnew=doc|sheet|chart|draw|table|mind|ppt`；`openNewFileModal(kind, forItemId)` 兼容两种用法 —— 传 `forItemId` 走正文办公块 `/items/{id}/office-blocks`（「插入并开始编辑」），不传走独立办公文件 `/items/new-file`（「创建并打开」，可填分类 / 主题，创建后 `openItem` 自动嵌入编辑器）；`openNewDocModal` 提示文案同步「插入 ▾」；点空白 / Esc / 滚动收起；`test_item_ops`、`test_office_blocks` 静态断言同步，8 套测试版本号升 0.13.2 |
| M6.15 | v0.13.3 | 历史 | **删除正文蓝工具栏「插入 ▾」（用户批注「删除这个插入」）**：`body-edit.js` 移除 `#beInsDd`（`#beIns` / `#beInsPop` / `data-bk`）及其 `buildPops` / `closePops` / `openPop` / 只读禁用 / 点击分支；`app.css` 移除 `.bb-btn.ins`；`app.js` 同步「新建知识文档」弹窗提示（不再指向已删的「插入 ▾」），底层 `insertOfficeBlock` 保留无 UI 入口；`test_body_workbench.py` 断言改为「`beIns` / `beInsPop` / `data-bk=` / `插入到正文（属于本文，不新建独立条目）` 不在 body-edit.js」「`.bb-btn.ins{` 不在 app.css」；8 套测试版本号升 0.13.3 |
| M6.16 | v0.13.4 | 历史 | **独立办公文件正文即编辑器（用户批注：文档要像 Word 一样在画面里直接编辑，不要点「打开编辑器」）**：`renderTabBody` 对 `office.editable` 条目提前返回 —— 不渲染 `#ofHero` 卡片 / 只读预览（`ofHero` / `btnOpenOffice` 删除），`#tabBody.of-only` 仅留 `#bodyStage` 并自动 `openOfficeItem`；`_officeFail` 失败标记 + `.of-fail` 提示防死循环；`openItem` / `doSwitchDetailTab('body')` 重置标记；`onOfficeEmbedClosed(null)` 记失败；`office-core.js` `refreshTail` 对 `st.embed && !st.blockId` 隐藏 `#oeTailBack`、`O.close` 直接返回（Esc 不关闭）、`askEmbedClose` 独立办公文件嵌入态按钮文案「保存并离开」；`app.css` 末尾 `#tabBody.of-only{padding-top:0}` 等；`test_body_workbench.py` 36 → 37 项；`index.html` 与 8 套测试版本号升 0.13.4 |
| M6.17 | v0.13.5 | 历史 | **正文「点哪改哪」修正 + 插件弹窗「保存规则 / 抓取入库」拆分（用户两张批注）**：`BodyEdit.mount` 给 `#mdArticle` 挂 `.md-edit`（v0.13.0 漏挂 → 点正文出现整篇黑框；`.md.md-edit:focus{outline:none}` 生效），`destroy` 移除 `md-edit` / `is-ro`；图片变可选对象：`selectFig / positionFigBar / onFigBarClick / editFigAlt / deleteFig / clearFigSel`，浮条 `.fig-bar`「替换图片 / 说明文字 / 删除」、`#beFigFile` 替换图（≤2 MB data URL，作废 `data-md-raw`）、选中后 Delete / Backspace 删图、Esc 取消、`commitHistoryNow` 快照去掉 `.is-sel`、`onInput` 打字即退出选中；`onMainDown` 点正文留白落光标到最近一段末尾；`onReposition` 滚动 / 缩放跟随；`app.css` 末尾 `.fig-bar` / `.md-figure.is-sel img{outline:2px solid #2E4642}`；扩展 `popup.js` 未命中视图底部「保存规则」+「抓取入库」（取消勾选「同时保存为站点规则」→「仅本次抓取（不存规则）」），`saveRuleOnly` → `POST /api/v1/plugin/rules`（`plugin_capture.plugin_save_rule`，只存规则不入库，日志 `plugin_save_rule`），新视图 `rulesaved`（`ruleSavedHtml / bindRuleSaved`：抓取入库 / 完成）；`app.py` `_PLUGIN_EXT_PATHS` 加 `/api/v1/plugin/rules`；`test_body_workbench.py` 37 → 40 项、`test_plugin.py` 140 → 152 项；`index.html` 与 8 套测试版本号升 0.13.5 |
| M6.18 | v0.13.6 | 历史 | **扩展弹窗模块列表：内容统计 + 瞄准定位（用户一张批注截图）**：`itemStats(it)` 把标题下方小字改成统计（`图 N 张 · 文字 N 字 · PDF N 件` + 表格行数 / 项数 / 链接数 / 视频·音频·嵌入数；原始摘要与「默认排除」移到悬停提示）；每行最右加 `.v5loc-btn` 瞄准小图标，点它不切换采用 / 排除，`locateOnPage(mid)` 调 `chrome.scripting.executeScript` 注入 `gxLocateModule(selector, title, summary)`：平滑滚动到对应元素 + 元素外侧 8px 闪烁蓝光（`gxLocBlink` 1s 呼吸）+ 模块名蓝标签，9 秒自动消失；同选择器多元素按摘要文字 / 链接 / alt 匹配，找不到行内提示；`popup.css` 末尾加 `.v5loc-btn` / `.v5st-reg.is-loc` / `gxlocpulse`；`test_plugin.py` 152 → 157 项（+5 条静态断言），`index.html` 与 8 套测试版本号升 0.13.6 |
| M6.19 | v0.13.7 | 历史 | **文档正文底色与中间工作区一致（用户一张批注截图）**：嵌入态 `.oe.is-embed` / `.oe-main` / `.doc-scroll` 背景 `#fff`，`.doc-paper` 去 `max-width` / 边框 / 圆角 / 投影 / 大内边距（`padding:0 6px 70px` 防 `.db-in` 负边距横向溢出），`app.css` `#tabBody.of-only .body-stage{background:#fff}`；全屏编辑器不变；纯样式改动（`office.css` / `app.css`）；`test_body_workbench.py` 40 → 41 项，`index.html` 与 8 套测试版本号升 0.13.7 |
| M6.20 | v0.13.8 | 历史 | **正文不再显示采集来源灰底引用块 + 编辑区最外圈无黑框（用户一张批注截图）**：`mdToHtml` 引用块分支过滤掉自动来源块（`来源：` + `站点：` + `抓取时间：`，≤400 字），普通引用保留；保存正文后该块从正文.md 去掉（来源仍在元数据 / 详情头部 / 底部来源链接）；`app.css` 末尾加强规则 `#mdArticle / .md.md-edit` 及 `:focus / :focus-visible / :focus-within` 一律 `outline:none !important;border:0 !important;box-shadow:none !important`；`test_body_workbench.py` 41 → 42 项、`test_md_render.js` 21 → 23 项，`index.html` 与 8 套测试版本号升 0.13.8 |
| M6.21 | v0.13.9 | 历史 | **详情信息区可折叠 / 展开（用户一张批注截图）**：`#detailTabs` 最右新增 `#btnInfoFold.tabs-fold`「折叠信息区 / 展开信息区」按钮（`margin-left:auto` 贴右、胶囊圆角、`aria-expanded` 控制箭头翻转、折叠态按钮变浅绿）；`syncInfoFold()` / `toggleInfoFold()` 切换 `#detail.info-folded`（`#detailHead` 隐藏、页签栏 `margin-top:12px` 贴顶，按钮文案在「折叠信息区 / 展开信息区」间切换）；偏好存 `localStorage.gx_info_fold`（跨条目 / 刷新保持）；`test_item_ops.py` 100 → 102 项，全量 18 套 1392 项 + 渲染 23 项 |
| M6.22 | v0.14.0 | 历史 | **正文蓝工具栏新增「代码区」菜单 + 代码区 / 代码块（Code Block）规格 v1.1**：`#beCodeBtn.tb-code-btn` + `#beCodePop.code-pop`（包裹选区为代码区 / 插入代码区 / 取消代码区 + 语言胶囊 text·CMD·PowerShell·Bash·Python·JSON·SQL，状态随光标 / 选区变化，记住上次语言 `lastCodeLang`）；节点 `.code-block[data-language][data-label][data-empty]` = `.code-block__header`（`contenteditable=false`、`user-select:none`、高 36px `#F4F4F5`、标签无衬线 12.5px/500、复制按钮 28×28 圆角 6px）+ `<pre class="code-block__body"><code class="language-xxx">`（`#1E1E1E`、`max-height:480px` 仅正文滚动、等宽 12.5px/1.7、空态占位「输入代码…」）；`mdToHtml` 围栏 → 节点（文案映射 / `data-label` 优先），`editHtmlToMd` 只序列化围栏（plaintext 省略语言、含反引号改四个反引号）；`BodyEdit.code`：`cbWrap`（部分选中拆 pre+新+post、跨块 `\n` 衔接、继承 language、单条撤销）、`cbInsert`（空段原位 / 非空插在块后、末尾补 `<p><br></p>`）、`cbUnwrap`（转 `<p>` + `<br>` 文字 100% 保留、光标原位）、`cbSetLang`（写 `data-language`、清 `data-label`）、Enter / Tab / Shift+Tab / 块首 Backspace、`<pre><code>` 粘贴识别、代码区内纯文本粘贴、标题栏 mousedown 拦截；复制 `navigator.clipboard.writeText` → 隐藏 textarea `execCommand` → toast 失败三级降级、对勾 1.5s 单计时器 + `#codeCopyLive` 播报、空块 `aria-disabled=true`；`app.css` v0.14.0 段含 CSS 变量与 `html[data-theme="dark"]`；`test_body_workbench.py` 42 → 50 项、`test_md_render.js` 23 → 37 项，全量 18 套 1400 项 + 渲染 37 项全过；无头 Chrome 实测 48 项全过 + 截图 `验收截图_v0.14.0/` 01–06 |
| M6.23 | v0.14.1 | 历史 | **折叠 / 展开信息区按钮移到标题后面，折叠只收起信息区、不含标题（用户一张批注截图）**：`renderDetail` 把标题包进 `.doc-title-row`（`h1#docTitle` + `#btnInfoFold.tabs-fold`，`aria-controls="detailInfo"`，原在 `#detailTabs` 末尾已移出，页签栏只留 5 个页签）；标题以下全部信息包进 `#detailInfo`（`.detail-info`）；`#detail.info-folded` 只隐藏 `#detailInfo`，标题始终保留；样式改为标题行 flex（标题占满剩余宽、按钮贴标题行右缘并与第一行垂直居中、胶囊 / 浅绿折叠态 / 箭头翻转照旧）；`localStorage.gx_info_fold` 行为不变；`test_item_ops.py` 两条折叠静态断言同步（总数不变 102 项），全量 17 套 1374 项 + 渲染 37 项全过；无头 Chrome 实测 28 项全过 + 截图 `验收截图_v0.14.1/` 01–04 |
| M6.24 | v0.15.0 | 本提交 | **P0-1 安全闸门 + P0-2 切库拦截 / 冲突三选一 / aria-live + P0-3 请求令牌 + P1-1 版本历史三接口与页签**：`onBodyMenu('ctx')` 读 `export_blocked / export_blocked_reason`（白名单 → 「处于『受软件保护』状态」；敏感库 → 「位于敏感库」），未保存读 `BodyEdit.getMarkdown()` 提示「编辑中内容，尚未保存」；`#libSelect.onchange` 接 `OfficeUI.closeEmbed` 关闭嵌入编辑器，再以 `BodyEdit.unsavedBox(() => go(), '并切换知识库')` 弹三选一，选「继续编辑」恢复下拉值、不切库；`save(after)` 遇 `version_conflict` 弹 `conflictBox(inst, after)`（继续编辑 / 复制我的修改 `#cfCopy` / 重新加载最新 `#cfReload` → `reloadLatestItem(id, after)`）；`#beState / #oeState / #oeTailState` 加 `role="status" aria-live="polite" aria-atomic="true"`；`reqToken / reqStale / invalidateDetailRequests` 覆盖 open / summary / similar / events / versions；`services/versions.py`：`list_versions / get_version / restore_version` 三个函数；前端 `renderVerLegacy / getVersionMd / versionLineDiff / paintVersions / bindVersionTab / versionRestorePrompt / doRestoreVersion`，接口失败回退静态页；`test_workspace_v015.py` 42 项 + `test_workspace_diff.js` 8 项，全量通过；无头 Chrome 35 项全过 + 截图 `验收截图_v0.15.0/` 01–15 |
| M6.25 | v0.16.0 | 历史 | **对照语雀的体验补充（7 项）**：总结引用回跳（`jumpToCitation` 读 `citations[ref].heading`，切正文页签 + `.ref-flash`）、快捷键帮助（`showKeysPanel` 5 组 18 键）、统一「＋ 插入」下拉（`#beAddDd/#beAddBtn/#beAddPop`）+ 空段落 `/` 斜杠菜单（`#beSlashPop` 8 项，↑↓ / Enter / Esc）、粘贴 / 拖入图片（沿用 2 MB + data URL 校验，非图片拦下）、本机收藏置顶（`localStorage.gx_fav_v1_<库>`，列表星标 + 详情 `#btnFav`，零写请求、刷新保留、按库隔离）、页内查找 Ctrl+F（仅详情聚焦接管、只扫 `#tabBody`、CSS Highlights、Esc 收成光标）、高亮 `<mark>` / 清格式 / 格式刷（仅 Markdown 可往返的行内格式）；修复清格式祖先循环误拆 `<p>/<article>` 与斜杠命令删占位 `/` 后光标丢失；工具栏自动换行（1440 宽两行全可见）。 `test_workspace_v016.py` 32 项；全量 19 套 Python 1398 项 + JS 45 项 + 无头 Chrome 62 项全过，截图 `验收截图_v0.16.0/` 12 张 |
| M6.26 | v0.16.1 | 历史 | **修复「信息区 · 保密级别」参数排版错乱**：`.detail-inner > .sec-row`（直接子元素）在 v0.14.1 包进 `#detailInfo` 后失效 → 改 `.detail-inner .sec-row` / `:hover`；恢复一行横排（图标 | 标题·徽标·说明 | 四个级别按钮），卡片底 / 边 / 圆角回来；测试 `test_workspace_v016.py` 33 项；无头 Chrome 实测 11 项全过（`验收截图_v0.16.1/` 4 张） |
| M6.28 | v0.18.0 | 历史 | **思维导图节点能力补齐（备注 / 链接 / 标记图标 / 多节点概要 / 节点与分支样式 + 大纲 + 正文彩色文本框）**：`office-mind.js` 新增节点操作条 `#mmNodeBar`（子/同级/父/编辑/删除 + 备注/链接/标记/概要/样式，已设置小绿点、根节点禁用、编辑收起、滚动缩放跟随）与属性弹层 `#mmNodePop`；`office_mind.py` 重写净化与 `.xmind` 双向映射（标准字段 + `metadata.json.guxuMind.ext`）；工具栏「复制 / 导出大纲」；`activeNodes()` 过滤概要节点、添加概要后延迟恢复原节点选中并刷新操作条；撤销/重做后清理残留 isActive 防止操作错节点；`body-edit.js` / `app.js` 新增彩色文本框 `gx-box` 与「＋插入 → 思维导图」；`test_office_mind_v018.py` 50 项 + `test_mind_outline.js` 10 项；无头 Chrome 63/63（`验收截图_v0.18.0/` 26 张） |
| M6.29 | v0.19.0 | 本提交 | **画板（架构图 / 流程图 / 自由布局，.drawio 原件）**：后端新增 `office_board.py`（模型净化上限 300 节点 / 600 连线 / 12 折点 / 文本 2000 字，HTML 标签双重转义往返，标准未压缩 draw.io XML 读写 + 压缩 diagram / `<object>` 兼容，损坏文件中文报错）；`office_common / office_service / office_blocks` 注册 `board` 类型与 `.drawio`、预览摘要、正文办公块；前端新增 `office-board.js`（三模板 `arch/flow/free`、11 节点、4 端口连线、正交路由避免 180° 折返、四角手柄 + 端口分层、容器带动子节点、框选 / 多选 / 撤销重做 / 快捷键 / 双击原位编辑 / 属性面板 / 适应画布 / 导出 SVG·PNG）+ `office.css` + 首页八类新建 + 正文「＋插入 → 画板」+ `i-board` 图标 + 只读态；`index.html` 升 0.19.0；`test_office_board_v019.py` 69 项、`test_board_geom.js` 45 项；无头 Chrome 53/53（`验收截图_v0.19.0/` 25 张） |
| M6.27 | v0.17.0 | 历史 | **图片工具栏升级（语雀风浮条 + 去重 + 100 MB + 描述原位编辑）**：`FIG_BAR_HTML` 8 按钮三组（`data-fig=crop/rotate/size/link/alt/align/style/more`），定位在图片上方居中；选中蓝框 2px #3370FF；裁剪 `#beFigCrop` 8 手柄 / Enter 或点框外完成 / Esc 取消；旋转 90°；宽高面板 `#beFigSizePop`（16–6000、锁比例高记 auto）；链接弹窗；对齐 / 样式 / 更多菜单 `#beFigPop`（3 / 4 / 3 项）；属性写图片上一行 `<!--gx-img w= a= s=-->`。工具栏去重：旧表格 / 图片 / 分隔线 / 代码区按钮移除，统一进 `#beAddPop`（代码区入口展开原菜单）。`MAX_IMG_BYTES = 100 MB`。`editFigAlt` 改为原位框 `figcaption.fig-cap-edit`（占位「添加图片描述」、Enter / 失焦提交、Esc 取消、随图片对齐）。修复：gx-img 注释与图片同块输出 + 读入容忍空行、回写 `data-fig-style`、`figStyleOf` 兜底类名。`test_workspace_v017.py` 22 项；无头 Chrome 35 项全过，截图 `验收截图_v0.17.0/` 10 张 |

## 目录

```
归墟/
├─ 00_策划与规范/          策划阶段全部方案/规范 + 决策记录 v1.0 + 开发计划与迭代清单
├─ 01_原型/                界面原型 v1.0–v5.0（v5.0 为设计基线；v0.9.0 主界面已对齐 v5 外观）
├─ 02_样例/ 02_设计稿/     开发对照样例与设计稿
├─ app/
│  ├─ requirements.txt     后端依赖（fastapi / uvicorn / httpx / trafilatura / pypdf / lxml）+ 办公文件（v0.10.0：python-docx / openpyxl / python-pptx / pillow，均为可免费商用的开源许可证）
│  ├─ server/              FastAPI 本地服务（仅监听 127.0.0.1:8765）
│  │  ├─ main.py           入口：参数解析 + Core 初始化 + uvicorn 启动
│  │  ├─ app.py            应用装配：Host/Origin/CSP 中间件、异常处理、静态资源
│  │  ├─ core.py           库 / 条目 / 密级 / 保护白名单 / 出站判定 / 设置 / FTS5 / 哈希链日志
│  │  ├─ routers/          health / libraries / items / search / egress / logs / settings /
│  │  │                    capture / compliance / ai / presentation / backup / kbpack / sniffer / plugin
│  │  └─ services/         web_capture（采集）· sniffer（结构嗅探）· page_modules（页面模块化）·
│  │                       sniff_rules（站点嗅探规则库）· plugin_auth（插件配对/设备令牌）·
│  │                       plugin_capture（插件预检/渲染后 HTML 采集）· compliance（合规）·
│  │                       ai_gateway（AI 网关）· presentation（总结/标签/关系谱/相似/工作台）·
│  │                       notes（文本入库/图文笔记）· backup（备份中心）· kbpack（知识包）·
│  │                       office_common（办公文件公共常量 / 图片资产）· office_service（五类创建 / 打开 / 保存 / 冲突与锁定 / 回滚）·
│  │                       office_doc（.docx 文档）· office_sheet（.xlsx 表格 + 公式）· office_table（.xlsx 数据表 + 字段 / 视图）·
│  │                       office_slide（画图单页 .pptx / 多页 PPT .pptx）·
│  │                       office_blocks（v0.11.0 正文内办公块：标记行 / 块新建 / 打开 / 保存 / 删除 / 摘要）·
│  │                       office_chart（v0.12.0 图表 .xlsx 原生图表读写）· office_mind（v0.12.0 思维导图 .xmind 读写，标准库实现）
│  ├─ web/                 前端（index.html + app.css + app.js + logo.png，原生 JS 无构建；界面 v5 对齐）
│  │                       + 办公编辑器（v0.10.0）：office.css · office-core.js（外壳 / 保存 / 撤销 / 冲突 / 弹窗）·
│  │                       office-grid.js（表格 / 数据表）· office-canvas.js（画图画布 / PPT）·
│  │                       office-chart.js（v0.12.0 图表）· office-mind.js（v0.12.0 思维导图）·
│  │                       body-edit.js（v0.13.0 正文工作台 · 图文编辑模式：蓝工具栏 / 菜单 ▾ / 所见即所得 ↔ Markdown；v0.13.3 起已删「插入 ▾」；v0.13.5 图片选中浮条 替换图片 / 说明文字 / 删除；v0.14.0 代码区 / 代码块：工具栏「代码区 ⌄」菜单 + 标题栏 / 复制 / 围栏序列化）
│  │                       vendor/simple-mind-map/（MIT 开源思维导图库 simple-mind-map 0.14.0-fix.3：JS / CSS / LICENSE / NOTICE.md）
│  ├─ extension/           浏览器采集插件（MV3：manifest / background.js / popup.html·css·js / icons；v0.13.6 模块行内容统计 + 瞄准定位闪烁蓝框）
│  └─ tests/               18 套自动化测试（共 1400 项断言 + 前端渲染脚本 37 项）+ real_web_check.py（可选联网抽查）
├─ run.bat / run.sh        启动脚本（Windows / Linux·macOS）
├─ data/                   默认运行数据（不纳入源码备份；首次启动自动建示例库；`嗅探/` 存嗅探结果，`设置/嗅探规则库.json` 存站点规则，`设置/插件令牌.json` 存已配对设备令牌摘要）
└─ README.md
```

## 安装与启动

需要 Python 3.11+（已测 3.13）。

```bash
# 首次：安装依赖（建议项目虚拟环境）
python -m pip install -r 归墟/app/requirements.txt

# 方式一：启动脚本
run.bat                    # Windows：优先 app\.venv\Scripts\python.exe，否则 python
./run.sh                   # Linux / macOS：优先 app/.venv/bin/python，否则 python3

# 方式二：直接运行
python 归墟/app/server/main.py
python 归墟/app/server/main.py --port 9000 --data D:/my_guxu_data
```

浏览器打开 http://127.0.0.1:8765/ 。首次启动会建两个示例库：`电商视觉知识库`（通用，3 条）与 `客户合同库`（敏感，1 条）。默认进入工作台；左侧栏可切换「工作台 / 全部知识 / 关键词图谱 / 智能分析 / 文本入库 / 操作日志 / 设置」，顶栏为页面标题、搜索框（Ctrl+K 聚焦）、库切换与本地模式标识。

**常用入口**
- **界面外壳（v0.9.0 按原型 v5.0 运行时结构 1:1 复刻）**：`app.css` 直接注入原型编译后的完整样式表（208 KB），`index.html` 按原型 DOM 重写（内嵌 41 个 SVG 图标 sprite）；淡灰蓝底 + 圆角窗口 + 侧栏（Logo「归墟 / 本地知识库」、黑色「导入资料」、导航含计数、分类入口、底部金棕进度条存储卡与本地账户）+ 顶栏大标题 `#v5Title`、胶囊搜索、库切换与「本地模式 · 无云端」；工作台 `.hm-*`（3 张统计卡 / 最近更新 / 概况黑卡覆盖率环 / 智能分析 / 类型分布）、列表 `.list-row` + `.li-check` 多选、详情 `.detail-inner` 五页签（总结 / 正文 / 结构化数据 JSON / 版本 / 操作日志）与多选页签栏 `#v5TabBar`。「新建条目 / 文本入库」入口在「导入资料」弹窗顶部链接（与原型一致不再占用列表栏按钮）；新增只读接口 `GET /api/v1/items/{id}/events`。
- **条目快捷操作与新建文件（v0.9.1）**：列表条目悬停右上出现 4 个快捷按钮（导出 Markdown / 复制 / 锁定 / 删除），右键菜单：打开、重命名·编辑、复制为新条目（标题加「（副本）」并复制附件，不继承锁定）、导出 Markdown、导出图文笔记（HTML）、锁定条目（写入 `清单.json` 的 `locked` / `locked_at`，不改正文；锁定后禁止编辑 / 重命名 / 删除，复制与导出不受影响）、删除（移入回收站 = 整夹移到 `<库>/99_回收站/<原名>__deleted_<时间戳>/` 并摘索引，`reindex` 不重新索引回收站）。列表栏「＋」/ 导入资料弹窗顶部「新建文件」：Word 图文文档（.docx）、Excel 表格（.xlsx，可内嵌柱状图图片）、CSV 数据表（UTF-8 BOM）、图表（PNG 柱状图），零依赖（zipfile + 手写 XML）生成，原件存条目 `附件/`，详情「正文」页签「附件文件」条可下载；正文页签右侧新增「大纲」（h2–h4 标题；点击跳转、滚动高亮、可收起并记住折叠状态）。
- **右侧附件模块与语雀式右键菜单（v0.9.2）**：正文页签右侧栏改为「大纲 + 附件」纵向布局（宽屏 sticky 吸顶，附件模块 `margin-top:auto` 贴在栏底、距面板底部 18px；无附件时显示「附件：无」）；附件清单来自 `attachments`（`附件/` 顶层白名单文件），每项带序号「1、」、类型图标、文件名、大小与 `/file/` 下载链接；附件白名单扩至 `.pdf .mp3 .mp4 .wav .m4a .ogg .mov .webm .ppt .pptx .doc .xls .rar .7z` 等（`services/item_ops._FILE_SUFFIXES` 与 `routers/items.py._FILE_MIME` 保持同步）。窄屏（≤1460）右侧栏隐藏，正文底部回退显示「附件文件」下载条。列表悬停快捷图标已移除；右键菜单按语雀样式重排为 4 组（打开 / 重命名 / 复制为新条目 ｜ 导出 Markdown / 导出图文笔记（HTML）｜ 锁定条目 ｜ 删除（移入回收站）），当前行加 `menu-open` 高亮。详情页签栏从居中内容容器中移出，成为面板级全宽白底吸顶条（`#detailTabs` 与 `#detailHead` / `#detailBody` 平级，`syncTabsPad` 按当前内容宽度对齐页签文字左缘）。
- **右侧栏「大纲 / 附件」切换标签（v0.9.3）**：`paintOutline` 先在完整状态（未折叠、未切标签）测量两模块的自然内容高度（`measureSideToc`：大纲 = 标题行 + 列表 scrollHeight；附件 = 标题行 + 列表 scrollHeight + 内边距）；`applySideTocTabs` 判断 `大纲自然高度 > 右侧栏高度 × 50%` 或 `附件自然高度 > 右侧栏高度 × 50%` 时给 `#mdToc` 加 `is-tabbed`：顶部显示 `.toc-tabs`（`大纲` / `附件` 两个 tab，选中项加粗 + 金色下划线；最右 `.toc-caret` 下拉箭头点击在两项间切换），只显示当前选中的模块并占满剩余高度（各自内部滚动）；否则保持上下排布（大纲 `flex:1` + 附件 `margin-top:auto` 贴底、附件 `max-height:55%`）。`state.tocTab` 记住用户选中的标签（再次打开条目沿用）；窗口 resize 时 `sizeSideToc` 重算高度并重新判定；无大纲条目（`no-outline`）不出现标签；标签模式下隐藏原标题行 / 折叠按钮，无附件时附件标签页显示「暂无附件」。
- **知识文档正文内办公块（v0.11.0）**：打开一篇知识文档（普通条目）→「正文」页签顶部出现「＋ 正文内办公块」插入条（文档 / 表格 / 画图 / 数据表 / PPT 五个按钮）→ 选一类、填块标题 →「插入并开始编辑」→ 正文末尾多出一张办公块卡片（预览 + 打开编辑 / 下载 / 删除），并自动弹出全屏编辑器（顶栏标明「正文办公块 · 属于知识文档「<知识文档标题>」」）→ 编辑后 Ctrl+S 保存：只更新该块与所属知识文档的版本 / 正文预览，**列表条目数不变、知识文档标题类型不变**。知识文档被锁定时插入条与删除按钮禁用，卡片变为「只读打开」。列表左上「新建文件」改为「新建知识文档」（v0.13.2 起点「＋」先弹出菜单：第一项「新建知识文档」，其后为七类独立办公文件，见上文「列表栏「＋」弹出菜单（v0.13.2）」）。详见下文「知识文档正文内办公块（v0.11.0）」。
- **附件行：右侧下载按钮 + 点文件名用本机默认程序打开（v0.11.1）**：正文右侧「附件」每一行 = 左侧「序号 + 类型图标 + 文件名」（点它 → `POST /items/{id}/file/open` → 用系统默认关联程序打开，如 .docx 用 WPS 文字 / Word、.xlsx 用表格、.pptx 用演示、.mp3 用播放器、.zip 用解压软件；成功提示「已用本机默认程序打开：文件名」，失败提示原因并建议改用下载按钮）+ 中间大小 + 右侧下载按钮（`<a download>`，下载原件）；窄屏（≤1460，右侧栏隐藏）时正文底部「附件文件」条同样每条一个打开链接 + 一个下载按钮。详见下文「附件行交互（v0.11.1）」。
- **正文工作台（v0.13.0）**：打开任意知识文档的「正文」页签，正文铺满详情面板；页签栏固定在顶部，页签下方多出一条固定的**蓝工具栏**——默认是图文编辑模式工具栏（撤销 / 重做 / 段落样式 / B I U S / 文字颜色 / 左中右对齐 / 列表 / 编号 / 引用 / 表格 / 图片 / 分隔线，右侧「已保存」「保存」「菜单 ▾」——v0.13.3 已按用户要求删除「插入 ▾」），正文可直接像写文档一样所见即所得地编辑并保存回 Markdown；点正文里的办公块卡片或打开独立办公文件时，蓝工具栏自动换成该编辑器自带的工具条（右侧变「标题 · 已保存 · 下载 · 保存 · 返回正文」）。原 `#ofIns` 插入条已移除。详见下文「正文工作台（v0.13.0）」与「正文蓝工具栏删除『插入』（v0.13.3）」。
- **正文内办公块：图表 + 思维导图（v0.12.0）**：「正文」页签顶部插入条变为 7 个按钮（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT）。**图表**：6 种类型（柱 / 条 / 折线 / 面积 / 饼 / 环形），左侧实时 SVG 预览、右侧像填表格一样改类别 / 系列 / 数值，保存为带真实 Excel 图表对象的 `.xlsx`；**思维导图**：复用 MIT 开源库 simple-mind-map 渲染画布（双击节点改字、Tab 加子节点、Enter 加同级、Delete 删除、拖动画布、滚轮缩放），工具栏可切 6 种结构（思维导图 / 逻辑图右·左 / 组织结构图 / 时间轴 / 鱼骨图）与 3 套配色（松墨 / 暖棕 / 靛蓝），保存为标准 `.xmind`（XMind 2020+ 与 XMind 8 双格式）。两者仍是知识文档正文里的块（不新建条目），详见下文「图表与思维导图（v0.12.0）」。
- **新建办公文件五类（v0.10.0，保留兼容）**：v0.10.0 的「新建文件 → 五类卡片 → 直接建独立办公条目」入口已让位给 v0.11.0；历史独立办公条目原样保留在列表里，仍可用 `GET|PUT /items/{id}/office` 打开 / 保存；`POST /items/new-file` 接口保留兼容。
- **文本入库**（导入资料弹窗顶部「文本入库」链接）：粘贴剪贴板摘录或 AI 问答结果 → 来源 `clipboard` / `ai` → 可选按 `##` 拆章节元素 → 原文存 `扩展/`。
- **导入资料**（左侧栏黑色按钮）：链接 →（可选）**先「嗅探页面结构」→ 弹出「检测到新页面结构」→ 原型 v5「结构分析结果 · 可逐项调整采用 / 排除」卡片**：逐区域显示「采用 / 排除」胶囊按钮（点一下切换，整张卡片也可点）、区域名（正文内容区 / 正文配图 / 作者与发布时间 / 顶部菜单栏 / 底部互动回复区 / 页脚版权区…）、摘要与页面定位选择器，配采用 / 排除计数与全选 / 恢复默认（内嵌 PDF / Markdown 内容块默认采用；**页面全部区域都列出**：正文容器之外的首屏横幅 / 相关推荐 / 侧栏 / 广告位等也各成一个模块，默认排除；命中站点规则时仍列出全部模块并按规则选好状态）结构预览图与区块明细收在「技术详情」折叠里）→ 按勾选抓取（`module_ids`，只入库勾中的模块）→ 抽成 Markdown → 入库（需开启出站总开关；敏感库始终禁止）。嗅探后可改规则名并选择：**取消**（不抓取）、**仅本次跳过**（按当前勾选抓取、不存规则）、**✓ 录入规则库并抓取**（先存/更新站点规则再抓取；同结构页面下次嗅探自动套用）。
- **智能分析**（顶栏「智能分析」/ 列表多选后的「智能分析」/ 左侧栏）：按原型 v5.0 还原「分析项目」文件占位池（默认 6 格、满 6 个自动增行；所选知识库条目以 `.md / .pdf / .html / .json` 占位，支持拖入或点击空占位框添加外部文件——仅记录文件名与大小、不读取真实内容、不随请求发送；可逐格移出）与「分析方向」多行输入 → 从当前库勾选候选（与占位池双向同步，排除受保护 / 敏感 / 私密 / 机密）→ 上下文包 → 确认卡 → 确认发送 → 台账。
- **导出图文笔记**（条目详情）：自包含单文件 HTML（本地图片 / 视频内嵌 data URI、无脚本）；受保护/敏感库条目禁用。
- **正文媒体离线保存与查看**：采集（网页导入 / 嗅探后按模块抓取 / 浏览器插件）时，正文里的图片与「[视频：xxx.mp4](url)」「[音频：xxx.mp3](url)」链接会真实下载到条目 `附件/assets/<sha256前16位>.<ext>` 并改写为相对路径（图片单页上限 200 张、音视频 8 个、视频单文件 ≤60MB；失败保留原链接不阻断入库）；条目详情「正文」页签把相对路径映射到 `GET /api/v1/items/{id}/asset/附件/...`（仅白名单媒体类型、支持 Range 拖动播放、拒绝目录穿越），图片 / 视频 / 音频完全离线显示与播放；未本地化的外链图片不自动加载，显示为可点击原文链接。
- **设置 → 备份中心 / 知识包**：运行备份、校验备份版本、列出历史；导出 `.kbpack`、选择文件导入（skip / rename / overwrite，可仅预览）。
- **设置 → 浏览器插件**：生成 6 位数字配对码（5 分钟有效、一次有效）给浏览器插件配对；查看已配对设备并撤销；下方「站点规则库」可改名 / 停用启用 / 删除规则（旧版指纹有标记）。
- **浏览器采集插件**（Chrome / Edge，开发者模式加载 `app/extension/`）：在任意网页点图标 → 读当前页已渲染 HTML → 自动查站点规则：命中则一键按规则采集；未命中则弹窗内逐项勾选模块（可同时保存规则）→ 入库。详见下方「浏览器采集插件（M6.7，v0.9.0）」。

## 测试

在 `归墟/app` 下运行（均使用临时数据目录，不污染 `data/`）：

```bash
./.venv/Scripts/python.exe tests/smoke_test.py          # 76 项：v0.1/v0.2 内核与接口冒烟
./.venv/Scripts/python.exe tests/test_protect.py        # 86 项：M2 密级 / 受保护 / 导出拦截 / 合规
./.venv/Scripts/python.exe tests/test_web_capture.py    # 73 项：M1 网页抓取（夹具站点 + 安全/失败路径）
./.venv/Scripts/python.exe tests/test_capture_ext.py    # 67 项：M3 多类型采集 / 图片本地化 / 批量 / 元素
./.venv/Scripts/python.exe tests/test_ai.py             # 60 项：M4 AI 网关 / 确认卡 / 台账 / mock
./.venv/Scripts/python.exe tests/test_presentation.py   # 88 项：M5 总结页 / 标签 / 关系谱（含关键词关系谱 10 项）/ 相似 / 工作台
./.venv/Scripts/python.exe tests/test_m6.py             # 133 项：M6 文本入库 / 图文笔记 / 备份 / kbpack / 脚本 / 界面 v5 对齐
./.venv/Scripts/python.exe tests/test_sniffer.py        # 115 项：v0.8 结构嗅探 / 预览 SVG / 复用接口 / 异常与出站策略 / 采用排除切换
./.venv/Scripts/python.exe tests/test_page_modules.py   # 58 项：M6.6 模块清单（含内嵌 PDF·Markdown 默认采用 / 全页区域补全）/ 按勾选抓取 / 站点规则库 / v5 结构分析卡片
./.venv/Scripts/python.exe tests/test_plugin.py         # 157 项：v0.9 插件配对/令牌/Origin/预检/渲染后采集/指纹 v2/规则管理/文档直采/R2 + v0.13.6 模块统计 / 定位蓝框
./.venv/Scripts/python.exe tests/test_audit_fixes.py    # 29 项：2026-12-25 审计回归（确认令牌并发只放行一次 / 规则库损坏容错 / 原子写与临时文件清理 / 句柄关闭 / 规则单次读盘）
./.venv/Scripts/python.exe tests/test_offline_media.py  # 29 项：正文图片 / 视频 / 音频本地化 + 附件读取接口（200/MIME/Range 206/穿越与 XSS 拒绝）+ 导出内嵌 + 前端渲染
./.venv/Scripts/python.exe tests/test_item_ops.py       # 102 项：条目快捷操作（锁定 / 复制 / 移入回收站）+ 新建弹窗（v0.11.0 正文办公块，v0.12.0 扩为七类）+ 附件下载安全与白名单 + 附件「点文件名用本机默认程序打开」接口（200 / 400 / 404 / 500 open_failed / GUXU_OPEN_NOOP）+ 正文右侧栏大纲与附件模块 + 附件行下载按钮 + 页签栏全宽 + 50% 阈值标签 + 办公编辑器挂载点 + v0.13.9 页签栏右端「折叠信息区 / 展开信息区」按钮（#btnInfoFold / .tabs-fold / #detail.info-folded / localStorage gx_info_fold）
./.venv/Scripts/python.exe tests/test_office.py        # 116 项：v0.10.0 新建办公文件五类（文档 .docx / 表格 .xlsx / 画图 单页 .pptx / 数据表 .xlsx / PPT .pptx）：创建 / 打开 / 保存往返 / 外部软件改写后读回 / 冲突与锁定 / 回滚 / 旧条目兜底 / 许可证与静态断言
./.venv/Scripts/python.exe tests/test_office_blocks.py # 80 项：v0.11.0 知识文档正文内办公块（文档 / 表格 / 画图 / 数据表 / PPT；v0.12.0 静态断言同步七类）：新建块不改条目数 / 原件落本文附件 / 五类保存往返与外部库重读 / 外部改写读回 / 冲突 409 / 损坏 422 / 缺失 404 / 超限 413 / 锁定只读 / 回滚 / 删除块 / 复制知识文档副本独立 / 旧独立接口兼容
./.venv/Scripts/python.exe tests/test_office_mind_chart.py # 55 项：v0.12.0 正文办公块新增图表（.xlsx 原生图表）/ 思维导图（.xmind 双格式）：vendor 与许可证校验和 + 静态断言 + 创建 / 打开 / 保存往返 / 标题文件名同步 / 外部改写读回 / 损坏 422 / 极限清洗 / 锁定只读 / 副本独立 / 删除 / 旧接口兼容
./.venv/Scripts/python.exe tests/test_body_workbench.py # 50 项：v0.13.0 / v0.13.1 / v0.13.4 / v0.13.5 / v0.13.7 / v0.13.8 / v0.14.0 正文工作台（含独立办公文件「正文即编辑器」、点文字直接编辑无整篇黑框、图片对象浮条、嵌入文档白底无纸张卡片、去来源引用块、代码区 / 代码块）（静态断言：铺满 / 资料区比例 X 与左右 3X / 吸顶 / 蓝工具栏 / 图文工具栏按钮与下拉 / 嵌入 API / 工具栏搬迁兜底 / 草稿暂存与恢复 / 代码区节点模型·标题栏·复制降级·菜单命令·键盘与粘贴边界 / 草稿与快照不带标题栏 + 接口：正文保存版本与冲突 / 版本快照 / 七类块标记 / 锁定拒绝 / 操作日志）
node tests/test_md_render.js                             # 37 项：正文 Markdown 渲染（本地图片 / 外链包裹图片 / 视频 / 音频 / 转义 / 路径穿越 / 来源引用块过滤 / 代码区围栏渲染与语言标签映射 / 围栏往返）
```

共 18 套 1400 项断言（`smoke_test.py` 76 + 上述 17 套，含 `test_regressions_2026_12_25.py` 26 项）+ 前端渲染脚本 37 项，全部使用临时数据目录、默认不联网。

## 正文工作台（v0.13.0）

**布局（三条固定 + 铺满；v0.13.1 起正文资料区按 X / 3X / 3X 比例留白，见下「资料区比例（v0.13.1）」）**
- v0.13.0 详情面板不再 780px 居中限宽：`.detail-inner, .detail-inner.has-toc{max-width:none;margin:0;padding-left:36px;padding-right:36px}`（≤1460 窄屏同样铺满）；**v0.13.1 起正文页签的 `.detail-body` 左右内边距归零，改由 `.md-main` 按 `--doc-x` 留白（顶部 X、左右各 3X）**；正文页签仍保留右侧「大纲 / 附件」栏（宽屏可见）。
- **固定的红框（页签栏）**：`#detailTabs.detail-tabs` 改为 `position:sticky; top:var(--tabs-top)`；`.detail-top` 固定在顶栏下方（sticky top:0）；`syncTabsPad()` 实测顶栏高度与页签栏高度，写入 `#detail` 的 CSS 变量 `--tabs-top`（= 顶栏高）、`--bar-top`（= 顶栏高 + 页签高）、`--tabs-pad`（页签文字左缘），上下滚动正文时页签栏一直在顶部。
- **固定的蓝框（蓝工具栏 `#bodyBar`）**：位于页签栏与正文之间（`<div class="body-bar" id="bodyBar" hidden></div>`），`position:sticky; top:var(--bar-top)`、全宽白底、高 48px。**打开什么正文就显示什么编辑工具**：
  - 默认 / 初始 = 知识文档的**图文编辑模式**（`body-edit.js` 挂载）：左侧工具组 —— 撤销 ↶ / 重做 ↷ ｜ 段落样式下拉（正文 / 标题 1–3）｜ 字号 / 加粗 B / 斜体 I / 下划线 U / 删除线 S / 文字颜色 ｜ 左对齐 / 居中 / 右对齐 ｜ 项目符号 / 编号 / 引用 ｜ 插入表格 / 插入图片 / 分隔线；右侧 —— 状态「已保存 / ● 未保存 / 只读」、保存、~~插入 ▾~~（v0.13.3 已删除）、**菜单 ▾**。
  - 打开正文里的办公块卡片（点卡片「打开编辑」）或打开独立办公文件条目（如实测条目「333」）→ 蓝工具栏内容切换为该编辑器自带的工具条（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT 各自的工具条由 `office-core.js` 搬进 `#bodyBar` 并加 `.in-bar`，右侧追加 `.oe-tail`：块标题 · 状态 · 下载 · 保存 · 返回正文 / 关闭），正文编辑区改为嵌入的编辑器舞台 `#bodyStage`；关闭后蓝工具栏还原为图文编辑工具条。
  - 切到其它页签（总结 / 结构化数据 / 版本 / 操作日志）时蓝工具栏隐藏并清空。
- 正文页签（图文模式）的容器 `#mdWrap`（`#mdArticle` + 右侧大纲）与嵌入模式互斥；嵌入模式隐藏 `#mdWrap`。进入嵌入编辑器后 `revealStage()` 自动把 `.detail-pane` 滚动到舞台正好贴在吸顶栏（顶栏 + 页签 + 蓝工具栏 ≈ 152px）下方。

**「插入 ▾」与「菜单 ▾」（取代旧 `#ofIns` 插入条）**
> **v0.13.3 变更**：蓝工具栏右侧「插入 ▾」按钮与下拉（`#beIns` / `#beInsPop` / `data-bk` / `.bb-btn.ins`）已按用户批注「删除这个插入」整体删除（见下文「正文蓝工具栏删除『插入』（v0.13.3）」）。下面关于「插入 ▾」的说明保留作为历史记录；当前界面右侧只有「已保存 · 保存 · 菜单 ▾」。
- `#ofIns` 与 `data-ofk` 旧插入条已从 `app.js` / `office.css` / 样式与测试中全部移除；插入入口改为蓝工具栏右侧「插入 ▾」下拉 `#beInsPop`：**＋ 文档 / ＋ 表格 / ＋ 图表 / ＋ 画图 / ＋ 数据表 / ＋ 思维导图 / ＋ PPT**（`data-bk = doc|sheet|chart|draw|table|mind|ppt`，每项标后缀 `.docx / .xlsx / .xmind / .pptx` 与「插入到正文（属于本文，不新建独立条目）」）。选一类 → `insertOfficeBlock(kind)`：先校验锁定、若正文有未保存修改先保存 → 打开「在正文中新建办公块」弹窗（`openNewFileModal(kind, it.id)`）→「插入并开始编辑」后创建块并自动进入嵌入编辑器（`openBlockEditor`）。下拉靠近窗口底部时自动向上展开（`.bb-pop.up`）。
- 「菜单 ▾」下拉 `#beMenuPop`（`data-bm`）：保存正文（Ctrl+S）/ 撤销（Ctrl+Z）/ 重做（Ctrl+Y）/ 查看历史版本（切到「版本」页签）/ 复制为 AI 上下文（复制正文 Markdown 到剪贴板）/ 导出 Markdown 文件（`exportItem()`）。

**图文编辑模式（`app/web/body-edit.js`，新增）**
- 进入正文页签且未锁定 / 未打开嵌入编辑器时，`BodyEdit.mount(bar, article, …)` 把 `#mdArticle` 设为 `contenteditable=true` 并挂上蓝工具栏；`mdToHtml(..., { edit: true })` 在编辑态输出原子块（办公块卡片、图片 figure、视频 / 音频 figure 均 `contenteditable="false"`，带 `data-md-raw`）与对齐块（`<p align="center">` → `<tg style="text-align:center">`），其余标题 / 段落 / 列表 / 引用 / 表格 / 分隔线 / 行内（粗体、斜体、下划线、删除线、上下标、高亮、文字颜色、换行）与只读渲染一致。
- 工具栏按钮走 `document.execCommand`（加粗 / 斜体 / 下划线 / 删除线 / 对齐 / 列表 / 编号 / 引用等）或自写 DOM 操作（段落样式、文字颜色、插入表格、插入图片、分隔线），每次改动 `markDirty()` 置「● 未保存」并压入历史栈（撤销 / 重做，上限 100 步）。
- 保存：`editHtmlToMd(article, itemId)` 把编辑区 HTML 转回 Markdown（标题 / 段落 / 粗体 / 斜体 / 行内 HTML 白名单 u·s·sub·sup·mark·br·span[color] / 对齐段落 / 列表 / 引用 / 表格 / 分隔线 / 图片 / 视频音频 / 办公块标记行 `<!--office-block:blk_xxx-->` 原样保留，普通文字中的 `# * - |` 等转义），`PATCH /api/v1/items/{id}` 带 `expected_version`（后端 v0.11.0 起即支持，无接口变更）；`version_conflict` / `item_locked` / 网络失败均 toast 提示且保留编辑内容；成功后更新 `state.item`、版本号角标、草稿清空，刷新列表。
- 快捷键：Ctrl+S 保存、Ctrl+Z 撤销、Ctrl+Y / Ctrl+Shift+Z 重做；粘贴一律转纯文本；`beforeunload` 有未保存修改时提醒。
- 离开保护：切换页签 / 打开另一条目时若有未保存修改，弹窗「正文有未保存的修改」——「继续编辑 / 放弃修改 / 保存并切换（保存并打开）」；切换条目或打开嵌入编辑器时先保存再继续。
- 重渲染不丢字：改分类 / 标签等触发 `renderDetail()` 时，`BodyEdit.destroy()` 把未保存内容暂存为 `state.bodyDraft = { itemId, md, html }`，重渲染后按 `html` 原样装回并保持「● 未保存」。

**嵌入办公编辑器（`app/web/office-core.js`，脚本自增能力）**
- `O.open(idx)`（独立办公文件）与 `O.openBlock(itemId, blockId)`（正文办公块）在正文工作台里改为**嵌入模式**：`enterEmbed()` 把编辑器外壳放进 `#bodyStage`（`.oe.is-embed`，隐藏原 `header.oe-top`），`mountOffice` 之后把编辑器自带的工具条（`.oe-tb / .mm-tb / .ch-tb / .dt-tools / .dr-tools`）搬进 `#bodyBar`（`has-office` + `.in-bar`），并追加 `.oe-tail` 动作组（`#oeTailT` 标题、`#oeTailState` 状态、`#oeTailDl` 下载、`#oeTailSave` 保存、`#oeTailBack` 返回正文 / 关闭）；`refreshTail()` 随保存状态实时更新。
- 关闭：`O.close()` / `#oeTailBack` —— 无修改直接关闭；有修改弹三选一「继续编辑 / 放弃修改 / 保存并返回正文（保存并关闭）」；关闭后调用 `O.onEmbedClosed(state)` → `app.js` 重渲染正文页签、蓝工具栏恢复图文编辑工具条，并给刚编辑的办公块卡片加 `.ofb-flash` 高亮 + 滚动到可见位置，卡片标题与预览同步为最新内容。
- 重渲染不打断：改分类 / 标签等导致 `renderDetail()` 重跑时，先 `OfficeUI.detachEmbed()` 把外壳与蓝工具栏内容取下、新 DOM 生成后 `OfficeUI.reattachEmbed()` 原位装回（编辑器实例、未保存内容、撤销历史都不丢）；正在编辑独立办公文件或办公块时，重渲染后若不是同一块则走 `closeEmbed` 正常收尾。
- 工具栏搬迁兼容：`office-canvas.js`（画图 `#drTools` / PPT `#ppTb`）、`office-chart.js`（`#chTb`）的运行时控件查询改为「先在编辑器根节点找，找不到再到蓝工具栏里找」（`root.querySelector(s) || (tbEl ? tbEl.querySelector(s) : null)`）；表格 / 数据表 / 思维导图原本就是把工具条元素取成引用再绑事件，搬迁后照常工作。
- 独立办公文件条目（v0.10.0 旧条目，如「333」）：`openItem` 检测到 `item.office.editable` 且非 `opts.editor === false` 时自动嵌入打开；**v0.13.4 起「正文」就是编辑器本身**（不再显示 `#ofHero`「打开编辑器」卡片与只读预览，嵌入态隐藏「关闭」按钮、Esc 不关闭；从其它页签切回「正文」会自动重新进入编辑器）。

**资料区比例（v0.13.1，用户批注：顶部 X、左右各 3X、右侧大纲与附件区）**
- 变量：`.workspace > .detail-pane{--doc-x:clamp(20px, 2.2vw, 40px)}`（X 随窗口宽度小幅伸缩：1424 宽约 31px、1920 宽封顶 40px；左右固定为 3X 的精确比例）。
- 正文资料区：`.detail-inner.detail-body:has(.md-wrap){padding-left:0;padding-right:0}` + `#tabBody{padding-top:0}` + `.md-wrap{gap:0}`；`.md-main{padding:var(--doc-x) calc(var(--doc-x) * 3) 40px}`，`.md.md-edit{padding-top:0}` ⇒ 正文内容顶部距蓝工具栏下沿 **X**，左缘距详情面板左缘 **3X**，右缘距右侧大纲栏 **3X**（大纲栏隐藏的窄屏 ≤1460 时左右各 3X 居中）。实测 1920 宽：X=40、左右各 120、正文宽 858；1424 宽：X≈31、左右各 94、正文宽 750。
- 右侧「大纲与附件」区：随 `.detail-body` 去掉左右内边距后贴详情面板右缘；`.md-toc` 吸顶位置 `top:calc(var(--bar-top,97px) + 48px + var(--doc-x))`（与正文资料区顶部对齐），高度由 `sizeSideToc()` 改为 `面板可视高 − (吸顶栏 + 蓝工具栏 + X) − 18`，滚动时大纲 / 附件不再被视口底部截断。
- 嵌入办公编辑器：`.body-stage{margin:var(--doc-x) calc(var(--doc-x) * 3) 0; height:calc(100vh - var(--bar-top,97px) - 48px - var(--doc-x) - 120px)}`，与文档资料区同样的 X / 3X 留白，一屏内完整可见；`revealStage()` 改为按舞台 `margin-top` 解析出的 X 与 `#detail` 上的 `--bar-top` 计算目标位置（蓝工具栏下沿 + X）。
- 其它页签（总结 / 结构化数据 / 版本 / 操作日志）保持原 36px 左右内边距与 18px 顶部内边距不变；`renderDetail` 头部区域（标题 / 元信息 / 页签 / 蓝工具栏）仍为全宽。

**文件改动与版本**
- `app/web/index.html`：版本号 `?v=0.13.0`（副标题 v0.13.0），在 `office-mind.js` 之后引入 `body-edit.js?v=0.13.0`。
- `app/web/app.js`：`renderDetail / renderTabBody / switchDetailTab / openItem / syncTabsPad` 改造；新增 `leaveBodyEditForEmbed / mountBodyEdit / openBlockEditor / openOfficeItem / insertOfficeBlock / onBodyMenu / onOfficeEmbedClosed / bindBodyOfficeActs / revealStage`；`mdToHtml / mdInline / mdImageBlock / mdMediaBlock / officeBlockCard` 编辑态支持；`mdInline` 修复颜色 span 正则、补转义 / 斜体 / 行内白名单。
- `app/web/body-edit.js`（新增）、`app/web/office-core.js`、`office-canvas.js`、`office-chart.js`、`app/web/app.css`、`office.css`、`app/tests/test_body_workbench.py`（新增 37 项）及 7 套既有测试的版本号 / 静态断言同步。
- 后端**无改动**（沿用 v0.11.0 的 `PATCH /items/{id}`、办公块接口与锁定接口）。

**验证**
- `tests/test_body_workbench.py`（37 项）：静态断言（铺满 / 吸顶 / `#bodyBar` 位置 / 图文工具栏按钮与下拉 / `body-edit.js` 往返与保存 / `office-core.js` 嵌入 API 与三选一 / `office.css` 嵌入样式 / 工具栏搬迁兜底 / 草稿暂存与恢复 / `mdToHtml` 编辑态）+ 接口（建条目、PATCH 正文 200 且版本 +1、重读、409 version_conflict、版本快照 ≥2、插入 doc 块带标记、PATCH 保留标记行、锁定后 PATCH 409 item_locked、解锁、七类块均追加标记、操作日志 edit ≥2 且含 lock/unlock）。
- 无头 Chrome 150 + CDP（真实服务 8766 + 临时数据副本，`验收截图_v0.13.0/` 01–23）：正文全宽 36px 内边距、页签与蓝栏滚动 900px 后紧贴吸顶；图文编辑 —— 选中文字加粗、居中、插入分隔线与表格 → 「● 未保存」→ 保存 v2（服务端 `**要加粗的文字**`、`<p align="center">`、表格 Markdown 均无多余 `<br>`）→ 刷新后加粗 / 居中 / 表格 / 分隔线仍在；插入 ▾ 七类（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT）逐类弹窗 →「插入并开始编辑」→ 蓝工具栏变对应工具条 + `.oe-tail` → 文档块输入保存（块标题 / 文件名 / 卡片预览更新）→ 返回正文蓝栏恢复图文工具条；未保存保护三选一（切页签 / 切条目 / 切模板 / 嵌入块有未保存修改）；菜单 ▾ 6 项（历史版本、复制为 AI 上下文 toast、导出）；嵌入编辑中改分类不被打断；改分类触发重渲染时图文草稿原样恢复并仍为「● 未保存」；图文未保存时点插入 ▾ → 自动先保存正文再弹窗 → 插入表格块后嵌入表格编辑器 → 返回正文；独立办公文件「333」打开即嵌入、关闭回正文、可再次进入；全流程无 JS 异常。
- 回归：全量 18 套 1367 项断言（新增 36 项；`test_item_ops` 100、`test_office` 116、`test_office_blocks` 80 静态断言同步，`test_body_workbench` 36 等）+ 前端渲染 21 项，全部通过。
- 说明：图文编辑是「Markdown ⊆ HTML 子集」的往返 —— 经过编辑并保存后，正文中超出该子集的写法（如复杂内嵌 HTML、脚注、任务列表等）会被归一化为标准 Markdown；仅阅读不保存则原样不动。正文右侧保留大纲 / 附件栏；嵌入编辑器舞台高度为 `calc(100vh - 150px)`（最小 420px），窗口较矮时会随详情面板一起滚动（进入时会自动对齐到吸顶栏下方）。

## 独立办公文件正文即编辑器（v0.13.4）

**用户批注**：截图是独立办公文件条目「333」（文档 · Word .docx）的「正文」页签 —— 红框圈住的是「文档 · Word (.docx) … 打开编辑器 / 下载原件」卡片，蓝框圈住的是只读的正文预览（「文档原件：附件/333.docx…」+ 表格）。蓝字：「蓝色框住的是文档，但是一个嵌入体实现的，修改时需要通点上面红框的打开编辑器才能编辑修改，这是错的。我要的是，直接在画面中编辑，像 WORD 一样，点哪里直接修改，不要通过打开编辑器才能操作。」

**改动（`app/web/app.js` / `office-core.js` / `app.css`）**
- `renderTabBody()` 正文分支：对 `it.office.editable` 的独立办公文件条目（`of && window.OfficeUI`）**直接提前返回** ——
  - 不再渲染 `#ofHero` 卡片和 `btnOpenOffice`（`ofHero` / `btnOpenOffice` 代码已删除）；也不渲染 `it.body` 里的只读 Markdown 预览与右侧大纲栏。
  - `#tabBody` 加 `.of-only`，内容区只留 `<div class="body-stage" id="bodyStage">`（等待时显示「正在打开编辑器…」），并自动调用 `openOfficeItem(it.id)`（从其它页签切回「正文」时由这里的 30ms 定时器触发；首次打开条目仍由 `openItem` 的 `autoOffice` 定时器触发）。
  - `#bodyBar` 保持显示并加 `has-office`（空白等编辑器接管），不挂图文工具栏（`BodyEdit` 不激活）。
  - 失败保护：`_officeFail` 记录「编辑器未能打开」（`onOfficeEmbedClosed(null)` 时写入，`openItem` 与 `doSwitchDetailTab('body')` 清零重试）；失败时舞台显示「编辑器打开失败：请检查该文件是否损坏，或刷新页面后重试」，不再自动重试。
- `office-core.js`：
  - `refreshTail()`：`st.embed && !st.blockId`（独立办公文件条目嵌入态）时 `bk.hidden = true` —— 右侧只显示「标题 · 状态 · 下载 · 保存」，**没有「关闭」按钮**（正文就是编辑器，没有只读预览可回）。
  - `O.close()`：`st.embed && !st.blockId` 直接 `return` —— 会话内 Esc 不关闭编辑器；切页签 / 换条目仍走 `O.closeEmbed(after)`（`closeNow → leaveEmbed → after`）。
  - `askEmbedClose()`：保存按钮文案 `保存${st.blockId ? '并返回正文' : (st.embed ? '并离开' : '并关闭')}`（独立办公文件在嵌入态离开时为「保存并离开」）。
- `app.css` 末尾 v0.13.4 段：`.detail-inner.detail-body > #tabBody.of-only{padding-top:0}`（舞台顶部与资料区一致按 X 留白）、`#tabBody.of-only .body-stage > .detail-loading` 占位样式、`.of-fail` 失败提示颜色。
- 知识文档（普通条目）的正文仍为图文编辑模式（蓝工具栏 + `BodyEdit`），正文里的办公块卡片仍可点「打开编辑」进入嵌入编辑器 —— 不变。

**行为变化一览**

| 场景 | v0.13.3 及之前 | v0.13.4 |
|---|---|---|
| 打开独立办公文件条目（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT） | 自动嵌入编辑器；点「关闭」后回到「打开编辑器」卡片 + 只读预览 | **自动进入编辑器且无「打开编辑器」卡片 / 只读预览**；正文 = 编辑器，点哪改哪 |
| 嵌入态右侧动作组 | 标题 · 状态 · 下载 · 保存 · 关闭 | 标题 · 状态 · 下载 · 保存（隐藏「关闭」） |
| 在独立办公文件编辑器里按 Esc | 关闭编辑器回正文卡片 | 不关闭（对话框 / 编辑器内部 Esc 逻辑照旧优先） |
| 切到「总结 / 结构化数据 / 版本 / 操作日志」再切回「正文」 | 回到只读预览卡片（需再点「打开编辑器」） | 自动重新进入编辑器 |
| 有未保存修改时切页签 / 换条目 | 三选一：继续编辑 / 放弃修改 / 保存并关闭 | 三选一：继续编辑 / 放弃修改 / **保存并离开** |

**验证**
- `test_body_workbench.py` 36 → 37 项（新增静态断言：`app.js` 含 `of && window.OfficeUI` / `box.classList.add('of-only')` / `_officeFail` / 「正在打开编辑器…」 / 「编辑器打开失败：请检查该文件是否损坏」 / `if (!embedOn && !fail && !skipMount)` / `if (!st) state._officeFail = state.item.id`，且 `id="ofHero"`、`btnOpenOffice` 不再存在；`office-core.js` 含 `const stand = !!(st.embed && !st.blockId)` / `bk.hidden = stand` / `if (st.embed && !st.blockId) return;` 与「保存并离开」文案；`app.css` 含 `#tabBody.of-only{padding-top:0}`）；8 套测试版本号升 0.13.4；全量 18 套 1368 项 + `test_md_render.js` 21 项全过。
- 无头 Chrome 150 + CDP（1440×900，临时服务 8766 + 临时数据副本，`验收截图_v0.13.4/` 01–05）：打开条目「333」→ 自动进入嵌入文档编辑器（`#bodyStage .oe.is-embed`、`#bodyBar #docTb.in-bar`、`barClass=body-bar has-office`、`barH=48`），`#ofHero` / `#btnOpenOffice` / `#mdWrap` 均不存在，`#tabBody.of-only`，`OfficeUI.isEmbedOpen()=true (kind=doc)`，11 个 `contenteditable=true` 块（标题 / 正文 / 表格单元格）、舞台矩形 `left 130 / top 175 / 678×477`；把光标点进正文块末尾输入「直接编辑-01」→ 状态「● 未保存」→ 点「保存」→ 状态「已保存」、后端 `GET /items/kb_20261225_0012/office` 版本 3 → 4 且 model 含新文字；按 Esc → 编辑器仍打开、`#oeTailBack` 仍隐藏；切到「总结」→ 编辑器收起（`embedOpen=false`、蓝栏隐藏）→ 切回「正文」→ 自动重新进入编辑器（`inBar=true`、无 `ofHero`）；打开别的条目「22」→ 是普通图文编辑（`hasBodyTb=true`、`ofOnly=false`）→ 再打开「333」→ 自动进入编辑器且内容含已保存的「直接编辑-01」；改分类触发 `renderDetail()` → 编辑器保持（`embedOpen=true`、`editors=1`、`inBar/tail` 齐全）；控制台仅既有 `/favicon.ico` 404，无 JS 异常。

## 代码区 / 代码块（v0.14.0）

**用户要求（一份长规格「代码区 / 代码块（Code Block）v1.1」+ 一张批注截图）**

截图中在正文蓝工具栏「— 分隔线」与右侧「已保存 / 保存」之间用红框手写「代码区」，要求「在编辑工具栏添加【代码区】功能菜单」。

**节点模型（`app/web/app.js` → `codeBlockHtml` / `mdToHtml`）**

```html
<div class="code-block" data-language="cmd" data-label="…" data-empty="0">
  <div class="code-block__header" contenteditable="false">
    <span class="code-block__label" title="CMD">CMD</span>
    <button class="code-block__copy" type="button" title="复制代码" aria-label="复制 CMD 代码">…</button>
  </div>
  <pre class="code-block__body"><code class="language-cmd">…纯文本…</code></pre>
</div>
```

- `mdToHtml` 遇到 ```` ``` ```` 开头的行 → 取 `info` 首个词作为 `data-language`（无语言 = `plaintext`），正文按行收集到下一个围栏为止（`\n` 连接、原样保留空格与缩进），输出上面的节点；`<code>` 一律 `esc()` 转义，`language-xxx` 类名经 `codeNormLang` 清洗（仅 `[a-z0-9+#.-]`）。
- **文案优先级**：`data-label` > 映射表（plaintext / text / txt → text；cmd / bat / batch → CMD；powershell / ps1 → PowerShell；bash / sh / shell / zsh → Bash；python / python-repl / py → Python；javascript / js → JavaScript；json → JSON；sql → SQL）> 大写 language > text；标题栏标签 `title` 与复制按钮 `aria-label`（「复制 X 代码」）同步更新（`BodyEdit.code.sync(block)` 可单独刷新）。
- **标题栏是编辑器 chrome**：不进 Markdown（`editHtmlToMd` 只序列化 `<code>` 里的纯文本为围栏：```` ```lang\n正文\n``` ````，`plaintext` 省略语言，正文含 ```` ``` ```` 时外层改用四个反引号），不进选区 / 复制内容 / 撤销快照 / 草稿（`commitHistoryNow` 临时去掉 `.is-copied`）。

**工具栏菜单（`app/web/body-edit.js` → `TOOLBAR_HTML` / `cbMenuState` / `cbMenuHtml` / `cbTogglePop`）**

- 「分隔线」后新增 `<button class="tb-btn txt tb-code-btn" id="beCodeBtn" aria-haspopup="true" aria-expanded="false">代码区<svg class="ic car">…</svg></button>`；下拉 `#beCodePop.bb-pop.code-pop[role=menu]` 固定定位（`position:fixed`，按钮下方 / 放不下翻到上方，始终收在视口内）。
- 三个命令（`data-code`）：
  - **包裹选区为代码区**（`cbWrap`）：无选区或选区只有空白时置灰（右侧提示「先选中文字」）；单段 / 跨段选中 = 前缀留原块 + 新代码块（块间以 `\n` 衔接）+ 后缀留原块；在代码块内部部分选中 → 拆为 pre 块 + 新代码块 + post 块；`language` 继承选中范围内首个代码块的 `data-language`，否则 `plaintext`；光标落到新块末尾；整组只占**一条撤销事务**。
  - **插入代码区**（`cbInsert`）：光标所在块为空段落时原位转换成代码区，否则插在光标块之后，文末不在段落时自动补 `<p><br></p>`；新块用 `lastCodeLang`（上次在菜单里选过的语言，初始 `plaintext`），光标进入首行偏移 0，占位「输入代码…」；单条撤销。
  - **取消代码区**（`cbUnwrap`）：光标不在代码块内时置灰（提示「光标放到代码区里」）；替换为普通 `<p>`，行间换行写成 `<br>`，**文字 100% 保留**，光标尽量保持在原偏移位置；单条撤销。
- **语言胶囊**（`data-clang`）：`text / CMD / PowerShell / Bash / Python / JSON / SQL`；当前代码块的 `data-language` 高亮（`.on`），点击写入 `data-language`、清掉 `data-label`、同步标签与 `code.language-xxx`（`cbSetLang`），同时更新 `lastCodeLang`；单条撤销。未选中代码块时点语言只记 `lastCodeLang`（供下一次插入）。

**复制（`cbOnCopyClick` / `cbCopyPlain` / `cbFallbackCopy`）**

1. 优先 `navigator.clipboard.writeText(正文纯文本)`；
2. 被拒 / 不可用 → 屏幕外 `position:fixed` 的隐藏 `<textarea>` + `document.execCommand('copy')`，复制后恢复原选区并把焦点还给按钮；
3. 仍失败 → `toast('复制失败，请手动选择代码复制')`，不出现对勾；
4. 成功：按钮加 `.is-copied`（复制图标隐藏、对勾图标显示），**1.5 秒**后复位，连续点击重置同一个计时器（`btn._copyTimer`）；`#codeCopyLive[aria-live="polite"]` 播报「代码已复制」；**不改文档选区，焦点留在复制按钮**。
5. 空代码区（`data-empty="1"`）：复制按钮 `aria-disabled="true"`、透明度 0.4，点击不复制也不反馈；输入内容后 `aria-disabled` 移除、占位消失、复制立即可用。

**编辑与交互边界（`onKeyDown` / `onPaste` / 捕获监听）**

- 进入代码区后 `Enter` 插入 `\n` 不退出；`Tab` 在光标处插入两个空格；`Shift+Tab` 当前行 / 选中各行减少缩进（去掉最多 2 个前导空格，或 1 个制表符）；块首按 `Backspace` 优先取消代码区（文字保留为段落）。
- 粘贴：光标在代码区内一律按纯文本插入（保留空格 / 制表符 / 换行，不带格式、不新建块）；在普通正文粘贴带 `<pre><code>` 的内容（`cbPasteCodeInfo` 用 `DOMParser` 识别）→ 视为代码区插入，只取 `<code>` 正文与 `class="language-xxx"` / `lang-xxx` / 宿主 `data-language` / `data-label`，外部标题栏文字不进正文。
- 标题栏：`mousedown` 捕获拦截（非复制按钮）`preventDefault + stopPropagation`，点标题栏空白不改选区；`user-select:none` + `contenteditable="false"`，全选（`selectAllChildren`）结果不含标签与复制按钮文字；`click` 捕获把 `.code-block__copy` 的点击交给 `cbOnCopyClick`。

**样式（`app/web/app.css` 末尾 v0.14.0 段）**

- CSS 变量：`--code-header-height:36px`、`--code-header-bg:#F4F4F5`、`--code-header-fg:#52525B`、`--code-header-border:#E4E4E7`、`--code-header-btn-hover:#E4E4E7`、`--code-bg:#1E1E1E`、`--code-fg:#E6E6E6`、`--code-focus-ring:#2E4642`；`html[data-theme="dark"]` 覆盖为 `#2A2A2E / #A1A1AA / #3F3F46 / #3F3F46 / #141416 / #E6E6E6`。
- 容器圆角 12px + `overflow:hidden`；标题栏 flex 左右分布、左内边距 16px、右 8px、1px 底线；标签无衬线 12.5px / 500；复制按钮 28×28（`::after{inset:-2px}` 热区 ≥32px）、圆角 6px、透明底、hover 浅灰底、`:focus-visible` 2px 描边、`:disabled`/`[aria-disabled]` 0.4；正文区 `max-height:480px; overflow:auto; white-space:pre;` 等宽 12.5px / 1.7（长代码块只滚正文，标题栏不动；超长行横向滚动）；空态 `[data-empty="1"] code::before{content:"输入代码…"}`。

**版本与测试**

- `index.html` 全部 `?v=`、副标题与 9 套测试版本号升 `0.14.0`。
- `test_body_workbench.py` 42 → 50 项（+8 条 v0.14.0 静态断言：节点模型 / 标题栏与复制按钮 / CSS 变量与深色主题 / 菜单命令与语言胶囊 / 复制三级降级与单计时器 / 键盘与粘贴边界 / 围栏序列化与四个反引号 / 导出 `code` API）；`test_md_render.js` 23 → 37 项（+14 条：围栏渲染为 `.code-block` + 标题栏 + 复制按钮 + `<pre><code>` 顺序、无语言默认 plaintext、HTML 转义、行内代码不受影响、`codeLabelOf` 映射表、`data-label` 覆盖、未知语言大写、空代码块 `aria-disabled`、`python-repl` → Python、非法 lang 清洗 …）。
- 全量 18 套 1400 项 + `test_md_render.js` 37 项全部通过。

**实测**（无头 Chrome 150 + CDP，1920×1080；临时服务 8766 + 临时数据副本；条目新建自 `# 代码区验收` + `cmd` 围栏；截图 `验收截图_v0.14.0/` 01–06，48 项断言全过，控制台无异常）

- 01 初始：工具栏「分隔线」后可见「代码区 ⌄」（未被横向裁切）；`cmd` 围栏渲染为 `.code-block[data-language="cmd"]`，标题栏高 36px / 底 `#F4F4F5` / 1px 底线 / 左 16 右 8、标签「CMD」无衬线 12.5px 500 `#52525B`、复制按钮 28×28 圆角 6px 透明底、正文 `#1E1E1E` / 字 `#E6E6E6` / `max-height:480px` / 等宽字体、`white-space:pre` 保留缩进。
- 02 复制：剪贴板只有正文纯文本（含空格 / 缩进 / 换行，不含标题栏）；原选区「Alpha beta」不变、焦点留在按钮；图标切对勾 + `aria-live` 播报「代码已复制」；连点两次仍保持对勾（单计时器），约 1.5s 复位；`writeText` 被拒 → 隐藏 textarea + `execCommand('copy')` 仍复制成功；彻底失败 → toast「复制失败，请手动选择代码复制」，不对勾、无未捕获异常。
- 03 菜单：光标在 `cmd` 块内 → 取消可用 / 包裹置灰 / 插入可用，语言胶囊 CMD 高亮，菜单在视口内；切 `python` → `data-language=python`、标签 Python、`aria-label`「复制 Python 代码」、`code.language-python`，正文不变，撤销一步回 `cmd`。
- 04 包裹选区（跨两段半行）：`Alpha ` 留段落、选中片段进新代码块（`beta gamma\nDelta`，块间换行衔接）、` epsilon` 留段落；新块标题栏「text」/ 复制按钮自动生成，光标在块末；保存 Markdown 只含围栏正文；撤销 / 重做恢复；在 `cmd` 块中间选中 → 拆为 `ping ` + 新块 `127.0.0.1 ` + `-n 3\n  echo ok` 三个代码块，language 继承 `cmd`、文字不丢；跨三段合并为同一代码块、前后余留保留为段落。
- 05 取消代码区：替换为普通段落，`ping 127.0.0.1 -n 3` 与 `  echo ok` 之间为 `<br>`，文字 100% 保留、标题栏与容器移除，光标保持原位（偏移 4）；Markdown 写为 `<br>` 段落（`mdToHtml` 往返一致）；撤销后代码区与标题栏完整恢复。
- 06 长代码块（60 行，含 1 行 400 字符）：正文区纵向滚动（`scrollHeight > clientHeight ≤ 480`），标题栏位置不动、仍在正文上方；横向滚动条出现且不移动标题栏；深色主题变量（`#2A2A2E / #A1A1AA / #141416 / #E6E6E6 / #3F3F46`）生效。
- 其它：Enter 换行 / Tab 插两空格 / Shift+Tab 退两格 / 块首 Backspace 取消；粘贴 `<pre><code>`（带外部标题栏）识别为代码区（`cmd` → CMD）、只取正文，代码区内粘贴按纯文本保留制表符；点击标题栏空白不改选区、全选不含标题栏文字；`data-label` 覆盖映射；Markdown 往返 3 例；菜单选 `sql` 后插入沿用 SQL，保存 PATCH 成功后 `正文.md` 写入两个围栏（```` ```cmd ```` 与 ```` ```sql ````，不含 `code-block` / 标题栏 / 复制按钮），刷新重开两个代码区结构与标签（CMD / SQL）全部还原。

## 安全闸门 · 切库守卫 · 请求令牌 · 历史版本（v0.15.0）

**需求来源**：上一轮交付《归墟条目详情工作区_功能与接口文档.md》§5.3 的验收口径（P0-1 R-1 安全缺口 / P0-2 切库拦截 + 保存冲突三选一 + aria-live / P0-3 请求令牌 / P1-1 版本历史 3 个后端接口），按用户指定顺序一次落地。

**改了什么**

- **P0-1 安全闸门（`app/web/app.js` → `onBodyMenu('ctx')`）**：
  - 正文蓝工具栏「菜单 ▾ → 复制为 AI 上下文」不再绕过闸门，统一读服务端 `/items/{id}` 返回的 `export_blocked / export_blocked_reason`；受保护白名单 → 提示「该条目处于「受软件保护」状态（白名单）：禁止复制为 AI 上下文…」，敏感库 → 提示「当前条目位于敏感库：禁止复制为 AI 上下文…」，`copyText` 零调用（不写剪贴板）。
  - 编辑中（`BodyEdit.isActive()`）改为读 `BodyEdit.getMarkdown()`：未保存时提示「已复制 AI 上下文（编辑中内容，尚未保存）」，已保存时提示「已复制 AI 上下文（当前正文 Markdown）」。
  - 顶栏 `#btnCtx` 仍走 `GET /items/{id}/export?format=md`（服务端 403 拦截，前端 toast 错误信息）；导出按钮 / 图文笔记按钮逻辑不变。
- **P0-2 切库拦截 + 保存冲突三选一 + aria-live（`app.js` / `body-edit.js` / `office-core.js`）**：
  - `#libSelect.onchange`：先把下拉框恢复为原库（`sel.value = prev`），若嵌入办公编辑器开着 → `OfficeUI.closeEmbed(() => go())`；若正文有未保存修改 → `BodyEdit.unsavedBox(() => go(), '并切换知识库')`（继续编辑 → 弹窗关闭、不切库、文字保留；放弃修改 → 切库；保存并切换知识库 → 保存成功后再切库）；无修改直接切库。`go()` 开头 `invalidateDetailRequests()` 作废旧库所有在途详情请求。
  - `BodyEdit.save(after)`：PATCH 撞 409 `version_conflict` 时不再只弹 toast → 弹 `conflictBox(inst, after)` 三选一：**继续编辑**（弹窗关闭、草稿保留、仍为「● 未保存」）/ **复制我的修改**（`#cfCopy`：`editHtmlToMd` 取编辑区 Markdown 交 `copyText`，提示可先粘贴保存）/ **重新加载最新（放弃我的修改）**（`#cfReload`：清 dirty、调 `reloadLatestItem(id, after)` 拉服务端最新重绘，成功后继续原动作 `after` —— 打开 / 切换 / 切库；失败回滚为未保存）。
  - `unsavedBox(after, actLabel)` 的保存按钮改为 `save(after)`，让「保存并切换知识库」撞冲突后选「重新加载最新」仍能继续切库。
  - `#beState`（图文编辑）、`#oeState`（嵌入办公编辑器工具栏）、`#oeTailState`（独立办公文件右侧动作组）三个状态元素补 `role="status" aria-live="polite" aria-atomic="true"`，状态变化可被读屏播报。

- **P0-3 请求令牌防串条（`app.js`）**：`state.reqSeq = { open, summary, similar, events, versions }` + `reqToken(kind)`（领新令牌）/ `reqStale(kind, tok)`（是否已作废）/ `invalidateDetailRequests()`（切库或关闭详情时全部作废）。`openItem` 响应、自动打开办公编辑器定时器、错误 toast；`loadSummary` / `loadSimilar`；日志页签 `events`；版本页签 `versions` 均在写状态前校验令牌 + `state.item.id`，快速点 A → B 时 A 的慢响应直接丢弃。
- **P1-1 历史版本（后端 `app/server/services/versions.py` + `routers/items.py`；前端 `app.js` / `app.css`）**：
  - 新增 3 个接口（只读列表 / 单版本读取 / 恢复为新版本）：`GET /api/v1/items/{item_id}/versions`（`current_version / count / versions[{version,title,updated_at,chars,sha256,current}]`，倒序，坏快照跳过，当前版快照缺失时读 `正文.md` 兜底）、`GET /api/v1/items/{item_id}/versions/{version}`（`markdown` 不含 YAML 头；不存在 404 `version_not_found`，坏快照 500 `version_corrupt`）、`POST /api/v1/items/{item_id}/versions/{version}/restore`（body `{expected_version}`：缺参 / 非整数 / 同版本 400 `bad_request` / `same_version`，锁定 409 `item_locked`，版本不符 409 `version_conflict`，不存在 404）。
  - 恢复语义：把目标旧快照正文交给 `core.update_item` —— 版本 +1、写新快照 / 清单 / 索引 / 日志，旧快照全部保留；标题 / 分类 / 主题 / 标签等元数据不变；追加 `version_restore` 事件（`{version, restored_from, via: "version"}`），操作日志文案「恢复历史版本」。
  - 前端版本页签：调 `GET /versions` 画工具条（旧版 / 新版下拉 + 「对比差异」+ 统计）、每个版本的查看 / 收起（懒加载单版本 Markdown）、非当前版「恢复为此版本」；`versionLineDiff` 用 LCS 动态规划做行级差异（超大文档退化为首尾匹配 + 中段删 / 增），输出 `+` 增 / `-` 删 / 未变行；恢复前 `confirmBox` 说明「保存为新版本 vN、旧快照保留、元数据保持不变」，正文有未保存修改时先走 `unsavedBox`；恢复成功后重绘详情 / 版本列表 / 列表。接口不可用（`ok:false`）时回退 `renderVerLegacy` 原静态「当前版本」页（外观不变）。
- **样式（`app/web/app.css` 末尾 v0.15.0 段）**：历史版本工具条 / 版本卡 / 差异行（`.vd-add` 绿底、`.vd-del` 红底、`.vd-same` 中性、`.vd-sig` 行首 `+ / - / 空格`）。
- **版本与测试**：`index.html` 全部 `?v=` 与副标题升 `0.15.0`，8 套测试版本断言同步；新增 `app/tests/test_workspace_v015.py`（42 项：静态断言 + 端到端：建条 → 3 版本 → 列表 / 读取 / 404 / 缺当前快照兜底 / 恢复校验 400·409·404 / 恢复升版与事件 / 元数据保持 / 锁定拒绝 / 受保护与敏感库 `export_blocked`）；新增 `app/tests/test_workspace_diff.js`（8 项 Node 单测：`versionLineDiff` 相同 / 替换 / 增 / 删 / CRLF / 空版 / 转义 / 超 4000 行退化）。
- **实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本，正式 8765 未动；截图 `验收截图_v0.15.0/` 01–15，35 项断言全过）：受保护条目菜单拒绝且 `copyText` 零调用；未保存复制取编辑区内容；切库三选一（继续编辑不切库、放弃修改切敏感库、保存并切换先升版再切库）；保存冲突三选一（继续编辑 / 复制我的修改 / 重新加载最新），切库保存撞冲突后「重新加载最新」自动继续切库且服务端正文未被覆盖；快速点 A（延迟 900ms）→ B 最终只显示 B，A 的慢总结 / 慢日志不写入 B；版本列表 / 查看 v1 / v1 → 当前版差异 / 确认恢复为新版本（v1..vN 快照全在）/ 版本接口 503 时回退静态页。`test_md_render.js` 37 项、`test_workspace_diff.js` 8 项、全量 19 套 Python 测试（含新增 `test_workspace_v015.py` 42 项）全部 `FAIL 0`。
- **冲突与取舍**：① 未触碰他人未提交的 6 个后端文件与未跟踪文件；版本逻辑独立成 `services/versions.py`，只在 `routers/items.py` 注册路由。② `conflictBox` 为 `body-edit.js` 内部函数，不对外暴露。③ 恢复只还正文、不改元数据，避免恢复旧标题等引发白名单哈希 / 标签统计连锁变化。④ 旧服务没有 `/versions` 接口时自动退回原静态页，不阻断阅读。⑤ 批量跑测试时 `test_m6.py` 出现一次进程返回码 1（单独重跑 133 项全过，与本次改动无关，疑似并发扫描导致的偶发）。

## 对照语雀的体验补充（v0.16.0）

**需求来源**：`归墟对比语雀与功能追加复述模板.md` —— 只补「单机、轻量、和正文编辑强相关」的 7 项；不直接复刻云协作 / 分享链接 / 评论 @ / AI 聊天 / Office 内核替换 / 假回滚按钮。

**改了什么**

- **总结引用回跳（`app.js`）**：`paintSummaryTab` 的引用小标签输出 `.sum-cite[data-cite-ref]`（`title` 写明跳到哪个小节）；点击 → `jumpToCitation(ref)` 从 `summary.citations[ref].heading` 取标题 → 切回「正文」页签 → 在 `h1..h6` 里按文字匹配并加 `.ref-flash`（黄底 2.6 秒）+ `scrollIntoView` + toast；找不到 / 旧总结 / 办公编辑器嵌入中各有中文提示。
- **快捷键帮助（`body-edit.js`）**：菜单「快捷键」→ `showKeysPanel()` 只读弹窗，按「保存与撤销 / 文字格式 / 代码区 / 选中图片时 / 插入与查找」5 组列真实键位（18 个），不列没做的功能。
- **统一「＋ 插入」下拉 + 斜杠命令**：`#beAddDd/#beAddBtn/#beAddPop`（表格 3×3 / 图片 / 分隔线 / 代码块，调用 `insertTable / insertImageFile / insertHr / cbInsert`，旧工具栏按钮原样保留）；空段落只输入 `/` 时自动弹出 `#beSlashPop`（8 项：表格 / 图片 / 分隔线 / 代码块 / H1 标题 / 引用 / 项目符号 / 编号，↑↓ 选择、Enter 执行、Esc 关闭、Tab 收起）；执行时先删占位 `/`，并保证光标落在仍连在正文里的节点（修复删除占位后光标丢失导致表格 / 引用插入无效）；段落有其它文字或光标在代码区里不触发。
- **粘贴 / 拖入图片**：`paste` 读 `clipboardData.files` 中的图片、`drop` 按落点（`caretRangeFromPoint`）插入，统一走 `insertImageFile`（≤ 2 MB、`data:image/(png|jpeg|gif|webp|bmp|avif)` 校验、随正文保存）；一次多张只插一张并提示；非图片文件拖入拦下浏览器默认行为并提示「只支持拖入图片文件」；代码区粘贴仍纯文本；普通文字粘贴不变。
- **本机收藏 / 置顶**：`favKey / favList / isFav / toggleFav`，键 `gx_fav_v1_<库ID>`，只写 `localStorage`（不调任何接口、不改密级 / 白名单 / 导出）；列表每行右侧星标 `[data-action="fav"]` + 详情标题行 `#btnFav`（已收藏 / 收藏）；收藏条目在 `applyItemFilter` 置顶到最前且不改变其余顺序；刷新保留、切库互不相通。
- **页内查找 Ctrl+F**：`#findBar/#findInput/#findCount/#findPrev/#findNext/#findClose`；仅当焦点在 `#detailPane` 内且无弹窗时接管（左侧搜索框 / 弹窗 / 办公编辑器嵌入态让给浏览器）；只扫 `#tabBody` 文本、跳过 `button / script / style / .fig-bar / .code-block__header`；用 `CSS.highlights` 把全部匹配标黄并自动选中当前一处；Enter 下一处 / Shift+Enter 上一处；切页签自动关闭；Esc 关闭时把选区收成光标（避免再敲字误替换匹配词）并清空高亮；只读不写正文。
- **高亮 / 清除格式 / 格式刷**：工具栏新增「高亮」「清格式」「格式刷」；高亮把同段选区包 `<mark>`（已在高亮内再点 / Ctrl+Shift+H 取消；选区正好是整段高亮外沿时也取消，不产生 `<mark><mark>` 套娃）；清格式只拆选区内的行内格式标签（b/strong/i/em/u/s/mark/sub/sup/span/font，链接与行内代码保留）；格式刷捕获光标的加粗 / 斜体 / 下划线 / 删除线 / 高亮 / 颜色，拖选目标文字松手即覆盖套用，Esc 取消；不做字号 / 字体族 / 复杂背景色 / 图片缩放（序列化会丢的假按钮不做）。Markdown 白名单：`<mark>` 与 `<span style="color:#rrggbb">` 往返保真。
- **工具栏自动换行（`app.css` 末尾）**：控件增多后在 1440 宽下 `.body-tb-main` 原本要把「代码区 / 引用 / ＋插入 / 表格 / 图片 / 分隔线」横向滚出视野，现改为 `flex-wrap: wrap` + `overflow: visible`（正文蓝工具栏高约 77px，两行全部可见），`.md-toc` 与 `.body-stage` 的高度 / 吸顶偏移同步按 78px 调整。
- **版本与测试**：`index.html` 全部 `?v=` 与副标题升 `0.16.0`，8 套测试版本号同步；新增 `app/tests/test_workspace_v016.py` 32 项；全量 19 套 Python 测试 1398 项、`test_md_render.js` 37 项、`test_workspace_diff.js` 8 项全部 `FAIL 0`。
- **实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本，正式 8765 未受测；截图 `验收截图_v0.16.0/` 12 张，62 项断言全过）：引用回跳与找不到提示、快捷键浮层 5 组 18 键、高亮保存重载 / 再点取消 / 快捷键两次不套娃、加粗→清格式保留文字、颜色→格式刷套用→Esc 取消 / 无格式提示、颜色 + 高亮保存重载、＋插入 4 项与 Esc 收起、斜杠菜单 8 项 ↑↓ Esc 重唤、默认 Enter 插表格 / ↓ 到图片 / 点引用、非空段与代码区不触发、粘贴 / 拖入图片 / 超过 2 MB 拒绝 / 多图只插一张 / 纯文本粘贴回归 / 保存重载、列表星标置顶零写请求、刷新仍在、详情按钮取消再收藏、按库隔离、Ctrl+F 打开 / 1-3 处计数与 CSS 高亮 / Enter Shift+Enter / 无匹配 / Esc 收成光标 / 列表焦点与弹窗不接管 / 切页签自动关 / 办公嵌入态让位。
- **冲突与取舍**：① 暂缓 4 项（自动保存 + 刷新后草稿恢复：与敏感库「明文不落盘」底线冲突；单机批注：需新增存储与 UI，本轮不做；导出只读副本：导出闸门已由 P0-1 收紧；图片缩放：Markdown 序列化会丢尺寸）——不做假按钮；② 未触碰他人未提交的 6 个后端文件与未跟踪文件；③ 收藏只存在浏览器 `localStorage`，换电脑 / 清缓存不跟随（与「不联网、不改后台」一致）；④ 工具栏自动换行后操作条高约 77px，正文区高度 / 大纲吸顶位置同步按 78px 修正。

## 思维导图节点能力：备注 / 链接 / 标记 / 概要 / 样式 + 大纲（v0.18.0）
- **节点操作条**：选中节点（多选时显示「已选 N 个节点」）上方居中浮出 `#mmNodeBar`（两行：子节点 / 同级 / 父节点 / 编辑 / 删除 + 备注 / 链接 / 标记 / 概要 / 样式）；根节点禁用同级 / 父节点 / 删除；已设置的属性按钮带小绿点；文本编辑时自动收起，滚轮 / 缩放 / 滚动跟随节点；只读态不出现。
- **备注**：多行文本 ≤4000 字，保存走 `SET_NODE_NOTE`，节点上出现备注图标（悬停可看），清除即移除。
- **链接**：仅接受 `http(s)://` ≤2048 字（否则中文提示拒绝），保存走 `SET_NODE_HYPERLINK`，节点上出现可点击的链接图标。
- **标记 / 图标**：复用 simple-mind-map 内置 `iconList` 61 个（优先级 10 / 进度 8 / 表情 20 / 符号 23），同一组互斥、可跨组多选、最多 12 个；清除全部。
- **概要**：单节点概要；按住 Ctrl 多选同级节点 → 生成覆盖区间 `range:[a,b]` 的多节点概要；再次点「概要」可改文字 / 删除；添加后自动恢复原节点选中并刷新小绿点（库会把新建概要节点设为选中，已过滤概要节点并延迟还原）。
- **节点 / 分支样式**：形状（8 种）、节点填充（色板 + 取色器 + 透明）、文字颜色、边框色 / 粗细 0–3 / 线型、分支连线色 / 线型、加粗 / 斜体 / 下划线、恢复默认样式；支持多选一起改。
- **结构操作与撤销**：操作条调用库 `INSERT_CHILD_NODE / INSERT_NODE / INSERT_PARENT_NODE / REMOVE_NODE`；撤销 / 重做后自动清理残留选中标记，避免点不中节点或操作错节点。
- **读写闭环**：后端 `app/server/services/office_mind.py` 重写净化（链接 / 备注 / 标记 / 样式白名单 / 概要 range 越界丢弃）与 `.xmind` 双向映射：标准字段（`href`、`notes.plain.content`、`markers`、`style.properties`、`children.summary + summaries.range`）+ `metadata.json.guxuMind.ext` 保真；XMind 2020+ `content.json` 与 XMind 8 `content.xml` 均支持。
- **Markdown 大纲**：工具栏「复制大纲」「导出大纲」（下载 `<标题>-大纲.md`），中心主题 = `# 一级标题`，分支按层级缩进 `- `，行内符号自动转义。
- **正文彩色文本框（同批）**：`<!--gx-box #RRGGBB-->` … `<!--/gx-box-->` 渲染为 `.gx-box`（6 色 + 自定义取色、选中浮出色条、可删除），编辑 / 只读 / 往返一致；「＋插入」与 `/` 菜单新增「彩色文本框」「思维导图」（正文内直接新建导图办公块）。
- **测试**：`test_office_mind_v018.py` 50 项、`test_office_mind_chart.py` 55 项、`test_office_blocks.py` 全过、`test_body_workbench.py` / `test_workspace_v016.py` / `test_workspace_v017.py` 全过；`test_mind_outline.js` 10 项、`test_md_render.js` 49 项全过；无头 Chrome 63/63（`验收截图_v0.18.0/` 26 张 + `验收结果_v0.18.0.json`）。

## 画板：架构图 / 流程图 / 自由布局（v0.19.0）
- **类型与原件**：新增办公类型「画板」（`kind: board`、`type: board`、扩展名 `.drawio`、图标 `#i-board`），与文档 / 表格 / 思维导图 / 图表等并列；原件为标准未压缩 draw.io XML：`<mxfile host="Guixu" agent="Guixu 0.19.0" compressed="false" version="24.0.0">` + `<diagram id="guxu-board-<mode>">` + `<mxGraphModel>`（页面尺寸 / 网格 / 底色），节点 `mxCell vertex=1`、连线 `edge=1`（`sourcePoint / targetPoint` 自由端点、`<Array as="points">` 折点、`exitX/Y·entryX/Y` 端口、线色 / 线宽 / 虚线 / 箭头 / 标签）。读取兼容压缩 diagram（`base64(deflate(urlencode(xml)))`）、裸 `<mxGraphModel>`、`<object>/<UserObject>` 包装（保留外部 id 并重映射为 `n_*/e_*`）、`visible=0` 跳过、损坏文件中文报错。
- **后端**：`app/server/services/office_board.py`（模型净化：11 种节点 `rect / roundRect / ellipse / diamond / parallelogram / cylinder / document / hexagon / note / text / group`、4 端口 `t/r/b/l`、走向 `orthogonal / straight / curved`、颜色 / 线宽 / 字号 / 虚线 / 箭头 / 对齐白名单；上限 300 节点、600 连线、单边 12 折点、节点文本 2000 字、边文本 200 字、外部单元格 3000）；`office_common / office_service / office_blocks` 注册类型、默认模型、净化、预览摘要（`画板**：流程图 · N 个节点 · M 条连线` + 节点文字 / 连线标签）、正文块与原件的保存 / 读取 / 锁定 / 指纹冲突处理。
- **编辑器**（`app/web/office-board.js`，纯 SVG 字符串渲染）：工具栏「模板（三层架构图 13 节点 / 12 连线 · 审批流程图 6 节点 / 6 连线 · 自由布局便签 6 节点 / 3 曲线 · 清空画布）· 形状 · 插入 · 连线工具 · 抓手 · 撤销重做 · 适应画布 · 缩放 · 导出 SVG / PNG」；画布支持拖节点（20 格吸附）、四角缩放手柄改尺寸（左 / 上边拖动同步改 x/y）、选中节点 4 个端口拖出连线（到节点自动选最近端口，到空白为自由端点）、连线标签圆点拖出 / 拖动折点、框选、Ctrl / Shift 多选、容器拖动带动中心落入的子节点；键盘 Ctrl+Z / Ctrl+Y、Ctrl+D 复制、Ctrl+A 全选、Ctrl+] / [ 层级、Delete / Backspace 删除、Enter 编辑、方向键 1px / Shift 10px 微移、L 连线 / H 抓手 / V 选择、Esc 取消；双击节点就地多行编辑（Enter 提交 / Esc 取消）、双击连线标签就地编辑；右侧属性面板按选区切换：节点（形状 / 填充 / 描边 / 线宽 / 虚线 / 文字色 / 字号 / 加粗斜体下划线 / 对齐 / 上移下移 / 编辑 / 删除）、连线（走向 / 标签 / 线色 / 线宽 / 虚线 / 起点箭头 / 终点箭头 / 编辑 / 删除）、多选混合（删除）、画布（模式 / 底色 / 网格 / 适应 / 清空）。
- **正交路由与叠加层**：无折点正交连线按端点方向生成 S / U 形路径；反向端口若会 180° 折返穿入自身 / 目标，改绕外接包围盒外侧；选择框 / 缩放手柄（仅四角，避开上下左右中点端口）/ 端口圆点 / 折点手柄 / 连线预览 / 框选矩形按固定层级绘制，端口在下、手柄在上，悬停其它节点的端口不会盖住选中节点的手柄；选中切换只改 class 与叠加层不重建节点 / 连线 DOM（保双击与键盘焦点）。
- **导出与嵌入**：导出 SVG 为整图矢量源（内嵌 `.bd-hit / .bd-edge-hit{display:none}` 隐藏交互层，可二次编辑）；导出 PNG 以 `data:image/svg+xml` 载入 2× canvas 输出（兼容页面 CSP，不依赖 `blob:`）；首页「＋」新建菜单八类含画板，正文「＋插入 → 画板」在正文内新建画板块（蓝工具栏 `.bd-tb.in-bar`，可与其他办公块共存），锁定条目经卡片「只读打开」进入只读态（可缩放 / 导出 / 查看，控件禁用、无手柄端口、拖动无效）。
- **测试**：新增 `app/tests/test_office_board_v019.py` 69 项（静态契约 / 净化上限 / 双重转义往返 / 压缩与 `<object>` 外部兼容 / HTTP 独立画板与正文块 / 锁定 409 / 指纹 409 / Node 几何单测）与 `app/tests/test_board_geom.js` 45 项（模板 / 清理 / 正交路由 / 曲线 / 包围盒 / SVG 导出）；`test_body_workbench.py` 50、`test_office.py` 116、`test_office_blocks.py` 80、`test_office_mind_chart.py` 55、`test_office_mind_v018.py` 50、`test_item_ops.py` 102、`test_m6.py` 133、`test_plugin.py` 157、`test_sniffer.py` 115、`test_presentation.py` 88、`test_workspace_v015/016/017.py`、`test_regressions_2026_12_25.py` 26 全过；无头 Chrome 实测 53 项全过（`验收截图_v0.19.0/` 25 张 + `画板导出_v0.19.0.svg/.png` + `验收结果_v0.19.0.json`）。

## 图片工具栏升级（v0.17.0）

**需求**（用户三张批注截图 + 上一轮要求）：① 图片选中的浮动工具条换成语雀那种；② 正文工具栏去掉重复的「表格 / 图片 / 分隔线」等按钮，只留「＋ 插入」入口（代码区也收进去）；③ 图片大小上限从 2 MB 放宽到 100 MB；④ 点「描述」不要弹窗，直接在图片下方居中出编辑框，空的时候灰字提示「添加图片描述」，输入后提示消失。

**做法**（`app/web/body-edit.js`、`app/web/app.js`、`app/web/app.css`）：

- **语雀风图片浮条**：选中图片 → 图片上方 10px 居中浮出白底圆角条（放不下自动翻到图片下方），8 个按钮分三组：`裁剪 · 旋转 · 宽高` | `链接 · 描述` | `对齐 ▾ · 样式 ▾ · 更多 ▾`；选中图片 2px 蓝框 `#3370FF`。
  - 裁剪：遮罩层 + 8 个拖动手柄（`#beFigCrop`）；点框外或 Enter 完成、Esc 取消、滚动 / 改窗口大小退出；没动框不裁剪并提示。
  - 旋转：顺时针 90°，用 canvas 重画后写回 data URL（原来设过宽高则宽高互换）。
  - 宽高：面板输入宽 / 高（16–6000）、勾「锁定比例」时改宽自动算高、应用时高记 `auto` 保持原比例、可「恢复原尺寸」。
  - 链接：弹窗填 `http(s)://`，包 `a[href]`，留空移除。
  - 对齐：左 / 中 / 右；样式：默认 / 圆角 / 描边 / 阴影；更多：替换图片 / 恢复默认样式 / 删除图片（红色 danger）。
  - 属性写在图片上一行 `<!--gx-img w=120 h=300 a=right s=round-->`（默认外观不写，普通图片输出不变）；读写共用 `parseImgMeta`（白名单键值、越界忽略、只作用于紧邻下一张图）；带链接仍写 `[![alt](src)](href)`。
- **工具栏去重**：主工具栏移除「表格 / 图片 / 分隔线」及「代码区 ▾」旧按钮，统一进「＋ 插入」下拉（表格 / 图片 ≤ 100 MB / 分隔线 / 代码块 · 代码区 ›）；点「代码块 / 代码区 ›」展开原代码区菜单（包裹选区 / 插入 / 取消 + 7 种语言），弹出位置在「＋ 插入」按钮正下方；工具栏仍两行、不横向溢出。
- **图片上限 100 MB**：`MAX_IMG_BYTES = 100 * 1024 * 1024`（粘贴 / 拖入 / 下拉 / 斜杠 / 替换 / 提示文案同步）；仍是转 data URL 随正文保存。
- **描述原位编辑**：点「描述」→ 图片下方紧跟 `figcaption.fig-cap-edit`（contenteditable）；空时 `is-empty` 由 `::before` 显示灰色「添加图片描述」，一输入即消失；Enter 或失焦提交写回 `alt`（空描述即清空），Esc 取消；再次点「描述」回显已提交文字；框随图片对齐（默认在图片正下方精确居中，左 / 右对齐时贴齐图片同侧）。

**实测中发现并修掉的 3 个问题**：

1. 保存后 `gx-img` 注释行和图片之间多了一个空行，重新打开条目时宽高 / 对齐 / 样式全丢 → 序列化改为注释与图片同块输出（`<!--gx-img ...-->\n![...]`），读入时空行不再消耗待用属性（兼容旧版带空行的正文）。
2. 重载后 `fig-st-round` 类有了但 `data-fig-style` 属性没回写，导致「样式」菜单显示「默认」、再保存丢样式 → `mdImageBlock` 回写属性，`figStyleOf` 同时兜底按类名判断。
3. 图片右对齐时「描述」框按整个正文宽度居中，跑到离图片 300px 的地方 → 按图片对齐方式设置左右外边距，居中时仍由 `margin:auto` 精确居中。

**测试**：新增 `app/tests/test_workspace_v017.py` 22 项（静态 + E2E）；含版本号的 11 套全部 FAIL 0（v017 22、v016 33、body_workbench 50、item_ops 102、v015 42、m6 133、office 116、office_blocks 80、office_mind_chart 55、plugin 157、sniffer 115）；JS `test_md_render.js` 43 项、`test_workspace_diff.js` 8 项全过；无头 Chrome + CDP 实测 35 项全过（截图 `验收截图_v0.17.0/` 10 张、`验收结果_v0.17.0.json`）。

## 修复保密级别条排版（v0.16.1）

**现象**（用户一张批注截图：信息区「保密级别」整块被红框圈住）：盾牌图标单独占一行、下方依次是「保密级别 + 公开」、说明文字、四个级别按钮，整块只剩堆叠，并与上方白名单行的左右边界不齐。

**根因**：v0.14.1 把标题以下信息区包进 `<div class="detail-info" id="detailInfo">`，而保密级别条的样式写的是 `.detail-inner > .sec-row{display:flex; …}`（要求 `sec-row` 是 `.detail-inner` 的**直接子元素**）。包了一层后选择器匹配失败，`display:flex / gap / padding / 边框 / 圆角 / 渐变底 / hover` 全部丢失；内部的 `.sec-ic / .sec-tx / .sec-opts` 仍是类选择器所以照常生效，于是三个块变成普通块级流竖着排。

**修复（`app/web/app.css` 第 2038–2040 行附近）**：`.detail-inner > .sec-row` → `.detail-inner .sec-row`，`:hover` 同步改后代选择器；其余规则不动。查过全文，只有这一处用了 `.detail-inner >` 直接子选择器，无其它遗漏。

**版本与测试**：`app/web/index.html` 全部 `?v=` 与副标题升 `0.16.1`；9 套测试版本号 + `test_workspace_v015.py` 同步；`test_workspace_v016.py` 加 1 条静态回归（sec-row 在 `#detailInfo` 内、CSS 含 `.detail-inner .sec-row{display:flex` 且不含 `.detail-inner > .sec-row`），32 → 33 项；含版本号的 10 套测试全部 `FAIL 0`（v016 33、body_workbench 50、item_ops 102、m6 133、office 116、office_blocks 80、office_mind_chart 55、plugin 157、sniffer 115、v015 42）。

**实测**（无头 Chrome + CDP，临时服务 8766 + 临时数据副本，`验收截图_v0.16.1/` 4 张 + `验收结果_v0.16.1.json`，11 项断言全过）：1440 宽下 `#v5SecRow` 为 `display:flex`、圆角 12px / 边框 1px / 左内边距 11px / 渐变底恢复；盾牌图标（x 498–524）、文字区（x 533–1151）、四个按钮（x 1160–1356）三段同一行、垂直中心都在 y=393；四个按钮各 46×27px，「公开」黑底高亮；说明文字「默认级别：可正常检索、总结与白名单出站；不附加额外密级提示。」正确；1049 宽（与截图同宽）按钮仍与文字并排不溢出；点「内部」→ 徽标、高亮按钮与 toast 同步；折叠 / 再展开信息区后布局不变。

## 折叠按钮移到标题后面（v0.14.1）

**用户批注（一张截图）**

详情页顶部：红框圈住整行标题「晏纳YANNA长白山矿泉水设计_艺博云天画册设计-站酷ZCOOL」，标题右侧空白处画了第二个红框，旁边红字「**将按钮放在标题后面 折叠信息区不包含标题，信息区**」+ 红色箭头从页签栏右端的「折叠信息区 ^」按钮指向该红框。即：折叠 / 展开按钮移到标题后面；折叠时只收起信息区，标题不收起。

**改了什么**

- **结构（`app/web/app.js` → `renderDetail`）**：
  - `#detailHead` 顶部新增标题行 `.doc-title-row`：`h1#docTitle` + `<button class="tabs-fold" id="btnInfoFold" type="button" aria-controls="detailInfo" aria-expanded="true">`（原在 `#detailTabs` 末尾，已移出；页签栏只留 5 个页签）；
  - 标题以下全部信息包进 `<div class="detail-info" id="detailInfo">`（分类 · 主题 · 来源 · 字数、标签、存放位置 / 条目 ID、白名单、锁定提示、保密级别、一句话总结 `#sumBarSlot`）；
  - `syncInfoFold()` / `toggleInfoFold()` 状态逻辑不变：`#detail.info-folded` → CSS 只隐藏 `#detailInfo`，标题行与 `#docTitle` 始终显示；`aria-expanded`、文案（折叠信息区 ↔ 展开信息区）、箭头翻转、`localStorage.gx_info_fold` 跨条目 / 刷新保持照旧；按钮 `title` 提示改为「折叠 / 展开信息区（分类标签、存放位置、白名单、保密级别、一句话总结）」。
- **样式（`app/web/app.css` 原 v0.13.9 折叠段改写为 v0.14.1 段）**：
  - `.doc-title-row{display:flex; align-items:flex-start; gap:12px; margin:8px 0 12px}`、`.doc-title-row .doc-title{flex:1 1 auto; min-width:0; margin:0}`（标题占满剩余宽，按钮贴标题行最右端 = 正文右缘）；
  - `.detail-head .doc-title-row .tabs-fold{flex:none; margin-top:5px; …}`（沿用胶囊圆角 999px / 26px 高 / 12px 字 / hover 加深 / focus-visible 2px 墨绿描边；`margin-top:5px` 让按钮与 25px 标题第一行垂直居中，超长标题换行时仍贴右并与第一行对齐）；
  - `#detail.info-folded .detail-info{display:none}`、`#detail.info-folded .detail-tabs{margin-top:12px}`（标题行下方 12px 接页签栏）、折叠态按钮浅绿 `#F1F7F5 / #BFD2CC` 逻辑不变；不再有任何隐藏 `#detailHead` / `.doc-title-row` 的规则。
- **版本**：`index.html` 全部 `?v=` 与副标题升 `0.14.1`；8 套测试版本断言同步。
- **测试**：`test_item_ops.py` 两条折叠静态断言改为 v0.14.1 口径（JS：按钮在 `.doc-title-row` 内、`docTitle` 之后、`detailInfo` 之前，`#detailTabs` 不再含按钮；CSS：标题行 flex 样式 + `#detail.info-folded .detail-info{display:none}` 且不存在 `#detail.info-folded .detail-head` / `.doc-title*` 隐藏规则）；总项数不变（102 项）。全量 17 套 1374 项 + `test_md_render.js` 37 项全过（不含他人未跟踪的 `test_regressions_2026_12_25.py`）。

**实测**（无头 Chrome 150 + CDP，1920×1080；临时服务 8766 + 临时数据副本；条目 `kb_20261225_0001`「晏纳天然矿泉水包装设计_青轶设计-站酷ZCOOL」；截图 `验收截图_v0.14.1/` 01–04）

- 展开态（01）：按钮在标题行内、`h1#docTitle` 之后（`btn.parentElement === .doc-title-row`、`row.children[0] === h1`），按钮右缘 = 标题行右缘（误差 0px，x 1749–1848），与标题间距 12px，与标题第一行垂直中心差 0.25px；`#detailTabs` 仅 5 个页签、不含折叠按钮；文案「折叠信息区」`aria-expanded=true`；信息区高 305px。
- 点击折叠（02）：`#detail.info-folded`，`#detailInfo` `display:none`、高 0；标题仍显示、高度 36px 不变，`.detail-head` 高 50px（只剩标题行）；按钮仍在标题行右端、浅绿 `#F1F7F5`、文案「展开信息区」`aria-expanded=false`；页签栏紧跟标题行（间距 12px）；`gx_info_fold=1`。
- 折叠态切到「结构化数据」页签再切回：页签正常切换，信息区保持收起、标题仍在。
- 再次点击（03）：信息区恢复（高 305px ±0）、页签间距恢复、文案回「折叠信息区」、`gx_info_fold=0`。
- 折叠后滚动 280px（04）：页签栏照常吸顶（页签顶 − 面板顶 = 顶栏高），信息区保持收起，标题跟随页面滚出（按钮不吸顶 —— 回到顶部即可展开）。
- 刷新页面重开条目：仍为折叠态（`gx_info_fold=1`），标题保留、信息区隐藏、按钮「展开信息区」；点击后恢复。
- 超长标题换行：标题高 > 1.5 行时按钮仍在标题行右缘（误差 0px）且与第一行中心差 0.25px；控制台无 JS 异常。

## 信息区可折叠 / 展开（v0.13.9）

> **v0.14.1 更新**：按钮已移到标题后面（标题行右端），折叠改为只收起信息区 `#detailInfo`、标题始终保留；以下「按钮在页签栏右侧 / 折叠隐藏 `#detailHead`」为 v0.13.9 初次实现记录，已被 v0.14.1 取代，最新口径见上一节「折叠按钮移到标题后面（v0.14.1）」与文首横幅。

**用户批注（一张截图）**

网页采集条目「晏纳天然矿泉水包装设计_青轶设计-站酷ZCOOL」的「正文」页签：

1. 蓝框圈住标题下方的整块信息区（类型 · 分类 · 主题 · 来源 · 导入时间 · 字数分块、标签、存放位置 / 条目 ID、白名单、保密级别、一句话总结）；
2. 红字「**点击后可以折叠与展开上面的信息区**」+ 红色箭头指向页签栏最右侧的蓝框按钮「**展开/折叠信息区**」。

**改了什么**

- **按钮（`app/web/app.js` → `renderDetail`）**：`#detailTabs` 五个页签（总结 / 正文 / 结构化数据 JSON / 版本 / 操作日志）之后追加
  `<button class="tabs-fold" id="btnInfoFold" aria-controls="detailHead" aria-expanded="…"><span class="tf-tx">折叠信息区</span><svg class="ic"><use href="#i-chevron-down"></use></svg></button>`；
  每次渲染详情后调 `syncInfoFold()` 并按当前折叠状态设置文案 / 箭头，绑定 `$('#btnInfoFold').onclick = () => toggleInfoFold()`（与 `.dtab` 页签点击互不影响，任何页签下都能折叠 / 展开）。
- **状态与行为（`app.js` 新增 `infoFoldState / syncInfoFold / toggleInfoFold`）**：
  - 信息区 = `#detailHead`（`.detail-inner.detail-head`，含标题 `h1#docTitle` 到一句话总结 `#sumBarSlot`）；
  - 折叠：`#detail` 挂 `.info-folded` → `#detailHead{display:none}`，页签栏 `margin-top:24px → 12px` 紧贴顶栏，按钮文案「折叠信息区」↔「展开信息区」、`aria-expanded` true ↔ false、`title` 同步说明；
  - 偏好存 `localStorage.gx_info_fold`（`1` = 折叠）：切换条目、刷新页面后保持；折叠后正文 / 页签 / 蓝工具栏 / 右侧大纲与附件的位置计算（`syncTabsPad()` 写 `--tabs-top / --bar-top`）照常工作，滚动时页签栏与蓝工具栏仍紧贴顶栏吸顶。
- **样式（`app/web/app.css` 末尾 v0.13.9 段）**：
  - `.workspace > .detail-pane .detail-tabs .tabs-fold{position:sticky; right:0; margin-left:auto; …}` 贴右、圆角胶囊、26px 高、12px 字；`:hover` 边框加深；`:focus-visible` 2px 墨绿描边；
  - `.tabs-fold .ic{transition:transform .18s ease}` + `.tabs-fold[aria-expanded="true"] .ic{transform:rotate(180deg)}`（展开时箭头朝上 = 点击收起，折叠时朝下 = 点击展开）；
  - `#detail.info-folded .detail-head{display:none}`、`#detail.info-folded .detail-tabs{margin-top:12px}`、`#detail.info-folded .tabs-fold{color:#2E4642; border-color:#BFD2CC; background:#F1F7F5}`（折叠态按钮浅绿提示可展开）。
- **版本**：`index.html` 全部 `?v=` 与副标题升 `0.13.9`；8 套测试版本号同步（旧标签页刷新即拿到新 JS / CSS）。
- **测试**：`test_item_ops.py` 100 → 102 项（新增 2 条 v0.13.9 静态断言：按钮在 `#detailTabs` 内且位于 `#bodyBar` 之前、`toggleInfoFold / syncInfoFold / info-folded / gx_info_fold` 逻辑齐全；`.tabs-fold` 贴右 / 箭头翻转 / `#detail.info-folded` 隐藏 `#detail-head` 与页签栏上移样式存在）；全量 18 套 1392 项 + `test_md_render.js` 23 项全过。

**实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本；条目 `kb_20261225_0001`「晏纳天然矿泉水包装设计_青轶设计-站酷ZCOOL」；截图 `验收截图_v0.13.9/` 01–04）

- 展开态（01）：按钮「折叠信息区」紧贴页签栏右端（与页签同一水平中线，距面板右缘 26px = 正文左内边距），`aria-expanded=true`，`#detailHead` 显示、高 384px。
- 点击折叠（02）：`#detail` 类变为 `info-folded`，`#detailHead` 计算样式 `display:none`；按钮变浅绿「展开信息区」`aria-expanded=false`；页签栏上移到顶栏下方 12px；`localStorage.gx_info_fold=1`。
- 折叠态滚到正文中部（03）：页签栏与蓝工具栏（图文工具条）照常吸顶，信息区保持收起（截图确认）。
- 刷新后重新打开同一条目（04 前校验）：仍为折叠态（按钮「展开信息区」，`#detailHead` 隐藏，`gx_info_fold=1`），偏好生效；再点一次恢复展开（04）：`#detailHead` 复原高 384px、标题「晏纳天然矿泉水包装设计_青轶设计-站酷ZCOOL」在、按钮回到「折叠信息区」、`gx_info_fold=0`；控制台无 JS 异常。

## 正文去掉来源引用块与编辑区黑框（v0.13.8）

**用户批注（一张截图）**

网页采集条目「3. Python 速览 — Python 3.15.3 文档」的正文页签：

1. 顶层蓝框圈住正文最上方灰底白字块（「来源：https://docs.python.org/… 站点：Python documentation · 抓取时间：2026-12-25T02:55:55+08:00」），画了一个大蓝叉，蓝字「**去除来源（上方灰底白字）不再显示**」。
2. 红色箭头指向编辑区最外圈的黑框，红字「**编辑区不要最外的黑色选择状态**」；下方蓝框箭头也指向同一外框，蓝字「**不要这种边界框**」。

**改了什么**

- **来源块（`app/web/app.js` → `mdToHtml` 引用块分支）**：采集入库时正文.md 顶部会带一段 `> 来源：…` / `> 站点：… · 抓取时间：…` 的引用块，渲染为 `.md blockquote`（灰底 `#F4F4F1`）。现在在引用块分支里识别这段固定格式并直接跳过：`/^来源[:：]/` 且含 `/站点[:：]/` 与 `/抓取时间[:：]/` 且合并文本 ≤ 400 字才过滤，正文里用户自己写的 `> 引用` 不受影响（普通引用照常显示）。
  - 编辑保存（`BodyEdit.save` → `editHtmlToMd`）基于编辑区 DOM 生成 Markdown，因此保存后这段来源引用也会从 `正文.md` 里去掉；来源信息并未丢失 —— 条目元数据 `source.url / site / captured_at`、详情头部「来源」、正文底部「来源链接」都还在。
  - 改分类 / 标签触发重渲染时，草稿 `bodyDraft.html` 里本就没有该块，恢复草稿后同样不出现。
- **编辑区外框（`app/web/app.css` 末尾 v0.13.8 段）**：v0.13.5 虽已给 `#mdArticle` 挂 `.md-edit` 让 `.md.md-edit:focus{outline:none}` 生效，但其它聚焦状态（`:focus-visible` / `:focus-within`）或浏览器旧缓存资源仍可能画出整圈外框；新增强硬规则：
  `#mdArticle, #mdArticle:focus, #mdArticle:focus-visible, #mdArticle:focus-within, .md.md-edit, .md.md-edit:focus, .md.md-edit:focus-visible, .md.md-edit:focus-within { outline:none !important; border:0 !important; box-shadow:none !important; }`
  任何状态都不再给编辑区画外框，点正文就是直接落光标改字。
- **版本**：`index.html` 全部 `?v=` 与副标题升 `0.13.8`（旧标签页刷新即可强制拿到新 JS / CSS），8 套测试版本号同步。
- **测试**：`test_body_workbench.py` 41 → 42 项（新增 1 条静态断言：过滤条件存在于 `mdToHtml`、`#mdArticle:focus-visible` / `.md.md-edit:focus-visible` 强规则存在）；`test_md_render.js` 21 → 23 项（新增 2 条：「来源…站点…抓取时间…」引用块不渲染且后续标题正常；普通 `> 普通引用` 仍渲染为 blockquote）；全量 18 套 1390 项 + 渲染 23 项全过。
- **实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本；条目 `kb_20261225_0004`；截图 `验收截图_v0.13.8/` 01–03）：打开条目后 `#mdArticle` 内 `blockquote` 数 0、全文无「抓取时间」字样、首块由来源引用变为 `H2「3. Python 速览」`；点标题聚焦后 `outline: none`、`border: 0`、`box-shadow: none`；截图确认顶部无灰底块、正文四周无黑框；点标题输入「（实测）」→ 状态「● 未保存」→ 保存「已保存」→ 刷新后标题仍带新增文字、来源块依旧不出现；控制台无 JS 异常。

## 文档正文底色与工作区一致（v0.13.7）

**用户批注（一张截图）**

独立办公文件「333」的「正文」页签：蓝箭头指向文档四周的灰色底，蓝字「**底色为白色，与中间工作区颜色一致，不要特殊标示**」。

**原因**：文档编辑器（`office.css`）原本是全屏编辑器的样式 —— 灰色画布 `.doc-scroll{background:#F1F0EC}` + 白色纸张卡片 `.doc-paper{max-width:820px;border:1px solid #E7E5DF;box-shadow:…;padding:54px 70px 80px}`。v0.13.4 把它嵌进正文工作台后，四周仍露出一圈灰底和纸张边框投影，与白色工作区不一致。

**改了什么（纯样式：`office.css` / `app.css`，JS 与后端零改动）**

- `office.css` 末尾 v0.13.7 段（只作用于嵌入态 `.oe.is-embed`，全屏编辑器不变）：
  - `.oe.is-embed,.oe.is-embed .oe-main{background:#fff}`、`.oe.is-embed .doc-scroll{background:#fff;padding:0 0 64px}` —— 灰色画布变白，内边距归零；
  - `.oe.is-embed .doc-paper{max-width:none;min-height:0;margin:0;padding:0 6px 70px;background:#fff;border:0;border-radius:0;box-shadow:none}` —— 去掉 820px 居中限宽、边框、圆角、投影与 54/70px 大内边距，标题与正文像图文编辑模式一样直接排在白底上（左右各留 6px 给正文块 `.db-in` 的 `margin:0 -6px` 负边距，避免出现横向滚动条）。
- `app.css` 末尾：`.detail-inner.detail-body > #tabBody.of-only .body-stage{background:#fff}` —— 独立办公文件舞台底色也由 `#FAF9F6` 改白（加载提示阶段不再闪暖灰）。
- **测试**：`test_body_workbench.py` 40 → 41 项（新增 1 条静态断言：`office.css` 含嵌入白底三条规则、原全屏 `.doc-scroll` 灰底规则仍在、`app.css` 舞台白底规则）；8 套测试版本号升 0.13.7；全量 18 套 1389 项 + `test_md_render.js` 21 项全过。
- **实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本；条目 333 = `kb_20261225_0012`；截图 `验收截图_v0.13.7/` 01–02）：打开条目自动嵌入文档编辑器；计算样式 `.oe.is-embed` / `.oe-main` / `.doc-scroll` / `.doc-paper` / `#bodyStage` 背景均为 `rgb(255,255,255)`，`.doc-paper` 边框 `0px none`、圆角 `0px`、`box-shadow:none`、`max-width:none`，`padding:0 6px 70px`；文档区无横向溢出（`scrollWidth 692 = clientWidth 692`）；点正文块输入「白底实测」→ 文本变「众多白底实测3333」、状态「● 未保存」，编辑能力不受影响；控制台无 JS 异常。

## 扩展弹窗模块列表：内容统计 + 瞄准定位（v0.13.6）

**用户批注（一张截图，两处蓝字）**

1. 标题下方小字：「**标题下方小字显示内容统计：如：图2张，文字3333字，PDF1件，等**」。
2. 模块行右侧红框：「**每个标题后建议加个瞄准小图标，点击后，左侧页面自动跳到对应标题的位置，另外可以在页面对应位置外侧添加不断闪烁的蓝光来强调突出显示**」。

**改了什么（只动扩展：`popup.js` / `popup.css`，后端零改动）**

- **内容统计（`popup.js` → `itemStats(it)`）**：模块行标题下方不再显示原始内容预览，改为把后端模块字段换算成统计并拼成一行：
  - `images`（图数，image / gallery 兜底用 `count`）→ `图 N 张`
  - `chars`（字数）→ `文字 N 字`
  - `attachment`（内嵌文档）→ `<附件标签> N 件`（如 `PDF 1 件` / `Word 1 件`；kind=pdf 无 attachment 时也给 `PDF N 件`）
  - 其它按类型补：`table` → `表格 N 行`；`list/cards` → `共 N 项`；`form` → `字段 N 个`；`header/nav` → `链接 N 个`；`video/audio/embed` → `视频 / 音频 / 嵌入 N 个`；都没有时退回 `kind_label`。
  - 例子：`图 2 张 · 文字 3333 字` / `PDF 1 件` / `文字 67 字 · 表格 3 行`；原始摘要（含「默认排除」）放进 `.v5st-stats` 的 `title` 悬停提示，信息不丢。
- **瞄准定位图标（`modulesHtml` + `bindModules`）**：
  - 每个 `.v5st-reg` 行末新增 `<button class="v5loc-btn" data-loc="模块id">`，里面是瞄准镜 SVG（圆 + 十字线 + 中心点）；`title`「在页面中定位：页面自动滚到这个区域，并用闪烁的蓝框标出」。
  - `bindModules` 的 `#modList` 点击处理最前面先判 `.v5loc-btn`：命中就 `ev.stopPropagation()` → `locateOnPage(mid)` → `return`，**不会**改动「采用 / 排除」；普通行 / 按钮的切换逻辑保持原样。
  - `locateOnPage(mid)`：置灰防连点 → `chrome.scripting.executeScript({ target: { tabId }, func: gxLocateModule, args: [selector, title, summary] })`；被点行加 `.is-loc`、按钮加 `.is-on` 闪 1.6 秒；返回 `ok:false` 或注入失败时在 `#modMsg` 给提示（找不到元素 / 页面不允许访问）。
- **页面侧定位脚本（`gxLocateModule(sel, label, hint)`，自包含、被序列化注入到被采集页面执行）**：
  1. 清掉上一次的 `.gx-locate-on` 光圈与 `#gx-locate-style` 样式、定时器；
  2. `document.querySelectorAll(sel)` 取可见候选（最多 80 个）；传入模块摘要 `hint`，去掉括号说明后按 ` · ` 拆词，在候选里比文字（`innerText`）/ 链接（`href` / `src`）/ `alt`，对得上的加分；同分优先第一个可见元素 —— 解决「几十段都叫 `.translated`」时总跳到第一段的问题；
  3. `el.scrollIntoView({ behavior: 'smooth', block: 'center' })` 让标签页平滑滚到该区域中间；
  4. 在 `document.body` 绝对定位一个透明光圈：位置 = 元素文档坐标向外扩 8px，`border:2px solid #2F7BFF`、圆角 12px、淡蓝底，`animation: gxLocBlink 1s ease-in-out infinite` 在 3px 薄光与 12px 扩散蓝光间呼吸，`::after` 用 `data-label` 在左上角显示蓝底白字的模块名（如「PDF 附件」）；`z-index` 最高、`pointer-events:none` 不挡点击；
  5. 9 秒后光圈与样式自动移除；再点别的模块会先清掉旧的。
- **`popup.css` 末尾 v0.13.6 段**：`.v5loc-btn`（22×22 圆角小按钮，悬停变蓝 + 淡蓝光晕）、`.v5loc-btn.is-on`（蓝底白图标 + `gxlocpulse` 脉冲）、`.v5st-reg.is-loc`（整行蓝框）、`.v5st-reg-tx > span.v5st-stats`（统计行颜色）。
- **测试**：`test_plugin.py` 152 → 157 项（新增 5 条静态断言：itemStats 统计口径、瞄准按钮只定位不切换、`gxLocateModule` 滚动 + 闪烁蓝框 + 9 秒清理、同选择器按摘要匹配、popup.css 定位样式）；8 套测试版本号升 0.13.6；全量 18 套 1388 项 + `test_md_render.js` 21 项全过。
- **实测**（无头 Chrome 150 + CDP，1280×840，本地模拟页 `.tmp_popup_fixture.html`：左侧 iPhone 17 风格长文章 + 右侧固定 392px 弹窗，`chrome.scripting.executeScript` 用页面内直调桩代替；截图 `验收截图_v0.13.6/` 01–04）：9 个模块行全部渲染统计（`图 2 张 · 文字 3333 字` / `图 2 张` / `PDF 1 件` / `文字 67 字 · 表格 3 行` / `文字 34 字 · 链接 6 个` / `视频 1 个` / `文字 120 字 · 共 5 项` / `嵌入 1 个` / `文字 18 字`），每行 1 个瞄准按钮；点 PDF 附件瞄准 → 页面滚到 y=495 该链接进入视口、光圈包住元素（外扩 8px：108×146 vs 元素 92×130）、`border: 2px solid rgb(47,123,255)`、`animationName: gxLocBlink`、标签「PDF 附件」、采用数仍 7 不变；点正文表格、底部备注、正文内容区同样精准；两个同名 `.translated` 段落里点「第二段独有」→ 光圈落在第二段（hitIndex=1）；把选择器改成不存在的 `.no-such-node` → 行内提示「页面上没有找到这个区域（页面可能已刷新或结构变化），可刷新页面后重试」，不弹光圈；点卡片文字仍正常切换采用 / 排除（7 → 6 → 7）；控制台无 JS 异常。

## 正文「点哪改哪」修正 + 插件弹窗「保存规则 / 抓取入库」拆分（v0.13.5）

**用户批注（两张截图）**

1. **正文编辑**：网页采集条目「原创餐饮品牌设计｜滇味美学直接拿捏」的正文页签，点击中间后出现一圈黑色大框（像整篇被选中成一个整体），蓝字：「错了，中间点击后是一个整体，无法直接编辑。我要的是：点击后像 WORD 一样想改哪里改哪里」。
   - 根因一：`#mdArticle` 没有挂 `.md-edit` 类（v0.13.0 写入 CSS `.md.md-edit:focus{outline:none}` 但 `BodyEdit.mount` 从未加类）→ Chrome 对 `contenteditable` 元素聚焦时套用 `:focus-visible` 默认 2px 黑框，实测 `getComputedStyle(article).outlineStyle = solid 2px`；文字本身可输入，但整圈黑框让人以为整篇被选中。
   - 根因二：正文里的图片 `figure.md-figure` 是 `contenteditable=false` 原子块 —— 点图片既不会移动光标（光标还留在上一个段落，打字会写进旧位置），也不能替换 / 改说明 / 删除，是编辑死区。
2. **扩展弹窗**：未命中规则视图底部原「✓ 抓取规则并抓取入库」二合一长按钮，红框批注「将长按钮拆分成两个功能两个按钮」，蓝框两个按钮「保存规则」「抓取入库」，蓝字「取消勾选『同时保存为站点规则』→ 按钮变为『仅本次抓取（不存规则）』」。

**改了什么**

- **`app/web/body-edit.js`**
  - `mount` 给 `#mdArticle` 加 `md-edit` 类（`destroy` 移除 `md-edit` / `is-ro`）→ 整篇黑框消失；`caret-color:#2E4642`、选区底色、表格最小列宽、空正文占位提示随之生效。
  - 图片对象：点 `figure.md-figure`（≤ 2 MB 的本地 / 内嵌图）即选中 —— `selectFig` 给 figure 加 `.is-sel`（CSS 只框 `img`，绿色 2px 外框 + 轻投影），光标本折到图片后面，弹出浮条 `#beFigBar`（`.fig-bar`）：**替换图片 / 说明文字 / 删除**。
    - 替换图片：走隐藏 `#beFigFile`（≤ 2 MB，png / jpg / gif / webp），读成 data URL 换 `img.src`，并作废外链图原样保留的 `data-md-raw`；保存后写回 Markdown。
    - 说明文字：弹窗输入 alt（写入 `![说明](地址)` 的方括号），Enter 或「保存说明」生效。
    - 删除 / 选中态键盘：选中图片后按 **Delete / Backspace** 删掉这张图（拦截后 `deleteFig`，避免只删到相邻文字）；**Esc** 取消选中；直接打字则落在图片后面（并退出选中态）；点击正文其它位置取消选中。
    - 浮条 `position:fixed` 跟随图片（`positionFigBar` 以 `img` 矩形为基准，上方放不下改放下方；滚动 / 缩放由 `onReposition` 重新定位，滚出视口自动收起）；点浮条不抢选区。
    - 撤销 / 重做：`commitHistoryNow` 拍快照时临时摘掉 `.is-sel`（高亮类不写进正文历史）；恢复快照后清理残留高亮。
  - 空白处也能写：点在正文左右留白 / 底部空白（`.md-main` 内边距，`e.target === mainEl`）时，`onMainDown` 把光标放到纵向最近那一段的末尾 —— 点哪都能接着写。
- **`app/web/app.css`**（末尾 v0.13.5 段）：`.md.md-edit .md-figure{cursor:pointer}`、`.md.md-edit .md-figure.is-sel{outline:none}`、`.md.md-edit .md-figure.is-sel img{outline:2px solid #2E4642;outline-offset:4px;…}`、`.fig-bar`（固定浮条）与 `.fig-bar button` / `.danger`。
- **`app/extension/popup.js`**
  - 未命中规则（`mode=miss`）底部按钮：`取消 | 保存规则 | 抓取入库`；取消勾选「同时保存为站点规则」→ 右按钮文案变为「仅本次抓取（不存规则）」，底部说明随勾选切换。
  - 新增 `saveRuleOnly()`：`POST /api/v1/plugin/rules`（带 `url / html / module_ids / rule_name`），成功进入新视图 `rulesaved`（`ruleSavedHtml / bindRuleSaved`）：「站点规则已保存」回执（规则名 · 站点 · 采用 / 排除 / 规则库条数 / 是否覆盖原规则）+ 「抓取入库」「完成」按钮；点「抓取入库」按当前勾选采集（`save_rule:false`，不重复写规则）。
- **`app/server/services/plugin_capture.py` / `routers/plugin.py` / `app.py`**
  - 新增 `plugin_save_rule(core, url, html, module_ids, rule_name, device)` 与 `POST /api/v1/plugin/rules`：校验 `module_ids`（必填、非空、都属于当前页结构）、规则名（省略则自动命名），`sniff_rules.upsert_rule` 同站点 + 同结构指纹覆盖，**不抓取、不建条目、不联网**；日志 `plugin_save_rule`（不带 item_id）。扩展 Origin 白名单 `_PLUGIN_EXT_PATHS` 加 `/api/v1/plugin/rules`。
- **测试**：`test_body_workbench.py` 37 → 40 项（新增 3 条静态断言：`.md-edit` 由 mount 挂上、图片对象浮条 / 删图 / 撤销快照去高亮、`onMainDown` 留白落光标 + `onReposition`）；`test_plugin.py` 140 → 152 项（+12：popup 按钮拆分静态断言 + `POST /plugin/rules` 成功 / 不建条目不联网 / 日志 / 预检即命中 / 覆盖 / 自动命名 / 空 modules / 未知模块 / 无令牌 / 非扩展 Origin / 空 HTML）；8 套测试版本号升 0.13.5；全量 18 套 1383 项 + `test_md_render.js` 21 项全过。
- **实测**（无头 Chrome 150 + CDP，1440×900；临时服务 8766 + 临时数据副本；截图 `验收截图_v0.13.5/` 01–06）：打开采集条目 → `#mdArticle` 类为 `md md-edit`、聚焦后 `outline:none`、光标色 `rgb(46,70,66)`；点「版权」段末尾输入「（已编辑）」→ 文本变「版权（已编辑）」、状态「● 未保存」；点图片 → `figure.is-sel` + 浮条「替换图片 / 说明文字 / 删除」（只框图片，无整篇黑框）→ 说明文字弹窗 → Esc 关闭弹窗（图片仍选中）；Delete → 图片 9 → 8（未保存）→ 撤销恢复 9；Backspace 同效；选中后打字落在图片后；撤销后无残留高亮类；说明文字 / 替换图片（canvas 生成 PNG）→ 保存 → `已保存`、版本 1 → 2 → 刷新后 alt 与新图仍在；控制台无 JS 异常。扩展弹窗用本地模拟页（`popup.css` + 去掉 `boot()` 的 `popup.js` 副本，392×620）：勾选时按钮 `取消 / 保存规则 / 抓取入库`，取消勾选 → 右按钮「仅本次抓取（不存规则）」；stub `gxApi` 点「保存规则」→ 视图 `rulesaved`「站点规则已保存」，按钮「抓取入库 / 完成」。

## 正文蓝工具栏删除「插入」（v0.13.3）

**用户批注**：截图里红叉标在正文蓝工具栏右侧的「插入 ▾」按钮上，文字「删除这个插入」。

**改动（`app/web/body-edit.js` / `app/web/app.css` / `app/web/app.js`）**
- `body-edit.js` 模板：删除 `<div class="bb-dd" id="beInsDd">` 整块（`#beIns` 按钮 + `#beInsPop` 下拉）及它前面的 `tb-sep` 分隔线；右侧 `#beTbRight` 只剩「`#beState` 状态 → `#beSave` 保存 → `tb-sep` → `#beMenuDd` 菜单 ▾」。
- `body-edit.js` 逻辑：`closePops()` 只关 `#beMenuPop` / 重置 `#beMenu` 的 `aria-expanded`；`openPop()` 只处理菜单（去掉 `which === 'ins'` 分支）；`buildPops()` 只生成 `#beMenuPop` 的 6 项（删除 `ins.innerHTML` 与七类 `data-bk` 按钮、`kinds` 变量）；只读态去掉 `#beIns` 的禁用处理；点击事件删除 `[data-bk]` 与 `#beIns` 两个分支。
- `app.css`：移除 `.bb-btn.ins` / `.bb-btn.ins:hover` 两条绿色描边样式（`.bb-pop` / `.bp-item` / `.bb-menu-item` 等仍被「菜单 ▾」与列表栏「＋」弹出菜单使用，保留）。
- `app.js`：`openNewDocModal` 的副标题由「先建好这篇知识文档，再在正文里插入办公块」改为「先建好这篇知识文档（标题 / 分类 / 主题），创建后直接打开」，说明文案改为「正文可直接用蓝工具栏做图文编辑……需要 Office 文件时从列表栏「＋」新建独立办公文件条目；正文中已有的办公块卡片仍可打开编辑或下载」（不再指向已删除的「插入 ▾」）。底层 `insertOfficeBlock(kind)` 与 `openNewFileModal(kind, forItemId)` 的正文办公块分支代码保留但当前无 UI 入口调用（以后要恢复只需在工具栏或菜单里加回一个入口）。

**功能影响**
- 正文图文编辑工具栏：撤销 / 重做、段落样式、B I U S、文字颜色、对齐、列表 / 编号 / 引用、表格 / 图片 / 分隔线、保存、菜单 ▾（保存正文 / 撤销 / 重做 / 查看历史版本 / 复制为 AI 上下文 / 导出 Markdown 文件）**全部不变**。
- 嵌入编辑器（打开正文里已有的办公块卡片「打开编辑」，或独立办公文件条目）：蓝工具栏仍切换为该编辑器工具条 + `.oe-tail`（标题 · 状态 · 下载 · 保存 · 返回正文 / 关闭），关闭后恢复图文工具栏 —— 不受影响。
- **正文里不再有新增办公块（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT）的入口**：已有办公块卡片照常可打开编辑 / 下载 / 删除（`data-ofb` 绑定保留）；新建办公文件请走列表栏「＋」→ 七类独立办公文件（生成独立条目并直接打开编辑器）；正文里办公块的后端接口 `POST /items/{id}/office-blocks` 未变（测试仍直接调接口验证七类标记）。
- 「新建知识文档」弹窗字段（标题 / 分类 / 主题）与「创建并打开」流程不变。

**验证**
- `test_body_workbench.py` 36 项（断言改为：`body-edit.js` 不含 `beIns` / `beInsPop` / `data-bk=` / 「插入到正文（属于本文，不新建独立条目）」；`app.css` 不含 `.bb-btn.ins{`；原「右侧 状态 / 保存 / 菜单 ▾」保留）全过；`test_item_ops.py` 100、`test_office_blocks.py` 80 等断言同步（描述文字），8 套测试版本号升 0.13.3；全量 18 套 1367 项 + `test_md_render.js` 21 项全过。
- 无头 Chrome 150 + CDP（1440×900，临时服务 8766 + 临时数据副本，截图 `验收截图_v0.13.3/` 01–04）：正文蓝工具栏 `#beIns` / `#beInsPop` / `#beInsDd` / `[data-bk]` 均不存在，右侧文字「已保存 保存 菜单」，左侧 15 个编辑按钮齐全、`contenteditable=true`；选中段落加粗出现 `<b>` 并变「● 未保存」、撤销后 `<b>` 消失；点「菜单 ▾」下拉 6 项完整在视口内（`save/undo/redo/versions/ctx/export`）；列表栏「＋」→ 表格 → 填标题创建 → 自动嵌入表格编辑器（`#bodyBar.has-office`、`#shTb.in-bar`、`.oe-tail`「v0.13.3 验收表格 已保存 下载 保存 关闭」、无 `#beIns`）→ 点「关闭」→ 蓝工具栏恢复图文工具栏（无插入、15 按钮、`#ofHero` 卡片在）；console 仅浏览器自动请求 `/favicon.ico` 的 404（非本次引入，无 JS 异常）。

## 列表栏「＋」弹出菜单（v0.13.2）

**入口与菜单（`#newFileDd` / `#newFilePop`）**
- 点「全部知识」列表栏头部右上角的「＋」（`#btnNewFile`）→ 不再直接弹「新建知识文档」弹窗，而是展开一个下拉菜单（与正文蓝工具栏「插入 ▾」同一套 `.bb-pop` / `.bp-item` 样式，宽度 246px，固定定位跟随按钮右对齐；下方放不下自动向上展开；点菜单外 / Esc / 列表滚动 / 窗口缩放自动收起）。
- 菜单共 **8 项**：分组标题「新建到本库」→ **① 新建知识文档（.md，绿底高亮，第一项）** → 分隔线 → 分组标题「新建独立办公文件（各自一条新条目）」→ ② 文档 .docx ③ 表格 .xlsx ④ 图表 .xlsx ⑤ 画图 .pptx ⑥ 数据表 .xlsx ⑦ 思维导图 .xmind ⑧ PPT .pptx（顺序与正文「插入 ▾」一致）。
- 选 **新建知识文档** → 关闭菜单，打开原「新建知识文档」弹窗（标题 / 分类 / 主题 →「创建并打开」→ 得到一篇普通知识文档，正文里可再插入七类办公块）。弹窗说明文案同步为「点正文上方蓝工具栏右侧『插入 ▾』，选 文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT」。
- 选任一**办公文件**（文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT）→ 关闭菜单，打开「新建独立办公文件」弹窗：上方仍是七类类型卡片（可改选）、类型说明、文件标题（必填）、分类（可空）、主题（默认 通用）→「创建并打开」→ `POST /api/v1/items/new-file {kind, title, category, topic}` 在本库生成一条**独立的办公文件条目**（`office.kind` = 所选类型，`office.editable` = true）→ 自动 `openItem` 打开它，列表栏立即多出这条条目、详情里自动嵌入该类型的编辑器（蓝工具栏换成表格 / 文档 / … 工具条，右侧「标题 · 已保存 · 下载 · 保存」；v0.13.4 起独立办公文件的正文就是编辑器本身，不显示「关闭」按钮，也不再回到只读预览卡片；切到其它页签或别的条目时自动收起编辑器）。
- 与正文「插入 ▾」的区别：正文蓝工具栏「插入 ▾」→ 弹窗标题是「在正文中新建办公块 … 插入到知识文档「<标题>」的正文里」，按钮「插入并开始编辑」→ 走 `POST /items/{id}/office-blocks`（长在正文里、**不新建条目**）；列表栏「＋」→ 办公文件走「新建独立办公文件 … 在本库生成一条新条目，创建后直接打开编辑器」，按钮「创建并打开」→ 走 `POST /items/new-file`（**新建独立条目**）。
- 「导入资料」弹窗顶部「新建空白条目」「新建知识文档」「文本入库」等入口不变；`#btnNew`（隐藏的旧新建条目按钮）不变。

**实现（`app/web/app.js` / `index.html` / `app.css`）**
- `index.html`：`#btnNewFile` 外包 `<div class="bb-dd" id="newFileDd">`，内含 `#newFilePop.bb-pop.new-pop[role=menu][hidden]`；按钮 `aria-haspopup="true" aria-expanded="false"`，title 改为「新建（知识文档 / 文档 / 表格 / 图表 / 画图 / 数据表 / 思维导图 / PPT）」。
- `app.js`：`buildNewFilePop()` 生成 8 项（`data-nnew="knowledge"` + `data-nnew=<kind>`，图标 `#i-book` 与 `NEWFILE_KINDS[k].icon`，右侧后缀 `.md/.docx/.xlsx/.pptx/.xmind`）；`openNewFilePop()` 按按钮 `getBoundingClientRect()` 设置 `position:fixed` 的 `left/top`（右对齐按钮、下方不够高则向上展开）；`closeNewFilePop()` / `toggleNewFilePop()`；`onNewFilePick(v)`：`knowledge` → `openNewDocModal()`，其余 → `openNewFileModal(v)`（不传 `forItemId`）。`boot()` 绑定按钮点击、菜单项点击（`closest('[data-nnew]')`）、`document` 点击外部收起、`resize` / `Escape` / 捕获阶段 `scroll` 收起（忽略菜单自身滚动）。
- `openNewFileModal(kind, forItemId)`：拆成 `stand = !forItemId` 两种文案与提交分支（标题、字段、提示、按钮文字不同），类型卡片 / 描述 / 占位提示沿用同一套 `setKind`；`stand` 分支提交 `/items/new-file` 后 `closeModal → refreshItems → loadLibs → toast('已新建 X：「…」') → openItem(d.item.id)`；`forItemId` 分支保持原 `/items/{id}/office-blocks` 逻辑不变。
- `app.css` 末尾 v0.13.2 段：`#newFileDd{display:flex;align-items:center}`、`#newFileDd #btnNewFile` 白底描边（展开时加深）、`#newFileDd #btnNewFile[aria-expanded="true"]`；`.bb-pop.new-pop{position:fixed;top:0;left:0;right:auto;min-width:246px;max-height:calc(100vh - 16px);overflow:auto;z-index:90}`；`.bb-pop.new-pop .bp-item.first` 绿底描边高亮第一项。

**验证**
- 自动化：`test_item_ops.py`（100 项）、`test_office_blocks.py`（80 项）静态断言更新 —— `index.html` 含 `#newFileDd/#newFilePop`；`app.js` 含 `buildNewFilePop/openNewFilePop/toggleNewFilePop/closeNewFilePop/onNewFilePick/data-nnew/新建知识文档/新建独立办公文件` 与 `api('/items/new-file', { method: 'POST'`（旧断言「不得出现 `/items/new-file`」改为「仅独立办公文件入口使用」）；8 套测试版本号升 `0.13.2`；`test_body_workbench.py` 36 项不受影响；`test_md_render.js` 21 项通过。
- 无头浏览器实测（1440×900，临时服务 8766 + 临时数据副本，截图在 `验收截图_v0.13.2/` 01–06）：列表视图点「＋」→ 菜单 8 项（`knowledge` 新建知识文档 .md 居首，其后 doc/sheet/chart/draw/table/mind/ppt）固定定位弹在按钮下方且完整在视口内 → 点「新建知识文档」打开原弹窗（按钮「创建并打开」），Esc / 点选项后菜单自动收起 → 点「表格」→ 「新建独立办公文件」弹窗（标题「新建独立办公文件 …」，类型卡片 7 个、当前选中 `sheet`、字段 标题 / 分类 / 主题、按钮「创建并打开」）→ 填标题与分类提交 → 条目数 18 → 19、`office.kind=sheet`、自动嵌入表格编辑器（`#shTb.in-bar`、`.oe-tail`「标题 · 已保存 · 下载 · 保存 · 关闭」）→ 再从「＋」选「文档」：嵌入状态下同样创建成功并自动切换为文档编辑器 → 再新建知识文档：正文蓝工具栏为图文模式，「插入 ▾」仍 7 类，选「文档」→ 弹窗为「在正文中新建办公块 …」按钮「插入并开始编辑」→ 插入文档块并嵌入 → 点「返回正文」蓝栏恢复、正文卡片 1 张、块标题正确；console 无 error / 无未捕获异常。

## 图表与思维导图（v0.12.0）

知识文档「正文」页签顶部原有的插入条 `#ofIns` 由五类扩为**七类**：文档 / 表格 / **图表** / 画图 / 数据表 / **思维导图** / PPT（顺序 `doc, sheet, chart, draw, table, mind, ppt`）——**注：v0.13.0 起 `#ofIns` 插入条已移除，七类入口改到蓝工具栏右侧「插入 ▾」下拉（见上文「正文工作台（v0.13.0）」），块的能力与接口不变**；数据归属、标记行、清单、卡片、锁定 / 复制 / 删除 / 回滚规则与 v0.11.0 完全一致，**不新增条目、不替换知识文档**。

**入口与交互**
- 插入条点「＋ 图表」→ 弹窗选「图表 · Excel 原生图表（.xlsx）」→ 填块标题 →「插入并开始编辑」→ 图表编辑器：左侧 SVG 实时预览，右侧「图表数据」表格；工具栏 6 个类型按钮（柱状图 / 条形图 / 折线图 / 面积图 / 饼图 / 环形图）、图表标题输入、显示图例开关；数据表可改类别名、系列名、数值，`＋ 类别` / `＋ 系列` 与每行 ×；饼图 / 环形图只用第 1 个系列（「＋ 系列」禁用并提示）。任何改动即时重画预览并显示「● 未保存」，Ctrl+S / 保存 重建 `.xlsx`。
- 插入条点「＋ 思维导图」→ 弹窗选「思维导图 · XMind 思维导图（.xmind）」（说明写明基于开源 simple-mind-map，MIT 许可证，可免费商用）→ 填标题 →「插入并开始编辑」→ 导图编辑器：画布由 simple-mind-map 渲染（打开时才按需 `import()` 1.6 MB 内核，不拖慢其它页面）；工具栏：结构（思维导图（左右发散）/ 逻辑图（向右）/ 逻辑图（向左）/ 组织结构图（向下）/ 时间轴 / 鱼骨图）、配色（松墨 / 暖棕 / 靛蓝）、↶ 撤销 / ↷ 重做 / 适应画布；画布内：双击节点改文字、Tab 加子节点、Enter 加同级节点、Delete 删除节点、拖动画布平移、滚轮缩放；节点文字编辑框由库自带（vendor CSS 为其 Quill 富文本编辑器样式，导图主体样式由库运行时注入 `<style>`）。默认模型：中心主题 = 块标题 + 3 个「分支主题」。
- 保存后回到正文：卡片图标区分 `#i-chart`（图表，橙色）/ `#i-mind`（思维导图，靛蓝），元信息行写明「标准 Office 原件（.xlsx），WPS / Office 可打开」或「标准 XMind 原件（.xmind），XMind / WPS 思维导图可打开」；卡片「下载」直接取回 .xlsx / .xmind 原件（`.xmind` 已加入附件下载白名单，MIME `application/vnd.xmind.workbook`）。
- 块标题同步：图表保存时取 `model.title`；思维导图取根主题（`root.title` 优先，其次 `model.title`）；块标题与原件文件名 `附件/块-<标题前16字>-<块编号后4位>.<后缀>` 一起更新（旧文件清理），所属知识文档标题 / 类型不变。

**图表（`chart` → `.xlsx` 原生 Excel 图表）**
- 后端 `app/server/services/office_chart.py`（openpyxl 3.1.5，MIT）：可见工作表「图表」A1「类别」、B 列起每系列一列（首行系列名，加粗白字深绿底 `2E4642`、冻结 `B2`），H2 锚定真实 Excel 原生图表对象（`BarChart`（col / bar 横向）、`LineChart`、`AreaChart`、`PieChart`、`DoughnutChart`（holeSize 55））；系列颜色取归墟色板 `2E4642 / B8863B / 3B6FD8 / C0392B / 2F855A / 7C5CBF / 4F7CAC / A14B38`；饼 / 环图只保留第 1 个系列并开启百分比数据标签；隐藏工作表「归墟图表配置」A1 存 JSON `{type, title, showLegend}`。
- 解析（`parse_chart_xlsx_bytes`）：以原文件里实际图表对象类型为准，图表对象缺失（被其它工具另存丢失）时按隐藏配置 / 图例兜底；`data_only=True` 读公式缓存值；非法数值按 0；上限 60 类别 × 8 系列；坏文件 422 `office_parse_failed`。
- 归墟模型：`{title, type: "bar|barH|line|area|pie|doughnut", showLegend, categories: [...], series: [{name, values: [...]}]}`；默认模型为柱状图、类别 1月–6月、系列「销售额」`[12, 18, 15, 24, 20, 28]`。
- 前端 `app/web/office-chart.js`：`OE.chart.mount(root, ctx)`，纯 SVG 预览（`chartSvg`，不引第三方图表库），支持柱 / 条 / 折线 / 面积 / 饼 / 环形，含刻度、网格、图例、百分比标签；数据表用 `input` 事件实时改模型。
- 旧接口兼容：`POST /items/new-file` 的 `kind=chart` **仍保持 v0.9.1 语义**（生成 PNG 柱状图条目，无 office 指针），不被新图表抢占；新的 `.xlsx` 图表以正文办公块 `POST /items/{id}/office-blocks {kind: chart}` 为准。

**思维导图（`mind` → `.xmind`）与开源许可证核实**
- 选型：GitHub `wanglin2/mind-map`（npm 包 `simple-mind-map`，版本 `0.14.0-fix.3`），原样放入 `app/web/vendor/simple-mind-map/`：`simpleMindMap.esm.min.js`（1,605,792 字节，SHA-256 `411e7070c212801c447158d218b6d073d8fe37944ce08eb6641a18adc3070e32`）+ `simpleMindMap.esm.min.css`（24,470 字节，SHA-256 `03b2e175936dc13438fb9cb5c4562d3183ecd090410c6bfdb81d65e07e28ca0e`）+ `LICENSE` + `NOTICE.md`；**未改动上游源码**。
- 许可证核实结论：**MIT License**（`Copyright (c) 2021-2023 The MindMap Team`），允许免费商用、修改、再分发，仅需保留版权与许可声明。核实方式：GitHub 仓库 API 返回 `license.spdx_id = MIT`；仓库 `LICENSE` 原文与本目录 `LICENSE` 一致；npm 包 `package.json` 的 `"license": "MIT"`；再用 npm registry 逐个核对其直接依赖：`@svgdotjs/svg.js` MIT、`deepmerge` MIT、`eventemitter3` MIT、`jszip` MIT OR GPL-3.0-or-later（双许可，按 MIT 使用）、`katex` MIT、`mdast-util-from-markdown` MIT、`pdf-lib` MIT、`quill` BSD-3-Clause、`tern` MIT、`uuid` MIT、`ws` MIT、`xml-js` MIT、`y-webrtc` MIT、`yjs` MIT —— 全部为宽松许可证，可免费商用。文件名、字节数、版本与完整 SHA-256 记录在 `vendor/simple-mind-map/NOTICE.md`。
- 使用边界：simple-mind-map 只负责画布渲染与编辑交互（前端 `office-mind.js` 动态 `import('/vendor/simple-mind-map/simpleMindMap.esm.min.js')`）；`.xmind` 原件的生成与解析由后端 `app/server/services/office_mind.py` 用 Python 标准库（`zipfile` + `xml.etree` + `json`）独立完成，保存时原子重建、外部软件改写后也能读回。库运行时用 `<style>` 注入导图主体样式（页面 CSP 的 `style-src 'self' 'unsafe-inline'` 已允许），ESM 走 `script-src 'self'` 同源加载，未放宽脚本策略。
- `.xmind` 双格式（一份 ZIP 同时写两套，兼容新旧版本）：
  - XMind 2020+：`content.json`（`[{id, class: "sheet", title, rootTopic: {id, class: "topic", title, structureClass, children: {attached: [...]}}}]`）+ `metadata.json`（含归墟自定义字段 `guxuTheme` 记录配色，XMind 忽略未知字段）+ `manifest.json`；
  - XMind 8：`content.xml`（命名空间 `urn:xmind:xmap:xmlns:content:2.0`，`<sheet><topic id structure-class><title><children><topics type="attached">`）+ `meta.xml` + `META-INF/manifest.xml`。
  - 解析优先 `content.json`，缺失 / 失败再读 `content.xml`；`structureClass` ↔ 归墟 layout：`org.xmind.ui.map.unbalanced ↔ mindMap`、`org.xmind.ui.logic.right ↔ logicalStructure`、`org.xmind.ui.logic.left ↔ logicalStructureLeft`、`org.xmind.ui.org-chart.down ↔ organizationStructure`、`org.xmind.ui.timeline.horizontal ↔ timeline`、`org.xmind.ui.fishbone.right ↔ fishbone`；配色存 `metadata.json` 的 `guxuTheme`（`default` 松墨 / `amber` 暖棕 / `indigo` 靛蓝），仅剩 XMind 8 `content.xml` 时配色回退 `default`。
- 归墟模型：`{title, layout, theme, root: {id, title, children: [{id, title, children}]}}`；限制：节点 ≤400、深度 ≤10、单节点标题 ≤200 字（保存时清洗 HTML 标签 / 反转义实体 / 去控制字符 / 空白折叠；非法 id 重新生成；非法 layout / theme 回退；外部 `.xmind` 读取节点 ≤2000）。
- 兼容证据：生成物用 `zipfile` 重读 `content.json` / `content.xml` 校验结构；`test_office_mind_chart.py` 还模拟外部改写（改 `content.json` 根标题并加节点、只留 XMind 8 `content.xml`、写坏原件 422）后读回。

**自动化验证与界面实测**
- `tests/test_office_mind_chart.py`（新增，55 项）：vendor 文件 / LICENSE / NOTICE 校验和与静态断言（七类插入、图标、脚本顺序、附件白名单）；思维导图块创建 → `.xmind` 6 个条目 + `content.json` / `content.xml` 结构 → 打开 → 保存（改结构、配色、根标题、加节点）→ 标题 / 文件名同步 → 重开节点 id 不变 → 下载（attachment + `application/vnd.xmind.workbook`）→ 外部改写 `content.json` 读回 → 仅 XMind 8 `content.xml` 读回 → 损坏 422 → 极限清洗（HTML 标签、重复 id、深度 10、节点 400、非法布局 / 配色）；图表块创建 → 默认柱状模型 + `.xlsx` 结构 → 保存折线图（双系列 / 无图例 / 单元格 / 系列色板 / 隐藏配置）→ openpyxl 重读 → 饼图（只留第 1 系列、百分比标签）→ 外部改单元格读回（99）→ 损坏 422；锁定只读 409；复制知识文档块独立；删除块；非法 kind 文案含 `chart（图表）` / `mind（思维导图）`；旧 `new-file` 兼容。
- 无头 Chrome 实测（真实服务 8766 + 临时数据副本，26 项全部通过；截图在 `验收截图_v0.12.0/`：`70_insert_bar_7kinds.png`、`71_mind_new_modal.png`、`72_mind_editor.png`、`73_mind_editor_saved.png`、`74_mind_card.png`、`75_chart_editor.png`、`76_detail_two_cards.png`、`77_two_cards_scrolled.png`）：新建知识文档 → 插入条 7 按钮 → 插入思维导图 → simple-mind-map 动态 import 渲染 SVG（4 节点）→ **真实双击中心主题 → 编辑框出现 → 全选改字「2026 年度规划（浏览器实测）」→ 点击空白提交** → 点选「分支主题 3」按 **Tab** 新增子节点并输入「浏览器新增子节点」→ 工具栏改「逻辑图（向右）」/ 配色「暖棕」→「● 未保存」→ 保存版本 2（服务端 layout / theme / 新节点 / 文件名同步）→ 关闭回卡片（`#i-mind`、「标准 XMind 原件（.xmind），XMind / WPS 思维导图可打开」）→ 卡片下载 200 + ZIP 头 → 重开持久化一致 → 插入图表 → 默认柱状 6 类别预览 → 点「饼图」6 扇区 + 百分比 → 改标题「渠道占比图」/ 首值 45 / ＋类别 → 保存版本 2 → 卡片（`#i-chart`）→ 下载 200 + spreadsheetml → 重开一致 → 知识文档仍是 `note`、标题不变、正文 2 个占位标记、附件含 `.xmind` 与 `.xlsx`；console 无 error / 无未捕获异常，静态资源全部 200。
- 回归：全量 17 套 1331 项断言（新增 55 项；`test_item_ops` 100、`test_office` 116、`test_office_blocks` 80 静态断言同步七类）+ 前端渲染 21 项，全部通过。
- 说明：本机未安装 XMind / WPS / Microsoft Office 桌面环境做「人工点开」验证；`.xmind` 已按 XMind 2020+ 与 XMind 8 两套格式规范写全并用独立解析往返，`.xlsx` 已用 openpyxl 重读真实图表对象与单元格、并验证外部改写可读回。建议首次使用时在 XMind / WPS 思维导图 / Excel 中各打开一件实物确认。

## 知识文档正文内办公块（v0.11.0）

**概念（比喻）**：知识文档是一个「圈」，办公类文件只能长在这个圈**里面**——它是知识文档【正文】里的一个块（像语雀文章正文里插入的表格 / 画板），不是独立条目，也不能替换知识文档本身。知识文档始终是普通条目（`type=note`、`office=null`）。

**入口与交互**
- 「全部知识」列表左上「新建文件」（及「导入资料」弹窗顶部同名入口）→ 弹窗改为「新建知识文档」：填标题（必填）、可选分类 / 主题 →「创建并打开」→ 得到一篇普通知识文档（不自动弹编辑器）。标题「新建知识文档（正文里可插入文档 / 表格 / 画图 / 数据表 / PPT 办公块）」。
- 打开知识文档 →「正文」页签顶部出现 `#ofIns`「＋ 正文内办公块」插入条（五个按钮：文档 / 表格 / 画图 / 数据表 / PPT；知识文档锁定时按钮全部禁用）→ 点某一类 → 弹窗「在正文中新建办公块」（写明插入到知识文档「<标题>」的正文里；填块标题）→「插入并开始编辑」→ 自动打开全屏编辑器（块模式）。
- 正文里的块渲染为卡片 `.of-block`：类型图标、块标题、类型与扩展名、摘要预览、所属原件文件名 / 大小 / 保存时间、按钮「打开编辑（只读打开）/ 下载 / 删除」。点「打开编辑」重新进入该块的编辑器；「下载」直链本文附件里的 OOXML 原件；「删除」先弹二次确认（写明会移除正文里的这张卡片并删除附件里的原件、只影响这一块、知识文档本身保留），确认后删除该块。
- 编辑器外壳在块模式下：顶栏副标题「正文办公块 · 属于知识文档「<知识文档标题>」· <类型> · <MIME> · 与 WPS / Microsoft Office 兼容」；所属知识文档被锁定时只读打开（隐藏保存、禁用编辑、锁提示「所属知识文档已锁定：…」）。

**数据归属与读写链路**
- 块不存在独立条目：`POST /api/v1/items/{item_id}/office-blocks {kind, title}` 在知识文档正文末尾追加一行标记 `<!--office-block:blk_xxxxxxxx-->`，清单 `清单.json` 的 `office_blocks` 数组登记块摘要 `{id,kind,title,file,format,ext,version,created,saved,size,preview}`；标准 OOXML 原件放在**这篇知识文档自己的** `附件/块-<标题前16字>-<块编号后4位>.<后缀>`。写条目事件 `office_block_create` 与软件日志，不新增条目。
- 打开（`GET /api/v1/items/{item_id}/office-blocks/{block_id}`）：直接解析 `附件/` 原件返回 `{item_id, block_id, title, owner_title, version(块版本), item_version, readonly, file_sig, model, office}`；外部软件改过原件也能读回最新。
- 保存（`PUT …`）：`model + expected_version(块版本) + file_sig` → 重建 OOXML 原件（`.tmp` + `os.replace` 原子替换）→ 更新 `office_blocks` 摘要（文档块标题随 `model.title` 同步块标题与文件名）→ `core.update_item` 更新正文标记并让知识文档版本 +1、正文预览更新 → 事件 `office_block_save` + 日志 `office_block_save`；任一步失败回滚原件字节、清单与正文，不留 `.tmp`。
- 删除（`DELETE …`）：移除正文标记行、清单去项、删原件；知识文档保留。
- 权限与保护：知识文档被锁定 → 新建 / 保存 / 删除块均 409 `item_locked`，打开为 `readonly=true`；冲突 `version_conflict`（知识文档版本）与 `office_changed`（原件 `file_sig` 对不上）；错误码 `bad_kind`(400) / `title_required`(400) / `too_many_blocks`(400，单篇上限 500 块) / `office_block_missing`(404) / `office_file_missing`(404) / `office_too_large`(413，>30 MB) / `office_parse_failed`(422) / `bad_model`(400) / `office_build_failed`(400/500)。
- 复制知识文档：`office_blocks` 与 `附件/` 原件随副本一起复制，副本里的块独立（改副本不影响原本）。删除知识文档：整夹进回收站，块随行。
- 界面：前端 `app.js` 的 `openNewDocModal / openNewFileModal(kind, forItemId) / officeBlockCard / mdToHtml(md, itemId, blocks)（OF_BLOCK_RE 识别标记行）/ bindBodyOfficeActs`；`office-core.js` 的 `OfficeUI.openBlock(itemId, blockId)` / `mountOffice` / `save` / `reload`；样式 `office.css` 的 `.of-ins / .of-block / .ofb-*`。

**自动化验证**
- `tests/test_office_blocks.py`（80 项）：静态断言；建知识文档（`type=note`、`office=None`、`office_blocks=[]`）；五类建块 201（块摘要 / 条目类型与标题不变 / 列表不增条目 / 正文原有段落保留）；原件落本文附件且合法 OOXML；标记行 / 清单 / 事件 / 日志；参数错误与 404；五类打开与默认模型；五类保存往返（文档改标题→块标题与文件名同步、旧文件清理；表格两表公式粗体；数据表隐藏表「归墟字段」新字段与新记录；画图单页矩形文字；PPT 两页备注）并用 python-docx / openpyxl / python-pptx 重读；外部库改写后读回；保存互不影响；冲突 409 / 参数 400 / 缺失 404 / 损坏 422 / 超限 413；锁定只读与 409；回滚（保存与新建块两种）；删除块；复制知识文档副本独立；旧独立接口兼容；删除知识文档进回收站。
- 界面实测（无头 Chrome + 真实服务，临时数据副本，`s5_blocks.mjs` 43 项全部通过）：新建知识文档弹窗 → 正文插入条五按钮 → 五类逐一「插入弹窗 → 块模式编辑器真实操作（输段落 / 双击单元格录入 / 拖画矩形 / 加记录 / 加幻灯片）→ 未保存 → 保存版本 2 → 关闭回正文卡片（预览已更新）」→ 列表条目数不变 / 无独立办公条目 / 原件名为「块-…」→ 接口重开核对五类模型 → 卡片下载 200 / ZIP 头 → 从卡片重开内容仍在 → 删除二次确认与删除结果 → 锁定后插入条禁用 / 只读打开 / 保存隐藏 → 解锁恢复。截图见团队验证记录。

## 附件行交互：右侧下载按钮 + 点文件名用本机默认程序打开（v0.11.1）

- **右侧「附件」每行**（`sideFilesHtml` → `li.tf-row`）：左边 `a.tf-item.tf-open[data-tflocal]`（序号 + 类型图标 + 文件名，点它用本机默认程序打开）、中间大小 `i.tf-size`、右边 `a.tf-dl[download]`（`#i-download` 小方按钮，title「下载 文件名」）。
- **点文件名打开**：`openLocalAttachment(it, rel)` → `POST /api/v1/items/{id}/file/open {rel}` → 后端 `_safe_attachment` 校验（只允许 `附件/` 顶层 + 下载白名单后缀，防穿越）→ `_launch_default_app(full)`：Windows `os.startfile`、macOS `open`、Linux `xdg-open`（以系统默认关联程序在独立窗口打开，不经过浏览器，所以 Office / PDF / 音视频 / 压缩包都按本机默认程序）；返回 `{ok, name, rel}`，前端 toast「已用本机默认程序打开：文件名」；失败（如该格式没有关联程序）500 `open_failed`，toast 提示原因并建议改用下载按钮。缺 `rel` 400 `bad_request`；非白名单 / 穿越 / 不存在 404；被拒请求不会调用本机程序。
- **点下载按钮**：普通 `<a download href="/api/v1/items/{id}/file/…">` 链接，浏览器直接下载原件，不调用打开接口。
- **窄屏兜底**：≤1460px 时右侧栏隐藏，正文底部 `#docFilesBar`「附件文件」条每条同样 = 打开链接 `.df-open[data-tflocal]` + 下载按钮 `.df-dl`。
- **测试 / 无桌面环境开关**：环境变量 `GUXU_OPEN_NOOP=1` 时后端只做路径与白名单校验、不真正拉起程序（界面实测用；正式使用不要设置）。
- **验证**：`test_item_ops.py` 新增 14 项（打开 200 且用真实路径调用打开器 / 白名单内旧格式 / 缺 rel 与空白 400 / 非 `附件/`、穿越、白名单外、不存在、条目不存在 404 / 被拒不调用 / 打开器异常 500 `open_failed` / `GUXU_OPEN_NOOP` 200）与前端 / 样式静态断言；界面实测 18 项全过：4 个附件（.txt / .docx / .PPTX / .md）的条目在右侧「附件」渲染出 4 行（打开链接无 download + 右侧 24×24 下载按钮含 `#i-download` 图标、位于行右侧 ≥60% 处、行高 26px 不变），点第 1、2 个文件名分别发 `POST …/file/open` 并出 toast，点下载按钮浏览器识别为下载请求（`downloadWillBegin`，建议文件名与原附件一致，地址可取回完整原件 200 + attachment），窄屏底部条同样可点开 + 提示，后端 `open_failed` 时 toast 显示原因与替代建议；无 JS 异常。另用不带 `GUXU_OPEN_NOOP` 的临时服务实测真实拉起：调用接口后 Windows 记事本进程被拉起且命令行指向该附件（验证后已关闭该窗口）。
- **说明**：无头「三简版」Chrome 会取消所有下载落盘（连 `data:` 链接探针也 canceled），故「下载按钮点下去文件真的落到下载目录」这一步在本机无头环境无法验证；已用「浏览器识别为下载请求 + 原地址 200 且字节数与原件一致 + 标准 `<a download>`」佐证，建议在常用浏览器里点一次确认。

## 旧版：独立办公文件条目（v0.10.0，保留兼容）

> v0.11.0 起主要入口不再是这里（新建办公文件应在知识文档正文里插入办公块，见上一节）；以下为 v0.10.0 已有独立办公条目的能力，接口与编辑器保留兼容。

入口：「全部知识」列表左上「新建文件」按钮（或「导入资料」弹窗顶部「新建文件」）→ 弹窗内五张类型卡片（切换时右侧显示格式与说明）→ 填标题（必填，最长 120 字，文件名取前 24 字）→「创建并开始编辑」。创建后自动进入编辑器；关闭编辑器回到条目详情，顶部出现「办公原件」卡片（打开编辑器 / 只读打开 + 下载原件）。**v0.13.4 起**：独立办公文件条目的「正文」直接就是编辑器（不再出现「打开编辑器」卡片与只读预览，嵌入态也没有「关闭」按钮）。

| 类型 | 参数 `kind` | 原件格式 | 条目类型 | 说明 |
|---|---|---|---|---|
| 文档 | `doc` | `.docx`（Word） | `doc` | 语雀式块编辑器：段落 / 标题 1–3 / 引用 / 无序·有序列表、加粗·斜体·下划线·删除线·文字颜色、左·中·右对齐、3×3 起可增删行列的表格、分隔线、插入图片（≤5 MB，存 `附件/assets/`）、撤销重做、字数统计、标题同步到条目 |
| 表格 | `sheet` | `.xlsx`（Excel） | `xlsx` | 类 Excel 网格：多工作表（增删改名）、公式求值（`SUM / AVERAGE / MIN / MAX / COUNT / COUNTA / ROUND / ABS / INT / SQRT / IF / AND / OR / NOT / CONCAT / LEN / LEFT / RIGHT / TODAY`、区域引用、比较运算、循环引用检测）、数字格式（常规 / 数值 / 整数 / 货币 / 百分比 / 日期 / 文本）、加粗斜体下划线删除线、字体颜色与填充、对齐、边框、合并单元格、冻结窗格（A2 / B2）、列宽行高、插入删除行列 |
| 画图 | `draw` | 单页 `.pptx`（PowerPoint 画布 960×540 pt，16:9） | `draw` | 语雀式白板：选择 / 文本 / 自由画笔 / 矩形 / 圆角矩形 / 椭圆 / 菱形 / 直线 / 箭头 / 插入图片；8 个控制点缩放、拖动移动、双击文字编辑、方向键微调（Shift ×10）、填充色 / 描边色 / 线宽（0.25–20）/ 虚线 / 画布底色、上移下移一层、删除、撤销重做（Ctrl+Z / Ctrl+Y） |
| 数据表 | `table` | `.xlsx`（Excel） | `dtable` | 类语雀数据表：字段（文本 / 数字 / 单选 / 多选 / 日期 / 复选框，可增删改）、记录增删改、单元格内编辑（单选列为下拉、日期列为日期选择器）、多视图（新增 / 切换 / 改名，每个视图独立保存筛选 / 分组 / 排序 / 搜索关键词 / 行高）、筛选 / 分组 / 排序面板、记录搜索。写入 Excel 时单选列带下拉列表（数据有效性）、日期列为真日期格式（`yyyy-mm-dd`）。Excel 里可见工作表「数据表」（表头深绿 `2E4642` 白字、冻结首行、自动筛选），隐藏工作表「归墟字段」存字段定义与视图设置（Excel / WPS 里右键「取消隐藏」可看） |
| PPT | `ppt` | `.pptx`（PowerPoint） | `pptx` | 多页幻灯片（上限 80 页）：5 种版式（标题页 / 标题和内容 / 两栏内容 / 仅标题 / 空白）新建页面、左侧缩略图（悬停可 复制 / 上移 / 下移 / 删除，删除需二次确认）、画布与画图同一套图形工具与文字工具栏（加粗 / 斜体 / 下划线 / 字号 / 颜色 / 对齐）、页面背景色、演讲者备注、放映模式（全屏、← → / 空格 / 点击翻页、Esc 退出） |

**原件与读写链路**
- 新建时由后端生成标准 OOXML 原件放入条目 `附件/<标题前24字>.<ext>`，清单 `清单.json` 的 `office` 记录 `{kind, file, format, ext, created, saved, size}`，并写条目事件 `office_create` 与软件日志。
- 打开（`GET /api/v1/items/{id}/office`）：**每次直接解析 `附件/` 里的原件**（不是读缓存的中间格式），所以用 WPS / Office 在外部改过、另存过，回到归墟打开看到的也是最新内容；同时返回 `file_sig`（原件 sha256）与 `readonly`。
- 保存（`PUT /api/v1/items/{id}/office`）：编辑器模型 → 重建 OOXML（先写 `.tmp` 再 `os.replace` 原子替换）→ 更新条目标题（编辑器里改的标题同步到条目与文件名）、正文预览、版本号 → 清理旧文件名 → 写条目事件 `office_save` 与软件日志。任何一步失败都会回滚原件字节、清单与版本，不留 `.tmp`。
- 冲突与保护：条目被锁定 → 409 `item_locked`（界面只读打开：隐藏保存、禁用工具栏、画布不接收鼠标事件）；别处已把条目改到新版本 → 409 `version_conflict`；原件已被外部程序改过（`file_sig` 对不上）→ 409 `office_changed`（提示关闭重开，避免覆盖外部修改）；原件被移走 → 404 `office_file_missing`；原件损坏 → 422 `office_parse_failed`；原件 > 30 MB → 413 `office_too_large`；非办公条目 → 400 `not_office_file`。关闭有未保存修改的编辑器会先确认（放弃修改并关闭 / 继续编辑）。
- 旧条目兼容：v0.9.1 的 `docx / xlsx / csv / chart` 四类旧参数仍可用；旧版数据表条目第一次打开时按附件后缀兜底识别，保存后自动补写 `office` 清单；复制条目会连同办公原件与 `office` 指针一起复制（副本可独立编辑）。

**可免费商用的开源基础（已核实许可证）**

| 开源库 | 版本 | 许可证 | 用途 | 商用结论 |
|---|---|---|---|---|
| python-docx | 1.2.0 | MIT | 读写 Word `.docx`（段落 / 样式 / 表格 / 图片 / 内联加粗斜体下划线删除线颜色） | 允许免费商用、修改、再分发，仅需保留版权与许可声明 |
| openpyxl | 3.1.5 | MIT | 读写 Excel `.xlsx`（单元格样式 / 公式 / 合并 / 冻结 / 列宽行高 / 数据有效性 / 隐藏工作表） | 同上 |
| python-pptx | 1.0.2 | MIT | 读写 PowerPoint `.pptx`（文本框 / 自选图形 / 连接线箭头 / 自由曲线 / 图片 / 幻灯片背景 / 备注） | 同上 |
| Pillow | 11.3.0 | MIT-CMU | 图片处理（python-pptx 处理图片的依赖） | 同上 |
| lxml | 6.2.1 | BSD-3-Clause | XML 解析（openpyxl / python-pptx 的依赖） | 允许免费商用，保留版权与免责声明 |
| et-xmlfile | 2.0.0 | MIT | openpyxl 的依赖 | 同上 |
| XlsxWriter | 3.3.7 | BSD-2-Clause | openpyxl 写入可选依赖 | 同上 |

（以上均为宽松型许可证，无 GPL / AGPL 等传染性条款；`app/requirements.txt` 已登记四个直接依赖及其许可证。前端编辑器 `office-core.js / office-grid.js / office-canvas.js / office.css` 为本项目自写原生 JS，未引入第三方前端编辑器代码。）

**自动化验证**
- `tests/test_office.py`（116 项）：五类新建 / 打开 / 保存往返（文档 12 块含内联样式、表格样式与公式、数据表字段与视图、画图 9 种元素、PPT 3 页含备注与背景）；**用 python-docx / openpyxl / python-pptx 直接重读生成物**校验结构；**用第三方库在外部改写原件后再经归墟打开读回**（模拟 WPS / Office 改过再回来）；`file_sig` / `version_conflict` / 锁定 / 损坏 / 超限 / 回滚 / 旧条目兜底 / 复制 / 下载 MIME 与 ZIP 结构。
- 界面实测（无头 Chrome + 真实服务，临时数据副本）：新建弹窗五类、文档 / 表格 / 数据表 / 画图 / PPT 五类编辑器的创建—编辑—保存—关闭—重开全流程、锁定只读与未保存关闭确认，共 58 项检查全部通过。
- 说明：本机环境的 Office COM 自动化被安全策略拦截，未做 WPS / Microsoft Office 界面的自动点击验证；兼容性以「标准 OOXML 生成 + 第三方成熟库重读 + 外部改写读回 + OOXML 结构校验」佐证，建议交付后首次用 WPS 或 Office 手工打开一份确认。

## 页面结构嗅探器（v0.8.0，采集前置）


在正式采集前对目标页面做一次只读探测，帮助先看清页面内容再决定采集范围。**不写入知识库**，只把结果落盘到 `<数据目录>/嗅探/<sniff_id>.json`（`sniff_id` 形如 `sn_YYYYMMDD_HHMMSS_xxxxxx`，不自动清理；**不纳入备份**）。

- **输入**：一个网址（`url`）+ 可选 `library_id`（受所选库的出站策略约束）。
- **输出**（schema `guixu.sniff/1.0`）：页面类型（文章/图集/商品/列表/视频/表单/首页/其他 + 置信度 + 判定依据）、整体布局（单栏/两栏、语义标签、区域摘要）、有序内容区块（标题/段落/图片/图片组/视频/列表/卡片/表格/表单/代码/引用/评论/嵌入…）、导航结构（顶部 / 面包屑 / 页脚，含内外部链接标记）、资料分布（文字/段落/标题/图片/媒体/链接/附件/表单/脚本/JSON-LD）、采集建议与采集范围三项（文字 / 图片本地化 / 章节拆分）及提示（动态渲染、图片较多、版权声明、登录墙）。
- **结构预览数据**：`preview`（schema `guixu.sniff.preview/1.0`）含 `svg`（680 宽的示意线框图，带 `viewBox` / `role="img"` / 标题与描述）、`groups`（按区域分组的行摘要）与 `truncated`；主体最多画前 12 块，其余以「另有 N 块未画出」标注。纯函数 `analyze_html(html, final_url)` / `build_preview(result)` 可脱离网络与 Core 单独复用。
- **复用接口**：`POST /api/v1/sniff` 返回完整结果（含 `modules` 模块清单与 `rule` 规则命中信息）；`GET /api/v1/sniff/{sniff_id}` 读历史结果；`GET /api/v1/sniff/history?limit=10` 读最近列表（不含 SVG）；`POST /api/v1/sniff/rules` 录入 / 更新站点规则；`POST /api/v1/capture/web` 接受 `sniff_id`（写入 `扩展/抓取信息.json` 与采集日志）与 `module_ids`（按勾选模块抽取），便于追溯与复用。
- **异常与错误码**：`bad_url 400`、`library_not_found 404`、`sniff_not_found 404`、`library_sensitive 403`、`outbound_disabled 403`、`private_address 403`、`robots_disallowed 403`、`page_too_large 413`、`unsupported_content 415`（图片等不支持类型）、`not_html 415`（PDF/Office/TXT 等非网页，提示改用文档导入或文本入库）、`antibot_challenge 422`（WAF / 人机验证挑战页：识别阿里云 WAF `aliyun_waf` / `CF_APP_WAF`、Cloudflare `cf_chl_opt` / `__cf_chl`、`acw_sc__v2`、`turnstile`、极验、滑块验证等特征；剔除脚本 / 样式 / 隐藏 textarea 后按可见文字阈值判定，避免把挑战页脚本文字当正文；错误提示改用浏览器插件嗅探或「文本入库」）、`extract_failed 422`（空内容 / 无有效结构，提示动态渲染页可改用浏览器复制正文）、`fetch_timeout 504`、`fetch_http_error 502`、`too_many_redirects 502`、`fetch_failed 502`、`extractor_missing 500`。所有失败路径均不落盘新结果，并记 `sniff_failed` 日志（含错误码）。
- **边界**：仅静态 HTML 分析（不执行 JS）；纯脚本渲染的空壳页会被识别为 `extract_failed` 或提示 `dynamic_shell`；WAF / 登录墙不会绕过。

## 页面模块清单与站点规则库（M6.6 起；v0.9.0 增补规则管理与指纹 v2）

嗅探结果新增可逐项勾选的「资料模块」清单（schema `guixu.modules/1.0`），抓取按勾选执行，并把勾选结果按站点 + 结构指纹记成规则。

- **区域命名与展示（对齐原型 v5.0「结构分析结果 · 可逐项调整采用 / 排除」）**：模块清单为扁平区域卡片（不按 ① ② ③ 分组），每行 =「采用 / 排除」胶囊按钮 + 区域名与摘要 + 页面定位选择器；区域名采用原型口径：顶部菜单栏、页面标题、正文内容区（标题、正文段落与列表，主要知识来源）、正文配图（随文图片，保存到 附件/）、正文表格、视频本体与播放器、音频、代码块、作者与发布时间、底部互动回复区、相关推荐区 / 标签·分享区 / 推荐区 / 侧栏推荐、吸顶标题栏、页脚版权区、搜索 / 表单、其余内容（N 块）。网页端导入弹窗与浏览器插件弹窗共用同一套卡片样式与「采用 / 排除」交互。**全页模块结构**：除页头 / 正文 / 评论 / 侧栏 / 页脚外，正文容器（`<main>` / `<article>`）之外的其他页面区域（首屏横幅、相关推荐、标签、分页、商品信息等）与广告 / 推广位也各自列为模块（分组「页面其他区域」/「互动与推荐」，默认排除、可按需采用），不会只显示正文；命中规则时全部模块照常列出，采用 / 排除状态按规则预选，仍可逐项调整。
- **默认值**：正文类区域（页面标题、正文内容区、正文配图、正文表格、视频/音频、代码块、引用、内嵌 PDF/Markdown 等）**默认采用**；顶部菜单栏、页头 / 页脚、侧栏、评论区、表单、导航、广告、吸顶辅助栏、推荐 / 标签分享等**默认排除**（卡片置灰）。
- **每个模块可单独勾**（含子块）；**内嵌 PDF / Markdown 内容块默认采用**：`<a href="*.pdf">`、`*.md` 链接、`<iframe>/<embed>/<object>` 指向的文档、Markdown 语法的 `<pre>` 各自成模块并带「内嵌 PDF / Markdown」标记。上限 40 个模块（超出合并为「其余内容（N 块）」）；无模块时兜底「整页文字」。
- **结构指纹 `structure_key`（v2，v0.9.0 起）**：只取「资料主体（`main`）且默认采用（`default_keep`）」的模块骨架 `group:kind:tag`，算 `sha256("v2|" + 骨架)[:16]`（16 位）；页头 / 页脚 / 评论区 / 正文文字变化不影响；主体结构改版才变化（旧规则 `key_version=1` 保留展示但不命中，重新保存即升级为 v2）。`public()` 同时输出 `structure_key_version: 2`。
- **按勾选抓取**：`POST /api/v1/capture/web` 与浏览器插件 `POST /api/v1/plugin/capture` 传 `module_ids` 时只抽取所选模块拼 Markdown（未勾内容不入库）；含附件模块最多再下载 5 个内嵌 PDF / Markdown / Office 附件并追加为「## 附件：xxx」小节（失败只记报告不阻断）；空选 400、非数组 400、编号与当前页面不一致 409 `modules_mismatch`、抽取内容过少 422 `extract_failed`。批量抓取（`/capture/web/batch`）不套用单页模块勾选。
- **站点规则库**：`<数据目录>/设置/嗅探规则库.json`（随备份保留，不落 `嗅探/`）；按「站点 + 结构指纹」记录 `adopted`（采用集；排除=补集）、`enabled`、`key_version`、`used_count / last_used_at / updated_count`，上限 100 条、规则名 80 字；`POST /api/v1/sniff/rules` 自动命名（如「归墟测试站-图文正文提取」），同站点同结构覆盖更新（`replaced: true`，重新启用并升级为 v2），日志 `sniff_rule_save`。嗅探命中规则（仅启用且 `key_version=2`）时返回 `rule.matched=true` 并套用其勾选集。
- **规则管理（v0.9.0 起）**：`GET /api/v1/sniff/rules?site=&q=` 列表（含采用/排除计数、使用次数、启用状态、指纹版本）、`PATCH` 改名 / 停用启用、`DELETE` 删除（规则不存在 404 `rule_not_found`、空改名 400），日志 `sniff_rule_update` / `sniff_rule_delete`；网页端「设置 → 站点规则库」与插件弹窗「站点规则 · 管理」共用。停用或删除后下次遇到该结构回到「嗅探 → 勾选」。
- **已知边界**：网页端仍只对静态 HTML 嗅探（动态渲染页请用浏览器插件）；无规则导入导出 / 分组；嗅探记录自动清理、批量抓取套用规则仍留给后续里程碑（见 `00_策划与规范/归墟知识库_后续里程碑候选清单_v1.0.md`）。

## 浏览器采集插件（M6.7，v0.9.0）

**定位**：插件只做「入口 + 眼睛」——读取当前标签页**已渲染**的 HTML（动态内容、懒加载都能拿到）交给本机归墟；归墟不重新访问目标网页（图片本地化 / 内嵌附件下载仍按原逻辑访问目标站，受出站总开关与敏感库约束）。

**安装（仅 Chrome / Edge，开发者模式，不上商店；Firefox 以后再说）**
1. 先启动本机归墟服务（默认 `http://127.0.0.1:8765`）；
2. 浏览器打开 `chrome://extensions/`（Edge 为 `edge://extensions/`）→ 打开「开发者模式」→「加载已解压的扩展程序」→ 选择 `归墟/app/extension/` 文件夹；
3. 归墟网页端 →「设置 → 浏览器插件」→「生成配对码」→ 点插件图标，填入 6 位数字（服务地址默认 `http://127.0.0.1:8765`，只允许本机地址）→「连接并配对」。配对成功后长期有效（设备令牌只存浏览器本机 `chrome.storage.local`，可在设置页随时撤销）。

**使用**
- 任意网页点图标：自动读取已渲染 HTML 并**预检**（只读、不联网）→ ① 命中站点规则：直接进入**全部模块清单**（页面全部区域都列出，采用 / 排除状态按规则预选好），可逐项调整后「按本次勾选采集」，或勾选「同时更新站点规则」覆盖原规则（原规则卡「按规则采集入库 / 修改规则 / 查看全部模块」仍保留）；② 未命中：弹窗内**v5 结构分析卡片**逐项点「采用 / 排除」切换（默认勾选 = 默认采用，内嵌 PDF / Markdown 默认勾上），可改名并「同时保存为站点规则」；③ 出站总开关关闭 / 敏感库：进入闸门提示，**插件不会自动开启总开关**（引导去设置页开启后重新检查）；④ 当前页是 PDF / Office / TXT 等：文档直采（由本机下载抽取，复用 `capture_web`）；⑤ 链接已入库：询问「打开已有条目 / 仍然新建一条 / 取消」；⑥ 回执：标题、站点、正文/图片/附件数量、用时、规则保存或命中次数，可「打开条目查看」。
- 弹窗顶部可切换目标知识库；底部「站点规则（N 条）· 管理」可查看本页站点或全部规则，改名 / 停用启用 / 二次确认删除（旧版指纹有标记）。
- 图标徽标：✓ 已命中规则 / ＋ 需嗅探（未命中）/ ! 异常或闸门；页面刷新或跳转自动清除。

**安全模型**
- 插件只申请 `activeTab`、`scripting`、`storage`，`host_permissions` 仅 `http://127.0.0.1/*` 与 `http://localhost/*`；不读取 cookie / 历史 / 其它标签页，不向外部服务器发送内容。
- 扩展页面 Origin 是 `chrome-extension://<id>`，不能复用网页端会话：网页端生成 6 位配对码（5 分钟有效、一次有效、错 5 次作废、仅存内存）→ 插件 `POST /api/v1/plugin/pair` 换长期设备令牌 `gxp_…`（服务端只存 sha256 到 `<数据目录>/设置/插件令牌.json`，最多 20 台、淘汰最久未用）；插件后续请求带 `X-Guixu-Token`（或 `Authorization: Bearer`）。
- 中间件仅对扩展 Origin 放行 `/api/v1/plugin/pair`、`status`、`precheck`、`capture`、`capture-document` 与 `/api/v1/plugin/rules/*`（接口内再校验令牌）；配对码生成、设备列表 / 撤销仅同源网页可用；其它跨站 Origin、扩展写普通接口（如 `/items`）一律 403 `bad_origin`。
- 出站闸门与网页端一致：敏感库 403 `library_sensitive`；出站总开关关闭 403 `outbound_disabled`（写 `egress_blocked` 日志）；采集过程不重新访问目标网页，只写本地知识库。HTML 上限 6 MB（超限 413 `page_too_large`，请改用网页端导入）。
- 结构指纹 v2：只由资料主体默认采用模块骨架计算（见上节），旧版规则保留展示但不命中。

**插件接口（前缀 `/api/v1/plugin`，除 `pair` 外均需设备令牌）**

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/pair-code` | 网页端（同源）生成 6 位配对码 |
| POST | `/pair` | 插件用配对码换设备令牌，返回状态（无需令牌） |
| GET | `/status` | 服务状态 / 库列表 / 出站总开关 / 规则数 / 当前设备 |
| GET / DELETE | `/devices`、`/devices/{device_id}` | 网页端（同源）设备列表 / 撤销（撤销即令牌失效） |
| POST | `/precheck` | 只读预检：`{url, html, library_id}` → 模块清单 + 规则命中 + 闸门 + 重复提示 |
| POST | `/capture` | `{url, html, library_id, module_ids?, save_rule?, rule_name?, on_duplicate?}` → 入库（201）/ 重复跳过（200 skipped） |
| POST | `/capture-document` | 当前页为文档时按 `capture_web` 直采 |
| GET / PATCH / DELETE | `/rules`、`/rules/{rule_id}` | 规则列表（`site` / `q`）/ 改名、启用停用 / 删除 |

## 接口（v0.13.0，前缀 `/api/v1`）

- 基础：`GET /health`、`GET|POST /libraries`、`POST /libraries/current`、`POST /libraries/{id}/egress`
- 条目：`GET|POST /items`（支持 `library_id`、`tag`、`security_level`）、`GET|PATCH /items/{id}`、`POST|DELETE /items/{id}/whitelist`、`POST /items/{id}/security`、`GET /items/{id}/export?format=md|txt`；**正文内办公块（v0.11.0）**：**`POST /items/{item_id}/office-blocks`**（`{kind: doc|sheet|chart|draw|table|mind|ppt, title}` → 在该知识文档正文追加块标记 + 生成标准原件（OOXML 或 .xmind）放入本文 `附件/`，返回 `{ok, item, block, block_id}`，201；v0.12.0 增 `chart|mind`）、**`GET /items/{item_id}/office-blocks/{block_id}`**（解析原件返回 `model + file_sig + readonly + version`）、**`PUT …`**（`model + expected_version(块版本) + file_sig` → 重建原件并更新块摘要与知识文档版本；409 `office_changed` / `version_conflict` / `item_locked`、404 `office_block_missing` / `office_file_missing`、422 `office_parse_failed`、413 `office_too_large`）、**`DELETE …`**（移除块标记、清单去项、删原件，知识文档保留）；**`POST /items/new-file`**（v0.10.0 旧接口，保留兼容：`kind=doc|sheet|draw|table|ppt` 或 `docx|xlsx|csv|chart` 直接建独立办公条目）、**`GET|PUT /items/{id}/office`**（v0.10.0 旧独立办公条目打开 / 保存，保留兼容）、**`POST /items/{id}/lock`**（`locked=true|false`）、**`POST /items/{id}/duplicate`**、**`DELETE /items/{id}`**（移入回收站，锁定条目 409 `item_locked`）、**`GET /items/{id}/file/{rel_path}`**（`附件/` 白名单文件下载）、**`POST /items/{id}/file/open`**（v0.11.1：`{rel}` → 用本机默认关联程序打开 `附件/` 白名单文件，返回 `{ok, name, rel}`；缺 rel 400 `bad_request`、不存在 / 非法 404、拉起失败 500 `open_failed`；仅本机使用，写接口拒绝跨站 Origin）
- 保护与治理：`GET /logs`、`GET /logs/verify`、`GET|PATCH /settings`
- 采集：`POST /capture/web`（支持 `sniff_id`、`module_ids`）、`POST /capture/web/batch`、**`POST /capture/note`**（M6，剪贴板/AI 问答入库）
- 结构嗅探（v0.8）：**`POST /sniff`**（返回 `modules` / `rule`）、**`GET /sniff/history`**、**`GET /sniff/{sniff_id}`**、**`POST /sniff/rules`**（M6.6，录入 / 更新站点规则：`sniff_id` + `name` + `adopted` / `excluded`，自动命名「[网站名]-[提取模块]」，同站点同结构覆盖更新）、**`GET /sniff/rules?site=&q=`**、**`PATCH /sniff/rules/{rule_id}`**（`name` / `enabled`）、**`DELETE /sniff/rules/{rule_id}`**（v0.9.0 规则管理）
- 浏览器插件（v0.9.0，前缀 `/plugin`）：`POST /pair-code`、`POST /pair`、`GET /status`、`GET|DELETE /devices…`、`POST /precheck`、`POST /capture`、`POST /capture-document`、`GET|PATCH|DELETE /rules…`（详见上文插件一节）
- 合规：`POST /compliance/check`、`POST /compliance/refactor`（M2）
- AI：`GET /ai/status`、`GET /ai/candidates`、`POST /ai/context`、`POST /ai/confirm`、`POST /ai/send`、`GET /ai/ledger`（M4）
- 展示：`GET /workbench`、`GET /tags`、`GET /graph`（**关键词关系谱**：`keyword` + `scope=all|title|tag_incl|tag_self` + `cap=24|36|60` → `hits` 带 `title_count/tag_hit/body_count/only_tag/score`、`tags` 标签表、`resolved` 标签解析；不带 `keyword` 时保留旧「标签共现图」结构以兼容）、`GET /items/{id}/summary`、`POST /items/{id}/summary`、`DELETE /items/{id}/summary`、`GET /items/{id}/similar`（M5）
- 交付：**`GET /items/{id}/note?format=html`**（M6 图文知识笔记）
- 备份：**`POST /backup/run`**、**`POST /backup/verify`**、**`GET /backup/list`**（M6）
- 知识包：**`POST /kbpack/export`**、**`POST /kbpack/import`**（M6）
- 错误体统一为 `{"error": {"code": "...", "message": "..."}}`。

## 数据与安全要点

- **密级与保护**：`public / internal / private / confidential` 四档；私密/机密确认后自动归入敏感库（禁止导出与出网）；机密自动加入受保护白名单。受保护（白名单）条目禁止导出、不出现在 AI 候选中；移出须选新密级。
- **出站约束**：仅监听 `127.0.0.1`；Host 白名单；写接口拒绝跨站 `Origin`（仅扩展 Origin 可调用由设备令牌保护的 `/api/v1/plugin/*` 接口）；静态资源 CSP + `nosniff`；抓取出站受总开关 + 库策略 + SSRF / robots / 限长 / 超时约束；AI 出站只走 `services/ai_gateway.py`，关闭总开关或敏感库时零请求；网页端导入弹窗与浏览器插件都不会自动开启出站总开关（须显式点「开启出站网络请求」）。
- **日志**：软件日志、条目 `操作日志.jsonl`、AI 台账、备份台账均为哈希链（`seq / prev_hash / event_hash`），可校验。

## 备份中心与 `.kbpack`

**本地备份**（`POST /backup/run`，写入 `<数据目录>/备份/<YYYY-MM-DD>_vNNNN/`）：
- `项目文件/`：知识库、设置（含 `设置/嗅探规则库.json`、`设置/插件令牌.json`）、日志、`库清单.json` 等（排除 `备份/`、`临时/`、`索引/`、`嗅探/`）；
- `备份清单.json`（schema `guixu.backup/1.0`）：逐文件 `path / bytes / mtime / sha256`、`fingerprint`、`manifest_sha256`、`parent_version`、`excluded`；
- `校验清单.sha256`（`<sha256>  <相对路径>`，首行为清单自身哈希）；
- `已校验.ok`（通过三级校验后写入：L1 单文件回读、L2 清单与指纹、L3 校验清单）。
- 辅助文件：`最新.json` 指针、`备份记录.jsonl` 台账。校验（`POST /backup/verify`）会回读复算；发现篡改 / 缺失 / 未登记文件时写 `校验失败.txt` 并移除 `已校验.ok`。

**知识包 `.kbpack`**（zip，schema `guixu.kbpack/1.0`）：
- 内含 `manifest.json`（库表、条目索引 `entry_sha256`、`items_root` 哈希链、排除清单）、`README.txt`、`data/items/<id>.json`（标题/正文/分类/主题/标签/来源/附属文件 base64/元素/密级与保护标记）。
- 导出默认跳过受保护 / 敏感库 / 私密·机密条目（记入 `excluded`）；显式 `include_sensitive=true` + `confirm_sensitive=true` 才打包；含敏感条目的包导入时也需 `confirm_sensitive=true`。
- 导入校验每个条目文件 sha256 与 `items_root`，不一致一律 400 `kbpack_corrupt` 且不写入半成品；缺失知识库自动创建；冲突策略 `skip`（默认）/ `rename`（追加「（导入 N）」）/ `overwrite`；支持 `dry_run=true` 预览。导入后自动重建索引，并恢复密级、受保护白名单、元素与 `扩展/`·`附件/` 文件。

## 约定

- 源码/文档在 `归墟/` 下；`归墟/data/` 是运行数据、`app/.venv/` 是虚拟环境，均不进源码备份（`.gitignore` 同）。
- 每次定稿照例备份到 `K:\databack001\归墟知识库\`（`python .workbuddy/_do_backup.py release "<说明>"`）并做 12 项复验。
