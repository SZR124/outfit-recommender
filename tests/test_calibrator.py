"""
个性化校准机制单元测试

运行：
    python tests/test_calibrator.py
    python -m unittest discover -s tests -v

重点覆盖
--------
本测试的核心是**参数更新的收敛性与有界性**。

原实现使用「δ ← δ + step · lr」，学习率 lr = η/√n。
该式是随机游走而非估计量：因 Σ 1/√n 发散，δ 会随反馈条数无限增长，
实测在反馈 41 条以上时预测误差反而高于完全不校准。

修正为误差反馈式「δ ← δ + (step − δ) · lr」后，δ 恒为历次观测的凸组合，
自动收敛且有界（|δ| ≤ MAX_STEP）。本文件用回归测试锁住这一性质。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 必须在导入 app 之前指定测试库，避免污染开发数据
_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_calibrator.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

import numpy as np  # noqa: E402

from app.db import init_db, session_scope  # noqa: E402
from app.models import (  # noqa: E402
    LEVEL_CATEGORY,
    LEVEL_GLOBAL,
    LEVEL_ITEM,
    LAYER_BOTTOM,
    LAYER_INNER,
    LAYER_OUTER,
    User,
    UserParam,
)
from app.services.calibrator import (  # noqa: E402
    LOCAL_PART_MAX,
    MAX_STEP,
    _credit_heads,
    _learning_rate,
    _update_delta,
    accessory_threshold,
    apply_feedback,
    effective_delta,
    pmv_sensitivity,
    tsv_to_clo_delta,
)
from app.services.pipeline import MIN_TARGET_CLO, resolve_target  # noqa: E402
from app.services.thermal import pmv_iso7730, solve_optimal_clo  # noqa: E402

# 标准工况：26℃、静坐、穿薄装 —— PMV ≈ −0.1，处于热中性附近。
#
# 工况必须选在热中性附近：若条件过冷（如 10℃ 配 clo=1.0 时 PMV = −3.28），
# 用户投票会被压在 ASHRAE 七点标度的下限 −3 上，量化饱和会吃掉全部信息，
# 使参数无法收敛。_simulate 中的 assert 会拦住这种退化工况。
TA, TR, VEL, RH, MET, CLO_WORN = 26.0, 26.0, 0.5, 60.0, 1.1, 0.6


class _FakeCategory:
    def __init__(self, layer):
        self.layer = layer


class _FakeItem:
    """用于信用分配测试的轻量单品替身（避免依赖服装表）。"""

    def __init__(self, item_id, layer):
        self.id = item_id
        self.category = _FakeCategory(layer)


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def make_user(self, name: str) -> int:
        with session_scope() as s:
            u = User(username=name, password_hash="x")
            s.add(u)
            s.flush()
            return u.id

    def get_param(self, user_id: int, level: str, scope: str = "") -> UserParam:
        with session_scope() as s:
            row = (
                s.query(UserParam)
                .filter_by(user_id=user_id, level=level, scope_key=scope)
                .one_or_none()
            )
            if row is None:
                return None
            return UserParam(level=row.level, scope_key=row.scope_key,
                             delta=row.delta, sample_count=row.sample_count,
                             user_id=row.user_id)


# ==================================================================
class TestUpdateRule(_Base):
    """更新式的数学性质。"""

    def test_learning_rate_decay(self):
        """默认衰减律为精确滑动平均 1/n。"""
        self.assertAlmostEqual(_learning_rate(1), 1.0)
        self.assertAlmostEqual(_learning_rate(2), 0.5)
        self.assertAlmostEqual(_learning_rate(10), 0.1)
        # n 传入非法值时按 1 处理，避免除零
        self.assertAlmostEqual(_learning_rate(0), 1.0)
        self.assertAlmostEqual(_learning_rate(-5), 1.0)

    def test_update_is_convex_combination(self):
        """误差反馈式的结果必落在旧值与目标之间（凸组合性质）。"""
        for cur, tgt in [(0.0, 0.5), (0.3, -0.4), (-0.2, 0.1), (0.0, 0.0)]:
            for n in (1, 2, 5, 50, 1000):
                out = _update_delta(cur, tgt, n)
                lo, hi = min(cur, tgt), max(cur, tgt)
                self.assertGreaterEqual(out, lo - 1e-12,
                                        f"n={n} cur={cur} tgt={tgt} out={out}")
                self.assertLessEqual(out, hi + 1e-12,
                                     f"n={n} cur={cur} tgt={tgt} out={out}")

    def test_update_never_exceeds_max_step(self):
        """目标被限幅时，δ 永不超过 MAX_STEP。"""
        d = 0.0
        for n in range(1, 500):
            d = _update_delta(d, MAX_STEP, n)
            self.assertLessEqual(abs(d), MAX_STEP + 1e-12)


# ==================================================================
class TestConvergence(_Base):
    """
    以仿真用户验证：参数能否收敛到该用户的真实冷暖偏移。
    """

    def _simulate(self, user_id: int, true_delta: float, n_votes: int, seed: int = 0):
        """返回 (最终 δ, 各次反馈蕴含的目标均值)。"""
        pmv_worn = pmv_iso7730(TA, TR, VEL, RH, MET, CLO_WORN)
        sens = pmv_sensitivity(TA, VEL, RH, MET, CLO_WORN)
        rng = np.random.default_rng(seed)

        targets = []
        votes = []
        for _ in range(n_votes):
            # 该用户的真实热感觉 = 模型预测 − 灵敏度 × 个体偏移，再加观测噪声
            raw = pmv_worn - sens * true_delta + rng.normal(0.0, 0.5)
            vote = int(np.clip(round(raw), -3, 3))
            votes.append(vote)
            with session_scope() as s:
                apply_feedback(s, user_id, tsv=vote, ta=TA, outfit_items=None,
                               vr=VEL, rh=RH, met=MET, clo_worn=CLO_WORN)
            targets.append(
                max(-MAX_STEP, min(MAX_STEP, -(vote - pmv_worn) / sens))
            )

        # 护栏：投票若贴到标度边界，说明工况过冷/过热，量化饱和会让结论失真
        self.assertFalse(
            any(abs(v) >= 3 for v in votes),
            f"投票触达标度边界 {sorted(set(votes))}，工况不在热中性附近，"
            f"请调整 TA/MET/CLO_WORN 或降低噪声",
        )
        row = self.get_param(user_id, LEVEL_GLOBAL)
        return row.delta, float(np.mean(targets))

    def test_recovers_true_individual_bias(self):
        """30 条带噪反馈后，δ 应接近该用户的真实偏移。"""
        uid = self.make_user("conv_recover")
        TRUE_DELTA = 0.30          # 该用户比模型预期更需要 0.30 clo
        delta, mean_target = self._simulate(uid, TRUE_DELTA, 30)

        self.assertAlmostEqual(delta, mean_target, places=6,
                               msg="δ 应精确等于历次目标值的滑动平均")
        self.assertLess(abs(delta - TRUE_DELTA), 0.15,
                        f"δ={delta:.3f} 未收敛到真实偏移 {TRUE_DELTA}")
        self.assertLessEqual(abs(delta), MAX_STEP)

    def test_estimator_is_running_mean(self):
        """lr = 1/n 时，δ 应精确等于历次目标的算术平均。"""
        uid = self.make_user("conv_mean")
        delta, mean_target = self._simulate(uid, -0.20, 20, seed=7)
        self.assertAlmostEqual(delta, mean_target, places=9)

    def test_no_divergence_over_long_run(self):
        """
        回归测试：持续 200 条同向反馈后 δ 仍须有界。

        修正前的累积式在此场景下 δ 会增长到约 9 clo（远超 MAX_STEP），
        导致推荐结果失真且误差高于不做校准。
        """
        uid = self.make_user("conv_long")
        pmv_worn = pmv_iso7730(TA, TR, VEL, RH, MET, CLO_WORN)
        votes = []
        for _ in range(200):
            with session_scope() as s:
                apply_feedback(s, uid, tsv=-2, ta=TA, outfit_items=None,
                               vr=VEL, rh=RH, met=MET, clo_worn=CLO_WORN)
            votes.append(self.get_param(uid, LEVEL_GLOBAL).delta)

        self.assertLessEqual(abs(votes[-1]), MAX_STEP + 1e-12,
                             f"200 条反馈后 δ={votes[-1]:.3f} 越界")
        # 且不应单调增长：前 20 条之后应已基本稳定
        self.assertLess(abs(votes[-1] - votes[19]), 0.05,
                        "长程反馈后 δ 仍在漂移，说明未收敛")


# ==================================================================
class TestFeedbackSemantics(_Base):
    """反馈信号的取舍规则。"""

    def test_wore_recommended_false_skips_calibration(self):
        """用户未穿推荐搭配时，其冷热反馈不得用于校准推荐参数。"""
        uid = self.make_user("sem_notworn")
        with session_scope() as s:
            out = apply_feedback(s, uid, tsv=-3, ta=TA, outfit_items=None,
                                 wore_recommended=False, vr=VEL, rh=RH,
                                 met=MET, clo_worn=CLO_WORN)
        self.assertIn("未穿推荐搭配", out["skipped"] or "")
        # 未校准则不创建参数行，或保持零值
        row = self.get_param(uid, LEVEL_GLOBAL)
        self.assertTrue(row is None or (row.delta == 0.0 and row.sample_count == 0))

    def test_tsv_zero_at_neutral_confirms(self):
        """用户穿 PMV=0 的搭配并报告「刚好」：δ 不动，样本数 +1。"""
        uid = self.make_user("sem_zero_neutral")
        clo_star = solve_optimal_clo(TA, TR, VEL, RH, MET).target_clo
        with session_scope() as s:
            out = apply_feedback(s, uid, tsv=0, ta=TA, outfit_items=None,
                                 vr=VEL, rh=RH, met=MET, clo_worn=clo_star)
        self.assertIsNone(out["skipped"])
        row = self.get_param(uid, LEVEL_GLOBAL)
        self.assertEqual(row.sample_count, 1)
        # 二分求解容差为 1e-4，故 PMV(clo_star) 残差约 1e-5 量级
        self.assertLess(abs(row.delta), 1e-3,
                        f"δ={row.delta:.6f}，中性工况下的确认性反馈不应移动参数")

    def test_tsv_zero_preserves_existing_estimate(self):
        """
        「刚好」是对当前 δ 的确认，不应把 δ 拉向 0。

        这与上面的通用更新等价：用户穿 clo_base + δ̂ 并报告舒适时，
        PMV(clo_worn) ≈ sens · δ̂，代入 target = −(v − PMV)/sens 即得 target ≈ δ̂。
        （tsv==0 特例被移除前，此处 δ 会因样本数与观测数脱节而滞后。）
        """
        uid = self.make_user("sem_zero_confirm")
        clo_star = solve_optimal_clo(TA, TR, VEL, RH, MET).target_clo
        d0 = 0.30
        with session_scope() as s:
            s.add(UserParam(user_id=uid, level=LEVEL_GLOBAL, scope_key="",
                            delta=d0, sample_count=10))
        with session_scope() as s:
            apply_feedback(s, uid, tsv=0, ta=TA, outfit_items=None,
                           vr=VEL, rh=RH, met=MET, clo_worn=clo_star + d0)
        row = self.get_param(uid, LEVEL_GLOBAL)
        self.assertEqual(row.sample_count, 11)
        self.assertAlmostEqual(row.delta, d0, delta=0.05,
                               msg=f"δ 由 {d0} 漂移到 {row.delta:.3f}，确认性反馈不应移动参数")

    def test_tsv_sign_direction(self):
        """偏冷（tsv<0）应增加热阻修正，偏热（tsv>0）应减少。"""
        self.assertGreater(tsv_to_clo_delta(-2, TA, vr=VEL, rh=RH, met=MET,
                                            clo=CLO_WORN), 0)
        self.assertLess(tsv_to_clo_delta(+2, TA, vr=VEL, rh=RH, met=MET,
                                         clo=CLO_WORN), 0)

    def test_single_step_is_clamped(self):
        """极端反馈的单次修正量被限幅。"""
        for tsv in (-3, 3):
            step = tsv_to_clo_delta(tsv, 30.0, vr=0.1, rh=50.0, met=1.0, clo=0.4)
            self.assertLessEqual(abs(step), MAX_STEP + 1e-12)


# ==================================================================
class TestHierarchicalFallback(_Base):
    """三级分层回退：样本不足时逐级下退到全局级。"""

    def test_falls_back_to_global_when_category_insufficient(self):
        uid = self.make_user("hier_below")
        with session_scope() as s:
            g = s.query(UserParam).filter_by(user_id=uid, level=LEVEL_GLOBAL,
                                             scope_key="").one_or_none()
            if g is None:
                s.add(UserParam(user_id=uid, level=LEVEL_GLOBAL, scope_key="",
                                delta=0.25, sample_count=50))
            else:
                g.delta, g.sample_count = 0.25, 50
            s.add(UserParam(user_id=uid, level=LEVEL_CATEGORY,
                            scope_key=LAYER_OUTER, delta=0.40, sample_count=1))
        with session_scope() as s:
            eff = effective_delta(s, uid, LAYER_OUTER, None)
        self.assertEqual(eff.level, LEVEL_GLOBAL)
        self.assertAlmostEqual(eff.delta, 0.25)

    def test_uses_category_when_threshold_reached(self):
        uid = self.make_user("hier_above")
        with session_scope() as s:
            s.add(UserParam(user_id=uid, level=LEVEL_GLOBAL, scope_key="",
                            delta=0.25, sample_count=50))
            s.add(UserParam(user_id=uid, level=LEVEL_CATEGORY,
                            scope_key=LAYER_OUTER, delta=0.40, sample_count=99))
        with session_scope() as s:
            eff = effective_delta(s, uid, LAYER_OUTER, None)
        self.assertEqual(eff.level, LEVEL_CATEGORY)
        self.assertAlmostEqual(eff.delta, 0.40)

    def test_credit_priority_prefers_outer_layer(self):
        """信用分配遵循「冷了先加外套」：外层优先于内层。"""
        uid = self.make_user("hier_credit")
        items = [_FakeItem(1, LAYER_INNER), _FakeItem(2, LAYER_OUTER)]
        with session_scope() as s:
            out = apply_feedback(s, uid, tsv=-2, ta=TA, outfit_items=items,
                                 vr=VEL, rh=RH, met=MET, clo_worn=CLO_WORN)
        self.assertEqual(out["credit_layer"], LAYER_OUTER)
        self.assertEqual(out["credit_item_id"], 2)

    def test_all_three_levels_updated(self):
        uid = self.make_user("hier_three")
        items = [_FakeItem(1, LAYER_OUTER)]
        with session_scope() as s:
            apply_feedback(s, uid, tsv=-2, ta=TA, outfit_items=items,
                           vr=VEL, rh=RH, met=MET, clo_worn=CLO_WORN)
        for level, scope in ((LEVEL_GLOBAL, ""), (LEVEL_CATEGORY, LAYER_OUTER)):
            row = self.get_param(uid, level, scope)
            self.assertIsNotNone(row, f"{level}/{scope} 未创建")
            self.assertEqual(row.sample_count, 1)


# ==================================================================
class TestAccessoryThreshold(_Base):
    """配件触发阈值的个性化与饱和。"""

    def test_threshold_increases_and_saturates(self):
        uid = self.make_user("acc_saturate")
        part = "neck"
        with session_scope() as s:
            base = accessory_threshold(s, uid, part)
            for _ in range(60):
                apply_feedback(s, uid, tsv=None, ta=TA, outfit_items=None,
                               local_parts=[part])
        with session_scope() as s:
            final = accessory_threshold(s, uid, part)
        self.assertGreater(final, base, "反复局部不适后阈值应提高")
        self.assertLessEqual(final - base, LOCAL_PART_MAX + 1e-9,
                             f"阈值偏移 {final - base:.2f}℃ 超出上限 "
                             f"{LOCAL_PART_MAX}℃（累加式未饱和会无限增长）")
        self.assertAlmostEqual(final - base, LOCAL_PART_MAX, places=6,
                               msg="足够多次反馈后阈值偏移应恰好饱和在上限")

    def test_no_local_parts_keeps_default(self):
        a, b = self.make_user("acc_default"), self.make_user("acc_other")
        with session_scope() as s:
            self.assertAlmostEqual(
                accessory_threshold(s, a, "gloves"),
                accessory_threshold(s, b, "gloves"),
            )

    def test_local_part_offset_does_not_leak_to_clo(self):
        """局部不适只应影响配件阈值，不应改动热阻修正量。"""
        uid = self.make_user("acc_no_leak")
        with session_scope() as s:
            apply_feedback(s, uid, tsv=None, ta=TA, outfit_items=None,
                           local_parts=["neck", "hands"])
        self.assertTrue(
            self.get_param(uid, LEVEL_GLOBAL) is None,
            "仅局部不适反馈不应创建热阻参数行",
        )


# ==================================================================
class TestStaleParameterRepair(_Base):
    """
    历史脏数据的自愈。

    参数更新式在修正前存在发散缺陷（δ += step·lr，lr = η/√n，
    而 Σ1/√n 发散），曾把 δ 累积到超出 MAX_STEP 的值并落库。
    修复更新式只能约束**新写入**的值，数据库里早已存在的旧值
    仍会参与推荐，故 get_param 在读取时将其夹紧。
    """

    def _seed(self, uid: int, level: str, scope: str, value: float) -> None:
        with session_scope() as s:
            s.add(UserParam(user_id=uid, level=level, scope_key=scope,
                            delta=value, sample_count=10))

    def test_stale_global_delta_is_clamped_on_read(self):
        uid = self.make_user("stale_global")
        self._seed(uid, LEVEL_GLOBAL, "", 0.5552)      # 旧实现遗留的超界值
        with session_scope() as s:
            p = effective_delta(s, uid, None, None)
        self.assertLessEqual(abs(p.delta), MAX_STEP + 1e-12,
                             f"遗留 δ={p.delta:.4f} 未被夹紧")

    def test_stale_negative_delta_is_clamped_on_read(self):
        uid = self.make_user("stale_neg")
        self._seed(uid, LEVEL_GLOBAL, "", -1.8)
        with session_scope() as s:
            p = effective_delta(s, uid, None, None)
        self.assertGreaterEqual(p.delta, -MAX_STEP - 1e-12)

    def test_stale_accessory_delta_uses_celsius_bound(self):
        """配件阈值单位是 ℃，上界为 LOCAL_PART_MAX，不能套用 MAX_STEP。"""
        uid = self.make_user("stale_acc")
        self._seed(uid, "accessory", "neck", 999.0)
        with session_scope() as s:
            val = accessory_threshold(s, uid, "neck")
        self.assertLessEqual(val, 10.0 + LOCAL_PART_MAX + 1e-9,
                             "配件阈值未被夹到 LOCAL_PART_MAX 上限")

    def test_in_range_value_untouched(self):
        uid = self.make_user("stale_ok")
        self._seed(uid, LEVEL_GLOBAL, "", 0.23)
        with session_scope() as s:
            p = effective_delta(s, uid, None, None)
        self.assertAlmostEqual(p.delta, 0.23, places=9)


# ==================================================================
class TestTargetFloor(_Base):
    """
    最终目标热阻的下限。

    target_ml 只设了上限（基线 + ML_MAX_INCREASE），没有下限；当用户反馈
    「偏热」使 δ 为负时，高温端会把目标压到物理上不可能的值（实测 27.9℃
    下得到 0.034 clo，而字典最薄的组合是 0.22 clo），任何衣柜都够不着，
    于是每一次推荐都放宽到 2 级并弹出「衣柜条件受限」——而问题出在目标本身。

    直接对 resolve_target 做单元测试，而不经由 build_recommendation：
    后者在用户衣柜为空时 total_delta_for_outfit 会返回 0，
    δ 根本不会被应用，用例会「假通过」。
    """

    def test_negative_delta_cannot_push_target_below_floor(self):
        """怕热的用户（δ 为负）也不能把目标压到物理下限以下。"""
        self.assertAlmostEqual(
            resolve_target(0.20, -MAX_STEP), MIN_TARGET_CLO, places=9)

    def test_real_world_case_from_bug_report(self):
        """复现实测链路：基线 0.000 → ML 限幅 0.200 → δ −0.166。"""
        self.assertAlmostEqual(resolve_target(0.20, -0.166), MIN_TARGET_CLO, places=9)

    def test_positive_delta_still_raises_target(self):
        """怕冷的用户（δ 为正）不受下限压制。"""
        self.assertAlmostEqual(resolve_target(0.20, MAX_STEP), 0.70, places=9)

    def test_cold_condition_unaffected(self):
        """低温目标远高于下限，本机制不应介入。"""
        self.assertAlmostEqual(resolve_target(1.20, -0.30), 0.90, places=9)

    def test_floor_never_lowers_a_valid_target(self):
        """下限只做保护，不得反过来压低本来就合格的目标。"""
        for tml, d in [(0.55, 0.0), (0.80, -0.10), (0.20, 0.15), (1.50, 0.25)]:
            self.assertAlmostEqual(resolve_target(tml, d), tml + d, places=9,
                                   msg=f"target_ml={tml} δ={d} 被下限误改")


class TestInnerLayerCredit(unittest.TestCase):
    """
    内层必须能积累单品级校准。

    原实现只把反馈归给一层（外层 > 中层 > 下装 > 内层），而下装是必需层、
    优先级又高于内层 —— 枚举所有含下装的层组合，0 种能让内层胜出。于是内层
    的单品级参数永远是 0。而内层恰恰是「同类多件、材质差异最大」的地方
    （纯棉/速干/羊毛的短袖），最需要单品级校准。
    现改为多头：主信用层照旧（保留「冷了先加外套」的先验），追加内层。
    """

    @staticmethod
    def _stub(item_id: int, layer: str):
        class _Cat:
            def __init__(self, lay):
                self.layer = lay
                self.name = lay

        class _It:
            def __init__(self, i, lay):
                self.id = i
                self.category = _Cat(lay)

        return _It(item_id, layer)

    def test_heads_include_inner_alongside_primary(self):
        heads = _credit_heads([self._stub(1, LAYER_OUTER),
                               self._stub(2, LAYER_INNER),
                               self._stub(3, LAYER_BOTTOM)])
        layers = [lyr for lyr, _ in heads]
        self.assertEqual(layers[0], LAYER_OUTER, "主信用头仍应排在最前")
        self.assertIn(LAYER_INNER, layers, "内层应作为附加信用头出现")

    def test_summer_outfit_credits_bottom_and_inner(self):
        """夏季无外层时，原先只归下装；现在下装与内层都要有。"""
        heads = _credit_heads([self._stub(1, LAYER_INNER),
                               self._stub(3, LAYER_BOTTOM)])
        layers = [lyr for lyr, _ in heads]
        self.assertEqual(layers, [LAYER_BOTTOM, LAYER_INNER])

    def test_heads_do_not_duplicate_inner(self):
        """主信用层就是内层时不应重复添加同一个 scope。"""
        heads = _credit_heads([self._stub(5, LAYER_INNER)])
        self.assertEqual(len(heads), 1)
        self.assertEqual(heads[0][0], LAYER_INNER)

    def test_inner_item_accumulates_samples_end_to_end(self):
        """跑真实反馈，确认所穿内层单品的样本数确实增长并启用单品级。"""
        with session_scope() as s:
            user = self._make_user(s)
            inner = self._add_item(s, user, LAYER_INNER, 0.17, "纯棉短袖")
            bottom = self._add_item(s, user, LAYER_BOTTOM, 0.08, "短裤")
            for _ in range(6):
                apply_feedback(s, user.id, tsv=-2, ta=28.0,
                               outfit_items=[inner, bottom],
                               wore_recommended=True, vr=0.15, rh=60.0,
                               met=1.1, clo_worn=0.30)
            s.flush()
            p = (s.query(UserParam)
                 .filter_by(user_id=user.id, level=LEVEL_ITEM,
                            scope_key=str(inner.id)).one_or_none())
            self.assertIsNotNone(p, "内层单品未获得任何单品级参数")
            self.assertGreaterEqual(p.sample_count, 5,
                                    "内层样本数应达到单品级门槛")
            eff = effective_delta(s, user.id, layer=LAYER_INNER,
                                  item_id=inner.id)
            self.assertEqual(eff.level, LEVEL_ITEM,
                             "内层应能用上单品级参数，而不是回退到类别/全局")

    # ---- 建数据的小工具 ----
    @staticmethod
    def _make_user(s):
        import uuid

        name = "inner_" + uuid.uuid4().hex[:8]
        u = User(username=name, password_hash="x")
        s.add(u)
        s.flush()
        return u

    @staticmethod
    def _add_item(s, user, layer, clo, name):
        from app.models import GarmentCategory, WardrobeItem

        cat = GarmentCategory(name=f"{name}_{layer}", layer=layer, clo=clo,
                              temp_min=-10, temp_max=40)
        s.add(cat)
        s.flush()
        it = WardrobeItem(user_id=user.id, category_id=cat.id, active=True)
        s.add(it)
        s.flush()
        return it


if __name__ == "__main__":
    unittest.main(verbosity=2)
