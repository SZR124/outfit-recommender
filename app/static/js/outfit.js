/**
 * 搭配方案：序号切换器选中后置顶（原「备选行点选」升级为分节头里的编号切换器）
 * ------------------------------------------------------------
 * 交互意图：用户选定一套后，它就应该占据视觉首位，其余方案留在 DOM 里
 * 占位（radio 仍在，供反馈表单提交 chose_index），但不再可见。
 *
 * 挑选的入口是分节头行尾的序号切换器 #.alt-switch（01/02/03，一票一套）——
 * 点它 → 选中对应的隐藏 radio → 这里的 change 逻辑把该套搬到 #outfitPrimary。
 * 因为 #outfitRest 恒为 hidden，搬运后其余方案自然不可见。
 *
 * 实现方式是把 DOM 节点在「首位区」与「备选区」之间搬运——
 * 而不是渲染两套模板或整页重载。节点搬运的好处是：单选按钮的选中状态、
 * 以及表单提交所需的 name/value 全部原样保留。
 *
 * 2026-10-04AY：可见备选行撤掉，改分节头序号切换器：
 *   · #outfitRest 恒 hidden（模板加了 hidden，这里也不再解开）；
 *   · 新增 syncSwitcher()：按当前 checked 的 radio 值点亮对应编号；
 *   · 切换器点击 → 选中 radio（change 冒泡到 area，走同一段搬运逻辑）。
 *   · 换内容（ak-activity.js）会整块重建 .th-in 并重跑本脚本，切换器随之重建，
 *     无残留监听。
 * 2026-10-04BC：切换器改用「活动状态」那套 .seg-slide 标签式分段控件（用户：
 *   「切换的动效和切换活动状态一样」）：syncSwitcher() 由点亮 .is-on 改为转移
 *   .on，并复刻 ak-activity.js 的 place() 把 .seg-glider 挪到选中项（首屏不动、
 *   点选时滑动）；模板容器早已挂 .seg.seg-slide，外观由 focus.css 第 4 节统一给。
 */
