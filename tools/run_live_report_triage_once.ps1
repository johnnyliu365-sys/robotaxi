param(
    [string]$BaseUrl = "http://100.124.154.28:5000",
    [int]$ReportLimit = 300,
    [int]$LogLimit = 2500,
    [switch]$TodayOnly,
    [string]$SinceTs = "",
    [string]$UntilTs = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

function Write-RunLog {
    param([string]$Message)
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Message"
    $line | Add-Content -LiteralPath "docs\live_triage_loop.log" -Encoding UTF8
    Write-Output $line
}

try {
    if ($TodayOnly -and [string]::IsNullOrWhiteSpace($SinceTs)) {
        $SinceTs = (Get-Date).Date.ToString("yyyy-MM-dd HH:mm:ss")
    }

    $timeQuery = ""
    if (-not [string]::IsNullOrWhiteSpace($SinceTs)) {
        $timeQuery += "&since_ts=$([uri]::EscapeDataString($SinceTs))"
    }
    if (-not [string]::IsNullOrWhiteSpace($UntilTs)) {
        $timeQuery += "&until_ts=$([uri]::EscapeDataString($UntilTs))"
    }

    $reportUrl = "$BaseUrl/get_logs?tags=AUTO_REPORT,FAILED_ORDER,MANUAL_REPORT&limit=$ReportLimit$timeQuery"
    $reports = Invoke-RestMethod -Uri $reportUrl -TimeoutSec 30
    $reports | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "docs\live_reports_latest_raw.json" -Encoding UTF8

    $logUrl = "$BaseUrl/get_logs?limit=$LogLimit$timeQuery"
    $logs = Invoke-RestMethod -Uri $logUrl -TimeoutSec 30
    $logs | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath "docs\system_logs_latest_raw.json" -Encoding UTF8

    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\triage_reports.ps1" | Out-Null
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\correlate_reports_with_logs.ps1" | Out-Null
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\render_report_triage_html.ps1" | Out-Null
    powershell -NoProfile -ExecutionPolicy Bypass -File "tools\analyze_attempt_timing.ps1" | Out-Null

    $triage = Get-Content -Raw -LiteralPath "docs\report_triage_latest.json" -Encoding UTF8 | ConvertFrom-Json
    $correlation = Get-Content -Raw -LiteralPath "docs\report_raw_correlation_latest.json" -Encoding UTF8 | ConvertFrom-Json
    $attemptTiming = Get-Content -Raw -LiteralPath "docs\attempt_timing_latest.json" -Encoding UTF8 | ConvertFrom-Json
    $latest = $reports.data | Select-Object -First 1
    $latestId = if ($null -ne $latest) { $latest.id } else { "" }
    $latestTimestamp = if ($null -ne $latest) { $latest.timestamp } else { "" }
    $latestTag = if ($null -ne $latest) { $latest.tag } else { "" }

    $scope = if ($timeQuery) { "scope=since:$SinceTs until:$UntilTs" } else { "scope=latest_limit" }
    $summary = "$scope reports=$($reports.count) latest_id=$latestId latest=$latestTimestamp tag=$latestTag types=$($triage.summary.by_report_type | ConvertTo-Json -Compress) raw=$($correlation.summary.by_match_quality | ConvertTo-Json -Compress) attempts=$($attemptTiming.counts.attempts) ingest_updates=$($attemptTiming.counts.ingest_updates)"
    Write-RunLog $summary
} catch {
    Write-RunLog "ERROR $($_.Exception.Message)"
    throw
}
