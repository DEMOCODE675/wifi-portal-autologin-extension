<#
.SYNOPSIS
Registers Windows Task Scheduler triggers for WifiAutoLogin (Logon, Wi-Fi Connect, and Wake).
#>
[CmdletBinding()]
param(
    [switch]$StartNow
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPythonW = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"

if (Test-Path $VenvPythonW) {
    $PythonW = $VenvPythonW
} else {
    $cmd = Get-Command "pythonw.exe" -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw "Could not find pythonw.exe in .venv or PATH. Create .venv first: python -m venv .venv"
    }
    $PythonW = $cmd.Source
}

$TaskFolder = "\WifiAutoLogin\"

function New-EventTriggerXml {
    param([string]$SubscriptionXml)
    $cimTriggerClass = Get-CimClass -ClassName "MSFT_TaskEventTrigger" -Namespace "Root/Microsoft/Windows/TaskScheduler"
    $trigger = New-CimInstance -CimClass $cimTriggerClass -ClientOnly
    $trigger.Enabled = $true
    $trigger.Subscription = $SubscriptionXml
    return $trigger
}

$TraySettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

$OnceSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances Queue `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 2)

$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

# 1. Start system tray agent automatically on Windows logon
$TrayAction = New-ScheduledTaskAction -Execute $PythonW -Argument "-m agent.main --tray" -WorkingDirectory $RepoRoot
$TrayTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
Register-ScheduledTask `
    -TaskPath $TaskFolder `
    -TaskName "WifiAutoLogin-Tray" `
    -Action $TrayAction `
    -Trigger $TrayTrigger `
    -Settings $TraySettings `
    -Principal $Principal `
    -Description "Starts the WifiAutoLogin background tray agent on Windows sign-in." `
    -Force | Out-Null

# 2. Trigger immediate check when Windows connects to a network (NetworkProfile Event ID 10000)
$NetSub = '<QueryList><Query Id="0" Path="Microsoft-Windows-NetworkProfile/Operational"><Select Path="Microsoft-Windows-NetworkProfile/Operational">*[System[(EventID=10000)]]</Select></Query></QueryList>'
$NetAction = New-ScheduledTaskAction -Execute $PythonW -Argument "-m agent.main --once" -WorkingDirectory $RepoRoot
$NetTrigger = New-EventTriggerXml -SubscriptionXml $NetSub
Register-ScheduledTask `
    -TaskPath $TaskFolder `
    -TaskName "WifiAutoLogin-OnNetworkConnect" `
    -Action $NetAction `
    -Trigger $NetTrigger `
    -Settings $OnceSettings `
    -Principal $Principal `
    -Description "Triggers captive portal auto-login check when a network connects." `
    -Force | Out-Null

# 3. Trigger immediate check when laptop resumes from sleep/hibernate (Power-Troubleshooter Event ID 1)
$WakeSub = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and (EventID=1)]]</Select></Query></QueryList>'
$WakeAction = New-ScheduledTaskAction -Execute $PythonW -Argument "-m agent.main --once" -WorkingDirectory $RepoRoot
$WakeTrigger = New-EventTriggerXml -SubscriptionXml $WakeSub
Register-ScheduledTask `
    -TaskPath $TaskFolder `
    -TaskName "WifiAutoLogin-OnWake" `
    -Action $WakeAction `
    -Trigger $WakeTrigger `
    -Settings $OnceSettings `
    -Principal $Principal `
    -Description "Triggers captive portal auto-login check when the laptop wakes from sleep." `
    -Force | Out-Null

Write-Host "Registered scheduled tasks in $TaskFolder using $PythonW"

if ($StartNow) {
    Start-ScheduledTask -TaskPath $TaskFolder -TaskName "WifiAutoLogin-Tray"
    Write-Host "Started WifiAutoLogin-Tray."
}
