/*
 * 分段控件：按住拖动也能换（不是只能点）
 * ------------------------------------------------------------------
 * 之前滑块只认点击：按住它往右拖到底，什么都不会发生。用户要「按住滑动」。
 * 这里给每条滑动槽（.seg-slide.is-js）补一条拖动路径。
 *
 * 手感上有三条是要点（第一版没做对，被指「手感太差」）：
 *
 *   ① **没过阈值绝不动滑块**。第一版在 pointerdown 就把滑块挪到落点并关掉过渡，
 *      于是轻轻一点也变成瞬移，原来「选中块滑过去」的动画全没了——点击是这个
 *      控件的主用法，不能为了拖动把它牺牲掉。
 *   ② **拖动时连续跟手**：位移量直接叠加到滑块上，指针走多少它走多少；
 *      高亮跟着指针压住的那一项走。
 *   ③ **松手才落位**：落点在别项上就派发一次 click（提交仍然只有原来那一处：
 *      活动状态=跳转、衣柜分层=换面板）；落点还是原项、或者被 pointercancel
 *      打断，就把滑块放回原位——不能让它停在半路。
 *
 * 触摸：横向拖动本来是「滚这条槽」（活动状态在窄屏就是横滚的）。所以只在
 * **槽不需要滚动时**才设 touch-action: none 允许拖动；需要滚动时保持原生滚动，
 * 触摸仍然是点击选择。
 *
 * 脚本没加载时页面照旧：点击展开、再点收起，不会自己动。
 */
