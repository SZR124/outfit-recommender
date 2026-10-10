"""
独立启动：让服务脱离当前终端/会话持续运行

为什么需要
----------
python run.py 是前台进程，终端一关、会话一断，服务就没了。实测遇到过
「服务莫名停止、又查不出原因」的情况——排查时连日志都没有，只能重启。

本脚本用两种方式解决：

  1. **后台启动**（默认）——以分离进程拉起 run.py，把标准输出重定向到
     logs/server.out，并记录 PID。终端关掉也不受影响。

  2. **注册为 Windows 计划任务**（--install）——由系统托管，**开机自启**。
     适合长期挂着、或演示前不想手动拉服务的场景。

用法：
    python scripts/serve.py start          后台启动
    python scripts/serve.py status         查看状态
    python scripts/serve.py stop           停止
    python scripts/serve.py restart        重启
    python scripts/serve.py logs           查看最近日志
    python scripts/serve.py install        注册为计划任务（开机自启）
    python scripts/serve.py uninstall      注销计划任务

说明：
    · 本脚本只负责拉起与管理进程，业务日志仍由应用自己写进 logs/app.log
      （见 app/logging_setup.py）
    · 端口被占时会先报告占用者，不会盲目启动
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
PID_FILE = LOG_DIR / "serve.pid"
OUT_FILE = LOG_DIR / "server.out"
TASK_NAME = "OutfitRecommender"

HOST = os.getenv("HOST", "127.0.0.1")
# 固定端口文件。logs/ 已被 gitignore，所以这是**本机**设置、不会进版本库。
# 端口优先级：--port > 环境变量 PORT > 这个文件 > 5000。
PIN_FILE = LOG_DIR / "serve.port"
PORT = int(os.getenv("PORT", "5000"))


def pinned_port() -> int | None:
    """读固定端口；文件不存在或内容非法都返回 None（由调用方回落 5000）。"""
    try:
        if PIN_FILE.exists():
            return int(PIN_FILE.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        pass
    return None


# ----------------------------------------------------------------------
def _read_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        return None


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return str(pid) in out


def _port_owner(port: int) -> str | None:
    """返回占用端口的进程描述；端口空闲则返回 None。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", port)) != 0:
            return None
    try:
        out = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
            timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return f"未知进程（端口 {port} 已被占用）"
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            return f"PID {parts[4]}"
    return f"未知进程（端口 {port} 已被占用）"


def _task_exists() -> bool:
    r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                       capture_output=True, text=True)
    return r.returncode == 0


# ----------------------------------------------------------------------
def start(foreground: bool = False) -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    pid = _read_pid()
    if _alive(pid):
        print(f"  服务已在运行（PID {pid}）  http://{HOST}:{PORT}")
        return 0

    owner = _port_owner(PORT)
    if owner:
        print(f"  端口 {PORT} 已被占用：{owner}")
        print(f"  请先停止占用者，或改用其它端口：$env:PORT=5001; python scripts/serve.py start")
        return 1

    env = os.environ.copy()
    env.setdefault("APP_ENV", "production")
    env.setdefault("HOST", HOST)
    env.setdefault("PORT", str(PORT))
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    if foreground:
        return subprocess.call([sys.executable, "run.py"], cwd=ROOT, env=env)

    out = open(OUT_FILE, "a", encoding="utf-8")
    out.write(f"\n===== 启动于 {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
    out.flush()

    # 关键：给足"脱离父进程"的标记，终端关闭后子进程不会被一起带走
    creation = 0
    if os.name == "nt":
        creation = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS

    proc = subprocess.Popen(
        [sys.executable, "run.py"],
        cwd=ROOT, env=env,
        stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        creationflags=creation,
        close_fds=True,
    )
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")

    # 等它把端口监听起来，确认真的起来了
    for _ in range(40):
        time.sleep(0.5)
        if _port_owner(PORT):
            print(f"  服务已启动（PID {proc.pid}）")
            print(f"  访问地址  http://{HOST}:{PORT}")
            print(f"  业务日志  {LOG_DIR / 'app.log'}")
            print(f"  启动输出  {OUT_FILE}")
            return 0
        if proc.poll() is not None:
            print(f"  启动失败，进程已退出（返回码 {proc.returncode}）")
            print(f"  请看启动输出：{OUT_FILE}")
            return 1

    print("  已拉起进程，但端口尚未监听——可能仍在加载模型，稍后再用 status 查看")
    return 0


def stop() -> int:
    pid = _read_pid()
    if not _alive(pid):
        # PID 文件可能过期；再看端口上到底是谁
        owner = _port_owner(PORT)
        if owner:
            print(f"  PID 文件已失效，但端口 {PORT} 仍被占用：{owner}")
            return 1
        print("  服务未在运行")
        PID_FILE.unlink(missing_ok=True)
        return 0

    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                   capture_output=True, text=True)
    PID_FILE.unlink(missing_ok=True)
    time.sleep(1)
    print(f"  已停止（PID {pid}）")
    return 0


