param(
    [string]$RobotaxiDir = "C:\Users\asus\Desktop\robotaxi"
)

$ErrorActionPreference = "Stop"

$launcher = Join-Path $RobotaxiDir "start_robotaxi_watchdog.cmd"
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Launcher not found: $launcher"
}

$startupDir = [Environment]::GetFolderPath("Startup")
if (-not (Test-Path -LiteralPath $startupDir)) {
    New-Item -ItemType Directory -Path $startupDir | Out-Null
}

$shortcutPath = Join-Path $startupDir "Robotaxi WatchDog.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcher
$shortcut.WorkingDirectory = $RobotaxiDir
$shortcut.WindowStyle = 1
$shortcut.Description = "Start Robotaxi WatchDog, Reciever, Cloudflare Tunnel, and keep_awake."
$shortcut.Save()

Write-Host "Installed startup shortcut:"
Write-Host $shortcutPath
Write-Host ""
Write-Host "On next Windows login, Robotaxi WatchDog will open automatically."
