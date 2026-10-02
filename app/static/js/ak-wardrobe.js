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

    shell.setAttribute('data-ak-wardrobe', 'ok');
  });
})();
