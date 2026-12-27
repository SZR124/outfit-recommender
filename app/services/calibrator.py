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
    LAYER_BOTTOM,
    LAYER_INNER,
    LAYER_MID,
    LAYER_OUTER,
    LEVEL_ACCESSORY,
    LEVEL_CATEGORY,
    LEVEL_GLOBAL,
    LEVEL_ITEM,
    UserParam,
)
from app.services.thermal import pmv_iso7730

# ------------------------------------------------------------------
# 超参数
#
# 以下取值由实验四「个性化校准机制的离线仿真验证」标定，
# 见 scripts/exp4_feedback_simulation.py 与 results/exp4_*.csv。
# ------------------------------------------------------------------
# 基础学习率 η（仅在选用 sqrt / pow75 衰减律时生效，本项目默认用 1/n 滑动平均）
BASE_LEARNING_RATE = 0.35

# 学习率衰减律：
#   "inv"    lr = 1/n        精确滑动平均，δ 收敛到个体稳定偏移（默认）
#   "sqrt"   lr = η/√n       收敛于邻域，对偏好漂移更敏感
#   "pow75"  lr = η/n^0.75
#   "none"   lr = η          不收敛，但持续适应
#
# 实验四实测（限幅 0.50，总体 MAE，越低越好）：
#   inv 0.9350 < none 0.9296 < sqrt 0.9527 < pow75 0.9640
# 选 "inv"：精度接近最优，且 δ 随样本增加而收敛，
# 与「个体冷暖偏移是稳定特质」这一实测结论（个体差异可解释 48.9% 残差方差）相符。
LEARNING_RATE_DECAY = "inv"

# 单次反馈最多允许的修正量（clo），防止异常反馈造成跳变。
# 实验四实测：真实个体偏移的标准差为 0.664 clo，|δ*|>0.30 的用户占 55.5%，
# 原值 0.30 会系统性截断多数人的真实偏移；放宽到 0.50 使 MAE 由 0.9774 降至 0.9350。
#
# 注意：更新式采用「误差反馈 + 1/n 平均」时，δ 恒为历次限幅观测的凸组合，
# 因此 |δ| ≤ MAX_STEP 自动成立，无需再叠加累计限幅
# （实测越界占比 0.0%，而原累积式在固定学习率下越界占比达 41.9%）。
MAX_STEP = 0.50

# PMV 对 clo 的数值微分步长
_DIFF_STEP = 1e-3

# 信用分配的层级优先级（外层优先，符合真实着装行为）
CREDIT_PRIORITY = (LAYER_OUTER, LAYER_MID, LAYER_BOTTOM, LAYER_INNER)

# 配件局部不适 → 触发阈值调整量（℃）及其累计上限。
# 该更新是「单向加码」（每次局部不适都应让提示更提前），
# 故用累加式并在上限处饱和，避免长期使用后阈值被推到不合理的高位。
LOCAL_PART_STEP = 2.0
LOCAL_PART_MAX = 4.0


def _learning_rate(n: int) -> float:
    """按衰减律给出第 n 次观测的学习率（n 从 1 开始）。"""
    n = max(int(n), 1)
    if LEARNING_RATE_DECAY == "inv":
        return 1.0 / n
    if LEARNING_RATE_DECAY == "sqrt":
        return BASE_LEARNING_RATE / (n ** 0.5)
    if LEARNING_RATE_DECAY == "pow75":
        return BASE_LEARNING_RATE / (n ** 0.75)
    if LEARNING_RATE_DECAY == "none":
        return BASE_LEARNING_RATE
    raise ValueError(f"未知的学习率衰减律: {LEARNING_RATE_DECAY}")


def _update_delta(current: float, target: float, n: int) -> float:
    """
    误差反馈式参数更新：δ ← δ + (target − δ) · lr

    关键：步长必须乘以「估计误差」而非「原始观测」。
    原实现 δ ← δ + target · lr 在 lr = η/√n 下是随机游走——
    因 Σ 1/√n 发散，δ 会随反馈条数无限增长（实测 k≥41 时 MAE 升至 1.327，
    反而不如完全不校准的 1.049）。改为误差反馈后，δ 是历次观测的凸组合，
    天然收敛且有界。
    """
    lr = min(_learning_rate(n), 1.0)
    return current + (target - current) * lr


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


