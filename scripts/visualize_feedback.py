"""
可视化用户反馈日志 —— 从 SQLite 导出图表 + CSV，用于论文第 6 章。

用法：
    python scripts/visualize_feedback.py [--db PATH] [--output DIR]

默认读取 data/outfit_rec.db，输出到 results/feedback_viz/。
需要 matplotlib（已安装）。

生成的图表：
  1. feedback_timeline.png        - 每日反馈数量折线图
  2. tsv_distribution.png         - TSV 分布饼图
  3. user_activity_heatmap.png    - 用户 × 日期热力图
  4. recommendation_timeline.png  - 每日推荐数量折线图
  5. user_summary_bar.png         - 各用户统计对比柱状图
  6. delta_convergence.png        - 个体 δ 随反馈条数变化曲线
  7. feedback_by_wore_recommended.png - 是否按推荐穿的比例

导出数据：
  - feedback_export.csv          - 全部反馈记录
  - recommendation_export.csv    - 全部推荐记录
  - user_summary.csv             - 用户汇总统计
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# 设置中文字体
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def load_data(db_path: str) -> dict[str, pd.DataFrame]:
    """从 SQLite 加载数据表。"""
    con = sqlite3.connect(db_path)
    
    # 反馈表
    feedback = pd.read_sql("SELECT * FROM feedback ORDER BY created_at", con)
    
    # 推荐表
    recommendation = pd.read_sql("SELECT * FROM recommendation ORDER BY created_at", con)
    
    # 用户表
    users = pd.read_sql("SELECT * FROM user", con)
    
    # 用户参数表
    user_params = pd.read_sql("SELECT * FROM user_param", con)
    
    con.close()
    
    # 解析时间
    feedback["created_at_dt"] = pd.to_datetime(feedback["created_at"])
    recommendation["created_at_dt"] = pd.to_datetime(recommendation["created_at"])
    
    return {
        "feedback": feedback,
        "recommendation": recommendation,
        "users": users,
        "user_params": user_params,
    }


def export_csv(data: dict, out_dir: Path):
    """导出原始数据为 CSV。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    
    data["feedback"].to_csv(out_dir / "feedback_export.csv", index=False, encoding="utf-8-sig")
    data["recommendation"].to_csv(out_dir / "recommendation_export.csv", index=False, encoding="utf-8-sig")
    
    # 用户汇总
    fb = data["feedback"]
    rec = data["recommendation"]
    summary = []
    for uid in fb["user_id"].unique():
        u_fb = fb[fb["user_id"] == uid]
        u_rec = rec[rec["user_id"] == uid]
        summary.append({
            "user_id": uid,
            "feedback_count": len(u_fb),
            "recommendation_count": len(u_rec),
            "first_feedback": u_fb["created_at"].min() if len(u_fb) else None,
            "last_feedback": u_fb["created_at"].max() if len(u_fb) else None,
            "tsv_mean": u_fb["tsv"].mean() if len(u_fb) else None,
            "tsv_median": u_fb["tsv"].median() if len(u_fb) else None,
        })
    pd.DataFrame(summary).to_csv(out_dir / "user_summary.csv", index=False, encoding="utf-8-sig")


def plot_feedback_timeline(data: dict, out_dir: Path):
    """图1：每日反馈数量。"""
    fb = data["feedback"]
    daily = fb.groupby(fb["created_at_dt"].dt.date).size().reset_index(name="count")
    
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(daily["created_at_dt"], daily["count"], color="#4a90d9", edgecolor="white", linewidth=0.5)
    ax.set_title("每日反馈数量", fontsize=14, fontweight="bold", pad=15)
    ax.set_xlabel("日期", fontsize=11)
    ax.set_ylabel("反馈条数", fontsize=11)
    ax.tick_params(axis="x", rotation=45)
    
    # 标注总数
    total = daily["count"].sum()
    ax.text(0.98, 0.95, f"总计 {total} 条", transform=ax.transAxes, 
            ha="right", va="top", fontsize=10,
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#e8f4fd", alpha=0.8))
    
    plt.tight_layout()
    fig.savefig(out_dir / "feedback_timeline.png", dpi=150, bbox_inches="tight")
    plt.close()


def plot_tsv_distribution(data: dict, out_dir: Path):
    """图2：TSV 分布。"""
    fb = data["feedback"]
    tsv_labels = {-2: "冷", -1: "偏冷", 0: "刚好", 1: "偏热", 2: "热"}
    
    # 只取非空 TSV
    valid = fb.dropna(subset=["tsv"])
    dist = valid["tsv"].value_counts().sort_index()
    
    colors = {"#e74c3c", "#f39c12", "#27ae60", "#f39c12", "#e74c3c"}
    labels = [tsv_labels.get(t, str(t)) for t in dist.index]
    
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    
    # 柱状图
    bars = ax1.bar(range(len(dist)), dist.values, color=list(colors)[:len(dist)], 
                   edgecolor="white", linewidth=0.5)
    ax1.set_xticks(range(len(dist)))
    ax1.set_xticklabels(labels, fontsize=10)
    ax1.set_title("TSV 分布", fontsize=14, fontweight="bold")
    ax1.set_ylabel("人数", fontsize=11)
    
    # 在柱子上标数字
    for bar, val in zip(bars, dist.values):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5, 
                str(val), ha="center", fontsize=11, fontweight="bold")
    
    # 饼图
    wedges, texts, autotexts = ax2.pie(dist.values, labels=labels, autopct="%1.1f%%",
                                        colors=list(colors)[:len(dist)], startangle=90)
    ax2.set_title("占比", fontsize=14, fontweight="bold")
    
    plt.tight_layout()
    fig.savefig(out_dir / "tsv_distribution.png", dpi=150, bbox_inches="tight")
    plt.close()


