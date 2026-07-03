$ErrorActionPreference = "SilentlyContinue"

Write-Host "== Listening ports =="
$ports = 5000, 5001, 8080, 20241, 20242, 20243
foreach ($port in $ports) {
    $conn = Get-NetTCPConnection -State Listen -LocalPort $port | Select-Object -First 1
    if ($conn) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $($conn.OwningProcess)"
        "{0}: OK pid={1} {2}" -f $port, $conn.OwningProcess, $proc.CommandLine
    } else {
        "{0}: MISSING" -f $port
    }
}

Write-Host ""
Write-Host "== Startup task =="
Get-ScheduledTask -TaskName "Robotaxi B Machine Services" |
    Select-Object TaskName, State, TaskPath |
    Format-List

Write-Host ""
Write-Host "== Recent startup log =="
$log = "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\watchdog_logs\b_machine_startup.log"
if (Test-Path -LiteralPath $log) {
    Get-Content -LiteralPath $log -Tail 30
} else {
    "No log file: $log"
}
