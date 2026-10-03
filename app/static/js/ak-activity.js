/*
 * 活动状态：分段控件的滑块 + 内容区切换（仅「今日推荐」页有用）
 * ------------------------------------------------------------------
 * 交互：
 *   点某个活动档位 → 选中块**滑**到那一项（不是跳过去），同时把新内容换进来。
 *
 * 换内容的三次尝试（2026-10-03，前两版都已撤回，别走回头路）
 * ------------------------------------------------------------------
 *   ① 原地 `window.location.href = 新地址`：整页重载。实测点击→新文档 complete
 *      要 0.75–0.80s，而且**代码在跳转前先把内容区滑走**（`.ak-swap` 加
 *      `is-out-*`，`animation … both` 停在 opacity:0），那 ~0.6s 里页面是**空的**。
 *   ② `fetch` + `document.open()/write()/close()`：确实不再导航（没有新历史条目、
 *      滚动保住、没有闪帧），但它会触发**浏览器级的文档加载**——
 *      CDP 实测 Page.frameStartedLoading → domContentEventFired → loadEventFired
 *      → frameStoppedLoading，标签页会转圈、地址栏变停止按钮；
 *      而且整份文档重建会把页面状态清掉（展开的折叠块全部收起）。
 *      用户看到的仍然是「强制刷新」。
 *   ③ 现在这版：**只把 `.th-in` 里的内容换掉**（DOMParser 解析服务端 HTML →
 *      替换 shell 的 innerHTML），再把绑定在被换节点上的脚本重跑一遍。
 *      文档、`<head>`、主题、滚动、`data-theme` 全都不动，浏览器不认为发生过加载。
 *      服务端返回的是**未经 ak-layout.js 变换**的原始结构，所以重跑前要清掉
 *      shell 上的 `data-layout="ok"`，让两栏变换对新区块重做一次
 *      （对已变换的 DOM 重跑会把它自己 append 到自己里报错，所以必须换掉内容再跑）。
 *
 * 几个必须知道的点（都是实测踩出来的）
 * ------------------------------------
 *   ① `window` 与 `document` 都是同一个：监听器不会随换内容消失，所以
 *      window 级钩子只能装一次、且不能闭包旧节点（见 __akActivityHooks /
 *      __akActivityLive）。
 *   ② 需要重跑的脚本是「监听绑在节点上」的那几个（见 RERUN）；document 级
 *      委托的脚本（pending / ak-collapse / ak-confirm-drag）不能重跑，
 *      否则提交确认这类流程会执行两次；theme.js 也不能重跑——主题按钮在
 *      `.th-in` 之外没被换掉，重跑会把同一个按钮绑两次。
 *   ③ 拿不到 HTML（离线 / 5xx）、或页面结构对不上（找不到 .th-in）时，
 *      退回 `location.href` 整页跳转，功能不丢。
 *
 * 为什么地址用 replaceState 而不是 pushState
 * ----------------------------------------
 *   换内容不是一次导航，本页始终只有一条历史条目：地址跟着内容走，
 *   后退就是离开这一页。用 pushState 会多出同文档条目，而一旦后退到
 *   「另一档」的历史条目，内容并不会跟着回去（没有 popstate 参与），
 *   地址与内容就会不一致——那比刷新更难解释。
 *   代价：不能用「后退」逐档回退活动状态，分段控件本身才是那个控件。
 *
 * 回退：删掉 base.html 里 ak-activity.js 一行 + index.html 里的 .seg-glider
 *      一行即可——分段控件退回「各选项自成一个块」的旧样式，链接照旧可用。
 *
 * 防错原则：任何一环找不到节点就不接管（去掉 .seg-slide 的 .is-js 类），
 * 页面保持原样，链接本身仍然能跳转。
 */
