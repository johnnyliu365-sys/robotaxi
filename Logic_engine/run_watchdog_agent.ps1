$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

$Python = $env:ROBOTAXI_PYTHON
if (-not $Python) {
    $Python = "python"
}

& $Python ".\watchdog_agent.py"

