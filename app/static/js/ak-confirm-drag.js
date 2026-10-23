/*
 * 危险操作：把弹窗里的「确定」换成拖到最右的滑块
 * ------------------------------------------------------------------
 * 为什么需要：清空衣柜、批量删除这类操作不可撤销，而原来的「确定」和
 * 「取消」长得像、挨着放，误点一下后果就出去了。滑动确认把「意图」变成
 * 一个必须完成的手势——按住、往右拖到底，中途松手就弹回去。
 *
 * 怎么接进现有弹窗：不改 base.html 里那段确认逻辑。脚本只做三件事：
 *   1. 在提交事件里判断这个表单要不要滑动（data-confirm-slide），
 *      要的话给弹窗加 .is-slide —— CSS 因此把「确定」藏起来、把滑块放上来；
 *      `.is-slide` 由脚本添加，所以脚本没加载时页面仍是原来的确定按钮。
 *   2. 把滑块摆回起点、量出可拖动距离（弹窗此刻已经显示，能量）。
 *   3. 拖到底后**去点那个「确定」按钮**：提交路径只有一条，
 *      不另开一条 requestSubmit 的分支，免得多一套状态要同步。
 *
 * 键盘可达：滑块本身是 <button>。
 *   · Enter → base.html 的弹窗按键处理会点「确定」（和以前一模一样）
 *   · Space / 键盘激活 → click 事件的 detail 为 0，这里直接判定为完成
 *   指针：只有真的拖到最右才算，点一下（detail ≥ 1）一律弹回——
 *   这正是滑动确认要挡住的那种误操作。
 */
