"""
推荐流水线 —— 登录用户与访客共用的推荐主流程

抽取原因
--------
首页（访客可用）与推荐页（需登录）都需要完整推荐结果，
若在两处各写一遍会产生逻辑分叉，后续改动容易只改一处。

本模块把流程收敛为一处：
    气象数据 → PMV 反解 → 个性化修正（访客为 0）
    → 衣柜组合枚举 → 配件提示 → 可选落库 → 返回统一结构
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models import Recommendation, WardrobeItem
from app.services import calibrator
from app.services.accessories import suggest_accessories
from app.services.matcher import build_context, enumerate_outfits
from app.services.thermal import ACTIVITY_LEVELS, estimate_vr, met_of, solve_optimal_clo


@dataclass
class RecommendationResult:
    """推荐结果的统一载体。"""

    thermal: Any                            # ThermalResult
    target_raw: float                       # 理论基线热阻
    target_user: float                      # 叠加个性化后的目标
    delta: float                            # 个性化修正量
    delta_detail: list[str] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    gap_hint: str | None = None
    relaxation_level: int = 0
    searched: int = 0
    feasible: int = 0
    accessories: list[dict] = field(default_factory=list)
    wardrobe_count: int = 0
    is_guest: bool = False
    rec_id: int | None = None
    activity: str = "sitting"
    activity_label: str = ""
    occasion: str = "casual"
    vr: float = 0.1
    ok: bool = True
    error: str | None = None


def build_recommendation(
    session,
    user,
    weather,
    activity: str = "sitting",
    occasion: str = "casual",
    persist: bool = True,
) -> RecommendationResult:
    """
    生成一次完整推荐。

    参数
    ----
    session  : 数据库会话（访客模式也需要，用于读取服装类别字典）
    user     : 登录用户对象；传 None 表示访客模式
    weather  : Weather 对象
    activity : 活动强度标识
    occasion : 穿着场合
    persist  : 是否将结果写入推荐记录（访客模式自动跳过）
    """
    if activity not in ACTIVITY_LEVELS:
        activity = "sitting"

    is_guest = user is None
    met = met_of(activity)
    vr = estimate_vr(activity, weather.wind_speed)

    # ---- 1. 理论基线：PMV 反解 ----
    thermal = solve_optimal_clo(ta=weather.ta, vr=vr, rh=weather.rh, met=met)

    # ---- 2. 取衣柜：登录用户用真实衣柜，访客用预置衣柜 ----
    delta = 0.0
    delta_detail: list[str] = []
    thresholds: dict[str, float] | None = None

    if is_guest:
        from app.services.guest import default_wardrobe

        items: list = default_wardrobe(session)
    else:
        items = (
            session.query(WardrobeItem)
            .filter_by(user_id=user.id, active=True)
            .all()
        )
        # 3. 个性化修正：分层回退决定实际使用哪一级参数
        delta, delta_full = calibrator.total_delta_for_outfit(session, user.id, items)
        delta_detail = [d.describe() for d in delta_full]
        thresholds = {
            k: calibrator.accessory_threshold(session, user.id, k)
            for k in calibrator.DEFAULT_ACCESSORY_THRESHOLDS
        }

    target_user = thermal.target_clo + delta

    # ---- 4. 组合枚举搜索 ----
    ctx = build_context(
        ta=weather.ta,
        wind_speed=weather.wind_speed,
        precip_prob=weather.precip_prob,
        occasion=occasion,
    )
    match = enumerate_outfits(items, target_user, ctx, top_n=3, clo_tolerance=0.35)

    # ---- 5. 配件提示（独立规则线，不计入热阻）----
    accessories = [
        a.to_dict()
        for a in suggest_accessories(
            apparent_ta=weather.apparent_ta,
            wind_speed=weather.wind_speed,
            precip_prob=weather.precip_prob,
            thresholds=thresholds,
        )
    ]

    candidates = [c.to_dict() for c in match.candidates]

    # ---- 6. 落库：保存候选列表而非仅最终结果 ----
    rec_id: int | None = None
    if persist and not is_guest:
        rec = Recommendation(
            user_id=user.id,
            ta=weather.ta,
            apparent_ta=weather.apparent_ta,
            rh=weather.rh,
            wind_speed=weather.wind_speed,
            precip_prob=weather.precip_prob,
            activity=activity,
            city_name=weather.city_name,
            target_clo=target_user,
            target_pmv=thermal.pmv,
            feasible=thermal.feasible,
            boundary=thermal.boundary,
            gap_hint=match.gap_hint,
            candidates=candidates,
        )
        session.add(rec)
        session.flush()
        rec_id = rec.id

    return RecommendationResult(
        thermal=thermal,
        target_raw=thermal.target_clo,
        target_user=target_user,
        delta=delta,
        delta_detail=delta_detail,
        candidates=candidates,
        gap_hint=match.gap_hint,
        relaxation_level=match.relaxation_level,
        searched=match.searched_combinations,
        feasible=match.feasible_combinations,
        accessories=accessories,
        wardrobe_count=len(items),
        is_guest=is_guest,
        rec_id=rec_id,
        activity=activity,
        activity_label=ACTIVITY_LEVELS[activity]["label"],
        occasion=occasion,
        vr=vr,
    )
