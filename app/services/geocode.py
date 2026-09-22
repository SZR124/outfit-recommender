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

    # ---- 用于结果排序与消歧（在线检索时由接口提供）----
    country: str = ""
    population: int = 0
    feature_code: str = ""   # GeoNames 地物类别，如 PPLA（省会）/ PPL（居民点）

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

    @property
    def detail(self) -> str:
        """
        副标题：用于在结果列表中区分同名地点。

        中国有大量同名乡镇（如「西安」在陕西、湖南、贵州、广东都有），
        只显示省名仍不足以区分，故补充地物类别。
        """
        parts = []
        if self.admin:
            parts.append(self.admin)
        kind = FEATURE_KINDS.get(self.feature_code, "")
        if kind:
            parts.append(kind)
        elif self.population >= 100_000:
            parts.append(f"{self.population // 10000}万人")
        return " · ".join(parts) if parts else (self.country or "")

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "admin": self.admin,
            "country": self.country,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "label": self.label,
            "detail": self.detail,
            "feature_code": self.feature_code,
            "population": self.population,
            "source": self.source,
        }


# GeoNames 地物类别 → 中文说明（用于结果列表消歧）
FEATURE_KINDS: dict[str, str] = {
    "PPLC": "首都",
    "PPLA": "省会",
    "PPLA2": "地级市",
    "PPLA3": "县级市",
    "PPLA4": "区县",
    "PPL": "居民点",
    "AIRP": "机场",
    "ADM1": "省级行政区",
    "ADM2": "地级行政区",
    "ADM3": "县级行政区",
}

# 地物类别的排序优先级：数值越小越靠前
_FEATURE_PRIORITY: dict[str, int] = {
    "PPLC": 0, "PPLA": 1, "PPLA2": 2, "PPLA3": 3, "PPLA4": 4,
    "PPL": 6, "ADM1": 5, "ADM2": 6, "ADM3": 7, "AIRP": 9,
}

# 行政区划后缀。在线接口对带后缀的中文地名普遍返回 0 条
# （实测「北京市」「朝阳区」「临安区」均为 0 条，而「北京」「朝阳」有结果），
# 故检索前先剥离后缀再查，剥离结果一并返回供界面提示。
_ADMIN_SUFFIXES: tuple[str, ...] = (
    "特别行政区", "自治区", "自治州", "自治县", "市辖区",
    "地区", "新区", "矿区", "林区",
    "市", "区", "县", "镇", "乡", "省", "盟", "旗", "州",
)


def normalize_query(query: str) -> tuple[str, str | None]:
    """
    归一化检索词：剥离行政区划后缀。

    返回 (归一化后的词, 被剥离的后缀)；未剥离时后缀为 None。

    为什么要做这一步：Open-Meteo 的地理编码基于 GeoNames，
    对中文行政区划后缀的匹配很差——「北京市」查不到，而「北京」可以。
    用户最自然的输入方式恰恰是带后缀的，故在检索前剥离。
    """
    s = (query or "").strip()
    if len(s) <= 1:
        return s, None
    # 从长到短匹配，避免「自治区」被「区」抢先剥离
    for suf in sorted(_ADMIN_SUFFIXES, key=len, reverse=True):
        if s.endswith(suf) and len(s) > len(suf):
            return s[: -len(suf)], suf
    return s, None


def _rank_key(p: Place, query: str):
    """
    结果排序规则（依次比较）：

      1. 名称与检索词完全一致者优先——搜「西安」时，
         「西安」应排在「西安村」之前；
      2. 地物类别：省会 > 地级市 > 县级市 > 区县 > 居民点，
         避免出现「搜朝阳，第一条是重庆某村」这类结果；
      3. 人口降序——同名情况下人口多的通常是用户想要的那个；
      4. 内置表优先（其坐标经过人工核对）。
    """
    exact = 0 if p.name == query else 1
    feat = _FEATURE_PRIORITY.get(p.feature_code, 8)
    src = 0 if p.source == "preset" else 1
    return (exact, feat, -p.population, src)


