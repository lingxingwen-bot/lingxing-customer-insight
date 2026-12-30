# 领星ERP · 客户洞察分析系统（设计方案 + 交互原型）

从企微聊天记录（[wecom-local](https://github.com/BobbyCats/wecom-local)）自动识别客户、提炼**实施需求、产品优化需求、竞品信号、客户情绪**的一站式客户洞察系统。

本仓库包含两部分：

1. **本地可运行版 MVP（`app/`）**：纯 Python 标准库，读你本机企业微信聊天记录（wecom-local）→ SQLite → 配置自己的模型 API → 并发分析 → 本地 Web 界面。同事把仓库 clone 下来就能在自己电脑上跑。
2. **设计方案 + 高保真可交互原型（`customer-insight-design.html`）**：单文件 HTML，双击用浏览器打开就能看设计全貌与可点原型。

---

## 本地运行版（MVP · v0.14.0，可直接使用）

> macOS 走 wecom-local（下文不变）；**Windows 走 wecom-agent，见后面的「Windows 版」章节**。

### 环境要求

- macOS（或能运行 `wecom-local` 的系统）、Python 3.9+（**不需要安装任何第三方依赖**）
- 本机已安装并登录 **企业微信桌面端**
- 已安装 [wecom-local](https://github.com/BobbyCats/wecom-local)，可执行文件在 `~/.local/bin/wecom-local`（或用环境变量 `WECOM_BIN` 指定）
- 一个大模型 API Key（豆包火山方舟 / DeepSeek / OpenAI / 通义千问 / 任意 OpenAI 兼容接口；暂不配可以先用内置「演示模型」体验）

### 启动（双击启动程序，无需终端 / 不用输网址）

```bash
git clone https://github.com/lingxingwen-bot/lingxing-customer-insight.git
```

clone 下来后，直接在仓库文件夹里双击对应系统的启动程序即可：

| 系统 | 双击这个 | 说明 |
| --- | --- | --- |
| **macOS** | `客户洞察分析系统.app` | 自动检查/后台启动本地服务（无终端窗口），用 Chrome / Edge 的「应用窗口」模式打开（没有就退回默认浏览器）；可拖到程序坞（Dock）当快捷方式，但别把 .app 单独拷走（它按相对路径找 app/） |
| **Windows** | `客户洞察分析系统.exe` | 自动找 python（注册表 / 常见安装目录 / PATH，自动跳过微软商店占位别名）→ 后台启动服务（无黑窗）→ 用 Edge / Chrome 应用窗口打开；需要本机已装 Python 3.9+ |
| 两端通用 | 页面左下角「⏻ 退出系统」 | 关闭本地服务；下次使用重新双击启动程序即可（服务已在运行时会直接再开一个窗口，不会重复启动） |

启动程序的行为（两端一致）：先探测 `http://127.0.0.1:8765/api/health` → 已在运行就直接开窗口；没运行就后台启动 `app/server.py` 并等它就绪（最长 40 秒，失败会弹窗提示原因和日志位置）→ 再开窗口。日志在 `app/data/launcher.log`。找不到 Python、端口被占用都会弹出中文提示。

- 进阶 / 调试仍可用命令行：`python3 app/server.py`（macOS 也可 `./start.sh`；Windows 的 `start.bat` 保留作控制台方式）。
- 端口 / Python 路径可用环境变量覆盖：`CI_PORT`、`CI_PYTHON`、`CI_NO_BROWSER=1`（只起服务不开窗口）。
- 源码在 `launcher/`：`launcher/mac/`（.app 模板 + `build.sh` 一键重建）、`launcher/windows/Launcher.cs` + `build.bat`（用 Windows 自带的 .NET Framework `csc.exe` 编译，无需额外依赖）、`launcher/icon/`（图标）。
- 从浏览器直接下载 zip（而不是 `git clone`）的：macOS 首次打开若提示「无法验证开发者」，在 .app 上**右键 → 打开**一次即可；Windows 若被杀毒软件拦截，可用 `start.bat` 兜底。

数据全部落在本机 `app/data/`（已 gitignore，绝不入库）：
`app/data/app.db`（SQLite）、`app/data/settings.json`（模型配置 + API Key，权限 600）。

### 首次使用 3 步

1. **同步客户群**：工作台点「仅扫描群名」（3 秒：扫描 960+ 会话，命中 680+ 领星群，按群名里的客户 ID 识别公司、同 ID 多群自动合并为一家客户）；再同步聊天记录——点「同步今日聊天记录 / 同步今日并分析」，或点 **「⏱ 自定义拉取范围」** 选择 今日 / 近 7 天 / 近 30 天 / 近 90 天 / **全部历史** / **自定义 N 天**（1 ~ 36500 天），并可勾选「同步完成后自动分析有新消息的客户」。wecom-local 只能串行调用、每个群约 2~3 秒；今日/近 7 天首次约 1~2 分钟，**全部历史**会逐群翻页到每个群最早一条消息，群多时较久；之后是**增量同步**——会话列表里每个群的最新消息没变、且上次已覆盖同样时间窗的群直接跳过，只拉有新消息的群，通常几秒~十几秒。
2. **配置模型**：进「数据接入与设置」→ 选服务商 → 填 Base URL / 模型名 / API Key → 保存 →「测试连接」。也可以点「演示模型（Mock）」不配 Key 先体验流程（结果会明确标注为演示、非真实 AI 分析）。
3. **开始分析**：工作台「分析 Top 20 活跃客户」批量分析（后台线程池并发，并发数可调）；或任意客户 360 里点「立即分析」——分析时会**自动同步群成员并识别 KP**（不需要单独点 KP 按钮）；也可单独点「仅刷新群成员 / KP」。

### 已实现的功能（对照设计原型）

| 模块 | 实现内容 |
| --- | --- |
| 客户识别 | `parser.py` 解析群名「ID + 公司名 + 领星/ASINKING 服务群」（顺序不限），排除内部群；同客户 ID 多个群（服务群 / 财务群 / 供应链群 / 广告群 / 关务群 / 培训群）自动合并；无 ID 的领星群建为待确认客户 `P-xxxx` |
| 数据同步 | `wecom.py` 封装 wecom-local（全局锁串行，失败重试）；`sync.py` 支持 仅扫描群名 / 今日 / 近 7 天 / 近 30 天 / 近 90 天 / **全部历史** / **自定义 N 天（1~36500，`days:N`）**，消息批量入库 SQLite（`executemany`，消息、群、成员、去重）；**全部历史 / 长时段不再受页数上限限制**（逐群翻页到最早一条，带无进展保护）；**增量拉取**：`conversation.synced_last_id` / `synced_since` 记录已同步进度，最新消息 ID 没变且时间窗已覆盖的群直接跳过（失败的群不标记、下次自动重试）；Windows 侧用群最后消息时间戳作为增量标记（修复此前每次全量重拉） |
| AI 分析 | `analyze.py` + `llm.py`：OpenAI 兼容 Chat Completions，多线程并发；一次调用产出 摘要 + 业务画像 + 实施需求 + 产品优化需求 + 竞品信号(L1–L4) + 情绪指数；**分析时自动刷新群成员并识别 KP**（写入客户档案并带入分析提示词，单个群拉取失败不影响分析）；每条结论带 原话 quote / 发言人 / 时间 / 置信度，并回配到证据消息 `message_id`；**实施/培训需求严格判定**：只保留需顾问实际投入动作的待办，单次答疑/规则确认/故障报错/权限入口问题不算实施或培训需求，培训赋能仅限「板块级基础操作熟练度确实低」（如不会基础发货流程、SKU 创建）且原话有证据，培训类再经 `_training_need_ok` 兜底校验 |
| 健康分 | 情绪指数 − 需求负荷扣分 − 竞品扣分（L4 −30 / L3 −20 / L2 −10 / L1 −2）− 负面占比扣分 → 健康 / 需关注 / 风险 / 流失预警 |
| 工作台总览 | KPI、客户健康分布环图、实施/优化需求分类分布、风险客户、最新需求、最近竞品信号、数据源与模型状态、一键同步/分析；「同步今日并分析」= 同步完成后自动对拉到新消息的客户启动 AI 分析，「分析全部客户」= 批量分析所有有聊天记录的客户 |
| 客户列表 | 602 家客户；搜索客户名称 / ID / 别名；筛选：客户等级 S/A/B/C/未赋级、实施状态（实施中/已验收）、使用板块、业务情况（平台/配送）、健康状态（健康/需关注/风险/流失预警/未分析）；行点击或「查看客户详情 →」进入客户 360；**导出 CSV**（按当前筛选导出，Excel 可直接打开）；**批量导入客户信息**（以客户ID为准，一次可改 客户名称 / 客户等级 / 实施状态 / 负责人，带模板下载，导出→改→再导入闭环） |
| 客户 360 | 侧边栏「客户 360」入口（自动打开上次查看的客户，记住选择）；六个平级页签：概览 / 实施需求 / 产品优化需求 / 竞品 / 情绪 / 会话纪要；头部可直接改客户等级与实施状态；**立即分析时自动拉取群成员并推断 KP**（老板/财务负责人/供应链负责人/运营负责人/IT 对接人），也保留「仅刷新群成员 / KP」；产品优化需求支持「↗ 飞书需求单」一键预填跳转 |
| 客户业务画像 | 平台、配送方式、主营品类、主要站点、使用板块（来自 AI 抽取） |
| 需求中心 | 实施需求与产品优化需求两列并行（互不挤占）、优先级筛选、状态流转（待确认→已确认→已提单→已解决/已忽略）、复制需求文案；卡片客户名「查看客户详情 →」直达客户 360；产品优化需求「↗ 飞书需求单」弹窗核对字段后一键跳转飞书表单（已预填 企业ID / 模块-落地页 / 反馈描述 / 反馈角色 / 竞品 / 平台 / 区域 / 提交人） |
| 会话纪要 | 按客户/群筛选的历史消息气泡（领星同事右侧蓝底），需求证据 / 竞品证据自动打标签，按天分隔，加载更早消息 |
| 设置 | 豆包 / DeepSeek / OpenAI / 通义千问 / 自定义 / 演示模型；Base URL、模型名、API Key（回显脱敏、只存本机）、温度、分析并发；测试连接；企微数据源状态；封装分发说明 |

### 目录结构（app/）

```
launcher/
├── mac/           # 客户洞察分析系统.app 模板（Info.plist + 启动脚本 launcher）+ build.sh 重建到仓库根目录
├── windows/       # Launcher.cs（C# 启动器源码）+ build.bat 编译成仓库根目录的「客户洞察分析系统.exe」
└── icon/          # 图标：AppIcon.icns（mac）/ app.ico（win）/ icon-256.png（预览）
app/
├── server.py      # HTTP 服务（ThreadingHTTPServer）：静态页面 + JSON API（端口 8765；/api/health、/api/shutdown）
├── db.py          # SQLite schema + settings.json 读写
├── parser.py      # 群名 → 客户 ID / 公司名 / 群类型
├── wecom.py       # wecom-local CLI 封装（串行锁）；Windows 下切换为 wecom_win
├── wecom_win.py   # Windows 数据源：包装 wecom-agent 的 decrypt/windows/run.ps1（仅 win32 生效）
├── win/           # run_wecom.ps1：固定 UTF-8 输出后转调 wecom-agent 入口
├── sync.py        # 会话扫描 → 客户/群；按时间窗拉消息
├── members.py     # 群成员缓存 + KP 角色推断
├── llm.py         # OpenAI 兼容 Chat Completions 客户端 + 服务商列表
├── analyze.py     # 提示词、并发分析、mock 演示模型、健康分
├── jobs.py        # 后台任务内存进度表
├── static/        # index.html / app.js / style.css（原生 JS，无构建）
└── data/          # 运行时生成：app.db + settings.json（已 gitignore）
```

### 主要 API（供二次开发）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 轻量健康检查 `{ok, app, version, pid}`（启动程序用它判断服务是否已就绪） |
| POST | `/api/shutdown` | 关闭本地服务（页面「⏻ 退出系统」调用） |
| GET | `/api/status` | 企微状态、数据量、模型配置、上次同步 |
| GET | `/api/dashboard` | 工作台统计（KPI、健康分布、风险客户、最近需求/竞品） |
| GET | `/api/customers?q&grade&stage&module&biz&status` | 客户列表（筛选 / 搜索） |
| GET | `/api/customers/export?q&grade&stage&module&biz&status` | 导出客户列表 CSV（UTF-8 BOM，列：客户ID/客户名称/客户等级/实施状态/负责人/健康状态/健康分/使用板块/业务情况/群数/消息数/最近活跃；尊重筛选条件） |
| POST | `/api/customers/import` | 按客户ID批量导入客户信息 `{rows:[{id,name?,grade?,stage?,owner?}]}`，返回 `updated/unchanged/unmatched/invalid/no_id` 统计与样例；空值=不修改，「未赋级/无」清空等级，「无/-」清空负责人 |
| GET | `/api/customers/<id>` | 客户 360 详情（群、需求、竞品、情绪、成员） |
| GET | `/api/customers/<id>/messages?limit&conv` | 会话纪要 |
| PATCH | `/api/customers/<id>` | 改等级 `grade` / 实施状态 `stage`（仅 实施中/已验收）/ 负责人 `owner` |
| POST | `/api/customers/<id>/sync` | 同步该客户近 14 天消息 |
| POST | `/api/customers/<id>/members` | 拉取群成员并识别 KP（`force:true` 强制刷新） |
| POST | `/api/customers/<id>/analyze` | 单客户立即分析（同步返回） |
| POST | `/api/sync` | 后台同步 `{scope: scan\|today\|all\|7d\|30d\|90d\|<N>d\|days:<N>\|custom+days, analyze?: true}` → `job_id`（`days` 需在 1~36500 之间，超界返回 400）；带 `analyze` 且同步拉到新消息时，自动再起一个分析任务（`result.analyze_job_id`）；常用入口是页面上的「⏱ 自定义拉取范围」弹窗 |
| POST | `/api/analyze` | 后台批量分析 `{limit}`、`{all: true}`（所有有聊天记录的客户）或 `{ids:[...]}` → `job_id` |
| GET | `/api/jobs/<id>` | 任务进度 |
| GET/POST | `/api/settings` | 读/存模型配置（Key 只回显掩码）；Windows 下额外读写 `wecom_agent_dir` / `wecom_data_dir` |
| POST | `/api/settings/test` | 测试模型连接 |
| POST | `/api/settings/test-wecom` | 检测企微数据源（Windows 真读一次 wecom-agent；macOS 走 wecom-local doctor） |
| GET | `/api/requirements?kind&priority` | 需求中心 |
| PATCH | `/api/requirements/<id>` | 需求状态流转 |

> 本地服务只监听 `127.0.0.1`，不做局域网暴露；API Key 只保存在本机 `app/data/settings.json`。

---

## Windows 版（v0.9.1）

`wecom-local` 只支持 macOS（LLDB attach）。Windows 的数据源改用 [wecom-agent](https://github.com/freanocank/wecom-agent) 的 Windows 本地读取（`decrypt/windows/run.ps1`）。
**macOS 部分没有任何改动**：`app/wecom.py` 运行时按系统自动切换（`sys.platform == "win32"` → `app/wecom_win.py`），其余同步 / 分析 / 界面代码两端共用。

### 环境要求（Windows）

- Windows 10 / 11 + Python 3.10+（安装时勾选 **Add python.exe to PATH**）
- 本机已安装并登录 **企业微信桌面端（WXWork）**；**不要用管理员身份运行本系统**（wecom-agent 的权限校验会拒绝提权会话）
- [wecom-agent](https://github.com/freanocank/wecom-agent)：
  ```bat
  git clone https://github.com/freanocank/wecom-agent
  pip install -r wecom-agent\requirements.txt
  ```
- 一个大模型 API Key（同 macOS；也可先用「演示模型」体验）

### 启动与首次配置（Windows）

```bat
git clone https://github.com/lingxingwen-bot/lingxing-customer-insight.git
cd lingxing-customer-insight
:: 推荐：直接双击仓库根目录的「客户洞察分析系统.exe」（自动起服务 + 应用窗口，无黑窗）
:: 控制台方式（排查用）：start.bat 等价于 python app\server.py，默认 http://127.0.0.1:8765
```

1. 浏览器打开 http://127.0.0.1:8765 →「数据接入与设置」
2. 在「**Windows 数据源 · wecom-agent**」卡片里填两个目录（系统也会自动尝试识别）：
   - **wecom-agent 目录**：克隆下来的仓库根目录（含 `decrypt\windows\run.ps1`）。留空时依次找 项目 `vendor\wecom-agent`、`%USERPROFILE%\wecom-agent`、`文档\wecom-agent`；也可设环境变量 `WECOM_AGENT_DIR`
   - **企业微信数据目录（WECOM_DATA_DIR）**：含 `message.db` 的账号目录，一般在 `文档\WXWork\<账号>\Data`。只登录过一个账号时自动识别（在 `文档\WXWork\*\Data` 下找含 `message.db` 的目录）；也可设环境变量 `WECOM_DATA_DIR`
3. 点「⚡ 检测数据源（读取 1 次企微）」→ 成功后「仅扫描群名」→「同步今日聊天记录」
4. 其余（模型配置、分析、客户 360、需求中心）与 macOS 完全相同

### Windows 与 macOS 的差异

| | macOS | Windows |
| --- | --- | --- |
| 数据源 | wecom-local（`~/.local/bin/wecom-local`） | wecom-agent 的 `decrypt/windows/run.ps1`（经 `app/win/run_wecom.ps1` 固定 UTF-8 输出） |
| 单页拉取条数 | 100 | 500（每次调用都要重新取密钥，减少翻页次数） |
| 启动程序 | `客户洞察分析系统.app`（双击） | `客户洞察分析系统.exe`（双击） |
| 命令行兜底 | `./start.sh` / `python3 app/server.py` | `start.bat` / `python app\server.py` |
| 配置项 | 无 | 设置页「Windows 数据源」：wecom-agent 目录 / 企业微信数据目录 |
| 专属接口 | — | `POST /api/settings/test-wecom`（设置页「检测数据源」） |

### 注意事项（Windows）

- wecom-agent 每次调用都会从 WXWork 进程内存里取数据库密钥（约 3~10 秒），所以 Windows 同步比 macOS 慢一些；同步任务在后台跑，不卡界面。
- 企业微信版本升级后 wecom-agent 可能需要更新（`git pull`）；取不到密钥时先确认企业微信已登录、且本系统**不是**管理员身份运行。
- 会话区分：wecom-agent 的 Windows 会话 ID 以 `S:` 开头是单聊，其余按群聊处理；群名解析、同 ID 多群合并等逻辑两端完全一致。
- 读到的仍是「你自己已登录账号」的本地数据，只在本机处理，不会上传。

---

## 马上看

```bash
git clone https://github.com/lingxingwen-bot/lingxing-customer-insight.git
```

1. 进入仓库目录，双击 **`customer-insight-design.html`**（Chrome / Edge / Safari 均可）
2. 左侧导航切换 13 个页面（6 个设计文档 + 7 个原型页面）
3. 页面里的按钮、筛选、导入、弹窗都是**真交互**，可以随便点

> 同事更新：在仓库目录执行 `git pull` 即可拿到最新版本。

---

## 页面清单

**设计方案**

| 页面 | 内容 |
| --- | --- |
| 总览与功能地图 | 系统定位、角色分工、闭环流程、功能地图 |
| 核心模块设计 | 实施需求辨认 / 系统优化需求总结 / 竞品介入判断 / 客户情绪分析 / 健康分 |
| 技术架构与实现 | 数据采集（wecom-local）、数据模型、并发分析与提示词设计 |
| 封装与分发 | 交付形态、首次启动 5 步向导、目录结构、安装包与升级、安全合规 |
| 客户信息字段规范 | 企微群名自动识别客户、同 ID 多群合并、字段清单 |
| 增强设计 | 4 个方案级优化（数据可信度 / 团队汇总 / 成本分级 / 准确率度量）+ 11 个新增功能（4 P0 / 4 P1 / 3 P2）+ 6 张新表 + 成功指标与风险清单 |

**界面原型**

| 页面 | 内容 |
| --- | --- |
| 工作台总览 | KPI、客户健康分布、待处理预警 |
| 客户列表 | 搜索客户名称 / 客户ID；按客户等级、实施状态、使用板块、业务情况、健康状态筛选；实施状态 CSV 导入 |
| 客户 360 | 概览 / 实施需求 / 产品优化需求 / 竞品 / 情绪 / 会话纪要 六个平级页签；产品优化需求可一键预填飞书需求单；会话纪要带消息原话 |
| 需求中心 | 实施需求 & 产品优化需求池 |
| 竞品雷达 | 竞品提及（L1）→ 对比（L2）→ 评估（L3）→ 流失（L4）四档信号 |
| 情绪与预警 | 情绪走势、P0 / P1 / P2 预警 |
| 数据接入 | wecom-local 并发同步、模型 API 接入（豆包 / DeepSeek / OpenAI / 通义千问）、分析并发池 |

---

## 核心设计要点

- **客户 = 企微群**：扫描本机 wecom-local 会话列表，按群名习惯「ID + 公司名 + 领星服务群」（顺序不限）识别客户；同一 ID 的多个群（服务群 / 财务群 / 供应链群…）自动合并为一家客户
- **每个结论都带证据**：需求、竞品、情绪都附消息原话、时间、置信度，可确认、可追溯
- **客户 360 六页签平级**：实施需求与产品优化需求分成两个独立页签，实施需求再多也不会把产品需求压到下面
- **产品优化需求 → 飞书需求单**：按需求单字段（企业ID、模块-落地页、反馈描述、反馈角色、反馈平台、区域、竞品、提交人）一键预填，跳转后直接提交
- **自带模型 API**：用户自己配置模型和 API Key，多客户并发分析 + 提示词模板，控制上下文与效率
- **实施状态只有两个值**：实施中 / 已验收，支持表格（CSV）批量导入
- **聊天记录同步**：并发拉取、手动「同步今日聊天记录」按钮、超过 1 天未更新弹窗提醒

---

## 目录结构

```
lingxing-customer-insight/
├── 客户洞察分析系统.app            # macOS 启动程序（双击即用，图标 / 无终端窗口）
├── 客户洞察分析系统.exe            # Windows 启动程序（双击即用，无黑窗；由 launcher/windows/build.bat 编译）
├── app/                           # 本地可运行版 MVP（Python 标准库 + 原生 JS）
├── launcher/                      # 双端启动程序源码与图标（mac 模板 / win C# / icon）
├── customer-insight-design.html   # 设计方案 + 高保真原型（单文件，无外部依赖）
├── start.sh / start.bat           # 命令行启动（调试兜底，等价于 python app/server.py）
├── CHANGELOG.md                   # 版本记录
├── README.md
└── .gitignore
```

### 双端同步更新约定（macOS + Windows）

- 以后所有更新（新功能 / 修复 / 文档）**必须同时考虑 macOS 与 Windows 两端**；界面、业务、同步逻辑两端共用同一套 Python + 前端代码，改一处两端同时生效。
- 平台差异只允许出现在：`app/wecom.py`（macOS wecom-local）⇄ `app/wecom_win.py`（Windows wecom-agent）、`launcher/mac/` ⇄ `launcher/windows/`。
- 涉及启动程序的改动（改 `.app` 里的 launcher 脚本后跑 `launcher/mac/build.sh`；改 `Launcher.cs` 后在 Windows 上跑 `launcher/windows/build.bat` 重新生成 exe，再提交回仓库）；只是改了 `app/` 里的代码则不需要重编启动程序。
- 每次发版检查清单：两端各双击一次启动程序 → 打开窗口 → 退出系统 → 再启动；CHANGELOG 写清是否影响双端。

---

## 待办 / Roadmap

- [x] 本地可运行 MVP：wecom-local 采集 + SQLite + 模型 API 并发分析 + 本地 Web 界面（v0.9.0）
- [x] Windows 数据源：接 wecom-agent 的 Windows 本地读取 + 设置页数据源配置（v0.9.1，macOS 不变）
- [x] 桌面启动程序：macOS `.app` + Windows `.exe`，双击即用（自动起服务 + 应用窗口，v0.10.0）
- [x] 可自定义同步范围：今日 / 近 7 / 30 / 90 天 / 全部历史 / 自定义 N 天，并支持同步后自动分析、全部历史逐群翻页拉取（v0.11.0，双端）
- [x] 客户 360 入口补回（侧边栏 + 客户列表/需求卡「查看客户详情 →」）、产品优化需求一键预填飞书需求单、分析客户时自动同步群成员 / KP（v0.12.0，双端）
- [x] 客户列表分页 / 每页条数 / 列配置；同步与分析进度改为页面内嵌进度条（不遮挡操作，v0.13.0，双端）
- [ ] 一键安装包（内置 Python 运行时 / 自动拉取 wecom-local、wecom-agent）
- [ ] 飞书需求单：从「复制文案 / 一键预填跳转」升级为「自动提交」
- [ ] 增强设计中的 P0 功能：我的待办 / 需求闭环 · 群成员异动 · 回复助手 · 交接与周报导出
- [ ] 竞品雷达 / 情绪与预警独立页面（当前聚合在工作台与客户 360）
