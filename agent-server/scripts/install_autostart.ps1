# Register Windows Scheduled Task to start HoloPet V5 Agent Server at logon
$TaskName = "HoloPetAgentServerV5"
$WorkDir = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $WorkDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Missing venv python at $PythonExe"
    exit 1
}

# `python app.py` listens on 127.0.0.1 only, unless a real AGENT_API_TOKEN is set in .env (then on every
# interface so the ESP32 / phone can reach it). HOST and PORT in .env override this.
$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "app.py" `
    -WorkingDirectory $WorkDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Host "Registered scheduled task '$TaskName' -> runs HoloPet Agent Server (python app.py, port 8765 by default) at logon."
