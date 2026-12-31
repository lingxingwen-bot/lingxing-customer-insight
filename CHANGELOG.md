## v0.29.7（2027-01-01）

### macOS 同步提速：长时段每群单次读取整群，不再逐页重复 attach
- **根因**：`wecom-local` 每次调用都要通过 LLDB attach 企业微信进程，固定开销约 2.4~2.7 秒；原实现按 100 条/页逐页拉取，单群 4509 条消息需要 46 次调用（约 110 秒），180 天全量同步时活跃群翻页调用次数接近群数的两倍。
- **优化**：
  - `app/sync.py` 的 `fetch_messages`：当数据源支持 `FULL_HISTORY_ONCE` 且时间窗为近 7 天及以上（`since <= now - 2 天`）时，调用一次 `wecom.history(conv_id, limit=0, offset=0)`（`wecom-local history -n 0` 返回该群全部本地可见消息），在本地按 `since` 过滤；今日等短时间窗仍按页拉取最新窗口，避免传输整群历史。
  - `app/wecom.py`：`PAGE_SIZE` 100 → 500（短时段减少翻页调用次数），新增 `FULL_HISTORY_ONCE = True`；Windows 分支显式设为 `False`，Windows 端的 `sync-batch` 批量同步链路保持不变。
  - 界面同步范围提示、帮助文档与 README 同步更新说明。
- **验证**：
  - 实测 `wecom-local history <群> -n 0` 返回 4509 条与本地库该群总数完全一致，耗时 2.69 秒（原 `-n 100` 需 46 次 × 约 2.4 秒 ≈ 110 秒）。
  - 当前本地 135 个有消息群的原翻页调用数 254 次（约 1.88 次/群）→ 新逻辑 135 次（1 次/群），调用次数下降约 47%；180 天首次全量预计从约 35~50 分钟降到约 20~30 分钟（约 485 个活跃群 × 约 2.5~2.7 秒 + 扫描/入库）。
  - macOS 新增 `MacFetchMessagesCase` 4 项测试（长时段单次调用并过滤 since、max_pages 上限、短时段 500 条翻页、Windows 关闭能力旗标不触发单次全量），共 65 项单元测试全部通过。
- **版本**：0.29.7；macOS 重新构建 `.app` / `dist/客户洞察分析系统-0.29.7-macOS-arm64.dmg`（23 MB，SHA256 `df8f1876c9339ef29c6655e4d117b9110dbabcb77ad8c5a1fe03abfea40d9a27`，ad-hoc 签名校验通过）；Windows 同步重打免安装 zip（20.7 MB，SHA256 `561ff9efb5767eb14af4442dd20cd6cc45600c03295ecb720c12f7ed54d27e8c`），Windows 端 65 项单元测试全部通过。

## v0.29.6（2027-01-01）

### Windows 同步大幅提速：批量读取，不再逐群重复取密钥 / 解密整库
- **根因**：Windows 版每同步一个群都会调用一次 `wecom-agent` 的 `run.ps1`，每次都重新扫描 WXWork 进程内存取数据库密钥并解密 300MB 级 `message.db`，单次固定开销约 30~48 秒；同步近 3 天 78 个群逐群串行时约需 40~60 分钟，进度条每个群要等 40 多秒。
- **批量同步链路**：
  - 新增 `launcher/windows/wecom_batch.py`（构建时复制到 `vendor\wecom-agent\decrypt\windows\`）：同一进程里只解密一次 `user.db` / `message.db`，按请求 JSON 一次读取多个群时间窗内的消息；支持翻页、无进展保护、单群错误隔离，响应只保留入库所需字段（约 760 KB / 78 群）。
  - `launcher/windows/patch_wecom_agent.py`：`run.ps1` 补丁新增 `sync-batch` 分支分发到 `wecom_batch.py`；兼容旧版已打管理员补丁的 vendor 增量升级（不重复插入 `OutputEncoding`）；vendor 缺少批量助手文件时构建显式失败。
  - `app/wecom_win.py`：新增 `fetch_histories(requests)`（通过临时请求/响应 JSON 文件传递，避免命令行长度限制；超时随群数放宽；结束后清理临时文件），`BATCH_MAX_CONVS=120`；`app/wecom.py` 的 Windows 分支导出该接口，macOS 保持原路径。
  - `app/sync.py`：`sync_messages` / `sync_customer` 在数据源提供 `fetch_histories` 时优先走分块批量路径（每块最多 120 个群，共用一次密钥扫描与解密；单群错误独立记录、致命错误立即中止、成功群照常更新 synced 标记并刷新 KP）；macOS 无该接口时继续走原串行逻辑。
  - 任务进度在批量读取阶段显示「批量读取聊天记录（1-78 / 78 个群）…」，读取完成后逐群落库并更新进度。
- **构建**：`launcher/windows/build_zip.ps1` 打包时复制 `wecom_batch.py`；恢复 UTF-8 BOM 并增加回归守卫（Windows PowerShell 5.1 解析中文必需）。
- **验证**：macOS 与 Windows 各 61 项单元测试全部通过（新增批量同步合并/分块/单群失败/致命错误/单客户同步、`fetch_histories` 协议、批量助手分页与字段压缩、旧补丁升级幂等、BOM 守卫）。
- **实测（本机 Windows 管理员会话，1305 会话 / 790 领星群 / 258,729 条消息，`message.db` 307 MB）**：独立批量读取 78 个群 39.7 秒返回 1,774 条消息、0 错；在 0.29.6 全新解压目录用真实数据完整执行「同步近 3 天」总耗时 82.4 秒（会话扫描约 36 秒 + 批量读取/落库约 46 秒），78 个群全部成功、写入 1,774 条消息、更新 KP 66 家；旧版 0.29.4 同样数据实测约 38~48 秒/群（78 群预计 40~60 分钟），提速约 35~45 倍。
- **版本与构建**：版本号 0.29.6（`app/server.py`、macOS `Info.plist` / `AppMain.swift` / `build.sh`、README 同步）；重新构建 `dist/客户洞察分析系统-0.29.6-macOS-arm64.dmg`（23 MB，SHA256 `104e134afd2f1d615fddd5d3856d519990acdd5f4f7c0f313f574623c2a0d20d`，ad-hoc 签名校验通过）与 `dist/客户洞察分析系统-0.29.6-Windows-x64.zip`（20.7 MB，SHA256 `62f6e52f55cf1f03c4eb482a7e33589e827d4cdf4eb9731151a7775c2851ca3e`）。

## v0.29.5（2027-01-01）

### GitHub 更新检测与一键下载
- **顶栏新增「⬆ 检查更新」按钮**（`app/static/index.html`、`app/static/style.css`）：启动时后台自动检查，有新版本时高亮为「⬆ 新版本 vX.Y.Z」并在页面顶部展示可关闭的新版本横幅（提示当前版本、最新版本与 Release 名称，支持「前往 GitHub 下载」/「稍后」）；平时点击可手动强制重新检查并 toast 提示「当前已是最新版本」或失败原因。
- **后端更新检查接口**（`app/server.py`）：
  - 新增 `GET /api/update/check`（支持 `?force=1` 绕过缓存），请求 `https://api.github.com/repos/lingxingwen-bot/lingxing-customer-insight/releases/latest`，按 `(major, minor, patch)` 数字比较版本号（`v0.29.5` / `0.29.5` / `0.29.5-beta` 均可解析；`0.29.10 > 0.29.9`）；返回当前版本、最新版本、是否可更新、Release 页面与按平台匹配的安装包下载直链（macOS `-macOS-arm64.dmg` / Windows `-Windows-x64.zip`，找不到资产时回退 Release 页面）。
  - 成功结果进程内缓存 10 分钟、失败结果短缓存 60 秒；GitHub 限流（403/429）、404 无 Release、网络不可达均转为 `ok:false` 中文错误提示，不抛异常、不阻塞启动。
  - `GET /api/status` 增加 `version` 字段；新增 `_parse_version` / `_pick_release_asset` / `_update_error_text` 与独立测试。
- **外链打开与跨端**：前端抽出 `openExternalUrl()`，macOS 走 App 的 `openExternal` 桥接（系统浏览器打开），Windows / 浏览器走 `window.open`；未重复使用本地路径，双端共用同一套 `app/` 改动。
- **帮助文档**：常见问题新增「如何检查更新 / 升级」说明，明确更新提示以 GitHub 已发布 Release 为准。
- **版本与构建**：版本号 0.29.5（`app/server.py`、`launcher/mac/Info.plist`、`AppMain.swift`、`build.sh`、README 同步）；重新构建 macOS `.app`（ad-hoc 签名校验通过）/ `dist/客户洞察分析系统-0.29.5-macOS-arm64.dmg`（23 MB，SHA256 `d032fcdb5137f374d9c3e16e0b581894211b4f343a3a19236a22173d4eb7cab0`）与 `dist/客户洞察分析系统-0.29.5-Windows-x64.zip`（20.7 MB，SHA256 `e9889c1452c5ee673e4d0b0e3fa50ba51c52a9c88bc16060a62bbc30b51c74e1`）。
- **验证**：macOS 55 项单元测试全部通过（新增更新检测 5 项：版本比较与资产匹配、新版本/缓存/强制刷新、同版本与异常降级、`/api/update/check` 路由与 `/api/status` 版本、前端按钮/横幅/帮助守卫）；真实 GitHub API 验证返回最新 `v0.29.3`、本地 `0.29.5` 判定 `has_update:false`；Windows 同步后 55 项测试通过并重建免安装 zip，解压到全新目录后用内置 Python 实测 `api_update_check` 返回 `ok=True / latest=0.29.3 / has_update=False`，确认 `APP_VERSION=0.29.5` 与更新按钮/横幅静态资源已打入压缩包。

## v0.29.4（2027-01-01）

### Windows 数据源：管理员兼容 + 零配置自动识别
- **修复管理员会话无法读取企微**：上游 wecom-agent 的 `decrypt/windows/scope.ps1` / `scope.py` 故意拒绝提权会话（`IsInRole(Administrator)` / `IsUserAnAdmin()`），并要求数据目录属主 SID 必须严格等于当前用户；Windows 管理员账户创建的目录属主常为 `BUILTIN\Administrators`，同时 PowerShell 管道传递 32 位密钥时还可能带 UTF-8 BOM 导致 `bytes.fromhex` 报错。新增构建期补丁脚本 `launcher/windows/patch_wecom_agent.py`（`build_zip.ps1` 第 4 步自动调用，幂等并带 `# CI-ADMIN-PATCH` 标记，上游代码变化导致匹配失败会中止构建）：
  - `scope.ps1`：允许管理员交互式会话（Session > 0），保留服务会话 Session 0 拒绝；当数据目录属主为 `S-1-5-32-544`（Administrators）且当前用户属于本机管理员组时放行；仍保留同一用户 SID、同会话、本地固定/可移动磁盘、禁止重解析点、禁止访问其他用户 profile 等安全边界。
  - `scope.py`：同样仅放宽桌面会话检查；属主不同时通过当前进程 TokenGroups 校验 Administrators 组 SID 后再放行（使用 `ConvertSidToStringSid` 比较）。
  - `run.ps1`：补充 `$OutputEncoding = UTF8(no BOM)`；`wecom_win.py`：密钥解析 `.lstrip("\ufeff")` 容错。
- **Windows 零配置，无需再手工填写 wecom-agent / 企业微信数据目录**（`app/wecom_win.py`）：
  - wecom-agent 目录优先级：环境变量 `WECOM_AGENT_DIR` → 解压目录内置 `vendor\wecom-agent` → 手动设置 → `~/wecom-agent` / `文档\wecom-agent`；旧设置里残留的旧安装路径不会再覆盖内置版本。
  - 企业微信数据目录：优先 `WECOM_DATA_DIR` 环境变量与手动设置；否则自动读取注册表 `HKCU\Software\Tencent\WXWork\DataLocationPath`（支持迁移到 D 盘等任意目录）并回退 `文档\WXWork`，自动展开 `<账号>\Data`（含 `message.db`），排除 `Backup` / `Data.*.old` 等历史目录；多个账号时按 `message.db` 修改时间选当前活跃账号。手动填 WXWork 根目录会自动展开到当前账号 `Data`。
  - `auto_configure()` 在 Windows 启动、读取设置、点击「重新自动识别」时把识别结果写回 `settings.json`；自动识别的数据目录带 `wecom_data_dir_auto: true` 标记，下次继续跟随当前活跃账号（手动保存的目录仍尊重用户选择，点「重新自动识别」则强制忽略旧值重扫）；设置页手动保存会清除自动标记。
  - 调用 wecom-agent 时自动清理被 PowerShell 7 污染的 `PSModulePath`（否则 Windows PowerShell 5.1 无法加载 `Get-Acl`），并把当前进程的内置 Python 目录前置到 `PATH`（确保使用自带 `pycryptodome` / `pywin32` 的运行时，避免系统其它 Python 缺依赖）；常见英文报错翻译成可操作的中文提示。
