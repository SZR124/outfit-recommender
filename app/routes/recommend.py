"""
推荐与反馈路由

说明：推荐主流程已抽取到 app/services/pipeline.py，供首页与访客共用。
本模块只保留反馈提交与调试接口。
"""

from __future__ import annotations

from flask import Blueprint, jsonify, redirect, request, url_for, flash

from app.db import session_scope
from app.models import LOCAL_PARTS, Feedback, Recommendation, WardrobeItem
from app.routes import current_user, login_required
from app.services import calibrator
from app.services.thermal import ACTIVITY_LEVELS, DEFAULT_ACTIVITY, estimate_vr, met_of, solve_optimal_clo
from app.services.weather import WeatherError, get_weather_cached

bp = Blueprint("recommend", __name__)

# 备注虽然已从界面移除，接口仍可能收到旧页面或手工构造的长文本。
# 截断而不是拒绝，保证旧表单可用，同时避免异常大的内容写入数据库。
MAX_FEEDBACK_NOTE_LEN = 500


@bp.route("/")
def index():
    """兼容旧路径：推荐内容已合并到首页。"""
    return redirect(url_for("main.index"))


@bp.route("/feedback", methods=["POST"])
@login_required
def feedback():
    """
    提交反馈。

    接收三类信号并分别处理：
        · tsv（热感觉）    → 校准热阻参数
        · local_parts（局部不适）→ 调整配件触发阈值
        · chose_index（偏好）→ 记录用户选择，供权重调优

    特别处理：若用户当天穿的不是推荐搭配，其热感觉反映的是自有衣物，
    不能用于校准推荐参数（否则会把噪声当作信号），单独记录不计入校准。
    """
    user = current_user()
    rec_id = request.form.get("rec_id", type=int)
    tsv_raw = request.form.get("tsv")
    wore = {"yes": True, "no": False}.get(request.form.get("wore_recommended"))
    # 只接受已知部位名。local_parts 会被当作 scope_key 写进 user_param 表，
    # 而 calibrator.get_param() 对缺失的 key 是**建行**而不是忽略，
    # 不过滤就等于允许客户端用任意字符串往参数表里灌行。
    local_parts = list(dict.fromkeys(p for p in request.form.getlist("local_parts") if p in LOCAL_PARTS))
    chose_index = request.form.get("chose_index", type=int)

    from app.services.thermal import FEEDBACK_CHOICES

    tsv = FEEDBACK_CHOICES[tsv_raw]["tsv"] if tsv_raw in FEEDBACK_CHOICES else None

    with session_scope() as s:
        # 取推荐记录必须带 user_id 过滤。Recommendation 的 id 是自增整数、
        # 他人可猜，只按主键取会把他人的记录拉到当前用户名下——下面随即会把
        # rec.chosen_index 改成提交者的选择，而 chosen_index 正是实验五
        # 权重标定所依赖的偏好信号，等于允许任何人篡改他人的偏好样本。
        rec = (
            s.query(Recommendation)
            .filter_by(id=rec_id, user_id=user.id)
            .one_or_none()
            if rec_id
            else None
        )

        # 仅从本人的推荐记录恢复活动，避免提交反馈后重置为静坐。
        activity = rec.activity if rec else None

        # 偏好信号必须指向这条推荐里真实存在的候选。旧页面、手工请求或
        # 篡改表单都可能送来负数 / 越界下标；若原样入库，会污染实验五
        # 所需的 chosen_index 样本。非法值退化为“未选择”，但反馈本身仍保留。
        candidate_count = len(rec.candidates or []) if rec is not None else 0
        if chose_index is not None and not (0 <= chose_index < candidate_count):
            chose_index = None

        outfit_items = []
        if rec and chose_index is not None:
            rec.chosen_index = chose_index
            if wore and tsv is not None:
                outfit_items = _resolve_outfit_items(s, user.id, rec, chose_index)

        if outfit_items:
            candidate = rec.candidates[chose_index]
            summary = calibrator.apply_feedback(
                s, user_id=user.id, tsv=tsv, ta=rec.ta, outfit_items=outfit_items,
                wore_recommended=True, local_parts=local_parts,
                met=met_of(rec.activity), vr=estimate_vr(rec.activity, rec.wind_speed or 0.0),
                rh=rec.rh if rec.rh is not None else 60.0, clo_worn=candidate["total_clo"],
            )
            for it in outfit_items:
                it.feedback_cnt += 1
        else:
            if rec:
                calibrator.update_accessories(s, user.id, local_parts)
            summary = {"skipped": "本次反馈仅作记录，未计入穿着校准。"}
            if rec and local_parts:
                summary["skipped"] = "已更新配件提示，本次反馈未计入穿着校准。"

        s.add(
            Feedback(
                user_id=user.id,
                # 取不到（或不属于当前用户）的记录不落外键：否则反馈会挂在
                # 他人的推荐记录上，外键指向与数据归属不一致。
                recommendation_id=rec.id if rec is not None else None,
                tsv=tsv,
                wore_recommended=wore if tsv is not None else None,
                chosen_index=chose_index,
                local_parts=local_parts or None,
                note=(
                    (request.form.get("note") or "").strip()[:MAX_FEEDBACK_NOTE_LEN]
                    or None
                ),
            )
        )

    if summary.get("skipped"):
        flash(f"反馈已记录。{summary['skipped']}", "warning")
    else:
        flash("反馈已记录，个性化参数已更新", "success")

    if activity in ACTIVITY_LEVELS and activity != DEFAULT_ACTIVITY:
        return redirect(url_for("main.index", activity=activity))
    return redirect(url_for("main.index"))


def _resolve_outfit_items(session, user_id: int, rec, chose_index):
    """根据推荐记录与用户选择，取出当时穿着搭配对应的衣柜单品。"""
    candidate = rec.candidates[chose_index]
    snapshot = candidate.get("items") or []
    ids = {item.get("item_id") for item in snapshot}
    if not ids or None in ids or candidate.get("total_clo") is None:
        return []
    items = (
        session.query(WardrobeItem)
        .filter(WardrobeItem.user_id == user_id, WardrobeItem.id.in_(ids))
        .all()
    )
    # 旧推荐中部分衣物已删除时，不把整套搭配的反馈归到剩下的衣物上。
    return items if len(items) == len(ids) else []



@bp.route("/api/preview")
def api_preview():
    """调试接口：返回当前气象条件下的目标热阻。无需登录。"""
    activity = request.args.get("activity", "sitting")
    if activity not in ACTIVITY_LEVELS:
        activity = "sitting"

    try:
        w = get_weather_cached(
            request.args.get("lat", type=float),
            request.args.get("lon", type=float),
            city_name=request.args.get("city"),
        )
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
            "activity": activity,
            "target_clo": round(r.target_clo, 4),
            "pmv": round(r.pmv, 4),
            "ppd": round(r.ppd, 2),
            "feasible": r.feasible,
            "boundary": r.boundary,
        }
    )