def _delta_bound(level: str) -> float:
    """各层级 δ 的合理上界（配件阈值为 ℃，其余为 clo）。"""
    return LOCAL_PART_MAX if level == LEVEL_ACCESSORY else MAX_STEP


def _clamp_delta(value: float, level: str) -> float:
    """把 δ 夹到该层级的合理上界。所有读路径都应经过它。"""
    bound = _delta_bound(level)
    return max(-bound, min(bound, value))


def get_param(session, user_id: int, level: str, scope_key: str = "") -> UserParam:
    """
    读取参数行，不存在则创建零值行。

    读取时会**夹紧**存量 δ 到该层级的合理上界，用于自愈历史脏数据。

    背景：参数更新式在修正前存在发散缺陷（δ += step·lr，lr = η/√n，
    而 Σ1/√n 发散），曾把 δ 累积到超出 MAX_STEP 的值并落库。
    修复更新式后新写入的值已有界，但**数据库里早已存在的旧值不会自动
    变干净**——实测某账号 global 层 δ = +0.5552，仍高于 MAX_STEP = 0.50
    并持续参与推荐。

    选择在读取时夹紧而非写迁移脚本，是因为本函数是所有读写路径的唯一
    入口：被夹紧的值会随下一次写回自然持久化，无需额外运维步骤。
    """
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

    bound = _delta_bound(level)
    if abs(row.delta) > bound:
        row.delta = _clamp_delta(row.delta, level)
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
    params = _thermal_params(session, user_id)
    return _select_delta(params, layer, item_id)


def _thermal_params(session, user_id):
    rows = session.query(UserParam).filter(
        UserParam.user_id == user_id,
        UserParam.level.in_((LEVEL_GLOBAL, LEVEL_CATEGORY, LEVEL_ITEM)),
    )
    params = {}
    for row in rows:
        if abs(row.delta) > _delta_bound(row.level):
            row.delta = _clamp_delta(row.delta, row.level)
        params[row.level, row.scope_key] = EffectiveDelta(
            row.delta, row.level, row.scope_key, row.sample_count
        )
    params.setdefault((LEVEL_GLOBAL, ""), EffectiveDelta(0.0, LEVEL_GLOBAL, "", 0))
    return params


def _select_delta(params, layer, item_id):
    item = params.get((LEVEL_ITEM, str(item_id)))
    if item and item.sample_count >= _item_feedback_threshold():
        return item
    category = params.get((LEVEL_CATEGORY, layer))
    if category and category.sample_count >= _category_feedback_threshold():
        return category
    return params[LEVEL_GLOBAL, ""]


def wardrobe_deltas(session, user_id, items):
    """一次查询后解析单品回退层级，枚举候选时只做内存查找。"""
    params = _thermal_params(session, user_id)
    by_item = {it.id: _select_delta(params, it.category.layer, it.id) for it in items}
    return params[LEVEL_GLOBAL, ""], by_item


def total_delta_for_outfit(session, user_id: int, items: list) -> tuple[float, list[EffectiveDelta]]:
    _, by_item = wardrobe_deltas(session, user_id, [it for it in items if it is not None])
    details = list(by_item.values())
    return max((d.delta for d in details), key=abs, default=0.0), details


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
    tsv: float,
    ta: float,
    vr: float = 0.2,
    rh: float = 60.0,
    met: float = 1.1,
    clo: float = 0.8,
) -> float:
    """
    将**热感觉偏差**换算为热阻修正量（clo）。

    Δ = -deviation / (∂PMV/∂clo)

    deviation < 0（比模型预期更冷）→ Δ > 0（应增加热阻）；
    deviation > 0（比模型预期更热）→ Δ < 0。

    注意参数是「偏差」而非原始投票：原始投票里有一部分冷热是模型
    已经解释过的（见 apply_feedback 中的说明），只有超出模型预测的
    部分才是需要由个体参数吸收的信号。
    """
    sens = pmv_sensitivity(ta, vr, rh, met, clo)
    if sens <= 1e-6:
        return 0.0
    delta = -float(tsv) / sens
    # 单次修正量限幅，避免异常输入造成参数跳变
    return max(-MAX_STEP, min(MAX_STEP, delta))


