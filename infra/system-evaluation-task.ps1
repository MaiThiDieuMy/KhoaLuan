param([ValidateSet('Install','Status','Run','Disable')][string]$Action='Status')
$ErrorActionPreference='Stop'
$TaskName='KhoaLuan-System-Evaluation'
$Workspace=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ($Action -eq 'Status') {
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue | Select-Object TaskName,State
    Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue | Select-Object LastRunTime,LastTaskResult,NextRunTime
    exit
}
if ($Action -eq 'Run') { Start-ScheduledTask -TaskName $TaskName; exit }
if ($Action -eq 'Disable') { Disable-ScheduledTask -TaskName $TaskName | Select-Object TaskName,State; exit }
$Python=(Get-Command pythonw.exe -ErrorAction Stop).Source
$User=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal=New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$TaskAction=New-ScheduledTaskAction -Execute $Python -Argument '-X utf8 -m pipelines.system_evaluation scheduled --output reports/system_evaluation' -WorkingDirectory $Workspace
# Local Windows time (study workstation: Asia/Saigon), user logged in + Docker ready.
$Daily=New-ScheduledTaskTrigger -Daily -At '08:30'
$Logon=New-ScheduledTaskTrigger -AtLogOn -User $User
$Settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 35) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden
Register-ScheduledTask -TaskName $TaskName -Action $TaskAction -Trigger @($Daily,$Logon) -Settings $Settings -Principal $Principal -Description 'Daily read-only Weather/RAG/Decision regressions, immutable evidence and compatible before/after comparison. No providers, LLM, training or promotion.' -Force | Select-Object TaskName,State
