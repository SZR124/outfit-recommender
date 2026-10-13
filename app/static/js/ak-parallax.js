/*
 * 指针驱动的微动：背景视差 + 主卡随鼠标微转（2026-10-03 视差 / 2026-10-10 主卡 /
 * 2026-10-10D 重调：缓动 + 景深 + 离屏/隐藏暂停 / 2026-10-10E：指数缓动 → 弹簧，加重量感）
 * ------------------------------------------------------------------
 * 三样东西一次装好：
 *   ① 背景视差：把 ±3px 写进 <html> 的 --ak-par-x / --ak-par-y，由 app.css
 *      施加到 body::before / body::after 两层背景上（0.6s 过渡抹平）。
 *   ② 主卡微转：把 ±4° 写进 --ak-tilt-x / --ak-tilt-y，由 focus.css 第 21 节
 *      施加到面板 #outfitArea.outfit-panel 本体（带 backdrop-filter 的那块玻璃）。
 *   ③ 卡内层视差：把与转角**相反**方向、最多 ±5px 的位移写进 --ak-tilt-px /
 *      --ak-tilt-py，由同一节施加到卡内内容块（.outfit-head / .clo-band）。
 *      玻璃面转、内容块反向挪几 px —— 读成景深，而不是整块被斜切。
 *
 * 三个不上车的条件，一次性判定：
 *   ① 没有 matchMedia —— 老浏览器不装；
 *   ② (hover: none) 成立 —— 触屏 / 无悬停指针，跟随没有意义；
 *   ③ (prefers-reduced-motion: reduce) —— 项目既定取向：减弱动效时
 *      一切非必要动画/位移全部关闭（面板因此平放，idle 动效也在 CSS 里停掉）。
 * 满足条件时给 <html> 打 .ak-tilt-on —— focus.css 第 21 节的 transform 只在此
 * 类存在且 prefers-reduced-motion: no-preference 时才生效，所以「没装」= 计算值 none。
 *
 * 平滑：mousemove 只记坐标；一帧一次读面板 rect、算目标，再用**临界阻尼弹簧**
 * （有质量、有速度）逼近目标角度，最后写变量。
 *   ⚠ 2026-10-10E：原是一阶指数缓动（直接按「离目标多远」缩比例）——它**没有速度**，
 *     指针一停卡片立即停，用户读成「太跟手 / 发飘、缺重量感」。改二阶弹簧后，
 *     指针停住时卡片还带一点速度滑完再收住（有惯性），起步也更慢 —— 这才是「重」。
 *     系数：OMEGA 越小越重越慢；ZETA=1 临界阻尼（不来回晃），<1 才会回弹。
 *     dt 归一（帧率无关），单帧步长封顶，后台切回不会一次跳到位。
 *
 * 暂停：
 *   · IntersectionObserver —— 面板滚出视口时目标清零（回正），不再跟随；
 *   · document.hidden —— 标签页隐藏时浏览器本就把 rAF 停到 0，这里再显式兜一层；
 *   两者都只是把目标设为 0，缓动自然把卡放平，不会「卡」在某个角度上。
 *
 * 不进 ak-activity.js 的 RERUN 列表：监听挂在 window / document 上、变量在 <html> 上，
 * 换内容对它毫无影响（面板被整棵换掉后由 bindPanel() 重新取一次、重挂观测）。
 *
 * 回退：删掉 base.html 里本文件那一行，并清掉 app.css 的 body::before/::after
 *      两条 transform/transition 与 focus.css 第 21 节即可。
 */