def update_accessories(session, user_id, local_parts):
    updates = []
    # ---- 局部热不适 → 配件触发阈值个性化 ----
    for part in local_parts or ():
        p = get_param(session, user_id, LEVEL_ACCESSORY, part)
        p.sample_count += 1
        lr = BASE_LEARNING_RATE / (p.sample_count ** 0.5)
        # 出现局部不适，说明该部位的配件提示阈值应提前（提高温度阈值）。
        # 该更新是单向加码，故在 LOCAL_PART_MAX 处饱和，防止长期累积后阈值失真。
        before = p.delta
        p.delta = min(p.delta + LOCAL_PART_STEP * lr, LOCAL_PART_MAX)
        updates.append(
            f"配件阈值[{part}] {before:+.2f}→{p.delta:+.2f}℃"
        )

    return updates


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

    summary["updated"].extend(update_accessories(session, user_id, local_parts))

    if tsv is None:
        summary["skipped"] = "无热感觉反馈，仅记录局部不适"
        return summary

    if wore_recommended is False:
        # 方法论要点：用户未穿推荐搭配时，其冷热反馈不能用于校准推荐参数
        summary["skipped"] = (
            "用户未穿推荐搭配，其热感觉反映的是自身着装，已排除出参数校准样本"
            "（仍可计入服装热阻实测数据）"
        )
        return summary

    # 说明：tsv == 0（「刚好」）不做特殊处理，直接走下面的通用更新。
    #
    # 这一情形无需特例：用户穿推荐搭配并报告舒适时，clo_worn ≈ clo_base + δ̂，
    # 于是 PMV(clo_worn) ≈ ∂PMV/∂clo · δ̂，代入 target = −(v − PMV)/sens
    # 得 target ≈ δ̂ —— 通用更新给出的正是「参数不变、样本 +1」。
    #
    # 反之，若把 tsv==0 单独摘出来只加样本数，δ 就不再等于历次观测的滑动平均
    # （样本数与观测数脱节），会系统性滞后于真实偏移。实测该差异可达 0.07 clo。

    # ---- 换算修正量 ----
    #
    # 关键：这里必须用「热感觉偏差」而不是用户的原始投票。
    #
    # 用户穿的是系统推荐搭配，但推荐搭配未必恰好让 PMV = 0：
    #   · 衣柜保暖能力不足，目标热阻无法达到（feasible=False 的缺口场景）
    #   · 机器学习修正层调整了目标热阻，PMV(target) 本就不为 0
    #   · 搭配由离散单品组成，总热阻只能就近取整
    # 这些冷热是**模型已经解释过**的，若把原始投票全额计入个体偏差，
    # 在衣柜不足的场景下会系统性过校（例如 5℃ 下 PMV 已预测 −1.8，
    # 用户实测 −3，真正属于个体差异的只有 −1.2）。
    #
    # 个体参数 δ 的语义因此明确为：模型预测之外、属于这个人自身的稳定偏移。
    clo_ref = clo_worn if clo_worn is not None else 0.8
    pmv_at_worn = pmv_iso7730(ta, ta, vr, rh, met, clo_ref)
    deviation = float(tsv) - pmv_at_worn
    step = tsv_to_clo_delta(deviation, ta, vr=vr, rh=rh, met=met, clo=clo_ref)
    summary["pmv_at_worn"] = round(pmv_at_worn, 3)
    summary["deviation"] = round(deviation, 3)
    summary["clo_step"] = round(step, 4)

    # ---- 信用分配：确定本次要更新的 (层, 单品) 组 ----
    heads = _credit_heads(outfit_items)
    summary["credit_layer"] = heads[0][0] if heads else None
    summary["credit_item_id"] = heads[0][1] if heads else None
    summary["credit_heads"] = [f"{lyr}#{iid}" for lyr, iid in heads]

    # ---- 三级参数分别更新（误差反馈式，收敛性见 _update_delta 说明） ----
    #
    # 每个信用头各更新「类别级 + 单品级」两个参数；全局级始终更新一次。
    # 不同头的 scope 不同，因此不构成重复计数。
    targets: list[tuple[str, str]] = [(LEVEL_GLOBAL, "")]
    for layer, item_id in heads:
        if layer:
            targets.append((LEVEL_CATEGORY, layer))
        if item_id is not None:
            targets.append((LEVEL_ITEM, str(item_id)))

    seen_scopes: set[tuple[str, str]] = set()
    for level, scope in targets:
        if scope is None or (scope == "" and level != LEVEL_GLOBAL):
            continue
        if (level, scope) in seen_scopes:      # 主信用层就是内层时会出现同一 scope
            continue
        seen_scopes.add((level, scope))
        p = get_param(session, user_id, level, scope)
        p.sample_count += 1
        lr = _learning_rate(p.sample_count)
        p.delta = _update_delta(p.delta, step, p.sample_count)
        summary["updated"].append(
            f"{level}[{scope or '整体'}] δ→{p.delta:+.3f} (n={p.sample_count}, lr={lr:.3f})"
        )

    return summary