(function () {
  'use strict';

  var THRESHOLD = 6;      // px：超过才算拖动

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  /* window 级监听只装一次（仿 ak-activity.js 的 __akActivityHooks）。
     本文件在 RERUN 名单里，旧写法把 pointermove/up/cancel 注册在 bind() 内部——
     只要某个 rail 的 data-ak-drag='ok' 跨重跑存活，每次重跑都会跳过 early-return
     又往 window 叠一套监听且永不解除，事件处理器线性累积。
     现在 window 上只有一套回调，内部按「当前活跃对象」分派；
     活跃对象由各元素的 pointerdown 置位、finish() 清空。 */
  var activeRail = null, activeGauge = null;
  if (!window.__akSegDragHooks) {
    window.__akSegDragHooks = true;
    window.addEventListener('pointermove', function (e) {
      if (activeRail)  activeRail.onMove(e);
      if (activeGauge) activeGauge.onMove(e);
    });
    window.addEventListener('pointerup', function () {
      if (activeRail)  activeRail.onUp(true);
      if (activeGauge) activeGauge.onUp(true);
    });
    window.addEventListener('pointercancel', function () {
      if (activeRail)  activeRail.onUp(false);
      if (activeGauge) activeGauge.onUp(false);
    });
  }

  function bind(rail) {
    if (rail.getAttribute('data-ak-drag') === 'ok') return;
    // 2026-10-03 撤回：这里曾加过 `if (rail.id === 'layerSeg') return;`，
    // 想避免与 ak-wardrobe.js 抢滑块 —— 结果把**用户用来滑动切换层级的拖动**一起禁掉了
    // （用户："你怎么改的，我彻底无法滑动了"）。滑块争抢改为在别处解决，这里必须保留拖动。
    var glider = rail.querySelector('.seg-glider');
    var tabs = Array.prototype.slice.call(
      rail.querySelectorAll('[data-layer], a, button')
    );
    if (!glider || tabs.length < 2) return;
    rail.setAttribute('data-ak-drag', 'ok');

    // 不需要滚动才敢接管触摸：否则横向拖动会变成「拖不动、也滚不了」
    if (rail.scrollWidth <= rail.clientWidth + 1) {
      rail.style.touchAction = 'none';
    }

    var minOffset = tabs[0].offsetLeft;
    var last = tabs[tabs.length - 1];
    var maxOffset = Math.max(minOffset,
                             last.offsetLeft + last.offsetWidth - glider.offsetWidth);

    var armed = false;      // 指针按下、还没判成拖动
    var dragging = false;   // 已经判成拖动
    var startX = 0;
    var startOffset = 0;
    var target = null;      // 拖动中高亮的那一项

    function currentTab() {
      for (var i = 0; i < tabs.length; i++) {
        if (tabs[i].classList.contains('on')) return tabs[i];
      }
      return null;
    }

    /** 指针在中点左边就归左边那一项，最后一项兜底 */
    function tabAt(x) {
      for (var i = 0; i < tabs.length; i++) {
        var r = tabs[i].getBoundingClientRect();
        if (x < r.left + r.width / 2) return tabs[i];
      }
      return tabs[tabs.length - 1];
    }

    function setOffset(v) {
      v = Math.max(minOffset, Math.min(v, maxOffset));
      glider.style.transform = 'translateX(' + v + 'px)';
    }

    function mark(tab) {
      if (tab === target) return;
      if (target) target.classList.remove('is-drag-over');
      target = tab;
      if (tab) tab.classList.add('is-drag-over');
    }

    /** 把滑块放回当前选中项的位置（拖动取消、或落回原项时用） */
    function restore() {
      var cur = currentTab();
      if (!cur) return;
      glider.style.width = cur.offsetWidth + 'px';
      glider.style.transform = 'translateX(' + cur.offsetLeft + 'px)';
    }

    rail.addEventListener('pointerdown', function (e) {
      if (e.button !== undefined && e.button !== 0) return;
      armed = true;
      activeRail = api;         // 交给顶层单例 window 监听分派
      startX = e.clientX;
      // 2026-10-03：起点必须取**当前选中项的 offsetLeft**，不能用 glider.offsetLeft。
      // 滑块是用 transform 移动的，而 offsetLeft 只反映布局位置（永远是 0），
      // 于是从非内层层拖动时起点算错、滑块被拉回内层 —— 用户原话：
      // "从内层往外拉是跟手的，但是在其他层完全不行"（内层恰好 ≈ 0，所以看着正常）。
      startOffset = (currentTab() || tabs[0]).offsetLeft;
    });

    function onMove(e) {
      if (!armed) return;
      var dx = e.clientX - startX;
      if (!dragging) {
        if (Math.abs(dx) < THRESHOLD) return;   // 没过阈值：一点不动，点击照旧
        dragging = true;
        rail.classList.add('is-dragging');
      }
      setOffset(startOffset + dx);              // 连续跟手
      mark(tabAt(e.clientX));
    }

    function finish(commit) {
      if (!armed) return;
      armed = false;
      if (activeRail === api) activeRail = null;
      if (!dragging) return;                    // 从来没进入拖动：让浏览器自己走 click
      var landed = target;
      dragging = false;
      rail.classList.remove('is-dragging');
      mark(null);
      if (!commit || !landed || landed === currentTab()) {
        restore();                              // 没换项（或被取消）：滑回原位
        return;
      }
      landed.click();                           // 换项：交给原有的点击逻辑提交
    }

    /* 暴露给顶层单例监听；onUp 参数区分 pointerup(提交) / pointercancel(回退) */
    var api = { onMove: onMove, onUp: finish };
  }

  /** 反馈的五档滑轴：按住拖到哪个点就选哪个（松手才提交）。
   *  与分段控件同一套手感：没过阈值不动、拖动时高亮经过的点、松手落到最近的点。 */
  function bindGauge(root) {
    if (root.getAttribute('data-ak-gauge') === 'ok') return;
    var dots = Array.prototype.slice.call(root.querySelectorAll('.tsv-dot'));
    if (dots.length < 3) return;
    root.setAttribute('data-ak-gauge', 'ok');
    root.style.touchAction = 'none';        // 这条轴不需要横滚，交给拖动

    var armed = false, dragging = false, startX = 0, over = null;

    function nearest(x) {
      var best = null, bd = Infinity;
      dots.forEach(function (d) {
        var r = d.getBoundingClientRect();
        var dist = Math.abs(x - (r.left + r.width / 2));
        if (dist < bd) { bd = dist; best = d; }
      });
      return best;
    }

    function mark(dot) {
      if (dot === over) return;
      if (over) over.classList.remove('is-over');
      over = dot;
      if (dot) dot.classList.add('is-over');
    }

    function clear() {
      mark(null);
      dragging = false;
      root.classList.remove('is-dragging');
    }

    root.addEventListener('pointerdown', function (e) {
      if (e.button !== undefined && e.button !== 0) return;
      armed = true;
      activeGauge = api;        // 顶层单例监听分派到这里
      startX = e.clientX;
    });

    function onMove(e) {
      if (!armed) return;
      if (!dragging) {
        if (Math.abs(e.clientX - startX) < THRESHOLD) return;   // 没过阈值：不插手点击
        dragging = true;
        root.classList.add('is-dragging');
      }
      mark(nearest(e.clientX));
    }

    function finish(commit) {
      if (!armed) return;
      armed = false;
      if (activeGauge === api) activeGauge = null;
      if (!dragging) return;                  // 没进入拖动：让 label 的原生点击去选
      var dot = over;
      clear();
      if (!commit || !dot) return;
      var input = dot.htmlFor ? document.getElementById(dot.htmlFor) : null;
      if (input && !input.checked) input.click();   // 交给 radio 自己设值并派发事件
    }

    var api = { onMove: onMove, onUp: finish };
  }

  ready(function () {
    Array.prototype.slice.call(document.querySelectorAll('.seg-slide.is-js'))
      .forEach(bind);
    Array.prototype.slice.call(document.querySelectorAll('.tsv-slider'))
      .forEach(bindGauge);
  });
})();
