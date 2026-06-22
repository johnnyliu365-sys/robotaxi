param(
    [string]$LogsPath = "docs\system_logs_latest_raw.json",
    [string]$MarkdownPath = "docs\attempt_timing_latest.md",
    [string]$JsonPath = "docs\attempt_timing_latest.json"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

function Parse-KvMessage {
    param([string]$Message)
    $result = [ordered]@{}
    foreach ($part in ($Message -split ";\s*")) {
        $index = $part.IndexOf("=")
        if ($index -le 0) { continue }
        $key = $part.Substring(0, $index).Trim()
        $value = $part.Substring($index + 1).Trim()
        if ($key.Length -gt 0) {
            $result[$key] = $value
        }
    }
    return $result
}

function To-Long {
    param($Value, [long]$Default = -1)
    if ($null -eq $Value) { return $Default }
    try {
        return [long]([string]$Value)
    } catch {
        return $Default
    }
}

function To-Bool {
    param($Value)
    if ($null -eq $Value) { return $false }
    return ([string]$Value).Trim().ToLowerInvariant() -in @("true", "1", "yes")
}

function Get-CountsObject {
    param([object[]]$Values)
    $result = [ordered]@{}
    $groups = @(
        $Values |
        Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } |
        Group-Object |
        Sort-Object @{ Expression = "Count"; Descending = $true }, Name
    )
    foreach ($group in $groups) {
        $result[$group.Name] = $group.Count
    }
    return [pscustomobject]$result
}

function Get-Percentile {
    param(
        [long[]]$SortedValues,
        [double]$Percentile
    )
    if ($SortedValues.Count -eq 0) { return $null }
    $rank = [math]::Ceiling($SortedValues.Count * $Percentile) - 1
    if ($rank -lt 0) { $rank = 0 }
    if ($rank -ge $SortedValues.Count) { $rank = $SortedValues.Count - 1 }
    return $SortedValues[$rank]
}

function Get-StatsObject {
    param([object[]]$Values)
    $clean = @(
        $Values |
            ForEach-Object { To-Long $_ } |
            Where-Object { $_ -ge 0 } |
            Sort-Object
    )
    if ($clean.Count -eq 0) {
        return [pscustomobject]@{
            count = 0
            avg = $null
            p50 = $null
            p75 = $null
            p90 = $null
            p95 = $null
            max = $null
        }
    }
    $avg = ($clean | Measure-Object -Average).Average
    return [pscustomobject]@{
        count = $clean.Count
        avg = [math]::Round($avg, 1)
        p50 = Get-Percentile $clean 0.50
        p75 = Get-Percentile $clean 0.75
        p90 = Get-Percentile $clean 0.90
        p95 = Get-Percentile $clean 0.95
        max = $clean[-1]
    }
}