def _credit_heads(outfit_items: list | None) -> list[tuple[str, int | None]]:
    """
    信用分配：返回本次反馈要更新的 (层, 单品id) 列表。

    为什么不是「只归一层」
    ----------------------
    原实现只把反馈归给一层，优先级 外层 > 中层 > 下装 > 内层，
    依据是「冷了先加外套，而不是换内衣」。这个先验本身合理，但有个盲区：
    **下装是必需层（每个搭配都有），且优先级高于内层**，于是内层永远
    轮不到单品级更新——枚举所有含下装的层组合验证过：0 种能让内层胜出。

    而内层恰恰是「同类多件、材质差异最大」的地方（纯棉/速干/羊毛的短袖、
    衬衫）。它既拿不到单品级校准，也就无法被区分，等于这块能力是空的。

    改为「多头」
    -----------
    主信用层照旧（保留原先验），**并额外把内层纳入**。理由：

      · 内层直接贴身，其热阻对整体热感觉的贡献不可忽略；
      · 除本路径外，内层没有任何别的方式能积累到单品级数据；
      · 两个 scope 各自独立存储，不是把同一条反馈重复计数。

    同一条反馈确实会推动两个头的参数朝同方向变化，这是有意为之——
    在缺少「到底是哪一层造成的」这一信息时，宁可在两个候选上都留痕，
    也比让内层永远是空白强。最终哪一头的修正量生效由
    total_delta_for_outfit 的规则决定（取绝对值最大者）。
    """
    if not outfit_items:
        return [(LAYER_OUTER, None)]  # 无信息时默认落到外层（主要保温层）

    present: dict[str, list] = {}
    for it in outfit_items:
        if it is None:
            continue
        layer = getattr(getattr(it, "category", None), "layer", None)
        if layer:
            present.setdefault(layer, []).append(it)

    heads: list[tuple[str, int | None]] = []

    # 主信用头：按原优先级取第一个出现的层
    primary: str | None = None
    for layer in CREDIT_PRIORITY:
        if layer in present:
            primary = layer
            break
    if primary is None:
        primary = LAYER_OUTER if LAYER_OUTER in present else None

    if primary is not None:
        heads.append((primary, _first_item_id(present[primary])))

    # 附加信用头：内层（若存在且不等于主信用层）
    if LAYER_INNER in present and primary != LAYER_INNER:
        heads.append((LAYER_INNER, _first_item_id(present[LAYER_INNER])))

    return heads


def _first_item_id(items: list) -> int | None:
    for it in items:
        iid = getattr(it, "id", None)
        if iid is not None:
            return iid
    return None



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


def accessory_thresholds(session, user_id: int, kinds=None) -> dict[str, float]:
    """Read all requested accessory parameters at once without creating rows.

    Keep the previous body-part alias, sample count, default value and
    clamping semantics exactly; only the number of SELECTs changes.
    """
    kinds = tuple(DEFAULT_ACCESSORY_THRESHOLDS if kinds is None else kinds)
    if not kinds:
        return {}
    scopes = {kind: {"scarf": "neck", "gloves": "hands"}.get(kind, kind)
              for kind in kinds}
    keys = set(kinds) | set(scopes.values())
    rows = session.query(UserParam).filter(
        UserParam.user_id == user_id, UserParam.level == LEVEL_ACCESSORY,
        UserParam.scope_key.in_(keys), UserParam.sample_count > 0,
    ).all()
    by_scope = {row.scope_key: row for row in rows}
    values = {}
    for kind in kinds:
        base = DEFAULT_ACCESSORY_THRESHOLDS.get(kind, 10.0)
        row = by_scope.get(scopes[kind]) or by_scope.get(kind)
        values[kind] = base if row is None else base + _clamp_delta(row.delta, LEVEL_ACCESSORY)
    return values


def accessory_threshold(session, user_id: int, kind: str) -> float:
    """Return one threshold using the same alias and clamp rules as the batch."""
    return accessory_thresholds(session, user_id, (kind,))[kind]
