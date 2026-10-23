/*
 * 规格书主题：方案切换（2026-10-04，配合 index.html 的 report 分支）
 * ------------------------------------------------------------------
 * 「切换方案」下拉里的每张备选卡被点击时，联动切换主规格：
 * 方案名、编号、构成条、合计热阻、匹配度，并同步隐藏的单选
 * （input[name=chose_index]，反馈表单据此知道用户选了哪套）。
 *
 * 数据来源：模板在分支里渲染了两个 JSON blob——
 *   #recData  { axis, target }        量程与目标（用于条宽换算）
 *   #recSegs  [{name,total,match,items,labels,names}, ...]
 * 为什么走独立文件而不是内联 script：换内容（ak-activity.js）用
 * innerHTML 注入，内联脚本不执行；本文件在 RERUN 名单里，换完重跑。
 *
 * 作用域：只在存在 #recSegs 的页面（日报主题）生效，其余主题直接 return。
 */
(function () {
  'use strict';

  var segsEl = document.getElementById('recSegs');
  if (!segsEl) return;

  var schemes;
  try { schemes = JSON.parse(segsEl.textContent); } catch (e) { return; }
  if (!schemes || schemes.length < 2) return;

  var axis = 1;
  try {
    var metaEl = document.getElementById('recData');
    var meta = metaEl ? JSON.parse(metaEl.textContent) : null;
    if (meta && meta.axis) axis = meta.axis;
  } catch (e2) { /* 量程读不到就用 1，条宽会小一点，不出错 */ }

  var fold = document.getElementById('altFold');
  var bar = document.getElementById('compoBar');
  if (!fold) return;

  var CLS = ['c1', 'c2', 'c3', 'c4'];

  function render(i) {
    var s = schemes[i];
    if (!s) return;
    var nameEl = document.getElementById('recName');
    if (nameEl) nameEl.textContent = s.name;
    var labEl = document.getElementById('recLabel');
    if (labEl) labEl.textContent = '今日搭配 · REC-' + (i < 9 ? '0' : '') + (i + 1);

    var totalEl = document.querySelector('[data-count-key="rp-total"]');
    if (totalEl) { totalEl.textContent = s.total; totalEl.setAttribute('data-count', s.total); }
    var matchEl = document.querySelector('[data-count-key="rp-match"]');
    if (matchEl) { matchEl.textContent = s.match; matchEl.setAttribute('data-count', s.match); }

    if (bar && s.items) {
      var tgt = bar.querySelector('.target');
      var tlab = bar.querySelector('.rp-target-label');
      var html = '';
      for (var k = 0; k < s.items.length; k++) {
        var nm = (s.names && s.names[k]) ? ' ' + s.names[k] : '';
        var lab = s.labels && s.labels[k] ? s.labels[k] : '';
        var txt = lab + nm + ' ' + Number(s.items[k]).toFixed(2);
        html += '<div class="seg-clo ' + CLS[k < 4 ? k : 3] + '" style="width:' +
                (s.items[k] / axis * 100).toFixed(1) + '%"><span>' + txt + '</span></div>';
      }
      bar.innerHTML = html;
      if (tgt) bar.appendChild(tgt);
      if (tlab) bar.appendChild(tlab);
    }

    var radio = document.querySelector('input[name="chose_index"][value="' + i + '"]');
    if (radio) radio.checked = true;

    fold.removeAttribute('open');
  }

  Array.prototype.forEach.call(fold.querySelectorAll('.opts button'), function (b) {
    /* 幂等守卫：本文件在 RERUN 名单里，#altFold 节点若跨重跑存活，
       不设防会给同一按钮再绑一个 click → 一次点击触发多次 render()。 */
    if (b.dataset.akScheme === 'ok') return;
    b.dataset.akScheme = 'ok';
    b.addEventListener('click', function () {
      render(parseInt(b.getAttribute('data-idx'), 10));
    });
  });
})();
