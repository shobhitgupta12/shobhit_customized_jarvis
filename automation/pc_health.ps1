# Read only. No user or model input, event messages or document contents.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$since = (Get-Date).AddDays(-7)
$report = [ordered]@{
    realtime=$null; active=$null; detections=$null; faults=$null
    apps=$null; running=$null
}
try {
    $status = Get-MpComputerStatus
    $report.realtime = [bool]($status.AntivirusEnabled -and $status.RealTimeProtectionEnabled)
} catch {}
try {
    $report.active = @(Get-MpThreat | Where-Object { $_.IsActive }).Count
} catch {}
function Read-RecentEvents($filter, $faults) {
    try {
        foreach ($event in (Get-WinEvent -FilterHashtable $filter -MaxEvents 100)) {
            $name = ''
            if ($faults) {
                if ($event.ProviderName -notin @('Application Error','Application Hang')) { continue }
                $name = [string]$event.Properties[0].Value
                if ($name -notmatch '^[\w .()+-]{1,70}\.exe$') { $name = 'Application' }
            }
            [pscustomobject]@{id=$event.RecordId; day=$event.TimeCreated.ToString('yyyy-MM-dd'); app=$name}
        }
    } catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw }
    }
}
try {
    $report.detections = @(Read-RecentEvents @{
        LogName='Microsoft-Windows-Windows Defender/Operational'; Id=1116; StartTime=$since
    } $false)
} catch {}
try {
    $report.faults = @(Read-RecentEvents @{
        LogName='Application'; ProviderName=@('Application Error','Application Hang')
        Id=@(1000,1002); StartTime=$since
    } $true)
} catch {}
try {
    $report.running = @(Get-Process | Select-Object -ExpandProperty ProcessName -Unique)
    $folder = (New-Object -ComObject Shell.Application).NameSpace('shell:AppsFolder')
    if (!$folder) { throw 'Unavailable' }
    $report.apps = @(foreach ($entry in $folder.Items()) {
        $target = $entry.ExtendedProperty('System.Link.TargetParsingPath')
        if ($target -match '^[a-z]:\\.+\.exe$' -and $entry.Name -match '^[\w .&()+-]{1,80}$' -and
            $entry.Name -notmatch 'install|setup|update|password|credential|recovery|driver') {
            [pscustomobject]@{name=$entry.Name; path=$target}
        }
    })
} catch {}
$report | ConvertTo-Json -Compress -Depth 4
