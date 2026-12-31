$ErrorActionPreference="Stop"
$paths=@((Join-Path $PSScriptRoot "..\scripts\autonomous_dev_worker.ps1"),(Join-Path $PSScriptRoot "..\scripts\install_autonomous_dev_worker.ps1"))
foreach($path in $paths){$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path -LiteralPath $path).Path,[ref]$tokens,[ref]$errors);if($errors.Count -gt 0){throw "Parse failed: $(($errors|ForEach-Object{$_.Message}) -join '; ')"}}
$worker=Get-Content -LiteralPath $paths[0] -Raw
foreach($guard in @("agent/autonomous-development-pipeline","127.0.0.1:11434",'"apply","--check"',"--check","bundle","compileall","unittest discover","MaxFiles","MaxPatchLines","ROLLBACK=PASS","File creation/deletion prohibited","--error-unmatch")){if(-not $worker.Contains($guard)){throw "Worker missing safety control: $guard"}}
if($worker -match 'git.+push.+--force'){throw "Force push prohibited."}
$installer=Get-Content -LiteralPath $paths[1] -Raw
foreach($guard in @("MultipleInstances IgnoreNew","ExecutionTimeLimit","AtLogOn","qwen2.5:3b","-RunLevel Limited")){if(-not $installer.Contains($guard)){throw "Installer missing control: $guard"}}
Write-Output "AUTONOMOUS_WORKER_PARSE_TESTS=PASS"
Write-Output "AUTONOMOUS_WORKER_SAFETY_TESTS=PASS"

# Every Git command in the worker must be git.exe or a defined helper.
$ast=[System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path -LiteralPath $paths[0]).Path,[ref]$null,[ref]$null)
$bad=@($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst]},$true)|ForEach-Object{$_.GetCommandName()}|Where-Object{$_ -match "Git" -and @("git.exe","Invoke-Git","Get-GitText") -notcontains $_})
if($bad.Count -gt 0){throw "Undefined Git helper: $($bad -join ', ')"}
Write-Output "AUTONOMOUS_WORKER_HELPER_TESTS=PASS"