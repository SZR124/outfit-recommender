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

    // ③ 天气整块保持原样（用户要求：这一块没必要折叠）

    // ④ 副栏第一个分节（01 热阻求解）：
    //    只把「四行数字读数」放进 hover 弹窗；
    //    说明文字留在外面常显，刻度尺与求解详情也留在外面（用户要求）。
    var heads = aside.querySelectorAll('.sect');
    if (heads.length) {
      var hot = heads[0];
      var body = bodyOf(hot);
      var numbers = body.filter(function (n) { return n.classList && n.classList.contains('strip'); });
      if (numbers.length) {
        var hoverBox = document.createElement('div');
        hoverBox.className = 'ak-hover';
        hot.parentNode.insertBefore(hoverBox, hot);
        hoverBox.appendChild(hot);
        numbers.forEach(function (strip) {
          // 四行读数装进绝对定位的浮层：展开时**覆盖**下面的块，
          // 而不是把整列往下顶（用户要求覆盖而不是长出来）。
          // 说明文字（.strip-note）留在原处，继续常显。
          var pop = document.createElement('div');
          pop.className = 'ak-hover-pop';
          Array.prototype.slice.call(
            strip.querySelectorAll('.strip-item, .strip-arrow')
          ).forEach(function (it) { pop.appendChild(it); });
          hoverBox.appendChild(pop);
          hoverBox.appendChild(strip);          // strip 里只剩说明文字
        });
        hot.setAttribute('title', '鼠标移上来查看读数');
      /* 也能用键盘打开：容器可聚焦，:focus-within 才会命中（见 ak-layout.css） */
      hot.setAttribute('tabindex', '0');
      }
    }

    // ⑤ 副栏里只折叠「穿着反馈」的正文；
    //    「02 配件提示」按用户要求不折叠，正文直接显示。
    Array.prototype.slice.call(aside.querySelectorAll('.sect')).forEach(function (h) {
      if (h.closest('.ak-hover')) return;                  // 01 热阻：由 ④ 处理
      if ((h.textContent || '').indexOf('反馈') < 0) return; // 其余不折
      var body = bodyOf(h);
      if (!body.length) return;
      h.parentNode.insertBefore(fold('展开填写反馈', body), h.nextElementSibling);
    });

    // ⑤b 「02 配件提示」：
    //   · 配件全留在外面（有几个显示几个，一个都不折）；
    //   · 「配件不计入热阻计算…」收进 hover 浮层，而且**只有悬停标题时才出**——
    //     浮层挂的是标题那一块，不是整个分节；否则鼠标一移到配件上，
    //     说明浮层和配件的「原因」气泡会同时冒出来叠在一起（实测过）。
    //   旧版按「留第一个子元素、其余折进浮层」来分——那是为「一个标签 + 一句说明」
    //   写的；出现两个配件时第二个配件就被当成说明折进去了（用户：「怎么有配件被折叠了」）。
    Array.prototype.slice.call(aside.querySelectorAll('.sect')).forEach(function (h) {
      if ((h.textContent || '').indexOf('配件') < 0) return;
      if (h.closest('.ak-hover')) return;
      var body = bodyOf(h);
      if (!body.length) return;

      var box = document.createElement('div');
      box.className = 'ak-hover';
      h.parentNode.insertBefore(box, h);
      box.appendChild(h);                        // 只把标题放进来

      var pop = document.createElement('div');
      pop.className = 'ak-hover-pop ak-hover-pop-gear';

      body.forEach(function (node) {
        var hasAcc = (node.classList && node.classList.contains('acc'))
                  || (node.querySelector && node.querySelector('.acc'));
        if (hasAcc) {
          // 配件：留在外面（紧跟标题块之后），不进 hover 区。
          // 注意插到 box 的**父节点**上：此刻 h 已经在 box 里，
          // 用 h.parentNode 当目标会插进浮层容器，甚至抛 NotFoundError、
          // 把后面几步（说明浮层 / 算法运行信息搬移）全带停——踩过。
          box.parentNode.insertBefore(node, box.nextSibling);
        } else {
          pop.appendChild(node);                 // 说明：收进浮层
        }
      });

      if (pop.children.length) box.appendChild(pop);
      h.setAttribute('title', '鼠标移上来查看说明');
      h.setAttribute('tabindex', '0');
    });

    // ⑤.5 「衣柜保暖能力不足」「昼夜温差…」这类提示：原来压在主栏最底部，
    //      要滚过整套搭配列表才看得到，而它们本质是解释型信息，和副栏的
    //      01 热阻求解 / 02 配件提示 / 03 穿着反馈同性质——整块挪到副栏，
    //      放在「算法运行信息」之前（那是副栏末尾的一枚折叠块）。
    Array.prototype.slice.call(
      main.querySelectorAll('.note-warn, .day-hint')
    ).forEach(function (hint) {
      hint.classList.add('ak-aside-note');
      aside.appendChild(hint);
    });

    // ⑤.6 穿着反馈的两段说明（「反馈会用于校准…」「只有「按推荐穿的」…」）：
    //      原来摊在表单里，一展开就顶着一大段字。它们与 01 热阻求解那四行读数
    //      同性质——是解释，不是要填的东西——所以搬进标题的 hover 弹窗，
    //      表单里只留问题与选项。没有脚本时它们仍是标题下一段常显说明。
    var fbNotes = aside.querySelector('.ak-fb-notes');
    var fbHead = null;
    Array.prototype.slice.call(aside.querySelectorAll('.sect')).forEach(function (h) {
      if (!fbHead && (h.textContent || '').indexOf('穿着反馈') >= 0) fbHead = h;
    });
    if (fbNotes && fbHead) {
      var fbHover = document.createElement('div');
      fbHover.className = 'ak-hover';
      fbHead.parentNode.insertBefore(fbHover, fbHead);
      fbHover.appendChild(fbHead);
      var fbPop = document.createElement('div');
      fbPop.className = 'ak-hover-pop ak-hover-pop-gear';
      fbNotes.parentNode.removeChild(fbNotes);
      fbPop.appendChild(fbNotes);
      fbHover.appendChild(fbPop);
      fbHead.setAttribute('title', '鼠标移上来查看说明');
      fbHead.setAttribute('tabindex', '0');
    }

    // ⑥ 「算法运行信息」其实就是一个 details.raw 的标题（◦ 是同款组件前缀），
    //    所以必须**整块**搬到副栏末尾——上一版只搬了 summary，
    //    结果标题跑到下面、内容还留在「00 今天搭配」下面。
    //    搬过去之后它本身就是「求解详情」同款（同一个组件、同一种展开方式）。
    var mainRaw = main.querySelector('details.raw');
    if (mainRaw) aside.appendChild(mainRaw);

    // ⑦ 标出「随活动强度变化的内容区」，供 js/ak-activity.js 切换时做横向滑动。
    //    范围 = 副栏整列 + 主栏里「今日搭配」分节及其后所有节点。
    //    为什么从分节标题往后整段取：这一段的每一项都随 activity 变
    //    （搭配候选、热阻链路、配件、反馈区），而天气与活动状态本身不变，
    //    留在动画外——控件不动，才看得出是内容在换。
    //    只打类、不搬节点：主栏这些节点是 form 的子节点，包一层反而会
    //    影响 .ak-main 下的分节边距与 form 的提交结构。
    aside.classList.add('ak-swap');
    var swapFrom = null;
    Array.prototype.slice.call(main.querySelectorAll('.sect')).forEach(function (s) {
      if (!swapFrom && (s.textContent || '').indexOf('搭配') >= 0) swapFrom = s;
    });
    /* 天气块与其后的活动状态不随活动强度变化，留在动画外（控件不动，才看得出
       是内容在换）。主栏里 .ak-swap 的标记到 weather-panel 为止——它之后是
       活动状态行（见 index.html 的迁出说明）。找不到 weather-panel 时退回原
       行为（标到末尾）。 */
    var swapStop = main.querySelector('.weather-panel');
    for (var n = swapFrom; n && n !== swapStop; n = n.nextElementSibling) {
      n.classList.add('ak-swap');
    }

    form.classList.add('ak-2col');
    shell.setAttribute('data-layout', 'ok');
  });
})();
