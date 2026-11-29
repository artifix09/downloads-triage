# M9: the installer acceptance run, inside Windows Sandbox, with no person at
# the keyboard (docs/sandbox-run.md, "M9: the installer run, unattended").
# Started at logon by installer-auto.wsb. Everything happens in the Sandbox's
# own session and on its own, disposable Downloads folder, filled with the
# fixture. Results go to C:\out; with -CloseWhenDone the Sandbox shuts itself
# down afterwards, so the host knows it is over when summary.txt appears.
#
# Steps, each recorded as PASS or FAIL in C:\out\summary.txt:
#   1. the installer asks for no elevation (its manifest says asInvoker), and a
#      silent install lands per user: under %LOCALAPPDATA%, an HKCU uninstall
#      key, no HKLM one;
#   2. the installed app starts, its window opens, and it starts the packaged
#      engine on %LOCALAPPDATA%\Triage with no dev root; closing the app stops
#      the engine (D62);
#   3. the installed engine, driven through its own API exactly as the app
#      drives it: tidy, approve, undo (the folder is as before), tidy again;
#   4. the real uninstaller, not silent, answered by UI Automation: it asks
#      the D71 question, Yes is pressed, and every quarantined file is back;
#      the program and its uninstall key are gone; the journal is kept.

param([switch]$CloseWhenDone, [switch]$SmartAppControlOff)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'copy-stage.ps1')

$Stage = 'C:\stage'
$OutDir = 'C:\out'
$Downloads = Join-Path $env:USERPROFILE 'Downloads'
$Data = Join-Path $env:LOCALAPPDATA 'Triage'
$Results = [System.Collections.Generic.List[string]]::new()
Start-Transcript -Path (Join-Path $OutDir 'transcript.txt') | Out-Null

function Check([string]$Name, [bool]$Passed, [string]$Detail = '') {
    $line = "{0} {1}{2}" -f ($(if ($Passed) { 'PASS' } else { 'FAIL' })), $Name, $(if ($Detail) { " ($Detail)" } else { '' })
    $Results.Add($line)
    Write-Host $line
}

function Get-Files {
    # Relative path and size of every file; links are listed by name only.
    Get-ChildItem -LiteralPath $Downloads -Recurse -Force -File -ErrorAction SilentlyContinue |
        ForEach-Object { "{0}`t{1}" -f $_.FullName.Substring($Downloads.Length + 1), $_.Length } |
        Sort-Object
}

function Save-Listing([string]$Name) {
    $files = @(Get-Files)
    $files | Set-Content -LiteralPath (Join-Path $OutDir "$Name.txt") -Encoding utf8
    Write-Host "listing $Name : $($files.Count) files"
    return , $files
}

function Get-UninstallKeys {
    $roots = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall',
             'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall',
             'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'
    foreach ($root in $roots) {
        if (-not (Test-Path $root)) { continue }
        Get-ChildItem $root | ForEach-Object {
            $p = Get-ItemProperty $_.PSPath
            if ($p.DisplayName -like 'Downloads Triage*') { [pscustomobject]@{ Root = $root; Props = $p } }
        }
    }
}

function Install-Silently([string]$Exe) {
    # A silent install that asked for elevation would wait for ever; ten
    # minutes covers the WebView2 install on a slow machine.
    $proc = Start-Process -FilePath $Exe -ArgumentList '/S' -PassThru
    if (-not $proc.WaitForExit(600000)) { throw 'the silent install did not finish in 10 minutes (an elevation prompt?)' }
    return $proc
}

function Get-WebView2 {
    # Where the WebView2 Runtime is registered: per user, per machine, or not.
    $id = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $where = @()
    foreach ($key in "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$id",
                     "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$id",
                     "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$id") {
        $pv = (Get-ItemProperty $key -ErrorAction SilentlyContinue).pv
        if ($pv -and $pv -ne '0.0.0.0') { $where += "$($key.Split('\')[0]) $pv" }
    }
    return ($where -join '; ')
}

# --- The engine, started the way the app starts it, and its API -------------
$script:Engine = $null
$script:Port = 0
$script:Token = ''

