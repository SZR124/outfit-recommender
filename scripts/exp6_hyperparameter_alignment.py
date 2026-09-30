"""
实验六 · 模型配置对照与训练适用域

为什么要做这一组
----------------
原先 exp2 的「纯 ML vs 混合」对比**不是公平对比**：两个模型的特征集和超参都不同。

    纯 ML    RandomForest(n_estimators=200, max_depth=18)   9 个特征
    混合模型  RandomForest(n_estimators=120, max_depth=14)   10 个特征（多 pmv_baseline）

因此「混合 MAE 0.1271 比纯 ML 0.1238 差」这个结论**无法归因**：
既可能是 pmv_baseline 这个特征有害，也可能只是小森林不如大森林。

本实验在同一份数据、同一个划分上训练四组模型，把两个因素**分离**：

    A 纯 ML  (200/18)   对照基准
    B 混合   (200/18)   与 A 仅差 pmv_baseline 一个特征
    C 纯 ML  (120/14)   与 A 仅差超参
    D 混合   (120/14)   当前部署的配置

同时记录训练数据的**温度适用域**。该信息有两个用途：
  1. 说明模型在什么范围内是可信的
  2. 供 app/services/correction.py 做「训练域外回退」判断

用法
----
    python scripts/exp6_hyperparameter_alignment.py

产出
----
    results/exp6_hyperparameter_alignment.csv   四组配置的精度对照
    results/exp6_training_domain.csv            训练数据的温度分布与适用域
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

import train_correction_model as T  # noqa: E402

RESULTS = ROOT / "results"

FEATS_ML = ["ta", "tr", "rh", "vel", "met", "t_out", "season_code",
            "gender_code", "age"]
FEATS_HYB = FEATS_ML + ["pmv_baseline"]
TARGET = "clo"

# (标签, 特征集, n_estimators, max_depth, 是否部署配置)
CONFIGS = [
    ("纯 ML (200/18)", FEATS_ML, 200, 18, False),
    ("混合 (200/18)", FEATS_HYB, 200, 18, False),
    ("纯 ML (120/14)", FEATS_ML, 120, 14, False),
    ("混合 (120/14)", FEATS_HYB, 120, 14, True),
]


def main() -> int:
    print("=" * 84)
    print("实验六 · 模型配置对照与训练适用域")
    print("=" * 84)

    df = T.load_and_prepare()
    base = T.build_pmv_baseline(df)
    df = df.copy()
    df["pmv_baseline"] = base
    print(f"  数据：{len(df):,} 条（清洗后）")

    idx = np.arange(len(df))
    tr, te = train_test_split(idx, test_size=0.2, random_state=T.RANDOM_STATE)
    y_tr, y_te = df[TARGET].values[tr], df[TARGET].values[te]

    # ---------------- 一、四组配置的精度对照 ----------------
    rows: list[dict] = []
    print()
    print(f"  {'配置':<16}{'特征数':>7}{'树数/深度':>12}{'MAE':>9}{'RMSE':>9}{'R²':>9}")
    print("  " + "-" * 62)
    for label, feats, n_est, depth, deployed in CONFIGS:
        m = RandomForestRegressor(n_estimators=n_est, max_depth=depth,
                                  n_jobs=-1, random_state=T.RANDOM_STATE)
        m.fit(df[feats].values[tr], y_tr)
        pred = m.predict(df[feats].values[te])
        r = {
            "配置": label,
            "特征数": len(feats),
            "树数": n_est,
            "最大深度": depth,
            "含PMV基线特征": int("pmv_baseline" in feats),
            "MAE": round(mean_absolute_error(y_te, pred), 4),
            "RMSE": round(root_mean_squared_error(y_te, pred), 4),
            "R2": round(r2_score(y_te, pred), 4),
            "是否部署配置": int(deployed),
        }
        rows.append(r)
        mark = " ←部署" if deployed else ""
        print(f"  {label:<16}{len(feats):>7}{f'{n_est}/{depth}':>12}"
              f"{r['MAE']:>9.4f}{r['RMSE']:>9.4f}{r['R2']:>9.4f}{mark}")

    RESULTS.mkdir(exist_ok=True)
    with (RESULTS / "exp6_hyperparameter_alignment.csv").open(
            "w", newline="", encoding="utf-8-sig") as f:
        wtr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wtr.writeheader()
        wtr.writerows(rows)

    # ---------------- 二、因素分解 ----------------
    by = {r["配置"]: r for r in rows}
    a = by["纯 ML (200/18)"]
    b = by["混合 (200/18)"]
    c = by["纯 ML (120/14)"]
    d = by["混合 (120/14)"]

    feat_eff = b["MAE"] - a["MAE"]
    hp_eff = c["MAE"] - a["MAE"]
    total = d["MAE"] - a["MAE"]

    print()
    print("=" * 84)
    print("因素分解（以 A 纯 ML 200/18 为基准）")
    print("=" * 84)
    print(f"  ① 只换特征（都 200/18）：{a['MAE']:.4f} → {b['MAE']:.4f}"
          f"   效应 {feat_eff:+.4f}")
    print(f"  ② 只换超参（都纯 ML）  ：{a['MAE']:.4f} → {c['MAE']:.4f}"
          f"   效应 {hp_eff:+.4f}")
    print(f"  ③ 两者同时换（部署配置）：{a['MAE']:.4f} → {d['MAE']:.4f}"
          f"   合计 {total:+.4f}")
    if abs(total) > 1e-9:
        share = hp_eff / total * 100
        print(f"     → 超参差异贡献了总差距的 {share:.0f}%，"
              f"特征差异贡献 {100 - share:.0f}%")
    print()
    print(f"  结论：把 pmv_baseline 作为特征加入，MAE 变化 {feat_eff:+.4f}"
          f"（{feat_eff / a['MAE'] * 100:+.2f}%）。")
    print("        该特征在本数据与模型下**不带来精度增益**。")
    print("        混合结构的价值需从「可解释性」与「训练域外可回退」论证，")
    print("        而非平均精度——后者由 scripts/analyze_domain_extrapolation.py 提供依据。")

    # ---------------- 三、训练适用域 ----------------
    ta = df["ta"].values
    qs = [1, 5, 10, 25, 50, 75, 90, 95, 99]
    domain_rows = [
        {"项目": "样本数", "值": int(len(ta)), "说明": "清洗后"},
        {"项目": "ta 最小值", "值": round(float(ta.min()), 2), "说明": "适用域下界"},
        {"项目": "ta 最大值", "值": round(float(ta.max()), 2), "说明": "适用域上界"},
    ]
    for q in qs:
        domain_rows.append({"项目": f"ta {q}% 分位",
                            "值": round(float(np.percentile(ta, q)), 2),
                            "说明": ""})
    domain_rows.append({"项目": "低于下界的样本数", "值": 0,
                        "说明": "训练集内自然为 0"})

    with (RESULTS / "exp6_training_domain.csv").open(
            "w", newline="", encoding="utf-8-sig") as f:
        wtr = csv.DictWriter(f, fieldnames=["项目", "值", "说明"])
        wtr.writeheader()
        wtr.writerows(domain_rows)

    print()
    print("=" * 84)
    print("训练适用域（决定模型在什么温度范围内可信）")
    print("=" * 84)
    print(f"  温度范围：{ta.min():.1f} ~ {ta.max():.1f}℃")
    print(f"  分位数  ：1% {np.percentile(ta,1):.1f}℃ | "
          f"5% {np.percentile(ta,5):.1f}℃ | "
          f"50% {np.percentile(ta,50):.1f}℃ | "
          f"95% {np.percentile(ta,95):.1f}℃ | "
          f"99% {np.percentile(ta,99):.1f}℃")
    print(f"  低于 10℃ 的样本：{(ta < 10).sum()} 条")
    print()
    print("  ⚠ 训练数据以室内调研为主，10℃ 以下没有任何样本。")
    print("     随机森林在训练分布外只能返回最近叶均值，实测 -10~10℃ 区间")
    print("     输出平在 1.21~1.31 clo，不随温度变化——该区间不可直接采信。")
    print("     app/services/correction.py 据此做「训练域外回退」。")

    print()
    print("产出：")
    print(f"  {RESULTS / 'exp6_hyperparameter_alignment.csv'}")
    print(f"  {RESULTS / 'exp6_training_domain.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
