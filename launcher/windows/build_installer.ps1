# 客户洞察分析系统 · Windows 一键安装包构建脚本
# 用法（在 Windows 上，仓库根目录或任意目录）：
#   powershell -ExecutionPolicy Bypass -File launcher\windows\build_installer.ps1
# 可选参数：
#   -PipPython "C:\...\python.exe"   用于下载 Python 3.12 Windows wheel 的本机 Python（需带 pip）
#   -WecomAgentDir "C:\...\wecom-agent"  使用本地已有的 wecom-agent，不联网 clone
#   -PythonZip "C:\...\python-3.12.10-embed-amd64.zip"  使用本地缓存的可嵌入 Python 包
param(
    [string]$PipPython = "",
    [string]$WecomAgentDir = "",
    [string]$PythonZip = "",
    [string]$OutputDir = ""
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Icon = Join-Path $RepoRoot 'launcher\icon\app.ico'
if (-not (Test-Path -LiteralPath $Icon)) { throw "缺少图标：$Icon" }

# 版本号从 app/server.py 读取
$serverPy = Join-Path $RepoRoot 'app\server.py'
$m = Select-String -LiteralPath $serverPy -Pattern 'APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
if (-not $m) { throw "无法从 app/server.py 读取 APP_VERSION" }
$Version = $m.Matches[0].Groups[1].Value
if (-not $OutputDir) { $OutputDir = Join-Path $RepoRoot 'dist' }
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$Work = Join-Path $OutputDir ('.win-build-' + $Version)
if (Test-Path -LiteralPath $Work) { Remove-Item -Recurse -Force -LiteralPath $Work }
New-Item -ItemType Directory -Force -Path $Work | Out-Null
$Stage = Join-Path $Work 'stage'
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

$Csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $Csc)) {
    $Csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $Csc)) { throw '找不到 .NET Framework 4 的 csc.exe' }

Add-Type -AssemblyName System.IO.Compression.FileSystem

# 1) 编译启动程序（等价于 launcher\windows\build.bat）
$LauncherExe = Join-Path $Stage '客户洞察分析系统.exe'
$launcherArgs = @(
    '/nologo', '/target:winexe', '/codepage:65001', '/optimize+',
    '/reference:System.Windows.Forms.dll',
    "/win32icon:$Icon",
    "/out:$LauncherExe",
    (Join-Path $PSScriptRoot 'Launcher.cs')
)
& $Csc $launcherArgs
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $LauncherExe)) { throw '编译 Launcher.cs 失败' }
Write-Output "[1/6] 启动程序已编译"

# 2) 复制应用代码（排除数据目录与缓存）
$AppDst = Join-Path $Stage 'app'
Copy-Item -Recurse -LiteralPath (Join-Path $RepoRoot 'app') -Destination $AppDst
$DataDst = Join-Path $AppDst 'data'
if (Test-Path -LiteralPath $DataDst) { Remove-Item -Recurse -Force -LiteralPath $DataDst }
Get-ChildItem -LiteralPath $AppDst -Recurse -Force -Directory -Filter '__pycache__' |
    ForEach-Object { Remove-Item -Recurse -Force -LiteralPath $_.FullName }
Get-ChildItem -LiteralPath $AppDst -Recurse -Force -File -Include '*.pyc', '*.pyo' |
    ForEach-Object { Remove-Item -Force -LiteralPath $_.FullName }
Write-Output "[2/6] 应用代码已复制"

# 3) 内置便携 Python 3.12（Windows x64）
$RuntimeDir = Join-Path $Stage 'runtime\python'
$Cache = Join-Path $Work 'cache'
New-Item -ItemType Directory -Force -Path $Cache | Out-Null
if (-not $PythonZip) {
    $PythonZip = Join-Path $Cache 'python-3.12.10-embed-amd64.zip'
    if (-not (Test-Path -LiteralPath $PythonZip)) {
        Write-Output '下载 Python 3.12.10 embeddable ...'
        Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' -OutFile $PythonZip
    }
}
if (-not (Test-Path -LiteralPath $PythonZip)) { throw "找不到 Python 压缩包：$PythonZip" }
Expand-Archive -LiteralPath $PythonZip -DestinationPath $RuntimeDir -Force
$Pth = Join-Path $RuntimeDir 'python312._pth'
if (-not (Test-Path -LiteralPath $Pth)) { throw 'Python 压缩包里缺少 python312._pth' }

