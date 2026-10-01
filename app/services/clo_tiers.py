"""
服装「薄 / 差不多 / 厚」三档锚点

要解决的问题
------------
普通用户填不出 clo（0.几）。衣柜录入时用「薄一些 / 差不多 / 厚一些」
三档代替直接填数值——但档位对应的数值从哪来？自己拍一个 ±25% 说服力不足。

取值来源
--------
不是自造系数，而是 `data/garment_categories.csv` 的 `clo_thin` / `clo_thick`
两列。这两列由 `scripts/analyze_ashrae_tiers.py` 按「原文优先、缺档外推」
的规则从 **ANSI/ASHRAE 55-2010 附录 h 表 B2** 推出，逐格记录在
`results/ashrae_thin_thick_tiers.csv` 与 `docs/服装热阻三档锚点说明.md`。
其中「原文」格直接取自表 B2 的 (thin)/(thick) 成对标注，
「外推」格按 k_cap = √(标准内最宽的一对薄厚比) ≈ 1.30 外推，并逐格标注。
设这个上限的理由：两侧都外推时跨度是 k_cap² ≈ 1.70，
恰好等于 ASHRAE 自己承认过的最宽薄厚差，不会比标准更敢下结论。

分两层
------
1. **绝对锚点（标准层）**：26 类各自的薄 / 默认 / 厚固定值，来自表 B2（见上）。
2. **相对分档（用户层）**：若用户衣柜里已有同类衣物，就以那件为基准，
   「薄一些 / 厚一些」= 基准 × 该类自身的档位比（见 `candidates()`）。
   即：**基准来自用户自己的衣服，步长来自标准**。
   没有同类衣物时退回第 1 层——退回去之后与只按标准的方案完全一致。

人对「这件比我那件厚一点」的判断远比「0.几 clo」可靠，这是做第二层的理由。

为什么运行时读 CSV，而不是给 garment_category 表加两列
------------------------------------------------------
加列需要数据库迁移，而本项目建表用的是 `create_all()`——它**不会** ALTER
既有表，线上库会直接报 `no such column`（这一点在 README 的已知限制里）。
三档锚点属于**只读的静态标定数据**，按类别名从 CSV 读取并在内存缓存即可，
不引入迁移成本，也不会与类别表产生写冲突。

降级约定
--------
CSV 缺失、格式不符或某个类别没有三档数据时，`has_tiers()` 返回 False，
界面不显示档位控件，行为与未引入该功能时完全一致。
"""

from __future__ import annotations

import csv
import math
import sys
from dataclasses import dataclass
from pathlib import Path

# 使本模块可直接运行（python app/services/clo_tiers.py）做自检：
# 直接执行脚本时 Python 只把脚本所在目录加入 sys.path，项目根目录不在其中。
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import config  # noqa: E402

# 档位标识（表单值）。"default" 的含义是「清除覆盖，用类别自带热阻」。
TIER_THIN = "thin"
TIER_DEFAULT = "default"
TIER_THICK = "thick"
TIER_TOKENS = (TIER_THIN, TIER_DEFAULT, TIER_THICK)

TIER_LABELS = {
    TIER_THIN: "薄一些",
    TIER_DEFAULT: "差不多",
    TIER_THICK: "厚一些",
}


def _round2(value: float) -> float:
    """四舍五入到 0.01（clo 表的惯例精度），半值进位，避免银行家舍入。"""
    return math.floor(value * 100 + 0.5 + 1e-9) / 100


def _near(a: float, b: float) -> bool:
    """档位值是 0.01 精度的舍入结果，1e-6 容差足够判定「就是这一档」。"""
    return abs(a - b) < 1e-6


@dataclass(frozen=True)
class Tier:
    """某个类别的三档热阻 (clo)。"""

    thin: float
    default: float
    thick: float

    def clo_of(self, tier: str) -> float | None:
        """取该档位的热阻；`default` 返回 None（表示不覆盖类别默认值）。"""
        if tier == TIER_THIN:
            return self.thin
        if tier == TIER_THICK:
            return self.thick
        return None


