param([ValidateSet('Install','Status','Run','Disable')][string]$Action='Status')
$ErrorActionPreference='Stop'
$TaskName='KhoaLuan-SurfaceAI-IFS-ERA5'
$WatcherName='KhoaLuan-SurfaceAI-ERA5-Watcher'
$Workspace=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ($Action -eq 'Status') {
    foreach ($Name in @($TaskName,$WatcherName)) {
        Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue | Select-Object TaskName,State
        Get-ScheduledTaskInfo -TaskName $Name -ErrorAction SilentlyContinue | Select-Object LastRunTime,LastTaskResult,NextRunTime
    }
    exit
}
if ($Action -eq 'Disable') { foreach ($Name in @($TaskName,$WatcherName)) { Disable-ScheduledTask -TaskName $Name | Select-Object TaskName,State }; exit }
if ($Action -eq 'Run') { foreach ($Name in @($TaskName,$WatcherName)) { Start-ScheduledTask -TaskName $Name }; exit }
$Python=(Get-Command python.exe -ErrorAction Stop).Source
# Current user, interactive token, limited privileges: no password storage, no SYSTEM/admin account.
$User=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal=New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$TaskAction=New-ScheduledTaskAction -Execute $Python -Argument '-X utf8 -m pipelines.weather.surface_operations tick' -WorkingDirectory $Workspace
$Trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours 1)
$AtLogon=New-ScheduledTaskTrigger -AtLogOn -User $User
$Settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden
Register-ScheduledTask -TaskName $TaskName -Action $TaskAction -Trigger @($Trigger,$AtLogon) -Settings $Settings -Principal $Principal -Description 'Local Surface AI: hourly IFS refresh independent of ERA5 watcher. No training or promotion.' -Force | Select-Object TaskName,State
$WatchAction=New-ScheduledTaskAction -Execute $Python -Argument '-X utf8 -m pipelines.weather.surface_operations era5-watch' -WorkingDirectory $Workspace
# Zero task time limit: hours/days in the provider queue must not kill downloads.
# Hourly trigger + IgnoreNew recovers after process failure without parallel workers.
$WatchSettings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden
Register-ScheduledTask -TaskName $WatcherName -Action $WatchAction -Trigger @($Trigger,$AtLogon) -Settings $WatchSettings -Principal $Principal -Description 'Keep saved ERA5 CDS jobs; poll to download on completion, no overall waiting deadline or automatic replacement POST.' -Force | Select-Object TaskName,State
# Runs only while this Windows user is logged on and the machine is awake.
