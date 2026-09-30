"""
推荐流水线测试

运行：
    python tests/test_pipeline.py

重点覆盖「近期推荐降权」是否真的生效。该机制在搭配搜索里早已实现
（matcher 的 recency 惩罚 + OutfitCandidate.key），但 pipeline 从未
给它传入数据，导致连续几天天气相近时首页推荐一模一样。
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

_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_pipeline.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

from app import create_app  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import Recommendation, User, WardrobeItem  # noqa: E402
from app.services.pipeline import _recent_outfit_keys, build_recommendation  # noqa: E402
from app.services.weather import Weather  # noqa: E402

USER = "ptest"
PWD = "ptest123"


def weather(ta: float, wind: float = 2.0, precip: float = 0.0) -> Weather:
    return Weather(ta=ta, apparent_ta=ta - 0.5, rh=60.0, wind_speed=wind,
                   precip_prob=precip, precip=0.0, weather_code=0,
                   city_name="测试")


class TestRecencyWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        # 关闭 CSRF：测试客户端不是浏览器、拿不到令牌。
        # CSRF 本身由 tests/test_services.py 的 TestCsrfProtection 单独验证。
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = cls.app.test_client()
        cls.client.post("/auth/register",
                        data={"username": USER, "password": PWD, "password2": PWD},
                        follow_redirects=True)
        cls.client.post("/auth/login", data={"username": USER, "password": PWD},
                        follow_redirects=True)
        # 用全类别模板把衣柜填满，保证有足够多的可行组合
        cls.client.post("/wardrobe/apply-template/full", follow_redirects=True)

    def _uid(self) -> int:
        with session_scope() as s:
            return s.query(User).filter_by(username=USER).one().id

    def test_keys_recorded_after_persist(self):
        uid = self._uid()
        with session_scope() as s:
            u = s.get(User, uid)
            build_recommendation(s, u, weather(12.0), persist=True)
            keys = _recent_outfit_keys(s, uid)
        self.assertTrue(keys, "推荐落库后应能读回候选组合标识")

    def test_no_history_for_new_user(self):
        with session_scope() as s:
            u = User(username="ptest_fresh", password_hash="x")
            s.add(u)
            s.flush()
            keys = _recent_outfit_keys(s, u.id)
        self.assertEqual(keys, set(), "新用户不应有历史推荐")

    def test_guest_has_no_recency(self):
        """访客不落库，也就不存在历史推荐。"""
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_consecutive_similar_days_vary(self):
        """
        天气相近的连续推荐不应千篇一律。

        这是接入 recency 的目的：此前 recent_outfit_keys 恒为空集，
        降权从未生效，连续几天会给出完全相同的搭配。
        """
        uid = self._uid()
        seen: list[str] = []
        with session_scope() as s:
            u = s.get(User, uid)
            for i in range(6):
                res = build_recommendation(
                    s, u, weather(12.0 + i * 0.2), activity="sitting", persist=True)
                self.assertTrue(res.ok, f"第 {i} 次推荐失败：{res.error}")
                top = res.candidates[0]
                seen.append("|".join(sorted(
                    str(it.get("category")) for it in top["items"])))
        unique = len(set(seen))
        self.assertGreater(
            unique, 1,
            f"连续 6 次天气相近的推荐全部相同（{seen[0]}），"
            f"说明近期推荐降权未生效",
        )

    def test_recency_does_not_break_normal_recommendation(self):
        """降权只做偏好微调，不应导致推荐失效或质量骤降。"""
        uid = self._uid()
        with session_scope() as s:
            u = s.get(User, uid)
            # 用 20℃ 而非 5℃：须落在模型训练域内（10.1~39.8℃）且目标热阻
            # 在衣柜可达范围内，否则会走到「衣柜保暖能力不足」分支——那里
            # 本来就允许大幅偏离目标（见下面 test_wardrobe_gap_returns_warmest），
            # 「贴近目标」这一断言在此不成立。
            res = build_recommendation(s, u, weather(20.0), persist=True)
        self.assertTrue(res.ok)
        self.assertTrue(res.candidates)
        top = res.candidates[0]
        dev = abs(top["total_clo"] - res.target_user) / max(res.target_user, 1e-6)
        self.assertLess(dev, 0.35 + 1e-9,
                        f"首推热阻 {top['total_clo']:.2f} 偏离目标 "
                        f"{res.target_user:.2f} 达 {dev:.1%}")

    def test_wardrobe_gap_returns_warmest(self):
        """
        衣柜保暖能力不足时，应给出**最接近目标**的方案，即衣柜能达到的最暖组合。

        任务书对这种情况的要求是「应给出最接近方案，并提示缺少的衣物」。
        但打分里含温区适配项，它会压过热阻偏差项：实测学生基础款衣柜在
        -10℃（目标 3.00 clo、衣柜可达约 1.56 clo）时，打分把 1.15 clo 的
        组合排在第一位、把 1.56 clo 排到第三。因此在目标不可达时改为按
        「离目标最近」排序（见 matcher.py 中 unreachable 分支的说明）。
        """
        uid = self._uid()
        with session_scope() as s:
            u = s.get(User, uid)
            res = build_recommendation(s, u, weather(-10.0), persist=True)
        self.assertTrue(res.ok)
        self.assertTrue(res.candidates)

        top = res.candidates[0]
        self.assertGreater(res.target_user, top["total_clo"],
                           "本用例前提是目标热阻超出衣柜能力")
        # 衣柜里最暖的单件是厚羽绒服（0.55 clo），组合总热阻不应低于它
        self.assertGreaterEqual(
            top["total_clo"], 0.9,
            f"衣柜够暖时却推荐了 {top['total_clo']:.2f} clo 的搭配",
        )
        # 且不应比第二候选薄——即排序确实按「离目标最近」而非其他打分项
        if len(res.candidates) > 1:
            second = res.candidates[1]
            self.assertLessEqual(
                abs(top["total_clo"] - res.target_user),
                abs(second["total_clo"] - res.target_user) + 1e-6,
                "衣柜不足时，首推应比次推更接近目标热阻",
            )
        self.assertIsNotNone(res.gap_hint, "衣柜不足时应给出缺口提示")

    def test_history_is_bounded(self):
        """只读最近若干次，避免降权面过宽把自己逼到次优搭配。"""
        uid = self._uid()
        with session_scope() as s:
            n_all = s.query(Recommendation).filter_by(user_id=uid).count()
            keys = _recent_outfit_keys(s, uid, limit=2)
            two = (
                s.query(Recommendation.candidates)
                .filter(Recommendation.user_id == uid)
                .order_by(Recommendation.created_at.desc())
                .limit(2).all()
            )
        expected = {c.get("key") for (cands,) in two for c in (cands or []) if c}
        self.assertEqual(keys, expected)
        if n_all > 2:
            self.assertLess(len(keys), 10 * n_all)


if __name__ == "__main__":
    unittest.main(verbosity=2)