function Parse-LogTime {
    param([string]$Value)
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    try {
        return [datetime]::ParseExact($Value.Trim(), "yyyy-MM-dd HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
    } catch {
        try { return [datetime]::Parse($Value.Trim()) } catch { return $null }
    }
}

function Format-StatsRow {
    param(
        [string]$Name,
        $Stats
    )
    return "| $Name | $($Stats.count) | $($Stats.avg) | $($Stats.p50) | $($Stats.p75) | $($Stats.p90) | $($Stats.p95) | $($Stats.max) |"
}

if (-not (Test-Path -LiteralPath $LogsPath)) {
    throw "Missing logs file: $LogsPath"
}

$raw = Get-Content -Raw -LiteralPath $LogsPath -Encoding UTF8 | ConvertFrom-Json
$logs = @($raw.data | Sort-Object @{ Expression = { To-Long $_.id 0 } })

$attemptEvents = New-Object System.Collections.Generic.List[object]
$attemptMap = [ordered]@{}
$automationEvents = New-Object System.Collections.Generic.List[object]
$ingestUpdates = New-Object System.Collections.Generic.List[object]
$competitionEvents = New-Object System.Collections.Generic.List[object]

foreach ($log in $logs) {
    $tag = [string]$log.tag
    $message = [string]$log.message
    $kv = $null

    if ($tag -eq "ATTEMPT_RECORD") {
        $kv = Parse-KvMessage $message
        $attemptId = [string]$kv["attempt_id"]
        if ([string]::IsNullOrWhiteSpace($attemptId)) { continue }
        if (-not $attemptMap.Contains($attemptId)) {
            $attemptMap[$attemptId] = [ordered]@{
                attempt_id = $attemptId
                order_id = ""
                group = ""
                received_at_ms = -1L
                grid_shown_at_ms = -1L
                user_clicked_at_ms = -1L
                eta_ready_at_ms = -1L
                notification_to_grid_ms = -1L
                notification_to_click_ms = -1L
                grid_to_click_ms = -1L
                click_to_eta_ready_ms = -1L
                send_result = ""
                hold_reason = ""
                fallback = ""
                eta_source = ""
                events = New-Object System.Collections.Generic.List[string]
                first_log_id = To-Long $log.id 0
                last_log_id = To-Long $log.id 0
            }
        }
        $record = $attemptMap[$attemptId]
        $record.events.Add([string]$kv["event"])
        $record.last_log_id = To-Long $log.id $record.last_log_id

        foreach ($field in @("order_id", "group", "send_result", "hold_reason", "fallback", "eta_source")) {
            if ($kv.Contains($field)) {
                $value = [string]$kv[$field]
                if (-not [string]::IsNullOrWhiteSpace($value) -and $value -ne "none") {
                    $record[$field] = $value
                }
            }
        }
        foreach ($field in @("received_at_ms", "grid_shown_at_ms", "user_clicked_at_ms", "eta_ready_at_ms", "notification_to_grid_ms", "notification_to_click_ms", "grid_to_click_ms", "click_to_eta_ready_ms")) {
            if ($kv.Contains($field)) {
                $value = To-Long $kv[$field]
                if ($value -ge 0) {
                    $record[$field] = $value
                }
            }
        }
        $attemptEvents.Add([pscustomobject]@{
            id = To-Long $log.id 0
            timestamp = [string]$log.timestamp
            attempt_id = $attemptId
            event = [string]$kv["event"]
            order_id = [string]$kv["order_id"]
        })
    } elseif ($tag -eq "AUTOMATION_TIMING") {
        $kv = Parse-KvMessage $message
        $automationEvents.Add([pscustomobject]@{
            id = To-Long $log.id 0
            timestamp = [string]$log.timestamp
            attempt_id = [string]$kv["attempt_id"]
            order_id = [string]$kv["order_id"]
            stage = [string]$kv["stage"]
            occurred_at_ms = To-Long $kv["occurred_at_ms"]
            click_to_stage_ms = To-Long $kv["click_to_stage_ms"]
            grid_to_stage_ms = To-Long $kv["grid_to_stage_ms"]
            group = [string]$kv["group"]
            detail = [string]$kv["detail"]
        })
    } elseif ($tag -eq "INGEST_UPDATE_TIMING") {
        $kv = Parse-KvMessage $message
        $ingestUpdates.Add([pscustomobject]@{
            id = To-Long $log.id 0
            timestamp = [string]$log.timestamp
            notification_key = [string]$kv["notification_key"]
            first_ingest_sequence = To-Long $kv["first_ingest_sequence"]
            update_ingest_sequence = To-Long $kv["update_ingest_sequence"]
            delta_ms = To-Long $kv["delta_ms"]
            first_completeness_score = To-Long $kv["first_completeness_score"]
            update_completeness_score = To-Long $kv["update_completeness_score"]
            recovered = To-Bool $kv["recovered"]
            decision_changed = To-Bool $kv["decision_changed"]
        })
    } elseif ($tag -eq "COMPETITION_AUDIT") {
        $kv = Parse-KvMessage $message
        $competitionEvents.Add([pscustomobject]@{
            id = To-Long $log.id 0
            timestamp = [string]$log.timestamp
            order_id = [string]$kv["order_id"]
            delta_ms = To-Long $kv["delta_ms"]
            group = [string]$kv["group"]
            reply_sender = [string]$kv["reply_sender"]
        })
    }
}

$attempts = @(
    foreach ($item in $attemptMap.GetEnumerator()) {
        $record = $item.Value
        if ($record.notification_to_grid_ms -lt 0 -and $record.received_at_ms -gt 0 -and $record.grid_shown_at_ms -gt 0) {
            $record.notification_to_grid_ms = $record.grid_shown_at_ms - $record.received_at_ms
        }
        if ($record.notification_to_click_ms -lt 0 -and $record.received_at_ms -gt 0 -and $record.user_clicked_at_ms -gt 0) {
            $record.notification_to_click_ms = $record.user_clicked_at_ms - $record.received_at_ms
        }
        if ($record.grid_to_click_ms -lt 0 -and $record.grid_shown_at_ms -gt 0 -and $record.user_clicked_at_ms -gt 0) {
            $record.grid_to_click_ms = $record.user_clicked_at_ms - $record.grid_shown_at_ms
        }
        if ($record.click_to_eta_ready_ms -lt 0 -and $record.user_clicked_at_ms -gt 0 -and $record.eta_ready_at_ms -gt 0) {
            $record.click_to_eta_ready_ms = $record.eta_ready_at_ms - $record.user_clicked_at_ms
        }
        [pscustomobject]$record
    }
)

$competitionByOrder = @{}
foreach ($event in $competitionEvents) {
    if ([string]::IsNullOrWhiteSpace($event.order_id) -or $event.delta_ms -lt 0) { continue }
    if (-not $competitionByOrder.ContainsKey($event.order_id) -or $event.delta_ms -lt $competitionByOrder[$event.order_id]) {
        $competitionByOrder[$event.order_id] = $event.delta_ms
    }
}

$competitionMatches = @(
    foreach ($attempt in $attempts) {
        if ([string]::IsNullOrWhiteSpace($attempt.order_id)) { continue }
        if (-not $competitionByOrder.ContainsKey($attempt.order_id)) { continue }
        if ($attempt.click_to_eta_ready_ms -lt 0) { continue }
        $competitionDelta = [long]$competitionByOrder[$attempt.order_id]
        [pscustomobject]@{
            attempt_id = $attempt.attempt_id
            order_id = $attempt.order_id
            click_to_eta_ready_ms = $attempt.click_to_eta_ready_ms
            competition_delta_ms = $competitionDelta
            eta_slower_than_competition = ($attempt.click_to_eta_ready_ms -gt $competitionDelta)
            margin_ms = $attempt.click_to_eta_ready_ms - $competitionDelta
        }
    }
)

$logTimes = @($logs | ForEach-Object { Parse-LogTime ([string]$_.timestamp) } | Where-Object { $null -ne $_ })
$startTime = if ($logTimes.Count -gt 0) { ($logTimes | Measure-Object -Minimum).Minimum } else { $null }
$endTime = if ($logTimes.Count -gt 0) { ($logTimes | Measure-Object -Maximum).Maximum } else { $null }
$spanHours = if ($null -ne $startTime -and $null -ne $endTime) {
    [math]::Round(($endTime - $startTime).TotalHours, 2)
} else {
    0
}

$attemptTiming = [pscustomobject]@{
    notification_to_grid_ms = Get-StatsObject ($attempts | ForEach-Object { $_.notification_to_grid_ms })
    notification_to_click_ms = Get-StatsObject ($attempts | ForEach-Object { $_.notification_to_click_ms })
    grid_to_click_ms = Get-StatsObject ($attempts | ForEach-Object { $_.grid_to_click_ms })
    click_to_eta_ready_ms = Get-StatsObject ($attempts | ForEach-Object { $_.click_to_eta_ready_ms })
}

$automationStageTimingMap = [ordered]@{}
foreach ($group in ($automationEvents | Where-Object { -not [string]::IsNullOrWhiteSpace($_.stage) } | Group-Object stage | Sort-Object Name)) {
    $automationStageTimingMap[$group.Name] = Get-StatsObject ($group.Group | ForEach-Object { $_.click_to_stage_ms })
}
$automationStageTiming = [pscustomobject]$automationStageTimingMap

$automationKeyTiming = [pscustomobject]@{
    click_to_line_input_found_ms = Get-StatsObject ($automationEvents | Where-Object { $_.stage -eq "line_input_found" } | ForEach-Object { $_.click_to_stage_ms })
    click_to_mention_completed_ms = Get-StatsObject ($automationEvents | Where-Object { $_.stage -eq "mention_completed" } | ForEach-Object { $_.click_to_stage_ms })
    click_to_road_pasted_ms = Get-StatsObject ($automationEvents | Where-Object { $_.stage -eq "road_pasted" } | ForEach-Object { $_.click_to_stage_ms })
    click_to_eta_pasted_ms = Get-StatsObject ($automationEvents | Where-Object { $_.stage -eq "eta_pasted" } | ForEach-Object { $_.click_to_stage_ms })
    click_to_send_clicked_ms = Get-StatsObject ($automationEvents | Where-Object { $_.stage -eq "send_clicked" } | ForEach-Object { $_.click_to_stage_ms })
}

$ingestTiming = [pscustomobject]@{
    delta_ms = Get-StatsObject ($ingestUpdates | ForEach-Object { $_.delta_ms })
    recovered_count = @($ingestUpdates | Where-Object { $_.recovered }).Count
    decision_changed_count = @($ingestUpdates | Where-Object { $_.decision_changed }).Count
    recovered_rate = if ($ingestUpdates.Count -gt 0) { [math]::Round((@($ingestUpdates | Where-Object { $_.recovered }).Count / $ingestUpdates.Count) * 100, 2) } else { 0 }
    decision_changed_rate = if ($ingestUpdates.Count -gt 0) { [math]::Round((@($ingestUpdates | Where-Object { $_.decision_changed }).Count / $ingestUpdates.Count) * 100, 2) } else { 0 }
}

$competitionSummary = [pscustomobject]@{
    delta_ms = Get-StatsObject ($competitionEvents | ForEach-Object { $_.delta_ms })
    matched_attempt_count = $competitionMatches.Count
    eta_slower_than_competition_count = @($competitionMatches | Where-Object { $_.eta_slower_than_competition }).Count
    eta_slower_than_competition_rate = if ($competitionMatches.Count -gt 0) {
        [math]::Round((@($competitionMatches | Where-Object { $_.eta_slower_than_competition }).Count / $competitionMatches.Count) * 100, 2)
    } else {
        0
    }
}

$readiness = [pscustomobject]@{
    minimum_judgement = ($attempts.Count -ge 200 -and $ingestUpdates.Count -ge 20)
    initial_tuning = ($attempts.Count -ge 500 -and $spanHours -ge 4)
    strong_280ms_decision = ($attempts.Count -ge 1000 -and $ingestUpdates.Count -ge 80)
    notes = @(
        "minimum_judgement requires >=200 attempts and >=20 ingest update timing rows",
        "initial_tuning requires >=500 attempts and >=4 hours of logs",
        "strong_280ms_decision requires >=1000 attempts and >=80 ingest update timing rows"
    )
}

$result = [pscustomobject]@{
    generated_at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
    source = $LogsPath
    log_count = $logs.Count
    time_range = [pscustomobject]@{
        start = if ($null -ne $startTime) { $startTime.ToString("yyyy-MM-dd HH:mm:ss") } else { "" }
        end = if ($null -ne $endTime) { $endTime.ToString("yyyy-MM-dd HH:mm:ss") } else { "" }
        span_hours = $spanHours
    }
    counts = [pscustomobject]@{
        attempts = $attempts.Count
        attempt_events = $attemptEvents.Count
        automation_events = $automationEvents.Count
        ingest_updates = $ingestUpdates.Count
        competition_events = $competitionEvents.Count
    }
    attempt_event_counts = Get-CountsObject ($attemptEvents | ForEach-Object { $_.event })
    automation_stage_counts = Get-CountsObject ($automationEvents | ForEach-Object { $_.stage })
    final_action_counts = Get-CountsObject ($attempts | ForEach-Object { $_.send_result })
    hold_reason_counts = Get-CountsObject ($attempts | ForEach-Object { $_.hold_reason })
    eta_source_counts = Get-CountsObject ($attempts | ForEach-Object { $_.eta_source })
    attempt_timing = $attemptTiming
    automation_key_timing = $automationKeyTiming
    automation_stage_timing = $automationStageTiming
    ingest_timing = $ingestTiming
    competition = $competitionSummary
    readiness = $readiness
}

$result | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $JsonPath -Encoding UTF8

$md = New-Object System.Collections.Generic.List[string]
$md.Add("# Attempt Timing / Ingest Update Report")
$md.Add("")
$md.Add("- Generated: $($result.generated_at)")
$md.Add("- Source: $LogsPath")
$md.Add("- Time range: $($result.time_range.start) ~ $($result.time_range.end) ($($result.time_range.span_hours) hours)")
$md.Add("")
$md.Add("## Summary")
$md.Add("")
$md.Add("| Metric | Count |")
$md.Add("|---|---:|")
$md.Add("| Logs | $($result.log_count) |")
$md.Add("| Attempts | $($result.counts.attempts) |")
$md.Add("| Attempt events | $($result.counts.attempt_events) |")
$md.Add("| Automation timing events | $($result.counts.automation_events) |")
$md.Add("| Ingest update rows | $($result.counts.ingest_updates) |")
$md.Add("| Competition audit rows | $($result.counts.competition_events) |")
$md.Add("")
$md.Add("## Attempt Timing")
$md.Add("")
$md.Add("| Metric | Count | Avg | P50 | P75 | P90 | P95 | Max |")
$md.Add("|---|---:|---:|---:|---:|---:|---:|---:|")
$md.Add((Format-StatsRow "notification_to_grid_ms" $result.attempt_timing.notification_to_grid_ms))
$md.Add((Format-StatsRow "notification_to_click_ms" $result.attempt_timing.notification_to_click_ms))
$md.Add((Format-StatsRow "grid_to_click_ms" $result.attempt_timing.grid_to_click_ms))
$md.Add((Format-StatsRow "click_to_eta_ready_ms" $result.attempt_timing.click_to_eta_ready_ms))
$md.Add("")
$md.Add("## Automation Timing")
$md.Add("")
$md.Add("Key stages:")
$md.Add("")
$md.Add("| Metric | Count | Avg | P50 | P75 | P90 | P95 | Max |")
$md.Add("|---|---:|---:|---:|---:|---:|---:|---:|")
$md.Add((Format-StatsRow "click_to_line_input_found_ms" $result.automation_key_timing.click_to_line_input_found_ms))
$md.Add((Format-StatsRow "click_to_mention_completed_ms" $result.automation_key_timing.click_to_mention_completed_ms))
$md.Add((Format-StatsRow "click_to_road_pasted_ms" $result.automation_key_timing.click_to_road_pasted_ms))
$md.Add((Format-StatsRow "click_to_eta_pasted_ms" $result.automation_key_timing.click_to_eta_pasted_ms))
$md.Add((Format-StatsRow "click_to_send_clicked_ms" $result.automation_key_timing.click_to_send_clicked_ms))
$md.Add("")
$md.Add("All stages:")
$md.Add("")
$md.Add("| Stage | Count | Avg | P50 | P75 | P90 | P95 | Max |")
$md.Add("|---|---:|---:|---:|---:|---:|---:|---:|")
foreach ($prop in ($result.automation_stage_timing.PSObject.Properties | Sort-Object Name)) {
    $md.Add((Format-StatsRow $prop.Name $prop.Value))
}
$md.Add("")
$md.Add("## Final Actions")
$md.Add("")
$md.Add('```json')
$md.Add(($result.final_action_counts | ConvertTo-Json -Compress))
$md.Add('```')
$md.Add("")
$md.Add("## Hold Reasons")
$md.Add("")
$md.Add('```json')
$md.Add(($result.hold_reason_counts | ConvertTo-Json -Compress))
$md.Add('```')
$md.Add("")
$md.Add("## ETA Source")
$md.Add("")
$md.Add('```json')
$md.Add(($result.eta_source_counts | ConvertTo-Json -Compress))
$md.Add('```')
$md.Add("")
$md.Add("## Competition Comparison")
$md.Add("")
$md.Add("| Metric | Value |")
$md.Add("|---|---:|")
$md.Add("| Competition matched attempts | $($result.competition.matched_attempt_count) |")
$md.Add("| ETA slower than competition count | $($result.competition.eta_slower_than_competition_count) |")
$md.Add("| ETA slower than competition rate | $($result.competition.eta_slower_than_competition_rate)% |")
$md.Add("")
$md.Add("| Competition delta | Count | Avg | P50 | P75 | P90 | P95 | Max |")
$md.Add("|---|---:|---:|---:|---:|---:|---:|---:|")
$md.Add((Format-StatsRow "competition_delta_ms" $result.competition.delta_ms))
$md.Add("")
$md.Add("## Ingest Update Timing")
$md.Add("")
$md.Add("| Metric | Value |")
$md.Add("|---|---:|")
$md.Add("| Recovered count | $($result.ingest_timing.recovered_count) |")
$md.Add("| Recovered rate | $($result.ingest_timing.recovered_rate)% |")
$md.Add("| Decision changed count | $($result.ingest_timing.decision_changed_count) |")
$md.Add("| Decision changed rate | $($result.ingest_timing.decision_changed_rate)% |")
$md.Add("")
$md.Add("| Ingest update delta | Count | Avg | P50 | P75 | P90 | P95 | Max |")
$md.Add("|---|---:|---:|---:|---:|---:|---:|---:|")
$md.Add((Format-StatsRow "update_delta_ms" $result.ingest_timing.delta_ms))
$md.Add("")
$md.Add("## Verification Readiness")
$md.Add("")
$md.Add("| Gate | Ready |")
$md.Add("|---|---|")
$md.Add("| Minimum judgement | $($result.readiness.minimum_judgement) |")
$md.Add("| Initial tuning | $($result.readiness.initial_tuning) |")
$md.Add("| Strong 280ms decision | $($result.readiness.strong_280ms_decision) |")
$md.Add("")
$md.Add("Rules:")
$md.Add("")
$md.Add("- Do not tune the 280ms buffer from text length alone.")
$md.Add("- Tune only when recovered / decision_changed rates justify the added grid delay.")
$md.Add("- Low order volume means competition pressure is higher; high order volume allows more precision only if recovery data proves value.")

$md | Set-Content -LiteralPath $MarkdownPath -Encoding UTF8

Write-Output "Wrote $MarkdownPath and $JsonPath"