- **设置界面与文案**（`app/static/app.js`、`app/server.py`）：Windows 设置页改为「Windows 数据源 · wecom-agent（自动配置）」卡片，直接展示自动识别到的两个目录与就绪状态；新增「⟳ 重新自动识别」按钮（`POST /api/settings/auto-wecom`）与「⚡ 检测数据源」按钮；手动目录输入折叠到「高级：手动指定目录（一般不用填）」；引导步骤、帮助文档常见问题、README 与 `使用说明.txt` 同步更新为「管理员身份也可运行、目录自动识别、无需手工填写」。
- **版本与构建**：版本号 0.29.4；重新构建 `dist/客户洞察分析系统-0.29.4-Windows-x64.zip`（SHA256 `777ae6aba3547e76fd2876be32a531ed3637e26688b5657b2cda38aca2aaf946`，20.7 MB）；同步重建 macOS `.app` 与 `dist/客户洞察分析系统-0.29.4-macOS-arm64.dmg`（SHA256 `5ba05ca233eacbac398c2de33152ccc50dc7e0232c11b7b614b89ab1a7b71e12`，ad-hoc 签名校验通过）。
- **验证**：macOS 与 Windows 各 50 项单元测试全部通过（新增自动识别/活跃账号选择/手动覆盖/迁移盘符路径/强制重识别/PSModulePath 清理/补丁幂等与匹配失败测试）；Windows 管理员身份（Administrator，High Mandatory Level）在全新解压目录启动，设置页自动识别内置 vendor 与迁移到 D 盘的活跃账号 `Data`，点击「检测数据源」成功读取真实企业微信会话（1305 个会话，约 34 秒）。

## v0.29.3（2027-01-01）

### 修复 / 调整
- **帮助文档落款署名**：使用帮助弹窗末尾右下角署名由「—— 黄嘉俊」调整为「—— 领星小文」（`app/static/app.js` `helpModalHtml()`），回归测试同步更新。
- 版本号：`APP_VERSION` / macOS `Info.plist` / `AppMain.swift` / `build.sh` → 0.29.3（macOS 静态资源改动，重建 `.app` 与 dmg；Windows `.exe` 已随绿色压缩包重新编译以适配内置运行时）。

### Windows 免安装压缩包
- 新增 Windows x64 绿色压缩包构建（`launcher/windows/build_zip.ps1`）：打包 Python 3.12.10 便携运行时、`pycryptodome` / `pywin32`、应用代码与 `wecom-agent`（`vendor\wecom-agent`），输出 `dist/客户洞察分析系统-0.29.3-Windows-x64.zip`（解压后为单层文件夹，约 20 MB）。
- **免安装、不写系统目录**：解压到任意目录（例如 `D:\客户洞察分析系统`），双击「客户洞察分析系统.exe」即可启动；数据与设置保存在解压目录 `app\data`，不会像之前 Setup.exe 那样直接装到 C 盘；升级时解压覆盖到原目录即可保留数据。
- `Launcher.cs` 优先使用压缩包内置 `runtime\python\python.exe`，并将 `runtime\python` 前置到 PATH，供 wecom-agent 的 `python` 调用使用。
- Windows 实测：解压到非系统盘目录后启动器拉起服务（`/api/health` 返回 0.29.3）、内置 Python 依赖与 wecom-agent 识别、数据写入解压目录 `app\data` 均通过。

### macOS 分发辅助
- 新增 `launcher/mac/一键修复并打开.command`（同步输出到 `dist/一键修复并打开客户洞察分析系统.command`）：ad-hoc 分发时供同事一键清除 `com.apple.quarantine`、校验签名（失败则本机重新 ad-hoc 签名）并打开 App；已用临时 App 副本验证清除隔离属性与签名失效自动重签两条路径。
- README 顶部新增「下载安装（给同事的版本选择指引）」：明确 macOS 下载 DMG + `.command` 两个文件、Windows 只下载免安装 zip 压缩包一个文件；GitHub Release 下载列表仅保留这 3 个最终文件，使用 ASCII 文件名避免 GitHub 上传中文名乱码。

### 测试
- `tests/test_core.py` 新增 Windows 压缩包守卫与 macOS 修复脚本测试（44 项全部通过）；macOS 与 Windows 共用代码同步验证通过。

## v0.29.2（2027-01-01）

### 新增 / 改进
- **帮助文档落款**：使用帮助弹窗（`app/static/app.js` `helpModalHtml()`）正文最结尾右下角新增署名「—— 黄嘉俊」，样式 `.help-sign` 右对齐、小号弱化文字，位于底部按钮栏上方，滚动到帮助文档末尾即可看到。
- 版本号：`APP_VERSION` / macOS `Info.plist` / `AppMain.swift` / `build.sh` → 0.29.2（macOS 静态资源改动，重建 `.app` 与 dmg 使已安装版本同步；Windows `.exe` 未改无需重编）。

### 测试
- `tests/test_core.py` 新增 `test_help_document_signature_at_end` 回归测试（共 42 项）：校验帮助弹窗正文末尾包含署名且位于 `.help-foot` 之前、样式中存在 `.help-sign`。
- macOS：`py_compile`、`node --check`、42 项 `unittest` 通过；Windows 共用文件同步后同样 42 项通过。

## v0.29.1（2026-12-31）

### 修复
- **客户列表「选择表格文件」按钮点击无反应（macOS App）**：根因是内置 WKWebView 没有实现 `WKUIDelegate` 的 `webView(_:runOpenPanelWith:initiatedByFrame:completionHandler:)` 回调。WKWebView 不会像普通浏览器那样自动弹出系统文件选择框，缺少该回调时页面里的 `<input type="file">` 点击后静默无反应（不是系统权限问题）。已在 `launcher/mac/AppMain.swift` 实现回调：使用 `NSOpenPanel` 以 Sheet 方式挂在主窗口上，支持多选时按 `parameters.allowsMultipleSelection` 处理，确认返回选中文件 URL，取消返回 `nil`；窗口不可用时退回 `runModal()`。
- **导入按钮改用显式触发**：`app/static/app.js` 导入弹窗将「`<label>` 包裹 `display:none` 的 file input」改为真实 `<button type="button" onclick="pickImportFile()">选择表格文件</button>` + 视觉隐藏但可被程序触发的 `#importFileInput`（`.file-pick-input`），`pickImportFile()` 每次先清空 value 再 `el.click()`，确保同一文件可重复选择；`importCustomerFile` 处理前仍重置 input value。
- **防止再次复现**：`launcher/mac/build.sh` 编译前增加守卫，若 `AppMain.swift` 缺少 `runOpenPanelWith parameters: WKOpenPanelParameters` 直接中止构建；`tests/test_core.py` 新增 `NativeFilePickerGuardCase` 2 项回归测试（检查 Swift 回调签名 / NSOpenPanel 实现 / 构建守卫，以及前端显式按钮与 input 结构）。
- 版本号：`APP_VERSION` / macOS `Info.plist` / `AppMain.swift` / `build.sh` → 0.29.1（macOS 启动器改动，需重建 `.app` 与 dmg；Windows `.exe` 未改无需重编）。

### 测试
- macOS：`py_compile`、`node --check`、41 项 `unittest` 通过（新增 2 项文件选择回归守卫）；`build.sh` 编译 Swift 通过并生成 0.29.1 App / dmg。
- Windows：共用文件同步后 `py_compile`、`node --check`、41 项 `unittest` 通过。

## v0.29.0（2026-12-31）

### 新增 / 改进
- **群内工单识别（群内 Bug 反馈与客服提单追踪）**：`app/analyze.py` 新增第 10 条提示词「群内 Bug 与工单」及 `SCHEMA_HINT` `tickets` 输出（`title/detail/severity/quote/quote_sender/quote_time/ticket_submitted/ticket_reply_quote/ticket_no/result_feedback/result_quote/result_detail/confidence`），并新增工单规则与 AI 证据兜底：`BUG_ISSUE_RE`、`TICKET_SUBMIT_RE/NEG_RE`、`TICKET_RESULT_RE/STRICT_RE/NEG_RE`、`is_ticket_submit_reply`、`_ticket_ai_reply_ok`、`is_ticket_result_reply`、`extract_ticket_no` / `sanitize_ticket_no`、`normalize_ticket_severity`、`detect_ticket_submit`（同一服务群、我司人员、Bug 原话后 14 天内）、`detect_ticket_result`（提单后 60 天内我司人员反馈结果；问句 / 否定 / 未确认不算）、`_clean_tickets`、`_find_ticket_match` / `_merge_tickets`（按证据消息 / 工单号 / 原话 / 标题相似度合并，重复分析不重复建单，结果只在有更新时覆盖）、`mock_analyze` 同步产出演示工单。
- **数据表**：`app/db.py` 新增 `ticket` 表及 `idx_ticket_customer` / `idx_ticket_submit_time` 索引；只保留客户反馈 Bug 且确认已提工单的记录；后续分析持续更新处理结果、回复人、回复时间与证据消息。
- **工单接口**：`app/server.py` 新增 `GET /api/tickets`、`TICKET_SEVERITIES=("高","中","低")`、`TICKET_OVERDUE_HIGH_DAYS=7`、`TICKET_OVERDUE_MEDIUM_DAYS=14`、`_ticket_overdue_sql`、`_tickets_where`、`api_tickets`；默认按严重程度高→中→低，同级超时优先，再按提单时间倒序；支持 `q`（客户ID / 名称 / Bug 标题详情 / 工单号 / 原话 / 处理结果）、严重程度多选、处理结果（待反馈 / 已反馈）、`overdue=1`、提出时间 `date_from/date_to`（按客服确认提单时间）、客户等级 / 实施状态 / 实施负责人 / 地区多选；非法参数 400；`by_day` 按提出日期统计且不受时间筛选影响；返回 `stats`（total/high/medium/low/pending/feedback/overdue/overdue_high/overdue_medium/customers）、`filters`、`owners`、`regions`、`thresholds`；`items` 附加 `wait_days/overdue/overdue_reason`。超时规则：待反馈且高严重度 ≥7 天或中严重度 ≥14 天，已反馈不算超时。
- **群内工单识别看板**：`app/static/index.html` 侧边栏新增「群内工单识别」（`#/tickets`，与工作台总览、客户列表、客户 360、实施培训需求、产品功能需求并行）；`app/static/app.js` 新增 `loadTickets`、`vTickets`、`ticketCard` 及完整筛选/搜索/重置函数（严重程度多选、处理结果分段、仅超时未反馈、时间快捷与自定义、客户ID/名称/Bug关键词/工单号搜索、等级/实施状态/实施负责人/地区多选），看板含 KPI、按提出日期柱状图、已选条件标签、空状态；卡片展示严重度、处理结果 / 超时标识与等待天数、工单号、客户信息、Bug 标题详情、客户反馈原话、已提工单证据、处理结果，可点「💬 查看客户原话」「查看客服回复 →」「查看结果回复 →」跳转客户 360 会话纪要并高亮定位；该页隐藏顶栏重复搜索框；`app/static/style.css` 新增工单看板样式；帮助弹窗补充群内工单识别说明。
- 版本号：`APP_VERSION` / macOS `Info.plist` / `AppMain.swift` / `build.sh` → 0.29.0（macOS 启动器版本号更新，需重建 `.app` 与 dmg；Windows 共用 `app/` 代码同步生效，`.exe` 未改无需重编）。

### 测试
- `tests/test_core.py` 新增 3 项用例（共 39 项全部通过）：`/api/tickets` 的排序 / KPI / 超时判定 / 严重程度多选 / 处理结果 / `overdue` / `q`（ID、名称、Bug、工单号、处理结果） / grade / owner / region / 组合筛选 / 日期筛选与趋势忽略时间 / 非法参数 400；`analyze_one` 端到端识别与结果更新（AI 编造 / 误报未提工单过滤；后续分析即使模型不再抽出工单也能从新消息更新处理结果且不重复建单）；工单规则正反例（客户口吻「帮我提个工单」、问句排除、工单号提取、严重度归一、时间窗 / 会话 / 发送人 / AI 兜底证据校验）。
- 无头 Chrome（隔离测试数据 6 条工单 / 3 家客户，32 项 UI 验收全部 PASS、无 JS 报错）：侧边栏导航与高亮、默认按严重程度排序、KPI 与超时统计、卡片严重度 / 超时 / 工单号 / 处理结果展示、顶栏搜索隐藏、严重程度下拉多选、处理结果分段、仅超时未反馈、按客户名称 / Bug 关键词 / 工单号搜索且保留焦点与搜索标签、等级 S+A 多选与叠加超时筛选、近 7 天时间筛选且柱状图仍展示全部 6 条、实施负责人 / 地区筛选、全局重置、「查看客户原话」与「查看结果回复」落点客户 360 会话纪要高亮原话、帮助弹窗包含工单说明、1180px 视口无横向溢出。
- Windows 共用代码同步验证（`py_compile` / `node --check` / 39 项 `unittest`）通过。

## v0.28.0（2026-12-31）

