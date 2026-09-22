"""首页路由。"""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from app.services.weather import WeatherError, get_weather_cached

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    """首页：展示当前气象条件与系统说明。"""
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)

    weather = None
    weather_error = None
    try:
        weather = get_weather_cached(lat, lon, city_name=request.args.get("city"))
    except WeatherError as exc:
        # 气象接口不可用时应给出明确提示，而不是让页面报 500
        weather_error = str(exc)

    return render_template(
        "index.html",
        weather=weather,
        weather_error=weather_error,
        config=current_app.config,
    )
