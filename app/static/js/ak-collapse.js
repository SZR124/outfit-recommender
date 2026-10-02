/*
 * 展开块：鼠标离开就自己收回
 * ------------------------------------------------------------------
 * 用户要的是「所有弹窗，鼠标一离开就缩回去，展开填写反馈除外」。
 *
 * 这里把「例外」写成一个可判断的规则，而不是逐个点名：
 *   **块里只要有用户可编辑的控件（输入框 / 下拉 / 文本域），就不自动收**。
 *   理由不是审美，是数据：鼠标往外一移就把刚敲的备注、反馈或一个下拉选择
 *   收掉，内容就没了，而且用户不会意识到自己丢了什么。
 *   于是：
 *     · 求解详情、算法运行信息、补充模板、重置衣柜 → 只有文字和按钮 → 自动收
 *     · 展开填写反馈、改（备注 / 档位）、其他方案（选搭配）、位置面板 → 含控件 → 不收
 *   隐藏的 input（csrf 令牌）不算「可编辑」，否则表单类按钮组也会被排除。
 *
 * 为什么用 <details> 的 open 而不是 CSS 动画：这些块本来就是原生 details，
 * 收回只需把 open 置回 false，浏览器自己处理显隐，键盘与无脚本行为都不受影响。
 * 脚本没加载时页面照旧（点击展开、再点收起，不会自己收）。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  /** 有用户可编辑的控件吗（隐藏的 csrf 令牌不算） */
  function hasEditable(d) {
    return !!d.querySelector(
      'input:not([type="hidden"]), select, textarea, [contenteditable="true"]'
    );
  }

  ready(function () {
    Array.prototype.slice.call(document.querySelectorAll('details')).forEach(
      function (d) {
        if (hasEditable(d)) return;
        if (d.getAttribute('data-ak-autoclose') === 'ok') return;
        d.setAttribute('data-ak-autoclose', 'ok');
        d.addEventListener('mouseleave', function () {
          if (d.open) d.open = false;
        });
      }
    );
  });
})();
