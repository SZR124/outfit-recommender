"""用固定衣柜测量搭配搜索，在不同版本上用同一脚本对照候选及缺口。"""
import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.matcher import LAYER_ORDER, WearContext, enumerate_outfits


def wardrobe(size):
    with (ROOT / "data/garment_categories.csv").open(encoding="utf-8-sig") as source:
        rows = list(csv.DictReader(source))
    items = []
    for layer in LAYER_ORDER:
        categories = [row for row in rows if row["layer"] == layer]
        for index in range(size // len(LAYER_ORDER)):
            row = categories[index % len(categories)]
            category = SimpleNamespace(layer=layer, name=row["name"],
                                       temp_min=float(row["temp_min"]), temp_max=float(row["temp_max"]))
            items.append(SimpleNamespace(id=len(items) + 1, nickname=None, category=category,
                                         active=True, effective_clo=float(row["clo"]),
                                         is_windproof=row["windproof"] == "1",
                                         is_waterproof=row["waterproof"] == "1"))
    return items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat 必须大于零")
    for size in (20, 50, 100):
        items = wardrobe(size)
        times = []
        for _ in range(args.repeat):
            start = time.perf_counter()
            result = enumerate_outfits(items, 0.30, WearContext(ta=33))
            times.append(1000 * (time.perf_counter() - start))
        print(json.dumps(dict(size=size, median_ms=round(statistics.median(times), 2),
                              searched=result.searched_combinations, level=result.relaxation_level,
                              keys=[c.key for c in result.candidates], gap=result.gap_hint),
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
