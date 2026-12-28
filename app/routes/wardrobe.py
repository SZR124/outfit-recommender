"""衣柜管理路由。"""

from __future__ import annotations

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy.orm import joinedload

from app.db import session_scope
from app.models import (
    LEVEL_ITEM,
    GarmentCategory,
    LAYERS,
    UserParam,
    WardrobeItem,
)
from app.routes import current_user, login_required
from app.services import clo_tiers
from app.services.clo_tiers import TIER_DEFAULT, TIER_TOKENS
from app.services.guest import DEFAULT_WARDROBE

bp = Blueprint("wardrobe", __name__)

# 备注名长度上限。
# 模型字段是 String(64)，但备注的用途是「在同类多件之间区分」——
# 「那件黑色羽绒服」这类叫法 16 字足够，再长会把列表撑乱。
MAX_NICKNAME_LEN = 16


def _anchor_item(s, user_id: int, category_id: int, exclude_id: int | None = None,
                 anchor_id: int | None = None):
    """
    确定「参照件」——这件衣物的厚薄是跟哪一件比的。

    为什么要参照件
    --------------
    人对「这件比我那件厚一点」的判断，比凭空说「0.几 clo」可靠得多。
    所以三档的基准取用户衣柜里的同类衣物，而不是绝对数值
    （换算规则见 app/services/clo_tiers.py）。

    参数
    ----
    anchor_id  表单里用户选的那件。**必须校验**：只有同用户、同类别、
               且处于启用状态的衣物才能当基准——否则这个参数就成了
               「拿任意热阻当基准」甚至越权读取他人衣物的入口。
               传 0 表示用户明确选了「按类别默认」，即没有参照件。
               未传（None）表示表单没提供该字段（例如禁用 JS 的浏览器），
               此时退回「该类别最早录入的启用单品」。
    exclude_id 排除自己（改档位时不能拿自己当基准）。
    """
    q = (s.query(WardrobeItem)
         .filter_by(user_id=user_id, category_id=category_id, active=True))
    if exclude_id is not None:
        q = q.filter(WardrobeItem.id != exclude_id)

    if anchor_id is not None:
        if anchor_id == 0:
            return None                      # 「按类别默认」= 不跟别的比
        chosen = q.filter(WardrobeItem.id == anchor_id).one_or_none()
        if chosen is not None:
            return chosen
        # 校验没过就退回默认，不报错：客户端给了个过期/跨类别的 id 而已

    return q.order_by(WardrobeItem.id).first()


def _anchor_clo(item) -> float | None:
    """参照件的热阻（取实际生效值，即可能已被它自己的档位覆盖过）。"""
    return None if item is None else round(item.effective_clo, 3)


def _anchor_name(item) -> str:
    return "" if item is None else (item.nickname or item.category.name)


def _anchor_nickname(item) -> str:
    """参照件的备注名；为空说明用户没给它起名，界面上改用「同类衣物」措辞。"""
    return "" if item is None else (item.nickname or "")


def _option_labels(items: list) -> dict[int, str]:
    """
    给参照件起显示名。

    同类多件、用户又都没起备注名时，几件的显示名会一模一样（都叫「短袖T恤」），
    下拉里就出现两个完全相同的选项、根本没法选。同名时加序号区分。
    """
    seen: dict[str, int] = {}
    labels: dict[int, str] = {}
    for x in items:
        base = x.nickname or x.category.name
        seen[base] = seen.get(base, 0) + 1
        labels[x.id] = base if seen[base] == 1 else f"{base} #{seen[base]}"
    return labels


