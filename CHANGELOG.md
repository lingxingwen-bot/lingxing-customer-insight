# 版本记录

## v0.11.0 — 2026-12-30（macOS + Windows 双端）
- **同步时长可自定义 / 支持全部历史聊天记录（双端共用）**：
  - 后端 `/api/sync` 支持 `scope: all | <N>d | days:<N>`，也兼容 `{scope:"custom", days:N}`；自定义天数校验 1~36500（超出返回 400）；`sync.scope_since()` 统一换算时间窗（今日 0 点 / all=0 / 近 N 天）
  - **解除每群最多 5 页的限制**：`sync.fetch_messages()` 默认不设页数上限（`all` 或长时段时逐群一直翻页到超时间窗 / 最早一条），保留 2000 页安全帽 + 数据源忽略 offset 时的无进展保护
  - `_save_messages()` 改 `db.exmany()` 批量入库（`executemany` + 单次提交），全量历史写入更快
  - 同步结果/进度文案带范围标签（如 `【近 30 天】`、`【全部历史】`），`sync_log.kind` 记录实际 scope；同步并分析对任意非 scan 范围生效
  - 前端新增 **「⏱ 自定义拉取范围」弹窗**：预设 今日 / 近 7 天 / 近 30 天 / 近 90 天 / 全部历史 / 自定义天数（输入框），带「同步后自动分析有新增消息的客户」勾选与说明；入口加在工作台头部、首次使用引导、数据源卡片、客户列表头部、设置页头部与同步卡片
- **Windows 增量同步修复**：`wecom_win.conversations()` 之前把 `last_message_id` 恒置为 `None`，导致 Windows 每次同步都会重拉所有群、增量失效；现改用会话 `last_timestamp`（秒）作为增量标记，与 macOS 的 `last_message_id` 等价（两端共用 `_uptodate` 逻辑，macOS 行为不变）
- **AI 分析候选消息 120 → 400 条**（`analyze_one`）：prompt 仍受 `build_prompt` 字符预算约束，不增加 token 消耗，消息条数多但单条短的群时间跨度覆盖更完整
- 版本号：`APP_VERSION` / macOS `Info.plist` → 0.11.0（启动器二进制无逻辑改动，无需重编 .app / .exe）
- 实测：macOS 临时库模拟 350 条/350 天消息，`days:30` 只入库时间窗内 31 条、`all` 翻 4 页拿全 350 条、再次 `all` 增量跳过、数据源忽略 offset 时不死循环、`/api/sync` 自定义天数越界返回 400；Windows 测试机（Python 3.13）编译检查 + `wecom_win.conversations()` 毫秒时间戳归一为增量标记 + 同一套同步范围测试全部通过

## v0.10.0 — 2026-12-30（macOS + Windows 双端）
- **桌面启动程序（双端，双击即用，不用终端 / 不用输网址）**：
  - macOS：仓库根目录 `客户洞察分析系统.app`（App Bundle + 应用图标，`LSUIElement` 不占 Dock）；双击后探测 `/api/health` → 没运行就 `nohup` 后台启动 `app/server.py`（日志 `app/data/launcher.log`）→ 用 Chrome / Edge 的 `--app` 应用窗口模式打开（没有就退回默认浏览器）；找不到 Python / 端口被占用会弹中文对话框；源码在 `launcher/mac/`，`build.sh` 可重建
  - Windows：仓库根目录 `客户洞察分析系统.exe`（C# WinForms 无窗口启动器，用系统自带 .NET Framework 4 `csc.exe` 编译，源码 `launcher/windows/Launcher.cs` + `build.bat`）；自动从注册表 / `%LocalAppData%\Programs\Python` / PATH 找 Python 3.9+（跳过 WindowsApps 商店占位别名）→ 隐藏窗口启动服务（`CI_LOG_FILE` 写日志）→ 用 Edge / Chrome `--app` 窗口打开；带单实例互斥锁，连点两次只起一个服务
  - 两端统一行为：服务已运行则直接再开一个窗口；启动失败弹窗带日志线索
- **退出系统**：侧边栏底部新增「⏻ 退出系统」按钮（`POST /api/shutdown` 关闭本地服务，页面显示已退出提示）；新增 `GET /api/health`（返回 `{ok, app, version, pid}`）供启动程序探测；服务启动写 `app/data/server.pid`；`CI_LOG_FILE` 环境变量可把 stdout/stderr 直接写日志文件（Windows 无黑窗方案）
- 图标：`launcher/icon/`（`AppIcon.icns` / `app.ico` / `icon-256.png` 预览），App 与 exe 共用
- **双端同步更新约定**写入 README：后续所有更新同时覆盖 macOS 与 Windows；平台差异只在 `wecom.py`/`wecom_win.py` 与 `launcher/mac`、`launcher/windows`
- `.gitattributes`：补充 `.app` 内启动脚本 LF、`.icns/.ico/.exe` 二进制
- 实测：macOS LaunchServices 打开 .app → 后台起服务 → health 正常 → 退出关闭 → 重复启动 0.5s 复用；Windows 编译 exe 后实测启动（隐藏窗口，health OK）/ 复用 / 并发双开只起一个 / 退出关闭，全部通过

