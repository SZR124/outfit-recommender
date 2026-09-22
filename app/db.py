"""
数据库连接管理

说明：
    本项目使用原生 SQLAlchemy（未使用 Flask-SQLAlchemy），
    原因是依赖更少、连接生命周期更可控，也便于把服务层逻辑
    独立于 Flask 运行（例如离线生成训练数据、跑实验脚本）。

用法：
    from app.db import session_scope
    with session_scope() as s:
        s.query(...)
"""

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, declarative_base, sessionmaker

import config

# SQLite 需要 check_same_thread=False 才能在 Flask 多线程下使用
_connect_args = {}
if config.BaseConfig.DATABASE_URL.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}

engine = create_engine(
    config.BaseConfig.DATABASE_URL,
    echo=config.BaseConfig.SQLALCHEMY_ECHO,
    future=True,
    connect_args=_connect_args,
)

# SQLite 默认不启用外键约束，需手动开启（否则外键形同虚设）
if config.BaseConfig.DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _record):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

Base = declarative_base()


@contextmanager
def session_scope() -> Session:
    """提供事务性会话：正常提交，异常回滚，最终关闭。"""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """建表（若不存在）。建议在应用启动或执行初始化脚本时调用。"""
    # 导入以触发模型注册
    from app import models  # noqa: F401

    config.BaseConfig.DATA_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
