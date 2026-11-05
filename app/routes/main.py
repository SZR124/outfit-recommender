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
        # 页面上只显示面向用户的短句；技术细节（接口地址、库名、堆栈）
        # 写进日志，不渲染出去（详见 WeatherError 的说明）
        current_app.logger.warning("气象数据不可用：%s", exc.detail)
        error = exc.message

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
        # short 是零填充的「月-日」（MM-DD）；long 是不补零的「月日」（如 10月4日），
        # 供页签「选中即弹出」显示具体日期——常态页签只显示标签（昨天/今天/明天），
        # 只有当前选中的那枚再多出这个具体日期。三者（label/date/short/long）同源。
        day_cards = [
            {"key": k, "label": DAY_LABELS[k],
             "date": by_key[k].date_label, "short": by_key[k].date_short,
             "long": by_key[k].date_md}
            for k in DAY_ORDER
            if by_key[k] is not None
        ]

        day_data = by_key.get(day) or weather.today_daily
        if day_data is None:
            # 接口通了，但三天日报摘要全是 None——weather.py 明确说过这三个字段
            # 「都是可选：接口缺字段时对应项为 None」，Open-Meteo 确实偶发不给 daily。
            # 此时没有日均值，既无可展示读数也无从求解推荐，**必须置上错误标记**：
            # 否则 None 会一路传进模板，在取 day_data.ta_mean 时抛 500
            # （logs/app.log 2026-09-30 20:48 就是这么崩的），
            # 而气象数据本身是好的，用户只会看到一个莫名的空白错误页。
            error = "气象接口未返回当日天气摘要，暂时无法生成推荐，请稍后重试"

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


# ----------------------------------------------------------------------
# 健康检查
# ----------------------------------------------------------------------
@bp.route("/healthz")
def healthz():
    """
    部署健康检查端点。

    用途有三：
      · 容器编排 / 反向代理探活（Dockerfile 的 HEALTHCHECK 会打这里）
      · 发布后自检：一眼看出模型到底加载成功没有
      · 排查线上问题时区分「服务挂了」和「气象接口不通」

    **特别说明**：机器学习模型缺失时系统不会报错，而是静默降级为
    纯 PMV 基线（见 correction.BiasCorrector 的容错设计）。这在开发期
    是优点，在线上却是隐患——服务看着正常，推荐结果却和预期不同。
    因此这里把模型状态显式暴露出来，并作为判据之一。

    返回 200 表示服务可用；模型缺失时返回 200 但 status 为 degraded，
    便于监控区分「完全不可用」与「可用但降级」两种情况。
    """
    from app.services.correction import get_corrector

    checks: dict[str, object] = {}
    ok = True

    # ---- 数据库 ----
    try:
        from sqlalchemy import text

        with session_scope() as s:
            s.execute(text("SELECT 1"))
        checks["database"] = {"ok": True}
    except Exception:  # noqa: BLE001
        current_app.logger.exception("健康检查：数据库不可用")
        ok = False
        checks["database"] = {"ok": False, "note": "数据库检查失败"}

    # ---- 机器学习模型 ----
    c = get_corrector()
    checks["ml_model"] = {
        "ok": c.available,
        "note": "已加载" if c.available else "模型未加载",
    }

    # ---- 服装知识库 ----
    try:
        import config as cfg

        checks["garment_csv"] = {"ok": cfg.BaseConfig.GARMENT_CSV.exists()}
    except Exception:  # noqa: BLE001
        current_app.logger.exception("健康检查：服装字典读取失败")
        checks["garment_csv"] = {"ok": False, "note": "服装字典检查失败"}

    degraded = ok and not c.available
    return {
        "status": "degraded" if degraded else ("ok" if ok else "error"),
        "checks": checks,
    }, (200 if ok else 503)
