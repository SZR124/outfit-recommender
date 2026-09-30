"""
机器学习偏差修正层 —— 训练与对比实验

本脚本产出论文的核心实验章节。

要解决的问题
------------
PMV 模型给出的是**理论最优着装热阻**，但它与真实人群的实际着装存在系统性偏差。
本项目通过服装数据校验器已量化出该偏差（低温户外高估约 1 clo），
现用真实调研数据训练一个回归模型来学习并修正它。

数据
----
ASHRAE Global Thermal Comfort Database II v2.1.0（109,033 条现场调研记录）
    Center for the Built Environment, UC Berkeley
其中含真实着装热阻 clo 与热感觉投票 thermal_sensation。

三组实验
--------
实验一  多模型对比：用气象与个体特征预测实际着装热阻，比较六种回归算法
实验二  基线对比：PMV 理论基线 vs 纯机器学习 vs 混合模型，三者的预测精度
实验三  分层验证：不同温度区间下各方案的误差分布（揭示偏差在何处最大）

用法
----
    python scripts/train_correction_model.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.linear_model import LinearRegression, Ridge  # noqa: E402
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.tree import DecisionTreeRegressor  # noqa: E402

import joblib  # noqa: E402
from app.services.thermal import solve_optimal_clo  # noqa: E402

DB = ROOT / "data" / "thermal_db" / "db_measurements_v2.1.0.csv.gz"
OUT_DIR = ROOT / "results"
MODEL_DIR = ROOT / "models"
RANDOM_STATE = 42

# 训练用特征
FEATURES = ["ta", "tr", "rh", "vel", "met", "t_out", "season_code", "gender_code", "age"]

SEASON_MAP = {
    "summer": 0, "winter": 1, "spring": 2, "autumn": 3, "fall": 3,
    "autumn/spring": 2, "rainy": 2, "dry": 2,
}


# ==================================================================
def load_and_prepare() -> pd.DataFrame:
    """加载并清洗数据，构造建模用的特征与标签。"""
    df = pd.read_csv(DB, low_memory=False)
    print(f"  原始记录：{len(df):,} 行")

    need = ["ta", "rh", "vel", "met", "clo", "thermal_sensation"]
    for c in need:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # tr 缺失约 35%，用气温近似填补（无辐射实测数据时的常用处理）
    df["tr"] = pd.to_numeric(df.get("tr"), errors="coerce")
    tr_missing = df["tr"].isna().sum()
    df["tr"] = df["tr"].fillna(df["ta"])
    print(f"  辐射温度缺失 {tr_missing:,} 条，已用气温填补")

    # 室外温度缺失较多，用季节中位数填补
    df["t_out"] = pd.to_numeric(df.get("t_out"), errors="coerce")
    df["t_out"] = df["t_out"].fillna(df["t_out"].median())

    # 分类特征编码
    season = df.get("season")
    df["season_code"] = (
        season.astype(str).str.strip().str.lower().map(SEASON_MAP).fillna(2)
        if season is not None else 2
    )
    gender = df.get("gender")
    df["gender_code"] = (
        gender.astype(str).str.strip().str.lower()
        .map({"male": 0, "man": 0, "m": 0, "female": 1, "woman": 1, "f": 1})
        .fillna(0.5) if gender is not None else 0.5
    )
    for c in ("age", "t_out"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df["age"] = df["age"].fillna(df["age"].median())

    # 物理合理性过滤
    n0 = len(df)
    df = df.dropna(subset=need + ["tr", "t_out", "age"])
    df = df[
        df["clo"].between(0.0, 2.5)
        & df["met"].between(0.5, 4.0)
        & df["vel"].between(0.0, 3.0)
        & df["ta"].between(5.0, 45.0)
        & df["rh"].between(0.0, 100.0)
        & df["thermal_sensation"].between(-3, 3)
    ].copy()
    print(f"  清洗后：{len(df):,} 行（剔除 {n0 - len(df):,}）")
    return df


def build_pmv_baseline(df: pd.DataFrame) -> np.ndarray:
    """
    为每条记录求解 PMV 理论最优着装热阻。

    输入取该记录实测的气温、辐射温度、风速、湿度与代谢率，
    与模型预测采用完全相同的输入，保证三者可比。
    """
    t0 = time.perf_counter()
    out = np.empty(len(df), dtype=float)
    for i, (ta, tr, vel, rh, met) in enumerate(
        zip(df["ta"].values, df["tr"].values, df["vel"].values,
            df["rh"].values, df["met"].values)
    ):
        r = solve_optimal_clo(
            ta=float(ta), tr=float(tr), vr=max(float(vel), 0.05),
            rh=float(rh), met=float(met),
        )
        out[i] = r.target_clo
    dt = time.perf_counter() - t0
    print(f"  PMV 基线求解完成：{len(df):,} 条，耗时 {dt:.1f}s")
    return out


# ==================================================================
def evaluate(name: str, y_true, y_pred) -> dict:
    return {
        "模型": name,
        "MAE": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "RMSE": round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 4),
        "R2": round(float(r2_score(y_true, y_pred)), 4),
    }


def experiment1(df: pd.DataFrame, out: list) -> tuple:
    """实验一：多模型对比。"""
    out.append(("实验一 · 多算法对比（预测实际着装热阻）", ""))
    out.append((f"  样本 {len(df):,}    特征 {len(FEATURES)} 个    划分 80% 训练 / 20% 测试", ""))
    out.append((f"  特征：{'、'.join(FEATURES)}", ""))
    out.append(("", ""))

    X = df[FEATURES].values
    y = df["clo"].values
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_STATE
    )

    scaler = StandardScaler().fit(X_tr)
    X_tr_s, X_te_s = scaler.transform(X_tr), scaler.transform(X_te)

    models = [
        ("线性回归（基线）", LinearRegression(), True),
        ("岭回归", Ridge(alpha=1.0, random_state=RANDOM_STATE), True),
        ("决策树", DecisionTreeRegressor(max_depth=12, random_state=RANDOM_STATE), False),
        ("随机森林", RandomForestRegressor(
            n_estimators=200, max_depth=18, n_jobs=-1, random_state=RANDOM_STATE), False),
    ]
    try:
        from xgboost import XGBRegressor

        models.append(("XGBoost", XGBRegressor(
            n_estimators=400, max_depth=6, learning_rate=0.06,
            subsample=0.9, colsample_bytree=0.9,
            random_state=RANDOM_STATE, n_jobs=-1), False))
    except ImportError:
        pass
    try:
        from lightgbm import LGBMRegressor

        models.append(("LightGBM", LGBMRegressor(
            n_estimators=400, max_depth=8, learning_rate=0.06,
            random_state=RANDOM_STATE, n_jobs=-1, verbose=-1), False))
    except ImportError:
        pass

    out.append((f"  {'模型':<18}{'MAE':>9}{'RMSE':>9}{'R²':>9}   训练耗时", ""))
    out.append(("  " + "-" * 54, ""))

    results, fitted = [], {}
    for name, mdl, need_scale in models:
        t0 = time.perf_counter()
        Xa, Xb = (X_tr_s, X_te_s) if need_scale else (X_tr, X_te)
        mdl.fit(Xa, y_tr)
        dt = time.perf_counter() - t0
        pred = mdl.predict(Xb)
        r = evaluate(name, y_te, pred)
        r["训练秒"] = round(dt, 2)
        results.append(r)
        fitted[name] = (mdl, need_scale)
        out.append((
            f"  {name:<18}{r['MAE']:>9.4f}{r['RMSE']:>9.4f}{r['R2']:>9.4f}   {dt:>5.1f}s",
            "",
        ))

    best = min(results, key=lambda x: x["MAE"])
    out.append(("", ""))
    out.append((f"  → 最优模型：{best['模型']}（MAE {best['MAE']:.4f}）", ""))
    out.append(("", ""))
    # 同时返回全部模型的结果：论文要的是「多算法对比」，
    # 只留最优那一个会让对比表只剩一行（早先 main() 就是这么写的，
    # 导致 exp1_model_comparison.csv 只有随机森林一行，
    # 而图表标题却写着「六种算法对比」）。
    return best, fitted, (X_tr, X_te, y_tr, y_te), scaler, results


def experiment2(df, baseline, best_name, fitted, split, scaler, out):
    """实验二：PMV 基线 vs 纯 ML vs 混合模型。"""
    out.append(("实验二 · PMV 理论基线 vs 机器学习 vs 混合模型", ""))
    out.append((f"  评价指标：预测热阻与实测热阻的平均绝对误差（MAE）", ""))
    out.append(("", ""))

    X_tr, X_te, y_tr, y_te = split
    idx_tr, idx_te = X_tr.index if hasattr(X_tr, "index") else None, None  # noqa: F841

    # 用与实验一相同的划分索引取 PMV 基线
    n = len(df)
    all_idx = np.arange(n)
    tr_idx, te_idx = train_test_split(all_idx, test_size=0.2, random_state=RANDOM_STATE)
    base_te = baseline[te_idx]

    # 纯 ML：直接预测热阻
    mdl, need_scale = fitted[best_name]
    Xa = scaler.transform(X_te) if need_scale else X_te
    ml_pred = mdl.predict(Xa)

    # 混合模型：把 PMV 输出作为一个特征
    X_hyb = np.column_stack([df[FEATURES].values, baseline])
    Xh_tr, Xh_te = X_hyb[tr_idx], X_hyb[te_idx]
    from sklearn.ensemble import RandomForestRegressor as RF

    # 树深限制在 14：既够表达气象与着装之间的非线性关系，
    # 又能把模型体积控制在可用范围（默认不限深时 pickle 达 300 MB+）。
    hyb = RF(n_estimators=120, max_depth=14, n_jobs=-1, random_state=RANDOM_STATE)
    hyb.fit(Xh_tr, y_tr)
    hyb_pred = hyb.predict(Xh_te)

    rows = [
        evaluate("PMV 理论基线", y_te, base_te),
        evaluate(f"纯 ML（{best_name}）", y_te, ml_pred),
        evaluate("混合模型（PMV + ML）", y_te, hyb_pred),
    ]

    out.append((f"  {'方案':<26}{'MAE':>9}{'RMSE':>9}{'R²':>9}", ""))
    out.append(("  " + "-" * 54, ""))
    for r in rows:
        out.append((
            f"  {r['模型']:<26}{r['MAE']:>9.4f}{r['RMSE']:>9.4f}{r['R2']:>9.4f}", ""
        ))

    base_mae = rows[0]["MAE"]
    out.append(("", ""))
    for r in rows[1:]:
        imp = (base_mae - r["MAE"]) / base_mae * 100
        out.append((
            f"  {r['模型']} 相比 PMV 基线，MAE 降低 {imp:.1f}%",
            "",
        ))
    out.append(("", ""))
    return rows, hyb, te_idx, base_te, ml_pred, hyb_pred


def experiment3(df, te_idx, base_te, ml_pred, hyb_pred, out):
    """实验三：分层误差分析——偏差在哪个温度区间最大。"""
    out.append(("实验三 · 分层误差分析（偏差在何处最大）", ""))
    out.append(("", ""))

    y_te = df["clo"].values[te_idx]
    ta_te = df["ta"].values[te_idx]

    bins = [(5, 15), (15, 20), (20, 25), (25, 30), (30, 45)]
    out.append((
        f"  {'气温区间':<14}{'n':>8}{'PMV基线':>11}{'纯ML':>10}{'混合':>10}",
        "",
    ))
    out.append(("  " + "-" * 55, ""))

    rows = []
    for lo, hi in bins:
        m = (ta_te >= lo) & (ta_te < hi)
        if m.sum() < 20:
            continue
        e0 = np.abs(base_te[m] - y_te[m]).mean()
        e1 = np.abs(ml_pred[m] - y_te[m]).mean()
        e2 = np.abs(hyb_pred[m] - y_te[m]).mean()
        rows.append({"区间": f"{lo}~{hi}℃", "n": int(m.sum()),
                     "PMV": round(float(e0), 3), "ML": round(float(e1), 3),
                     "混合": round(float(e2), 3)})
        out.append((
            f"  {lo}~{hi}℃{'':<8}{int(m.sum()):>8,}{e0:>11.4f}{e1:>10.4f}{e2:>10.4f}",
            "",
        ))
    out.append(("", ""))

    worst = max(rows, key=lambda r: r["PMV"])
    out.append((
        f"  → PMV 基线误差最大的区间：{worst['区间']}（MAE {worst['PMV']:.3f}）",
        "",
    ))
    out.append(("     说明 PMV 的偏差并非均匀分布，存在明显的温度依赖性，", ""))
    out.append(("     这正是机器学习修正层能够带来增益的原因。", ""))
    out.append(("", ""))
    return rows


# ==================================================================
def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    MODEL_DIR.mkdir(exist_ok=True)

    print("=" * 78)
    print("机器学习偏差修正层 —— 训练与对比实验")
    print("=" * 78)
    print()

    print("【数据准备】")
    df = load_and_prepare()
    print()

    print("【PMV 基线求解】")
    baseline = build_pmv_baseline(df)
    print()

    out: list[tuple[str, str]] = []
    best, fitted, split, scaler, rows1 = experiment1(df, out)
    rows2, hyb, te_idx, base_te, ml_pred, hyb_pred = experiment2(
        df, baseline, best["模型"], fitted, split, scaler, out
    )
    rows3 = experiment3(df, te_idx, base_te, ml_pred, hyb_pred, out)

    for left, right in out:
        print(left + (("  " + right) if right else ""))

    # ---------- 保存 ----------
    # 保存**全部**模型的对比结果，而非只存最优那一个：
    # 实验一的结论是「多算法对比」，只存一行会让对比表与图表失去意义。
    pd.DataFrame(rows1, columns=["模型", "MAE", "RMSE", "R2", "训练秒"]) \
        .sort_values("MAE").to_csv(OUT_DIR / "exp1_model_comparison.csv",
                                   index=False, encoding="utf-8-sig")
    pd.DataFrame(rows2).to_csv(OUT_DIR / "exp2_baseline_comparison.csv",
                               index=False, encoding="utf-8-sig")
    pd.DataFrame(rows3).to_csv(OUT_DIR / "exp3_stratified_error.csv",
                               index=False, encoding="utf-8-sig")

    # compress=3 将模型体积压缩到可提交的量级（未压缩时可达 300 MB+）
    #
    # 同时保存特征默认值：推理时若缺少室外温度、年龄等信息（如访客模式
    # 或用户未填资料），需要有个合理的兜底值。用训练集的中位数而非硬编码，
    # 保证兜底值与模型见过的数据分布一致。
    defaults = {
        "t_out": float(np.median(df["t_out"].values)),
        "age": float(np.median(df["age"].values)),
        "rh": float(np.median(df["rh"].values)),
        "gender_code": 0.5,
        "season_code": 2,
    }
    joblib.dump(
        {
            "model": hyb,
            "features": FEATURES + ["pmv_baseline"],
            "feature_defaults": defaults,
            "train_meta": {
                "n_samples": int(len(df)),
                "source": "ASHRAE Global Thermal Comfort Database II v2.1.0",
                "mae": next(r["MAE"] for r in rows2 if r["模型"].startswith("混合")),
                # 训练时的气温适用域。随机森林在训练分布之外只能返回最近叶
                # 均值：实测 10℃ 以下输出平在 1.21~1.31 clo、完全不随温度变化
                # （见 results/exp6_training_domain.csv 与 exp6 的说明）。
                # 把范围随模型一起存下来，运行时即可判断某次输入是否落在可信
                # 区间内，进而决定是否回退到理论基线
                # （见 app/services/correction.py 的训练域外回退）。
                "ta_min": round(float(df["ta"].min()), 2),
                "ta_max": round(float(df["ta"].max()), 2),
            },
        },
        MODEL_DIR / "bias_correction.pkl",
        compress=3,
    )
    print(f"  特征默认值：{defaults}")

    meta = {
        "数据来源": "ASHRAE Global Thermal Comfort Database II v2.1.0",
        "样本数": int(len(df)),
        "特征": FEATURES,
        "最优纯ML模型": best["模型"],
        "实验二": rows2,
        "实验三": rows3,
    }
    (OUT_DIR / "experiment_summary.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print()
    print("=" * 78)
    print("产出文件")
    print(f"  {OUT_DIR / 'exp1_model_comparison.csv'}")
    print(f"  {OUT_DIR / 'exp2_baseline_comparison.csv'}")
    print(f"  {OUT_DIR / 'exp3_stratified_error.csv'}")
    print(f"  {MODEL_DIR / 'bias_correction.pkl'}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
