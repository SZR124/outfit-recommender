/**
 * 录入表单的「厚薄档位」参照件选择
 * ------------------------------------------------------------
 * 三档不是绝对值，而是**相对用户衣柜里某一件同类衣物**说的：
 *
 *     薄一些 / 厚一些 = 参照件热阻 × (该类薄档或厚档 ÷ 该类默认档)
 *     差不多         = 参照件热阻
 *
 * 换算规则见 app/services/clo_tiers.py，本文件只负责让用户挑「跟哪件比」。
 * 界面上刻意**不显示 clo 数值**——普通用户看不懂 0.几，也没必要懂。
 *
 * 为什么需要脚本
 * --------------
 * 能跟哪几件比，取决于用户选的类别；而类别是客户端选择，服务端渲染时
 * 还不知道。于是把「类别 → 该类已有的衣物」清单一次性随页面发下来
 * （#tier-anchor-data），这里在切换类别时填充下拉框。
 *
 * 没有 JS 时该下拉不显示，服务端会按「该类最早录入的那件」兜底
 * （见 app/routes/wardrobe.py 的 _anchor_item），功能不受影响。
 *
 * 无框架依赖，纯原生实现。
 */
(function () {
  'use strict';

  var dataEl = document.getElementById('tier-anchor-data');
  var select = document.getElementById('categorySelect');
  var picker = document.getElementById('tierCompare');
  var anchorSelect = document.getElementById('anchorSelect');
  var hint = document.getElementById('tierHint');
  if (!dataEl || !select || !picker || !anchorSelect) return;

  var table;
  try {
    table = JSON.parse(dataEl.textContent);
  } catch (err) {
    return;   // JSON 坏了就保留服务端给的静态说明，不影响提交
  }

  function fill(items) {
    /* 保留用户已选的参照件：旧写法无条件把 value 重置回第一件，
       用户选好参照后又切了一次类别（哪怕切回来），选择就丢了。 */
    var prev = anchorSelect.value;
    anchorSelect.innerHTML = '';
    var plain = document.createElement('option');
    plain.value = '0';
    plain.textContent = '按类别默认（不跟别的比）';
    anchorSelect.appendChild(plain);
    items.forEach(function (item) {
      var opt = document.createElement('option');
      opt.value = String(item.id);
      opt.textContent = item.name;
      anchorSelect.appendChild(opt);
    });
    // 上一件若在新列表里仍然存在就恢复；否则默认选第一件
    // （即最早录入的那件，与服务端的兜底规则一致），这样用户不动下拉
    // 也能得到「跟我已有的那件比」这个默认行为。
    if (prev && prev !== '0' && items.some(function (i) { return String(i.id) === prev; })) {
      anchorSelect.value = prev;
    } else {
      anchorSelect.value = items.length ? String(items[0].id) : '0';
    }
  }

  function render() {
    var items = table[String(select.value)] || [];
    if (!items.length) {
      picker.hidden = true;
      if (hint) {
        hint.textContent = select.value
          ? '这类还没有别的衣服，按标准档位'
          : '选好类别后，可以指定跟衣柜里哪一件比厚薄';
      }
      return;
    }
    fill(items);
    picker.hidden = false;
    if (hint) hint.textContent = '';
  }

  select.addEventListener('change', render);
  render();
})();
