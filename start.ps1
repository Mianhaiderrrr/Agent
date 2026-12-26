$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (!(Test-Path $Python)) { throw "Jarvis environment missing. Run install.ps1 first." }
$Existing = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if ($Existing) {
    Write-Host "Jarvis is already listening at http://127.0.0.1:8765"
    Start-Process "http://127.0.0.1:8765"
    return
}
$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$OutLog = Join-Path $LogDir "server.out.log"
$ErrLog = Join-Path $LogDir "server.err.log"
$proc = Start-Process -FilePath $Python -ArgumentList @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8765") -WorkingDirectory $Root -PassThru -WindowStyle Hidden -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog
Set-Content -Path (Join-Path $Root "jarvis.pid") -Value $proc.Id
Start-Sleep -Seconds 2
try {
    Invoke-WebRequest "http://127.0.0.1:8765/api/status" -UseBasicParsing | Out-Null
    Start-Process "http://127.0.0.1:8765"
    Write-Host "Jarvis is running. PID: $($proc.Id)" -ForegroundColor Green
} catch {
    Write-Host "Jarvis did not start. Inspect $ErrLog" -ForegroundColor Red
    throw
}
