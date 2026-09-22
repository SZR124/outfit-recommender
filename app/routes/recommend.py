"""
推荐与反馈路由。

推荐主流程：
    气象数据 → PMV 反解目标热阻 → 叠加个性化修正
    → 衣柜组合枚举搜索 → Top-N 候选 + 配件提示 + 缺口提示
    → 落库（保存候选列表，供后续偏好分析）
"""

from __future__ import annotations

import json

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from app.db import session_scope
from app.models import Feedback, Recommendation, WardrobeItem
from app.routes import current_user, login_required
from app.services import calibrator
from app.services.accessories import suggest_accessories
from app.services.matcher import build_context, enumerate_outfits
from app.services.thermal import ACTIVITY_LEVELS, estimate_vr, met_of, solve_optimal_clo
from app.services.weather import WeatherError, get_weather_cached, is_rainy, is_windy

bp = Blueprint("recommend", __name__)


@bp.route("/")
@login_required
def index():
    """生成并展示推荐结果。"""
    user = current_user()
    activity = request.args.get("activity", "sitting")
    if activity not in ACTIVITY_LEVELS:
        activity = "sitting"
    occasion = request.args.get("occasion", "casual")

    # ---- 1. 气象数据 ----
    try:
        weather = get_weather_cached(
            user.latitude, user.longitude, city_name=user.city_name
        )
    except WeatherError as exc:
        return render_template("recommend.html", error=f"获取气象数据失败：{exc}")

    # 风速处理：PMV 需要人体所在位置的相对风速，而非气象站 10 米高度风速。
    # 室内活动与户外活动差异显著，因此由活动强度决定折减方式。
    vr = estimate_vr(activity, weather.wind_speed)

    with session_scope() as s:
        # ---- 2. PMV 反解目标热阻 ----
        met = met_of(activity)
        thermal = solve_optimal_clo(
            ta=weather.ta, vr=vr, rh=weather.rh, met=met
        )

        # ---- 3. 叠加个性化修正（分层回退决定用哪一级参数）----
        items = (
            s.query(WardrobeItem)
            .filter_by(user_id=user.id, active=True)
            .all()
        )
        delta, delta_detail = calibrator.total_delta_for_outfit(s, user.id, items)
        target_for_user = thermal.target_clo + delta

        # ---- 4. 组合搜索 ----
        ctx = build_context(
            ta=weather.ta,
            wind_speed=weather.wind_speed,
            precip_prob=weather.precip_prob,
            occasion=occasion,
        )
        result = enumerate_outfits(
            items,
            target_for_user,
            ctx,
            top_n=3,
            clo_tolerance=0.35,
        )

        # ---- 5. 配件提示（独立规则线，不计入热阻）----
        thresholds = {
            k: calibrator.accessory_threshold(s, user.id, k)
            for k in calibrator.DEFAULT_ACCESSORY_THRESHOLDS
        }
        accessories = suggest_accessories(
            apparent_ta=weather.apparent_ta,
            wind_speed=weather.wind_speed,
            precip_prob=weather.precip_prob,
            thresholds=thresholds,
        )

        # ---- 6. 落库：保存候选列表而非仅最终结果 ----
        rec = Recommendation(
            user_id=user.id,
            ta=weather.ta,
            apparent_ta=weather.apparent_ta,
            rh=weather.rh,
            wind_speed=weather.wind_speed,
            precip_prob=weather.precip_prob,
            activity=activity,
            city_name=weather.city_name,
            target_clo=target_for_user,
            target_pmv=thermal.pmv,
            feasible=thermal.feasible,
            boundary=thermal.boundary,
            gap_hint=result.gap_hint,
            candidates=[c.to_dict() for c in result.candidates],
        )
        s.add(rec)
        s.flush()
        rec_id = rec.id

        payload = {
            "rec_id": rec_id,
            "weather": weather,
            "thermal": thermal,
            "delta": delta,
            "delta_detail": [d.describe() for d in delta_detail],
            "target_raw": thermal.target_clo,
            "target_user": target_for_user,
            "candidates": [c.to_dict() for c in result.candidates],
            "gap_hint": result.gap_hint,
            "relaxation_level": result.relaxation_level,
            "searched": result.searched_combinations,
            "feasible": result.feasible_combinations,
            "accessories": [a.to_dict() for a in accessories],
            "activity": activity,
            "activity_label": ACTIVITY_LEVELS[activity]["label"],
            "occasion": occasion,
            "wardrobe_count": len(items),
        }

    return render_template("recommend.html", **payload)


