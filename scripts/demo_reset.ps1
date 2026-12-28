$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (Test-Path "demo_v2") {
    Remove-Item -Recurse -Force "demo_v2"
    Write-Host "Removed demo_v2."
}
& (Join-Path $Root "scripts\demo_setup.ps1")
