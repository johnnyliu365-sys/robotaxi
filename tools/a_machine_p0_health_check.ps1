param(
    [string]$RobotaxiDir = "C:\Users\asus\Desktop\robotaxi",
    [string]$BaseUrl = "https://api.rtx-helper.uk",
    [string]$AuthCode = "TEST999",
    [string]$DeviceUid = "9d5f467c17a2e498"
)

$ErrorActionPreference = "Continue"

function Write-Result {
    param(
        [string]$Name,
        [bool]$Ok,
        [string]$Detail = ""
    )
    $prefix = if ($Ok) { "OK " } else { "BAD" }
    Write-Host "$prefix $Name $Detail"
}

function Test-JsonEndpoint {
    param(
        [string]$Name,
        [string]$Url,
        [hashtable]$Headers = @{},
        [int[]]$AcceptStatus = @(200)
    )

    try {
        $resp = Invoke-WebRequest -Uri $Url -Headers $Headers -UseBasicParsing -TimeoutSec 12
        Write-Result $Name ($AcceptStatus -contains [int]$resp.StatusCode) "HTTP $($resp.StatusCode)"
    } catch {
        $status = $null
        if ($_.Exception.Response) {
            $status = [int]$_.Exception.Response.StatusCode
        }
        if ($status -and ($AcceptStatus -contains $status)) {
            Write-Result $Name $true "HTTP $status"
        } else {
            Write-Result $Name $false $_.Exception.Message
        }
    }
}

$headers = @{
    "X-Auth-Code" = $AuthCode
    "X-Device-Uid" = $DeviceUid
}
$base = $BaseUrl.TrimEnd("/")

Write-Host "Robotaxi P0 health check"
Write-Host "RobotaxiDir: $RobotaxiDir"
Write-Host "BaseUrl: $base"
Write-Host ""

$requiredFiles = @(
    "Reciever.py",
    "robotaxi_monitor.db",
    ".env",
    "telegram_onboarding_bot.py",
    "keep_awake.ps1",
    "cloudflared-windows-amd64.exe"
)

foreach ($file in $requiredFiles) {
    $path = Join-Path $RobotaxiDir $file
    Write-Result "file:$file" (Test-Path -LiteralPath $path) $path
}

$cloudflareConfig = "C:\Users\asus\.cloudflared\robotaxi-api-a.yml"
Write-Result "cloudflared config" (Test-Path -LiteralPath $cloudflareConfig) $cloudflareConfig

$port5000 = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
Write-Result "port 5000 listening" ($null -ne $port5000) ($(if ($port5000) { "pid=$($port5000.OwningProcess)" } else { "" }))

$cloudflaredProc = Get-Process -Name "cloudflared-windows-amd64","cloudflared" -ErrorAction SilentlyContinue
Write-Result "cloudflared running" ($null -ne $cloudflaredProc) ($(if ($cloudflaredProc) { "pid=$($cloudflaredProc[0].Id)" } else { "" }))

$keepAwakeProc = Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe' OR Name = 'pwsh.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*keep_awake.ps1*" } |
    Select-Object -First 1
Write-Result "keep_awake running" ($null -ne $keepAwakeProc) ($(if ($keepAwakeProc) { "pid=$($keepAwakeProc.ProcessId)" } else { "" }))

$envPath = Join-Path $RobotaxiDir ".env"
if (Test-Path -LiteralPath $envPath) {
    $envText = Get-Content -Raw -LiteralPath $envPath
    Write-Result ".env MAPS_API_KEY" ($envText -match "(?m)^MAPS_API_KEY=.+")
    Write-Result ".env DRIVER_MAPS_API_KEY" ($envText -match "(?m)^DRIVER_MAPS_API_KEY=.+")
    Write-Result ".env ROBOTAXI_REPORT_BOT_TOKEN" ($envText -match "(?m)^ROBOTAXI_REPORT_BOT_TOKEN=.+")
}

$dbPath = Join-Path $RobotaxiDir "robotaxi_monitor.db"
if (Test-Path -LiteralPath $dbPath) {
    $python = "python"
    $script = @"
import sqlite3
db = r"$dbPath"
conn = sqlite3.connect(db)
cols = [r[1] for r in conn.execute("PRAGMA table_info(address_cache)").fetchall()]
print("address_cache columns:", ",".join(cols))
print("has_source:", "source" in cols)
print("has_type:", "type" in cols)
conn.close()
"@
    $output = $script | & $python - 2>&1
    Write-Host $output
}

Test-JsonEndpoint "local client_config" "http://127.0.0.1:5000/client_config" $headers
Test-JsonEndpoint "local geocode" "http://127.0.0.1:5000/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" $headers
Test-JsonEndpoint "local get_logs unauth blocked" "http://127.0.0.1:5000/get_logs?limit=1" @{} @(401, 403)

Test-JsonEndpoint "public client_config" "$base/client_config" $headers
Test-JsonEndpoint "public geocode" "$base/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" $headers
Test-JsonEndpoint "public get_logs unauth blocked" "$base/get_logs?limit=1" @{} @(401, 403)
