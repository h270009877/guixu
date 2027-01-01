# -*- coding: utf-8 -*-
# Copyright (c) 2026-2027 jimmy-白石 <https://github.com/h270009877/>
# SPDX-License-Identifier: LicenseRef-Guixu-Offline-Personal-1.0
"""归墟 · 历史启动故障案例（首次创建 故障记录/ 文件夹时写入 记录/，作为自愈经验库的初始种子）。

只收录真实发生过、已核实的案例（2026-12-26 启动归墟.bat 制作与排障期间）：
  a001  8765 跑着旧代码进程，新接口 404 → 结束旧进程并重启，验证新路由
  a002  启动归墟.bat 中文乱码并按行解析失败 → 改 GBK(cp936) + CRLF + chcp 936
  a003  8765 被残留 python -m http.server 占用，浏览器打开是目录列表 → 结束占用进程；BAT 增加健康校验
  a004  站酷图片 CDN 签名过期（HTTP 403 expired timestamp），采集后外链图片离线看不到
        → 嗅探时后台预取到 临时/预取缓存；采集优先命中缓存；失败可重试本地化 / 从浏览器补采
"""

HISTORY_RECORDS = [
    {
        "id": "FR-20261226-165700-a001",
        "at": "2026-12-26T16:57:00+08:00",
        "last_seen": "2026-12-26T16:57:00+08:00",
        "source": "seed",
        "category": "stale_service",
        "signature": "stale_guxu_instance",
        "title": "8765 运行的是旧代码归墟进程，新接口全部 404",
        "symptom": "页面或 /api/v1/health 能通，但新加的功能接口返回 404（例如在设置页点「测试连接」调用 POST /api/v1/ai/test 提示接口不存在）。原因是 8765 上还跑着更早启动的旧进程，加载的是旧代码。",
        "error_log": (
            "$ curl -s -o /dev/null -w \"%{http_code}\" -X POST http://127.0.0.1:8765/api/v1/ai/test\n"
            "404\n"
            "$ curl -s http://127.0.0.1:8765/openapi.json | grep -o '\"/api/v1/ai/[a-z]*\"'\n"
            "\"/api/v1/ai/analyze\"\n"
            "$ curl -s http://127.0.0.1:8765/app.js | grep -c \"aiTest\"\n"
            "0"
        ),
        "evidence": {
            "port": 8765, "stale_pid": 118440, "old_http_code": 404,
            "missing_route": "/api/v1/ai/test", "note": "旧进程启动于 15:01，早于新代码落盘时间"
        },
        "resolution": {
            "type": "seed", "action": "terminate_stale_guxu_and_restart", "result": "ok",
            "verified_at": "2026-12-26T16:57:00+08:00",
            "steps": [
                "确认 8765 监听进程的 PID（netstat -ano | findstr :8765）和命令行（确认是 app\\server\\main.py）",
                "结束旧进程：taskkill /F /PID <PID>",
                "用 app\\.venv\\Scripts\\python.exe app\\server\\main.py 重新启动（或双击 启动归墟.bat）",
                "验证：GET /api/v1/health 返回 ok:true，新路由不再 404（GET 返回 405/404 之外的状态或 POST 正常响应）"
            ],
            "notes": "改完代码后必须重启服务才会生效；静态资源 no-store，刷新页面即可拿到新前端。"
        },
        "status": "resolved", "occurrences": 1, "attempts": 1, "hits": 0,
        "tags": ["启动", "端口", "旧进程", "404", "重启"],
    },
    {
        "id": "FR-20261226-170400-a002",
        "at": "2026-12-26T17:04:00+08:00",
        "last_seen": "2026-12-26T17:04:00+08:00",
        "source": "seed",
        "category": "bat_encoding",
        "signature": "bat_encoding_broken",
        "title": "启动归墟.bat 中文乱码，cmd 把提示文字当命令执行",
        "symptom": "双击 启动归墟.bat 后窗口报“'环境' 不是内部或外部命令”“'3' 不是内部或外部命令”等错误，脚本在 [1/3] 之前就退出，软件无法启动。",
        "error_log": (
            "'环境' is not recognized as an internal or external command,\n"
            "operable program or batch file.\n"
            "'3' is not recognized as an internal or external command,\n"
            "operable program or batch file.\n"
            "（cmd 以 cp936 解析 UTF-8 字节，换行/括号错位，把中文提示的碎片当成命令）"
        ),
        "evidence": {
            "file": "启动归墟.bat", "wrong_encoding": "UTF-8 + chcp 65001",
            "sys_codepage": 936, "symptom_fragment": "'环境' is not recognized"
        },
        "resolution": {
            "type": "seed", "action": "convert_bat_to_gbk_crlf", "result": "ok",
            "verified_at": "2026-12-26T17:04:00+08:00",
            "steps": [
                "把 启动归墟.bat 另存为 GBK（cp936）编码、CRLF 行尾，去掉 UTF-8 BOM",
                "脚本首行用 chcp 936 >nul（不要用 chcp 65001 配 UTF-8 正文）",
                "cmd /c 启动归墟.bat 实测输出中文正常、无解析错误"
            ],
            "notes": "Windows 中文系统 cmd 默认按 cp936 解析批处理；批处理文件应保持 GBK + CRLF。"
        },
        "status": "resolved", "occurrences": 1, "attempts": 1, "hits": 0,
        "tags": ["启动", "BAT", "乱码", "编码", "GBK"],
    },
    {
        "id": "FR-20261226-194800-a003",
        "at": "2026-12-26T19:48:00+08:00",
        "last_seen": "2026-12-26T19:48:00+08:00",
        "source": "seed",
        "category": "port_occupied",
        "signature": "port_occupied_foreign",
        "title": "8765 被残留 python -m http.server 占用，浏览器打开是目录列表",
        "symptom": "双击 启动归墟.bat 后浏览器显示 “Directory listing for /”（列着 .workbuddy/、assets/ 等目录），归墟界面打不开。原因是 8765 被一个残留的 python -m http.server 静态服务器占用，而启动脚本只判断端口有监听就当作归墟已在运行，直接打开了错误的页面。",
        "error_log": (
            "$ curl -s http://127.0.0.1:8765/ | head -6\n"
            "<!DOCTYPE HTML PUBLIC ...>\n"
            "<title>Directory listing for /</title>\n"
            "<h1>Directory listing for /</h1>\n"
            "$ curl -s http://127.0.0.1:8765/api/v1/health\n"
            "Error code: 404 - File not found.\n"
            "$ netstat -ano | findstr :8765\n"
            "  TCP    127.0.0.1:8765    0.0.0.0:0    LISTENING    145824\n"
            "$ 进程命令行：python.exe -m http.server 8765 --bind 127.0.0.1"
        ),
        "evidence": {
            "port": 8765, "pid": 145824,
            "cmdline": "python.exe -m http.server 8765 --bind 127.0.0.1",
            "page_title": "Directory listing for /", "health_http": 404,
            "started_from": "F:\\WORK\\2026-12-23-15-06-31（工作区根目录）"
        },
        "resolution": {
            "type": "seed", "action": "terminate_foreign_listener", "result": "ok",
            "verified_at": "2026-12-26T19:50:00+08:00",
            "steps": [
                "确认 8765 的健康检查不是归墟：GET /api/v1/health 返回 404 或非 JSON（目录列表多为 HTML）",
                "netstat -ano | findstr :8765 找到监听 PID，并核对其命令行是 python -m http.server",
                "结束该残留进程：taskkill /F /PID <PID>",
                "重新启动归墟（启动归墟.bat / app\\.venv\\Scripts\\python.exe app\\server\\main.py）",
                "验证：GET /api/v1/health 返回 {\"ok\":true,\"name\":\"归墟\",...}，首页标题为「归墟 · 本地知识库」",
                "启动脚本端口检测改为先校验 /api/v1/health 返回 ok 才认为归墟已运行；被其他程序占用时报错中止并提示换端口"
            ],
            "notes": "只有命令行确认为 -m http.server 或 app\\server\\main.py 的进程才允许自动结束；其他程序占用端口时不自动结束，改为记录并提示人工处理。"
        },
        "status": "resolved", "occurrences": 1, "attempts": 1, "hits": 0,
        "tags": ["启动", "端口", "http.server", "目录列表", "8765", "占用"],
    },
    {
        "id": "FR-20261226-211500-a004",
        "at": "2026-12-26T21:15:00+08:00",
        "last_seen": "2026-12-26T21:15:00+08:00",
        "source": "seed",
        "category": "plugin_asset",
        "signature": "asset_expired_signature_img_zcool_cn",
        "title": "网页采集插件：图片链接签名已过期（站酷 CDN HTTP 403 expired timestamp）",
        "symptom": "用浏览器插件采集站酷（www.zcool.com.cn）文章后，图片没有本地化（例如 5 张全部失败，或 130 张里只成功 6 张），正文只留下外链图片地址，断网 / 离线时看不到图。条目 扩展/抓取信息.json → images.failed 的原因写作 fetch_http_error，底层 HTTP 403，CDN 响应头 X-Tengine-Error: denied by req auth: expired timestamp。",
        "error_log": (
            "图片本地化结果：成功 0 / 共 5 张，失败 5 张，超出上限 0 张\n"
            "- https://img.zcool.cn/community/6b161f562a9d75g0lqvmui1663.png?x-oss-process=... → fetch_http_error · HTTP 403\n"
            "  CDN: denied by req auth: expired timestamp\n"
            "诊断: expired_signature\n"
            "原因：站酷图片 URL 带 k=...&t=<十六进制时间戳> 签名（如 t=6b2fb6db → 2026-12-26 20:45:15 到期）。"
            "浏览器打开页面时签名有效，用户过一段时间（如 20:45 打开、21:21 才点采集）再采集时签名已过期，"
            "服务端此时按旧 HTML 下载图片被 CDN 拒绝（403）。同库 12-25 当天立即采集的条目 9/9 成功。"
        ),
        "evidence": {
            "stage": "asset", "code": "asset_expired_signature", "http_status": 403,
            "host": "img.zcool.cn", "cdn_error": "denied by req auth: expired timestamp",
            "pages": ["https://www.zcool.com.cn/work/ZNzQ0NTcyMTI=.html", "https://www.zcool.com.cn/work/ZNzQ1MzkyNTY=.html"],
            "note": "签名 t 为十六进制秒级时间戳；延迟采集越久越容易过期",
        },
        "resolution": {
            "type": "seed", "action": "prefetch_on_sniff", "result": "ok",
            "verified_at": "2026-12-26T21:50:00+08:00",
            "steps": [
                "插件 /precheck 或 /auto-learn 嗅探命中可采集模块时，后台立即按当前页 HTML 把图片预取到 归墟/data/临时/预取缓存/（不阻塞嗅探）",
                "用户点采集时，正文本地化优先从预取缓存直取（缓存键去掉 k / t / token / sign 等签名参数，重新签名也能命中），不再联网",
                "仍失败的条目保留外链并标 offline_ready=false、登记 plugin_asset 故障；可在条目上「重试本地化」（POST /api/v1/items/{id}/localize-images），或点插件弹窗「从浏览器补采这 N 张」（POST /api/v1/plugin/refetch-assets，取当前浏览器页面里的新签名地址）",
                "补采 / 重试成功后自动把对应 plugin_asset 故障记录标记为 resolved"
            ],
            "notes": "预取缓存仅收录图片（不预取视频），TTL 24 小时、总量上限 500MB，带 LRU 清理；只在出站总开关开启且当前库非敏感库时工作。"
        },
        "status": "resolved", "occurrences": 1, "attempts": 1, "hits": 0,
        "tags": ["插件", "素材本地化", "plugin_asset", "asset_expired_signature", "站酷", "zcool", "签名过期", "预取缓存"],
    },
]