def plot_user_activity_heatmap(data: dict, out_dir: Path):
    """图3：用户 × 日期热力图。"""
    fb = data["feedback"]
    
    # 构建矩阵
    dates = sorted(fb["created_at_dt"].dt.date.unique())
    users = sorted(fb["user_id"].unique())
    
    matrix = np.zeros((len(users), len(dates)), dtype=int)
    date_map = {d: i for i, d in enumerate(dates)}
    user_map = {u: i for i, u in enumerate(users)}
    
    for _, row in fb.iterrows():
        uid = int(row["user_id"])
        dt = row["created_at_dt"].date()
        matrix[user_map[uid], date_map[dt]] += 1
    
    fig, ax = plt.subplots(figsize=(max(10, len(dates) * 0.6), max(5, len(users) * 2)))
    
    im = ax.imshow(matrix, cmap="YlOrRd", aspect="auto", vmin=0)
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels([str(d)[5:] for d in dates], rotation=45, fontsize=9)
    ax.set_yticks(range(len(users)))
    ax.set_yticklabels([f"User {u}" for u in users], fontsize=10)
    ax.set_title("用户 × 日期 活动热力图", fontsize=14, fontweight="bold")
    ax.set_xlabel("日期", fontsize=11)
    ax.set_ylabel("用户", fontsize=11)
    
    # 单元格内标数字
    for i in range(len(users)):
        for j in range(len(dates)):
            if matrix[i, j] > 0:
                ax.text(j, i, str(matrix[i, j]), ha="center", va="center", 
                       fontsize=9, fontweight="bold", color="white" if matrix[i,j] > 2 else "black")
    
    plt.colorbar(im, label="反馈条数", shrink=0.8)
    plt.tight_layout()
    fig.savefig(out_dir / "user_activity_heatmap.png", dpi=150, bbox_inches="tight")
    plt.close()


def plot_recommendation_timeline(data: dict, out_dir: Path):
    """图4：每日推荐数量。"""
    rec = data["recommendation"]
    daily = rec.groupby(rec["created_at_dt"].dt.date).size().reset_index(name="count")
    
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(daily["created_at_dt"], daily["count"], marker="o", markersize=4, 
            linewidth=1.5, color="#4a90d9")
    ax.set_title("每日推荐次数", fontsize=14, fontweight="bold", pad=15)
    ax.set_xlabel("日期", fontsize=11)
    ax.set_ylabel("推荐次数", fontsize=11)
    ax.tick_params(axis="x", rotation=45)
    
    total = daily["count"].sum()
    ax.text(0.98, 0.95, f"总计 {total:,} 次", transform=ax.transAxes,
            ha="right", va="top", fontsize=10,
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#e8f4fd", alpha=0.8))
    
    plt.tight_layout()
    fig.savefig(out_dir / "recommendation_timeline.png", dpi=150, bbox_inches="tight")
    plt.close()


def plot_user_summary(data: dict, out_dir: Path):
    """图5：各用户统计对比。"""
    fb = data["feedback"]
    rec = data["recommendation"]
    
    users = sorted(fb["user_id"].unique())
    n_feedback = [len(fb[fb["user_id"] == u]) for u in users]
    n_recommendations = [len(rec[rec["user_id"] == u]) for u in users]
    tsv_means = [fb[fb["user_id"] == u]["tsv"].mean() if len(fb[fb["user_id"] == u]) > 0 else 0 for u in users]
    
    x = np.arange(len(users))
    width = 0.35
    
    fig, ax = plt.subplots(figsize=(max(8, len(users) * 3), 6))
    
    bars1 = ax.bar(x - width/2, n_recommendations, width, label="推荐次数", color="#4a90d9", alpha=0.8)
    bars2 = ax.bar(x + width/2, n_feedback, width, label="反馈条数", color="#e74c3c", alpha=0.8)
    
    # TSV 均值用折线
    ax2 = ax.twinx()
    ax2.plot(x, tsv_means, "o-", color="#27ae60", linewidth=2, label="平均 TSV", markersize=6)
    
    ax.set_xticks(x)
    ax.set_xticklabels([f"User {u}" for u in users], fontsize=10)
    ax.set_title("各用户统计对比", fontsize=14, fontweight="bold", pad=15)
    ax.set_ylabel("次数", fontsize=11)
    ax2.set_ylabel("平均 TSV (-2~+2)", fontsize=11)
    
    # 合并图例
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=9)
    
    plt.tight_layout()
    fig.savefig(out_dir / "user_summary_bar.png", dpi=150, bbox_inches="tight")
    plt.close()


