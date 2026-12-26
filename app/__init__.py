"""
Flask 应用工厂

采用工厂模式而非全局 app 对象，好处是：
    · 可以在测试中创建多个隔离的应用实例（配合内存数据库）
    · 配置注入清晰，便于在开发/生产/测试之间切换
    · 避免循环导入
"""

from __future__ import annotations

import os

from flask import Flask

import config as config_module


def create_app(config_object=None) -> Flask:
    """创建并配置 Flask 应用。"""
    app = Flask(__name__, template_folder="templates", static_folder="static")

    # ---- 字体文件的 MIME ----
    # Windows 上 mimetypes 常把 .ttf 认成 application/octet-stream，
    # 个别浏览器（Safari、部分版本的 Firefox）会因此拒绝加载 @font-face，
    # 表现为「本机看着正常、换台机器字体就没了」。这里显式登记，避免踩坑。
    import mimetypes

    mimetypes.add_type("font/ttf", ".ttf")
    mimetypes.add_type("font/otf", ".otf")
    mimetypes.add_type("font/woff2", ".woff2")

    cfg = config_object or config_module.get_config()
    app.config.from_object(cfg)
    app.config["SECRET_KEY"] = cfg.SECRET_KEY

    # ---- 日志 ----
    # 尽早配置：后面建表、注册蓝图都可能抛异常，要保证那时已经能记下来
    from app.logging_setup import setup_logging

    log_path = setup_logging(app)

    # 建表（幂等操作，已存在则跳过）
    from app.db import init_db

    init_db()

    # ---- 注册蓝图 ----
    from app.routes.auth import bp as auth_bp
    from app.routes.location import bp as location_bp
    from app.routes.main import bp as main_bp
    from app.routes.recommend import bp as recommend_bp
    from app.routes.wardrobe import bp as wardrobe_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(wardrobe_bp, url_prefix="/wardrobe")
    app.register_blueprint(recommend_bp, url_prefix="/recommend")
    app.register_blueprint(location_bp, url_prefix="/location")

    # ---- 错误处理 ----
    from app.errors import register_error_handlers

    register_error_handlers(app)

    # ---- CSRF ----
    # 所有 POST 都要带令牌，否则拒绝。表单用隐藏字段，fetch 用 X-CSRFToken 头。
    from flask_wtf.csrf import CSRFProtect

    CSRFProtect(app)

    # ---- 模板全局变量 ----
    from app.models import LAYER_LABELS, LOCAL_PART_LABELS
    from app.services.clo_tiers import TIER_LABELS, TIER_TOKENS
    from app.services.thermal import ACTIVITY_LEVELS, FEEDBACK_CHOICES

    def has_local_asset(name: str) -> bool:
        from pathlib import Path
        root = Path(app.static_folder).resolve()
        target = (root / name).resolve()
        return target.is_relative_to(root) and target.is_file()

    app.jinja_env.globals.update(
        has_local_asset=has_local_asset,
        LAYER_LABELS=LAYER_LABELS,
        LOCAL_PART_LABELS=LOCAL_PART_LABELS,
        ACTIVITY_LEVELS=ACTIVITY_LEVELS,
        FEEDBACK_CHOICES=FEEDBACK_CHOICES,
        # 衣柜录入的「薄一些 / 差不多 / 厚一些」档位（取值见 clo_tiers）
        TIER_LABELS=TIER_LABELS,
        TIER_TOKENS=TIER_TOKENS,
    )

    # 注入当前登录用户，供导航栏判断登录状态
    @app.context_processor
    def _inject_user():
        from app.routes import current_user

        return {"current_user": current_user()}

    # ---- 初始化系统预置数据（服装类别字典）----
    with app.app_context():
        from scripts.init_db import seed_categories

        seed_categories()

    if log_path:
        app.logger.info("应用已就绪（%s）", os.getenv("APP_ENV", "development"))
    return app
