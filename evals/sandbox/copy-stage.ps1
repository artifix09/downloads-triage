# M6 B.4: copy one part of the read-only stage into the Sandbox's own disk,
# without following links. Loaded by inside.ps1.
#
# Why: uv leaves a link in python\ (cpython-3.12-windows-x86_64-none) whose
# target is the host's absolute path C:\TriageSandbox\stage\python\... . Inside
# the Sandbox the stage is C:\stage, so that target does not exist, and a
# recursive Copy-Item followed the link and stopped the first run (2026-11-27).
# A link is never followed: it is named on the console and left out. uv finds
# its Python by the real folder beside it.
#
# It never deletes, never moves and never overwrites: the destination must not
# exist yet, and every file is copied with overwrite set to false.

function Copy-StageTree([string]$Source, [string]$Destination) {
    if (Test-Path -LiteralPath $Destination) {
        throw "refusing: $Destination already exists. Nothing was copied into it."
    }
    New-Item -ItemType Directory -Path $Destination | Out-Null
    $folder = [System.IO.DirectoryInfo]::new($Source)
    foreach ($entry in $folder.EnumerateFileSystemInfos()) {
        $target = Join-Path $Destination $entry.Name
        if ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Write-Host "skipped link: $($entry.FullName)"
            continue
        }
        if ($entry -is [System.IO.DirectoryInfo]) {
            Copy-StageTree $entry.FullName $target
        } else {
            [System.IO.File]::Copy($entry.FullName, $target, $false)
        }
    }
}
