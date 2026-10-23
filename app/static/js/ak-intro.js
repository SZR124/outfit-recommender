/*
 * 启动页（浅色：冷嘎措 湖面升起→雪山 ／ 深色：赛里木湖 日出前水面）
 * ------------------------------------------------------------------
 * 播放时机（用户定的）：
 *   · **首次进入站点**（新开标签、直接访问）→ 放；
 *   · **刷新**（F5 / Ctrl+R）→ 放；
 *   · **站内跳转**（衣柜 → 推荐 这类）→ **不放**；
 *   · **切换深浅主题** → 放（2026-10-23 用户要求「入场动画也加到切换深浅」）。
 *   · 点任意处 / 按任意键 / 聚焦「跳过」按钮 → 立即结束；
 *   · 视频播完（ended）自动淡出。
 *
 * 怎么区分前三者：
 *   performance.getEntriesByType('navigation')[0].type 给出本次加载的性质
 *     'navigate' 地址栏输入/点链接 · 'reload' 刷新 · 'back_forward' 前进后退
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
 * 重放（切主题用）：
 *   dismiss() 只是把层隐藏（摘 is-ready）并暂停视频，**不从 DOM 移除**，
 *   所以重放的成本很低。对外暴露 window.__akIntroReplay()，theme.js 在应用完
 *   新主题后调用；本文件按当前 data-theme 换片源，因此切主题放的永远是
 *   新主题那条片子。
 *   ⚠ 重放前要把 is-ready / is-done 全摘掉、强制一次重排（void offsetWidth）
 *     再加回来 —— 否则 display:none → grid 之间浏览器不一定重启动画，
 *     文案会直接定格在结束状态。
 *
 * ⚠ 本文件不在 ak-activity.js 的 RERUN 名单里：它只在首屏跑一次，
 *   换内容时启动页早已收走，重跑毫无意义。
 */