(function () {
  'use strict';

  var area = document.getElementById('outfitArea');
  var primary = document.getElementById('outfitPrimary');
  var rest = document.getElementById('outfitRest');
  if (!area || !primary || !rest) return;

  var NAME = 'input[name="chose_index"]';
  var switcher = document.querySelector('.alt-switch');
  /* 序号切换器与「活动状态」共用同一套滑块机制（.seg-slide）：给它加
     .is-js/.is-ready，把 .seg-glider 挪到选中项——逻辑复刻 ak-activity.js
     的 place()，所以两个控件的动效完全一致（不再用 daynav-pop 弹跳）。 */
  var glider = switcher ? switcher.querySelector('.seg-glider') : null;
  /* 2026-10-23：glider 缺失时自建一个（与 ak-activity.js 同一手法）。
     旧写法 switcher 有、glider 没有时 placeGlider 全程静默 no-op——将来模板
     改动漏了 glider，表现就是"编号点亮了但滑块不动"，还查不到错在哪。 */
  if (switcher && !glider) {
    glider = document.createElement('span');
    glider.className = 'seg-glider';
    glider.setAttribute('aria-hidden', 'true');
    switcher.insertBefore(glider, switcher.firstChild);
  }
  if (switcher && glider) switcher.classList.add('is-js');

  /* 备选区恒收起：其余候选只在 DOM 里占位（label + 自己的 radio）。
     不写 `rest.hidden = true` 也行（模板已带 hidden），但这里显式说清意图，
     并挡掉任何将来把选中主卡搬进来后误显示的可能。 */
  rest.hidden = true;

  /** 把滑块贴到当前选中（.on）的编号上。animate=false 用于首屏定位与字体就绪后。
      与 ak-activity.js 的 place() 同一套：取掉 .is-ready → 写 width/transform →
      强制一次样式计算 → 加回 .is-ready（否则首屏会看到滑块从左边滑过来）。 */
  function placeGlider(animate) {
    if (!switcher || !glider) return;
    var items = switcher.querySelectorAll('.alt-switch-i');
    var cur = null;
    for (var i = 0; i < items.length; i++) {
      if (items[i].classList.contains('on')) { cur = items[i]; break; }
    }
    if (!cur) return;
    if (!animate) switcher.classList.remove('is-ready');
    glider.style.width = cur.offsetWidth + 'px';
    glider.style.transform = 'translateX(' + cur.offsetLeft + 'px)';
    if (!animate) {
      void glider.offsetWidth;
      switcher.classList.add('is-ready');
    }
  }

  /** 序号切换器：把当前首位对应的编号点亮（.on + aria-pressed），滑块跟过去 */
  function syncSwitcher(animate) {
    if (!switcher) return;
    var checked = area.querySelector(NAME + ':checked');
    var v = checked ? checked.value : '0';
    var items = switcher.querySelectorAll('.alt-switch-i');
    for (var i = 0; i < items.length; i++) {
      var on = items[i].getAttribute('data-idx') === v;
      items[i].classList.toggle('on', on);
      items[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    placeGlider(animate === true);
  }

  /* 点编号 → 选中对应的隐藏 radio。radio 的 change 会冒泡到 area，
     由下面统一做「搬运 + 点亮编号」，所以这里只管选中，不重复搬运。 */
  if (switcher) {
    switcher.addEventListener('click', function (e) {
      var btn = e.target.closest ? e.target.closest('.alt-switch-i') : null;
      if (!btn) return;
      var radio = area.querySelector(
        'input[name="chose_index"][value="' + btn.getAttribute('data-idx') + '"]');
      if (radio && !radio.checked) radio.click();
    });
  }

  area.addEventListener('change', function (e) {
    var input = e.target;
    if (!input.matches || !input.matches(NAME)) return;

    var picked = input.closest('.outfit');
    if (!picked) return;

    var shown = primary.querySelector('.outfit');
    if (shown === picked) return;   // 选的就是当前首位的，无需搬运

    /* 2026-10-10L：合计热阻要像切日期那样**滚**一下，而不是「啪」地跳过去。
       切日期走 ak-activity.js 的换内容管线（自带 count-up），而这里只搬 DOM，
       所以手动接一次：先记下现在屏幕上显示的那个值（旧卡片的总数），搬完把新卡片
       的读数摁回旧值、再滚到它自己的终值 —— 复用同一套 easing 与落定辉光（5f）。
       取不到旧值（首屏 / 旧卡片没有读数）就不滚，退回原来的直接显示。 */
    var oldNum = shown ? shown.querySelector('[data-count-key]') : null;
    var from = oldNum ? parseFloat(oldNum.textContent) : NaN;

    // 首位那张退回备选区，选中这张上位
    if (shown) {
      shown.classList.remove('outfit-first');
      rest.appendChild(shown);
    }
    picked.classList.add('outfit-first');
    primary.appendChild(picked);

    /* 角标「重锁」：节点是搬过来的，CSS 动画不因 appendChild 重播，
       这里手动给一次 .is-relock 让右上取景角标淡入重画（focus.css 第 20 节）。
       两次 offsetWidth 之间强制一次重算，保证移除后再加类动画会重新播。 */
    picked.classList.remove('is-relock');
    void picked.offsetWidth;
    picked.classList.add('is-relock');

    /* 与上面的搬运同一个任务里执行：先摁回旧值再放开，中间画不出一帧新值 */
    if (window.__akRollTo) {
      var newNum = picked.querySelector('[data-count-key]');
      if (newNum) window.__akRollTo(newNum, from);
    }

    syncSwitcher(true);

    /* 切换后把主卡带回视野：用户可能已经在页面下方才点 01/02/03，
       内容虽然换了但看不到，就会觉得"点了没反应"（本条来自实际反馈）。
       只在主卡被顶栏挡住、或整块在视口外时才滚。 */
    var pr = primary.getBoundingClientRect();
    var bar = document.querySelector('.topbar');
    var barH = bar ? bar.getBoundingClientRect().height : 0;
    var hidden = pr.top < barH + 8 || pr.bottom > window.innerHeight + 1;
    if (hidden) {
      var reduce = window.matchMedia
        && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      var target = Math.max(0, pr.top + window.scrollY - barH - 12);
      try {
        window.scrollTo({ top: target, behavior: reduce ? 'auto' : 'smooth' });
      } catch (err) {
        window.scrollTo(0, target);
      }
    }
  });

  /* 首屏定位滑块（不动），字体加载完再量一次（标签宽度会变） */
  syncSwitcher(false);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      placeGlider(false);
    }).catch(function () {});
  }
})();
