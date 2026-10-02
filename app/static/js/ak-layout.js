/*
 * 布局重排 + 次要信息折叠（仅「今日推荐」页）
 * ------------------------------------------------------------------
 * 三件事：
 *   1) 主栏（天气 + 活动 + 搭配 + 配件） / 副栏（热阻解释 + 穿着反馈）
 *   2) 只在本页生效（准入条件：本页有 .hero；衣柜页没有）
 *   3) 次要信息默认折叠——主要信息一屏看完，细节按需展开
 *
 * 安全约束（都是踩过或差点踩的）：
 *   · 表单控件不能离开 <form>：两栏都建在 form 内部，折叠用的 <details>
 *     也在 form 内部——<details> 收起时其中的 input 依然属于表单、依然会提交，
 *     所以反馈表单可以安全折叠。
 *   · 上一版把天气留在 form 外，副栏被顶下去、右上角空出一大块 → 布局失衡。
 *     这一版把天气与活动状态一并放进主栏，两栏从同一条基线起算。
 *   · 归属按 form 内子节点的出现顺序扫描（第 1、3 个 .sect 归副栏），
 *     不用 heads[i] 硬取（上一版 off-by-one 取成了「02 配件提示」）。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  var ASIDE_SECTIONS = { 1: true, 3: true };

  /** 把若干节点包进一个 <details>，返回该 details */
  function fold(summaryText, nodes, cls) {
    var d = document.createElement('details');
    d.className = 'ak-fold' + (cls ? ' ' + cls : '');
    var s = document.createElement('summary');
    s.textContent = summaryText;
    d.appendChild(s);
    nodes.forEach(function (n) {
      if (n && n.parentElement) d.appendChild(n);
    });
    return d;
  }

  /** 取某个分节标题之后、下一个 .sect 之前的兄弟节点（分节的正文） */
  function bodyOf(head) {
    var out = [];
    var el = head.nextElementSibling;
    while (el && !(el.classList && el.classList.contains('sect'))) {
      out.push(el);
      el = el.nextElementSibling;
    }
    return out;
  }

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell) return;
    if (!shell.querySelector('.hero')) return;                 // ★ 只作用于今日推荐页
    if (shell.getAttribute('data-layout') === 'ok') return;     // 幂等

    var form = shell.querySelector('form');
    if (!form) return;

    var main = document.createElement('div');
    main.className = 'ak-main';
    var aside = document.createElement('aside');
    aside.className = 'ak-aside';

    var nodes = Array.prototype.slice.call(form.children);
    form.appendChild(main);
    form.appendChild(aside);

    // ① form 之外的展示节点（天气、活动状态）→ 主栏顶部，两栏因此同基线
    Array.prototype.slice.call(shell.children).forEach(function (el) {
      if (el === form) return;
      if (el.tagName === 'H1') return;
      main.appendChild(el);
    });

    // ② form 原有内容按顺序分配
    var target = main;
    var sectNo = 0;
    nodes.forEach(function (el) {
      if (el.classList && el.classList.contains('sect')) {
        sectNo += 1;
        target = ASIDE_SECTIONS[sectNo] ? aside : main;
      }
      target.appendChild(el);
    });

    // ③ 折叠一：天气的次要指标（湿度 / 风速 / 降水）与温区那一行
    //    保留气温、体感、天气三个主要读数在外。
    var hero = main.querySelector('.hero');
    if (hero) {
      var metrics = hero.querySelectorAll('.hero-metrics > .metric');
      var extras = [];
      // 0=气温 1=体感 2=天气 —— 这三个是主读数，留在外面；
      // 从第 4 项（湿度）开始折。上一版从 2 开始，把「天气」也折进去了。
      for (var i = 3; i < metrics.length; i++) extras.push(metrics[i]);
      var span = hero.querySelector('.hero-span');
      if (span) extras.push(span);
      if (extras.length) {
        hero.appendChild(fold('更多天气：湿度 / 风速 / 降水 / 温区', extras, 'ak-fold-weather'));
      }
    }

    // ④ 折叠二：副栏「03 穿着反馈」的正文（表单控件仍在 form 内，提交不受影响）
    var asideHeads = aside.querySelectorAll('.sect');
    for (var k = 0; k < asideHeads.length; k++) {
      var label = asideHeads[k].textContent || '';
      if (label.indexOf('反馈') >= 0) {
        var body = bodyOf(asideHeads[k]);
        if (body.length) {
          asideHeads[k].parentNode.insertBefore(
            fold('展开填写反馈', body, 'ak-fold-feedback'),
            asideHeads[k].nextElementSibling);
        }
        break;
      }
    }

    // ⑤ 折叠三：主栏「02 配件提示」的正文（很短，但保持同一套折叠规则）
    var mainHeads = main.querySelectorAll('.sect');
    for (var j = 0; j < mainHeads.length; j++) {
      var t = mainHeads[j].textContent || '';
      if (t.indexOf('配件') >= 0) {
        var b2 = bodyOf(mainHeads[j]);
        if (b2.length) {
          mainHeads[j].parentNode.insertBefore(
            fold('展开查看', b2, 'ak-fold-gear'),
            mainHeads[j].nextElementSibling);
        }
        break;
      }
    }

    form.classList.add('ak-2col');
    shell.setAttribute('data-layout', 'ok');
  });
})();
