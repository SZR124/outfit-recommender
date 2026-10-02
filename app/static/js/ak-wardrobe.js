/*
 * 衣柜页的两处折叠（与推荐页的 ak-layout.js 分开，互不干扰）
 * ------------------------------------------------------------------
 *   1) 「补充模板」那一组按钮 → 默认折叠
 *   2) 手机端（<1080px）的「添加衣物」表单 → 默认折叠
 *
 * 为什么要单独一个文件：ak-layout.js 的准入条件是"本页有 .hero"，
 * 只作用于今日推荐页；衣柜页结构完全不同（.th-in 下只有 .sect 与
 * .split-wide 两个块，内容都在里面），所以按文本定位最稳。
 *
 * 防错原则：所有查找都是"找不到就不做"——任何一环匹配失败，
 * 页面保持原样，不会出现半折叠或空壳。
 */
(function () {
  'use strict';

  // ------------------------------------------------------------------
  // 0) 全站通用：清掉"块自己带的一层浅色底"
  //    用户反复指出的"颜色分层"就是这个——每个容器块比父级亮一点，
  //    层层嵌套就成了深浅条带（衣柜列表每行、配件说明那个内框都是）。
  //    规则克制：
  //      · 只处理**容器块**（有子元素），叶子文本不动
  //      · 只清 rgba(255,255,255,≤0.10) 这种极淡白底
  //      · **按钮/链接/输入/summary 一律保留**——它们靠这层底表示可交互，
  //        清掉就分不出哪里能点了（这是差点踩的坑）
  // ------------------------------------------------------------------
  (function clearFaintTints() {
    function isFaintWhite(color) {
      var m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/.exec(color || '');
      if (!m) return false;
      var alpha = m[4] === undefined ? 1 : parseFloat(m[4]);
      return m[1] === '255' && m[2] === '255' && m[3] === '255' &&
             alpha > 0 && alpha <= 0.10;
    }
    var host = document.querySelector('.th-in');
    if (!host) return;
    var cleared = 0;
    Array.prototype.slice.call(host.querySelectorAll('*')).forEach(function (el) {
      if (el.matches('button, .btn, a, summary, input, textarea, select, label')) return;
      if (!el.children.length) return;
      if (isFaintWhite(getComputedStyle(el).backgroundColor)) {
        el.style.background = 'none';
        cleared += 1;
      }
    });
    if (cleared) console.log('[ak] removed faint tint layers: ' + cleared);
  })();

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  /** 把包含指定文字的那一块包进 <details>（默认收起） */
  function foldByText(shell, needle, label, cls) {
    var leaf = null;
    Array.prototype.slice.call(shell.querySelectorAll('*')).forEach(function (el) {
      if (leaf || el.children.length) return;                 // 只认叶子节点，避免命中大容器
      if ((el.textContent || '').indexOf(needle) >= 0) leaf = el;
    });
    if (!leaf) return null;

    // 往上取一个"像卡片/分组"的祖先；取不到就退回直接父节点
    var block = leaf.closest('.panel, .card, .split-wide > *, section') || leaf.parentElement;
    if (!block || block === shell || block.tagName === 'FORM') block = leaf.parentElement;
    if (!block || block === shell) return null;
    if (block.closest('details.ak-fold')) return null;         // 已经折过就不重复

    var d = document.createElement('details');
    d.className = 'ak-fold ak-fold-wide' + (cls ? ' ' + cls : '');
    var s = document.createElement('summary');
    s.textContent = label;
    d.appendChild(s);
    block.parentNode.insertBefore(d, block);
    d.appendChild(block);
    return d;
  }

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell) return;
    if (shell.querySelector('.hero')) return;                  // 推荐页交给 ak-layout.js
    if (shell.getAttribute('data-ak-wardrobe') === 'ok') return;

    // 1) 补充模板：那一组是「+ 全类别 / + 学生基础款 / …」按钮
    var made = foldByText(shell, '全类别', '补充模板');   // 与「求解详情」同款：◦ + 名称
    if (made) {
      // 展开后里面那行「补充模板」与折叠行重复，隐藏掉
      Array.prototype.slice.call(made.querySelectorAll('*')).forEach(function (el) {
        if (el === made.querySelector('summary')) return;
        if (el.children.length) return;
        if ((el.textContent || '').trim() !== '补充模板') return;
        var row = el.closest('div, p, span') || el;
        row.style.display = 'none';
      });
    }
    if (made) made.classList.add('ak-fold-tpl');

    // 2) 手机端折叠「添加衣物」表单（桌面端保持展开，鼠标操作更方便）
    var narrow = window.matchMedia && window.matchMedia('(max-width: 1079px)').matches;
    if (narrow) {
      var add = foldByText(shell, '加入衣柜', '展开添加衣物');
      if (add) {
        add.classList.add('ak-fold-add');
        add.removeAttribute('open');                            // 手机端默认收起
      }
    }

    // 3) 危险操作（原「危险操作」区块）：改名「重置衣柜」并折叠起来。
    //    先按原文字找，找不到再按新名字找，两种都兼容。
    var danger = foldByText(shell, '重置衣柜', '重置衣柜')
              || foldByText(shell, '危险操作', '重置衣柜');
    if (danger) danger.classList.add('ak-fold-danger');

    // 4) 颜色归位：衣柜列表里的服装名不该用「暖色/金色」——
    //    那是「比昨天更暖」的语义色，借用来染名字在深色下会发黄发绿、很怪。
    //    做法：把暖色与金色的**计算值**取出来（token 在深浅两套主题下不同），
    //    再逐个子元素比对；命中的改回正文墨色，并只打印不静默。
    (function () {
      function probe(v) {
        var d = document.createElement('span');
        d.style.color = 'var(' + v + ')';
        d.style.display = 'none';
        document.body.appendChild(d);
        var c = getComputedStyle(d).color;
        document.body.removeChild(d);
        return c;
      }
      var bad = [probe('--th-gold'), probe('--th-warm-ink')];
      var fixed = [];
      Array.prototype.slice.call(shell.querySelectorAll('*')).forEach(function (el) {
        if (el.children.length) return;
        var c = getComputedStyle(el).color;
        if (bad.indexOf(c) < 0) return;
        el.style.color = 'var(--th-ink)';
        fixed.push((el.textContent || '').trim().slice(0, 8));
      });
      if (fixed.length) {
        console.log('[ak-wardrobe] 暖色文字改回墨色：' + fixed.slice(0, 8).join(' / '));
      }
    })();

    // 5) 「改」浮层的缩放原点 ------------------------------------------------
    //    面板是浮层、宽度对齐行首，而「改」跟在衣物名后面（名字多长它就在多远处）。
    //    入场要从「改」字那一点长出来，原点就不能是写死的百分比——只能量。
    //    所以在这里（打开之前）把按钮中心相对行首的距离算出来，写进 --nick-ox，
    //    CSS 用它当 transform-origin（js 不跑时回落到 0 0，从行首长出）。
    //    字体换行、窗口缩放都会让按钮挪位置，故 resize 时重算一次。
    (function () {
      function sync(details) {
        var btn = details.querySelector('summary');
        var li = details.closest('li');
        if (!btn || !li) return;
        var b = btn.getBoundingClientRect();
        var l = li.getBoundingClientRect();
        if (!b.width || !l.width) return;                  // 不可见时量不出，保持原值
        var ox = (b.left + b.width / 2) - l.left;          // 面板 left:0 = 行的左边缘
        ox = Math.max(0, Math.min(ox, l.width));
        details.style.setProperty('--nick-ox', ox.toFixed(1) + 'px');
      }
      function syncAll() {
        Array.prototype.slice.call(shell.querySelectorAll('.nick-edit')).forEach(sync);
      }
      syncAll();
      window.addEventListener('resize', syncAll, { passive: true });
      // 字体加载完成前后行内文字宽度会变，按钮位置随之偏一点，再量一次
      if (document.fonts && document.fonts.ready) {
        document.fonts.ready.then(syncAll).catch(function () {});
      }
    })();

    shell.setAttribute('data-ak-wardrobe', 'ok');
  });
})();
