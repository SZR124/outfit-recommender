"""
衣柜管理的功能测试

运行：
    python tests/test_wardrobe.py

覆盖：
  · 四个模板（含全类别）的套用与幂等性
  · 重置衣柜，以及随之重置的单品级校准参数
  · 重置后新建衣物的 id 复用问题（详见 routes/wardrobe.py 的说明）

使用独立的临时数据库，不会影响开发库。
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

_TMP_DB = Path(tempfile.gettempdir()) / "outfit_test_wardrobe.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + _TMP_DB.as_posix()

from app import create_app  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import LEVEL_GLOBAL, LEVEL_ITEM, UserParam, WardrobeItem  # noqa: E402
from app.routes.wardrobe import TEMPLATES  # noqa: E402
from app.services.guest import DEFAULT_WARDROBE  # noqa: E402

USER = "wtest"
PWD = "wtest123"


class TestWardrobeTemplates(unittest.TestCase):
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

    def _count(self) -> int:
        with session_scope() as s:
            u = s.query(UserParam).first()  # 触发建表
            del u
            from app.models import User
            uid = s.query(User).filter_by(username=USER).one().id
            return s.query(WardrobeItem).filter_by(user_id=uid).count()

    def _apply(self, key: str):
        return self.client.post(f"/wardrobe/apply-template/{key}",
                                follow_redirects=True)

    def _reset(self):
        return self.client.post("/wardrobe/reset", follow_redirects=True)

    # ---------------- 模板 ----------------
    def test_full_template_covers_all_categories(self):
        """全类别模板必须与服装字典的类别集合完全一致。"""
        self._reset()
        self._apply("full")
        self.assertEqual(self._count(), len(DEFAULT_WARDROBE),
                         "全类别模板的件数与 DEFAULT_WARDROBE 不符")
        self.assertEqual(len(DEFAULT_WARDROBE), 26)

    def test_apply_template_is_idempotent(self):
        """重复套用同一模板不应重复添加。"""
        self._reset()
        self._apply("full")
        n1 = self._count()
        self._apply("full")
        self.assertEqual(self._count(), n1, "重复套用模板产生了重复衣物")

    def test_apply_minimal_after_full_adds_nothing(self):
        """全类别已覆盖全部类别，再套用任何模板都不该新增。"""
        self._reset()
        self._apply("full")
        before = self._count()
        for key in TEMPLATES:
            self._apply(key)
        self.assertEqual(self._count(), before,
                         "全类别仍在时套用其他模板不应新增衣物")

    def test_partial_template_only_fills_gaps(self):
        self._reset()
        self._apply("minimal")
        n_min = self._count()
        self._apply("full")
        self.assertGreater(self._count(), n_min,
                           "套用全类别模板应补上极简款缺少的类别")
        self.assertEqual(self._count(), len(DEFAULT_WARDROBE))

    # ---------------- 重置 ----------------
    def test_clear_empties_wardrobe(self):
        self._apply("full")
        self.assertGreater(self._count(), 0)
        self._reset()
        self.assertEqual(self._count(), 0, "重置后衣柜应无衣物")

    def test_clear_resets_item_level_params_only(self):
        """
        重置必须重置单品级校准，但保留类别级与全局级。

        单品级参数的 scope_key 存的是衣物 id，而 SQLite 的自增主键
        在表重置后会从头分配，旧参数会错误命中新衣物。
        类别/全局参数描述的是人而非衣物，应保留。
        """
        self._reset()
        self._apply("minimal")
        from app.models import User

        with session_scope() as s:
            uid = s.query(User).filter_by(username=USER).one().id
            item = s.query(WardrobeItem).filter_by(user_id=uid).first()
            s.add(UserParam(user_id=uid, level=LEVEL_ITEM,
                            scope_key=str(item.id), delta=0.3, sample_count=20))
            s.add(UserParam(user_id=uid, level="category",
                            scope_key="outer", delta=0.2, sample_count=20))
            g = s.query(UserParam).filter_by(user_id=uid, level=LEVEL_GLOBAL,
                                             scope_key="").one_or_none()
            if g is None:
                s.add(UserParam(user_id=uid, level=LEVEL_GLOBAL, scope_key="",
                                delta=0.25, sample_count=30))
            else:
                g.delta, g.sample_count = 0.25, 30

        self._reset()

        with session_scope() as s:
            uid = s.query(User).filter_by(username=USER).one().id
            items = s.query(UserParam).filter_by(user_id=uid, level=LEVEL_ITEM).count()
            cats = s.query(UserParam).filter_by(user_id=uid, level="category").count()
            g = s.query(UserParam).filter_by(user_id=uid, level=LEVEL_GLOBAL,
                                             scope_key="").one_or_none()
        self.assertEqual(items, 0, "单品级校准未被重置")
        self.assertEqual(cats, 1, "类别级校准不该被重置")
        self.assertIsNotNone(g, "全局级校准不该被重置")
        self.assertAlmostEqual(g.delta, 0.25, places=6)

    def test_clear_on_empty_wardrobe_is_safe(self):
        self._reset()
        r = self._reset()
        self.assertEqual(r.status_code, 200)

    # ---------------- 页面 ----------------
    def test_page_lists_all_templates_and_clear_button(self):
        self._apply("full")
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        for key, tpl in TEMPLATES.items():
            self.assertIn(tpl["label"], html, f"模板 {key} 未出现在页面上")
        self.assertIn("重置衣柜", html)
        self.assertIn("/wardrobe/reset", html)

    def test_destructive_actions_are_confirmed(self):
        """重置与套用模板都必须带确认，避免误操作。"""
        self._apply("full")
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        n_forms = html.count("apply-template")
        n_confirm = html.count("data-confirm=")
        self.assertGreaterEqual(n_confirm, n_forms,
                                "存在未加确认的套用模板表单")
        self.assertIn("重置衣柜", html, "重置操作缺少入口")
        # 危险操作需标出，以便弹窗把确定键染成朱红
        self.assertIn("data-confirm-danger", html,
                      "重置衣柜未标记为危险操作")

    def test_confirm_modal_present(self):
        """确认走页内模态，而非浏览器原生 confirm()。"""
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        for token in ('id="confirmModal"', 'class="modal-backdrop"',
                      'role="dialog"', 'aria-modal="true"',
                      'class="btn btn-primary btn-sm modal-ok"'):
            self.assertIn(token, html, f"确认弹窗缺少：{token}")

    def test_confirm_uses_data_attribute_not_inline_handler(self):
        """
        确认逻辑必须走 data-confirm，不能写成内联事件里的 confirm 调用。

        回归背景：内联事件的属性值要先经 HTML 解析、再交给 JS 解析，
        两层转义叠加极易出错。曾在属性里用 &#10; 表示换行，HTML 将其
        解码成**真实换行**，导致 JS 字符串字面量跨行、产生 SyntaxError——
        处理器根本没装上，表单不经确认就直接提交（用户反馈「点重置就
        直接重置了，没有提醒」）。
        浏览器实测：&#10; 版本 handler=object，\\n 版本 handler=function。
        """
        import re
        from pathlib import Path as _P

        tpl_dir = _P(__file__).resolve().parent.parent / "app" / "templates"
        offenders = []
        for p in tpl_dir.glob("*.html"):
            text = p.read_text(encoding="utf-8")
            for m in re.finditer(r'onsubmit\s*=\s*"[^"]*confirm', text):
                offenders.append(f"{p.name}: {m.group(0)[:60]}")
        self.assertEqual(
            offenders, [],
            "以下位置仍在用内联事件做确认，存在两层转义风险：\n  "
            + "\n  ".join(offenders),
        )

    def test_rendered_confirm_attribute_has_no_raw_html_entities(self):
        """确认文案里不应残留 &#10; 之类实体——那正是上次出错的原因。"""
        self._apply("full")
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        import re

        for m in re.finditer(r'data-confirm="([^"]*)"', html):
            self.assertNotIn("&#10;", m.group(1),
                             f"data-confirm 中残留换行实体：{m.group(1)[:60]}")


