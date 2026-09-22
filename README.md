# 智能着装推荐系统

> 基于热舒适模型与用户衣柜个性化校准的着装推荐系统
>
> REDACTED

---

## 一、项目简介

本项目面向"每天穿什么"这一高频生活决策，研究与实现一套**可解释、可个性化**的着装推荐系统。

与市面上常见的天气类应用不同，本系统的推荐结果不是经验规则的产物，而是建立在**国际标准的热舒适理论**之上，并通过用户衣柜约束与反馈校准实现个性化适配。

### 与现有方案的差异

| 维度 | 常见天气类应用 | 本系统 |
|---|---|---|
| 推荐依据 | 经验规则，不可解释 | **PMV 热舒适模型**（ISO 7730 / ASHRAE 55） |
| 推荐对象 | 泛化的"建议穿外套" | 从**用户实际衣柜**中选出的具体搭配 |
| 个性化 | 无 / 仅全局开关 | **全局—类别—单品**三级校准 |
| 效果验证 | 无公开验证 | 模型对比实验 + A/B 满意度实验 |
| 本质 | 天气信息的表达优化 | 着装决策的个性化建模 |

---

## 二、技术架构

系统采用四层结构，每一层职责明确、互不冗余：

```
┌─────────────────────────────────────────────────────────────┐
│  ① 理论层：PMV 反解                                          │
│     输入：气温、湿度、风速、活动强度                            │
│     输出：理论最优服装热阻 clo_target                          │
│     依据：ISO 7730 人体热平衡方程（已与 pythermalcomfort 交叉验证）│
└──────────────────────────┬──────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  ② 搜索层：衣柜组合枚举                                       │
│     在用户衣柜中穷举所有可行搭配（精确枚举，非启发式）             │
│     两级约束：硬约束过滤（物理可行） + 软约束打分（选最优）        │
│     兜底机制：约束分级放宽，保证任何衣柜条件下都有解              │
└──────────────────────────┬──────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  ③ 修正层：机器学习偏差修正                                   │
│     学习「理论基线」与「真实人群舒适着装」之间的系统性偏差         │
│     理论模型是理想化的人体模型，真实人群受季节适应、              │
│     穿衣习惯影响，这些偏差正是 ML 层的价值所在                   │
└──────────────────────────┬──────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  ④ 个性化层：多层级反馈校准                                   │
│     全局级 → 类别级 → 单品级，数据不足时自动回退                 │
│     信用分配遵循真实着装行为：冷了先加外套，而非换内衣             │
└─────────────────────────────────────────────────────────────┘
```

---

## 三、目录结构

```
outfit-recommender/
├── config.py                    # 配置（数据库、气象接口、推荐参数）
├── run.py                       # 启动入口
├── requirements.txt             # 依赖清单
├── .env.example                 # 环境变量模板
│
├── app/
│   ├── __init__.py              # Flask 应用工厂
│   ├── db.py                    # SQLAlchemy 引擎与会话管理
│   ├── models.py                # ORM 模型（7 张表）
│   ├── routes/                  # 路由层（蓝图）
│   │   ├── auth.py              #   用户认证
│   │   ├── main.py              #   首页
│   │   ├── wardrobe.py          #   衣柜管理
│   │   └── recommend.py         #   推荐与反馈
│   ├── services/                # 服务层（核心算法）
│   │   ├── thermal.py           #   ★ PMV 计算与最优热阻反解
│   │   ├── matcher.py           #   ★ 衣柜组合枚举搜索
│   │   ├── calibrator.py        #   ★ 三级反馈校准
│   │   ├── weather.py           #   Open-Meteo 气象接口
│   │   └── accessories.py       #   配件提示（规则触发）
│   ├── templates/               # Jinja2 页面模板
│   └── static/                  # 静态资源
│
├── data/
│   └── garment_categories.csv   # 服装类别热阻字典（26 类）
├── scripts/
│   └── init_db.py               # 数据库初始化与数据灌入
├── docs/                        # 设计与实验文档
├── models/                      # 训练好的模型权重
└── tests/                       # 测试
```

---

## 四、环境要求与快速开始

### 环境要求

- Python 3.10 及以上（本项目在 **Python 3.13.5** 上验证通过）
- 操作系统：Windows / Linux / macOS 均可
- 数据库：开发环境默认使用 **SQLite**，无需安装；生产环境可切换 MySQL

### 安装

```bash
cd outfit-recommender

# 安装依赖
pip install -r requirements.txt

# 复制环境变量模板
copy .env.example .env      # Windows
# cp .env.example .env      # Linux / macOS
```

### 初始化数据库

```bash
# 建表 + 灌入 26 类服装热阻字典
python scripts/init_db.py

# 可选：同时创建演示用户（demo / demo123）与一套基础衣柜
python scripts/init_db.py --demo
```

### 运行

```bash
python run.py
```

浏览器访问 `http://127.0.0.1:5000`

### 核心算法自检

```bash
# PMV 引擎自检 + 与 pythermalcomfort 交叉验证
python app/services/thermal.py

# 气象接口连通性测试
python app/services/weather.py

# 配件提示规则自检
python app/services/accessories.py
```

---

## 五、核心设计说明

以下四个设计决策直接决定了系统的正确性，是理解本项目的关键。

### 1. 热阻口径必须一致 ⚠️

PMV 模型中的服装热阻是**全身综合值**，而本系统将热阻口径限定为：

```
主装热阻 ≡ 内层 + 中层 + 外层 + 下装 + 鞋履
```

**围巾、帽子、手套等配件不计入热阻。**

这不是随意简化。若一边用含配件的口径求解目标值、一边用不含配件的口径计算搭配热阻，会产生约 0.10~0.15 clo 的系统性缺口，导致冬天**永远推荐偏薄**，且症状隐蔽、难以排查。

