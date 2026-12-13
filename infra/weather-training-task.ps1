param([ValidateSet('Install','Status','Run','Disable')][string]$Action='Status')
$ErrorActionPreference='Stop'
$TaskName='KhoaLuan-Surface-Training'
$Workspace=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ($Action -eq 'Status') {
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue | Select-Object TaskName,State
    Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue | Select-Object LastRunTime,LastTaskResult
    exit
}
if ($Action -eq 'Run') { Start-ScheduledTask -TaskName $TaskName; exit }
if ($Action -eq 'Disable') { Disable-ScheduledTask -TaskName $TaskName | Select-Object TaskName,State; exit }
$Python=(Get-Command pythonw.exe -ErrorAction Stop).Source
$User=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal=New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$TaskAction=New-ScheduledTaskAction -Execute $Python -Argument '-X utf8 -m pipelines.weather.surface_training worker' -WorkingDirectory $Workspace
$Logon=New-ScheduledTaskTrigger -AtLogOn -User $User
$Settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden
Register-ScheduledTask -TaskName $TaskName -Action $TaskAction -Trigger $Logon -Settings $Settings -Principal $Principal -Description 'Waits for explicit admin requests; trains isolated local Surface candidates, records validation/test comparison. Never auto-promotes.' -Force | Select-Object TaskName,State
