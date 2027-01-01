# 归墟 · 故障记录

本文件夹保存归墟（启动、运行、自愈）遇到的**全部故障案例**，既是故障档案，也是软件自动自愈时的“经验库”。

## 目录结构

| 路径 | 作用 |
|---|---|
| `记录/FR-YYYYMMDD-HHMMSS-xxxx.json` | 每条故障的完整记录（时间、现象、错误日志、解决方法、证据） |
| `索引.json` | 轻量索引（列表/检索直接读取；损坏或丢失时会自动从 `记录/` 重建） |
| `README.md` | 本说明 |

## 记录字段

| 字段 | 含义 |
|---|---|
| `id` | 记录编号（`FR-日期-时间-随机`），文件名与编号一致 |
| `at` / `last_seen` | 首次发生时间 / 最近一次发生时间 |
| `source` | 来源：`startup` 启动自检、`runtime` 运行期异常、`manual` 人工登记、`seed` 历史案例、`plugin` 浏览器插件自动上报 |
| `category` | 分类：`port_occupied` 端口占用、`stale_service` 旧服务/僵死进程、`bat_encoding` 启动脚本编码、`dependency_missing` 依赖缺失、`runtime_exception` 运行期异常、`io_error` 读写失败、`config` 配置错误、`plugin_connection` 插件连接失败、`plugin_runtime` 插件运行异常、`plugin_permission` 插件权限/页面受限、`plugin_data` 插件请求或响应数据异常、`plugin_asset` 插件采集的素材（图片 / 视频）未能本地化、`other` 其他 |
| `signature` | 归一化故障指纹（相似故障归为同一指纹，未解决时重复出现只累加 `occurrences`） |
| `title` / `symptom` | 标题 / 故障现象描述 |
| `error_log` | 原始错误日志（最多 12000 字，超出保留首尾） |
| `evidence` | 结构化证据：端口、PID、进程命令行、命中的历史记录 id 等 |
| `resolution` | 解决方法：`type`（auto 自动 / manual 手动 / seed 历史）、`action` 动作标识、`steps` 处理步骤、`result`（ok / failed / pending）、`notes`、`verified_at` |
| `status` | `resolved` 已解决 / `unresolved` 未解决 |
| `occurrences` / `attempts` / `hits` | 发生次数 / 自愈尝试次数 / 被检索命中次数 |
| `tags` / `related` | 标签 / 关联记录 |

## 自动自愈范围（安全边界）

启动前自检 `app/server/fault_heal.py preflight` 会先检索本文件夹中的相似历史案例，只对**白名单进程**自动执行历史成功做法：

1. 残留的静态文件服务器：命令行含 `-m http.server`（典型现象：浏览器打开 8765 显示 `Directory listing for /`）；
2. 旧版本/僵死的归墟进程：命令行含 `app\server\main.py` 且 `/api/v1/health` 未返回归墟健康信息。

其他程序占用端口时**不会**自动结束，只写入一条 `unresolved` 记录并提示人工处理（关闭占用程序或 `启动归墟.bat --port 9000` 换端口）。

## 浏览器插件故障经验

- 插件运行失败时自动写入 `source=plugin` 的记录，并只上报阶段、错误码、状态码、宿主名、消息与堆栈；**不读取或上报页面正文 / HTML / 查询参数**。
- 记录时检索相似历史；只有已解决且 `resolution.action` 属于白名单的历史才会返回为自动修复指令（当前白名单：`retry_once` 接口失败重试一次、`prefetch_on_sniff` 嗅探时预取图片、`use_prefetch_cache` 采集优先使用预取缓存、`browser_refetch` 由插件在页面现场补采素材）。自由文本步骤仅供提示，不会执行。
- 素材本地化失败（`category=plugin_asset`）：采集完成仍有图片未本地化时自动写入记录，错误码如 `asset_expired_signature`（图片 CDN 签名过期，HTTP 403 + `X-Tengine-Error: expired timestamp`）、`asset_http_403`、`asset_timeout`、`asset_too_large`、`asset_not_image`、`asset_max_images`、`asset_incomplete`；指纹按“错误码 + 图片域名”归并。补采 / 重试本地化成功后会把对应记录登记为 `resolved`。
- 自动重试成功会把记录标记为 `resolved`，失败则保留 `unresolved` 并累计尝试次数；主程序启动扫描到未解决记录时，网页端会弹窗提示。

## 手动登记与查询

- 命令行：`python app/server/fault_heal.py list` / `search <关键词>` / `doctor` / `preflight`
- 接口：`GET /api/v1/faults`、`GET /api/v1/faults/{id}`、`POST /api/v1/faults/search`、`POST /api/v1/faults/{id}/resolve`
- 启动扫描：`GET /api/v1/faults/scan`（返回全部未解决故障详情；网页端启动时自动检查并提示）