# 类别名 → Tier。None 表示尚未加载；空 dict 表示加载失败。
_CACHE: dict[str, Tier] | None = None
_LOAD_ERROR: str = ""


def _load() -> dict[str, Tier]:
    """读取三档锚点。任何异常都退化为「没有三档数据」，不影响主流程。"""
    global _CACHE, _LOAD_ERROR
    if _CACHE is not None:
        return _CACHE

    table: dict[str, Tier] = {}
    path = Path(config.BaseConfig.GARMENT_CSV)
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("name") or "").strip()
                thin = (row.get("clo_thin") or "").strip()
                thick = (row.get("clo_thick") or "").strip()
                base = (row.get("clo") or "").strip()
                if not name or not thin or not thick or not base:
                    continue
                table[name] = Tier(float(thin), float(base), float(thick))
    except Exception as exc:  # noqa: BLE001 - 标定数据缺失不应让应用起不来
        _LOAD_ERROR = f"{type(exc).__name__}: {exc}"
        table = {}

    _CACHE = table
    return _CACHE


def reset_cache() -> None:
    """清空缓存。测试与调用 `init_db` 之后需要重新读取时使用。"""
    global _CACHE, _LOAD_ERROR
    _CACHE = None
    _LOAD_ERROR = ""


def load_error() -> str:
    """加载失败的原因（成功时为空串），供日志与自检使用。"""
    _load()
    return _LOAD_ERROR


def has_tiers(name: str) -> bool:
    """该类别是否有三档锚点。没有时界面不应显示档位控件。"""
    return name in _load()


def tiers_for(name: str) -> Tier | None:
    """该类别的**标准**三档（表 B2 绝对锚点）。"""
    return _load().get(name)


def candidates(name: str, anchor: float | None = None) -> Tier | None:
    """
    给定参照件，算出三档候选热阻。

    为什么要参照件
    --------------
    人对「这件比我那件厚一点」的判断，比凭空说出「0.几 clo」可靠得多。
    所以档位优先**以用户已有的同类衣物为基准**，而不是让他面对绝对值。

    换算规则
    --------
        anchor 为空：直接用表 B2 的绝对档位（薄 / 默认 / 厚）
        anchor 有值：以它为「差不多」，两侧按**该类自身的档位比**缩放

            r_薄 = 该类薄档 / 该类默认档      →  薄一些 = anchor × r_薄
            r_厚 = 该类厚档 / 该类默认档      →  厚一些 = anchor × r_厚
                                                 差不多 = anchor

    即：**基准来自用户自己的衣服，步长来自标准**。
    两个性质可直接引用：

      · 锚点恰好等于类别默认档时，相对分档自动退化成绝对档位；
      · r_薄 < 1 < r_厚 恒成立，故三档永远严格递增，
        不会出现「选了某一档却没有任何变化」。
    """
    t = _load().get(name)
    if t is None:
        return None
    if anchor is None:
        return t
    lo, hi = t.thin / t.default, t.thick / t.default
    return Tier(_round2(anchor * lo), round(float(anchor), 3), _round2(anchor * hi))


def clo_for(name: str, tier: str, anchor: float | None = None) -> float | None:
    """
    档位 → 要写入 clo_override 的热阻。

    返回 None 表示「不覆盖、用类别默认值」，只在**没有参照件**且选「差不多」时发生；
    有参照件时「差不多」就是参照件的热阻，会写成一个覆盖值。

    本函数只做换算，**不校验 token**——调用方必须先确认 token 在 TIER_TOKENS 内。
    """
    c = candidates(name, anchor)
    if c is None:
        return None
    if tier == TIER_THIN:
        return c.thin
    if tier == TIER_THICK:
        return c.thick
    return c.default if anchor is not None else None


