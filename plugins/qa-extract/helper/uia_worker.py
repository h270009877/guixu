# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""「提取问答」UIA 文本块读取器（一次性子进程）。

用法：python uia_worker.py <hwnd>
输出（stdout 一行 JSON，UTF-8）：
  {"ok": true, "hwnd":..., "title":..., "class":..., "rect":[l,t,w,h], "engine":"com|dotnet",
   "blocks":[{"i":0,"ct":"Text|ListItem|DataItem|Hyperlink|Edit","t":"文本","l":..,"tp":..,"w":..,"h":..}, ...]}
失败：{"ok": false, "error": "window_gone|uia_failed", "message": "..."}

说明：UIA 对超大窗口（例如整页很长的聊天记录）可能卡住，因此由 qa_helper 以子进程 + 超时方式调用，
超时即杀进程，不拖住主程序；这里只负责把可见文本块（带坐标与 DOM 顺序）读出来，不做问答解析。

v0.37.1：默认改走 COM 直连 UI Automation（comtypes + FindAllBuildCache）——
  一次跨进程调用就把「名称 / 控件类型 / 屏幕矩形」整棵子树批量缓存回来，随后读取全是本机内存；
  实测对 WorkBuddy 长会话窗口 0.3~7 秒（旧的 .NET UIAutomation 遍历同一窗口 >150 秒会超时）。
  若 comtypes 不可用或 COM 路线报错，再回退到原来的 .NET 路线（仍保留，作为兜底）。
