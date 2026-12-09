# 每日决策快照计划任务入口（计划任务 StockSignalDailySnapshot，周一至周五 15:35）。
# 用包装脚本而不是内联 -Command：ScheduledTask 转义会吞引号，导致任务返回 0 但脚本没跑。
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$python = 'C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe'
$log = Join-Path $root 'logs\daily_snapshot_task.log'
"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] start daily_snapshot" | Out-File -FilePath $log -Append -Encoding utf8
& $python 'scripts\daily_snapshot.py' --quiet *>> $log
$code = $LASTEXITCODE
"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] exit=$code" | Out-File -FilePath $log -Append -Encoding utf8
exit $code