def plot_delta_convergence(data: dict, out_dir: Path):
    """图6：个体 δ 随反馈条数变化（如果有 user_param 数据）。"""
    up = data["user_params"]
    
    if len(up) == 0 or "scope_key" not in up.columns:
        print("跳过：没有 user_param 数据")
        return
    
    # 筛选全局级参数
    global_params = up[up["scope_key"] == "global"].copy()
    
    if len(global_params) == 0:
        print("跳过：没有全局级参数记录")
        return
    
    fig, ax = plt.subplots(figsize=(10, 6))
    
    colors = {"#4a90d9", "#e74c3c", "#27ae60", "#f39c12", "#9b59b6"}
    
    for idx, uid in enumerate(sorted(global_params["user_id"].unique())):
        param_rows = global_params[global_params["user_id"] == uid].sort_values("updated_at")
        if len(param_rows) < 2:
            continue
        
        x_vals = list(range(1, len(param_rows) + 1))
        y_vals = param_rows["delta"].tolist()
        
        ax.plot(x_vals, y_vals, marker="o", linewidth=1.5, 
               label=f"User {uid}", color=list(colors)[idx % len(colors)], markersize=5)
    
    if len(ax.lines) > 0:
        ax.axhline(y=0, color="gray", linestyle="--", alpha=0.5, label="基线 (δ=0)")
        ax.set_title("个体 δ 随反馈条数的收敛趋势", fontsize=14, fontweight="bold", pad=15)
        ax.set_xlabel("反馈条数", fontsize=11)
        ax.set_ylabel("个性化参数 δ (clo)", fontsize=11)
        ax.legend(fontsize=9, loc="best")
        ax.grid(True, alpha=0.3)
        
        plt.tight_layout()
        fig.savefig(out_dir / "delta_convergence.png", dpi=150, bbox_inches="tight")
    else:
        print("跳过：没有足够多的参数记录")
    
    plt.close()


def plot_wore_recommended(data: dict, out_dir: Path):
    """图7：是否按推荐穿的比例。"""
    fb = data["feedback"]
    
    wore = fb["wore_recommended"].value_counts()
    
    fig, ax = plt.subplots(figsize=(6, 5))
    
    labels_map = {True: "按推荐穿的", False: "没按推荐穿的", None: "未注明"}
    labels = [labels_map.get(k, str(k)) for k in wore.index]
    values = wore.values
    colors = ["#27ae60", "#e74c3c", "#95a5a6"]
    
    wedges, texts, autotexts = ax.pie(values, labels=labels, autopct="%1.1f%%",
                                       colors=colors[:len(values)], startangle=90,
                                       textprops={"fontsize": 11})
    ax.set_title("是否按推荐穿", fontsize=14, fontweight="bold")
    
    plt.tight_layout()
    fig.savefig(out_dir / "feedback_by_wore_recommended.png", dpi=150, bbox_inches="tight")
    plt.close()


def main():
    parser = argparse.ArgumentParser(description="可视化用户反馈日志")
    parser.add_argument("--db", default=None, help="SQLite 数据库路径（默认自动查找 data/outfit_rec.db）")
    parser.add_argument("--output", default="../feedback_viz", help="输出目录")
    args = parser.parse_args()
    
    db_path = Path(args.db) if args.db else None
    if db_path is None:
        # 自动查找：优先当前工作目录，其次脚本所在目录的 data/
        for candidate in [Path("data/outfit_rec.db"), Path(__file__).parent.parent / "data" / "outfit_rec.db"]:
            if candidate.exists():
                db_path = candidate
                break
    if db_path is None or not db_path.exists():
        print(f"错误：数据库文件不存在。请指定 --db PATH")
        return
    
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"正在读取数据库: {db_path}")
    data = load_data(str(db_path))
    
    print(f"反馈记录: {len(data['feedback'])} 条")
    print(f"推荐记录: {len(data['recommendation'])} 条")
    print(f"用户数: {len(data['users'])}")
    
    # 导出 CSV
    print("\n导出 CSV...")
    export_csv(data, out_dir)
    
    # 生成图表
    print("生成图表...")
    plots = [
        ("feedback_timeline.png", plot_feedback_timeline),
        ("tsv_distribution.png", plot_tsv_distribution),
        ("user_activity_heatmap.png", plot_user_activity_heatmap),
        ("recommendation_timeline.png", plot_recommendation_timeline),
        ("user_summary_bar.png", plot_user_summary),
        ("delta_convergence.png", plot_delta_convergence),
        ("feedback_by_wore_recommended.png", plot_wore_recommended),
    ]
    
    for filename, plot_func in plots:
        try:
            plot_func(data, out_dir)
            print(f"  [OK] {filename}")
        except Exception as e:
            print(f"  [FAIL] {filename}: {e}")
    
    print(f"\n完成！所有文件保存在: {out_dir.absolute()}")
    print("可以直接粘贴到论文的「系统测试与用户评价」章节。")


if __name__ == "__main__":
    main()
