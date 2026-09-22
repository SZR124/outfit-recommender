"""
启动入口

用法：
    python run.py

环境变量（可写在 .env 中）：
    APP_ENV    development / production
    HOST       监听地址，默认 127.0.0.1
    PORT       监听端口，默认 5000

提示：若希望局域网内其他同学访问以收集反馈数据，
      需将 HOST 设为 0.0.0.0，并确保防火墙放行对应端口。
"""

from __future__ import annotations

import os

import config
from app import create_app

app = create_app()


def main() -> None:
    cfg = config.get_config()
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))

    print("=" * 62)
    print("  智能着装推荐系统")
    print("=" * 62)
    print(f"  环境    : {os.getenv('APP_ENV', 'development')}")
    print(f"  数据库  : {config.BaseConfig.DATABASE_URL}")
    print(f"  访问地址: http://{host}:{port}")
    print("=" * 62)

    app.run(host=host, port=port, debug=getattr(cfg, "DEBUG", False))


if __name__ == "__main__":
    main()
