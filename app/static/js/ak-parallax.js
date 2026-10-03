/*
 * 背景鼠标视差（2026-10-03）
 * ------------------------------------------------------------------
 * 鼠标在窗口里移动时，把 ±3px 写进 <html> 的 --ak-par-x / --ak-par-y，
 * 由 app.css 里的 transform 施加到 body::before / body::after 两层背景上
 * （浅色 = 几何底图，深色 = 渐变+点阵 / 等高线地形）。内容层不动，
 * 只有背景「跟着视线」轻移，0.6s 过渡把离散的鼠标事件抹平。

 * 三个不上车的条件，都在这里一次性判定：
 *   ① 没有 matchMedia —— 老浏览器不装；
 *   ② (pointer: fine) 不成立 —— 触屏/无精确指针，视差没有意义；
 *   ③ (prefers-reduced-motion: reduce) —— 项目既定取向：减弱动效时
 *      一切非必要动画/位移全部关闭。
 * 不进 ak-activity.js 的 RERUN 列表：监听挂在 window 上、变量在 <html>
 * 上，换内容对它毫无影响，重跑只会白装一份监听。
 *
 * 回退：删掉 base.html 里本文件那一行 + app.css 里
 *      body::before/::after 的 transform/transition 两条声明即可。
 */
(function () {
  'use strict';

  var mq = window.matchMedia;
  if (!mq) return;
  if (!mq('(pointer: fine)').matches) return;
  if (mq('(prefers-reduced-motion: reduce)').matches) return;

  var AMP = 3;               // 最大位移 ±3px：看得出「活」但不抢内容
  var raf = 0, tx = 0, ty = 0;

  window.addEventListener('mousemove', function (e) {
    /* 归一化到 -1..1 再乘幅度：窗口中心不动，越靠边位移越大 */
    tx = ((e.clientX / window.innerWidth) - 0.5) * 2 * AMP;
    ty = ((e.clientY / window.innerHeight) - 0.5) * 2 * AMP;
    if (raf) return;         // 一帧最多写一次，mousemove 频率远高于 60fps
    raf = requestAnimationFrame(function () {
      raf = 0;
      var s = document.documentElement.style;
      s.setProperty('--ak-par-x', tx.toFixed(2) + 'px');
      s.setProperty('--ak-par-y', ty.toFixed(2) + 'px');
    });
  }, { passive: true });
})();
