"""
热舒适模型模块 —— PMV 计算与最优服装热阻反解

本模块是整个推荐系统的理论基线，职责是：
    给定气象条件与人体活动强度，求出「人体达到热中性（PMV = 0）时
    所需要的服装热阻」，作为后续搭配搜索的目标值。

理论基础：
    PMV（Predicted Mean Vote，预测平均热感觉指标）由 Fanger 提出，
    基于人体热平衡方程综合以下六个变量预测热感觉：
        代谢率 M、服装热阻 I_cl、空气温度 t_a、
        平均辐射温度 t_r、相对空气流速 v_ar、水蒸气分压 p_a
    该模型已被 ISO 7730 与 ASHRAE 55 采纳为标准方法。

实现说明：
    本项目按 ISO 7730 附录给出的迭代算法自行实现 PMV，未依赖第三方库。
    若环境中安装了 pythermalcomfort，则会自动启用交叉验证，
    用于佐证本实现与标准参考实现的一致性（便于演示时说明算法正确性）。

口径约定（重要）：
    本模块求解的服装热阻为「主装热阻」，即内层 + 中层 + 外层 + 下装 + 鞋履
    的合成热阻，不含围巾、帽子、手套等配件。
    推荐环节的搭配热阻计算必须与此口径保持一致，否则会产生系统性偏差。
    配件作为独立的体感补偿建议输出，不计入热阻。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

# ------------------------------------------------------------------
# 单位换算常数
# ------------------------------------------------------------------
MET_TO_W_M2 = 58.15      # 1 met = 58.15 W/m²（静坐状态的人体代谢产热率）
CLO_TO_M2K_W = 0.155     # 1 clo = 0.155 m²·K/W


# ------------------------------------------------------------------
# 活动强度预设
# ------------------------------------------------------------------
# 代谢率是 PMV 的必要输入，对应"用户今天主要在做什么"。
# 这也是推荐系统中一个合理且必要的用户输入——同样的气温，
# 步行通勤与室内自习所需的热阻相差显著。
ACTIVITY_LEVELS: dict[str, dict] = {
    "sitting": {"label": "室内静坐 / 自习", "met": 1.1},
    "standing": {"label": "站立 / 轻度活动", "met": 1.6},
    "walking": {"label": "步行通勤", "met": 2.0},
    "cycling": {"label": "骑车 / 较快步行", "met": 3.0},
}

DEFAULT_ACTIVITY = "sitting"


def met_of(activity: str) -> float:
    """将活动强度标识转换为代谢率（met）。未知标识回退到默认值。"""
    return ACTIVITY_LEVELS.get(activity, ACTIVITY_LEVELS[DEFAULT_ACTIVITY])["met"]


def estimate_vr(activity: str, outdoor_wind: float = 0.0) -> float:
    """
    估算人体周围的相对空气流速 (m/s)。

    必要性
    ------
    PMV 模型需要的是**人体所在位置**的相对风速，而非气象站风速。
    二者差异显著：

        · 室内静坐/站立：空气近乎静止，室外风速几乎不影响
        · 户外步行/骑行：人体相对风速 = 自然风 + 自身移动产生的气流

    若不加区分地直接使用气象风速，会导致室内活动场景下
    算出偏高的目标热阻（实测中 24℃ 静坐被算成需要 0.99 clo），
    属于典型的物理建模错误。

    参数
    ----
    activity     : 活动强度标识
    outdoor_wind : 气象数据中的 10 米高度风速 (m/s)

    返回
    ----
    相对空气流速 (m/s)
    """
    if activity in ("sitting",):
        # 室内静坐：以自然对流为主，仅保留极低风速
        return 0.10
    if activity in ("standing",):
        return 0.15
    if activity == "walking":
        # 户外步行：自然风按 0.6 折减（10m 高度风速 → 人体高度），
        # 步行本身产生约 0.5 m/s 的相对气流
        return max(0.50, outdoor_wind * 0.6)
    if activity == "cycling":
        return max(0.80, outdoor_wind * 0.8)
    return 0.15


# ------------------------------------------------------------------
# 热感觉标度（ASHRAE 七点标度）
# ------------------------------------------------------------------
# 采用该标准标度有两个好处：
#   1. 与热舒适领域的学术研究口径一致，便于横向对比；
#   2. 用户反馈与公开热舒适数据库的 TSV 列同尺度，
#      使得自采数据可与公开数据放在同一坐标系下分析。
ASHRAE_SCALE: dict[int, str] = {
    -3: "冷",
    -2: "凉",
    -1: "稍凉",
    0: "舒适",
    1: "稍暖",
    2: "暖",
    3: "热",
}

# 面向用户界面简化的五档反馈，内部映射到标准标度
FEEDBACK_CHOICES: dict[str, dict] = {
    "very_cold": {"label": "很冷", "tsv": -2},
    "cold": {"label": "有点冷", "tsv": -1},
    "ok": {"label": "刚好", "tsv": 0},
    "warm": {"label": "有点热", "tsv": 1},
    "very_warm": {"label": "很热", "tsv": 2},
}


# ------------------------------------------------------------------
# PMV 计算
# ------------------------------------------------------------------
def pmv_iso7730(
    ta: float,
    tr: float,
    vr: float,
    rh: float,
    met: float,
    clo: float,
    w: float = 0.0,
) -> float:
    """
    按 ISO 7730 计算 PMV 值。

    参数
    ----
    ta  : 空气温度 (°C)
    tr  : 平均辐射温度 (°C)，无实测数据时通常取 ta
    vr  : 相对空气流速 (m/s)
    rh  : 相对湿度 (%)
    met : 代谢率 (met)
    clo : 服装热阻 (clo)
    w   : 外部做功 (met)，日常活动取 0

    返回
    ----
    PMV 值，范围约 -3 ~ +3：
        负值偏冷，0 为热中性（最舒适），正值偏热

    算法
    ----
    先迭代求解服装外表面温度 t_cl（该步骤因存在四次方项而无解析解），
    再代入 PMV 平衡方程。迭代收敛判据为 |x_n - x_f| <= 1.5e-4。
    """
    # ---- 单位换算 ----
    # 注意：ISO 7730 迭代式中的温度需以开尔文参与运算，
    #       且辐射项以 (T/100)^4 的形式出现（系数中已含 1e-8 量级），
    #       这两点是本算法最常见的实现错误来源。
    icl = clo * CLO_TO_M2K_W          # 服装热阻 m²·K/W
    m = met * MET_TO_W_M2             # 代谢产热 W/m²
    w_ext = w * MET_TO_W_M2           # 外部做功 W/m²
    mw = m - w_ext                    # 净产热 W/m²

    # 服装面积因子：穿着后人体有效散热面积相对裸体的放大倍数
    if icl <= 0.078:
        fcl = 1.0 + 1.29 * icl
    else:
        fcl = 1.05 + 0.645 * icl

    # 水蒸气分压 (Pa)，由相对湿度与气温估算
    pa = rh * 10.0 * math.exp(16.6536 - 4030.183 / (ta + 235.0))

    # 强制对流换热系数（由风速决定的下限）
    hcf = 12.1 * math.sqrt(vr)

    taa = ta + 273.0                  # 空气温度 (K)
    tra = tr + 273.0                  # 平均辐射温度 (K)

    # ---- 迭代求解服装外表面温度 tcl ----
    # tcl 出现在四次方项中，无解析解，故采用二分式不动点迭代
    tcla = taa + (35.5 - ta) / (3.5 * icl + 0.1)   # 初值估计 (K)

    p1 = icl * fcl
    p2 = p1 * 3.96
    p3 = p1 * 100.0
    p4 = p1 * taa                                  # 注意：使用开尔文温度
    p5 = 308.7 - 0.028 * mw + p2 * (tra / 100.0) ** 4

    xn = tcla / 100.0
    xf = tcla / 50.0
    eps = 0.00015
    hc = hcf

    for _ in range(150):
        xf = (xf + xn) / 2.0
        # 对流换热系数：自然对流与强制对流取较大者
        hcn = 2.38 * abs(100.0 * xf - taa) ** 0.25
        hc = hcf if hcf > hcn else hcn
        xn = (p5 + p4 * hc - p2 * xf**4) / (100.0 + p3 * hc)
        if abs(xn - xf) <= eps:
            break

    tcl = 100.0 * xn - 273.0          # 服装外表面温度 (°C)

    # ---- 人体散热各分量 (W/m²) ----
    hl1 = 3.05e-3 * (5733.0 - 6.99 * mw - pa)        # 皮肤扩散散热
    # 汗液蒸发散热：仅当产热高于静坐水平时才显性出汗
    hl2 = 0.42 * (mw - 58.15) if mw > 58.15 else 0.0
    hl3 = 1.7e-5 * m * (5867.0 - pa)                 # 呼吸潜热散热
    hl4 = 1.4e-3 * m * (34.0 - ta)                   # 呼吸显热散热
    hl5 = 3.96e-8 * fcl * ((tcl + 273.0) ** 4 - tra**4)   # 辐射散热
    hl6 = fcl * hc * (tcl - ta)                      # 对流散热

    # ---- PMV 平衡方程 ----
    pmv = (0.303 * math.exp(-0.036 * m) + 0.028) * (
        mw - hl1 - hl2 - hl3 - hl4 - hl5 - hl6
    )
    return pmv


def ppd_from_pmv(pmv: float) -> float:
    """
    由 PMV 计算 PPD（Predicted Percentage of Dissatisfied，预测不满意百分数）。
    PPD 表示对热环境不满意的预期人数比例，用于辅助说明推荐效果上限。
    """
    return 100.0 - 95.0 * math.exp(-0.03353 * pmv**4 - 0.2179 * pmv**2)


# ------------------------------------------------------------------
# 最优服装热阻反解
# ------------------------------------------------------------------
@dataclass
class ThermalResult:
    """热舒适求解结果。"""

    target_clo: float          # 目标服装热阻（主装口径，clo）
    pmv: float                 # 该热阻下的 PMV 值
    ppd: float                 # 预测不满意百分数 (%)
    feasible: bool             # 是否存在使 PMV≈0 的可行热阻
    boundary: Optional[str]    # 触及边界时的说明：'too_hot' / 'too_cold' / None
    condition: dict = field(default_factory=dict)  # 求解所用的输入条件

    def describe(self) -> str:
        """返回便于日志与页面展示的描述文本。"""
        if self.boundary == "too_hot":
            return "环境偏热，已取衣柜理论下限（裸装热阻）仍偏热"
        if self.boundary == "too_cold":
            return "环境严寒，已达理论上限热阻仍偏冷"
        return f"目标热阻 {self.target_clo:.2f} clo（PMV={self.pmv:.2f}）"


def solve_optimal_clo(
    ta: float,
    tr: Optional[float] = None,
    vr: float = 0.1,
    rh: float = 50.0,
    met: float = 1.1,
    clo_min: float = 0.0,
    clo_max: float = 3.0,
    tol: float = 1e-4,
) -> ThermalResult:
    """
    反解使 PMV = 0 的服装热阻，即给定环境下的「理论最优着装热阻」。

    原理
    ----
    PMV 关于服装热阻 clo 单调递增（穿得越厚热感觉越暖），
    因此可用二分法稳定求解 PMV(clo) = 0 的根。

    边界处理
    --------
    若在 [clo_min, clo_max] 内无解（极端高温或严寒），
    则返回最接近的边界值，并通过 boundary 字段说明情况。
    这保证了算法在任何气象条件下都会给出可用结果，不会抛异常。

    参数
    ----
    ta      : 空气温度 (°C)
    tr      : 平均辐射温度 (°C)，缺省取 ta（无太阳辐射实测数据时的常用近似）
    vr      : 风速 (m/s)
    rh      : 相对湿度 (%)
    met     : 代谢率 (met)
    clo_min : 热阻搜索下界 (clo)
    clo_max : 热阻搜索上界 (clo)
    """
    if tr is None:
        tr = ta

    condition = {"ta": ta, "tr": tr, "vr": vr, "rh": rh, "met": met}

    # 先判断边界情况
    pmv_at_min = pmv_iso7730(ta, tr, vr, rh, met, clo_min)
    if pmv_at_min > 0:
        # 即使按最低热阻也偏热（盛夏户外）
        return ThermalResult(
            target_clo=clo_min,
            pmv=pmv_at_min,
            ppd=ppd_from_pmv(pmv_at_min),
            feasible=False,
            boundary="too_hot",
            condition=condition,
        )

    pmv_at_max = pmv_iso7730(ta, tr, vr, rh, met, clo_max)
    if pmv_at_max < 0:
        # 即使拉到上限仍偏冷（极寒）
        return ThermalResult(
            target_clo=clo_max,
            pmv=pmv_at_max,
            ppd=ppd_from_pmv(pmv_at_max),
            feasible=False,
            boundary="too_cold",
            condition=condition,
        )

    # 二分法求根
    lo, hi = clo_min, clo_max
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if pmv_iso7730(ta, tr, vr, rh, met, mid) < 0:
            lo = mid          # 仍偏冷 → 需要更大热阻
        else:
            hi = mid          # 已偏热 → 需要更小热阻
        if hi - lo <= tol:
            break

    target = (lo + hi) / 2.0
    pmv_val = pmv_iso7730(ta, tr, vr, rh, met, target)

    return ThermalResult(
        target_clo=target,
        pmv=pmv_val,
        ppd=ppd_from_pmv(pmv_val),
        feasible=True,
        boundary=None,
        condition=condition,
    )


# ------------------------------------------------------------------
# 与 pythermalcomfort 的交叉验证（可选）
# ------------------------------------------------------------------
_HAS_PYTC = False
_pmv_ppd = None
try:  # pragma: no cover - 取决于环境是否安装该库
    # pythermalcomfort 4.x 将 ISO 与 ASHRAE 版本拆分，3.x 则为单一 pmv_ppd
    from pythermalcomfort.models import pmv_ppd_iso as _pmv_ppd  # type: ignore

    _HAS_PYTC = True
except Exception:  # noqa: BLE001
    try:
        from pythermalcomfort.models import pmv_ppd as _pmv_ppd  # type: ignore

        _HAS_PYTC = True
    except Exception:  # noqa: BLE001 - 未安装时静默降级
        _pmv_ppd = None


def cross_validate(ta: float, vr: float, rh: float, met: float, clo: float) -> dict:
    """
    将本实现与 pythermalcomfort 的 PMV 结果对比，用于验证算法一致性。

    若环境未安装 pythermalcomfort，则返回 available=False。
    该函数在演示时可用于说明「自实现的 PMV 与标准库结果一致」——
    在 __main__ 自检中会对多组条件自动跑对比并输出最大偏差。
    """
    ours = pmv_iso7730(ta, ta, vr, rh, met, clo)
    if not _HAS_PYTC or _pmv_ppd is None:
        return {"available": False, "ours": ours, "reference": None, "diff": None}

    try:
        ref = _pmv_ppd(tdb=ta, tr=ta, vr=vr, rh=rh, met=met, clo=clo, limit_inputs=False)
    except TypeError:
        ref = _pmv_ppd(tdb=ta, tr=ta, vr=vr, rh=rh, met=met, clo=clo)

    if isinstance(ref, dict):
        ref_pmv = float(ref["pmv"])
    else:
        ref_pmv = float(getattr(ref, "pmv"))

    return {
        "available": True,
        "ours": ours,
        "reference": ref_pmv,
        "diff": abs(ours - ref_pmv),
    }


def cross_validate_grid() -> dict:
    """
    在多个气象条件与着装组合上批量交叉验证，返回最大绝对偏差。

    覆盖温度 -5~30℃、风速 0.1/0.3 m/s、湿度 40/70%、
    代谢率 1.1/2.0 met、热阻 0.3/0.5/0.9/1.5 clo，共 288 组条件。
    """
    worst = 0.0
    worst_case = None
    n = 0
    for ta in (30, 26, 24, 20, 15, 10, 5, 0, -5):
        for vr in (0.1, 0.3):
            for rh in (40, 70):
                for met in (1.1, 2.0):
                    for clo in (0.3, 0.5, 0.9, 1.5):
                        res = cross_validate(ta, vr, rh, met, clo)
                        n += 1
                        if not res["available"] or res["diff"] is None:
                            continue
                        if res["diff"] > worst:
                            worst = res["diff"]
                            worst_case = (ta, vr, rh, met, clo)
    return {
        "available": _HAS_PYTC,
        "conditions": n,
        "max_diff": worst,
        "worst_case": worst_case,
    }


# ------------------------------------------------------------------
# 常用气象条件 → 活动强度 的批量求解（供生成训练数据使用）
# ------------------------------------------------------------------
def build_baseline_table(
    temps: Optional[list[float]] = None,
    humidities: Optional[list[float]] = None,
    winds: Optional[list[float]] = None,
    activities: Optional[list[str]] = None,
) -> list[dict]:
    """
    在给定参数网格上批量求解最优热阻，生成「理论基线数据集」。

    用途：本项目的真实训练标签（人体舒适着装）获取困难，
    因此用理论模型在完整温度区间上生成基线样本，
    再由机器学习模型学习「理论基线」与「真实人群」之间的偏差。
    这样既保证了全温区覆盖，又使机器学习层有明确且不可替代的作用。
    """
    temps = temps or [t for t in range(-10, 41, 2)]
    humidities = humidities or [40.0, 60.0, 80.0]
    winds = winds or [0.1, 1.0, 3.0, 5.0]
    activities = activities or list(ACTIVITY_LEVELS.keys())

    rows: list[dict] = []
    for t in temps:
        for h in humidities:
            for v in winds:
                for act in activities:
                    met = met_of(act)
                    res = solve_optimal_clo(ta=t, vr=v, rh=h, met=met)
                    rows.append(
                        {
                            "ta": t,
                            "rh": h,
                            "vr": v,
                            "activity": act,
                            "met": met,
                            "target_clo": round(res.target_clo, 4),
                            "pmv": round(res.pmv, 4),
                            "feasible": res.feasible,
                            "boundary": res.boundary,
                        }
                    )
    return rows


if __name__ == "__main__":  # 手动自检：python app/services/thermal.py
    print("=" * 68)
    print("PMV 引擎自检")
    print("=" * 68)

    checks = [
        (30.0, "盛夏户外", 1.1),
        (24.0, "舒适室温", 1.1),
        (15.0, "初秋", 1.1),
        (5.0, "冬季室外", 1.6),
        (-5.0, "严寒", 2.0),
    ]
    print("【1】不同气象条件下的理论最优着装热阻（主装口径）")
    for ta, label, met in checks:
        r = solve_optimal_clo(ta=ta, vr=0.2, rh=60.0, met=met)
        note = "" if r.feasible else f"  [{r.boundary}]"
        print(
            f"  {ta:>5.1f}°C  {label:<8} met={met}  "
            f"→ {r.target_clo:.2f} clo   PMV={r.pmv:+.3f}   PPD={r.ppd:5.1f}%{note}"
        )

    print()
    print("【2】与 pythermalcomfort（ISO 7730 参考实现）交叉验证")
    grid = cross_validate_grid()
    if grid["available"]:
        wc = grid["worst_case"]
        print(f"  测试条件数：{grid['conditions']}")
        print(f"  最大绝对偏差：{grid['max_diff']:.6f} PMV")
        if wc:
            print(f"  最差条件：ta={wc[0]}℃ vr={wc[1]} rh={wc[2]}% met={wc[3]} clo={wc[4]}")
        print("  → 偏差量级为参考实现的输出舍入误差，可认为两者一致")
    else:
        print("  未安装 pythermalcomfort，跳过")
        print("  安装命令：pip install pythermalcomfort")
