/*
 * 表单提交反馈 —— 加载状态（design checklist 里唯一缺的一项）
 * ------------------------------------------------------------------
 * 本项目的表单都是整页 POST（提交 → 服务器处理 → 整页跳转）。从按下到页面
 * 换掉之间有几百毫秒到几秒的空档，期间按钮毫无变化，用户会以为没点上而
 * 重复点击，于是重复提交。
 *
 * 这里在提交瞬间给出「处理中…」+ 转圈的反馈，并阻止连点。
 *
 * 三处必须小心的实现细节（都踩过或差点踩到）：
 *   1. 用 setTimeout 延后 disable。在 submit 事件里同步把按钮 disabled
 *      可能让浏览器直接取消这次提交。
 *   2. 只替换**纯文本按钮**的文案。带 SVG 图标的按钮（如主题切换）一旦
 *      改 textContent 图标就没了，这类按钮只加 class。
 *   3. 一定要有兜底恢复：pageshow（浏览器前进/后退回到页面）与超时。
 *      否则一旦提交被 JS 拦下（ajax 表单）或不跳转，按钮会永久卡在
 *      「处理中」。
 *
 * 需要跳过的表单加 data-no-pending 即可（例如由 fetch 自行处理的表单）。
 */
(function () {
  'use strict';

  var RESTORE_MS = 12000;

  function submitButton(form) {
    return form.querySelector('button[type="submit"], button:not([type])');
  }

  // 内容全是文本节点才允许改文案，否则会毁掉按钮里的图标
  function isTextOnly(btn) {
    for (var i = 0; i < btn.childNodes.length; i++) {
      if (btn.childNodes[i].nodeType !== 3) return false;
    }
    return true;
  }

  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form || form.nodeName !== 'FORM') return;
    if (form.hasAttribute('data-no-pending')) return;

    /* 带确认弹窗的表单要分两次看：
         第一次 submit 是被弹窗拦下的（base.html 的模态逻辑 preventDefault，
         等用户选），并不是真的在提交——这里若照旧进入「处理中…」，
         按钮会被 disable 整整 12 秒：用户一按「取消」就看见按钮卡在
         「处理中…」且点不动（本地核对滑动确认时就这么撞上的）。
         只有用户确认过（base.html 会把表单标成 dataset.confirmed=1）
         的那一次才是真提交，那时候才该给提交态。 */
    if (form.hasAttribute('data-confirm') && form.dataset.confirmed !== '1') return;

    var btn = submitButton(form);
    if (!btn || btn.disabled || btn.classList.contains('is-pending')) return;

    var textOnly = isTextOnly(btn);
    if (textOnly && btn.dataset.label === undefined) {
      btn.dataset.label = btn.textContent.trim();
    }

    btn.classList.add('is-pending');
    btn.setAttribute('aria-busy', 'true');
    if (textOnly) btn.textContent = '处理中…';

    var timer = setTimeout(restore, RESTORE_MS);
    function restore() {
      clearTimeout(timer);
      btn.classList.remove('is-pending');
      btn.removeAttribute('aria-busy');
      if (textOnly && btn.dataset.label !== undefined) {
        btn.textContent = btn.dataset.label;
      }
      btn.disabled = false;
    }
    // 前进/后退回到本页（bfcache）时恢复，避免显示成"还在提交"
    window.addEventListener('pageshow', function onShow(e) {
      if (e.persisted) restore();
      window.removeEventListener('pageshow', onShow);
    });

    // 延后禁用：同步 disable 有取消提交的风险
    setTimeout(function () { btn.disabled = true; }, 0);
  }, true);
})();