(function () {
  'use strict';

  var seg = document.querySelector('.seg-slide');
  if (!seg) return;

  var links = Array.prototype.slice.call(seg.querySelectorAll('a'));
  if (links.length < 2) return;

  var DIR_KEY = 'ak-navdir';
  /* 点击后等多久再发请求。原来是 200ms——那是留给「选中块滑过去」的滑块动画的
     （注释原文：滑块滑完再跳转，否则动画被砍一半）。**滑块已经撤掉改成按钮了**，
     这 200ms 就只剩「点下去亮一下、然后干等」的死时间，所以归零：
     按钮的选中态是瞬时的，内容该多快就多快（实测换内容本身 ~100–200ms）。 */
  var DUR = 0;

  var reduce = !!(window.matchMedia &&
                  window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  /* ---------------- 滑块 ---------------- */
  var glider = seg.querySelector('.seg-glider');
  if (!glider) {
    glider = document.createElement('span');
    glider.className = 'seg-glider';
    glider.setAttribute('aria-hidden', 'true');
    seg.insertBefore(glider, seg.firstChild);
  }

  function currentIndex() {
    for (var i = 0; i < links.length; i++) {
      if (links[i].classList.contains('on')) return i;
    }
    return 0;
  }

  /** 把滑块贴到第 i 项上。animate=false 用于首屏定位、改窗口尺寸与字体加载完 */
  function place(i, animate) {
    var a = links[i];
    if (!a) return;
    if (!animate) seg.classList.remove('is-ready');
    glider.style.width = a.offsetWidth + 'px';
    glider.style.transform = 'translateX(' + a.offsetLeft + 'px)';
    if (!animate) {
      // 强制一次样式计算：否则「取掉 is-ready」与「加回 is-ready」会被合并进
      // 同一帧，过渡照样会跑（首屏就能看到滑块从左边滑过来）。
      void glider.offsetWidth;
      seg.classList.add('is-ready');
    }
  }

  seg.classList.add('is-js');
  place(currentIndex(), false);

  /** 窄屏这一排会横向滚动：把选中项滚进视野。首屏要立刻（不能动），点选时平滑 */
  function reveal(animate) {
    var a = links[currentIndex()];
    if (!a || seg.scrollWidth <= seg.clientWidth + 1) return;
    var left = a.offsetLeft - (seg.clientWidth - a.offsetWidth) / 2;
    seg.scrollTo({ left: Math.max(0, left),
                   behavior: (animate && !reduce) ? 'smooth' : 'auto' });
  }
  reveal(false);

  // 字体加载完成前后标签宽度会变，滑块会偏一点，再量一次
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      place(currentIndex(), false);
      reveal(false);
    }).catch(function () {});
  }

  /* ---------------- 换内容，但不换文档 ----------------
     为什么不用 document.open()/write()（上一版用过，已撤回）：
     它会触发**浏览器级的文档加载**——CDP 实测 Page.frameStartedLoading →
     domContentEventFired → loadEventFired → frameStoppedLoading，
     标签页会转圈、地址栏变停止按钮，用户看到的就是「强制刷新」。
     现在只把 .th-in 里的内容换掉，再把需要重绑的脚本跑一遍：
     文档、<head>、主题、滚动都不动，浏览器不认为发生过加载。 */

  /** 折叠块的稳定标识：**只用标题文字**（去掉数字）。
      不能用类名——类名在变换前后会变（服务端的 more/raw 会变成脚本建的 ak-fold），
      收集时在变换后的 DOM 上、恢复时在里原始 DOM 上，对不上就一条也恢复不回来。 */
  function foldKey(d) {
    var s = d.querySelector('summary');
    return s ? s.textContent.replace(/[0-9]+/g, '').trim().slice(0, 12) : '';
  }

  /* 换内容是「没有导航的加载」，但用户的操作状态不该跟着丢：
     展开的折叠块、填到一半的表单、打开的位置面板都要留在原样。
     （ak-collapse.js 的注释里也写着同一个取向：收回只是 open=false，
       DOM 不动、填到一半的内容不会丢——「真正会丢的是刷新页面」。） */
  function collectState() {
    var st = { folds: [], fields: [], locOpen: false };
    Array.prototype.forEach.call(document.querySelectorAll('details'), function (d) {
      if (d.open) st.folds.push(foldKey(d));
    });
    Array.prototype.forEach.call(
      document.querySelectorAll('.th-in input, .th-in select, .th-in textarea'),
      function (el) {
        var t = (el.type || '').toLowerCase();
        if (t === 'checkbox' || t === 'radio') {
          if (el.checked) st.fields.push([el.name, el.value]);
        } else if (!el.disabled && el.value) {
          st.fields.push([el.name, el.value]);
        }
      });
    var p = document.getElementById('locPanel');
    st.locOpen = !!(p && !p.hidden);
    return st;
  }

  function applyState(st) {
    if (!st) return;
    Array.prototype.forEach.call(document.querySelectorAll('details'), function (d) {
      if (st.folds.indexOf(foldKey(d)) >= 0) d.open = true;
    });
    st.fields.forEach(function (pair) {
      Array.prototype.forEach.call(
        document.querySelectorAll('.th-in [name="' + pair[0] + '"]'),
        function (el) {
          if (el.value !== pair[1]) return;
          if (el.type === 'checkbox' || el.type === 'radio') el.checked = true;
          else el.value = pair[1];
        });
    });
    if (st.locOpen) {
      var t = document.getElementById('locToggle');
      if (t && t.getAttribute('aria-expanded') !== 'true') t.click();
    }
  }

  /* 换完内容必须重跑的脚本——它们的监听绑在**被换掉的节点**上：
       location.js  位置面板的开关绑在 #locToggle 上
       outfit.js    候选卡的选中绑在卡片/radio 上
       ak-layout.js 两栏变换：.ak-main/.ak-aside 是它建的，必须对新区块重建
       ak-activity.js 就是本文件（分段控件换了新的）
       ak-seg-drag.js 反馈滑轴的拖动绑在 .tsv-slider 上
       ak-flash.js  闪一下提示绑在具体节点上
     不重跑的那几个（pending.js / ak-collapse.js / ak-confirm-drag.js）都是
     document 级委托、事件里现查 DOM，对换过的节点照旧有效；
     重跑它们反而会让「提交确认」这类流程执行两次。
     theme.js 也不重跑：主题按钮在 .th-in 之外，没被换掉，
     重跑会把同一个按钮绑两次，一次点击切两下 = 看着没反应。 */
  var RERUN = ['location.js', 'outfit.js', 'ak-layout.js', 'ak-activity.js',
               'ak-seg-drag.js', 'ak-flash.js'];

  /* 这些脚本的源码在页面加载后先取进内存，换内容时用**内联脚本同步执行**。
     为什么要同步：整块 DOM 重建与两栏变换必须落在同一帧里。
     如果走 <script src>（异步），浏览器会先把「还没变换过」的内容画出去一帧
     —— 主栏/副栏还没分家、`.ruler` 还在原位 —— 20~60ms 后才跳到变换后的样子，
     看起来就是「一闪一闪」。同步执行完再让浏览器绘制，中间那一帧根本不存在。
     ⚠ 缓存必须挂在 window 上：本文件每次换内容都会重跑一遍，用函数内部的变量
     会在重跑后清空 —— 于是只有第一次切换走同步路径，第二次就退回异步（踩过）。 */
  var SRC = window.__akScriptSrc || (window.__akScriptSrc = {});

  function scriptElement(name) {
    var found = null;
    Array.prototype.forEach.call(document.querySelectorAll('script[src]'), function (s) {
      var n = (s.getAttribute('src') || '').split('/').pop().split('?')[0];
      if (!found && n === name) found = s;
    });
    return found;
  }

  function prefetch() {
    RERUN.forEach(function (name) {
      var el = scriptElement(name);
      if (!el || SRC[name]) return;
      fetch(el.getAttribute('src'), { credentials: 'same-origin' })
        .then(function (r) { return r.text(); })
        .then(function (t) { SRC[name] = t; })
        .catch(function () { /* 取不到就退回异步注入 */ });
    });
  }

  function rerunScripts(done) {
    var refs = {}, names = [];
    Array.prototype.forEach.call(document.querySelectorAll('script[src]'), function (s) {
      var name = (s.getAttribute('src') || '').split('/').pop().split('?')[0];
      if (!refs[name]) refs[name] = s;
    });
    RERUN.forEach(function (n) { if (refs[n]) names.push(n); });

    var pending = 0;
    names.forEach(function (name) {
      var ref = refs[name];
      if (SRC[name] !== undefined) {
        /* 已缓存：内联脚本在 append 的瞬间**同步**执行（不产生未变换的帧） */
        var s = document.createElement('script');
        s.textContent = SRC[name];
        ref.parentNode.insertBefore(s, ref);
        return;
      }
      /* 缓存还没就绪（页面刚打开就点）：退回异步注入，行为同以前 */
      pending += 1;
      var n2 = document.createElement('script');
      n2.src = ref.getAttribute('src');
      /* async=false：动态插入的脚本默认异步、执行顺序不保证。这里必须按顺序 ——
         ak-activity.js 要先给槽加上 .is-js，ak-seg-drag.js 才找得到它去绑拖动。 */
      n2.async = false;
      n2.onload = n2.onerror = function () { if (--pending === 0) done(); };
      ref.parentNode.insertBefore(n2, ref);
    });
    if (pending === 0) done();     // 全是同步执行：变换在本任务内就完成了
  }

  /** 热阻标尺的指针位置（相对轨道左端的 px）。
      换内容前记下来，换完做 FLIP 让它"自己滑到新坐标"——用户要的那个效果。 */
  function pinRulers(prev) {
    var pinned = [];
    if (!prev) return pinned;
    Array.prototype.forEach.call(document.querySelectorAll('.ruler'), function (r) {
      var track = r.querySelector('.ruler-track');
      if (!track) return;
      Array.prototype.forEach.call(track.querySelectorAll('.ruler-mark'), function (m) {
        var key = m.classList.contains('is-base') ? 'base' : 'user';
        if (prev[key] === undefined) return;
        /* 与 innerHTML 同一次任务里设好：这一帧指针就在**旧**位置，
           不会先闪到新位置再滑回来。 */
        m.style.transition = 'none';
        m.style.left = prev[key] + 'px';
        pinned.push(m);
      });
    });
    return pinned;
  }

  /** 放开：交回 CSS 的 left: var(--p)， 由过渡滑到新坐标 */
  function releaseRulers(pinned) {
    pinned.forEach(function (m) {
      void m.offsetWidth;          // 起点已经在上面提交过，这里再稳一次
      m.style.transition = '';
      m.style.left = '';
    });
  }

  function rulerPositions() {
    var out = {};
    Array.prototype.forEach.call(document.querySelectorAll('.ruler'), function (r) {
      var track = r.querySelector('.ruler-track');
      if (!track) return;
      var x0 = track.getBoundingClientRect().left;
      Array.prototype.forEach.call(track.querySelectorAll('.ruler-mark'), function (m) {
        var key = m.classList.contains('is-base') ? 'base' : 'user';
        out[key] = Math.round((m.getBoundingClientRect().left - x0) * 100) / 100;
      });
    });
    return out;
  }

  /** 把新页的内容搬进当前文档。失败（结构对不上）就退回整页跳转。
      dir：'fwd'（往右点）/ 'back'（往左点），只用来决定入场从哪一侧进来。 */
  function applyContent(html, y, dir) {
    var shell = document.querySelector('.th-in');
    var fresh = new DOMParser().parseFromString(html, 'text/html');
    var freshShell = fresh.querySelector('.th-in');
    if (!shell || !freshShell) {           // 页面结构变了：不猜，直接整页加载
      window.location.href = window.location.href;
      return;
    }
    /* 只给**真正会变的那几块**打入场标记——必须在插入之前。
       实测（对比两份服务端 HTML）：切换活动档位时变动的只有
         · 搭配卡列表（主卡 + 「其他方案」）
         · 热阻链路 .strip 与结论句 .strip-note
         · 标尺的两枚 --p 与右端量程标签
         · 隐藏的算法明细表 details.raw
       天气、活动状态、分节标题、配件提示/穿着反馈等**完全相同**。
       上一版给除 hero 与分段控件之外的每一个顶层块都打了标记，于是"没变的地方"
       也跟着淡入/滑入，看起来像整页在动 —— 用户的原话是「理论上只有搭配那一张卡片
       和热阻求解的坐标需要动，其他地方完全可以不动」。
       标尺不在这里标记：它要的是指针"滑"到新坐标，淡入会把这个滑动盖住，
       所以交给下面的 FLIP（pinRulers/releaseRulers）。
       标记打在容器上（不是卡片本身），所以主卡与「其他方案」整块一起入场。 */
    var changed = [];
    /* #outfitArea 装的是「主卡 + 其他方案折叠区」，两者都要入场；
       兜底再退到主卡的父节点（只覆盖主卡，聊胜于无）。 */
    var holder = freshShell.querySelector('#outfitArea') ||
                 (freshShell.querySelector('.outfit') || {}).parentElement;
    if (holder) changed.push(holder);
    ['.strip', '.strip-note'].forEach(function (sel) {
      var el = freshShell.querySelector(sel);
      if (el) changed.push(el);
    });
    changed.forEach(function (el) { el.classList.add('ak-fade-in'); });
    var st = collectState();
    var rulerPrev = rulerPositions();      // 换之前的指针位置（FLIP 用）
    shell.removeAttribute('data-layout');  // 让 ak-layout.js 对新区块重做两栏变换
    shell.innerHTML = freshShell.innerHTML;
    /* 入场方向交给 focus.css：fwd 从右边进来、back 从左边（与 app.css 里
       ak-swap-in-fwd/back 同一套语义），位移只有 12px。必须与插入同一帧，
       否则先看到内容停在终点、再跳回起点滑一次（app.css 的注释里踩过这个坑）。 */
    shell.setAttribute('data-akdir', dir === 'back' ? 'back' : 'fwd');
    var pinned = pinRulers(rulerPrev);     // 与上一行同一帧：指针先落在旧位置
    /* 不要设 data-navdir：见上面 applyContent 的说明，那条动画会在内容画出去
       之后才被 .ak-swap 触发，反而制造一次闪。顺带清掉上一页的残留。 */
    document.documentElement.removeAttribute('data-navdir');
    /* 恢复状态必须等脚本重跑完（ak-layout.js 会重建折叠块，
       早恢复会被它接着覆盖掉），所以放在回调里。 */
    rerunScripts(function () {
      applyState(st);
      releaseRulers(pinned);               // 指针滑到新坐标
      window.scrollTo(0, y);
    });
  }

  /** 取新页 → 换内容。失败退回整页跳转。 */
  var seq = 0;                     // 每次请求一个序号：后到的意图作废先到的
  function swapTo(url, dir) {
    var my = ++seq;
    /* 方向只对「下一次真正的页面加载」有用（比如用户随后按 F5）：
       那时 base.html 的 <head> 脚本会读到它、在首次绘制前打到 html[data-navdir]，
       内容区的横滑入场才会从头播；换内容这条路径不播（见 applyContent 里的说明）。 */
    try { sessionStorage.setItem(DIR_KEY, dir); } catch (err) { /* 隐私模式 */ }

    fetch(url, { credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.text();
      })
      .then(function (html) {
        if (my !== seq) return;    // 期间又点了别的档位：这次作废，别把旧内容写回去
        /* 位置在写入前一刻取，才是用户真正看到的滚动位置。 */
        setTimeout(function () {
          if (my !== seq) return;
          applyContent(html, window.scrollY, dir);
        }, 0);
      })
      .catch(function () {
        if (my !== seq) return;
        window.location.href = url;      // 约束③：拿不到就整页跳转，功能不丢
      });
  }

  /* 约束②：window 跨文档重建保留，这里的钩子只能装一次，
     而且必须通过 __akActivityLive 取**当前**这一轮的节点，
     不能闭包住旧文档里的滑块。
     （不装 popstate：见文件头部——document.open 之后后退不会触发它，
       而 replaceState 让本页只有一条历史条目，也无需它。） */
  if (!window.__akActivityHooks) {
    window.__akActivityHooks = true;

    window.addEventListener('resize', function () {
      var live = window.__akActivityLive;
      if (!live) return;
      live.place(live.currentIndex(), false);
      live.reveal(false);
    }, { passive: true });
  }
  window.__akActivityLive = { place: place, reveal: reveal, currentIndex: currentIndex };

  /* 预热：把这 6 个脚本的源码取进内存，换内容时才能同步执行。
     必须等 DOMContentLoaded 之后再取：本文件执行时，排在它**后面**的
     ak-seg-drag.js / ak-flash.js 两个 <script> 标签还没被解析进 DOM，
     这时按名字去找会返回 null，那两个就永远预热不到（实测缓存里只有 4 个）。
     取的是**命中 HTTP 缓存**的读（这些脚本页面本来就已加载），几个毫秒、不占带宽；
     取不到就自动退回异步注入（功能不受影响）。只预热一次（本文件会被重跑）。 */
  function prefetchOnce() {
    if (window.__akPrefetched) return;
    window.__akPrefetched = true;
    prefetch();
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', prefetchOnce, { once: true });
  } else {
    prefetchOnce();
  }

  /* ---------------- 点选 ---------------- */
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a') : null;
    if (!a || !seg.contains(a)) return;
    // 中键 / Ctrl+点击等「新标签页打开」的意图交给浏览器自己处理
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button > 0) return;

    var idx = links.indexOf(a);
    var cur = currentIndex();
    if (idx < 0) return;
    e.preventDefault();
    if (idx === cur) return;                    // 点的就是当前档位：不折腾

    var dir = idx > cur ? 'fwd' : 'back';

    // 高亮跟着走：文字色立即变，底块由滑块滑过去（背景块已经在滑块上）
    links[cur].classList.remove('on');
    a.classList.add('on');
    place(idx, true);
    reveal(true);                              // 选中的滚进视野，否则滑块滑到看不见处

    /* 不再把内容区滑走（`.ak-swap.is-out-*`）：那一步会在等服务端的那段时间里
       把页面抹成空白，正是「像强制刷新」的来源。旧内容留在屏幕上，
       直到新内容就绪；新内容的入场动画也不播（理由见 applyContent 里那段）——
       只保留「选中块滑过去」这 200ms 作为切换反馈。 */
    var url = new URL(window.location.href);
    url.searchParams.set('activity', a.getAttribute('data-value'));
    var href = url.toString();

    /* 地址在**点击这一刻**就改（不是等内容换完）：
       history.replaceState 会让浏览器记一次「同文档导航」（CDP 实测
       Page.navigatedWithinDocument + frameStartedLoading/StoppedLoading），
       若与「整块内容重建 + 重绘」撞在同一瞬间，重绘期间那一帧最容易被看成
       「所有图标闪一下」。挪到点击这一刻，此时画面还没动，导航事件不表现。
       顺带：万一 fetch 失败退回整页跳转，地址也已经是目标地址，一致。 */
    try { history.replaceState(null, '', href); } catch (err) { /* 忽略 */ }

    /* 连点不拦。200ms 内再点别的档位照样生效：swapTo 里用序号作废先前那次，
       滑块与高亮也立刻跟着走——拦下来会让用户以为控件卡住了。 */
    if (reduce) {
      swapTo(href, dir);            // 减弱动效：不等滑块动画，立刻换
      return;
    }
    setTimeout(function () { swapTo(href, dir); }, DUR);
  });
})();
