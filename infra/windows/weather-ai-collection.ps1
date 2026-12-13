param(
    [ValidateSet('Install', 'Update', 'Status', 'Run', 'Remove')]
    [string]$Action = 'Status',
    [string]$Python = '',
    [string]$TaskName = 'AgroWeather-AI-Collection'
)
$ErrorActionPreference = 'Stop'
$workspacePath = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$runtimePath = Join-Path $workspacePath '.runtime\weather_ai_collection'
$taskExecutable = Join-Path $env:WINDIR 'System32\schtasks.exe'
if (-not $Python) { $Python = (Get-Command python.exe).Source }

if ($Action -eq 'Run') {
    Push-Location $workspacePath
    try { & $Python -m pipelines.weather.surface_collection tick; exit $LASTEXITCODE }
    finally { Pop-Location }
}
if ($Action -eq 'Status') {
    & $taskExecutable /Query /TN $TaskName /FO LIST /V
    Push-Location $workspacePath
    try { & $Python -m pipelines.weather.surface_collection status }
    finally { Pop-Location }
    exit $LASTEXITCODE
}
if ($Action -eq 'Remove') {
    # Explicit removal affects the named task only; data and receipts are retained.
    & $taskExecutable /Delete /TN $TaskName /F
    exit $LASTEXITCODE
}

# Never replace an unrelated existing task, even if its name happens to match.
$ErrorActionPreference = 'Continue'
$existing = & $taskExecutable /Query /TN $TaskName /XML 2>$null
$queryExit = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($queryExit -eq 0) {
    if ($Action -ne 'Update') { throw "Task already exists: $TaskName. Inspect with -Action Status first." }
    [xml]$registered = $existing -join "`n"
    $registeredTask = $registered.Task
    if ($registeredTask.Actions.Exec.Arguments -ne '-m pipelines.weather.surface_collection tick' -or
        $registeredTask.Actions.Exec.WorkingDirectory -ne $workspacePath -or
        $registeredTask.Principals.Principal.UserId -ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value) {
        throw 'Refusing to update a task whose action, workspace or owner differs.'
    }
} elseif ($Action -eq 'Update') { throw 'Owned task not found; use Install for a new task.' }
$hiddenPython = Join-Path (Split-Path $Python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $hiddenPython)) { throw 'pythonw.exe is required for a hidden scheduled process.' }
$userSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$escape = { param($value) [Security.SecurityElement]::Escape($value) }
$pythonXml = & $escape $hiddenPython
$workXml = & $escape $workspacePath
$userXml = & $escape $userSid
$startDate = (Get-Date).ToString('yyyy-MM-dd') + 'T20:30:00+07:00'
$xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Daily IFS collection, frozen experimental AI forecasts and hourly ERA5/ERA5T backfill. No training or release changes.</Description></RegistrationInfo>
  <Triggers><CalendarTrigger>
    <Repetition><Interval>PT1H</Interval><Duration>P1D</Duration><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
    <StartBoundary>$startDate</StartBoundary><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
  </CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>$userXml</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable><Enabled>true</Enabled><Hidden>true</Hidden>
    <ExecutionTimeLimit>PT45M</ExecutionTimeLimit></Settings>
  <Actions Context="Author"><Exec><Command>$pythonXml</Command><Arguments>-m pipelines.weather.surface_collection tick</Arguments><WorkingDirectory>$workXml</WorkingDirectory></Exec></Actions>
</Task>
"@
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
$xmlPath = Join-Path $runtimePath 'scheduled_task.xml'
[IO.File]::WriteAllText($xmlPath, $xml, [Text.Encoding]::Unicode)
if ($Action -eq 'Update') { & $taskExecutable /Create /TN $TaskName /XML $xmlPath /F }
else { & $taskExecutable /Create /TN $TaskName /XML $xmlPath }
if ($LASTEXITCODE -ne 0) { throw 'Task registration failed; the XML is retained for manual installation.' }
& $taskExecutable /Query /TN $TaskName /FO LIST /V
exit $LASTEXITCODE
