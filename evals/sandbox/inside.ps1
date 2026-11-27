# M6 B.4: the live run, inside Windows Sandbox. Started by triage.wsb at logon.
#
# The Sandbox has no network. Everything comes from the read-only stage at
# C:\stage (staged on the host by stage.ps1), and the only folder it writes on
# the host is C:\out. Steps, for each seed:
#   1. copy the stage to C:\w inside the Sandbox (its disk is thrown away after)
#   2. uv sync --offline --frozen, then check Windows OCR is available
#   3. start a fresh Ollama on 127.0.0.1:11434 and check the model's digest;
#      any other digest stops the run before the model is asked anything
#   4. build a fresh fixture, then model (scan, plan, approve, apply), undo, score
#   5. copy the transcript, the scorecard and the store to C:\out\s<seed>

param(
    [int[]]$Seeds = @(1729)
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$ExpectedDigest = 'd8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04'
$Model = 'qwen3.5:4b'
$Endpoint = 'http://127.0.0.1:11434'
$StageDir = 'C:\stage'
$Work = 'C:\w'
$OutDir = 'C:\out'

Start-Transcript -LiteralPath (Join-Path $OutDir 'transcript.txt') | Out-Null

Write-Host "sandbox  : $env:COMPUTERNAME as $env:USERNAME, $(Get-Date -Format o)"
Write-Host "commit   : $((Get-Content -LiteralPath "$StageDir\repo-commit.txt" -Raw).Trim())"
$os = Get-CimInstance Win32_OperatingSystem
Write-Host "memory   : $([int]($os.TotalVisibleMemorySize/1KB)) MB total, $([int]($os.FreePhysicalMemory/1KB)) MB free"

# --- 1. a writable copy of the stage ---------------------------------------
Write-Host "copying the stage to $Work ..."
. (Join-Path $PSScriptRoot 'copy-stage.ps1')
New-Item -ItemType Directory -Path $Work | Out-Null
foreach ($part in 'repo', 'uv', 'ollama', 'python', 'uvcache', 'models') {
    Copy-StageTree (Join-Path $StageDir $part) (Join-Path $Work $part)
}

# --- 2. the Python environment, offline ------------------------------------
$env:UV_OFFLINE = '1'
$env:UV_PYTHON_DOWNLOADS = 'never'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Work 'python'
$env:UV_CACHE_DIR = Join-Path $Work 'uvcache'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $Work 'venv'
$uv = Join-Path $Work 'uv\uv.exe'
$repo = Join-Path $Work 'repo'
& $uv --no-config sync --offline --frozen --project $repo
if ($LASTEXITCODE -ne 0) { throw "uv sync --offline --frozen failed" }
$py = Join-Path $Work 'venv\Scripts\python.exe'
Set-Location -LiteralPath $repo

# --- 2b. Windows OCR's en-US pack (D48) ------------------------------------
# The Sandbox's own C:\Windows\OCR is empty and belongs to TrustedInstaller.
# Inside this disposable Sandbox only, take it over and add the staged pack.
$OcrDir = 'C:\Windows\OCR'
$ocrPack = Join-Path $StageDir 'ocr\en-us\MsOcrRes.orp'
takeown /f $OcrDir /r /d y | Out-Null
if ($LASTEXITCODE -ne 0) { throw "could not take ownership of $OcrDir inside the Sandbox" }
icacls $OcrDir /grant '*S-1-5-32-544:(OI)(CI)F' /t | Out-Null
if ($LASTEXITCODE -ne 0) { throw "could not grant Administrators access to $OcrDir inside the Sandbox" }
New-Item -ItemType Directory -Path (Join-Path $OcrDir 'en-us') | Out-Null
[System.IO.File]::Copy($ocrPack, (Join-Path $OcrDir 'en-us\MsOcrRes.orp'), $false)
Write-Host "ocr pack : en-us sha256 $((Get-FileHash -LiteralPath (Join-Path $OcrDir 'en-us\MsOcrRes.orp') -Algorithm SHA256).Hash.ToLowerInvariant())"

$ocr = & $py -c "from engine import ocr; print(ocr.available())"
Write-Host "ocr      : available = $ocr"
if ($ocr -ne 'True') { throw "Windows OCR is not available in the Sandbox; the run would not test B.1" }

# The fixture root must sit under the system temp folder and be short (the
# builder refuses a root over 72 characters), as on the host.
$env:TEMP = 'C:\Windows\Temp'
$env:TMP = 'C:\Windows\Temp'

# --- 3 to 5, once per seed, each with a fresh Ollama server -----------------
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path $Work 'models'
$ollama = Join-Path $Work 'ollama\ollama.exe'
$ollamaVersion = (& $ollama --version 2>&1 | Out-String).Trim()
Write-Host "ollama   : $ollamaVersion"

function Start-Ollama([string]$LogDir) {
    $server = Start-Process -FilePath $ollama -ArgumentList 'serve' -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir 'ollama-out.txt') `
        -RedirectStandardError (Join-Path $LogDir 'ollama-err.txt')
    for ($i = 0; $i -lt 60; $i++) {
        try { Invoke-RestMethod -Uri "$Endpoint/api/version" -TimeoutSec 2 | Out-Null; return $server }
        catch { Start-Sleep -Seconds 1 }
    }
    throw "Ollama did not answer on $Endpoint within 60 s"
}

function Assert-ModelDigest {
    $tags = Invoke-RestMethod -Uri "$Endpoint/api/tags" -TimeoutSec 10
    $entry = $tags.models | Where-Object { $_.name -eq $Model }
    $digest = if ($entry) { $entry.digest } else { '(not found)' }
    Write-Host "digest   : $Model $digest"
    if ($digest -ne $ExpectedDigest) {
        throw "the model's digest is $digest, not $ExpectedDigest. Stopping before any run."
    }
}

$codes = @()
foreach ($seed in $Seeds) {
    $seedOut = Join-Path $OutDir "s$seed"
    New-Item -ItemType Directory -Path $seedOut | Out-Null
    $area = "C:\Windows\Temp\sb\s$seed"
    New-Item -ItemType Directory -Path $area | Out-Null
    $root = "$area\root"
    $data = "$area\data"

    $server = Start-Ollama $seedOut
    try {
        Assert-ModelDigest

        Write-Host "=== seed ${seed}: build"
        & $py -m evals.cli build --out $root --seed $seed 2>&1 | Tee-Object -FilePath (Join-Path $seedOut 'build.txt')
        if ($LASTEXITCODE -ne 0) { throw "build failed for seed $seed" }

        Write-Host "=== seed ${seed}: model (scan, classify, validate, approve, apply)"
        & $py -m evals.cli model --data $data --root $root --run run-1 2>&1 | Tee-Object -FilePath (Join-Path $seedOut 'model.txt')
        $modelCode = $LASTEXITCODE
    } finally {
        Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
        Get-Process -Name 'llama-server', 'ollama*' -ErrorAction SilentlyContinue | Stop-Process -ErrorAction SilentlyContinue
    }

    Write-Host "=== seed ${seed}: undo"
    & $py -m evals.cli undo --data $data --root $root --run run-1 2>&1 | Tee-Object -FilePath (Join-Path $seedOut 'undo.txt')
    $undoCode = $LASTEXITCODE

    Write-Host "=== seed ${seed}: score"
    & $py -m evals.cli score --key "${root}__answer_key.json" --mode model --data $data --root $root --run run-1 --plan run-1-plan 2>&1 |
        Tee-Object -FilePath (Join-Path $seedOut 'scorecard.txt')
    $scoreCode = $LASTEXITCODE

    Copy-Item -LiteralPath $data -Destination (Join-Path $seedOut 'data') -Recurse
    $line = "seed $seed : model exit $modelCode, undo exit $undoCode, score exit $scoreCode"
    Set-Content -LiteralPath (Join-Path $seedOut 'exit-codes.txt') -Value $line -Encoding ascii
    $codes += $line
}

Write-Host ""
$codes | ForEach-Object { Write-Host $_ }
Write-Host "done. The results are in C:\TriageSandbox\out on the host. Close the Sandbox to discard it."
Stop-Transcript | Out-Null
