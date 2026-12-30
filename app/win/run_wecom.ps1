# Windows data source entry: force UTF-8 stdio, then call wecom-agent's run.ps1.
# Called by app/wecom_win.py via: powershell -File app\win\run_wecom.ps1 <args...>
# Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less .ps1 as ANSI
# (non-ASCII comments can break parsing on Chinese Windows).
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } catch {}
try { $OutputEncoding = [Console]::OutputEncoding } catch {}
$agent = $env:CI_WECOM_AGENT_DIR
if (-not $agent) { throw 'CI_WECOM_AGENT_DIR is not set' }
$entry = Join-Path $agent 'decrypt\windows\run.ps1'
if (-not (Test-Path -LiteralPath $entry)) { throw "wecom-agent entry not found: $entry" }
& $entry @Rest
exit $LASTEXITCODE
