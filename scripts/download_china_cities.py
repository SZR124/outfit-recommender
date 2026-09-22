"""
下载并转换中国城市坐标数据

数据来源
--------
88250/city-geo —— 中国城市经纬度数据
    https://github.com/88250/city-geo
    许可证：木兰宽松许可证第 2 版（Mulan PSL v2，允许自由使用与修改）
    容量：3337 条，覆盖省 / 地级市 / 区县三级

为什么要用本地数据而非在线地名库
--------------------------------
本项目原先依赖 Open-Meteo 的地理编码接口（底层为 GeoNames），
但实测其对中国地名的支持存在三处硬伤：

  1. 带行政区划后缀的地名搜不到 —— 「北京市」「朝阳区」均返回 0 条
  2. 结果里混入大量自然村 —— 搜「西安」10 条有 8 条是人口为 0 的村庄，
     搜「吉林」7 条全是同名村庄（台北、广西、重庆…）
  3. 覆盖缺失与错标 —— 「临安」无结果，而吉林市被返回成「长春」

本方案改为**本地检索为主、在线接口为辅**：
本地库覆盖全国三级行政区划，检索快、离线可用、结果准确；
在线接口仅用于本地库未收录的地名（如国外城市）。

用法
----
    python scripts/download_china_cities.py
产物
----
    data/china_cities.csv    name,admin,parent,level,latitude,longitude,full
"""

from __future__ import annotations

import base64
import csv
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "china_cities.csv"
API = "https://api.github.com/repos/88250/city-geo"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def _get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _fetch_data_json() -> list[dict]:
    """经 GitHub Blobs API 取 data.json（raw.githubusercontent.com 国内不可达）。"""
    meta = json.loads(_get(f"{API}/contents/data.json", timeout=60))
    blob = json.loads(_get(f"{API}/git/blobs/{meta['sha']}", timeout=300))
    return json.loads(base64.b64decode(blob["content"]).decode("utf-8"))


def _clean(s: str) -> str:
    return (s or "").strip()


def convert(rows: list[dict]) -> list[dict]:
    """把原始三级结构拍平成便于检索的记录。"""
    out: list[dict] = []
    for r in rows:
        province = _clean(r.get("province"))
        city = _clean(r.get("city"))
        area = _clean(r.get("area"))
        try:
            lat = round(float(r["lat"]), 6)
            lon = round(float(r["lng"]), 6)
        except (KeyError, TypeError, ValueError):
            continue

        # 直辖市的 city 字段为「市辖区」，此时地名应取省名（如「北京市」）
        if city == "市辖区" and not area:
            name, level, parent = province, "province", ""
        elif area:
            name, level, parent = area, "district", city
        elif city:
            name, level, parent = city, "city", ""
        else:
            continue

        if not name:
            continue

        full = "".join(x for x in (province, "" if city == "市辖区" else city, area) if x)
        out.append({
            "name": name,
            "admin": province,
            "parent": parent,
            "level": level,
            "latitude": lat,
            "longitude": lon,
            "full": full,
        })
    return out


def main() -> int:
    print("=" * 70)
    print("下载中国城市坐标数据（88250/city-geo，木兰宽松许可证 v2）")
    print("=" * 70)

    if OUT.exists():
        print(f"  已存在 {OUT.relative_to(ROOT)}，如需更新请先删除该文件")
        return 0

    try:
        rows = _fetch_data_json()
    except Exception as e:  # noqa: BLE001
        print(f"  下载失败：{type(e).__name__}: {e}")
        return 1

    print(f"  原始记录：{len(rows):,} 条")

    recs = convert(rows)
    by_level: dict[str, int] = {}
    for r in recs:
        by_level[r["level"]] = by_level.get(r["level"], 0) + 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "admin", "parent", "level",
                                          "latitude", "longitude", "full"])
        w.writeheader()
        w.writerows(recs)

    print(f"  转换后：{len(recs):,} 条")
    for lv, n in sorted(by_level.items()):
        print(f"      {lv:<10} {n:>5,}")
    print(f"  已写入 {OUT.relative_to(ROOT)}  ({OUT.stat().st_size/1024:.0f} KB)")
    print()
    print("  抽查：")
    for target in ("东城区", "杭州市", "义乌市", "临安区", "北京市"):
        hit = next((r for r in recs if r["name"] == target), None)
        if hit:
            print(f"      {target:<8} {hit['latitude']:.4f}, {hit['longitude']:.4f}   {hit['full']}")
        else:
            print(f"      {target:<8} 未收录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