### 新增 / 改进
- **产品功能需求 · 客服已提需求 / 待提需求识别**：`app/analyze.py` 新增客服提单识别规则（`is_service_submit_reply` / `detect_service_submit`），分析每条产品功能需求时，在同一服务群、客户提出需求后 14 天内查找领星客服 / 实施顾问回复；命中「这边帮您提个需求」「已经帮您提交需求」「已反馈给产品同学」「需求已提单」等明确已帮提需求话术时标记「客服已提需求」，并记录客服回复原话、回复人、回复时间、回复消息 ID；否则（含仅答「收到 / 我看看 / 稍后帮您提」、仅客户自己说提需求、非我司人员发言、超时）标记「待提需求」。提示词同步要求模型输出 `service_submitted / service_reply_quote` 作为兜底，但仅在聊天中匹配到真实我司消息时才采信，防止模型编造。
- **需求表结构迁移**：`app/db.py` `requirement` 新增 `submit_status / submit_evidence / submit_sender / submit_time / submit_evidence_message_id`，旧库启动自动 `ALTER TABLE` 补列，历史产品功能需求统一回填为「待提需求」。
- **产品功能需求看板筛选**：`app/server.py` `_requirements_where` 新增 `q`（客户ID / 客户名称关键词，`r.customer_id` 或 `cu.name` 模糊匹配）与 `submit_status`（客服已提需求 / 待提需求，非法值返回 400），`api_requirements` 统计新增 `submitted / pending`，KPI、按日趋势、明细与相似汇总统一按同一筛选口径。前端 `app/static/app.js` 产品功能需求看板新增「客服提单」分段筛选（全部 / 客服已提需求 / 待提需求）与「客户筛选」行（客户ID / 名称搜索框 + 等级 / 实施状态 / 实施负责人 / 地区多选 + 重置），实施培训需求看板同步增加客户ID / 名称搜索；搜索输入 260ms 防抖并保持焦点，客户标签支持单项移除 / 清空 / 重置全部。
- **界面展示**：产品功能需求 KPI 新增「客服已提需求 / 待提需求」数量；需求卡片、相似汇总展开成员、客户 360 统一展示「客服已提需求 / 待提需求」徽标与客服回复证据块，已提需求可点「查看客服回复 →」跳转会话纪要定位客服回复原话；相似汇总卡片新增「客服提单：已提 X · 待提 Y」分布；复制需求文本与帮助指南同步更新。
- 版本号：`APP_VERSION` / macOS `Info.plist` / `AppMain.swift` / `build.sh` → 0.28.0（macOS 启动器版本号更新，需重建 `.app` 与 dmg；Windows 共用 `app/` 代码同步生效，`.exe` 未改无需重编）。

### 测试
- `tests/test_core.py` 新增 3 项用例（共 36 项全部通过）：规则识别正反例与时间窗 / 会话 / 发送人过滤 / AI 兜底证据校验；`/api/requirements` 的 `q`、`grade`、`owner`、`submit_status` 组合筛选与 KPI / 趋势 / 相似汇总统计；`analyze_one` 端到端识别（规则命中、AI 编造 / 误判不采信、AI 证据回溯真实我司消息）。
- 无头 Chrome（隔离测试数据 4 条产品功能需求：2 条客服已提需求 / 2 条待提需求，含相似汇总与可跳转客服回复，24 项 UI 验收全部 PASS、无 JS 报错）：默认汇总卡片展示「客服提单 已提 1 · 待提 1」、展开后展示客服回复证据与跳转按钮；原始明细徽标 / 证据仅出现在已提需求；客户ID 搜索 `8001` 命中 2 条并保留输入焦点与搜索标签、客户名称搜索「乙客户」命中 1 条、清空恢复；客服提单筛选、等级 S+A 多选及叠加待提需求、全量重置；相似汇总按筛选结果计算；点击「查看客服回复」落点客户 360 会话纪要并高亮客服回复原话；1180px 视口无页面横向溢出。
- Windows 共用代码同步验证（`py_compile` / `node --check` / 36 项 `unittest`）通过。

## v0.27.0（2026-12-31）

### 新增 / 改进
- **客户列表默认按最近聊天记录排序**：`app/server.py` 的 `_customers_order` 未指定排序时改为 `COALESCE(MAX(conversation.last_message_time), 0) DESC` 优先——最近有聊天记录的群 / 客户置顶（同一客户多个群取最新一条消息时间），无聊天记录置底；同一时间再按健康风险 → 已分析 → 客户名称 / ID 兜底。原有按字段显式升序 / 降序与清除排序逻辑保持不变（清除排序回到默认最近活跃顺序）；导出 CSV 同步使用默认排序，不再按客户 ID 导出。
- **最近活跃时间列**：`CUST_COL_DEFS` 中 `active` 更名「最近活跃时间」并移到「客户」之后第二位，默认列宽 122px（最小 100px）；单元格由相对时间改为精确时间（当年 `MM-DD HH:MM`、跨年 `YYYY-MM-DD HH:MM`），悬停 title 显示完整日期时间与相对时间，无聊天记录显示「从未聊天」；列设置面板可显隐，支持拖拽调宽 / 双击恢复默认 / 持久化 / 升降序排序。
- 客户列表分页栏在默认排序状态下提示「默认按最近活跃时间从新到旧」。
- 导出 CSV 表头「最近活跃」更名为「最近活跃时间」。

### 测试
- `tests/test_core.py` 更新长期静默用例的默认排序断言：按最近消息时间 7404（2 天前）→ 7405（29 天前）→ 同时间旧消息按风险 7402 → 7401 → 7403；33 项用例 macOS 通过。
- 无头 Chrome（隔离测试数据 10 家客户，构造 8 家有聊天记录 / 1 家双群取最新 / 2 家无记录，17 项 UI 验收全部 PASS、无 JS 报错）：默认顺序 9009→9001→9002→9003→9004→9005→9006→9010→无记录；最近活跃时间列位于第二列、表头宽度 122px、精确时间与悬停提示正常、无记录显示「从未聊天」；分页提示；列设置包含并可显隐「最近活跃时间」且隐藏 / 显示后表格总宽正确变化；显式排序与清除排序回到默认顺序；刷新后保持；CSV 导出表头「最近活跃时间」且首行 9009 / 次行 9001 / 末行 9007；1180px 视口无页面横向溢出。
- `node --check app/static/app.js`、`python3 -m py_compile app/server.py tests/test_core.py` 通过；Windows 共用文件同步后 `node --check` 与 33 项 `unittest` 通过。

## v0.26.2（2026-12-31）

### 修复 / 优化
- **客户列表重复搜索框**：去掉客户列表页面右上角与筛选栏重复的顶栏搜索框（同时在工作台总览、客户地图这两个已有中部筛选搜索栏的页面隐藏顶栏搜索），客户列表只保留筛选栏内的搜索框；`/` 快捷键仍可直接聚焦客户列表中部搜索框。客户 360、需求看板、设置页等无中部搜索框的页面继续保留顶栏搜索入口。

### 测试
- 无头 Chrome（隔离测试数据 10 家客户，13 项 UI 验收全部 PASS、无 JS 报错）：客户列表 / 工作台总览 / 客户地图顶栏搜索框隐藏且页面仅存在中部搜索框；需求看板 / 客户 360 / 设置页顶栏搜索框正常显示；客户列表与客户 360 往返切换后显隐正确；`/` 快捷键聚焦客户列表搜索框；1440px 与 1180px 视口页面无横向溢出、帮助 / 同步按钮正常显示。
- `node --check app/static/app.js` 通过；后端未改动，`tests/test_core.py` 33 项用例 Mac 与 Windows 两端通过。

## v0.26.1（2026-12-31）

### 修复 / 优化
- **客户列表排序时列间距跳动**：表格改为 `table-layout: fixed` + `<colgroup>` 按列固定像素宽度渲染，列宽不再由当前页/当前顺序的行内容自动反推；表头排序箭头改为固定 12px 宽度槽位，`↕ / ▲ / ▼` 切换时文字与列位置不抖动；单元格内容溢出统一省略（客户名称 / KP / 业务板块 / 详细地址等保留完整 `title`）。
- **客户列表字段列宽拖拽**：每列表头右侧新增拖拽条，支持鼠标左右拖拽拉长 / 缩短列宽（按列最小 / 最大宽度限制，避免拖没）；双击拖拽条恢复该列默认宽度；列宽写入本机 `localStorage`（`ci_cust_col_widths`），刷新 / 排序 / 筛选 / 翻页 / 列显隐后保持；列设置面板新增「恢复默认列宽」按钮与使用提示，隐藏列重新显示保留自定义宽度。
- 表格按当前显示列宽度求和设定总宽（含 `ops` 操作列），超出卡片宽度时只在表格区域内部横向滚动，页面本身不横向溢出；窄视口 1180px 正常。

### 测试
- 无头 Chrome（隔离测试数据 10 家客户，23 项 UI 验收全部 PASS、无 JS 报错）：默认 1638px 固定表格 / 13 列 / 页面无横向溢出；按等级升序 / 降序、客户名称降序、详细地址升序后所有列 `x / width` 完全一致、表头文字位置一致、排序箭头正常切换；拖拽客户列 +80px 后列宽 / 表格总宽 / localStorage 同步更新，拖拽缩短业务列被限制到 100px，刷新后列宽保持；真实双击拖拽条恢复默认 212px；列设置提示与「恢复默认列宽 / 恢复默认列」按钮；隐藏详细地址列表格总宽减少对应列宽、重新显示保留自定义宽度；恢复默认列宽恢复全部 13 列默认值；1180px 视口页面无横向溢出、表格内部横向滚动、排序仍不横向跳动。
- `node --check app/static/app.js` 通过；后端未改动，`tests/test_core.py` 33 项用例通过（Mac 与 Windows 共用前端同步验证）。

## v0.26.0（2026-12-31）

### 新增 / 改进
- **客户地图看板**：
  - 左侧导航在客户列表后新增「客户地图」；页面含筛选栏（复用工作台 / 客户列表同一套多选筛选：等级 / 实施状态 / 实施负责人 / 地区 / 使用板块 / 业务情况 / 健康状态 + 搜索，支持重置与多选）、4 项 KPI（筛选客户数 / 已在地图定位 / 高德精准定位 / 未定位客户）、地图卡片（按客户等级着色标记、近似定位虚线描边、点聚合、区域分布 TOP 8 点击定位并缩放、未定位客户清单、地址完整度、适应全部、底图加载失败提示）与侧栏区域统计 / 定位方式 / 未定位清单。
  - 地图使用内置 `app/static/vendor/leaflet/`（Leaflet 1.9.4 + Leaflet.markercluster 1.5.3）与高德公开栅格瓦片（无需 JS API Key，底图需联网）；筛选变化自动 fit 到当前结果范围，支持在地图上查看客户弹窗并跳转客户 360。
  - 新增「客户地图」筛选上下文：`S.mapFilter` / `S.mapData`、`loadMapData` / `vMap` / `initMapView` / `refreshMapView` / `focusMapArea` / `resetMapView` / `destroyMapView` 等，筛选切换或离开页面时正确销毁地图实例；从地图页头「导入客户地址」直接打开批量导入并切到客户列表。
- **客户详细地址字段（导入 / 导出 / 搜索 / 编辑）**：
  - `customer` 新增 `address` 与地图缓存列（`lat / lng / geo_level / geo_label / geo_city / geo_district / geo_src / geo_at`），旧库启动自动迁移；`db.DEFAULT_SETTINGS` 新增 `amap_key`。
  - 批量导入识别列 `详细地址 / 客户地址 / 公司地址 / 办公地址 / 联系地址 / 地址`（空保持原值，「无 / - / — / 清除 / 空 / NONE / NULL」清空）；模板升级 7 列含示例详细地址；导出 CSV 在地区后新增「详细地址」；客户列表新增详细地址列（可排序、全局搜索匹配）；客户 360 展示并可直接编辑详细地址。
  - 地址变化（或无详细地址时地区变化）自动清空该客户定位缓存；有详细地址时修改地区不清空地址定位缓存。
- **离线地理编码 + 可选高德精准解析**：
  - 新增 `app/geo_cn.py`（34 省级 / 378 地市 / 2840 区县中心点）与 `app/geocode.py`：`resolve_offline` 按详细地址 / 地区解析到区县或市级中心（同名区县不误判）；`ensure_customer_geo` 缓存结果，未识别也记录来源避免重复尝试。
  - 新增 `GET /api/map/customers`（非配置 Key 可用，返回 `points / areas / unlocated_items / total / located / exact / approx / unlocated / no_source / unresolved / pending_exact / has_key / key_masked / owners / regions`）、`POST /api/map/geocode`（后台 `geocode` 任务，调用高德 Web 服务 `v3/geocode/geo`，约 5 次/秒限速、逐条更新进度、失败继续并返回样本、致命错误中止；同类型任务运行中复用）、`POST /api/map/test`（测试 Key 并解析示例地址，错误映射为中文并区分 fatal）；Key 不写入日志 / 异常 / 响应明文。
  - 设置页新增「客户地图 · 高德地址解析」卡片：密码输入 `amap_key`、保存 / 闪电测试 / 清除 / 打开客户地图，显示脱敏 Key、申请指引与免费额度说明；顶部任务横幅新增 `geocode` 类型文案与完成 / 失败提示；帮助弹窗新增「客户地图看板（地址分布）」章节并补充详细地址导入说明，首次启动引导字段增加「详细地址」。
