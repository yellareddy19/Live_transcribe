# Build Lockline Live: PyInstaller folder, then the Inno Setup installer.
#   powershell -ExecutionPolicy Bypass -File build\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Missing .venv - create it and install requirements.txt + requirements-build.txt first." }

Write-Host "== 1/2 PyInstaller -> %LOCALAPPDATA%\LocklineBuild\dist\Lockline Live\LocklineLive.exe"
# Build outside OneDrive (it locks files while syncing); only Setup.exe lands in dist\
$out = Join-Path $env:LOCALAPPDATA "LocklineBuild"
$app = Join-Path $out "dist\Lockline Live"
& $py -m PyInstaller --noconfirm --clean --distpath (Join-Path $out "dist") --workpath (Join-Path $out "work") build\lockline.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "== 2/2 Inno Setup -> dist\LocklineLive-Setup.exe"
$iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
foreach ($p in @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
                 "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
                 "$env:ProgramFiles\Inno Setup 6\ISCC.exe")) {
    if (-not $iscc -and (Test-Path $p)) { $iscc = $p }
}
if (-not $iscc) {
    Write-Warning "Inno Setup not found (winget install JRSoftware.InnoSetup). The app folder is ready in $app"
    exit 0
}
New-Item -ItemType Directory -Force (Join-Path $root "dist") | Out-Null
& $iscc "/DSrcDir=$app" "/O$(Join-Path $root 'dist')" build\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Write-Host "Done: dist\LocklineLive-Setup.exe"
