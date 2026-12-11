# Keeps the host awake while Windows Sandbox runs, then lets it sleep again.
# A sleeping host pauses the Sandbox while its scripts' deadlines run on, which
# stopped the installer run's try 6 (2026-11-29). Needs no admin rights: it
# only asks Windows not to sleep, for as long as this process lives.
#   powershell -NoProfile -ExecutionPolicy Bypass -File evals\sandbox\keep-awake.ps1

Add-Type -Namespace Triage -Name Power -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint flags);
'@
$Continuous = [uint32]2147483648   # ES_CONTINUOUS
$System = [uint32]1                # ES_SYSTEM_REQUIRED

# Wait up to two minutes for the Sandbox to appear, then hold until it closes.
$deadline = (Get-Date).AddMinutes(2)
while ((Get-Date) -lt $deadline -and -not (Get-Process WindowsSandboxRemoteSession -ErrorAction SilentlyContinue)) {
    Start-Sleep -Seconds 2
}
[Triage.Power]::SetThreadExecutionState($Continuous -bor $System) | Out-Null
Write-Host 'keeping the PC awake while the Sandbox runs'
while (Get-Process WindowsSandboxRemoteSession -ErrorAction SilentlyContinue) {
    Start-Sleep -Seconds 30
}
[Triage.Power]::SetThreadExecutionState($Continuous) | Out-Null
Write-Host 'the Sandbox closed; sleep allowed again'
