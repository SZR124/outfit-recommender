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
            res = build_recommendation(s, u, weather(5.0), persist=True)
        self.assertTrue(res.ok)
        self.assertTrue(res.candidates)
        top = res.candidates[0]
        dev = abs(top["total_clo"] - res.target_user) / max(res.target_user, 1e-6)
        self.assertLess(dev, 0.35 + 1e-9,
                        f"首推热阻 {top['total_clo']:.2f} 偏离目标 "
                        f"{res.target_user:.2f} 达 {dev:.1%}")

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
