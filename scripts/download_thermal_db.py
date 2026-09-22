"""
下载 ASHRAE Global Thermal Comfort Database II

为什么数据集不入版本库
----------------------
该数据集约 2.9 MB（压缩后），且属第三方公开数据，随仓库分发不合适。
改为提供本脚本按需下载，保证实验可复现。

数据说明
--------
ASHRAE Global Thermal Comfort Database II v2.1.0
    Center for the Built Environment, University of California, Berkeley
    109,033 条现场热舒适调研记录，含真实着装热阻 (clo) 与热感觉投票
    项目主页：https://github.com/CenterForTheBuiltEnvironment/ashrae-db-II

下载方式说明
------------
国内网络环境下 raw.githubusercontent.com 通常不可达（DNS 解析失败），
而 api.github.com 可达。因此本脚本走 **GitHub Git Blobs API**：
先经 contents 接口取文件 SHA，再经 git/blobs 接口取 base64 内容。

用法
----
    python scripts/download_thermal_db.py
"""

from __future__ import annotations

import base64
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "thermal_db"
API = "https://api.github.com/repos/CenterForTheBuiltEnvironment/ashrae-db-II"
SUBDIR = "v2.1.0"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def _get(url: str, timeout: int = 60):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 68)
    print("下载 ASHRAE Global Thermal Comfort Database II")
    print("=" * 68)

    # 列出目录，找到目标文件
    try:
        items = json.loads(_get(f"{API}/contents/{SUBDIR}"))
    except Exception as e:  # noqa: BLE001
        print(f"  无法访问 GitHub API：{type(e).__name__}: {e}")
        print("  请检查网络，或手动从项目主页下载后放入 data/thermal_db/")
        return 1

    targets = [i for i in items if i["name"].endswith(".csv.gz")]
    if not targets:
        print("  未找到 .csv.gz 文件")
        return 1

    for it in targets:
        name = it["name"]
        out = OUT_DIR / name
        size_mb = it["size"] / 1024 / 1024

        if out.exists():
            print(f"  [跳过] {name} 已存在（{out.stat().st_size/1024/1024:.1f} MB）")
            continue

        print(f"  [下载] {name}  {size_mb:.1f} MB")
        print(f"         SHA {it['sha'][:12]}...")

        try:
            # 走 blobs 接口：raw.githubusercontent.com 在国内常不可达
            blob = json.loads(_get(f"{API}/git/blobs/{it['sha']}", timeout=300))
            if blob.get("encoding") != "base64":
                print(f"         意外编码：{blob.get('encoding')}")
                return 1
            raw = base64.b64decode(blob["content"])
            out.write_bytes(raw)
            print(f"         完成，写入 {out.relative_to(ROOT)}  ({len(raw)/1024/1024:.1f} MB)")
        except Exception as e:  # noqa: BLE001
            print(f"         失败：{type(e).__name__}: {e}")
            return 1

    print()
    print("=" * 68)
    print("下一步：python scripts/explore_thermal_db.py     # 数据探查")
    print("        python scripts/train_correction_model.py # 训练与实验")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
