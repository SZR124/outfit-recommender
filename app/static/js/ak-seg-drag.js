/*
 * 分段控件：按住拖动也能换（不是只能点）
 * ------------------------------------------------------------------
 * 之前滑块只认点击：按住它往右拖到底，什么都不会发生。用户要的是「按住滑动」。
 * 这里给每条滑动槽（.seg-slide.is-js）补一条拖动路径：
 *
 *   pointerdown → 记下起点，进入拖动态
 *   pointermove → 指针压在哪一项上，就把滑块先挪过去（**预览**，不改选中）
 *   pointerup   → 在落点那一项上派发一次 click
 *
 * 关键：提交只发生在 click 里，也就是活动状态与衣柜分层各自原有的那段逻辑
 * （跳转 / 换面板）。这里不复制它们的实现，只负责把手势翻译成一次点击。
 *
 * 两个边界：
 *   · 触摸设备横向拖动本来是「滚这条槽」（活动状态在窄屏就是横滚的）。
 *     所以只在**槽不需要滚动时**才把 touch-action 设成 none、允许拖动；
 *     需要滚动时保持原生滚动，触摸仍然只用点击选择。
 *   · 位移没超过阈值就当作点击，不拦——否则轻轻一点也会被拖动预览顶掉。
 */
(function () {
  'use strict';

  var THRESHOLD = 6;      // px：超过才算拖动

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  function bind(rail) {
    if (rail.getAttribute('data-ak-drag') === 'ok') return;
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

    var active = false, moved = false, startX = 0, target = null;

    /** 指针在中点左边就归左边那一项，最后一项兜底 */
    function tabAt(x) {
      for (var i = 0; i < tabs.length; i++) {
        var r = tabs[i].getBoundingClientRect();
        if (x < r.left + r.width / 2) return tabs[i];
      }
      return tabs[tabs.length - 1];
    }

    function preview(tab) {
      if (!tab || tab === target) return;
      if (target) target.classList.remove('is-drag-over');
      target = tab;
      tab.classList.add('is-drag-over');
      // 滑块先跟手；松手后 click 里的 place() 会再量一次，位置一致
      glider.style.width = tab.offsetWidth + 'px';
      glider.style.transform = 'translateX(' + tab.offsetLeft + 'px)';
    }

    function reset() {
      active = false;
      moved = false;
      rail.classList.remove('is-dragging');
      if (target) target.classList.remove('is-drag-over');
      target = null;
    }

    rail.addEventListener('pointerdown', function (e) {
      if (e.button !== undefined && e.button !== 0) return;
      active = true;
      moved = false;
      startX = e.clientX;
      rail.classList.add('is-dragging');
      preview(tabAt(e.clientX));
    });

    window.addEventListener('pointermove', function (e) {
      if (!active) return;
      if (Math.abs(e.clientX - startX) > THRESHOLD) moved = true;
      if (moved) preview(tabAt(e.clientX));
    });

    function finish(commit) {
      if (!active) return;
      var landed = target;
      reset();
      if (commit && landed) landed.click();   // 交给原有的点击逻辑
    }

    window.addEventListener('pointerup', function () { finish(true); });
    // 浏览器把这次手势判给滚动时会发 pointercancel：什么都不做，别误触发选择
    window.addEventListener('pointercancel', function () { finish(false); });
  }

  ready(function () {
    Array.prototype.slice.call(document.querySelectorAll('.seg-slide.is-js'))
      .forEach(bind);
  });
})();
