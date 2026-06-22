param(
    [string]$RobotaxiDir = "C:\Users\asus\Desktop\robotaxi",
    [string]$BackupRoot = "C:\Users\asus\Desktop\robotaxi_backups"
)

$ErrorActionPreference = "Stop"

if (!(Test-Path -LiteralPath $RobotaxiDir)) {
    throw "RobotaxiDir not found: $RobotaxiDir"
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupDir = Join-Path $BackupRoot "release_backup_$timestamp"
$zipPath = "$backupDir.zip"

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

$items = @(
    ".env",
    ".env.onboarding.local",
    "Reciever.py",
    "telegram_onboarding_bot.py",
    "robotaxi_monitor.db",
    "robotaxi_monitor.db-shm",
    "robotaxi_monitor.db-wal",
    "local_osm_assets.db",
    "quality_orders.db",
    "watch_dog.py",
    "watchdog_heartbeat.json",
    "keep_awake.ps1",
    "cloudflared-windows-amd64.exe",
    "Robotaxi_User_Guide.pdf",
    "Google Maps_API.pdf"
)

foreach ($item in $items) {
    $source = Join-Path $RobotaxiDir $item
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $backupDir $item) -Force
        Write-Host "Copied $item"
    } else {
        Write-Host "Skipped missing $item"
    }
}

$cloudflareDir = Join-Path $backupDir "cloudflared"
New-Item -ItemType Directory -Force -Path $cloudflareDir | Out-Null
$cloudflareItems = @(
    "C:\Users\asus\.cloudflared\robotaxi-api-a.yml",
    "C:\Users\asus\.cloudflared\cert.pem",
    "C:\Users\asus\.cloudflared\c8d55f8f-00e9-4559-a00d-3c051d9f2a30.json"
)

foreach ($source in $cloudflareItems) {
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $cloudflareDir (Split-Path $source -Leaf)) -Force
        Write-Host "Copied $(Split-Path $source -Leaf)"
    } else {
        Write-Host "Skipped missing $source"
    }
}

$manifest = [ordered]@{
    created_at = (Get-Date).ToString("s")
    robotaxi_dir = $RobotaxiDir
    backup_dir = $backupDir
    public_gateway = "https://api.rtx-helper.uk"
    tunnel_name = "robotaxi-api-a"
    tunnel_id = "c8d55f8f-00e9-4559-a00d-3c051d9f2a30"
    note = "Contains secrets: .env, bot tokens, Cloudflare credentials, DB. Store privately."
}

$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $backupDir "backup_manifest.json") -Encoding UTF8

Compress-Archive -LiteralPath (Join-Path $backupDir "*") -DestinationPath $zipPath -Force

Write-Host ""
Write-Host "Backup directory: $backupDir"
Write-Host "Backup zip: $zipPath"
Write-Host "Warning: backup contains secrets. Do not upload publicly."
