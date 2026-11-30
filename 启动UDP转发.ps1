param([string]$PhoneIp)
$ErrorActionPreference = 'Stop'
$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $PhoneIp) { $PhoneIp = Read-Host 'Phone IPv4 shown in App' }
$pythonPath = Join-Path $projectPath '.android-tools\python310-nuget\tools\python.exe'
try {
    & $pythonPath (Join-Path $projectPath 'tools\udp_forward.py') --phone $PhoneIp
    if ($LASTEXITCODE -ne 0) { throw "转发程序退出，代码 $LASTEXITCODE" }
} catch {
    Write-Host "`nForwarder did not start: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'If UDP 9000 is already in use, another forwarder is probably already running. Close that window and retry only if needed.' -ForegroundColor Yellow
} finally {
    Read-Host 'Press Enter to close this window'
}
