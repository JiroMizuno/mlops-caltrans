# Level 2 - Fluent
# Registers the harvester in Windows Task Scheduler. Safe to run again: it replaces the task.
# PowerShell, not Python: Task Scheduler is a Windows API with native cmdlets.
#
# DECISION: Windows starts WSL, not cron or systemd inside WSL. WSL shuts down when no
# Windows process is using it, and a timer inside it stops at the same moment.
param(
    [Parameter(Mandatory)] [string] $Script,  # Linux path of run_harvester.sh
    [string] $Distro = "Ubuntu",
    [int] $EveryMinutes = 10
)
$ErrorActionPreference = "Stop"

# conhost --headless hides the console window that would flash up on every run.
$action = New-ScheduledTaskAction -Execute "conhost.exe" `
    -Argument "--headless wsl.exe -d $Distro --exec $Script"

$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes)

$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -WakeToRun `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 9)

Register-ScheduledTask -TaskName "traffic-harvester" -Force `
    -Action $action -Trigger $trigger -Settings $settings
