# 后端看门狗：开机自启（计划任务 StockSignalBackendWatchdog），端口空闲时拉起 backend/run.py。
# 端口已被占用则只空转，不重复起进程；run.py 退出（崩溃/异常）后 10 秒内自动重拉。
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$python = 'C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe'
$log = Join-Path $root 'logs\backend_run.log'
while ($true) {
    $up = Get-NetTCPConnection -LocalPort 5050 -State Listen -ErrorAction SilentlyContinue
    if (-not $up) {
        & $python 'backend\run.py' --host 127.0.0.1 --port 5050 *>> $log
    }
    Start-Sleep -Seconds 10
}
