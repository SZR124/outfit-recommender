"""
反馈校准服务 —— 多层级个性化参数估计

要解决的问题
------------
个性化推荐的核心是「知道这个人和平均人差在哪」。但本项目面临一个现实约束：

    20 名用户 × 每人 15 件衣物 = 300 件单品
    每人使用两周 ≈ 20 × 14 = 280 条反馈
    → 平均每件单品不足 1 条反馈

若按单品独立估计热阻偏差，等于把噪声当信号，参数会越学越歪。
因此采用**分层参数 + 分层回退**：

    第 1 级（单品）：某件具体衣物的热阻偏差      —— 需 >= 5 条反馈才启用
    第 2 级（类别）：某人对「外层」「下装」的整体偏差 —— 需 >= 10 条反馈才启用
    第 3 级（全局）：所有用户的共有偏差            —— 数据永远充足，始终可用

使用时**取样本量满足门槛的最细一级**；样本不足则自动回退。
这样在数据稀疏时系统仍能给出有依据的调整，而不是乱调参数。

这一机制本身就是本课题的成果之一：它不是权宜之计，
而是针对小样本个性化推荐问题的正式设计。

更新规则
--------
采用递减学习率（Robbins-Monro 形式）：
    δ ← δ + (η / sqrt(n + 1)) · Δ
其中 Δ 为由热感觉反馈换算出的热阻修正量，n 为该层已有的样本数。
递减学习率保证前期收敛快、后期稳定，避免固定学习率导致的震荡。

修正量如何由反馈换算
--------------------
用户反馈采用 ASHRAE 七点标度（TSV）。若用户表示偏冷（TSV < 0），
说明当前方案的热阻不足，应上调 δ。换算考虑 PMV 对热阻的灵敏度：

    Δ = -TSV / (∂PMV/∂clo) · λ

其中 ∂PMV/∂clo 由数值微分求得（PMV 关于 clo 单调递增），
λ 为松弛系数，避免单次反馈造成过大跳变。

信用分配
--------
用户穿了一套搭配后说「有点冷」，应调整哪一件？
真实着装行为的规律是：**冷了先加外套，而不是换内衣**。
因此按层级优先级分配修正量：
    外层 > 中层 > 下装 > 内层
"""

from __future__ import annotations

from dataclasses import dataclass

import config
from app.models import (
    FB_LOCAL,
    FB_THERMAL,
    LAYER_BOTTOM,
    LAYER_INNER,
    LAYER_MID,
    LAYER_OUTER,
    LEVEL_CATEGORY,
    LEVEL_GLOBAL,
    LEVEL_ITEM,
    UserParam,
)
from app.services.thermal import pmv_iso7730

# ------------------------------------------------------------------
# 超参数
# ------------------------------------------------------------------
# 基础学习率（递减学习率的分子 η）
BASE_LEARNING_RATE = 0.35

# 松弛系数：单次反馈最多允许的修正量（clo），防止异常反馈造成跳变
MAX_STEP = 0.30

# PMV 对 clo 的数值微分步长
_DIFF_STEP = 1e-3

# 信用分配的层级优先级（外层优先，符合真实着装行为）
CREDIT_PRIORITY = (LAYER_OUTER, LAYER_MID, LAYER_BOTTOM, LAYER_INNER)

# 配件局部不适 → 触发阈值调整量（℃）
LOCAL_PART_STEP = 2.0


def _item_feedback_threshold() -> int:
    return config.BaseConfig.PARAM_ENABLE_ITEM_FEEDBACK


def _category_feedback_threshold() -> int:
    return config.BaseConfig.PARAM_ENABLE_CATEGORY_FEEDBACK


# ------------------------------------------------------------------
# 读取：分层回退
# ------------------------------------------------------------------
@dataclass
class EffectiveDelta:
    """某次推荐实际采用的热阻修正量及其来源层级。"""

    delta: float
    level: str          # global / category / item
    scope_key: str
    sample_count: int

    def describe(self) -> str:
        labels = {LEVEL_GLOBAL: "全局级", LEVEL_CATEGORY: "类别级", LEVEL_ITEM: "单品级"}
        return (
            f"{labels.get(self.level, self.level)}参数 "
            f"({self.scope_key or '整体'}) δ={self.delta:+.3f} clo，n={self.sample_count}"
        )


def get_param(session, user_id: int, level: str, scope_key: str = "") -> UserParam:
    """读取参数行，不存在则创建零值行。"""
    row = (
        session.query(UserParam)
        .filter_by(user_id=user_id, level=level, scope_key=scope_key)
        .one_or_none()
    )
    if row is None:
        row = UserParam(user_id=user_id, level=level, scope_key=scope_key, delta=0.0,
                        sample_count=0)
        session.add(row)
        session.flush()
    return row


