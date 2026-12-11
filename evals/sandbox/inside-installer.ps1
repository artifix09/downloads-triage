# M9: the installer acceptance run, inside Windows Sandbox (docs/sandbox-run.md).
# Started at logon by installer.wsb. A person does the clicking; this script
# fills the Sandbox's own, disposable Downloads with the fixture and records
# the folder at each step into C:\out.
#
# The Sandbox has no network, so Ollama is absent: the app runs on rules only,
# and Settings shows the first-run check's "Ollama is not installed" text.

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'copy-stage.ps1')

$Stage = 'C:\stage'
$OutDir = 'C:\out'
$Downloads = Join-Path $env:USERPROFILE 'Downloads'
Start-Transcript -Path (Join-Path $OutDir 'transcript.txt') | Out-Null

function Save-Listing([string]$Name) {
    $file = Join-Path $OutDir "$Name.txt"
    Get-ChildItem -LiteralPath $Downloads -Recurse -Force |
        ForEach-Object { $_.FullName.Substring($Downloads.Length) } |
        Sort-Object | Set-Content -LiteralPath $file -Encoding utf8
    Write-Host "saved $file ($((Get-Content -LiteralPath $file).Count) entries)"
}

function Wait-Person([string]$Step) {
    Write-Host ''
    Write-Host "NEXT: $Step"
    Read-Host 'Press Enter when done' | Out-Null
}

$expected = (Get-Content -LiteralPath "$Stage\installer\installer-sha256.txt").Trim()
$exe = Get-ChildItem -LiteralPath "$Stage\installer" -Filter '*.exe' | Select-Object -First 1
$actual = (Get-FileHash -LiteralPath $exe.FullName -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { throw "installer hash $actual is not the staged $expected" }
Write-Host "installer $($exe.Name) sha256 $actual"

if (-not (Test-Path -LiteralPath $Downloads)) { New-Item -ItemType Directory -Path $Downloads | Out-Null }
if ($null -ne (Get-ChildItem -LiteralPath $Downloads -Force | Select-Object -First 1)) {
    throw "refusing: $Downloads is not empty"
}
foreach ($entry in [System.IO.DirectoryInfo]::new("$Stage\fixture").EnumerateFileSystemInfos()) {
    $target = Join-Path $Downloads $entry.Name
    if ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        Write-Host "skipped link: $($entry.FullName)"
    } elseif ($entry -is [System.IO.DirectoryInfo]) {
        Copy-StageTree $entry.FullName $target
    } else {
        [System.IO.File]::Copy($entry.FullName, $target, $false)
    }
}
Save-Listing '1-before'

Write-Host 'Starting the installer. Note whether Windows asks for administrator rights (it should not).'
Start-Process -FilePath $exe.FullName -Wait
Wait-Person 'In the app: open Settings and note the local model text. Then Home, "Tidy my Downloads", check the plan, approve.'
Save-Listing '2-after-tidy'
Wait-Person 'In the app: History, open the tidy-up, note the "You kept X of Y" line, then "Undo this tidy-up".'
Save-Listing '3-after-undo'
Wait-Person 'In the app: tidy and approve once more, so some files are in quarantine. Close the app.'
Save-Listing '4-after-second-tidy'
Wait-Person 'Uninstall: Settings > Apps > Installed apps > Downloads Triage > Uninstall. Answer YES to putting quarantined files back.'
Save-Listing '5-after-uninstall'

$data = Join-Path $env:LOCALAPPDATA 'Triage'
if (Test-Path -LiteralPath $data) {
    Copy-StageTree $data (Join-Path $OutDir 'data')
}
Write-Host 'Done. Write down what you saw in C:\out\notes.txt, then close the Sandbox.'
Stop-Transcript | Out-Null
