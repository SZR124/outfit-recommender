"""
生成「科技神学」风格的几何底图 SVG

设计意图
--------
「科技神学」的核心是**秩序感与神圣感并存**——用数学的精确性表达神性。
因此本图不是随手画的装饰线，而是**真实计算**的几何结构：

  · 斐波那契对数螺旋   r = a · φ^(2θ/π)   （φ 为黄金比）
  · 同心圆序列         半径按斐波那契数列递增
  · 内接正三角形       圆与其内接三角的经典神圣几何构图
  · 正弦函数曲线       以圆的半径为振幅，表达"函数即秩序"
  · 极坐标辐射线       每 15° 一条，工程制图辅助线
  · 坐标轴与刻度       表达测量与理性

输出：app/static/img/geometry.svg
用法：python scripts/gen_geometry_svg.py
"""

from __future__ import annotations

import math
from pathlib import Path

# ------------------------------------------------------------
# 画布参数
# ------------------------------------------------------------
W, H = 1400, 1400
CX, CY = 950.0, 620.0          # 几何中心（偏右下，让构图不对称）

PHI = (1 + math.sqrt(5)) / 2   # 黄金比 1.6180339887
VIOLET = "#6a5ae0"
BLUE = "#3d7ee8"
GOLD = "#c9a84c"


def polar(r: float, theta: float, cx: float = CX, cy: float = CY):
    """极坐标转直角坐标（屏幕坐标系，y 轴向下）。"""
    return cx + r * math.cos(theta), cy + r * math.sin(theta)


def fmt(v: float) -> str:
    """压缩小数位，减小文件体积。"""
    return f"{v:.1f}".rstrip("0").rstrip(".")


def golden_spiral() -> str:
    """
    斐波那契对数螺旋。

    极坐标方程：r = a · φ^(2θ/π)
    每转过 90°，半径恰好放大 φ 倍——这正是黄金螺旋的定义。
    """
    a = 3.4
    pts = []
    steps = 720
    theta_max = 5.2 * math.pi
    for i in range(steps + 1):
        theta = theta_max * i / steps
        r = a * (PHI ** (2 * theta / math.pi))
        if r > 1250:
            break
        x, y = polar(r, theta)
        pts.append(f"{fmt(x)},{fmt(y)}")
    return (
        f'<polyline points="{" ".join(pts)}" fill="none" '
        f'stroke="{GOLD}" stroke-width="0.9" opacity="0.5"/>'
    )


def fibonacci_circles() -> str:
    """
    同心圆：半径取斐波那契数列 1,1,2,3,5,8,13,21,34,55,89,144,233...
    相邻两数之比趋近黄金比，因此这组圆的疏密本身就是黄金律。
    """
    fib = [1, 1]
    while fib[-1] < 420:
        fib.append(fib[-1] + fib[-2])

    out = []
    for i, f in enumerate(fib[4:], start=4):
        r = f * 1.35
        if r < 30:
            continue
        # 每隔一个圆用不同色与虚线，形成节奏
        if i % 3 == 0:
            stroke, dash, op = BLUE, ' stroke-dasharray="3 7"', "0.4"
        elif i % 3 == 1:
            stroke, dash, op = VIOLET, "", "0.3"
        else:
            stroke, dash, op = VIOLET, ' stroke-dasharray="1 9"', "0.26"
        out.append(
            f'<circle cx="{fmt(CX)}" cy="{fmt(CY)}" r="{fmt(r)}" fill="none" '
            f'stroke="{stroke}" stroke-width="0.75"{dash} opacity="{op}"/>'
        )
    return "\n  ".join(out)


def inscribed_triangles() -> str:
    """
    圆内接正三角形与其倒置三角，构成经典神圣几何六芒结构。
    """
    out = []
    for r, rot, stroke, op in (
        (300.0, -math.pi / 2, VIOLET, 0.42),
        (300.0, math.pi / 2, BLUE, 0.3),
        (470.0, -math.pi / 2, GOLD, 0.26),
    ):
        pts = []
        for k in range(3):
            theta = rot + k * 2 * math.pi / 3
            x, y = polar(r, theta)
            pts.append(f"{fmt(x)},{fmt(y)}")
        pts.append(pts[0])
        out.append(
            f'<polygon points="{" ".join(pts)}" fill="none" '
            f'stroke="{stroke}" stroke-width="0.8" opacity="{op}"/>'
        )
    return "\n  ".join(out)


