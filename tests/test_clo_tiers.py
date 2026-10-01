"""
衣柜「薄 / 差不多 / 厚」三档的功能测试

运行：
    python tests/test_clo_tiers.py

覆盖：
  · 档位锚点本身：26 类齐全、薄 < 默认 < 厚、与 CSV 两列一致
  · 录入时选档位 → 写入 clo_override，effective_clo 随之变化
  · 已有衣物改档位；选「差不多」回到类别默认热阻
  · 档位 token 白名单：非法值一律拒绝，不能被当成热阻写进去
  · 归属校验：不能改他人的衣物
  · 衣柜页确实渲染出档位控件（模板回归）

使用独立的临时数据库，不会影响开发库。
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_clo_tiers.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

from app import create_app  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import GarmentCategory, User, WardrobeItem  # noqa: E402
from app.services import clo_tiers  # noqa: E402

USER = "tiertest"
OTHER = "tiertest2"
REL = "tierrel"
PWD = "tiertest123"


class TestTierAnchors(unittest.TestCase):
    """档位锚点本身的自洽性。"""

    def test_all_categories_have_tiers(self):
        tiers = clo_tiers.all_tiers()
        self.assertEqual(len(tiers), 26, "26 个类别都应带三档锚点")

    def test_strictly_increasing(self):
        for name, t in clo_tiers.all_tiers().items():
            with self.subTest(name=name):
                self.assertLess(t.thin, t.default)
                self.assertLess(t.default, t.thick)

    def test_clo_for_maps_tokens(self):
        t = clo_tiers.tiers_for("厚羽绒服")
        self.assertIsNotNone(t)
        self.assertEqual(clo_tiers.clo_for("厚羽绒服", clo_tiers.TIER_THIN), t.thin)
        self.assertEqual(clo_tiers.clo_for("厚羽绒服", clo_tiers.TIER_THICK), t.thick)
        # 「差不多」表示不覆盖，返回 None 由调用方回落到类别默认值
        self.assertIsNone(clo_tiers.clo_for("厚羽绒服", clo_tiers.TIER_DEFAULT))

    def test_token_and_label_round_trip(self):
        t = clo_tiers.tiers_for("衬衫")
        self.assertEqual(clo_tiers.token_for("衬衫", None), clo_tiers.TIER_DEFAULT)
        self.assertEqual(clo_tiers.token_for("衬衫", t.thin), clo_tiers.TIER_THIN)
        self.assertEqual(clo_tiers.token_for("衬衫", t.thick), clo_tiers.TIER_THICK)
        # 认不出来的值不能假装成某一档
        self.assertEqual(clo_tiers.token_for("衬衫", 0.123456), "")
        self.assertEqual(clo_tiers.label_for("衬衫", 0.123456), "自定义")
        # 标签只给档位词，不带 clo 数值——界面上不出现用户看不懂的 0.几
        self.assertEqual(clo_tiers.label_for("衬衫", t.thick), "厚一些")
        self.assertNotIn("0.", clo_tiers.label_for("衬衫", t.thick))

    def test_unknown_category_degrades(self):
        self.assertFalse(clo_tiers.has_tiers("不存在的类别"))
        self.assertIsNone(clo_tiers.tiers_for("不存在的类别"))
        self.assertIsNone(clo_tiers.clo_for("不存在的类别", clo_tiers.TIER_THIN))
        self.assertIsNone(clo_tiers.label_for("不存在的类别", None))

    # ---- 相对分档：以用户已有衣物为基准 ----
    def test_candidates_are_relative_to_anchor(self):
        t = clo_tiers.tiers_for("薄毛衣")           # 0.17 / 0.25 / 0.36
        c = clo_tiers.candidates("薄毛衣", 0.30)     # 以用户那件 0.30 为基准
        self.assertAlmostEqual(c.default, 0.30, places=6)
        self.assertAlmostEqual(c.thin, 0.30 * t.thin / t.default, delta=0.005)
        self.assertAlmostEqual(c.thick, 0.30 * t.thick / t.default, delta=0.005)
        # 步长两侧必然跨过基准，故三档严格递增（不会出现「选了没变化」）
        self.assertLess(c.thin, c.default)
        self.assertLess(c.default, c.thick)

    def test_anchor_equal_to_default_degrades_to_standard(self):
        """锚点恰好是类别默认档时，相对分档 = 标准档位。"""
        t = clo_tiers.tiers_for("衬衫")
        c = clo_tiers.candidates("衬衫", t.default)
        self.assertAlmostEqual(c.thin, t.thin, places=6)
        self.assertAlmostEqual(c.thick, t.thick, places=6)

    def test_clo_for_distinguishes_anchor_presence(self):
        # 无参照件：「差不多」= 不覆盖，回落类别默认值
        self.assertIsNone(clo_tiers.clo_for("衬衫", clo_tiers.TIER_DEFAULT, None))
        # 有参照件：「差不多」= 参照件的热阻
        self.assertAlmostEqual(
            clo_tiers.clo_for("衬衫", clo_tiers.TIER_DEFAULT, 0.30), 0.30, places=6)
        # 薄/厚 = 参照件 × 该类档位比
        thin = clo_tiers.clo_for("衬衫", clo_tiers.TIER_THIN, 0.30)
        self.assertLess(thin, 0.30)
        self.assertAlmostEqual(thin, 0.30 * 0.19 / 0.25, delta=0.005)

    def test_token_and_label_follow_the_anchor(self):
        c = clo_tiers.candidates("衬衫", 0.30)
        self.assertEqual(clo_tiers.token_for("衬衫", c.thin, 0.30), clo_tiers.TIER_THIN)
        self.assertEqual(clo_tiers.token_for("衬衫", c.thick, 0.30), clo_tiers.TIER_THICK)
        self.assertEqual(clo_tiers.token_for("衬衫", c.default, 0.30), clo_tiers.TIER_DEFAULT)
        self.assertIn("薄一些", clo_tiers.label_for("衬衫", c.thin, 0.30))
        # 换了参照件之后，旧值不再是任何一档 → 老实显示为自定义
        self.assertEqual(clo_tiers.token_for("衬衫", c.thin, 0.50), "")
        self.assertIn("自定义", clo_tiers.label_for("衬衫", c.thin, 0.50))
        # 有参照件、但该单品没设过档位 → 不应假装选中任何一档
        self.assertEqual(clo_tiers.token_for("衬衫", None, 0.30), "")
        self.assertEqual(clo_tiers.token_for("衬衫", None, None), clo_tiers.TIER_DEFAULT)


class TestTierRoutes(unittest.TestCase):
    """衣柜界面上的档位读写。"""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.app.config["PROPAGATE_EXCEPTIONS"] = False
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = cls.app.test_client()
        cls.other = cls.app.test_client()
        for client, name in ((cls.client, USER), (cls.other, OTHER)):
            client.post("/auth/register",
                        data={"username": name, "password": PWD, "password2": PWD},
                        follow_redirects=True)
            client.post("/auth/login", data={"username": name, "password": PWD},
                        follow_redirects=True)

    def _category(self, name: str) -> GarmentCategory:
        with session_scope() as s:
            return s.query(GarmentCategory).filter_by(name=name).one()

    def _items(self, username: str) -> list[WardrobeItem]:
        with session_scope() as s:
            uid = s.query(User).filter_by(username=username).one().id
            return s.query(WardrobeItem).filter_by(user_id=uid).all()

    def _add(self, category: str, tier: str, nickname: str = "") -> int:
        cat = self._category(category)
        resp = self.client.post("/wardrobe/add", data={
            "category_id": cat.id, "clo_tier": tier, "nickname": nickname,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        items = [i for i in self._items(USER) if i.nickname == (nickname or None)]
        self.assertTrue(items, "衣物应已加入衣柜")
        return items[-1].id

    def _item(self, item_id: int) -> dict:
        """
        取一件衣物的只读快照。

        为什么要取快照：session_scope 退出后实例已脱离会话，
        再访问 it.category 会触发懒加载并抛 DetachedInstanceError。
        """
        with session_scope() as s:
            it = s.query(WardrobeItem).filter_by(id=item_id).one()
            return {
                "clo_override": it.clo_override,
                "effective_clo": it.effective_clo,
                "category": it.category.name,
                "category_clo": it.category.clo,
            }

    def test_add_with_thick_tier_writes_override(self):
        item_id = self._add("厚羽绒服", clo_tiers.TIER_THICK, "厚羽绒测试")
        t = clo_tiers.tiers_for("厚羽绒服")
        it = self._item(item_id)
        self.assertAlmostEqual(it["clo_override"], t.thick, places=6)
        self.assertAlmostEqual(it["effective_clo"], t.thick, places=6)

    def test_add_with_default_tier_keeps_category_clo(self):
        item_id = self._add("衬衫", clo_tiers.TIER_DEFAULT, "默认衬衫测试")
        it = self._item(item_id)
        self.assertIsNone(it["clo_override"])
        self.assertAlmostEqual(it["effective_clo"], it["category_clo"], places=6)

    def test_set_tier_then_back_to_default(self):
        item_id = self._add("薄毛衣", clo_tiers.TIER_DEFAULT, "毛衣换档测试")
        t = clo_tiers.tiers_for("薄毛衣")

        # 改到薄档
        resp = self.client.post(f"/wardrobe/{item_id}/tier",
                                data={"clo_tier": clo_tiers.TIER_THIN},
                                follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertAlmostEqual(self._item(item_id)["clo_override"], t.thin, places=6)

        # 改到厚档
        self.client.post(f"/wardrobe/{item_id}/tier",
                         data={"clo_tier": clo_tiers.TIER_THICK},
                         follow_redirects=True)
        self.assertAlmostEqual(self._item(item_id)["clo_override"], t.thick, places=6)

        # 回到默认
        self.client.post(f"/wardrobe/{item_id}/tier",
                         data={"clo_tier": clo_tiers.TIER_DEFAULT},
                         follow_redirects=True)
        it = self._item(item_id)
        self.assertIsNone(it["clo_override"])
        self.assertAlmostEqual(it["effective_clo"], it["category_clo"], places=6)

    def test_invalid_tier_token_is_rejected(self):
        """档位必须是白名单 token：不能拿它当任意热阻写入接口。"""
        item_id = self._add("卫衣", clo_tiers.TIER_DEFAULT, "非法档位测试")
        for bad in ("0.99", "thin'); DROP", "", "THICK", "自定义"):
            with self.subTest(token=bad):
                resp = self.client.post(f"/wardrobe/{item_id}/tier",
                                        data={"clo_tier": bad},
                                        follow_redirects=True)
                self.assertEqual(resp.status_code, 200)
                self.assertIsNone(self._item(item_id)["clo_override"],
                                  f"非法档位 {bad!r} 不应写入热阻")

        # 录入时同样只认白名单
        cat = self._category("卫衣")
        self.client.post("/wardrobe/add", data={
            "category_id": cat.id, "clo_tier": "0.99", "nickname": "非法录入",
        }, follow_redirects=True)
        added = [i for i in self._items(USER) if i.nickname == "非法录入"]
        self.assertFalse(added, "非法档位不应创建衣物")

    def test_cannot_change_other_users_item(self):
        item_id = self._add("短裤", clo_tiers.TIER_DEFAULT, "归属测试")
        resp = self.other.post(f"/wardrobe/{item_id}/tier",
                               data={"clo_tier": clo_tiers.TIER_THICK},
                               follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(self._item(item_id)["clo_override"],
                          "他人不得改写这件衣物的档位")

    def test_wardrobe_page_renders_tier_controls(self):
        item_id = self._add("抓绒衣", clo_tiers.TIER_THICK, "页面渲染测试")
        # 注意尾斜杠：路由是 /wardrobe/，无斜杠会 308 重定向
        resp = self.client.get("/wardrobe/")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        # 录入表单里有三档
        self.assertIn("clo_tier", body, "页面应渲染档位控件")
        self.assertIn(clo_tiers.TIER_LABELS[clo_tiers.TIER_THIN], body)
        self.assertIn(clo_tiers.TIER_LABELS[clo_tiers.TIER_THICK], body)
        # 该单品的「改厚薄」表单也渲染出来了，且当前档位（厚）处于选中态
        form = re.search(rf'action="/wardrobe/{item_id}/tier".*?</form>', body, re.S)
        self.assertIsNotNone(form, "单品行应渲染「改厚薄」表单")
        self.assertRegex(form.group(0), r'value="thick"\s*\n?\s*checked')
        # 列表标签回显档位
        self.assertIn("厚一些", body)


class TestRelativeTiering(unittest.TestCase):
    """
    已有同类衣物时，三档以那件为基准——即「拿旧衣服当锚点」的核心行为。

    规则：该类别**最早录入**的那件就是基准本身（它自己按标准档位），
    之后录入的同类衣物都以它为基准。这条规则保证档位不随时间漂移。
    """

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.app.config["PROPAGATE_EXCEPTIONS"] = False
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = cls.app.test_client()
        cls.client.post("/auth/register",
                        data={"username": REL, "password": PWD, "password2": PWD},
                        follow_redirects=True)
        cls.client.post("/auth/login", data={"username": REL, "password": PWD},
                        follow_redirects=True)

    def _add(self, category: str, tier: str, nickname: str) -> int:
        with session_scope() as s:
            cid = s.query(GarmentCategory).filter_by(name=category).one().id
        resp = self.client.post("/wardrobe/add", data={
            "category_id": cid, "clo_tier": tier, "nickname": nickname,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        with session_scope() as s:
            uid = s.query(User).filter_by(username=REL).one().id
            return (s.query(WardrobeItem)
                    .filter_by(user_id=uid, nickname=nickname).one().id)

    def _clo(self, item_id: int) -> float | None:
        with session_scope() as s:
            return s.query(WardrobeItem).filter_by(id=item_id).one().clo_override

    def _set(self, item_id: int, tier: str):
        return self.client.post(f"/wardrobe/{item_id}/tier",
                                data={"clo_tier": tier}, follow_redirects=True)

    def test_relative_tiering_uses_existing_garment(self):
        cat = "长袖T恤"                        # 标准档 0.15 / 0.22 / 0.32
        t = clo_tiers.tiers_for(cat)

        # ① 第一件（即基准件）：没有参照件 → 按标准档位
        first = self._add(cat, clo_tiers.TIER_DEFAULT, "基准长袖T")
        self.assertIsNone(self._clo(first), "无参照件时「差不多」不写覆盖值")
        self._set(first, clo_tiers.TIER_THIN)
        self.assertAlmostEqual(self._clo(first), t.thin, places=6)

        # ② 第二件：以基准件（0.15）为参照 →「差不多」= 0.15，而不是类别默认 0.22
        second = self._add(cat, clo_tiers.TIER_DEFAULT, "第二件长袖T")
        self.assertAlmostEqual(self._clo(second), t.thin, places=6)
        self.assertNotAlmostEqual(self._clo(second), t.default, places=6)

        # ③ 第二件选「厚一些」→ 0.15 × (0.32/0.22)
        self._set(second, clo_tiers.TIER_THICK)
        self.assertAlmostEqual(self._clo(second),
                               round(t.thin * t.thick / t.default, 2), places=6)

        # ④ 基准件自己不受影响：再选仍按标准档位，不随第二件漂移
        self._set(first, clo_tiers.TIER_THICK)
        self.assertAlmostEqual(self._clo(first), t.thick, places=6)

        # ⑤ 两件的档位都应认得出来，页面不该出现「自定义」
        body = self.client.get("/wardrobe/").get_data(as_text=True)
        self.assertNotIn("自定义", body)
        # 基准件的「跟哪件比」应指向第二件（回显当初的基准）
        sel = re.search(rf'id="anchor_{first}".*?</select>', body, re.S)
        self.assertIsNotNone(sel, "单品行应渲染「跟哪件比」下拉")
        self.assertIn(f'value="{second}" selected', sel.group(0))
        # 档位表单里不得出现 clo 数值（用户看不懂 0.几）
        tier_form = re.search(rf'action="/wardrobe/{second}/tier".*?</form>',
                              body, re.S).group(0)
        self.assertNotRegex(tier_form, r"\d\.\d\d",
                            "档位表单里不该出现 clo 数值")

    def test_explicit_anchor_choice_is_used(self):
        """显式指定参照件时，按那件的热阻换算三档。"""
        cat = "抓绒衣"
        t = clo_tiers.tiers_for(cat)
        base = self._add(cat, clo_tiers.TIER_THIN, "薄抓绒")
        self.assertAlmostEqual(self._clo(base), t.thin, places=6)

        with session_scope() as s:
            cid = s.query(GarmentCategory).filter_by(name=cat).one().id
        self.client.post("/wardrobe/add", data={
            "category_id": cid,
            "clo_tier": clo_tiers.TIER_THICK,
            "nickname": "厚抓绒",
            "anchor_item_id": base,          # 用户指定：跟「薄抓绒」比
        }, follow_redirects=True)

        with session_scope() as s:
            uid = s.query(User).filter_by(username=REL).one().id
            it = s.query(WardrobeItem).filter_by(user_id=uid, nickname="厚抓绒").one()
            want = clo_tiers.clo_for(cat, clo_tiers.TIER_THICK, t.thin)
            self.assertAlmostEqual(it.clo_override, want, places=6)

    def test_cross_category_anchor_is_ignored(self):
        """参照件必须同类别：给了别的类别的 id 就退回默认规则，而不是照它换算。"""
        self._add("靴子", clo_tiers.TIER_THICK, "无关的靴子")
        with session_scope() as s:
            uid = s.query(User).filter_by(username=REL).one().id
            boot_id = s.query(WardrobeItem).filter_by(user_id=uid, nickname="无关的靴子").one().id
            cid = s.query(GarmentCategory).filter_by(name="运动裤").one().id

        self.client.post("/wardrobe/add", data={
            "category_id": cid,
            "clo_tier": clo_tiers.TIER_THICK,
            "nickname": "运动裤A",
            "anchor_item_id": boot_id,       # 跨类别，应被忽略
        }, follow_redirects=True)

        t = clo_tiers.tiers_for("运动裤")
        with session_scope() as s:
            uid = s.query(User).filter_by(username=REL).one().id
            it = s.query(WardrobeItem).filter_by(user_id=uid, nickname="运动裤A").one()
            # 该类没有别的衣物可比 → 按标准档位
            self.assertAlmostEqual(it.clo_override, t.thick, places=6)

    def test_duplicate_names_get_serial_numbers(self):
        """同类多件且都没备注名时，参照件选项必须能区分开，否则根本没法选。"""
        cat = "加绒裤"
        with session_scope() as s:
            cid = s.query(GarmentCategory).filter_by(name=cat).one().id
        for _ in range(2):
            self.client.post("/wardrobe/add",
                             data={"category_id": cid,
                                   "clo_tier": clo_tiers.TIER_DEFAULT},
                             follow_redirects=True)

        body = self.client.get("/wardrobe/").get_data(as_text=True)
        data = json.loads(re.search(
            r'<script type="application/json" id="tier-anchor-data">(.*?)</script>',
            body, re.S).group(1))
        names = [i["name"] for i in data[str(cid)]]
        self.assertEqual(len(names), 2)
        self.assertEqual(len(set(names)), 2, f"同名衣物应有区分：{names}")
        self.assertIn(f"{cat} #2", names)

    def test_add_form_offers_anchor_picker(self):
        """
        录入表单要能「指定跟哪件衣服比」：把候选清单随页面发下去，
        由 js/wardrobe_tier.js 在下拉变化时填充。

        这里只验证服务端给出的候选清单；脚本在浏览器里的行为无法在这套测试里断言
        （其渲染逻辑另用 Node 假 DOM 验证）。
        用卫衣（本类其他用例没碰过）以保证与测试执行顺序无关。
        """
        cat = "卫衣"
        t = clo_tiers.tiers_for(cat)
        ref = self._add(cat, clo_tiers.TIER_THIN, "薄卫衣")
        self.assertAlmostEqual(self._clo(ref), t.thin, places=6)

        body = self.client.get("/wardrobe/").get_data(as_text=True)
        for needle in ('id="tierCompare"', 'id="anchorSelect"',
                       'name="anchor_item_id"', "wardrobe_tier.js"):
            self.assertIn(needle, body)
        m = re.search(
            r'<script type="application/json" id="tier-anchor-data">(.*?)</script>',
            body, re.S)
        self.assertIsNotNone(m, "页面应带参照件候选清单")
        data = json.loads(m.group(1))
        with session_scope() as s:
            cid = s.query(GarmentCategory).filter_by(name=cat).one().id
        self.assertEqual([i["name"] for i in data[str(cid)]], ["薄卫衣"],
                         "该类已有的衣物应成为可选的参照件")
        self.assertEqual(data[str(cid)][0]["id"], ref, "候选清单里应带参照件的 id")


if __name__ == "__main__":
    unittest.main(verbosity=2)
