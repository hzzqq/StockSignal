# frontend-v2 本地开发环境

本文件只记「不按这个来就会踩坑」的环境约定，改代码规范见 [DESIGN.md](./DESIGN.md)。

---

## Node 必须 >= 22

本仓依赖 `undici 8.12`（MSW 的 Node 拦截层）。它在 **Node 20 下会在模块加载阶段就崩**：

```
TypeError: Cannot read properties of undefined (reading 'bind')
    at node_modules/undici/lib/interceptor/decompress.js:78
```

症状是**全部测试文件一起加载失败**（202 条同样的错，不指向任何业务代码），很容易被误判成「这次改动把测试搞挂了」，从而白白排查半天。

### 本机正确版本

WorkBuddy 自带独立 Node：

```
C:\Users\Administrator\.workbuddy\binaries\node\versions\22.23.4-6
```

**不要把它写进系统或用户 PATH。** 两个原因：

1. Windows 解析顺序是 **Machine PATH 先于 User PATH**，只改 User PATH 根本不生效（实测过）；
2. 改全局会影响本机其它项目的 Node 版本。

### 怎么跑

统一走包装脚本（只对**本进程**前置 PATH，并内置版本闸）：

```powershell
powershell -NoProfile -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run test"
powershell -NoProfile -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run typecheck"
powershell -NoProfile -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run lint"
powershell -NoProfile -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run build"
```

可用环境变量 `WORKBUDDY_NODE_DIR` 指定其它 Node 目录（换机器时用）。

### 三道防线（任何一道被删都会让事故重演）

| 位置 | 作用 |
|---|---|
| `vitest.config.ts` | Node < 22 直接抛错，报错里写明 undici 根因与修法 |
| `scripts/with-node22.ps1` | 仅本进程前置 PATH + 版本闸；文件**必须是 UTF-8 with BOM**（PowerShell 5.1 读无 BOM 的 UTF-8 会把中文按 ANSI 解析，直接报语法错） |
| `package.json` → `engines.node` | 声明式约束，给 npm / CI 一个信号 |

守卫：`tests/unit/node-version-guard.test.ts`（5 例，含 BOM 字节断言、不得写注册表断言）。

---

## Python 侧（pytest）

用 WorkBuddy 的 Python，工作目录为**仓库根**：

```powershell
C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe -m pytest -q
```

### 全量建议并行

串行单次约 950s，会撞上 15 分钟上限（只能人工拆批再拼账）。`-n 4` 实测约 222s：

```powershell
$env:DATABASE_URL = $null
$env:SS_DATA_DIR = $null
python -m pytest -q -n 4
```

**红线：并行不得预设 `DATABASE_URL` / `SS_DATA_DIR`。** `conftest.py` 会给每个 worker 独立 `mkdtemp` 隔离；一旦外部预设，多个 worker 会共用同一个 SQLite 文件，随机出现 `database is locked`，表现为「单独跑绿、全量跑红」。

守卫：`tests/test_pytest_parallel_config.py`（4 例，钉住依赖声明、隔离必须尊重显式赋值、offline guard 必须在模块级执行）。

---

## 环境变量一键复位

调试后把环境变量还原，避免污染后续测试：

```powershell
$env:DATABASE_URL = $null
$env:SS_DATA_DIR = $null
$env:OFFLINE_TEST = $null
```
