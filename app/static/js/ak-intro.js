/*
 * 启动页（冷嘎措：湖面升起 → 雪山全景）
 * ------------------------------------------------------------------
 * 播放时机（用户定的）：
 *   · **首次进入站点**（新开标签、直接访问）→ 放；
 *   · **刷新**（F5 / Ctrl+R）→ 放；
 *   · **站内跳转**（衣柜 → 推荐 这类）→ **不放**。
 *   · 点任意处 / 按任意键 / 聚焦「跳过」按钮 → 立即结束；
 *   · 视频播完（ended）自动淡出。
 *
 * 怎么区分这三者：
 *   performance.getEntriesByType('navigation')[0].type 给出本次加载的性质
 *     'navigate'      地址栏输入 / 点链接
 *     'reload'        刷新
 *     'back_forward'  前进后退
 *   光靠它不行 —— 「点链接」和「首次访问」都是 'navigate'。
 *   所以再配一个 sessionStorage 标记：本次会话已经放过就记一笔。
 *   ⇒ 首次访问：无标记 → 放，并记标记
 *   ⇒ 刷新：type='reload' 无论如何放（即使有标记）
 *   ⇒ 站内跳转：有标记 + type='navigate' → 不放
 *   ⇒ 前进后退：不放（用户不会期望退回首页再看一遍片头）
 *
 * 三个"不显示"的条件，一次判掉：
 *   ① prefers-reduced-motion: reduce —— 全屏动画对晕动症是明确不适源，
 *      项目纪律也是"减弱动效时关掉一切非必要动画"；
 *   ② 视频元素缺失 / 源加载失败 —— 直接放行页面，绝不能让装饰层把系统锁在门外；
 *   ③ 兜底超时 MAX_MS：视频若既不 ended 也不报错（如后台标签页暂停解码），
 *      不能让用户永远卡在开屏。
 *
 * ⚠ 显示/隐藏由 CSS 的 .is-ready / .is-done 两个类控制（默认 display:none）。
 *   本文件在 body 末尾执行，所以"默认不可见"能避免站内跳转时的闪一下遮罩。
 * ⚠ 本文件不在 ak-activity.js 的 RERUN 名单里：它只在首屏跑一次，
 *   换内容时启动页早已收走，重跑毫无意义。
 */
(function () {
  'use strict';

  var MAX_MS = 14000;             // 兜底：最多挡 14 秒，之后无条件放行
  var SEEN_KEY = 'akIntroSeen';   // sessionStorage：本次会话是否已播过

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  /** 本次加载该不该放片头。纯读，不写状态。 */
  function shouldPlay() {
    var type = '';
    try {
      var nav = performance.getEntriesByType &&
                performance.getEntriesByType('navigation')[0];
      type = nav && nav.type ? nav.type : '';
    } catch (e) { /* 老浏览器没有 navigation timing */ }

    // 刷新：用户明确要求"刷新也放"，优先级最高
    if (type === 'reload') return true;
    // 前进/后退：不放
    if (type === 'back_forward') return false;

    var seen = false;
    try { seen = sessionStorage.getItem(SEEN_KEY) === '1'; } catch (e) { seen = false; }
    return !seen;
  }

  function markSeen() {
    try { sessionStorage.setItem(SEEN_KEY, '1'); } catch (e) { /* 隐私模式 */ }
  }

  ready(function () {
    var layer = document.getElementById('akIntro');
    var video = document.getElementById('akIntroVideo');
    var skip = document.getElementById('akIntroSkip');
    if (!layer || !video || !video.canPlayType) return;

    var mq = window.matchMedia;
    if (mq && mq('(prefers-reduced-motion: reduce)').matches) return;

    if (!shouldPlay()) {
      /* 不放片头（站内跳转回来 / 本次会话已看过 / 减少动效）时，背景循环视频
         也必须立刻开始 —— 否则它会一直等 ak:intro-end，干等 12s 兜底定时器。
         ⚠ 除了派发事件，还在 <html> 上留一个持久标记：脚本顺序不保证
         ak-bg-loop.js 已经绑好监听，漏掉事件时它靠这个标记补上。 */
      document.documentElement.setAttribute('data-ak-intro', 'done');
      try {
        document.dispatchEvent(new CustomEvent('ak:intro-end', { detail: { skipped: true } }));
      } catch (e) {}
      return;
    }

    /* 按主题选片源：深色 = 赛里木湖日出，浅色 = 冷嘎措雪山。
       ⚠ 在这里才设 src —— 模板里只有 data-src-*，所以站内跳转/不放片头时
         浏览器一个字节都不会去拉（两条片源各 18~19MB）。
       ⚠ data-theme 由 base.html 的 <head> 内联脚本在首绘前就打到 <html> 上，
         这里读到的一定是最终主题，不会出现"先放错片"再切换。 */
    var theme = document.documentElement.getAttribute('data-theme') === 'dark'
      ? 'dark' : 'light';
    var src = video.getAttribute('data-src-' + theme);
    if (src) video.setAttribute('src', src);

    markSeen();
    layer.classList.add('is-ready');

    var done = false;

    function dismiss() {
    /* 通知背景循环层：片头放完了，可以起播（见 js/ak-bg-loop.js）。
       循环段首帧 == 片头加速段末帧，所以此刻接手是连续的。
       detail.skipped 区分"看完了"和"被跳过"，目前两者都起播。 */
    try {
      document.documentElement.setAttribute('data-ak-intro', 'done');
      document.dispatchEvent(new CustomEvent('ak:intro-end', { detail: { skipped: false } }));
    } catch (e) {}
      if (done) return;
      done = true;
      layer.classList.add('is-done');
      // 淡出后停止解码、移出可访问树、整层撤掉，别让它继续吃资源
      window.setTimeout(function () {
        try { video.pause(); } catch (e) { /* 已卸载 */ }
        layer.setAttribute('aria-hidden', 'true');
        layer.removeAttribute('aria-modal');
        layer.classList.remove('is-ready');   // display:none，彻底不占屏
      }, 760);
    }

    /* 源加载失败也要放行，不能卡住 */
    video.addEventListener('error', dismiss);
    video.addEventListener('ended', dismiss);
    window.setTimeout(dismiss, MAX_MS);          // 兜底

    /* 点击任意处 / 键盘任意键跳过 */
    layer.addEventListener('click', dismiss);
    document.addEventListener('keydown', function onKey() {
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
    if (p && p.catch) p.catch(function () { /* 交给 ended / 超时兜底 */ });
  });
})();