def effective_delta(
    session,
    user_id: int,
    layer: str | None = None,
    item_id: int | None = None,
) -> EffectiveDelta:
    """
    按分层回退规则确定当前应使用的热阻修正量。

    顺序：单品级（样本足够）→ 类别级（样本足够）→ 全局级。
    """
    global_p = get_param(session, user_id, LEVEL_GLOBAL, "")

    # 第 1 级：单品级
    if item_id is not None:
        item_p = get_param(session, user_id, LEVEL_ITEM, str(item_id))
        if item_p.sample_count >= _item_feedback_threshold():
            return EffectiveDelta(item_p.delta, LEVEL_ITEM, str(item_id), item_p.sample_count)

    # 第 2 级：类别级
    if layer:
        cat_p = get_param(session, user_id, LEVEL_CATEGORY, layer)
        if cat_p.sample_count >= _category_feedback_threshold():
            return EffectiveDelta(cat_p.delta, LEVEL_CATEGORY, layer, cat_p.sample_count)

    # 第 3 级：全局级
    return EffectiveDelta(global_p.delta, LEVEL_GLOBAL, "", global_p.sample_count)


def total_delta_for_outfit(session, user_id: int, items: list) -> tuple[float, list[EffectiveDelta]]:
    """
    计算一套搭配应叠加的总热阻修正量。

    注意：修正量按「搭配层级」叠加而非按件数叠加，因为分层参数描述的是
    「这个人整体比别人怕冷多少」，若逐件叠加会随衣物数量放大误差。
    因此取各层修正量中的最大值作为该搭配的修正量。
    """
    deltas: list[EffectiveDelta] = []
    for it in items:
        if it is None:
            continue
        layer = getattr(getattr(it, "category", None), "layer", None)
        deltas.append(effective_delta(session, user_id, layer, getattr(it, "id", None)))

    if not deltas:
        return 0.0, []

    # 取绝对值最大者作为整体修正量，避免重复累加
    picked = max(deltas, key=lambda d: abs(d.delta))
    return picked.delta, deltas


# ------------------------------------------------------------------
# 写入：由反馈更新参数
# ------------------------------------------------------------------
def pmv_sensitivity(ta: float, vr: float, rh: float, met: float, clo: float) -> float:
    """
    数值微分求 ∂PMV/∂clo。

    用于把「用户冷热感觉」换算成「需要增减多少热阻」。
    PMV 关于 clo 单调递增，故该值恒为正。
    """
    lo = max(clo - _DIFF_STEP, 0.0)
    hi = clo + _DIFF_STEP
    f_lo = pmv_iso7730(ta, ta, vr, rh, met, lo)
    f_hi = pmv_iso7730(ta, ta, vr, rh, met, hi)
    return (f_hi - f_lo) / (hi - lo)


def tsv_to_clo_delta(
    tsv: int,
    ta: float,
    vr: float = 0.2,
    rh: float = 60.0,
    met: float = 1.1,
    clo: float = 0.8,
) -> float:
    """
    将热感觉反馈换算为热阻修正量（clo）。

    Δ = -TSV / (∂PMV/∂clo)

    TSV < 0（偏冷）→ Δ > 0（应增加热阻）；TSV > 0（偏热）→ Δ < 0。
    """
    sens = pmv_sensitivity(ta, vr, rh, met, clo)
    if sens <= 1e-6:
        return 0.0
    delta = -float(tsv) / sens
    # 单次修正量限幅，避免异常输入造成参数跳变
    return max(-MAX_STEP, min(MAX_STEP, delta))


