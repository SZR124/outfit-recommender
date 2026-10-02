/*
 * 布局重排：宽主栏（主角＝搭配） + 窄副栏（解释＝热阻链条）
 * ------------------------------------------------------------------
 * 为什么用 JS 而不是改模板：页面现有 DOM 不是"区块"结构，而是
 * 「标题行 + 内容块」混杂、且大段内容都塞在同一个 <form> 里——
 * 这是之前几次纯 CSS 改布局全部错位的根因（已实测确认）。
 *
 * 本脚本按已知结构分组，并且**只移动不含表单控件的展示节点**：
 *   · .strip / .ruler / details.raw / "01 热阻求解"标题行 —— 都是纯展示，
 *     移出 <form> 不影响任何提交（一旦把带 input 的块移出 form，
 *     那些字段就不再属于该表单，提交会丢数据——这是必须避开的雷）。
 *   · 其余（含搭配、配件、反馈）留在主栏，表单结构完全不动。
 *
 * 删掉本文件即完全还原。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell || shell.querySelector('.ak-shell')) return;      // 幂等

    var wrap = document.createElement('div');
    wrap.className = 'ak-shell';
    var main = document.createElement('div');
    main.className = 'ak-main';
    var aside = document.createElement('aside');
    aside.className = 'ak-aside';
    wrap.appendChild(main);
    wrap.appendChild(aside);

    var nodes = Array.prototype.slice.call(shell.children);
    shell.appendChild(wrap);

    var form = null;
    nodes.forEach(function (el) {
      if (el.tagName === 'H1') return;                            // 无障碍标题留在原处
      if (el.tagName === 'FORM') { form = el; main.appendChild(el); return; }
      main.appendChild(el);
    });

    // 主角块：把"今天搭配"那一节标出来，CSS 给它最大的视觉重量
    var firstHead = main.querySelector('.sect');
    if (firstHead && firstHead.parentElement) {
      firstHead.parentElement.classList.add('blk-hero');
    }

    // 副栏：从 form 内搬出纯展示节点（链条 / 刻度尺 / 求解详情）与其标题行
    if (form) {
      var heads = form.querySelectorAll('.sect');
      var head01 = heads.length ? heads[0] : null;               // "01 热阻求解"（form 里第一个）
      if (head01) aside.appendChild(head01);
      ['.strip', '.ruler', 'details.raw'].forEach(function (sel) {
        var el = form.querySelector(sel);
        if (el) aside.appendChild(el);
      });
    }

    shell.setAttribute('data-layout', 'ak-main-aside');
  });
})();
