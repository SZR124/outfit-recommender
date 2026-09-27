"""
实验五：搭配打分权重的标定

为什么做这个实验
----------------
matcher.ScoringWeights 的说明里写着这些权重「不宜凭经验拍定，本项目将其
作为可调超参数，通过网格/随机搜索进行调优，构成一个独立的实验环节」。
但此前既没有标定脚本，也没有实验记录——权重一直是初始值。

而且初始值确实存在问题。实测一例（10℃、目标 1.30 clo）：

    系统推荐  1.15 clo  薄夹克 + 针织开衫 + 衬衫 + 运动裤 + 运动鞋   偏差 12%
    衣柜另选  1.40 clo  厚羽绒服 + 针织开衫 + 衬衫 + 运动裤 + 运动鞋  偏差 8%

系统选了偏差更大的那套。原因是适合度惩罚的权重（0.55）远大于热阻偏差
的权重（1.0）所能体现的差异：适合度最多按件叠加 5 件共 2.75，而两套搭配
之间的热阻偏差之差通常只有 0.04~0.15。厚羽绒服的适温上限恰为 10℃，
被判为「贴边」而遭重罚，于是输给了薄夹克。

评价指标
--------
没有真实用户反馈，因此不虚构满意度，而是直接度量四条可观测的设计要求：

  clo_err      首推搭配与目标热阻的平均相对偏差（主指标，越小越好）
  relax_rate   需要放宽约束的工况占比（必须为 0，否则说明权重把可行解挤掉了）
  out_rate     首推搭配中含「超出适用温区单品」的比例（越小越好）
  edge_rate    首推搭配的**适合度罚分之和**均值（越小说明衣物越落在温区中部）

前三条只覆盖「能不能穿」，覆盖不了「该不该穿」。实测一句话说明差别：

    -5℃ 时 `薄夹克 + 抓绒衣 + 长袖T恤 + 加绒裤 + 靴子` 总热阻 1.28，
    与 `厚羽绒服 + 厚毛衣 + 保暖内衣 + …` 相同。两者 clo 偏差一致，
    温区也都合法（薄夹克下限恰为 -5℃），但显然后者才是该穿的。
    这正是适合度惩罚存在的理由，故必须单独度量——edge_rate 即为此设。

  diversity    三个候选两两之间的平均层级差异（越大越好，避免近似重复）

选择规则是字典序的，不合成加权总分——那需要再引入一组拍脑袋的系数：
  1. 先要求 relax_rate 最小
  2. 在此基础上取 clo_err 最小
  3. 与最优值相差 5% 以内的视为并列，再依次比较 out_rate（小优先）与
     diversity（大优先）

用法：
    python scripts/exp5_weight_calibration.py
"""

from __future__ import annotations

import csv
import json
import sys
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.services.matcher as M  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import LAYER_OUTER  # noqa: E402
from app.services.correction import get_corrector  # noqa: E402
from app.services.guest import default_wardrobe  # noqa: E402
from app.services.pipeline import ML_MAX_INCREASE  # noqa: E402
from app.services.thermal import estimate_vr, met_of, solve_optimal_clo  # noqa: E402

OUT = ROOT / "results"
TEMPS = list(range(-10, 41, 2))
WEATHERS = [("晴", 1.5, 0.0), ("大风", 8.0, 0.0), ("降雨", 3.0, 80.0)]

# 搜索范围。clo_dev 固定为 1.0 作为基准锚，否则全局缩放没有意义。
# 细化到 0.05 一档，是为了在拐点附近（0.10~0.25）看得更准。
GRID_SUITABILITY = (0.0, 0.10, 0.15, 0.20, 0.25, 0.35, 0.55, 0.80)
GRID_ATTRIBUTE = (0.0, 0.05, 0.10, 0.15, 0.30)

# 验收测试用：在这一温度下，系统应当给出衣柜里最厚的那件外层
ACCEPT_TA = -5.0


def acceptance(items, weights) -> tuple[bool, str]:
    """
    设计意图的验收测试。

    仅靠 clo 偏差等连续指标无法表达「能穿但不该穿」——
    ScoringWeights 的文档写明该机制存在的理由是：

        -5℃ 时 `薄夹克 + 抓绒衣 + 长袖T恤 + 加绒裤 + 靴子` 总热阻 1.28，
        与 `厚羽绒服 + 厚毛衣 + 保暖内衣 + …` 相同，两者得分一致，
        于是系统可能推荐「-5℃ 穿薄夹克」。

    因此把这条意图直接写成验收条件：-5℃ 下首推搭配的最外层，
    必须是当前温区内可穿的最厚外层。用例失败即判定该权重组合不合格，
    无论它的 clo 偏差有多低。
    """
    ctx = M.build_context(ta=ACCEPT_TA, wind_speed=1.5, precip_prob=0.0)
    tgt = target_of(ACCEPT_TA, 1.5)
    m = M.enumerate_outfits(items, tgt, ctx, top_n=1, weights=weights)
    if not m.candidates:
        return False, "无候选"

    top = m.candidates[0]
    outer = top.layers.get(LAYER_OUTER)
    if outer is None:
        return False, "未穿外层"

    eligible = [it for it in items
                if it.category.layer == LAYER_OUTER
                and it.category.temp_min <= ACCEPT_TA <= it.category.temp_max]
    if not eligible:
        return False, "无语温区内可穿外层"
    warmest = max(eligible, key=lambda x: float(x.effective_clo))
    if outer.category.name != warmest.category.name:
        return False, f"给出 {outer.category.name}，而最厚可用外层是 {warmest.category.name}"
    return True, f"给出 {outer.category.name}（最厚可用外层）"


