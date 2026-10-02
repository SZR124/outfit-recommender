"""
临时：改进后的对比度审计——先**打开**默认收起的界面（位置面板、所有 details），
并且把文字色的 alpha 与背景合成后再算比值。

上一版审计的两个盲区：
  1. 位置面板默认收起，从没被检查过（用户一打开就看到一片看不清）
  2. 只取 color 的 RGB、忽略它的 alpha —— 半透明文字被当成不透明来算
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

from gen_thesis_screenshots import BASE, Browser, login  # noqa: E402

AUDIT = r"""
(function () {
  /* 先把默认收起的界面打开 */
  var opened = [];
  var toggle = document.querySelector('.loc-toggle');
  if (toggle) { toggle.click(); opened.push('loc-panel'); }
  document.querySelectorAll('details:not([open])').forEach(function (d) {
    d.open = true; opened.push('details');
  });
  /* 确认弹窗里的「拖到最右确认」也是默认不出现的（表单提交后才换上来），
     不主动开一次就永远查不到它的对比度——这正是本脚本开头说的盲区。 */
  var slideForm = document.querySelector('form[data-confirm-slide]');
  if (slideForm) { slideForm.requestSubmit(); opened.push('confirm-slide'); }

  function parse(c) {
    var m = c && c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    var p = m[1].split(',').map(Number);
    return {rgb: p.slice(0, 3), a: p.length > 3 ? p[3] : 1};
  }
  function lum(rgb) {
    var a = rgb.map(function (v) { v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
  }
  /* 半透明文字要压在背景上合成，否则「白字 alpha=.4 压在白底上」会被算成高对比 */
  function over(fg, bg) {
    return fg.rgb.map(function (v, i) { return v * fg.a + bg[i] * (1 - fg.a); });
  }

  var de = document.documentElement, over_flow = 0, low = [], in_scroller = 0;

  /* 横向可滚动的容器内部不算溢出：那类元素本来就允许超出可视区，
     手指可以滚过去（活动状态分段控件在窄屏就是一条横滚的槽）。
     只有「没地方滚、直接被裁掉」的才算问题——位置面板曾在 390px 下
     left=-102 被切掉，那才是这条规则要抓的。 */
  function inScrollX(el) {
    for (var p = el.parentElement; p; p = p.parentElement) {
      var ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
    }
    return false;
  }

  function walk() {
    document.querySelectorAll('body *').forEach(function (el) {
      var r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0 || el.offsetParent === null) return;
      if (r.right > de.clientWidth + 1 || r.left < -1) {
        if (inScrollX(el)) in_scroller++; else over_flow++;
      }
      var txt = '';
      for (var i = 0; i < el.childNodes.length; i++)
        if (el.childNodes[i].nodeType === 3) txt += el.childNodes[i].textContent;
      txt = txt.trim(); if (txt.length < 2) return;
      var st = getComputedStyle(el), fg = parse(st.color); if (!fg) return;
      /* 自下而上逐层合成背景，直到遇到不透明层 */
      var node = el, stack = [];
      while (node) {
        var c = parse(getComputedStyle(node).backgroundColor);
        if (c && c.a > 0) { stack.push(c); if (c.a >= 0.999) break; }
        node = node.parentElement;
      }
      var base = parse(getComputedStyle(document.body).backgroundColor) || {rgb: [23,24,27], a: 1};
      var bg = base.rgb.slice();
      for (var i = stack.length - 1; i >= 0; i--) bg = over(stack[i], bg);
      var fgc = over(fg, bg);
      var l1 = lum(fgc), l2 = lum(bg);
      var ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      if (ratio < (parseFloat(st.fontSize) >= 24 ? 3 : 4.5))
        low.push(txt.slice(0, 12) + '|' + ratio.toFixed(2) +
                 '|' + (el.className || el.tagName).toString().slice(0, 24));
    });
  }

  walk();

  /* 衣柜的分层是滑动分段：一次只显示一层，另外几层 display:none，
     上面那遍 walk 会整层跳过。逐层点过去再走一遍，
     否则「其余四层也查过」是假的（它们的元素根本没被量到）。 */
  var tabs = document.querySelectorAll('#layerSeg [data-layer]');
  if (tabs.length > 1) opened.push('layers ' + tabs.length);
  Array.prototype.forEach.call(tabs, function (t) {
    t.click();
    walk();
  });

  return {opened: opened, flow: over_flow, inScroller: in_scroller, low: low};
})()
"""

b = Browser()
try:
    login(b)
    for theme in ("light", "dark"):
        # 320 是最窄的一档（设计清单要求 320/768/1280 三档）——
        # 原来只查 390，窄机（小屏安卓 / 分屏）会漏掉。
        for w in (1280, 768, 390, 320):
            b.viewport((w, 900 if w > 500 else 844))
            b.goto(f"{BASE}/", wait=1.2)
            b.js(f"localStorage.setItem('theme','{theme}')")
            for label, url in (("推荐", f"{BASE}/"), ("衣柜", f"{BASE}/wardrobe/")):
                b.goto(url, wait=1.8)
                r = b.js(AUDIT)
                real = [x for x in r["low"] if not x.endswith("|1.00")]
                print(f"  [{theme:<5} {w:>4}px {label}] 打开 {len(r['opened'])} 个 | "
                      f"溢出 {r['flow']} | 滚区内 {r['inScroller']} | "
                      f"低对比 {len(real)}")
                for x in real[:6]:
                    print(f"        · {x}")
finally:
    b.close()
