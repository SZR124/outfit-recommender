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

from sqlalchemy.orm import joinedload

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

# ----------------------------------------------------------------------
# 最终目标热阻的下限（clo）
#
# target_ml 只设了上限（基线 + ML_MAX_INCREASE），没有下限。当用户反馈
# 「偏热」使个性化修正 δ 为负时，高温端会把目标压到物理上不可能的值：
#
#   实测 27.9℃：基线 0.000 → ML 限幅后 0.200 → δ = −0.166
#   → 最终目标 0.034 clo
#
# 0.034 clo 比本项目字典最薄的组合（无袖背心 0.12 + 短裤 0.08 +
# 凉鞋 0.02 = 0.22 clo）还薄得多，任何衣柜都不可能达到，于是
# **每一次推荐都放宽到 2 级**并弹出「⚠ 衣柜条件受限」——
# 而问题出在目标本身，该提示对用户毫无意义。
#
# 下限取 0.20 的理由：主装口径下不存在低于约 0.20 clo 的现实着装组合
# （字典最薄为 0.22）。0.20 比该值略低，既保证不把目标压到不可达区间，
# 又不与具体衣柜耦合。配置里的绝对容差为 0.10，因此衣柜最薄组合只要
# 落在 0.10~0.30 之间即判定合格，不会误报。
#
# 本下限只在目标已低于 0.20 时生效，中低温区间完全不受影响。
# 高温端 δ 为负时会被本下限吸收——这在物理上是正确的：气温已在 28℃
# 上下，再怎么「怕热」也只能穿到现实中最少的程度。
# ----------------------------------------------------------------------
MIN_TARGET_CLO = 0.20


def _recent_outfit_keys(session, user_id: int, limit: int = 5) -> set[str]:
    """
    读取用户最近若干次推荐中出现过的组合标识，供重复推荐降权使用。

    为什么需要
    ----------
    搭配搜素里早已实现「近期推荐过的组合降权」（见 matcher 中的 recency
    惩罚与 OutfitCandidate.key），但**从未有人给它喂数据**——
    build_context 的 recent_outfit_keys 参数始终为空集，该机制实际
    从未生效。后果是连续几天天气相近时，首页推荐几乎一模一样。

    数据本来就在：Recommendation.candidates 保存的候选字典里已含 "key"
    字段（见 OutfitCandidate.to_dict），这里只需读回来。

    只取最近 limit 次，是因为目的限于「避免与最近几天重复」；
    取太长的历史会让降权面过宽，反而把自己逼到次优搭配上。
    """
    rows = (
        session.query(Recommendation.candidates)
        .filter(Recommendation.user_id == user_id)
        .order_by(Recommendation.created_at.desc())
        .limit(limit)
        .all()
    )
    keys: set[str] = set()
    for (cands,) in rows:
        for c in (cands or []):
            k = (c or {}).get("key")
            if k:
                keys.add(k)
    return keys


def resolve_target(target_ml: float, delta: float) -> float:
    """
    由 ML 修正后的目标与个性化偏移，解出最终目标热阻。

    抽出为独立函数有两个原因：一是让下限规则可以被单独单元测试
    （内联在 build_recommendation 里时，测试必须先把用户衣柜填满
    才会真正走到这一步，容易写出「假通过」的用例）；二是明确这是
    整条热阻链路的收口点。
    """
    return max(target_ml + delta, MIN_TARGET_CLO)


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

    # ---- 训练域外回退 ----
    # 训练数据气温只覆盖 10.1~39.8℃，域外模型输出不再随温度变化
    # （实测 -10~10℃ 平在 1.21~1.31 clo，见 results/exp6_training_domain.csv）。
    # 因此域外按距离把结果拉回理论基线，避免冬季给出与 10℃ 同样薄的搭配。
    domain_w = corrector.domain_weight(weather.ta) if ml_applied else 0.0
    if domain_w > 0:
        ml_raw = (1.0 - domain_w) * ml_raw + domain_w * baseline_clo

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
    if domain_w > 0:
        note = corrector.domain_note(weather.ta)
        ml_note = f"{ml_note}；{note}" if ml_note else note

    # ---- 3. 取衣柜：登录用户用真实衣柜，访客用预置衣柜 ----
    delta = 0.0
    delta_detail: list[str] = []
    thresholds: dict[str, float] | None = None

    target_for_combo = None
    by_item = {}
    if is_guest:
        from app.services.guest import default_wardrobe

        items: list = default_wardrobe(session)
    else:
        items = (
            session.query(WardrobeItem)
            .options(joinedload(WardrobeItem.category))
            .filter_by(user_id=user.id, active=True)
            .all()
        )
        # 个性化修正：分层回退决定实际使用哪一级参数
        global_param, by_item = calibrator.wardrobe_deltas(session, user.id, items)
        delta = global_param.delta
        if any(d.delta != delta for d in by_item.values()):
            def target_for_combo(combo):
                offset = max((by_item[it.id].delta for it in combo if it is not None), key=abs)
                return resolve_target(target_ml, offset)

        thresholds = calibrator.accessory_thresholds(session, user.id)

    # 最终目标 = ML 修正后的基线 + 个人体感偏移，并夹到物理可行区间
    # （下限的必要性见 MIN_TARGET_CLO 的说明）
    target_user = resolve_target(target_ml, delta)

    # ---- 4. 组合枚举搜索 ----
    ctx = build_context(
        ta=weather.ta,
        wind_speed=weather.wind_speed,
        precip_prob=weather.precip_prob,
        occasion=occasion,
        recent_outfit_keys=_recent_outfit_keys(session, user.id) if not is_guest else None,
    )
    # 相对/绝对容差与候选数均取自配置，避免与 config.py 各写一份而失同步
    _cfg = config_module.BaseConfig
    match = enumerate_outfits(
        items, target_user, ctx, top_n=_cfg.TOP_N,
        clo_tolerance=_cfg.CLO_TOLERANCE,
        clo_tolerance_abs=_cfg.CLO_TOLERANCE_ABS,
        target_for_combo=target_for_combo,
    )

    if match.best and by_item:
        details = [by_item[it.id] for it in match.best.layers.values() if it is not None]
        delta = max((d.delta for d in details), key=abs)
        delta_detail = list(dict.fromkeys(d.describe() for d in details))
        target_user = match.best.target_clo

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
