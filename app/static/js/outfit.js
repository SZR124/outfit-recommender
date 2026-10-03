/**
 * 搭配方案：选中后置顶并自动折叠其余
 * ------------------------------------------------------------
 * 交互意图：用户选定一套后，它就应该占据视觉首位，
 * 其余方案收进折叠区，避免三张卡片平铺占掉大量竖向空间。
 *
 * 实现方式是把 DOM 节点在「首位区」与「折叠区」之间搬运——
 * 而不是渲染两套模板或整页重载。
 * 节点搬运的好处是：单选按钮的选中状态、以及表单提交所需的
 * name/value 全部原样保留，无需任何状态同步。
 */
(function () {
  'use strict';

  var area = document.getElementById('outfitArea');
  var primary = document.getElementById('outfitPrimary');
  var more = document.getElementById('outfitMore');
  var rest = document.getElementById('outfitRest');
  if (!area || !primary || !more || !rest) return;

  var NAME = 'input[name="chose_index"]';

  /** 折叠区里的方案数，同步到计数徽标；为 0 时整块隐藏 */
  function syncCount() {
    var n = rest.querySelectorAll('.outfit').length;
    var badge = more.querySelector('.more-count');
    if (badge) badge.textContent = n;
    more.hidden = n === 0;
    if (n === 0) more.open = false;
  }

  area.addEventListener('change', function (e) {
    var input = e.target;
    if (!input.matches || !input.matches(NAME)) return;

    var picked = input.closest('.outfit');
    if (!picked) return;

    var shown = primary.querySelector('.outfit');
    if (shown === picked) return;   // 选的就是当前首位的，无需搬运

    // 首位那张退回折叠区，选中这张上位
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

    // 自动折叠：选完之后视线应回到首位那张
    more.open = false;
    syncCount();
  });

  syncCount();
})();
