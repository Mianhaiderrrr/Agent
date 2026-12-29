Set-StrictMode -Version Latest

function Get-NormalizedDirectoryPath {
    param([Parameter(Mandatory)][string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw "Directory path cannot be empty." }
    $full = [System.IO.Path]::GetFullPath($Path)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full.Length -gt $root.Length) {
        $full = $full.TrimEnd([char[]]@([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar))
    }
    return $full
}

function Assert-SeparateWorkspacePath {
    param(
        [Parameter(Mandatory)][string]$WorkspaceRoot,
        [Parameter(Mandatory)][string]$LiveRoot
    )
    $workspace = Get-NormalizedDirectoryPath -Path $WorkspaceRoot
    $live = Get-NormalizedDirectoryPath -Path $LiveRoot
    $separator = [System.IO.Path]::DirectorySeparatorChar
    $workspacePrefix = $workspace.TrimEnd($separator) + $separator
    $livePrefix = $live.TrimEnd($separator) + $separator

    if ([string]::Equals($workspace, $live, [StringComparison]::OrdinalIgnoreCase) -or
        $workspace.StartsWith($livePrefix, [StringComparison]::OrdinalIgnoreCase) -or
        $live.StartsWith($workspacePrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Development workspace and live installation paths must be completely separate."
    }
    return $workspace
}

function Assert-NoReparsePointInPath {
    param([Parameter(Mandatory)][string]$Path)
    $full = Get-NormalizedDirectoryPath -Path $Path
    $root = [System.IO.Path]::GetPathRoot($full)
    $relative = $full.Substring($root.Length)
    $current = $root

    foreach ($part in ($relative -split '[\\/]' | Where-Object { $_ })) {
        $current = Join-Path $current $part
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Refusing a workspace path containing a junction or symbolic link: $current"
            }
        }
    }
}
