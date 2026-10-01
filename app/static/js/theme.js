/**
 * 主题切换（浅色 / 深色）
 * ------------------------------------------------------------
 * 约定
 * ----
 *   · 深色 = <html data-theme="dark">，样式见 ak-theme.css 末尾的深色块
 *   · 选择存在 localStorage.theme（'light' / 'dark'）
 *   · 首次访问没有记录时**默认浅色**——浅色是本项目的主视觉，
 *     论文素材里的截图也都是浅色，深色作为可选外观。
 *     若想让系统偏好说了算，把下面 initial() 里的 FALLBACK 改成 'system'。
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

  function current() {
    return root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function apply(theme) {
    if (theme === 'dark') {
      root.setAttribute('data-theme', 'dark');
    } else {
      root.removeAttribute('data-theme');
    }
    var btn = document.getElementById('themeToggle');
    if (btn) {
      btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
      btn.setAttribute('title', theme === 'dark' ? '切换到浅色' : '切换到深色');
      btn.setAttribute('aria-label', btn.getAttribute('title'));
    }
    // 地址栏 / 状态栏配色跟随主题（移动端浏览器会用到）
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#15171c' : '#f6f7fc');
    try {
      localStorage.setItem(KEY, theme);
    } catch (e) {
      /* 隐私模式下写不进去也无妨，本次会话仍然生效 */
    }
  }

  function init() {
    var btn = document.getElementById('themeToggle');
    if (!btn) return;
    // 同步一次图标状态（data-theme 已由 <head> 的内联脚本设好）
    apply(current());
    btn.addEventListener('click', function () {
      apply(current() === 'dark' ? 'light' : 'dark');
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
