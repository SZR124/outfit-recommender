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

### 测试

```bash
# 页面与流程冒烟测试（50 项）
python tests/smoke_test.py

# 个性化校准机制单元测试（18 项）
python tests/test_calibrator.py
```

---

## 四之二、部署到公网

### ⚠️ 部署前必读：三个容易翻车的地方

**1. 模型文件不会被 `git clone` 带下来**

`models/bias_correction.pkl`（18.1 MB）在 `.gitignore` 中。而机器学习层
**模型缺失时不报错**，只静默降级为纯 PMV 基线——服务看着一切正常，
推荐结果却和你在本机看到的不是一回事。必须单独上传：

```bash
scp models/bias_correction.pkl user@your-server:/path/to/outfit-recommender/models/
```

**2. 浏览器定位必须 HTTPS**

`app/static/js/location.js` 会检查 `window.isSecureContext`，非 HTTPS
（且非 localhost）下浏览器直接禁用定位，按钮失效。所以「裸 IP + 端口」
这种最省事的部署方式会废掉这个功能，需要配好证书。

**3. 不能直接用 `python run.py` 对外服务**

那是 Flask 自带的开发服务器，单线程、无并发保护、会暴露调试信息。
公网必须用生产级 WSGI 服务器（下方 `wsgi.py`）。

### 模型加载开销（决定服务器配置）

实测数据，供选型参考：

| 指标 | 数值 |
|---|---|
| 模型文件大小 | 18.1 MB |
| 冷启动加载耗时 | 约 11 秒（含 sklearn 导入） |
| 加载后内存驻留 | 约 198 MB |

因此 `wsgi.py` 在模块导入时就**主动预热模型**——否则第一个访问的人
要白等 11 秒。

**`--preload` 到底省多少内存（实测）**：

| 启动方式 | 容器内存占用 | 模型加载次数 |
|---|---|---|
| `gunicorn --preload` | **310 MiB** | 1 次（主进程加载后 fork 共享） |
| `gunicorn`（不带该参数） | **540 MiB** | 2 次（每个 worker 各加载一份） |

2 个 worker 时相差 230 MB，worker 越多差距越大。原理是主进程先加载模型，
fork 出的 worker 通过写时复制共享同一份物理内存，
因此**内存占用基本不随 worker 数量增长**。

**配置建议**：2 核 2G 足够（实测容器稳态约 310 MiB）。

### ⚠️ scikit-learn 版本必须与训练模型时一致

`models/bias_correction.pkl` 是用 pickle 序列化的，由 scikit-learn **1.6.1**
训练。若运行环境的 sklearn 版本不同，加载时会抛
`InconsistentVersionWarning`，官方明确提示「可能导致代码失效或结果错误」。

实测 1.6.1 与 1.9.1 在本项目 24 组工况下输出完全一致，暂无实际影响，
但 pickle 格式不保证向前兼容（将来若装到 2.x 后果不可预期），
因此 `requirements.txt` 中已锁定 `scikit-learn==1.6.1`。

`scripts/check_deploy.py` 会自动检测这一项，版本不符时直接报错。
**若要升级 sklearn，必须同时重新运行 `scripts/train_correction_model.py`。**

### 方式一：Docker（推荐）

```bash
# 构建（构建阶段会自动跑一次部署自检，模型缺失会直接构建失败）
docker build -t outfit-recommender .

# 运行
docker run -d --name outfit \
  -p 5000:5000 \
  -e SECRET_KEY="$(python -c 'import secrets;print(secrets.token_hex(32))')" \
  -v outfit-data:/app/data \
  outfit-recommender
```

数据卷挂在 `/app/data`，使 SQLite 数据库与用户反馈在重建镜像后仍保留。
镜像内**不含 `.env`**（已在 `.dockerignore` 排除），密钥一律运行时注入。

### 方式二：直接跑在服务器上

```bash
pip install -r requirements.txt

# Linux / macOS
gunicorn --preload --workers 2 --bind 0.0.0.0:5000 \
         --timeout 60 --access-logfile - wsgi:app

# Windows（gunicorn 不支持 Windows）
waitress-serve --host=0.0.0.0 --port=5000 --threads=4 wsgi:app
```

`wsgi.py` 与 `run.py` 的分工：前者供生产服务器导入，后者仅限本机调试。

### 方式三：内网穿透（零成本做演示）

不改代码，把本地服务映射到公网并自动获得 HTTPS：

```bash
# 先在本机把服务跑起来（HOST 保持 127.0.0.1）
python run.py

# 另一个终端
cloudflared tunnel --url http://127.0.0.1:5000
```

会自动分配一个 `https://xxx.trycloudflare.com` 地址，定位功能可正常使用。
缺点是本机必须一直开机，且免费版的随机域名重启后会变。

### 上线前后都要跑一遍的自检

