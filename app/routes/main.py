"""
首页路由 —— 按日查看天气与穿搭

交互模型：页面上有一组「昨天 / 今天 / 明天」切换标签，
点哪天就显示哪天的天气与穿搭建议。三天数据一次性取回（一次接口请求
即可覆盖 past_days=1 + forecast_days=3），切换时只重建推荐、不重新请求气象。

设计决策：把首页直接做成推荐页，而不是传统的「介绍页 + 二级页面」。
    · 用户打开网站的目的就是「今天穿什么」，让这一步零跳转
    · 访客无需注册即可获得基础推荐（使用系统预置衣柜）
    · 登录用户自动升级为个性化推荐，并展开反馈入口
"""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from app.db import session_scope
from app.routes import current_user
from app.routes.location import current_location
from app.services.geocode import hot_cities
from app.services.pipeline import build_recommendation
from app.services.weather import DayComparison, WeatherError, get_weather_cached

bp = Blueprint("main", __name__)

# 可切换的日期，顺序即页面标签顺序
DAY_ORDER = ("yesterday", "today", "tomorrow")
DAY_LABELS = {"yesterday": "昨天", "today": "今天", "tomorrow": "明天"}
DEFAULT_DAY = "today"


@bp.route("/")
def index():
    user = current_user()

    activity = request.args.get("activity", "sitting")
    occasion = request.args.get("occasion", "casual")

    day = request.args.get("day", DEFAULT_DAY)
    if day not in DAY_ORDER:
        day = DEFAULT_DAY

    # ---- 位置解析（优先级见 _resolve_location）----
    lat, lon, city, loc = _resolve_location(user)

    # ---- 气象数据：一次请求覆盖昨天/今天/明天 ----
    weather = None
    error = None
    try:
        weather = get_weather_cached(lat, lon, city_name=city)
    except WeatherError as exc:
        error = str(exc)

    result = None
    comparison = None
    day_cards: list[dict] = []
    day_data = None

    if weather is not None:
        by_key = {
            "yesterday": weather.yesterday_daily,
            "today": weather.today_daily,
            "tomorrow": weather.tomorrow_daily,
        }

        # 标签栏数据：只保留接口实际返回了摘要的日子
        day_cards = [
            {"key": k, "label": DAY_LABELS[k], "date": by_key[k].date_label}
            for k in DAY_ORDER
            if by_key[k] is not None
        ]

        day_data = by_key.get(day) or weather.today_daily

        # ---- 与前一日的对比 ----
        # 以「选中日 vs 其前一天」为准，故明天对应「比今天」、今天对应「比昨天」。
        # 昨天没有更早的数据可比，此处自然为 None，页面隐藏该模块。
        idx = DAY_ORDER.index(day)
        if idx > 0:
            newer, older = by_key[DAY_ORDER[idx]], by_key[DAY_ORDER[idx - 1]]
            if newer is not None and older is not None:
                comparison = DayComparison(
                    newer, older, baseline_label=DAY_LABELS[DAY_ORDER[idx - 1]]
                )

        # ---- 生成选中日的推荐 ----
        if day_data is not None:
            with session_scope() as s:
                result = build_recommendation(
                    s,
                    user,
                    day_data.to_weather(city_name=weather.city_name),
                    activity=activity,
                    occasion=occasion,
                    # 只有「今天」的推荐才落库：Recommendation 记录是穿着反馈的挂载点，
                    # 明天的衣服还没穿、昨天已经过去，落库只会产生一批
                    # 永远拿不到反馈的孤儿记录，反而污染校准样本。
                    persist=(user is not None and day == DEFAULT_DAY),
                )

    return render_template(
        "index.html",
        user=user,
        weather=weather,
        error=error,
        r=result,
        cmp=comparison,
        days=day_cards,
        day=day,
        day_label=DAY_LABELS[day],
        day_data=day_data,
        # 仅「今天」额外提供当前时刻实测读数，作为日均值的补充参考
        now=weather if (weather is not None and day == DEFAULT_DAY) else None,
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
