# M9: stage the installer acceptance run in Windows Sandbox (docs/sandbox-run.md).
#
# Run from the repository root, in an ordinary (not admin) PowerShell, after
# packaging/build_installer.py:
#   powershell -NoProfile -ExecutionPolicy Bypass -File evals\sandbox\stage-installer.ps1
#
# What it puts in C:\TriageSandbox\install-stage:
#   installer\    the newest build\installer-*\*.exe (or -Installer <path>),
#                 with installer-sha256.txt
#   fixture\      a fresh fixture (evals.cli build, seed 1729), which the
#                 Sandbox copies into its own, disposable Downloads folder
#   repo\evals\sandbox\  this kit's scripts
# and an empty C:\TriageSandbox\install-out, the one folder the Sandbox may write.
#
# It needs no network. It never deletes, never moves and never overwrites: it
# refuses a stage or out folder that is not empty. Nothing here installs or
# runs the app on this PC: a release build works on the real Downloads folder.

param(
    [string]$Stage = 'C:\TriageSandbox\install-stage',
    [string]$Out = 'C:\TriageSandbox\install-out',
    [string]$Installer = '',
    [int]$Seed = 1729
)

$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Assert-EmptyFolder([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        $first = Get-ChildItem -LiteralPath $Path -Force | Select-Object -First 1
        if ($null -ne $first) { throw "refusing: $Path is not empty. Nothing was changed." }
    } else {
        New-Item -ItemType Directory -Path $Path | Out-Null
    }
}

if ($Installer -eq '') {
    $newest = Get-ChildItem -Path (Join-Path $Repo 'build') -Filter 'installer-*' -Directory |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($null -eq $newest) { throw 'no build\installer-* folder; run packaging/build_installer.py first' }
    $exe = Get-ChildItem -LiteralPath $newest.FullName -Filter '*.exe' | Select-Object -First 1
    if ($null -eq $exe) { throw "no installer in $($newest.FullName)" }
    $Installer = $exe.FullName
}

Assert-EmptyFolder $Stage
Assert-EmptyFolder $Out

New-Item -ItemType Directory -Path (Join-Path $Stage 'installer') | Out-Null
$copied = Join-Path $Stage "installer\$(Split-Path $Installer -Leaf)"
Copy-Item -LiteralPath $Installer -Destination $copied
$hash = (Get-FileHash -LiteralPath $copied -Algorithm SHA256).Hash.ToLower()
Set-Content -LiteralPath (Join-Path $Stage 'installer\installer-sha256.txt') -Value $hash -Encoding ascii
Write-Host "installer $copied"
Write-Host "sha256 $hash"

Push-Location $Repo
try {
    & uv run --offline python -m evals.cli build --out (Join-Path $Stage 'fixture') --seed $Seed
    if ($LASTEXITCODE -ne 0) { throw 'the fixture build failed' }
} finally {
    Pop-Location
}

$kit = Join-Path $Stage 'repo\evals\sandbox'
New-Item -ItemType Directory -Path $kit | Out-Null
foreach ($name in 'copy-stage.ps1', 'inside-installer.ps1', 'inside-installer-auto.ps1') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $kit $name)
}
Set-Content -LiteralPath (Join-Path $Stage 'seed.txt') -Value $Seed -Encoding ascii
Write-Host "staged in $Stage; open evals\sandbox\installer.wsb"