```bash
# 完整检查（部署后运行）：文件、模型加载与推理、数据库、目录权限、
# SECRET_KEY 安全性、气象接口连通性
python scripts/check_deploy.py

# 仅本地检查（镜像构建阶段用，跳过外网与密钥检查）
python scripts/check_deploy.py --local-only
```

**这个脚本存在的唯一理由就是防上面第 1 条那个坑**：模型缺失时系统
不报错，等人发现往往已经是在答辩现场了。让它做硬性拦截。

### 健康检查端点

部署后访问 `/healthz`：

```json
{
  "status": "ok",
  "checks": {
    "database": {"ok": true},
    "ml_model": {"ok": true, "note": "已加载"},
    "garment_csv": {"ok": true}
  }
}
```

服务正常但模型未加载时返回 `status: "degraded"`（HTTP 仍为 200），
便于监控区分「完全不可用」与「可用但结果不对」两种情况。

### 生产环境必改项

| 配置 | 说明 |
|---|---|
| `SECRET_KEY` | 默认值可被用于伪造登录会话，必须换成随机字符串 |
| `APP_ENV` | 设为 `production`（关闭调试信息与自动重载） |
| MySQL | 多实例部署时把 `DATABASE_URL` 换成 MySQL，SQLite 仅适合单机 |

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

数据表配有**校验器**，六项检查覆盖逐类合理性、整套锚点校准、温区覆盖、
层内排序、出处完整性与组合规模：

```bash
python scripts/validate_garments.py
```

> ⚠️ **待办**：当前数值为按各层级常见量级给定的初值，**尚未逐条对照 ISO 9920
> 原文核实**（该标准为付费文献）。一致性已由校验器确认，但精确值须查阅原文后替换。
>
> 校验器同时发现：**PMV 在低温户外会高估着装需求约 1 clo**（11℃ 步行要求 1.80 clo，
> 而实际穿 1.2~1.4 clo 即可）。原因是室内稳态模型套用户外步行风速后对流散热被放大
> 3.5 倍。**这一偏差正是机器学习修正层要学习的目标**，可作为论文中该层必要性的论证依据。
>
> 完整说明、校验方法与定稿步骤见 **[docs/服装热阻数据说明.md](docs/服装热阻数据说明.md)**。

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
- [x] **服装热阻数据表**（依 ASHRAE 55-2010 附录 h 原文定稿，5 个锚点全部通过校验）
- [x] **完整页面界面**（设计系统 + 5 个模板）
- [x] **访客模式**：未登录即可获得基础推荐
- [x] **城市选择与浏览器定位**
- [x] **日期切换**：昨日 / 今日 / 明日分别查看天气与穿搭
- [x] **机器学习偏差修正层**：训练与三组对比实验

### 待完成

- [ ] A/B 实验与满意度分析（需先收集真实用户反馈）
- [ ] 单元测试

---

## 七之四、机器学习偏差修正层

### 要解决的问题

PMV 给出的是**理论最优着装热阻**，但它与真实人群的实际着装存在**系统性偏差**。
本项目通过服装数据校验器已量化出该偏差在低温场景下约 1 clo，
现用真实调研数据训练回归模型来学习并修正它。

### 数据

**ASHRAE Global Thermal Comfort Database II v2.1.0**
（Center for the Built Environment, UC Berkeley）

| 项目 | 数值 |
|---|---|
| 原始记录 | 109,033 条 × 53 列 |
| 可用记录（核心字段齐全 + 物理合理性过滤） | **82,733 条** |
| 关键字段 | 气温、辐射温度、湿度、风速、代谢率、**实际着装热阻 clo**、热感觉投票 |

```bash
python scripts/download_thermal_db.py    # 下载（数据集不入库）
python scripts/explore_thermal_db.py     # 数据探查
python scripts/train_correction_model.py # 训练与实验
```

### 实验一 · 多算法对比

用 9 个特征（气温、辐射温度、湿度、风速、代谢率、室外温度、季节、性别、年龄）
预测实际着装热阻，80/20 划分：

| 模型 | MAE | RMSE | R² |
|---|---|---|---|
| 线性回归（基线） | 0.1750 | 0.2447 | 0.2692 |
| 岭回归 | 0.1750 | 0.2447 | 0.2692 |
| 决策树 | 0.1375 | 0.2009 | 0.5076 |
| **随机森林** | **0.1238** | **0.1812** | **0.5993** |
| XGBoost | 0.1296 | 0.1849 | 0.5828 |
| LightGBM | 0.1303 | 0.1851 | 0.5817 |

### 实验二 · 基线对比（核心结论）

| 方案 | MAE | RMSE | R² |
|---|---|---|---|
| PMV 理论基线 | 0.3557 | 0.4565 | −1.5436 |
| 纯 ML（随机森林） | **0.1238** | 0.1812 | 0.5993 |
| 混合模型（PMV + ML） | 0.1242 | 0.1815 | 0.5981 |

