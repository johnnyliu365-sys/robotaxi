param(
    [Parameter(Mandatory = $true)]
    [string]$BaseUrl,

    [Parameter(Mandatory = $true)]
    [string]$AuthCode,

    [Parameter(Mandatory = $true)]
    [string]$DeviceUid
)

$ErrorActionPreference = "Stop"

$base = $BaseUrl.TrimEnd("/")
$headers = @{
    "X-Auth-Code" = $AuthCode
    "X-Device-Uid" = $DeviceUid
}

function Invoke-GatewayCheck {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,
        [Parameter(Mandatory = $true)]
        [string]$Url,
        [hashtable]$Headers = @{},
        [int[]]$AcceptStatus = @(200)
    )

    try {
        $resp = Invoke-WebRequest -Uri $Url -Headers $Headers -UseBasicParsing -TimeoutSec 15
        if ($AcceptStatus -contains [int]$resp.StatusCode) {
            Write-Host "OK  $Name -> HTTP $($resp.StatusCode)"
        } else {
            Write-Host "BAD $Name -> HTTP $($resp.StatusCode)"
        }
        if ($resp.Content) {
            $snippet = $resp.Content
            if ($snippet.Length -gt 220) { $snippet = $snippet.Substring(0, 220) }
            Write-Host "    $snippet"
        }
    } catch {
        $status = $null
        if ($_.Exception.Response) {
            $status = [int]$_.Exception.Response.StatusCode
        }
        if ($status -and ($AcceptStatus -contains $status)) {
            Write-Host "OK  $Name -> HTTP $status"
        } else {
            Write-Host "ERR $Name -> $($_.Exception.Message)"
        }
    }
}

Write-Host "Robotaxi gateway check: $base"

Invoke-GatewayCheck `
    -Name "client_config authed" `
    -Url "$base/client_config" `
    -Headers $headers

Invoke-GatewayCheck `
    -Name "geocode authed" `
    -Url "$base/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" `
    -Headers $headers

Invoke-GatewayCheck `
    -Name "runtime order states authed" `
    -Url "$base/runtime/order_states?limit=5" `
    -Headers $headers

Invoke-GatewayCheck `
    -Name "get_logs unauth blocked" `
    -Url "$base/get_logs?limit=1" `
    -AcceptStatus @(401, 403)

Invoke-GatewayCheck `
    -Name "get_batch_data unauth blocked" `
    -Url "$base/get_batch_data" `
    -AcceptStatus @(401, 403)

Invoke-GatewayCheck `
    -Name "runtime active orders unauth blocked" `
    -Url "$base/runtime/active_orders" `
    -AcceptStatus @(401, 403)

Invoke-GatewayCheck `
    -Name "demand data unauth blocked" `
    -Url "$base/get_demand_data" `
    -AcceptStatus @(401, 403)
