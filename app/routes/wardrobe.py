"""衣柜管理路由。"""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.db import session_scope
from app.models import (
    LEVEL_ITEM,
    GarmentCategory,
    LAYERS,
    UserParam,
    WardrobeItem,
)
from app.routes import current_user, login_required
from app.services.guest import DEFAULT_WARDROBE

bp = Blueprint("wardrobe", __name__)

# 备注名长度上限。
# 模型字段是 String(64)，但备注的用途是「在同类多件之间区分」——
# 「那件黑色羽绒服」这类叫法 16 字足够，再长会把列表撑乱。
MAX_NICKNAME_LEN = 16

# 预设模板衣柜：解决「不录衣柜就无法推荐」的冷启动问题。
# 关键点：让用户「修改」一套模板，远比让用户「从零录入」容易得多。
#
# 模板设计要点（由 scripts/analyze_wardrobe.py 实测标定）
# ------------------------------------------------------
# 1. **每套模板都必须含「保暖内衣」。** 它是服装字典中唯一 temp_min = -20℃
#    的内层，其余内层最低只到 -5℃。缺了它，气温低于 -5℃ 时没有任何内层
#    能通过温区硬约束，系统只能一路放宽到 2 级——早期三套模板全都漏了它，
#    因此表现一致地差（放宽率 51~56%）。
#
# 2. **低温端与高温端要同时覆盖。** 高温端的短板同样是「缺最薄的件」：
#    30℃ 以上目标热阻降至 0.20 clo，而最薄组合若只到 0.36（短袖T恤 + 薄长裤
#    + 运动鞋），偏差 80% 会超出 35% 容差。故模板需含短裤、凉鞋等薄件。
#
# 3. 件数不是决定性因素。实测「极简款」与「学生基础款」原本放宽率完全相同，
#    因为两者的短板都在同一处，而非数量。
#
# 4. 标签中的件数由 _tpl() 自动生成，避免改动清单后标签与实际不符。
def _tpl(name: str, desc: str, items: list[str]) -> dict:
    """
    构造模板条目；件数由清单长度推导，不手工维护。

    额外提供 count 字段：模板里不能写 `tpl.items`——Jinja 的属性查找
    优先于键查找，`tpl.items` 会解析成 dict 的 items() **方法**而非
    "items" 键，`|length` 随即报
    「object of type 'builtin_function_or_method' has no len()」。
    """
    return {
        "label": f"{name}（{len(items)} 件）",
        "desc": desc,
        "items": items,
        "count": len(items),
    }


