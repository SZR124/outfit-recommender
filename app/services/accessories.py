"""
配件提示服务

设计说明
--------
围巾、帽子、手套等配件**不参与搭配的热阻计算**，原因是：

1. 组合数量控制：若配件参与枚举，组合数将乘以 2^n，搜索空间急剧膨胀；
2. 口径一致性：PMV 模型中的服装热阻是全身综合值，而本项目将
   热阻口径限定为「主装」（内层+中层+外层+下装+鞋履）。
   若配件计入热阻而部分计入又部分不计入，会造成系统性偏差。

因此配件作为**独立的体感补偿建议**输出，由规则触发，并支持按用户反馈
个性化调整触发阈值（见 calibrator.accessory_threshold）。

触发变量选用**体感温度**而非干球温度：风大但气温不低时，
脖子和手同样难受，干球温度无法反映这一点。
"""

from __future__ import annotations

from dataclasses import dataclass

# 配件类型
KIND_SCARF = "scarf"
KIND_HAT = "hat"
KIND_GLOVES = "gloves"
KIND_UMBRELLA = "umbrella"

KIND_META: dict[str, dict[str, str]] = {
    KIND_SCARF: {"label": "围巾", "icon": "🧣", "reason_cold": "颈部散热快，低温时体感影响明显"},
    KIND_HAT: {"label": "帽子", "icon": "🧢", "reason_cold": "头部散热量占比较大"},
    KIND_GLOVES: {"label": "手套", "icon": "🧤", "reason_cold": "四肢末端对冷更敏感"},
    KIND_UMBRELLA: {"label": "雨伞", "icon": "☂️", "reason_cold": "有降水概率"},
}


@dataclass
class AccessorySuggestion:
    """一条配件建议。"""

    kind: str
    label: str
    icon: str
    reason: str

    def to_dict(self) -> dict:
        return {"kind": self.kind, "label": self.label, "icon": self.icon, "reason": self.reason}


def suggest_accessories(
    apparent_ta: float,
    wind_speed: float = 0.0,
    precip_prob: float = 0.0,
    uv_index: float | None = None,
    thresholds: dict[str, float] | None = None,
) -> list[AccessorySuggestion]:
    """
    依据体感温度、风速与降水概率生成配件建议。

    参数
    ----
    apparent_ta : 体感温度 (℃)  —— 使用体感温度而非气温，以体现风与湿度的影响
    wind_speed  : 风速 (m/s)
    precip_prob : 降水概率 (%)
    uv_index    : 紫外线指数（可选，用于夏季防晒提示）
    thresholds  : 用户个性化后的触发阈值，缺省使用默认值
    """
    from app.services.calibrator import DEFAULT_ACCESSORY_THRESHOLDS

    th = dict(DEFAULT_ACCESSORY_THRESHOLDS)
    if thresholds:
        th.update(thresholds)

    out: list[AccessorySuggestion] = []

    # ---- 保暖类：以体感温度触发，大风时阈值提前 ----
    wind_adjust = 2.0 if wind_speed >= 5.5 else 0.0

    if apparent_ta < th["scarf"] + wind_adjust:
        reason = f"体感 {apparent_ta:.0f}℃"
        if wind_speed >= 5.5:
            reason += f"，风速 {wind_speed:.1f} m/s 加剧颈部散热"
        out.append(_make(KIND_SCARF, reason))

    if apparent_ta < th["hat"] + wind_adjust:
        out.append(_make(KIND_HAT, f"体感 {apparent_ta:.0f}℃"))

    if apparent_ta < th["gloves"] + wind_adjust:
        out.append(_make(KIND_GLOVES, f"体感 {apparent_ta:.0f}℃，手部易失温"))

    # ---- 功能类：与保暖无关，独立触发 ----
    if precip_prob > 40.0:
        out.append(_make(KIND_UMBRELLA, f"降水概率 {precip_prob:.0f}%"))

    return out


def _make(kind: str, reason: str) -> AccessorySuggestion:
    meta = KIND_META[kind]
    return AccessorySuggestion(
        kind=kind, label=meta["label"], icon=meta["icon"], reason=reason
    )


if __name__ == "__main__":  # 手动自检
    print("配件提示自检")
    for app_ta, wind, precip in [
        (20.0, 0.0, 0.0),
        (9.0, 1.0, 0.0),
        (4.0, 6.0, 10.0),
        (-2.0, 3.0, 70.0),
    ]:
        sugg = suggest_accessories(app_ta, wind, precip)
        text = "、".join(f"{s.icon}{s.label}({s.reason})" for s in sugg) or "无"
        print(f"  体感{app_ta:>5.1f}℃ 风{wind:.1f} 雨{precip:>3.0f}% → {text}")
