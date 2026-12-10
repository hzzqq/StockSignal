# 每日决策快照计划任务入口（计划任务 StockSignalDailySnapshot，周一至周五 15:35）。
# 用包装脚本而不是内联 -Command：ScheduledTask 转义会吞引号，导致任务返回 0 但脚本没跑。
# 2026-12-10：写 attempt/done 标记，供看门狗在机器休眠/关机错过 15:35 后补跑（每 30 分钟最多一次）。
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$python = 'C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe'
$log = Join-Path $root 'logs\daily_snapshot_task.log'
$markerDir = Join-Path $root 'logs'
$day = (Get-Date).ToString('yyyyMMdd')
New-Item -ItemType File -Path (Join-Path $markerDir "snapshot_attempt_$day.flag") -Force | Out-Null
"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] start daily_snapshot" | Out-File -FilePath $log -Append -Encoding utf8
& $python 'scripts\daily_snapshot.py' --quiet *>> $log
$code = $LASTEXITCODE
if ($code -eq 0) {
    New-Item -ItemType File -Path (Join-Path $markerDir "snapshot_done_$day.flag") -Force | Out-Null
}
"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] exit=$code" | Out-File -FilePath $log -Append -Encoding utf8
exit $code