- **测试与验证**：
  - `tests/test_core.py` 更新导入模板断言为 7 列并新增：地址导入 / 空值保持 / 清空标记 / 搜索 / 排序 / 导出 / PATCH 缓存失效；地图离线统计、未定位原因、多选与区域 / 负责人 / 地址搜索筛选、高德 Key 保存脱敏 / 普通设置不覆盖 / 清除；mock 高德测试与后台 geocode 任务（缓存、noop、地址变更失效）；离线地理编码与表结构迁移用例；共 33 个用例 macOS 全部通过。
  - 无头 Chrome（隔离测试数据 10 家客户，20 项 UI 验收全部 PASS、无 JS 报错）：地图页 8 家定位 / 1 家精准 / 2 家未定位 / 7 个区域、8 个标记 2 个聚合点、12 张高德瓦片加载（21 个 autonavi 资源请求）；区域 TOP 点击定位（zoom 5→14）与适应全部恢复；等级 S 多选筛选 2 家与重置；按详细地址搜索聚焦 1 家与搜索 × 清空；配置 Key 后按钮与提示切换；客户 360 详细地址展示与编辑框；设置页高德 Key 卡片与草稿同步；帮助弹窗地图章节；1180px 视口无横向溢出。
- Windows：共用文件（`app/server.py`、`app/db.py`、`app/geocode.py`、`app/geo_cn.py`、`app/static/index.html`、`app/static/app.js`、`app/static/style.css`、`app/static/vendor/leaflet/`、`tests/test_core.py`、`README.md`、`CHANGELOG.md`）同步到 Windows 测试仓库，`py_compile`、`node --check` 与 33 个 `unittest` 全部通过；Windows 启动器未改动无需重编 exe
- macOS 构建与安装：已构建并安装 v0.26.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.26.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `28ccd8e938f88165118df7bec29632c4d2e30cda`），`/api/health` 返回 0.26.0，已安装 App 内置 `geocode.py` / `geo_cn.py` / Leaflet 静态资源与最新 app.js；安装保留真实应用数据并自动迁移客户表新增列。
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目，再重新添加 `/Applications/客户洞察分析系统.app`。

## v0.25.0（2026-12-31）

### 修复 / 优化
- **需求看板 · 点击按产生日期柱状图后其它日期消失**：
  - 问题原因：`GET /api/requirements` 的 `by_day` 与明细共用含 `date_from` / `date_to` 的 WHERE 条件，点击某一天柱子后趋势本身也被收窄成当天，导致无法直接点击其它日期切换
  - 修复：`app/server.py` 的 `_requirements_where` 新增 `ignore_dates=True` 分支，`by_day` 按日趋势改为忽略产生时间筛选（仍保留需求类别、优先级与客户类别筛选）；因此选择「今天 / 近 7 天 / 自定义」或点击某天柱子后，柱状图始终展示全部有需求的日期
  - 交互：点击其它日期柱子可直接切换「只看当天」，当前选中柱子高亮；再次点击已选中的柱子取消只看当天、恢复到全部时间；柱状图标题说明同步更新；实施培训需求看板与产品功能需求看板（含相似需求汇总视图）同时生效
- **所有筛选项旁增加重置按钮**：
  - 工作台总览 / 客户列表筛选栏末尾新增「↺ 重置筛选」按钮（无筛选条件时置灰），一键清空搜索关键字与全部下拉筛选项；搜索框有内容时右侧显示「×」可单独清空搜索
  - 实施培训需求 / 产品功能需求看板的「产生时间」「优先级」以及实施看板的「客户类别」旁各新增独立「↺ 重置」按钮，只重置对应筛选条件（无筛选时置灰）
  - 需求看板优先级行右侧新增全局「↺ 重置筛选」，一键清空产生时间、优先级与客户类别等全部条件，恢复不筛选状态（产品功能需求保留当前汇总 / 明细视图）
  - 新增 `resetReqTime()`、`filterResetButton()`、`reqResetButton()` 等前端函数与 `.filter-reset-btn` / `.search-clear` / `.req-reset-inline` / `.req-reset-all` 样式；收紧时间统计提示文案以保持筛选栏单行排版

### 测试
- `tests/test_core.py` 更新需求时间筛选与客户类别筛选用例：验证只选某天 / 点击某天后明细仅当天，但 `by_day` 仍返回其它日期；验证优先级筛选仍作用于柱状图，客户类别筛选后趋势保留；共 29 个用例 macOS 全部通过
- 无头 Chrome（隔离测试数据，23 项 UI 验收全部 PASS、无 JS 报错）：实施看板初始 3 根日期柱子；点击 12-30 后仍保留 3 根柱子、选中高亮、明细仅当天；直接点击 12-29 切换、再次点击取消回到全部时间；优先级 / 客户类别 / 产生时间重置按钮分别只清对应条件；全局重置清空全部条件；产品功能需求看板同样验证；工作台与客户列表重置按钮初始置灰、筛选后启用、搜索 × 单独清空搜索、重置全部恢复不筛选；1180px 视口无横向溢出且重置按钮可见
- Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 与 29 个 `unittest` 全部通过；Windows 启动器未改动无需重编
- macOS：已构建并安装 v0.25.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.25.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `7e85b0b46490bd6e1236f017948337a3d2c76d62`），`/api/health` 返回 0.25.0，已安装 App 内置静态资源包含 `req-reset-all`、`filter-reset-btn`、`search-clear` 与最新柱状图文案
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.24.0（2026-12-31）

### 新增 / 改进
- **右上角「📖 帮助」使用文档**：
  - 顶栏搜索框与「同步今日」之间新增帮助按钮，任意页面可点击弹窗查看《客户洞察分析系统 · 使用指南》
  - 弹窗包含 6 个功能模块地图（工作台总览 / 客户列表 / 客户 360 / 实施培训需求 / 产品功能需求 / 数据接入与设置）、四步使用方案（① 导入客户清单，附客户ID / 客户名称 / 实施负责人 / 客户等级 / 实施状态 / 客户地区 6 列示例表；② 配置模型 API Key，含模型下拉 / 同步模型列表 / 自定义输入 / 测试连接；③ 同步企微聊天记录并分析；④ 常见问题）
  - 底部提供「去客户列表导入」（直接打开批量导入弹窗）、「去配置模型」、「我知道了」快捷按钮；支持 ×、遮罩、Esc 关闭，窗口 780px 宽可滚动，1180px 视口无横向溢出
- **首次启动三步引导**：
  - 第一次打开系统自动弹出「欢迎使用客户洞察分析系统」：第 1 步建议到「客户列表 → 批量导入客户信息」用 Excel / CSV / XLSX 表格导入 客户ID、客户名称、实施负责人、客户等级、实施状态、客户地区，以便后续筛选、看板统计与同地区培训排期；第 2 步简单教学如何配置模型 API Key；第 3 步提示同步聊天记录并开始分析
  - 按钮「去客户列表导入 →」立即打开批量导入弹窗并切到客户列表；「去配置 API Key →」跳转设置页
  - 任意方式关闭（按钮 / × / 遮罩 / Esc）都会调用 `POST /api/onboarding/seen`，将 `onboarding_seen=true` 写入本机 `settings.json`，后续启动不再重复弹出；`GET /api/status` 新增返回 `onboarding_seen`；弹窗打开时 `/` 搜索快捷键不触发
- **各服务商模型下拉与实时同步**：
  - `app/llm.py` 的 `PROVIDERS` 为每家服务商补充 `default_model` 与内置 `models` 常用模型列表（豆包 · 火山方舟 5 个、DeepSeek 2 个、OpenAI 5 个、通义千问 4 个；自定义为空、演示模型固定 `mock`）
  - 新增 `list_models(base_url, api_key, timeout=12)`：向 `GET {Base URL}/models` 实时拉取模型 ID，解析 `data` / `models`，去重并过滤 embed / tts / whisper / realtime / audio / image / video / rerank 等非对话模型，最多 80 个；401 / 404 / 超时 / JSON 异常均转为中文 `LLMError` 提示
  - 新增 `POST /api/settings/models`（入参 `{provider, base_url?, api_key?}`）：实时拉取成功时与内置列表合并去重返回（实时模型在前）；Key 未填写、服务商不支持或网络失败时保留内置列表并返回 `ok:false` 与失败原因；`mock` 直接返回固定列表、`custom` 返回空列表
  - 设置页「模型名称 / 接入点 ID」由手填输入框改为下拉选择：各服务商分别展示各自模型并自动选中推荐默认模型；下拉末尾保留「✏️ 自定义输入（模型未在列表中）…」，选中后显示输入框可手填任意模型名或火山方舟接入点 ID（`ep-…`）；已保存的自定义模型再次进入设置页自动保持自定义输入状态
  - 模型字段旁新增「⟳ 同步模型列表」按钮，成功时提示「✓ 已从服务商同步 N 个模型…」，失败时黄色提示并保留当前列表；非演示模型未选择或未填写模型名称时，保存前拦截并提示
  - 模型字段改为整行布局（标签 + 同步按钮在同一行），`app/static/style.css` 追加帮助弹窗、首次引导弹窗、模型字段样式及 720px 响应式适配

### 测试
- `tests/test_core.py` 新增 `test_onboarding_and_models_api`、`test_provider_model_catalog`、`test_list_models_filters_and_errors`，共 29 个用例 macOS 全部通过
- 无头 Chrome（真实数据副本，23 项 UI 验收全部 PASS、无 JS 报错）：首次启动引导 3 步 / 字段 / API Key 文案；引导跳转设置并持久化 `onboarding_seen=true`；5 个服务商下拉模型列表与演示模型禁用状态；未填 Key 点同步提示并保留内置列表；自定义模型保存与强刷保留；帮助弹窗 6 概览 / 4 节 / 6 列表格 / 可滚动 / Esc 关闭 / CTA 打开导入弹窗；重置 `onboarding_seen=false` 后引导重现、点「去客户列表导入」立即打开导入弹窗且标记写回 true；1180px 视口布局正常
- Windows：共用文件（`app/llm.py`、`app/db.py`、`app/server.py`、`app/static/index.html`、`app/static/app.js`、`app/static/style.css`、`tests/test_core.py`、`README.md`、`CHANGELOG.md`）同步到 Windows 测试仓库，`py_compile`、`node --check` 与 29 个 `unittest` 全部通过；Windows 启动器未改动无需重编
- macOS：已构建并安装 v0.24.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.24.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `b87445f46dd374adc804081b2a99a088f91e67a1`），`/api/health` 返回 0.24.0，已安装 App 内置静态资源包含 `help-modal`、`onboarding-modal`、`同步模型列表` 与 `自定义输入`
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.23.0（2026-12-31）

### 新增 / 改进
- **客户列表 / 客户 360 · 客户地区字段**：
  - 客户新增「地区」（如 深圳宝安、深圳福田），`customer.region` 列随启动自动迁移；支持批量导入（CSV / XLSX 等表格，识别「地区 / 客户地区 / 所在地区 / 所属地区 / 城市地区」列；导入与编辑时自动去除全部空白并截断 60 字，填「无 / - / — / 清除 / 空 / NONE / NULL / 未填写」清空）
  - 客户列表展示地区列并支持全局检索（同时匹配名称 / ID / 别名 / 地区）、多选筛选（含「未填写地区」）、按地区排序与导出（导出表头在实施负责人后新增「地区」）
  - 客户 360 头部显示地区标签，编辑区新增地区输入框（带已有地区建议）；导入弹窗字段映射与 6 列 CSV / XLSX 模板同步加入地区（模板带「深圳宝安」示例）
- **实施培训需求看板 · 地区筛选与卡片展示**：
  - 客户类别筛选新增「地区」多选下拉，支持下拉内关键词搜索、多选与「未填写地区」；与产生时间、优先级、等级、实施状态、实施负责人筛选取交集
  - `/api/requirements` 新增 `region` 重复参数并返回 `regions` 与每条需求的 `customer_region`（产品功能需求自身的 `region` 字段仍表示「区域」，互不冲突）；统计、按日趋势与明细使用同一筛选口径
  - 实施培训 / 产品功能需求卡片头部补充展示客户负责人与「📍 地区」标签，便于核对筛选结果
  - 筛选项较多的下拉（地区及超过 10 项的筛选）增加关键词输入框实时过滤
- **智能按地区安排客户培训（排期）**：
  - 实施培训需求看板页头新增「🗺 智能按地区排期」入口；弹窗继承当前看板筛选（优先级 / 产生时间 / 等级 / 实施状态 / 负责人 / 地区），只纳入状态不是「已解决 / 已忽略」的实施培训需求
  - 新增 `GET /api/training-plan`：按归一化地区（去空白 + 小写）归组并取组内常见写法展示；地区内客户按 P0 数 → P1 数 → 需求数 → 等级（S / A / B / C / K / D）→ 客户名排序
  - 每 4 家客户安排一场：含 P0 标「本周优先」，否则含 P1 标「本周安排」，否则「下周安排」；地区按 P0 → P1 → 需求数 → 客户数 → 地区名排序
  - 弹窗展示覆盖地区 / 纳入客户 / 待处理需求 / 建议集中场次 / 待补地区 5 项 KPI、继承筛选说明、各地区批次卡片（场次标签 + 客户等级 / 状态 / 负责人 / 需求数 / 前 3 条需求与时间）、未填地区客户单独汇总与引导；支持复制全部排期 / 复制本场 / 只看该地区 / 点击客户跳客户 360
  - 真实数据冒烟（602 家客户，地区尚未填写）：`/api/training-plan` 返回 27 家未填地区客户、35 条待处理需求，接口无报错