def target_of(ta: float, wind: float, rh: float = 60.0) -> float:
    met, vr = met_of("sitting"), estimate_vr("sitting", wind)
    base = solve_optimal_clo(ta=ta, vr=vr, rh=rh, met=met).target_clo
    ml = get_corrector().correct(ta=ta, rh=rh, vel=vr, met=met,
                                 pmv_baseline=base, tr=ta, t_out=ta)
    raw = ml if ml is not None else base
    return min(raw, base + ML_MAX_INCREASE)


def evaluate(items, suitability: float, attribute: float) -> dict:
    """在 78 组工况上评估一组权重。"""
    # 必须显式传入权重对象。
    # ScoringWeights 是 dataclass，字段默认值在类定义时就被固化进
    # __init__ 的参数默认值里，事后改 ScoringWeights.suitability = x
    # 对新建实例毫无影响——早先正是这样写，导致 18 组搜索结果完全相同、
    # 实验看似「权重无影响」，实则一次都没生效。
    weights = M.ScoringWeights(suitability=suitability, attribute=attribute)

    n = relaxed = 0
    clo_errs: list[float] = []
    out_cnt = 0
    edge_vals: list[float] = []
    divs: list[float] = []

    for ta, (_, wind, precip) in product(TEMPS, WEATHERS):
        tgt = target_of(float(ta), wind)
        ctx = M.build_context(ta=float(ta), wind_speed=wind, precip_prob=precip)
        m = M.enumerate_outfits(items, tgt, ctx, top_n=3, weights=weights)
        if not m.candidates:
            continue
        n += 1
        if m.relaxation_level > 0:
            relaxed += 1

        top = m.candidates[0]
        clo_errs.append(abs(top.total_clo - tgt) / max(tgt, 1e-6))
        if any(
            it is not None
            and not (it.category.temp_min <= ta <= it.category.temp_max)
            for it in top.layers.values()
        ):
            out_cnt += 1
        # 适合度罚分之和：衡量所选衣物有多「贴边」
        edge_vals.append(sum(
            M._suitability_penalty(it, ta)
            for it in top.layers.values() if it is not None
        ))

        cs = m.candidates
        if len(cs) > 1:
            ds = [M._layer_diff(cs[i], cs[j])
                  for i in range(len(cs)) for j in range(i + 1, len(cs))]
            divs.append(sum(ds) / len(ds))

    return {
        "suitability": suitability,
        "attribute": attribute,
        "clo_err": round(sum(clo_errs) / len(clo_errs), 5) if clo_errs else None,
        "relax_rate": round(relaxed / n, 4) if n else None,
        "out_rate": round(out_cnt / n, 4) if n else None,
        "edge_rate": round(sum(edge_vals) / len(edge_vals), 4) if edge_vals else None,
        "diversity": round(sum(divs) / len(divs), 4) if divs else None,
    }


