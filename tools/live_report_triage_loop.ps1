param(
    [int]$IntervalSeconds = 900,
    [string]$BaseUrl = "http://100.124.154.28:5000"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Continue"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

while ($true) {
    try {
        powershell -NoProfile -ExecutionPolicy Bypass -File "tools\run_live_report_triage_once.ps1" -BaseUrl $BaseUrl
    } catch {
        "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') LOOP_ERROR $($_.Exception.Message)" |
            Add-Content -LiteralPath "docs\live_triage_loop.log" -Encoding UTF8
    }
    Start-Sleep -Seconds $IntervalSeconds
}
