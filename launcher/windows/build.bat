@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo [x] 找不到 .NET Framework 4 的 csc.exe
  exit /b 1
)
if not exist "..\icon\app.ico" (
  echo [x] 缺少图标 launcher\icon\app.ico
  exit /b 1
)
"%CSC%" /nologo /target:winexe /codepage:65001 /optimize+ /reference:System.Windows.Forms.dll /win32icon:..\icon\app.ico /out:..\..\客户洞察分析系统.exe Launcher.cs
if errorlevel 1 exit /b 1
echo 已生成 Windows 启动程序：客户洞察分析系统.exe（仓库根目录）
