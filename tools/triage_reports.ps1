param(
    [string]$InputPath = "docs\live_reports_latest_raw.json",
    [string]$MarkdownPath = "docs\report_triage_latest.md",
    [string]$JsonPath = "docs\report_triage_latest.json"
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

function Get-ClassifierText {
    param([string]$Text)
    $markers = @(
        "`n通知欄位摘要:",
        "`nNotificationEvidence"
    )
    $cut = $Text.Length
    foreach ($marker in $markers) {
        $index = $Text.IndexOf($marker)
        if ($index -ge 0 -and $index -lt $cut) {
            $cut = $index
        }
    }
    return $Text.Substring(0, $cut)
}

function Has-Any {
    param(
        [string]$Text,
        [string[]]$Patterns
    )
    foreach ($pattern in $Patterns) {
        if ($Text -match $pattern) { return $true }
    }
    return $false
}

function Count-Matches {
    param(
        [string]$Text,
        [string]$Pattern
    )
    return ([regex]::Matches($Text, $Pattern)).Count
}

function Parse-ReportTime {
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
        [int]$Limit = 180
    )
    $oneLine = ($Text -replace "\s+", " ").Trim()
    if ($oneLine.Length -gt $Limit) {
        return $oneLine.Substring(0, $Limit) + "..."
    }
    return $oneLine
}

