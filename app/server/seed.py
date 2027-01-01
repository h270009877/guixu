# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 首次启动示例数据（与 v0.1.0 一致）。"""

SEED = [
    ("电商视觉知识库", "设计规范、项目资料与客户经验的日常工作库", "standard", [
        ("精修验收 SOP：白底图与材质光学", "设计规范", "精修验收", ["精修", "SOP", "验收"],
         "## 一、适用范围\n本 SOP 用于电商白底图精修后的验收判定，覆盖金属、玻璃、塑料三类材质。\n\n## 二、检查项\n1. 主光方向与投影方向一致，投影不得朝多个方向散开。\n2. 材质高光连续，不允许出现断点或涂抹带。\n3. 白底 RGB 不低于 250，主体边缘不允许灰边。\n\n## 三、一票否决\n出现结构变形、虚假反射或与实物不符的颜色，直接退回返工。\n"),
        ("精修材质光学评判规范", "设计规范", "材质光学", ["精修", "材质", "光学"],
         "## 一、镜面与漫反射\n金属以镜面反射为主，塑料以漫反射为主，评判前先分清材质再谈高光。\n\n## 二、能量守恒\n补光不能让暗部亮过受光面，阴影区不得出现比高光更亮的白点。\n\n## 三、常见错误\n玻璃件缺少环境反射、金属件高光死白、塑料件高光拖尾，均判不合格。\n"),
        ("Temu 家电类目合规要点", "项目资料", "出海合规", ["Temu", "合规", "家电"],
         "## 一、必填资质\n家电类目需提供 CE / FCC 对应证明与能效标签，缺失会被下架。\n\n## 二、图文要求\n主图不得出现夸大功效的文字，说明书须含额定电压与功率。\n\n## 三、风险提示\n带加热功能的小家电需额外温控保护说明。\n"),
    ]),
    ("客户合同库", "客户合同、报价与往来（敏感库：禁止一切出网）", "sensitive", [
        ("某客户年度框架合同要点", "客户与报价", "客户A", ["合同", "保密"],
         "## 一、合作范围\n年度设计服务框架，含 12 次精修与 4 次拍摄。\n\n## 二、保密条款\n报价与交付清单不得外发，不接入任何外部引擎。\n"),
    ]),
]


def seed_if_empty(core):
    if core._registry().get("libraries"):
        core.reindex()
        return
    for name, desc, mode, items in SEED:
        entry = core.create_library(name, desc, mode)
        for title, cat, topic, tags, body in items:
            core.create_item(entry["library_id"], title, body, cat, topic, tags)
    core.reindex()
    core.log("vault_open", "首次启动：已初始化示例知识库", {"libraries": len(SEED)})
