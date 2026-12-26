$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $Root "jarvis.pid"
if (!(Test-Path $PidFile)) { Write-Host "No Jarvis PID file."; return }
$id = [int](Get-Content $PidFile -Raw)
$p = Get-Process -Id $id -ErrorAction SilentlyContinue
if ($p) {
    # Only stop the exact process recorded by this Jarvis launcher.
    Stop-Process -Id $id
    Write-Host "Stopped Jarvis process $id."
} else {
    Write-Host "Jarvis process is not running."
}
Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
