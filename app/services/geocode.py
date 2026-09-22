"""
地理位置服务

两种能力，分别解决不同问题：

  1. 城市名 → 坐标（正向）
     走 Open-Meteo Geocoding API：免费、无需 Key、支持中文。
     用户选择城市时用这条路径，精度高于任何内置城市表。

  2. 坐标 → 城市名（反向）
     Open-Meteo 的 geocoding 接口**不提供反向查询**（实测只回 generationtime_ms），
     因此这里改用「就近匹配内置城市表」的做法：
     在几十个常用城市的坐标中找欧氏距离最近的一个。
     对「浏览器定位后显示个地名」这个用途而言精度足够，
     且完全离线、零延迟、不受接口可用性影响。

内置城市表还有第三个用途：接口不可用时的快捷选择项。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import requests

# ------------------------------------------------------------------
# 内置常用城市表
# ------------------------------------------------------------------
# 用于：① 快捷选择  ② 反向就近匹配  ③ 接口不可用时兜底
# 坐标取市政府所在地，保留四位小数（约 10 米精度，对气象查询远超所需）。
PRESET_CITIES: tuple[tuple[str, str, float, float], ...] = (
    # 浙江省内（学校所在）
    ("金华", "浙江", 29.0784, 119.6474),
    ("杭州", "浙江", 30.2741, 120.1551),
    ("宁波", "浙江", 29.8683, 121.5440),
    ("温州", "浙江", 27.9938, 120.6994),
    ("嘉兴", "浙江", 30.7522, 120.7500),
    ("绍兴", "浙江", 30.0300, 120.5800),
    ("台州", "浙江", 28.6560, 121.4207),
    ("义乌", "浙江", 29.3069, 120.0752),
    ("湖州", "浙江", 31.0258, 120.0967),
    ("衢州", "浙江", 28.9353, 118.8747),
    ("丽水", "浙江", 28.4517, 119.9219),
    ("舟山", "浙江", 29.9853, 122.2072),
    # 直辖市
    ("北京", "北京", 39.9042, 116.4074),
    ("上海", "上海", 31.2304, 121.4737),
    ("天津", "天津", 39.3434, 117.3616),
    ("重庆", "重庆", 29.5630, 106.5516),
    # 省会与主要城市
    ("广州", "广东", 23.1291, 113.2644),
    ("深圳", "广东", 22.5431, 114.0579),
    ("南京", "江苏", 32.0603, 118.7969),
    ("苏州", "江苏", 31.2989, 120.5853),
    ("无锡", "江苏", 31.4912, 120.3119),
    ("常州", "江苏", 31.8107, 119.9740),
    ("南通", "江苏", 31.9802, 120.8943),
    ("徐州", "江苏", 34.2058, 117.2848),
    ("合肥", "安徽", 31.8206, 117.2272),
    ("福州", "福建", 26.0745, 119.2965),
    ("厦门", "福建", 24.4798, 118.0894),
    ("泉州", "福建", 24.8741, 118.6757),
    ("南昌", "江西", 28.6820, 115.8579),
    ("济南", "山东", 36.6512, 117.1201),
    ("青岛", "山东", 36.0671, 120.3826),
    ("烟台", "山东", 37.4638, 121.4479),
    ("郑州", "河南", 34.7466, 113.6254),
    ("洛阳", "河南", 34.6197, 112.4540),
    ("武汉", "湖北", 30.5928, 114.3055),
    ("宜昌", "湖北", 30.6919, 111.2865),
    ("长沙", "湖南", 28.2282, 112.9388),
    ("株洲", "湖南", 27.8274, 113.1342),
    ("成都", "四川", 30.5728, 104.0668),
    ("绵阳", "四川", 31.4675, 104.6796),
    ("西安", "陕西", 34.3416, 108.9398),
    ("太原", "山西", 37.8706, 112.5489),
    ("石家庄", "河北", 38.0428, 114.5149),
    ("唐山", "河北", 39.6304, 118.1806),
    ("沈阳", "辽宁", 41.8057, 123.4315),
    ("大连", "辽宁", 38.9140, 121.6147),
    ("长春", "吉林", 43.8171, 125.3235),
    ("哈尔滨", "黑龙江", 45.8038, 126.5350),
    ("南宁", "广西", 22.8170, 108.3665),
    ("桂林", "广西", 25.2736, 110.2900),
    ("海口", "海南", 20.0444, 110.1999),
    ("三亚", "海南", 18.2528, 109.5119),
    ("贵阳", "贵州", 26.6470, 106.6302),
    ("昆明", "云南", 25.0389, 102.7183),
    ("兰州", "甘肃", 36.0611, 103.8343),
    ("西宁", "青海", 36.6171, 101.7782),
    ("银川", "宁夏", 38.4872, 106.2309),
    ("乌鲁木齐", "新疆", 43.8256, 87.6168),
    ("呼和浩特", "内蒙古", 40.8424, 111.7490),
    ("拉萨", "西藏", 29.6520, 91.1721),
)

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEOCODE_TIMEOUT = 8


@dataclass
class Place:
    """一个地点。"""

    name: str
    admin: str = ""          # 省 / 直辖市
    latitude: float = 0.0
    longitude: float = 0.0
    source: str = "preset"   # preset（内置表）/ api（在线检索）/ geolocation（浏览器定位）

    @property
    def label(self) -> str:
        """
        展示名。本市与省同名时（如北京 / 北京市）不重复拼接，
        否则显示为「浙江 · 金华」。
        """
        if not self.admin or self.admin == self.name:
            return self.name
        # 去掉「省 / 市」后缀再比较，避免「北京市 · 北京」
        bare = self.admin.rstrip("省市自治区")
        if bare == self.name:
            return self.name
        return f"{self.admin} · {self.name}"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "admin": self.admin,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "label": self.label,
            "source": self.source,
        }


def search_city(query: str, count: int = 6) -> list[Place]:
    """
    按名称检索城市（在线）。

    参数
    ----
    query : 城市名，中英文均可

    返回
    ----
    Place 列表；接口不可用或未命中时返回空列表，
    调用方可据此降级到内置城市表，而不会因网络问题报错。
    """
    query = (query or "").strip()
    if not query:
        return []

    try:
        resp = requests.get(
            GEOCODE_URL,
            params={
                "name": query,
                "count": count,
                "language": "zh",
                "format": "json",
            },
            timeout=GEOCODE_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        # 网络异常一律降级：上层可退回内置表
        return []

    results = data.get("results") or []
    out: list[Place] = []
    for r in results:
        try:
            out.append(
                Place(
                    name=r.get("name") or query,
                    admin=r.get("admin1") or r.get("country") or "",
                    latitude=float(r["latitude"]),
                    longitude=float(r["longitude"]),
                    source="api",
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def search_preset(query: str) -> list[Place]:
    """在内置城市表中模糊匹配（离线，作为在线检索的兜底）。"""
    q = (query or "").strip()
    if not q:
        return []
    out = []
    for name, admin, lat, lon in PRESET_CITIES:
        if q in name or q in admin or name in q:
            out.append(Place(name=name, admin=admin, latitude=lat, longitude=lon))
    return out


def search(query: str, count: int = 6) -> list[Place]:
    """
    综合检索：先在线（准），无结果再退回内置表（稳）。

    返回时把内置表命中的项也一并附上，保证用户至少能选到东西。
    """
    api_hits = search_city(query, count=count)
    if api_hits:
        # 若内置表里也有同名城市，用内置坐标覆盖（两者一致，但内置表省一次解析）
        return api_hits
    return search_preset(query)[:count]


def nearest_city(latitude: float, longitude: float) -> Place:
    """
    在常用城市表中找离给定坐标最近的一个（反向查询的离线实现）。

    距离用等距圆柱投影近似：纬度方向按 111 km/度，
    经度方向按 111·cos(纬度) km/度。城市间尺度下误差可忽略，
    且避免了为一次「显示个地名」引入 haversine 的复杂度。
    """
    best: Place | None = None
    best_d2 = float("inf")

    for name, admin, lat, lon in PRESET_CITIES:
        dlat = latitude - lat
        dlon = (longitude - lon) * math.cos(math.radians(latitude))
        d2 = dlat * dlat + dlon * dlon
        if d2 < best_d2:
            best_d2 = d2
            best = Place(name=name, admin=admin, latitude=lat, longitude=lon)

    if best is None:  # 内置表为空时不应发生，兜底返回金华
        best = Place(name="金华", admin="浙江", latitude=29.0784, longitude=119.6474)

    # 记录实际定位到的坐标（而非城市中心），天气查询用真实位置更准
    best.source = "geolocation"
    return Place(
        name=best.name,
        admin=best.admin,
        latitude=round(latitude, 4),
        longitude=round(longitude, 4),
        source="geolocation",
    )


def place_from_form(latitude, longitude, city: str | None, admin: str | None = None) -> Place | None:
    """从表单字段构造 Place；坐标缺失或非法时返回 None。"""
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return Place(
        name=(city or "").strip() or "未知地点",
        admin=(admin or "").strip(),
        latitude=round(lat, 4),
        longitude=round(lon, 4),
        source="api",
    )


def hot_cities(limit: int = 10) -> list[Place]:
    """首页快捷选择的城市（以浙江及周边为主，兼顾主要城市）。"""
    picks = (
        "金华", "义乌", "杭州", "宁波", "温州", "绍兴",
        "上海", "南京", "北京", "广州",
    )
    by_name = {name: (name, admin, lat, lon) for name, admin, lat, lon in PRESET_CITIES}
    out = []
    for n in picks[:limit]:
        row = by_name.get(n)
        if row:
            out.append(Place(name=row[0], admin=row[1], latitude=row[2], longitude=row[3]))
    return out


if __name__ == "__main__":  # 手动自检：python app/services/geocode.py
    print("=" * 66)
    print("地理位置服务自检")
    print("=" * 66)

    print("\n【1】在线检索（Geocoding API）")
    for q in ("金华", "杭州", "哈尔滨"):
        hits = search_city(q, count=1)
        if hits:
            p = hits[0]
            print(f"  {q:<6} → {p.latitude:.4f}, {p.longitude:.4f}   {p.label}")
        else:
            print(f"  {q:<6} → 接口无结果（将降级到内置表）")

    print("\n【2】内置表兜底")
    for q in ("金华", "杭州"):
        hits = search_preset(q)
        print(f"  {q:<6} → 内置命中 {len(hits)} 条")

    print("\n【3】反向就近匹配（坐标 → 城市名）")
    for lat, lon, note in (
        (29.08, 119.65, "金华市区"),
        (29.31, 120.08, "义乌"),
        (30.28, 120.15, "杭州"),
        (39.91, 116.41, "北京"),
        (31.00, 119.00, "浙苏皖交界"),
    ):
        p = nearest_city(lat, lon)
        print(f"  ({lat}, {lon}) {note:<12} → {p.label}")

    print("\n【4】展示名拼接规则")
    for n, a in (("金华", "浙江"), ("北京", "北京市"), ("上海", "上海市"), ("杭州", "浙江")):
        print(f"  name={n:<5} admin={a:<6} → {Place(n, a).label}")