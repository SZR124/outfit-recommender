"""
预置衣柜充分性与完整性检查

两件事
------
1. **完整性**：访客预置衣柜（guest.DEFAULT_WARDROBE）是否覆盖了
   data/garment_categories.csv 中的全部类别。缺类别会直接导致
   约束放宽频繁触发，属于功能性缺陷而非小事。
2. **充分性**：扫描全年典型天气，统计约束放宽的触发频率，
   并列出仍有放宽的工况，判断是否属于合理设计。

要点：目标热阻必须取**完整流水线**的结果，即
    PMV 反解基线 → 机器学习修正（含升温方向限幅）→ 个性化修正
若直接使用 PMV 基线，低温端会严重偏高
（12℃ 要 2.96 clo，超过 ASHRAE 表 B2 最高成套着装 1.85 clo），
使「衣柜不够用」的结论完全失真。ML 修正层正是为消除该偏差而设。

用法：
    python scripts/analyze_wardrobe.py
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import session_scope  # noqa: E402
from app.models import GarmentCategory  # noqa: E402
from app.services.correction import get_corrector  # noqa: E402
from app.services.guest import DEFAULT_WARDROBE, VirtualCategory, VirtualItem  # noqa: E402
from app.services.guest import default_wardrobe  # noqa: E402
from app.services.matcher import build_context, enumerate_outfits  # noqa: E402
from app.services.pipeline import ML_MAX_INCREASE  # noqa: E402
from app.services.thermal import estimate_vr, met_of, solve_optimal_clo  # noqa: E402

# 全年典型工况：气温 × 天气（晴 / 大风 / 降雨）
TEMPS = list(range(-10, 41, 2))
WEATHERS = [
    ("晴", 1.5, 0.0),
    ("大风", 8.0, 0.0),
    ("降雨", 3.0, 80.0),
]
ACTIVITY = "sitting"


def target_clo(ta: float, wind: float, precip: float) -> float:
    """复现 pipeline.build_recommendation 的目标热阻计算（个性化修正为 0）。"""
    met = met_of(ACTIVITY)
    vr = estimate_vr(ACTIVITY, wind)
    baseline = solve_optimal_clo(ta=ta, vr=vr, rh=60.0, met=met).target_clo
    ml = get_corrector().correct(ta=ta, rh=60.0, vel=vr, met=met,
                                pmv_baseline=baseline, tr=ta, t_out=ta)
    ml_raw = ml if ml is not None else baseline
    return min(ml_raw, baseline + ML_MAX_INCREASE)


def analyse(label: str, items: list, show_details: bool = False) -> dict:
    counter: Counter = Counter()
    details = []
    for ta in TEMPS:
        for wname, wind, precip in WEATHERS:
            tgt = target_clo(float(ta), wind, precip)
            ctx = build_context(ta=float(ta), wind_speed=wind, precip_prob=precip)
            m = enumerate_outfits(items, tgt, ctx, top_n=3)
            counter[(m.relaxation_level, wname)] += 1
            if m.relaxation_level > 0:
                best = m.candidates[0].total_clo if m.candidates else None
                details.append((ta, wname, tgt, m.relaxation_level, best))

    total = sum(counter.values())
    by_level: Counter = Counter()
    for (lvl, _), n in counter.items():
        by_level[lvl] += n
    relaxed = sum(v for k, v in by_level.items() if k > 0)

    print(f"\n{'=' * 74}")
    print(f"{label}   共 {len(items)} 件衣物，测试 {total} 组工况")
    print("=" * 74)
    for lvl in sorted(by_level):
        tag = "未放宽" if lvl == 0 else f"放宽 {lvl} 级"
        n = by_level[lvl]
        print(f"  {tag:<9} {n:>4} 组 {n / total * 100:>5.1f}%  "
              + "█" * int(n / total * 46))
    print(f"  → 需要放宽的工况占比 {relaxed / total * 100:.1f}%")
    for wname, _, _ in WEATHERS:
        tot = sum(counter[(lvl, wname)] for lvl in by_level)
        rel = sum(counter[(lvl, wname)] for lvl in by_level if lvl > 0)
        print(f"    {wname:<4} 需放宽 {rel:>2}/{tot} = {rel / tot * 100:>5.1f}%")

    if show_details and details:
        print(f"\n  仍有放宽的工况（共 {len(details)} 组，按气温排序取前 16）：")
        print(f"    {'气温':>5} {'天气':<5} {'目标clo':>8} {'级别':>4} {'实际clo':>8}")
        for ta, w, tgt, lvl, got in sorted(details)[:16]:
            g = f"{got:.2f}" if got is not None else "—"
            print(f"    {ta:>5} {w:<5} {tgt:>8.2f} {lvl:>4} {g:>8}")

    # 供 gen_thesis_figures.py 出图
    return {
        "衣柜": label,
        "件数": len(items),
        "工况数": total,
        "未放宽占比": round(by_level.get(0, 0) / total, 4) if total else 0,
        "需放宽占比": round(relaxed / total, 4) if total else 0,
        "放宽至2级占比": round(by_level.get(2, 0) / total, 4) if total else 0,
    }


def completeness() -> int:
    """校验预置衣柜是否覆盖服装字典全部类别。"""
    csv_path = ROOT / "data" / "garment_categories.csv"
    with csv_path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    by_name = {r["name"]: r for r in rows}

    listed = set(DEFAULT_WARDROBE)
    missing = sorted(set(by_name) - listed)
    unknown = sorted(listed - set(by_name))

    print("=" * 74)
    print("预置衣柜完整性检查")
    print("=" * 74)
    print(f"  服装字典类别数        {len(by_name)}")
    print(f"  预置衣柜类别数        {len(listed)}")

    if missing:
        print(f"\n  [失败] 衣柜缺少 {len(missing)} 个类别：")
        for n in missing:
            c = by_name[n]
            flags = "/".join(x for x, v in (("防风", c["windproof"] == "1"),
                                            ("防水", c["waterproof"] == "1")) if v)
            print(f"    · {c['layer']:<9} {n:<12} clo={c['clo']} {flags}")
    else:
        print("\n  [OK] 已覆盖全部类别，无色漏")

    if unknown:
        print(f"\n  [失败] 衣柜中存在字典里没有的名称（拼写错误？）：{unknown}")

    dupes = [n for n, c in Counter(DEFAULT_WARDROBE).items() if c > 1]
    if dupes:
        print(f"\n  [失败] 衣柜中存在重复项：{dupes}")
    else:
        print("  [OK] 无重复项")

    # 组合空间规模
    layers: Counter = Counter(r["layer"] for r in rows if r["name"] in listed)
    print(f"\n  各层件数：{dict(sorted(layers.items()))}")
    space = 1
    for ly, n in layers.items():
        space *= (n + 1) if ly in ("mid", "outer") else n
    print(f"  组合空间（中层/外层可不穿）：{space} 种，精确枚举毫秒级")

    return 1 if (missing or unknown or dupes) else 0


def main() -> int:
    rc = completeness()

    with session_scope() as s:
        guest = default_wardrobe(s)
        by_name = {c.name: c for c in s.query(GarmentCategory).all()}

        def virt(names: list[str]) -> list:
            out = []
            for i, n in enumerate(names):
                c = by_name.get(n)
                if c is None:
                    continue
                out.append(VirtualItem(
                    id=-(i + 1),
                    category=VirtualCategory(c.id, c.layer, c.name, c.clo,
                                             c.temp_min, c.temp_max,
                                             bool(c.windproof), bool(c.waterproof)),
                ))
            return out

        from app.routes.wardrobe import TEMPLATES

        templates = [(k, v["label"], virt(list(v["items"])))
                     for k, v in TEMPLATES.items()]

    summary = [analyse("访客预置衣柜", guest, show_details=True)]

    print(f"\n{'=' * 74}")
    print("衣柜页快捷模板表现")
    print("=" * 74)
    for key, label, items in templates:
        summary.append(analyse(f"模板 {label}",
                               items, show_details=(key == "student_basic")))

    # 落盘供 gen_thesis_figures.py 出图
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    csv_path = out_dir / "wardrobe_sufficiency.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    print(f"\n  已写入 {csv_path.relative_to(ROOT)}")

    print("\n" + "=" * 74)
    print("结论")
    print("=" * 74)
    print(
        "  衣柜是否够用，取决于「当前温度下能达到的最大热阻」能否覆盖目标，\n"
        "  而非某个具体筛选条件。详见 README「衣柜充分性」一节。"
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
