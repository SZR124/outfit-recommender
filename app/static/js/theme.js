/**
 * 主题切换（浅色 / 深色）—— 2026-10-04 起两档循环
 * ------------------------------------------------------------
 * 约定
 * ----
 *   · 浅色 = 无 data-theme；深色 = data-theme="dark"
 *   · 选择存在 localStorage.theme（'light' / 'dark'）
 *   · 首次访问没有记录时**默认浅色**——浅色是本项目的主视觉，
 *     论文素材里的截图也都是浅色，深色作为可选外观。
 *   · 第三档「热舒适日报（report）」的页面已下架：这里的两档循环、
 *     base.html 的 data-theme 打点、index.html 的 report 分支都已断开，
 *     文件保留（ak-report.css / ak-scheme.js）。恢复见各文件里的注释。
 *
 * 为什么不在这里判断首屏
 * ----------------------
 * 本文件是 defer 加载的，等它执行时页面已经画过一帧，会闪一下白。
 * 因此 <head> 里有一段同步的内联脚本先打上 data-theme（见 base.html），
 * 这里只负责点击切换与图标状态。
 */
(function () {
  'use strict';

  var KEY = 'theme';
  var root = document.documentElement;
  /* 循环顺序：浅色 → 深色 → 浅色 */
  var ORDER = ['light', 'dark'];

  function current() {
    return root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function apply(theme) {
    if (theme === 'dark') {
      root.setAttribute('data-theme', theme);
    } else {
      root.removeAttribute('data-theme');
    }
    var btn = document.getElementById('themeToggle');
    if (btn) {
      var nextName = { light: '深色', dark: '浅色' }[theme];
      btn.setAttribute('aria-pressed', theme === 'light' ? 'false' : 'true');
      btn.setAttribute('title', '切换到' + nextName);
      btn.setAttribute('aria-label', btn.getAttribute('title'));
    }
    // 地址栏 / 状态栏配色跟随主题（移动端浏览器会用到）
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', theme === 'dark' ? '#15171c' : '#f6f7fc');
    }
    try {
      localStorage.setItem(KEY, theme);
    } catch (e) {
      /* 隐私模式下写不进去也无妨，本次会话仍然生效 */
    }
  }

  /* 切换动画：新画面以触点为中心画圆铺开（View Transitions API）。
     不支持的浏览器（老 Safari / 部分 WebView）直接切，不做动画——
     和关闭动效偏好时的行为一致，功能不受影响。 */
  function reveal(btn, next, x, y) {
    var root2 = document.documentElement;
    root2.style.setProperty('--ak-theme-x', x + 'px');
    root2.style.setProperty('--ak-theme-y', y + 'px');
    try {
      var t = document.startViewTransition(function () { apply(next); });
      t.ready.then(function () {
        // 半径取到「离触点最远的那个角」，圆一定铺满整屏
        var r = Math.hypot(Math.max(x, window.innerWidth - x),
                           Math.max(y, window.innerHeight - y));
        root2.animate(
          { clipPath: ['circle(0px at ' + x + 'px ' + y + 'px)',
                       'circle(' + r + 'px at ' + x + 'px ' + y + 'px)'] },
          { duration: 420, easing: 'cubic-bezier(.22,.61,.36,1)',
            pseudoElement: '::view-transition-new(root)' });
      }).catch(function () { /* 过渡被跳过：主题已经切好了 */ });
      /* 等圆形铺满整屏、快照撤掉之后再放入场，否则它会出现在旧画面的快照里 */
      t.finished.then(replayIntro).catch(replayIntro);
    } catch (e) {
      apply(next);                       // 兼容路径
    }
  }

  /* 切主题后放一遍入场动画（2026-10-23 用户要求）。
     ak-intro.js 暴露了 window.__akIntroReplay()，它会按**当前** data-theme
     换片源再播 —— 所以必须先 apply(next) 再调它。
     ⚠ 只有首页有开屏层；衣柜等页面拿不到这个函数，调用自然被跳过。
     ⚠ 若本次加载本来不该放片头（站内跳转回来），这里照样要放 ——
       用户主动点了切主题，是明确的"我要看"信号。 */
  function replayIntro() {
    if (typeof window.__akIntroReplay === 'function') window.__akIntroReplay();
  }

  function init() {
    var btn = document.getElementById('themeToggle');
    if (!btn) return;
    // 同步一次图标状态（data-theme 已由 <head> 的内联脚本设好）
    apply(current());
    btn.addEventListener('click', function (e) {
      var next = ORDER[(ORDER.indexOf(current()) + 1) % ORDER.length];
      /* 浅 ↔ 深是同一套 DOM 的即时切换，不 reload。
         （原先「进出热舒适日报」要整页 reload 的那两段，已随该主题下架删除；
           要恢复，见 base.html / index.html 顶部的注释。） */
      var reduce = window.matchMedia &&
                   window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (!document.startViewTransition || reduce) {
        apply(next);
        replayIntro();
        return;
      }
      // 键盘触发时没有坐标（detail 为 0），就以按钮中心为圆心
      var x = e.clientX, y = e.clientY;
      if (!e.detail || (x === 0 && y === 0)) {
        var b = btn.getBoundingClientRect();
        x = b.left + b.width / 2;
        y = b.top + b.height / 2;
      }
      reveal(btn, next, x, y);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
