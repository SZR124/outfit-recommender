"""衣柜管理路由。"""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.db import session_scope
from app.models import GarmentCategory, LAYERS, WardrobeItem
from app.routes import current_user, login_required

bp = Blueprint("wardrobe", __name__)

# 预设模板衣柜：解决「不录衣柜就无法推荐」的冷启动问题。
# 关键点：让用户「修改」一套模板，远比让用户「从零录入」容易得多。
TEMPLATES: dict[str, dict] = {
    "student_basic": {
        "label": "学生基础款（12 件）",
        "desc": "覆盖四季的基础搭配，适合大多数同学",
        "items": [
            "短袖T恤", "长袖T恤", "衬衫",
            "薄毛衣", "卫衣",
            "薄夹克", "棉服/薄羽绒服", "厚羽绒服",
            "薄长裤", "牛仔裤", "加绒裤",
            "运动鞋",
        ],
    },
    "commute": {
        "label": "通勤款（13 件）",
        "desc": "兼顾正式与保暖，适合实习通勤",
        "items": [
            "短袖T恤", "长袖T恤", "衬衫",
            "薄毛衣", "针织开衫",
            "风衣", "大衣", "厚羽绒服",
            "薄长裤", "牛仔裤", "加绒裤",
            "运动鞋", "靴子",
        ],
    },
    "minimal": {
        "label": "极简款（8 件）",
        "desc": "最少件数满足基本需求",
        "items": [
            "长袖T恤", "衬衫",
            "卫衣",
            "棉服/薄羽绒服", "厚羽绒服",
            "牛仔裤", "加绒裤",
            "运动鞋",
        ],
    },
}


@bp.route("/")
@login_required
def index():
    """衣柜列表页。"""
    user = current_user()
    with session_scope() as s:
        items = (
            s.query(WardrobeItem)
            .filter_by(user_id=user.id)
            .join(GarmentCategory)
            .order_by(GarmentCategory.sort_order)
            .all()
        )
        grouped: dict[str, list[dict]] = {ly: [] for ly in LAYERS}
        for it in items:
            grouped[it.category.layer].append(
                {
                    "id": it.id,
                    "name": it.nickname or it.category.name,
                    "category": it.category.name,
                    "clo": round(it.effective_clo, 3),
                    "clo_override": it.clo_override,
                    "active": it.active,
                    "windproof": it.is_windproof,
                    "waterproof": it.is_waterproof,
                    "feedback_cnt": it.feedback_cnt,
                }
            )
        categories = [
            {
                "id": c.id,
                "layer": c.layer,
                "name": c.name,
                "clo": c.clo,
                "temp_min": c.temp_min,
                "temp_max": c.temp_max,
            }
            for c in s.query(GarmentCategory).order_by(GarmentCategory.sort_order).all()
        ]

    return render_template(
        "wardrobe.html",
        grouped=grouped,
        categories=categories,
        templates=TEMPLATES,
        total=sum(len(v) for v in grouped.values()),
    )


@bp.route("/add", methods=["POST"])
@login_required
def add():
    """添加一件单品（标签化录入：选类别 + 勾属性）。"""
    user = current_user()
    category_id = request.form.get("category_id", type=int)
    if not category_id:
        flash("请选择衣物类别", "danger")
        return redirect(url_for("wardrobe.index"))

    with session_scope() as s:
        cat = s.get(GarmentCategory, category_id)
        if cat is None:
            flash("类别不存在", "danger")
            return redirect(url_for("wardrobe.index"))

        s.add(
            WardrobeItem(
                user_id=user.id,
                category_id=category_id,
                nickname=(request.form.get("nickname") or "").strip() or None,
                windproof=bool(request.form.get("windproof")),
                waterproof=bool(request.form.get("waterproof")),
                active=True,
            )
        )
    flash("已加入衣柜", "success")
    return redirect(url_for("wardrobe.index"))


@bp.route("/apply-template/<key>", methods=["POST"])
@login_required
def apply_template(key: str):
    """一键套用模板衣柜。"""
    user = current_user()
    tpl = TEMPLATES.get(key)
    if tpl is None:
        flash("模板不存在", "danger")
        return redirect(url_for("wardrobe.index"))

    added = 0
    with session_scope() as s:
        existing_ids = {
            row.category_id
            for row in s.query(WardrobeItem.category_id)
            .filter_by(user_id=user.id)
            .all()
        }
        for name in tpl["items"]:
            cat = s.query(GarmentCategory).filter_by(name=name).one_or_none()
            if cat is None or cat.id in existing_ids:
                continue
            s.add(WardrobeItem(user_id=user.id, category_id=cat.id, active=True))
            existing_ids.add(cat.id)
            added += 1

    flash(f"已套用模板「{tpl['label']}」，新增 {added} 件", "success")
    return redirect(url_for("wardrobe.index"))


@bp.route("/<int:item_id>/toggle", methods=["POST"])
@login_required
def toggle(item_id: int):
    """启用/停用一件单品。"""
    user = current_user()
    with session_scope() as s:
        it = s.query(WardrobeItem).filter_by(id=item_id, user_id=user.id).one_or_none()
        if it is not None:
            it.active = not it.active
    return redirect(url_for("wardrobe.index"))


@bp.route("/<int:item_id>/delete", methods=["POST"])
@login_required
def delete(item_id: int):
    """从衣柜移除一件单品。"""
    user = current_user()
    with session_scope() as s:
        it = s.query(WardrobeItem).filter_by(id=item_id, user_id=user.id).one_or_none()
        if it is not None:
            s.delete(it)
    flash("已移除", "info")
    return redirect(url_for("wardrobe.index"))
