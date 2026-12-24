<#
.SYNOPSIS
    Fully removes the PCL coordinates tracker and restores the PCL folder to its
    pre-install state.
.DESCRIPTION
    Deletes everything the installer created:
      - PclHarmony.dll, PclHarmony.Contract.dll, 0Harmony.dll, PclHarmony.log
      - plugins\CoordTracker.dll (plugins\ folder too when empty)
      - PCL\PCL\coord-track.json (+ .tmp/.bak/.orig leftovers) unless -KeepConfig
      - the PCL-Harmony entries in Plain Craft Launcher 2.exe.config:
        appDomainManagerAssembly / appDomainManagerType, the two
        AppContextSwitchOverrides switches and loadFromRemoteSources.
        If the config has nothing left besides startup/supportedRuntime it is
        deleted entirely (installer generated it when PCL originally had none).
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

# 1) loader / plugin / log files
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

# 2) plugin config (ID / region / interval settings)
if (-not $KeepConfig) {
    $cfgDir = Join-Path $TargetDir 'PCL\PCL'
    if (Test-Path -LiteralPath $cfgDir -PathType Container) {
        Get-ChildItem -LiteralPath $cfgDir -Force -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like 'coord-track.json*' } |
            ForEach-Object {
                Remove-Item -LiteralPath $_.FullName -Force
                Write-Host "[uninstall] deleted PCL\PCL\$($_.Name)"
            }
    }
}

# 3) restore Plain Craft Launcher 2.exe.config
$ec = Join-Path $TargetDir 'Plain Craft Launcher 2.exe.config'
if (Test-Path -LiteralPath $ec -PathType Leaf) {
    try {
        [xml]$xml = Get-Content -Raw -Encoding UTF8 -LiteralPath $ec
        $runtime = $xml.SelectSingleNode('configuration/runtime')
        if ($null -ne $runtime) {
            foreach ($nodeName in @('appDomainManagerAssembly', 'appDomainManagerType', 'loadFromRemoteSources')) {
                $nodes = @($runtime.SelectNodes($nodeName))
                foreach ($n in $nodes) {
                    $null = $n.ParentNode.RemoveChild($n)
                    Write-Host "[uninstall] removed <$nodeName> from config"
                }
            }
            $switch = $runtime.SelectSingleNode('AppContextSwitchOverrides')
            if ($null -ne $switch) {
                $owned = @('Switch.System.IO.UseLegacyPathHandling', 'Switch.System.IO.BlockLongPaths')
                $kept = New-Object System.Collections.Generic.List[string]
                foreach ($pair in ([string]$switch.GetAttribute('value') -split ';')) {
                    $pair = $pair.Trim()
                    if (-not $pair) { continue }
                    $name = $pair
                    $eq = $name.IndexOf('=')
                    if ($eq -ge 0) { $name = $name.Substring(0, $eq).Trim() }
                    $isOwned = $false
                    foreach ($o in $owned) {
                        if ([string]::Equals($name, $o, [System.StringComparison]::OrdinalIgnoreCase)) { $isOwned = $true; break }
                    }
                    if (-not $isOwned) { $kept.Add($pair) }
                }
                if ($kept.Count -eq 0) {
                    $null = $switch.ParentNode.RemoveChild($switch)
                    Write-Host '[uninstall] removed <AppContextSwitchOverrides>'
                }
                elseif ($kept.Count -lt ($switch.GetAttribute('value') -split ';' | Where-Object { $_.Trim() }).Count) {
                    $switch.SetAttribute('value', ($kept -join ';'))
                    Write-Host '[uninstall] trimmed <AppContextSwitchOverrides>'
                }
            }
            $runtimeElements = @($runtime.ChildNodes | Where-Object { $_.NodeType -eq 'Element' })
            if ($runtimeElements.Count -eq 0) {
                $null = $runtime.ParentNode.RemoveChild($runtime)
                Write-Host '[uninstall] removed empty <runtime>'
            }
        }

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
            $settings = New-Object System.Xml.XmlWriterSettings
            $settings.Indent = $true
            $settings.IndentChars = '  '
            $settings.Encoding = New-Object System.Text.UTF8Encoding($false)
            $settings.NewLineChars = "`r`n"
            $writer = [System.Xml.XmlWriter]::Create($ec, $settings)
            try { $xml.Save($writer) } finally { $writer.Dispose() }
            Write-Host '[uninstall] kept Plain Craft Launcher 2.exe.config (contains other settings)'
        }
    }
    catch {
        Write-Host "[uninstall] WARN: could not clean exe.config ($($_.Exception.Message)); delete it manually if PCL was not configured before."
    }
}

Write-Host ''
Write-Host '[uninstall] 完成：已恢复到安装前状态（仅保留 PCL 本体、.minecraft 与 PCL 原有数据）。'