(function () {
  'use strict';

  var MAX_MS = 14000;             // 兜底：最多挡 14 秒，之后无条件放行
  var SEEN_KEY = 'akIntroSeen';   // sessionStorage：本次会话是否已播过
  var FADE_MS = 700;              // 与 CSS 的淡出时长对应
  /* 片尾提前量：视频结束前这么久就开始淡出（用户：「最后动画结束到卡片出现
     没有完全连贯，动画多了几帧」）。
     原先是等 ended 才淡出 → 最后那帧要冻约 0.7s 才动，读起来像"卡住了"。
     现在让片子的最后一小段与页面的淡入同时进行：末帧 == 页面底图（同源），
     所以交叉过程几乎看不出来，卡片是"逐渐显影"而不是"啪"地出现。 */
  var OUT_LEAD_MS = 550;          // 片尾提前量：视频结束前这么久开始淡出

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

    if (type === 'reload') return true;         // 刷新：用户明确要求"刷新也放"
    if (type === 'back_forward') return false;  // 前进/后退：不放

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

    var state = null;   // 当前这一轮：{ done, maxTimer, onKey }

    function currentTheme() {
      return document.documentElement.getAttribute('data-theme') === 'dark'
        ? 'dark' : 'light';
    }

    function dismiss() {
      var s = state;
      if (!s || s.done) return;
      s.done = true;
      state = null;
      window.clearTimeout(s.maxTimer);
      document.removeEventListener('keydown', s.onKey);
      layer.classList.add('is-done');
      // 淡出后停止解码、移出可访问树、隐藏层，别让它继续吃资源
      window.setTimeout(function () {
        try { video.pause(); } catch (e) { /* 已卸载 */ }
        layer.setAttribute('aria-hidden', 'true');
        layer.removeAttribute('aria-modal');
        layer.classList.remove('is-ready');   // display:none，彻底不占屏
        layer.classList.remove('is-done');    // 复位，供下一次重放
      }, FADE_MS);
    }

    /* ---- 三步拆开，好让「切主题的圆形展开」直接把入场揭开（2026-10-23）----
       prepare(theme) → 只把该主题的片子设上 src 并解码出第一帧，画面上什么都不变
       show()         → 让入场层显示（视频停在第 0 帧）
       start()        → 起播 + 挂跳过/超时
       begin()        → 上面三步连做（普通加载路径与无 VT 的兼容路径用它） */

    /** 预解码：解析出"可以画第一帧"就 resolve。超时 1.5s 也放行。 */
    function prepare(theme) {
      return new Promise(function (resolve) {
        var want = theme || currentTheme();
        var src = video.getAttribute('data-src-' + want);
        if (!src) { resolve(false); return; }
        if (video.getAttribute('src') === src && video.readyState >= 2) { resolve(true); return; }

        var settled = false;
        function done(ok) {
          if (settled) return;
          settled = true;
          video.removeEventListener('loadeddata', onData);
          video.removeEventListener('error', onErr);
          window.clearTimeout(timer);
          resolve(ok);
        }
        function onData() { done(true); }
        function onErr() { done(false); }
        var timer = window.setTimeout(function () { done(video.readyState >= 2); }, 900);

        video.addEventListener('loadeddata', onData, { once: true });
        video.addEventListener('error', onErr, { once: true });
        video.setAttribute('src', src);
        /* preload="none" 的元素要靠显式 load() 才会去取流 */
        try { video.load(); } catch (e) { done(false); }
      });
    }

    /** 显示入场层（视频停在第 0 帧）。复位 + 强制重排，保证 CSS 动画从头播。 */
    function show() {
      layer.classList.remove('is-done', 'is-ready');
      layer.removeAttribute('aria-hidden');
      layer.setAttribute('aria-modal', 'true');
      void layer.offsetWidth;
      layer.classList.add('is-ready');
    }

    /** 起播 + 挂跳过/超时。不碰 src（由 prepare 或 begin 负责）。 */
    function start() {
      var s = { done: false, maxTimer: 0, onKey: null };
      state = s;
      s.maxTimer = window.setTimeout(dismiss, MAX_MS);
      s.onKey = function () { dismiss(); };
      document.addEventListener('keydown', s.onKey);

      if (skip) { try { skip.focus({ preventScroll: true }); } catch (e) { skip.focus(); } }

      /* autoplay 被浏览器策略拦掉时（虽然 muted 基本都会放行）也要能进 */
      var p = video.play && video.play();
      if (p && p.catch) p.catch(function () { /* 交给 ended / 超时兜底 */ });
    }

    function begin() {
      if (state) dismiss();           // 正在放就先收掉，重新来
      /* ⚠ 顺序很重要：**先把源解出来，再 show()**。
         早先写成 show() → start() → prepare()：start() 里那次 play() 发生在
         src 还没设的时候，真浏览器上会先黑一帧、甚至触发一次 error 事件，
         而 error 是绑着 dismiss 的 —— 结果就是"入场动画一闪即没"。
         现在 prepare 最多等 0.9s，等不到也照样 show() 放行（宁可有画面没首帧，
         也不能不出场）。 */
      var go = function () {
        show();
        start();
      };
      prepare().then(function () {
        try { video.currentTime = 0; } catch (e) { /* 忽略 */ }
        go();
      }, go);
    }

    /* 片尾提前淡出：不在 ended 那一刻才动，而是最后 0.55s 就开始。
       timeupdate 约 4 次/秒，粒度够用；ended 仍保留作兜底（例如 seek 到最后）。 */
    video.addEventListener('timeupdate', function () {
      if (!state || state.done) return;
      var d = video.duration;
      if (!d || !isFinite(d)) return;
      if (d - video.currentTime <= OUT_LEAD_MS / 1000) dismiss();
    });

    /* 这些监听绑一次就够：dismiss() 自己判断有没有在放 */
    /* 只有真的设过源之后的 error 才算"片子坏了"。
       begin() 早期若在无源状态下被触发过一次 error 就把入场收掉，
       表现就是"入场动画不见了" —— 这里加一道守卫。 */
    video.addEventListener('error', function () {
      if (video.getAttribute('src')) dismiss();
    });
    video.addEventListener('ended', dismiss);
    layer.addEventListener('click', dismiss);
    if (skip) {
      skip.addEventListener('click', function (e) { e.stopPropagation(); dismiss(); });
    }

    /* 对外暴露重放入口（theme.js 在切完主题后调用）。
       即使本次不该放片头也要暴露 —— 用户点切主题时仍然要看到入场。 */
    window.__akIntroReplay = begin;
    /* 供 theme.js 把「圆形展开」与入场接成一次动画 */
    window.__akIntroPrepare = prepare;
    window.__akIntroShow = show;
    window.__akIntroStart = start;

    if (shouldPlay()) {
      markSeen();
      begin();
    }
  });
})();