function Start-Engine([string]$Python) {
    $info = [System.Diagnostics.ProcessStartInfo]::new($Python)
    $info.Arguments = "-I -m engine.api.server --data `"$Data`" --watch-stdin"
    $info.WorkingDirectory = Split-Path $Python
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    # stderr is not redirected: unread, a full pipe would stall the engine.
    $script:Engine = [System.Diagnostics.Process]::Start($info)
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        $read = $script:Engine.StandardOutput.ReadLineAsync()
        if (-not $read.Wait(90000)) { break }
        $line = $read.Result
        if ($null -eq $line) { break }
        if ($line -match '^ready (\d+) (\S+)$') {
            $script:Port = [int]$Matches[1]; $script:Token = $Matches[2]
            # Keep reading stdout from here on, so it never fills up.
            $script:Engine.StandardOutput.ReadToEndAsync() | Out-Null
            return $true
        }
    }
    return $false
}

function Api([string]$Method, [string]$Path, $Body = $null) {
    $request = @{ Method = $Method; Uri = "http://127.0.0.1:$($script:Port)$Path"; UseBasicParsing = $true
               Headers = @{ Authorization = "Bearer $($script:Token)" } }
    if ($null -ne $Body) { $request.ContentType = 'application/json'; $request.Body = ($Body | ConvertTo-Json -Compress -Depth 5) }
    Invoke-RestMethod @request
}

function Wait-Current([scriptblock]$Condition, [int]$Seconds = 900) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $now = (Api GET '/history').current
        if ($null -ne $now -and (& $Condition $now)) { return $now }
        Start-Sleep -Milliseconds 300
    }
    throw "timed out waiting; current is $((Api GET '/history').current | ConvertTo-Json -Compress)"
}

function Invoke-Tidy {
    $run = (Api POST '/start' @{}).run_id
    Wait-Current { param($n) $n.waiting_for -eq 'approval' } | Out-Null
    $plan = Api GET '/plan'
    Api POST '/approve' @{ plan_id = $plan.plan_id; digest = $plan.digest } | Out-Null
    $now = Wait-Current { param($n) $n.state -eq 'finished' -or $n.waiting_for -eq 'g7_confirmation' }
    if ($now.waiting_for -eq 'g7_confirmation') {
        $plan = Api GET '/plan'
        Api POST '/approve' @{ plan_id = $plan.plan_id; digest = $plan.digest; second_confirmation = $true } | Out-Null
        Write-Host 'G7 asked its second question; answered yes'
    }
    Wait-Current { param($n) $n.state -eq 'finished' -or $n.waiting_for -eq 'undo_offer' } | Out-Null
    return $run
}

# --- UI Automation, inside the Sandbox's own session only --------------------
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace Triage -Name Click -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern System.IntPtr SendMessage(System.IntPtr hWnd, uint msg, System.IntPtr w, System.IntPtr l);
'@
$UIA = [System.Windows.Automation.AutomationElement]
$Tree = [System.Windows.Automation.TreeScope]

function Get-WindowsOf([int[]]$Ids) {
    $UIA::RootElement.FindAll($Tree::Children, [System.Windows.Automation.Condition]::TrueCondition) |
        Where-Object { $Ids -contains $_.Current.ProcessId }
}

function Get-Texts($Window) {
    $Window.FindAll($Tree::Descendants, [System.Windows.Automation.Condition]::TrueCondition) |
        ForEach-Object { $_.Current.Name } | Where-Object { $_ }
}

$exitCode = 1
try {
    # --- 0. The stage --------------------------------------------------------
    $expected = (Get-Content -LiteralPath "$Stage\installer\installer-sha256.txt").Trim()
    $installer = Get-ChildItem -LiteralPath "$Stage\installer" -Filter '*.exe' | Select-Object -First 1
    $actual = (Get-FileHash -LiteralPath $installer.FullName -Algorithm SHA256).Hash.ToLower()
    Check 'installer is the staged one' ($actual -eq $expected) "$($installer.Name) $actual"
    Write-Host ("memory {0:N1} GB; {1}" -f ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB),
                (Get-CimInstance Win32_OperatingSystem).Caption)

    if (-not (Test-Path -LiteralPath $Downloads)) { New-Item -ItemType Directory -Path $Downloads | Out-Null }
    # Windows keeps a hidden desktop.ini there; anything else means not fresh.
    $present = @(Get-ChildItem -LiteralPath $Downloads -Force | Where-Object { $_.Name -ne 'desktop.ini' })
    if ($present.Count -gt 0) { throw "$Downloads is not empty: $(($present | ForEach-Object Name) -join ', ')" }
    foreach ($entry in [System.IO.DirectoryInfo]::new("$Stage\fixture").EnumerateFileSystemInfos()) {
        $target = Join-Path $Downloads $entry.Name
        if ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { Write-Host "skipped link: $($entry.Name)" }
        elseif ($entry -is [System.IO.DirectoryInfo]) { Copy-StageTree $entry.FullName $target }
        else { [System.IO.File]::Copy($entry.FullName, $target, $false) }
    }
    $before = Save-Listing '1-before'
    $webviewBefore = Get-WebView2
    Write-Host "WebView2 before the install: '$webviewBefore'"

    # --- 1. Install, per user, no elevation ----------------------------------
    $text = [System.Text.Encoding]::ASCII.GetString([System.IO.File]::ReadAllBytes($installer.FullName))
    $level = [regex]::Match($text, 'requestedExecutionLevel\s+level="(\w+)"').Groups[1].Value
    Check 'installer manifest asks for no elevation' ($level -eq 'asInvoker') "level=$level"
    # Run from the Sandbox's own disk: Windows' code-integrity policy blocked
    # it straight from the mapped stage folder (try 2, 2026-11-29).
    $local = Join-Path $env:TEMP 'triage-installer'
    New-Item -ItemType Directory -Path $local | Out-Null
    $localExe = Join-Path $local $installer.Name
    [System.IO.File]::Copy($installer.FullName, $localExe, $false)
    $localHash = (Get-FileHash -LiteralPath $localExe -Algorithm SHA256).Hash.ToLower()
    Check 'the local copy is the same installer' ($localHash -eq $expected)
    # Smart App Control (the VerifiedAndReputableDesktop policy) is enforced in
    # the Sandbox's image and blocks an unsigned installer with no reputation
    # (try 3, 2026-11-29). The block is recorded as a finding; with
    # -SmartAppControlOff it is then switched off, in this disposable Sandbox
    # only, so the rest of the run can be tested.
    $sac = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -ErrorAction SilentlyContinue).VerifiedAndReputablePolicyState
    Write-Host "Smart App Control state: $sac (0 off, 1 on, 2 evaluation)"
    $p = $null
    try {
        $p = Install-Silently $localExe
        Check 'the unsigned installer runs with Smart App Control in this state' $true "state $sac"
    } catch {
        Check 'the unsigned installer runs with Smart App Control in this state' $false "state $sac; $($_.Exception.Message)"
        if (-not $SmartAppControlOff) { throw }
        Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name VerifiedAndReputablePolicyState -Value 0
        & CiTool.exe --refresh --json | Out-Null
        Start-Sleep -Seconds 5
        $Results.Add("NOTE Smart App Control switched off in this Sandbox for the rest of the run")
        Write-Host 'Smart App Control switched off in this Sandbox; retrying'
        $p = Install-Silently $localExe
    }
    $keys = @(Get-UninstallKeys)
    $hkcu = @($keys | Where-Object { $_.Root -like 'HKCU:*' })
    $hklm = @($keys | Where-Object { $_.Root -like 'HKLM:*' })
    Check 'silent install exit code 0' ($p.ExitCode -eq 0) "exit $($p.ExitCode)"
    $webviewAfter = Get-WebView2
    Check 'WebView2 is present after the install' ($webviewAfter -ne '') "before '$webviewBefore', after '$webviewAfter'"
    if ($webviewBefore -eq '') {
        Check 'the WebView2 it installed is per user only' ($webviewAfter -like 'HKCU*' -and $webviewAfter -notlike '*HKLM*') $webviewAfter
    }
    Check 'uninstall key is per user only' ($hkcu.Count -eq 1 -and $hklm.Count -eq 0) "HKCU $($hkcu.Count), HKLM $($hklm.Count)"
    $uninstallString = $hkcu[0].Props.UninstallString.Trim('"')
    $installDir = Split-Path $uninstallString
    Check 'installed under LOCALAPPDATA' ($installDir.StartsWith($env:LOCALAPPDATA, 'OrdinalIgnoreCase')) $installDir
    $appExe = Get-ChildItem -LiteralPath $installDir -Filter '*.exe' | Where-Object { $_.Name -notlike 'uninstall*' } | Select-Object -First 1
    $python = Join-Path $installDir 'engine-runtime\python.exe'
    Check 'the packaged runtime is installed' (Test-Path -LiteralPath $python) $python
    Write-Host "app $($appExe.FullName)"

    # --- 2. The app starts, opens its window, starts its engine -------------
    # The Sandbox's registry names an older WebView2 version than the folder on
    # disk (it shares the host's updated program files; try 6, D73 (1)), so
    # the loader finds nothing. For this test only, point the app at the
    # folder that is there. A real PC has no such mismatch.
    $wvRoot = "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application"
    $registered = ((Get-WebView2) -split ' ')[-1]
    if ($registered -and -not (Test-Path -LiteralPath (Join-Path $wvRoot "$registered\msedgewebview2.exe"))) {
        $onDisk = Get-ChildItem -LiteralPath $wvRoot -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'msedgewebview2.exe') } |
            Sort-Object Name -Descending | Select-Object -First 1
        if ($onDisk) {
            $env:WEBVIEW2_BROWSER_EXECUTABLE_FOLDER = $onDisk.FullName
            $Results.Add("NOTE WebView2 registered as $registered but on disk as $($onDisk.Name); the app was pointed at the folder on disk (Sandbox only)")
            Write-Host "WebView2: registered $registered, using $($onDisk.FullName)"
        }
    }
    $app = Start-Process -FilePath $appExe.FullName -PassThru
    Remove-Item Env:\WEBVIEW2_BROWSER_EXECUTABLE_FOLDER -ErrorAction SilentlyContinue
    $engineProc = $null; $window = $null
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline -and ($null -eq $engineProc -or $null -eq $window)) {
        Start-Sleep -Seconds 1
        $engineProc = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($app.Id)" |
            Where-Object { $_.CommandLine -like '*engine.api.server*' } | Select-Object -First 1
        $window = Get-WindowsOf @($app.Id) | Where-Object { $_.Current.Name -eq 'Downloads Triage' } | Select-Object -First 1
    }
    Check 'the app window opens' ($null -ne $window)
    $cmd = if ($engineProc) { $engineProc.CommandLine } else { '' }
    Check 'the app starts the packaged engine on LOCALAPPDATA\Triage, no dev root' (
        $cmd -like "*$python*" -and $cmd -like "*--data*$Data*" -and $cmd -notlike '*--dev-root*') $cmd
    Start-Sleep -Seconds 8   # let the page draw before the screenshot
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = [System.Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
    [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
    $bmp.Save((Join-Path $OutDir 'app-window.png'), [System.Drawing.Imaging.ImageFormat]::Png)
    $wvDiag = [System.Collections.Generic.List[string]]::new()
    foreach ($root in "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application",
                      "$env:ProgramFiles\Microsoft\EdgeWebView\Application",
                      "$env:LOCALAPPDATA\Microsoft\EdgeWebView\Application") {
        $wvDiag.Add("$root exists=$(Test-Path -LiteralPath $root)")
        if (Test-Path -LiteralPath $root) {
            Get-ChildItem -LiteralPath $root -Force | ForEach-Object {
                $exe = Join-Path $_.FullName 'msedgewebview2.exe'
                $wvDiag.Add("  $($_.Name) dir=$($_.PSIsContainer) msedgewebview2.exe=$(Test-Path -LiteralPath $exe)")
            }
        }
    }
    $wvDiag.Add("registered: $(Get-WebView2)")
    $wvDiag | Set-Content -LiteralPath (Join-Path $OutDir 'webview2-diag.txt') -Encoding utf8
    if ($window) {
        $names = @(Get-Texts $window)
        $names | Set-Content -LiteralPath (Join-Path $OutDir 'app-window-texts.txt') -Encoding utf8
        Check 'the page shows the Tidy button (the engine answered)' ($names -contains 'Tidy my Downloads') "$($names.Count) texts"
    }
    $engineId = if ($engineProc) { [int]$engineProc.ProcessId } else { 0 }
    if ($window) { $window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close() }
    $app.WaitForExit(20000) | Out-Null
    if (-not $app.HasExited) { Stop-Process -Id $app.Id -Force }
    $gone = $false
    for ($i = 0; $i -lt 30 -and -not $gone; $i++) {
        Start-Sleep -Seconds 1
        $gone = $engineId -ne 0 -and $null -eq (Get-Process -Id $engineId -ErrorAction SilentlyContinue)
    }
    Check 'closing the app stops its engine (D62)' $gone

    # --- 3. Tidy, approve, undo, tidy again, through the installed engine ---
    Check 'the installed engine shakes hands' (Start-Engine $python) "port $($script:Port)"
    $setup = Api GET '/setup'
    $setup | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutDir 'setup.json') -Encoding utf8
    Check 'the first-run check reports no Ollama (no network here)' ($setup.ollama -eq 'not installed') "ollama=$($setup.ollama)"
    $run1 = Invoke-Tidy
    $afterTidy = Save-Listing '2-after-tidy'
    $lines1 = Api GET "/history/$run1"
    Check 'the tidy-up moved files' ((Compare-Object $before $afterTidy).Count -gt 0) "status $($lines1.status)"
    Check 'acceptance is reported (D72)' ($null -ne $lines1.acceptance) "$($lines1.acceptance.as_proposed) of $($lines1.acceptance.lines)"
    Api POST '/undo' @{ run_id = $run1 } | Out-Null
    Wait-Current { param($n) $n.state -eq 'finished' -and $n.task -eq 'undo' } | Out-Null
    $afterUndo = Save-Listing '3-after-undo'
    $diff = @(Compare-Object $before $afterUndo)
    Check 'undo puts every file back as it was' ($diff.Count -eq 0) "$($diff.Count) differences"
    $run2 = Invoke-Tidy
    $afterSecond = Save-Listing '4-after-second-tidy'
    $quarantined = @($afterSecond | Where-Object { $_ -like '_Quarantine\*' })
    Check 'the second tidy-up put files in quarantine' ($quarantined.Count -gt 0) "$($quarantined.Count) files"
    $script:Engine.StandardInput.Close()
    Check 'the engine stops when its pipe closes' ($script:Engine.WaitForExit(30000)) "exit $($script:Engine.ExitCode)"

    # --- 4. The real uninstaller, answered by UI Automation -----------------
    $t0 = Get-Date
    $diag = [System.Collections.Generic.List[string]]::new()
    $un = Start-Process -FilePath $uninstallString -PassThru
    $diag.Add("started $uninstallString as pid $($un.Id)")
    $asked = $false; $pressed = [System.Collections.Generic.List[string]]::new(); $seenTexts = ''
    $lastSnap = [datetime]::MinValue
    $deadline = (Get-Date).AddMinutes(5)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 700
        # NSIS runs the uninstaller from a copy in %TEMP%\~nsu<n>.tmp\, whose
        # name varies by version (Un.exe here, per try 7's diagnostic; Au_.exe
        # or Un_A.exe elsewhere), so the folder is matched, not the name.
        $ids = @(Get-Process | Where-Object {
            $path = try { $_.Path } catch { '' }
            ($path -like '*\~nsu*.tmp\*') -or $_.Name -like 'uninstall*' } | ForEach-Object Id)
        if (((Get-Date) - $lastSnap).TotalSeconds -ge 5) {
            $lastSnap = Get-Date
            $new = @(Get-Process | Where-Object { try { $_.StartTime -gt $t0 } catch { $false } } |
                ForEach-Object { "$($_.Id) $($_.Name) $($_.Path)" })
            $diag.Add("$([int]((Get-Date) - $t0).TotalSeconds)s new processes: $($new -join '; ')")
            $wins = @($UIA::RootElement.FindAll($Tree::Children, [System.Windows.Automation.Condition]::TrueCondition) |
                ForEach-Object { "$($_.Current.ProcessId):$($_.Current.Name)" })
            $diag.Add("   windows: $($wins -join '; ')")
            if ($un.HasExited) { $diag.Add("   uninstall.exe exited $($un.ExitCode)") }
        }
        if ($ids.Count -eq 0) { if ($pressed.Count -gt 0) { break } else { continue } }
        foreach ($w in @(Get-WindowsOf $ids)) {
            $texts = @(Get-Texts $w) -join ' | '
            if ($texts -like '*Put the files in quarantine back in Downloads*') { $asked = $true }
            if ($texts -ne $seenTexts) { Write-Host "uninstaller: $texts"; $seenTexts = $texts }
            # Buttons by their type's name: try 8's ControlType condition matched
            # nothing although the window's texts showed Uninstall and Cancel.
            # By exact name, any type: try 9 found no element typed as a button
            # in this window, although its texts showed Uninstall and Cancel.
            $wanted = 'Yes', 'OK', 'Uninstall', 'Next >', 'Finish', 'Close'
            $buttons = @($w.FindAll($Tree::Descendants, [System.Windows.Automation.Condition]::TrueCondition) |
                Where-Object { $wanted -contains $_.Current.Name })
            $diag.Add("   named: $(($buttons | ForEach-Object { "$($_.Current.Name)[$($_.Current.ControlType.ProgrammaticName), enabled=$($_.Current.IsEnabled), hwnd=$($_.Current.NativeWindowHandle)]" }) -join ', ')")
            foreach ($want in $wanted) {
                $b = $buttons | Where-Object { $_.Current.Name -eq $want -and $_.Current.IsEnabled } | Select-Object -First 1
                if ($b) {
                    try {
                        $b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
                        $how = 'invoke'
                    } catch {
                        # The standard Windows click message to the button itself.
                        [Triage.Click]::SendMessage([IntPtr]$b.Current.NativeWindowHandle, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
                        $how = "BM_CLICK ($($_.Exception.Message))"
                    }
                    $pressed.Add($want); Write-Host "pressed $want by $how"; $diag.Add("   pressed $want by $how")
                    Start-Sleep -Milliseconds 800
                    break
                }
            }
        }
    }
    $diag | Set-Content -LiteralPath (Join-Path $OutDir 'uninstall-diag.txt') -Encoding utf8
    Check 'the uninstaller asked the D71 question' $asked "pressed: $($pressed -join ', ')"
    Start-Sleep -Seconds 3
    $afterUninstall = Save-Listing '5-after-uninstall'
    $left = @($afterUninstall | Where-Object { $_ -like '_Quarantine\*' })
    Check 'every quarantined file is back in Downloads' ($left.Count -eq 0 -and $quarantined.Count -gt 0) "$($left.Count) left in _Quarantine"
    $back = @($quarantined | ForEach-Object { ($_ -split "`t")[0] } | ForEach-Object { Split-Path $_ -Leaf })
    $missing = @($back | Where-Object { -not (Test-Path -LiteralPath (Join-Path $Downloads $_)) })
    Check 'each one is at the top of Downloads again' ($missing.Count -eq 0) "$($missing.Count) missing"
    Check 'the program is removed' (-not (Test-Path -LiteralPath $appExe.FullName))
    Check 'its uninstall key is removed' (@(Get-UninstallKeys).Count -eq 0)
    Check 'the journal is kept' (Test-Path -LiteralPath $Data)
    Copy-StageTree $Data (Join-Path $OutDir 'data')
    $exitCode = if (@($Results | Where-Object { $_ -like 'FAIL*' }).Count -eq 0) { 0 } else { 1 }
} catch {
    $Results.Add("ERROR $($_.Exception.Message) at line $($_.InvocationInfo.ScriptLineNumber)")
    Write-Host $_
    # What Windows' code integrity refused, if anything, for the host to read.
    Get-WinEvent -LogName 'Microsoft-Windows-CodeIntegrity/Operational' -MaxEvents 50 -ErrorAction SilentlyContinue |
        Format-List TimeCreated, Id, Message | Out-File -FilePath (Join-Path $OutDir 'codeintegrity.txt') -Encoding utf8
} finally {
    if ($script:Engine -and -not $script:Engine.HasExited) { $script:Engine.Kill() }
    $Results.Add("exit $exitCode")
    $Results | Set-Content -LiteralPath (Join-Path $OutDir 'summary.txt') -Encoding utf8
    Stop-Transcript | Out-Null
    if ($CloseWhenDone) { shutdown.exe /s /t 10 }
}
