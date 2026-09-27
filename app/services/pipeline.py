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

import config as config_module
from app.models import Recommendation, WardrobeItem
from app.services import calibrator
from app.services.accessories import suggest_accessories
from app.services.correction import get_corrector
from app.services.matcher import build_context, enumerate_outfits
from app.services.thermal import ACTIVITY_LEVELS, estimate_vr, met_of, solve_optimal_clo

# ----------------------------------------------------------------------
# 机器学习修正层的升温方向限幅（clo）
#
# 训练数据以室内办公环境为主（20~25℃ 占 44%），故模型学到的「典型着装」
# 在该区间最可靠。而在高温端会出现一个副作用：
# 气温 30℃ 以上时 PMV 基线已降到 0（物理上无法再少穿），
# 而模型仍给出约 0.55 clo（室内人群的实际着装），
# 直接采纳会导致「35℃ 反而推荐长袖衬衫」这类不合理结果。
#
# 处理原则：**只信任模型在降温方向的修正，限制其升温方向的幅度**。
# 依据是两端误差的性质不同——
#   · 降温方向（低温端）：已有实测证据，5~15℃ 区间 PMV 基线 MAE 达 1.201 clo，
#     而模型仅 0.228，修正带来的是确定性收益；
#   · 升温方向（高温端）：PMV 的偏差方向本身是安全的（偏少穿），
#     而模型的偏高来自训练集分布，修正反而有害。
#
# 说明：该常量原先定义在 build_recommendation 内部，
# 导致离线分析脚本无法复用同一口径、只能硬编码数值，
# 故提升为模块级常量。
# ----------------------------------------------------------------------
ML_MAX_INCREASE = 0.20


@dataclass
class RecommendationResult:
    """推荐结果的统一载体。"""

    thermal: Any                            # ThermalResult
    target_raw: float                       # PMV 理论基线热阻
    target_user: float                      # 叠加个性化后的最终目标
    delta: float                            # 个性化修正量

    # ---- 机器学习修正层 ----
    target_ml: float = 0.0                  # ML 修正后的热阻
    ml_applied: bool = False                # 本次是否真的应用了 ML 修正
    ml_delta: float = 0.0                   # ML 修正量（＝ML 值 − PMV 基线）
    ml_note: str = ""                       # 未应用时的原因说明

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
    baseline_clo = thermal.target_clo

    # ---- 2. 机器学习修正 ----
    # PMV 基线在真实人群上误差很大（实测 MAE 0.3557 clo、R² −1.5436，
    # 见 results/ 下的实验产物），故叠一层学到的修正。
    # 模型不可用时自动退回基线，不阻断系统运行。
    corrector = get_corrector()
    ml_value = corrector.correct(
        ta=weather.ta,
        rh=weather.rh,
        vel=vr,
        met=met,
        pmv_baseline=baseline_clo,
        tr=weather.ta,
        t_out=weather.ta,          # 气象接口取的就是室外温度
        gender=getattr(user, "gender", None) if user is not None else None,
        birth_year=getattr(user, "birth_year", None) if user is not None else None,
    )

    ml_applied = ml_value is not None
    ml_raw = ml_value if ml_applied else baseline_clo

    # 升温方向限幅（阈值与依据见模块级常量 ML_MAX_INCREASE 的说明）
    target_ml = min(ml_raw, baseline_clo + ML_MAX_INCREASE)
    clamped = target_ml < ml_raw - 1e-9
    ml_delta = target_ml - baseline_clo
    ml_note = "" if ml_applied else corrector.reason
    if clamped:
        ml_note = (
            f"模型原始输出 {ml_raw:.2f} clo，已按升温方向限幅至 {target_ml:.2f}"
            f"（训练集以室内环境为主，高温端偏高）"
        )

    # ---- 3. 取衣柜：登录用户用真实衣柜，访客用预置衣柜 ----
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
        # 个性化修正：分层回退决定实际使用哪一级参数
        delta, delta_full = calibrator.total_delta_for_outfit(session, user.id, items)
        delta_detail = [d.describe() for d in delta_full]
        thresholds = {
            k: calibrator.accessory_threshold(session, user.id, k)
            for k in calibrator.DEFAULT_ACCESSORY_THRESHOLDS
        }

    # 最终目标 = ML 修正后的基线 + 个人体感偏移
    target_user = target_ml + delta

    # ---- 4. 组合枚举搜索 ----
    ctx = build_context(
        ta=weather.ta,
        wind_speed=weather.wind_speed,
        precip_prob=weather.precip_prob,
        occasion=occasion,
    )
    # 相对/绝对容差与候选数均取自配置，避免与 config.py 各写一份而失同步
    _cfg = config_module.BaseConfig
    match = enumerate_outfits(
        items, target_user, ctx, top_n=_cfg.TOP_N,
        clo_tolerance=_cfg.CLO_TOLERANCE,
        clo_tolerance_abs=_cfg.CLO_TOLERANCE_ABS,
    )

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
        target_raw=baseline_clo,
        target_user=target_user,
        delta=delta,
        target_ml=target_ml,
        ml_applied=ml_applied,
        ml_delta=ml_delta,
        ml_note=ml_note,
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
