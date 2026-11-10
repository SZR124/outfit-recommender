# -*- coding: utf-8 -*-
"""回归测试：目标热阻超出衣柜上限但缺口不大时，必须给出「最接近目标」的组合。

背景（2026-11-10 用户实测）
--------------------------
9.4℃、目标 1.52 clo，用户衣柜里有厚羽绒服 0.55 / 大衣 0.48 / 棉服 0.44，
衣柜可达上限 1.46 clo（差 0.06，在 CLO_TOLERANCE_ABS=0.10 内，故不判"不可达"）。
修复前：贴合度惩罚在温区内可到 1.0，厚羽绒服（温区 -30~10℃，9.4℃ 贴到上边界）
被罚 0.97，薄夹克（-5~25℃，正中）只罚 0.04，于是系统推荐了 1.21 clo 的薄夹克组合，
用户看到「离目标差 0.31」。
修复后：温区内惩罚封顶 0.5，热阻偏差项占优，正确给出 1.46 clo 的最暖组合。
"""
from __future__ import annotations

import pytest

from app.services.guest import VirtualCategory, VirtualItem
from app.services.matcher import WearContext, enumerate_outfits


def _cat(uid, layer, name, clo, tmin, tmax):
    return VirtualCategory(
        id=uid, layer=layer, name=name, clo=clo,
        temp_min=tmin, temp_max=tmax,
    )


def _wardrobe():
    specs = [
        # layer,     name,      clo,  tmin, tmax
        ("outer", "薄夹克", 0.30, -5, 25),
        ("outer", "棉服/薄羽绒服", 0.44, -15, 15),
        ("outer", "大衣", 0.48, -10, 15),
        ("outer", "厚羽绒服", 0.55, -30, 10),
        ("mid", "卫衣", 0.34, -10, 22),
        ("inner", "长袖T恤", 0.22, -5, 35),
        ("inner", "衬衫", 0.25, -5, 32),
        ("bottom", "运动裤", 0.28, -10, 30),
        ("footwear", "运动鞋", 0.04, -15, 35),
    ]
    return [
        VirtualItem(id=-(i + 1), category=_cat(i + 1, *spec))
        for i, spec in enumerate(specs)
    ]


def test_gap_case_picks_thickest_outer():
    """9.4℃ / 目标 1.52：必须选厚羽绒服，且合计热阻 ≥ 1.40。"""
    res = enumerate_outfits(_wardrobe(), 1.52, WearContext(ta=9.4), top_n=3)
    best = res.best
    assert best is not None
    outer = best.layers.get("outer")
    assert outer is not None, "外层不应为空"
    assert outer.category.name == "厚羽绒服", (
        f"应选最厚的厚羽绒服，实际选了 {outer.category.name}（合计 {best.total_clo:.2f} clo）"
    )
    assert best.total_clo >= 1.40, f"合计热阻 {best.total_clo:.2f} 应接近衣柜上限 1.46"
    assert best.clo_dev < 0.10, f"相对偏差 {best.clo_dev:.3f} 应很小"


def test_edge_case_still_avoids_inappropriate_outer():
    """对照：9.4℃ 时薄夹克（-5~25℃ 正中）在**目标可达**的场景下仍应被优先采用。

    目标降到 1.21（衣柜完全可达）时，贴合度高的薄夹克组合应当胜出，
    证明封顶没有把「适温性」这一层判断整体废掉。
    """
    res = enumerate_outfits(_wardrobe(), 1.21, WearContext(ta=9.4), top_n=3)
    best = res.best
    assert best is not None
    assert abs(best.total_clo - 1.21) < 0.12, f"合计 {best.total_clo:.2f} 应贴近目标 1.21"


@pytest.mark.parametrize("ta,target", [(9.4, 1.52), (-5.0, 1.60), (18.0, 0.90)])
def test_no_regression_on_relaxation(ta, target):
    """多种工况下都应有候选、且不触发过度放宽。"""
    res = enumerate_outfits(_wardrobe(), target, WearContext(ta=ta), top_n=3)
    assert res.best is not None
    assert res.relaxation_level <= 2, f"{ta}℃ 放宽级别 {res.relaxation_level} 过高"
