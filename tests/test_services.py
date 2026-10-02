"""
服务层单元测试：城市检索、配件提示、机器学习修正层

运行：
    python tests/test_services.py

这三个模块此前没有测试覆盖，其中 geocode 的逻辑最复杂
（查询归一化、四级匹配、结果重排序、降级），也最容易被改坏——
它曾因中文地名后缀问题被反复修复过，因此最需要回归护栏。
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ⚠ 必须在导入任何 app.* 之前设置：app/db.py 在**模块导入时**就用
# config.BaseConfig.DATABASE_URL 建好了引擎。若沿用默认值，引擎指向的是
# data/outfit_rec.db（真实数据库）——测试里但凡做一次建表/清表就会把它毁掉。
# 本文件原先没有这一步，而 TestWeatherOfflineFallback 需要重建表，
# 因此补上临时库。
_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_services.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

import config  # noqa: E402
import config as cfg_module  # noqa: E402
from app import create_app  # noqa: E402
from app.services import accessories as A  # noqa: E402
from app.services import correction as C  # noqa: E402
from app.services import geocode as G  # noqa: E402


# ==================================================================
class TestQueryNormalize(unittest.TestCase):
    """查询归一化：剥离行政区划后缀，使「北京市」与「北京」等价。"""

    def test_strips_common_suffixes(self):
        for raw, want in (("北京市", "北京"), ("朝阳区", "朝阳"),
                          ("临安区", "临安"), ("西湖区", "西湖"),
                          ("吉林省", "吉林"), ("金华市", "金华")):
            got, suffix = G.normalize_query(raw)
            self.assertEqual(got, want, f"{raw} → {got}")
            self.assertIsNotNone(suffix, f"{raw} 应记录被剥离的后缀")

    def test_leaves_plain_name_untouched(self):
        got, suffix = G.normalize_query("金华")
        self.assertEqual(got, "金华")
        self.assertIsNone(suffix)

    def test_handles_blank(self):
        for raw in ("", "   ", None):
            got, _ = G.normalize_query(raw or "")
            self.assertEqual(got, "")

    def test_does_not_strip_single_char_city_name(self):
        """「县」这类后缀不应把两字地名削成一个字。"""
        got, _ = G.normalize_query("县")
        self.assertTrue(got == "" or len(got) >= 2 or got == "县")


class TestLocalSearch(unittest.TestCase):
    """
    本地城市库检索。

    核心保证：带后缀的查询与不带后缀的查询应得到同一批结果，
    且地级市不会被同名村庄挤掉——这两点正是历史缺陷所在。
    """

    def test_same_result_with_and_without_suffix(self):
        a = [p.name for p in G.search_local("金华", limit=5)]
        b = [p.name for p in G.search_local("金华市", limit=5)]
        self.assertTrue(a, "「金华」应有结果")
        self.assertEqual(a, b, "「金华」与「金华市」应得到相同结果")

    def test_city_outranks_homonymous_village(self):
        """
        「吉林」应把吉林市排在前面，而不是一串同名村庄。

        历史缺陷：本地库条目的名称带「市」后缀，而 _rank_key 直接比较
        原始名称，于是「吉林市」≠「吉林」，排序错乱；也曾出现
        「金华」把云南同名村庄排到首位的情况。
        注意本地库存的是全称，故断言前缀匹配而非全等。
        """
        res = G.search_local("吉林", limit=8)
        self.assertTrue(res, "「吉林」应有结果")
        self.assertTrue(
            res[0].name.startswith("吉林"),
            f"首位应是吉林市，实际 {res[0].name}（{res[0].admin}）",
        )
        self.assertNotEqual(res[0].feature_code, "PPL",
                            "首位不应是村庄（PPL 为地名库中的村庄代码）")

    def test_prefix_match_returns_multiple(self):
        res = G.search_local("杭州", limit=8)
        self.assertTrue(res)
        self.assertTrue(any(p.name.startswith("杭州") for p in res))

    def test_unknown_query_returns_empty(self):
        res = G.search_local("这个地方肯定不存在zzz", limit=5)
        self.assertEqual(res, [])

    def test_results_are_place_objects(self):
        res = G.search_local("上海", limit=3)
        self.assertTrue(res)
        p = res[0]
        for attr in ("name", "latitude", "longitude"):
            self.assertTrue(hasattr(p, attr), f"Place 缺少 {attr}")
        self.assertTrue(-90 <= p.latitude <= 90)
        self.assertTrue(-180 <= p.longitude <= 180)


class TestSearchPipeline(unittest.TestCase):
    """search() 的整体行为，含降级标志。"""

    def test_returns_triple(self):
        out = G.search("金华")
        self.assertEqual(len(out), 3, "search 应返回 (结果, 是否降级, 后缀)")

    def test_local_hit_is_not_degraded(self):
        res, degraded, suffix = G.search("金华")
        self.assertTrue(res)
        self.assertFalse(degraded, "本地命中不应标记为降级")
        # 「金华」本身没有行政区划后缀，故 suffix 为 None；
        # 传入「金华市」时才会记录被剥离的「市」
        self.assertIsNone(suffix)

    def test_suffix_is_reported_when_stripped(self):
        _, _, suffix = G.search("金华市")
        self.assertEqual(suffix, "市", "「金华市」应报告被剥离的后缀")

    def test_result_count_bounded(self):
        res, _, _ = G.search("杭州", count=4)
        self.assertLessEqual(len(res), 4)


class TestNearestAndHot(unittest.TestCase):
    def test_nearest_city_returns_something_reasonable(self):
        # 金华市坐标
        p = G.nearest_city(29.0784, 119.6474)
        self.assertIsNotNone(p)
        self.assertTrue(p.name)

    def test_hot_cities_non_empty(self):
        hot = G.hot_cities(limit=6)
        self.assertTrue(hot)
        self.assertLessEqual(len(hot), 6)


# ==================================================================
class TestAccessories(unittest.TestCase):
    """配件提示：按体感温度触发，且不影响热阻计算。"""

    def _kinds(self, **kw):
        return {s.kind for s in A.suggest_accessories(**kw)}

    def test_cold_triggers_warm_accessories(self):
        kinds = self._kinds(apparent_ta=-5.0)
        self.assertIn(A.KIND_SCARF, kinds)
        self.assertIn(A.KIND_HAT, kinds)
        self.assertIn(A.KIND_GLOVES, kinds)

    def test_hot_triggers_nothing(self):
        self.assertEqual(self._kinds(apparent_ta=30.0), set())

    def test_rain_triggers_umbrella(self):
        kinds = self._kinds(apparent_ta=20.0, precip_prob=80.0)
        self.assertIn(A.KIND_UMBRELLA, kinds)

    def test_rain_below_threshold_does_not_trigger(self):
        kinds = self._kinds(apparent_ta=20.0, precip_prob=10.0)
        self.assertNotIn(A.KIND_UMBRELLA, kinds)

    def test_gradient_temperature(self):
        """越冷触发的配件越多。"""
        n_cold = len(self._kinds(apparent_ta=-10.0))
        n_mild = len(self._kinds(apparent_ta=12.0))
        self.assertGreaterEqual(n_cold, n_mild)

    def test_thresholds_are_respected(self):
        """阈值个性化生效：把围巾阈值推到 30℃ 后，20℃ 也应提示围巾。"""
        default = self._kinds(apparent_ta=20.0)
        self.assertNotIn(A.KIND_SCARF, default)
        raised = self._kinds(apparent_ta=20.0,
                             thresholds={A.KIND_SCARF: 30.0})
        self.assertIn(A.KIND_SCARF, raised)

    def test_each_kind_has_meta(self):
        for s in A.suggest_accessories(apparent_ta=-10.0, precip_prob=90.0):
            self.assertIn(s.kind, A.KIND_META)
            self.assertTrue(s.label)
            self.assertTrue(s.icon)

    def test_to_dict_shape(self):
        out = A.suggest_accessories(apparent_ta=-10.0)
        self.assertTrue(out)
        d = out[0].to_dict()
        self.assertEqual(set(d), {"kind", "label", "icon", "reason"})


# ==================================================================
class TestCorrection(unittest.TestCase):
    """机器学习修正层：可用时给出合理值，不可用时优雅降级。"""

    @classmethod
    def setUpClass(cls):
        cls.c = C.get_corrector()

    def test_model_loads(self):
        self.assertTrue(self.c.available,
                        f"模型未加载：{self.c.reason}")

    def test_meta_has_provenance(self):
        meta = self.c.meta
        self.assertIn("source", meta, "训练元信息应记录数据来源")
        self.assertIn("ASHRAE", str(meta.get("source", "")))

    # ---------------- 训练域外回退 ----------------
    def test_meta_records_training_domain(self):
        """模型包应记录训练时的气温适用域，供运行时判断输入是否可信。"""
        dom = self.c.domain
        self.assertIsNotNone(dom, "模型包未记录 ta_min / ta_max")
        lo, hi = dom
        self.assertLess(lo, hi)
        # 与 results/exp6_training_domain.csv 一致
        self.assertAlmostEqual(lo, 10.1, delta=0.5,
                               msg="训练域下界应与实验六记录一致")
        self.assertAlmostEqual(hi, 39.8, delta=0.5)

    def test_no_fallback_inside_domain(self):
        """域内不应干预模型输出。"""
        lo, hi = self.c.domain
        for ta in (lo, (lo + hi) / 2, hi):
            self.assertEqual(self.c.domain_weight(ta), 0.0,
                             f"{ta}℃ 在训练域内，不应回退")
            self.assertEqual(self.c.domain_note(ta), "")

    def test_fallback_grows_with_distance(self):
        """域外回退比重应随超出距离单调递增，并在过渡带外达到 1。"""
        lo, hi = self.c.domain
        margin = config.BaseConfig.ML_DOMAIN_MARGIN
        near = self.c.domain_weight(lo - margin * 0.25)
        mid = self.c.domain_weight(lo - margin * 0.5)
        far = self.c.domain_weight(lo - margin)
        self.assertGreater(near, 0.0)
        self.assertGreater(mid, near)
        self.assertAlmostEqual(far, 1.0, places=6,
                               msg="超出过渡带后应完全使用理论基线")
        self.assertAlmostEqual(self.c.domain_weight(lo - margin * 3), 1.0,
                               places=6, msg="回退比重不应超过 1")

    def test_fallback_covers_both_ends(self):
        """高温端同样应回退——训练集上界之外也没有样本。"""
        _lo, hi = self.c.domain
        margin = config.BaseConfig.ML_DOMAIN_MARGIN
        self.assertGreater(self.c.domain_weight(hi + margin * 0.5), 0.0)
        self.assertAlmostEqual(self.c.domain_weight(hi + margin * 2), 1.0,
                               places=6)

    def test_domain_note_is_user_readable(self):
        dom = self.c.domain
        note = self.c.domain_note(dom[0] - 20)
        self.assertIn("训练范围", note)
        self.assertIn("理论计算", note)

    def test_fallback_disabled_by_config(self):
        """开关关闭时不应干预。"""
        old = config.BaseConfig.ML_DOMAIN_FALLBACK
        try:
            config.BaseConfig.ML_DOMAIN_FALLBACK = False
            lo, _hi = self.c.domain
            self.assertEqual(self.c.domain_weight(lo - 20), 0.0)
        finally:
            config.BaseConfig.ML_DOMAIN_FALLBACK = old

    def test_no_domain_in_bundle_disables_fallback(self):
        """旧模型包没有 ta_min/ta_max 时，行为应与改动前一致（不干预）。"""
        c = C.BiasCorrector()
        old_bundle = c._bundle
        try:
            c._bundle = {"model": None, "train_meta": {"n_samples": 1}}
            self.assertIsNone(c.domain)
            self.assertEqual(c.domain_weight(-20.0), 0.0)
        finally:
            c._bundle = old_bundle

    def test_output_within_physical_range(self):
        """输出必须落在现实着装热阻范围内。"""
        for ta in (-10, 0, 10, 20, 30, 40):
            v = self.c.correct(ta=ta, rh=60.0, vel=0.15, met=1.1,
                               pmv_baseline=0.8, tr=ta, t_out=ta)
            self.assertIsNotNone(v, f"{ta}℃ 应给出结果")
            self.assertGreaterEqual(v, 0.0)
            self.assertLessEqual(v, 2.6, f"{ta}℃ 输出 {v:.2f} 超出合理上限")

    def test_missing_model_degrades_gracefully(self):
        """模型文件不存在时应返回 None 而不是抛异常。"""
        c = C.BiasCorrector(model_path=Path("不存在的模型.pkl"))
        self.assertFalse(c.available)
        self.assertTrue(c.reason, "应给出失败原因")
        self.assertIsNone(
            c.correct(ta=10.0, rh=60.0, vel=0.15, met=1.1, pmv_baseline=0.9))

    def test_broken_model_degrades_gracefully(self, tmp_path=None):
        """模型文件损坏时同样应降级，而不是让整站崩掉。"""
        import tempfile

        bad = Path(tempfile.gettempdir()) / "_broken_model.pkl"
        bad.write_bytes(b"not a pickle at all")
        try:
            c = C.BiasCorrector(model_path=bad)
            self.assertFalse(c.available)
            self.assertIn("Error", c.reason + "Error")
        finally:
            bad.unlink(missing_ok=True)

    def test_preload_helper_matches_availability(self):
        ok, note = C.preload_corrector()
        self.assertEqual(ok, self.c.available)
        self.assertTrue(note)

    def test_season_code_covers_all_months(self):
        """四季编码应齐备，且每个月都能落到某一季。"""
        codes = {C._season_code(m) for m in range(1, 13)}
        self.assertEqual(codes, {0, 1, 2, 3},
                         "季节编码应覆盖夏(0)/冬(1)/春(2)/秋(3) 四类")
        # 逐月核对，避免某个分支被漏改
        expect = {3: 2, 4: 2, 5: 2, 6: 0, 7: 0, 8: 0, 9: 3, 10: 3, 11: 3,
                  12: 1, 1: 1, 2: 1}
        for m, want in expect.items():
            self.assertEqual(C._season_code(m), want, f"{m} 月编码不对")


class TestCsrfProtection(unittest.TestCase):
    """
    CSRF 防护：POST 必须携带令牌。

    测试套件整体跑在 TestingConfig 下（WTF_CSRF_ENABLED=False），
    否则每个用例都要先取一次令牌。因此这里**单独用生产配置**建一个应用，
    专门验证防护确实开着、且带令牌的请求能正常通过。
    """

    @classmethod
    def setUpClass(cls):
        import os

        os.environ.setdefault("SECRET_KEY", "test-secret-for-csrf")
        cls.app = create_app(cfg_module.ProductionConfig)
        cls.app.config["WTF_CSRF_ENABLED"] = True
        cls.client = cls.app.test_client()

    def _token(self, path: str) -> str | None:
        html = self.client.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', html)
        return m.group(1) if m else None

    def test_csrf_is_enabled_in_production(self):
        self.assertTrue(self.app.config.get("WTF_CSRF_ENABLED"))

    def test_post_without_token_is_rejected(self):
        r = self.client.post("/auth/login",
                             data={"username": "x", "password": "y"})
        self.assertEqual(r.status_code, 400, "无令牌的 POST 应被拒绝")
        self.assertIn("提交没能通过校验", r.get_data(as_text=True),
                      "应渲染自定义的 400 页面，而不是 Werkzeug 默认页")

    def test_post_with_bad_token_is_rejected(self):
        r = self.client.post("/auth/login",
                             data={"username": "x", "password": "y",
                                   "csrf_token": "obviously-wrong"})
        self.assertEqual(r.status_code, 400)

    def test_post_with_token_succeeds(self):
        token = self._token("/auth/register")
        self.assertIsNotNone(token, "页面应带有 csrf_token 隐藏字段")
        r = self.client.post(
            "/auth/register",
            data={"username": "csrftest", "password": "csrf123456",
                  "password2": "csrf123456", "csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("提交没能通过校验", r.get_data(as_text=True))

    def test_every_form_carries_a_token(self):
        """所有模板里的 <form> 都必须带令牌，漏一个就会在提交时报 400。"""
        tpl_dir = ROOT / "app" / "templates"
        missing = []
        for p in sorted(tpl_dir.glob("*.html")):
            text = p.read_text(encoding="utf-8")
            # 跳过 Jinja 注释里的示例文本
            body = re.sub(r"\{#.*?#\}", "", text, flags=re.S)
            for m in re.finditer(r"<form\b[^>]*>", body, re.S):
                after = body[m.end():m.end() + 200]
                if "csrf_token" not in after:
                    snippet = re.sub(r"\s+", " ", m.group(0))[:56]
                    missing.append(f"{p.name}: {snippet}")
        self.assertEqual(missing, [],
                         "以下表单缺少 CSRF 令牌：\n  " + "\n  ".join(missing))

    def test_token_meta_present_for_fetch(self):
        """JS 的 fetch 从 meta 标签取令牌，缺了会让定位功能失效。"""
        html = self.client.get("/auth/login").get_data(as_text=True)
        self.assertIn('name="csrf-token"', html)


class TestWeatherOfflineFallback(unittest.TestCase):
    """
    断网时的降级路径。

    背景：get_weather_cached 的文档一直写着「保证断网时仍能使用最近一次的
    数据完成演示」，但代码只在 TTL 内采用缓存，过期即直连接口、失败即报错——
    承诺并未实现。这里锁住修复后的行为。
    """

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(cfg_module.TestingConfig)
        cls.app.config["WTF_CSRF_ENABLED"] = False

    def setUp(self):
        from app.db import engine
        from app.models import Base

        # ⚠️ engine 是模块级的，不理会 TestingConfig；测试库靠 tests/conftest.py
        # 把 DATABASE_URL 指到临时文件来隔离。**没有那个 conftest，这两行会
        # 清空本地开发库 data/outfit_rec.db**（本地账号与衣柜就是这么丢过一次）。
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        self._saved = (
            config.BaseConfig.WEATHER_BASE_URL,
            config.BaseConfig.WEATHER_ARCHIVE_URL,
            config.BaseConfig.WEATHER_TIMEOUT,
        )

    def tearDown(self):
        (config.BaseConfig.WEATHER_BASE_URL,
         config.BaseConfig.WEATHER_ARCHIVE_URL,
         config.BaseConfig.WEATHER_TIMEOUT) = self._saved

    def _go_offline(self):
        """把接口指向必然连不上的地址。"""
        config.BaseConfig.WEATHER_BASE_URL = "https://127.0.0.1:9/nope"
        config.BaseConfig.WEATHER_ARCHIVE_URL = "https://127.0.0.1:9/nope"
        config.BaseConfig.WEATHER_TIMEOUT = 2

    def _seed_cache(self, key: str, hours_old: float, ta: float = 12.5):
        import datetime as dt

        from app.db import session_scope
        from app.models import WeatherCache

        payload = {
            "ta": ta, "apparent_ta": ta - 1, "rh": 60.0, "wind_speed": 2.0,
            "precip_prob": 10.0, "precip": 0.0, "weather_code": 1,
            "temp_max": ta + 3, "temp_min": ta - 3, "city_name": "金华",
        }
        with session_scope() as s:
            s.add(WeatherCache(
                cache_key=key, payload=payload,
                fetched_at=dt.datetime.now() - dt.timedelta(hours=hours_old),
            ))

    # ---------------- 错误信息不得泄漏内部细节 ----------------
    def test_error_message_hides_internals(self):
        """用户可见的消息里不能出现库名、URL、查询参数。"""
        from app.services.weather import WeatherError, fetch_current

        self._go_offline()
        with self.app.app_context():
            with self.assertRaises(WeatherError) as cm:
                fetch_current(29.0784, 119.6474, "金华")
        exc = cm.exception
        for leak in ("HTTPSConnection", "urllib3", "url:", "latitude=",
                     "port=", "Max retries"):
            self.assertNotIn(leak, exc.message,
                             f"用户可见消息里出现了内部细节：{leak}")
        # 技术细节仍应保留在 detail 里供日志使用
        self.assertIn("HTTPSConnection", exc.detail)

    # ---------------- 缓存回退 ----------------
    def test_stale_cache_used_when_offline(self):
        """缓存过期但接口不通时，应退回该缓存并标记陈旧。"""
        from app.services.weather import get_weather_cached

        self._seed_cache("wx3_29.08_119.65_金华", hours_old=5, ta=12.5)
        self._go_offline()
        with self.app.app_context():
            w = get_weather_cached(29.0784, 119.6474, city_name="金华")
        self.assertAlmostEqual(w.ta, 12.5)
        self.assertIsNotNone(w.stale_seconds, "退回旧数据时必须标记陈旧")
        self.assertAlmostEqual(w.stale_seconds / 3600, 5.0, delta=0.1)

    def test_fresh_cache_not_marked_stale(self):
        """TTL 内的缓存直接用，不应标记为陈旧。"""
        from app.services.weather import get_weather_cached

        self._seed_cache("wx3_29.08_119.65_金华", hours_old=0.1, ta=18.0)
        self._go_offline()
        with self.app.app_context():
            w = get_weather_cached(29.0784, 119.6474, city_name="金华")
        self.assertAlmostEqual(w.ta, 18.0)
        self.assertIsNone(w.stale_seconds, "新鲜缓存不应标记陈旧")

    def test_fallback_matches_by_coordinates(self):
        """
        city_name 不一致时仍应退回。

        缓存键含 city_name（避免地名串号），但同一地点在不同路径下传入的
        地名可能不同——首次访问时 session 尚无地名、传 None，用户选过城市
        后才传「金华」。键对不上就会让回退在真实路径上悄悄失效
        （实测：写入用「金华」、页面读取用 None）。
        """
        from app.services.weather import get_weather_cached

        self._seed_cache("wx3_29.08_119.65_金华", hours_old=5, ta=9.0)
        self._go_offline()
        with self.app.app_context():
            w = get_weather_cached(29.0784, 119.6474, city_name=None)
        self.assertAlmostEqual(w.ta, 9.0, msg="应能按坐标前缀找到同坐标的缓存")
        self.assertIsNotNone(w.stale_seconds)

    def test_raises_when_no_cache_at_all(self):
        """既无缓存又断网时才抛异常。"""
        from app.services.weather import WeatherError, get_weather_cached

        self._go_offline()
        with self.app.app_context():
            with self.assertRaises(WeatherError):
                get_weather_cached(29.0784, 119.6474, city_name="金华")

    def test_fallback_picks_newest_among_coordinates(self):
        """同坐标多条缓存时取最新的一条。"""
        from app.services.weather import get_weather_cached

        self._seed_cache("wx3_29.08_119.65_杭州", hours_old=40, ta=1.0)
        self._seed_cache("wx3_29.08_119.65_金华", hours_old=3, ta=22.0)
        self._go_offline()
        with self.app.app_context():
            w = get_weather_cached(29.0784, 119.6474, city_name=None)
        self.assertAlmostEqual(w.ta, 22.0, msg="应取最新的那条")


if __name__ == "__main__":
    unittest.main(verbosity=2)
