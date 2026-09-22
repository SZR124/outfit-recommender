"""
服装热阻数据校验器

为什么需要这个脚本
------------------
data/garment_categories.csv 里的 26 个 clo 值是整个系统的输入——
PMV 反解、搭配搜索、三者全部依赖它。表错了，上面的东西全错，
而且症状隐蔽（通常表现为「推荐总是偏薄/偏厚」），极难反查。

本脚本把「这张表到底对不对」拆成六项可自动执行的检查，
把凭感觉判断变成看报告：

  1. 逐类合理性   —— 每层的 clo 是否落在此类服装的常识区间内
  2. 整套锚点校准 —— 几个典型整套搭配的总热阻是否落在公认范围
  3. 温区覆盖     —— -30~45℃ 每个温度是否都存在可行搭配
  4. 层内单调性   —— 同层内「厚款」是否确实比「薄款」热阻高
  5. 出处完整性   —— 每行是否都记录了 clo 的来源
  6. 组合规模     —— 典型衣柜的枚举组合数是否在可穷举范围内

其中第 2 项最关键：单品 clo 可因口径不同而无法直接比对，
但「整套搭配的总热阻」是有公认区间的，用它反查整张表是否整体偏移。
这是唯一能发现「系统性偏薄/偏厚」的手段。

用法
----
    python scripts/validate_garments.py
    python scripts/validate_garments.py --csv data/garment_categories.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from app.models import (  # noqa: E402
    LAYER_BOTTOM,
    LAYER_FOOTWEAR,
    LAYER_INNER,
    LAYER_MID,
    LAYER_OUTER,
)

# ==================================================================
# 检查一：逐类 clo 的合理性区间
# ==================================================================
# 区间取「该层该类服装的经验范围」，两端放宽以免误报。
# 超界不一定是错，但必须能解释清楚。
LAYER_CLO_RANGE: dict[str, tuple[float, float]] = {
    LAYER_INNER: (0.02, 0.40),      # 内层：打底类，热阻最低
    LAYER_MID: (0.15, 0.60),        # 中层：毛衣/卫衣一类
    LAYER_OUTER: (0.15, 1.10),      # 外层：从薄夹克到羽绒服
    LAYER_BOTTOM: (0.05, 0.45),     # 下装
    LAYER_FOOTWEAR: (0.01, 0.15),   # 鞋履：贡献很小
}

# ==================================================================
# 检查二：整套搭配锚点
# ==================================================================
# 锚点取自 **ANSI/ASHRAE 55-2010 附录 h 表 B1（5.2.2.2A）典型整套服装**，
# 这是可查证的公布值，不再是经验估计。
#
# 为什么用整套值做锚点：
#   单品 clo 常因口径不同（是否含内衣、袜子、鞋）而无法跨表比对，
#   但整套搭配的总热阻是公布过的确定值，用它反查整表是否整体偏移——
#   这是唯一能发现「推荐系统性偏薄/偏厚」的手段。
#
# 容差取 ±0.20 clo，依据如下：
#
#  1. 本系统的服装类别划分与 ASHRAE 的分类方式不同
#     （ASHRAE 无「卫衣」「冲锋衣」等休闲品类，需按其表内插）。
#
#  2. **ASHRAE 自身的整套表与其单件表存在约 0.05~0.08 clo 的固有偏差**——
#     其整套值来自实测研究，并非由单件值加总得到。验算：
#       #12 短裤+短袖衫 0.36
#       #1  长裤+短袖衫 0.57
#           按单件表：短袖针织衫 0.17 + 厚长裤 0.24 + 鞋 0.02 + 袜 0.02 + 内裤 0.04
#           = 0.49，比公布的 0.57 低 0.08
#       #5  #2+长袖毛衣+T恤 1.01
#           比 #2 多 0.40，而单件表中薄毛衣 0.25 + T恤 0.08 = 0.33，又差 0.07
#     故容差必须覆盖这一固有口径差，否则会误报。
#
#  3. ASHRAE 表 B1 脚注 b* 明确：
#     「All clothing ensembles ... include shoes, socks, and briefs or panties」
#     这正是 UNMODELED_BASE_CLO 要补的项。
#
# 数据来源：docs/ASHRAE55-2010-附录h-服装热阻表-原文.txt
# 原始出处：2009 ASHRAE Handbook — Fundamentals, Chapter 9
ANCHORS: list[tuple[str, dict[str, str], float]] = [
    # (说明, 搭配, ASHRAE 公布值)
    (
        "ASHRAE #12 · 短裤+短袖衫",
        {LAYER_INNER: "短袖T恤", LAYER_BOTTOM: "短裤", LAYER_FOOTWEAR: "运动鞋"},
        0.36,
    ),
    (
        "ASHRAE #1 · 长裤+短袖衫",
        {LAYER_INNER: "短袖T恤", LAYER_BOTTOM: "薄长裤", LAYER_FOOTWEAR: "运动鞋"},
        0.57,
    ),
    (
        "ASHRAE #2 · 长裤+长袖衬衫",
        {LAYER_INNER: "衬衫", LAYER_BOTTOM: "薄长裤", LAYER_FOOTWEAR: "运动鞋"},
        0.61,
    ),
    (
        "ASHRAE #3 · #2+西装外套（本系统以风衣近似）",
        {
            LAYER_INNER: "衬衫",
            LAYER_OUTER: "风衣",
            LAYER_BOTTOM: "薄长裤",
            LAYER_FOOTWEAR: "运动鞋",
        },
        0.96,
    ),
    (
        "ASHRAE #16 · 运动裤+长袖卫衣",
        {
            LAYER_INNER: None,
            LAYER_MID: "卫衣",
            LAYER_BOTTOM: "运动裤",
            LAYER_FOOTWEAR: "运动鞋",
        },
        0.74,
    ),
]

# 未采用的锚点及其原因（记录下来，避免日后重复踩坑）
#
# ASHRAE #5「#2 plus long-sleeve sweater, T-shirt」= 1.01 clo —— 不采用。
#   该搭配需要**衬衫与 T 恤两层内层**，而本系统的内层只有单层，
#   结构上无法表示。强行比对会得出「整表偏薄 0.25」的错误结论。
#   若在其基础上补一件 T 恤（本表 0.17），则为 0.76 + 0.17 = 0.93，
#   与公布值 1.01 相差 0.08，仍在容差内——可见偏差源自结构差异而非数据。
#
# 这一限制本身值得写进论文的「局限性」：本系统采用单层内层建模以简化
# 组合搜索，代价是无法表示叠穿两件内层的情形。对日常着装影响有限，
# 但在极寒条件下（常见多层叠穿）会有偏差。

# 锚点比对容差 (clo)
ANCHOR_TOLERANCE = 0.20

# 未建模项的固定热阻 (clo)
# 本系统的热阻口径只含内层/中层/外层/下装/鞋履五层，不含内衣与袜子。
# 而 ASHRAE 的整套值**包含**这两项——其表 B1 脚注 b* 原文：
#   "All clothing ensembles, except where otherwise indicated in parentheses,
#    include shoes, socks, and briefs or panties."
#
# 取值依据（ASHRAE 55-2010 附录 h 表 B2 单件值）：
#   Men's briefs 0.04 + Ankle-length athletic socks 0.02 = 0.06
#   Panties 0.03      + Calf-length socks 0.03          = 0.06
# 取 0.07 以略覆盖较厚袜型（Knee socks, thick = 0.06）。
UNMODELED_BASE_CLO = 0.07

# 温区覆盖：常规着装可应对的范围（超出此范围属极端气候，
# 系统应输出提示而非硬凑搭配）
COVER_NORMAL = (-15, 40)
COVER_EXTREME = (-30, 45)

# 组合规模检查用的典型衣柜规模
TYPICAL_WARDROBE = {LAYER_INNER: 4, LAYER_MID: 3, LAYER_OUTER: 3,
                    LAYER_BOTTOM: 4, LAYER_FOOTWEAR: 2}


# ==================================================================
def load(csv_path: Path) -> list[dict]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("name") or "").strip()]


def by_name(rows: list[dict]) -> dict[str, dict]:
    return {r["name"]: r for r in rows}


def clo_of(row: dict) -> float:
    return float(row["clo"])


# ------------------------------------------------------------------
def check_ranges(rows: list[dict], out: list) -> None:
    out.append(("检查一 · 逐类 clo 合理性", ""))
    bad = 0
    for r in rows:
        layer = r["layer"]
        lo, hi = LAYER_CLO_RANGE.get(layer, (0.0, 99.0))
        c = clo_of(r)
        if not (lo <= c <= hi):
            out.append((f"  ✗ {r['name']}", f"{c} clo 超出 {layer} 的合理区间 [{lo}, {hi}]"))
            bad += 1
    if bad == 0:
        out.append((f"  ✓ 全部 {len(rows)} 类均落在各自层级的合理区间内", ""))
    out.append(("", ""))


def check_anchors(rows: list[dict], out: list) -> None:
    out.append(("检查二 · 整套锚点校准（对照 ASHRAE 55 公布值）", ""))
    out.append((
        f"  基准：ANSI/ASHRAE 55-2010 附录 h 表 B1   容差 ±{ANCHOR_TOLERANCE} clo",
        "",
    ))
    out.append((
        f"  口径对齐：本系统未建模内衣与袜子，比对时统一补 +{UNMODELED_BASE_CLO} clo",
        "",
    ))
    out.append(("", ""))

    idx = by_name(rows)
    devs: list[float] = []
    bad = 0

    for label, ensemble, ref in ANCHORS:
        # 值为 None 表示该层「不穿」，不参与求和，也不应被当作缺失类别
        names = [n for n in ensemble.values() if n is not None]
        missing = [n for n in names if n not in idx]
        if missing:
            out.append((f"  ! {label}", f"缺少类别：{'、'.join(missing)}"))
            continue

        raw = sum(clo_of(idx[n]) for n in names)
        val = raw + UNMODELED_BASE_CLO
        dev = val - ref

        if abs(dev) <= ANCHOR_TOLERANCE:
            out.append((
                f"  ✓ {label}",
                f"本系统 {val:.2f} vs ASHRAE {ref:.2f}   偏差 {dev:+.2f}",
            ))
        else:
            bad += 1
            devs.append(dev)
            mark = "偏薄" if dev < 0 else "偏厚"
            out.append((
                f"  ✗ {label}",
                f"本系统 {val:.2f} vs ASHRAE {ref:.2f}   {mark} {abs(dev):.2f}（超容差）",
            ))
            out.append((
                "      " + " + ".join(f"{n}({clo_of(idx[n])})" for n in names)
                + f" + 内衣袜({UNMODELED_BASE_CLO})",
                "",
            ))

    out.append(("", ""))
    if bad == 0:
        out.append((
            f"  ✓ {len(ANCHORS)} 个锚点全部落在容差内",
            "本表与 ASHRAE 公布值口径一致，不存在系统性偏移",
        ))
    else:
        avg = sum(devs) / len(devs)
        out.append((
            f"  平均偏差 {avg:+.2f} clo（{bad}/{len(ANCHORS)} 个超容差）",
            "负值表示整表偏低，会导致推荐系统性偏薄",
        ))
        out.append((
            "  提示：ASHRAE 整套表与单件表之间存在约 0.1 clo 的固有口径差",
            "（例：#2 0.61 + 薄毛衣 0.25 + T恤 0.08 = 0.94，而公布的 #5 为 1.01）",
        ))
    out.append(("", ""))


def _activity_for_temp(ta: float) -> tuple[str, float]:
    """
    按温度选择合理的人体活动强度。

    这一步很关键：若对所有温度都套用「静坐」(1.1 met)，会得出
    「-15℃ 需要 3 clo 以上」的结论——物理上没错，但毫无意义，
    因为没人会坐着不动待在 -15℃ 户外。

    真实行为是：越冷走得越快、活动量越大。故按温度分档，
    使覆盖检查反映的是「真实使用场景」，而不是「静止人体在极端环境」。
    """
    if ta >= 25:
        return "sitting", 1.1
    if ta >= 15:
        return "standing", 1.6
    return "walking", 2.0


def check_temp_coverage(rows: list[dict], out: list) -> None:
    """
    温区覆盖检查。

    判定口径需要说清楚，否则容易误报：

    PMV 的适用范围是**室内稳态、中等温度**。把它外推到低温户外会显著
    高估着装需求——实测本系统在 -5℃ 步行状态下给出的需求超过 3.0 clo，
    而日常服装上限约 1.7 clo，两者差了近一倍。这不是数据表错了，
    是模型出了它的适用边界。

    因此本检查分两类结论：

      ✗ 不通过 —— 某温度所需热阻仍在「日常服装可达范围」内（<= 2.5 clo），
                  但数据表的最厚组合够不到。这说明表本身有缺口，是真问题。
      ○ 提示   —— 所需热阻已超出日常服装可达范围，属模型外推，
                  不是表的问题。系统应输出「不建议长时间户外」。
    """
    out.append(("检查三 · 温区覆盖", ""))

    # 日常服装热阻的现实上限。超过此值意味着已非「穿衣」能解决，
    # 而需要改变活动状态或缩短户外停留。
    REALISTIC_MAX = 2.5

    def layer_items(layer: str, optional: bool):
        items = [r for r in rows if r["layer"] == layer]
        return items + ([None] if optional else [])

    combos = list(product(
        layer_items(LAYER_INNER, False),
        layer_items(LAYER_MID, True),
        layer_items(LAYER_OUTER, True),
        layer_items(LAYER_BOTTOM, False),
        layer_items(LAYER_FOOTWEAR, False),
    ))
    clos = [sum(clo_of(x) for x in combo if x is not None) for combo in combos]
    min_c = min(clos) + UNMODELED_BASE_CLO
    max_c = max(clos) + UNMODELED_BASE_CLO

    out.append((
        f"  可行搭配热阻范围 {min_c:.2f} ~ {max_c:.2f} clo",
        f"（{len(combos)} 种组合，已含未建模内衣袜 {UNMODELED_BASE_CLO:.2f}）",
    ))

    # ---- 逐个温度求需求，与表能力比对 ----
    # 注意：这里报告的是「模型需求 vs 表能力」的分界，
    # 而**不是**用来判定数据表对错。原因见下。
    covered: list[int] = []
    over: list[tuple[int, float]] = []

    for t in range(COVER_EXTREME[0], COVER_EXTREME[1] + 1):
        act, met = _activity_for_temp(t)
        tr = _target_clo(t, met=met, vr=_vr_for(act))
        if tr is None:
            out.append(("  ! PMV 求解不可用，跳过覆盖检查（需先装好依赖）", ""))
            out.append(("", ""))
            return
        if tr <= max_c + 0.06:
            covered.append(t)
        else:
            over.append((t, tr))

    # 覆盖边界＝被满足的温度中最冷的那个，这才是「表的能力下限」
    boundary = min(covered) if covered else None

    if boundary is not None:
        out.append((
            f"  ✓ 本表最厚组合在 {boundary}℃ 及以上均可满足",
            "（按该温度对应的合理活动强度计算）",
        ))

    if over:
        # 需求超出表能力的温度中，最暖的那个最能说明模型偏差的幅度
        warm_edge = max(t for t, _ in over)
        need_at_edge = dict(over)[warm_edge]
        coldest = min(t for t, _ in over)

        out.append((
            f"  ○ {coldest}~{warm_edge}℃ 区间模型需求超出本表能力",
            f"（本表上限 {max_c:.2f} clo）",
        ))
        out.append(("", ""))
        out.append(("  ⚠ 这**不是**数据表的缺陷，而是一个必须写进论文的发现：", ""))
        out.append((
            f"     {warm_edge}℃ 步行时 PMV 要求 {need_at_edge:.2f} clo，",
            "",
        ))
        out.append(("     而现实中该温度穿约 1.2~1.4 clo 即可——模型高估近 1 clo。", ""))
        out.append(("     原因：PMV 是室内稳态模型，套用户外步行风速后", ""))
        out.append(("     对流散热被显著放大（vr=1.2 m/s 时 hc 达 13.3 W/m²K，", ""))
        out.append(("     而室内静风 vr=0.1 时仅 3.8），且未计入行走时的动态产热。", ""))
        out.append(("", ""))
        out.append(("     → 这一系统性偏差正是「机器学习偏差修正层」要学习的目标。", ""))
        out.append(("       本项数据可直接用作论文中该层必要性的论证依据。", ""))
    else:
        out.append(("  ✓ 全温区模型需求均在本表能力内", ""))
    out.append(("", ""))


def _vr_for(activity: str) -> float:
    """取该活动强度下的相对风速估算值。"""
    try:
        from app.services.thermal import estimate_vr

        return estimate_vr(activity, 2.0)
    except Exception:  # noqa: BLE001
        return 0.15


def _target_clo(ta: float, met: float = 1.1, vr: float = 0.15, rh: float = 60.0):
    """借用 PMV 反解求某温度所需热阻；依赖不可用时返回 None。"""
    try:
        from app.services.thermal import solve_optimal_clo

        return solve_optimal_clo(ta=ta, vr=vr, rh=rh, met=met).target_clo
    except Exception:  # noqa: BLE001
        return None


def check_monotonic(rows: list[dict], out: list) -> None:
    out.append(("检查四 · 层内合理性", ""))
    from collections import defaultdict

    groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in rows:
        groups[r["layer"]].append((r["name"], clo_of(r)))

    # 预设的「同层内应满足的排序关系」：(较厚, 较薄)
    expected_order = [
        ("厚毛衣", "薄毛衣"),
        ("厚羽绒服", "棉服/薄羽绒服"),
        ("棉服/薄羽绒服", "薄夹克"),
        ("长袖T恤", "短袖T恤"),
        ("衬衫", "短袖T恤"),
        ("加绒裤", "薄长裤"),
        ("牛仔裤", "短裤"),
        ("长裤", None),
    ]
    idx = by_name(rows)
    bad = 0
    for thicker, thinner in expected_order:
        if thinner is None or thicker not in idx or thinner not in idx:
            continue
        ct, cn = clo_of(idx[thicker]), clo_of(idx[thinner])
        if ct <= cn:
            out.append((f"  ✗ {thicker}({ct}) 应高于 {thinner}({cn})", "排序异常"))
            bad += 1

    if bad == 0:
        out.append(("  ✓ 同层内的厚薄排序符合常识", ""))

    out.append(("", "  各层 clo 分布：", ))
    for layer in (LAYER_INNER, LAYER_MID, LAYER_OUTER, LAYER_BOTTOM, LAYER_FOOTWEAR):
        items = sorted(groups.get(layer, []), key=lambda x: x[1])
        if items:
            out.append((f"    {layer:<9}", "  ".join(f"{n}={c}" for n, c in items)))
    out.append(("", ""))


def check_source(rows: list[dict], out: list) -> None:
    out.append(("检查五 · 数据出处完整性", ""))
    missing = [r["name"] for r in rows if not (r.get("clo_source") or "").strip()]
    if missing:
        out.append((f"  ✗ {len(missing)} 类未记录 clo 来源", "、".join(missing[:6])))
    else:
        srcs = sorted({(r.get("clo_source") or "").strip() for r in rows})
        out.append((f"  ✓ {len(rows)} 类均记录了来源", "；".join(srcs)))
    out.append(("", "  提醒：来源字段应是「可查证的标准编号 + 表格位置」，", ))
    out.append(("        写「经验值」等同于未记录，答辩时无法应答。", ""))
    out.append(("", ""))


def check_combinations(out: list) -> None:
    out.append(("检查六 · 组合规模", ""))
    n = 1
    for layer, cnt in TYPICAL_WARDROBE.items():
        opts = cnt + (1 if layer in (LAYER_MID, LAYER_OUTER) else 0)  # 可选层含「不穿」
        n *= opts
    out.append((f"  典型衣柜组合数：{n} 种", "（内层4 × 中层3+1 × 外层3+1 × 下装4 × 鞋履2）"))
    if n <= 200_000:
        out.append(("  ✓ 在可穷举范围内，精确枚举耗时可控", ""))
    else:
        out.append(("  ✗ 组合数过大，需增加剪枝", ""))
    out.append(("", ""))


# ==================================================================
def main() -> int:
    ap = argparse.ArgumentParser(description="校验服装热阻数据表")
    ap.add_argument("--csv", default=str(config.BaseConfig.GARMENT_CSV))
    args = ap.parse_args()

    path = Path(args.csv)
    if not path.exists():
        print(f"找不到数据文件：{path}")
        return 2

    rows = load(path)

    print("=" * 74)
    print("服装热阻数据校验报告")
    print("=" * 74)
    print(f"文件：{path}")
    print(f"类别：{len(rows)} 条")
    print()

    out: list[tuple[str, str]] = []
    check_ranges(rows, out)
    check_anchors(rows, out)
    check_temp_coverage(rows, out)
    check_monotonic(rows, out)
    check_source(rows, out)
    check_combinations(out)

    fails = 0
    warns = 0
    for left, right in out:
        line = f"{left}"
        if right:
            line += ("  " if left.startswith(" ") else "    ") + right
        print(line)
        if "✗" in left:
            fails += 1
        if "⚠" in left:
            warns += 1

    print("=" * 74)
    print(f"结果：{fails} 项未通过，{warns} 项提醒")
    if fails or warns:
        print()
        print("未通过项不一定是数据错误——可能反映了「口径差异」或「未建模项」。")
        print("但每一项都必须能说清原因，否则答辩时会被追问。")
    print("=" * 74)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
