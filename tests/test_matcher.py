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
    ATTRIBUTE_MAX_TA,
    CLO_FILL_WINDOW,
    CLO_TOLERANCE_ABS,
    MIN_LAYER_DIFF,
    OutfitCandidate,
    ScoringWeights,
    WearContext,
    _pick_diverse,
    _suitability_penalty,
    build_context,
    enumerate_outfits,
    needs_waterproof,
    needs_windproof,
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


class TestGapHint(unittest.TestCase):
    """
    缺口提示必须依据「衣柜能否达到目标」，而不是「最终选中哪套搭配」。

    回归背景：用户衣柜里有厚羽绒服，却收到
    「当前衣柜最保暖的组合热阻约 1.15 clo，低于目标 1.30 clo，
      建议添置一件厚羽绒服」——而该衣柜实际能达到 1.56 clo。
    原因是提示用了最佳候选的热阻冒充衣柜上限；而最佳候选是按综合打分
    选出的，可能明显低于真实上限（10℃ 时厚羽绒服恰好贴在其适温上限，
    被适合度惩罚降权而落选）。
    """

    # 冬季衣柜：能凑到 0.55 + 0.36 + 0.25 + 0.30 + 0.10 = 1.56 clo
    WINTER = [
        ("衬衫", "inner", 0.25, -5, 32),
        ("抓绒衣", "mid", 0.36, -15, 18),
        ("厚羽绒服", "outer", 0.55, -30, 10),
        ("加绒裤", "bottom", 0.30, -30, 15),
        ("靴子", "footwear", 0.10, -25, 20),
    ]

    def _items(self, spec):
        return [_Item(i + 1, _Cat(n, ly, c, lo, hi))
                for i, (n, ly, c, lo, hi) in enumerate(spec)]

    def _run(self, spec, ta, target):
        return enumerate_outfits(self._items(spec), target,
                                 WearContext(ta=ta), top_n=3)

    def test_no_gap_when_wardrobe_reaches_target(self):
        """衣柜上限高于目标时不得报缺口，哪怕选中搭配偏轻。"""
        m = self._run(self.WINTER, 10.0, 1.30)
        self.assertIsNone(
            m.gap_hint,
            f"衣柜可达 1.56 clo 高于目标 1.30，不应报缺口；实际：{m.gap_hint}",
        )

    def test_gap_hint_reports_wardrobe_max_not_chosen_outfit(self):
        """衣柜确实不足时，提示里的数值必须是衣柜上限。"""
        thin = [
            ("长袖T恤", "inner", 0.22, -5, 35),
            ("薄夹克", "outer", 0.30, -5, 25),
            ("薄长裤", "bottom", 0.15, -5, 35),
            ("运动鞋", "footwear", 0.04, -15, 35),
        ]
        m = self._run(thin, 10.0, 1.30)
        self.assertIsNotNone(m.gap_hint, "衣柜上限 0.71 远低于目标 1.30，应报缺口")
        # 0.22 + 0.30 + 0.15 + 0.04 = 0.71
        self.assertIn("0.71", m.gap_hint,
                      f"提示应给出衣柜上限 0.71；实际：{m.gap_hint}")

    def test_gap_hint_lists_per_layer_maxima(self):
        """提示应列出各层最厚值，便于用户看出短板在哪一层。"""
        thin = [
            ("长袖T恤", "inner", 0.22, -5, 35),
            ("薄夹克", "outer", 0.30, -5, 25),
            ("薄长裤", "bottom", 0.15, -5, 35),
            ("运动鞋", "footwear", 0.04, -15, 35),
        ]
        hint = self._run(thin, 10.0, 1.30).gap_hint or ""
        for label in ("外层", "内层", "下装", "鞋履"):
            self.assertIn(label, hint, f"提示缺少「{label}」的明细")

    def test_gap_hint_ignores_items_outside_temp_range(self):
        """
        衣柜上限只统计当前温区内可穿的衣物。

        否则夏天会因为「衣柜里有厚羽绒服」而认为保暖能力充足，
        掩盖真实的缺口。
        """
        spec = [
            ("短袖T恤", "inner", 0.17, 5, 45),
            ("短裤", "bottom", 0.08, 15, 45),
            ("运动鞋", "footwear", 0.04, -15, 35),
            ("厚羽绒服", "outer", 0.55, -30, 10),   # 28℃ 不可穿
            ("抓绒衣", "mid", 0.36, -15, 18),        # 28℃ 不可穿
        ]
        m = self._run(spec, 28.0, 0.60)
        cls = [c.total_clo for c in m.candidates]
        self.assertTrue(cls)
        # 28℃ 下可用最厚组合仅 0.17 + 0.08 + 0.04 = 0.29
        hint = m.gap_hint or ""
        self.assertIn("0.29", hint,
                      f"28℃ 下厚羽绒服不可穿，上限应为 0.29；实际：{hint}")


