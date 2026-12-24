#requires -Version 5.1
<#
Builds the PCL-Harmony loader and the CoordTracker plugin, then refreshes dist\.
Requires .NET SDK 8+ (this machine: C:\dotnet-sdk).
#>
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot

$dotnet = 'dotnet'
$candidate = 'C:\dotnet-sdk\dotnet.exe'
if (Test-Path $candidate) { $dotnet = $candidate }

Write-Host "[build] using $dotnet"
& $dotnet build (Join-Path $Root 'loader\src\loader\PclHarmony.csproj') -c Release --nologo -v:m
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $dotnet build (Join-Path $Root 'src\CoordTracker\CoordTracker.csproj') -c Release --nologo -v:m
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$dist = Join-Path $Root 'dist'
$distLoader = Join-Path $dist 'PclHarmony'
$distPlugins = Join-Path $dist 'plugins'
New-Item -ItemType Directory -Force -Path $distLoader, $distPlugins | Out-Null

Copy-Item (Join-Path $Root 'loader\src\loader\bin\Release\PclHarmony.dll') $dist -Force
Copy-Item (Join-Path $Root 'loader\src\loader\bin\Release\0Harmony.dll') $dist -Force
Copy-Item (Join-Path $Root 'loader\src\contract\bin\Release\PclHarmony.Contract.dll') $dist -Force
Copy-Item (Join-Path $Root 'loader\src\loader\bin\Release\PclHarmony.dll') $distLoader -Force
Copy-Item (Join-Path $Root 'loader\src\loader\bin\Release\0Harmony.dll') $distLoader -Force
Copy-Item (Join-Path $Root 'loader\src\contract\bin\Release\PclHarmony.Contract.dll') $distLoader -Force
Copy-Item (Join-Path $Root 'src\CoordTracker\bin\Release\CoordTracker.dll') $distPlugins -Force

Write-Host "[build] dist:"
Get-ChildItem $dist -Recurse -File | ForEach-Object { Write-Host ("  " + $_.FullName.Substring($dist.Length + 1) + "  " + $_.Length) }
