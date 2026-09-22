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
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict, dataclass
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

    @property
    def weather_text(self) -> str:
        """将 WMO 天气代码翻译为中文描述。"""
        return WMO_CODES.get(self.weather_code, f"未知({self.weather_code})")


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
    """气象服务异常。"""


# ------------------------------------------------------------------
# 天气类型判断（供硬约束使用）
# ------------------------------------------------------------------
def is_rainy(w: Weather) -> bool:
    """判断是否需要防雨。降水概率大于 40% 或当前有降水。"""
    return w.precip_prob > 40.0 or w.precip > 0.1


def is_windy(w: Weather) -> bool:
    """判断是否需要防风。风速达到 5.5 m/s（约 4 级风）以上。"""
    return w.wind_speed >= 5.5


# ------------------------------------------------------------------
# 接口调用
# ------------------------------------------------------------------
def fetch_current(
    latitude: float | None = None,
    longitude: float | None = None,
    city_name: str | None = None,
    timeout: int | None = None,
) -> Weather:
    """
    获取实时气象数据。

    参数缺省时使用配置中的默认坐标（金华市）。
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
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "wind_speed_unit": "ms",   # 默认是 km/h，此处统一为 m/s 以适配 PMV 计算
        "timezone": "auto",
        "forecast_days": 1,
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
        raise WeatherError(f"气象接口请求失败：{exc}") from exc
    except ValueError as exc:
        raise WeatherError(f"气象接口返回内容无法解析：{exc}") from exc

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
        raise WeatherError(f"历史气象接口请求失败：{exc}") from exc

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
    """解析 Open-Meteo 预报接口的返回内容。"""
    cur = data.get("current") or {}
    daily = data.get("daily") or {}

    def _first(key: str, default: float = 0.0) -> float:
        vals = daily.get(key)
        if vals:
            return float(vals[0])
        return default

    ta = float(cur.get("temperature_2m", 20.0))
    rh = float(cur.get("relative_humidity_2m", 60.0))
    wind = float(cur.get("wind_speed_10m", 0.0))
    apparent = float(cur.get("apparent_temperature", ta))

    return Weather(
        ta=ta,
        apparent_ta=apparent,
        rh=rh,
        wind_speed=wind,
        precip_prob=_first("precipitation_probability_max", 0.0),
        precip=float(cur.get("precipitation", 0.0)),
        weather_code=int(cur.get("weather_code", 0)),
        temp_max=_first("temperature_2m_max", ta),
        temp_min=_first("temperature_2m_min", ta),
        city_name=city_name,
        fetched_at=dt.datetime.now().isoformat(timespec="seconds"),
    )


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

    缓存的意义：一是避免频繁调用外部接口被限流，
    二是保证系统在断网时仍能使用最近一次的数据完成演示。
    """
    from app.db import session_scope
    from app.models import WeatherCache

    lat = latitude if latitude is not None else config.BaseConfig.DEFAULT_LATITUDE
    lon = longitude if longitude is not None else config.BaseConfig.DEFAULT_LONGITUDE
    ttl = ttl if ttl is not None else config.BaseConfig.WEATHER_CACHE_TTL

    # 缓存粒度取到小数点后两位（约 1km），避免因为坐标抖动导致缓存失效
    key = f"{round(lat, 2)}_{round(lon, 2)}"

    try:
        with session_scope() as s:
            row = s.query(WeatherCache).filter_by(cache_key=key).one_or_none()
            if row is not None:
                age = (dt.datetime.now() - row.fetched_at).total_seconds()
                if age < ttl:
                    return Weather(**row.payload)
    except Exception:  # noqa: BLE001 - 缓存不可用时不应阻断主流程
        pass

    weather = fetch_current(lat, lon, city_name)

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
    except WeatherError as e:
        print(f"  获取失败：{e}")
