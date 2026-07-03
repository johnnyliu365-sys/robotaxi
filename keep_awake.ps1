Add-Type @"
using System;
using System.Runtime.InteropServices;

public class SleepUtil {
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern UInt32 SetThreadExecutionState(UInt32 esFlags);
}
"@

[UInt32]$ES_CONTINUOUS = [UInt32]::Parse("2147483648")
[UInt32]$ES_SYSTEM_REQUIRED = 1
[UInt32]$ES_AWAYMODE_REQUIRED = 64

[UInt32]$flags = $ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED -bor $ES_AWAYMODE_REQUIRED

while ($true) {
    [SleepUtil]::SetThreadExecutionState($flags) | Out-Null
    Start-Sleep -Seconds 30
}