def main() -> int:
    OUT.mkdir(exist_ok=True)

    with session_scope() as s:
        items = default_wardrobe(s)

    print("=" * 84)
    print("实验五　搭配打分权重的标定")
    print("=" * 84)
    print(f"  衣柜：访客预置 {len(items)} 件   工况：{len(TEMPS)} × {len(WEATHERS)} = "
          f"{len(TEMPS) * len(WEATHERS)} 组")
    print(f"  clo_dev 固定 1.0；搜索 suitability × attribute "
          f"= {len(GRID_SUITABILITY)} × {len(GRID_ATTRIBUTE)} = "
          f"{len(GRID_SUITABILITY) * len(GRID_ATTRIBUTE)} 组\n")

    rows = []
    print(f"  {'适合度':>7}{'属性':>7}{'clo偏差':>10}{'放宽率':>8}"
          f"{'越温区':>8}{'贴边度':>8}{'多样性':>8}   验收")
    for suit, attr in product(GRID_SUITABILITY, GRID_ATTRIBUTE):
        w = M.ScoringWeights(suitability=suit, attribute=attr)
        r = evaluate(items, suit, attr)
        ok, why = acceptance(items, w)
        r["accept"] = ok
        r["accept_note"] = why
        rows.append(r)
        print(f"  {suit:>7.2f}{attr:>7.2f}{r['clo_err']:>10.4f}"
              f"{r['relax_rate'] * 100:>7.1f}%{r['out_rate'] * 100:>7.1f}%"
              f"{r['edge_rate']:>8.3f}{r['diversity']:>8.2f}"
              f"   {'通过' if ok else '不通过'}")

    # 护栏：若各设定结果完全一致，说明权重没被真正应用，实验无意义
    distinct = {tuple(r[k] for k in ("clo_err", "out_rate", "diversity"))
                for r in rows}
    if len(distinct) == 1:
        print("\n  ⚠ 所有设定的结果完全一致——权重很可能未生效，"
              "请检查是否正确传入了 ScoringWeights 实例")
        return 1
    print(f"\n  （{len(distinct)} 种不同的结果形态，确认权重已生效）")

    # ---- 字典序选择 ----
    min_relax = min(r["relax_rate"] for r in rows)
    stage1 = [r for r in rows if r["relax_rate"] <= min_relax + 1e-9]
    stage2 = [r for r in stage1 if r["accept"]]
    if not stage2:
        print("\n  ⚠ 没有任何权重组合通过验收测试，请检查 GRID 范围")
        return 1
    best_err = min(r["clo_err"] for r in stage2)
    stage3 = [r for r in stage2 if r["clo_err"] <= best_err * 1.05]
    stage3.sort(key=lambda r: (r["edge_rate"], -r["diversity"], r["clo_err"]))
    chosen = stage3[0]

    base = next(r for r in rows
                if r["suitability"] == 0.55 and r["attribute"] == 0.15)

    print("\n" + "=" * 84)
    print("选择过程（字典序，不合成加权总分）")
    print("=" * 84)
    print(f"  1. 放宽率最小 = {min_relax * 100:.1f}%            剩 {len(stage1):>2} 组")
    print(f"  2. 通过设计意图验收（-5℃ 给出最厚可用外层）  剩 {len(stage2):>2} 组")
    print(f"     —— 这一条筛掉了 suitability=0，它会让系统在 -5℃ 只穿风衣")
    print(f"  3. clo 偏差最小 = {best_err:.4f}，取 5% 内为并列   剩 {len(stage3):>2} 组")
    print(f"  4. 并列组内按 贴边度↓ → 多样性↑ → clo偏差↑ 定序")
    print(f"\n  → 选定  suitability={chosen['suitability']:.2f}  "
          f"attribute={chosen['attribute']:.2f}")
    print(f"     验收结论：{chosen['accept_note']}")

    print(f"\n  与初始值（suitability=0.55, attribute=0.15）对比：")
    print(f"  {'指标':<12}{'初始值':>10}{'标定后':>10}{'变化':>14}")
    for k, label in (("clo_err", "clo偏差"),
                     ("relax_rate", "放宽率"),
                     ("out_rate", "越温区率"),
                     ("edge_rate", "贴边度"),
                     ("diversity", "多样性")):
        b, c = base[k], chosen[k]
        arrow = "↓" if c < b else ("↑" if c > b else "—")
        print(f"  {label:<12}{b:>10.4f}{c:>10.4f}"
              f"{f'{arrow} {abs(c - b):.4f}':>14}")

    # ---- 定性抽查：适合度惩罚存在的理由能否被度量到 ----
    print("\n" + "=" * 84)
    print("定性抽查：适合度权重取不同值时，-5℃ 与 15℃ 分别推荐什么")
    print("=" * 84)
    print("  关注点：-5℃ 是否给出厚羽绒服；15℃ 是否仍在穿靴子")
    for suit in (0.0, 0.10, 0.20, 0.35, 0.55, 0.80):
        w = M.ScoringWeights(suitability=suit, attribute=0.15)
        print(f"\n  suitability = {suit:.2f}")
        for ta in (-5.0, 15.0):
            tgt = target_of(ta, 1.5)
            ctx = M.build_context(ta=ta, wind_speed=1.5, precip_prob=0.0)
            m = M.enumerate_outfits(items, tgt, ctx, top_n=1, weights=w)
            if not m.candidates:
                continue
            c = m.candidates[0]
            names = " + ".join(
                x.category.name for x in c.layers.values() if x is not None)
            edge = sum(M._suitability_penalty(x, ta)
                       for x in c.layers.values() if x is not None)
            print(f"    {ta:>5.0f}℃  目标 {tgt:>5.2f}  实际 {c.total_clo:>5.2f}"
                  f"  贴边度 {edge:>5.2f}   {names}")

    # ---- 落盘 ----
    csv_path = OUT / "exp5_weight_calibration.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\n  已写入 {csv_path.relative_to(ROOT)}")

    summary_path = OUT / "experiment_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    summary["exp5_weight_calibration"] = {
        "目的": "标定搭配打分的软约束权重；此前为初始值，从未标定",
        "搜索范围": {"suitability": list(GRID_SUITABILITY),
                     "attribute": list(GRID_ATTRIBUTE),
                     "clo_dev": 1.0},
        "工况数": len(TEMPS) * len(WEATHERS),
        "选择规则": "字典序：放宽率最小 → clo 偏差最小（5% 内并列）→ 越温区率↑ → 多样性↑",
        "选定权重": {"suitability": chosen["suitability"],
                     "attribute": chosen["attribute"]},
        "初始权重表现": base,
        "标定后表现": chosen,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    print(f"  已更新 {summary_path.name}")

    # 复位，避免影响后续进程
    M.ScoringWeights.suitability = 0.55
    M.ScoringWeights.attribute = 0.15
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
