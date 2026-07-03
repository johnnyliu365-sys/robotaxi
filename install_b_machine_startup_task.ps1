param(
    [string]$RobotaxiDir = "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication",
    [string]$TaskName = "Robotaxi B Machine Services"
)

$ErrorActionPreference = "Stop"

$launcher = Join-Path $RobotaxiDir "start_b_machine_services.cmd"
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Launcher not found: $launcher"
}

$action = New-ScheduledTaskAction `
    -Execute "cmd.exe" `
    -Argument "/c `"$launcher`""

$logonTrigger = New-ScheduledTaskTrigger -AtLogOn
$repairTrigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).Date `
    -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 0) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger @($logonTrigger, $repairTrigger) `
    -Settings $settings `
    -Description "Start and periodically repair Robotaxi B-machine API, map viewer, dispatch webhook, two Cloudflare tunnels, and network watchdog agent." `
    -Force | Out-Null

Write-Host "Installed scheduled task: $TaskName"
Write-Host "Launcher: $launcher"
