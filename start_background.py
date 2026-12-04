#!/usr/bin/env python
# -*- coding: utf-8 -*-  # noqa: UP009
"""
StockSignal 后台启动器
====================
作用：替代 VBS，让启动脚本无需 wscript.exe 也能在后台运行，
      关闭启动命令行窗口后 Flask(5050) + Streamlit(8899) 仍继续运行。

运行方式：
  pythonw start_background.py          # 用户双击启动文件时调用
  python  start_background.py          # 前台调试用

逻辑：
  1) 解析 pythonw.exe（优先 venv，其次 workbuddy 预置环境）
  2) 使用 CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP 启动 startup_sim.py
  3) 轮询后端 /api/health 与前端首页，确认服务就绪
  4) 将状态写入 logs/background_startup_status.log
  5) 本进程退出，子服务继续运行
"""
import os  # noqa: I001
import subprocess
import sys
import time
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))

if HERE not in sys.path:
    sys.path.insert(0, HERE)

from port_env import resolve_port  # noqa: E402  （须在 sys.path 准备之后导入）

LOGS_DIR = os.path.join(HERE, "logs")
STATUS_FILE = os.path.join(LOGS_DIR, "background_startup_status.log")


def _log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        with open(STATUS_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    # ui_audit_exempt: except-pass _log 自身写状态日志失败不能再抛：避免启动器主流程被日志写盘拖垮
    except Exception:
        pass


def _resolve_pythonw() -> str:
    """按优先级查找 pythonw.exe，动态适配不同机器/用户名。"""
    import shutil

    # ① 项目本地 venv
    candidates = [
        os.path.join(HERE, "venv", "Scripts", "pythonw.exe"),
    ]
    # ② 当前用户的 workbuddy managed venv（动态取用户目录，不再硬编码用户名）
    wb_venv = os.path.join(
        os.path.expanduser("~"),
        ".workbuddy", "binaries", "python", "envs", "default",
        "Scripts", "pythonw.exe",
    )
    candidates.append(wb_venv)

    for cand in candidates:
        if os.path.exists(cand):
            return cand

    # ③ 从 sys.executable 推导（当前跑的这个 Python）
    py = sys.executable
    if py.endswith("python.exe"):
        pw = py.replace("python.exe", "pythonw.exe")
        if os.path.exists(pw):
            return pw

    # ④ 用 which/where 查系统 PATH
    pw = shutil.which("pythonw.exe")
    if pw:
        return pw

    # 最终降级：直接用当前 python.exe（功能相同，仅可能闪一下控制台）
    return py


def _probe(url: str, timeout: int = 2) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 600
    except Exception:
        return False


def main() -> int:
    _log("start_background.py 启动")
    # 关键：绕过可能的 HTTP 代理（沙箱环境常劫持 127.0.0.1，
    # 导致本进程对 localhost 的健康探测误报 False「启动失败」）。
    # startup_sim 内部已设过，这里再设一次，确保本进程自身的 _probe 也不被代理干扰。
    os.environ.setdefault("no_proxy", "*")
    os.environ.setdefault("NO_PROXY", "*")
    pythonw = _resolve_pythonw()
    _log(f"使用解释器: {pythonw}")

    if not os.path.exists(pythonw):
        _log("[错误] 找不到可用的 pythonw.exe")
        return 1

    # 启动 startup_sim.py；使用 CREATE_NO_WINDOW 避免弹窗，
    # CREATE_NEW_PROCESS_GROUP 让子进程独立于启动 CMD。
    try:
        env = dict(os.environ)
        env["no_proxy"] = "*"
        env["NO_PROXY"] = "*"
        proc = subprocess.Popen(
            [pythonw, "startup_sim.py", "--keep"],
            cwd=HERE,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        _log(f"startup_sim.py 已启动 PID={proc.pid}")
    except Exception as e:
        _log(f"[错误] 启动 startup_sim.py 失败: {type(e).__name__}: {e}")
        return 1

    # 轮询健康检查（前端默认端口 8899，避开量化软件占用的 8000-8300 段）
    be_url = f"http://127.0.0.1:{resolve_port('PORT', 5050, env_var='STOCKSIGNAL_PORT')}/api/health"
    fe_url = "http://127.0.0.1:8899"
    ok = False
    for i in range(60):
        be_ok = _probe(be_url)
        fe_ok = _probe(fe_url)
        if be_ok and fe_ok:
            _log("[OK] 后端+前端均已就绪")
            ok = True
            break
        if i % 5 == 0:
            _log(f"健康检查第 {i}s：后端={be_ok} 前端={fe_ok}")
        time.sleep(1)

    if not ok:
        _log("[错误] 健康检查未通过，请查看 logs/startup_sim.log 和 .err 文件")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
