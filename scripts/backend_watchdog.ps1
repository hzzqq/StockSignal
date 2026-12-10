# 后端看门狗：开机自启（计划任务 StockSignalBackendWatchdog），端口空闲时拉起 backend/run.py。
# 端口已被占用则只空转，不重复起进程；run.py 退出（崩溃/异常）后 10 秒内自动重拉。
# 2026-12-09：改为非阻塞 Start-Process + 每轮写 watchdog 日志（此前 & 前台调用会阻塞循环，
#             且失败无痕迹，导致后端被停后无法自动恢复、也无从排查）。
# 2026-12-10：补每日快照自愈——机器休眠/关机错过 15:35 计划任务时，恢复后由本循环补跑
#             scripts\run_daily_snapshot.ps1（每 30 分钟最多一次，成功后当日不再触发）。
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$python = 'C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe'
$log = Join-Path $root 'logs\backend_run.log'
$errLog = Join-Path $root 'logs\backend_run.err.log'
$wdLog = Join-Path $root 'logs\backend_watchdog.log'
$snapWrapper = Join-Path $root 'scripts\run_daily_snapshot.ps1'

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

function Test-SnapshotCatchupDue {
    # 工作日 15:36 之后，当日 done 标记缺失时补跑；attempt 标记 30 分钟内不重复，避免失败空转。
    $now = Get-Date
    if ($now.DayOfWeek -eq [System.DayOfWeek]::Saturday -or $now.DayOfWeek -eq [System.DayOfWeek]::Sunday) {
        return $false
    }
    if (($now.Hour * 60 + $now.Minute) -lt (15 * 60 + 36)) { return $false }
    $day = $now.ToString('yyyyMMdd')
    if (Test-Path (Join-Path $root "logs\snapshot_done_$day.flag")) { return $false }
    $attempt = Join-Path $root "logs\snapshot_attempt_$day.flag"
    if (Test-Path $attempt) {
        $ageMin = ($now - (Get-Item $attempt).LastWriteTime).TotalMinutes
        if ($ageMin -lt 30) { return $false }
    }
    return $true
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

        if (Test-SnapshotCatchupDue) {
            "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 15:36 后今日快照未完成，补跑 run_daily_snapshot.ps1" |
                Out-File -FilePath $wdLog -Append -Encoding utf8
            Start-Process -FilePath 'powershell.exe' `
                -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $snapWrapper `
                -WindowStyle Hidden
        }
    } catch {
        "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 看门狗异常: $($_.Exception.Message)" |
            Out-File -FilePath $wdLog -Append -Encoding utf8
    }
    Start-Sleep -Seconds 10
}
