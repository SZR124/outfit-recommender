/*
 * 背景鼠标视差 + 主卡微转（2026-10-03 视差 / 2026-10-10 加主卡）
 * ------------------------------------------------------------------
 * 鼠标在窗口里移动时：
 *   · 把 ±3px 写进 <html> 的 --ak-par-x / --ak-par-y，由 app.css 与 ak-theme.css
 *     施加到 body::before / body::after 两层背景上（内容层不动，0.6s 过渡抹平）；
 *   · 把 ±3° 写进 --ak-tilt-x / --ak-tilt-y，由 focus.css 第 21 节施加到主卡
 *     (.outfit.outfit-first) 上：从卡中心指向鼠标的那一侧往前翻一点。
 *     出卡之后按距离衰减 —— 鼠标移到副栏或页脚时卡会回到平放，而不是一直斜着。
 *
 * 三个不上车的条件，都在这里一次性判定：
 *   ① 没有 matchMedia —— 老浏览器不装；
 *   ② (pointer: fine) 不成立 —— 触屏/无精确指针，视差没有意义；
 *   ③ (prefers-reduced-motion: reduce) —— 项目既定取向：减弱动效时
 *      一切非必要动画/位移全部关闭。
 * 不进 ak-activity.js 的 RERUN 列表：监听挂在 window 上、变量在 <html> 上，
 * 换内容对它毫无影响（主卡被换掉后会自动重新取一次），重跑只会白装一份监听。
 *
 * 读写分离：mousemove 里**只记坐标**（不读布局），rect 读取与变量写入都放在
 * requestAnimationFrame 里、一帧一次、顺序是先读后写 —— 避免 mousemove 频率
 * （每秒上百次）的强制布局抖动。
 *
 * 回退：删掉 base.html 里本文件那一行，并清掉 app.css 的 body::before/::after
 *      两条 transform/transition 与 focus.css 第 21 节即可。
 */
(function () {
  'use strict';

  var mq = window.matchMedia;
  if (!mq) return;
  if (!mq('(pointer: fine)').matches) return;
  if (mq('(prefers-reduced-motion: reduce)').matches) return;

  var AMP = 3;               // 背景最大位移 ±3px：看得出「活」但不抢内容
  var TILT = 3;              // 主卡最大转角 ±3°：轻微，不炫技
  var FADE = 0.9;            // 出卡后再走多少个「半宽/半高」就回正
  var raf = 0, tx = 0, ty = 0, mx = 0, my = 0;
  var card = null;

  function reset() {
    var s = document.documentElement.style;
    s.setProperty('--ak-tilt-x', '0deg');
    s.setProperty('--ak-tilt-y', '0deg');
  }

  window.addEventListener('mousemove', function (e) {
    /* 归一化到 -1..1 再乘幅度：窗口中心不动，越靠边位移越大 */
    tx = ((e.clientX / window.innerWidth) - 0.5) * 2 * AMP;
    ty = ((e.clientY / window.innerHeight) - 0.5) * 2 * AMP;
    mx = e.clientX;
    my = e.clientY;
    if (raf) return;         // 一帧最多写一次，mousemove 频率远高于 60fps
    raf = requestAnimationFrame(function () {
      raf = 0;
      var s = document.documentElement.style;
      s.setProperty('--ak-par-x', tx.toFixed(2) + 'px');
      s.setProperty('--ak-par-y', ty.toFixed(2) + 'px');

      /* 主卡微转：先读 rect，再写角度（一帧一次，读→写） */
      if (!card || !card.isConnected) card = document.querySelector('.outfit-first');
      if (!card) return;
      var r = card.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) return;
      var kx = (mx - (r.left + r.width / 2)) / (r.width / 2);
      var ky = (my - (r.top + r.height / 2)) / (r.height / 2);
      /* 先夹到 ±1（= 卡边），再按距离衰减：卡内按比例转、卡边最大，
         出卡后 FADE 个「半宽/半高」内线性回到 0。
         ⚠ 不能拿未夹紧的 kx/ky 去乘 —— 那样鼠标越远角度越大（实测副栏处 2.54°）。 */
      var ux = Math.max(-1, Math.min(1, kx));
      var uy = Math.max(-1, Math.min(1, ky));
      var d = Math.max(Math.abs(kx), Math.abs(ky));
      var fade = d <= 1 ? 1 : Math.max(0, 1 - (d - 1) / FADE);
      if (!fade) { reset(); return; }
      /* 鼠标在下 → 下缘往前翻（rotateX 正）；鼠标在右 → 右缘往前翻（rotateY 负） */
      s.setProperty('--ak-tilt-x', (uy * TILT * fade).toFixed(2) + 'deg');
      s.setProperty('--ak-tilt-y', (-ux * TILT * fade).toFixed(2) + 'deg');
    });
  }, { passive: true });

  /* 指针离开窗口 → 回正，否则会停在最后那个角度上 */
  document.addEventListener('mouseleave', reset);
  window.addEventListener('blur', reset);
})();