> **纯机器学习相比 PMV 基线，MAE 降低 65.2%。**
>
> PMV 基线的 R² 为 **−1.5436**（负值意味着比直接取均值还差），
> 定量证明了理论模型在真实人群上的失效程度。

### 实验三 · 分层误差分析

| 气温区间 | n | PMV 基线 | 纯 ML | 混合 |
|---|---|---|---|---|
| 5~15℃ | 159 | **1.201** | 0.228 | 0.226 |
| 15~20℃ | 881 | 0.672 | 0.199 | 0.200 |
| 20~25℃ | 8,818 | 0.298 | 0.143 | 0.143 |
| 25~30℃ | 5,155 | 0.333 | 0.088 | 0.088 |
| 30~45℃ | 1,534 | 0.496 | 0.083 | 0.083 |

> PMV 的误差**并非均匀分布**：5~15℃ 区间高达 1.201 clo，而 ML 修正后降至 0.228。
> 偏差具有强烈温度依赖性，这正是机器学习层能够带来增益的根本原因。

产物：`results/exp1_model_comparison.csv`、`exp2_baseline_comparison.csv`、
`exp3_stratified_error.csv`、`models/bias_correction.pkl`

---

## 七之二、访客模式

未登录用户打开首页即可获得一套**基础穿搭推荐**，无需注册。

| | 访客 | 登录用户 |
|---|---|---|
| 推荐依据 | 系统预置衣柜（16 件四季基础款） | 用户自己的衣柜 |
| 个性化修正 | 不启用（δ = 0） | 启用三级分层校准 |
| 反馈入口 | 引导注册 | 完整反馈表单 |
| 结果落库 | 否 | 是 |

实现上，访客与登录用户**走完全相同的推荐链路**（见 `app/services/pipeline.py`），
差异仅在于传入的衣柜数据来源与是否启用个性化。

访客使用轻量虚拟对象（`app/services/guest.py` 中的 `VirtualItem`）替代 ORM 对象，
其实现了与 `WardrobeItem` 完全一致的接口，因此**搭配搜索算法无需为访客模式做任何分支判断**——
算法只依赖接口，不依赖具体类型。

这样设计的原因是：让用户先看到实际可用的推荐结果，再决定是否注册，
比先要求注册更符合使用直觉，也有利于后续收集反馈数据。

---

## 七之三、界面设计：科技神学

设计调性为**科技神学**——理性与神性交织，秩序与神圣感并存。

### 用色

通透蓝紫，避免深色与黑色，色彩纯净：

| 令牌 | 值 | 用途 |
|---|---|---|
| `--th-bg` | `#f6f7fc` | 页面底（通透蓝紫白） |
| `--th-bg-2` | `#eef0fa` | 次级底 |
| `--th-ink` | `#191d3a` | 正文（深蓝紫，非黑） |
| `--th-violet` | `#6a5ae0` | 主色 |
| `--th-blue` | `#3d7ee8` | 辅色 |
| `--th-gold` | `#b8942e` | 神性金，仅作点缀 |

**唯一的深色是正文文字色**，且为蓝紫调（RGB 25/29/58）而非黑或灰。所有背景
均为浅色或半透明白玻璃。

### 几何范式

底图不是装饰线，而是**真实计算**的几何结构，由 `scripts/gen_geometry_svg.py` 生成：

- **斐波那契对数螺旋** `r = a·φ^(2θ/π)`（φ 为黄金比），每转 90° 半径放大 φ 倍
- **同心圆**：半径取斐波那契数列，相邻两数之比趋近黄金比
- **内接正三角形**及其倒置三角，构成经典神圣几何六芒结构
- **正弦函数曲线**：振幅取自同心圆半径
- **极坐标辐射线**（每 15°）与**坐标轴刻度**，工程制图辅助线

生成命令：

```bash
python scripts/gen_geometry_svg.py
```

### 通透感与排版

- **半透明玻璃面板**（`backdrop-filter: blur`）——几何底图从面板背后透出，
  这是「通透」的核心来源，全站 12 处
- **三处柔光叠加**（紫 / 蓝 / 青径向渐变），制造空间纵深而非平面感
- **中文标题用衬线体**（思源宋体 / Songti / Georgia 栈），这是「艺术博物馆」
  气质的分水岭；正文与数据分别用无衬线与等宽
- **金色仅用于神性点缀**：顶栏发丝线、分节标题收尾线、关键读数标记、配件标签

### 资源

```
app/static/css/ak-base.css    arknights-ui-style 基础层（噪点、几何工具类）
app/static/css/ak-theme.css   本主题令牌
app/static/css/app.css        项目组件层
app/static/img/geometry.svg   几何底图（脚本生成）
```

样式完全自包含，**不依赖任何 CSS 框架 CDN**，断网也能正常显示。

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
