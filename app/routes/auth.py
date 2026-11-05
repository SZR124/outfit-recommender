"""用户认证路由。"""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import session_scope
from app.models import User

bp = Blueprint("auth", __name__)

MAX_USERNAME_LEN = 64


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        password2 = request.form.get("password2") or ""

        error = None
        if not username or len(username) < 3:
            error = "用户名至少 3 个字符"
        elif len(username) > MAX_USERNAME_LEN:
            error = f"用户名最多 {MAX_USERNAME_LEN} 个字符"
        elif len(password) < 6:
            error = "密码至少 6 位"
        elif password != password2:
            error = "两次输入的密码不一致"

        if error is None:
            with session_scope() as s:
                exists = s.query(User).filter_by(username=username).one_or_none()
                if exists is not None:
                    error = "该用户名已被注册"
                else:
                    user = User(
                        username=username,
                        password_hash=generate_password_hash(password),
                    )
                    s.add(user)
                    s.flush()
                    session["user_id"] = user.id
            if error is None:
                flash("注册成功", "success")
                return redirect(url_for("wardrobe.index"))

        flash(error, "danger")

    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        with session_scope() as s:
            user = s.query(User).filter_by(username=username).one_or_none()
            if user is None or not check_password_hash(user.password_hash, password):
                flash("用户名或密码错误", "danger")
                return render_template("login.html")
            session["user_id"] = user.id

        return redirect(url_for("main.index"))

    return render_template("login.html")


@bp.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("已退出登录", "info")
    return redirect(url_for("main.index"))