"""
import json
import sys

# 控件类型编号（UI Automation 标准常量）→ 程序内简称；只保留「文字类」控件
_KEEP_TYPES = {
    50020: "Text",
    50007: "ListItem",
    50029: "DataItem",
    50005: "Hyperlink",
    50004: "Edit",
}
_PID_NAME = 30005          # UIA_NamePropertyId
_PID_CONTROLTYPE = 30003   # UIA_ControlTypePropertyId
_PID_RECT = 30001          # UIA_BoundingRectanglePropertyId
_MAX_BLOCKS = 5000


def _rect_tuple(r):
    """把 COM 返回的 RECT（left/top/right/bottom）或 .NET 的 (l,t,w,h) 统一成 [l,t,w,h] 整数列表。"""
    left = int(getattr(r, "left", getattr(r, "Left", 0)))
    top = int(getattr(r, "top", getattr(r, "Top", 0)))
    right = getattr(r, "right", None)
    bottom = getattr(r, "bottom", None)
    if right is None:
        right = getattr(r, "Right", None)
    if bottom is None:
        bottom = getattr(r, "Bottom", None)
    if right is not None and bottom is not None:
        return [left, top, int(right) - left, int(bottom) - top]
    w = int(getattr(r, "Width", getattr(r, "width", 0)))
    h = int(getattr(r, "Height", getattr(r, "height", 0)))
    return [left, top, w, h]


def _com_extract(hwnd):
    """COM 路线（首选）。返回与输出契约一致的 dict；窗口不存在返回 None；抛异常由上层回退。"""
    from comtypes.client import GetModule, CreateObject
    mod = GetModule(r"C:\Windows\System32\UIAutomationCore.dll")
    uia = CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
    root = uia.ElementFromHandle(hwnd)
    if not root:
        return None
    out = {"ok": False, "hwnd": hwnd}
    try:
        rr = _rect_tuple(root.CurrentBoundingRectangle)
        out.update({"title": root.CurrentName or "", "class": root.CurrentClassName or "", "rect": rr})
    except Exception:
        out.update({"title": "", "class": "", "rect": [0, 0, 0, 0]})

    cr = uia.CreateCacheRequest()
    # 注意：FindAllBuildCache 要求缓存请求的 TreeScope 覆盖查找范围（用 Subtree=7），否则缓存无效、读属性会报「参数错误」
    cr.TreeScope = 7
    for pid in (_PID_NAME, _PID_CONTROLTYPE, _PID_RECT):
        cr.AddProperty(pid)
    cond = uia.CreateTrueCondition()
    arr = root.FindAllBuildCache(4, cond, cr)   # 4 = Descendants（全部后代）
    n = int(arr.Length) if arr is not None else 0
    blocks = []
    for idx in range(n):
        if len(blocks) >= _MAX_BLOCKS:
            break
        try:
            el = arr.GetElement(idx)
            ct = int(el.CachedControlType)
            name = _KEEP_TYPES.get(ct)
            if not name:
                continue
            nm = (el.CachedName or "").strip()
            if not nm:
                continue
            l, tp, w, h = _rect_tuple(el.CachedBoundingRectangle)
            if w <= 0 or h <= 0:
                continue
            blocks.append({"i": len(blocks), "ct": name, "t": nm, "l": l, "tp": tp, "w": w, "h": h})
        except Exception:
            continue
    out.update({"ok": True, "blocks": blocks, "count": len(blocks), "engine": "com"})
    return out


def _net_extract(hwnd):
    """兜底路线：pythonnet 加载 .NET 的 UIAutomationClient（逐元素跨进程读取，大窗口很慢）。"""
    import pythonnet
    pythonnet.load("netfx")
    import clr
    base = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF" + "\\"
    clr.AddReference(base + "UIAutomationClient.dll")
    clr.AddReference(base + "UIAutomationTypes.dll")
    from System import IntPtr
    from System.Windows.Automation import AutomationElement, TreeScope, Condition

    root = AutomationElement.FromHandle(IntPtr(hwnd))
    if root is None:
        return None
    cur = root.Current
    rr = cur.BoundingRectangle
    out = {"ok": False, "hwnd": hwnd,
           "title": cur.Name or "", "class": cur.ClassName or "",
           "rect": [int(rr.Left), int(rr.Top), int(rr.Width), int(rr.Height)]}
    allc = root.FindAll(TreeScope.Descendants, Condition.TrueCondition)
    blocks = []
    keep = ("Text", "ListItem", "DataItem", "Hyperlink", "Edit")
    for idx in range(allc.Count):
        if len(blocks) >= _MAX_BLOCKS:
            break
        try:
            el = allc[idx]
            c = el.Current
            ct = c.ControlType.ProgrammaticName.replace("ControlType.", "")
            if ct not in keep:
                continue
            nm = (c.Name or "").strip()
            if not nm:
                continue
            r = c.BoundingRectangle
            if r.Width <= 0 or r.Height <= 0:
                continue
            blocks.append({"i": len(blocks), "ct": ct, "t": nm,
                           "l": int(round(r.Left)), "tp": int(round(r.Top)),
                           "w": int(round(r.Width)), "h": int(round(r.Height))})
        except Exception:
            continue
    out.update({"ok": True, "blocks": blocks, "count": len(blocks), "engine": "dotnet"})
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass
    # v0.37.0：以多线程套间（MTA）调用 UI Automation —— 默认套间下跨进程属性调用会慢很多。
    # comtypes 在 import 时按 sys.coinit_flags 初始化套间，因此必须在 import comtypes 之前设好。
    sys.coinit_flags = 0
    try:
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)
    except Exception:
        pass
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "bad_args", "message": "缺少窗口句柄"}, ensure_ascii=False))
        return
    try:
        hwnd = int(sys.argv[1], 0)
    except Exception:
        print(json.dumps({"ok": False, "error": "bad_hwnd", "message": "窗口句柄无效"}, ensure_ascii=False))
        return

    out = None
    com_err = ""
    try:
        out = _com_extract(hwnd)
    except Exception as e:  # noqa: BLE001
        com_err = (type(e).__name__ + ": " + str(e))[:200]
        out = None
    if out is None:
        if com_err:
            # COM 路线异常（比如环境里没有 comtypes）：回退 .NET 路线再试一次
            try:
                out = _net_extract(int(sys.argv[1], 0))
            except Exception as e:  # noqa: BLE001
                out = {"ok": False, "hwnd": hwnd,
                       "error": "uia_failed",
                       "message": ("com: " + com_err + " | dotnet: " + type(e).__name__ + ": " + str(e))[:300]}
        else:
            out = {"ok": False, "hwnd": hwnd, "error": "window_gone", "message": "窗口已关闭或无法访问"}
    if out is None:
        out = {"ok": False, "hwnd": hwnd, "error": "window_gone", "message": "窗口已关闭或无法访问"}
    out["hwnd"] = hwnd
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
