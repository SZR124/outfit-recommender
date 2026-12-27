"""由真实推荐入口验证搭配级校准与反馈归属，数据库由 conftest 隔离。"""
from unittest.mock import patch
from uuid import uuid4

import pytest

from app import create_app
from app.db import session_scope
from app.models import Feedback, GarmentCategory, Recommendation, User, UserParam, WardrobeItem
from app.services import calibrator, pipeline
from app.services.weather import Weather


@pytest.fixture
def account():
    app = create_app()
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    client = app.test_client()
    with session_scope() as s:
        user = User(username=uuid4().hex[:18], password_hash="x")
        s.add(user)
        s.flush()
        items = []
        for name in ("短袖T恤", "薄夹克", "牛仔裤", "运动鞋"):
            category = s.query(GarmentCategory).filter_by(name=name).one()
            item = WardrobeItem(user_id=user.id, category=category)
            s.add(item)
            items.append(item)
        s.flush()
        ids = [it.id for it in items]
        uid = user.id
    with client.session_transaction() as state:
        state["user_id"] = uid
    return client, uid, ids


def test_item_delta_applies_only_to_candidates_containing_it(account):
    _, uid, ids = account
    coat = ids[1]
    weather = Weather(ta=18, apparent_ta=18, rh=60, wind_speed=2,
                      precip_prob=0, precip=0, weather_code=0, city_name="测试")
    with session_scope() as s, patch.object(pipeline, "get_corrector") as model:
        model.return_value.correct.return_value = 0.65
        model.return_value.domain_weight.return_value = 0
        user = s.get(User, uid)

        def candidates():
            result = pipeline.build_recommendation(s, user, weather, persist=False)
            assert result.target_user == result.candidates[0]["target_clo"]
            return {any(it["item_id"] == coat for it in c["items"]): c for c in result.candidates}

        before = candidates()
        param = calibrator.get_param(s, uid, "item", str(coat))
        param.sample_count, param.delta = 20, 0.15
        s.flush()
        after = candidates()
        for key in ("key", "clo_dev", "target_clo", "score"):
            assert before[False][key] == after[False][key]
        assert after[True]["target_clo"] == pytest.approx(before[True]["target_clo"] + 0.15)


@pytest.mark.parametrize("case", ["valid", "other_clothes", "missing_score", "bad_index",
                                  "missing_record", "removed_item", "unconfirmed"])
def test_feedback_saved_and_only_confirmed_outfit_learns(account, case):
    client, uid, ids = account
    with session_scope() as s:
        rec = Recommendation(user_id=uid, ta=14, rh=65, wind_speed=2, activity="walking",
                             target_clo=0.9, candidates=[
                                 {"items": [{"item_id": ids[0]}], "total_clo": 0.17},
                                 {"items": [{"item_id": i} for i in ids], "total_clo": 0.75},
                             ])
        s.add(rec)
        s.flush()
        rid = rec.id
        if case == "removed_item":
            s.delete(s.get(WardrobeItem, ids[1]))
    payload = dict(rec_id=rid, chose_index=1, wore_recommended="yes", tsv="cold")
    if case == "other_clothes":
        payload["wore_recommended"] = "no"
    elif case == "missing_score":
        payload.pop("tsv")
    elif case == "bad_index":
        payload["chose_index"] = 9
    elif case == "missing_record":
        payload.pop("rec_id")
    elif case == "unconfirmed":
        payload.pop("wore_recommended")
    with patch.object(calibrator, "apply_feedback", wraps=calibrator.apply_feedback) as learn:
        assert client.post("/recommend/feedback", data=payload).status_code == 302
        if case == "valid":
            args = learn.call_args.kwargs
            assert args["clo_worn"] == 0.75
            assert (args["ta"], args["rh"], args["vr"]) == (14, 65, 1.2)
        else:
            learn.assert_not_called()
    with session_scope() as s:
        assert s.query(Feedback).filter_by(user_id=uid).count() == 1
        counts = [it.feedback_cnt for it in s.query(WardrobeItem).filter_by(user_id=uid)]
        assert set(counts) == {int(case == "valid")}
        assert s.query(UserParam).filter_by(user_id=uid, level="global").count() == int(case == "valid")

def test_accessory_feedback_reaches_the_accessory_rule(account):
    from app.services.accessories import suggest_accessories

    _, uid, _ = account
    with session_scope() as s:
        calibrator.update_accessories(s, uid, ["neck", "hands"])
    with session_scope() as s:
        for kind, temperature in (("scarf", 10.5), ("gloves", 5.5)):
            assert kind not in {a.kind for a in suggest_accessories(temperature)}
            threshold = calibrator.accessory_threshold(s, uid, kind)
            suggestions = suggest_accessories(temperature, thresholds={kind: threshold})
            assert kind in {a.kind for a in suggestions}


@pytest.mark.parametrize("activity,expected", [
    ("walking", "/?activity=walking"),
    ("sitting", "/"),
    ("unknown", "/"),
    (None, "/"),
])
def test_feedback_returns_to_recorded_activity(account, activity, expected):
    """反馈后继续查看原活动的搭配，忽略表单中的活动值。"""
    client, uid, _ = account
    with session_scope() as s:
        rec = Recommendation(user_id=uid, activity=activity, ta=18, target_clo=0.8,
                             candidates=[{"items": []}])
        s.add(rec)
        s.flush()
        rid = rec.id

    response = client.post("/recommend/feedback", data={
        "rec_id": rid, "tsv": "ok", "wore_recommended": "no",
        "chose_index": 0, "activity": "standing",
    })
    assert response.status_code == 302
    assert response.location == expected
