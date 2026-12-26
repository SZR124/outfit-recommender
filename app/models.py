"""
数据模型（ORM）

表结构设计要点
--------------
1. garment_category 是系统预置的「服装类别字典」（26 类），用户不可修改；
2. wardrobe_item 是用户衣柜中的单品，通过 category_id 关联字典，
   因此用户录入时只需「选类别」一步，标签噪声小、摩擦低；
3. recommendation 保存**候选列表**与用户最终选择，
   而非只存最终推荐结果——这是后续做权重调优与 A/B 实验的数据基础，
   只存结果会丢失排序信息；
4. feedback 区分**两类信号**：
     · 热舒适信号（tsv）      → 用于更新热阻校准参数
     · 偏好信号（chosen_index）→ 用于调整软约束权重
   此外 wore_recommended 字段记录用户当天是否真的穿了推荐搭配，
   用于解决「用户没按推荐穿，其冷热反馈不能用于校准推荐参数」的方法论问题；
5. user_param 承载三级（全局/类别/单品）校准参数，
   通过 sample_count 实现数据稀疏条件下的分层回退。
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# ------------------------------------------------------------------
# 常量
# ------------------------------------------------------------------
# 服装分层（与 garment_categories.csv 的 layer 列一致）
LAYER_INNER = "inner"        # 内层
LAYER_MID = "mid"            # 中层
LAYER_OUTER = "outer"        # 外层
LAYER_BOTTOM = "bottom"      # 下装
LAYER_FOOTWEAR = "footwear"  # 鞋履

LAYERS = (LAYER_INNER, LAYER_MID, LAYER_OUTER, LAYER_BOTTOM, LAYER_FOOTWEAR)

LAYER_LABELS = {
    LAYER_INNER: "内层",
    LAYER_MID: "中层",
    LAYER_OUTER: "外层",
    LAYER_BOTTOM: "下装",
    LAYER_FOOTWEAR: "鞋履",
}

# 可在搭配中「不穿」的层（内层与下装、鞋履为必需项）
OPTIONAL_LAYERS = (LAYER_MID, LAYER_OUTER)

# 校准参数的三个层级
LEVEL_GLOBAL = "global"      # 全局：所有用户共有的整体偏差
LEVEL_CATEGORY = "category"  # 类别：某用户对某一层的偏差
LEVEL_ITEM = "item"          # 单品：某用户对某件具体衣物的偏差
# 配件触发阈值的个性化偏移。与上面三个层级不同量纲——单位是 ℃ 而非 clo，
# 因此合理上界也不同，见 calibrator._delta_bound。
LEVEL_ACCESSORY = "accessory"

# 反馈类型
FB_THERMAL = "thermal"       # 热舒适反馈（冷/热）
FB_LOCAL = "local"           # 局部热不适反馈（脖子冷/手冷/脚冷）
FB_PREFERENCE = "preference" # 偏好选择反馈（在候选方案中选了哪套）

# 局部不适部位
LOCAL_PARTS = ("neck", "hands", "feet")
LOCAL_PART_LABELS = {"neck": "脖子", "hands": "手", "feet": "脚"}


class User(Base):
    """用户。"""

    __tablename__ = "user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)

    # 可选画像信息：仅用于特征，不强制填写
    gender: Mapped[str | None] = mapped_column(String(8), nullable=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 常用位置（用于气象查询）
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    city_name: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, nullable=False
    )

    items: Mapped[list["WardrobeItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    params: Mapped[list["UserParam"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User {self.id} {self.username}>"


class GarmentCategory(Base):
    """
    服装类别字典（系统预置，26 类）。

    clo 值为「单品热阻」，口径遵循 ISO 9920。
    clo_source 记录数值出处——演示时被问「这个数从哪来的」，
    能答出标准名称与表格位置，与「自己估的」是两个档次。
    """

    __tablename__ = "garment_category"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    layer: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    clo: Mapped[float] = mapped_column(Float, nullable=False)

    # 适用温区：注意采用「宽区间、可重叠」策略。
    # 该字段用于硬约束剪枝，职责是排除物理荒谬的组合（如 35℃ 穿羽绒服），
    # 而「是否理想」由热阻匹配打分判断。两者职责分离，避免误杀唯一可行方案。
    temp_min: Mapped[float] = mapped_column(Float, nullable=False)
    temp_max: Mapped[float] = mapped_column(Float, nullable=False)

    windproof: Mapped[bool] = mapped_column(Boolean, default=False)
    waterproof: Mapped[bool] = mapped_column(Boolean, default=False)

    clo_source: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ref_image: Mapped[str | None] = mapped_column(String(256), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    def __repr__(self) -> str:
        return f"<Category {self.layer}/{self.name} {self.clo}clo>"


class WardrobeItem(Base):
    """用户衣柜中的一件单品。"""

    __tablename__ = "wardrobe_item"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("garment_category.id"), nullable=False, index=True
    )

    nickname: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 用户勾选的属性，缺省继承类别字典
    windproof: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    waterproof: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # 是否在衣柜中启用（不穿的可以停用而不删除）
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    # ---- 单品热阻覆盖 ----
    # 绝对热阻 (clo)，NULL 表示用类别默认值（effective_clo 直接返回它，不是增量）。
    # 目前由衣柜界面的「薄一些 / 差不多 / 厚一些」三档写入，
    # 档位取值来自 ASHRAE 55-2010 附录 h 表 B2 推出的锚点，
    # 见 app/services/clo_tiers.py 与 docs/服装热阻三档锚点说明.md。
    clo_override: Mapped[float | None] = mapped_column(Float, nullable=True)
    # 该单品累计获得的反馈条数，用于判断是否满足启用单品级校准的门槛
    feedback_cnt: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="items")
    category: Mapped["GarmentCategory"] = relationship()
    feedbacks: Mapped[list["Feedback"]] = relationship(back_populates="item")

    @property
    def effective_clo(self) -> float:
        """实际生效的热阻：优先使用单品级校准值，否则用类别默认值。"""
        if self.clo_override is not None:
            return self.clo_override
        return self.category.clo

    @property
    def is_windproof(self) -> bool:
        return bool(self.windproof if self.windproof is not None else self.category.windproof)

    @property
    def is_waterproof(self) -> bool:
        return bool(self.waterproof if self.waterproof is not None else self.category.waterproof)

    def __repr__(self) -> str:
        name = self.nickname or (self.category.name if self.category else "?")
        return f"<Item {self.id} {name} {self.effective_clo}clo>"


class WeatherCache(Base):
    """气象数据缓存，避免频繁请求外部接口。"""

    __tablename__ = "weather_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cache_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, nullable=False
    )


class Recommendation(Base):
    """
    一次推荐记录。

    关键设计：candidates 保存完整候选列表（Top-N 及其评分明细），
    chosen_index 保存用户选择。这两者共同构成
    「权重调优」与「偏好信号」分析的数据基础。
    """

    __tablename__ = "recommendation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
    )

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, nullable=False, index=True
    )

    # ---- 求解条件 ----
    ta: Mapped[float] = mapped_column(Float, nullable=False)          # 气温
    apparent_ta: Mapped[float | None] = mapped_column(Float, nullable=True)  # 体感温度
    rh: Mapped[float | None] = mapped_column(Float, nullable=True)    # 相对湿度
    wind_speed: Mapped[float | None] = mapped_column(Float, nullable=True)
    precip_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    activity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    city_name: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # ---- 求解结果 ----
    target_clo: Mapped[float] = mapped_column(Float, nullable=False)
    target_pmv: Mapped[float | None] = mapped_column(Float, nullable=True)
    feasible: Mapped[bool] = mapped_column(Boolean, default=True)
    boundary: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # 衣柜缺口提示（当衣柜保暖能力不足时给出）
    gap_hint: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ---- 候选与选择 ----
    candidates: Mapped[list | None] = mapped_column(JSON, nullable=True)
    chosen_index: Mapped[int | None] = mapped_column(Integer, nullable=True)

    feedbacks: Mapped[list["Feedback"]] = relationship(
        back_populates="recommendation", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Recommendation {self.id} target={self.target_clo:.2f}clo>"


class Feedback(Base):
    """
    用户反馈。

    两类信号分开存储，分别驱动不同的参数更新：
        tsv            → 热阻校准参数（三级分层）
        chosen_index   → 软约束权重（偏好）
        local_parts    → 配件提示阈值个性化
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommendation_id: Mapped[int | None] = mapped_column(
        ForeignKey("recommendation.id", ondelete="CASCADE"), nullable=True, index=True
    )

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, nullable=False, index=True
    )

    # ---- 热舒适信号 ----
    # 采用 ASHRAE 七点标度（-3 冷 ~ 0 舒适 ~ +3 热），
    # 与热舒适领域的标准口径一致，便于与公开数据横向对比
    tsv: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 用户当天是否穿的是推荐搭配。
    # 若为 False，其冷热反馈反映的是用户自己所穿衣物，不能用于校准推荐参数，
    # 但仍可作为「某套衣服在某温度下的体感」样本，用于更新服装热阻映射表。
    wore_recommended: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # ---- 偏好信号 ----
    chosen_index: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ---- 局部热不适信号 ----
    local_parts: Mapped[list | None] = mapped_column(JSON, nullable=True)

    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    recommendation: Mapped["Recommendation | None"] = relationship(back_populates="feedbacks")
    item: Mapped["WardrobeItem | None"] = relationship(back_populates="feedbacks")

    # 单品级反馈需指明针对哪件衣物（用于信用分配）
    item_id: Mapped[int | None] = mapped_column(
        ForeignKey("wardrobe_item.id", ondelete="SET NULL"), nullable=True, index=True
    )

    def __repr__(self) -> str:
        return f"<Feedback {self.id} tsv={self.tsv} local={self.local_parts}>"


