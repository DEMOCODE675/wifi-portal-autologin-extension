<#
.SYNOPSIS
Removes WifiAutoLogin Task Scheduler entries and optionally deletes saved credentials.
#>
[CmdletBinding()]
param(
    [switch]$ClearCredentials
)

$ErrorActionPreference = "Stop"

$TaskFolder = "\WifiAutoLogin\"
$TaskNames = @(
    "WifiAutoLogin-Tray",
    "WifiAutoLogin-OnNetworkConnect",
    "WifiAutoLogin-OnWake"
)

foreach ($name in $TaskNames) {
    $task = Get-ScheduledTask -TaskPath $TaskFolder -TaskName $name -ErrorAction SilentlyContinue
    if ($task) {
        if ($task.State -eq "Running") {
            Stop-ScheduledTask -TaskPath $TaskFolder -TaskName $name -ErrorAction SilentlyContinue
        }
        Unregister-ScheduledTask -TaskPath $TaskFolder -TaskName $name -Confirm:$false
        Write-Host "Removed task $TaskFolder$name"
    }
}

if ($ClearCredentials) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
    $VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    $Py = if (Test-Path $VenvPython) { $VenvPython } else { "python" }
    & $Py -c "from agent.credentials import CredentialStore; print('Deleted:' , CredentialStore().delete())"
}
