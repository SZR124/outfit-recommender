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
    # 2026-10-04AE：新增第三主题「热舒适日报」（data-theme=report，依据申报书定位选取，非个人偏好）：纸面/蓝晒图蓝/朱红印章/数据表语言；旧两主题零改动
    # 2026-10-04AF：日报主题 v2——真实的服务端页面结构分叉（cookie 驱动）：刊头/导语/数据表/报道体推荐/脚注式求解全套 rp-* 骨架，不再是旧骨架换皮；进出日报走整页切换
    # 2026-10-04AG：日报主题 v3（规格书版，按 demo-d3-outfit 定稿移植）：装备规格书结构 + 橙色体系 + 构成条/求解等式/天气侧栏/要素基带 + 方案切换（ak-scheme.js）
    # 2026-10-04AH：规格书细节修正：组件平化（去紫调投影/直角）、主按钮改墨黑、活动下拉横向托盘、窄段不压字、衣柜折叠卡片回滚不动
    # 2026-10-04AI：主按钮改描边式（白底墨线，悬停反白）——实心橙太吵、实心黑太重；反馈提交同款
    # 2026-10-04AJ：反馈五档改连体段控、构成条量程改 0.05 步进（收窄空白尾）、「略相当」改「与昨天相当」
    # 2026-10-04AK：默认主题「今日搭配」升级为主角：主卡放大 + 分节头抬高 + 新增带刻度的「热阻构成」clo 测量轴（层段按 clo 比例 + 目标竖标，移植自日报主题、改 clo-* 独立命名，浅/深通用）
    # 2026-10-04AL：构成带量程改 0.2 步进（刻度收敛成 0/0.25/0.5/0.75/1.0，不再出毛边数字）；去掉条内重复的层标注（下方 chip 已列全）；隐藏遗留的裸「采用」印
    # 2026-10-04AM：第三主题「热舒适日报/规格书」页面下架（文件保留）：断开 base.html 的 data-theme 打点与 ak-report.css 加载、index.html 的 report 分支、theme.js 三档循环与日报图标
    # 2026-10-04AN：今日搭配升为首屏主角：hero 瘦身为「日期 + 位置 + 日期切换」，
    # 天气六项读数/温区/与昨天对比 + 活动状态行迁入 #fb 表单内（今天搭配之后）独立成板 .weather-panel；
    # 去掉装饰性英文微标（OUTFIT/SOLVER/GEAR/FEEDBACK、TA/FEELS/SKY/RH/WIND/PRECIP、
    # ISO 7730 · ASHRAE 55、Thermal Composition）；ak-layout.js 的 .ak-swap 标记范围截到 .weather-panel。
    # 2026-10-04AP：其余页面去装饰性英文标签：登录/注册去掉 Sign In / Sign Up、
    # DEMO 改「演示账号」；衣柜 Quick Start 改「快速开始」；400/404/500 去掉 Error 4xx/5xx；
    # 首页取数失败态 ERROR 改「出错了」。
    # 2026-10-04AQ：搭配卡构成带恢复「段内标签」（层名+衣物+clo 写在色段里，即 demo 那版的
    # 视觉）；同时撤掉条下重复的 chip 行。深色下抬高四档不透明度、段内文字改用底色作墨，
    # 解决信号黄叠轨道糊成一片、字压黄段看不清的问题。
    # 2026-10-04AR：顶部工具条：把「日期 + 日期切换 + 位置」从三行收成一行（日期靠左、
    # 切换居中、位置靠右，行高约 48px），替掉原来那块又空又重的大面板。
    # 2026-10-04AU：默认主题「今天搭配」把主卡与备选并成一张卡：#outfitArea 改挂
    # .outfit-panel（唯一卡面），卡内 .outfit 退成行、.more 收进面板内靠分隔线 + 安静
    # 标题行隔开（app.css 末尾新增段 + index.html 渲染块）；outfit.js 挂点不变。
    # 2026-10-04AV：今日搭配「主角化」B 批（放宽容器动效限制后）：
    # ① 材质：面板升格为「装裱标本片」——面台阶(--th-surface-2) + 双层边
    #    (外 --th-line-3 / 内衬 --th-line-2) + 四角定位刻线(::before 8 层渐变)，
    #    撤掉 4px 扩散影，圆角收到 --th-r-sm（结构给深度，不给大阴影/大圆角）。
    # ② 动效：复用既有「只给变化子树做入场」钩子（.th-in 恒匹配 + .ak-swapin），
    #    面板/卡内三段错峰浮入、构成段 scaleX 自左填充(reuse daynav-draw)、
    #    目标竖标 FLIP(ak-activity.js 新增 cloPositions/pin/release)、
    #    段悬停加亮 + 行悬停左侧 accent 边 + 按下回贴 + .more 展开过渡；
    #    全部受 prefers-reduced-motion 兜底。
    # 2026-10-04AW：换内容时取消整卡动画（用户：「切换的时候整个卡片没必要弹一下」）：
    # 删掉 .outfit-panel.ak-swapin 的 th-rise；卡内三段的浮入改挂 :not(.ak-swapin)，
    # 只在首次进入播。换内容只留数据级动效（构成段填充 / 数字滚动 / 目标竖标 FLIP）。
    # 2026-10-04AX：控制条合并 + 备选独立 + 构成带瘦身：
    # ① 顶部：日期与活动并进同一条控制条 .ctl-strip（两行「短标签 + 控件」，标签
    #    「日期」「活动」）；删掉重复的 .hero-date，每枚日期页签自带紧凑日期
    #    （「昨天 10-03」——weather.py 新增 date_short 属性、main.py day_cards 加 short 键）。
    # ② 备选：details.more 撤掉，改成 #outfitRest 里常显的可点选行（每行仍是 label +
    #    自己的 name=chose_index radio），.alts-cap 只做静态分组标签；outfit.js 同步
    #    去掉对 #outfitMore / details.open 的依赖。
    # ③ 构成带：.clo-bar 46→22px、四档不透明度整体压低（浅/深各一套），层名/衣物/clo
    #    移出段内、改在条下 .clo-legend 一行（空格分隔）；段自左填充动画与目标竖标
    #    FLIP 保留。
    # 2026-10-04AY：备选「可见行」撤掉，改分节头行尾的候选序号切换器：
    # ① 模板：「今天搭配」分节头（.sect.sect-hero）行尾新增 .alt-switch——
    #    一票一套（01/02/03，零填充），当前主卡对应那枚点亮；#outfitRest 恒 hidden，
    #    只保留其余候选的 label+radio（反馈表单仍提交 chose_index），静态 .alts-cap
    #    标题与可见备选行删除。
    # ② outfit.js：新增 syncSwitcher()（按 checked 的 radio 值点亮编号）+ 切换器
    #    点击委托（点编号 → 选中对应 radio，change 冒泡回同一段「搬运置顶」逻辑）；
    #    #outfitRest 恒收起，不再 syncCount 解 hidden。
    # ③ app.css：新增 .alt-switch 段（共享轨道 + 发丝线分栏 + 选中块填 --th-violet、
    #    字取 --th-bg，浅/深自动反色；圆角 3/6/10 令牌）；删除 .alts-cap / 备选行
    #    等死样式。
    # 2026-10-04AZ：材质对齐 + 选中日弹出：
    # ① 主卡「今天搭配」的材质改用顶部控制条所在的那块面（.hero.pad.gilt）——
    #    浅色通透玻璃渐变、深色板材渐变 + 四角 HUD 刻度；边/内金线/影同 .hero。
    #    app.css 的 #outfitArea.outfit-panel 段：面/边改取 .hero 那套，原 ::before
    #    四角刻线让位给 .gilt 同款内金线（::after），浅色金线、深色底色刻度。
    # ② 日期页签常态只显示标签，只有当前选中的那枚弹出具体日期（月日）——
    #    weather.py 新增 date_md、main.py day_cards 加 long 键、index.html 用 long；
    #    弹出为 keyframes（daynav-pop），换日期重建 .th-in 时自动重播。
    # 2026-10-04BA：默认主题「今天搭配」三处界面打磨：
    # ① 今日天气面板收瘦（用户：「有点臃肿」）：面板内距 20→16、六项读数降一档
    #    （32/24/20 → 24/20/18，三层仍在）、去掉主读数下的刻度尺；温区行并入
    #    「与昨天对比」行成一条（原来温区、对比各占一条带，各有内距 + 分隔线）。
    # ② 热阻构成带改中性墨色阶：层段由「主色叠低透明度」改为 --th-ink 的
    #    100/70/45/25% 阶——深色主题主色是信号黄，黄叠暗轨道糊成橄榄色（用户：
    #    「配色太丑」）；改墨后两主题都是干净灰阶，且不再按主题写两套透明度；
    #    主色 --th-violet 只留目标竖标与其标签（段/图例方块同步改墨）。
    # ③ 分节头序号切换器（01/02/03）改用日期页签那套语言：去掉「共享轨道 +
    #    实心主色选中块」，改成弱墨常态 + 主色字 + 2px 下划线自左画入（复用
    #    daynav-draw）+ 编号弹出（复用 daynav-pop、220ms）；与 .daynav-item 同一
    #    条 keyframes，点另一枚时 .is-on 转移、animation 在新节点上重播。
    # 2026-10-04BB：默认主题「今天搭配」按《明日方舟：终末地》工业语言重做构成带 + 卡片：
    # ① 构成带改「仪器量尺」：整条按 clo 比例填信号色（--th-violet，浅=蓝紫/深=信号黄），
    #    层段用硬边 2px 分格 + 左起**序号牌**（数字取底墨 --th-solid）区分，撤掉旧四档灰阶；
    #    合计之后的余量（新增 .clo-void）用斜向警戒纹帽住；目标改信号色读数针（两侧底墨边，
    #    压信号色块也读得出）+ 条下信号顶边读数牌；图例同步改序号牌（右下切角 clip-path）。
    #    填充动画改挂 ::before（段内新增编号牌，缩放整段会把数字拉长），编号牌按 daynav-pop 淡入。
    # ② 面板加「断角 + 登记框」：右下 16px 切角（clip-path），可见的「面」下沉到 ::before、
    #    投影挂未裁的本体（实测 clip-path 会连元素自身 box-shadow/drop-shadow 一起裁掉）；
    #    内金框改直角 + 同款切角 → 右下敞开的登记框；深色 HUD 刻度去掉右下那对。
    # ③ 序号牌（.outfit-idx）改右下切角编码牌，选中整块填信号色、数字取底墨；匹配度进度条
    #    改分段刻度格；候选切换器（.alt-switch）改「频道选择器」：带框等宽编号键 + 发丝分栏，
    #    选中整块填信号色（撤掉旧的共享轨道 + 下划线）。
    #    深色文字名单去掉 .outfit-idx（它现在是填色牌、数字取底墨，不再是主色文字）。
    # 2026-10-04BC：候选序号切换器（01/02/03）改用「活动状态」那套标签式分段控件
    #    （用户：「首先这个切换的动效和切换活动状态一样好了」）：容器改挂 .seg.seg-slide
    #    + .seg-glider，外观/动效交给 focus.css 第 4 节统一的 .seg-slide 规则；outfit.js
    #    复刻 ak-activity.js 的 place() 把滑块挪到选中项（点亮由 .is-on 改 .on；首屏不动、
    #    点选时滑动）。撤掉原「带框频道键 + 选中填信号色 + daynav-pop 弹跳」整段；
    #    focus.css 新增 4i 给候选键的 <button> 版标签样式（与 4c~4h 逐条一致，不写
    #    font-weight——单字重字体下字重无意义）。index.html 同容器加 .seg-glider。
    # 2026-10-04BD：默认主题首页按真实《明日方舟：终末地》UI 重做核心四块
    #    （早前几版读反了——做成了深面板 + 黄条纹；真实语言是**浅面板压深场景**）：
    # ① 新增令牌：--th-panel / --th-panel-2 / --th-panel-line / --th-panel-ink*
    #    （浅色亮面及其上的深墨）、--th-signal / --th-signal-ink（信号黄及其上的深墨，
    #    浅/深两主题各一套，定义在 ak-theme.css）。深色主题据此把控制条 / 搭配卡 /
    #    天气板就地翻成**半透明暖白亮面**；面板内墨色 / 线条令牌靠自定义属性继承
    #    就地翻转（app.css 终末地段 A），面板内既有组件无需逐个改色。
    # ② 控制条：日期选中项改**平铺信号黄平行四边形块**（斜切用 clip-path），
    #    活动 / 候选切换器的 .seg-glider 复原并改平铺黄 + 斜切两边（focus.css 第 4 节
    #    整段重写：滑块动效保留，选中态由「下划线 + 主色字」改「黄块 + 深墨字」）；
    #    次要控件（位置）改胶囊；行标签 / 分节标题 / 天气板标题加「// 」记号。
    # ③ 搭配卡：亮面圆角收 10px（切角仍在右下）；左上角新增深色铭牌 .ef-plate（LOADOUT）；
    #    序号牌改方括号四角；构成带改仪器量条（浅槽 + 平铺黄段 + 深墨数字小牌 +
    #    目标黄针深边）；图例序号牌改六边形；匹配度细条改平铺填充（撤分段缝）。
    # 2026-10-04BE：BD 批次收口（验证时查出的四处真问题）：
    # ① 深色天气板其实没落地：ak-layout.css 后加载，其 .ak-main .panel 把
    #    background-image 关成 none、圆角压成 2px —— 与 [data-theme="dark"] .weather-panel
    #    同级、后加载者胜，天气板被清成**完全透明**（等高线透进来、深墨字压在深底上读不出）。
    #    改用 #main .panel.weather-panel（ID 提权）+ 补四角 HUD 刻度，亮面板才真正成立；
    #    浅色下同款圆角/阴影收口。② 亮面岛内的链接：ak-theme.css 的 [data-theme="dark"] a
    #    把链接统一染信号黄（#fff500），压在亮面上约 1.1:1，未选中的日期页签读不出 ——
    #    岛内 :not(.on) 链接退回面板墨色（选中态仍由平铺黄块给深墨）。
    # ③ .ctl-lbl 宽度 40→52 + nowrap：BD 给标签加了「// 」记号后 40px 装不下，
    #    「// 日期」折成两行。④ ak-theme.css 胶片颗粒 ::after 的 content 少一个引号
    #    （content: ";）——未闭合字符串把后面那条「高对比白读数」规则一并吞掉、花括号失衡；
    #    补齐后 _check_braces.py 通过。
    # 2026-10-04BF：两处收口。
    # ① 深色主题的面板回到**深面**：BD 曾把控制条 / 搭配卡 / 天气板翻成浅色亮面，
    #    用户反馈「这个浅色在深色模式下太不协调」——ak-theme.css 的 --th-panel* /
    #    --th-panel-ink* 令牌在深色块里指回深色主题既有的石墨面 / 浅墨；app.css
    #    删掉「亮面岛」整段（BD 就地翻转墨色的 A 段）与面板底里写死的近白渐变
    #    （改走 --th-surface-* / --th-panel* 令牌），并清理几处压在深面上的写死深色
    #    （.clo-target-label 底、.tech::before 色、进度槽底）。词汇全保留：// 标签、
    #    切角/HUD 刻度、方括号编号牌、深色铭牌 .ef-plate、细进度条；信号黄仍只做状态。
    # ② 构成带简化（用户「构成带简化」）：撤掉段内 1/2/3/4 编号牌（.clo-seg-n 及其模板
    #    标记、图例前的六边形编号牌）与未用余量的警戒斜纹（.clo-void 及其模板标记）。
    #    只留：平铺段 + 刻度轴 + 目标竖标及读数牌 + 条下图例（层名 衣物 clo）。
    #    段填充动画（clip-path 擦出）与目标竖标 FLIP 保留。
    # 2026-10-04BG：把「浅面板压深场景」做透（BF 的方向修正——BF 收回深面是错的）。
    # ① 深色主题的面板回到**近白亮面**：ak-theme.css 的 --th-panel* 令牌指向暖白亮面
    #    + 深墨；新增「浅色岛」重映射段——在这些面板宿主上把标准令牌（--th-ink* /
    #    --th-line* / --th-surface* / --th-solid / --th-bg / --th-gold / --th-violet /
    #    --th-warm-ink / --th-veil-* / --th-inset* / --th-elev* / --ak-glass* 等）一并
    #    翻成浅色主题的值，面板内既有组件靠自定义属性继承自动换装。BD 只翻了主栏三块
    #    （控制条 / 搭配卡 / 天气板）、漏了副栏，用户判为「两个半系统，太丑」；BG 把副栏
    #    三块（01/02/03 分节头及其内容面板：求解详情 / 配件 / 反馈 / 算法运行信息）也纳入
    #    同一套重映射，整页在深色下只剩一种面板材质。落在场景上的元素（结论句 / 刻度尺 /
    #    详情标题行）不进岛，继续用深色主题的浅墨压在深场景上。
    # ② 就地修掉 BD 漏翻的硬伤：天气板主读数（.readout-xl 的纯白覆盖 → 岛内面板墨）、
    #    暖色对比标签（#ffb700 → 岛内 --th-warm-ink）、提示条玻璃底（6% 白 → 岛内
    #    --th-surface）；搭配卡铭牌 .ef-plate 改由基类给底（--th-panel-ink 已是深墨），
    #    删掉原来取 --th-bg 的覆盖（岛内 --th-bg 已翻浅，留着铭牌会变浅色片）。
    # ③ 亮面使分节头金线尾饰（.sect::after）与搭配卡金线登记框（::after）回到深色主题。
    #    词汇全保留：// 标签、切角 / HUD 刻度、方括号编号牌、深色铭牌、细进度条；信号黄
    #    仍只做状态；构成带保持简化（编号牌 / 警戒斜纹不复位）。
    # 2026-10-04BH：去游戏化（用户判 BD/BG 那套游戏 UI 词汇「一点都不协调，有点像玩具」）。
    #    不动布局，只删「玩具词汇」并把信号黄收敛到**唯一一处**：
    # ① 黄只留「构成带的目标竖标 + 读数牌顶边」（app.css F3）；其余黄色全部退中性 —
    #    日期 / 活动选中项（app.css D1、focus.css 第 4 节）改「主色文字 + 滑动下划线」，
    #    构成段填充（F2）与匹配度细条（G）改石墨 / 墨色，序号牌选中只转字色（app.css 1247），
    #    热阻链条「目标热阻」读数（app.css H）由信号黄退回墨色。
    # ② 删玩具词汇：切角（搭配卡 ::before 的 16px 缺口 → 普通圆角面板）、斜切平行四边形
    #    页签（.seg-glider 黄块 → 2px 下划线）、「// 」分节前缀（.sect-label/.ctl-lbl/
    #    .clo-band-t/.weather-panel .tech 的 ::before 全删）、深色角标铭牌 .ef-plate
    #    （LOADOUT，模板与样式一并删）、四角 HUD 刻度（ak-theme .hero / app.css B1/B2/B3）、
    #    方括号编号牌（.outfit-idx 复原为发丝框小数字）。构成带 / 侧栏不再有警戒斜纹。
    # ③ 面板回到中性面 + 1px 发丝边 + 收影（--th-panel* / --th-panel-line / --th-elev*）；
    #    深色下仍是「浅色岛」（近白面板）但去黄、去角标，两主题都读作冷静的技术工具。
    # 2026-10-04BI：深色面板由「近白亮面」转「半透明灰板」（用户：大面积的白很丑）。
    #    ① 面板材质：--th-panel* 与「浅色岛」的 --th-surface* / --ak-glass 统一改
    #    冷调中性浅灰 + 半透明（rgba(220,224,229,.84)，深场景透出约一成六），
    #    主栏三块 + 副栏三块及其内面板合成后同一块灰（不再有两种亮面）。
    #    ② 随板身转灰后压深的岛内墨（保 ≥4.5:1）：--th-ink-2 / -3、cold / warm-ink、
    #    --th-violet / --th-blue（见 ak-theme.css 浅色岛）。
    #    ③ 浅色主题不动。
    # 2026-10-04BJ：深色面板由「灰板」改「深场景上的一层极淡冷纱」（用户：「我要的不是灰啊，
    #    是自然」，并选「更透明、更轻」）。
    #    ① 面板材质：ak-theme.css 的深色 --th-panel 从 rgba(220,224,229,.84)（合成 ≈#BCC0C5
    #    的灰板）改成冷中性灰 + 低 alpha rgba(203,209,219,.15)，深场景透出（合成 ≈#35373B）；
    #    面板宿主段（原「浅色岛」）同步把 --th-surface* / --th-solid / --ak-glass* 收平到同一层纱。
    #    ② 面不再靠填色，改由 1px 发丝线（--th-panel-line，暗面对亮线）+ 顶边内高光
    #    （--th-inset，rgba(255,255,255,.10)）定义；app.css 新增 B3：用更高权重 + !important
    #    压掉 focus.css 第 17 节给 .hero / .ak-aside > .sect 的抬升短投影（面板不再是「抬起的板」）。
    #    ③ 对比度硬后果：板身一透明，其上墨色即压在深场景上，原为灰板而调的深墨作废
    #    （#191d3a 仅 1.4:1），面板墨色整体回到深色主题的亮墨并重调三级墨 / 语义墨
    #    （--th-ink #f5f5f0 ≈10.9:1 / -2 ≈6.3:1 / -3 #a9ada4 ≈5.2:1 / cold ≈6.7:1 / warm ≈5.5:1）。
    #    ④ 黄仍只留构成带目标针；板内主色改亮紫 --th-violet #b6b0f5（6:1 作文字 / 配深字 9:1 作实底）。
    #    ⑤ 浅色主题不动。
    # 2026-10-04BK：深色主题**还黄**（用户：「而且我的黄色呢」——BH 把信号黄收敛到只剩目标针，
    #    连「选中」都退成岛内亮紫，用户判黄被剥光）。把黄还原为深色主题的**状态 / 强调色**，
    #    但不散落、不铺色块：新增令牌 --th-state（浅=主色蓝紫 / 深=信号黄 --th-signal），
    #    选中 / 激活态一律走它 ——
    #    ① 日期页签选中（.daynav-item.on 的字与 ::after 下划线）、活动与候选切换器的滑块
    #    （focus.css 第 4 节 .seg-glider / .on 字 / 拖拽预览 / 按下回执）由 --th-violet 改 --th-state，
    #    仍是「下划线 + 信号色文字」的控件签名，不做 BH 前的斜切黄块。
    #    ② 构成带已用段（app.css F2）：深色下填回 --th-signal（浅色主题段填充不动）；目标竖标两侧
    #    改配 --th-signal-ink 深边，黄针压在黄段上仍读得出。目标针 + 读数牌顶边（F3）本就黄，保留。
    #    ③ 岛内纪律更新：--th-state 显式指回信号黄、不随 --th-violet 翻紫（ak-theme 面板宿主段）；
    #    其余板内主色（按钮实底 / 链接 / 编号）仍走亮紫。
    #    ④ 对比度：黄字压在合成的深场景（≈#35373B）上 ≈8.4:1，黄段 / 黄针为图元（≥3:1），逐一核过。
    #    ⑤ 浅色主题字节不变（--th-state 在浅色即 --th-violet，且构成带段填充只为深色加覆盖）。
    # 2026-10-04BL：深色主题按《明日方舟：终末地》主菜单 / 地图重定**地 → 面**的关系
    #    （BD 近白 / BI 灰板 / BJ 冷纱 三次都栽在「地面是中间调炭灰、面板无论白灰纱都读成
    #    『灰压灰』」；用户给参考：「这样的」）。
    #    ① 地面推向**近黑**：--th-bg #17181b→#0d0e10，--th-bg-2 / --th-surface* / --th-solid
    #    整体下压一档，body::before 竖向渐变改 #131418→#0a0b0c（顶栏仍留一档不糊黑）。
    #    ② 面板改**软浅灰**：--th-panel 从冷纱 rgba(203,209,219,.15) 改为 rgba(224,227,231,.95)
    #    （合成 ≈#d6d8dc），面板宿主段（原「浅色岛」）把 --th-surface* / --th-solid / --ak-glass*
    #    收平到同一块浅灰，并改**亮面上的深墨**（--th-ink #1a1c2e≈11.8:1 / -2≈6.1:1 / -3≈5.1:1 /
    #    cold≈5.6:1 / warm≈5.1:1），172 条岛内文字 ≥4.5:1 全过。
    #    ③ 圆角回归：岛内 --th-r-lg 0→10px（app.css 注释本就写着「深 10px」，只是令牌没落），
    #    面板宿主统一 border-radius: var(--th-r-lg)；.gilt::after 内框半径改 calc(半径-5px)。
    #    ④ 信号黄只留**图元**：构成带已用段填充 + 目标竖标 + 读数牌顶边（压在近黑的量条槽
    #    --th-bg-2 上，黄最读得出）。黄压浅灰面板仅 1.1:1，故岛内 --th-state 换同色族深金 #6a5000
    #    （5.3:1）；地面上（无面板底）的 .alt-switch 序号仍走根上的信号黄。
    #    ⑤ 不回归：主栏分节头 .ak-main > .sect 移出面板宿主（它落在地面上）＝ 序号切换器不翻深墨；
    #    副栏透明条 / 刻度尺（TRANSPARENT-STRIP）不进岛，继续用亮墨压近黑地面。
    #    ⑥ 浅色主题字节不变（改动全在 [data-theme="dark"] 块与深色面板宿主段）。
    # 2026-10-05BM：还原「液态玻璃 + 黄线卡片」（用户：「怎么又改回去了？我还是喜欢那种
    #    液态玻璃配一些黄线的卡片」）。BL 及之前几个批次把两主题的面板一路收成不透明
    #    实板（浅色 .94 近白 / 深色 soft-grey .95 + 「浅色岛」令牌重映射），几何底图再也
    #    透不出来，金线也被关掉。本批次把玻璃整套还原：
    #    ① 浅色：--th-surface 回原始 .66（6be773b/15d4b47 的值），.panel 加回
    #    backdrop-filter: blur(18px)；.hero 加回 blur(22px) 并改走 --th-hero-bg。
    #    ② 深色：地面仍近黑，面板改回**冷纱玻璃** --th-surface 白纱 .08/.13/.18；删除
    #    ak-theme.css 的「浅色岛 / 面板宿主」整段、深色 .panel 实板覆盖、.hero 覆盖、
    #    「大面卡片不透明板材」组；删除 ak-layout.css 的深色面令牌压平与
    #    background-image:none / backdrop-filter:none 覆盖；删除 app.css 的 A/B 两组
    #    （含 box-shadow: var(--th-inset) !important）。--th-panel* 改为**别名**到
    #    --th-surface*，面板引用点零改动。面板半径走 --th-r-lg（深色 0→10px）。
    #    ③ 金线回归：删除「去掉浅色主题的装饰语言」里对 .topbar::after / .sect::after /
    #    .gilt::after / 读数金针的 display:none —— 深色下金 = 信号黄，发丝线在近黑玻璃上仍读得出。
    #    ④ 保留结构不动：今日搭配为首块、合并控制条、01/02/03 切换器（.alt-switch）、
    #    tick 刻度轴 + 目标针、简化构成带、无英文微标签、.outfit-panel 不随 .ak-swapin 弹动。
    #    ⑤ 对比度按合成结果复核：浅色玻璃 / 深色冷纱上的正文与次级墨逐级 ≥4.5:1。
    # 2026-10-05BN：搭配卡加「技术凭证」材质层（用户拿 Endfield PRIME ACCESS 卡当
    #    材质参照，配色仍用本站金/信号黄）。app.css 末段新增 .ofx 一层：细网点 + 制图纸
    #    格线（.ofx-grid，取最淡的 --th-line）、幽灵徽记（.ofx-emblem，品牌标记放大压印）、
    #    四角发丝金定位角标（.ofx-reg）、右缘金条（.ofx-accent）；index.html 在
    #    #outfitArea 内加这层装饰 DOM（aria-hidden，不进 outfit.js 路径）。构成带升为仪器读数：
    #    .clo-ticks 加细密副刻度、.clo-seg 分格收成 1px 发丝、F1 槽加顶缘内线读作下凹槽口。
    #    顺带修：减动效块给卡内错峰三条补 :not(.ak-swapin) 配平权重——原选择器 (0,4,0)
    #    不敌入场规则 (0,5,0)，reduce 下卡头仍会播一次 th-rise-stagger（现已 none）。
    #    保持：面板不发光的玻璃底不动、无容器进场动画、金/信号黄配色、结构不动。
    # 2026-10-05BQ：卡面材质换真纹理——上一版的「网点 + 格线」（.ofx-grid）被否
    #    （通用矩阵，不是人家那种专门纹理）。改用站点自己的等高线地形底图
    #    terrain-atlas.svg 当卡面纹理（.ofx-terrain）：与页背景同一张图，但放大到
    #    150% 并挪到右下区块，露出地形另一段山形；极低 opacity + 斜向密度渐隐。
    #    其余材质（幽灵徽记 / 发丝金定位角标 / 右缘金条 / 玻璃底）保留。图片 URL
    #    的 ?v= 刻意与页背景那处一致（图未变，复用缓存）。
    # 2026-10-05BR：主卡按凭证构成**重排**（用户拿「PRIME ACCESS」卡要求「主卡一模一样
    #    复刻」）。结构：左缘**深色半调网点带**（.oc-halftone，三层异径点阵，替掉 BQ 的地形
    #    纹理）、整面极淡细网格（.oc-grid）、上中幽灵纹章（.oc-emblem，同心环 + 三角尖顶）、
    #    右侧双**镜片**（.oc-lens，双色错位细边当色差）、宽字距**描边**大标题（.oc-title，
    #    -webkit-text-stroke + text-fill-color:transparent，不加粗）、右下**读数牌**
    #    （.oc-readout：合计 clo + 同心环仪表，指针指今日目标）、贯穿全宽的**标定谱带**
    #    （.clo-band 重排：每层一段黄→金色阶 + 余量暗段，保留 clo 刻度 / 目标竖标 / 分格）；
    #    微标一行（层名/衣物/clo）。新增令牌 --th-halftone/--th-scrim/--th-plate/--th-plate-ink。
    #    保留：玻璃底 + backdrop-filter、金发丝（.ofx-reg/.ofx-accent）、无容器换入动画
    #    （换内容只有数据级动效：段填充 + 目标 FLIP）、.outfit-panel 不随 .ak-swapin 弹动、
    #    双主题对比度 ≥4.5:1、390px 无横向溢出。矮桌面视口(≤818px 高)标题降一档保住首屏。
    # 2026-10-05BS：构成带 .clo-band 按 Endfield「PRIME ACCESS」卡下缘带的**材质感**重做
    #    （只学材质、配色仍走本站金/信号黄）：谱带**满幅出血**——负 margin 抵掉主卡内距，
    #    左右直到卡片内缘、下缘与卡片内容盒底**齐平**，就是印在卡面下缘的一条标定尺，
    #    而非浮在卡内自带底/圆角的圆角小件（band 去底、去圆角、无投影，上缘一道满幅发丝
    #    横线）。条腔收薄 16→12px、去圆角；每层一段**黄→金→暗**的 tone step（filter:
    #    brightness 逐段压深，不走透明度——浅色下透明度会把金段提亮、方向反了）；条下一行
    #    **极小 + 宽字距**（--fs-xs/--ls-5）微标签（层的身份）；轴体满幅出血、四者同坐标；
    #    目标读数牌去圆角（crisp/flat）。谱带从卡内错峰组撤下（它是卡面材质、不浮入；
    #    用户「容器动画一律不做」）。左下微标 .oc-tag-bl 上移一档落到谱带上缘之上（下缘
    #    已归谱带）。保留：段填充动画（数据级）、目标竖标 FLIP、玻璃底、.outfit-panel 不随
    #    .ak-swapin 弹动、双主题对比度、390px 无横向溢出。
    # 2026-10-05BT：主卡**回归朴素卡面**（用户定稿「这版，但是主色换黄色，条形学我给你的
    #    卡片」）。撤掉 BR 那整套 PRIME ACCESS 装饰：.oc-halftone/.oc-grid/.oc-emblem/
    #    .oc-lens ×2/.oc-title 描边标题/.oc-readout 读数牌 + .oc-gauge 仪表/.oc-tag 微标/
    #    .ofx-reg 定位角标/.ofx-accent 侧缘条，以及 index.html #outfitArea 里的 .ofx 材质层
    #    DOM——一并删除。卡面只剩：头部行（序号牌 + 搭配名 | 合计热阻大读数）+ 构成带。
    #    构成带按参照卡（PRIME ACCESS 下缘标定谱带）的**构造**重做：小标题「热阻构成」+ 右提示
    #    → 一道发丝横线 → 细条（12px、硬边、1px 硬分格）→ 条下宽字距微标签。段填充**改回黄色**
    #    tone step：不再混入 --th-gold（浅色下 #b8942e 读成棕褐，用户看到的是「灰/棕」）——
    #    阶梯一律由 --th-signal 逐段 color-mix 向 --th-signal-ink 压深（黄相不变，浅/深两主题
    #    都是黄→深金）。谱带**收回卡内距**（撤掉 BS 的负 margin 满幅出血）。保留：刻度、目标
    #    竖标 FLIP、微标签图例、段填充动画（数据级）、无容器换入动画、玻璃底 + 金发丝、
    #    双主题对比度 ≥4.5:1、390px 无横向溢出。未采用：分格线彩条（深色主题把 --th-cyan/
    #    --th-blue/--th-violet 都别名到黄/青，两主题渲染不一致，故仍取槽底色硬分格）。
    # 2026-10-10A：修穿着反馈档位名与 .hint 的低对比（深色 2.89:1 / 4.10:1 → 提到 --th-ink-2）
    # 2026-10-10B：静止动效调可见 + 主卡随鼠标微转 ±3°
    # 2026-10-10C：主卡微转的衰减修正（夹紧 ±1 再随距离回正）
    ASSET_V = "2026-10-10C"
    # 2026-10-05BU：撤掉主卡顶边的主色描边（用户："上面不要黄线了"）——
    # 深色下 --th-violet 别名到信号黄，那条顶边就是一条黄线；四边现统一走 --th-panel-line。
    # 2026-10-06BV：页面「活力」批次（用户："我想让这个页面有活力点"）。
    #   ① 配色：新增功能色令牌 --th-lyr-1..5（紫/蓝/青/琥珀/玫红，一条受控光谱），
    #      按**层身份**给构成带每段上色（外/中/内/下装/鞋各一色，模板发 clo-seg-<layer> 类，
    #      位置类 clo-seg-N 留作兜底），图例每项前置一枚层色圆点；--th-sheen 扫光高光色。
    #   ② 数据/控件更活：count-up 时长 420→560ms、落定染 --th-state + 短辉；构成段错峰
    #      40→60ms（clo-fill 名不变）；.seg-glider 曲线收紧更 crisp；行/段/分段项/主按钮
    #      补悬停·按压·焦点的小幅 transform/色彩回应。
    #   ③ 环境动效：卡片表面极淡慢扫光（card-sheen 15s，--th-sheen，z-index:-1 伪元素，
    #      面板本体 animationName 仍 none、不随 .ak-swapin 动）、目标竖标极缓脉动
    #      （target-pulse 3.6s）、深色地形极慢漂移（terrain-drift 72s / ±1.3%、只动
    #      background-position+opacity 不碰 transform）、浅色 th-drift 幅度略放宽。
    #   全部动效 prefers-reduced-motion 下停用；双主题对比度仍 ≥4.5:1；390px 无横向溢出。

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
