"""
搭配搜索服务 —— 用户衣柜约束下的最优组合求解

问题定义
--------
给定：
    · 用户衣柜中的可用单品（按内层/中层/外层/下装/鞋履分层）
    · 目标服装热阻 clo_target（由 thermal.solve_optimal_clo 求得）
    · 当前气象条件与穿着场合
求：
    使搭配总热阻最接近目标值、同时满足各项硬约束的组合，输出 Top-N。

为什么采用精确枚举而非启发式算法
--------------------------------
典型衣柜的组合规模为：
    内层 4 × 中层(含不穿) 4 × 外层(含不穿) 4 × 下装 4 × 鞋履 2 ≈ 512 种
即便衣柜较大（如 8×6×5×8×4），规模也仅数万种。
该规模下穷举耗时在毫秒级，且能保证得到**精确最优解**，
优于遗传算法、模拟退火等启发式方法（只能保证近似最优，且需调参）。
因此本项目采用精确枚举，并在季节温区过滤后进一步剪枝。

两级约束设计（职责分离）
------------------------
    第 1 级 硬约束过滤：排除**物理荒谬或不可用**的组合
        —— 温区不适配、大风天外层不防风、雨天不防水
    第 2 级 软约束打分：在可行组合中选出**最优**的
        —— 热阻偏差、属性缺失、用户偏好、重复推荐

关键设计：温区用于剪枝时必须**取宽区间且允许重叠**。
若按「最佳适穿温度」定义温区，则在边界温度下会误杀唯一可行方案
（例如 -5℃ 时用户衣柜里最厚的只有薄夹克，却被温区过滤掉），
导致系统无解。因此温区只负责排除极端荒谬，是否理想交由打分判断。

约束分级放宽（兜底机制）
------------------------
当硬约束导致候选集为空时，逐级放宽而非直接报错，
保证系统在任何衣柜条件下都能给出可用建议：
    第 1 轮 全部约束 → 第 2 轮 放宽属性 → 第 3 轮 放宽温区 → 第 4 轮 直接取热阻最接近者
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from typing import Iterable, Sequence

from app.models import (
    LAYER_BOTTOM,
    LAYER_FOOTWEAR,
    LAYER_INNER,
    LAYER_MID,
    LAYER_OUTER,
    LAYER_LABELS,
    OPTIONAL_LAYERS,
)

# 搭配中的分层顺序（用于展示）
LAYER_ORDER: tuple[str, ...] = (
    LAYER_OUTER,
    LAYER_MID,
    LAYER_INNER,
    LAYER_BOTTOM,
    LAYER_FOOTWEAR,
)


# ------------------------------------------------------------------
# 参数对象
# ------------------------------------------------------------------
@dataclass
class ScoringWeights:
    """
    软约束打分权重。

    这些权重不宜凭经验拍定，本项目将其作为**可调超参数**，
    通过以用户反馈满意度为目标的网格/随机搜索进行调优，
    构成一个独立的实验环节（见 docs/实验设计）。
    """

    clo_dev: float = 1.0        # 热阻偏差权重（主导项）
    attribute: float = 0.15     # 属性缺失惩罚权重
    preference: float = 0.30    # 用户不喜欢某件单品的惩罚权重
    recency: float = 0.10       # 近期推荐过的组合重复惩罚权重
    suitability: float = 0.55   # 单品是否适合当前温度（见下）


@dataclass
class WearContext:
    """穿着场景上下文。"""

    ta: float                          # 气温 (°C)
    need_windproof: bool = False       # 是否需要防风
    need_waterproof: bool = False      # 是否需要防水
    occasion: str = "casual"           # 场合：casual/formal/sport
    disliked_item_ids: set[int] = field(default_factory=set)
    recent_outfit_keys: set[str] = field(default_factory=set)


@dataclass
class OutfitCandidate:
    """一个候选搭配。"""

    layers: dict[str, object]              # layer -> WardrobeItem | None
    total_clo: float
    clo_dev: float                         # 相对目标热阻的偏差
    score: float
    penalties: dict[str, float] = field(default_factory=dict)
    relaxed: int = 0                       # 该候选是在第几级放宽下产生的（0 表示无放宽）

    @property
    def key(self) -> str:
        """稳定的组合标识，用于重复推荐检测。"""
        ids = []
        for layer in LAYER_ORDER:
            item = self.layers.get(layer)
            ids.append(str(getattr(item, "id", 0)) if item is not None else "0")
        return "-".join(ids)

    def describe(self) -> str:
        """生成中文描述文本，如「厚羽绒服 + 厚毛衣 + 长袖T恤 + 加绒裤 + 靴子」。"""
        parts = []
        for layer in LAYER_ORDER:
            item = self.layers.get(layer)
            if item is not None:
                parts.append(item.nickname or item.category.name)
        return " + ".join(parts)

    def to_dict(self) -> dict:
        """序列化为 JSON，供存入 recommendation.candidates。"""
        return {
            "key": self.key,
            "describe": self.describe(),
            "total_clo": round(self.total_clo, 3),
            "clo_dev": round(self.clo_dev, 4),
            "score": round(self.score, 5),
            "relaxed": self.relaxed,
            "items": [
                {
                    "layer": layer,
                    "layer_label": LAYER_LABELS.get(layer, layer),
                    "item_id": getattr(item, "id", None),
                    "category": getattr(getattr(item, "category", None), "name", None),
                    "nickname": getattr(item, "nickname", None),
                    "clo": round(float(getattr(item, "effective_clo", 0.0)), 3),
                }
                for layer in LAYER_ORDER
                if (item := self.layers.get(layer)) is not None
            ],
        }


@dataclass
class MatchResult:
    """搭配搜索的完整结果。"""

    candidates: list[OutfitCandidate]
    target_clo: float
    all_layers_available: bool = True
    gap_hint: str | None = None            # 衣柜缺口提示
    relaxation_level: int = 0              # 实际用到的放宽级别
    searched_combinations: int = 0         # 枚举过的组合数（用于说明算法规模）
    feasible_combinations: int = 0         # 通过硬约束的组合数

    @property
    def best(self) -> OutfitCandidate | None:
        return self.candidates[0] if self.candidates else None


# ------------------------------------------------------------------
# 主流程
# ------------------------------------------------------------------
def group_by_layer(items: Iterable) -> dict[str, list]:
    """将衣柜单品按层级分组，仅保留启用中的单品。"""
    grouped: dict[str, list] = {layer: [] for layer in LAYER_ORDER}
    for it in items:
        if not getattr(it, "active", True):
            continue
        layer = it.category.layer
        if layer in grouped:
            grouped[layer].append(it)
    return grouped


def _attr_missing(item, ctx: WearContext) -> int:
    """统计一件单品缺失的关键属性数量。"""
    miss = 0
    if ctx.need_windproof and not item.is_windproof:
        miss += 1
    if ctx.need_waterproof and not item.is_waterproof:
        miss += 1
    return miss


def _temp_ok(item, ta: float) -> bool:
    """判断单品是否落在其适用温区内。"""
    return item.category.temp_min <= ta <= item.category.temp_max


def _suitability_penalty(item, ta: float) -> float:
    """
    单品与当前温度的「贴合度」惩罚。

    取值含义
    --------
        温区内         0（正中区间）~ 1（贴着边界）
        温区外         1 + 超出幅度 / 区间跨度     （可以大于 1）

    为什么需要这一项
    ----------------
    打分若只比较搭配总热阻，会出现这类不合理结果：
      -5℃ 时，`薄夹克(0.30) + 抓绒衣(0.36) + 长袖T恤(0.22) + 加绒裤(0.30) + 靴子(0.10)`
      总热阻恰好 1.28，与 `厚羽绒服(0.55) + 厚毛衣(0.36) + 保暖内衣(0.20) + …` 相同，
      两者得分一样，于是系统可能推荐「-5℃ 穿薄夹克」。

    而薄夹克的适用温区下限恰好是 -5℃，属于「能穿但不该穿」——
    温区硬约束只负责排除物理荒谬，不负责表达「是否合适」。
    本项即补上这一层判断：越贴近温区边界，惩罚越大。
    这样处理后，-5℃ 会自然倾向选厚羽绒服（其温区 -30~10℃ 在 -5℃ 时正中偏下），
    而薄夹克（-5~25℃ 时正好贴边）被降权。

    为什么温区外的惩罚必须随超出幅度增长
    ------------------------------------
    这一点曾实现为「超出温区即固定返回 1.0」，是个缺陷：
    超出 13℃ 与超出 1℃ 罚得完全一样。常温下该缺陷被温区硬约束掩盖，
    但约束放宽到 2 级时温区硬约束会被放弃，此时惩罚若为常数，
    「穿保暖内衣」与「穿薄夹克」在打分上等价，荒谬单品就会漏进候选。

    实测（scripts 扫描，18 件衣柜 × 气温 18~36℃ × 风速 × 活动）：
    固定 1.0 时共 185 处超出温区的单品出现在候选中，
    其中 33℃ 静坐推荐「保暖内衣（温区 -20~15℃）」、
    35.5℃ 时「运动鞋（温区上限 35℃）」甚至排到第一。
    改为随幅度增长后，此类结果全部消除。
    """
    lo = float(item.category.temp_min)
    hi = float(item.category.temp_max)
    span = hi - lo
    if span <= 1e-6:
        return 0.0

    if ta < lo or ta > hi:
        # 超出温区：按超出幅度占区间的比例递增，使「离谱程度」可比
        overshoot = (lo - ta) if ta < lo else (ta - hi)
        return 1.0 + overshoot / span

    pos = (ta - lo) / span              # 0=下限 1=上限
    dist = min(pos, 1.0 - pos) / 0.5    # 0=贴边 1=正中
    return max(0.0, 1.0 - dist)


def score_outfit(
    layers: dict[str, object],
    total_clo: float,
    target_clo: float,
    ctx: WearContext,
    weights: ScoringWeights,
) -> tuple[float, float, dict[str, float]]:
    """
    对搭配打分。返回值越大越好。

    实现方式为「惩罚累加取负」，各惩罚项含义：
        clo_dev    相对热阻偏差 |total-target| / target
        attribute  属性缺失件数（防风/防水）
        preference 命中了用户不喜欢单品的件数
        recency    该组合近期是否推荐过
    """
    safe_target = max(target_clo, 1e-6)
    clo_dev = abs(total_clo - safe_target) / safe_target

    attr_pen = 0.0
    pref_pen = 0.0
    suit_pen = 0.0
    for item in layers.values():
        if item is None:
            continue
        attr_pen += _attr_missing(item, ctx)
        if getattr(item, "id", None) in ctx.disliked_item_ids:
            pref_pen += 1.0
        # 适温性：单品是否贴合当前温度（详见 _suitability_penalty 的说明）
        suit_pen += _suitability_penalty(item, ctx.ta)

    penalties = {
        "clo_dev": clo_dev * weights.clo_dev,
        "attribute": attr_pen * weights.attribute,
        "preference": pref_pen * weights.preference,
        "suitability": suit_pen * weights.suitability,
    }
    score = -sum(penalties.values())
    return score, clo_dev, penalties


# ------------------------------------------------------------------
# 热阻偏差硬约束的绝对容差下限（clo）
#
# 为什么仅有相对容差不够
# ----------------------
# 相对容差在目标热阻很低时会退化成过严的条件。以 27.9℃ 为例，
# 目标热阻经机器学习修正与升温限幅后为 0.20 clo，35% 即 0.07 clo——
# 这比服装字典最细的档位差还小（凉鞋 0.02、内层之间约 0.05），
# 也就是说「换一件衣服」产生的热阻变化就已超出容差。
#
# 实测案例：用户衣柜最薄组合为 0.29 clo，与目标 0.20 相差 0.09 clo，
# 相对偏差 45% 因此判定不通过，一路放宽到 2 级并弹出
# 「⚠ 衣柜条件受限」。但 0.09 clo 约相当于 0.6℃ 的中性温度差，
# 在热感觉上无法察觉，该提示纯属噪声。
#
# 判据取「相对与绝对二者满足其一即可」：只有同时超出两者才判不合格。
# 由于 0.35 × 目标 < 0.10 只在目标 < 0.286 clo 时成立，
# 本下限仅作用于高温端的低目标场景，不影响其余区间。
CLO_TOLERANCE_ABS = 0.10


def enumerate_outfits(
    items: Sequence,
    target_clo: float,
    ctx: WearContext,
    top_n: int = 3,
    weights: ScoringWeights | None = None,
    clo_tolerance: float = 0.35,
    clo_tolerance_abs: float = CLO_TOLERANCE_ABS,
) -> MatchResult:
    """
    在用户衣柜中搜索最优搭配（精确枚举）。

    参数
    ----
    items         : 用户衣柜中的单品（ORM 对象序列）
    target_clo    : 目标服装热阻（主装口径，由 PMV 反解得到）
    ctx           : 穿着场景上下文
    top_n         : 返回候选数
    weights       : 软约束权重
    clo_tolerance : 硬约束允许的最大**相对**热阻偏差
    clo_tolerance_abs : 硬约束允许的最大**绝对**热阻偏差（clo），
                        与相对容差满足其一即可（见 CLO_TOLERANCE_ABS 说明）

    返回
    ----
    MatchResult
    """
    weights = weights or ScoringWeights()
    grouped = group_by_layer(items)

    # 必需层缺失则无法构成完整搭配
    required = (LAYER_INNER, LAYER_BOTTOM, LAYER_FOOTWEAR)
    missing_required = [ly for ly in required if not grouped[ly]]
    if missing_required:
        names = "、".join(LAYER_LABELS[ly] for ly in missing_required)
        return MatchResult(
            candidates=[],
            target_clo=target_clo,
            all_layers_available=False,
            gap_hint=f"衣柜缺少必需衣物：{names}。请先在衣柜中补充后再获取推荐。",
        )

    # 构造各层的候选列表（中层与外层允许「不穿」）
    layer_choices: list[tuple[str, list]] = []
    for layer in LAYER_ORDER:
        opts: list = list(grouped[layer])
        if layer in OPTIONAL_LAYERS:
            opts = opts + [None]
        layer_choices.append((layer, opts))

    searched = 0
    feasible = 0

    # 逐级放宽：0=全部约束  1=放宽属性  2=放宽温区  3=不做过滤
    for level in range(4):
        collected: list[OutfitCandidate] = []

        for combo in product(*[opts for _, opts in layer_choices]):
            searched += 1
            layers = {layer: item for (layer, _), item in zip(layer_choices, combo)}

            # ---- 第 1 级：温区硬约束 ----
            if level < 2:
                if any(
                    item is not None and not _temp_ok(item, ctx.ta)
                    for item in layers.values()
                ):
                    continue

            # ---- 第 2 级：属性硬约束 ----
            if level < 1:
                outer = layers.get(LAYER_OUTER)
                footwear = layers.get(LAYER_FOOTWEAR)
                if ctx.need_windproof:
                    # 大风天要求最外层防风；若不穿外层则视为不满足
                    if outer is None or not outer.is_windproof:
                        continue
                if ctx.need_waterproof:
                    ok = (outer is not None and outer.is_waterproof) or (
                        footwear is not None and footwear.is_waterproof
                    )
                    if not ok:
                        continue

            # ---- 热阻偏差硬约束 ----
            # 相对容差与绝对容差满足其一即通过（见 CLO_TOLERANCE_ABS 说明）
            total_clo = sum(
                float(item.effective_clo) for item in layers.values() if item is not None
            )
            safe_target = max(target_clo, 1e-6)
            if level < 2:
                clo_dev_raw = abs(total_clo - safe_target)
                if (clo_dev_raw > clo_tolerance_abs
                        and clo_dev_raw / safe_target > clo_tolerance):
                    continue

            feasible += 1
            score, clo_dev, penalties = score_outfit(
                layers, total_clo, target_clo, ctx, weights
            )

            # 重复推荐惩罚（已推荐过的组合降权，但不禁用）
            if level == 0:
                key = OutfitCandidate(layers, total_clo, clo_dev, score, penalties).key
                rep = 1.0 if key in ctx.recent_outfit_keys else 0.0
                if rep:
                    penalties["recency"] = rep * weights.recency
                    score -= penalties["recency"]

            collected.append(
                OutfitCandidate(
                    layers=layers,
                    total_clo=total_clo,
                    clo_dev=clo_dev,
                    score=score,
                    penalties=penalties,
                    relaxed=level,
                )
            )

        if collected:
            collected.sort(key=lambda c: c.score, reverse=True)
            top = collected[:top_n]
            best_clo = top[0].total_clo
            return MatchResult(
                candidates=top,
                target_clo=target_clo,
                all_layers_available=True,
                gap_hint=_gap_hint(best_clo, target_clo),
                relaxation_level=level,
                searched_combinations=searched,
                feasible_combinations=feasible,
            )

    # 理论上不会走到这里（第 3 级不做任何过滤，必有候选）
    return MatchResult(
        candidates=[],
        target_clo=target_clo,
        all_layers_available=False,
        gap_hint="未能生成任何搭配，请检查衣柜数据是否完整。",
        searched_combinations=searched,
    )


def _gap_hint(best_clo: float, target_clo: float) -> str | None:
    """
    生成衣柜缺口提示。

    当衣柜中最保暖的组合仍达不到目标热阻时，直接说明缺口并给出添置建议，
    而不是让用户挨冻或返回失败——把「推荐不出来」转化为有用的信息。
    """
    deficit = target_clo - best_clo
    if deficit <= 0.15:
        return None

    if deficit < 0.35:
        suggestion = "建议增加一件中等厚度的保暖层（如抓绒衣或薄羽绒服）"
    elif deficit < 0.7:
        suggestion = "建议添置一件厚羽绒服或加绒下装"
    else:
        suggestion = "当前衣柜保暖能力与天气差距较大，建议添置厚羽绒服并搭配保暖内衣"

    return (
        f"当前衣柜最保暖的组合热阻约 {best_clo:.2f} clo，"
        f"低于目标 {target_clo:.2f} clo，缺口 {deficit:.2f} clo。{suggestion}。"
    )


def build_context(
    ta: float,
    wind_speed: float = 0.0,
    precip_prob: float = 0.0,
    occasion: str = "casual",
    disliked_item_ids: set[int] | None = None,
    recent_outfit_keys: set[str] | None = None,
) -> WearContext:
    """由气象数据构造穿着场景上下文（阈值与 weather 服务保持一致）。"""
    return WearContext(
        ta=ta,
        need_windproof=needs_windproof(ta, wind_speed),
        need_waterproof=needs_waterproof(ta, precip_prob),
        occasion=occasion,
        disliked_item_ids=disliked_item_ids or set(),
        recent_outfit_keys=recent_outfit_keys or set(),
    )


# ------------------------------------------------------------------
# 防风 / 防水属性的适用温度上限
#
# 超过该气温后不再**强制**要求这两类属性。之所以需要这个上限：
# 属性约束是硬约束，若不满足就触发「约束分级放宽」，
# 界面随之弹出「⚠ 衣柜条件受限，该方案在放宽 N 级约束后生成」。
# 但高温下该提示**指向的补救措施是错的**——实测两个案例：
#
#   金华 25.6℃、降水概率 42% → 要求防水外层，实际热阻 0.47 与目标
#   0.52 几乎无差，问题只出在属性上；而界面底部同时又会提示
#   「记得带伞」，两条建议自相矛盾。真实结论是「该带伞，不是穿防水衣」。
#
#   28℃ 大风 → 要求防风外层，目标热阻 0.22 与实际 0.22 完全一致，
#   同样只是属性不满足。而 28℃ 刮风本就不需要防风外套。
#
# 上限取 22℃ 不是拍脑袋，而是字典给出的硬边界：
#     防风：风衣 22℃ / 冲锋衣 22℃ / 抓绒衣 18℃ / 厚羽绒服 10℃
#     防水：冲锋衣 22℃ / 厚羽绒服 10℃ / 雪地靴 5℃（鞋履）
# 气温高于 22℃ 时，字典中不存在任何处于适穿温区的防风或防水衣物，
# 硬性要求必然失败。两类恰好同为 22℃，因为它们各自的上限都落在
# 同一件衣服——冲锋衣上。
#
# 放弃硬约束不会丢失功能：
#   · 降雨高温时，配件提示模块（services/accessories.py）的雨伞触发
#     阈值同样是降水概率 > 40%，与 needs_waterproof 精确互补，
#     建议的载体从衣物换成配件；
#   · 大风高温时本就无需任何防风衣物，不做要求即为正解。
#
# 22℃ 以下这两项照常生效，风速与降水信号不会丢失。特别是静坐场景——
# estimate_vr() 对静坐返回固定值、不随室外风变化，此时 need_windproof
# 是风速唯一的体现渠道，因此它在低温段必须保留。
# ------------------------------------------------------------------
ATTRIBUTE_MAX_TA = 22.0


def needs_windproof(ta: float, wind_speed: float) -> bool:
    """是否需要强制防风着装（大风且气温仍在防风衣物的适穿范围内）。"""
    return wind_speed >= 5.5 and ta <= ATTRIBUTE_MAX_TA


def needs_waterproof(ta: float, precip_prob: float) -> bool:
    """是否需要强制防水着装（降雨且气温仍在防水衣物的适穿范围内）。"""
    return precip_prob > 40.0 and ta <= ATTRIBUTE_MAX_TA
