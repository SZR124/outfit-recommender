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
from typing import Callable, Iterable, Sequence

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

    这组权重不是拍定的，而是由 scripts/exp5_weight_calibration.py 标定，
    方法见该脚本与 results/exp5_weight_calibration.csv。

    标定要点
    --------
    在 78 组全年典型工况上搜索 suitability × attribute 共 40 组，
    并施加一条**设计意图验收测试**：-5℃ 时必须给出当前温区内最厚的外层。
    没有这条验收，纯靠「clo 偏差最小」会选出 suitability=0——
    那样系统会在 -5℃ 只穿风衣、15℃ 还在穿靴子，正是本机制要防止的情况。

    标定结果：suitability 由 0.55 调至 0.20
    （2026-11-10 温区内贴合度惩罚封顶 0.5 后复测值）
        clo 偏差  0.0849 → 0.0457（↓46%）
        贴边度    0.8734 → 1.0096
        多样性    2.0214 → 2.1325
    即：在没有牺牲「该穿什么」的前提下，把热阻贴合度提升近一倍。

    attribute 维持 0.15：搜索显示取 0.00 时 clo 偏差还要再低 0.008，
    但差别可忽略，而保留一个小值可维持「雨天略偏好防水外层」的倾向。
    """

    clo_dev: float = 1.0        # 热阻偏差权重（主导项，作为基准锚不参与搜索）
    attribute: float = 0.15     # 属性缺失惩罚权重
    preference: float = 0.30    # 用户不喜欢某件单品的惩罚权重
    recency: float = 0.10       # 近期推荐过的组合重复惩罚权重
    suitability: float = 0.20   # 单品是否适合当前温度（见下；经实验五标定）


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

    target_clo: float | None = None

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
            "target_clo": self.target_clo,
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

    # 温区内的贴合度**封顶 0.5**（2026-11-10）：
    # 原实现区间内可到 1.0，导致「贴边」惩罚的绝对量级过大。实测案例：
    #   9.4℃、目标 1.52 clo、衣柜含厚羽绒服(0.55，温区 -30~10℃)
    #   厚羽绒服 pos=0.985 → 惩罚 0.97；薄夹克(0.30，温区 -5~25℃) pos=0.48 → 0.04
    #   两者相差 0.93，压过热阻偏差项（0.25 clo ≈ 0.165 相对偏差），
    #   系统因此推荐 1.21 clo 的搭配，而衣柜实际上能到 1.46 clo ——
    #   用户看到「离目标差 0.31」的荒谬结果。
    # 封顶后：相同场景下厚羽绒服惩罚 0.50，薄夹克 0.04，差距 0.46×w_suit(0.20)
    # ≈ 0.09 < 热阻偏差的 0.165 → 正确选出 1.46 clo 的最暖组合。
    # ⚠ 只封顶「温区内」这一支；「温区外」的惩罚必须继续随超出幅度递增，
    #   否则会退回到 2026 早年那个「33℃ 推荐保暖内衣」的缺陷（见上方说明）。
    return min(0.5, max(0.0, 1.0 - dist))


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


# ------------------------------------------------------------------
# 候选多样性：两个候选至少要在几个层级上不同
#
# 问题
# ----
# 纯按分数取 Top-N 会产出高度同质的候选。实测 27.9℃、目标 0.20 clo 时，
# 三个候选分别是：
#     无袖背心 + 短裤 + 凉鞋   0.22 clo
#     短袖T恤 + 短裤 + 凉鞋   0.27 clo   ← 只换了内层
#     无袖背心 + 短裤 + 运动鞋  0.24 clo   ← 只换了鞋
# 两两只差一件、热阻相差 0.02~0.05 clo（约 0.15~0.35℃ 的中性温度差），
# 在用户看来就是同一套衣服列了三遍，等于没有选择。
#
# 该现象在适合度惩罚修正后更明显：此前超出温区的单品惩罚不足，
# 偶尔会挤进候选并「撑开」差异，但那是错误带来的假多样性。
#
# 做法
# ----
# 分数降序排列后，逐个检查候选是否与已选中的每一个都至少在
# MIN_LAYER_DIFF 个层级上不同（含「不穿中层/外层」这一状态本身）；
# 不满足则跳过。若因此凑不满 top_n，再按分数补齐——
# 宁可出现少量近似候选，也不要少于用户预期的方案数。
MIN_LAYER_DIFF = 2

# ------------------------------------------------------------------
# 兜底候选的热阻偏离窗口（clo）
#
# 严格合格者不足 top_n 时，从「温区与属性都合格、仅热阻偏差略超容差」
# 的组合里补齐，窗口即本值。
#
# 必要性来自实测：某账号衣柜缺薄件，27.9℃ 下满足严格容差的组合
# **只有 1 种**（短袖T恤 + 短裤 + 运动鞋 = 0.29 clo），于是页面只显示
# 一张卡片、折叠区还因候选数为 1 而隐藏，用户看到的确实是「只有一种推荐」。
# 窗口取 0.20 clo（约合 1.3℃ 的中性温度差），既能补出更多选择，
# 又不会把明显不合适的搭配塞进来——它们仍须通过温区与属性两道硬约束。
CLO_FILL_WINDOW = 0.20


def _layer_diff(a: OutfitCandidate, b: OutfitCandidate) -> int:
    """统计两个候选在多少个层级上不同（含 None 与非 None 的差异）。"""
    diff = 0
    for layer in LAYER_ORDER:
        ia, ib = a.layers.get(layer), b.layers.get(layer)
        if (ia is None) != (ib is None):
            diff += 1
        elif ia is not None and getattr(ia, "id", None) != getattr(ib, "id", None):
            diff += 1
    return diff


def _pick_diverse(cands: list[OutfitCandidate], top_n: int) -> list[OutfitCandidate]:
    """
    在分数排序结果上做多样性重排，返回至多 top_n 个候选。

    cands 必须已按 score 降序排列。返回值同样保持该顺序。

    两轮筛选：
      1. 严格轮——只收与已选候选处处相差 ≥ MIN_LAYER_DIFF 个层级的；
      2. 兜底轮——若严格轮凑不满，从剩余候选中挑「与已选差异最大」的补齐。

    兜底轮特意按差异而非分数挑选。以 27.9℃、目标 0.20 clo 为例，
    硬约束把可行热阻卡在 0.10~0.30 clo，全部候选都含短裤且内层只有
    无袖背心/短袖T恤两种，物理上凑不出三套差异化搭配；此时按分数补
    只会得到「只换一双鞋」的近似重复，按差异补至少能挑出换了两处的。
    """
    picked: list[OutfitCandidate] = []
    for c in cands:
        if all(_layer_diff(c, p) >= MIN_LAYER_DIFF for p in picked):
            picked.append(c)
            if len(picked) == top_n:
                return picked

    while len(picked) < top_n:
        remaining = [c for c in cands if c not in picked]
        if not remaining:
            break
        # 差异最大者优先；差异相同时取分数更高者（cands 已按分数降序）
        picked.append(max(remaining,
                          key=lambda c: min(_layer_diff(c, p) for p in picked)
                          if picked else 0))
    return picked


def enumerate_outfits(
    items: Sequence,
    target_clo: float,
    ctx: WearContext,
    top_n: int = 3,
    weights: ScoringWeights | None = None,
    clo_tolerance: float = 0.35,
    clo_tolerance_abs: float = CLO_TOLERANCE_ABS,
    target_for_combo: Callable[[tuple], float] | None = None,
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
    all_choices = [
        grouped[layer] + [None] if layer in OPTIONAL_LAYERS else grouped[layer]
        for layer in LAYER_ORDER
    ]
    seasonal_choices = [
        [it for it in opts if it is None or _temp_ok(it, ctx.ta)]
        for opts in all_choices
    ]
    closest_shortfall = float("inf")
    closest_total = closest_target = 0.0
    searched = 0
    feasible = 0

    # 逐级放宽：0=全部约束  1=放宽属性  2=放宽温区  3=不做过滤
    for level in range(4):
        collected: list[OutfitCandidate] = []
        # 温区与属性都合格、仅热阻偏差略超容差的组合，用于在严格合格者
        # 不足 top_n 时补齐（见 _pick_diverse 与 CLO_FILL_WINDOW 说明）
        filler: list[OutfitCandidate] = []

        if level == 1 and not ATTRIBUTE_HARD_CONSTRAINT:
            continue  # 本级只放宽属性，与刚刚失败的第 0 级完全相同
        choices = seasonal_choices if level < 2 else all_choices
        measure_gap = target_for_combo and (level < 2 or closest_shortfall == float("inf"))
        for combo in product(*choices):
            searched += 1
            layers = dict(zip(LAYER_ORDER, combo))

            # ---- 第 2 级：属性硬约束 ----
            # 默认不做硬约束，仅参与打分（见 ATTRIBUTE_HARD_CONSTRAINT 说明）
            if level < 1 and ATTRIBUTE_HARD_CONSTRAINT:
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
            candidate_target = target_for_combo(combo) if target_for_combo else target_clo
            if measure_gap:
                shortfall = candidate_target - total_clo
                if shortfall < closest_shortfall:
                    closest_shortfall = shortfall
                    closest_total, closest_target = total_clo, candidate_target
            safe_target = max(candidate_target, 1e-6)
            clo_dev_raw = abs(total_clo - safe_target)

            strict = level >= 2 or not (
                clo_dev_raw > clo_tolerance_abs
                and clo_dev_raw / safe_target > clo_tolerance
            )
            if not strict and clo_dev_raw > CLO_FILL_WINDOW:
                # 偏离过大，连兜底名额也不给
                continue

            feasible += 1
            score, clo_dev, penalties = score_outfit(
                layers, total_clo, candidate_target, ctx, weights
            )

            # 重复推荐惩罚（已推荐过的组合降权，但不禁用）
            if level == 0:
                key = OutfitCandidate(layers, total_clo, clo_dev, score, penalties).key
                rep = 1.0 if key in ctx.recent_outfit_keys else 0.0
                if rep:
                    penalties["recency"] = rep * weights.recency
                    score -= penalties["recency"]

            (collected if strict else filler).append(
                OutfitCandidate(
                    layers=layers,
                    total_clo=total_clo,
                    clo_dev=clo_dev,
                    score=score,
                    penalties=penalties,
                    relaxed=level,
                    target_clo=candidate_target,
                )
            )

        if collected:
            # 缺口判断必须放在排序**之前**：目标超过衣柜实际可达上限时，
            # 打分里的温区适配项会压过热阻偏差项，于是选出的搭配比衣柜能
            # 达到的最暖组合还薄。
            #
            # 实测（学生基础款 19 件，-10℃）：目标 3.00 clo、衣柜可达 1.51 clo，
            # 打分把 1.15 clo 排在第一（温区更贴合），而 1.51 clo 排到第三。
            # 任务书对这种情况的要求是「保暖能力不足时应给出最接近方案」，
            # 因此目标不可达时改按「离目标最近」排序，其余项仅用于同偏差时
            # 决定次序。
            if target_for_combo:
                unreachable = closest_shortfall > CLO_TOLERANCE_ABS
                hint = _gap_hint(closest_total, closest_target, description="缺口最小的可用搭配")
            else:
                max_clo, per_layer_max = _max_achievable_clo(grouped, ctx)
                unreachable = target_clo > max_clo + CLO_TOLERANCE_ABS
                hint = _gap_hint(max_clo, target_clo, per_layer_max)
            if unreachable:
                def order(c):
                    deviation = abs(c.target_clo - c.total_clo) if target_for_combo else c.clo_dev
                    return round(deviation, 4), -c.score

                collected.sort(key=order)
                filler.sort(key=order)
            else:
                collected.sort(key=lambda c: c.score, reverse=True)
                filler.sort(key=lambda c: c.score, reverse=True)
            # 严格合格者全部排在兜底候选之前——_pick_diverse 按顺序贪心，
            # 因此只有严格合格者凑不满 top_n 时才会用到兜底候选。
            top = _pick_diverse(collected + filler, top_n)
            # 缺口提示依据「衣柜能否达到目标」，与最终选中哪套搭配无关
            return MatchResult(
                candidates=top,
                target_clo=top[0].target_clo if top else target_clo,
                all_layers_available=True,
                gap_hint=hint,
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


def _max_achievable_clo(grouped: dict[str, list], ctx: WearContext) -> tuple[float, dict[str, float]]:
    """
    当前气温下衣柜能达到的最大总热阻，以及各层的贡献。

    做法：每层各取「温区内最厚的一件」再相加。各层相互独立，
    故逐层取最大值即为全局最大值。

    为什么需要它
    ------------
    缺口提示原先用「最佳候选的热阻」冒充「衣柜最保暖的组合」，这是错的。
    最佳候选是按综合打分选出的，可能明显低于衣柜真实上限：

        实测 10℃、目标 1.30 clo：系统推荐 1.15 clo（薄夹克 + 针织开衫 +
        衬衫 + 运动裤 + 运动鞋），而衣柜实际能到 1.56 clo
        （厚羽绒服 0.55 + 抓绒衣 0.36 + 衬衫 0.25 + 加绒裤 0.30 + 靴子 0.10）。

    于是出现自相矛盾的提示——系统放着用户的厚羽绒服不用，却建议他去买厚羽绒服。
    原因在适合度惩罚：厚羽绒服适温上限恰为 10℃，在此判定为「贴边」而被降权，
    系统因此选了更轻的搭配。这属于打分层面的取舍，不代表衣柜有缺口。

    只有「衣柜真实上限都够不到目标」时，才应判定为缺口。
    """
    per_layer: dict[str, float] = {}
    for layer in LAYER_ORDER:
        opts = [it for it in grouped.get(layer, []) if _temp_ok(it, ctx.ta)]
        if opts:
            per_layer[layer] = max(float(it.effective_clo) for it in opts)
    return sum(per_layer.values()), per_layer


def _gap_hint(
    max_clo: float,
    target_clo: float,
    per_layer: dict[str, float] | None = None,
    description: str = "当前衣柜能达到的最保暖组合",
) -> str | None:
    """
    生成衣柜缺口提示。

    仅当**衣柜当前能达到的最大热阻**仍低于目标时才提示——而不是看
    最佳候选是否够暖（详见 _max_achievable_clo 的说明）。

    提示除缺口数值外还列出各层最厚单品的热阻，让用户能自己看出
    短板在哪一层，而不是只拿到一句可能对不上号的笼统建议。
    """
    deficit = target_clo - max_clo
    if deficit <= 0.15:
        return None

    if deficit < 0.35:
        suggestion = "建议增加一件中等厚度的保暖层（如抓绒衣或薄羽绒服）"
    elif deficit < 0.7:
        suggestion = "建议添置一件厚羽绒服或加绒下装"
    else:
        suggestion = "当前衣柜保暖能力与天气差距较大，建议添置厚羽绒服并搭配保暖内衣"

    detail = ""
    if per_layer:
        order = [ly for ly in LAYER_ORDER if ly in per_layer]
        parts = "、".join(
            f"{LAYER_LABELS.get(ly, ly)} {per_layer[ly]:.2f}" for ly in order
        )
        detail = f"（各层最厚：{parts}）"

    return (
        f"{description}约 {max_clo:.2f} clo，"
        f"低于目标 {target_clo:.2f} clo，缺口 {deficit:.2f} clo{detail}。{suggestion}。"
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
# 超过该气温后不再**强制**要求这两类属性。需要它的理由有两条：
#
# 一、避免误导性提示
#   属性约束是硬约束，不满足就触发「约束分级放宽」，界面弹出
#   「⚠ 衣柜条件受限」。但高温下该提示指向的补救措施是错的：
#     · 金华 25.6℃、降水概率 42%：实际热阻 0.47 与目标 0.52 几乎无差，
#       问题只出在属性上；而界面底部同时提示「记得带伞」，自相矛盾。
#     · 28℃ 大风：目标热阻 0.22 与实际 0.22 完全一致，同样只是属性
#       不满足，而 28℃ 刮风本就不需要防风外套。
#
# 二、避免「重外壳 + 夏季内搭」的矛盾搭配
#   上限取 22℃ 时，实测仍有 4/78 组工况产出层次不协调的搭配：
#       22℃ 降雨  目标 0.59  冲锋衣 + 短袖T恤 + 短裤 + 运动鞋
#       20℃ 降雨  目标 0.71  冲锋衣 + 短袖T恤 + 薄长裤 + 运动鞋
#   成因：该温度下目标热阻已降到 0.6~0.7 clo（相当于单穿短袖短裤），
#   而字典中唯一可选的防水外层冲锋衣一件就 0.40 clo，剩下的只能配夏季内搭。
#   每件单看都落在各自温区内，合起来却自相矛盾。
#
# 取值依据（扫描 78 组工况，访客衣柜 26 件）：
#       上限 22℃ → 不协调 4 组      上限 20℃ → 不协调 2 组
#       上限 18℃ → 不协调 0 组      上限 16/15/12℃ → 同样 0 组
#   各取值下约束放宽均为 0 组——要求变少只会更宽松，不会引入新放宽。
#   18℃ 以下目标热阻升至 1.0 clo 以上，外壳与内搭自然协调；
#   取 18℃ 是能消除矛盾搭配的最高值，即改动最小的方案。
#
# 放弃硬约束不丢功能：
#   · 降雨高温时，配件提示模块（services/accessories.py）的雨伞触发阈值
#     同为降水概率 > 40%，与 needs_waterproof 精确互补；
#   · 大风高温时本就不需要防风衣物；
#   · 18℃ 以下两项照常生效。特别是静坐场景——estimate_vr() 对静坐返回
#     固定值、不随室外风变化，此时 need_windproof 是风速唯一的体现渠道，
#     故它在低温段必须保留。
# ------------------------------------------------------------------
ATTRIBUTE_MAX_TA = 18.0


# ------------------------------------------------------------------
# 属性是否作为**硬约束**
#
# 置为 False 时，防风/防水只参与打分（见 _attr_missing 与
# ScoringWeights.attribute），不再作为过滤条件把候选直接排除。
#
# 为什么默认不做硬约束
# --------------------
# 字典中真正**防水**的只有三件：冲锋衣（外层）、厚羽绒服（外层，适温上限
# 10℃）、雪地靴（鞋履，适温上限 5℃）。作为硬约束时，雨天实际上只能落到
# 冲锋衣一件上——实测 18℃ 以下的所有雨天，外层被冲锋衣垄断，
# 大衣、风衣、棉服、牛仔外套等在同一条件下再无出场机会。
# 而"雨天就穿冲锋衣"并不是唯一正解：同样合理的选择还有大衣/风衣配伞。
#
# 更关键的是，雨伞提示（services/accessories.py，降水概率 > 40% 触发）
# 已经覆盖了降雨场景。硬约束等于在"带伞"之外又强制要求"穿防水衣"，
# 既收窄了选择，也不见得符合实际。
#
# 改为软偏好后，属性仍会参与打分：条件相同的情况下，防风的冲锋衣依然
# 优先于不防风的薄夹克；但当更合适的搭配出现时，它不会再被一票否决。
# ------------------------------------------------------------------
ATTRIBUTE_HARD_CONSTRAINT = False


def needs_windproof(ta: float, wind_speed: float) -> bool:
    """是否需要强制防风着装（大风且气温仍在防风衣物的适穿范围内）。"""
    return wind_speed >= 5.5 and ta <= ATTRIBUTE_MAX_TA


def needs_waterproof(ta: float, precip_prob: float) -> bool:
    """是否需要强制防水着装（降雨且气温仍在防水衣物的适穿范围内）。"""
    return precip_prob > 40.0 and ta <= ATTRIBUTE_MAX_TA