function Classify-Report {
    param($Item)

    $message = Get-ClassifierText ([string]$Item.message)
    $content = Get-ContentBlock $message
    $reason = Get-AfterLabel $message "原因"
    $rules = Get-AfterLabel $message "規則"
    $parsedPickup = Get-AfterLabel $message "解析上車"
    $parsedDestination = Get-AfterLabel $message "解析下車"
    $groupName = Get-AfterLabel $message "來源"
    $truncatedFlag = Get-AfterLabel $message "疑似通知截斷"

    $hasPickupCue = Has-Any $content @("\[P_TAG\]", "上車", "銝", "⬆️", "🔺", "▲", "●")
    $hasDestinationCue = Has-Any $content @("\[D_TAG\]", "下車", "目地", "目的", "漎", "⬇️", "🔻", "▼")
    $destinationCueCount = Count-Matches $content "\[D_TAG\]|⬇️|漎|目地|目的|下車|到"
    $timeCount = Count-Matches $content "\b\d{4}\b|\d{1,2}[:：.]\d{2}"
    $lineCount = @(($content -split "`r?`n") | Where-Object { $_.Trim().Length -gt 0 }).Count
    $placeAliasClues = Has-Any "$content $parsedPickup" @("店", "館", "宿", "社區", "統領", "山水", "大學", "山莊", "旅館", "酒店", "KTV", "好樂迪", "錢櫃", "市場", "夜市", "醫院", "診所", "車站", "捷運")
    $mwPickupMissingDestination = $content -match "MW市區單" -and $hasPickupCue -and -not $hasDestinationCue
    $shortPickupOnly = $content -match "\[P_TAG\][：:\s●]*[一-龥]{1,2}$"
    $legacyPickupOnlyDropoffRisk =
        $reason -match "^parser_risk:.*DROPOFF_MISSING" -and
        -not [string]::IsNullOrWhiteSpace($parsedPickup) -and
        [string]::IsNullOrWhiteSpace($parsedDestination)
    $pickupLooksComplete =
        $parsedPickup -match "號|巷|弄|站|火車站|機場|航廈|社區|醫院|診所|學校|大學|飯店|酒店|KTV"
    $danglingDestinationCue =
        $content -match "(?m)^\s*(?:下|地)\s*$" -or
        $content -match "(?m)(?:\[D_TAG\]|目地|目的|下車)[：:\s]*(?:下|地|[一-龥]{1,2})\s*$"
    $blankDestinationCue =
        $content -match "(?m)(?:\[D_TAG\]|目地|目的|下車)[：:\s]*$"
    $shortOrTruncated = $truncatedFlag -match "是|true|True|TRUE" -or
        $reason -match "NOTIFICATION_TRUNCATED" -or
        $content.Length -lt 8 -or
        $content -match "^\d+\.\s*\[D_TAG\]" -or
        $danglingDestinationCue -or
        ($legacyPickupOnlyDropoffRisk -and -not $pickupLooksComplete) -or
        $shortPickupOnly -or
        $mwPickupMissingDestination
    $manyOrderBlocks = $lineCount -gt 5 -and ($destinationCueCount -ge 2 -or $timeCount -ge 2)

    $reportType = "UNKNOWN"
    $severity = "S2_MEDIUM"
    $reviewStatus = "needs_human"
    $action = "需要人工判讀後再決定是否轉成 parser 測試。"

    if ($message -match "SYSTEM_UNEXPECTED_ERROR|系統非預期|非預期錯誤|未預期錯誤|Exception|Traceback|NullPointerException|IllegalStateException|SQLiteException|HTTP 500|Internal Server Error|crash|閃退|崩潰|程式錯誤|資料庫寫入失敗|JSON parse") {
        $reportType = "SYSTEM_UNEXPECTED_ERROR"
        $severity = "S1_HIGH"
        $action = "系統或程式進入非預期錯誤，先查 APP/Reciever log、stack trace、HTTP response，不應先改 parser。"
    } elseif ($message -match "BUSINESS_RULE_BLOCKED|業務邏輯阻斷|業務規則阻擋|規則阻擋|依規則阻擋|只跳轉不搶|不自動搶|不符合鎖定群組|群組不符|派單員不符|未同意測試|缺少 Google API Key|缺少 API Key|ETA 失敗後不搶|通知截斷.*跳轉") {
        $reportType = "BUSINESS_RULE_BLOCKED"
        $severity = "S2_MEDIUM"
        $reviewStatus = "rule_blocked"
        $action = "系統依安全或業務規則正常阻擋；確認規則是否符合預期，不混入 parser 修正。"
    } elseif ($message -match "token|UID|auth|驗證") {
        $reportType = "TOKEN_AUTH_FAIL"
        $severity = "S1_HIGH"
        $action = "檢查 token/UID 綁定與 APP 版本，不應先改 parser。"
    } elseif ($message -match "timeout|ConnectTimeout|Tailscale|網路|upload|上傳|HTTPConnectionPool") {
        $reportType = "NETWORK_UPLOAD_FAIL"
        $severity = "S1_HIGH"
        $action = "檢查 A/B 機、Tailscale、watchdog 與離線 outbox。"
    } elseif ($message -match "GPS|定位|accuracy|軌跡|飄|偏移") {
        $reportType = "GPS_OFFSET"
        $action = "標記為軌跡品質問題，不混入派單 parser。"
    } elseif ($shortOrTruncated) {
        $reportType = "NOTIFICATION_TRUNCATED"
        $severity = "S1_HIGH"
        $reviewStatus = "blocked_missing_raw"
        $action = "疑似通知截斷或只收到片段，先保留 raw，不直接改 parser。"
    } elseif ($reason -eq "pickup_only_missing_dropoff" -or
        (
            $legacyPickupOnlyDropoffRisk -and
            $pickupLooksComplete -and
            -not $danglingDestinationCue -and
            (
                $blankDestinationCue -or
                -not $hasDestinationCue
            )
        ) -or (
        $Item.tag -eq "MANUAL_REPORT" -and
        -not [string]::IsNullOrWhiteSpace($parsedPickup) -and
        [string]::IsNullOrWhiteSpace($parsedDestination) -and
        -not $shortOrTruncated -and
        $lineCount -le 2 -and
        $content -match "路|街|大道|段|號|巷|弄|站|機場|航廈|社區|醫院|診所|學校|大學|飯店|酒店|KTV"
    )) {
        $reportType = "PICKUP_ONLY_NO_DROPOFF"
        $severity = "S3_INFO"
        $reviewStatus = "pickup_only_no_dropoff"
        $action = "單一上車地且缺下車地，不是 parser 錯誤；不得自動送出，等待完整單合併或人工確認。"
    } elseif ($message -match "ETA|Routes|Google|API|quota") {
        $reportType = "ETA_FAIL"
        $action = "檢查 API key、quota、座標有效性與 timeout。"
    } elseif ($manyOrderBlocks) {
        $reportType = "INTEGRATED_SPLIT_ERROR"
        $severity = "S1_HIGH"
        $action = "需要人工確認每筆上下車對應，再補整合單切割測試。"
    } elseif ($reason -eq "missing_pickup") {
        $reportType = "PARSER_MISSING_FIELD"
        if ($hasDestinationCue -and -not $hasPickupCue) {
            $action = "只有下車線索，應維持失敗或待人工，不可自動補上車。"
        } elseif ($content -match "MW市區單" -and $hasPickupCue -and -not $hasDestinationCue) {
            $action = "MW 缺下車或上車片段不足，發布前先標 needs_human。"
        } else {
            $action = "補上正確 expected 後，才可轉成測試。"
        }
    } elseif ($reason -eq "invalid_pickup") {
        if ($placeAliasClues) {
            $reportType = "PLACE_ALIAS_UNKNOWN"
            $action = "店名/地標型上下車點，應走別名或地理編碼審核，不只靠正則硬猜。"
        } else {
            $reportType = "PARSER_MISPARSE"
            $action = "若原文清楚，補 parser regression test。"
        }
    } elseif ($Item.tag -eq "FAILED_ORDER") {
        $reportType = "PARSER_FALSE_NEGATIVE"
        $severity = "S1_HIGH"
        $action = "是正式訂單卻未成功解析，優先人工確認 expected。"
    } elseif ($Item.tag -eq "MANUAL_REPORT") {
        $reportType = "UNKNOWN"
        $action = "手動報修需看使用者補充的正確答案。"
    }

    if ($reportType -eq "PARSER_MISSING_FIELD" -and -not $hasPickupCue -and -not $hasDestinationCue -and $content -match "MW市區單") {
        $reviewStatus = "ignored_non_order"
        $action = "MW 表頭/時間片段，不是成功訂單；發布前不應讓它進網格。"
    }

    [pscustomobject]@{
        source_log_id = $Item.id
        timestamp = $Item.timestamp
        tag = $Item.tag
        auth_code = $Item.auth_code
        report_type = $reportType
        severity = $severity
        review_status = $reviewStatus
        failure_reason = $reason
        parser_rules = $rules
        parsed_pickup = $parsedPickup
        parsed_destination = $parsedDestination
        group_name = $groupName
        content = $content
        action = $action
        merged_into_log_id = $null
        merged_destination = ""
    }
}

