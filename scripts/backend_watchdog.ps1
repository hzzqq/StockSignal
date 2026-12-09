# 后端看门狗：开机自启（计划任务 StockSignalBackendWatchdog），端口空闲时拉起 backend/run.py。
# 端口已被占用则只空转，不重复起进程；run.py 退出（崩溃/异常）后 10 秒内自动重拉。
# 2026-12-09：改为非阻塞 Start-Process + 每轮写 watchdog 日志（此前 & 前台调用会阻塞循环，
#             且失败无痕迹，导致后端被停后无法自动恢复、也无从排查）。
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$python = 'C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe'
$log = Join-Path $root 'logs\backend_run.log'
$errLog = Join-Path $root 'logs\backend_run.err.log'
$wdLog = Join-Path $root 'logs\backend_watchdog.log'

function Test-Port5050 {
    # 用 TcpClient 探活，避免 SYSTEM 会话下 Get-NetTCPConnection(CIM) 偶发长时间阻塞。
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect('127.0.0.1', 5050, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(1000)
        if ($ok) { $client.EndConnect($iar) }
        $client.Close()
        return $ok
    } catch {
        return $false
    }
}

while ($true) {
    try {
        if (Test-Port5050) {
            "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 5050 已监听，空转" |
                Out-File -FilePath $wdLog -Append -Encoding utf8
        } else {
            "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 5050 空闲，拉起 backend/run.py" |
                Out-File -FilePath $wdLog -Append -Encoding utf8
            $proc = Start-Process -FilePath $python `
                -ArgumentList 'backend\run.py', '--host', '127.0.0.1', '--port', '5050' `
                -WorkingDirectory $root -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput $log -RedirectStandardError $errLog
            # 启动期最多等 30s 绑定端口，避免同一进程未就绪时被下一轮重复拉起。
            for ($i = 0; $i -lt 15; $i++) {
                Start-Sleep -Seconds 2
                if (Test-Port5050) { break }
                if ($proc.HasExited) { break }
            }
            if ($proc.HasExited) {
                "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 后端进程已退出，exit=$($proc.ExitCode)" |
                    Out-File -FilePath $wdLog -Append -Encoding utf8
            }
        }
    } catch {
        "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 看门狗异常: $($_.Exception.Message)" |
            Out-File -FilePath $wdLog -Append -Encoding utf8
    }
    Start-Sleep -Seconds 10
}
