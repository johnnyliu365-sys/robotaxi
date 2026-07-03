param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
)

$ErrorActionPreference = "Stop"

$packageRoot = Join-Path $Root "ops_packages"
$aPackage = Join-Path $packageRoot "A_MACHINE_BACKEND_RUNTIME"
$bPackage = Join-Path $packageRoot "B_MACHINE_MAINTENANCE_RUNTIME"

function Reset-PackageDir([string]$Path) {
    $resolvedRoot = (Resolve-Path $Root).Path
    if (Test-Path -LiteralPath $Path) {
        $resolved = (Resolve-Path $Path).Path
        if (-not $resolved.StartsWith($resolvedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove path outside project root: $resolved"
        }
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
    New-Item -ItemType Directory -Path $Path | Out-Null
}

function Copy-FileIfExists([string]$RelativePath, [string]$DestRoot) {
    $src = Join-Path $Root $RelativePath
    if (-not (Test-Path -LiteralPath $src)) {
        Write-Warning "Missing file: $RelativePath"
        return
    }
    $dest = Join-Path $DestRoot $RelativePath
    $destDir = Split-Path -Parent $dest
    if (-not (Test-Path -LiteralPath $destDir)) {
        New-Item -ItemType Directory -Path $destDir | Out-Null
    }
    Copy-Item -LiteralPath $src -Destination $dest -Force
}

function Copy-DirIfExists([string]$RelativePath, [string]$DestRoot) {
    $src = Join-Path $Root $RelativePath
    if (-not (Test-Path -LiteralPath $src)) {
        Write-Warning "Missing directory: $RelativePath"
        return
    }
    $dest = Join-Path $DestRoot $RelativePath
    Copy-Item -LiteralPath $src -Destination $dest -Recurse -Force
    Get-ChildItem -LiteralPath $dest -Recurse -Directory -Force |
        Where-Object { $_.Name -eq "__pycache__" } |
        Remove-Item -Recurse -Force
}

function Write-PackageReadme([string]$Path, [string]$Title, [string]$Body) {
    $content = "# $Title`r`n`r`n$Body`r`n"
    Set-Content -LiteralPath (Join-Path $Path "README.md") -Value $content -Encoding UTF8
}

Reset-PackageDir $aPackage
Reset-PackageDir $bPackage

$commonBackendFiles = @(
    "Dockerfile",
    "requirements-backend.txt",
    ".dockerignore",
    "Reciever.py",
    "Reciever_Read.py",
    "backend_order_decision.py",
    "model_first_order_decision.py",
    "order_extraction_model_v2.py",
    "taiwan_stations.geojson",
    "taiwan_districts.geojson",
    "districts.geojson"
)

$aFiles = $commonBackendFiles + @(
    "docker-compose.a-machine.yml",
    "watch_dog.py",
    "keep_awake.ps1",
    "start_robotaxi_watchdog.cmd",
    "install_robotaxi_watchdog_startup.ps1"
)

$bFiles = $commonBackendFiles + @(
    "docker-compose.b-machine.yml",
    "docker-compose.yml",
    "watchdog_agent.py",
    "b_machine_services.py",
    "start_b_machine_services.cmd",
    "install_b_machine_startup_task.ps1",
    "check_b_machine_services.ps1",
    "start_b_machine_docker.cmd",
    "stop_b_machine_docker.cmd",
    "check_b_machine_docker.cmd",
    "keep_awake.ps1",
    "telegram_onboarding_bot.py",
    ".env.agent.local.example",
    ".env.onboarding.local.example",
    "report_reconstruction_model.py",
    "build_order_extraction_corrections.py",
    "evaluate_order_extraction_model_v2.py",
    "generate_order_extraction_model_v2_review.py",
    "context_reconstruct_reports.py",
    "diagnose_runtime_evidence_gap.py",
    "diagnose_replay_dispatch_matching.py",
    "replay_runtime_from_system_logs.py",
    "replay_runtime_from_runtime_events.py",
    "analyze_assignment_success.py",
    "build_assignment_review_queue.py",
    "summarize_dispatch_matching_samples.py",
    "analyze_location_trajectory_quality.py",
    "rebuild_clean_location_tracks.py",
    "export_clean_location_tracks_html.py",
    "sync_address_cache.py"
)

foreach ($file in $aFiles) { Copy-FileIfExists $file $aPackage }
foreach ($file in $bFiles) { Copy-FileIfExists $file $bPackage }

foreach ($pkg in @($aPackage, $bPackage)) {
    Copy-DirIfExists "backend_runtime_context" $pkg
    Copy-DirIfExists "data\order_extraction" $pkg
    Copy-DirIfExists "docs\claude_audit_2026-06-08" $pkg
    Copy-FileIfExists "docs\MACHINE_OPERATIONS_BOUNDARY.md" $pkg
    Copy-FileIfExists "docs\DOCKER_DEPLOYMENT.md" $pkg
    Copy-FileIfExists "docs\B_MACHINE_DOCKER_COMPOSE.md" $pkg
    Copy-FileIfExists "docs\ROBOTAXI_CLOUDFLARE_TUNNEL.md" $pkg
    Copy-FileIfExists "docs\COMMON_COMMANDS.md" $pkg
    Copy-FileIfExists "docs\WATCHDOG_HEARTBEAT.md" $pkg
}

Copy-DirIfExists "docker\cloudflared" $aPackage
Copy-DirIfExists "docker\cloudflared" $bPackage
Copy-DirIfExists "robotaxi_ml" $bPackage
Copy-DirIfExists "models" $bPackage

Write-PackageReadme $aPackage "A-machine backend runtime package" @"
Purpose: production driver backend runtime.

Owns: Reciever.py, Reciever_Read.py, watch_dog.py, keep_awake.ps1, robotaxi-api-a tunnel, api.rtx-helper.uk.

Do not add B-machine watchdog_agent.py, b_machine_services.py, robotaxi-dev-b tunnel, dispatch tunnel, or auto-start onboarding bot here.

Deploy target on A-machine: C:\Users\asus\Desktop\robotaxi

After copying changed files to A-machine, restart with start_robotaxi_watchdog.cmd.

Secrets and live data are intentionally excluded. Keep existing A-machine .env, DB, cloudflared credentials, and logs in place.
"@

Write-PackageReadme $bPackage "B-machine maintenance runtime package" @"
Purpose: development, diagnostics, replay, maintenance, and local dev gateway.

Owns: watchdog_agent.py, b_machine_services.py, robotaxi-dev-b tunnel, dispatch tunnel, replay/diagnostic scripts, ML learning support.

Normal startup: start_b_machine_services.cmd.

Docker startup: start_b_machine_docker.cmd.

Onboarding bot is included but must be started manually/profile-only to avoid Telegram 409 conflicts.

Secrets and live data are intentionally excluded. Keep local .env files, DB, cloudflared credentials, and logs outside this package.
"@

Write-Host "Generated:"
Write-Host "  $aPackage"
Write-Host "  $bPackage"
