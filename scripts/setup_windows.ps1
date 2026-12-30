<#
.SYNOPSIS
  Windows 10/11 Bootstrapper for Handheld Theme Studio.
  Installs Python packages (pillow, numpy), FFmpeg, Node.js, yt-dlp.exe,
  at9.exe (Slyfalco/at9codec), and checks/builds kame-tools.exe & brstm_converter.exe.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$BinDir = Join-Path $Root "bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

Write-Host "=== Handheld Theme Studio — Windows Setup ===" -ForegroundColor Cyan

# 1. Python deps
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) {
  & py -3 -m pip install --upgrade -r (Join-Path $Root "requirements.txt")
} else {
  $python = Get-Command python -ErrorAction SilentlyContinue
  if (-not $python) {
    Write-Host "Installing Python 3 via winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  }
  & python -m pip install --upgrade -r (Join-Path $Root "requirements.txt")
}

# 2. FFmpeg & Node.js via winget (required on Windows for video/audio & YouTube yt-dlp)
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "Installing FFmpeg via winget..." -ForegroundColor Yellow
  winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Host "Installing Node.js LTS via winget (optional, for YouTube downloads)..." -ForegroundColor Yellow
  winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
}

# 3. Portable yt-dlp.exe -> bin\yt-dlp.exe
$ytdlpDst = Join-Path $BinDir "yt-dlp.exe"
if (-not (Test-Path $ytdlpDst)) {
  Write-Host "Downloading yt-dlp.exe..." -ForegroundColor Yellow
  Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile $ytdlpDst
}

# 4. Official Slyfalco/at9codec Windows build -> bin\at9.exe
$at9Dst = Join-Path $BinDir "at9.exe"
if (-not (Test-Path $at9Dst)) {
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
  $zipUrl = "https://github.com/Slyfalco/at9codec/releases/latest/download/at9codec-windows-$arch.zip"
  $tmpZip = Join-Path $env:TEMP "at9codec-win.zip"
  $tmpDir = Join-Path $env:TEMP "at9codec-win-extract"
  Write-Host "Downloading at9codec ($arch)..." -ForegroundColor Yellow
  Invoke-WebRequest -Uri $zipUrl -OutFile $tmpZip
  if (Test-Path $tmpDir) { Remove-Item -Recurse -Force $tmpDir }
  Expand-Archive -Path $tmpZip -DestinationPath $tmpDir -Force
  Get-ChildItem -Path $tmpDir -Recurse -Include "at9.exe","*.dll","LICENSE*" | Copy-Item -Destination $BinDir -Force
  Remove-Item -Force $tmpZip
  Remove-Item -Recurse -Force $tmpDir
}

# 5. Check 3DS tools (kame-tools.exe & brstm_converter.exe)
$kameDst = Join-Path $BinDir "kame-tools.exe"
$brstmDst = Join-Path $BinDir "brstm_converter.exe"

if (-not (Test-Path $brstmDst)) {
  $gpp = Get-Command g++ -ErrorAction SilentlyContinue
  if ($gpp) {
    Write-Host "Building brstm_converter.exe from OpenRevolution source..." -ForegroundColor Yellow
    $srcZip = Join-Path $env:TEMP "openrev.zip"
    $srcDir = Join-Path $env:TEMP "openrev-src"
    Invoke-WebRequest -Uri "https://github.com/ic-scm/OpenRevolution/archive/refs/heads/master.zip" -OutFile $srcZip
    if (Test-Path $srcDir) { Remove-Item -Recurse -Force $srcDir }
    Expand-Archive -Path $srcZip -DestinationPath $srcDir -Force
    $repo = Get-ChildItem $srcDir -Directory | Select-Object -First 1
    Push-Location (Join-Path $repo.FullName "src/converter")
    & g++ -O2 -std=c++17 main.cpp -I../../include -o $brstmDst
    Pop-Location
  } else {
    Write-Host "[MANUAL] Place brstm_converter.exe in $BinDir (build from https://github.com/ic-scm/OpenRevolution or install MSYS2 g++ and re-run)." -ForegroundColor Magenta
  }
}

if (-not (Test-Path $kameDst)) {
  Write-Host "[MANUAL] Place kame-tools.exe in $BinDir (from https://gitlab.com/beelzy/kame-tools or Kame Editor Windows bundle)." -ForegroundColor Magenta
}

Write-Host "`n=== Setup complete! Double-click 'Launch Handheld Theme Studio.vbs' to start. ===" -ForegroundColor Green
