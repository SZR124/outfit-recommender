/*
 * 布局重排 + 渐进披露（仅「今日推荐」页）
 * ------------------------------------------------------------------
 * 目标：
 *   主栏（宽）= 天气 + 活动状态 + 搭配
 *   副栏（窄）= 01 热阻求解（只留标题，鼠标移上去才弹出四行读数）
 *              + 02 配件提示（折叠）
 *              + 03 穿着反馈（折叠）
 *
 * 安全约束（踩过或差点踩的）：
 *   · 表单控件不能离开 <form>：两栏与折叠用的 <details> 都建在 form 内部，
 *     收起状态下的 input 依然属于表单、依然会提交（实测 31 个控件一个不少）。
 *   · 副栏与主栏必须从同一条基线起算：天气与活动状态被一并放进主栏，
 *     否则副栏会被顶下去、右上角空出一大块（上一版就是这么变丑的）。
 *   · 分节归属按 form 内子节点出现顺序扫描，不用 heads[i] 硬取
 *     （曾 off-by-one 取成「02 配件提示」）。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  // 副栏承载的分节：01 热阻求解、02 配件提示、03 穿着反馈
  var ASIDE_SECTIONS = { 1: true, 2: true, 3: true };

  /** 把节点包进 <details>（默认收起） */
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

  /** 某个分节标题之后、下一个 .sect 之前的兄弟节点 = 该分节的正文 */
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
    if (!shell.querySelector('.hero')) return;                   // ★ 只作用于今日推荐页
    if (shell.getAttribute('data-layout') === 'ok') return;       // 幂等

    var form = shell.querySelector('form');
    if (!form) return;

    var main = document.createElement('div');
    main.className = 'ak-main';
    var aside = document.createElement('aside');
    aside.className = 'ak-aside';

    var nodes = Array.prototype.slice.call(form.children);
    form.appendChild(main);
    form.appendChild(aside);

    // ① form 之外的展示节点（天气、活动状态）→ 主栏顶部，保证两栏同基线
    Array.prototype.slice.call(shell.children).forEach(function (el) {
      if (el === form) return;
      if (el.tagName === 'H1') return;
      main.appendChild(el);
    });

    // ② 按出现顺序分配：01/02/03 归副栏，其余（搭配）留主栏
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

    // ③ 天气：折掉次要指标（湿度/风速/降水）与温区行；
    //    气温、体感、天气三个主读数留在外面。
    var hero = main.querySelector('.hero');
    if (hero) {
      var metrics = hero.querySelectorAll('.hero-metrics > .metric');
      var extras = [];
      for (var i = 3; i < metrics.length; i++) extras.push(metrics[i]);
      var span = hero.querySelector('.hero-span');
      if (span) extras.push(span);
      if (extras.length) {
        hero.appendChild(fold('更多天气：湿度 / 风速 / 降水 / 温区', extras, 'ak-fold-weather'));
      }
    }

    // ④ 副栏第一个分节（01 热阻求解）→ 只留标题，鼠标移上去才弹出读数
    var heads = aside.querySelectorAll('.sect');
    if (heads.length) {
      var hot = heads[0];
      var hotBody = bodyOf(hot);
      if (hotBody.length) {
        var hoverBox = document.createElement('div');
        hoverBox.className = 'ak-hover';
        hot.parentNode.insertBefore(hoverBox, hot);
        hoverBox.appendChild(hot);
        hotBody.forEach(function (n) { hoverBox.appendChild(n); });
        hot.setAttribute('title', '鼠标移上来查看读数');
      }
    }

    // ⑤ 副栏其余分节（02 配件 / 03 反馈）→ 正文折叠，标题留作一行
    Array.prototype.slice.call(aside.querySelectorAll('.sect')).forEach(function (h) {
      if (h.closest('.ak-hover')) return;              // 01 已由 ④ 处理
      var body = bodyOf(h);
      if (!body.length) return;
      var label = (h.textContent || '').indexOf('反馈') >= 0 ? '展开填写反馈' : '展开查看';
      h.parentNode.insertBefore(fold(label, body), h.nextElementSibling);
    });

    form.classList.add('ak-2col');
    shell.setAttribute('data-layout', 'ok');
  });
})();