### 测试
- `tests/test_core.py` 新增 `test_region_import_filter_sort_export_dashboard_and_patch`、`test_training_plan_by_region_and_region_filter`，导入模板测试更新为 6 列；共 27 个用例 macOS / Windows 全部通过
- 无头 Chrome（真实数据副本，叠加地区 / 等级 / 负责人）：客户列表地区下拉搜索与多选（单选深圳福田 4 家、深圳福田 + 深圳宝安 10 家）、全局搜索地区、导入弹窗、客户 360 编辑与 K / D 级、工作台地区多选（10 家）、实施看板地区筛选（13 卡全部 `customer_region=深圳宝安` 且卡片显示地区）、排期继承筛选（1 地区 / 6 客户 / 13 需求 / 2 场）、全量排期（5 地区 / 16 客户 / 38 需求 / 6 场 / 12 待补）、复制排期、1180px 视口无横向溢出，全部通过且无 JS 报错
- Windows：共用文件（`app/server.py`、`app/db.py`、`app/static/app.js`、`app/static/style.css`、`tests/test_core.py`、`README.md`、`CHANGELOG.md`）同步到 Windows 测试仓库，`py_compile`、`node --check` 与 27 个 `unittest` 全部通过；Windows 启动器未改动无需重编
- macOS：已构建并安装 v0.23.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.23.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `6d0718916d1231508fca807e4a6af646e3c5a268`），`/api/health` 返回 0.23.0，已安装 App 内置静态资源包含 `title="客户地区"` 与 `training-plan` / `智能按地区排期` / `plan-modal`
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.22.0（2026-12-31）

### 新增 / 改进
- **实施培训需求 / 产品功能需求看板 · 时间快捷筛选与柱状图联动**：
  - 产生时间快捷选项新增「今天」「昨天」「近 3 天」，两个看板均为：全部时间 / 今天 / 昨天 / 近 3 天 / 近 7 天 / 近 30 天 / 近 90 天 / 自定义；仍按北京时间自然日（含当天）计算
  - 「按产生日期统计」柱状图改为可点击按钮：点击任意日期柱子直接筛选到该天（起止日期同时设为当天），当前选中日期柱子高亮显示，再次选择其他快捷项或清空筛选即可恢复；两个看板及产品功能需求的「相似需求汇总」视图均生效
- **实施培训需求看板 · 客户类别多选筛选**：
  - 新增「客户类别」筛选行：客户等级（S / A / B / C / K / D / 未赋级）、实施状态（实施中 / 已验收）、实施负责人（客户列表负责人去重列表，含未分配），沿用多选下拉交互，已选项以标签展示并可单个移除或一键清空
  - 客户类别与产生时间、优先级筛选取交集；后端 `/api/requirements` 新增 `grade` / `stage` / `owner` 重复参数（`__none__` 表示未赋级 / 未分配），明细、KPI 统计与按日趋势统一 `LEFT JOIN customer` 使用同一筛选口径，并返回 `owners`
  - 筛选栏排版收紧：时间提示靠右显示避免单独占行，客户类别筛选独立成行并以虚线分隔，1440px / 1180px 视口无横向溢出
- 前端 `app/static/app.js` 新增 `reqFilterDropdown/toggleReqFilterMenu/closeReqFilterMenus/toggleReqFilterValue/removeReqFilterValue/clearReqFilterKey/clearReqCustomerFilters/setReqDay` 等函数；`app/static/style.css` 新增可点击柱状图高亮悬停、客户类别筛选行与标签样式

### 测试
- `tests/test_core.py` 新增 `test_requirement_customer_multi_filters`：覆盖客户等级多选（S + A）、等级 + 实施状态组合、实施负责人指定人 / 未分配、无匹配结果时 `stats` 与 `by_day` 同步清零、返回 `owners`；共 25 个用例全部通过
- 无头 Chrome（真实数据副本插入今日 / 昨日 / 前日测试需求，并设置 S/A/K 级与负责人）：实施培训需求看板「今天」仅显示当天需求且柱子高亮；点击 `2026-12-30` 柱子起止日期自动设为该天且仅显示当天需求；等级多选 S + A 后列表条数与接口统计一致、下拉保持展开、点击外部关闭；叠加实施状态「已验收」后标签与结果同步；负责人「张三」筛选生效；产品功能需求看板点击 `2026-12-31` 柱子直接筛选当天，且无客户类别筛选行；1440px 与 1180px 视口无横向溢出、无 JS 报错
- Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 与同一套 25 个 `unittest` 全部通过；Windows 启动器未改动无需重编
- macOS：源码 25 个 `unittest` 全部通过；已构建并安装 v0.22.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.22.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `2e48b0e9840eef21958f266d744a86293c109a11`），`/api/health` 返回 0.22.0，已安装 App 内置静态资源包含 `setReqDay` 与 `req-time-hint`
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.21.0（2026-12-31）

### 新增 / 改进
- **客户 360 会话纪要新增「↑ 直达顶部」悬浮按钮**：查看聊天记录时，页面向下滚动超过 240px 后右下角出现按钮，点击平滑滚回页面顶部（客户头部 / 页签位置）；回到顶部后按钮自动隐藏，切换其他页签时自动消失
- 前端 `app/static/app.js` 新增 `syncChatBackTop()` / `scrollChatTop()`，并在客户 360 渲染、会话加载、加载更早消息与滚动/窗口尺寸变化时同步按钮状态；`app/static/style.css` 新增 `.chat-back-top` 样式

### 测试
- 无头 Chrome 验证客户 10853190（1430 条消息）：进入会话纪要在顶部时按钮隐藏；滚动到 `scrollY=5000` 后按钮显示在右下角；点击后平滑回到顶部并隐藏；无 JS 报错
- 回归测试：macOS 源码 24 个 `unittest` 全部通过；Windows 共用文件同步到测试仓库，`py_compile`、`node --check`、同一套 24 个 `unittest` 全部通过；macOS 已构建并安装 v0.21.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.21.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `fe3dca3f2ccc2b10a23eed07a01695aa3e063623`），`/api/health` 返回 0.21.0，已安装 App 静态资源包含 `chatBackTop` 与 `chat-back-top`；Windows 启动器未改动无需重编
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.20.0（2026-12-31）

### 新增 / 改进
- **产品功能需求看板 · 相同 / 相似需求汇总查看**：
  - 产品功能需求总看板新增「相似需求汇总 / 原始明细」视图切换，默认进入汇总视图；实施培训需求看板保持不变
  - 新增纯标准库本地相似聚合模块 `app/reqgroups.py`：标题去泛化词后按中文二元组 + 英文/数字词计算 Dice 相似度与短标题包含度，同模块-落地页轻加权、跨顶级模块大幅降权；阈值 0.55 且至少共享 2 个特征，超过 2 条时启用平均相似度护栏防链式误合并；不调用模型
  - 汇总只在当前筛选结果（优先级 / 产生时间）内计算；`/api/requirements?kind=optimization&group=1` 返回 `groups`（`ids` / `count` / `customer_count` / `titles` / `priority`）和 `stats.group_count / merged_groups / merged_items / duplicate_items`
  - 相似组卡片展示：代表标题 + 相似表述数量、涉及客户与等级（可点进客户 360）、模块-落地页/反馈角色/区域、优先级分布、状态分布、典型反馈描述；展开后按客户列出每条原始需求，可分别改状态、查看原话、转飞书需求单或复制；单条主题仍以普通需求卡展示
  - 汇总视图 KPI 新增「相似需求汇总」：发生合并的组数、被合并需求条数、减少的重复条数；筛选栏右侧显示「N 个主题（M 条需求）」
- 新增模块 `app/reqgroups.py` 并接入 `app/server.py`；前端 `app/static/app.js`、`app/static/style.css` 新增汇总卡片与视图切换样式

### 测试
- `tests/test_core.py` 新增 `test_optimization_requirements_group_similar`：覆盖相似标题合并、不同客户计数、最高优先级、跨模块不合并、筛选范围内分组、明细模式不分组、实施需求不分组、模块相似度单测；共 24 个用例全部通过
- macOS：源码 24 个 `unittest` 全部通过；已构建并安装 v0.20.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.20.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `c7352afe763ae298672cda19d73d6030efee03fd`）；`/api/health` 返回 0.20.0，真实数据 36 条产品功能需求返回 36 个主题（暂无重复）；用真实数据副本插入 3 条相似需求（共 39 条）验证接口返回 36 个主题、2 个合并组、合并 5 条需求、减少 3 条重复；无头 Chrome 验证默认汇总视图展示 2 张汇总卡、展开后按客户列出每条原始需求且含查看原话/飞书需求单/状态操作、切换原始明细后恢复 39 张需求卡且 KPI 回到 4 项，无 JS 报错
- Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 24 个 `unittest` 用例全部通过；Windows 侧仅同步共用 `app/`、`tests/` 与文档，启动器未改动无需重编
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.19.0（2026-12-31）

### 新增 / 改进
- **客户健康状态新增「长期未咨询」**：客户所有服务群最近一条消息距今超过 30 天，自动标记为「长期未咨询」；「流失预警」保持最高优先级，长期静默且已触发流失预警的客户仍显示「流失预警」
- 该状态实时按群最近消息时间计算，不依赖 AI 分析：未分析但长期静默的客户不再显示「未分析」，直接显示「长期未咨询」；已分析但长期静默的客户健康分仍保留（展示为 `长期未咨询 · 健康分`），客户 360 保留最近一次 AI 状态 `ai_status` 并说明静默天数
- 客户列表新增可配置列「健康状态」（默认展示，可在列设置中关闭），支持按健康状态严重度排序（流失预警 > 长期未咨询 > 风险 > 需关注 > 健康 > 未分析）；健康状态筛选多选新增 `长期未咨询（30天+）`
- 工作台健康分布新增「长期未咨询」分段与口径说明，风险/流失预警 KPI、风险客户列表、健康状态筛选、客户导出全部统一为同一展示状态口径

### 测试
- `tests/test_core.py` 新增长期未咨询测试（32 天静默、29 天边界、流失预警优先、未分析静默、多选筛选、工作台分布、详情/PATCH/导出、按健康状态排序），共 23 个用例全部通过
- macOS：源码 23 个 `unittest` 全部通过；已构建并安装 v0.19.0 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.19.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `6376f45650293d9b2c40d43bffc2deb79316df81`）；`/api/health` 返回 0.19.0，真实数据 602 家客户健康分布为健康 8、需关注 44、风险 29、长期未咨询 398、流失预警 6、未分析 117，`/api/customers?status=长期未咨询` 命中 398 家，已安装前端含健康状态列与 `badge.silent` 样式
- Windows：改动文件同步到 Windows 测试仓库，同一套 23 个 `unittest` 用例全部通过；Windows 侧仅同步共用 `app/`、`tests/` 与文档，启动器未改动无需重编
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.18.0（2026-12-31）

### 新增 / 改进
- **洞察工作台综合筛选**：工作台总览新增与客户列表一致的筛选栏（客户名称/ID、等级、实施状态、实施负责人、使用板块、业务情况、健康状态），KPI、健康分布、需求分布、风险客户、最近需求/竞品、平均情绪等全部只统计筛选范围内客户；显示「筛选出 N / 共 M 家」，筛选为空时有重置引导
- **全部筛选项支持多选**：等级（如同时选 S 级 + A 级）、实施状态、实施负责人、使用板块、业务情况、健康状态均可多选；同维度内为 OR，不同维度为 AND；工作台与客户列表同步生效；筛选请求加入竞态保护
- **客户等级新增 K 级、D 级**：等级选项与校验扩展为 S/A/B/C/K/D，导入、PATCH 修改、列表筛选与排序（S > A > B > C > K > D > 未赋级）、客户徽标样式全部支持
- **搜索框与筛选栏重构**：搜索框整合进筛选卡片并加图标；原平铺的等级/状态/业务情况等大段选项改为 6 个紧凑多选下拉（业务情况等长选项列表在浮层中双列滚动），已选项以可移除标签展示，支持一键重置、点击外部或 Esc 关闭
- **业务情况筛选修正**：平台/物流任一命中即匹配（如 FBA 无论记录在平台还是物流都能筛到）
- **导入支持 Excel 等表格格式**：新增纯标准库 `app/tablefile.py`，支持 `.xlsx / .xlsm`、CSV/TSV，以及 WPS/系统导出的 XML/HTML `.xls`（老版二进制 `.xls` 给出明确另存提示）；上传弹窗补「下载 Excel 模板」；`/api/customers/parse-table`、`/api/customers/import-template.xlsx` 新接口

