"""
气象数据服务 —— 基于 Open-Meteo

选型说明：
    Open-Meteo 提供免费的实时预报与历史气象数据接口，
    **无需注册 API Key**，适合本项目这类教学与研究用途。
    同时其历史数据接口可用于生成「情境回忆问卷」中的真实气象背景，
    使用户回忆某天的穿着感受时，系统能自动带出当天的真实气象条件。

接口说明：
    实时预报  https://api.open-meteo.com/v1/forecast
    历史数据  https://archive-api.open-meteo.com/v1/archive

关于「昨天」的数据来源（重要）
    获取昨日数据**不使用 archive-api**，而是在预报接口上加 past_days=1。
    原因是 ERA5 再分析资料存在数天延迟，archive 接口往往查不到「昨天」，
    会让首页的同比对比在每天最需要的时候恰好失效。
    past_days=1 + forecast_days=2 一次返回昨天 / 今天 / 明天三天，
    三天出自同一批预报，口径一致，也省掉一次网络请求。
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import asdict, dataclass, fields
from typing import Any

import requests

import config

# ------------------------------------------------------------------
# 气象数据模型
# ------------------------------------------------------------------


@dataclass
class Weather:
    """一次气象观测/预报结果。"""

    ta: float                       # 气温 (°C)
    apparent_ta: float              # 体感温度 (°C)
    rh: float                       # 相对湿度 (%)
    wind_speed: float               # 风速 (m/s)
    precip_prob: float              # 降水概率 (%)
    precip: float                   # 当前降水量 (mm)
    weather_code: int               # WMO 天气代码
    temp_max: float | None = None   # 当日最高温
    temp_min: float | None = None   # 当日最低温
    city_name: str | None = None
    fetched_at: str | None = None
    # 该数据来自**过期缓存**时，记录其年龄（秒）；实时取到的为 None。
    # 用于在页面上标注「数据为 X 前的缓存」，避免把旧数据当成实时值展示。
    stale_seconds: float | None = None

    # ---- 昨日 / 明日摘要（与 today 同出一批 daily 数据，见 fetch_current）----
    # 三者都是可选：接口缺字段时对应项为 None，页面按需降级显示，不影响主流程。
    today_daily: "DailySummary | None" = None
    yesterday_daily: "DailySummary | None" = None
    tomorrow_daily: "DailySummary | None" = None

    @property
    def weather_text(self) -> str:
        """将 WMO 天气代码翻译为中文描述。"""
        return WMO_CODES.get(self.weather_code, f"未知({self.weather_code})")

    def compare_with_yesterday(self) -> "DayComparison | None":
        """
        今天与昨天的体感对比；缺少昨日数据时返回 None（页面自动隐藏该模块）。

        比较口径是「日均体感 vs 日均体感」，而不是「当前体感 vs 昨天日均」：
        后者会把一天中的时段差异（如傍晚读数对比全天平均）误当成冷暖差异，
        在昼夜温差大的日子里会给出方向相反的结论。
        """
        if self.yesterday_daily is None:
            return None

        today = self.today_daily
        if today is None:
            # 兜底：接口未返回 daily 摘要时，用当前读数构造一个「今日」
            today = DailySummary(
                date=(self.fetched_at or "")[:10],
                ta_mean=self.ta,
                ta_max=self.temp_max,
                ta_min=self.temp_min,
                apparent_mean=self.apparent_ta,
                rh=self.rh,
                wind_speed=self.wind_speed,
                precip_prob=self.precip_prob,
                precip=self.precip,
                weather_code=self.weather_code,
            )
        return DayComparison(today=today, yesterday=self.yesterday_daily)

    @classmethod
    def from_payload(cls, payload: dict) -> "Weather":
        """
        从缓存 payload 还原 Weather。

        之所以需要这一步：缓存的 payload 是 JSON 列，asdict() 会把嵌套的
        DailySummary 压成普通 dict，直接 Weather(**payload) 之后
        `w.yesterday_daily.apparent` 这类属性访问就会失效。
        同时过滤掉未知键，保证旧版本写入的缓存不会让构造直接报错。
        """
        data = dict(payload)
        for key in ("today_daily", "yesterday_daily", "tomorrow_daily"):
            val = data.get(key)
            if isinstance(val, dict):
                data[key] = DailySummary(
                    **{k: v for k, v in val.items() if k in _DAILY_KEYS}
                )
            elif val is not None and not isinstance(val, DailySummary):
                data.pop(key, None)

        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class DailySummary:
    """
    单日气象摘要。

    用同一结构承载「昨日」与「明日」两种用途，因为二者在接口层本就是
    同一份 daily 数组的不同下标，拆成两个类只会带来重复的解析代码。
    """

    date: str                               # YYYY-MM-DD
    ta_mean: float                          # 日均气温 (°C)
    ta_max: float | None = None
    ta_min: float | None = None
    apparent_mean: float | None = None      # 日均体感温度 (°C)
    apparent_max: float | None = None
    apparent_min: float | None = None
    rh: float = 60.0
    wind_speed: float = 0.0
    precip_prob: float = 0.0
    precip: float = 0.0
    weather_code: int = 0
    sunrise: str | None = None
    sunset: str | None = None

    @property
    def weather_text(self) -> str:
        return WMO_CODES.get(self.weather_code, f"未知({self.weather_code})")

    @property
    def apparent(self) -> float:
        """日均体感温度；接口未提供时用 BOM 公式本地估算。"""
        if self.apparent_mean is not None:
            return float(self.apparent_mean)
        return _apparent_temperature(self.ta_mean, self.rh, self.wind_speed)

    @property
    def ta_span(self) -> float | None:
        """昼夜温差 (°C)。"""
        if self.ta_max is None or self.ta_min is None:
            return None
        return float(self.ta_max) - float(self.ta_min)

    @property
    def span_hint(self) -> str | None:
        """
        昼夜温差较大时的分层穿法提示。

        阈值取 8℃：低于此值时「一天一套」基本够用；超过 11℃ 则往往需要
        早晚加脱的层次，故给出更强的措辞。
        """
        span = self.ta_span
        if span is None or span < 8.0:
            return None
        if span >= 11.0:
            return (f"昼夜温差 {span:.0f}℃，早晚与午间体感差异明显，"
                    f"建议采用可脱卸的分层穿法")
        return f"昼夜温差 {span:.0f}℃，建议中层选便于脱卸的款式"

    @property
    def weekday_cn(self) -> str:
        try:
            d = dt.date.fromisoformat(self.date)
        except (ValueError, TypeError):
            return ""
        return "周" + "一二三四五六日"[d.weekday()]

    @property
    def date_label(self) -> str:
        """如「9月23日 周三」。"""
        try:
            d = dt.date.fromisoformat(self.date)
        except (ValueError, TypeError):
            return self.date
        return f"{d.month}月{d.day}日 {self.weekday_cn}"

    @property
    def date_short(self) -> str:
        """如「09-23」（零填充的「月-日」）。

        供日期切换页签用的紧凑写法：页签只有一行的宽度，
        「9月23日 周三」排不下三枚，故页签里只留「昨天 09-23」。
        """
        try:
            d = dt.date.fromisoformat(self.date)
        except (ValueError, TypeError):
            return ""
        return f"{d.month:02d}-{d.day:02d}"

    @property
    def date_md(self) -> str:
        """如「9月23日」（不补零的「月日」）。

        供日期切换页签的「选中即弹出」用：常态页签只显示标签，选中的那枚
        再补出具体日期。取「月日」而非「月日 周X」——页签一行要放三枚，
        周几已由页签 title（date_label）兜底，故这里只留最短的可读日期。
        """
        try:
            d = dt.date.fromisoformat(self.date)
        except (ValueError, TypeError):
            return ""
        return f"{d.month}月{d.day}日"

    def to_weather(self, city_name: str | None = None) -> Weather:
        """
        转换为 Weather，供推荐流水线直接复用。

        口径选择：以**日均**气温/体感作为求解背景，而非当日最高温。
        因为一条推荐要覆盖全天穿着，用最高温求解会系统性偏薄；
        昼夜温差的影响另由 span_hint 以「分层可脱卸」的方式提示。
        """
        return Weather(
            ta=self.ta_mean,
            apparent_ta=self.apparent,
            rh=self.rh,
            wind_speed=self.wind_speed,
            precip_prob=self.precip_prob,
            precip=self.precip,
            weather_code=self.weather_code,
            temp_max=self.ta_max,
            temp_min=self.ta_min,
            city_name=city_name,
            fetched_at=dt.datetime.now().isoformat(timespec="seconds"),
        )


@dataclass
class DayComparison:
    """
    今天与昨天的体感对比，以及由此推出的穿衣增减建议。

    分档阈值取 1℃ / 3℃：
        · 1℃ 以内——日均体感相差不足 1℃ 时，人难以稳定分辨冷热差异，
          此时提示「加减衣服」属于噪声，不如告诉用户按昨天的穿法即可；
        · 3℃ 以上——着装单层热阻通常相差 0.15~0.25 clo，对应体感差 3℃ 量级，
          足以跨过一个完整的着装层级（如薄外套换厚外套），故单独分档。
    """

    today: DailySummary
    yesterday: DailySummary
    # 对比基准日的称呼。字段名沿用 today/yesterday 是因为本类最初只服务
    # 「今天 vs 昨天」；接入日切换后，同一套逻辑也要用于「明天 vs 今天」，
    # 故把称呼抽成参数，避免结论文案写死成「比昨天」。
    baseline_label: str = "昨天"

    @property
    def d_ta(self) -> float:
        """日均气温差值（今天 − 昨天，℃）。"""
        return self.today.ta_mean - self.yesterday.ta_mean

    @property
    def d_apparent(self) -> float:
        """日均体感差值（今天 − 昨天，℃）。正值表示今天更暖。"""
        return self.today.apparent - self.yesterday.apparent

    @property
    def level(self) -> str:
        d = self.d_apparent
        if d <= -3.0:
            return "much-colder"
        if d <= -1.0:
            return "colder"
        if d < 1.0:
            return "same"
        if d < 3.0:
            return "warmer"
        return "much-warmer"

    @property
    def label(self) -> str:
        b = self.baseline_label
        return {
            "much-colder": "明显更冷",
            "colder": "略偏冷",
            "same": f"与{b}相当",
            "warmer": "略偏暖",
            "much-warmer": "明显更暖",
        }[self.level]

    @property
    def advice(self) -> str:
        b = self.baseline_label
        return {
            "much-colder": f"建议比{b}多加一层：中层换厚款，或把外套升级为更保暖的款式",
            "colder": f"可在{b}的基础上加一件薄层，或把外套换成稍厚的一件",
            "same": f"按{b}的穿法即可，无需增减",
            "warmer": f"可比{b}少穿一层，或把中层换成薄款",
            "much-warmer": f"建议减掉一层中层，内层可换短袖或薄长袖",
        }[self.level]

    @property
    def summary(self) -> str:
        """一句话结论，如「日均体感 29.8℃，比昨天低 0.3℃」。"""
        d = self.d_apparent
        b = self.baseline_label
        if abs(d) < 0.05:
            return f"与{b}几乎一致（日均体感 {self.today.apparent:.1f}℃）"
        direction = "高" if d > 0 else "低"
        return (f"日均体感 {self.today.apparent:.1f}℃，"
                f"比{b}{direction} {abs(d):.1f}℃")

    @property
    def tone(self) -> str:
        """供模板选择配色：偏冷 / 相当 / 偏暖。"""
        if self.d_apparent <= -1.0:
            return "cold"
        if self.d_apparent >= 1.0:
            return "warm"
        return "same"


_DAILY_KEYS = {f.name for f in fields(DailySummary)}


# WMO 天气代码 → 中文描述
WMO_CODES: dict[int, str] = {
    0: "晴", 1: "大部晴朗", 2: "多云", 3: "阴",
    45: "雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    56: "冻毛毛雨", 57: "强冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "小阵雨", 81: "阵雨", 82: "强阵雨",
    85: "小阵雪", 86: "大阵雪",
    95: "雷阵雨", 96: "雷阵雨伴小冰雹", 99: "雷阵雨伴大冰雹",
}


class WeatherError(RuntimeError):
    """
    气象服务异常。

    分两条信息，**不要混用**：

        message  给用户看的短句。不含库名、URL、端口、堆栈等技术细节。
        detail   给日志用的完整技术信息。只写日志，绝不渲染到页面上。

    为什么这样分：原先直接把原始异常拼进消息并渲染——
    `raise WeatherError(f"气象接口请求失败：{exc}")`，而路由把 str(exc)
    交给模板。实测断网时用户看到的是：

        HTTPSConnectionPool(host='127.0.0.1', port=9): Max retries exceeded
        with url: /nope?latitude=29.0784&longitude=119.6474&current=...

    既看不懂，又把内部接口地址与查询参数一并暴露了。
    """

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or message


# ------------------------------------------------------------------
# 天气类型判断（供硬约束使用）
# ------------------------------------------------------------------
# 两个判定函数只依赖 precip_prob / precip / wind_speed 三个字段，
# 因此 Weather 与 DailySummary 都能直接传入（明日推荐即复用后者）。
def is_rainy(w: "Weather | DailySummary") -> bool:
    """判断是否需要防雨。降水概率大于 40% 或当前有降水。"""
    return w.precip_prob > 40.0 or w.precip > 0.1


def is_windy(w: "Weather | DailySummary") -> bool:
    """判断是否需要防风。风速达到 5.5 m/s（约 4 级风）以上。"""
    return w.wind_speed >= 5.5


# ------------------------------------------------------------------
# 接口调用
# ------------------------------------------------------------------

# daily 需要的字段：既覆盖今日温区（原有逻辑），也覆盖昨日对比与明日预报。
# apparent_temperature_* 是接口直接给出的体感温度，比自己用日均温估算更准，
# 因此优先使用；缺失时才回退到本地 BOM 公式。
DAILY_FIELDS = ",".join(
    [
        "temperature_2m_max",
        "temperature_2m_min",
        "temperature_2m_mean",
        "apparent_temperature_max",
        "apparent_temperature_min",
        "apparent_temperature_mean",
        "precipitation_probability_max",
        "precipitation_sum",
        "weather_code",
        "wind_speed_10m_max",
        "relative_humidity_2m_mean",
        "sunrise",
        "sunset",
    ]
)


def fetch_current(
    latitude: float | None = None,
    longitude: float | None = None,
    city_name: str | None = None,
    timeout: int | None = None,
) -> Weather:
    """
    获取实时气象数据，并同时带回昨天与明天的单日摘要。

    参数缺省时使用配置中的默认坐标（金华市）。

    一次请求取三天而不是分三次：
        · 同比对比与明日预报用的是同一份预报产品，口径一致；
        · 少两次外部请求，也少两次被限流的可能。
    """
    lat = latitude if latitude is not None else config.BaseConfig.DEFAULT_LATITUDE
    lon = longitude if longitude is not None else config.BaseConfig.DEFAULT_LONGITUDE

    params = {
        "latitude": lat,
        "longitude": lon,
        "current": ",".join(
            [
                "temperature_2m",
                "relative_humidity_2m",
                "apparent_temperature",
                "precipitation",
                "weather_code",
                "wind_speed_10m",
            ]
        ),
        "daily": DAILY_FIELDS,
        "wind_speed_unit": "ms",   # 默认是 km/h，此处统一为 m/s 以适配 PMV 计算
        "timezone": "auto",
        "past_days": 1,            # 昨天（用于同比对比）
        "forecast_days": 2,        # 今天 + 明天（用于明日预报）
    }

    try:
        resp = requests.get(
            config.BaseConfig.WEATHER_BASE_URL,
            params=params,
            timeout=timeout or config.BaseConfig.WEATHER_TIMEOUT,
        )
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
    except requests.RequestException as exc:
        # 用户看到的是短句；技术细节走 detail 进日志（见 WeatherError 的说明）
        raise WeatherError(
            "暂时无法获取气象数据，请检查网络后重试",
            detail=f"气象接口请求失败：{exc}",
        ) from exc
    except ValueError as exc:
        raise WeatherError(
            "气象数据格式异常，暂时无法解析",
            detail=f"气象接口返回内容无法解析：{exc}",
        ) from exc

    return _parse_weather(data, city_name)


def fetch_historical(
    date_str: str,
    latitude: float | None = None,
    longitude: float | None = None,
    city_name: str | None = None,
) -> Weather:
    """
    获取指定日期的历史气象数据（用于「情境回忆问卷」）。

    参数
    ----
    date_str : 日期，格式 YYYY-MM-DD
    """
    lat = latitude if latitude is not None else config.BaseConfig.DEFAULT_LATITUDE
    lon = longitude if longitude is not None else config.BaseConfig.DEFAULT_LONGITUDE

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": date_str,
        "end_date": date_str,
        "daily": "temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
                 "relative_humidity_2m_mean,wind_speed_10m_max,precipitation_sum",
        "wind_speed_unit": "ms",
        "timezone": "auto",
    }

    try:
        resp = requests.get(
            config.BaseConfig.WEATHER_ARCHIVE_URL,
            params=params,
            timeout=config.BaseConfig.WEATHER_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        raise WeatherError(
            "暂时无法获取历史气象数据",
            detail=f"历史气象接口请求失败：{exc}",
        ) from exc

    daily = data.get("daily") or {}
    temps_mean = daily.get("temperature_2m_mean") or [None]
    ta = temps_mean[0]
    if ta is None:
        raise WeatherError(f"未获取到 {date_str} 的气象数据（该日期可能超出历史数据范围）")

    rh_list = daily.get("relative_humidity_2m_mean") or [60.0]
    wind_list = daily.get("wind_speed_10m_max") or [0.0]
    precip_list = daily.get("precipitation_sum") or [0.0]
    tmax = (daily.get("temperature_2m_max") or [None])[0]
    tmin = (daily.get("temperature_2m_min") or [None])[0]

    rh = float(rh_list[0] or 60.0)
    wind = float(wind_list[0] or 0.0)
    precip = float(precip_list[0] or 0.0)

    return Weather(
        ta=float(ta),
        apparent_ta=_apparent_temperature(float(ta), rh, wind),
        rh=rh,
        wind_speed=wind,
        precip_prob=100.0 if precip > 0.5 else 0.0,
        precip=precip,
        weather_code=61 if precip > 0.5 else 0,
        temp_max=float(tmax) if tmax is not None else None,
        temp_min=float(tmin) if tmin is not None else None,
        city_name=city_name,
        fetched_at=dt.datetime.now().isoformat(timespec="seconds"),
    )


def _parse_weather(data: dict, city_name: str | None) -> Weather:
    """
    解析 Open-Meteo 预报接口的返回内容。

    注意：daily 数组因为带了 past_days=1，下标 0 是**昨天**而不是今天。
    因此这里一律先按日期定位「今天」，再取相邻两天，
    不再像早期版本那样直接取下标 0——那会把昨天的温区当成今天的显示。
    """
    cur = data.get("current") or {}
    daily = data.get("daily") or {}

    days = _parse_daily_series(daily)
    today, yesterday, tomorrow = _pick_days(days, (cur.get("time") or "")[:10])

    ta = float(cur.get("temperature_2m", 20.0))
    rh = float(cur.get("relative_humidity_2m", 60.0))
    wind = float(cur.get("wind_speed_10m", 0.0))
    apparent = float(cur.get("apparent_temperature", ta))

    # 今日温区优先取今日摘要；拿不到时退回当前读数，保证字段永不为空
    temp_max = today.ta_max if today is not None and today.ta_max is not None else ta
    temp_min = today.ta_min if today is not None and today.ta_min is not None else ta

    precip_prob = (
        today.precip_prob if today is not None else float(cur.get("precipitation", 0.0))
    )

    return Weather(
        ta=ta,
        apparent_ta=apparent,
        rh=rh,
        wind_speed=wind,
        precip_prob=precip_prob,
        precip=float(cur.get("precipitation", 0.0)),
        weather_code=int(cur.get("weather_code", 0)),
        temp_max=temp_max,
        temp_min=temp_min,
        city_name=city_name,
        fetched_at=dt.datetime.now().isoformat(timespec="seconds"),
        today_daily=today,
        yesterday_daily=yesterday,
        tomorrow_daily=tomorrow,
    )


def _parse_daily_series(daily: dict) -> list[DailySummary]:
    """把 daily 数组逐日解析成 DailySummary 列表（缺字段的日子直接跳过）。"""
    times = daily.get("time") or []
    out: list[DailySummary] = []

    for i, date_str in enumerate(times):
        ta_mean = _at(daily, "temperature_2m_mean", i)
        if ta_mean is None:
            # 日均温是必备字段，缺失说明这一天没有有效数据，跳过
            continue

        out.append(
            DailySummary(
                date=str(date_str),
                ta_mean=float(ta_mean),
                ta_max=_at(daily, "temperature_2m_max", i),
                ta_min=_at(daily, "temperature_2m_min", i),
                apparent_mean=_at(daily, "apparent_temperature_mean", i),
                apparent_max=_at(daily, "apparent_temperature_max", i),
                apparent_min=_at(daily, "apparent_temperature_min", i),
                rh=_at(daily, "relative_humidity_2m_mean", i) or 60.0,
                wind_speed=_at(daily, "wind_speed_10m_max", i) or 0.0,
                precip_prob=_at(daily, "precipitation_probability_max", i) or 0.0,
                precip=_at(daily, "precipitation_sum", i) or 0.0,
                weather_code=int(_at(daily, "weather_code", i) or 0),
                sunrise=_at(daily, "sunrise", i),
                sunset=_at(daily, "sunset", i),
            )
        )

    return out


def _at(daily: dict, key: str, i: int) -> Any:
    """安全取 daily 数组中第 i 个值：数组缺失、长度不足或值为 null 时返回 None。"""
    vals = daily.get(key)
    if not vals or i >= len(vals):
        return None
    return vals[i]


def _pick_days(
    days: list[DailySummary], today_str: str
) -> tuple[DailySummary | None, DailySummary | None, DailySummary | None]:
    """
    从连续日期中定位「今天」，并返回（今天, 昨天, 明天）。

    以接口返回的 current.time 为准去匹配，而不是硬编码下标 1，
    这样即使接口某天缺数据、或将来调整 past_days，也不会整体错位。
    """
    if not days:
        return None, None, None

    idx = next((i for i, d in enumerate(days) if d.date == today_str), None)
    if idx is None:
        # 兜底：past_days=1 时今天通常位于下标 1
        idx = min(1, len(days) - 1)

    today = days[idx]
    yesterday = days[idx - 1] if idx - 1 >= 0 else None
    tomorrow = days[idx + 1] if idx + 1 < len(days) else None
    return today, yesterday, tomorrow


def _apparent_temperature(ta: float, rh: float, wind: float) -> float:
    """
    体感温度的本地估算（历史数据接口不直接提供该字段时使用）。

    采用澳大利亚气象局（BOM）的 Apparent Temperature 公式，
    综合气温、湿度与水汽压、风速的影响。
    """
    import math

    e = (rh / 100.0) * 6.105 * math.exp(17.27 * ta / (237.7 + ta))  # 水汽压 hPa
    return ta + 0.33 * e - 0.70 * wind - 4.00


# ------------------------------------------------------------------
# 带缓存的数据获取
# ------------------------------------------------------------------
def get_weather_cached(
    latitude: float | None = None,
    longitude: float | None = None,
    city_name: str | None = None,
    ttl: int | None = None,
) -> Weather:
    """
    获取实时气象数据，优先读数据库缓存。

    缓存有两重作用：
      1. 避免频繁调用外部接口被限流；
      2. **断网时用最近一次的数据把演示撑过去**。

    第 2 点原先只是文档里的承诺、代码里并没有实现：缓存只在 TTL（默认
    30 分钟）内被采用，一旦过期就直连接口，接口不通则整个页面报错。
    也就是说，只要演示前半小时内没刷过页面，断网就必挂。

    现在的顺序是：
        缓存新鲜 → 直接用
        缓存过期 → 先留着；尝试取实时数据
        实时失败 → **退回那条过期缓存**并在结果上标记 stale_seconds
        无缓存可退 → 才抛出异常

    退回旧数据时必须让用户知道，否则会把过期温度当成实时值展示，
    因此 Weather.stale_seconds 会带上年龄，页面据此给出提示。
    """
    from app.db import session_scope
    from app.models import WeatherCache

    lat = latitude if latitude is not None else config.BaseConfig.DEFAULT_LATITUDE
    lon = longitude if longitude is not None else config.BaseConfig.DEFAULT_LONGITUDE
    ttl = ttl if ttl is not None else config.BaseConfig.WEATHER_CACHE_TTL

    # 缓存粒度取到小数点后两位（约 1km），避免因为坐标抖动导致缓存失效。
    # 前缀 wx2 是缓存格式版本：旧缓存不含昨日/明日字段，换个键即可立即失效重取，
    # 否则页面要等到 TTL 过期才会出现新模块。
    # 缓存键必须把 city_name 一并纳入。
    # 早期只用坐标做键，而 payload 里存了地名，导致「谁先访问，
    # 其地名就被缓存下来展示给所有用户」——实测中访客会看到自检脚本
    # 写入的「金华」而非「当前位置」。键里带上地名即可消除该串号。
    key = f"wx3_{round(lat, 2)}_{round(lon, 2)}_{city_name or ''}"

    stale: tuple[Weather, float] | None = None
    prefix = f"wx3_{round(lat, 2)}_{round(lon, 2)}_"

    def _load_stale_any() -> tuple[Weather, float] | None:
        """
        按坐标前缀找**任意**一条缓存，取最新的一条。

        为什么需要这一步：缓存键里带了 city_name（见下方注释，是为了避免
        「谁先访问、其地名就展示给所有人」的串号问题），但同一个地点在不同
        路径下传进来的 city_name 可能不同——例如首次访问时 session 里还没有
        地名、传 None，之后用户选了城市才传 '金华'。键因此对不上，
        **断网回退会在真实路径上悄悄失效**（实测：写入用 '金华'、
        页面读取用 None，取不到缓存直接报错）。

        所以精确键之外再按坐标兜底：宁可展示同坐标下的旧数据，
        也好过整个页面不可用。地名串号的风险仅限这一条降级路径，
        且展示的是同一坐标的数据，影响可接受。
        """
        try:
            with session_scope() as s:
                row = (
                    s.query(WeatherCache)
                    .filter(WeatherCache.cache_key.like(prefix + "%"))
                    .order_by(WeatherCache.fetched_at.desc())
                    .first()
                )
                if row is None:
                    return None
                age = (dt.datetime.now() - row.fetched_at).total_seconds()
                return Weather.from_payload(row.payload), age
        except Exception:  # noqa: BLE001 - 兜底路径，任何异常都不应阻断
            return None

    try:
        with session_scope() as s:
            row = s.query(WeatherCache).filter_by(cache_key=key).one_or_none()
            if row is not None:
                age = (dt.datetime.now() - row.fetched_at).total_seconds()
                if age < ttl:
                    return Weather.from_payload(row.payload)
                # 已过期但先留着——下面取实时数据失败时用它兜底
                stale = (Weather.from_payload(row.payload), age)
    except Exception:  # noqa: BLE001 - 缓存不可用时不应阻断主流程
        pass

    try:
        weather = fetch_current(lat, lon, city_name)
    except WeatherError as exc:
        if stale is None:
            stale = _load_stale_any()
        if stale is None:
            raise
        cached_weather, age = stale
        logging.getLogger(__name__).warning(
            "气象接口不可用，退回 %.0f 分钟前的缓存数据（%s）",
            age / 60.0, exc.detail,
        )
        cached_weather.stale_seconds = age
        return cached_weather

    try:
        with session_scope() as s:
            row = s.query(WeatherCache).filter_by(cache_key=key).one_or_none()
            if row is None:
                row = WeatherCache(cache_key=key, payload=asdict(weather))
                s.add(row)
            else:
                row.payload = asdict(weather)
                row.fetched_at = dt.datetime.now()
    except Exception:  # noqa: BLE001
        pass

    return weather


def weather_to_json(w: Weather) -> str:
    """序列化，供页面直接注入前端脚本使用。"""
    d = asdict(w)
    d["weather_text"] = w.weather_text
    d["is_rainy"] = is_rainy(w)
    d["is_windy"] = is_windy(w)
    return json.dumps(d, ensure_ascii=False)


if __name__ == "__main__":  # 手动自检：python app/services/weather.py
    print("=" * 62)
    print("气象服务自检（Open-Meteo，无需 API Key）")
    print("=" * 62)
    try:
        w = fetch_current(city_name="金华")
        print(f"  气温      : {w.ta} °C")
        print(f"  体感温度  : {w.apparent_ta} °C")
        print(f"  相对湿度  : {w.rh} %")
        print(f"  风速      : {w.wind_speed} m/s")
        print(f"  降水概率  : {w.precip_prob} %")
        print(f"  天气      : {w.weather_text}")
        print(f"  今日温区  : {w.temp_min} ~ {w.temp_max} °C")
        print(f"  需防雨    : {is_rainy(w)}")
        print(f"  需防风    : {is_windy(w)}")

        print("-" * 62)
        print("昨日 / 明日（同比对比与提前建议的数据基础）")
        print("-" * 62)

        if w.yesterday_daily is not None:
            y = w.yesterday_daily
            print(f"  昨天 {y.date_label}：日均气温 {y.ta_mean:.1f}℃ / "
                  f"日均体感 {y.apparent:.1f}℃ / {y.weather_text}")
        else:
            print("  昨天：接口未返回")

        if w.tomorrow_daily is not None:
            t = w.tomorrow_daily
            print(f"  明天 {t.date_label}：日均气温 {t.ta_mean:.1f}℃ / "
                  f"日均体感 {t.apparent:.1f}℃ / {t.weather_text} / "
                  f"降水概率 {t.precip_prob:.0f}% / 风速 {t.wind_speed:.1f} m/s")
            print(f"  明天温区  : {t.ta_min} ~ {t.ta_max} ℃"
                  f"（体感 {t.apparent_min} ~ {t.apparent_max} ℃）")
            print(f"  温差提示  : {t.span_hint or '温差不大，无需分层'}")
        else:
            print("  明天：接口未返回")

        cmp = w.compare_with_yesterday()
        if cmp is not None:
            print(f"  同比结论  : {cmp.summary}（{cmp.label}）")
            print(f"  穿衣建议  : {cmp.advice}")
        else:
            print("  同比结论  : 缺少昨日数据，无法对比")
    except WeatherError as e:
        print(f"  获取失败：{e}")