@bp.route("/feedback", methods=["POST"])
@login_required
def feedback():
    """
    提交反馈。

    接收两类信号并分别处理：
        · tsv（热感觉）→ 校准热阻参数
        · local_parts（局部不适）→ 调整配件触发阈值
        · chose_index（偏好）→ 记录用户选择，供权重调优
    """
    user = current_user()
    rec_id = request.form.get("rec_id", type=int)
    tsv_raw = request.form.get("tsv")
    wore = request.form.get("wore_recommended") == "yes"
    local_parts = request.form.getlist("local_parts")
    chose_index = request.form.get("chose_index", type=int)

    # 界面使用五档，内部映射到 ASHRAE 七点标度
    from app.services.thermal import FEEDBACK_CHOICES

    tsv = None
    if tsv_raw and tsv_raw in FEEDBACK_CHOICES:
        tsv = FEEDBACK_CHOICES[tsv_raw]["tsv"]

    with session_scope() as s:
        rec = s.get(Recommendation, rec_id) if rec_id else None
        ta = rec.ta if rec else 20.0
        activity = (rec.activity if rec else None) or "sitting"
        met = met_of(activity)

        # 复原当时所穿的搭配单品，用于信用分配与单品级更新
        outfit_items = _resolve_outfit_items(s, user.id, rec, chose_index)

        summary = calibrator.apply_feedback(
            s,
            user_id=user.id,
            tsv=tsv,
            ta=ta,
            outfit_items=outfit_items,
            wore_recommended=wore if tsv is not None else None,
            local_parts=local_parts,
            met=met,
        )

        # 记录偏好信号
        if rec is not None and chose_index is not None:
            rec.chosen_index = chose_index

        # 单品级反馈计数（决定单品级参数能否启用）
        for it in outfit_items:
            if it is not None:
                it.feedback_cnt = (it.feedback_cnt or 0) + 1

        s.add(
            Feedback(
                user_id=user.id,
                recommendation_id=rec_id,
                tsv=tsv,
                wore_recommended=wore if tsv is not None else None,
                chosen_index=chose_index,
                local_parts=local_parts or None,
                note=(request.form.get("note") or "").strip() or None,
            )
        )

    if summary.get("skipped"):
        flash(f"反馈已记录。{summary['skipped']}", "warning")
    else:
        flash("反馈已记录，个性化参数已更新", "success")
    return redirect(url_for("recommend.index"))


def _resolve_outfit_items(session, user_id: int, rec, chose_index):
    """根据推荐记录与用户选择，取出当时实际穿着搭配对应的衣柜单品。"""
    if rec is None or not rec.candidates:
        return []

    idx = chose_index if chose_index is not None else 0
    if idx < 0 or idx >= len(rec.candidates):
        idx = 0

    candidate = rec.candidates[idx]
    item_ids = [
        it.get("item_id") for it in candidate.get("items", []) if it.get("item_id")
    ]
    if not item_ids:
        return []

    return (
        session.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id, WardrobeItem.id.in_(item_ids))
        .all()
    )


@bp.route("/api/preview")
@login_required
def api_preview():
    """接口示例：返回当前气象条件下的目标热阻（供前端或实验脚本调用）。"""
    user = current_user()
    activity = request.args.get("activity", "sitting")
    try:
        w = get_weather_cached(user.latitude, user.longitude, city_name=user.city_name)
    except WeatherError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502

    r = solve_optimal_clo(
        ta=w.ta, vr=estimate_vr(activity, w.wind_speed), rh=w.rh, met=met_of(activity)
    )
    return jsonify(
        {
            "ok": True,
            "weather": {
                "ta": w.ta,
                "apparent_ta": w.apparent_ta,
                "rh": w.rh,
                "wind_speed": w.wind_speed,
                "text": w.weather_text,
            },
            "target_clo": round(r.target_clo, 4),
            "pmv": round(r.pmv, 4),
            "feasible": r.feasible,
            "boundary": r.boundary,
        }
    )