因此配件作为独立的体感补偿建议输出，不计入热阻计算。

### 2. 温区用于剪枝时必须取宽区间

服装类别的适用温区采用**宽区间、可重叠**策略：

```
❌ 厚羽绒服：0 ~ 10℃     （按"最佳适穿温度"定义 → 会误杀）
✅ 厚羽绒服：-30 ~ 10℃   （按"能否穿"定义   → 只排除物理荒谬）
```

**原因**：若按最佳适穿温度定义，在边界温度下会误杀唯一可行方案。例如 -5℃ 时用户衣柜里最厚的只有薄夹克，若被温区过滤，系统将无解。

职责分离：**温区负责防荒谬，打分负责选最优。**

### 3. 约束分级放宽

当硬约束导致候选集为空时，逐级放宽而非报错：

```
第 1 轮：全部约束（温区 + 防风 + 防水 + 热阻偏差）
   ↓ 无候选
第 2 轮：放宽属性约束
   ↓ 无候选
第 3 轮：放宽温区约束
   ↓ 无候选
第 4 轮：直接取热阻最接近的组合
```

保证系统**永远不会返回失败**。

### 4. 分层回退应对数据稀疏

本项目真实的样本规模约束：

```
20 名用户 × 15 件衣物 = 300 件单品
20 人 × 14 天          = 280 条反馈
→ 平均每件单品不足 1 条反馈
```

若按单品独立估计参数，等于把噪声当信号。因此采用三级参数 + 分层回退：

| 层级 | 作用范围 | 启用门槛 |
|---|---|---|
| 单品级 | 某件具体衣物的热阻偏差 | ≥ 5 条反馈 |
| 类别级 | 某人对某层的整体偏差 | ≥ 10 条反馈 |
| 全局级 | 所有用户的共有偏差 | 始终可用 |

使用时**取样本量满足门槛的最细一级**，样本不足则自动回退。

---

## 六、数据来源

### 气象数据

采用 [Open-Meteo](https://open-meteo.com/) 接口，**免费且无需注册 API Key**：

- 实时预报：`https://api.open-meteo.com/v1/forecast`
- 历史数据：`https://archive-api.open-meteo.com/v1/archive`

历史数据接口用于「情境回忆问卷」：用户回忆某天的穿着感受时，系统自动带出当天的真实气象条件，从而在用户只需一次性填写的低摩擦前提下，获得覆盖完整温度区间的真实样本。

### 服装热阻数据

`data/garment_categories.csv` 中的 clo 值口径遵循 **ISO 9920**，逐行记录 `clo_source` 字段。

> ⚠️ **待办**：当前 CSV 中的数值为按标准量级给定的初值，**需逐条对照 ISO 9920 原文核对后定稿**。核对时还应以典型整套搭配的热阻锚点做整体校验（如"长袖衬衫 + 长裤 + 运动鞋"约 0.55~0.65 clo）。

---

## 七、当前进度

### 已完成

- [x] 项目框架与配置体系
- [x] 数据库模型设计（7 张表）
- [x] **PMV 计算与最优热阻反解**（已与 pythermalcomfort 交叉验证，288 组条件下最大偏差 0.005 PMV）
- [x] 衣柜组合枚举搜索（硬约束 + 软约束 + 分级放宽 + 缺口提示）
- [x] 三级反馈校准与信用分配
- [x] Open-Meteo 气象服务与缓存
- [x] 配件提示规则
- [x] 服装类别热阻字典（26 类）

### 待完成

- [ ] 页面模板（Jinja2）
- [ ] 机器学习偏差修正模型与对比实验
- [ ] 服装热阻表对照 ISO 9920 定稿
- [ ] A/B 实验与满意度分析
- [ ] 单元测试

---

## 八、开发说明

### 关于依赖选择

本项目**未使用** `Flask-SQLAlchemy` 与 `Flask-Login`，而是分别采用原生 SQLAlchemy 与会话式登录。原因是：

1. 依赖更少，环境搭建成本低（本项目在系统 Python 上零额外安装即可运行核心部分）
2. 服务层可脱离 Flask 独立运行，便于离线跑实验脚本与生成训练数据
3. 连接生命周期更可控

### 关于 PMV 的实现

`app/services/thermal.py` 中的 PMV 为**自行实现**，未直接调用第三方库。这样做的原因：

- 避免依赖带来的环境问题
- 算法细节完全可控、可讲解

同时保留了对 `pythermalcomfort` 的**可选交叉验证**：安装该库后，自检脚本会自动跑 288 组条件对比并输出最大偏差，可用于佐证算法正确性。

```bash
pip install pythermalcomfort    # 可选
python app/services/thermal.py  # 自动输出交叉验证结果
```

---

## 九、参考文献

1. Fanger P O. Thermal Comfort: Analysis and Applications in Environmental Engineering[M]. New York: McGraw-Hill, 1970.
2. ISO 7730:2005. Ergonomics of the thermal environment — Analytical determination and interpretation of thermal comfort using calculation of the PMV and PPD indices[S]. Geneva: ISO, 2005.
3. ISO 9920:2007. Ergonomics of the thermal environment — Estimation of thermal insulation and water vapour resistance of a clothing ensemble[S]. Geneva: ISO, 2007.
4. ANSI/ASHRAE Standard 55-2017. Thermal Environmental Conditions for Human Occupancy[S]. Atlanta: ASHRAE, 2017.
5. Földváry Ličina V, Cheung T, Zhang H, et al. Development of the ASHRAE Global Thermal Comfort Database II[J]. Building and Environment, 2018, 142: 502-512.
6. Tartarini F, Schiavon S. pythermalcomfort: A Python package for thermal comfort research[J]. SoftwareX, 2020, 12: 100578.
