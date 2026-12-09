$ErrorActionPreference = 'Stop'
$dir = $PSScriptRoot
function Stop-TestListener {
    $listener = Get-NetTCPConnection -LocalPort 8896 -State Listen -ErrorAction Stop
    $process = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $listener.OwningProcess)
    if ($process.ExecutablePath -ne 'C:\veighna_studio\python.exe' -or
        $process.CommandLine -notlike '*-m scripts.obsidian_market.start_charts --isolation-root*' -or
        !$process.CommandLine.Contains($dir)) { throw '隔离图表进程身份不符' }
    Stop-Process -Id $process.ProcessId
    Wait-Process -Id $process.ProcessId -ErrorAction SilentlyContinue
}
Stop-TestListener
Start-Process -FilePath (Join-Path $dir 'start.cmd') -WindowStyle Hidden
try {
    $receipt = Get-Content -LiteralPath (Join-Path $dir 'obsidian.json') -Raw -Encoding utf8 | ConvertFrom-Json
    $seen = @()
    foreach ($item in $receipt) {
        $data = $null
        for ($attempt=0; $attempt -lt 10; $attempt++) {
            try { $data = Invoke-RestMethod -NoProxy -Uri ("http://127.0.0.1:8896/data/"+$item.series+"?window=all"); break }
            catch { Start-Sleep -Milliseconds 400 }
        }
        if (!$data -or $data.revision -ne $item.current) { throw "正式QDC只读与末期回放不一致 $($item.series)" }
        $seen += [pscustomobject]@{series=$item.series;revision=$data.revision;last=$data.valid_latest_trade_date}
    }
    $seen | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $dir 'direct-qdc.json')
} finally { Stop-TestListener }