TEMPLATES: dict[str, dict] = {
    "full": _tpl(
        "全类别",
        "覆盖服装字典全部类别，冷热两端与雨雪天均无缺口，推荐质量最好",
        list(DEFAULT_WARDROBE),
    ),
    "student_basic": _tpl(
        "学生基础款",
        "冷热两端与雨雪天都能覆盖，通用性最好",
        [
            # 内层
            "无袖背心", "短袖T恤", "长袖T恤", "衬衫", "保暖内衣",
            # 中层
            "薄毛衣", "卫衣", "抓绒衣",
            # 外层
            "薄夹克", "冲锋衣", "棉服/薄羽绒服", "厚羽绒服",
            # 下装
            "短裤", "薄长裤", "牛仔裤", "加绒裤",
            # 鞋履
            "凉鞋", "运动鞋", "靴子",
        ],
    ),
    "commute": _tpl(
        "通勤款",
        "兼顾正式与保暖，含应对梅雨季的防水外层",
        [
            "短袖T恤", "长袖T恤", "衬衫", "保暖内衣",
            "薄毛衣", "针织开衫", "抓绒衣",
            "风衣", "冲锋衣", "大衣", "厚羽绒服",
            "短裤", "薄长裤", "牛仔裤", "加绒裤",
            "凉鞋", "运动鞋", "靴子",
        ],
    ),
    "minimal": _tpl(
        "极简款",
        "件数最少，满足基本需求（极端天气会提示衣柜缺口）",
        [
            "短袖T恤", "长袖T恤", "保暖内衣",
            "卫衣",
            "棉服/薄羽绒服", "厚羽绒服",
            "短裤", "牛仔裤", "加绒裤",
            "运动鞋",
        ],
    ),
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
                    # 原始备注单独传：显示用 name（无备注时回落类别名），
                    # 编辑框预填必须用原始值，否则一进编辑态就把类别名当备注填进去了
                    "nickname": it.nickname or "",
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

    nickname = (request.form.get("nickname") or "").strip()
    if len(nickname) > MAX_NICKNAME_LEN:
        flash(f"备注名最多 {MAX_NICKNAME_LEN} 个字符", "danger")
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
                nickname=nickname or None,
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


@bp.route("/<int:item_id>/rename", methods=["POST"])
@login_required
def rename(item_id: int):
    """
    修改单件衣物的备注名。

    为什么需要这个功能
    ------------------
    同一类别可以录入多件（比如三件短袖），此时列表里三件都显示「短袖T恤」，
    用户根本分不清哪件是哪件。备注名是唯一的区分手段，而原先只能在「添加」
    时填一次，填错了只能删掉重加——连带着丢掉这件衣物积累的单品级校准。

    留空表示清除备注，回落到类别名，与添加时留空的行为一致。
    """
    user = current_user()
    nickname = (request.form.get("nickname") or "").strip()

    if len(nickname) > MAX_NICKNAME_LEN:
        flash(f"备注名最多 {MAX_NICKNAME_LEN} 个字符", "danger")
        return redirect(url_for("wardrobe.index"))

    with session_scope() as s:
        it = s.query(WardrobeItem).filter_by(id=item_id, user_id=user.id).one_or_none()
        if it is None:
            flash("衣物不存在", "danger")
            return redirect(url_for("wardrobe.index"))

        # 与添加时一致：空字符串一律存 None，避免出现「有备注但显示为空」的状态
        it.nickname = nickname or None
        shown = it.nickname or it.category.name

    flash(f"备注已更新为「{shown}」" if nickname else "备注已清除，恢复显示类别名",
          "success")
    return redirect(url_for("wardrobe.index"))


@bp.route("/reset", methods=["POST"])
@login_required
def reset():
    """
    重置衣柜：移除全部衣物，回到未录入的状态。

    命名说明：界面上叫「重置」而非「清空」——它做的确实是恢复初始状态，
    而不是单纯把列表删空（见下面「保留」一段，能看出区别）。

    除衣物本身外，还会一并删除该用户的**单品级校准参数**，原因是
    WardrobeItem.id 在 SQLite 下是普通自增主键（未使用 AUTOINCREMENT），
    重置后新添加的衣物会从 1 重新分配 id。若保留旧的单品级参数行
    （level='item'，scope_key 存的是旧衣物 id），新衣物就可能命中
    旧衣物的校准值——把别人（其实是过去的自己）的偏移套到一件
    完全不同的衣服上，且用户完全无从察觉。

    类别级与全局级参数**保留**：它们描述的是「这个人整体怕冷/怕热多少」
    以及「对某一着装层的偏好」，与衣柜里具体有哪些衣物无关。
    保留它们也意味着：重置只影响衣柜，不会把用户的冷热习惯一起抹掉。
    """
    user = current_user()
    with session_scope() as s:
        items = s.query(WardrobeItem).filter_by(user_id=user.id).all()
        removed = len(items)
        for it in items:
            s.delete(it)

        # 单品级参数随衣物一起失效（详见本函数 docstring）
        s.query(UserParam).filter_by(user_id=user.id, level=LEVEL_ITEM).delete(
            synchronize_session=False
        )

    if removed:
        flash(f"已重置衣柜，移除 {removed} 件衣物；单品级校准已重置", "info")
    else:
        flash("衣柜本来就是空的", "info")
    return redirect(url_for("wardrobe.index"))


@bp.route("/<int:item_id>/delete", methods=["POST"])
@login_required
def delete(item_id: int):
    """
    从衣柜移除一件单品。

    必须同时删除该件的**单品级校准参数**，理由与 reset() 相同：
    WardrobeItem.id 是普通自增主键，SQLite 按 max(rowid)+1 分配，
    因此**删掉「最后加的那件」再添加时，新衣物会拿到刚被释放的 id**。
    参数若留着，新衣物就会继承旧衣物的偏移——两者保暖能力可能相差近
    0.5 clo，而用户完全无从察觉。

    实测复现：加一件薄长裤（δ=+0.42, n=9）→ 移除 → 加一件厚羽绒服，
    新羽绒服复用了同一 id 并直接继承了那个 +0.42，匹配时按单品级生效。
    reset() 一直有这道防护，delete() 原先漏了。
    """
    user = current_user()
    with session_scope() as s:
        it = s.query(WardrobeItem).filter_by(id=item_id, user_id=user.id).one_or_none()
        if it is not None:
            s.delete(it)
            # 该件的单品级参数随之失效（详见 docstring）
            s.query(UserParam).filter_by(
                user_id=user.id, level=LEVEL_ITEM, scope_key=str(item_id)
            ).delete(synchronize_session=False)
    flash("已移除", "info")
    return redirect(url_for("wardrobe.index"))