(function () {
  'use strict';

  var mq = window.matchMedia;
  if (!mq) return;
  if (mq('(hover: none)').matches) return;                    // ② 触屏 / 无悬停指针
  if (mq('(prefers-reduced-motion: reduce)').matches) return; // ③ 减弱动效

  var BG_AMP   = 3;      // 背景最大位移 ±3px
  var TILT     = 4;      // 主卡最大转角 ±4°（小角度，不炫技）
  var INNER    = 5;      // 卡内层反向视差 ±5px（几 px 的景深）
  var FADE     = 0.9;    // 出卡后再走多少个「半宽/半高」就回正
  var OMEGA    = 8.5;    // 弹簧自然频率（rad/s）：越小越「重」、起步越慢、越晚收住
  var ZETA     = 1.0;    // 阻尼比：1 = 临界阻尼（收住不回弹）；<1 才会来回晃
  var EPS      = 0.004;  // 到位阈值（位置，归一化单位）
  var EPS_V    = 0.02;   // 到位阈值（速度，归一化单位/秒）
  var DT_MAX   = 0.032;  // 单帧最大步长：后台切回 / 掉帧时避免一步跳到位

  var root = document.documentElement;
  root.classList.add('ak-tilt-on');

  var raf = 0, panel = null, io = null;
  var mx = 0, my = 0, hasPointer = false;   // 最近一次指针位置
  var bgX = 0, bgY = 0;                     // 背景目标位移（px）
  var tgtX = 0, tgtY = 0;                   // 主卡目标（归一化 -1..1，相对卡中心）
  var curX = 0, curY = 0;                   // 弹簧当前位置（归一化）
  var velX = 0, velY = 0;                   // 弹簧当前速度（归一化/秒）——「重量感」来自它
  var lastT = 0;                            // 上一帧时间戳（秒）
  var visible = true;                       // 面板是否在视口内

  function clamp1(v) { return v < -1 ? -1 : (v > 1 ? 1 : v); }

  /** 面板被换内容（.th-in innerHTML 整块替换）后重挂观测：节点变了就换。 */
  function bindPanel() {
    var p = document.querySelector('#outfitArea.outfit-panel');
    if (p === panel) return;
    if (io) { io.disconnect(); io = null; }
    panel = p;
    if (!panel || !window.IntersectionObserver) return;
    io = new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      /* 2026-10-10N：可见性变化的**两个方向**都要推一帧。
         原来只在「不可见」那一侧 kick()：换内容时面板被整棵替换，旧节点脱离文档
         会让观察器先报一次 isIntersecting=false（visible 被置否），新节点稍后再报回
         true —— 而那一侧没人推帧。若那一瞬正好没有 pointermove，卡片就停在平放状态
         不跟手，要等下一次移动才恢复（用户反馈「偶尔卡片随鼠标转的效果没了」，
         且提到切活动之后）。改成无条件 kick()：变成不可见 → 目标清零（回正）；
         变回可见 → 立刻按上一次指针位置重新跟上。 */
      kick();
    }, { threshold: 0 });
    io.observe(panel);
  }

  /** 写倾斜与卡内视差的 CSS 变量（只写变量，不读布局）。 */
  function writeTilt() {
    /* 鼠标在右 → 右缘往前翻（rotateY 负）；鼠标在下 → 下缘往前翻（rotateX 正） */
    root.style.setProperty('--ak-tilt-x', (curY * TILT).toFixed(2) + 'deg');
    root.style.setProperty('--ak-tilt-y', (-curX * TILT).toFixed(2) + 'deg');
    /* 卡内内容反向平移：与指针位置相反，形成「玻璃在后面、内容在前面」的景深 */
    root.style.setProperty('--ak-tilt-px', (-curX * INNER).toFixed(2) + 'px');
    root.style.setProperty('--ak-tilt-py', (-curY * INNER).toFixed(2) + 'px');
  }

  function frame(now) {
    raf = 0;

    /* dt：帧率无关。首帧 / 从静止唤醒时给一个默认步长，其后按真实间隔（封顶）。 */
    var t = (typeof now === 'number') ? now / 1000 : (lastT || 0) + 0.016;
    var dt = lastT ? Math.min(DT_MAX, t - lastT) : 0.016;
    lastT = t;
    if (dt <= 0) dt = 0.016;

    /* ① 背景：直接写最新目标（CSS 0.6s transition 负责平滑） */
    root.style.setProperty('--ak-par-x', bgX.toFixed(2) + 'px');
    root.style.setProperty('--ak-par-y', bgY.toFixed(2) + 'px');

    /* ② 主卡：先读 rect、再算目标（读→写一帧一次，避免强制布局抖动） */
    bindPanel();
    var tkx = 0, tky = 0;
    if (panel && visible && !document.hidden && hasPointer) {
      var r = panel.getBoundingClientRect();
      if (r.width > 1 && r.height > 1) {
        var kx = (mx - (r.left + r.width / 2)) / (r.width / 2);
        var ky = (my - (r.top + r.height / 2)) / (r.height / 2);
        /* 先夹到 ±1（= 卡边），再按距离衰减：卡内按比例转、卡边最大，
           出卡后 FADE 个「半宽/半高」内线性回到 0。
           ⚠ 不能拿未夹紧的 kx/ky 去乘 —— 那样鼠标越远角度越大。 */
        var d = Math.max(Math.abs(kx), Math.abs(ky));
        var fade = d <= 1 ? 1 : Math.max(0, 1 - (d - 1) / FADE);
        if (fade) { tkx = clamp1(kx) * fade; tky = clamp1(ky) * fade; }
      }
    }

    /* ③ 临界阻尼弹簧逼近目标：a = ω²·(target − pos) − 2ζω·vel。
       与一阶缓动的区别是**有速度**：指针一停，卡片仍带速度滑一小段再收住，
       起步也要克服惯性慢慢起来 —— 这正是「重量感」的来源。 */
    var k = OMEGA * OMEGA;
    var c = 2 * ZETA * OMEGA;
    velX += (k * (tkx - curX) - c * velX) * dt;
    velY += (k * (tky - curY) - c * velY) * dt;
    curX += velX * dt;
    curY += velY * dt;

    var done = Math.abs(tkx - curX) < EPS && Math.abs(tky - curY) < EPS &&
               Math.abs(velX) < EPS_V && Math.abs(velY) < EPS_V;
    if (done) { curX = tkx; curY = tky; velX = velY = 0; }
    writeTilt();
    if (!done) kick();
  }

  function kick() { if (!raf) raf = requestAnimationFrame(frame); }

  /** 目标回正并推一帧：指针离开窗口 / 失焦 / 标签页转后台时用。 */
  function toNeutral() {
    hasPointer = false;
    bgX = bgY = 0;
    kick();
  }

  window.addEventListener('pointermove', function (e) {
    hasPointer = true;
    mx = e.clientX;
    my = e.clientY;
    /* 背景归一化到整窗中心，越靠边位移越大 */
    bgX = ((e.clientX / window.innerWidth) - 0.5) * 2 * BG_AMP;
    bgY = ((e.clientY / window.innerHeight) - 0.5) * 2 * BG_AMP;
    kick();
  }, { passive: true });

  document.addEventListener('mouseleave', toNeutral);
  window.addEventListener('blur', toNeutral);
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { hasPointer = false; bgX = bgY = 0; }
    else { kick(); }
  });

  bindPanel();
})();
