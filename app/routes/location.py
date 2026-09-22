"""
位置设置路由

三种设置途径，最终都归一到同一个存储：
    ① 城市名检索  → POST /location/set  (city=杭州)
    ② 浏览器定位  → POST /location/set  (latitude=..&longitude=..&source=geolocation)
    ③ 快捷城市    → POST /location/set  (city=金华)

存储位置：
    · 会话（session）——所有用户都有，保证访客也能换地点
    · 用户资料（user.latitude/longitude/city_name）——登录用户额外持久化
      之所以两边都写：session 是即时生效的，DB 是跨设备/跨会话保留的。
      只写 DB 的话，访客无法换地点；只写 session 的话，换设备就丢。
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request, session

from app.db import session_scope
from app.models import User
from app.routes import current_user
from app.services.geocode import (
    hot_cities,
    nearest_city,
    place_from_form,
    search,
    search_city,
)

bp = Blueprint("location", __name__)

SESSION_KEY = "loc"


def current_location() -> dict | None:
    """读取当前会话中保存的位置（无则返回 None）。"""
    return session.get(SESSION_KEY)


def _save(lat: float, lon: float, name: str, admin: str, source: str) -> dict:
    """写入会话；登录用户同时写入资料表。"""
    payload = {
        "lat": round(float(lat), 4),
        "lon": round(float(lon), 4),
        "name": name or "未知地点",
        "admin": admin or "",
        "source": source,
    }
    session[SESSION_KEY] = payload

    user = current_user()
    if user is not None:
        with session_scope() as s:
            row = s.get(User, user.id)
            if row is not None:
                row.latitude = payload["lat"]
                row.longitude = payload["lon"]
                row.city_name = payload["name"]
    return payload


@bp.route("/set", methods=["POST"])
def set_location():
    """
    设置位置。接受两种请求体：

      · 城市名：city=杭州
        先在线检索，取第一条；无结果则退回内置城市表。

      · 坐标：latitude=..&longitude=..[&source=geolocation][&city=..]
        浏览器定位走这条。若未带城市名，用就近匹配内置城市表得到地名。
    """
    form = request.form if request.form else (request.get_json(silent=True) or {})

    raw_city = (form.get("city") or "").strip()
    raw_lat = form.get("latitude")
    raw_lon = form.get("longitude")
    source = (form.get("source") or "").strip() or "api"

    # ---- 路径一：坐标（浏览器定位）----
    if raw_lat not in (None, "") and raw_lon not in (None, ""):
        try:
            lat = float(raw_lat)
            lon = float(raw_lon)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "坐标格式不正确"}), 400

        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return jsonify({"ok": False, "error": "坐标超出有效范围"}), 400

        place = place_from_form(lat, lon, raw_city)
        if place is None:
            return jsonify({"ok": False, "error": "坐标无效"}), 400

        # 未提供城市名时，就近匹配得到地名；匹配只用于取名，
        # 查询仍使用浏览器返回的真实坐标，比城市中心更准
        if not raw_city:
            near = nearest_city(lat, lon)
            place.name = near.name
            place.admin = near.admin

        payload = _save(lat, lon, place.name, place.admin, "geolocation")
        return jsonify({"ok": True, "location": payload, "label": place.label})

    # ---- 路径二：城市名 ----
    if not raw_city:
        return jsonify({"ok": False, "error": "请提供城市名或坐标"}), 400

    hits = search(raw_city, count=6)
    if not hits:
        return jsonify(
            {"ok": False, "error": f"未找到「{raw_city}」，请换个名称试试"}
        ), 404

    place = hits[0]
    payload = _save(place.latitude, place.longitude, place.name, place.admin, place.source)
    return jsonify({"ok": True, "location": payload, "label": place.label})


@bp.route("/reset", methods=["POST"])
def reset_location():
    """清除已保存的位置，回到系统默认。"""
    session.pop(SESSION_KEY, None)

    user = current_user()
    if user is not None:
        with session_scope() as s:
            row = s.get(User, user.id)
            if row is not None:
                row.latitude = None
                row.longitude = None
                row.city_name = None

    return jsonify({"ok": True})


@bp.route("/search")
def search_location():
    """
    城市名检索接口（供前端输入框自动补全）。

    返回在线结果；接口不可用时返回内置表命中项，保证输入框不会空着。
    """
    q = (request.args.get("q") or "").strip()
    if len(q) < 1:
        return jsonify({"ok": True, "results": []})

    hits = search_city(q, count=8)
    degraded = False
    if not hits:
        from app.services.geocode import search_preset

        hits = search_preset(q)[:8]
        degraded = True

    return jsonify(
        {
            "ok": True,
            "degraded": degraded,          # 前端可据此提示「离线结果」
            "results": [p.to_dict() for p in hits],
        }
    )


@bp.route("/hot")
def hot_location():
    """快捷城市列表。"""
    return jsonify({"ok": True, "cities": [p.to_dict() for p in hot_cities()]})