class UserParam(Base):
    """
    分层校准参数。

    三级结构及其作用范围：
        global   全局级：所有情况生效，数据永远充足
        category 类别级：某人对「外层」「下装」等的整体偏差
        item     单品级：某件具体衣物的热阻偏差

    数据稀疏是本项目的核心现实约束：某件单品在一学期内
    可能只拿到 0~2 条反馈，若强行按单品独立估计参数，
    会把噪声当作信号。因此采用分层回退——sample_count 达到门槛
    才启用更细一级的参数，否则自动回退到上一层。
    """

    __tablename__ = "user_param"
    __table_args__ = (
        UniqueConstraint("user_id", "level", "scope_key", name="uq_user_param_scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True
    )

    level: Mapped[str] = mapped_column(String(16), nullable=False)   # global/category/item
    # 作用域标识：global 为 ''，category 为层级名，item 为 wardrobe_item_id
    scope_key: Mapped[str] = mapped_column(String(32), nullable=False)

    # 热阻修正量（clo），正值表示该用户比理论基线更怕冷、需要更厚
    delta: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=dt.datetime.now, onupdate=dt.datetime.now, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="params")

    def __repr__(self) -> str:
        return f"<Param {self.level}/{self.scope_key} δ={self.delta:+.3f} n={self.sample_count}>"
