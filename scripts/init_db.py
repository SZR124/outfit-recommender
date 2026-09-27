"""
数据库初始化脚本

用法：
    python scripts/init_db.py            # 建表 + 灌入服装类别字典
    python scripts/init_db.py --reset    # 先删除所有表再重建（会清空数据！）
    python scripts/init_db.py --demo     # 额外创建一个演示用户与衣柜

服装类别字典来源：data/garment_categories.csv
其中 clo 值口径遵循 ISO 9920，逐行记录了 clo_source。
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

# 使脚本可直接运行（把项目根目录加入 sys.path）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from app.db import Base, engine, init_db, session_scope  # noqa: E402
from app.models import GarmentCategory, User, WardrobeItem  # noqa: E402


def seed_categories(verbose: bool = False) -> int:
    """
    从 CSV 读取服装类别字典并写入数据库（幂等：已存在则更新）。

    返回写入/更新的记录数。
    """
    csv_path = config.BaseConfig.GARMENT_CSV
    if not csv_path.exists():
        raise FileNotFoundError(f"未找到服装类别数据文件：{csv_path}")

    count = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    with session_scope() as s:
        for row in rows:
            name = (row.get("name") or "").strip()
            if not name:
                continue
            cat = s.query(GarmentCategory).filter_by(name=name).one_or_none()
            if cat is None:
                cat = GarmentCategory(name=name)
                s.add(cat)

            cat.layer = row["layer"].strip()
            cat.clo = float(row["clo"])
            cat.temp_min = float(row["temp_min"])
            cat.temp_max = float(row["temp_max"])
            cat.windproof = bool(int(row.get("windproof") or 0))
            cat.waterproof = bool(int(row.get("waterproof") or 0))
            cat.clo_source = (row.get("clo_source") or "").strip() or None
            cat.sort_order = int(row.get("sort_order") or 0)
            count += 1

    if verbose:
        print(f"  已写入服装类别：{count} 条")
    return count


def create_demo_user(username: str = "demo", password: str = "demo123") -> None:
    """
    创建演示用户并套用一套基础衣柜，便于快速验证功能。

    衣柜清单直接复用 guest.DEFAULT_WARDROBE（服装字典全部 26 类），
    避免两处各维护一份——早先这里只有 12 件且与访客衣柜不一致，
    实测有 56.4% 的工况触发约束放宽，默认体验因此偏差。
    """
    from werkzeug.security import generate_password_hash

    from app.services.guest import DEFAULT_WARDROBE

    demo_items = list(DEFAULT_WARDROBE)

    with session_scope() as s:
        user = s.query(User).filter_by(username=username).one_or_none()
        if user is None:
            user = User(
                username=username,
                password_hash=generate_password_hash(password),
                city_name="金华",
            )
            s.add(user)
            s.flush()
            print(f"  已创建演示用户：{username} / {password}")

        existing = {
            r.category_id
            for r in s.query(WardrobeItem.category_id).filter_by(user_id=user.id).all()
        }
        added = 0
        for name in demo_items:
            cat = s.query(GarmentCategory).filter_by(name=name).one_or_none()
            if cat is None or cat.id in existing:
                continue
            s.add(WardrobeItem(user_id=user.id, category_id=cat.id, active=True))
            added += 1
        print(f"  已为演示用户添加 {added} 件衣物")


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化数据库")
    parser.add_argument("--reset", action="store_true", help="删除所有表后重建（清空数据）")
    parser.add_argument("--demo", action="store_true", help="创建演示用户与衣柜")
    args = parser.parse_args()

    print("=" * 62)
    print("数据库初始化")
    print("=" * 62)
    print(f"  数据库：{config.BaseConfig.DATABASE_URL}")

    if args.reset:
        print("  ⚠️  --reset：正在删除现有表 ...")
        Base.metadata.drop_all(engine)

    init_db()
    print("  建表完成")

    n = seed_categories(verbose=True)
    print(f"  服装类别字典就绪（共 {n} 类）")

    if args.demo:
        create_demo_user()

    print("完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
