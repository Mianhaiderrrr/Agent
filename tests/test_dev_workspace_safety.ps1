$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "..\scripts\dev_workspace_safety.ps1")

$root = Join-Path ([IO.Path]::GetTempPath()) ("jarvis-safety-" + [guid]::NewGuid().ToString("N"))
$live = Join-Path $root "live"
$dev = Join-Path $root "dev"
$null = New-Item -ItemType Directory -Path $live -Force
$null = New-Item -ItemType Directory -Path $dev -Force

try {
    $resolved = Assert-SeparateWorkspacePath -WorkspaceRoot $dev -LiveRoot $live
    if (-not [string]::Equals($resolved, [IO.Path]::GetFullPath($dev), [StringComparison]::OrdinalIgnoreCase)) {
        throw "Valid separate paths were not normalized correctly."
    }

    foreach ($candidate in @($live, (Join-Path $live "nested"), (Join-Path $dev "nested"))) {
        $rejected = $false
        try { $null = Assert-SeparateWorkspacePath -WorkspaceRoot $candidate -LiveRoot $live }
        catch { $rejected = $true }
        if (-not $rejected) { throw "Unsafe overlapping path was accepted: $candidate" }
    }

    Assert-NoReparsePointInPath -Path $dev
    Write-Output "DEV_WORKSPACE_SAFETY_TESTS=PASS"
}
finally {
    Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
}
