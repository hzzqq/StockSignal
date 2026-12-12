# 用 WorkBuddy 自带的 Node 22 执行前端命令（T-1287）
#
# 为什么需要它：本仓 undici 8.12 在 Node 20 下会让全部 202 个测试文件在加载阶段
# 报 "Cannot read properties of undefined (reading 'bind')"，而系统 PATH 里的
# C:\Program Files\nodejs 是 v20。修法不是改系统 PATH（会污染其它项目），而是
# 显式使用 WorkBuddy 自带的独立 Node。
#
# 用法（命令写成一条字符串，避免 --prefix 之类被 PowerShell 抢先解析）：
#   powershell -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run test"
#   powershell -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run typecheck"
#   powershell -File frontend-v2/scripts/with-node22.ps1 "node --version"
#
# 可用 WORKBUDDY_NODE_DIR 覆盖 Node 目录（默认取本机实测路径）。
# 注意：本文件必须保存为 UTF-8 with BOM，否则 PowerShell 5.1 会按 ANSI 解析中文而报语法错。

param(
    [Parameter(Position = 0)]
    [string]$Cmd
)

$ErrorActionPreference = 'Stop'

$nodeDir = $env:WORKBUDDY_NODE_DIR
if (-not $nodeDir) {
    $nodeDir = 'C:\Users\Administrator\.workbuddy\binaries\node\versions\22.23.4-6'
}

$nodeExe = Join-Path $nodeDir 'node.exe'
if (-not (Test-Path $nodeExe)) {
    Write-Error "找不到 Node 可执行文件：$nodeExe（可用 WORKBUDDY_NODE_DIR 指定目录）"
    exit 127
}

# 版本闸：低于 22 直接拒绝，避免跑到一半冒出 undici 的莫名报错。
$ver = (& $nodeExe --version).Trim()
$major = [int]($ver.TrimStart('v').Split('.')[0])
if ($major -lt 22) {
    Write-Error "该目录的 Node 版本为 $ver，低于要求的 v22（$nodeDir）"
    exit 1
}

# 只影响本进程及其子进程，不写注册表、不动系统/用户环境变量。
$env:PATH = $nodeDir + ';' + $env:PATH

if ([string]::IsNullOrWhiteSpace($Cmd)) {
    Write-Host "Node $ver 已就绪：$nodeDir"
    Write-Host '用法：with-node22.ps1 "<命令>"'
    exit 0
}

Write-Host "[with-node22] Node $ver"
# 用 cmd 执行，语义最贴近在配置好 PATH 的终端里直接敲命令。
cmd /c $Cmd
exit $LASTEXITCODE
