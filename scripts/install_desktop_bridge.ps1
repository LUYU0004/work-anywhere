$ErrorActionPreference = 'Stop'
$taskName = 'Working996DesktopBridge'
$bridgeScript = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\services\bridge\desktop_bridge.py')).Path
$python = (Get-Command python.exe -ErrorAction Stop).Source
$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw)) { throw 'pythonw.exe was not found beside python.exe' }
$codex = (Get-Command codex.exe -ErrorAction Stop).Source
$git = (Get-Command git.exe -ErrorAction Stop).Source
$configDir = Join-Path $HOME '.config\voice-ide'
New-Item -ItemType Directory -Path $configDir -Force | Out-Null
$pathsJson = @{ codex = $codex; git = $git } | ConvertTo-Json
[System.IO.File]::WriteAllText((Join-Path $configDir 'bridge-paths.json'), $pathsJson, (New-Object System.Text.UTF8Encoding($false)))
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"' + $bridgeScript + '"') -WorkingDirectory (Split-Path -Parent $bridgeScript)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Days 365) -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Output "$taskName registered and started for $identity"
