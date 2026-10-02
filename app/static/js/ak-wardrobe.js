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

  /** 折叠行已经报了名字，框里那行同名标题就是重复的 → 隐藏掉 */
  function hideDupHead(fold, text) {
    if (!fold) return;
    Array.prototype.slice.call(fold.querySelectorAll('*')).forEach(function (el) {
      if (el === fold.querySelector('summary')) return;
      if (el.children.length) return;                          // 只认叶子，避免命中大容器
      if ((el.textContent || '').trim() !== text) return;
      var row = el.closest('div, p, span') || el;
      row.style.display = 'none';
    });
  }

  /** 把「块」折进 <details>（默认收起）。块由调用方给定，不再靠文字去找。
      注意这里不要引用调用方作用域里的 shell —— 它在这一层是 undefined，
      一旦引用就会抛 ReferenceError，把后面整段初始化一起带走（踩过）。 */
  function foldBlock(block, label, cls) {
    if (!block || !block.parentNode) return null;
    if (block.closest('details.ak-fold')) return null;          // 已经折过就不重复
    var d = document.createElement('details');
    d.className = 'ak-fold ak-fold-wide' + (cls ? ' ' + cls : '');
    var s = document.createElement('summary');
    s.textContent = label;
    d.appendChild(s);
    block.parentNode.insertBefore(d, block);
    d.appendChild(block);
    return d;
  }

  /** 兜底：按文字找块（只给「添加衣物」表单用——它没有 data-ak-fold 标记）。
      优先认带标记的祖先，避免把「碰巧含这段文字」的大块一起折进去。 */
  function foldByText(shell, needle, label, cls) {
    var leaf = null;
    Array.prototype.slice.call(shell.querySelectorAll('*')).forEach(function (el) {
      if (leaf || el.children.length) return;                 // 只认叶子节点，避免命中大容器
      if ((el.textContent || '').indexOf(needle) >= 0) leaf = el;
    });
    if (!leaf) return null;
    var block = leaf.closest('[data-ak-fold]')
             || leaf.closest('.panel, .card, .split-wide > *, section')
             || leaf.parentElement;
    if (!block || block === shell || block.tagName === 'FORM') block = leaf.parentElement;
    return foldBlock(block, label, cls);
  }

  ready(function () {
    var shell = document.querySelector('.th-in');
    if (!shell) return;
    if (shell.querySelector('.hero')) return;                  // 推荐页交给 ak-layout.js
    if (shell.getAttribute('data-ak-wardrobe') === 'ok') return;

    // 1) 补充模板：模板里已经标了 data-ak-fold="tpl"，直接折它。
    //    （原来靠搜「全类别」再往上找块——万一匹配到别的块，就会套错、
    //     出现两个「补充模板」这种怪状。标记是确定的，搜索只是猜测。）
    var tplBlock = shell.querySelector('[data-ak-fold="tpl"]');
    var made = foldBlock(tplBlock, '补充模板');
    hideDupHead(made, '补充模板');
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

    // 3) 危险操作：**不再折叠**。模板里那个表单本身就是一行「◦ 重置衣柜」样式
    //    （.ak-danger-row），点它直接进确认弹窗，所以这里什么都不用做。

    // 4) 清单不做「展开全部」按钮：用户要的是**框内滚动**（一屏五张左右，
    //    滚轮在框里滚、滚到底不带动整页），这套完全由 CSS 实现
    //    （.layer-panel .list 的 max-height + overflow-y）。
    //    曾经在这里加过 FOLD_AT 折叠按钮，按用户澄清已移除。
    //
    // 4.1) 被覆盖的卡片：轻微缩小 + 变暗（.is-covered）。
    //      粘性堆叠里，前面那些已经被后面那张压住的卡应当「退后」一点。
    //      判定用几何而不是序号：只要**后面任意一张卡的上边**离这张卡的上边不到 20px，
    //      就说明它正被压住（正常排布时两张相距约 100px，不会误判）。
    function paintCovered() {
      Array.prototype.slice.call(shell.querySelectorAll('.layer-panel .list'))
        .forEach(function (list) {
          var lis = Array.prototype.slice.call(list.querySelectorAll('li'));
          var listTop = list.getBoundingClientRect().top;
          var tops = lis.map(function (li) {
            return li.getBoundingClientRect().top;
          });
          lis.forEach(function (li, i) {
            var covered = false;
            // 打开「改」的那一行**永远不算被覆盖**：它是当前操作对象，
            // 一旦被标上 .is-covered，里面的浮层会继承 opacity .72 + scale(.972)，
            // 看起来就是"发灰、被下面的卡片穿过去"（用户报的就是这个）。
            if (!li.querySelector('details[open]')) {
              for (var j = i + 1; j < lis.length; j++) {
                if (tops[j] <= tops[i] + 20) { covered = true; break; }
              }
            }
            li.classList.toggle('is-covered', covered);
            // 正在被"钉住"的那张（上边贴在容器顶）：给它一个明确的抬升投影，
            // 否则它和下张卡之间那 10 来像素的重叠看起来像"卡片底下多了一层"
            // （实测：清单滚 19px 时，第 1 张钉在 206–302，第 2 张自然位置 290）。
            var stuck = tops[i] <= listTop + 9;
            li.classList.toggle('is-stuck', stuck && !covered);
          });
        });
    }
    var paintRaf = 0;
    function queuePaint() {
      if (paintRaf) return;
      paintRaf = window.requestAnimationFrame(function () {
        paintRaf = 0;
        paintCovered();
      });
    }
    // 浮层朝上还是朝下：下方空间不足时向上弹。
    // 这样就不必给清单预留 240px 的 padding —— 预留会让清单变高、把下面的内容顶走，
    // 用户的原话是「输入改字弹窗的时候其他部分不要动」。
    function placePanel(list, details) {
      var panel = details.querySelector('.nick-panel');
      var li = details.closest('li');
      if (!panel || !li) return;
      panel.classList.remove('is-up');
      var box = list.getBoundingClientRect();
      var row = li.getBoundingClientRect();
      var need = panel.offsetHeight + 10;
      var below = box.bottom - row.bottom;   // 行下方还有多少可见空间
      var above = row.top - box.top;         // 行上方还有多少
      if (below < need && above > below) {
        panel.classList.add('is-up');
      }
    }

    Array.prototype.slice.call(shell.querySelectorAll('.layer-panel .list'))
      .forEach(function (list) {
        list.addEventListener('scroll', queuePaint, { passive: true });
        // 打开/收起「改」：重算「被覆盖」状态（否则刚打开的那一行仍带着上一次的
        // .is-covered，里面的浮层被一起压暗、缩小），并决定浮层朝上还是朝下。
        list.addEventListener('toggle', function (e) {
          queuePaint();
          var d = e.target;
          if (d && d.tagName === 'DETAILS' && d.open && d.classList.contains('nick-edit')) {
            placePanel(list, d);
          }
        }, true);
      });
    window.addEventListener('resize', queuePaint, { passive: true });
    paintCovered();

    // 4.2) 衣物卡的**选中态**：点卡片选中，再点取消（单选）。
    //      点里面的按钮 / 「改」的折叠面板不算选中，免得和操作打架。
    //      键盘：Tab 到卡片，回车或空格切换。
    Array.prototype.slice.call(shell.querySelectorAll('.layer-panel .list'))
      .forEach(function (list) {
        Array.prototype.slice.call(list.querySelectorAll('li')).forEach(function (li) {
          if (li.getAttribute('data-ak-sel') === '1') return;
          li.setAttribute('data-ak-sel', '1');
          li.setAttribute('tabindex', '0');
          function toggle() {
            var on = !li.classList.contains('is-sel');
            Array.prototype.slice.call(list.querySelectorAll('li.is-sel'))
              .forEach(function (o) { o.classList.remove('is-sel'); });
            if (on) li.classList.add('is-sel');
          }
          function guarded(e) {
            return !!(e.target.closest &&
                      e.target.closest('button, summary, a, input, label, details'));
          }
          li.addEventListener('click', function (e) {
            if (guarded(e)) return;
            toggle();
          });
          li.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter' && e.key !== ' ') return;
            if (guarded(e)) return;
            e.preventDefault();
            toggle();
          });
        });
      });

    // 3.5) 分层切换：五层的清单不再一路竖排，改成一条滑动分段——
    //      选中块滑到点的那一层，内容区横向滑走再滑入（与推荐页「活动状态」同一种手感；
    //      那边是滑动后跳转，这边是页内换面板，所以各有各的文件）。
    //
    //      为什么只留一层：26 件时右栏接近 3000px，想看「鞋履」得滚很久，
    //      而每一层的结构完全一样，比较它们时反而是干扰。
    //
    //      没有脚本时这一整段不执行：.layer-switch 不显示、面板一层不少地排着，
    //      页面就是原来的样子（rail 由 .is-js 放出来）。
    (function layerTabs() {
      var wrap = document.getElementById('layerSwitch');
      var rail = document.getElementById('layerSeg');
      var stage = document.getElementById('layerStage');
      if (!wrap || !rail || !stage) return;

      var tabs = Array.prototype.slice.call(rail.querySelectorAll('[data-layer]'));
      var panels = Array.prototype.slice.call(stage.querySelectorAll('[data-layer]'));
      if (tabs.length < 2 || panels.length < 2) return;

      // 先放出来再量：wrap 默认 display:none、轨道也要 .is-js 才有尺寸与滑块，
      // 顺序反了量到的宽度就是 0（滑块会贴在左上角）。
      wrap.classList.add('is-js');
      rail.classList.add('is-js');

      // 每块清单自己的标题行（「外层 7」）与轨道上选中的那一项重复，
      // 上了分段就把它收掉；没有脚本时标题行是唯一的层名，所以要留着。
      // 用行内 display:none：那一行自带行内 display:flex，
      // hidden 属性（UA 的 [hidden]{display:none}）压不过作者行内样式。
      panels.forEach(function (p) {
        var head = p.firstElementChild;
        if (head) head.style.display = 'none';
      });

      var glider = rail.querySelector('.seg-glider');
      if (!glider) {
        glider = document.createElement('span');
        glider.className = 'seg-glider';
        glider.setAttribute('aria-hidden', 'true');
        rail.insertBefore(glider, rail.firstChild);
      }
      var reduce = !!(window.matchMedia &&
                      window.matchMedia('(prefers-reduced-motion: reduce)').matches);
      var DUR = 190;                                   // 与 app.css 的两段动画同长

      function panelOf(layer) {
        for (var i = 0; i < panels.length; i++) {
          if (panels[i].getAttribute('data-layer') === layer) return panels[i];
        }
        return null;
      }
      function tabOf(layer) {
        for (var i = 0; i < tabs.length; i++) {
          if (tabs[i].getAttribute('data-layer') === layer) return tabs[i];
        }
        return null;
      }

      var current = null;

      /** 滑块贴到某一项上。animate=false 用于首屏定位与改窗口尺寸 */
      function place(tab, animate) {
        if (!tab) return;
        if (!animate) rail.classList.remove('is-ready');
        glider.style.width = tab.offsetWidth + 'px';
        glider.style.transform = 'translateX(' + tab.offsetLeft + 'px)';
        if (!animate) {
          void glider.offsetWidth;                     // 强制一次样式计算，别把两步并成一帧
          rail.classList.add('is-ready');
        }
      }

      function select(tab) {
        tabs.forEach(function (t) {
          var on = t === tab;
          t.classList.toggle('on', on);
          t.setAttribute('aria-selected', on ? 'true' : 'false');
          t.setAttribute('tabindex', on ? '0' : '-1');
        });
      }

      /** 切到某一层。dir 取 'fwd'（往右点）/ 'back' */
      function show(tab, dir, animate) {
        var layer = tab.getAttribute('data-layer');
        var next = panelOf(layer);
        if (!next || next === current) return;

        var prev = current;
        current = next;
        place(tab, animate);
        select(tab);
        if (rail.scrollWidth > rail.clientWidth + 1) {
          rail.scrollTo({ left: Math.max(0, tab.offsetLeft -
                          (rail.clientWidth - tab.offsetWidth) / 2),
                          behavior: (animate && !reduce) ? 'smooth' : 'auto' });
        }

        function reveal() {
          panels.forEach(function (p) { if (p !== next) p.hidden = true; });
          next.hidden = false;
          if (!animate || reduce) {
            next.classList.remove('is-in-fwd', 'is-in-back');
            return;
          }
          next.classList.remove('is-in-fwd', 'is-in-back');
          void next.offsetWidth;
          next.classList.add(dir === 'back' ? 'is-in-back' : 'is-in-fwd');
          setTimeout(function () {
            next.classList.remove('is-in-fwd', 'is-in-back');
          }, DUR + 40);
        }

        if (!prev || !animate || reduce) { reveal(); return; }

        prev.classList.add(dir === 'back' ? 'is-out-back' : 'is-out-fwd');
        setTimeout(function () {
          prev.classList.remove('is-out-back', 'is-out-fwd');
          reveal();
        }, DUR);
      }

      // 首屏：只留下第一层（也就是带 .on 的那一项），其余先藏起来
      var first = tabs[0];
      tabs.forEach(function (t) {
        if (t.classList.contains('on')) first = t;
      });
      current = null;
      show(first, 'fwd', false);

      tabs.forEach(function (tab, i) {
        tab.addEventListener('click', function (e) {
          e.preventDefault();
          var cur = tabs.indexOf(currentTab());
          if (tab === currentTab()) return;
          show(tab, i > cur ? 'fwd' : 'back', true);
        });
      });

      // 键盘：tablist 的标准是左右键在页签之间移动
      rail.addEventListener('keydown', function (e) {
        var i = tabs.indexOf(currentTab());
        if (i < 0) return;
        var j = -1;
        if (e.key === 'ArrowRight') j = (i + 1) % tabs.length;
        else if (e.key === 'ArrowLeft') j = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === 'Home') j = 0;
        else if (e.key === 'End') j = tabs.length - 1;
        if (j < 0) return;
        e.preventDefault();
        tabs[j].focus();
        show(tabs[j], j >= i ? 'fwd' : 'back', true);
      });

      function currentTab() {
        for (var k = 0; k < tabs.length; k++) {
          if (tabs[k].classList.contains('on')) return tabs[k];
        }
        return tabs[0];
      }

      window.addEventListener('resize', function () {
        place(currentTab(), false);
      }, { passive: true });
      if (document.fonts && document.fonts.ready) {
        document.fonts.ready.then(function () { place(currentTab(), false); })
          .catch(function () {});
      }
      wrap.setAttribute('data-layer-tabs', 'ok');
    })();

    // 3.6) 清单现在是**框内滚动**的（.layer-panel .list 有 max-height）：
    //      打开「改」时把浮层带进可见范围，否则最后一行的浮层会落在容器下沿之外。
    //      自己算需要的位移，只动这个滚动容器——scrollIntoView 会连带滚整页，
    //      而且它在浮层布局落定前量不准（实测仍差 21px）。
    Array.prototype.slice.call(shell.querySelectorAll('details.nick-edit'))
      .forEach(function (d) {
        if (d.getAttribute('data-ak-reveal') === '1') return;
        d.setAttribute('data-ak-reveal', '1');
        d.addEventListener('toggle', function () {
          if (!d.open) return;
          // 浮层出现后布局还会动（.nick-panel 的高度要看内容），所以校两次；
          // 底部留白由 CSS 负责（.list:has(details[open]) 的 padding-bottom），
          // 这里只把已经存在的滚动余量用掉。
          var tries = 0;
          function adjust() {
            if (tries++ > 3) return;
            var panel = d.querySelector('.nick-panel');
            var list = d.closest('.list');
            if (!panel || !list) return;
            var over = panel.getBoundingClientRect().bottom
                     - list.getBoundingClientRect().bottom;
            if (over > 0) {
              list.scrollTop += over + 12;    // 留一点呼吸
              if (tries > 3) {
                list.scrollTop = list.scrollHeight;   // 兜底：直接滚到底
              } else {
                requestAnimationFrame(adjust);
              }
            }
          }
          requestAnimationFrame(adjust);
        });
      });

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
