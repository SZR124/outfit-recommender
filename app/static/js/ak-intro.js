/*
 * 启动页（冷嘎措：湖面升起 → 雪山全景）
 * ------------------------------------------------------------------
 * 行为（用户定的三条）：
 *   · 每次进站都放 —— 不做 sessionStorage 记忆；
 *   · 点任意处 / 按任意键 / 聚焦「跳过」按钮 → 立即结束；
 *   · 视频播完（ended）自动淡出。
 *
 * 三个"不显示"的条件，一次判掉：
 *   ① prefers-reduced-motion: reduce —— 全屏动画对晕动症是明确不适源，
 *      项目纪律也是"减弱动效时关掉一切非必要动画"；
 *   ② 视频元素或源缺失（模板改动/文件没部署）—— 直接放行页面，
 *      绝不能因为一个装饰层把系统锁在门外；
 *   ③ document.hidden 且视频一直没就绪 —— 见下面的超时兜底。
 *
 * ⚠ 兜底超时 MAX_MS：视频若因任何原因既不 ended 也不报错（例如后台标签页
 *   暂停解码），不能让用户永远卡在开屏。超过这个时间强制收走。
 *   成片实测 10.0s，给到 14s 富余。
 * ⚠ 本文件不在 ak-activity.js 的 RERUN 名单里：它只在首屏跑一次，
 *   换内容时启动页早已收走，重跑毫无意义。
 */
(function () {
  'use strict';

  var MAX_MS = 14000;      // 兜底：最多挡 14 秒，之后无条件放行

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  ready(function () {
    var layer = document.getElementById('akIntro');
    var video = document.getElementById('akIntroVideo');
    var skip = document.getElementById('akIntroSkip');
    if (!layer || !video || !video.canPlayType || !video.querySelector) return;
    if (!layer.parentNode) return;

    var mq = window.matchMedia;
    if (mq && mq('(prefers-reduced-motion: reduce)').matches) { dismiss(); return; }

    var done = false;

    function dismiss() {
      if (done) return;
      done = true;
      layer.classList.add('is-done');
      // 淡出后停止解码并移出可访问树，别让它继续吃资源
      window.setTimeout(function () {
        try { video.pause(); } catch (e) { /* 已卸载 */ }
        layer.setAttribute('aria-hidden', 'true');
        layer.removeAttribute('aria-modal');
      }, 760);
    }

    /* 源加载失败也要放行，不能卡住 */
    video.addEventListener('error', dismiss);
    video.addEventListener('ended', dismiss);
    window.setTimeout(dismiss, MAX_MS);          // 兜底

    /* 点击任意处 / 键盘任意键跳过 */
    layer.addEventListener('click', dismiss);
    document.addEventListener('keydown', function onKey(e) {
      if (done) { document.removeEventListener('keydown', onKey); return; }
      dismiss();
      document.removeEventListener('keydown', onKey);
    });
    if (skip) {
      skip.addEventListener('click', function (e) { e.stopPropagation(); dismiss(); });
      try { skip.focus({ preventScroll: true }); } catch (e) { skip.focus(); }
    }

    /* autoplay 被浏览器策略拦掉时（虽然 muted 基本都会放行）也要能进 */
    var p = video.play && video.play();
    if (p && p.catch) p.catch(function () { /* 交给 ended/超时兜底 */ });
  });
})();
