[CmdletBinding()]
param(
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA "CreatorStudioAI\dev-workspaces\agent-dev"),
    [int]$IntervalMinutes = 30
)

$ErrorActionPreference = "Stop"

if ($IntervalMinutes -lt 30 -or $IntervalMinutes -gt 1440) {
    throw "Interval must be 30..1440 minutes."
}

$worker = Join-Path $Workspace "scripts\autonomous_dev_worker.ps1"
if (-not (Test-Path -LiteralPath $worker)) {
    throw "Worker missing; update isolated workspace first."
}

$tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 8
if (-not ($tags.models | Where-Object { $_.name -like "qwen2.5:3b*" })) {
    throw "Local qwen2.5:3b model unavailable."
}

$pwsh = (Get-Command powershell.exe -ErrorAction Stop).Source
$argsLine = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $worker + '" -Workspace "' + $Workspace + '"'
$action = New-ScheduledTaskAction -Execute $pwsh -Argument $argsLine

$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$repeatStart = (Get-Date).AddMinutes(1)
$repeatTrigger = New-ScheduledTaskTrigger -Once -At $repeatStart -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 40) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

$register = @{
    TaskName = "CreatorStudio-JARVIS-AutonomousDev"
    Action = $action
    Trigger = @($logonTrigger, $repeatTrigger)
    Settings = $settings
    Principal = $principal
    Description = "Bounded local Ollama development on isolated branch; no live deployment."
    Force = $true
}
Register-ScheduledTask @register | Out-Null

Write-Output "AUTONOMOUS_WORKER_TASK=REGISTERED"
Write-Output "INTERVAL_MINUTES=$IntervalMinutes"
Write-Output "WORKSPACE=$Workspace"
Write-Output "RUNS_WHILE_USER_LOGGED_ON=True"
