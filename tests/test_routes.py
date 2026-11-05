"""
路由层回归测试

运行：
    python tests/test_routes.py

覆盖两个曾真实发生 / 可复现的问题：

  1. **首页气象降级**：接口通了但没返回日报摘要（三个 *_daily 均为 None）时，
     页面必须降级为友好错误，而不是在模板里执行 None.ta_mean 抛 500。
     依据：logs/app.log 2026-09-30 20:48 就是这个 UndefinedError。

  2. **反馈接口鉴权**：不能用他人的 rec_id 改写他人推荐记录的 chosen_index
     （chosen_index 是权重标定所依赖的偏好信号）；
     local_parts 必须按白名单过滤，否则任意字符串会被写进 user_param 表。

使用独立的临时数据库，不会影响开发库。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 必须在导入应用之前改掉数据库地址：config 在导入时即读取该环境变量
_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_routes.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

import app.routes.main as main_routes  # noqa: E402
from app import create_app  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import Feedback, Recommendation, User, UserParam  # noqa: E402
from app.services.weather import Weather, WeatherError  # noqa: E402

ALICE = "route_alice"
BOB = "route_bob"
PWD = "pw123456"


def _daily(date: str, ta: float = 18.0) -> dict:
    """构造一天的气象摘要 payload。"""
    return {
        "date": date,
        "ta_mean": ta,
        "ta_max": ta + 4,
        "ta_min": ta - 4,
        "apparent_mean": ta - 1,
        "rh": 55.0,
        "wind_speed": 2.0,
        "precip_prob": 10.0,
        "precip": 0.0,
        "weather_code": 1,
    }


def _weather(*, with_daily: bool) -> Weather:
    """造一个 Weather；with_daily=False 即「接口通了但没给日报摘要」。"""
    payload = {
        "ta": 18.0,
        "apparent_ta": 17.0,
        "rh": 55.0,
        "wind_speed": 2.0,
        "precip_prob": 10.0,
        "precip": 0.0,
        "weather_code": 1,
        "city_name": "测试市",
    }
    if with_daily:
        payload["yesterday_daily"] = _daily("2026-09-30")
        payload["today_daily"] = _daily("2026-10-01")
        payload["tomorrow_daily"] = _daily("2026-10-02")
    return Weather.from_payload(payload)


class TestIndexWeatherDegradation(unittest.TestCase):
    """日报摘要缺失时首页必须降级，而不是 500。"""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        # 让视图抛出的异常变成 500 响应而不是冒泡出来：
        # 本测试要断言的正是「状态码」，冒泡会掩盖回归的性质。
        cls.app.config["PROPAGATE_EXCEPTIONS"] = False
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = cls.app.test_client()

    def test_missing_daily_degrades_not_500(self):
        """接口通了但三个日报摘要都是 None → 走错误分支（回归点 1）。"""
        with patch.object(main_routes, "get_weather_cached",
                          return_value=_weather(with_daily=False)):
            resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200, "日报摘要缺失时不应 500")
        body = resp.get_data(as_text=True)
        self.assertIn("气象接口未返回当日天气摘要", body)
        # 降级分支的面板标题（原为英文微标 "ERROR"，2026-10-04 去英文后改成中文标题断言）
        self.assertIn("无法获取气象数据", body)

    def test_weather_error_degrades(self):
        """气象接口整体失败 → 仍是 200，且只给面向用户的短句。"""
        err = WeatherError("气象服务暂时不可用，请稍后重试", "connection refused")
        with patch.object(main_routes, "get_weather_cached", side_effect=err):
            resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("气象服务暂时不可用", body)
        # 技术细节（库名、URL、堆栈）不得渲染到页面
        self.assertNotIn("connection refused", body)

    def test_complete_daily_renders_normally(self):
        """数据齐全时照常渲染读数——防止「一律降级」的过度修复。"""
        with patch.object(main_routes, "get_weather_cached",
                          return_value=_weather(with_daily=True)):
            resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertNotIn("气象接口未返回当日天气摘要", body)
        self.assertIn("18.0", body)   # 日均气温读数


class TestFeedbackAuthorization(unittest.TestCase):
    """反馈只能作用于自己的推荐记录，局部不适部位必须白名单过滤。"""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.app.config["PROPAGATE_EXCEPTIONS"] = False
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.alice = cls.app.test_client()
        cls.bob = cls.app.test_client()
        for client, name in ((cls.alice, ALICE), (cls.bob, BOB)):
            client.post("/auth/register",
                        data={"username": name, "password": PWD, "password2": PWD},
                        follow_redirects=True)
            client.post("/auth/login", data={"username": name, "password": PWD},
                        follow_redirects=True)

        # 给 alice 造一条推荐记录，作为「他人记录」的靶子
        with session_scope() as s:
            alice_id = s.query(User).filter_by(username=ALICE).one().id
            rec = Recommendation(
                user_id=alice_id, ta=15.0, target_clo=1.0,
                candidates=[{"items": []}, {"items": []}, {"items": []}],
            )
            s.add(rec)
            s.flush()
            cls.alice_rec_id = rec.id

    def _alice_rec(self) -> Recommendation:
        with session_scope() as s:
            return s.query(Recommendation).filter_by(id=self.alice_rec_id).one()

    def _param_keys(self, username: str) -> set[str]:
        with session_scope() as s:
            uid = s.query(User).filter_by(username=username).one().id
            return {p.scope_key for p in s.query(UserParam).filter_by(user_id=uid).all()}

    def test_foreign_rec_id_cannot_write_chosen_index(self):
        """bob 拿 alice 的 rec_id 提交，不得改写 alice 的 chosen_index。"""
        before = self._alice_rec().chosen_index
        resp = self.bob.post("/recommend/feedback", data={
            "rec_id": self.alice_rec_id,
            "chose_index": 1,
            "tsv": "cold",
            "wore_recommended": "yes",
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._alice_rec().chosen_index, before,
                         "他人提交不得改写这条记录的 chosen_index")

        # bob 自己的反馈仍要落库，但不得挂到 alice 的推荐上
        with session_scope() as s:
            bob_id = s.query(User).filter_by(username=BOB).one().id
            fb = (s.query(Feedback).filter_by(user_id=bob_id)
                  .order_by(Feedback.id.desc()).first())
            self.assertIsNotNone(fb, "bob 的反馈仍应记录")
            self.assertIsNone(fb.recommendation_id,
                              "越权的 rec_id 不得写进 Feedback 外键")

    def test_own_rec_id_still_writable(self):
        """本人用自己的 rec_id 提交，行为不受影响（外键也要照常落上）。"""
        resp = self.alice.post("/recommend/feedback", data={
            "rec_id": self.alice_rec_id,
            "chose_index": 2,
            "tsv": "ok",
            "wore_recommended": "yes",
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._alice_rec().chosen_index, 2)
        with session_scope() as s:
            alice_id = s.query(User).filter_by(username=ALICE).one().id
            fb = (s.query(Feedback).filter_by(user_id=alice_id)
                  .order_by(Feedback.id.desc()).first())
            self.assertEqual(fb.recommendation_id, self.alice_rec_id,
                             "本人反馈应照常挂到自己的推荐记录上")

    def test_unknown_local_parts_are_dropped(self):
        """非法部位名不得进入 user_param 表，合法部位仍生效。"""
        self.alice.post("/recommend/feedback", data={
            "rec_id": self.alice_rec_id,
            "tsv": "cold",
            "local_parts": ["neck", "EVIL_SCOPE_KEY"],
            "wore_recommended": "yes",
        }, follow_redirects=True)
        keys = self._param_keys(ALICE)
        self.assertNotIn("EVIL_SCOPE_KEY", keys, "未白名单的 key 不得入库")
        self.assertIn("neck", keys, "合法部位应照常生效")

    def test_out_of_range_choice_is_not_recorded(self):
        """越界候选下标不得污染偏好样本，其他反馈仍应记录。"""
        for bad_index in (-1, 99):
            self.alice.post("/recommend/feedback", data={
                "rec_id": self.alice_rec_id,
                "chose_index": bad_index,
                "tsv": "ok",
                "wore_recommended": "yes",
            }, follow_redirects=True)

        with session_scope() as s:
            alice_id = s.query(User).filter_by(username=ALICE).one().id
            latest = (
                s.query(Feedback)
                .filter_by(user_id=alice_id)
                .order_by(Feedback.id.desc())
                .first()
            )
            self.assertIsNone(latest.chosen_index)
            self.assertEqual(latest.tsv, 0)

    def test_feedback_note_is_bounded(self):
        """旧页面或手工请求提交超长备注时，只保留约定的上限。"""
        self.alice.post("/recommend/feedback", data={
            "rec_id": self.alice_rec_id,
            "tsv": "ok",
            "wore_recommended": "yes",
            "note": "x" * 900,
        }, follow_redirects=True)

        with session_scope() as s:
            alice_id = s.query(User).filter_by(username=ALICE).one().id
            latest = (
                s.query(Feedback)
                .filter_by(user_id=alice_id)
                .order_by(Feedback.id.desc())
                .first()
            )
            self.assertEqual(len(latest.note), 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
