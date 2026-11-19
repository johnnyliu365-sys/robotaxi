param()
$ErrorActionPreference = 'Stop'
if (-not $env:ANDROID_HOME) {
    $env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
}
if (-not $env:JAVA_HOME) {
    $env:JAVA_HOME = Join-Path $env:ProgramFiles 'Android\Android Studio\jbr'
}
Push-Location (Join-Path $PSScriptRoot '..')
try {
    & .\gradlew.bat --offline --no-daemon --max-workers=1 '-Pkotlin.compiler.execution.strategy=in-process' :app:testAggressiveDebugUnitTest --tests com.example.myapplication.EtaReplySendFlowTest
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