### 测试
- `tests/test_core.py` 新增多选筛选/仪表盘统计范围/K/D 等级/xlsx 解析导入/模板下载/XML `.xls` 兼容用例，共 22 个用例全部通过
- macOS：源码 22 个 `unittest` 通过；已构建并安装 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.18.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，安装后 CDHash `ea1a59fb0ed0aead353765f2c1146eb9e6c1df8c`），`/api/health` 返回 0.18.0，已安装 App 实测工作台多选筛选 `grade=S&grade=A` 返回 23 / 602 家与筛选统计，Excel 模板下载正常；无头 Chrome 对真实数据副本验证工作台/客户列表 6 个多选下拉、S+A 多选、已选标签、重置、搜索焦点、点击外部/Esc 关闭、xlsx 文件上传导入（傲雷等级 K + 负责人更新后可按 K 筛选命中）、弹窗入口，无 JS 报错
- Windows：改动文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 22 个 `unittest` 用例全部通过；Windows 侧仅同步共用 `app/`、`tests/` 与文档，启动器未改动无需重编
- 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；拉取企微记录前需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.17.3 — 2026-12-31（新增客户验收单 Word 生成；macOS + Windows 共用代码）
- **生成验收单**：
  - 客户 360 头部新增「⇩ 生成验收单」按钮，客户列表操作列同步增加「生成验收单」入口；点击即按 Word 模板生成并下载 `领星ERP项目验收报告-<客户ID><客户名称>.docx`
  - 只填写四类客户信息：顶部标题「领星ERP项目验收报告-客户ID 客户名称」；「专属售后微信群」填写该客户**全部**服务群名称（多个群按 `【群1】【群2】` 连续列出）；签字页「甲方」填写客户名称；其余实施项目完成时间、验收内容是否解决、项目评价、建议、签字日期等全部保持模板空白，方便实施发给客户验收盖章
  - 新模块 `app/acceptance.py`（纯标准库 zip/XML）：直接复制模板压缩包并只改 `word/document.xml` 对应段落，保留原模板样式、表格、图片与页面设置；模板文件内置在 `app/templates/acceptance_report.docx`，macOS 构建脚本同步打包 `templates/`
  - 后端新增 `GET /api/customers/<id>/acceptance-report`：客户不存在返回 404；响应 `Content-Disposition` 使用 UTF-8 中文文件名，macOS App / Windows 浏览器下载后文件名正确；无群信息时保留模板占位「领星ERP售后服务群」
- **验证与双端**：
  - `tests/test_core.py` 新增验收单回归测试（下载接口、标题/群名称/甲方填充、三张表所有待填字段为空、中文文件名、404、无群占位），共 20 个用例通过
  - 真实数据验证：客户 11021116「傲雷科技集团股份有限公司」生成标题「领星ERP项目验收报告-11021116 傲雷科技集团股份有限公司」、群「【11021116傲雷&领星  运营沟通群】【11021116傲雷&领星沟通群】」、甲方「傲雷科技集团股份有限公司」；系统预览首页排版正常
  - macOS 安装包：重新构建 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.17.3-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，CDHash `79390314a42c91de6cdde23667d1a6c3ef791dba`）；`install.sh --no-build` 安装到 `/Applications` 并保留 602 家客户数据与模板文件，`/api/health` 返回 0.17.3，已安装 App 下载客户 11021116 验收单内容正确；无头 Chrome 验证客户列表 20 个「生成验收单」入口、客户 360「⇩ 生成验收单」按钮，无 JS 报错
  - Windows：共用文件（含 `app/templates/acceptance_report.docx`）同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 20 个 `unittest` 用例全部通过；Windows `.exe` 启动器无改动，无需重编
  - 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.17.2 — 2026-12-31（需求中心拆分为实施培训 / 产品功能两个并行看板，新增需求产生时间统计与筛选；macOS + Windows 共用代码）
- **两个并行独立看板**：
  - 侧边栏原「需求中心」拆为「实施培训需求」「产品功能需求」两个同级入口，与「工作台总览」「客户列表」「客户 360」并列，各自独立页面、独立筛选状态，不再在同一界面同时展示两列
  - 路由 `#/requirements/implementation`、`#/requirements/optimization`，旧链接 `#/requirements` 兼容进入实施培训需求；顶部/工作台入口同步拆分
- **按需求产生时间统计与筛选**：
  - 每个看板新增「产生时间」筛选：全部时间 / 近 7 天 / 近 30 天 / 近 90 天 / 自定义起止日期（开始、结束日期均含当天；开始晚于结束会提示且不生效）
  - 统计卡片随筛选范围实时计算：需求总数、待处理（未解决/未忽略）、P0/P1 数量、涉及客户数，并显示按产生日期分布的柱状统计
  - 后端 `GET /api/requirements` 新增 `date_from` / `date_to`（YYYY-MM-DD）与 `kind` 组合筛选，返回 `total` / `stats` / `by_day`；日期非法或起止倒置返回 400
  - 产生时间优先取需求原话在聊天中的发生时间 `quote_time`；没有原话时间时回退到需求识别入库时间 `created_at`；需求卡片元信息显示「产生于 时间」
- **修复**：连续快速切换筛选时，较早请求的响应可能覆盖最新数据；现在只有当前渲染序号的响应才会写入并渲染
- **验证与双端**：
  - `tests/test_core.py` 新增 `test_requirements_time_filter_and_stats`（按日期区间、类别、优先级组合筛选，统计与按日分布一致，`quote_time` 缺失回退 `created_at`，非法日期/倒置返回 400），共 19 个用例通过
  - macOS：无头 Chrome 用真实库副本验证——导航 6 项并列；实施培训看板 35 条、仅实施类，产品功能看板 36 条、仅功能类且筛选互不影响；近 7 天实施 23 条、P1 26 条；自定义 12-20 至 12-25 功能需求 13 条，按日合计 13；空结果 0 条；非法日期提示；旧链接兼容；无 JS 报错
  - macOS 安装包：重新构建 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.17.2-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，CDHash `4838102f…`）；`install.sh --no-build` 安装到 `/Applications` 并保留 602 家客户数据，`/api/health` 返回 0.17.2，已安装 App 的 `kind=optimization&date_from=2026-12-20&date_to=2026-12-25` 返回 13 条、涉及 10 家客户、按日统计 4+5+2+2=13
  - Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 19 个 `unittest` 用例全部通过；Windows `.exe` 启动器无改动，无需重编
  - 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.17.1 — 2026-12-31（需求卡片支持一键跳转会话纪要并定位原话；macOS + Windows 共用代码）
- **需求「查看原话」直达会话纪要**：
  - 实施需求与产品功能需求卡片（客户 360 需求页签、概览近期需求、需求中心）在 `evidence_message_id` 存在时新增「💬 查看原话」按钮；点击直接进入该客户 360 的「会话纪要」页签，滚动到原话并以琥珀色高亮 + 「需求原话」标签标出
  - 工作台「最新识别需求」点击也直接定位到对应原话；飞书需求单预填弹窗的原话旁新增「查看原话 →」链接；若原话消息已不存在或不属于该客户，提示后回退显示最新聊天记录
  - 聊天记录定位窗口优先展示原话上方约 60 条上下文（随 limit 自适应，总 200 条）；「加载更早的消息」改用接口返回的 `next_offset` 连续向前翻页，不会因为从中间定位而重复或遗漏
- **后端**：`GET /api/customers/<id>/messages` 新增 `focus=<message_id>` 参数（非整数/不存在/不属于该客户返回 400），返回定位窗口及 `focus_id`；`feishu-prefill` 返回补充 `evidence_message_id`；现有 `limit/offset/conv` 分页逻辑保持兼容
- **验证与双端**：
  - 新增消息定位接口回归测试（定位到原话窗口、按 next_offset 加载更早消息、非法/跨客户消息返回 400），`tests/test_core.py` 共 18 个用例通过
  - macOS：`tests/test_core.py` 18 个用例通过，`node --check app/static/app.js` 通过；无头 Chrome 用真实数据库副本验证——需求中心 68 个「查看原话」按钮，客户 10515418 需求 81697 点击后进入会话纪要并定位高亮原话「我的意思在哪里设置」；同客户需求 79363 在原页内定位；大客户 11581699（1054 条消息）定位后首屏 200 条、`next_offset=324`，点「加载更早的消息」后 500 条无重复；飞书弹窗显示「查看原话 →」，无 JS 报错
  - macOS 安装包：重新构建 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.17.1-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，CDHash `c5a5e39e…`）；`install.sh --no-build` 安装到 `/Applications` 并保留 602 家客户数据，`/api/health` 返回 0.17.1，已安装 App 的 `/api/customers/10515418/messages?limit=3&focus=81697` 返回 `focus_id=81697`、命中消息 81697
  - Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 18 个 `unittest` 用例全部通过；Windows `.exe` 启动器无改动，无需重编
  - 注意：macOS App 为 ad-hoc 签名，重建后 CDHash 变化；需在「系统设置 → 隐私与安全性 → 完全磁盘访问权限」移除旧「客户洞察分析系统」条目并重新添加 `/Applications` 的 App

## v0.17.0 — 2026-12-31（关键决策人 KP 自动识别角色；macOS + Windows 共用代码）
- **KP 角色自动识别（不再大多数是「成员」）**：
  - `app/members.py` 重写角色推断：群昵称/姓名支持「X总 → 老板」、财务/会计/出纳/税务/CFO、采购/供应链/仓储/物流/头程/PMC、运营/广告/推广/店铺/Listing、IT/信息部/技术/系统管理员等；英文关键词加边界，避免把 Kitty 等英文名误判成 IT
  - 新增基于聊天内容的本地角色推断：按每位客户侧成员自己的发言聚合，识别「我负责财务 / 我是做运营的 / 我负责采购头程」等自我介绍与职责关键词，加权打分并要求明显领先，判定不明确保持「成员」，减少乱贴标签
  - `app/analyze.py`：系统提示词与输出结构新增 `key_people`，AI 分析时根据群昵称、自我介绍、他人称呼和聊天内容判断客户侧关键人角色（老板 / 财务负责人 / 供应链负责人 / 运营负责人 / IT 对接人 / 成员）；分析完成后自动合并到 `customer.kp` 并同步写回 `member` 缓存，只接受现有 KP 或聊天中出现过的客户侧发言人，模型编造的名字不写入
  - 同步聊天记录 / 刷新成员 / 立即分析时均会自动更新 KP 角色，`member` 缓存保留最终角色，后续刷新不会被本地词频覆盖回「成员」
  - 新增一次性回填 `members.backfill_kp_roles()`（本地规则 + 聊天内容），无需逐个客户重新分析即可补全存量 KP 角色；测试环境对真实库副本只更新现有 KP 条目角色、不增删 KP 名单；真实库回填 116 个候选客户，55 个客户共 77 个角色由「成员」变为具体角色（供应链负责人 66、运营负责人 16、财务负责人 10、老板 7、IT 对接人 5）
  - 客户 360 KP 卡片说明更新为「根据群昵称 / 聊天内容推断」，「仅刷新群成员 / KP」提示显示已识别角色数量
- **验证与双端**：
  - 新增 5 个 KP 角色回归测试（姓名/内容推断、群昵称与内容刷新、LLM `key_people` 合并与防编造、回填保留 KP 名单），`tests/test_core.py` 共 17 个用例通过；真实 DeepSeek 模型抽测「11581699 深圳市守沄科技」返回 2 位老板、2 位财务负责人、多位供应链负责人与运营负责人
  - macOS：无头 Chrome 用真实数据库副本验证——客户列表「主要 KP」列显示「Je t'aime ．（供应链负责人）」等角色，客户 360 KP 卡片显示「根据群昵称 / 聊天内容推断」与角色徽章，无 JS 报错；重新构建 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.17.0-macOS-arm64.dmg`（`codesign --verify --deep --strict`、`hdiutil verify` 通过，CDHash `59e6514d…`），`install.sh --no-build` 安装到 `/Applications` 并保留 602 家客户数据，`/api/health` 返回 0.17.0
  - Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 17 个 `unittest` 用例全部通过；Windows `.exe` 启动器无改动，无需重编

## v0.16.2 — 2026-12-31（客户列表新增实施负责人字段；macOS + Windows 共用代码）
- **客户列表新增「实施负责人」列**：复用原 `owner` 字段，默认显示，可在「列设置」中显示/隐藏，支持按实施负责人升序/降序排序；未分配显示「未分配」
- **实施负责人筛选**：客户列表筛选栏新增下拉选项（全部 / 未分配 / 已有负责人，选项由 `/api/customers` 返回的 `owners` 自动汇总）；`GET /api/customers?owner=姓名` 精确筛选、`owner=__none__` 筛选未分配；导出 CSV 沿用当前筛选
- **导入 / 导出**：CSV 导出表头「负责人」改为「实施负责人」；批量导入识别「实施负责人」（兼容旧模板「负责人」「顾问」），留空保持原值，填「无 / - / — / 清除」清空；导入弹窗与下载模板同步更新，导出的 CSV 可直接改完再导回
- **客户 360 可直接编辑**：头部新增实施负责人输入框，失焦或回车保存（`PATCH /api/customers/<id>` 的 `owner`，自动去除首尾空格）
- **后端与测试**：`_customers_where` 支持 `owner` 筛选，`CUST_SORT_SQL` 支持 `sort=owner`；`tests/test_core.py` 新增实施负责人筛选/排序/导出/PATCH 回归用例（共 12 个）
- **验证与双端**：
  - macOS：`tests/test_core.py` 12 个用例通过；无头 Chrome 用真实数据库副本实测——列表出现「实施负责人」列、筛选下拉（全部 / 未分配 / 张三 / 李四）、筛选张三返回 1 条、筛未分配返回 600 条、列设置可隐藏/恢复该列、排序无报错、导入弹窗识别「实施负责人」列名、客户 360 编辑后回写成功且无 JS 报错
  - 重新构建 `客户洞察分析系统.app` 与 `dist/客户洞察分析系统-0.16.2-macOS-arm64.dmg`，`codesign --verify --deep --strict` 与 `hdiutil verify` 通过；`install.sh --no-build` 安装到 `/Applications` 并保留 602 家客户数据，`/api/health` 返回 0.16.2（新构建 CDHash `8238d0a1…`，ad-hoc 签名更新后需在完全磁盘访问权限里移除旧条目并重新添加一次）
  - Windows：共用文件同步到 Windows 测试仓库，`py_compile`、`node --check` 通过，同一套 12 个 `unittest` 用例全部通过；Windows `.exe` 启动器无改动，无需重编

