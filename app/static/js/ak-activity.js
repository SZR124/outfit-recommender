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
 * 泛化与读数滚动（2026-10-03）
 * ------------------------------------------------------------------
 *   本脚本不再只管「活动状态」：凡 .th-in 里带 data-akswap 的链接
 *   （现在是 daynav 日期行）都走同一套换内容机制。方向按链接在**自己
 *   容器内**的序号算，URL 参数从 data-param 现取。
 *   换内容**不打任何容器入场动画**（用户两次反馈定下的分寸）：
 *   内容直接就位，动的只有数字滚动、chip 错峰、进度条填充、标尺 FLIP。
 *
 *   读数滚动（count-up）与标尺 FLIP 同一套三段式：换之前 countSnapshot()
 *   采旧值 → 插入同一帧 pinCounts() 把新读数摁在旧值上 → rerun 回调里
 *   releaseCounts() 起 ~560ms easeOutCubic 滚到终值，终值落回服务端原文
 *   （含正负号与小数位格式）。模板给参与滚动的读数包了
 *   [data-count-key][data-count][data-dec]；折叠区/明细表里的数字一律没有。
 *   首屏没有 snapshot（不滚），prefers-reduced-motion 下直接落终值。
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

  /* 认领两类链接：分段控件（活动状态）+ daynav（a[data-akswap]，模板里打的标记）。
     2026-10-03 泛化：原来只认 .seg-slide，日期切换走 base.html 的整页跳转；
     现在两者共用下面的换内容机制（URL 参数、方向、变化块按各自 data-param 区分）。
     没有 .seg-slide 的页面（衣柜）若也没有 data-akswap，整体不接管。 */
  var links = [];
  if (seg) links = links.concat(Array.prototype.slice.call(seg.querySelectorAll('a')));
  links = links.concat(Array.prototype.slice.call(
    document.querySelectorAll('.th-in a[data-param][data-akswap]')));
  if (!links.length) return;

  /* base.html 的 data-param 跳转处理器比本脚本先注册、点击时先执行，
     必须靠这个属性让它给换内容让路；脚本没加载成功时属性不存在，
     链接退回参数保全的整页跳转（渐进增强，功能不丢）。 */
  document.documentElement.setAttribute('data-akswap-js', '');

  var DIR_KEY = 'ak-navdir';
  /* 点击后等多久再发请求。原来是 200ms——那是留给「选中块滑过去」的滑块动画的
     （注释原文：滑块滑完再跳转，否则动画被砍一半）。**滑块已经撤掉改成按钮了**，
     这 200ms 就只剩「点下去亮一下、然后干等」的死时间，所以归零：
     按钮的选中态是瞬时的，内容该多快就多快（实测换内容本身 ~100–200ms）。 */
  var DUR = 0;

  var reduce = !!(window.matchMedia &&
                  window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  /* ---------------- 滑块 ---------------- */
  var glider = seg && seg.querySelector('.seg-glider');
  if (seg && !glider) {
    glider = document.createElement('span');
    glider.className = 'seg-glider';
    glider.setAttribute('aria-hidden', 'true');
    seg.insertBefore(glider, seg.firstChild);
  }

  /** 分段控件里当前选中项的序号——滑块专用，与 daynav 无关（所以查 seg 自己） */
  function currentIndex() {
    if (!seg) return 0;
    var arr = seg.querySelectorAll('a');
    for (var i = 0; i < arr.length; i++) {
      if (arr[i].classList.contains('on')) return i;
    }
    return 0;
  }

  /** 点击链接所在容器（.seg-slide / daynav）里的那组认领链接 */
  function groupLinks(container) {
    return links.filter(function (l) { return l.parentNode === container; });
  }

  /** 该容器里当前选中（.on）的序号；没有就 0 */
  function groupCurrent(arr) {
    for (var i = 0; i < arr.length; i++) {
      if (arr[i].classList.contains('on')) return i;
    }
    return 0;
  }

  /** 把滑块贴到第 i 项上。animate=false 用于首屏定位、改窗口尺寸与字体加载完 */
  function place(i, animate) {
    if (!seg) return;                      // 滑块只属于分段控件，daynav 没有
    var a = seg.querySelectorAll('a')[i];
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

  if (seg) seg.classList.add('is-js');
  place(currentIndex(), false);

  /** 窄屏这一排会横向滚动：把选中项滚进视野。首屏要立刻（不能动），点选时平滑 */
  function reveal(animate) {
    if (!seg) return;
    var a = seg.querySelectorAll('a')[currentIndex()];
    if (!a || seg.scrollWidth <= seg.clientWidth + 1) return;
    var left = a.offsetLeft - (seg.clientWidth - a.offsetWidth) / 2;
    seg.scrollTo({ left: Math.max(0, left),
                   behavior: (animate && !reduce) ? 'smooth' : 'auto' });
  }
  reveal(false);

  /* ---------------- 横向滚动的可滚提示 ----------------
     滚条被隐藏了（app.css .seg-scroll::-webkit-scrollbar），窄屏下
     四个档位只露出三个半，右边还有内容是看不出来的。这里只把
     「此刻还能往哪边滚」写成两个类，样式全部交给 app.css：
       can-scroll-back → 左侧 28px 渐隐
       can-scroll-fwd  → 右侧渐隐 + 父行右缘的 › 角标
     滚到尽头时对应的类自动摘掉，提示跟着消失——不会一直挂在那里。 */
  function updateScrollHint() {
    if (!seg) return;
    var max = seg.scrollWidth - seg.clientWidth;
    var scrollable = max > 1;
    seg.classList.toggle('can-scroll-back', scrollable && seg.scrollLeft > 1);
    seg.classList.toggle('can-scroll-fwd',
                        scrollable && seg.scrollLeft < max - 1);
  }
  /* 监听器绑在槽自己身上。本文件每次换内容都会重跑：如果槽被整棵换掉，
     新节点各绑一次、旧节点随 DOM 销毁，不会累积；__akScrollHint 防的是
     「槽没被换掉、脚本却重跑」的重复绑定。 */
  if (seg && !seg.__akScrollHint) {
    seg.__akScrollHint = true;
    seg.addEventListener('scroll', updateScrollHint, { passive: true });
  }
  updateScrollHint();

  // 字体加载完成前后标签宽度会变，滑块会偏一点，再量一次
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      place(currentIndex(), false);
      reveal(false);
      updateScrollHint();        // 字体到位后槽宽可能变了，重算可滚方向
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
      收集时在变换后的 DOM 上、恢复时在里原始 DOM 上，对不上就一条也恢复不回来。
      ⚠ 2026-10-23：光靠标题会串块——两个折叠块标题相近（去数字后同键）时，
      applyState 会把不该开的块也打开。加一层作用域前缀：所在最近的
      section / .ak-main / .ak-aside 的身份 + 该容器内 details 的序号。 */
  function foldKey(d) {
    var s = d.querySelector('summary');
    var text = s ? s.textContent.replace(/[0-9]+/g, '').trim().slice(0, 12) : '';
    var zone = d.closest('.ak-main') ? 'M' : (d.closest('.ak-aside') ? 'A' : '-');
    var host = d.closest('section') || d.closest('.ak-main') || d.closest('.ak-aside') || document;
    var idx = -1;
    if (host !== document) {
      var all = host.querySelectorAll('details');
      for (var i = 0; i < all.length; i++) { if (all[i] === d) { idx = i; break; } }
    }
    return zone + '|' + idx + '|' + text;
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
      /* ⚠ 2026-10-23：旧写法直接 t.click()——合成点击会连带触发 stopPropagation
         与 focus 定时器，且委托 close 逻辑刚跑完就再点开，时序脆弱（偶发
         "面板闪一下又关上"）。location.js 现在暴露了 __akLocOpenPanel，
         优先走语义化入口；拿不到才退回 click。 */
      if (window.__akLocOpenPanel) window.__akLocOpenPanel();
      else if (t && t.getAttribute('aria-expanded') !== 'true') t.click();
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
               'ak-seg-drag.js', 'ak-flash.js', 'ak-scheme.js'];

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

  /* ---------------- 搭配卡「目标竖标」FLIP（2026-10-04AV） ----------------
     构成带里的目标竖标（.clo-target 与条下标签 .clo-target-label）是 inline 的
     left: X%；X 随活动档位的 axis_max 变化。换内容时元素被整棵替换，新元素的
     left 直接就是新值——CSS 过渡没有「旧位置」这个起点，于是会「瞬移」。
     与热阻标尺同一套三段式：换之前量旧 px → 插入同帧摁回旧位置（关过渡）→
     rerun 回调里放开、由 CSS 过渡滑到新坐标。
     ⚠ 与标尺不同：标尺的位置来自样式表里的 left: var(--p)，而这里 left 是模板
     写在 inline style 上的百分比——清空 style.left 会把百分比一起丢掉，
     所以放开时要显式把原值写回去。 */
  function cloPositions() {
    var t = document.querySelector('.clo-target');
    if (!t) return null;
    var axis = t.closest('.clo-axis');
    if (!axis) return null;
    var x0 = axis.getBoundingClientRect().left;
    return { x: Math.round((t.getBoundingClientRect().left - x0) * 100) / 100 };
  }

  function pinCloTargets(prev) {
    var pinned = [];
    if (!prev) return pinned;
    Array.prototype.forEach.call(
      document.querySelectorAll('.clo-target, .clo-target-label'),
      function (el) {
        pinned.push({ el: el, orig: el.style.left });
        /* 与 innerHTML 同一任务里设好：这一帧竖标就在**旧**位置，
           不会先闪到新位置再滑回来。 */
        el.style.transition = 'none';
        el.style.left = prev.x + 'px';
      });
    return pinned;
  }

  function releaseCloTargets(pinned) {
    pinned.forEach(function (p) {
      void p.el.offsetWidth;        // 起点已在上面提交，这里再稳一次
      p.el.style.transition = '';
      p.el.style.left = p.orig;     // 交回模板的 left: X% → 过渡滑过去
    });
  }

  /* ---------------- 读数滚动（count-up）----------------
     与标尺 FLIP 同一套三段式：snapshot 旧值 → 插入同帧摁在旧值上 →
     rerun 回调里起滚动。值从模板的 data-count / data-dec 上取
     （data-count 就是服务端终值，含正负号与小数位，动画结束落回原文）。 */
  function countSnapshot() {
    var out = {};
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-count-key]'),
      function (el) {
        var v = parseFloat(el.getAttribute('data-count'));
        if (!isNaN(v)) out[el.getAttribute('data-count-key')] = v;
      });
    return out;
  }

  /** 中间值的显示：与终值同小数位；终值带正号且当前值为正时补上 '+' */
  function fmtCount(v, dec, target) {
    var s = v.toFixed(dec);
    if (target && target.charAt(0) === '+' && v > 0) s = '+' + s;
    return s;
  }

  /** 与 innerHTML 同一帧：新读数先显示旧值（reduce 直接落终值，不参与） */
  function pinCounts(prev) {
    var pinned = [];
    Array.prototype.forEach.call(
      document.querySelectorAll('[data-count-key]'),
      function (el) {
        var key = el.getAttribute('data-count-key');
        if (prev[key] === undefined) return;
        var dec = parseInt(el.getAttribute('data-dec') || '2', 10);
        var target = el.getAttribute('data-count');
        if (reduce) { el.textContent = target; return; }
        el.textContent = fmtCount(prev[key], dec, target);
        pinned.push({ el: el, from: prev[key],
                      to: parseFloat(target), dec: dec, target: target });
      });
    return pinned;
  }

  /** 放开：~560ms easeOutCubic 滚到终值，最后落回服务端原文。
      2026-10-06BV：时长 420→560ms——数字滚动更从容、更「看得见」。
      落定时给一记 .is-landed（focus.css 5f）：数字闪一下主色 + 一圈短辉再回到墨色，
      是「值已更新」的确认感——动效只加在数字上，容器仍然不动。 */
  function land(el) {
    el.classList.add('is-landed');
    setTimeout(function () { el.classList.remove('is-landed'); }, 560);
  }

  function releaseCounts(pinned, dur) {
    if (!pinned.length) return;
    var t0 = performance.now();
    dur = dur || 560;
    function step(now) {
      var p = Math.min(1, (now - t0) / dur);
      var k = 1 - Math.pow(1 - p, 3);
      pinned.forEach(function (it) {
        if (p < 1) {
          it.el.textContent = fmtCount(it.from + (it.to - it.from) * k, it.dec, it.target);
        } else {
          it.el.textContent = it.target;   // 终值用服务端原文，格式不走样
          land(it.el);
        }
      });
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  /* 2026-10-10L：把「读数滚动」对外开放一格，供**切换搭配**复用（js/outfit.js）。
     换搭配只是把卡片节点在 #outfitPrimary / #outfitRest 之间搬一下，不走换内容管线，
     所以那个 0.81 clo 一直是「啪」地跳过去，而切日期时它会滚 —— 用户问
     「切换今日搭配的时候数字 clo 为什么不是和切换日期一样的跳动」。
     el = 目标读数元素；from = 换之前屏幕上显示的那个值（取的是旧卡片的总数）。
     同一帧里先摁到 from 再放开，所以不会闪出新值。 */
  window.__akRollTo = function (el, from) {
    if (!el || !isFinite(from)) return;
    var dec = parseInt(el.getAttribute('data-dec') || '2', 10);
    var target = el.getAttribute('data-count');
    var to = parseFloat(target);
    if (target === null || isNaN(to)) return;
    if (reduce) { el.textContent = target; return; }
    el.textContent = fmtCount(from, dec, target);
    releaseCounts([{ el: el, from: from, to: to, dec: dec, target: target }]);
  };

  /** 把新页的内容搬进当前文档。失败（结构对不上）就退回整页跳转。
      dir：'fwd'（往右点）/ 'back'（往左点），只用来决定入场从哪一侧进来。
      param：这次切换动的是哪个查询参数（activity / day），决定变化块集合。
      onDone：可选回调。内容换完回调 true；结构对不上要整页跳转时回调 false
              （2026-10-10L 为「地区切换」加的：它要等内容就位再收尾/关面板）。 */
  function applyContent(html, y, dir, param, onDone, url) {
    var shell = document.querySelector('.th-in');
    var fresh = new DOMParser().parseFromString(html, 'text/html');
    var freshShell = fresh.querySelector('.th-in');
    if (!shell || !freshShell) {           // 页面结构变了：不猜，直接整页加载
      if (onDone) onDone(false);
      /* ⚠ 2026-10-23 修：旧写法 `window.location.href = window.location.href`
         多数浏览器不会真正重载（赋当前地址被当作同页导航吞掉），结果是
         用户点了档位却毫无反应。兜底必须跳**目标 url**，并用 replace 不留历史。 */
      window.location.replace(url || window.location.href);
      return;
    }
    /* 换内容不打任何「容器入场」动画（2026-10-03 用户两次反馈后的最终分寸）：
         · 带滚动数字的区域（天气读数、搭配卡、热阻链路）：容器不动，数字自己滚；
         · chip 逐条浮现、进度条填充：挂在 #outfitArea 的 .ak-swapin 钩子上（focus.css 5d/5e）；
         · 纯文字块（日期行、温区、对比结论、结论句）也不淡入滑出——
           第一版给它们打了 .ak-fade-in，用户的原话「你这里不需要淡入滑出动画」。
       全页唯一保留的动效语言：数字滚动 / chip 错峰 / 细条填充 / 标尺 FLIP。 */
    /* #outfitArea 装的是「主卡 + 其他方案折叠区」：容器不动，
       只带钩子类让里面的 chip/进度条做入场（没有就退到主卡父节点）。 */
    var holder = freshShell.querySelector('#outfitArea') ||
                 (freshShell.querySelector('.outfit') || {}).parentElement;
    if (holder) holder.classList.add('ak-swapin');
    var st = collectState();
    var rulerPrev = rulerPositions();      // 换之前的指针位置（FLIP 用）
    var cloPrev = cloPositions();          // 换之前的目标竖标位置（FLIP 用）
    var countPrev = countSnapshot();       // 换之前的读数值（滚动用）
    var focused = document.activeElement;
    var focusValue = focused && focused.matches &&
                     focused.matches('a[role="radio"]')
      ? focused.getAttribute('data-value')
      : null;
    /* location.js 在窄屏会把城市面板临时挂到 body，以避开 backdrop-filter
       形成的 fixed 包含块。换内容前必须清掉旧面板，否则新模板里会再出现
       一个同名 id，后续定位与焦点都会落到旧节点上。 */
    var staleLocPanel = document.querySelector('body > #locPanel');
    if (staleLocPanel) staleLocPanel.remove();
    shell.removeAttribute('data-layout');  // 让 ak-layout.js 对新区块重做两栏变换
    shell.innerHTML = freshShell.innerHTML;
    /* 入场方向交给 focus.css：fwd 从右边进来、back 从左边（与 app.css 里
       ak-swap-in-fwd/back 同一套语义），位移只有 12px。必须与插入同一帧，
       否则先看到内容停在终点、再跳回起点滑一次（app.css 的注释里踩过这个坑）。 */
    shell.setAttribute('data-akdir', dir === 'back' ? 'back' : 'fwd');
    var pinned = pinRulers(rulerPrev);     // 与上一行同一帧：指针先落在旧位置
    var cloPinned = pinCloTargets(cloPrev); // 同帧：目标竖标先落在旧位置
    var countPinned = pinCounts(countPrev); // 同帧：读数先显示旧值
    /* 不要设 data-navdir：见上面 applyContent 的说明，那条动画会在内容画出去
       之后才被 .ak-swap 触发，反而制造一次闪。顺带清掉上一页的残留。 */
    document.documentElement.removeAttribute('data-navdir');
    /* 恢复状态必须等脚本重跑完（ak-layout.js 会重建折叠块，
       早恢复会被它接着覆盖掉），所以放在回调里。 */
    rerunScripts(function () {
      applyState(st);
      /* 换掉 .th-in 时旧焦点节点会被移除。若用户刚才在日期 / 活动单选组里，
         把焦点交还给新 DOM 中同一档位，避免键盘用户突然回到页面顶部。 */
      if (focusValue !== null) {
        var restored = document.querySelector(
          '.th-in a[role="radio"][aria-checked="true"][data-value="' +
          focusValue.replace(/"/g, '\\"') + '"]'
        );
        if (restored) {
          try { restored.focus({ preventScroll: true }); }
          catch (err) { restored.focus(); }
        }
      }
      releaseRulers(pinned);               // 指针滑到新坐标
      releaseCloTargets(cloPinned);        // 目标竖标滑到新坐标
      releaseCounts(countPinned);          // 读数滚动到新值
      window.scrollTo(0, y);
      if (onDone) onDone(true);            // 内容已就位（2026-10-10L：供 location.js 收尾）
    });
  }

  /** 取新页 → 换内容。失败退回整页跳转。 */
  var seq = 0;                     // 每次请求一个序号：后到的意图作废先到的
  function swapTo(url, dir, param, onDone) {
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
          applyContent(html, window.scrollY, dir, param, onDone, url);
        }, 0);
      })
      .catch(function () {
        if (my !== seq) return;
        if (onDone) onDone(false);
        window.location.href = url;      // 约束③：拿不到就整页跳转，功能不丢
      });
  }

  /* 2026-10-10L：把换内容对外开放一格，供**地区切换**复用（js/location.js）——
     切地区原来在 POST 之后 `window.location.href = pathname` 整页重载：白屏、掉页面
     状态，还把「新地点冷天气请求」那 ~1.7s 变成一次刷新（实测整页 1.97s，缓存热时
     只要 0.26s）。改走这条管线后不重载、不白屏，内容原地换上。
     onDone(ok)：内容换完 true / 要退回整页跳转 false。 */
  window.__akSwapTo = swapTo;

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
      live.updateScrollHint();
    }, { passive: true });

    /* 这些链接视觉上是单选组，但原生 <a> 不会自动获得 radio 的
       方向键行为。补上 ←/→/↑/↓ + Home/End，并让焦点跟着选中项走。
       钩子装在 window 上只执行一次；换内容后通过事件委托认领新节点。 */
    window.addEventListener('keydown', function (e) {
      var a = e.target && e.target.closest
        ? e.target.closest('a[role="radio"]')
        : null;
      if (!a || e.altKey || e.ctrlKey || e.metaKey) return;

      var group = a.closest('[role="radiogroup"]');
      if (!group) return;
      var items = Array.prototype.slice.call(
        group.querySelectorAll('a[role="radio"]')
      );
      if (items.length < 2) return;

      var keys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown',
                  'Home', 'End'];
      if (keys.indexOf(e.key) < 0) return;

      var cur = items.indexOf(a);
      var next = cur;
      if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = items.length - 1;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        next = (cur - 1 + items.length) % items.length;
      } else {
        next = (cur + 1) % items.length;
      }

      e.preventDefault();
      items[next].focus();
      items[next].click();
    });
  }
  window.__akActivityLive = { place: place, reveal: reveal,
                              currentIndex: currentIndex,
                              updateScrollHint: updateScrollHint };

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
  function handleSwapClick(e) {
    var a = e.target.closest ? e.target.closest('a') : null;
    if (!a || links.indexOf(a) < 0) return;
    // 中键 / Ctrl+点击等「新标签页打开」的意图交给浏览器自己处理
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button > 0) return;

    /* 方向与「是否当前项」都按链接**自己容器**算：分段控件与 daynav
       是两组互不相干的链接，全局序号比大小没有意义。 */
    var group = a.parentNode;
    var arr = groupLinks(group);
    var idx = arr.indexOf(a);
    var cur = groupCurrent(arr);
    if (idx < 0) return;
    e.preventDefault();
    if (idx === cur) return;                    // 点的就是当前那项：不折腾

    var dir = idx > cur ? 'fwd' : 'back';

    // 高亮与 ARIA 状态一起走。视觉滑块只属于活动控件，daynav 只换文字色。
    arr.forEach(function (item) {
      var on = item === a;
      item.classList.toggle('on', on);
      item.setAttribute('aria-checked', on ? 'true' : 'false');
      item.setAttribute('tabindex', on ? '0' : '-1');
    });
    if (seg && seg.contains(a)) {
      place(idx, true);
      reveal(true);                             // 选中的滚进视野，否则滑块滑到看不见处
      updateScrollHint();                       // 平滑滚动过程中由 scroll 事件续算
    }

    /* 不再把内容区滑走（`.ak-swap.is-out-*`）：那一步会在等服务端的那段时间里
       把页面抹成空白，正是「像强制刷新」的来源。旧内容留在屏幕上，
       直到新内容就绪；新内容的入场动画也不播（理由见 applyContent 里那段）——
       只保留「选中块滑过去」这 200ms 作为切换反馈。 */
    var url = new URL(window.location.href);
    url.searchParams.set(a.getAttribute('data-param'), a.getAttribute('data-value'));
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
      swapTo(href, dir, a.getAttribute('data-param'));  // 减弱动效：立刻换
      return;
    }
    setTimeout(function () { swapTo(href, dir, a.getAttribute('data-param')); }, DUR);
  }

  /* 本文件每次换内容都会重跑；document 监听器不会随节点消失。
     只安装一次，并始终把事件交给最新一轮的处理器，避免切换次数越多、
     残留闭包越多。 */
  if (!window.__akSwapClickHook) {
    window.__akSwapClickHook = true;
    document.addEventListener('click', function (e) {
      if (window.__akSwapClickHandler) window.__akSwapClickHandler(e);
    });
  }
  window.__akSwapClickHandler = handleSwapClick;
})();