def apply_feedback(
    session,
    user_id: int,
    tsv: int | None,
    ta: float,
    outfit_items: list | None = None,
    wore_recommended: bool | None = True,
    local_parts: list | None = None,
    vr: float = 0.2,
    rh: float = 60.0,
    met: float = 1.1,
    clo_worn: float | None = None,
) -> dict:
    """
    依据一条反馈更新个性化参数。

    参数
    ----
    tsv            : 热感觉投票（-3 冷 ~ 0 舒适 ~ +3 热）
    ta             : 当时的空气温度
    outfit_items   : 当时所穿的搭配单品（用于信用分配与单品级更新）
    wore_recommended : 用户是否穿了系统推荐的搭配。
                       **若为 False，其热感觉反映的是用户自己所穿衣物，
                       不能用于校准推荐参数**（否则会把噪声当作信号），
                       但仍会计入「实测样本」用于更新服装热阻映射。
    local_parts    : 局部热不适部位列表，如 ['neck', 'hands']

    返回更新摘要，便于调试与实验记录。
    """
    summary: dict = {"updated": [], "skipped": None, "tsv": tsv}

    # ---- 局部热不适 → 配件触发阈值个性化 ----
    if local_parts:
        for part in local_parts:
            p = get_param(session, user_id, "accessory", part)
            p.sample_count += 1
            lr = BASE_LEARNING_RATE / (p.sample_count ** 0.5)
            # 出现局部不适，说明该部位的配件提示阈值应提前（提高温度阈值）
            p.delta += LOCAL_PART_STEP * lr
            summary["updated"].append(f"配件阈值[{part}] +{LOCAL_PART_STEP * lr:.2f}℃")

    if tsv is None:
        summary["skipped"] = "无热感觉反馈，仅记录局部不适"
        return summary

    if tsv == 0:
        # 反馈「刚好」：参数已合适，仅累积样本数以提升置信度
        _bump_counts(session, user_id, outfit_items)
        summary["updated"].append("反馈为舒适，参数不变，样本计数 +1")
        return summary

    if wore_recommended is False:
        # 方法论要点：用户未穿推荐搭配时，其冷热反馈不能用于校准推荐参数
        summary["skipped"] = (
            "用户未穿推荐搭配，其热感觉反映的是自身着装，已排除出参数校准样本"
            "（仍可计入服装热阻实测数据）"
        )
        return summary

    # ---- 换算修正量 ----
    clo_ref = clo_worn if clo_worn is not None else 0.8
    step = tsv_to_clo_delta(tsv, ta, vr=vr, rh=rh, met=met, clo=clo_ref)
    summary["clo_step"] = round(step, 4)

    # ---- 信用分配：确定调整目标层（外层优先） ----
    target_layer = _pick_credit_layer(outfit_items)
    target_item_id = _pick_credit_item(outfit_items, target_layer)
    summary["credit_layer"] = target_layer
    summary["credit_item_id"] = target_item_id

    # ---- 三级参数分别更新（各自使用递减学习率） ----
    for level, scope in (
        (LEVEL_GLOBAL, ""),
        (LEVEL_CATEGORY, target_layer or ""),
        (LEVEL_ITEM, str(target_item_id) if target_item_id else None),
    ):
        if scope is None or scope == "" and level != LEVEL_GLOBAL:
            continue
        p = get_param(session, user_id, level, scope)
        p.sample_count += 1
        lr = BASE_LEARNING_RATE / (p.sample_count ** 0.5)
        p.delta += step * lr
        summary["updated"].append(
            f"{level}[{scope or '整体'}] δ→{p.delta:+.3f} (n={p.sample_count}, lr={lr:.3f})"
        )

    return summary


def _bump_counts(session, user_id: int, outfit_items: list | None) -> None:
    """仅增加样本计数（用于「刚好」这类确认性反馈）。"""
    p = get_param(session, user_id, LEVEL_GLOBAL, "")
    p.sample_count += 1
    layer = _pick_credit_layer(outfit_items)
    if layer:
        cp = get_param(session, user_id, LEVEL_CATEGORY, layer)
        cp.sample_count += 1


def _pick_credit_layer(outfit_items: list | None) -> str | None:
    """
    信用分配：选择修正量的归属层级。

    依据真实着装行为——冷了先加外套，而不是换内衣，
    因此按 外层 > 中层 > 下装 > 内层 的优先级选择。
    """
    if not outfit_items:
        return LAYER_OUTER  # 无信息时默认落到外层（主要保温层）
    present = {
        getattr(getattr(it, "category", None), "layer", None)
        for it in outfit_items
        if it is not None
    }
    for layer in CREDIT_PRIORITY:
        if layer in present:
            return layer
    return LAYER_OUTER


def _pick_credit_item(outfit_items: list | None, layer: str | None) -> int | None:
    """在归属层中选出用于单品级更新的具体单品。"""
    if not outfit_items or not layer:
        return None
    for it in outfit_items:
        if it is None:
            continue
        if getattr(getattr(it, "category", None), "layer", None) == layer:
            return getattr(it, "id", None)
    return None


# ------------------------------------------------------------------
# 配件触发阈值的个性化
# ------------------------------------------------------------------
# 默认触发阈值（体感温度 ℃）。数值来自合理初值，
# 后续依据用户局部不适反馈逐步个性化调整。
DEFAULT_ACCESSORY_THRESHOLDS: dict[str, float] = {
    "scarf": 10.0,   # 围巾
    "hat": 8.0,      # 帽子
    "gloves": 5.0,   # 手套
}


def accessory_threshold(session, user_id: int, kind: str) -> float:
    """
    返回某用户某类配件的实际触发阈值（默认值 + 个性化偏移）。
    """
    base = DEFAULT_ACCESSORY_THRESHOLDS.get(kind, 10.0)
    row = (
        session.query(UserParam)
        .filter_by(user_id=user_id, level="accessory", scope_key=kind)
        .one_or_none()
    )
    if row is None or row.sample_count == 0:
        return base
    return base + row.delta
