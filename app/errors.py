"""
统一错误处理

为什么需要
----------
原先没有任何错误处理器：访问不存在的地址会看到 Flask 默认的英文 404 页，
服务端出错则是一句干巴巴的 Internal Server Error。答辩演示时按错一个
链接，老师看到的就是这种页面。

这里做三件事：
  1. 404 / 500 渲染与全站风格一致的页面
  2. **500 时把完整异常堆栈写进日志**——这是排查线上问题的唯一依据
  3. 给每次 500 生成一个短编号，页面上显示、日志里也记，
     用户报错时报出编号即可直接定位到具体那一次请求
"""

from __future__ import annotations

import uuid

from flask import render_template, request


def register_error_handlers(app) -> None:
    """注册 404 / 500 处理器。"""

    @app.errorhandler(404)
    def _not_found(err):  # noqa: ARG001
        app.logger.info("404 %s %s", request.method, request.full_path)
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def _server_error(err):
        return _render_500(app, err)

    # 未捕获的异常不会自动走 500 处理器（在非 debug 下 Flask 会先抛给
    # 内部处理），显式接住才能保证堆栈一定被记下来。
    @app.errorhandler(Exception)
    def _unhandled(err):
        from werkzeug.exceptions import HTTPException

        if isinstance(err, HTTPException):
            # HTTP 异常（如 404/405）不是程序缺陷，按原状态码返回即可
            if err.code == 404:
                return render_template("404.html"), 404
            app.logger.info("%s %s %s", err.code, request.method, request.full_path)
            return err

        # 不在这里记日志：_render_500 会带着排查编号一并记录，
        # 两处都记会让同一次异常在日志里出现两遍，反而干扰排查
        return _render_500(app, err)

    # CSRF 校验失败会给到 400。默认显示的是 Werkzeug 的英文页，
    # 而这种情况多半是「页面开了太久」或「从旧标签页提交」，
    # 用户需要的是明确提示而不是一句 Bad Request。
    try:
        from flask_wtf.csrf import CSRFError
    except ImportError:  # pragma: no cover - 未装 Flask-WTF 时跳过
        return

    @app.errorhandler(CSRFError)
    def _csrf_error(err):
        app.logger.warning("CSRF 校验失败：%s %s → %s",
                           request.method, request.full_path, err.description)
        return render_template("400.html", reason=err.description), 400


def _render_500(app, err):
    """渲染 500 页面，并给这次错误一个可检索的编号。"""
    error_id = uuid.uuid4().hex[:8]
    app.logger.error(
        "请求处理失败 [%s] %s %s → %s: %s",
        error_id, request.method, request.full_path,
        type(err).__name__, err, exc_info=True,
    )
    return render_template("500.html", error_id=error_id), 500