## v0.16.1 — 2026-12-31（完整代码体检与使用测试修复；macOS + Windows 共用代码）
- **修复企微读取并发冲突（重点：此前「拉取失败」的直接诱因之一）**：
  - `app/wecom.py`：`doctor()` 现在与 `history/conversations/members` 共用 `_LOCK`，避免状态轮询与同步同时调用 `wecom-local`（工具同一时刻只允许一个会话，否则报 `failed to read WeCom runtime`）
  - macOS App 启动权限预检不再由原生 Swift 直接运行 `wecom-local`，改为调用内置后端 `/api/settings/test-wecom`，所有 `wecom-local` 调用都经过后端同一把锁；缺少权限时立即返回明确的中文提示
  - `wecom_status()` 缓存策略：正常状态缓存 20 秒，未就绪状态只缓存 2 秒；`test-wecom` 会清缓存，用户在系统设置授权后点「重新检测」刷新即生效
- **同步失败不再伪装成功、失败快速中止**：
  - 遇到 `Operation not permitted`、找不到 `wecom-local`、`failed to read WeCom runtime`、企微未运行/未登录、调用超时等全局错误，首个群就立即中止任务并标记 failed（不再空转数百个群）
  - 所有群都失败时任务失败并保存首条错误到 `sync_log`；部分失败时详情包含失败群数与首条错误；单独同步一个客户同样抛出失败
- **分析性能与可靠性**：
  - `analyze_one` 刷新 KP 改为纯本地（成员缓存 + 聊天发言人，`api=False`），不再逐群 attach `wecom-local` 拉成员（实测单客户 Mock 分析 4.78s → 0.02s）；需要刷新远端成员时仍可用客户 360 的「仅刷新群成员 / KP」
  - 分析落库加事务回滚，写入中途失败不会把旧需求删光；批处理全部失败且无成功时任务标记为 failed
  - `llm.chat`：修复温度为 0 时被 `or 0.1` 吞成 0.1 的问题；对 429 / 5xx / 超时 / 网络错误自动重试（最多 3 次，递增等待）
- **聊天记录分页**：
  - `/api/customers/<id>/messages` 新增 `offset` 分页、`has_more`，`limit` 严格限制在 1~500，负数不再被 SQLite 当成无上限，`limit/offset` 非整数返回 400
  - 前端「加载更早的消息」改为按 offset 追加：实测 1430 条消息可连续加载 200→500→800→1100→1400→1430 直到按钮消失（修复此前卡在 500 条无法继续看更早消息的问题）
- **CSV 导入 / 导出**：
  - 负责人空白单元格改为保持原值，只有明确填「无 / - / — / 清除」才清空（修复原来留空会误清空负责人）
  - 导入改为单个事务提交，批量更新更快；前端 CSV 解析改为状态机（支持字段内引号、换行与逗号），UTF-8 解码失败自动回退 GB18030/GBK/Big5（适配 Excel 中文默认编码）
  - 导入弹窗不再在 `#view` 和 `#modalRoot` 重复渲染两份
- **统计口径与页面状态**：
  - 工作台「待跟进需求 / P0 跟进」不再把「已解决 / 已忽略」算进去；平均情绪改为「每家公司最新一天情绪」的平均，避免历史天数权重偏差
  - `/api/status` 返回 `last_sync_job` / `last_analyze_job`，页面刷新后可恢复运行中任务的进度条
  - 设置页在 macOS 打包 App 内显示真实指引（内置数据源、无需终端/浏览器、完全磁盘访问权限操作路径）；设置保存提示显示真实数据目录；`/api/settings` 返回 `packaged` 标记
- **接口健壮性与安全加固**：
  - `PATCH /api/requirements/<id>` 不存在返回 404；`POST /api/analyze` 的 `limit`、单客户 `sync` 的 `days` 非法返回 400；同步/分析创建任务加 `_START_LOCK` 避免并发请求重复起任务
  - 本机服务校验 `Host`（仅允许 127.0.0.1 / localhost / ::1）和写请求 `Origin`，阻止外部网页 CSRF 与 DNS rebinding；静态资源用 `commonpath` 防目录穿越；响应加 `X-Content-Type-Options` / `Referrer-Policy`；页面加空 favicon 消除 404 日志
  - 每个 HTTP 请求结束（`Handler.finish`）显式关闭当前线程的 SQLite 连接，消除线程短连接堆积（Windows 测试中的 `unclosed database` 警告随之消失）
- **测试**：
  - 新增 `tests/test_core.py`（`python3 -m unittest discover -s tests -v`）：11 个回归用例全部通过，覆盖同步致命/all-failed 处理、消息分页与参数校验、CSV 负责人语义、看板口径、状态任务字段、404/400、Origin/Host 防跨站、路径穿越、LLM 温度 0 与 429 重试
  - macOS 实测：Mock 分析 10853190 从 4.78s 降到 0.02s；伪权限失败场景 `POST /api/sync` 3 秒内失败并返回中文权限提示（原代码会跑完并报 done）；无头 Chrome 实测客户列表翻页/排序/列设置/搜索、客户 360、1430 条聊天分页加载、飞书需求单弹窗、GBK CSV 解析均通过
  - macOS 重新构建 `客户洞察分析系统.app`（49MB）与 `dist/客户洞察分析系统-0.16.1-macOS-arm64.dmg`（21MB），`codesign --verify --deep --strict` 通过；`install.sh --no-build` 安装到 `/Applications` 并保留原应用数据；启动后进程树为 App→内置 Python 后端，`/api/health` 返回 0.16.1，未授权时权限预检约 1 秒返回 `noFullDiskAccess`
  - Windows 兼容性：共用文件已同步到 Windows 测试机验证——`py_compile` 通过、`node --check` 通过、`APP_VERSION = 0.16.1`，且同一套 11 个 `unittest` 用例在 Windows 上全部通过；Windows `.exe` 启动器未改，无需重编

## v0.16.0 — 2026-12-31（macOS 独立 App 封装；Windows 共用代码兼容）
- **macOS 端从脚本启动壳重构为真正独立、可安装的 App**（解决企微历史消息读取 `Operation not permitted` 权限归属问题）：
  - 新增原生 Swift 主程序 `launcher/mac/AppMain.swift`（AppKit + WKWebView）：自带应用窗口、菜单栏、单实例、退出清理；不再依赖终端、外部 Python、Chrome / Edge 或仓库目录
  - 内置 `python-build-standalone` 3.12.16 运行时（精简掉 GUI/测试文件）、后端 `app/` 代码与静态页面、`wecom-local` 0.1.1 可执行文件，统一打进 `Contents/Resources/` 并整体签名
  - App 主进程直接启动内置 Python 后端并保持父子进程关系，`wecom-local` 由后端作为子进程调用，让 macOS TCC 把「完全磁盘访问权限」归属到整个「客户洞察分析系统」App
  - 数据目录迁移到 `~/Library/Application Support/LingxingCustomerInsight/data`（不再依赖仓库 `app/data`）；本地服务使用端口 `8766`，避免与源码调试服务的 `8765` 冲突
  - 新增 `launcher/mac/install.sh`：构建/安装到 `/Applications`，首次安装用 SQLite 在线备份自动迁移当前仓库 `app.db` 与 `settings.json`；保留已有应用数据供后续升级
  - `launcher/mac/build.sh` 重写：下载/缓存独立 Python 运行时 → Swift 编译 → 拷贝后端、静态资源与 `wecom-local` → 精简运行时 → ad-hoc 深度签名并校验 → 生成 `dist/客户洞察分析系统-0.16.0-macOS-arm64.dmg`（应用约 49MB，DMG 约 21MB）
- **首次启动权限引导与诊断**：
  - 新增原生「权限与数据源」窗口：启动时实际运行内置 `wecom-local conversations` 做端到端权限检测；检测到 `Operation not permitted` 时自动弹出引导（说明步骤 +「打开系统设置」直达完全磁盘访问权限页 +「重新检测」），菜单栏「权限与数据源…」可随时重新检测
  - `app/wecom.py` 改进：`doctor()` 先检查企业微信容器目录是否可读，缺少完全磁盘访问权限时直接返回中文提示；设置页「检测数据源」`test_connection()` 在 macOS 上改为真读一次会话列表（不再仅跑 doctor）；`_run()` 遇到 `Operation not permitted` 附带「系统设置 → 隐私与安全性 → 完全磁盘访问权限」操作提示
  - 原生 WebView 支持：JS alert/confirm 弹窗、外链与飞书需求单用系统默认浏览器打开（`window.webkit.messageHandlers.openExternal`）、下载 CSV 使用系统保存面板（`WKDownloadDelegate`）；页面「退出系统」按钮调用原生桥接退出 App 并关闭后端
  - `app/static/app.js` 增加原生桥接判断（Chrome/Edge/Windows 下行为保持不变；飞书需求单在 App 内自动调用系统浏览器打开）
- **实测（macOS 27.3.1 arm64）**：
  - `launcher/mac/build.sh` 构建成功，`codesign --verify --deep --strict` 通过；内置 Python 3.12.16 可正常导入 `sqlite3` / `ssl` 等全部标准库；内置后端启动 `/api/health` 返回 `version: 0.16.0`，在具备权限的环境下 `test-wecom` 真读到 962 个会话
  - 已通过 `install.sh` 安装到 `/Applications/客户洞察分析系统.app` 并启动：进程树为 `CustomerInsight` → 内置 `python3 backend/app/server.py 8766`；`launcher.log` 记录 WKWebView 页面加载完成 `http://127.0.0.1:8766/#/dashboard`
  - 数据已迁移到应用支持目录并核对：602 家客户、685 个会话、14961 条消息、87 家已分析、35 条实施需求、36 条产品功能需求，与迁移前一致
  - 在未授予完全磁盘访问权限状态下：App 自动检测到 `noFullDiskAccess` 并弹出「权限与数据源」窗口（CGWindowList 确认窗口显示），App 内 `test-wecom` 返回带中文权限指引的 `Operation not permitted` 错误；待用户在系统设置中勾选本 App 后点「重新检测」即可转为通过
  - 签名说明：当前无 Apple 开发者证书，使用 ad-hoc 签名；个人自用可行，重新构建版本后可能需要在完全磁盘访问权限中重新添加/勾选；分发给同事安装需后续配置 Developer ID 签名与公证（不可走 Mac App Store 沙盒）
- **Windows 兼容性**：本次仅 macOS 启动器 / 打包脚本与 macOS 专属 `wecom.py` 变化；`app/static/app.js` 原生桥接均带存在性判断，Windows `.exe` 无需重编；`app/server.py` 版本号同步为 `0.16.0`，其余业务逻辑不变。Windows 测试机已同步共用文件验证：`server.py` / `wecom.py` `py_compile` 通过、`node --check` 通过、导入 `APP_VERSION = 0.16.0`、确认 `wecom.test_connection` 仍由 `wecom_win` 实现、JS 原生桥接守卫存在

## v0.15.0 — 2026-12-31（macOS + Windows 双端）
- **产品需求判断改为严格「产品功能需求」**（不含 Bug / 报错 / 性能卡顿 / 体验吐槽 / 工单 / 纯修复）：
  - 重写 `analyze.py` 的 `SYSTEM_PROMPT` / `SCHEMA_HINT`：`optimization` 只统计客户明确希望领星 ERP **新增 / 扩展目前没有的功能、字段、能力、对接**的需求；`category` 固定 `产品功能需求`；新增兜底过滤 `_feature_need_ok` 拒绝无新增诉求的故障/性能/吐槽/工单/修复类内容
  - 产品功能需求字段与飞书需求收集表一致：新增 `module_page`（模块-落地页）、`feedback_role`（反馈角色）、`platform`（反馈平台）、`region`（区域）、`competitor`（已支持的竞品）、`quick_type`（快速需求类型）、`feedback_desc`（按「作为……，在……场景下，想要……，以便于……」模板生成的反馈描述），`db.init()` 自动为老库补列
  - 新增 `app/module_pages.py`：从飞书需求收集表关联表拉取并固化全量 **368 个真实「模块-落地页」选项**；提示词要求模型逐字选择最准确的一项，落库/预填时做白名单校验与模糊匹配，未命中兜底 `全局-全局`
  - `feishu_form.py` 更新为表单真实选项（反馈角色 9 项 / 已支持的竞品 28 项 / 反馈平台 34 项 / 区域 9 项 / 快速需求类型 10 项 / 模块-落地页 368 项）；区域无法识别或跨区域默认 `全球（无区域特性）`，竞品默认 `无`，角色默认 `其他`；飞书预填弹窗与复制内容同步展示新字段
  - 已用新规则重分析原含旧 `optimization` 的 **53 家客户**（139 秒）：产品功能需求 **111 条（53 家）→ 36 条（27 家）**，全部 36 条 `module_page` / `region` / `feedback_role` / `competitor` 均通过飞书表单白名单校验；旧 Bug/吐槽/性能类已清理
