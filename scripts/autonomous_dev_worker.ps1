[CmdletBinding()]
param([string]$Workspace=(Split-Path -Parent $PSScriptRoot),[string]$Model="qwen2.5:3b",[int]$MaxFiles=4,[int]$MaxPatchLines=500)
$ErrorActionPreference="Stop"
$Branch="agent/autonomous-development-pipeline"
$Origin="https://github.com/Mianhaiderrrr/Agent.git"
$Live=[IO.Path]::GetFullPath("C:\CreatorStudioAI\agent")
$Workspace=[IO.Path]::GetFullPath($Workspace)
$Root=Join-Path $env:LOCALAPPDATA "CreatorStudioAI\autonomous-dev"
$Logs=Join-Path $Root "logs";$Backups=Join-Path $Root "backups"
$null=New-Item -ItemType Directory -Force -Path $Logs,$Backups
$stamp=Get-Date -Format "yyyyMMdd-HHmmss"
Start-Transcript -LiteralPath (Join-Path $Logs "cycle-$stamp.log") -Force | Out-Null
function Git([string[]]$a){& git -C $Workspace @a;if($LASTEXITCODE -ne 0){throw "Git failed: $($a -join ' ')"}}
function GitText([string[]]$a){$v=& git -C $Workspace @a;if($LASTEXITCODE -ne 0){throw "Git failed: $($a -join ' ')"};return (($v|Out-String).Trim())}
$lock=$null;$base=$null;$applied=$false
try{
 if(-not(Test-Path -LiteralPath (Join-Path $Workspace ".git"))){throw "Workspace is not a Git checkout."}
 if($Workspace -eq $Live -or $Workspace.StartsWith($Live.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){throw "Live installation is protected."}
 $lock=[IO.File]::Open((Join-Path (Split-Path -Parent $Workspace) "jarvis-worker.lock"),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
 if((GitText @("remote","get-url","origin")) -ne $Origin){throw "Repository origin is not allowlisted."}
 if((GitText @("branch","--show-current")) -ne $Branch){throw "Wrong branch."}
 if(-not [string]::IsNullOrWhiteSpace((GitText @("status","--porcelain","--untracked-files=all")))){throw "Workspace has local changes; refusing to overwrite."}
 Git @("fetch","origin",$Branch)
 $base=GitText @("rev-parse","HEAD");$remote=GitText @("rev-parse","refs/remotes/origin/$Branch")
 if($base -ne $remote){& git -C $Workspace merge-base --is-ancestor $base $remote;if($LASTEXITCODE -ne 0){throw "Remote branch diverged."};Git @("merge","--ff-only",$remote);$base=$remote}
 $tags=Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 8
 if(-not($tags.models|Where-Object{$_.name -like "$Model*"})){throw "Local Ollama model is unavailable."}
 $inventory=GitText @("ls-files","app","tests","docs")
 $selected=@($inventory -split "\r?\n"|Where-Object{$_ -match '^(app/agent_.*\.py|app/task_.*\.py|tests/test_agent_.*\.py|tests/test_task_.*\.py|docs/AUTONOMOUS_DEVELOPMENT_PIPELINE\.md)$'}|Select-Object -First 10)
 $ctx=[Text.StringBuilder]::new()
 [void]$ctx.AppendLine("Tracked files: "+$inventory)
 foreach($rel in $selected){$p=Join-Path $Workspace $rel.Replace('/','\');if(Test-Path -LiteralPath $p){$s=Get-Content -LiteralPath $p -Raw;if($s.Length -gt 6000){$s=$s.Substring(0,6000)};[void]$ctx.AppendLine("FILE: "+$rel);[void]$ctx.AppendLine($s)};if($ctx.Length -gt 32000){break}}
 $prompt=@"
You maintain an existing local-first Windows/Python assistant. Choose one small concrete defect or missing regression test demonstrated by the supplied source. Do not invent roadmap modules. Prefer a focused code fix plus regression test. Preserve APIs and modules. No dependencies, secrets, deployment, destructive actions, or live-installation changes.
Only edit existing tracked files under app/, tests/, or docs/. Maximum $MaxFiles files and $MaxPatchLines changed lines. Return JSON only with property patch containing a unified git diff. Return empty patch if no safe change. No markdown fences.
SOURCE:
$($ctx.ToString())
"@
 $body=@{model=$Model;prompt=$prompt;stream=$false;format="json";options=@{temperature=0.1;num_ctx=16384}}|ConvertTo-Json -Depth 8
 $reply=Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:11434/api/generate" -ContentType "application/json" -Body $body -TimeoutSec 600
 $patch=[string](($reply.response|ConvertFrom-Json -ErrorAction Stop).patch)
 if([string]::IsNullOrWhiteSpace($patch)){Write-Output "AUTONOMOUS_CYCLE=NO_SAFE_CHANGE";return}
 if($patch -match '(?m)^(--- /dev/null|\+\+\+ /dev/null)'){throw "File additions and deletions are prohibited; existing modules must be preserved."}
 $paths=@([regex]::Matches($patch,'(?m)^\+\+\+ b/(.+)
 foreach($p in $paths){if($p -match '(^/|\\|(^|/)\.\.(/|$)|:)' -or $p -notmatch '^(app/|tests/|docs/)'){throw "Patch path outside allowlist: $p"};[void](GitText @("ls-files","--error-unmatch",$p))}
 if(($patch -split "\n").Count -gt ($MaxPatchLines+100)){throw "Patch exceeds size bound."}
 $patchFile=Join-Path $Logs "candidate-$stamp.patch";[IO.File]::WriteAllText($patchFile,$patch,[Text.UTF8Encoding]::new($false))
 Git @("apply","--check",$patchFile)
 $bundle=Join-Path $Backups "before-$stamp.bundle";Git @("bundle","create",$bundle,"--all");Git @("bundle","verify",$bundle)
 Git @("apply","--index",$patchFile);$applied=$true
 Git @("diff","--cached","--check")
 $changedText=GitText @("diff","--cached","--name-only")
 $actual=@($changedText -split "\r?\n"|Where-Object{$_})
 if($actual.Count -gt $MaxFiles){throw "Applied patch exceeded file bound."}
 foreach($p in $actual){if($p -notmatch '^(app/|tests/|docs/)'){throw "Applied path outside allowlist."}}
 $python=Join-Path $Workspace ".venv\Scripts\python.exe";if(-not(Test-Path -LiteralPath $python)){throw "Workspace venv missing."}
 & $python -m compileall -q (Join-Path $Workspace "app") (Join-Path $Workspace "tests");if($LASTEXITCODE -ne 0){throw "Compilation failed."}
 Push-Location $Workspace
 try{& $python -m unittest discover -s tests -v;if($LASTEXITCODE -ne 0){throw "Full regression suite failed."}}finally{Pop-Location}
 Git @("commit","-m","Autonomous verified improvement $stamp")
 Git @("push","origin","HEAD:refs/heads/$Branch")
 $applied=$false
 Write-Output "AUTONOMOUS_CYCLE=PASS"
 Write-Output "COMMIT=$(GitText @('rev-parse','HEAD'))"
 Write-Output "FILES=$($actual -join ',')"
 Write-Output "BACKUP=$bundle"
}catch{
 Write-Warning ("WORKER_ERROR=" + $_.Exception.Message)
 if($applied -and $base){& git -C $Workspace reset --hard $base;if($LASTEXITCODE -eq 0){Write-Warning "ROLLBACK=PASS"}else{Write-Warning "ROLLBACK_FAILED; backup retained."}}
 throw
}finally{if($lock){$lock.Dispose()};Stop-Transcript|Out-Null}
)|ForEach-Object{$_.Groups[1].Value}|Select-Object -Unique)
 $oldPaths=@([regex]::Matches($patch,'(?m)^--- a/(.+)
 foreach($p in $paths){if($p -match '(^/|\\|(^|/)\.\.(/|$)|:)' -or $p -notmatch '^(app/|tests/|docs/)'){throw "Patch path outside allowlist: $p"}}
 if(($patch -split "\n").Count -gt ($MaxPatchLines+100)){throw "Patch exceeds size bound."}
 $patchFile=Join-Path $Logs "candidate-$stamp.patch";[IO.File]::WriteAllText($patchFile,$patch,[Text.UTF8Encoding]::new($false))
 Git @("apply","--check",$patchFile)
 $bundle=Join-Path $Backups "before-$stamp.bundle";Git @("bundle","create",$bundle,"--all");Git @("bundle","verify",$bundle)
 Git @("apply","--index",$patchFile);$applied=$true
 Git @("diff","--cached","--check")
 $changedText=GitText @("diff","--cached","--name-only")
 $actual=@($changedText -split "\r?\n"|Where-Object{$_})
 if($actual.Count -gt $MaxFiles){throw "Applied patch exceeded file bound."}
 foreach($p in $actual){if($p -notmatch '^(app/|tests/|docs/)'){throw "Applied path outside allowlist."}}
 $python=Join-Path $Workspace ".venv\Scripts\python.exe";if(-not(Test-Path -LiteralPath $python)){throw "Workspace venv missing."}
 & $python -m compileall -q (Join-Path $Workspace "app") (Join-Path $Workspace "tests");if($LASTEXITCODE -ne 0){throw "Compilation failed."}
 Push-Location $Workspace
 try{& $python -m unittest discover -s tests -v;if($LASTEXITCODE -ne 0){throw "Full regression suite failed."}}finally{Pop-Location}
 Git @("commit","-m","Autonomous verified improvement $stamp")
 Git @("push","origin","HEAD:refs/heads/$Branch")
 $applied=$false
 Write-Output "AUTONOMOUS_CYCLE=PASS"
 Write-Output "COMMIT=$(GitText @('rev-parse','HEAD'))"
 Write-Output "FILES=$($actual -join ',')"
 Write-Output "BACKUP=$bundle"
}catch{
 Write-Error $_
 if($applied -and $base){& git -C $Workspace reset --hard $base;if($LASTEXITCODE -eq 0){Write-Warning "ROLLBACK=PASS"}else{Write-Error "ROLLBACK_FAILED; backup retained."}}
 throw
}finally{if($lock){$lock.Dispose()};Stop-Transcript|Out-Null}
)|ForEach-Object{$_.Groups[1].Value}|Select-Object -Unique)
 if($paths.Count -lt 1 -or $paths.Count -gt $MaxFiles -or $oldPaths.Count -ne $paths.Count){throw "Patch file count or file-preservation validation failed."}
 foreach($p in $paths){if($p -match '(^/|\\|(^|/)\.\.(/|$)|:)' -or $p -notmatch '^(app/|tests/|docs/)'){throw "Patch path outside allowlist: $p"}}
 if(($patch -split "\n").Count -gt ($MaxPatchLines+100)){throw "Patch exceeds size bound."}
 $patchFile=Join-Path $Logs "candidate-$stamp.patch";[IO.File]::WriteAllText($patchFile,$patch,[Text.UTF8Encoding]::new($false))
 Git @("apply","--check",$patchFile)
 $bundle=Join-Path $Backups "before-$stamp.bundle";Git @("bundle","create",$bundle,"--all");Git @("bundle","verify",$bundle)
 Git @("apply","--index",$patchFile);$applied=$true
 Git @("diff","--cached","--check")
 $changedText=GitText @("diff","--cached","--name-only")
 $actual=@($changedText -split "\r?\n"|Where-Object{$_})
 if($actual.Count -gt $MaxFiles){throw "Applied patch exceeded file bound."}
 foreach($p in $actual){if($p -notmatch '^(app/|tests/|docs/)'){throw "Applied path outside allowlist."}}
 $python=Join-Path $Workspace ".venv\Scripts\python.exe";if(-not(Test-Path -LiteralPath $python)){throw "Workspace venv missing."}
 & $python -m compileall -q (Join-Path $Workspace "app") (Join-Path $Workspace "tests");if($LASTEXITCODE -ne 0){throw "Compilation failed."}
 Push-Location $Workspace
 try{& $python -m unittest discover -s tests -v;if($LASTEXITCODE -ne 0){throw "Full regression suite failed."}}finally{Pop-Location}
 Git @("commit","-m","Autonomous verified improvement $stamp")
 Git @("push","origin","HEAD:refs/heads/$Branch")
 $applied=$false
 Write-Output "AUTONOMOUS_CYCLE=PASS"
 Write-Output "COMMIT=$(GitText @('rev-parse','HEAD'))"
 Write-Output "FILES=$($actual -join ',')"
 Write-Output "BACKUP=$bundle"
}catch{
 Write-Error $_
 if($applied -and $base){& git -C $Workspace reset --hard $base;if($LASTEXITCODE -eq 0){Write-Warning "ROLLBACK=PASS"}else{Write-Error "ROLLBACK_FAILED; backup retained."}}
 throw
}finally{if($lock){$lock.Dispose()};Stop-Transcript|Out-Null}
