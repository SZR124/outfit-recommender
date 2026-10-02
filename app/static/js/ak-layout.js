/*
 * 布局重排（仅「今日推荐」页）：主栏（搭配） + 副栏（热阻解释 + 穿着反馈）
 * ------------------------------------------------------------------
 * 三个硬约束，都是踩过或差点踩的：
 *
 * 1) **只在本页生效**。脚本挂在共用模板 base.html 上，衣柜页也有 .th-in，
 *    上一版没做判断，把衣柜页也重排了——本页有 .hero，衣柜页没有，
 *    以此为准入条件。
 *
 * 2) **不破坏表单**。带 input 的块一旦被移出 <form>，那些字段就不再属于
 *    该表单，提交会丢数据。所以这里不把内容搬到 form 外面，而是**在 form
 *    内部建两栏**——反馈栏里的输入框依然是 form 的后代，提交完全不受影响。
 *
 * 3) **按出现顺序归属**，不靠猜选择器。form 的子节点顺序是：
 *      搭配卡 … → .sect(01 热阻) → .strip → .ruler → 求解详情
 *      → .sect(02 配件) … → .sect(03 反馈) …
 *    于是规则很简单：遇到「01 热阻」与「03 反馈」两个分节标题就切到副栏，
 *    其余（含 02 配件）留在主栏。上一版用 heads[1] 取标题取错了（off-by-one），
 *    这次改成顺序扫描。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  // 副栏承载的分节序号（.sect 在 form 内的出现次序）
  var ASIDE_SECTIONS = { 1: true, 3: true };

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell) return;
    if (!shell.querySelector('.hero')) return;               // ★ 只作用于今日推荐页
    if (shell.getAttribute('data-layout') === 'ok') return;   // 幂等

    var form = shell.querySelector('form');
    if (!form) return;

    var main = document.createElement('div');
    main.className = 'ak-main';
    var aside = document.createElement('aside');
    aside.className = 'ak-aside';

    var nodes = Array.prototype.slice.call(form.children);
    form.appendChild(main);
    form.appendChild(aside);

    var target = main;
    var sectNo = 0;
    nodes.forEach(function (el) {
      var isHead = el.classList && el.classList.contains('sect');
      if (isHead) {
        sectNo += 1;
        target = ASIDE_SECTIONS[sectNo] ? aside : main;
      }
      target.appendChild(el);
    });

    form.classList.add('ak-2col');
    shell.setAttribute('data-layout', 'ok');
  });
})();
