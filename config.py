"""
项目配置模块

设计说明：
    采用「基类 + 环境子类」的方式组织配置，通过 APP_ENV 环境变量切换。
    所有敏感配置（密钥、数据库连接串）均从 .env 读取，不硬编码在代码中。
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（config.py 所在目录）
BASE_DIR = Path(__file__).resolve().parent

# 加载 .env（若不存在则静默跳过，使用下方默认值）
load_dotenv(BASE_DIR / ".env")


class BaseConfig:
    """基础配置，所有环境共用。"""

    # ---- Flask ----
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
    JSON_AS_ASCII = False  # 接口返回中文不转义

    # 静态资源缓存时间设为 0，浏览器每次都会重新校验。
    # 目的是开发阶段修改 CSS 后刷新即可生效，无需手动清缓存。
    # 正式部署时可改回较大值以提升加载速度。
    SEND_FILE_MAX_AGE_DEFAULT = 0

    # ---- 前端资源版本号（缓存失效用）----
    # 模板里以 ?v= 形式拼在静态资源 URL 后面，Nginx 对静态资源给了长缓存，
    # 内容是同样的 URL 就会一直用旧的——**改完前端资源必须改这个值**，
    # 否则已经缓存的浏览器（尤其是微信内置浏览器）看不到更新。
    # 约定：改 css/js/字体/图片后，把这里改成"当天日期+序号"（同一天多次改动就加 b、c…）
    # 注意别只写日期：同一天再改一次时值没变，等于没升版本，老访客仍拿旧文件。
    # 2026-10-03：样式整体回退到 07a27bd，只保留新版等高线底图
    # （terrain-atlas.svg）。值要和以前的都不同，否则缓存里的旧 CSS 不会更新。
    # 2026-10-03F：新增 css/mobile.css（移动端适配，见该文件头部注释），
    # base.html 在 ak-layout.css 之后多引了它一行。
    # 2026-10-03G：新增 css/focus.css（搭配卡视觉聚焦/交互反馈/文本可读性），
    # base.html 在链条末尾多引了它一行。
    # 2026-10-03H：focus.css 增补第 3 节（活动状态分段控件：hover 可点反馈 + 描边层级），
    # 活动状态与衣柜分层用同一套 .seg-slide，故选择器限定在 :not(#layerSeg)。
    # 2026-10-03J：ak-activity.js 改为「不刷新文档」切换（fetch + document.write
    # + pushState），活动状态不再整页重载；同时去掉跳转前把内容区滑走那段。
    # 2026-10-03K：ak-activity.js 改为「只换 .th-in 内容、不重建文档」——
    # document.open() 会触发浏览器级加载（标签页转圈），已撤回。
    # 2026-10-03L：ak-activity.js 第三版：只换 .th-in 内容、不重建文档；换后定向重跑脚本并恢复页面状态
    # 2026-10-03M：去掉换内容时的入场动画：它在内容画出去之后才被补上，导致文字卡片闪一下
    # 2026-10-03N：活动状态改为按钮组（对齐 .btn-sm / .btn-primary），撤掉轨道与滑块
    # 2026-10-03P：活动切换：变化部分与插入同帧淡入（盖住 DOM 重建的重绘）；地址改在点击那一刻更新
    # 2026-10-03Q：热阻标尺指针 FLIP：换活动档位时从旧坐标滑到新坐标
    # 2026-10-03R：矮桌面视口（≤818px 高）收间距：让今日搭配整卡进首屏（1280×720 原本被切 99px）
    # 2026-10-03S：搭配卡 hover 的 accent 轻微出现（未选中卡的序号徽标转主色）
    # 2026-10-03T：主栏 6 项天气读数层级扳正：主读数 27→34px、次读数 32→22px、其余 24→20px
    # 2026-10-03U：矮视口收口再收紧 14px：抵消层级改动带来的 +9px，1280×720 仍放得下主卡
    # 2026-10-03V：字阶统一（.unit 收到 12px、读数收回标尺）＋今日搭配主卡左侧主色条
    # 2026-10-03W：字阶收尾：strip-note 22→20（行盒高度不变）、顶栏按钮 14.5→16
    # 2026-10-03X：换内容时脚本改为内联同步执行：消掉『未变换的那一帧』（切换一闪的根因）
    # 2026-10-03Y：预热改为立即执行（页面刚打开就点也能走同步路径）
    # 2026-10-03Z：脚本源码缓存挂到 window 并只预热一次：第 2 次起切换也走同步路径（原实现第二次就退回异步）
    # 2026-10-03Z2：预热改到 DOMContentLoaded 之后：修掉排在后面的两个脚本永远预热不到的问题
    # 2026-10-03Z3：活动状态改成一线框成组的分段控件；去掉 200ms 死时间；动画时长对齐
    # 2026-10-03Z4：活动切换加入 12px 方向感滑入；分段控件补按下回执
    # 2026-10-03Z5：滑入限定桌面档（窄屏 12px 会顶出 6px 溢出）；按下回执补上主题前缀修权重
    # 2026-10-03Z6：按下回执改用 --th-line-2（深色 --th-line 与 --th-veil-2 同值，按下会与 hover 一模一样）
    # 2026-10-03Z7：只给真正变化的子树做入场动画（搭配卡区/热阻链路/结论句），其余保持完全不动
    # 2026-10-03Z8：活动状态控件改用 C 版：无框标签 + 主色下划线（选中靠颜色/形状/字重三重区分）
    # 2026-10-03Z9：主栏分节标题去掉面板底/边框/内距，退回纯标题
    # 2026-10-03ZA：分节标题收紧间距 18/10→8/8 并把分节横线提亮一档（解决'有点空'）
    # 2026-10-03ZB：分节标题改用全宽分隔线（V3）：不加面，用结构撑起分节
    # 2026-10-03ZC：等高线底纹优化：放大到 150%（更疏、露出高程标注）+ 压到 62%
    # 2026-10-03ZD：撤回底纹 CSS 缩放后需要新的 ?v=，否则浏览器仍用缓存里那份带缩放的 CSS
    # 2026-10-03ZE：底图换 14 层（量化表中段 59.9px）＋给图片 URL 补 ?v=
    # 2026-10-03ZF：搭配卡质感：头部分隔线（高度不变）+ 未选中卡顶边光
    # 2026-10-03ZG：质感推广：天气卡/反馈卡/副栏标题盒的顶边光 + 折叠块标题行分隔线
    # 2026-10-03ZH：修反馈卡顶边光的权重（被 ak-layout 同名规则压住）
    # 2026-10-03ZJ：卡面材质：极淡点阵纹理（7px，--th-line）
    # 2026-10-03ZK：撤掉点阵纹理（用户否掉），改做立体感
    # 2026-10-03ZL：卡片立体感：短投影 + 内斜面（用户选定）
    # 2026-10-03ZM：卡片质感 C2：收敛选中卡满框黄边 + 芯片改成两行数据格
    # 2026-10-03ZN：矮视口再收紧 6px：C2 之后 1280×720 卡片底正好贴到视口底，余量归零
    # 2026-10-03ZP：主卡签名：主色顶边 + 右上取景角标
    # 2026-10-03ZQ：数据格内距 14→10px：5 件衣物时排得下一行，找回 1280×720 的首屏余量
    # 2026-10-03ZR：动效批次：日期无刷新换内容 + 读数滚动 + chip 错峰 + 进度条填充 + 背景视差 + 交互态过渡
    # 2026-10-03ZS：动效分寸修正：带滚动数字的容器不再淡入滑入（用户反馈「动数字时卡片不要一起动」），chip/细条钩子改挂 .ak-swapin
    # 2026-10-03ZT：文字块（日期行等）也不再淡入；新增读数落定主色闪、卡片按压回弹、数据格 hover 洗色、悬浮抬升补 transform 过渡
    # 2026-10-03ZU：首日对比条占位行（cmp-none）：无前一日数据时渲染同结构弱化行，hero 面板各日期等高
    # 2026-10-03ZV：打磨二批：日期选中下划线画入、日期 hover 补全、深色选区信号黄纱、深色滚动条中性灰直角
    # 2026-10-03ZW：设计批次：天气单线图标、深色 hero 四角 HUD 刻度、深色板材厚度、主卡角标重锁（三日趋势线试做后按用户反馈撤掉）
    # 2026-10-03ZX：撤掉三日趋势 sparkline（用户：太小看不清，直接删）
    # 2026-10-03ZY：撤掉天气图标（用户：没什么用、太一般、占位置）
    # 2026-10-04AA：审计批次（impeccable audit + ui-ux-pro-max 清单）：skip-link、main 地标、匹配度 aria、caret 主色、touch-action、cmp-none 对比度
    # 2026-10-04AB：战术简报板重设计：斜切标签系统（编号牌/选中日/序号牌/品牌底板）+ hero 危险纹带 + 双语技术微标
    # 2026-10-04AC：战术简报板 v2：面板切角+切缘描边、黄顶边铺满卡片/分节头、选中卡四角刻度+LOCKED 牌、分段选中斜块、主按钮斜置、读数放大、页脚危险纹、深色斜纹场、chip 微刻度
    # 2026-10-04AD：回滚 AB/AC 战术简报板批次，恢复到 AA 版（用户要求回到「放手大改前」）；备份仍在 local_only/_backup_改版前_AA/
    ASSET_V = "2026-10-04AD"

    # ---- 数据库 ----
    # 默认 SQLite，存放于 data/ 目录，开箱即用
    _db_url = os.getenv("DATABASE_URL", "sqlite:///data/outfit_rec.db")
    if _db_url.startswith("sqlite:///"):
        _db_path = _db_url.replace("sqlite:///", "", 1)
        # 转成绝对路径，避免受启动目录影响
        if not Path(_db_path).is_absolute():
            _db_path = str(BASE_DIR / _db_path)
        DATABASE_URL = "sqlite:///" + _db_path
    else:
        DATABASE_URL = _db_url

    SQLALCHEMY_ECHO = False  # 是否打印 SQL，调试时可临时置 True

    # ---- 气象接口（Open-Meteo：免费、无需注册 Key）----
    WEATHER_BASE_URL = os.getenv(
        "WEATHER_BASE_URL", "https://api.open-meteo.com/v1/forecast"
    )
    WEATHER_ARCHIVE_URL = os.getenv(
        "WEATHER_ARCHIVE_URL", "https://archive-api.open-meteo.com/v1/archive"
    )
    WEATHER_CACHE_TTL = int(os.getenv("WEATHER_CACHE_TTL", "1800"))  # 秒
    WEATHER_TIMEOUT = 10  # 请求超时（秒）

    # ---- 默认坐标（金华市）----
    DEFAULT_LATITUDE = float(os.getenv("DEFAULT_LATITUDE", "29.0784"))
    DEFAULT_LONGITUDE = float(os.getenv("DEFAULT_LONGITUDE", "119.6474"))

    # ---- 推荐参数 ----
    TOP_N = int(os.getenv("TOP_N", "3"))  # 返回候选搭配数
    CLO_TOLERANCE = float(os.getenv("CLO_TOLERANCE", "0.35"))  # 硬约束最大相对偏差
    # 绝对偏差下限（clo）：与相对容差满足其一即通过。
    # 仅作用于高温端低目标热阻的场景，理由见 services/matcher.py 的说明。
    CLO_TOLERANCE_ABS = float(os.getenv("CLO_TOLERANCE_ABS", "0.10"))

    # ---- 分层校准的启用门槛 ----
    # 数据稀疏是本项目的核心约束：反馈量不足时不应做无依据的参数调整，
    # 因此设置门槛，未达门槛则回退到上一层参数（详见 services/calibrator.py）
    PARAM_ENABLE_ITEM_FEEDBACK = int(os.getenv("PARAM_ENABLE_ITEM_FEEDBACK", "5"))
    PARAM_ENABLE_CATEGORY_FEEDBACK = int(
        os.getenv("PARAM_ENABLE_CATEGORY_FEEDBACK", "10")
    )

    # ---- 机器学习修正层的「训练域外回退」----
    # 背景：训练数据（ASHRAE 现场调研）气温范围只有 10.1~39.8℃，
    # 10℃ 以下没有任何样本。随机森林在训练分布之外只能返回最近叶均值——
    # 实测 -10~10℃ 区间输出平在 1.21~1.31 clo，完全不随温度变化
    # （见 results/exp6_training_domain.csv）。若不处理，系统在冬季会给出
    # 和 10℃ 一样薄的搭配。
    #
    # 处理方式：超出训练域后，按超出的距离把结果线性拉回 PMV 理论基线。
    # 用过渡带而非硬切换，避免在域边界上出现台阶。
    #
    # 权衡（已实测）：理论基线在低温段是**系统性高估**的——5℃ 时反解 3.0 clo，
    # 而真实人群冬季着装约 1.5 clo。基线正是被机器学习修正的对象，所以回退
    # 会让低温端的建议偏厚。之所以仍选这个方向，是因为「偏厚」的后果（用户
    # 多穿一件、系统提示衣柜保暖不足）远轻于「偏薄」（用户受冻）。
    # 若希望更贴近原模型输出，把 ML_DOMAIN_MARGIN 调大即可（越大越保守）。
    ML_DOMAIN_FALLBACK = os.getenv("ML_DOMAIN_FALLBACK", "1") not in ("0", "false", "False")
    ML_DOMAIN_MARGIN = float(os.getenv("ML_DOMAIN_MARGIN", "5.0"))  # 过渡带宽度（℃）

    # ---- CSRF ----
    # 表单与 fetch 请求都要带令牌，防止第三方站点借用浏览器里的登录态
    # 提交操作（例如诱导用户点一下就把衣柜重置掉）。
    # 令牌由 Flask-WTF 的 CSRFProtect 生成与校验，见 app/__init__.py。
    WTF_CSRF_TIME_LIMIT = None  # 不设过期时间：令牌随会话，页面久开也不失效

    # ---- 文件路径 ----
    DATA_DIR = BASE_DIR / "data"
    MODELS_DIR = BASE_DIR / "models"
    LOG_DIR = BASE_DIR / "logs"
    GARMENT_CSV = DATA_DIR / "garment_categories.csv"

    # ---- 日志 ----
    # 为什么需要：服务器一旦挂掉，若日志只输出到终端，进程一没就什么线索都
    # 不剩，只能靠猜。实测遇到过后台进程无故退出、却查不出原因的情况。
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_TO_FILE = os.getenv("LOG_TO_FILE", "1") not in ("0", "false", "False")
    LOG_MAX_BYTES = int(os.getenv("LOG_MAX_BYTES", str(1024 * 1024)))  # 单文件 1 MB
    LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "5"))


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SQLALCHEMY_ECHO = False


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class TestingConfig(BaseConfig):
    TESTING = True
    DATABASE_URL = "sqlite:///:memory:"
    # 测试里关闭 CSRF：测试客户端不跑浏览器、拿不到令牌，逐个补令牌会让
    # 每个用例都多一行噪声。CSRF 本身由 tests/test_services.py 单独验证。
    WTF_CSRF_ENABLED = False


_CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config():
    """根据 APP_ENV 返回对应配置类。"""
    env = os.getenv("APP_ENV", "development").lower()
    return _CONFIG_MAP.get(env, DevelopmentConfig)