function Mark-ConsolidatedPickupOnlyDuplicates {
    param(
        [object[]]$Rows,
        [int]$WindowSeconds = 120
    )

    $completeOrders = @($Rows | Where-Object {
        $_.report_type -ne "NOTIFICATION_TRUNCATED" -and
        -not [string]::IsNullOrWhiteSpace([string]$_.parsed_pickup) -and
        -not [string]::IsNullOrWhiteSpace([string]$_.parsed_destination)
    })

    foreach ($candidate in @($Rows | Where-Object {
        $_.report_type -ne "NOTIFICATION_TRUNCATED" -and
        $_.failure_reason -in @("parser_risk:DROPOFF_MISSING", "pickup_only_missing_dropoff") -and
        -not [string]::IsNullOrWhiteSpace([string]$_.parsed_pickup) -and
        [string]::IsNullOrWhiteSpace([string]$_.parsed_destination)
    })) {
        $candidateTime = Parse-ReportTime ([string]$candidate.timestamp)
        if ($null -eq $candidateTime) { continue }

        $matchedCompletes = @($completeOrders |
            Where-Object {
                $completeTime = Parse-ReportTime ([string]$_.timestamp)
                if ($null -eq $completeTime) { return $false }
                $delta = ($candidateTime - $completeTime).TotalSeconds
                $_.source_log_id -ne $candidate.source_log_id -and
                $_.auth_code -eq $candidate.auth_code -and
                $_.group_name -eq $candidate.group_name -and
                $_.parsed_pickup -eq $candidate.parsed_pickup -and
                $delta -ge 0 -and $delta -le $WindowSeconds
            } |
            Sort-Object -Property @{ Expression = { Parse-ReportTime ([string]$_.timestamp) }; Descending = $true })
        $distinctDestinations = @($matchedCompletes |
            Select-Object -ExpandProperty parsed_destination -Unique)
        $matchedComplete = if ($distinctDestinations.Count -eq 1) {
            $matchedCompletes | Select-Object -First 1
        } else {
            $null
        }

        if ($null -ne $matchedComplete) {
            $candidate.report_type = "CONSOLIDATED_DUPLICATE"
            $candidate.severity = "S3_INFO"
            $candidate.review_status = "merged_complete_duplicate"
            $candidate.merged_into_log_id = $matchedComplete.source_log_id
            $candidate.merged_destination = $matchedComplete.parsed_destination
            $candidate.action = "上車地與 120 秒內先出現的完整訂單 #$($matchedComplete.source_log_id) 完全相同；本筆是濃縮重複，不列入需處理報修。"
        }
    }

    return $Rows
}

function Count-By {
    param(
        [object[]]$Rows,
        [string]$Property
    )
    $map = [ordered]@{}
    foreach ($group in ($Rows | Group-Object $Property | Sort-Object -Property @{ Expression = "Count"; Descending = $true }, Name)) {
        $map[$group.Name] = $group.Count
    }
    return $map
}

function Render-CountTable {
    param([hashtable]$Map)
    $lines = @()
    foreach ($key in $Map.Keys) {
        $lines += "| $key | $($Map[$key]) |"
    }
    return ($lines -join "`n")
}

