[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Dest = "",
    [switch]$Help,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Show-Usage {
    Write-Output "Usage: install_skill.ps1 [--dest DIR | -Dest DIR]"
    Write-Output ""
    Write-Output "Install the bundled RSS-Stage1-Audit agent skill into ~/.agents/skills/rss-stage1-audit"
    Write-Output "(or DIR when --dest / -Dest is specified)."
}

if ($Help) {
    Show-Usage
    exit 0
}

$i = 0
while ($i -lt $ExtraArgs.Count) {
    $arg = $ExtraArgs[$i]
    if ($arg -eq "--dest") {
        if ($i + 1 -ge $ExtraArgs.Count -or [string]::IsNullOrWhiteSpace($ExtraArgs[$i + 1])) {
            Write-Error "--dest requires a non-empty directory path."
            exit 1
        }
        $Dest = $ExtraArgs[$i + 1]
        $i += 2
    } elseif ($arg -like "--dest=*") {
        $Dest = $arg.Substring(7)
        if ([string]::IsNullOrWhiteSpace($Dest)) {
            Write-Error "--dest requires a non-empty directory path."
            exit 1
        }
        $i += 1
    } elseif ($arg -eq "-h" -or $arg -eq "--help") {
        Show-Usage
        exit 0
    } else {
        Write-Error "Unknown argument: $arg"
        Show-Usage
        exit 1
    }
}

$HomeDir = if (-not [string]::IsNullOrWhiteSpace($HOME)) { $HOME } else { $env:USERPROFILE }
if ([string]::IsNullOrWhiteSpace($Dest)) {
    $Dest = Join-Path $HomeDir ".agents\skills\rss-stage1-audit"
} elseif ($Dest -eq "~") {
    $Dest = $HomeDir
} elseif ($Dest.StartsWith("~/") -or $Dest.StartsWith("~\")) {
    $Dest = Join-Path $HomeDir $Dest.Substring(2)
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$SourceDir = Join-Path $RepoRoot ".agents\skills\rss-stage1-audit"
$SkillFile = Join-Path $SourceDir "SKILL.md"

if (-not (Test-Path -LiteralPath $SkillFile -PathType Leaf)) {
    Write-Error "Skill source not found at $SkillFile"
    exit 1
}

$DestFull = [System.IO.Path]::GetFullPath($Dest)
$DestRoot = [System.IO.Path]::GetPathRoot($DestFull)
if ($DestFull.TrimEnd('\', '/') -eq $DestRoot.TrimEnd('\', '/')) {
    Write-Error "Refusing unsafe root destination path: $DestFull"
    exit 1
}

$SourceFull = [System.IO.Path]::GetFullPath($SourceDir)
if ($SourceFull.TrimEnd('\', '/').Equals($DestFull.TrimEnd('\', '/'), [System.StringComparison]::OrdinalIgnoreCase)) {
    Write-Output "Skill is already located at $DestFull"
    exit 0
}

New-Item -ItemType Directory -Force -Path $DestFull | Out-Null
Copy-Item -Path (Join-Path $SourceFull "*") -Destination $DestFull -Recurse -Force
Write-Output "Installed rss-stage1-audit skill to $DestFull"
