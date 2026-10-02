/*
 * 活动状态：分段控件的滑块 + 内容区横向切换（仅「今日推荐」页有用）
 * ------------------------------------------------------------------
 * 交互：
 *   点某个活动档位 → 选中块**滑**到那一项（不是跳过去），同时内容区
 *   横向滑走 → 跳转到新的 activity → 下一页内容区从另一侧滑入。
 *
 * 为什么滑块要 JS 而不是纯 CSS：
 *   滑块的位置取决于标签文字的实际宽度（每个档位字数不同），CSS 里没有
 *   「按下一个兄弟元素的盒子定位」这回事。所以这里量一次 → 写成 transform。
 *
 * 为什么跳转要等 200ms：
 *   滑块滑到位是 200ms 的过渡，立刻跳转会把动画砍掉一半。这里在动画走完后
 *   再 location.href。方向写进 sessionStorage，由 base.html 的 <head> 脚本
 *   在下一页首次绘制前读出来打到 <html data-navdir>，内容区才知道从哪侧进场。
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
  /* 与 app.css 里 .seg-glider / .ak-swap 的时长保持一致：滑块滑完再跳转 */
  var DUR = 200;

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

  window.addEventListener('resize', function () {
    place(currentIndex(), false);
    reveal(false);
  }, { passive: true });

  // 字体加载完成前后标签宽度会变，滑块会偏一点，再量一次
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      place(currentIndex(), false);
      reveal(false);
    }).catch(function () {});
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

    // 内容区滑走（.ak-swap 由 ak-layout.js 标记）
    var regions = document.querySelectorAll('.ak-swap');
    Array.prototype.forEach.call(regions, function (el) {
      el.classList.add('is-out-' + dir);
    });

    var url = new URL(window.location.href);
    url.searchParams.set('activity', a.getAttribute('data-value'));
    var href = url.toString();

    function go() { window.location.href = href; }

    if (reduce || !regions.length) {
      go();                                     // 不做动画就别白等这 200ms
      return;
    }
    try { sessionStorage.setItem(DIR_KEY, dir); } catch (err) { /* 隐私模式 */ }
    setTimeout(go, DUR);
  });
})();
