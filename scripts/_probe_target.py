"""排查目标热阻是否偏高（临时脚本）"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.thermal import pmv_iso7730, solve_optimal_clo

print("=== PMV=0 所需 clo（rh=60, met=1.1）===")
print(f"{'ta':>5}" + "".join(f"{'vr=' + str(v):>10}" for v in (0.1, 0.2, 0.5, 1.0)))
for ta in (0, 5, 10, 12, 15, 20, 25, 30):
    row = f"{ta:>5}"
    for vr in (0.1, 0.2, 0.5, 1.0):
        r = solve_optimal_clo(ta=float(ta), vr=vr, rh=60.0, met=1.1)
        row += f"{r.target_clo:>10.2f}"
    print(row)

print("\n=== 12℃ 下不同着装热阻的 PMV（vr=0.2, met=1.1）===")
for c in (0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0):
    print(f"  clo={c:>4}  PMV={pmv_iso7730(12, 12, 0.2, 60, 1.1, c):+.3f}")

print("\n=== 参考：ASHRAE 55 表 B2 中 2.96 clo 是什么概念 ===")
print("  表 B2 最高档为 'Walking suit + overcoat' 等约 1.85 clo，")
print("  厚羽绒服在本项目字典中为 0.55 clo。2.96 clo 远超现实着装范围。")

print("\n=== 我方字典能达到的最大组合热阻 ===")
import csv

total = 0.0
with (ROOT / "data" / "garment_categories.csv").open(encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
by_layer: dict[str, float] = {}
for r in rows:
    by_layer[r["layer"]] = max(by_layer.get(r["layer"], 0.0), float(r["clo"]))
for k, v in by_layer.items():
    print(f"  {k:<10} 最厚 {v:.2f} clo")
print(f"  各层最厚相加 = {sum(by_layer.values()):.2f} clo")
