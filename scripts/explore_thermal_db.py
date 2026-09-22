"""
ASHRAE Global Thermal Comfort Database II —— 数据探查

用途：为「机器学习偏差修正层」准备训练数据。

本层的目标
----------
PMV 给出的是**理论最优着装热阻**，但真实人群的实际着装与之存在系统性偏差。
本项目已通过校验器量化出该偏差（低温户外场景高估约 1 clo），
本层即用于学习并修正它。

数据来源
--------
ASHRAE Global Thermal Comfort Database II v2.1.0
  Center for the Built Environment, UC Berkeley
  https://github.com/CenterForTheBuiltEnvironment/ashrae-db-II
109,033 条现场调研记录，含真实着装热阻 (clo) 与热感觉投票 (thermal_sensation)。

用法
----
    python scripts/explore_thermal_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "thermal_db" / "db_measurements_v2.1.0.csv.gz"

# 建模所需的核心列
CORE = ["ta", "tr", "rh", "vel", "met", "clo", "thermal_sensation"]


def main() -> int:
    if not DB.exists():
        print(f"找不到数据集：{DB}")
        return 2

    df = pd.read_csv(DB, low_memory=False)

    print("=" * 74)
    print("ASHRAE Global Thermal Comfort Database II —— 数据探查")
    print("=" * 74)
    print(f"总量：{len(df):,} 行 × {df.shape[1]} 列")
    print()

    # ---------- 1. 核心字段完整度 ----------
    print("【1】核心字段完整度")
    print(f"  {'字段':<20}{'非空':>10}{'占比':>9}   {'范围':<28}{'均值':>9}")
    for c in CORE:
        if c not in df.columns:
            print(f"  {c:<20}{'(缺失)':>10}")
            continue
        s = pd.to_numeric(df[c], errors="coerce")
        n = s.notna().sum()
        rng = f"{s.min():.2f} ~ {s.max():.2f}" if n else "-"
        print(f"  {c:<20}{n:>10,}{n/len(df):>8.1%}   {rng:<28}{s.mean():>9.2f}")
    print()

    # ---------- 2. 热感觉投票分布 ----------
    print("【2】热感觉投票 (thermal_sensation) 分布")
    ts = pd.to_numeric(df["thermal_sensation"], errors="coerce")
    vc = ts.value_counts().sort_index()
    total = vc.sum()
    for v, n in vc.items():
        bar = "█" * int(n / total * 44)
        label = {0: "中性(舒适)"}.get(v, "")
        print(f"  {v:>5.0f}  {n:>7,}  {n/total:>6.1%}  {bar} {label}")
    print()

    # ---------- 3. 完整核心字段的子集 ----------
    print("【3】同时具备全部核心字段的记录")
    sub = df[CORE].apply(pd.to_numeric, errors="coerce").dropna()
    print(f"  可用记录：{len(sub):,}  ({len(sub)/len(df):.1%})")
    print()

    # 物理合理性过滤：热阻 0~3、代谢率 0.5~5、风速 0~3
    mask = (
        sub["clo"].between(0.0, 3.0)
        & sub["met"].between(0.5, 5.0)
        & sub["vel"].between(0.0, 3.0)
        & sub["ta"].between(-10.0, 45.0)
        & sub["rh"].between(0.0, 100.0)
    )
    clean = sub[mask]
    print(f"  物理合理性过滤后：{len(clean):,}  ({len(clean)/len(sub):.1%})")
    print(f"    热阻      {clean['clo'].min():.2f} ~ {clean['clo'].max():.2f}  均值 {clean['clo'].mean():.2f}")
    print(f"    气温      {clean['ta'].min():.1f} ~ {clean['ta'].max():.1f}  均值 {clean['ta'].mean():.1f}")
    print(f"    代谢率    {clean['met'].min():.2f} ~ {clean['met'].max():.2f}")
    print()

    # ---------- 4. 气温与着装热阻的关系（核心证据） ----------
    print("【4】气温 → 实际着装热阻（本项目要学的正是这个关系）")
    bins = [-10, 0, 5, 10, 15, 20, 25, 30, 35, 45]
    clean = clean.copy()
    clean["ta_bin"] = pd.cut(clean["ta"], bins=bins)
    g = clean.groupby("ta_bin", observed=True)["clo"].agg(["count", "mean", "std"])
    for idx, row in g.iterrows():
        if row["count"] < 30:
            continue
        bar = "█" * int(row["mean"] * 26)
        print(f"  {str(idx):<14} n={int(row['count']):>6,}  实际clo {row['mean']:.2f} ±{row['std']:.2f}  {bar}")
    print()

    # ---------- 5. 数据库自算 PMV 与热感觉的一致性 ----------
    print("【5】数据库自算 PMV vs 实测热感觉（用于佐证模型的适用边界）")
    if "pmv" in df.columns:
        pm = pd.to_numeric(df["pmv"], errors="coerce")
        both = pd.DataFrame({"pmv": pm, "tsv": ts}).dropna()
        both = both[both["pmv"].between(-3, 3) & both["tsv"].between(-3, 3)]
        if len(both) > 100:
            r = both["pmv"].corr(both["tsv"])
            mae = (both["pmv"] - both["tsv"]).abs().mean()
            print(f"  有效样本：{len(both):,}")
            print(f"  相关系数 r = {r:.3f}")
            print(f"  平均绝对误差 MAE = {mae:.3f} 个标度单位")
            print()
            print("  分温度段看偏差（PMV − TSV，正值=PMV高估了热感觉）：")
            tmp = df.loc[both.index, ["ta"]].apply(pd.to_numeric, errors="coerce")
            tmp["d"] = both["pmv"] - both["tsv"]
            tmp["bin"] = pd.cut(tmp["ta"], bins=bins)
            gg = tmp.groupby("bin", observed=True)["d"].agg(["count", "mean"])
            for idx, row in gg.iterrows():
                if row["count"] < 30:
                    continue
                flag = "  ← PMV 高估" if row["mean"] > 0.15 else ("  ← PMV 低估" if row["mean"] < -0.15 else "")
                print(f"    {str(idx):<14} n={int(row['count']):>6,}  偏差 {row['mean']:+.3f}{flag}")
    print()

    print("=" * 74)
    print("探查完成")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
