"""
搭配搜索单元测试

运行：
    python tests/test_matcher.py

覆盖两处近期修复：
  1. 适合度惩罚不能饱和——超出温区必须按幅度递增，否则约束放宽时
     反季节单品会漏进候选（实测 33℃ 推荐「保暖内衣」）。
  2. 候选多样性与兜底补齐——纯按分数取 Top-N 会得到「只换一件」的
     近似重复；严格合格者不足时还需从略超热阻容差的组合里补齐，
     否则衣柜偏薄时会出现「只有一种推荐」。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.matcher import (  # noqa: E402
    CLO_FILL_WINDOW,
    CLO_TOLERANCE_ABS,
    MIN_LAYER_DIFF,
    OutfitCandidate,
    ScoringWeights,
    WearContext,
    _pick_diverse,
    _suitability_penalty,
    enumerate_outfits,
)


# ------------------------------------------------------------------
# 轻量替身：matcher 只依赖接口，不依赖 ORM 类型
# ------------------------------------------------------------------
class _Cat:
    def __init__(self, name, layer, clo, tmin, tmax, wind=False, water=False):
        self.name, self.layer, self.clo = name, layer, clo
        self.temp_min, self.temp_max = tmin, tmax
        self.windproof, self.waterproof = wind, water


class _Item:
    def __init__(self, iid, cat):
        self.id, self.category = iid, cat
        self.active, self.clo_override = True, None

    @property
    def effective_clo(self):
        return self.category.clo

    @property
    def is_windproof(self):
        return self.category.windproof

    @property
    def is_waterproof(self):
        return self.category.waterproof


def wardrobe() -> list[_Item]:
    """一套覆盖冷热两端的测试衣柜。"""
    spec = [
        ("无袖背心", "inner", 0.12, 15, 45),
        ("短袖T恤", "inner", 0.17, 5, 45),
        ("长袖T恤", "inner", 0.22, -5, 35),
        ("保暖内衣", "inner", 0.20, -20, 15),
        ("卫衣", "mid", 0.34, -10, 22),
        ("抓绒衣", "mid", 0.36, -15, 18),
        ("薄夹克", "outer", 0.30, -5, 25),
        ("厚羽绒服", "outer", 0.55, -30, 10),
        ("短裤", "bottom", 0.08, 15, 45),
        ("薄长裤", "bottom", 0.15, -5, 35),
        ("加绒裤", "bottom", 0.30, -30, 15),
        ("凉鞋", "footwear", 0.02, 18, 45),
        ("运动鞋", "footwear", 0.04, -15, 35),
        ("靴子", "footwear", 0.10, -25, 20),
    ]
    return [_Item(i + 1, _Cat(*s)) for i, s in enumerate(spec)]


# ==================================================================
class TestSuitabilityPenalty(unittest.TestCase):
    """温区外的惩罚必须随超出幅度增长，不能饱和。"""

    def _pen(self, cat, ta):
        return _suitability_penalty(_Item(1, cat), ta)

    def test_penalty_grows_with_overshoot(self):
        warm = _Cat("保暖内衣", "inner", 0.20, -20, 15)
        near = self._pen(warm, 16)     # 超出 1℃
        mid = self._pen(warm, 20)      # 超出 5℃
        far = self._pen(warm, 28)      # 超出 13℃
        self.assertLess(near, mid)
        self.assertLess(mid, far)
        self.assertGreater(far, 1.0, "温区外惩罚必须能超过 1，否则与贴边等价")

    def test_in_range_penalty_within_unit(self):
        cat = _Cat("短袖T恤", "inner", 0.17, 5, 45)
        for ta in (5, 15, 25, 35, 45):
            self.assertLessEqual(self._pen(cat, ta), 1.0 + 1e-12)
            self.assertGreaterEqual(self._pen(cat, ta), 0.0)

    def test_center_of_range_is_zero(self):
        cat = _Cat("测试", "inner", 0.20, 0, 20)
        self.assertAlmostEqual(self._pen(cat, 10), 0.0, places=9)

    def test_out_of_range_item_never_wins_against_in_range(self):
        """
        回归：33℃ 时「保暖内衣」不应被选中。

        修正前温区外固定罚 1.0，与贴边等价，导致约束放宽到 2 级时
        （温区硬约束被放弃）反季节单品漏进候选。
        """
        items = wardrobe()
        ctx = WearContext(ta=33.0)
        m = enumerate_outfits(items, 0.20, ctx, top_n=3)
        names = [it.category.name
                 for c in m.candidates for it in c.layers.values() if it is not None]
        self.assertNotIn("保暖内衣", names,
                         f"33℃ 不应推荐保暖内衣，实际候选：{names}")


# ==================================================================
class TestCandidateDiversity(unittest.TestCase):
    """候选之间必须有实质差异，且数量要够。"""

    # _layer_diff 按单品 id 比较（真实系统中每件衣物 id 唯一），
    # 因此测试替身必须让不同名称拿到不同 id，否则会被误判为同一件。
    _IDS: dict[str, int] = {}

    @classmethod
    def _id_for(cls, name: str) -> int:
        if name not in cls._IDS:
            cls._IDS[name] = len(cls._IDS) + 1
        return cls._IDS[name]

    def _mk(self, spec: dict, score: float, total: float = 0.5) -> OutfitCandidate:
        items = {k: _Item(self._id_for(v), _Cat(v, k, 0.2, -30, 45))
                 for k, v in spec.items()}
        return OutfitCandidate(items, total, 0.0, score, {})

    def test_prefers_layer_diversity(self):
        base = {"inner": "A", "bottom": "B", "footwear": "C"}
        near = self._mk({"inner": "A2", "bottom": "B", "footwear": "C"}, -0.10)
        far = self._mk({"inner": "X", "bottom": "Y", "footwear": "Z"}, -0.60)
        picked = _pick_diverse([self._mk(base, -0.05), near, far], 2)
        self.assertEqual(len(picked), 2)
        self.assertIs(picked[1], far,
                      "层级差异更大的候选应优先于分数更高但近似重复的候选")

    def test_fills_to_top_n_when_diversity_impossible(self):
        base = {"inner": "A", "bottom": "B", "footwear": "C"}
        cands = [self._mk(base, -0.05)]
        for i in range(3):
            cands.append(self._mk({"inner": f"A{i}", "bottom": "B", "footwear": "C"},
                                  -0.1 * (i + 1)))
        picked = _pick_diverse(cands, 3)
        self.assertEqual(len(picked), 3, "差异不足时也必须凑满 top_n")

    def test_never_exceeds_available(self):
        cands = [self._mk({"inner": "A", "bottom": "B", "footwear": "C"}, -0.05)]
        self.assertEqual(len(_pick_diverse(cands, 3)), 1)


# ==================================================================
class TestFillerCandidates(unittest.TestCase):
    """
    严格合格者不足时，用略超热阻容差的组合补齐。

    回归背景：某账号衣柜缺薄件，27.9℃ 下满足严格容差的组合只有 1 种，
    页面便只显示一张卡片、折叠区还因候选数为 1 而隐藏，
    用户看到的现象是「只有一种推荐」。
    """

    def test_thin_wardrobe_still_yields_top_n(self):
        thin = [
            _Item(1, _Cat("短袖T恤", "inner", 0.17, 5, 45)),
            _Item(2, _Cat("长袖T恤", "inner", 0.22, -5, 35)),
            _Item(3, _Cat("衬衫", "inner", 0.25, -5, 32)),
            _Item(4, _Cat("短裤", "bottom", 0.08, 15, 45)),
            _Item(5, _Cat("薄长裤", "bottom", 0.15, -5, 35)),
            _Item(6, _Cat("运动鞋", "footwear", 0.04, -15, 35)),
            _Item(7, _Cat("靴子", "footwear", 0.10, -25, 20)),
        ]
        ctx = WearContext(ta=27.9)
        m = enumerate_outfits(thin, 0.20, ctx, top_n=3)
        self.assertEqual(len(m.candidates), 3,
                         f"薄衣柜也应给出 3 个候选，实际 {len(m.candidates)}")
        self.assertEqual(m.relaxation_level, 0,
                         "补齐用的是容差内的候补，不应把放宽级别抬高")

    def test_filler_respects_temperature_constraint(self):
        """兜底候选仍须通过温区硬约束，不得把保暖内衣补进来。"""
        thin = [
            _Item(1, _Cat("短袖T恤", "inner", 0.17, 5, 45)),
            _Item(2, _Cat("保暖内衣", "inner", 0.20, -20, 15)),
            _Item(3, _Cat("短裤", "bottom", 0.08, 15, 45)),
            _Item(4, _Cat("运动鞋", "footwear", 0.04, -15, 35)),
        ]
        m = enumerate_outfits(thin, 0.20, WearContext(ta=27.9), top_n=3)
        names = [it.category.name
                 for c in m.candidates for it in c.layers.values() if it is not None]
        self.assertNotIn("保暖内衣", names)

    def test_filler_window_is_bounded(self):
        """偏离过大的组合不应被补进来。"""
        thin = [
            _Item(1, _Cat("短袖T恤", "inner", 0.17, 5, 45)),
            _Item(2, _Cat("短裤", "bottom", 0.08, 15, 45)),
            _Item(3, _Cat("凉鞋", "footwear", 0.02, 18, 45)),
            _Item(4, _Cat("厚羽绒服", "outer", 0.55, -30, 10)),
            _Item(5, _Cat("加绒裤", "bottom", 0.30, -30, 15)),
        ]
        m = enumerate_outfits(thin, 0.20, WearContext(ta=27.9), top_n=3)
        for c in m.candidates:
            self.assertLessEqual(
                abs(c.total_clo - 0.20), CLO_FILL_WINDOW + 1e-9,
                f"候选热阻 {c.total_clo:.2f} 超出兜底窗口 "
                f"{CLO_FILL_WINDOW}（目标 0.20）")


if __name__ == "__main__":
    unittest.main(verbosity=2)
