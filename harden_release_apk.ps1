param(
    [string]$InputApk = "app\build\outputs\apk\release\app-release.apk",
    [string]$OutputApk = "app\build\outputs\apk\release\app-release-hardened.apk",
    [string]$BuildToolsDir = "C:\Users\GameBoy\AppData\Local\Android\Sdk\build-tools\37.0.0"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$propsPath = Join-Path $root "keystore.properties"
if (!(Test-Path $propsPath)) {
    throw "Missing keystore.properties"
}

$props = @{}
Get-Content $propsPath | ForEach-Object {
    $line = $_.Trim()
    if ($line -and !$line.StartsWith("#") -and $line.Contains("=")) {
        $idx = $line.IndexOf("=")
        $props[$line.Substring(0, $idx).Trim()] = $line.Substring($idx + 1).Trim()
    }
}

foreach ($key in @("storeFile", "storePassword", "keyAlias", "keyPassword")) {
    if ([string]::IsNullOrWhiteSpace($props[$key])) {
        throw "Missing $key in keystore.properties"
    }
}

$storeFile = $props["storeFile"]
if (![IO.Path]::IsPathRooted($storeFile)) {
    $storeFile = Join-Path $root $storeFile
}

$zipalign = Join-Path $BuildToolsDir "zipalign.exe"
$apksigner = Join-Path $BuildToolsDir "apksigner.bat"
if (!(Test-Path $zipalign)) { throw "Missing zipalign: $zipalign" }
if (!(Test-Path $apksigner)) { throw "Missing apksigner: $apksigner" }

$inputFull = Join-Path $root $InputApk
$outputFull = Join-Path $root $OutputApk
$unsigned = [IO.Path]::ChangeExtension($outputFull, ".unsigned.apk")
$aligned = [IO.Path]::ChangeExtension($outputFull, ".aligned.apk")

Remove-Item -Force -ErrorAction SilentlyContinue $unsigned, $aligned, $outputFull

Add-Type -AssemblyName System.IO.Compression.FileSystem

$skipExact = @(
    "META-INF/version-control-info.textproto",
    "META-INF/com/android/build/gradle/app-metadata.properties"
)

$source = [IO.Compression.ZipFile]::OpenRead($inputFull)
$dest = [IO.Compression.ZipFile]::Open($unsigned, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($entry in $source.Entries) {
        $name = $entry.FullName
        $upper = $name.ToUpperInvariant()
        if ($skipExact -contains $name) { continue }
        if ($upper.StartsWith("META-INF/") -and (
            $upper.EndsWith(".VERSION") -or
            $upper.EndsWith(".KOTLIN_MODULE")
        )) { continue }
        if ($upper.StartsWith("META-INF/") -and (
            $upper.EndsWith(".RSA") -or
            $upper.EndsWith(".DSA") -or
            $upper.EndsWith(".EC") -or
            $upper.EndsWith(".SF") -or
            $upper.EndsWith(".MF")
        )) { continue }

        $newEntry = $dest.CreateEntry($name, [IO.Compression.CompressionLevel]::Optimal)
        $inStream = $entry.Open()
        $outStream = $newEntry.Open()
        try {
            $inStream.CopyTo($outStream)
        } finally {
            $outStream.Dispose()
            $inStream.Dispose()
        }
    }
} finally {
    $dest.Dispose()
    $source.Dispose()
}

& $zipalign -p -f 4 $unsigned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

& $apksigner sign `
    --ks $storeFile `
    --ks-key-alias $props["keyAlias"] `
    --ks-pass ("pass:" + $props["storePassword"]) `
    --key-pass ("pass:" + $props["keyPassword"]) `
    --out $outputFull `
    $aligned
if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed" }

& $apksigner verify --print-certs $outputFull
if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

Remove-Item -Force -ErrorAction SilentlyContinue $unsigned, $aligned
Write-Host "Hardened APK: $outputFull"
