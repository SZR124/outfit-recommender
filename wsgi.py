"""
WSGI 入口 —— 生产部署用

用法：
    # Linux / macOS（gunicorn）
    gunicorn --preload --workers 2 --bind 0.0.0.0:5000 wsgi:app

    # Windows（gunicorn 不支持 Windows，改用 waitress）
    waitress-serve --host=0.0.0.0 --port=5000 wsgi:app

与 run.py 的分工：
    run.py    Flask 自带开发服务器，单线程、无并发保护、会暴露调试信息，
              仅限本机调试使用，绝不可直接对公网开放
    wsgi.py   供生产级 WSGI 服务器导入，支持多进程并发

为什么必须在模块顶层做模型预热
------------------------------
BiasCorrector 是懒加载单例，18 MB 的随机森林首次读盘实测约 11 秒。
若等到第一个请求进来才加载，该请求会白等 11 秒，还可能撞上网关超时。

配合 `gunicorn --preload` 时，本模块在**主进程**被导入一次，
模型随之加载完毕，随后 fork 出的 worker 通过写时复制共享这份内存，
因此内存占用与 worker 数量无关（模型驻留约 198 MB）。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

# 保证以任意工作目录启动都能找到项目模块
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

app = create_app()


def _log_clock() -> None:
    """启动时打印一次当前时间与时区。

    存在的理由：容器默认是 UTC，若没设 TZ，应用会把"今天"算成前一天
    （北京时间 10/2 凌晨时，容器里还是 10/1）——页面上只是日期差一天，
    很难联想到时区，实测排查了很久。这行日志让它在启动时就暴露。
    """
    import datetime as dt

    tz = os.getenv("TZ", "未设置")
    now = dt.datetime.now()
    # 用 astimezone().tzname() 取时区名：naive datetime 的 %Z 是空串，
    # 直接写会在日志里留下一个突兀的空格。
    print(f"[wsgi] 当前时间 {now:%Y-%m-%d %H:%M:%S} {now.astimezone().tzname()}"
          f"（TZ={tz}；若显示 UTC 请检查容器时区）", flush=True)


def _preload() -> None:
    """预热机器学习模型。设 PRELOAD_MODEL=0 可跳过（本地调试加快启动）。"""
    if os.getenv("PRELOAD_MODEL", "1") != "1":
        print("[wsgi] 已跳过模型预热（PRELOAD_MODEL=0）", flush=True)
        return

    from app.services.correction import preload_corrector

    t0 = time.perf_counter()
    ok, note = preload_corrector()
    cost = time.perf_counter() - t0

    if ok:
        print(f"[wsgi] 模型预热成功：{note}（耗时 {cost:.1f}s）", flush=True)
    else:
        # 模型缺失时系统不会崩溃，而是静默降级为纯 PMV 基线。
        # 这在开发期是优点，但在线上意味着「服务正常、结果不对」，
        # 因此这里必须大声报出来。
        print(f"[wsgi] ⚠️  模型预热失败：{note}", flush=True)
        print(
            "[wsgi] ⚠️  系统将以纯 PMV 基线运行，推荐结果与训练时不一致。"
            "请确认 models/bias_correction.pkl 已随代码一起部署"
            "（该文件在 .gitignore 中，git clone 不会带下来）。",
            flush=True,
        )


_log_clock()
_preload()