def status() -> int:
    pid = _read_pid()
    running = _alive(pid)
    owner = _port_owner(PORT)
    print(f"  PID 文件     {pid if pid else '（无）'}")
    print(f"  进程存活     {'是' if running else '否'}")
    print(f"  端口 {PORT}     {owner or '空闲'}")
    if owner:
        print(f"  访问地址     http://{HOST}:{PORT}")
    print(f"  业务日志     {LOG_DIR / 'app.log'}")
    return 0 if owner else 1


def logs(n: int = 30) -> int:
    for f in (LOG_DIR / "app.log", OUT_FILE):
        if f.exists():
            print(f"\n  ── {f.name} 末尾 {n} 行 ──")
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in lines[-n:]:
                print(f"     {line}")
    return 0


def install() -> int:
    """注册为计划任务：开机自启，由系统托管。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    # 走 serve.py 的 foreground，而不是直接 run.py —— 这样计划任务也会遵循固定端口；
    # 直接跑 run.py 的话它只会用自己默认的 5000，和固定端口对不上。
    cmd = f'"{py}" "{ROOT / "scripts" / "serve.py"}" foreground'
    r = subprocess.run(
        ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", cmd,
         "/SC", "ONLOGON", "/RL", "LIMITED", "/F"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        print(f"  注册失败：{r.stderr.strip() or r.stdout.strip()}")
        return 1
    print(f"  已注册计划任务「{TASK_NAME}」（登录时自动启动）")
    print("  立即启动：schtasks /Run /TN " + TASK_NAME)
    return 0


def uninstall() -> int:
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  注销失败：{r.stderr.strip() or r.stdout.strip()}")
        return 1
    print(f"  已注销计划任务「{TASK_NAME}」")
    return 0


# ----------------------------------------------------------------------
def main() -> int:
    global PORT
    ap = argparse.ArgumentParser(description="服务进程管理")
    ap.add_argument("action",
                    choices=["start", "stop", "restart", "status", "logs",
                             "install", "uninstall", "foreground"])
    ap.add_argument("-n", "--lines", type=int, default=30, help="logs 显示行数")
    ap.add_argument("-p", "--port", type=int,
                    help="端口；给了就**固定下来**（写进 logs/serve.port，以后不带参数也用它）")
    ap.add_argument("--unpin", action="store_true",
                    help="清除固定端口（回到环境变量或 5000）")
    args = ap.parse_args()

    if args.unpin:
        PIN_FILE.unlink(missing_ok=True)
        print("  已清除固定端口")
    if args.port:
        PORT = args.port
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        PIN_FILE.write_text(str(PORT), encoding="utf-8")
        print(f"  端口已固定为 {PORT}（{PIN_FILE}）")
    elif os.getenv("PORT"):
        PORT = int(os.environ["PORT"])
    else:
        PORT = pinned_port() or PORT
    if args.action in ("start", "restart", "foreground", "install"):
        print(f"  使用端口 {PORT}")

    if args.action == "start":
        return start()
    if args.action == "foreground":
        return start(foreground=True)
    if args.action == "stop":
        return stop()
    if args.action == "restart":
        stop()
        time.sleep(1)
        return start()
    if args.action == "status":
        return status()
    if args.action == "logs":
        return logs(args.lines)
    if args.action == "install":
        return install()
    if args.action == "uninstall":
        return uninstall()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