$inputFullPath = Resolve-Path $InputPath
$raw = Get-Content -Raw -LiteralPath $inputFullPath | ConvertFrom-Json
$rows = @(Mark-ConsolidatedPickupOnlyDuplicates -Rows @($raw.data | ForEach-Object { Classify-Report $_ }))
$activeRows = @($rows | Where-Object { $_.review_status -ne "merged_complete_duplicate" })
$mergedDuplicateCount = @($rows | Where-Object { $_.review_status -eq "merged_complete_duplicate" }).Count

$summary = [ordered]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    input = $InputPath
    raw_total = $rows.Count
    total = $activeRows.Count
    merged_duplicate_count = $mergedDuplicateCount
    by_report_type = Count-By $activeRows "report_type"
    by_severity = Count-By $activeRows "severity"
    by_review_status = Count-By $activeRows "review_status"
}

$jsonPayload = [ordered]@{
    summary = $summary
    cases = $rows
}
$jsonPayload | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $JsonPath -Encoding UTF8

$s1Cases = @($activeRows | Where-Object { $_.severity -eq "S1_HIGH" } | Select-Object -First 40)
$needsHuman = @($activeRows | Where-Object { $_.review_status -eq "needs_human" } | Select-Object -First 40)
$mergedDuplicates = @($rows | Where-Object { $_.review_status -eq "merged_complete_duplicate" } | Select-Object -First 40)

$md = New-Object System.Collections.Generic.List[string]
$md.Add("# Robotaxi Report Triage")
$md.Add("")
$md.Add("Generated: ``$($summary.generated_at)``")
$md.Add("")
$md.Add("Input: ``$InputPath``")
$md.Add("")
$md.Add("## Summary")
$md.Add("")
$md.Add("| Metric | Count |")
$md.Add("|---|---:|")
$md.Add("| Raw report events | $($summary.raw_total) |")
$md.Add("| Reports requiring review | $($summary.total) |")
$md.Add("| Consolidated pickup-only duplicates | $($summary.merged_duplicate_count) |")
$md.Add("")
$md.Add("## By Report Type")
$md.Add("")
$md.Add("| Type | Count |")
$md.Add("|---|---:|")
$md.Add((Render-CountTable $summary.by_report_type))
$md.Add("")
$md.Add("## By Severity")
$md.Add("")
$md.Add("| Severity | Count |")
$md.Add("|---|---:|")
$md.Add((Render-CountTable $summary.by_severity))
$md.Add("")
$md.Add("## By Review Status")
$md.Add("")
$md.Add("| Review Status | Count |")
$md.Add("|---|---:|")
$md.Add((Render-CountTable $summary.by_review_status))
$md.Add("")
$md.Add("## S1 Cases")
$md.Add("")
foreach ($row in $s1Cases) {
    $md.Add("### #$($row.source_log_id) $($row.timestamp) $($row.report_type)")
    $md.Add("")
    $md.Add("- Group: ``$($row.group_name)``")
    $md.Add("- Failure: ``$(if ($row.failure_reason) { $row.failure_reason } else { "unknown" })``")
    $md.Add("- Parsed pickup: ``$($row.parsed_pickup)``")
    $md.Add("- Parsed destination: ``$($row.parsed_destination)``")
    $md.Add("- Action: $($row.action)")
    $md.Add("")
    $md.Add('```text')
    $md.Add($row.content)
    $md.Add('```')
    $md.Add("")
}
$md.Add("## Needs Human Review Samples")
$md.Add("")
foreach ($row in $needsHuman) {
    $md.Add("### #$($row.source_log_id) $($row.timestamp) $($row.report_type)")
    $md.Add("")
    $md.Add("- Group: ``$($row.group_name)``")
    $md.Add("- Failure: ``$(if ($row.failure_reason) { $row.failure_reason } else { "unknown" })``")
    $md.Add("- Action: $($row.action)")
    $md.Add("")
    $md.Add('```text')
    $md.Add((Compact $row.content 700))
    $md.Add('```')
    $md.Add("")
}
$md.Add("## Consolidated Pickup-Only Duplicates")
$md.Add("")
foreach ($row in $mergedDuplicates) {
    $md.Add("### #$($row.source_log_id) merged into #$($row.merged_into_log_id)")
    $md.Add("")
    $md.Add("- Group: ``$($row.group_name)``")
    $md.Add("- Pickup: ``$($row.parsed_pickup)``")
    $md.Add("- Matched destination: ``$($row.merged_destination)``")
    $md.Add("- Action: $($row.action)")
    $md.Add("")
}

$md -join "`n" | Set-Content -LiteralPath $MarkdownPath -Encoding UTF8

Write-Output "Report triage: raw=$($summary.raw_total) review=$($summary.total) merged=$($summary.merged_duplicate_count)"
Write-Output "Markdown: $MarkdownPath"
Write-Output "JSON: $JsonPath"







