param(
    [string]$ReportsPath = "docs\live_reports_latest_raw.json",
    [string]$LogsPath = "docs\system_logs_latest_raw.json",
    [int]$WindowSeconds = 120,
    [string]$MarkdownPath = "docs\report_raw_correlation_latest.md",
    [string]$JsonPath = "docs\report_raw_correlation_latest.json"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-AfterLabel {
    param(
        [string]$Text,
        [string]$Label
    )
    foreach ($line in ($Text -split "`r?`n")) {
        if ($line.StartsWith("${Label}:") -or $line.StartsWith("${Label}：")) {
            return $line.Substring($Label.Length + 1).Trim()
        }
    }
    return ""
}

function Get-ContentBlock {
    param([string]$Text)
    $marker = "內容:"
    $start = $Text.IndexOf($marker)
    if ($start -lt 0) { return "" }
    $start += $marker.Length
    $candidates = @(@(
        $Text.IndexOf("`n發現符號:", $start),
        $Text.IndexOf("`n解析上車:", $start)
    ) | Where-Object { $_ -ge 0 })
    $end = if ($candidates.Count -gt 0) {
        ($candidates | Measure-Object -Minimum).Minimum
    } else {
        $Text.Length
    }
    return $Text.Substring($start, $end - $start).Trim()
}

function Get-MultilineField {
    param(
        [string]$Text,
        [string]$Label,
        [string[]]$StopLabels
    )
    $markerA = "${Label}:"
    $markerB = "${Label}："
    $start = $Text.IndexOf($markerA)
    $markerLength = $markerA.Length
    if ($start -lt 0) {
        $start = $Text.IndexOf($markerB)
        $markerLength = $markerB.Length
    }
    if ($start -lt 0) { return "" }
    $start += $markerLength
    $candidates = @()
    foreach ($stop in $StopLabels) {
        $a = $Text.IndexOf("`n${stop}:", $start)
        if ($a -ge 0) { $candidates += $a }
        $b = $Text.IndexOf("`n${stop}：", $start)
        if ($b -ge 0) { $candidates += $b }
    }
    $end = if ($candidates.Count -gt 0) {
        ($candidates | Measure-Object -Minimum).Minimum
    } else {
        $Text.Length
    }
    return $Text.Substring($start, $end - $start).Trim()
}

function Parse-Time {
    param([string]$Value)
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    try {
        return [datetime]::ParseExact($Value.Trim(), "yyyy-MM-dd HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
    } catch {
        try { return [datetime]::Parse($Value.Trim()) } catch { return $null }
    }
}

function Compact {
    param(
        [string]$Text,
        [int]$Limit = 300
    )
    $oneLine = ($Text -replace "\s+", " ").Trim()
    if ($oneLine.Length -gt $Limit) { return $oneLine.Substring(0, $Limit) + "..." }
    return $oneLine
}

function Score-Candidate {
    param(
        [string]$ReportContent,
        [string]$ReportGroup,
        [string]$CandidateMessage,
        [string]$CandidateTag,
        [int]$DeltaSeconds
    )
    $score = 0
    if ($CandidateMessage.Contains($ReportContent) -and $ReportContent.Length -gt 0) { $score += 30 }
    if ($ReportGroup -and $CandidateMessage.Contains($ReportGroup)) { $score += 30 }
    if ($CandidateTag -eq "RAW_NOTIFICATION") { $score += 100 }
    if ($CandidateMessage -match "原文全文") { $score += 100 }
    if ($CandidateMessage -match "raw") { $score += 40 }
    if ($CandidateMessage -match "內容|解析上車|解析下車|群組") { $score += 5 }
    $score += [Math]::Max(0, 30 - [Math]::Abs($DeltaSeconds))
    return $score
}

$reportsRaw = Get-Content -Raw -LiteralPath (Resolve-Path $ReportsPath) | ConvertFrom-Json
$logsRaw = Get-Content -Raw -LiteralPath (Resolve-Path $LogsPath) | ConvertFrom-Json

$logs = @($logsRaw.data | ForEach-Object {
    [pscustomobject]@{
        id = $_.id
        tag = $_.tag
        auth_code = $_.auth_code
        timestamp = $_.timestamp
        time = Parse-Time $_.timestamp
        message = [string]$_.message
    }
} | Where-Object { $null -ne $_.time })

$correlated = @()
foreach ($report in $reportsRaw.data) {
    $reportTime = Parse-Time $report.timestamp
    if ($null -eq $reportTime) { continue }
    $message = [string]$report.message
    $content = Get-ContentBlock $message
    $embeddedRaw = Get-MultilineField $message "原文全文" @("解析片段", "內容", "發現符號", "解析上車", "解析下車", "原因", "規則", "來源")
    $group = Get-AfterLabel $message "來源"
    $reason = Get-AfterLabel $message "原因"
    $parsedPickup = Get-AfterLabel $message "解析上車"
    $parsedDestination = Get-AfterLabel $message "解析下車"

    $candidates = @(
        $logs | Where-Object {
            $delta = [Math]::Abs(($_.time - $reportTime).TotalSeconds)
            $delta -le $WindowSeconds -and $_.id -ne $report.id
        } | ForEach-Object {
            $deltaSigned = [int]($_.time - $reportTime).TotalSeconds
            [pscustomobject]@{
                id = $_.id
                tag = $_.tag
                timestamp = $_.timestamp
                delta_seconds = $deltaSigned
                score = Score-Candidate $content $group $_.message $_.tag $deltaSigned
                message = $_.message
            }
        } | Sort-Object -Property @{ Expression = "score"; Descending = $true }, @{ Expression = { [Math]::Abs($_.delta_seconds) }; Descending = $false } | Select-Object -First 5
    )

    $best = $candidates | Select-Object -First 1
    $matchQuality = if ($embeddedRaw) {
        "embedded_raw"
    } elseif ($null -eq $best) {
        "none"
    } elseif ($best.score -ge 120 -and ($best.tag -eq "RAW_NOTIFICATION" -or $best.message -match "原文全文")) {
        "strong"
    } elseif ($best.score -ge 45) {
        "weak"
    } else {
        "nearby_only"
    }

    $correlated += [pscustomobject]@{
        source_log_id = $report.id
        timestamp = $report.timestamp
        tag = $report.tag
        auth_code = $report.auth_code
        group_name = $group
        failure_reason = $reason
        parsed_pickup = $parsedPickup
        parsed_destination = $parsedDestination
        failed_excerpt = $content
        embedded_raw_text = $embeddedRaw
        match_quality = $matchQuality
        best_candidate = $best
        candidates = $candidates
    }
}

$summary = [ordered]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    window_seconds = $WindowSeconds
    reports = $correlated.Count
    by_match_quality = [ordered]@{}
}
foreach ($group in ($correlated | Group-Object match_quality | Sort-Object -Property @{ Expression = "Count"; Descending = $true }, Name)) {
    $summary.by_match_quality[$group.Name] = $group.Count
}

[ordered]@{
    summary = $summary
    cases = $correlated
} | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $JsonPath -Encoding UTF8

$md = New-Object System.Collections.Generic.List[string]
$md.Add("# Report To Raw Log Correlation")
$md.Add("")
$md.Add("Generated: ``$($summary.generated_at)``")
$md.Add("")
$md.Add("Window: ``+/- $WindowSeconds seconds``")
$md.Add("")
$md.Add("## Summary")
$md.Add("")
$md.Add("| Match Quality | Count |")
$md.Add("|---|---:|")
foreach ($key in $summary.by_match_quality.Keys) {
    $md.Add("| $key | $($summary.by_match_quality[$key]) |")
}
$md.Add("")
$md.Add("## Weak Or Missing Raw Matches")
$md.Add("")
foreach ($row in ($correlated | Where-Object { $_.match_quality -ne "strong" } | Select-Object -First 80)) {
    $md.Add("### #$($row.source_log_id) $($row.timestamp) $($row.match_quality)")
    $md.Add("")
    $md.Add("- Group: ``$($row.group_name)``")
    $md.Add("- Failure: ``$(if ($row.failure_reason) { $row.failure_reason } else { "unknown" })``")
    $md.Add("- Parsed pickup: ``$($row.parsed_pickup)``")
    $md.Add("- Parsed destination: ``$($row.parsed_destination)``")
    $md.Add("")
    $md.Add("Failed excerpt:")
    $md.Add("")
    $md.Add('```text')
    $md.Add($row.failed_excerpt)
    $md.Add('```')
    if ($row.best_candidate) {
        $md.Add("")
        $md.Add("Best nearby candidate: ``#$($row.best_candidate.id) $($row.best_candidate.timestamp) $($row.best_candidate.tag) delta=$($row.best_candidate.delta_seconds)s score=$($row.best_candidate.score)``")
        $md.Add("")
        $md.Add('```text')
        $md.Add((Compact $row.best_candidate.message 900))
        $md.Add('```')
    }
    $md.Add("")
}

$md -join "`n" | Set-Content -LiteralPath $MarkdownPath -Encoding UTF8

Write-Output "Correlation reports=$($summary.reports) window=$WindowSeconds"
Write-Output "Markdown: $MarkdownPath"
Write-Output "JSON: $JsonPath"
