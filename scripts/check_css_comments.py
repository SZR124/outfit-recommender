"""检查 CSS 里是否存在嵌套注释（CSS 注释不能嵌套，会把后面的规则吞掉）。"""
from __future__ import annotations

import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

from pathlib import Path

ROOT = Path(r"D:\dsh\bishe\outfit-recommender\app\static\css")
bad_total = 0
for p in sorted(ROOT.glob("*.css")):
    t = p.read_text(encoding="utf-8")
    bad = []
    for m in re.finditer(r"/\*[\s\S]*?\*/", t):
        if "/*" in m.group(0)[2:]:
            line = t[: m.start()].count("\n") + 1
            bad.append((line, " ".join(m.group(0).split())[:70]))
    if bad:
        bad_total += len(bad)
        print(f"  {p.name}:")
        for line, txt in bad:
            print(f"    L{line}: {txt}")
if bad_total == 0:
    print("  ✓ 所有 CSS 都没有嵌套注释")
else:
    print(f"  ✗ 共 {bad_total} 处嵌套注释")
sys.exit(1 if bad_total else 0)
