# M6 B.4: stage everything the Windows Sandbox run needs, on the host.
#
# Run from the repository root, in an ordinary (not admin) PowerShell:
#   powershell -NoProfile -ExecutionPolicy Bypass -File evals\sandbox\stage.ps1
#
# What it puts in C:\TriageSandbox\stage (plan Step 7, D40 (2)):
#   repo\      a git archive of one commit of this repository
#   uv\        uv 0.13.5, downloaded from its GitHub release, sha256 checked
#   ollama\    Ollama 0.40.14 for Windows, from its GitHub release, sha256 checked
#   python\    a uv-managed CPython 3.12, downloaded by the staged uv
#   uvcache\   the locked wheels, so the Sandbox can run uv sync --offline --frozen
#   models\    the qwen3.5:4b manifest and the blobs it names, COPIED from
#              %USERPROFILE%\.ollama\models. That is the only thing read from the
#              profile, and copied-from-profile.txt lists every file.
# and an empty C:\TriageSandbox\out, the one folder the Sandbox may write.
#
# The script never deletes, never moves and never overwrites: it refuses a stage
# or out folder that is not empty, and copies with Copy-Item without -Force.
# The stage is left in place for the owner to remove (D40 (2)).

param(
    [string]$Stage = 'C:\TriageSandbox\stage',
    [string]$Out = 'C:\TriageSandbox\out',
    [string]$Commit = 'HEAD'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow with the bar on

$UvVersion = '0.13.5'
$OllamaVersion = '0.40.14'
$PythonVersion = '3.12'
$Model = 'qwen3.5:4b'
$ManifestRel = 'manifests\registry.ollama.ai\library\qwen3.5\4b'
$ProfileModels = "$env:USERPROFILE\.ollama\models"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Assert-EmptyFolder([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        $first = Get-ChildItem -LiteralPath $Path | Select-Object -First 1
        if ($null -ne $first) {
            Write-Host "refusing: $Path is not empty. Nothing was changed. Remove it yourself, or pass another -Stage / -Out."
            exit 2
        }
    } else {
        New-Item -ItemType Directory -Path $Path | Out-Null
    }
}

function Get-Sha256([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-Verified([string]$Url, [string]$Dest, [string]$Expected) {
    Write-Host "download $Url"
    Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing
    $actual = Get-Sha256 $Dest
    if ($actual -ne $Expected.ToLowerInvariant()) {
        throw "sha256 mismatch for $Url`n  expected $Expected`n  got      $actual"
    }
    Write-Host "  sha256 ok $actual"
}

Assert-EmptyFolder $Stage
Assert-EmptyFolder $Out
$downloads = Join-Path $Stage 'downloads'
New-Item -ItemType Directory -Path $downloads | Out-Null

# --- 1. the repository, one commit -----------------------------------------
$sha = (git -C $Repo rev-parse $Commit).Trim()
$repoZip = Join-Path $downloads 'repo.zip'
git -C $Repo archive --format=zip -o $repoZip $sha
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
Expand-Archive -LiteralPath $repoZip -DestinationPath (Join-Path $Stage 'repo')
Set-Content -LiteralPath (Join-Path $Stage 'repo-commit.txt') -Value $sha -Encoding ascii
Write-Host "repo     : $sha"

# --- 2. uv, from its GitHub release ----------------------------------------
$uvBase = "https://github.com/astral-sh/uv/releases/download/$UvVersion"
$uvZip = Join-Path $downloads 'uv-x86_64-pc-windows-msvc.zip'
$uvSumFile = Join-Path $downloads 'uv-x86_64-pc-windows-msvc.zip.sha256'
Invoke-WebRequest -Uri "$uvBase/uv-x86_64-pc-windows-msvc.zip.sha256" -OutFile $uvSumFile -UseBasicParsing
$uvExpected = ((Get-Content -LiteralPath $uvSumFile -Raw).Trim() -split '\s+')[0]
Get-Verified "$uvBase/uv-x86_64-pc-windows-msvc.zip" $uvZip $uvExpected
Expand-Archive -LiteralPath $uvZip -DestinationPath (Join-Path $Stage 'uv')
$uv = Join-Path $Stage 'uv\uv.exe'
if (-not (Test-Path -LiteralPath $uv)) { throw "uv.exe not found in the uv archive" }

# --- 3. Ollama, from its GitHub release --------------------------------------
$olBase = "https://github.com/ollama/ollama/releases/download/v$OllamaVersion"
$olSums = Join-Path $downloads 'sha256sum.txt'
Invoke-WebRequest -Uri "$olBase/sha256sum.txt" -OutFile $olSums -UseBasicParsing
$olLine = Get-Content -LiteralPath $olSums | Where-Object { $_ -match '\s\*?(\./)?ollama-windows-amd64\.zip$' }
if (@($olLine).Count -ne 1) { throw "ollama-windows-amd64.zip is not listed once in sha256sum.txt" }
$olExpected = ($olLine -split '\s+')[0]
$olZip = Join-Path $downloads 'ollama-windows-amd64.zip'
Get-Verified "$olBase/ollama-windows-amd64.zip" $olZip $olExpected
Expand-Archive -LiteralPath $olZip -DestinationPath (Join-Path $Stage 'ollama')
if (-not (Test-Path -LiteralPath (Join-Path $Stage 'ollama\ollama.exe'))) { throw "ollama.exe not found in the Ollama archive" }

# --- 4. Python 3.12 and the locked wheels, through the staged uv -------------
# Every uv location points into the stage, --no-config ignores any uv.toml in
# the profile, and only-managed stops uv from using a Python installed there.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Stage 'python'
$env:UV_CACHE_DIR = Join-Path $Stage 'uvcache'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $Stage 'host-check-venv'
& $uv --no-config python install $PythonVersion
if ($LASTEXITCODE -ne 0) { throw "uv python install failed" }
& $uv --no-config sync --frozen --project (Join-Path $Stage 'repo')
if ($LASTEXITCODE -ne 0) { throw "uv sync --frozen failed" }

# --- 5. the model: the manifest and the blobs it names, copied --------------
$srcManifest = Join-Path $ProfileModels $ManifestRel
$manifest = Get-Content -LiteralPath $srcManifest -Raw | ConvertFrom-Json
$digests = @($manifest.config.digest) + @($manifest.layers | ForEach-Object { $_.digest })

$stageModels = Join-Path $Stage 'models'
$dstManifest = Join-Path $stageModels $ManifestRel
New-Item -ItemType Directory -Path (Split-Path -Parent $dstManifest) | Out-Null
New-Item -ItemType Directory -Path (Join-Path $stageModels 'blobs') | Out-Null

$copied = @()
$manifestBefore = Get-Sha256 $srcManifest
Copy-Item -LiteralPath $srcManifest -Destination $dstManifest
$copied += [pscustomobject]@{ Source = $srcManifest; Dest = $dstManifest; Expected = $manifestBefore }

foreach ($digest in $digests) {
    if ($digest -notmatch '^sha256:[0-9a-f]{64}$') { throw "unexpected digest in the manifest: $digest" }
    $blobName = $digest -replace ':', '-'
    $src = Join-Path $ProfileModels "blobs\$blobName"
    $dst = Join-Path $stageModels "blobs\$blobName"
    Write-Host "copy     : $blobName"
    Copy-Item -LiteralPath $src -Destination $dst
    $copied += [pscustomobject]@{ Source = $src; Dest = $dst; Expected = $digest.Substring(7) }
}

# Afterwards: every source is still there with its sha256, and every copy matches.
$log = @("# Files copied from %USERPROFILE% into the stage (D40 (2)). Copied; the sources were left as they were.",
         "# source | stage copy | bytes | sha256 | source still present and unchanged")
foreach ($item in $copied) {
    $srcHash = Get-Sha256 $item.Source
    $dstHash = Get-Sha256 $item.Dest
    if ($srcHash -ne $item.Expected) { throw "the source changed or is missing: $($item.Source)" }
    if ($dstHash -ne $item.Expected) { throw "the copy does not match its source: $($item.Dest)" }
    $bytes = (Get-Item -LiteralPath $item.Source).Length
    $log += "$($item.Source) | $($item.Dest) | $bytes | $srcHash | yes"
}
Set-Content -LiteralPath (Join-Path $Stage 'copied-from-profile.txt') -Value $log -Encoding utf8

# Ollama reports the registry digest in /api/tags only when the model's
# manifests-v2 entry exists; without it, it reports the local manifest file's
# hash, and inside.ps1 stops at the digest check. That entry is byte for byte
# the manifest's manifest.list.v2+json layer, which is staged and checked
# above, so it is rebuilt from the stage: nothing more is read from the profile.
$listLayers = @($manifest.layers | Where-Object { $_.mediaType -eq 'application/vnd.ollama.manifest.list.v2+json' })
if ($listLayers.Count -ne 1) { throw "the manifest does not name exactly one manifest.list.v2+json layer" }
$listBlob = Join-Path $stageModels ("blobs\" + ($listLayers[0].digest -replace ':', '-'))
$v2Entry = Join-Path $stageModels 'manifests-v2\ollama.com\library\qwen3.5\4b'
New-Item -ItemType Directory -Path (Split-Path -Parent $v2Entry) | Out-Null
Copy-Item -LiteralPath $listBlob -Destination $v2Entry
if ((Get-Sha256 $v2Entry) -ne $listLayers[0].digest.Substring(7)) { throw "the manifests-v2 entry does not match its blob" }

# --- 6. Windows OCR's en-US language pack (D48), copied ----------------------
# Windows Sandbox ships with an empty C:\Windows\OCR and cannot add the OCR
# language feature offline. This one Microsoft file is the only thing read
# from C:\Windows; inside.ps1 installs it into the Sandbox's own folder.
$ocrSrc = 'C:\Windows\OCR\en-us\MsOcrRes.orp'
$ocrDst = Join-Path $Stage 'ocr\en-us\MsOcrRes.orp'
New-Item -ItemType Directory -Path (Split-Path -Parent $ocrDst) | Out-Null
$ocrBefore = Get-Sha256 $ocrSrc
Copy-Item -LiteralPath $ocrSrc -Destination $ocrDst
if ((Get-Sha256 $ocrSrc) -ne $ocrBefore) { throw "the source changed or is missing: $ocrSrc" }
if ((Get-Sha256 $ocrDst) -ne $ocrBefore) { throw "the copy does not match its source: $ocrDst" }
Set-Content -LiteralPath (Join-Path $Stage 'copied-from-windows.txt') -Encoding utf8 -Value @(
    "# Files copied from C:\Windows into the stage (D48). Copied; the source was left as it was.",
    "# source | stage copy | bytes | sha256 | source still present and unchanged",
    "$ocrSrc | $ocrDst | $((Get-Item -LiteralPath $ocrSrc).Length) | $ocrBefore | yes"
)
Write-Host "ocr pack : en-us sha256 $ocrBefore"

$summary = @(
    "staged   : $(Get-Date -Format o)",
    "commit   : $sha",
    "uv       : $UvVersion  sha256 $uvExpected",
    "ollama   : $OllamaVersion  sha256 $olExpected",
    "python   : $PythonVersion (uv-managed, in python\)",
    "model    : $Model  ($($digests.Count) blobs and the manifest, see copied-from-profile.txt)",
    "ocr pack : en-us  sha256 $ocrBefore  (see copied-from-windows.txt)"
)
Set-Content -LiteralPath (Join-Path $Stage 'STAGED.txt') -Value $summary -Encoding utf8
$summary | ForEach-Object { Write-Host $_ }
Write-Host "done. Next: open evals\sandbox\triage.wsb (docs/sandbox-run.md)."