## v0.9.4 — 2026-12-30
- **客户列表导出 CSV**：新增 `GET /api/customers/export`（UTF-8 BOM，Excel 直接打开），尊重当前筛选条件（搜索 / 等级 / 实施状态 / 使用板块 / 业务情况 / 健康状态）；列为 客户ID / 客户名称 / 客户等级 / 实施状态 / 负责人 / 健康状态 / 健康分 / 使用板块 / 业务情况 / 群数 / 消息数 / 最近活跃；客户列表头部加「⇩ 导出 CSV」按钮
- **批量导入客户信息（以客户ID为准）**：新增 `POST /api/customers/import`，服务端一次性校验+更新，支持列 客户ID（唯一匹配键）/ 客户名称 / 客户等级 / 实施状态 / 负责人；留空单元格=不修改，「未赋级/无」清空等级，「无/-」清空负责人；等级支持 `S/A/B/C`（容忍「S级」写法），实施状态支持「验收/上线/完成」→已验收、「实施/进行」→实施中；仅按 ID 匹配，不再按名称猜测
- 导入结果返回 更新 / 无变化 / 未匹配客户ID（附样例）/ 字段无法识别（附样例）/ 缺少客户ID 统计；同一 ID 多行时后者覆盖前者；前端导入弹窗重写（新模板 `客户ID,客户名称,客户等级,实施状态,负责人`），导入后自动刷新列表；修复此前依赖内存筛选列表匹配、筛选状态下会漏匹配的问题

## v0.9.3 — 2026-12-30
- **「同步今日并分析」按钮**（工作台 / 客户列表 / 数据接入与设置）：`POST /api/sync` 新增 `analyze: true`，同步完成后自动对「本次拉到新消息的客户」启动 AI 分析任务（`result.analyze_job_id`），前端接着轮询分析进度；无新消息则提示无需重新分析；模型未配置时直接拦截并提示先配 Key
- **「分析全部客户」按钮**：`POST /api/analyze` 新增 `{all: true}` → `analyze.select_targets(None)`，批量分析所有有聊天记录的客户（当前 97 家，按等级优先 + 最近活跃排序）；点击前弹确认框显示家数
- `/api/status` 的 counts 新增 `with_messages`（有聊天记录的客户数）；同步结果新增 `customer_ids`（本次有新消息的客户）
- 若已有分析任务在跑，同步后不会重复启动分析，结果里带提示

## v0.9.2 — 2026-12-30
- **增量同步聊天记录（提速）**：wecom-local 每次调用都要重新 attach 企微（约 2.5 秒，且 lldb 独占只能串行），所以改为「只拉有新消息的群」——`sync_conversations()` 扫会话列表拿到每个群的 `last_message_id`，`sync_messages()` 跳过「最新消息 ID 没变、且上次覆盖的时间窗不短于本次」的群
- `conversation` 表新增 `synced_last_id` / `synced_since`（老库 `db.init()` 自动 `ALTER TABLE` 补列）；拉取成功才写标记，失败的群下次自动重试
- 进度与结果文案带「跳过 N 个无新消息群」；没有需要拉取的群时直接完成，不再空转
- 单客户「同步」也会更新同步标记；页面文案补充增量说明