def _query_api(name: str, count: int) -> list[Place]:
    """向 Geocoding API 发起一次检索并解析结果（不排序）。"""
    try:
        resp = requests.get(
            GEOCODE_URL,
            params={"name": name, "count": count, "language": "zh", "format": "json"},
            timeout=GEOCODE_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        # 网络异常一律降级：上层可退回内置表
        return []

    out: list[Place] = []
    for r in data.get("results") or []:
        try:
            out.append(
                Place(
                    name=r.get("name") or name,
                    admin=r.get("admin1") or "",
                    latitude=float(r["latitude"]),
                    longitude=float(r["longitude"]),
                    source="api",
                    country=r.get("country") or "",
                    population=int(r.get("population") or 0),
                    feature_code=r.get("feature_code") or "",
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def search_city(query: str, count: int = 8) -> list[Place]:
    """
    按名称检索城市（在线），含查询归一化与结果重排序。

    检索策略
    --------
    1. 先用**原词**检索——若用户输入已足够精确（如「金华」），直接命中；
    2. 原词无结果时，剥离行政区划后缀再检索——
       「北京市」「朝阳区」这类输入在原词检索下均为 0 条，剥离后即可命中；
    3. 两次都无结果则返回空列表，由上层降级到内置城市表。

    结果排序见 _rank_key()。
    """
    query = (query or "").strip()
    if not query:
        return []

    raw = _query_api(query, count)
    if not raw:
        normalized, suffix = normalize_query(query)
        if suffix and normalized:
            raw = _query_api(normalized, count)

    if not raw:
        return []

    # 排序时用归一化后的词做「完全匹配」判定，使「北京市」也能把「北京」排到首位
    key_word, _ = normalize_query(query)
    raw.sort(key=lambda p: _rank_key(p, key_word))
    return raw[:count]


def search_preset(query: str) -> list[Place]:
    """在内置城市表中模糊匹配（离线，作为在线检索的兜底）。"""
    q = (query or "").strip()
    if not q:
        return []
    key, _ = normalize_query(q)
    out = []
    for name, admin, lat, lon in PRESET_CITIES:
        if q in name or key in name or name in key or q in admin:
            out.append(Place(name=name, admin=admin, latitude=lat, longitude=lon,
                             country="中国", feature_code="PPLA2"))
    return out


def search(query: str, count: int = 8) -> tuple[list[Place], bool, str | None]:
    """
    综合检索：在线结果 + 内置表命中，合并去重后统一排序。

    返回
    ----
    (结果列表, 是否降级到内置表, 被剥离的行政区划后缀)

    为什么要把内置表结果也并进来：内置表的坐标经人工核对，
    且覆盖了一批在线库缺失的地名（实测「临安」在在线库中无结果）。
    两者合并后按同一规则排序，内置表在同等条件下优先。
    """
    q = (query or "").strip()
    if not q:
        return [], False, None

    key, suffix = normalize_query(q)

    api_hits = search_city(q, count=count * 2)
    preset_hits = search_preset(q)

    # 按 (名称, 归一化省份) 去重。省份需先剥离「省/市」后缀再比，
    # 否则「北京」与「北京市」会被当成两个地点重复出现。
    merged: dict[tuple[str, str], Place] = {}
    for p in preset_hits + api_hits:
        k = (p.name, p.admin.rstrip("省市自治区特别"))
        if k not in merged:
            merged[k] = p

    results = list(merged.values())
    results.sort(key=lambda p: _rank_key(p, key))

    # degraded 仅表示「在线检索无结果，当前展示的是内置表结果」。
    # 若两者都没有结果（如地名确实不在任何数据源中），不应标记为降级。
    degraded = (not api_hits) and bool(preset_hits)
    return results[:count], degraded, suffix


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
    print("=" * 72)
    print("地理位置服务自检")
    print("=" * 72)

    print("\n【1】行政区划后缀剥离")
    for q in ("北京市", "朝阳区", "临安区", "金华", "内蒙古自治区", "上海"):
        key, suf = normalize_query(q)
        mark = f"剥离「{suf}」→ {key}" if suf else "无后缀"
        print(f"  {q:<12} {mark}")

    print("\n【2】检索（含归一化与排序）")
    for q in ("北京市", "朝阳区", "西安", "金华", "临安", "hangzhou"):
        hits, degraded, suffix = search(q, count=3)
        tag = "  [内置表]" if degraded else ""
        note = f"  (已剥离「{suffix}」)" if suffix else ""
        print(f"  「{q}」{tag}{note}")
        if not hits:
            print("      无结果")
        for p in hits:
            print(f"      {p.name:<14} {p.detail:<20} {p.latitude:.3f}, {p.longitude:.3f}")

    print("\n【3】反向就近匹配（坐标 → 城市名）")
    for lat, lon, note in (
        (29.08, 119.65, "金华市区"),
        (29.31, 120.08, "义乌"),
        (39.91, 116.41, "北京"),
    ):
        p = nearest_city(lat, lon)
        print(f"  ({lat}, {lon}) {note:<10} → {p.label}")

    print("\n【4】展示名拼接")
    for n, a in (("金华", "浙江"), ("北京", "北京市"), ("上海", "上海市")):
        print(f"  name={n:<5} admin={a:<6} → {Place(n, a).label}")