def _resolve_anchor(item, others: list):
    """
    反查这件衣物当初是「跟哪件比」算出来的，供下拉框回显。

    数据库里只存了 clo_override 一个数、没存参照件是哪件，所以把每件同类衣物
    各当一次基准算一遍，谁能复现这个数就用谁；能复现标准档位就回到「按类别默认」。

    为什么必须反查：参照件决定三档的缩放基准，回显时若猜错，
    档位标签会无故变成「自定义」，用户会以为数据坏了。

    返回 (anchor_id, anchor_clo)；anchor_id 为 None 表示没有参照件。
    """
    if item.clo_override is None:
        # 没设过档位：默认拿最早录入的那件当参照，省用户一次点击
        first = others[0] if others else None
        return (first.id if first is not None else None), _anchor_clo(first)

    for other in others:
        if other.id == item.id:
            continue
        if clo_tiers.token_for(item.category.name, item.clo_override, _anchor_clo(other)):
            return other.id, _anchor_clo(other)
    if clo_tiers.token_for(item.category.name, item.clo_override, None):
        return None, None

    first = others[0] if others else None
    return (first.id if first is not None else None), _anchor_clo(first)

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

    name 与 label 并存：label 是「名字（N 件）」，用于快速开始卡片与确认弹窗——
    那里每套模板只出现一次，带上件数信息量更大；name 只有名字，用于「补充模板」的
    表格，因为件数在右列单独成格，再写进标签就是重复，窄栏里还会把标签挤成两行。

    额外提供 count 字段：模板里不能写 `tpl.items`——Jinja 的属性查找
    优先于键查找，`tpl.items` 会解析成 dict 的 items() **方法**而非
    "items" 键，`|length` 随即报
    「object of type 'builtin_function_or_method' has no len()」。
    """
    return {
        "name": name,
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
            # 列表渲染每件都要读 category.name / clo / 属性；预先加载可把
            # 每件一次的懒查询收成一次 JOIN，衣柜越大收益越明显。
            .options(joinedload(WardrobeItem.category))
            .filter_by(user_id=user.id)
            .join(GarmentCategory)
            .order_by(GarmentCategory.sort_order)
            .all()
        )
        grouped: dict[str, list[dict]] = {ly: [] for ly in LAYERS}

        # 每个类别下用户已录的单品，按 id 升序——参照件取其中最早录入且启用的那件
        by_cat: dict[int, list] = {}
        for it in sorted(items, key=lambda x: x.id):
            by_cat.setdefault(it.category_id, []).append(it)

        # active 与显示名都和类别有关、与具体衣物无关，先按类别算一次。
        # 原实现每件衣物都重新扫一遍同类清单，复杂度是 O(n²)。
        active_by_cat = {
            cid: [x for x in siblings if x.active]
            for cid, siblings in by_cat.items()
        }
        labels_by_cat = {
            cid: _option_labels(actives)
            for cid, actives in active_by_cat.items()
        }

        for it in items:
            actives = active_by_cat.get(it.category_id, [])
            labels = labels_by_cat.get(it.category_id, {})
            anchor_id, anchor_clo = _resolve_anchor(it, actives)
            grouped[it.category.layer].append(
                {
                    "id": it.id,
                    "name": it.nickname or it.category.name,
                    # 原始备注单独传：显示用 name（无备注时回落类别名），
                    # 编辑框预填必须用原始值，否则一进编辑态就把类别名当备注填进去了
                    "nickname": it.nickname or "",
                    "category": it.category.name,
                    "original_layer": it.category.layer,
                    "clo": round(it.effective_clo, 3),
                    "clo_override": it.clo_override,
                    # 档位 token 只用于回显单选框；不在列表上打标签——
                    # 用户不需要看到「薄一些 / 差不多」这类标注，热阻数值本身
                    # 会随着档位变化体现在下面的单品信息行里。
                    "tier": clo_tiers.token_for(it.category.name, it.clo_override, anchor_clo),
                    "has_tiers": clo_tiers.has_tiers(it.category.name),
                    # 「跟哪件比」的可选项：同类别、启用、且不是自己
                    "anchor_options": [
                        {"id": x.id, "name": labels[x.id]}
                        for x in actives if x.id != it.id
                    ],
                    "anchor_id": anchor_id,
                    "active": it.active,
                    "windproof": it.is_windproof,
                    "waterproof": it.is_waterproof,
                    "feedback_cnt": it.feedback_cnt,
                }
            )
        categories = []
        for c in s.query(GarmentCategory).order_by(GarmentCategory.sort_order).all():
            categories.append({
                "id": c.id,
                "layer": c.layer,
                "name": c.name,
                "clo": c.clo,
                "temp_min": c.temp_min,
                "temp_max": c.temp_max,
            })

    # 录入表单要按选中的类别列出「衣柜里同类的衣物」，供用户挑参照件。
    # 类别是客户端选择、渲染时还不知道，于是把清单一次性发下去，
    # 由 js/wardrobe_tier.js 在下拉变化时填充。没有 JS 时该块不显示，
    # 服务端仍按「该类最早录入的那件」兜底（见 _anchor_item）。
    tier_anchor_data = {
        str(c["id"]): [
            {"id": xid, "name": name}
            for xid, name in _option_labels(
                [x for x in by_cat.get(c["id"], []) if x.active]
            ).items()
        ]
        for c in categories
    }

    local_visual_proof = (request.args.get("ink_preview") == "1" and request.remote_addr in {"127.0.0.1", "::1"}
                          and request.host.split(":")[0] in {"localhost", "127.0.0.1"})
    ink_proof = current_app.config.get("INK_STYLE_ENABLED", True) or local_visual_proof
    if ink_proof:
        grouped = {"hanging": [it for ly in ("inner", "mid", "outer") for it in grouped[ly]],
                   "bottom": grouped["bottom"], "footwear": grouped["footwear"]}
    return render_template(
        "wardrobe.html",
        ink_proof=ink_proof,
        local_visual_proof=local_visual_proof,
        grouped=grouped,
        categories=categories,
        templates=TEMPLATES,
        total=sum(len(v) for v in grouped.values()),
        tier_anchor_data=tier_anchor_data,
        max_nickname_len=MAX_NICKNAME_LEN,
    )


@bp.route("/add", methods=["POST"])
@login_required
def add():
    """添加一件单品（标签化录入：选类别 + 勾属性 + 选厚薄档位）。"""
    user = current_user()
    category_id = request.form.get("category_id", type=int)
    if not category_id:
        flash("请选择衣物类别", "danger")
        return redirect(url_for("wardrobe.index"))

    nickname = (request.form.get("nickname") or "").strip()
    if len(nickname) > MAX_NICKNAME_LEN:
        flash(f"备注名最多 {MAX_NICKNAME_LEN} 个字符", "danger")
        return redirect(url_for("wardrobe.index"))

    tier = request.form.get("clo_tier", TIER_DEFAULT)
    if tier not in TIER_TOKENS:
        flash("厚薄档位不合法", "danger")
        return redirect(url_for("wardrobe.index"))

    # 参照件由用户在下拉里选；未提供（无 JS / 老表单）时服务端兜底
    anchor_id = request.form.get("anchor_item_id", type=int)

    with session_scope() as s:
        cat = s.get(GarmentCategory, category_id)
        if cat is None:
            flash("类别不存在", "danger")
            return redirect(url_for("wardrobe.index"))

        anc = _anchor_item(s, user.id, category_id, anchor_id=anchor_id)
        anchor_clo = _anchor_clo(anc)
        override = clo_tiers.clo_for(cat.name, tier, anchor_clo)
        # 提示里只说「跟哪件比」，不报 clo 数值——用户看不懂 0.几
        nick = _anchor_nickname(anc)
        if anc is not None:
            who = f"「{nick}」" if nick else "同类衣物"
            ref = f"，比{who}{clo_tiers.TIER_LABELS[tier][:2]}"
        else:
            ref = ""

        s.add(
            WardrobeItem(
                user_id=user.id,
                category_id=category_id,
                nickname=nickname or None,
                windproof=bool(request.form.get("windproof")),
                waterproof=bool(request.form.get("waterproof")),
                clo_override=override,
                active=True,
            )
        )
    flash(f"已加入衣柜：{clo_tiers.TIER_LABELS[tier]}{ref}", "success")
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
        wanted_names = [name for name in tpl["items"] if name]
        categories_by_name = {
            cat.name: cat
            for cat in s.query(GarmentCategory)
            .filter(GarmentCategory.name.in_(wanted_names))
            .all()
        }
        for name in tpl["items"]:
            cat = categories_by_name.get(name)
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


@bp.route("/<int:item_id>/tier", methods=["POST"])
@login_required
def set_tier(item_id: int):
    """
    设置单件衣物的厚薄档位（薄一些 / 差不多 / 厚一些）。

    为什么需要
    ----------
    普通用户填不出 clo（0.几），也不该被要求理解它。档位取值不是自造系数，
    而是 data/garment_categories.csv 的 clo_thin / clo_thick 两列——
    由 scripts/analyze_ashrae_tiers.py 从 ASHRAE 55-2010 附录 h 表 B2
    按「原文优先、缺档外推」推出，逐格出处见
    results/ashrae_thin_thick_tiers.csv 与 docs/服装热阻三档锚点说明.md。

    三档是**相对参照件**说的：「跟哪件比」由用户在下拉里选（同类别、启用、
    非自己），服务端按「该件热阻 × 该类档位比」换算成绝对热阻写入
    WardrobeItem.clo_override。选「按类别默认」则置 None、回到类别默认值。

    安全约束
    --------
    参照件 id 来自表单，必须校验归属、类别与启用状态（见 _anchor_item），
    且**不接受客户端传来的 clo**——否则这个接口就成了任意热阻写入入口。

    与单品级校准的关系
    ------------------
    本操作只改基准热阻，不动 UserParam 里该单品的 δ：δ 描述的是
    「这个人偏冷/偏热多少」，换档位后依然成立，故不清零。
    """
    user = current_user()
    tier = request.form.get("clo_tier", "")
    if tier not in TIER_TOKENS:
        flash("请先选择厚薄档位", "warning")
        return redirect(url_for("wardrobe.index"))

    anchor_id = request.form.get("anchor_item_id", type=int)

    with session_scope() as s:
        it = s.query(WardrobeItem).filter_by(id=item_id, user_id=user.id).one_or_none()
        if it is None:
            flash("衣物不存在", "danger")
            return redirect(url_for("wardrobe.index"))

        name = it.category.name
        shown = it.nickname or name
        # 参照件排除它自己，否则「以自己为基准」永远算出同一个值
        anc = _anchor_item(s, user.id, it.category_id, exclude_id=it.id,
                           anchor_id=anchor_id)
        anchor_clo = _anchor_clo(anc)
        if tier != TIER_DEFAULT and not clo_tiers.has_tiers(name):
            flash(f"「{name}」暂无档位标定数据，已按类别默认热阻记录", "warning")
            it.clo_override = None
        else:
            it.clo_override = clo_tiers.clo_for(name, tier, anchor_clo)
        ref = _anchor_nickname(anc)

    # 提示只提「跟哪件比」，不报 clo 数值——用户看不懂 0.几
    if tier == TIER_DEFAULT and anchor_clo is None:
        flash(f"「{shown}」已按类别默认档", "success")
    elif ref:
        flash(f"「{shown}」已设为{clo_tiers.TIER_LABELS[tier]}（比「{ref}」）", "success")
    elif anc is not None:
        flash(f"「{shown}」已设为{clo_tiers.TIER_LABELS[tier]}（比同类衣物）", "success")
    else:
        flash(f"「{shown}」已设为{clo_tiers.TIER_LABELS[tier]}", "success")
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
