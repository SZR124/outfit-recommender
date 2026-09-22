"""
访客模式 —— 未登录用户的基础穿搭推荐

设计考虑
--------
要求「不登录也能拿到基础推荐」，但同时又不能让未登录用户直接使用
个性化功能。因此设计如下：

    · 访客使用一套**系统预置的通用衣柜**（覆盖四季基础款），
      走与登录用户完全相同的推荐链路（PMV 反解 + 组合枚举 + 配件提示）
    · 差异仅在两点：不含个性化热阻修正（δ=0）、结果不落库
    · 页面上给出「登录后可用自己的衣柜并获得个性化推荐」的引导

实现要点
--------
访客没有持久化的衣柜记录，因此这里用**轻量虚拟对象**替代 ORM 对象。
虚拟对象实现与 WardrobeItem 相同的接口（effective_clo / is_windproof 等），
使得搭配搜索算法无需为访客模式做任何分支判断——算法只依赖接口，不依赖具体类型。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models import (
    LAYER_BOTTOM,
    LAYER_FOOTWEAR,
    LAYER_INNER,
    LAYER_MID,
    LAYER_OUTER,
)

# 访客默认衣柜：覆盖四季基础款，保证任何温度区间都有可行解
# 名称需与 data/garment_categories.csv 中的类别名称一致
DEFAULT_WARDROBE: tuple[str, ...] = (
    # 内层
    "短袖T恤",
    "长袖T恤",
    "衬衫",
    "保暖内衣",
    # 中层
    "薄毛衣",
    "卫衣",
    "抓绒衣",
    # 外层
    "薄夹克",
    "棉服/薄羽绒服",
    "厚羽绒服",
    # 下装
    "短裤",
    "薄长裤",
    "牛仔裤",
    "加绒裤",
    # 鞋履
    "运动鞋",
    "靴子",
)


@dataclass
class VirtualCategory:
    """与 GarmentCategory 接口一致的轻量类别对象。"""

    id: int
    layer: str
    name: str
    clo: float
    temp_min: float
    temp_max: float
    windproof: bool = False
    waterproof: bool = False


@dataclass
class VirtualItem:
    """
    与 WardrobeItem 接口一致的轻量单品对象。

    搭配搜索算法只依赖以下接口，因此虚拟对象可以直接传入：
        active / category.layer / category.temp_min / category.temp_max
        effective_clo / is_windproof / is_waterproof / id / nickname
    """

    id: int
    category: VirtualCategory
    nickname: str | None = None
    active: bool = True
    windproof: bool | None = None
    waterproof: bool | None = None
    clo_override: float | None = None
    feedback_cnt: int = 0

    @property
    def effective_clo(self) -> float:
        if self.clo_override is not None:
            return self.clo_override
        return self.category.clo

    @property
    def is_windproof(self) -> bool:
        return bool(self.windproof if self.windproof is not None else self.category.windproof)

    @property
    def is_waterproof(self) -> bool:
        return bool(self.waterproof if self.waterproof is not None else self.category.waterproof)


def default_wardrobe(session) -> list[VirtualItem]:
    """
    构造访客的预置衣柜。

    从数据库读取服装类别字典，组装为虚拟单品列表。
    若某个类别在字典中不存在（数据未初始化），则自动跳过，不影响其余类别。
    """
    from app.models import GarmentCategory

    names = list(DEFAULT_WARDROBE)
    rows = (
        session.query(GarmentCategory)
        .filter(GarmentCategory.name.in_(names))
        .all()
    )
    by_name = {r.name: r for r in rows}

    items: list[VirtualItem] = []
    for idx, name in enumerate(names):
        cat = by_name.get(name)
        if cat is None:
            continue
        vcat = VirtualCategory(
            id=cat.id,
            layer=cat.layer,
            name=cat.name,
            clo=cat.clo,
            temp_min=cat.temp_min,
            temp_max=cat.temp_max,
            windproof=bool(cat.windproof),
            waterproof=bool(cat.waterproof),
        )
        # 负数 id 避免与真实衣柜记录冲突，便于前端区分
        items.append(VirtualItem(id=-(idx + 1), category=vcat))

    return items


def guest_wardrobe_summary(items: list[VirtualItem]) -> dict[str, int]:
    """按层级统计访客衣柜构成，用于页面展示。"""
    summary = {
        LAYER_INNER: 0,
        LAYER_MID: 0,
        LAYER_OUTER: 0,
        LAYER_BOTTOM: 0,
        LAYER_FOOTWEAR: 0,
    }
    for it in items:
        if it.category.layer in summary:
            summary[it.category.layer] += 1
    return summary
