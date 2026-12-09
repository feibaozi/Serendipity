$ErrorActionPreference='Stop'
$dir=$PSScriptRoot
$link='D:\个人知识库\启动知识库图表.lnk'
function Listener {
    Get-NetTCPConnection -LocalPort 8874 -State Listen -ErrorAction SilentlyContinue
}
function Stop-Chart {
    $proc=Get-CimInstance Win32_Process -Filter ("ProcessId="+(Listener).OwningProcess)
    if($proc.ExecutablePath -ne 'C:\veighna_studio\python.exe' -or $proc.CommandLine -notmatch '\s-m\s+scripts\.obsidian_market\.start_charts\s*$'){throw '端口进程不匹配'}
    Stop-Process -Id $proc.ProcessId
    Wait-Process -Id $proc.ProcessId -ErrorAction SilentlyContinue
}
$wasRunning=[bool](Listener)
if($wasRunning){Stop-Chart}
Start-Process -FilePath $link -WindowStyle Hidden
try{
    $url='http://127.0.0.1:8874'
    for($n=0;$n -lt 25;$n++){if(Listener){break};Start-Sleep -Milliseconds 300}
    $expected=Get-Content -Raw -Encoding utf8 "$dir/../2026-12-02-core-live/direct-qdc.json"|ConvertFrom-Json
    $rows=foreach($e in $expected){
        $page=Invoke-WebRequest -NoProxy "$url/chart/$($e.series)"
        if($page.StatusCode -ne 200 -or !$page.Content.Contains('echarts.init') -or $page.Content.Contains('__HAS_QDC__')){throw '页面异常'}
        $data=Invoke-RestMethod -NoProxy "$url/data/$($e.series)?window=all"
        $short=Invoke-RestMethod -NoProxy "$url/data/$($e.series)?window=1y"
        if($data.revision -ne $short.revision -or $data.series -ne $e.series -or $data.valid_point_count -lt 1){throw '数据核验失败'}
        [pscustomobject]@{series=$e.series;url="$url/chart/$($e.series)";http=$page.StatusCode;revision=$data.revision;matches_rehearsal=($data.revision -eq $e.revision);last=$data.valid_latest_trade_date;last_value=$data.points[-1].value;points=$data.valid_point_count;unit=$data.unit;short_window_same_revision=$true}
    }
    $rows|ConvertTo-Json |Set-Content -Encoding utf8 "$dir/routes.json"
}finally{
    if(!$wasRunning -and (Listener)){Stop-Chart}
    @{running_before=$wasRunning;running_after=[bool](Listener);shortcut=$link}|ConvertTo-Json |Set-Content -Encoding utf8 "$dir/launcher.json"
}
