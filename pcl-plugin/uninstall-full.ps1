<#
.SYNOPSIS
    Fully removes the PCL coordinates tracker (loader + plugin + logs + config).
.DESCRIPTION
    Runs PCL-Harmony's uninstall.ps1 first (removes PclHarmony.dll / 0Harmony.dll and
    cleans the exe.config injection nodes), then removes the remaining files created
    by the plugin install:
      PclHarmony.Contract.dll, PclHarmony.log, plugins\CoordTracker.dll,
      generated Plain Craft Launcher 2.exe.config (only when it has nothing but
      startup/supportedRuntime left), PCL\PCL\coord-track.json (unless -KeepConfig).
    PCL itself, .minecraft and any other plugins are left untouched.
.EXAMPLE
    .\uninstall-full.ps1 -TargetDir "D:\你的\PCL 目录"
.EXAMPLE
    .\uninstall-full.ps1 -TargetDir "D:\你的\PCL 目录" -KeepConfig
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$TargetDir = (Get-Location).Path,
    [switch]$KeepConfig
)

$ErrorActionPreference = 'Continue'
$TargetDir = [System.IO.Path]::GetFullPath($TargetDir)
if (-not (Test-Path -LiteralPath $TargetDir -PathType Container)) {
    Write-Host "[uninstall] ERROR: directory not found: $TargetDir"
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $TargetDir 'Plain Craft Launcher 2.exe') -PathType Leaf)) {
    Write-Host "[uninstall] ERROR: Plain Craft Launcher 2.exe not found in $TargetDir"
    exit 1
}

$running = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like '*Plain Craft*' })
if ($running.Count -gt 0) {
    Write-Host '[uninstall] 请先完全退出 PCL 再卸载。'
    exit 1
}

# 1) PCL-Harmony uninstaller (loader DLLs + config injection nodes)
$baseUninstall = Join-Path $PSScriptRoot 'uninstall.ps1'
if (Test-Path -LiteralPath $baseUninstall -PathType Leaf) {
    & $baseUninstall -TargetDir $TargetDir
}

# 2) remaining loader/plugin files
foreach ($name in @('PclHarmony.dll', 'PclHarmony.Contract.dll', '0Harmony.dll', 'PclHarmony.log')) {
    $p = Join-Path $TargetDir $name
    if (Test-Path -LiteralPath $p -PathType Leaf) {
        Remove-Item -LiteralPath $p -Force
        Write-Host "[uninstall] deleted $name"
    }
}

$plugin = Join-Path $TargetDir 'plugins\CoordTracker.dll'
if (Test-Path -LiteralPath $plugin -PathType Leaf) {
    Remove-Item -LiteralPath $plugin -Force
    Write-Host '[uninstall] deleted plugins\CoordTracker.dll'
}
$pluginsDir = Join-Path $TargetDir 'plugins'
if (Test-Path -LiteralPath $pluginsDir -PathType Container) {
    $left = @(Get-ChildItem -LiteralPath $pluginsDir -Force -ErrorAction SilentlyContinue)
    if ($left.Count -eq 0) {
        Remove-Item -LiteralPath $pluginsDir -Force
        Write-Host '[uninstall] deleted empty plugins\ folder'
    }
    else {
        Write-Host '[uninstall] kept plugins\ folder (contains other plugins)'
    }
}

# 3) plugin config (ID / region settings)
if (-not $KeepConfig) {
    $cfg = Join-Path $TargetDir 'PCL\PCL\coord-track.json'
    if (Test-Path -LiteralPath $cfg -PathType Leaf) {
        Remove-Item -LiteralPath $cfg -Force
        Write-Host '[uninstall] deleted PCL\PCL\coord-track.json'
    }
}

# 4) generated exe.config: delete only if nothing but startup/supportedRuntime is left
$ec = Join-Path $TargetDir 'Plain Craft Launcher 2.exe.config'
if (Test-Path -LiteralPath $ec -PathType Leaf) {
    try {
        [xml]$xml = Get-Content -Raw -Encoding UTF8 -LiteralPath $ec
        $otherElements = @($xml.configuration.ChildNodes | Where-Object { $_.NodeType -eq 'Element' -and $_.Name -ne 'startup' })
        $startupOther = @()
        if ($xml.configuration.startup) {
            $startupOther = @($xml.configuration.startup.ChildNodes | Where-Object { $_.NodeType -eq 'Element' -and $_.Name -ne 'supportedRuntime' })
        }
        if ($otherElements.Count -eq 0 -and $startupOther.Count -eq 0) {
            Remove-Item -LiteralPath $ec -Force
            Write-Host '[uninstall] deleted generated Plain Craft Launcher 2.exe.config'
        }
        else {
            Write-Host '[uninstall] kept Plain Craft Launcher 2.exe.config (contains other settings)'
        }
    }
    catch {
        Write-Host '[uninstall] kept Plain Craft Launcher 2.exe.config (could not parse)'
    }
}

Write-Host ''
Write-Host '[uninstall] 完成：加载器 / 插件 / 日志 / 配置已清理，PCL 本体与 .minecraft 未动。'
