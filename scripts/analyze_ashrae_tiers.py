"""
ASHRAE 表 B2「薄 / 默认 / 厚」三档锚点抽取与逐条核对

背景
----
打算让用户在录入衣物时用「薄一些 / 差不多 / 厚一些」三档代替直接填 clo
（普通用户填不出 0.几）。本脚本为 data/garment_categories.csv 的 26 个类别
给出三档锚点，并把每一条 clo_source 与 ASHRAE 表 B2 原文逐条对齐。

上一版（粗糙匹配）错在哪
------------------------
1. **漏了整条记录**：表 B2 的末行 "Coveralls 0.49" 在原文第 210 行，
   而切片写的是 lines[177:209]（即 178~209 行），把它切掉了；
2. **「同族」没有定义**：只按首词模糊匹配，于是出现
   加绒裤 薄=厚=0.42、短裤 无档位、保暖内衣 档位取自无关条目
   这类结果——错得很隐蔽，因为它照样输出了一张表；
3. 原文是 PDF 抽取的，单词中间会插空格（`Slee veless`、`Si ngle-brea sted`），
   上一版靠逐个 replace 打补丁，漏一个就少一条。

本版做法
--------
1. **按内容定位**表 B2（从含 "Garment Description" 的表头行到 "a Data are from"
   脚注行），不写死行号；先剔掉栏目标题（Underwear / Sweaters / …）再按
   「描述 + 0.xx」成对抽取；
2. 归一化时**去掉所有非字母数字字符**，于是 `Si ngle-brea sted (thick)` 与
   `Single-breasted (thick)` 自动等价——OCR 插空格不再需要逐个打补丁；
3. 把人工逐字转录的 55 条清单与解析结果**按顺序逐条比对**，不一致就报错退出。
   这样「解析器对不对」不靠感觉，靠断言；
4. 档位规则（能用原文就用原文，缺档才外推）：

       W    = 该类别在表 B2 同族（同组、同服装名词）中的全部原文档位
       薄档 = max{ w ∈ W | w < 默认 }，不存在时 默认 ÷ k
       厚档 = min{ w ∈ W | w > 默认 }，不存在时 默认 × k

       k：能取到原文档位的一侧照用原文；需要外推时取 min(族内薄厚比, k_cap)，
          k_cap = √(标准内最宽的一对薄厚比) ≈ 1.30

   为什么外推要设上限：两侧都靠外推时总跨度是 k²。用表内比值的中位数 1.44
   会得到 2.07 的跨度，而 ASHRAE 自己最宽的一对只有 1.70（西装背心 0.10→0.17）
   ——那等于我们比标准更敢下结论。取 k_cap 后两侧外推的跨度恰为 1.70。

   每一格都记录「原文」还是「外推」以及具体出处，供论文逐条答辩。

产出
----
    results/ashrae_thin_thick_tiers.csv   26 类薄/默认/厚对照表（主产出）
    docs/服装热阻三档锚点说明.md            规则 + 表格 + 核对发现（自动生成）

本脚本还会把计算结果与 `data/garment_categories.csv` 的 `clo_thin` / `clo_thick`
两列对账（应用侧的「薄/差不多/厚」就读这两列，见 app/services/clo_tiers.py），
不一致即报错退出——避免出现「实验产物更新了、应用读到的还是旧档位」。

用法
----
    python scripts/analyze_ashrae_tiers.py
    python scripts/analyze_ashrae_tiers.py --csv data/garment_categories.csv
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import statistics
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_TXT = ROOT / "docs" / "ASHRAE55-2010-附录h-服装热阻表-原文.txt"
CAT_CSV = ROOT / "data" / "garment_categories.csv"
OUT_CSV = ROOT / "results" / "ashrae_thin_thick_tiers.csv"
OUT_MD = ROOT / "docs" / "服装热阻三档锚点说明.md"

# 表 B2 里左右两栏的栏目标题。原文双栏排版，标题常与记录同行
# （例：第 187 行 "Footwear Sleeveless vest (thin) 0.13"），必须先剔除，
# 否则标题会被当成记录描述的开头。
GROUP_HEADERS = (
    "Suit Jackets and Vests",
    "Shirts and Blouses",
    "Trousers and Coveralls",
    "Sleepwear and Robes",
    "Dress and Skirts",
    "Underwear",
    "Footwear",
    "Sweaters",
)

# 「描述 + 0.xx」成对抽取。描述允许字母/数字/空格/逗号/点/斜杠/撇号/括号/连字符，
# 用非贪婪匹配，保证 "Bra 0.01 Skirt (thin) 0.14" 被拆成两条而不是一条。
ENTRY_RE = re.compile(r"([A-Za-z][A-Za-z0-9 ,./’'()\-]*?)\s*(\d\.\d{2})")

# 未建模项之外，本系统各层的常识 clo 区间（与 scripts/validate_garments.py 一致）
LAYER_CLO_RANGE: dict[str, tuple[float, float]] = {
    "inner": (0.02, 0.40),
    "mid": (0.15, 0.60),
    "outer": (0.15, 1.10),
    "bottom": (0.05, 0.45),
    "footwear": (0.01, 0.15),
}

# ==================================================================
# 一、人工逐字转录的表 B2 全表（55 条，按原文出现顺序）
# ==================================================================
# 这份清单是「真值」。解析器必须一条不差、顺序一致地还原它——比对不通过就退出。
# 描述按原文抄录（含 OCR 插空格），比对时统一归一化，故空格差异不影响判定。
EXPECTED_B2: list[tuple[str, float]] = [
    # 原文 179~186 行：左栏 Underwear，右栏 Dress and Skirts
    ("Bra", 0.01), ("Skirt (thin)", 0.14),
    ("Panties", 0.03), ("Skirt (thick)", 0.23),
    ("Men’s briefs", 0.04), ("Sleeveless, scoop neck (thin)", 0.23),
    ("T-shirt", 0.08), ("Sleeveless, scoop ne ck (thick), i.e., jumper", 0.27),
    ("Half-slip", 0.14), ("Short-sleeve shirtdress (thin)", 0.29),
    ("Long underwear bottoms", 0.15), ("Long-sleeve shirtdress (thin)", 0.33),
    ("Full slip", 0.16), ("Long-sleeve shirtdress (thick)", 0.47),
    # 186 行右栏出现 Sweaters 标题；187 行左栏出现 Footwear 标题
    ("Long underwear top", 0.20),
    ("Sleeveless vest (thin)", 0.13),
    ("Ankle-length athletic socks", 0.02), ("Sleeveless vest (thick)", 0.22),
    ("Panty hose/stockings", 0.02), ("Long-sleeve (thin)", 0.25),
    ("Sandals/thongs", 0.02), ("Long- sleeve (thick)", 0.36),
    # 191 行右栏出现 Suit Jackets and Vests 标题
    ("Shoes", 0.02),
    ("Slippers (quilted, pile lined)", 0.03), ("Sleeveless vest (thin)", 0.10),
    ("Calf-length socks", 0.03), ("Slee veless vest (thick)", 0.17),
    ("Knee socks (thick)", 0.06), ("Si ngle-breasted (thin)", 0.36),
    ("Boots", 0.10), ("Single-brea sted (thick)", 0.44),
    # 196 行左栏出现 Shirts and Blouses 标题；198 行右栏出现 Sleepwear and Robes 标题
    ("Double-breasted (thin)", 0.42),
    ("Sleeveless/scoop-neck blouse", 0.12), ("Double-breasted (thick)", 0.48),
    ("Short-sleeve knit sport shirt", 0.17),
    ("Short-sleeve dress shirt", 0.19), ("Sleeveless short gown (thin)", 0.18),
    ("Long-sleeve dress shirt", 0.25), ("Sleeveless long gown (thin)", 0.20),
    ("Long-sleeve flannel shirt", 0.34), ("S hort-sleeve hospital gown", 0.31),
    ("Long-sleeve sweatshirt", 0.34), ("Short- sleeve short robe (thin)", 0.34),
    # 203 行左栏出现 Trousers and Coveralls 标题
    ("Short-sleeve pajamas (thin)", 0.42),
    ("Short shorts", 0.06), ("Long-slee ve long gown (thick)", 0.46),
    ("Walking shorts", 0.08), ("Long-sleeve short wrap robe (thick)", 0.48),
    ("Straight trousers (thin)", 0.15), ("Long-sleeve pajamas (thick)", 0.57),
    ("Straight trousers (thick)", 0.24), ("Long-sleeve long wrap robe (thick)", 0.69),
    ("Sweatpants", 0.28),
    ("Overalls", 0.30),
    ("Coveralls", 0.49),  # ← 上一版脚本把这一条切掉了
]

# ==================================================================
# 二、表内成对标注 (thin)/(thick) 的族——档位规则里的 k 由它们决定
# ==================================================================
# 同样按原文逐字转录：(族名, thin 的归一化键, thin 值, thick 的归一化键, thick 值)。
# 写死取值是为了让两处「同名不同值」的 Sleeveless vest 能被分别校验——
# 它在 Sweaters 组是 0.13/0.22，在 Suit Jackets and Vests 组是 0.10/0.17，
# 归一化键完全相同，只能靠取值区分。每组都会回表校验，不存在即退出。
THIN_THICK_PAIRS: list[tuple[str, str, float, str, float]] = [
    ("Dress and Skirts · Skirt", "skirtthin", 0.14, "skirtthick", 0.23),
    ("Dress and Skirts · Sleeveless, scoop neck",
     "sleevelessscoopneckthin", 0.23, "sleevelessscoopneckthickiejumper", 0.27),
    ("Dress and Skirts · Long-sleeve shirtdress",
     "longsleeveshirtdressthin", 0.33, "longsleeveshirtdressthick", 0.47),
    ("Sweaters · Long-sleeve", "longsleevethin", 0.25, "longsleevethick", 0.36),
    ("Sweaters · Sleeveless vest", "sleevelessvestthin", 0.13, "sleevelessvestthick", 0.22),
    ("Suit Jackets · Sleeveless vest", "sleevelessvestthin", 0.10, "sleevelessvestthick", 0.17),
    ("Suit Jackets · Single-breasted", "singlebreastedthin", 0.36, "singlebreastedthick", 0.44),
    ("Suit Jackets · Double-breasted", "doublebreastedthin", 0.42, "doublebreastedthick", 0.48),
    ("Trousers · Straight trousers", "straighttrousersthin", 0.15, "straighttrousersthick", 0.24),
]

# ==================================================================
# 三、26 个系统类别 → 表 B2 中的「同族」条目
# ==================================================================
# entries 为 [(显示名, 归一化键), ...]；归一化键必须能在解析出的表里唯一命中。
# borrowed 表示「表中没有该服装，借用同层近似条目」，供核对列标注。
JACKETS = [
    ("Suit Jackets · Single-breasted (thin)", "singlebreastedthin"),
    ("Suit Jackets · Single-breasted (thick)", "singlebreastedthick"),
    ("Suit Jackets · Double-breasted (thin)", "doublebreastedthin"),
    ("Suit Jackets · Double-breasted (thick)", "doublebreastedthick"),
]
SWEATERS = [
    ("Sweaters · Long-sleeve (thin)", "longsleevethin"),
    ("Sweaters · Long-sleeve (thick)", "longsleevethick"),
]
TROUSERS = [
    ("Trousers · Straight trousers (thin)", "straighttrousersthin"),
    ("Trousers · Straight trousers (thick)", "straighttrousersthick"),
]

CATEGORY_MAP: list[dict] = [
    {
        "layer": "inner", "name": "无袖背心",
        "family": "表B2 · Shirts and Blouses（无袖上衣）",
        "entries": [("Shirts and Blouses · Sleeveless/scoop-neck blouse", "sleevelessscoopneckblouse")],
        "audit": "与原文一致",
        "note": "本类按 CSV 的 clo_source 取 Shirts and Blouses 的 Sleeveless/scoop-neck blouse 0.12。"
                "表内另有四个 Sleeveless vest 条目（Sweaters 组 0.13/0.22、Suit Jackets 组 0.10/0.17，"
                "后者脚注 d 注明为有衬里的背心），名词同为「背心」，但那是穿在衬衫外的针织/西装背心，"
                "与本系统内层打底的无袖背心不同层，故未采用。若按「背心」改用西装背心族，"
                "三档将变成 0.10/0.12/0.17（两档均取自原文）——这一选择需作者确认。",
    },
    {
        "layer": "inner", "name": "短袖T恤",
        "family": "表B2 · Shirts and Blouses（短袖针织衫）",
        "entries": [("Shirts and Blouses · Short-sleeve knit sport shirt", "shortsleeveknitsportshirt")],
        "audit": "与原文一致",
        "note": "表内同族仅 Short-sleeve knit sport shirt 0.17 一条，两档按外推上限外推。"
                "表内另有 Underwear 组的 T-shirt 0.08（名词完全相同），但那是内衣重量的打底衫；"
                "若并入同族，族比变成 2.125，厚档被推到 0.36（比卫衣还厚），明显不合理，故不并入。",
    },
    {
        "layer": "inner", "name": "长袖T恤",
        "family": "表内无对应条目",
        "entries": [],
        "audit": "非原文（内插）",
        "note": "表中无「长袖T恤」条目。CSV 的内插依据（T-shirt 0.08 属 Underwear 内衣组）"
                "与 long-sleeve dress shirt 0.25 不同族，依据较弱，建议论文中单独说明。"
                "若把 long-sleeve dress shirt 0.25 当作本类同族，薄/厚档将变成 0.19/0.34，"
                "与「衬衫」一行完全相同、两个类别失去区分度，故本类按「表内无对应条目」处理。",
    },
    {
        "layer": "inner", "name": "衬衫",
        "family": "表B2 · Shirts and Blouses（dress shirt 同名词三档）",
        "entries": [
            ("Shirts and Blouses · Short-sleeve dress shirt", "shortsleevedressshirt"),
            ("Shirts and Blouses · Long-sleeve dress shirt", "longsleevedressshirt"),
            ("Shirts and Blouses · Long-sleeve flannel shirt", "longsleeveflannelshirt"),
        ],
        "audit": "与原文一致（同名词三档）",
        "note": "同名词 dress shirt 表内有三档：短袖 0.19 / 长袖 0.25 / 法兰绒 0.34，"
                "薄厚两档都取得到原文值。",
    },
    {
        "layer": "inner", "name": "保暖内衣",
        "family": "表B2 · Underwear（长袖保暖内衣）",
        "entries": [("Underwear · Long underwear top", "longunderweartop")],
        "audit": "与原文一致",
        "note": "表内仅 Long underwear top 0.20 一条；同组 Long underwear bottoms 0.15 为下身，未采用。",
    },
    {
        "layer": "mid", "name": "薄毛衣",
        "family": "表B2 · Sweaters（长袖毛衣薄厚对）",
        "entries": SWEATERS,
        "audit": "与原文一致",
        "note": "默认值本身就是表内 Sweaters·Long-sleeve (thin)，薄档无更低原文，按外推上限外推。",
    },
    {
        "layer": "mid", "name": "针织开衫",
        "family": "表B2 · Sweaters（同形：长袖针织）",
        "entries": SWEATERS,
        "audit": "非原文（内插）",
        "note": "表中无开衫条目；开衫与长袖针织毛衣同形（同为长袖针织，仅前襟开合），故按同形族取档。"
                "默认 0.28 系薄/厚毛衣之间的内插值，两档由原文 0.25/0.36 夹住。",
    },
    {
        "layer": "mid", "name": "卫衣",
        "family": "表B2 · Shirts and Blouses（长袖卫衣）",
        "entries": [("Shirts and Blouses · Long-sleeve sweatshirt", "longsleevesweatshirt")],
        "audit": "与原文一致",
        "note": "表内仅 Long-sleeve sweatshirt 一条，两档按外推上限外推。",
    },
    {
        "layer": "mid", "name": "抓绒衣",
        "family": "表B2 · Sweaters（借用厚档）",
        "entries": SWEATERS,
        "audit": "与原文数值一致，但属借位",
        "borrowed": True,
        "note": "表中无抓绒（fleece）条目，档位借用毛衣族（抓绒多为针织摇粒结构，形状最接近长袖毛衣）。"
                "抓绒保暖性通常高于同厚针织，该借位偏保守（可能低估）。",
    },
    {
        "layer": "mid", "name": "厚毛衣",
        "family": "表B2 · Sweaters（长袖毛衣薄厚对）",
        "entries": SWEATERS,
        "audit": "与原文一致",
        "note": "默认值即表内毛衣厚档 0.36，厚档无更高原文，按外推上限外推。",
    },
    {
        "layer": "outer", "name": "薄夹克",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "非原文（低于表内最薄外套）",
        "borrowed": True,
        "note": "默认 0.30 低于表内最薄外套 Single-breasted (thin) 0.36，本身即外推值；"
                "厚档回落取原文最薄外套档（表内无休闲夹克条目，属借位）。",
    },
    {
        "layer": "outer", "name": "牛仔外套",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "非原文（低于表内最薄外套）",
        "borrowed": True,
        "note": "表中无牛仔（denim）条目，与薄夹克同法处理；牛仔布较硬挺，该借位可能低估。",
    },
    {
        "layer": "outer", "name": "风衣",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "与原文数值一致，但属借位",
        "borrowed": True,
        "note": "表中无风衣/trench 条目，借用西装外套族；默认 0.36 = Single-breasted (thin)。",
    },
    {
        "layer": "outer", "name": "冲锋衣",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "非原文（内插）",
        "borrowed": True,
        "note": "表中无防水外壳条目；默认 0.40 系 0.36~0.44 内插值，薄厚两档由原文夹住（借位）。",
    },
    {
        "layer": "outer", "name": "棉服/薄羽绒服",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "与原文数值一致，但属借位",
        "borrowed": True,
        "note": "填充类服装表中无条目，借用西装外套族上下档 0.42/0.48；"
                "棉服的填充结构不同于西装外套，属借位。",
    },
    {
        "layer": "outer", "name": "大衣",
        "family": "表B2 · Suit Jackets（外套族）",
        "entries": JACKETS,
        "audit": "与原文数值一致，但属借位",
        "borrowed": True,
        "note": "表中无大衣条目；默认 0.48 = Double-breasted (thick)（表内最高外套档），"
                "厚档按外推上限外推。",
    },
    {
        "layer": "outer", "name": "厚羽绒服",
        "family": "表B2 · Suit Jackets（外套族，默认高于族内最高档）",
        "entries": JACKETS,
        "audit": "超出表内范围（陈述正确：表内外套最高 0.48）",
        "borrowed": True,
        "note": "默认 0.55 已超出表内外套最高档 0.48（表内单件最高为长袍 0.69），且羽绒服的填充结构"
                "不同于西装外套，属借位；厚档无原文可依、只能外推（见出处列），"
                "仍是全表最激进的一格外推，论文中须与羽绒服文献取值一并说明。",
    },
    {
        "layer": "bottom", "name": "短裤",
        "family": "表B2 · Trousers（短裤族）",
        "entries": [
            ("Trousers · Short shorts", "shortshorts"),
            ("Trousers · Walking shorts", "walkingshorts"),
        ],
        "audit": "与原文一致",
        "note": "表内同族两档 Short shorts 0.06 / Walking shorts 0.08；"
                "默认取的是较厚的走路短裤档，故薄档用得到原文 0.06。",
    },
    {
        "layer": "bottom", "name": "薄长裤",
        "family": "表B2 · Trousers（直筒长裤薄厚对）",
        "entries": TROUSERS,
        "audit": "与原文一致",
        "note": "默认 = Straight trousers (thin)；薄档无更低原文，按外推上限外推得 0.12，"
                "仍高于表内下装最薄档 Short shorts 0.06（表内下装原文值域 0.06~0.49），"
                "未越出原文范围。",
    },
    {
        "layer": "bottom", "name": "运动裤",
        "family": "表B2 · Trousers（Sweatpants）",
        "entries": [("Trousers · Sweatpants", "sweatpants")],
        "audit": "与原文一致",
        "note": "表内仅 Sweatpants 一条，两档按外推上限外推。",
    },
    {
        "layer": "bottom", "name": "牛仔裤",
        "family": "表B2 · Trousers（直筒长裤薄厚对）",
        "entries": TROUSERS,
        "audit": "与原文一致",
        "note": "默认 = Straight trousers (thick)；厚档无更高原文，按外推上限外推。",
    },
    {
        "layer": "bottom", "name": "加绒裤",
        "family": "表B2 · Trousers（同名词「长裤」）",
        "entries": TROUSERS,
        "audit": "与原文数值一致，但默认值借用 Overalls（形状不同）",
        "note": "表内无「加绒长裤」条目：默认 0.30 借用 Overalls（背带工装裤，含胸背覆面），"
                "形状不同、存疑；档位族改按同名词「长裤」取 Straight trousers 薄厚对 0.15/0.24，"
                "故薄档用得到原文 0.24，厚档按外推上限外推得 0.39。"
                "建议另行查证加绒长裤的热阻取值。",
    },
    {
        "layer": "footwear", "name": "凉鞋",
        "family": "表B2 · Footwear（Sandals/thongs）",
        "entries": [("Footwear · Sandals/thongs", "sandalsthongs")],
        "audit": "与原文一致",
        "note": "表内仅 Sandals/thongs 0.02 一条；薄档外推至 0.01，恰好是鞋履层常识区间下限。",
    },
    {
        "layer": "footwear", "name": "运动鞋",
        "family": "表B2 · Footwear（Shoes）",
        "entries": [("Footwear · Shoes", "shoes")],
        "audit": "非原文（在 Shoes 0.02 之上自行上取）",
        "note": "0.04 系本系统在表内 Shoes 0.02 之上自行上取；薄档回落到原文 0.02。",
    },
    {
        "layer": "footwear", "name": "靴子",
        "family": "表B2 · Footwear（Boots）",
        "entries": [("Footwear · Boots", "boots")],
        "audit": "与原文一致",
        "note": "表内仅 Boots 0.10 一条，两档按外推上限外推。",
    },
    {
        "layer": "footwear", "name": "雪地靴",
        "family": "表B2 · Footwear（Boots，与靴子同条）",
        "entries": [("Footwear · Boots", "boots")],
        "audit": "与原文一致，但与靴子完全同档",
        "note": "与靴子共用同一条原文 Boots 0.10（同名词），三档完全相同；但 CSV 温区不同"
                "（雪地靴 -35~5、靴子 -25~20），建议在 garment_categories.csv 中区分两者默认值"
                "（本脚本不改动默认值）。",
    },
]


# ==================================================================
# 工具
# ==================================================================
def norm(text: str) -> str:
    """归一化：只保留小写字母与数字。

    这样 PDF 抽取时插进词中的空格（`Si ngle-brea sted`、`Slee veless`、
    `Long- sleeve`）不再需要逐个打补丁——它们归一化后自动等价。
    """
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def r2(value: float) -> float:
    """四舍五入到 0.01（clo 表的惯例精度），半值进位，避免 Python 银行家舍入。"""
    return math.floor(value * 100 + 0.5 + 1e-9) / 100


def fmt_ratio(value: float) -> str:
    """倍率显示：最多 4 位小数并去掉多余的 0（1.30 / 1.6 / 1.3333）。

    显示精度必须够——读者要能照着出处里的算式手算复现每一格。
    """
    return f"{value:.4f}".rstrip("0").rstrip(".")


def pad(text: str, width: int) -> str:
    """按显示宽度补空格（中日韩字符算 2 列），保证报告列对齐。"""
    shown = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - shown)


# ==================================================================
# 解析与断言
# ==================================================================
def locate_table(lines: list[str]) -> tuple[int, int]:
    """按内容定位表 B2，返回 (表头行号, 结尾脚注行号)，均为 0 起索引。"""
    start = end = None
    for i, line in enumerate(lines):
        if start is None and "Garment Description" in line and "clo)" in line:
            start = i
            continue
        if start is not None and line.strip().startswith("a Data are from"):
            end = i
            break
    if start is None or end is None:
        raise SystemExit("未能在原文中定位表 B2（缺少表头行或结尾脚注行）")
    return start, end


def parse_table_b2(lines: list[str], start: int, end: int) -> list[tuple[str, float, int]]:
    """解析表 B2，返回 [(描述, clo, 原文行号), ...]。"""
    rows: list[tuple[str, float, int]] = []
    for i in range(start + 1, end):
        raw = lines[i]
        for header in GROUP_HEADERS:
            raw = raw.replace(header, " ")
        for desc, value in ENTRY_RE.findall(raw):
            desc = re.sub(r"\s+", " ", desc).strip(" ,.")
            if len(norm(desc)) < 3:
                continue
            rows.append((desc, float(value), i + 1))
    return rows


def verify_against_transcription(parsed: list[tuple[str, float, int]]) -> list[str]:
    """把解析结果与人工转录清单逐条比对，返回差异列表（空表示一致）。"""
    diffs: list[str] = []
    if len(parsed) != len(EXPECTED_B2):
        diffs.append(f"条数不符：解析 {len(parsed)} 条，转录 {len(EXPECTED_B2)} 条")
    for idx, ((desc, value, lineno), (exp_desc, exp_value)) in enumerate(
        zip(parsed, EXPECTED_B2), start=1
    ):
        if norm(desc) != norm(exp_desc):
            diffs.append(f"第 {idx} 条描述不符：原文「{desc}」(行 {lineno}) vs 转录「{exp_desc}」")
        if abs(value - exp_value) > 1e-9:
            diffs.append(f"第 {idx} 条数值不符：{desc} = {value} vs 转录 {exp_value}")
    return diffs


def sync_csv_columns(cat_path: Path, rows: list[dict], cats: list[dict]) -> int:
    """
    把算出的档位写回服装类别表的 clo_thin / clo_thick 两列。

    应用侧（app/services/clo_tiers.py）读的就是这两列，故必须与计算结果一致。
    写回是**显式动作**（--sync-csv），默认只对账不改数据文件——
    避免脚本一跑就把源数据改了、而人还不知道。

    保留原文件的编码与行尾（无 BOM、LF），列若不存在则插在 clo 之后。
    """
    raw = cat_path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if has_bom else raw
    eol = "\r\n" if body.count(b"\r\n") > body.count(b"\n") / 2 else "\n"

    with cat_path.open(encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    fields = list(table[0].keys())
    for col in ("clo_thin", "clo_thick"):
        if col not in fields:
            fields.insert(fields.index("clo") + 1, col)

    want = {(r["layer"], r["类别"]): (r["_thin"], r["_thick"]) for r in rows}
    fixed = 0
    for row in table:
        key = (row.get("layer", "").strip(), row.get("name", "").strip())
        thin, thick = want.get(key, (None, None))
        if thin is None:
            continue
        new = (f"{thin:.2f}", f"{thick:.2f}")
        if (row.get("clo_thin"), row.get("clo_thick")) != new:
            fixed += 1
        row["clo_thin"], row["clo_thick"] = new

    with cat_path.open("w", encoding="utf-8-sig" if has_bom else "utf-8",
                       newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator=eol,
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(table)
    return fixed


def build_index(parsed: list[tuple[str, float, int]]) -> dict[str, float]:
    """归一化键 → clo。族内条目都按归一化键回表定位。"""
    value_of: dict[str, float] = {}
    for desc, value, _ in parsed:
        value_of.setdefault(norm(desc), value)
    return value_of


def thin_thick_ratios(parsed: list[tuple[str, float, int]]) -> tuple[list[tuple[str, float, float, float]], float]:
    """校验表内 9 组薄厚对，返回 [(族名, thin, thick, 比值), ...] 与比值中位数（仅用于显示，不参与外推）。

    每组都回表校验 (归一化描述, 取值) 确实存在，避免转录与原文脱节。
    """
    present = {(norm(desc), round(value, 2)) for desc, value, _ in parsed}
    out: list[tuple[str, float, float, float]] = []
    for label, thin_key, thin, thick_key, thick in THIN_THICK_PAIRS:
        for key, value, side in ((thin_key, thin, "thin"), (thick_key, thick, "thick")):
            if (key, round(value, 2)) not in present:
                raise SystemExit(f"薄厚对回表校验失败：{label} 的 {side} = {value}（键 {key}）")
        if thick <= thin:
            raise SystemExit(f"薄厚对取值反常：{label} thin={thin} thick={thick}")
        out.append((label, thin, thick, thick / thin))
    ratios = sorted(ratio for _, _, _, ratio in out)
    return out, statistics.median(ratios)


# ==================================================================
# 档位计算
# ==================================================================
def compute_tiers(default: float, entries: list[tuple[str, str]], value_of: dict[str, float],
                  k_cap: float, borrowed: bool = False) -> dict:
    """按「原文优先、缺档外推」规则算出三档，并记录每格的出处。

    外推步长 k_cap = √(标准内最宽的一对薄厚比)，理由见 main() 中的推导：
    两侧都靠外推时，跨度是 k_cap²，必须落在标准自己承认过的薄厚差范围内。

    borrowed=True 表示该族并非本类服装（表中没有），取自近似条目；
    此时取自原文的档位标为「原文·借位」，避免与同形条目的原文值混为一谈。
    """
    weights: list[tuple[str, float]] = []  # (显示名, clo)
    for label, key in entries:
        if key not in value_of:
            raise SystemExit(f"族内条目在表 B2 中定位不到：{label}（键 {key}）")
        weights.append((label, value_of[key]))
    weights.sort(key=lambda x: x[1])
    values = sorted({v for _, v in weights})

    # 族内恰有两档时优先用该族自身的薄厚比；但它宽于 k_cap 时按 k_cap 截住——
    # 否则「一族自己的比」会推出比标准最宽薄厚对还宽的档位（例如长裤 1.60）。
    fam_ratio = values[1] / values[0] if len(values) == 2 else None
    if fam_ratio is not None and fam_ratio <= k_cap:
        ratio = fam_ratio
        ratio_src = f"族内薄厚比 {values[1]:.2f}/{values[0]:.2f}"
    else:
        ratio = k_cap
        ratio_src = f"外推上限 {fmt_ratio(k_cap)}（= √标准最宽薄厚比）"

    below = [(label, v) for label, v in weights if v < default - 1e-9]
    above = [(label, v) for label, v in weights if v > default + 1e-9]

    if below:
        label, thin = below[-1]
        thin_kind = "原文·借位" if borrowed else "原文"
        thin_src = f"表B2 {label} = {thin:.2f}" + ("（借位）" if borrowed else "")
    else:
        thin = r2(default / ratio)
        thin_kind = "外推"
        thin_src = f"外推 {default:.2f}÷{fmt_ratio(ratio)}（{ratio_src}）"

    if above:
        label, thick = above[0]
        thick_kind = "原文·借位" if borrowed else "原文"
        thick_src = f"表B2 {label} = {thick:.2f}" + ("（借位）" if borrowed else "")
    else:
        thick = r2(default * ratio)
        thick_kind = "外推"
        thick_src = f"外推 {default:.2f}×{fmt_ratio(ratio)}（{ratio_src}）"

    # 档位精度是 0.01，鞋履这类极小值会四舍五入回默认值（凉鞋 0.02÷1.30→0.02），
    # 于是「选了没变化」。此时退一格/进一格，保证三档严格递增。
    if thin >= default - 1e-9:
        thin = r2(default - 0.01)
    if thick <= default + 1e-9:
        thick = r2(default + 0.01)

    if not (thin < default < thick):
        raise SystemExit(f"档位未严格单调：{thin} / {default} / {thick}（默认值 {default}）")
    return {
        "薄": thin, "默认": default, "厚": thick,
        "薄性质": thin_kind, "厚性质": thick_kind,
        "薄出处": thin_src, "厚出处": thick_src,
        "族内档位": "、".join(f"{label.split('·')[-1].strip()} {v:.2f}" for label, v in weights),
        "k": ratio, "k来源": ratio_src,
    }


# ==================================================================
# 主流程
# ==================================================================
def main() -> int:
    try:  # Windows 控制台默认可能是 cp936，先切 UTF-8，避免符号报错
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    ap = argparse.ArgumentParser(description="抽取并核对 ASHRAE 表 B2 薄/默认/厚三档锚点")
    ap.add_argument("--csv", default=str(CAT_CSV), help="服装类别表（默认 data/garment_categories.csv）")
    ap.add_argument("--out", default=str(OUT_CSV), help="三档对照表输出路径")
    ap.add_argument("--md", default=str(OUT_MD), help="说明文档输出路径（留空则不生成）")
    ap.add_argument("--sync-csv", action="store_true",
                    help="把算出的档位写回 --csv 的 clo_thin/clo_thick 两列"
                         "（默认只对账、不改动数据文件）")
    args = ap.parse_args()

    cat_path, out_path = Path(args.csv), Path(args.out)
    md_path = Path(args.md) if args.md else None
    if not SRC_TXT.exists():
        print(f"找不到 ASHRAE 原文：{SRC_TXT}")
        return 2
    if not cat_path.exists():
        print(f"找不到服装类别表：{cat_path}")
        return 2

    lines = SRC_TXT.read_text(encoding="utf-8", errors="replace").splitlines()
    start, end = locate_table(lines)
    parsed = parse_table_b2(lines, start, end)

    print("=" * 78)
    print("表 B2 解析与转录比对")
    print("=" * 78)
    print(f"  原文      {SRC_TXT.name}")
    print(f"  定位      第 {start + 1} 行（表头）~ 第 {end + 1} 行（结尾脚注）"
          f"，记录位于第 {start + 2}~{end} 行")
    print(f"  解析条目  {len(parsed)} 条")
    diffs = verify_against_transcription(parsed)
    if diffs:
        print(f"  ✗ 与人工转录清单比对不通过（{len(diffs)} 处）：")
        for d in diffs[:20]:
            print(f"      {d}")
        return 2
    print(f"  ✓ 与人工逐字转录的 {len(EXPECTED_B2)} 条清单逐条一致（描述与数值全部吻合）")

    value_of = build_index(parsed)

    # 同名不同值：表内同名条目在不同组里取值不同，是本表的一个特点，值得写进论文
    seen: dict[str, str] = {}
    values_by_key: dict[str, set[float]] = {}
    for desc, value, _ in parsed:
        seen.setdefault(norm(desc), desc)
        values_by_key.setdefault(norm(desc), set()).add(value)
    dup = {k: sorted(v) for k, v in values_by_key.items() if len(v) > 1}
    if dup:
        print("  ! 表内同名不同值条目（归一化后同名，取值不同）：")
        for key, vals in dup.items():
            print(f"      {seen[key]} → {['%.2f' % v for v in vals]}")

    pairs, global_k = thin_thick_ratios(parsed)
    # 外推步长的上限：标准内**最宽**的一对薄厚比开平方。
    #
    # 为什么不是中位数：两侧都靠外推时总跨度是 k²。用中位比 1.44 会得到 2.07 的跨度，
    # 而 ASHRAE 自己最宽的一对只有 1.70（西装背心 0.10→0.17）——
    # 等于我们比标准更敢下结论。改成 √1.70≈1.30 后，两侧外推的跨度恰为 1.70，
    # 不超过标准承认过的薄厚差；有原文档位的一侧仍照用原文，不受影响。
    k_cap = math.sqrt(max(ratio for _, _, _, ratio in pairs))
    print()
    print(f"  外推步长上限 k_cap = √{max(ratio for _, _, _, ratio in pairs):.4f} "
          f"= {fmt_ratio(k_cap)}（标准内最宽薄厚比开平方）")
    print(f"  两侧都外推时跨度 = {k_cap ** 2:.2f}，不超过标准最宽的一对")
    print()
    print(f"  表内 (thin)/(thick) 成对族 {len(pairs)} 组（比值中位数 {global_k:.3f}，仅供参考）")
    print(f"  {'族':<44}{'thin':>7}{'thick':>8}{'比值':>8}")
    print("  " + "-" * 66)
    for label, thin, thick, ratio in pairs:
        print(f"  {pad(label, 44)}{thin:>7.2f}{thick:>8.2f}{ratio:>8.3f}")

    # ---- 逐类计算 ----
    rows: list[dict] = []
    problems: list[str] = []
    cats = list(csv.DictReader(cat_path.open(encoding="utf-8-sig")))
    cats = [c for c in cats if (c.get("name") or "").strip()]
    mapped = {(m["layer"], m["name"]) for m in CATEGORY_MAP}
    for c in cats:
        if (c["layer"], c["name"]) not in mapped:
            problems.append(f"类别表里的 {c['layer']}/{c['name']} 没有档位定义")
    for m in CATEGORY_MAP:
        if not any(c["layer"] == m["layer"] and c["name"] == m["name"] for c in cats):
            problems.append(f"档位定义里的 {m['layer']}/{m['name']} 不在类别表中")
    if problems:
        print()
        for p in problems:
            print(f"  ✗ {p}")
        return 2

    for c in cats:
        m = next(m for m in CATEGORY_MAP
                 if m["layer"] == c["layer"] and m["name"] == c["name"])
        default = float(c["clo"])
        tiers = compute_tiers(default, m["entries"], value_of, k_cap,
                              borrowed=bool(m.get("borrowed", False)))
        rows.append({
            "layer": c["layer"],
            "类别": c["name"],
            "默认clo": f"{default:.2f}",
            "薄档clo": f"{tiers['薄']:.2f}",
            "厚档clo": f"{tiers['厚']:.2f}",
            "薄档性质": tiers["薄性质"],
            "厚档性质": tiers["厚性质"],
            "薄档出处": tiers["薄出处"],
            "厚档出处": tiers["厚出处"],
            "clo_source核对": m["audit"],
            "备注": m["note"],
            "_borrowed": bool(m.get("borrowed", False)),
            "_family": m["family"],
            "_default": default,
            "_thin": tiers["薄"],
            "_thick": tiers["厚"],
        })

    # ---- 报告：三档对照表 ----
    print()
    print("=" * 78)
    print(f"26 类「薄 / 默认 / 厚」三档对照表（默认值取自 {cat_path.name}）")
    print("=" * 78)
    print(f"  {pad('层', 10)}{pad('类别', 18)}{'默认':>6}{'薄':>7}{'厚':>7}   "
          f"{pad('薄档性质', 10)}{pad('厚档性质', 10)}")
    print("  " + "-" * 74)
    for r in rows:
        print(f"  {pad(r['layer'], 10)}{pad(r['类别'], 18)}{r['默认clo']:>6}"
              f"{r['薄档clo']:>7}{r['厚档clo']:>7}   "
              f"{pad(r['薄档性质'], 10)}{pad(r['厚档性质'], 10)}")

    print()
    print("  逐类出处：")
    for r in rows:
        print(f"    {r['layer']}/{r['类别']}")
        print(f"      族      {r['_family']}")
        print(f"      薄      {r['薄档出处']}")
        print(f"      厚      {r['厚档出处']}")
        print(f"      核对    {r['clo_source核对']}")

    # ---- 质量控制 ----
    thin_src = sum(1 for r in rows if r["薄档性质"].startswith("原文"))
    thick_src = sum(1 for r in rows if r["厚档性质"].startswith("原文"))
    both_src = sum(1 for r in rows
                   if r["薄档性质"].startswith("原文") and r["厚档性质"].startswith("原文"))
    borrow_cells = sum(1 for r in rows for k in ("薄档性质", "厚档性质") if r[k] == "原文·借位")

    print()
    print("=" * 78)
    print("质量控制")
    print("=" * 78)
    print(f"  档位取自原文   薄 {thin_src}/26 格，厚 {thick_src}/26 格，两档皆原文 {both_src} 类")
    print(f"  其中属借位     {borrow_cells} 格（表内没有该服装，取自近似条目，标为「原文·借位」）")
    print(f"  另有外推       薄 {26 - thin_src} 格，厚 {26 - thick_src} 格"
          f"（规则与倍率见每行的「外推 …」出处）")
    borrowed = [r["类别"] for r in rows if r["_borrowed"]]
    print(f"  借位类别       {len(borrowed)} 类（档位族不是本类服装）："
          f"{'、'.join(borrowed) or '无'}")

    bad_mono = [r for r in rows if not (r["_thin"] < r["_default"] < r["_thick"])]
    # 区间检查的对象是「默认值」——这正是 scripts/validate_garments.py 里那套区间的本意。
    # 档位本就该突破默认档的上限（「厚一些」要能表示比默认更厚的衣服），故只作提示。
    bad_default = [r for r in rows
                   if not (LAYER_CLO_RANGE[r["layer"]][0] <= r["_default"]
                           <= LAYER_CLO_RANGE[r["layer"]][1])]
    tier_out = [(r, side, v)
                for r in rows
                for side, v in (("薄", r["_thin"]), ("厚", r["_thick"]))
                if not (LAYER_CLO_RANGE[r["layer"]][0] <= v <= LAYER_CLO_RANGE[r["layer"]][1])]
    print(f"  {'✓' if not bad_mono else '✗'} 三档严格单调（薄 < 默认 < 厚）："
          f"{26 - len(bad_mono)}/26 通过")
    for r in bad_mono:
        print(f"      {r['layer']}/{r['类别']}：{r['薄档clo']} / {r['默认clo']} / {r['厚档clo']}")
    print(f"  {'✓' if not bad_default else '✗'} 默认值落在该层常识区间内："
          f"{26 - len(bad_default)}/26 通过")
    for r in bad_default:
        lo, hi = LAYER_CLO_RANGE[r["layer"]]
        print(f"      {r['layer']}/{r['类别']}：默认 {r['默认clo']} 超出 [{lo}, {hi}]")
    for r, side, value in tier_out:
        lo, hi = LAYER_CLO_RANGE[r["layer"]]
        print(f"      ○ {r['layer']}/{r['类别']} {side}档 {value:.2f} 超出该层默认值区间 "
              f"[{lo}, {hi}]——档位突破默认档上限属正常，可对照表内同类最厚档说明")

    max_single = max(v for _, v, _ in parsed)
    over_table = [r for r in rows if r["_thick"] > max_single or r["_thin"] > max_single]
    print(f"  表内单件最高档 {max_single:.2f}（Long-sleeve long wrap robe）")
    for r in over_table:
        print(f"      ○ {r['layer']}/{r['类别']} 厚档 {r['厚档clo']} 超过表内单件最高值，属外推")

    print()
    print("  同层内三档展开后的越界提示（正常现象，说明「厚一些」本就要突破默认档上限）：")
    for layer in ("inner", "mid", "outer", "bottom", "footwear"):
        group = [r for r in rows if r["layer"] == layer]
        if not group:
            continue
        max_def = max(r["_default"] for r in group)
        min_def = min(r["_default"] for r in group)
        hi = [r["类别"] for r in group if r["_thick"] > max_def + 1e-9]
        lo = [r["类别"] for r in group if r["_thin"] < min_def - 1e-9]
        bits = []
        if hi:
            bits.append(f"厚档高于本层最高默认 {max_def:.2f}：{'、'.join(hi)}")
        if lo:
            bits.append(f"薄档低于本层最低默认 {min_def:.2f}：{'、'.join(lo)}")
        print(f"    {pad(layer, 10)}{'；'.join(bits) if bits else '（无）'}")

    # ---- 与 data/garment_categories.csv 的档位列对账 ----
    # 应用侧（衣柜界面的「薄/差不多/厚」）读的是 CSV 里的 clo_thin / clo_thick
    # 两列，见 app/services/clo_tiers.py。这里做一次对账，
    # 防止出现「本脚本重算过档位、应用读到的却还是旧值」这种静默不一致。
    drift: list[str] = []
    for c, r in zip(cats, rows):
        thin = (c.get("clo_thin") or "").strip()
        thick = (c.get("clo_thick") or "").strip()
        if not thin or not thick:
            drift.append(f"{r['layer']}/{r['类别']}：CSV 缺少 clo_thin / clo_thick")
            continue
        if abs(float(thin) - r["_thin"]) > 1e-9 or abs(float(thick) - r["_thick"]) > 1e-9:
            drift.append(
                f"{r['layer']}/{r['类别']}：CSV 档位 {thin}/{thick} ≠ 计算值 "
                f"{r['_thin']:.2f}/{r['_thick']:.2f}"
            )
    print()
    if drift:
        print(f"  {'!' if args.sync_csv else '✗'} 与 {cat_path.name} 的档位列不一致（{len(drift)} 处）：")
        for d in drift:
            print(f"      {d}")
        if args.sync_csv:
            fixed = sync_csv_columns(cat_path, rows, cats)
            print(f"  ✓ 已按 --sync-csv 写回 {fixed} 行档位；应用侧读的就是这两列")
        else:
            print("    应用侧读的是 CSV 的 clo_thin/clo_thick。确认无误后加 --sync-csv 写回。")
            return 2
    else:
        print(f"  ✓ {cat_path.name} 的 clo_thin / clo_thick 与计算结果逐行一致")

    # ---- 产出 CSV ----
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["layer", "类别", "默认clo", "薄档clo", "厚档clo", "薄档性质", "厚档性质",
                  "薄档出处", "厚档出处", "clo_source核对", "备注"]
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print()
    print(f"产出：{out_path}")

    # ---- 产出说明文档 ----
    if md_path is not None:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(rows, pairs, parsed, start, end),
                           encoding="utf-8")
        print(f"产出：{md_path}")

    return 1 if (bad_mono or bad_default) else 0


def render_markdown(rows, pairs, parsed, start, end) -> str:
    """生成说明文档：规则 + 表内薄厚对 + 26 类对照表 + 核对发现。"""
    span_label, span_max = max(((lbl, r) for lbl, _, _, r in pairs), key=lambda x: x[1])
    k_cap = math.sqrt(span_max)
    thin_src = sum(1 for r in rows if r["薄档性质"].startswith("原文"))
    thick_src = sum(1 for r in rows if r["厚档性质"].startswith("原文"))
    both = [r["类别"] for r in rows
            if r["薄档性质"].startswith("原文") and r["厚档性质"].startswith("原文")]
    borrow_cells = sum(1 for r in rows for k in ("薄档性质", "厚档性质") if r[k] == "原文·借位")
    max_single = max(v for _, v, _ in parsed)

    out: list[str] = []
    out.append("# 服装热阻「薄 / 默认 / 厚」三档锚点说明\n")
    out.append("> 本文件由 `scripts/analyze_ashrae_tiers.py` 自动生成，请勿手工编辑；")
    out.append("> 重新运行该脚本即可与数据同步。\n")
    out.append("## 一、档位从哪里来\n")
    out.append("用户在录入衣物时用「薄一些 / 差不多 / 厚一些」三档代替直接填 clo。"
               "三档锚点不自行拟定系数，而是**优先取 ANSI/ASHRAE 55-2010 附录 h 表 B2 原文**，"
               "表内没有对应档位时才外推。规则如下：\n")
    out.append("```")
    out.append("W    = 该类别在表 B2 同族（同组、同服装名词）中的全部原文档位")
    out.append("薄档 = max{ w ∈ W | w < 默认 }，不存在时 默认 ÷ k")
    out.append("厚档 = min{ w ∈ W | w > 默认 }，不存在时 默认 × k")
    out.append("")
    out.append("k：能取到原文档位的一侧照用原文；需要外推时，"
               "k 取 min(族内薄厚比, k_cap)，")
    out.append("   k_cap = √(标准内最宽的一对薄厚比) = %.4f" % k_cap)
    out.append("```\n")
    out.append("**为什么 k 要有上限。** 两侧都靠外推时，薄到厚的总跨度是 k²。"
               "若用表内比值的中位数 1.44，跨度就是 2.07，"
               "而 ASHRAE 自己承认过的最宽薄厚差只有 %.2f"
               "（%s）——那等于我们比标准更敢下结论。"
               "改用 k_cap 后两侧外推的跨度恰为 %.2f，不超过标准本身；"
               "有原文档位的一侧完全不受影响。\n"
               % (span_max, span_label, k_cap ** 2))
    out.append("表 B2 的脚注 b 给出了薄厚的定义，档位不是自造概念：\n")
    out.append("> “Thin” refers to garments made of lightweight, thin fabrics often worn in the")
    out.append("> summer; “thick” refers to garments made of heavyweight, thick fabrics often")
    out.append("> worn in the winter.\n")
    out.append("应用侧（衣柜界面的「薄一些 / 差不多 / 厚一些」）读的是 "
               "`data/garment_categories.csv` 的 `clo_thin` / `clo_thick` 两列，"
               "见 `app/services/clo_tiers.py`。本脚本每次运行都会把计算结果与这两列对账，"
               "不一致即报错退出——避免出现「实验产物更新了、应用读到的还是旧档位」。\n")
    out.append("档位分两层使用：\n")
    out.append("1. **绝对锚点（标准层）**：上表 26 类的薄 / 默认 / 厚固定值。")
    out.append("2. **相对分档（用户层）**：录入时由用户指定「跟衣柜里哪一件比」，"
               "以那件为「差不多」基准，薄 / 厚两侧按该类自身的档位比换算——"
               "**基准来自用户自己的衣服，步长来自标准**。"
               "没有同类衣物可比时退回第 1 层，与只按标准的方案完全一致。")
    out.append("")
    out.append("之所以要第 2 层：让用户判断「这件比我那件厚一点」，"
               "比让他凭空说出「0.几 clo」可靠得多。\n")
    out.append("## 二、表 B2 内成对标注的薄厚族\n")
    out.append("| 族 | (thin) | (thick) | 比值 |")
    out.append("|---|---:|---:|---:|")
    for label, thin, thick, ratio in pairs:
        out.append(f"| {label} | {thin:.2f} | {thick:.2f} | {ratio:.3f} |")
    out.append("")
    out.append(f"最宽的一对是 **{span_label}**（{span_max:.2f}），"
               f"外推步长上限即 k_cap = √{span_max:.2f} = {fmt_ratio(k_cap)}。"
               f"族内只有一档、或多于两档时，没有单一薄厚比可用，直接用 k_cap。\n")
    out.append("## 三、26 类三档对照表\n")
    out.append("| 层 | 类别 | 薄 | 默认 | 厚 | 薄档出处 | 厚档出处 | clo_source 核对 |")
    out.append("|---|---|---:|---:|---:|---|---|---|")
    for r in rows:
        out.append(f"| {r['layer']} | {r['类别']} | {r['薄档clo']} | {r['默认clo']} | "
                   f"{r['厚档clo']} | {r['薄档出处']} | {r['厚档出处']} | {r['clo_source核对']} |")
    out.append("")
    out.append(f"其中档位取自原文的：薄档 {thin_src}/26 格、厚档 {thick_src}/26 格"
               f"（含标为「原文·借位」的 {borrow_cells} 格，即表内没有该服装、取自近似条目）；"
               f"两档都取到原文值的 {len(both)} 类（{'、'.join(both)}）。"
               "其余格子按上表规则外推，逐格在「薄档出处 / 厚档出处」列标明倍率与依据。\n")
    out.append("## 四、逐类备注\n")
    for r in rows:
        out.append(f"- **{r['layer']} / {r['类别']}**：{r['备注']}")
    out.append("")
    out.append("## 五、核对发现\n")
    out.append("1. **上一版脚本漏了整条记录。** 表 B2 的末行 `Coveralls 0.49` 在原文第 210 行，"
               "而旧脚本取 `lines[177:209]`（即 178~209 行）把它切掉了；"
               f"本版按内容定位，解析出 {len(parsed)} 条（原文第 {start + 2}~{end} 行），"
               f"并与人工逐字转录的清单逐条比对通过。")
    out.append("2. **表内同名不同值。** `Sleeveless vest (thin)/(thick)` 在 Sweaters 组是 "
               "0.13/0.22，在 Suit Jackets and Vests 组是 0.10/0.17（后者脚注说明为有衬里的背心）。"
               "按名词做模糊匹配会把两族混在一起，必须按「组 + 名词」区分。")
    out.append("3. **26 类中有相当一部分在表 B2 里没有同族薄厚对。** "
               "表中成对的仅 9 族，且集中在裙装、毛衣、西装外套；"
               "T 恤、卫衣、运动裤、鞋履等全表只有单档，故这些类别的薄厚档只能外推，"
               "论文中应如实标注为外推而非原文。")
    borrowed_names = "、".join(r["类别"] for r in rows if r["_borrowed"])
    out.append(f"4. **外层的 7 个类别全部借位在 ASHRAE 的西装外套族上，中层抓绒衣借位在毛衣族（共 {len(borrowed_names.split('、'))} 类）。** "
               f"{borrowed_names}。表 B2 只有内衣、鞋履、衬衫、下装、裙装、毛衣、"
               "西装外套与马甲、睡衣长袍八组，没有休闲夹克、牛仔外套、风衣、冲锋衣、棉服、羽绒服、大衣；"
               "本系统外层因此全部借用西装外套族（Single/Double-breasted 0.36/0.42/0.44/0.48）。"
               "这些格子在「薄档性质 / 厚档性质」列标为**原文·借位**，"
               "论文中须与「原文」区分陈述；数值相近者尚可接受，棉服/羽绒服的填充结构差得最远。")
    out.append("5. **加绒裤与雪地靴的问题在数据表而非档位表。** 加绒裤默认 0.30 借用 Overalls"
               "（背带工装裤，含胸背覆面），形状不同；雪地靴与靴子 clo 相同（0.10）却给了不同温区"
               "（-35~5 vs -25~20），三档展开后也完全相同。建议在 `data/garment_categories.csv` 中"
               "复核这两行取值，本脚本不改动默认值。")
    over = [r for r in rows if r["_thick"] > max_single]
    if over:
        r0 = over[0]
        out.append(f"6. **最激进的一格外推是{r0['类别']}厚档。** 默认 {r0['默认clo']} 已超出"
                   f"表内外套最高档 0.48，外推得 {r0['厚档clo']}，"
                   f"超过表内单件最高值 {max_single:.2f}（Long-sleeve long wrap robe），"
                   "须与羽绒服热阻文献取值一并说明。")
    thickest = max(rows, key=lambda r: r["_thick"])
    out.append(f"7. **三档展开后同层内会出现“越界”。** 最厚的一格是"
               f"{thickest['layer']}/{thickest['类别']}的厚档 {thickest['厚档clo']}，"
               "已高于部分外层类别的默认值。"
               "这类跨类别逆序在物理上未必错（粗针织毛衣确实可能比薄棉服更暖），"
               "但说明**档位不宜与类别默认值混在同一排序里比较**，"
               "程序在做组合搜索时按具体数值相加即可，不需要额外约束。")
    out.append("8. **`data/garment_categories.csv` 里有两处措辞不准。** 薄夹克、牛仔外套的 clo_source 写作"
               "「内插（薄于表中最薄外套 single-breasted thin 0.36）」，但 0.30 是低于表内最低外套值"
               "的外推，不是两个原文值之间的内插；建议改述为「低于表内最薄外套 0.36，按文献外推」。"
               "同理，运动鞋 0.04 是在 Shoes 0.02 之上的上取，也非表内值。")
    out.append("9. **无袖背心的族需要作者确认。** 表内四个 `Sleeveless vest` 条目（Sweaters 组 0.13/0.22、"
               "Suit Jackets 组 0.10/0.17，后者脚注 d 注明为有衬里背心）名词与「背心」相同，"
               "但属于穿在衬衫外的针织/西装背心，与本系统内层打底的无袖背心不同层。"
               "本表按 CSV 的 clo_source 取无袖衬衫 0.12，故三档为 0.08/0.12/0.17（两档外推）；"
               "若作者认为该类别指的是背心，改用西装背心族可得 0.10/0.12/0.17，两档均取自原文。")
    out.append("")
    out.append("## 六、复现\n")
    out.append("```bash")
    out.append("python scripts/analyze_ashrae_tiers.py")
    out.append("```")
    out.append("")
    out.append("脚本会先做一件事：把解析出的表 B2 与代码中人工逐字转录的 55 条清单逐条比对，"
               "任何一条描述或数值不符即报错退出。因此「表解析对了没有」不依赖人工检查。")
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    raise SystemExit(main())