def radial_guides() -> str:
    """极坐标辐射线：每 15° 一条工程辅助线。"""
    out = []
    for deg in range(0, 360, 15):
        theta = math.radians(deg)
        r0, r1 = 40.0, 900.0
        x0, y0 = polar(r0, theta)
        x1, y1 = polar(r1, theta)
        if deg % 45 == 0:
            stroke, op, dash = BLUE, "0.24", ""
        else:
            stroke, op, dash = VIOLET, "0.12", ' stroke-dasharray="2 10"'
        out.append(
            f'<line x1="{fmt(x0)}" y1="{fmt(y0)}" x2="{fmt(x1)}" y2="{fmt(y1)}" '
            f'stroke="{stroke}" stroke-width="0.6"{dash} opacity="{op}"/>'
        )
    return "\n  ".join(out)


def sine_curves() -> str:
    """
    正弦曲线：振幅取自同心圆半径，表达「函数即秩序」。
    """
    out = []
    for amp, period, stroke, op, y0 in (
        (66.0, 300.0, VIOLET, 0.3, 180.0),
        (40.0, 210.0, BLUE, 0.24, 1215.0),
        (104.0, 460.0, GOLD, 0.2, 1180.0),
    ):
        pts = []
        for i in range(0, W + 1, 6):
            y = y0 + amp * math.sin(2 * math.pi * i / period)
            pts.append(f"{i},{fmt(y)}")
        out.append(
            f'<polyline points="{" ".join(pts)}" fill="none" '
            f'stroke="{stroke}" stroke-width="0.75" opacity="{op}"/>'
        )
    return "\n  ".join(out)


def axes_with_ticks() -> str:
    """
    坐标轴与刻度线：横轴贴底、纵轴靠左，刻度每 40px 一格、每 200px 加长。
    """
    out = []
    ax_y = 1215.0
    ax_x = 120.0

    out.append(
        f'<line x1="60" y1="{fmt(ax_y)}" x2="{W - 40}" y2="{fmt(ax_y)}" '
        f'stroke="{VIOLET}" stroke-width="0.8" opacity="0.35"/>'
    )
    out.append(
        f'<line x1="{fmt(ax_x)}" y1="60" x2="{fmt(ax_x)}" y2="{H - 60}" '
        f'stroke="{VIOLET}" stroke-width="0.8" opacity="0.35"/>'
    )

    for x in range(120, W - 40, 40):
        long_tick = (x % 200 == 0)
        h = 9 if long_tick else 4
        op = "0.34" if long_tick else "0.18"
        out.append(
            f'<line x1="{x}" y1="{fmt(ax_y)}" x2="{x}" y2="{fmt(ax_y + h)}" '
            f'stroke="{VIOLET}" stroke-width="0.7" opacity="{op}"/>'
        )

    for y in range(120, H - 60, 40):
        long_tick = (y % 200 == 0)
        w = 9 if long_tick else 4
        op = "0.34" if long_tick else "0.18"
        out.append(
            f'<line x1="{fmt(ax_x)}" y1="{y}" x2="{fmt(ax_x + w)}" y2="{y}" '
            f'stroke="{VIOLET}" stroke-width="0.7" opacity="{op}"/>'
        )

    return "\n  ".join(out)


def cross_marks() -> str:
    """在圆周与轴的交点处打十字准星，工程制图的交点标记。"""
    out = []
    for r in (121.5, 202.5, 324.0, 526.5):
        for deg in (0, 90, 180, 270, 30, 150, 210, 330):
            theta = math.radians(deg)
            x, y = polar(r, theta)
            if not (20 < x < W - 20 and 20 < y < H - 20):
                continue
            s = 4.5
            out.append(
                f'<line x1="{fmt(x - s)}" y1="{fmt(y)}" x2="{fmt(x + s)}" y2="{fmt(y)}" '
                f'stroke="{GOLD}" stroke-width="0.7" opacity="0.42"/>'
                f'<line x1="{fmt(x)}" y1="{fmt(y - s)}" x2="{fmt(x)}" y2="{fmt(y + s)}" '
                f'stroke="{GOLD}" stroke-width="0.7" opacity="0.42"/>'
            )
    return "\n  ".join(out)


def build_svg() -> str:
    parts = [
        golden_spiral(),
        fibonacci_circles(),
        inscribed_triangles(),
        radial_guides(),
        sine_curves(),
        axes_with_ticks(),
        cross_marks(),
    ]
    body = "\n  ".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'width="{W}" height="{H}">\n'
        f'  <title>科技神学几何底图 · 斐波那契螺旋 / 同心圆 / 内接三角 / 正弦曲线</title>\n'
        f'  {body}\n'
        f'</svg>\n'
    )


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "app" / "static" / "img"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "geometry.svg"
    svg = build_svg()
    out.write_text(svg, encoding="utf-8")
    print(f"已生成：{out}  ({len(svg) / 1024:.1f} KB)")
    print(f"  黄金比 φ = {PHI:.10f}")
    print(f"  对数螺旋 r = a·φ^(2θ/π)，采样至 r>1250")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
