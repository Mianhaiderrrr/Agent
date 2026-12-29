$ErrorActionPreference="Stop"
$paths=@((Join-Path $PSScriptRoot "..\scripts\autonomous_dev_worker.ps1"),(Join-Path $PSScriptRoot "..\scripts\install_autonomous_dev_worker.ps1"))
foreach($path in $paths){$tokens=$null;$errors=$null;[void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path -LiteralPath $path).Path,[ref]$tokens,[ref]$errors);if($errors.Count -gt 0){throw "Parse failed: $(($errors|ForEach-Object Message)-join '; ')"}}
$worker=Get-Content -LiteralPath $paths[0] -Raw
foreach($guard in @("agent/autonomous-development-pipeline","127.0.0.1:11434",'"apply","--check"',"bundle","compileall","unittest discover","MaxFiles","MaxPatchLines","ROLLBACK=PASS","WORKER_ERROR=","File additions and deletions are prohibited","--error-unmatch")){if(-not$worker.Contains($guard)){throw "Worker missing safety control: $guard"}}
if($worker -match 'git.+push.+--force'){throw "Force push prohibited."}
$installer=Get-Content -LiteralPath $paths[1] -Raw
foreach($guard in @("MultipleInstances IgnoreNew","ExecutionTimeLimit","AtLogOn","qwen2.5:3b","-RunLevel Limited")){if(-not$installer.Contains($guard)){throw "Installer missing control: $guard"}}
Write-Output "AUTONOMOUS_WORKER_PARSE_TESTS=PASS"
Write-Output "AUTONOMOUS_WORKER_SAFETY_TESTS=PASS"
