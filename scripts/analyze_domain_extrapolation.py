"""
只读诊断：混合模型的价值是否在「极端输入下的稳定性」

动机
----
实验六（exp6_hyperparameter_alignment.py）显示：把 pmv_baseline 作为特征加入，平均精度几乎没有变化
（MAE 0.1238 → 0.1242）。因此「混合模型」若要从精度上论证，是站不住的。

但平均精度不是混合模型唯一可能的价值。训练数据集中在 20~30℃（8,818 + 5,155
条），极端温度样本极少。纯数据驱动的模型在训练分布之外可能给出**物理上荒谬**
的预测（例如 45℃ 建议穿 1.8 clo 的羽绒服）。混合模型把 PMV 理论解作为特征，
理论上能把预测拉回合理范围。

本脚本沿温度轴扫描，比较两者在极端区的行为：
  · 是否给出物理上不可能的预测（超出 [0, 3] clo）
  · 预测随温度的变化是否单调合理（越热穿得越少）
  · 极端区与「理论解」的偏离程度

不写入任何文件。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

import train_correction_model as T  # noqa: E402

BASELINE_ONLY = ["ta", "tr", "rh", "vel", "met", "t_out", "season_code",
                 "gender_code", "age"]
WITH_BASELINE = BASELINE_ONLY + ["pmv_baseline"]
TARGET = "clo"

print("=" * 88)
print("只读诊断：极端温度下，纯 ML 与混合模型的稳定性")
print("=" * 88)

df = T.load_and_prepare()
base = T.build_pmv_baseline(df)
df = df.copy()
df["pmv_baseline"] = base
print(f"  数据：{len(df):,} 条")

idx = np.arange(len(df))
tr, _ = train_test_split(idx, test_size=0.2, random_state=T.RANDOM_STATE)

# 两者都用 200/18，只差 pmv_baseline 一个特征——这样比较才是干净的
ml = RandomForestRegressor(n_estimators=200, max_depth=18, n_jobs=-1,
                           random_state=T.RANDOM_STATE)
ml.fit(df[BASELINE_ONLY].values[tr], df[TARGET].values[tr])

hyb = RandomForestRegressor(n_estimators=200, max_depth=18, n_jobs=-1,
                            random_state=T.RANDOM_STATE)
hyb.fit(df[WITH_BASELINE].values[tr], df[TARGET].values[tr])

# 训练数据的温度分布，用来标出「分布内」与「分布外」
ta_all = df["ta"].values
print(f"  训练温度分布：{ta_all.min():.1f} ~ {ta_all.max():.1f}℃  "
      f"（1% 分位 {np.percentile(ta_all, 1):.1f}℃，"
      f"99% 分位 {np.percentile(ta_all, 99):.1f}℃）")

# 沿温度轴扫描：其他特征取数据中位数，模拟「同一个人，不同天气」
med = {c: float(np.median(df[c].values)) for c in BASELINE_ONLY}
TEMP = [-10, -5, 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]

print()
print(f"  {'气温':>5}{'PMV理论解':>11}{'纯ML预测':>11}{'混合预测':>11}"
      f"{'纯ML偏离':>10}{'混合偏离':>10}")
print("  " + "-" * 60)

rows = []
for t in TEMP:
    feats_ml = dict(med, ta=float(t), tr=float(t), t_out=float(t))
    # PMV 理论解：用系统的反解函数，与真实使用路径一致
    from app.services.thermal import solve_optimal_clo

    try:
        pmv_target = float(solve_optimal_clo(
            ta=float(t), tr=float(t), rh=med["rh"], vr=med["vel"],
            met=med["met"]).target_clo)
    except Exception as exc:
        pmv_target = float("nan")
        print(f"     （{t}℃ 反解失败：{type(exc).__name__}）")

    v_ml = dict(feats_ml)
    v_hyb = dict(feats_ml, pmv_baseline=pmv_target)

    p_ml = float(ml.predict(np.array([[v_ml[c] for c in BASELINE_ONLY]]))[0])
    p_hyb = float(hyb.predict(np.array([[v_hyb[c] for c in WITH_BASELINE]]))[0])

    rows.append((t, pmv_target, p_ml, p_hyb))
    print(f"  {t:>5}{pmv_target:>11.3f}{p_ml:>11.3f}{p_hyb:>11.3f}"
          f"{p_ml - pmv_target:>10.3f}{p_hyb - pmv_target:>10.3f}")

print()
print("=" * 88)
print("结论")
print("=" * 88)

t_arr = np.array([r[0] for r in rows], dtype=float)
pmv_arr = np.array([r[1] for r in rows])
ml_arr = np.array([r[2] for r in rows])
hyb_arr = np.array([r[3] for r in rows])

# 1) 是否有物理上不可能的预测
for label, arr in (("纯 ML", ml_arr), ("混合", hyb_arr)):
    bad = ((arr < 0.0) | (arr > 3.0)).sum()
    print(f"  {label:<8} 超出物理合理范围 [0, 3] clo 的档数：{bad}/{len(arr)}")

# 2) 单调性：温度升高，预测热阻是否下降
def monotonic_violations(arr) -> int:
    return int((np.diff(arr) > 1e-6).sum())

print(f"  纯 ML    随温度升高出现「反而穿更多」的次数："
      f"{monotonic_violations(ml_arr)}/{len(ml_arr) - 1}")
print(f"  混合     同上：{monotonic_violations(hyb_arr)}/{len(hyb_arr) - 1}")

# 3) 极端区（分布外）偏离理论解的程度
lo, hi = np.percentile(ta_all, 1), np.percentile(ta_all, 99)
out_mask = (t_arr < lo) | (t_arr > hi)
if out_mask.any():
    d_ml = np.abs(ml_arr[out_mask] - pmv_arr[out_mask]).mean()
    d_hyb = np.abs(hyb_arr[out_mask] - pmv_arr[out_mask]).mean()
    print(f"  分布外（<{lo:.1f}℃ 或 >{hi:.1f}℃）平均偏离理论解："
          f"纯 ML {d_ml:.3f} clo，混合 {d_hyb:.3f} clo")
    if d_hyb < d_ml:
        print(f"     → 混合更贴近理论解，相差 {d_ml - d_hyb:.3f} clo")
    else:
        print("     → 两者相当或纯 ML 更贴近")

print()
print("  以上数字均由本脚本现场计算，可用作论文中「极端输入稳定性」一节的依据。")
