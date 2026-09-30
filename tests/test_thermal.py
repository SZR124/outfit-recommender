"""
热舒适引擎（thermal.py）的补充测试

为什么单独加这一份
------------------
覆盖率统计显示 thermal.py 只有 54% 行覆盖，是全项目最低的核心模块
（它是 PMV 计算与反解的主体）。缺口集中在这几处：

    estimate_vr        活动强度 → 相对风速的换算分支
    ThermalResult.describe   结果文本化
    solve_optimal_clo  越界时的退化路径（too_hot / too_cold）
    cross_validate     与 pythermalcomfort 的逐点交叉验证
    cross_validate_grid    288 组条件的网格交叉验证
    build_baseline_table   批量基线表生成

这些此前只有脚本形式的自检（`python app/services/thermal.py`），
没有进入单元测试，改动时不会被护栏拦住。

说明：cross_validate* 依赖 pythermalcomfort。它是**交叉验证工具**而非
运行依赖——引擎本身是纯 Python 原生实现。未安装时跳过，不算失败。

运行：
    python tests/test_thermal.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import thermal as T  # noqa: E402

try:
    import pythermalcomfort  # noqa: F401

    HAS_REF = True
except ImportError:  # pragma: no cover
    HAS_REF = False


class TestEstimateVr(unittest.TestCase):
    """相对风速换算：不同活动强度下的默认风速应落在合理区间。"""

    def test_returns_positive_for_all_activities(self):
        for act in T.ACTIVITY_LEVELS:
            vr = T.estimate_vr(act)
            self.assertGreater(vr, 0.0, f"{act} 的相对风速应为正")
            self.assertLess(vr, 1.5, f"{act} 的相对风速过大：{vr}")

    def test_walking_is_windier_than_sitting(self):
        """活动越强，人体相对风速越大（走路自带气流）。"""
        sit = T.estimate_vr("sitting")
        walk = T.estimate_vr("walking")
        self.assertGreaterEqual(walk, sit)

    def test_indoor_activities_ignore_outdoor_wind(self):
        """
        静坐/站立属室内活动，相对风速与室外风无关。

        这是刻意的设计：PMV 需要的是**人体所在位置**的风速。若直接拿气象站
        的 10 米风速代入，24℃ 静坐会被算成需要 0.99 clo（见 estimate_vr
        的说明）。因此这里断言的是「不受影响」，而不是「随风增大」。
        """
        for act, fixed in (("sitting", 0.10), ("standing", 0.15)):
            for w in (0.0, 1.0, 5.0, 12.0):
                self.assertAlmostEqual(T.estimate_vr(act, w), fixed, places=6,
                                       msg=f"{act} 不应受室外风 {w} 影响")

    def test_outdoor_activities_respond_to_wind(self):
        """步行/骑行在户外，风速应显著抬高相对风速。"""
        for act in ("walking", "cycling"):
            calm = T.estimate_vr(act, 0.0)
            windy = T.estimate_vr(act, 10.0)
            self.assertGreater(windy, calm, f"{act} 应受室外风影响")
            self.assertGreaterEqual(calm, 0.5, f"{act} 自身移动应有基础气流")

    def test_unknown_activity_falls_back(self):
        """未知活动不应抛异常——调用方可能传入旧值。"""
        vr = T.estimate_vr("不存在的活动")
        self.assertGreater(vr, 0.0)


class TestThermalResultDescribe(unittest.TestCase):
    """结果文本化：页面与日志都会用到，不能抛异常。"""

    def test_describe_contains_target(self):
        r = T.solve_optimal_clo(ta=22.0)
        text = r.describe()
        self.assertIsInstance(text, str)
        self.assertTrue(text.strip())
        self.assertIn("clo", text)

    def test_describe_covers_boundary_cases(self):
        """越界结果同样应能描述。"""
        for ta in (-30.0, 40.0):
            r = T.solve_optimal_clo(ta=ta)
            self.assertTrue(r.describe().strip(),
                            f"{ta}℃ 的越界结果无法描述")


class TestSolveBoundary(unittest.TestCase):
    """反解在越界时的退化行为——这是高温/严寒下的实际路径。"""

    def test_too_hot_returns_lower_bound(self):
        r = T.solve_optimal_clo(ta=40.0)
        self.assertEqual(r.target_clo, 0.0)
        self.assertEqual(r.boundary, "too_hot")

    def test_too_cold_returns_upper_bound(self):
        r = T.solve_optimal_clo(ta=-30.0)
        self.assertEqual(r.target_clo, 3.0)
        self.assertEqual(r.boundary, "too_cold")

    def test_normal_range_has_no_boundary_flag(self):
        r = T.solve_optimal_clo(ta=22.0)
        self.assertFalse(r.boundary, "常温下不应标记为越界")

    def test_target_decreases_with_temperature(self):
        """温度越高，所需热阻越低——单调性是这个模块最基本的性质。"""
        vals = [T.solve_optimal_clo(ta=float(t)).target_clo
                for t in (10, 14, 18, 22, 26)]
        for a, b in zip(vals, vals[1:]):
            self.assertGreaterEqual(a, b - 1e-6,
                                    f"单调性被破坏：{vals}")

    def test_custom_clo_range_is_respected(self):
        r = T.solve_optimal_clo(ta=-30.0, clo_max=6.0)
        self.assertLessEqual(r.target_clo, 6.0)
        self.assertGreater(r.target_clo, 3.0,
                           "放宽上限后极寒条件下的目标热阻应能超过 3.0")

    def test_ppd_increases_away_from_neutral(self):
        """偏离中性越远，不满意率越高。"""
        self.assertLess(T.ppd_from_pmv(0.0), T.ppd_from_pmv(2.0))
        self.assertLess(T.ppd_from_pmv(0.0), T.ppd_from_pmv(-2.0))


class TestBuildBaselineTable(unittest.TestCase):
    """批量基线表：供离线分析与论文图表使用。"""

    def test_default_table_shape(self):
        rows = T.build_baseline_table()
        self.assertTrue(rows, "默认参数下应产出非空表")
        for key in ("ta", "rh", "vr", "met", "activity",
                    "target_clo", "pmv", "feasible"):
            self.assertIn(key, rows[0], f"缺少字段 {key}")

    def test_custom_grid_size(self):
        rows = T.build_baseline_table(temps=[10.0, 20.0, 30.0],
                                      humidities=[50.0],
                                      winds=[0.1],
                                      activities=["sitting"])
        self.assertEqual(len(rows), 3)

    def test_target_clo_is_monotone_in_temperature(self):
        rows = T.build_baseline_table(temps=[5.0, 15.0, 25.0, 35.0],
                                      humidities=[50.0], winds=[0.15],
                                      activities=["sitting"])
        vals = [r["target_clo"] for r in rows]
        for a, b in zip(vals, vals[1:]):
            self.assertGreaterEqual(a, b - 1e-6, f"表内单调性被破坏：{vals}")


@unittest.skipUnless(HAS_REF, "未安装 pythermalcomfort，跳过交叉验证")
class TestCrossValidation(unittest.TestCase):
    """
    与 pythermalcomfort 的交叉验证。

    引擎是纯 Python 原生实现的（不把 pythermalcomfort 作为运行依赖），
    因此需要这组测试来确认自研实现与业界库一致。
    """

    def test_single_point_matches_reference(self):
        r = T.cross_validate(ta=24.0, vr=0.1, rh=50.0, met=1.1, clo=0.6)
        self.assertIn("diff", r, f"返回结构异常：{list(r)}")
        self.assertLess(abs(float(r["diff"])), 0.01,
                        f"与参考实现偏差过大：{r}")

    def test_multiple_conditions_within_tolerance(self):
        cases = [
            dict(ta=20.0, vr=0.1, rh=50.0, met=1.0, clo=0.5),
            dict(ta=26.0, vr=0.2, rh=60.0, met=1.2, clo=0.4),
            dict(ta=30.0, vr=0.3, rh=70.0, met=1.6, clo=0.3),
            dict(ta=16.0, vr=0.15, rh=40.0, met=1.4, clo=1.0),
        ]
        for c in cases:
            r = T.cross_validate(**c)
            self.assertLess(abs(float(r["diff"])), 0.01,
                            f"条件 {c} 下偏差过大：{r}")

    def test_grid_cross_validation(self):
        """288 组条件的网格验证——自检脚本的核心用例。"""
        res = T.cross_validate_grid()
        self.assertIsInstance(res, dict)
        self.assertIn("max_diff", res, f"返回结构异常：{list(res)}")
        self.assertLess(float(res["max_diff"]), 0.01,
                        f"网格最大偏差超限：{res}")
        self.assertGreater(int(res.get("conditions", 0)), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
