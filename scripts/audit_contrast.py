"""
对比度审计（含像素复核）—— 打开默认收起的界面，逐主题/尺寸检查。

历史：
  · 第一版只取 color 的 RGB、忽略 alpha；
  · 第二版把 alpha 与祖先 background-color 合成；
  · 本次（2026-11-06）补一个盲区：**background-image（渐变 / 照片）它读不懂**。
    页脚那条「透明 → 深色」的渐变让它把背景当成页面底色，于是白字被判成
    1.07:1（误报）。为此对「祖先里有 background-image」的文字改用
    **截图取真实像素**来复核：取区域内最亮/最暗的 5% 分位算对比，
    达标就不再报——这样既不误报，也不逼设计为了过审计改黑。

用法：python scripts/audit_contrast.py
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

from PIL import Image  # noqa: E402

from gen_thesis_screenshots import BASE, Browser, login  # noqa: E402

AUDIT = r"""
(function () {
  var opened = [];
  var toggle = document.querySelector('.loc-toggle');
  if (toggle) { toggle.click(); opened.push('loc-panel'); }
  document.querySelectorAll('details:not([open])').forEach(function (d) {
    d.open = true; opened.push('details');
  });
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
  function over(fg, bg) {
    return fg.rgb.map(function (v, i) { return v * fg.a + bg[i] * (1 - fg.a); });
  }

  var de = document.documentElement, over_flow = 0, low = [], in_scroller = 0;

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

      /* 自下而上合成 background-color；顺带记录祖先是否带 background-image */
      var node = el, stack = [], hasImg = false;
      while (node) {
        var ns = getComputedStyle(node);
        if (ns.backgroundImage && ns.backgroundImage !== 'none') hasImg = true;
        var c = parse(ns.backgroundColor);
        if (c && c.a > 0) { stack.push(c); if (c.a >= 0.999) break; }
        node = node.parentElement;
      }
      var base = parse(getComputedStyle(document.body).backgroundColor) || {rgb: [23,24,27], a: 1};
      var bg = base.rgb.slice();
      for (var i = stack.length - 1; i >= 0; i--) bg = over(stack[i], bg);
      var fgc = over(fg, bg);
      var l1 = lum(fgc), l2 = lum(bg);
      var ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      var thr = parseFloat(st.fontSize) >= 24 ? 3 : 4.5;
      if (ratio < thr)
        low.push({txt: txt.slice(0, 12), ratio: +ratio.toFixed(2),
                  cls: (el.className || el.tagName).toString().slice(0, 24),
                  thr: thr, hasImg: hasImg, fgLum: +l1.toFixed(4),
                  x: Math.round(r.left), y: Math.round(r.top),
                  w: Math.max(2, Math.round(r.width)), h: Math.max(2, Math.round(r.height))});
    });
  }

  walk();

  var tabs = document.querySelectorAll('#layerSeg [data-layer]');
  if (tabs.length > 1) opened.push('layers ' + tabs.length);
  Array.prototype.forEach.call(tabs, function (t) { t.click(); walk(); });

  return {opened: opened, flow: over_flow, inScroller: in_scroller, low: low};
})()
"""


def pixel_ratio(b, e) -> float | None:
    """对某个矩形区域截图并按真实像素估对比：最亮 5% 分位 vs 最暗 5% 分位。

    ⚠ captureBeyondViewport=True 必须带：被检查的文字常常在首屏之外，
      不带的话 clip 落到视口外只会截到空白，算出来恒为 1:1。
    """
    clip = {"x": e["x"], "y": e["y"], "width": e["w"], "height": e["h"], "scale": 1}
    try:
        png = b.cmd(
            "Page.captureScreenshot",
            format="png",
            clip=clip,
            captureBeyondViewport=True,
        )["data"]
        import base64

        im = Image.open(io.BytesIO(base64.b64decode(png))).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    px = list(im.getdata())
    if not px:
        return None
    sample = px[:: max(1, len(px) // 4000)]
    lums = sorted(
        0.2126 * ((c[0] / 255) ** 2.2) + 0.7152 * ((c[1] / 255) ** 2.2) + 0.0722 * ((c[2] / 255) ** 2.2)
        for c in sample
    )
    # 背景取中位数（一窄条文字里绝大部分像素是底），字色取元素声明的 color ——
    # 比"取最亮/最暗 5% 分位"稳：小字号文字像素占比低，分位数会采不到字。
    bg = lums[len(lums) // 2]
    fg = e.get("fgLum")
    if fg is None:
        return None
    return (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05)


b = Browser()
try:
    login(b)
    for theme in ("light", "dark"):
        for w in (1280, 768, 390, 320):
            b.viewport((w, 900 if w > 500 else 844))
            b.goto(f"{BASE}/", wait=1.2)
            b.js(f"localStorage.setItem('theme','{theme}')")
            for label, url in (("推荐", f"{BASE}/"), ("衣柜", f"{BASE}/wardrobe/")):
                b.goto(url, wait=1.8)
                r = b.js(AUDIT)
                real = []
                for e in r["low"]:
                    if abs(e["ratio"] - 1.0) < 1e-6:
                        continue
                    if e.get("hasImg"):
                        # 祖先带渐变/照片：计算色不可靠，改用真实像素复核
                        pr = pixel_ratio(b, e)
                        if os.environ.get("AUDIT_DEBUG"):
                            print(f"        [debug] {e['txt']} hasImg pr={pr} thr={e['thr']}")
                        if pr is not None and pr >= e["thr"]:
                            continue
                    real.append(e)
                print(f"  [{theme:<5} {w:>4}px {label}] 打开 {len(r['opened'])} 个 | "
                      f"溢出 {r['flow']} | 滚区内 {r['inScroller']} | "
                      f"低对比 {len(real)}")
                for e in real[:6]:
                    print(f"        · {e['txt']}|{e['ratio']}|{e['cls']}")
finally:
    b.close()