# 下载 wecom-agent 需要的 pycryptodome + pywin32（cp312 / win_amd64）并解到 site-packages
if (-not $PipPython) {
    foreach ($cand in @('python.exe', 'python3.exe', 'py.exe')) {
        $cmd = Get-Command $cand -ErrorAction SilentlyContinue
        if ($cmd) { $PipPython = $cmd.Source; break }
    }
}
if (-not $PipPython -or -not (Test-Path -LiteralPath $PipPython)) {
    throw '需要本机 Python（带 pip）用来下载 Windows 3.12 wheel；请用 -PipPython 指定 python.exe 路径'
}
$Wheels = Join-Path $Work 'wheels'
New-Item -ItemType Directory -Force -Path $Wheels | Out-Null
& $PipPython -m pip download 'pycryptodome==4.8.1' 'pywin32==312' --only-binary=:all: `
    --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 -d $Wheels
if ($LASTEXITCODE -ne 0) { throw '下载 pycryptodome / pywin32 wheel 失败' }

$SitePackages = Join-Path $RuntimeDir 'Lib\site-packages'
New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null
Get-ChildItem -LiteralPath $Wheels -Filter '*.whl' | ForEach-Object {
    $tmp = Join-Path $Work ('whl_' + $_.BaseName)
    Expand-Archive -LiteralPath $_.FullName -DestinationPath $tmp -Force
    Copy-Item -Recurse -Force -Path (Join-Path $tmp '*') -Destination $SitePackages
}
@'
python312.zip
.
Lib\site-packages
Lib\site-packages\win32
Lib\site-packages\win32\lib
Lib\site-packages\pywin32_system32
#import site
'@ | Set-Content -LiteralPath $Pth -Encoding ASCII
Write-Output "[3/6] 内置 Python 运行时已准备"

# 4) 打包 wecom-agent 到 vendor\wecom-agent（应用会自动识别该目录）
$VendorDst = Join-Path $Stage 'vendor\wecom-agent'
$AgentSrc = $WecomAgentDir
if (-not $AgentSrc) {
    $AgentCache = Join-Path $Work 'wecom-agent'
    if (-not (Test-Path -LiteralPath (Join-Path $AgentCache 'decrypt\windows\run.ps1'))) {
        git clone --depth 1 https://github.com/freanocank/wecom-agent.git $AgentCache
        if ($LASTEXITCODE -ne 0) { throw '克隆 wecom-agent 失败' }
    }
    $AgentSrc = $AgentCache
}
if (-not (Test-Path -LiteralPath (Join-Path $AgentSrc 'decrypt\windows\run.ps1'))) {
    throw "wecom-agent 目录不完整：$AgentSrc"
}
New-Item -ItemType Directory -Force -Path (Split-Path $VendorDst -Parent) | Out-Null
Copy-Item -Recurse -LiteralPath $AgentSrc -Destination $VendorDst
Get-ChildItem -LiteralPath $VendorDst -Force -Directory -Filter '.git' | ForEach-Object {
    Remove-Item -Recurse -Force -LiteralPath $_.FullName
}
Write-Output "[4/6] wecom-agent 已内置"

# 5) 写入使用说明并压缩 payload.zip
@"
客户洞察分析系统 v$Version（Windows 64 位）

启动：双击「客户洞察分析系统.exe」或桌面快捷方式。
首次启动如出现 Windows SmartScreen 提示，点击「更多信息」→「仍要运行」。
数据与设置保存在程序目录下的 app\data（覆盖安装会保留）。
首次使用建议先在「客户列表」用 Excel 导入客户ID、实施负责人、客户等级、客户地区等信息；
在「数据接入与设置」配置 API Key 后即可开始 AI 分析。
"@ | Set-Content -LiteralPath (Join-Path $Stage '使用说明.txt') -Encoding UTF8

$Payload = Join-Path $Work 'payload.zip'
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $Stage, $Payload, [System.IO.Compression.CompressionLevel]::Optimal, $false)
Write-Output "[5/6] 安装负载已生成 ($([math]::Round((Get-Item -LiteralPath $Payload).Length / 1MB, 1)) MB)"

# 6) 编译安装程序（内嵌 payload.zip）
$SetupExe = Join-Path $OutputDir ("客户洞察分析系统-$Version-Windows-x64-Setup.exe")
if (Test-Path -LiteralPath $SetupExe) { Remove-Item -Force -LiteralPath $SetupExe }
$setupArgs = @(
    '/nologo', '/target:winexe', '/codepage:65001', '/optimize+',
    '/reference:System.Windows.Forms.dll',
    '/reference:System.Drawing.dll',
    '/reference:System.IO.Compression.dll',
    '/reference:System.IO.Compression.FileSystem.dll',
    "/win32icon:$Icon",
    "/resource:$Payload,payload.zip",
    "/out:$SetupExe",
    (Join-Path $PSScriptRoot 'Setup.cs')
)
& $Csc $setupArgs
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $SetupExe)) { throw '编译 Setup.cs 失败' }

$hash = (Get-FileHash -LiteralPath $SetupExe -Algorithm SHA256).Hash
Write-Output "[6/6] 安装包已生成：$SetupExe"
Write-Output "大小：$([math]::Round((Get-Item -LiteralPath $SetupExe).Length / 1MB, 1)) MB"
Write-Output "SHA256：$hash"