class TestAttributeTemperatureLimit(unittest.TestCase):
    """
    防风/防水的温度上限。

    回归背景：上限取 22℃ 时，20~22℃ 的雨天会产出
    「冲锋衣 + 短袖T恤 + 短裤 + 运动鞋」这类矛盾搭配——
    该温度下目标热阻仅 0.6 clo 左右（相当于单穿短袖短裤），
    而硬约束要求的防水外层冲锋衣一件就 0.40 clo，剩余只能配夏季内搭。
    """

    def test_required_below_limit(self):
        self.assertTrue(needs_waterproof(10.0, 80.0))
        self.assertTrue(needs_windproof(10.0, 8.0))
        self.assertTrue(needs_waterproof(ATTRIBUTE_MAX_TA, 80.0),
                        "恰好等于上限时应仍然生效")
        self.assertTrue(needs_windproof(ATTRIBUTE_MAX_TA, 8.0))

    def test_not_required_above_limit(self):
        above = ATTRIBUTE_MAX_TA + 0.1
        self.assertFalse(needs_waterproof(above, 80.0))
        self.assertFalse(needs_windproof(above, 8.0))

    def test_other_conditions_still_apply(self):
        """上限只管温度，风力与降水阈值不受影响。"""
        self.assertFalse(needs_waterproof(10.0, 10.0), "降水概率不足时不应要求")
        self.assertFalse(needs_windproof(10.0, 2.0), "风速不足时不应要求")

    def test_no_waterproof_forcing_in_mild_rain(self):
        """
        22℃ 降雨时不得因「防水」而被迫使用重外壳。

        回归背景：ATTRIBUTE_MAX_TA 取 22℃ 时，该温度下雨天只能落到冲锋衣
        一件上——它是全字典唯一的防水外层，且适温上限恰为 22℃。于是产出
        「冲锋衣 + 短袖T恤 + 短裤」这类重外壳配夏季内搭的矛盾搭配：
        每件单看都在温区内，合起来自相矛盾。

        注意断言的是**不被强制**，而不是「不能出现外层」：
        22℃ 微雨给出「薄夹克 + 短袖T恤 + 短裤」是合理的，
        早先写成 assertIsNone(outer) 属过严。
        """
        self.assertFalse(needs_waterproof(22.0, 80.0),
                         "22℃ 降雨不应触发防水要求")

        items = [
            _Item(1, _Cat("短袖T恤", "inner", 0.17, 5, 45)),
            _Item(2, _Cat("薄夹克", "outer", 0.30, -5, 25)),
            # 全字典唯一可用的防水外层，正是矛盾的来源
            _Item(3, _Cat("冲锋衣", "outer", 0.40, -20, 22, wind=True, water=True)),
            _Item(4, _Cat("短裤", "bottom", 0.08, 15, 45)),
            _Item(5, _Cat("运动鞋", "footwear", 0.04, -15, 35)),
        ]
        ctx = build_context(ta=22.0, wind_speed=3.0, precip_prob=80.0)
        m = enumerate_outfits(items, 0.59, ctx, top_n=3)
        self.assertTrue(m.candidates)

        # 硬性保证：候选中的每件单品都必须落在自己的适用温区内
        for c in m.candidates:
            for it in c.layers.values():
                if it is None:
                    continue
                self.assertTrue(
                    it.category.temp_min <= 22.0 <= it.category.temp_max,
                    f"候选含超出适用温区的单品：{it.category.name}"
                    f"（温区 {it.category.temp_min:.0f}~{it.category.temp_max:.0f}℃）",
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