- **客户列表调整**：
  - 删除「需求」列（列定义、单元格渲染、列设置同步移除，剩 8 个可配置字段 + 客户/操作固定列）
  - 列配置支持按各项指标升序/降序：表头列名可点击切换升序 / 降序，列设置面板每个可排序字段增加 `↑` / `↓` 按钮与「清除排序」；支持客户 / 等级 / 客户业务 / 主要 KP / 实施状态 / 健康分 / 竞品信号 / 最近活跃；排序状态写入 `localStorage.ci_cust_sort`，切换排序回到第 1 页，CSV 导出遵循当前排序
  - 后端 `GET /api/customers` 新增 `sort` / `order` 参数（白名单字段映射 SQL）；`/api/customers/export` 同步支持；等级按 S→A→B→C 排序且未赋级置后，健康分空值置后
- **关键决策人 KP 随同步与分析自动更新**：
  - `members.refresh_members` 改为结合成员缓存 + 聊天发言人活跃度排序，识别脱敏昵称回退群名片 / 姓名；无明确角色时优先取高频客户侧发言人；接口失败或无新数据时保留原 KP 不清空
  - 新增 `api=False` 本地快速刷新模式与 `members.backfill_empty_kp()`：`sync_messages` / `sync_customer` 拉完消息后立即用本地成员缓存 + 发言人更新 KP（不增加企微接口调用耗时），同步结果与日志显示「更新 KP N 家」；`run_sync_job` 同步完成后顺带补齐空 KP 客户
  - 存量空 KP 清理：已分析客户中 KP 为空从 **66 家 → 1 家**（仅 10506566 智惠树，该客户只有 1 条领星实施顾问发言、无任何客户侧发言人，无法推断，保留为空）
- 版本号：`APP_VERSION` / macOS `Info.plist` → 0.15.0（启动器逻辑无改动，无需重编 .app / .exe；界面与业务代码双端共用，Windows 同步生效）
- 实测（macOS）：`py_compile` + `node --check` 通过；53 家重分析 0 失败；飞书预填 8/8 必填项自动填充、模块-落地页 368 项可选；无头 Chrome 验证客户列表表头 8 个排序按钮 / 列设置 16 个 ↑↓ 按钮 / 删除「需求」列 / 健康分升降序 / localStorage 记忆；需求中心 36 张产品功能需求卡片展示表单字段，页面无「产品优化」旧文案；飞书预填弹窗字段与选项数正常；客户 360 页签显示「产品功能需求」
- 实测（Windows）：同步 0.15.0 共用代码到测试机（`analyze.py` / `db.py` / `feishu_form.py` / `module_pages.py` / `members.py` / `server.py` / `sync.py` / `static/app.js` / `static/style.css`），Python `py_compile` 与 Node `--check` 通过；导入 `APP_VERSION` = 0.15.0、模块-落地页 368 项、`_feature_need_ok` 单测通过；种子客户验证健康分升/降序、产品功能需求接口、飞书预填字段与 368 项选项；临时启动服务 `/api/health` 返回 0.15.0、静态资源包含排序与无「需求」列逻辑

## v0.14.0 — 2026-12-31（macOS + Windows 双端）
- **实施 / 培训需求 AI 判定收紧（按领星 ERP 实施顾问判断培训需求的要点）**：
  - 重写 `analyze.py` 的 `SYSTEM_PROMPT` / `SCHEMA_HINT`：实施需求只保留需要实施顾问/客服实际投入动作、且聊天中有明确请求/约定/待办的事项；单次问入口/字段/导出且已解答的答疑、规则确认、寒暄催进度、报价续费、产品功能咨询一律不算实施需求；订单下单报错、审核不通过、同步失败、授权失效/被停用、权限不足、数据对不上等故障类疑似缺陷归 `optimization/Bug`，绝不归培训赋能
  - 培训赋能严格标准：只有综合上下文确认「客户某板块基础操作熟练度确实低」才生成（如不会基础发货流程、不会创建 SKU/采购单/入库单/调拨单、新人/新团队/新开站点未培训、同板块短期反复问基础操作、主动要求培训/带教）；权限未开通/账号未授权/入口找不到/界面与教程不一致属于权限或配置问题，不算培训；培训证据必须能在聊天原话 `quote` 中直接看到；title 须写「板块+基础能力」，detail 须写「板块+不会的基础操作+上下文依据」，证据不足不输出
  - 新增兜底后处理 `_training_need_ok`：置信度 <0.55、原话无明确培训请求/基础熟练度证据、单次入口步骤问答、客服已解答、报错/权限入口类均过滤；`mock_analyze` 同步补充培训分支，`analyze_one` 落库前统一过滤
  - `llm.chat` 默认 `max_tokens` 2200 → 8192：避免推理模型/复杂客户输出被截断为不合法 JSON 导致分析失败
  - 已用新规则重分析原含培训需求的 20 家客户并清理误判：`培训赋能` 需求 24 条 → 4 条（保留：10513863 海外仓备货发货基础培训、11592967 采购单创建基础培训 / 站外推广费手工维护培训、121709 利润报表核算培训）
- 版本号：`APP_VERSION` / macOS `Info.plist` → 0.14.0（启动器无改动，无需重编 .app / .exe；业务代码双端共用，Windows 同步生效）
- 实测（macOS）：`py_compile` + `node --check` 通过；14 条培训判定单测通过（不会基础发货流程/SKU 创建/明确申请培训/课程 → 保留；订单报错/审核不通过/权限未开/单次入口步骤/预约会议/英文账单字段解释 → 过滤）；真实模型抽测 11029238（订单导出答疑→0 培训）、10586119（报错→0 培训）、11592967（真实培训→2~3 条）、11605657（权限/入口→0 培训）、121709（培训→1 条）；存量 20 家重分析后培训需求由 24 条清理至 4 条
- 实测（Windows）：同步 0.14.0 共用代码（`analyze.py` / `llm.py` / `server.py`）到测试机，Python 3.13 `py_compile` 通过；导入 `server.APP_VERSION` = 0.14.0、`llm.chat` 默认 `max_tokens` = 8192；提示词包含领星 ERP 实施顾问培训标准与原话证据要求；7 条培训判定单测（基础发货流程/SKU 创建/利润报表培训保留，订单报错/权限入口/单次问答/预约会议过滤）全部通过

# 版本记录

## v0.13.0 — 2026-12-31（macOS + Windows 双端）
- **同步 / 分析进度条改为页面内嵌，不再遮挡操作**：
  - `#jobBanner` 从右下角 `position:fixed` 浮层移到主内容区（顶栏下方、页面内容上方）的文档流内，卡片自动占位、不再覆盖客户列表/按钮；进度条横向展示「同步企微数据进行中 / 详情 / 进度条 / 已完成数 / 百分比」，失败时在条内展示错误
  - 刷新页面或重新打开窗口时若后台同步/分析仍在运行，自动恢复轮询并显示内嵌进度条（读取 `/api/status` 的 `last_sync_job` / `last_analyze_job`）
- **客户列表分页 + 每页条数选择**：
  - 后端 `GET /api/customers` 支持 `page` / `page_size`（1~500，默认 page=1 / page_size=1000 兼容旧调用），返回 `{total, items, page, page_size, pages}`，按筛选后的排序分页并自动把越界页码夹到末页；导出仍按筛选条件导出全部
  - 前端客户列表由「加载更多」改为完整分页条：首页 / 上一页 / 页码（带省略号）/ 下一页 / 末页 + 「第 a–b 条 / 共 N 条 · 第 x / y 页」，支持每页 20 / 50 / 100 / 200 条（`localStorage.ci_cust_page_size` 记忆）；搜索或筛选变化自动回到第 1 页
- **客户列表列配置**：
  - 筛选区右侧新增「⚙ 列设置」折叠面板：可勾选显示/隐藏 等级、客户业务、主要 KP、实施状态、健康分、需求、竞品信号、最近活跃（「客户」「操作」固定显示），支持「恢复默认」；设置写入 `localStorage.ci_cust_cols`，刷新后保持
- 版本号：`APP_VERSION` / macOS `Info.plist` → 0.13.0（启动器无改动，无需重编 .app / .exe；界面与业务代码双端共用，Windows 同步生效）
- 实测（macOS）：临时库 + 无头 Chrome 验证 602 家客户按 20 条/页分 31 页，翻到第 2 页首条与第 1 页不同、切换 50 条/页为 13 页、隐藏「客户业务」列后表头/单元格均由 10 变 9 且刷新后保持、「恢复默认」还原；模拟运行中任务验证 `#jobBanner` 在 `<main>` 文档流内（position static，底部 117px = 页面内容顶部 117px，不重叠、不遮挡）；截图目测布局正常
- 实测（Windows）：Python 3.13 编译检查 + Node `--check app.js` 通过；种子 45 家客户后临时服务 `/api/health` 返回 0.13.0，`page=2&page_size=20` 返回 20 条/第 2 页/共 3 页、`page=3` 返回 5 条、`page_size=50` 返回 45 条/1 页、`grade=A` 筛选 23 家分 2 页、`page=99` 自动夹到第 3 页；静态资源确认内嵌 `#jobBanner`、分页、列设置、启动恢复轮询代码已生效，CSV 导出 45 条完整

## v0.12.0 — 2026-12-30（macOS + Windows 双端）
- **补回「客户 360」入口与查看客户详情跳转**：
  - 侧边栏新增「客户 360」导航项（`#/customer`）：自动打开上次查看的客户（`localStorage.ci_last_customer`），没有记录时展示选择客户引导页；客户列表行点击 / 新增「操作 → 查看客户详情 →」列、需求中心卡片客户名「客户名 · 查看客户详情 →」、飞书需求单弹窗客户名均可跳转客户 360
- **产品优化需求 → 飞书需求单自动预填**：
  - 新增 `app/feishu_form.py` + `GET /api/requirements/<id>/feishu-prefill`：按飞书表单「提交用户反馈」的字段与真实选项原文生成预填建议（企业ID / 模块-落地页 / 反馈描述 / 反馈角色 / 已支持的竞品 / 反馈平台 / 区域 / 快速需求类型 / 提交人），客户平台、站点、提出人角色、需求类别自动推断，无法确认的字段留空不硬猜
  - 前端产品优化需求卡片（需求中心 & 客户 360 产品优化页签）新增「↗ 飞书需求单」按钮：弹窗可编辑 9 个字段并实时显示必填完成度，支持「复制预填内容」与「↗ 打开飞书需求单（已预填）」（`prefill_字段名=值` 拼接，打开后核对再提交）；注明售前客户编号 / 反馈附件不支持预填、模块-落地页关联记录需与表单下拉逐字一致（已确认记录名「财务-利润报表」）
- **AI 分析时自动识别主要 KP（不需要逐客户单独点）**：
  - `analyze_one` 在分析前自动调用 `members.refresh_members(cid, best_effort=True)`：拉取未缓存群的成员并重算 `customer.kp`（老板 / 财务负责人 / 供应链负责人 / 运营负责人 / IT 对接人），单个群失败不阻断分析；已有成员缓存时不重复调用企微
  - 分析提示词新增「关键人（KP）」一行，让需求/情绪/竞品判断参考关键人身份；`analyze_one` 返回 `kp_count`，单客户分析完成提示会显示「KP N 人」；客户 360 KP 卡片空状态文案同步说明「立即分析时会自动识别」，原按钮改为「仅刷新群成员 / KP」
- 版本号：`APP_VERSION` / macOS `Info.plist` → 0.12.0（启动器二进制无逻辑改动，无需重编 .app / .exe；界面与业务代码双端共用，Windows 同步生效）
- 实测（macOS）：临时库验证分析自动写入 KP（模拟群成员：老板/财务/运营 3 人，排除领星内部成员）且提示词包含 KP；无头浏览器验证需求中心 60 个飞书按钮 / 120 个查看客户详情链接、飞书预填弹窗字段与 URL、侧边栏客户 360 记忆跳转、客户列表操作列全部正常
- 实测（Windows）：测试机 Python 3.13 编译检查通过 + 飞书预填单测（企业ID 100048 / 财务-利润报表 / 财务 / 亚马逊 / 北美）+ 临时服务 `/api/health` 返回 0.12.0、`/api/requirements/1/feishu-prefill` 正常返回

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
