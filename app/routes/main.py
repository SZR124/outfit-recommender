"""
首页路由 —— 今日推荐 + 昨日对比 + 明日预报

设计决策：把首页直接做成推荐页，而不是传统的「介绍页 + 二级页面」。

理由：
    · 用户打开网站的目的就是「今天穿什么」，让这一步零跳转
    · 访客无需注册即可获得基础推荐（使用系统预置衣柜）
    · 登录用户自动升级为个性化推荐，并展开反馈入口

这样未登录用户第一屏就能看到实际可用的结果，
而不是先被要求注册——这对后续收集反馈数据也更友好。

天气信息的三个时间维度都在本页闭环：
    昨天 → 用于对比（今天比昨天冷还是暖，要不要增减衣服）
    今天 → 用于当下的推荐（原有逻辑）
    明天 → 用于提前准备（明天穿什么，今晚就能决定）
"""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from app.db import session_scope
from app.routes import current_user
from app.routes.location import current_location
from app.services.geocode import hot_cities
from app.services.pipeline import build_recommendation
from app.services.weather import WeatherError, get_weather_cached

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()

    activity = request.args.get("activity", "sitting")
    occasion = request.args.get("occasion", "casual")

    # ---- 位置解析（优先级见 _resolve_location）----
    lat, lon, city, loc = _resolve_location(user)

    # ---- 气象数据 ----
    # 一次请求即包含今天 / 昨天 / 明天（见 services/weather.py）
    weather = None
    error = None
    try:
        weather = get_weather_cached(lat, lon, city_name=city)
    except WeatherError as exc:
        error = str(exc)

    # ---- 推荐（访客与登录用户走同一链路）----
    result = None
    comparison = None
    tomorrow = None
    tomorrow_rec = None
    day_cards = []

    if weather is not None:
        comparison = weather.compare_with_yesterday()
        tomorrow = weather.tomorrow_daily

        # 三日数据打包成一组，供页面在同一区块内并列展示。
        # 在路由里组装而非模板里用条件拼接，避免模板出现大量 if 分支。
        for offset, label, key in (
            (-1, "昨天", "yesterday"),
            (0, "今天", "today"),
            (1, "明天", "tomorrow"),
        ):
            d = {
                -1: weather.yesterday_daily,
                0: weather.today_daily,
                1: weather.tomorrow_daily,
            }[offset]
            if d is not None:
                day_cards.append({"d": d, "label": label, "key": key})

        with session_scope() as s:
            result = build_recommendation(
                s, user, weather, activity=activity, occasion=occasion,
                persist=user is not None,
            )

            if tomorrow is not None:
                # 明日推荐不落库（persist=False）：
                # Recommendation 记录是穿着反馈的挂载点，而明天的衣服还没穿，
                # 落库只会产生一批永远拿不到反馈的孤儿记录，反而污染校准样本。
                tomorrow_rec = build_recommendation(
                    s, user, tomorrow.to_weather(city_name=weather.city_name),
                    activity=activity, occasion=occasion, persist=False,
                )

    return render_template(
        "index.html",
        user=user,
        weather=weather,
        error=error,
        r=result,
        cmp=comparison,
        days=day_cards,
        tomorrow=tomorrow,
        tomorrow_r=tomorrow_rec,
        loc=loc,
        hot_cities=hot_cities(),
        config=current_app.config,
    )


def _resolve_location(user):
    """
    确定本次请求使用的位置。

    优先级（高 → 低）：
        1. URL 参数 ?lat=&lon=&city=   —— 单次请求显式指定，最高优先
        2. 会话中的位置                —— 用户最近一次在界面上选择的地点
        3. 用户资料中的位置            —— 登录用户上次保存的地点
        4. 系统默认（config.py）        —— 金华

    之所以把会话放在资料之前：用户在界面上刚改过城市，理应立刻生效，
    而不是被资料里的旧值覆盖。资料的作用是「换会话/换设备后仍记得」。
    """
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    city = request.args.get("city")
    if lat is not None and lon is not None:
        return lat, lon, city, {"lat": lat, "lon": lon, "name": city or "", "source": "url"}

    loc = current_location()
    if loc:
        return loc["lat"], loc["lon"], loc.get("name"), loc

    if user is not None and user.latitude is not None and user.longitude is not None:
        info = {
            "lat": user.latitude,
            "lon": user.longitude,
            "name": user.city_name or "",
            "source": "profile",
        }
        return user.latitude, user.longitude, user.city_name, info

    return None, None, None, None
