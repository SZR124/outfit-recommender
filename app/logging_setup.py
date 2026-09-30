"""
日志配置

为什么需要
----------
后台运行时，进程的输出只流向终端。进程一旦退出，输出随之消失，**什么线索
都不剩**——实测遇到过服务无故停止、却完全查不出原因的情况，只能重启了事。

因此把日志落到文件：出问题时至少能看到最后几条记录和异常堆栈。

记什么
------
· 启动信息（环境、数据库、监听地址）
· 请求访问日志（Werkzeug 的 logger 一并接到同一处）
· **未捕获异常的完整堆栈**（这是排查崩溃的关键，也是原先最缺的）
· 业务侧主动记录的关键事件（如气象接口降级）

怎么记
------
RotatingFileHandler 按大小轮转，避免长期运行把磁盘写满。
控制台只输出 WARNING 及以上，免得刷屏盖住启动信息。

用法
----
    from app.logging_setup import setup_logging
    setup_logging(app)
"""

from __future__ import annotations

import logging
import logging.handlers
import re
import sys
from pathlib import Path

# Werkzeug 的警告自带 ANSI 颜色码，写进文件会变成一堆 [31m[1m 之类的乱码，
# 既难看又影响 grep。落盘前统一去掉。
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class _PlainFormatter(logging.Formatter):
    """去掉 ANSI 颜色码的格式化器，供文件 handler 使用。"""

    def format(self, record: logging.LogRecord) -> str:
        return _ANSI.sub("", super().format(record))


def setup_logging(app) -> str | None:
    """
    给应用配置日志。返回日志文件路径；未启用文件日志时返回 None。

    幂等：重复调用不会叠加 handler（Flask 的调试重载器会重新导入模块）。
    """
    cfg = app.config
    level = getattr(logging, str(cfg.get("LOG_LEVEL", "INFO")).upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    # 清掉本模块此前加过的 handler，避免重载后日志重复
    for h in list(root.handlers):
        if getattr(h, "_outfit_handler", False):
            root.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # ---- 控制台：只出 WARNING 以上 ----
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(max(level, logging.WARNING))
    console.setFormatter(fmt)
    console._outfit_handler = True  # type: ignore[attr-defined]
    root.addHandler(console)

    # ---- 文件：全量 ----
    log_path: Path | None = None
    if cfg.get("LOG_TO_FILE", True):
        log_dir = Path(cfg["LOG_DIR"])
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "app.log"

        fh = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=int(cfg.get("LOG_MAX_BYTES", 1024 * 1024)),
            backupCount=int(cfg.get("LOG_BACKUP_COUNT", 5)),
            encoding="utf-8",
        )
        fh.setLevel(level)
        fh.setFormatter(_PlainFormatter(
            "%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        fh._outfit_handler = True  # type: ignore[attr-defined]
        root.addHandler(fh)

    # Werkzeug 的访问日志走同一个 root，否则请求记录不会进文件
    logging.getLogger("werkzeug").setLevel(level)

    # 把 Flask 自己的 logger 也交出去（默认它只往 stderr 打）
    app.logger.handlers = []
    app.logger.propagate = True

    if log_path is not None:
        app.logger.info("日志已启用，写入 %s", log_path)
    return str(log_path) if log_path else None


def log_exception(app, exc: BaseException, where: str = "") -> None:
    """记录未捕获异常，带完整堆栈。"""
    app.logger.error(
        "未捕获异常%s：%s", f"（{where}）" if where else "", exc, exc_info=True
    )
