"""
首页路由 —— 今日推荐

设计决策：把首页直接做成推荐页，而不是传统的「介绍页 + 二级页面」。

理由：
    · 用户打开网站的目的就是「今天穿什么」，让这一步零跳转
    · 访客无需注册即可获得基础推荐（使用系统预置衣柜）
    · 登录用户自动升级为个性化推荐，并展开反馈入口

这样未登录用户第一屏就能看到实际可用的结果，
而不是先被要求注册——这对后续收集反馈数据也更友好。
"""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from app.db import session_scope
from app.routes import current_user
from app.services.pipeline import build_recommendation
from app.services.weather import WeatherError, get_weather_cached

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()

    activity = request.args.get("activity", "sitting")
    occasion = request.args.get("occasion", "casual")
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    city = request.args.get("city")

    # ---- 气象数据（优先使用登录用户保存的位置）----
    weather = None
    error = None
    try:
        if user is not None:
            weather = get_weather_cached(
                user.latitude if user.latitude is not None else lat,
                user.longitude if user.longitude is not None else lon,
                city_name=user.city_name or city,
            )
        else:
            weather = get_weather_cached(lat, lon, city_name=city)
    except WeatherError as exc:
        error = str(exc)

    # ---- 推荐（访客与登录用户走同一链路）----
    result = None
    if weather is not None:
        with session_scope() as s:
            result = build_recommendation(
                s, user, weather, activity=activity, occasion=occasion,
                persist=user is not None,
            )

    return render_template(
        "index.html",
        user=user,
        weather=weather,
        error=error,
        r=result,
        config=current_app.config,
    )