def label_for(name: str, clo_override: float | None,
              anchor: float | None = None) -> str | None:
    """
    把已存的热阻覆盖值翻译成档位标签，供列表展示。

    只返回档位词（「薄一些 / 差不多 / 厚一些」），**不带 clo 数值**——
    用户看不懂 0.几，数值在单品信息行里另有展示。

    数据库里只存了一个 float（clo_override），没有单独的档位列，故这里是**反查**：
    与候选值对得上就报档位，对不上则视为自定义值（例如日后由校准层写入的值）。
    反查用的候选值必须与写入时用同一个参照件，否则档位会认不出来。
    """
    if clo_override is None:
        return None
    c = candidates(name, anchor)
    if c is not None:
        if _near(clo_override, c.thin):
            return TIER_LABELS[TIER_THIN]
        if _near(clo_override, c.thick):
            return TIER_LABELS[TIER_THICK]
        if anchor is not None and _near(clo_override, c.default):
            return TIER_LABELS[TIER_DEFAULT]
    return "自定义"


def token_for(name: str, clo_override: float | None,
              anchor: float | None = None) -> str:
    """
    已存的热阻覆盖值 → 档位 token，供界面回显当前选中项。

    返回空串表示「没有对应档位」：可能是自定义值，也可能是
    「没设过档位、但同类衣物的参照值不等于类别默认档」——
    后者不该假装选中了任何一档，界面上另行说明。
    """
    if clo_override is None:
        return TIER_DEFAULT if anchor is None else ""
    c = candidates(name, anchor)
    if c is None:
        return ""
    if _near(clo_override, c.thin):
        return TIER_THIN
    if _near(clo_override, c.thick):
        return TIER_THICK
    if anchor is not None and _near(clo_override, c.default):
        return TIER_DEFAULT
    return ""


def all_tiers() -> dict[str, Tier]:
    """全部类别（只读副本），供自检脚本与测试使用。"""
    return dict(_load())


if __name__ == "__main__":  # 自检：python app/services/clo_tiers.py
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    data = all_tiers()
    print("=" * 62)
    print("三档锚点自检")
    print("=" * 62)
    print(f"  来源：{config.BaseConfig.GARMENT_CSV}")
    if load_error():
        print(f"  ✗ 加载失败：{load_error()}")
        raise SystemExit(1)
    print(f"  ✓ 共 {len(data)} 个类别带三档锚点")
    bad = [n for n, t in data.items() if not (t.thin < t.default < t.thick)]
    if bad:
        print(f"  ✗ 档位未严格递增：{bad}")
        raise SystemExit(1)
    print("  ✓ 全部满足 薄 < 默认 < 厚")
    print()
    print(f"  {'类别':<16}{'薄':>7}{'默认':>7}{'厚':>7}{'厚/薄':>8}")
    print("  " + "-" * 45)
    for name, t in data.items():
        print(f"  {name:<16}{t.thin:>7.2f}{t.default:>7.2f}{t.thick:>7.2f}"
              f"{t.thick / t.thin:>8.2f}")

    # 相对分档：以用户已有的一件衣物为基准时，三档怎么变
    print()
    print("  相对分档示例（假设用户已有一件 0.30 clo 的薄毛衣）：")
    rel = candidates("薄毛衣", 0.30)
    std = tiers_for("薄毛衣")
    print(f"    以参照件为基准    薄一些 {rel.thin:>5.2f}   差不多 {rel.default:>5.2f}   "
          f"厚一些 {rel.thick:>5.2f}")
    print(f"    无参照件（标准）  薄一些 {std.thin:>5.2f}   差不多 {std.default:>5.2f}   "
          f"厚一些 {std.thick:>5.2f}")
    if not (rel.thin < rel.default < rel.thick):
        print("  ✗ 相对分档未严格递增")
        raise SystemExit(1)
    print("  ✓ 有/无参照件都满足 薄 < 差不多 < 厚（不会出现「选了没变化」）")