## v0.9.1 — 2026-12-30
- **Windows 版数据源（新增，macOS 不变）**：Windows 上 `wecom-local` 不可用，改用 [wecom-agent](https://github.com/freanocank/wecom-agent) 的 Windows 本地读取（`decrypt/windows/run.ps1`）；`wecom.py` 按 `sys.platform == "win32"` 自动切到新模块 `app/wecom_win.py`，macOS 的 wecom-local 封装保持原样
- `app/wecom_win.py`：调 PowerShell（`app/win/run_wecom.ps1`，固定 UTF-8 输出）→ wecom-agent `conversations / chat / members --json`，映射为原数据结构；`S:` 开头会话按单聊过滤，其余按群聊；`send_time` 毫秒自动归一为秒；`PAGE_SIZE=500` 减少翻页（每次调用都要重新取密钥）；`run_wecom.ps1` 只保留 ASCII 字符（Windows PowerShell 5.1 会把无 BOM 的 .ps1 按 ANSI 读，中文注释会破坏解析）
- 设置页新增「Windows 数据源 · wecom-agent」卡片（仅 Windows 显示）：填 wecom-agent 目录 / 企业微信数据目录（WECOM_DATA_DIR），支持自动识别 `文档\WXWork\*\Data`，带「检测数据源」按钮（`POST /api/settings/test-wecom`）与状态提示
- `db.py` 设置项新增 `wecom_agent_dir` / `wecom_data_dir`；`/api/status`、`/api/settings` 增加 `platform`
- 工作台与设置页文案按平台切换 wecom-local / wecom-agent；新增 `start.bat`（Windows 一键启动，UTF-8 控制台）
- README 新增「Windows 版」章节（环境要求、启动与首次配置、与 macOS 的差异、注意事项）

## v0.9.0 — 2026-12-30
- **本地可运行版 MVP（app/）**：Python 标准库后端 + 原生 JS 前端，`python3 app/server.py` 一条命令启动（默认 127.0.0.1:8765）
- 数据层：SQLite（客户 / 群 / 消息 / 成员 / 需求 / 竞品信号 / 情绪 / 同步日志）+ 本机 settings.json（API Key 权限 600）
- 客户识别：群名解析（ID + 公司名 + 领星服务群，顺序不限）+ 同客户 ID 多群自动合并 + 无 ID 群待确认（P-xxxx）
- 企微同步：wecom-local 全局锁串行封装（失败重试）；支持 仅扫描群名 / 今日 / 近 7 天 / 近 30 天 / 全部；后台任务进度轮询
- AI 分析：OpenAI 兼容协议，支持 豆包火山方舟 / DeepSeek / OpenAI / 通义千问 / 自定义 / 演示模型；线程池并发（可调 1~12）；单次调用产出 摘要 + 业务画像 + 实施需求 + 产品优化需求 + 竞品信号 L1–L4 + 情绪指数；每条结论带回配证据消息的 quote / 发言人 / 时间 / 置信度
- 健康分：情绪指数 − 需求负荷 − 竞品等级 − 负面占比 → 健康 / 需关注 / 风险 / 流失预警
- 界面：工作台总览、客户列表（搜索 + 等级/实施状态/使用板块/业务情况/健康状态筛选 + CSV 导入实施状态）、客户 360（六平级页签 + 改等级/实施状态 + 识别群成员/KP + 会话纪要气泡与证据标签）、需求中心（实施/优化两列并行 + 状态流转）、数据接入与设置
- 群成员与 KP：拉取 wecom members 缓存，按群昵称推断 老板 / 财务负责人 / 供应链负责人 / 运营负责人 / IT 对接人
- README 增补本地运行、环境要求、API 清单；.gitignore 排除 app/data/ 与 __pycache__

## v0.8.0 — 2026-12-30
- 新增设计方案「增强设计」页（/enhance）：4 个方案级优化（数据可信度 · 团队汇总 · 成本分级 · 准确率度量）+ 11 个新增功能（4 P0 / 4 P1 / 3 P2）+ P0 详细设计 + 6 张新表 + 成功指标 & 风险清单 + 排期增补
- 总览功能地图 8 → 9 大模块（新增「行动闭环」），顶部统计同步
- 架构页：数据模型 / 准确性与成本补充「预算与分级」；迭代路线扩到 12 周 6 个里程碑
- 封装与分发：首次同步文案改为「S 级先跑、其余夜间分批」；补团队汇总模式指引
- 客户列表副标题标注「原型演示 8 条样本」

## v0.7.0 — 2026-12-30
- 客户列表：搜索框（客户名称 / 客户ID / 别名）+ 客户等级（S/A/B/C）+ 实施状态 + 使用板块（订单 / 采购 / 库存 / FBA / 广告 / 财务 / 报表）+ 业务情况（平台 / 配送方式）+ 健康状态，全部为可点筛选，可叠加，带「筛选出 N 条」「重置筛选」与空状态
- 客户业务列新增「板块」小字；字段规范新增「使用板块」字段

## v0.6.0 — 2026-12-30
- 实施状态只保留两个值：实施中 / 已验收
- 客户列表新增「⇪ 导入实施状态」弹窗，支持 CSV 真实解析（按客户ID / 客户名称匹配）+ 模板下载
- 客户 360 页头徽标、字段规范、健康分因子文案同步

## v0.5.0 — 2026-12-30
- 新增「设计方案 · 封装与分发」页：交付形态、首次启动向导、目录结构、安装包 / 升级 / 团队配置包、安全合规、两周 MVP
- 客户信息字段规范重写：从企微群名自动识别客户 + 同 ID 多群合并 + 待确认队列
- 客户列表新增「群名解析」横幅；数据接入页客户卡片改为「客户识别 · 来自企微群」

## v0.4.0 — 2026-12-30
- 设置页新增「同步调度 · 并发拉取」、手动「同步今日聊天记录」按钮、超过 1 天未更新的过期提醒弹窗

## v0.3.0 — 2026-12-30
- 客户 360 需求拆为独立页签：概览 / 实施需求 / 产品优化需求 / 竞品 / 情绪 / 会话纪要（六个平级）
- 产品优化需求对齐飞书需求单格式，一键预填跳转（字段值与真实表单校准）
- 会话纪要新增「消息记录原话」气泡

## v0.2.0 — 2026-12-30
- 数据接入与设置页新增「模型 API 接入」：豆包 / DeepSeek / OpenAI / 通义千问，自带 Key，并发限流与主备路由
- 新增「分析调度 · 并发池」；架构页新增「并发分析与提示词设计」

## v0.1.0 — 2026-12-30
- 初版：设计方案 12 个页面 + 高保真可交互原型（工作台总览、客户列表、客户 360、需求中心、竞品雷达、情绪与预警、数据接入）
- 基于 wecom-local 的企微聊天记录采集设计
