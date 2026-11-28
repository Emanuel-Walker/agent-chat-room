# Agent Chat Room setup for Windows. It runs the Linux setup inside WSL2.
# Usage (PowerShell, from the repo folder):  .\scripts\bootstrap.ps1 [-Start]
param([switch]$Start)
$ErrorActionPreference = "Stop"

if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
  Write-Host "WSL2 is not installed. Open PowerShell as Administrator and run:  wsl --install"
  Write-Host "Restart your PC, open Ubuntu once to create a user, then run this script again."
  exit 1
}
$repo = (Resolve-Path "$PSScriptRoot\..").Path
$wslPath = (wsl.exe wslpath -a "$repo").Trim()
$flag = if ($Start) { "--start" } else { "" }
Write-Host "Running setup inside WSL at $wslPath"
wsl.exe bash -lc "cd '$wslPath' && ./scripts/bootstrap.sh $flag"
