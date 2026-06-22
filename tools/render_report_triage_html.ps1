param(
    [string]$TriagePath = "docs\report_triage_latest.json",
    [string]$CorrelationPath = "docs\report_raw_correlation_latest.json",
    [string]$HtmlPath = "docs\report_triage_dashboard_latest.html"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Encode-Html {
    param([object]$Value)
    if ($null -eq $Value) { return "" }
    return [System.Net.WebUtility]::HtmlEncode([string]$Value)
}

function Get-DisplayLabel {
    param([string]$Value)
    $labels = @{
        "UNKNOWN" = "待人工判讀"
        "NOTIFICATION_TRUNCATED" = "通知截斷"
        "SYSTEM_UNEXPECTED_ERROR" = "系統異常"
        "BUSINESS_RULE_BLOCKED" = "規則阻擋"
        "TOKEN_AUTH_FAIL" = "驗證失敗"
        "NETWORK_UPLOAD_FAIL" = "網路/上傳失敗"
        "GPS_OFFSET" = "定位偏移"
        "ETA_FAIL" = "ETA 失敗"
        "INTEGRATED_SPLIT_ERROR" = "整合單切割"
        "PARSER_MISSING_FIELD" = "缺少欄位"
        "PARSER_MISPARSE" = "解析錯置"
        "PLACE_ALIAS_UNKNOWN" = "未知地標"
        "PARSER_FALSE_NEGATIVE" = "漏判訂單"
        "CONSOLIDATED_DUPLICATE" = "完整單重複"
        "PICKUP_ONLY_NO_DROPOFF" = "單一上車地 / 缺下車地"
        "S1_HIGH" = "高風險"
        "S2_MEDIUM" = "需檢查"
        "S3_INFO" = "資訊"
        "needs_human" = "待人工判讀"
        "blocked_missing_raw" = "缺失原文 / 禁止推導"
        "merged_complete_duplicate" = "已併入完整訂單"
        "rule_blocked" = "依規則阻擋"
        "ignored_non_order" = "忽略非訂單"
        "embedded_raw" = "含原始通知"
        "strong" = "強匹配原文"
        "weak" = "弱匹配"
        "nearby_only" = "僅鄰近資料"
        "none" = "沒有原文"
    }
    if ($labels.ContainsKey($Value)) { return $labels[$Value] }
    return $Value
}

function Get-Count {
    param(
        [object]$Map,
        [string]$Name
    )
    if ($null -eq $Map) { return 0 }
    $property = $Map.PSObject.Properties[$Name]
    if ($null -eq $property) { return 0 }
    return [int]$property.Value
}

function Render-Bars {
    param(
        [object]$Map,
        [int]$Total
    )
    $bars = New-Object System.Collections.Generic.List[string]
    if ($null -ne $Map) {
        foreach ($property in $Map.PSObject.Properties) {
            $value = [int]$property.Value
            $percent = if ($Total -gt 0) { [Math]::Round(($value * 100.0) / $Total, 1) } else { 0 }
            $label = Encode-Html (Get-DisplayLabel $property.Name)
            $bars.Add("<div class=""bar-row""><div class=""bar-label"">$label</div><div class=""bar-track""><div class=""bar-fill"" style=""width:$percent%""></div></div><div class=""bar-count"">$value <span>$percent%</span></div></div>")
        }
    }
    return ($bars -join "`n")
}

function Get-StatusClass {
    param([string]$Value)
    switch ($Value) {
        "blocked_missing_raw" { return "danger" }
        "needs_human" { return "warning" }
        "merged_complete_duplicate" { return "good" }
        "pickup_only_no_dropoff" { return "muted" }
        "rule_blocked" { return "muted" }
        default { return "neutral" }
    }
}

$triage = Get-Content -Raw -LiteralPath (Resolve-Path $TriagePath) -Encoding UTF8 | ConvertFrom-Json
$correlation = Get-Content -Raw -LiteralPath (Resolve-Path $CorrelationPath) -Encoding UTF8 | ConvertFrom-Json
$cases = @($triage.cases)
$correlationById = @{}
foreach ($row in @($correlation.cases)) {
    $correlationById[[string]$row.source_log_id] = $row
}

$total = [int]$triage.summary.total
$rawTotal = if ($null -ne $triage.summary.PSObject.Properties["raw_total"]) { [int]$triage.summary.raw_total } else { $total }
$mergedCount = if ($null -ne $triage.summary.PSObject.Properties["merged_duplicate_count"]) { [int]$triage.summary.merged_duplicate_count } else { 0 }
$needsHuman = Get-Count $triage.summary.by_review_status "needs_human"
$blocked = Get-Count $triage.summary.by_review_status "blocked_missing_raw"
$embeddedRaw = Get-Count $correlation.summary.by_match_quality "embedded_raw"
$strongRaw = Get-Count $correlation.summary.by_match_quality "strong"
$manualCount = @($cases | Where-Object { $_.tag -eq "MANUAL_REPORT" }).Count
$rawEvidenceCount = $embeddedRaw + $strongRaw
$typeBars = Render-Bars $triage.summary.by_report_type $total
$statusBars = Render-Bars $triage.summary.by_review_status $total
$generatedAt = Encode-Html ([datetime]::Parse([string]$triage.summary.generated_at).ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss"))

$caseCards = New-Object System.Collections.Generic.List[string]
foreach ($row in $cases) {
    $id = [string]$row.source_log_id
    $matched = $correlationById[$id]
    $rawText = ""
    $rawQuality = "none"
    $rawTitle = "找不到可用原文"
    if ($null -ne $matched) {
        $rawQuality = [string]$matched.match_quality
        if (-not [string]::IsNullOrWhiteSpace([string]$matched.embedded_raw_text)) {
            $rawText = [string]$matched.embedded_raw_text
            $rawTitle = "通知內附原文"
        } elseif ($null -ne $matched.best_candidate -and -not [string]::IsNullOrWhiteSpace([string]$matched.best_candidate.message)) {
            $rawText = [string]$matched.best_candidate.message
            $rawTitle = "鄰近候選紀錄，需人工核對"
        }
    }

    $status = [string]$row.review_status
    $statusClass = Get-StatusClass $status
    $statusLabel = Encode-Html (Get-DisplayLabel $status)
    $reportTypeLabel = Encode-Html (Get-DisplayLabel ([string]$row.report_type))
    $qualityLabel = Encode-Html (Get-DisplayLabel $rawQuality)
    $pickup = if ([string]::IsNullOrWhiteSpace([string]$row.parsed_pickup)) { "未辨識" } else { [string]$row.parsed_pickup }
    $destination = if ([string]::IsNullOrWhiteSpace([string]$row.parsed_destination)) { "未辨識" } else { [string]$row.parsed_destination }
    $failure = if ([string]::IsNullOrWhiteSpace([string]$row.failure_reason)) { "未標記" } else { [string]$row.failure_reason }
    $rawBody = if ([string]::IsNullOrWhiteSpace($rawText)) { "沒有可核對的原始通知，禁止依慣例補完缺失資訊。" } else { $rawText }
    $searchText = Encode-Html ("$($row.group_name) $pickup $destination $failure $($row.content) $rawText")
    $mergedReference = if ($status -eq "merged_complete_duplicate") {
        "<p class=""merged-reference"">已併入完整訂單 <strong>#$($row.merged_into_log_id)</strong>，完整下車：$(Encode-Html $row.merged_destination)</p>"
    } else {
        ""
    }

    $caseCards.Add(@"
<details class="case" data-status="$(Encode-Html $status)" data-type="$(Encode-Html ([string]$row.report_type))" data-tag="$(Encode-Html ([string]$row.tag))" data-raw="$(Encode-Html $rawQuality)" data-search="$searchText">
  <summary>
    <div class="case-main">
      <span class="case-id">#$id</span>
      <strong>$(Encode-Html $row.group_name)</strong>
      <time>$(Encode-Html $row.timestamp)</time>
    </div>
    <div class="badges">
      <span class="badge $statusClass">$statusLabel</span>
      <span class="badge neutral">$reportTypeLabel</span>
      <span class="badge raw">$qualityLabel</span>
    </div>
  </summary>
  <div class="case-body">
    <section class="evidence-panel">
      <h3>解析結果</h3>
      $mergedReference
      <div class="route">
        <div class="route-point pickup"><span>上車</span><strong>$(Encode-Html $pickup)</strong></div>
        <div class="route-line"></div>
        <div class="route-point dropoff"><span>下車</span><strong>$(Encode-Html $destination)</strong></div>
      </div>
      <dl>
        <dt>失敗原因</dt><dd>$(Encode-Html $failure)</dd>
        <dt>Parser 規則</dt><dd>$(Encode-Html $row.parser_rules)</dd>
      </dl>
      <h4>解析取得片段</h4>
      <pre>$(Encode-Html $row.content)</pre>
    </section>
    <section class="raw-panel">
      <h3>$rawTitle</h3>
      <pre>$(Encode-Html $rawBody)</pre>
    </section>
    <aside class="action-panel $statusClass">
      <h3>判讀原則</h3>
      <p>$(Encode-Html $row.action)</p>
    </aside>
  </div>
</details>
"@)
}

$html = @"
<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Robotaxi 報修人工判讀</title>
<style>
:root {
  --bg: #f3f5f7;
  --surface: #ffffff;
  --text: #17212b;
  --muted: #687481;
  --line: #d9dee4;
  --teal: #087e73;
  --teal-soft: #e4f5f2;
  --amber: #a86400;
  --amber-soft: #fff2d7;
  --red: #b52932;
  --red-soft: #fdecee;
  --blue: #2364aa;
  --blue-soft: #eaf2fb;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  color: var(--text);
  background: var(--bg);
  font-family: "Microsoft JhengHei", "Noto Sans TC", Arial, sans-serif;
  font-size: 15px;
  line-height: 1.5;
}
.header {
  background: var(--surface);
  border-bottom: 1px solid var(--line);
}
.wrap {
  max-width: 1440px;
  margin: 0 auto;
  padding: 20px 24px;
}
h1 {
  margin: 0 0 5px;
  font-size: 25px;
  font-weight: 700;
}
.subtitle {
  color: var(--muted);
  margin: 0;
}
.privacy {
  color: var(--red);
  font-size: 13px;
  margin-top: 8px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 12px;
  margin: 20px 0;
}
.stat {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 14px 16px;
}
.stat label {
  display: block;
  color: var(--muted);
  font-size: 13px;
}
.stat strong {
  display: block;
  font-size: 30px;
  line-height: 1.15;
  margin-top: 4px;
}
.stat.danger strong { color: var(--red); }
.stat.warning strong { color: var(--amber); }
.stat.good strong { color: var(--teal); }
.charts {
  display: grid;
  grid-template-columns: repeat(2, minmax(300px, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}
.panel {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 15px 16px;
}
.panel h2 {
  margin: 0 0 13px;
  font-size: 16px;
}
.bar-row {
  display: grid;
  grid-template-columns: 125px 1fr 92px;
  align-items: center;
  gap: 10px;
  margin: 9px 0;
}
.bar-label { color: #394654; }
.bar-track {
  height: 12px;
  background: #e7ebef;
  border-radius: 3px;
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  background: var(--teal);
}
.bar-count {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.bar-count span { color: var(--muted); font-size: 12px; }
.toolbar {
  position: sticky;
  top: 0;
  z-index: 5;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  background: var(--bg);
  padding: 10px 0 12px;
}
.toolbar button {
  height: 38px;
  border: 1px solid var(--line);
  background: var(--surface);
  border-radius: 6px;
  padding: 0 13px;
  cursor: pointer;
  color: var(--text);
}
.toolbar button.active {
  border-color: var(--teal);
  background: var(--teal-soft);
  color: #06584f;
}
.toolbar input {
  margin-left: auto;
  width: min(330px, 100%);
  height: 38px;
  border: 1px solid var(--line);
  background: var(--surface);
  border-radius: 6px;
  padding: 0 12px;
  font-size: 14px;
}
.visible-count {
  color: var(--muted);
  font-size: 13px;
  margin: 1px 0 12px;
}
.case {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  margin-bottom: 9px;
  overflow: hidden;
}
.case summary {
  list-style: none;
  cursor: pointer;
  padding: 12px 14px;
  display: flex;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
}
.case summary::-webkit-details-marker { display: none; }
.case summary:before {
  content: "+";
  width: 20px;
  color: var(--muted);
  font-weight: 700;
}
.case[open] summary:before { content: "-"; }
.case-main {
  flex: 1;
  min-width: 240px;
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
.case-id {
  color: var(--blue);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.case-main time {
  color: var(--muted);
  font-size: 13px;
}
.badges {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}
.badge {
  border-radius: 4px;
  padding: 3px 8px;
  font-size: 12px;
  white-space: nowrap;
}
.badge.danger { color: var(--red); background: var(--red-soft); }
.badge.warning { color: var(--amber); background: var(--amber-soft); }
.badge.good { color: var(--teal); background: var(--teal-soft); }
.badge.neutral { color: #43515e; background: #edf0f3; }
.badge.raw { color: var(--blue); background: var(--blue-soft); }
.case-body {
  border-top: 1px solid var(--line);
  display: grid;
  grid-template-columns: minmax(280px, 0.85fr) minmax(300px, 1.15fr) 260px;
  gap: 12px;
  padding: 12px;
}
.case-body section, .action-panel {
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 12px;
  min-width: 0;
}
.case-body h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.case-body h4 {
  margin: 13px 0 6px;
  color: var(--muted);
  font-size: 13px;
}
.route {
  padding: 4px 0 13px;
}
.route-point {
  display: grid;
  grid-template-columns: 47px 1fr;
  gap: 8px;
  align-items: baseline;
}
.route-point span {
  color: var(--muted);
  font-size: 13px;
}
.route-point strong {
  overflow-wrap: anywhere;
}
.route-line {
  height: 14px;
  margin: 1px 0 1px 20px;
  border-left: 2px solid var(--line);
}
dl {
  display: grid;
  grid-template-columns: 70px 1fr;
  gap: 4px 8px;
  margin: 0;
  font-size: 13px;
}
.merged-reference {
  margin: 0 0 12px;
  padding: 8px 9px;
  color: #06584f;
  background: var(--teal-soft);
  border-radius: 5px;
  font-size: 13px;
}
dt { color: var(--muted); }
dd { margin: 0; overflow-wrap: anywhere; }
pre {
  margin: 0;
  padding: 10px;
  background: #f7f8fa;
  border: 1px solid #e5e9ed;
  border-radius: 5px;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: "Microsoft JhengHei", Consolas, monospace;
  font-size: 13px;
  max-height: 440px;
  overflow: auto;
}
.action-panel p { margin: 0; }
.action-panel.danger {
  background: var(--red-soft);
  border-color: #f3cbd0;
}
.action-panel.warning {
  background: var(--amber-soft);
  border-color: #f1d79c;
}
.action-panel.good {
  background: var(--teal-soft);
  border-color: #bce3dc;
}
.empty {
  display: none;
  background: var(--surface);
  border: 1px solid var(--line);
  padding: 24px;
  border-radius: 8px;
  text-align: center;
  color: var(--muted);
}
@media (max-width: 1080px) {
  .stats { grid-template-columns: repeat(2, minmax(140px, 1fr)); }
  .case-body { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .wrap { padding: 14px 12px; }
  .charts { grid-template-columns: 1fr; }
  .toolbar input { order: 2; margin-left: 0; width: 100%; }
  .case summary { align-items: flex-start; flex-wrap: wrap; }
  .badges { justify-content: flex-start; padding-left: 32px; }
}
</style>
</head>
<body>
<header class="header">
  <div class="wrap">
    <h1>Robotaxi 報修人工判讀</h1>
    <p class="subtitle">產生時間：$generatedAt　資料範圍以本輪匯入結果為準</p>
    <p class="privacy">本頁包含實際訂單地址與群組資訊，只供本機判讀，不對外分享。</p>
  </div>
</header>
<main class="wrap">
  <section class="stats" aria-label="統計摘要">
    <article class="stat"><label>原始報修事件</label><strong>$rawTotal</strong></article>
    <article class="stat"><label>需處理報修</label><strong>$total</strong></article>
    <article class="stat good"><label>已合併重複</label><strong>$mergedCount</strong></article>
    <article class="stat warning"><label>待人工判讀</label><strong>$needsHuman</strong></article>
    <article class="stat danger"><label>通知截斷 / 禁止補完</label><strong>$blocked</strong></article>
    <article class="stat good"><label>有原文可核對</label><strong>$rawEvidenceCount</strong></article>
    <article class="stat"><label>手動報修</label><strong>$manualCount</strong></article>
  </section>
  <section class="charts">
    <article class="panel">
      <h2>問題類型</h2>
      $typeBars
    </article>
    <article class="panel">
      <h2>處理狀態</h2>
      $statusBars
    </article>
  </section>
  <nav class="toolbar" aria-label="案例篩選">
    <button class="active" type="button" data-filter="active">需處理</button>
    <button type="button" data-filter="all">含已合併</button>
    <button type="button" data-filter="needs_human">待人工判讀</button>
    <button type="button" data-filter="blocked_missing_raw">通知截斷</button>
    <button type="button" data-filter="merged_complete_duplicate">已合併重複</button>
    <button type="button" data-filter="raw">有原文</button>
    <button type="button" data-filter="manual">手動報修</button>
    <input id="search" type="search" placeholder="搜尋地址、群組、原因或單號">
  </nav>
  <p class="visible-count">顯示 <strong id="visibleCount">$total</strong> / $rawTotal 筆原始事件</p>
  <section id="cases">
    $($caseCards -join "`n")
  </section>
  <div id="empty" class="empty">此篩選條件沒有案例。</div>
</main>
<script>
(function () {
  var activeFilter = "active";
  var cards = Array.prototype.slice.call(document.querySelectorAll(".case"));
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-filter]"));
  var search = document.getElementById("search");
  var visibleCount = document.getElementById("visibleCount");
  var empty = document.getElementById("empty");

  function matchesFilter(card) {
    if (activeFilter === "all") return true;
    if (activeFilter === "active") return card.dataset.status !== "merged_complete_duplicate";
    if (activeFilter === "raw") return card.dataset.raw === "embedded_raw" || card.dataset.raw === "strong";
    if (activeFilter === "manual") return card.dataset.tag === "MANUAL_REPORT";
    return card.dataset.status === activeFilter;
  }

  function applyFilters() {
    var term = search.value.trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {
      var textMatch = !term || card.dataset.search.toLowerCase().indexOf(term) >= 0;
      var show = matchesFilter(card) && textMatch;
      card.hidden = !show;
      if (show) shown += 1;
    });
    visibleCount.textContent = shown;
    empty.style.display = shown === 0 ? "block" : "none";
  }

  buttons.forEach(function (button) {
    button.addEventListener("click", function () {
      activeFilter = button.dataset.filter;
      buttons.forEach(function (item) { item.classList.remove("active"); });
      button.classList.add("active");
      applyFilters();
    });
  });
  search.addEventListener("input", applyFilters);
  applyFilters();
})();
</script>
</body>
</html>
"@

$html | Set-Content -LiteralPath $HtmlPath -Encoding UTF8
Write-Output "HTML dashboard: $HtmlPath"