(function () {
  'use strict';

  var modal = document.getElementById('confirmModal');
  var box = modal && modal.querySelector('.modal-box');
  var slide = modal && modal.querySelector('.slide-ok');
  var handle = slide && slide.querySelector('.slide-ok-handle');
  var fill = slide && slide.querySelector('.slide-ok-fill');
  var okBtn = modal && modal.querySelector('.modal-ok');
  if (!modal || !box || !slide || !handle || !fill || !okBtn) return;

  var reduce = !!(window.matchMedia &&
                  window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  /* 焦点环只留给键盘用户
   * ------------------------------------------------------------------
   * 弹窗打开时脚本会主动 handle.focus()（此刻「确定」被藏起来，焦点该落在滑块上），
   * 但 :focus-visible 在「刚点过鼠标」的情况下也会命中，于是虫子身上会常年套一个
   * 方框——那是纯噪声。这里记一个「最后一次输入是键盘吗」的开关，CSS 只在键盘
   * 操作过之后才画环：鼠标用户看不到，键盘用户照样有。 */
  document.addEventListener('keydown', function () {
    document.documentElement.setAttribute('data-ak-kbd', '1');
  }, true);
  document.addEventListener('mousedown', function () {
    document.documentElement.removeAttribute('data-ak-kbd');
  }, true);
  document.addEventListener('touchstart', function () {
    document.documentElement.removeAttribute('data-ak-kbd');
  }, { capture: true, passive: true });

  var max = 0;          // 可拖动距离 = 轨道内宽 − 滑块宽
  var x = 0;            // 当前位移
  var armed = false;    // 这次弹窗是不是滑动确认
  var dragged = false;  // 本次手势是否真的拖动过（> 6px）

  /* ---------------- 位置 ---------------- */
  function measure() {
    // clientWidth 是内边距盒宽度：扣掉左右内边距，滑块才刚好能滑到另一边
    var cs = getComputedStyle(slide);
    var pad = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
    max = Math.max(0, slide.clientWidth - handle.offsetWidth - pad);
    return max;
  }

  function setX(v, animate) {
    x = Math.max(0, Math.min(v, max));
    slide.classList.toggle('is-animating', !!animate && !reduce);
    handle.style.transform = 'translateX(' + x + 'px)';
    fill.style.width = (x + handle.offsetWidth) + 'px';
  }

  function complete() {
    /* 重入闩锁：键盘连按两次 Enter（或拖动与键盘同时到位）会排下两次
       okBtn.click()——表单虽已进提交态，requestSubmit 前的一帧里仍可能二次派发。 */
    if (slide.dataset.akDone) return;
    slide.dataset.akDone = '1';
    slide.classList.remove('is-nudge');
    setX(max, true);
    // 锁定那一下弹一下（.is-locked 触发 CSS 关键帧）
    slide.classList.remove('is-locked');
    void slide.offsetWidth;                 // 重排一次，动画才会重放
    slide.classList.add('is-locked');
    window.setTimeout(function () { slide.classList.remove('is-locked'); }, 520);
    // 留一点时间让滑块真的走到底（减动效下不等）
    setTimeout(function () { okBtn.click(); }, reduce ? 0 : 150);
  }

  /* ---------------- Q弹：按指针速度挤压/拉伸 ---------------- */
  var squashTimer = 0;
  function squash(px) {
    // px = 这一次指针移动的水平距离。向右拉长、向左压回，幅度收在 ±0.12 左右
    var v = Math.max(-0.10, Math.min(0.14, px * 0.014));
    handle.style.setProperty('--ak-squash', v);
    if (squashTimer) window.clearTimeout(squashTimer);
    // 指针停下（没有新的 move 事件）时慢慢回到原形
    squashTimer = window.setTimeout(function () {
      handle.style.setProperty('--ak-squash', 0);
    }, 90);
  }
  function unsquash() {
    if (squashTimer) window.clearTimeout(squashTimer);
    handle.style.setProperty('--ak-squash', 0);
  }

  /* ---------------- 拖动 ---------------- */
  handle.addEventListener('pointerdown', function (e) {
    if (!armed) return;
    if (e.button && e.button !== 0) return;        // 只认左键/单指
    if (e.preventDefault) e.preventDefault();      // 别选中文字

    measure();
    setX(0, false);                                // 每次都从头拖
    unsquash();
    var startX = e.clientX;
    var lastX = e.clientX;
    dragged = false;
    box.classList.add('is-dragging');

    function move(ev) {
      setX(ev.clientX - startX, false);
      squash(ev.clientX - lastX);                  // 速度 → 挤压/拉伸
      lastX = ev.clientX;
      if (Math.abs(ev.clientX - startX) > 6) dragged = true;
    }
    function up() {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
      box.classList.remove('is-dragging');
      unsquash();
      if (max > 0 && x >= max * 0.92) { complete(); }
      else { setX(0, true); }                      // 没到底：弹回去（走弹簧过渡）
    }
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  });

  // 键盘激活（Space）产生的 click，detail 为 0；指针点一下的 detail ≥ 1。
  // 点一下**不能**确认——那正是这个滑块要挡住的误操作，所以给一个
  // 「往右顶一下」的提示再弹回，用户就知道这东西是要拖的。
  handle.addEventListener('click', function (e) {
    if (!armed) return;
    if (e.detail === 0) { complete(); return; }
    // 拖动过就不算「点一下」：真手感的弹簧归位由 up() 的过渡负责，
    // 再叠一个 nudge 会盖掉它（CSS 动画优先级高于过渡）——用户反馈
    // 「移到后半段再归位不够弹」就是这个原因。
    if (dragged) { dragged = false; return; }
    slide.classList.add('is-nudge');
    setTimeout(function () { slide.classList.remove('is-nudge'); }, 320);
  });

  window.addEventListener('resize', function () {
    if (!armed) return;
    measure();
    setX(0, false);
  }, { passive: true });

  /* ---------------- 跟着弹窗走 ---------------- */
  // 提交事件先由 base.html 的弹窗逻辑处理（它把弹窗打开、存下待确认表单），
  // 这个监听器注册得更晚，所以跑在它后面：这时弹窗已经可见，量得准。
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || form.nodeName !== 'FORM') return;

    armed = form.hasAttribute('data-confirm-slide') &&
            form.hasAttribute('data-confirm');
    box.classList.toggle('is-slide', armed);
    if (!armed) return;

    var title = form.getAttribute('data-confirm-title');
    handle.setAttribute('aria-label', (title ? '拖到最右以' + title : '拖到最右以确认'));
    measure();
    setX(0, false);
    handle.focus();          // 此刻「确定」已被藏起来，焦点该落在滑块上
  });
})();
