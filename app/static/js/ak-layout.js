/*
 * 布局重排（仅「今日推荐」页）：主栏（天气+活动+搭配）+ 副栏（热阻+反馈）
 * ------------------------------------------------------------------
 * 三个硬约束：
 *
 * 1) **只在本页生效**。脚本挂在共用模板 base.html 上，衣柜页也有 .th-in。
 *    准入条件：本页必须有 .hero（只有今日推荐页有）。衣柜页因此完全不受影响。
 *
 * 2) **不破坏表单**。带 input 的块被移出 <form> 会让那些字段不再属于该表单，
 *    提交就丢数据。所以这里不把内容搬到 form 外面，而是**在 form 内部建两栏**。
 *    （天气与活动状态是展示节点，移入 form 后它们成为 form 的后代——
 *      其中只有无 name 的城市搜索框，不参与提交；按钮都是 type="button"。）
 *
 * 3) **副栏必须从顶部开始**。上一版只把 form 内的内容分栏，天气留在 form 外，
 *    结果副栏被顶到天气下面、右上角空出一大块，布局失衡、观感立刻变差。
 *    这一版把天气与活动状态一并放进主栏，两栏因此从同一条基线起算。
 *
 * 归属规则：按 form 内子节点的**出现顺序**扫描，遇到第 1、3 个 .sect
 * （01 热阻求解 / 03 穿着反馈）就切到副栏，其余留在主栏。
 * 上一版用 heads[1] 取标题，off-by-one 取成了「02 配件提示」。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  var ASIDE_SECTIONS = { 1: true, 3: true };   // 副栏承载的分节序号

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell) return;
    if (!shell.querySelector('.hero')) return;                // ★ 只作用于今日推荐页
    if (shell.getAttribute('data-layout') === 'ok') return;    // 幂等

    var form = shell.querySelector('form');
    if (!form) return;

    var main = document.createElement('div');
    main.className = 'ak-main';
    var aside = document.createElement('aside');
    aside.className = 'ak-aside';

    // 先记下 form 原有子节点，再插入两栏容器（避免遍历时被改动）
    var nodes = Array.prototype.slice.call(form.children);
    form.appendChild(main);
    form.appendChild(aside);

    // ① form 之外、shell 之下的展示节点（天气、活动状态）→ 主栏顶部
    //    这样两栏从同一条基线开始，副栏不再被顶下去。
    Array.prototype.slice.call(shell.children).forEach(function (el) {
      if (el === form) return;
      if (el.tagName === 'H1') return;                        // 无障碍标题留在原处
      main.appendChild(el);
    });

    // ② form 原有内容按顺序分配：第 1、3 个 .sect 归副栏
    var target = main;
    var sectNo = 0;
    nodes.forEach(function (el) {
      if (el.classList && el.classList.contains('sect')) {
        sectNo += 1;
        target = ASIDE_SECTIONS[sectNo] ? aside : main;
      }
      target.appendChild(el);
    });

    form.classList.add('ak-2col');
    shell.setAttribute('data-layout', 'ok');
  });
})();
