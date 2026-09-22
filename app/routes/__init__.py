"""路由层。"""

from __future__ import annotations

from functools import wraps

from flask import g, redirect, session, url_for


def current_user():
    """获取当前登录用户（未登录返回 None）。"""
    if "user_id" not in session:
        return None
    if getattr(g, "_current_user", None) is not None:
        return g._current_user

    from app.db import session_scope
    from app.models import User

    with session_scope() as s:
        user = s.get(User, session["user_id"])
        if user is not None:
            # 脱离 session 生命周期后仍可安全读取标量属性
            s.expunge(user)
    g._current_user = user
    return user


def login_required(view):
    """登录校验装饰器。"""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped
