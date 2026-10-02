/*
 * 展开块：点别处、或者选完选项，就收回去
 * ------------------------------------------------------------------
 * 之前那版是「鼠标一离开就收」——用户实测太容易误关：想问一句「这个模板多少件」，
 * 指针往旁边一挪就没了。改成两个更符合预期的时机：
 *
 *   ① 点别处：在折叠块以外按下指针 → 所有开着的块收回（点了哪一块就不动哪一块）
 *   ② 选完就收：块里发生 submit（补充模板的「+ N 件」、填写反馈的提交）→ 这一块收回，
 *      动作已经发出了，没必要继续占着位置；确认弹窗随后盖上来时下面已经是收好的。
 *
 * 收回只是把 <details> 的 open 置回 false，DOM 不动，所以**填到一半的内容不会丢**：
 * 再展开还在（真正会丢的是刷新页面）。因此「填写反馈」也一并纳入，不必例外。
 *
 * 两种块不参与：
 *   · .ak-hover 里的折叠块（求解详情）——它本来就随 hover 显隐，别抢它的控制权；
 *   · 手机端「展开添加衣物」(.ak-fold-add)——点空白处常常只是为了收键盘，
 *     把正在填的表单一起收掉不划算。
 *
 * 脚本没加载时页面照旧：点击展开、再点收起，不会自己收。
 */
(function () {
  'use strict';

  function ready(fn) {
    if (document.readyState !== 'loading') fn();
    else document.addEventListener('DOMContentLoaded', fn);
  }

  /** 参与自动收回的折叠块 */
  function managed(d) {
    return !d.closest('.ak-hover') && !d.classList.contains('ak-fold-add');
  }

  function closeOthers(keep) {
    Array.prototype.slice.call(document.querySelectorAll('details')).forEach(
      function (d) {
        if (d === keep || !d.open || !managed(d)) return;
        d.open = false;
      }
    );
  }

  ready(function () {
    // ① 点别处收回。用 pointerdown 的捕获阶段：在导航/聚焦发生之前就收好，
    //    否则点在链接上时页面已经走了，收不收都看不到。
    document.addEventListener('pointerdown', function (e) {
      var inside = e.target && e.target.closest
        ? e.target.closest('details')
        : null;
      if (inside && managed(inside)) return;   // 点在某个参与管理的块里：不动它
      closeOthers(inside);
    }, true);

    // ② 选完就收：块里提交了（套用模板 / 提交反馈），把这一块收起来
    document.addEventListener('submit', function (e) {
      var d = e.target && e.target.closest ? e.target.closest('details') : null;
      if (d && managed(d)) d.open = false;
    }, true);
  });
})();