class TestRenameNickname(unittest.TestCase):
    """
    衣柜备注的就地修改。

    为什么需要：同一类别可以录入多件（比如三件短袖），列表里都显示
    「短袖T恤」时分不清哪件是哪件，备注名是唯一的区分手段。
    原先只能在「添加」时填一次，填错只能删掉重加——连带丢掉这件衣物
    积累的单品级校准。故补一个改备注的入口。
    """

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        # 关闭 CSRF：测试客户端不是浏览器、拿不到令牌。
        # CSRF 本身由 tests/test_services.py 的 TestCsrfProtection 单独验证。
        cls.app.config["WTF_CSRF_ENABLED"] = False
        cls.client = cls.app.test_client()
        cls.client.post("/auth/register",
                        data={"username": "rtest", "password": "rtest123",
                              "password2": "rtest123"}, follow_redirects=True)
        cls.client.post("/auth/login",
                        data={"username": "rtest", "password": "rtest123"},
                        follow_redirects=True)

    def _uid(self):
        from app.models import User
        with session_scope() as s:
            return s.query(User).filter_by(username="rtest").one().id

    def _add(self, nickname: str = "", **kw) -> int:
        from app.models import GarmentCategory
        with session_scope() as s:
            cid = s.query(GarmentCategory).filter_by(name="短袖T恤").one().id
        data = {"category_id": str(cid), "nickname": nickname}
        data.update({k: "on" for k, v in kw.items() if v})
        self.client.post("/wardrobe/add", data=data, follow_redirects=True)
        with session_scope() as s:
            return (s.query(WardrobeItem)
                    .filter_by(user_id=self._uid())
                    .order_by(WardrobeItem.id.desc()).first().id)

    def _nick(self, item_id: int):
        with session_scope() as s:
            return s.get(WardrobeItem, item_id).nickname

    def test_set_nickname(self):
        iid = self._add()
        self.client.post(f"/wardrobe/{iid}/rename",
                         data={"nickname": "那件黑色羽绒服"} if False else
                         {"nickname": "纯棉短袖"}, follow_redirects=True)
        self.assertEqual(self._nick(iid), "纯棉短袖")

    def test_rename_does_not_touch_other_items(self):
        a = self._add("甲")
        b = self._add("乙")
        self.client.post(f"/wardrobe/{a}/rename", data={"nickname": "甲改"},
                         follow_redirects=True)
        self.assertEqual(self._nick(a), "甲改")
        self.assertEqual(self._nick(b), "乙")

    def test_empty_nickname_falls_back_to_category(self):
        iid = self._add("临时备注")
        self.client.post(f"/wardrobe/{iid}/rename", data={"nickname": "   "},
                         follow_redirects=True)
        self.assertIsNone(self._nick(iid), "留空应存 None，而不是空字符串")

    def test_nickname_length_is_capped(self):
        from app.routes.wardrobe import MAX_NICKNAME_LEN
        iid = self._add("原名")
        self.client.post(f"/wardrobe/{iid}/rename",
                         data={"nickname": "长" * (MAX_NICKNAME_LEN + 1)},
                         follow_redirects=True)
        self.assertEqual(self._nick(iid), "原名", "超长备注应被拒绝、原值不变")

    def test_cannot_rename_other_users_item(self):
        iid = self._add("我的")
        client2 = self.app.test_client()
        client2.post("/auth/register",
                     data={"username": "rtest2", "password": "rtest123",
                           "password2": "rtest123"}, follow_redirects=True)
        client2.post("/auth/login",
                     data={"username": "rtest2", "password": "rtest123"},
                     follow_redirects=True)
        client2.post(f"/wardrobe/{iid}/rename", data={"nickname": "被别人改了"},
                     follow_redirects=True)
        self.assertEqual(self._nick(iid), "我的", "不应能改到别人的衣物")

    def test_page_shows_edit_entry_and_prefills_value(self):
        iid = self._add("我的短袖")
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        self.assertIn(f"/wardrobe/{iid}/rename", html, "页面缺少改备注的入口")
        self.assertIn('name="nickname"', html)
        self.assertIn('value="我的短袖"', html, "编辑框应预填现有备注")

    def test_edit_entry_available_without_javascript(self):
        """
        编辑入口用原生 details/summary，不依赖脚本显隐——
        无 JS 环境（或脚本加载失败）下仍应能看到并展开。
        """
        self._add("无脚本也要能用")
        html = self.client.get("/wardrobe/").get_data(as_text=True)
        self.assertIn("<details", html)
        self.assertIn("<summary", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
