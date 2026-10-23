/*
 * 提示条自动收起
 * ------------------------------------------------------------------
 * 「已移除」「已加入衣柜」这类确认是服务端 flash 渲染出来的，
 * 本身没有计时器：页面不跳转，它就一直挂在内容顶部（用户反馈「停留太久」）。
 *
 * 这里给它一个短寿命：HOLD 毫秒后淡出并收掉高度（不是直接删掉，
 * 否则内容会「跳」一下），然后移出 DOM。
 *
 * 几个取舍：
 *   · 时间给 3 秒：短到不碍事，长到能看清一句「已移除」；
 *   · 用 height/opacity 过渡而不是 display:none，避免布局突跳；
 *   · 指针停在提示条上时暂缓——用户可能正在读它；
 *   · 减动效偏好下直接移除，不做过渡；
 *   · 提示条带 role="status"，屏幕阅读器会在插入时读一次，
 *     所以提前消失不会让辅助技术漏掉这句确认。
 */
(function () {
  'use strict';

  var HOLD = 3000;      // ms：停留多久
  var FADE = 240;       // ms：淡出+收高度

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  ready(function () {
    var reduce = !!(window.matchMedia &&
                    window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    var nodes = document.querySelectorAll('[data-flash]');
    Array.prototype.forEach.call(nodes, function (el) {
      /* 幂等守卫：本文件在 ak-activity.js 的 RERUN 名单里，换内容会重跑。
         flash 节点若跨重跑存活（未被 innerHTML 替换掉的那批），不设防就会
         再绑一套 mouseenter/leave、再起一个计时器——监听与定时器随切换次数
         线性累积。打上标记，接管过的节点直接跳过。 */
      if (el.dataset.akFlash === 'ok') return;
      el.dataset.akFlash = 'ok';

      var timer = null, hovering = false;

      function dismiss() {
        if (timer) { window.clearTimeout(timer); timer = null; }   // 收掉排队中的下一轮
        if (reduce) { el.remove(); return; }
        el.style.overflow = 'hidden';
        // 先固定当前高度，再过渡到 0——否则自动高度没法做动画
        el.style.height = el.offsetHeight + 'px';
        void el.offsetHeight;
        el.classList.add('is-flash-out');
        el.style.height = '0px';
        window.setTimeout(function () { el.remove(); }, FADE + 60);
      }

      function schedule() {
        if (timer) window.clearTimeout(timer);
        timer = window.setTimeout(function () {
          if (hovering) { schedule(); return; }   // 正在看就再等一轮
          dismiss();
        }, HOLD);
      }

      el.addEventListener('mouseenter', function () { hovering = true; });
      el.addEventListener('mouseleave', function () { hovering = false; });
      schedule();
    });
  });
})();
