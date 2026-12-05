$ErrorActionPreference = 'Stop'
$taskName = 'ONE-Shloka-Meta-Native'
$python = 'E:\ONE-Suite\src\.venv\Scripts\pythonw.exe'
$launcher = 'E:\ONE-Suite\src\src\openjarvis\one_agents\divya\mobile_daemon_launcher.py'
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $launcher)) {
    throw 'Committed native Meta launcher or installed Python missing'
}
$action = New-ScheduledTaskAction -Execute $python -Argument ('"' + $launcher + '"') -WorkingDirectory 'E:\ONE-Suite\src'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 15)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Shloka only: HELIOS -> ECHO approved native Meta queue; evidence gates, no Codex chat, no PC windows, no paid calls.' -Force | Select-Object TaskName,State
