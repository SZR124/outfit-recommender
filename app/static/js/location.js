/**
 * 位置设置交互
 * ------------------------------------------------------------
 * 两条设置途径：
 *   ① 城市选择 —— 检索 /location/search，选中后 POST /location/set
 *   ② 浏览器定位 —— navigator.geolocation，成功后把坐标 POST 到 /location/set
 *
 * 检索体验的几个要点
 * ------------------
 * · **边打边搜**：输入后 280ms 自动检索，不必点按钮。用 AbortController
 *   取消过期请求，避免先发的慢请求覆盖后发的快请求。
 * · **键盘可用**：↑↓ 移动、Enter 选中、Esc 关闭。中文输入法下按 Enter
 *   是在上屏候选词，故需判断 isComposing，否则会误触发选中。
 * · **同名消歧**：中国有大量同名乡镇（「西安」在四省都有），
 *   结果项显示省份与地物类别，用户才能选对。
 * · **行政区划后缀提示**：在线接口对「北京市」「朝阳区」这类带后缀的
 *   输入无结果，服务端会剥离后缀再查，界面需说明这一点，
 *   否则用户不明白为什么搜「北京市」出来的是「北京」。
 *
 * 微信内置浏览器等环境下定位常被禁用，故定位失败的提示必须可操作。
 *
 * 无框架依赖，纯原生实现。
 */
(function () {
  'use strict';

  var panel = document.getElementById('locPanel');
  var toggle = document.getElementById('locToggle');
  if (!panel || !toggle) return;

  var input = document.getElementById('locInput');
  var results = document.getElementById('locResults');
  var geoBtn = document.getElementById('locGeoBtn');
  var geoHint = document.getElementById('locGeoHint');
  var statusEl = document.getElementById('locStatus');
  var resetBtn = document.getElementById('locResetBtn');
  var closeBtn = document.getElementById('locCloseBtn');

  var DEBOUNCE_MS = 280;
  var timer = null;
  var inflight = null;
  var activeIndex = -1;
  var currentResults = [];
  var mobileQuery = '(max-width: 620px)';

  /* ---------------- 面板开合 ----------------
     2026-10-10L：节点一律**现取**，不闭包。本文件在 ak-activity.js 的 RERUN 名单里，
     而面板就长在 .th-in 里面 —— 换一次内容，这一整棵都会被换新。原来「切地区必整页
     重载」，重载后天然是新节点；现在切地区也走换内容管线、不再重载，就必须自己认。 */
  function isMobileSheet() {
    return !!(window.matchMedia && window.matchMedia(mobileQuery).matches);
  }

  /* .hero 有 backdrop-filter，它会让内部 position:fixed 相对 .hero 定位，
     而不是相对视口——底部抽屉会被推出一大截。窄屏打开时临时挂到 body，
     关闭后再放回 .loc-wrap；换内容时 ak-activity.js 会先移除这个临时节点。 */
  function syncPanelHost(p) {
    if (!p || p.hidden) return;
    if (isMobileSheet()) {
      p.setAttribute('aria-modal', 'true');
      if (p.parentNode !== document.body) {
        p.__akLocHome = p.parentNode;
        document.body.appendChild(p);
      }
      return;
    }
    p.removeAttribute('aria-modal');
    var home = p.__akLocHome;
    if (p.parentNode === document.body && home && document.documentElement.contains(home)) {
      home.appendChild(p);
      delete p.__akLocHome;
    }
  }

  function openPanel() {
    var p = document.getElementById('locPanel');
    var t = document.getElementById('locToggle');
    if (!p) return;
    p.hidden = false;
    syncPanelHost(p);
    document.body.classList.add('loc-open');
    if (t) t.setAttribute('aria-expanded', 'true');
    setTimeout(function () {
      var inp = document.getElementById('locInput');
      if (inp) inp.focus();
    }, 30);
  }

  function closePanel(returnFocus) {
    var p = document.getElementById('locPanel');
    var t = document.getElementById('locToggle');
    if (p) {
      p.hidden = true;
      p.removeAttribute('aria-modal');
      var home = p.__akLocHome;
      if (p.parentNode === document.body) {
        if (home && document.documentElement.contains(home)) home.appendChild(p);
        else p.remove();
      }
      delete p.__akLocHome;
    }
    document.body.classList.remove('loc-open');
    if (t) t.setAttribute('aria-expanded', 'false');
    if (returnFocus && t) t.focus({ preventScroll: true });
  }

  /* 2026-10-23：对外暴露语义化入口，供 ak-activity.js 换内容后恢复面板状态。
     它旧写法是 t.click()——合成点击会连带触发 stopPropagation 与 focus 定时器，
     且委托 close 刚跑完就再点开，时序脆弱（偶发"闪一下又关上"）。 */
  window.__akLocOpenPanel = openPanel;

  toggle.addEventListener('click', function (e) {
    e.stopPropagation();
    var p = document.getElementById('locPanel');
    if (!p) return;
    if (p.hidden) openPanel(); else closePanel();
  });

  /* document 级委托**只能装一次**：本文件会被重跑，多装一套就每换一次内容多一层
     （同样是原来靠整页重载掩盖掉的）。委托里也现取节点。 */
  if (!window.__akLocHooks) {
    window.__akLocHooks = true;
    document.addEventListener('click', function (e) {
      var p = document.getElementById('locPanel');
      var t = document.getElementById('locToggle');
      if (!p || !t || p.hidden) return;
      if (p.contains(e.target) || t.contains(e.target)) return;
      closePanel();
    });
    document.addEventListener('keydown', function (e) {
      var p = document.getElementById('locPanel');
      if (e.key === 'Escape' && p && !p.hidden) closePanel(true);
      if (e.key !== 'Tab' || !p || p.hidden || !isMobileSheet()) return;

      var focusables = Array.prototype.filter.call(
        p.querySelectorAll(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
          'textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
        ),
        function (el) { return el.getClientRects().length > 0; }
      );
      if (!focusables.length) {
        e.preventDefault();
        return;
      }
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (e.shiftKey && (document.activeElement === first || !p.contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    });
    window.addEventListener('resize', function () {
      syncPanelHost(document.getElementById('locPanel'));
    }, { passive: true });
  }

  /* ---------------- 状态提示 ---------------- */
  /* 2026-10-23：成功提示自动消失。
     原来 `已切换到 吉林市` 写进去就再没人清 —— 面板收起了，那行字还停在
     控制条上（用户：「p1 停留好久」）。busy 与 error 不清：前者是进行中，
     后者要留给用户读。2.4s 与 ak-flash.js 的提示条时长同档（那次是 3s HOLD）。 */
  var statusTimer = 0;
  function setStatus(text, kind) {
    var el = document.getElementById('locStatus') || statusEl;
    if (!el) return;
    if (statusTimer) { window.clearTimeout(statusTimer); statusTimer = 0; }
    el.textContent = text || '';
    el.className = 'loc-status' + (kind ? ' is-' + kind : '');
    el.hidden = !text;
    if (text && kind === 'ok') {
      statusTimer = window.setTimeout(function () {
        statusTimer = 0;
        el.hidden = true;
        el.textContent = '';
      }, 2400);
    }
  }

  /* ---------------- 提交位置 ---------------- */
  /* CSRF 令牌：由 base.html 的 <meta name="csrf-token"> 提供。
     POST 必须带上它，否则会被服务端以 400 拒绝。 */
  function csrfToken() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.getAttribute('content') : '';
  }

  /* 2026-10-10L：切换期间的加载态。真正的等待来自「新地点要现取一次天气」
     （实测整页重载冷启动 ~1.97s，缓存热只要 0.26s），所以状态一直挂到**内容就位**
     为止，而不是拿到 200 就报成功。setBusy 把面板锁住（按钮/输入禁用 + 降透明度），
     避免等待期间连点。 */
  function setBusy(on) {
    var p = document.getElementById('locPanel');
    if (!p) return;
    p.classList.toggle('is-busy', !!on);
    Array.prototype.forEach.call(p.querySelectorAll('button, input'), function (el) {
      el.disabled = !!on;
    });
  }

  function submitLocation(payload) {
    setStatus('正在切换…', 'busy');
    setBusy(true);
    return fetch('/location/set', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken()
      },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.data.ok) {
          setBusy(false);
          setStatus(res.data.error || '切换失败，请重试', 'error');
          return;
        }
        var label = res.data.label || (res.data.location && res.data.location.name) || '';
        setStatus('正在切换到 ' + label + '…', 'busy');
        var done = function (ok) {
          setBusy(false);
          if (ok) { setStatus('已切换到 ' + label, 'ok'); closePanel(); }
          else { setStatus('切换失败，正在重载…', 'error'); }
        };
        /* 不再整页重载（原来：`window.location.href = pathname` → 白屏 + 掉页面状态，
           还把新地点的冷天气请求变成一次刷新）。改走 ak-activity.js 那套换内容管线
           —— 和切日期同一条路，内容原地换上。保留当前查询串（day / activity），
           这样地址与内容始终一致，用户选的日期也不会被重置。
           页面没有那套管线（拿不到 __akSwapTo）时退回整页重载，功能不丢。 */
        if (window.__akSwapTo) {
          window.__akSwapTo(window.location.href, 'fwd', null, done);
        } else {
          window.location.reload();
        }
      })
      .catch(function () {
        setBusy(false);
        setStatus('网络异常，切换失败', 'error');
      });
  }

  /* ---------------- 结果渲染 ---------------- */
  function clearResults() {
    if (results) results.innerHTML = '';
    if (input) input.removeAttribute('aria-activedescendant');
    activeIndex = -1;
    currentResults = [];
  }

  function note(text, cls) {
    var d = document.createElement('div');
    d.className = cls || 'loc-note-line';
    d.textContent = text;
    results.appendChild(d);
  }

  function renderResults(list, degraded, suffix) {
    if (!results) return;
    results.innerHTML = '';
    currentResults = list;
    activeIndex = -1;

    if (suffix) {
      note('在线地名库不含「' + suffix + '」后缀，已按去掉后缀的名称检索', 'loc-degraded');
    }
    if (degraded) {
      note('在线检索不可用，以下为内置城市表结果', 'loc-degraded');
    }

    if (!list.length) {
      note('没有找到匹配的城市', 'loc-empty');
      note('试试只填城市名，如「杭州」「成都」；也可直接使用「获取当前地址」', 'loc-note-line');
      return;
    }

    // 同名地点较多时提醒用户核对省份
    var names = {};
    list.forEach(function (p) { names[p.name] = (names[p.name] || 0) + 1; });
    var hasDup = Object.keys(names).some(function (k) { return names[k] > 1; });
    if (hasDup) {
      note('存在同名地点，请按省份确认', 'loc-note-line');
    }

    list.forEach(function (p, i) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'loc-item';
      b.id = 'loc-option-' + i;
      b.setAttribute('role', 'option');
      b.setAttribute('aria-selected', 'false');
      b.dataset.index = String(i);

      var main = document.createElement('span');
      main.className = 'loc-item-main';
      var nm = document.createElement('span');
      nm.className = 'loc-item-name';
      nm.textContent = p.name;
      main.appendChild(nm);
      if (p.detail) {
        var dt = document.createElement('span');
        dt.className = 'loc-item-admin';
        dt.textContent = p.detail;
        main.appendChild(dt);
      }
      b.appendChild(main);

      b.addEventListener('click', function () {
        submitLocation({ city: p.name, latitude: p.latitude, longitude: p.longitude });
      });
      b.addEventListener('mouseenter', function () { setActive(i); });
      results.appendChild(b);
    });
  }

  function setActive(i) {
    var items = results.querySelectorAll('.loc-item');
    items.forEach(function (el) {
      el.classList.remove('is-active');
      el.setAttribute('aria-selected', 'false');
    });
    activeIndex = i;
    if (i >= 0 && items[i]) {
      items[i].classList.add('is-active');
      items[i].setAttribute('aria-selected', 'true');
      if (input) input.setAttribute('aria-activedescendant', items[i].id);
      items[i].scrollIntoView({ block: 'nearest' });
    }
  }

  /* ---------------- 检索 ---------------- */
  function doSearch() {
    var q = (input && input.value || '').trim();

    if (inflight) { inflight.abort(); inflight = null; }
    if (!q) { clearResults(); setStatus(''); return; }

    setStatus('检索中…', 'busy');
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    inflight = ctrl;

    fetch('/location/search?q=' + encodeURIComponent(q), ctrl ? { signal: ctrl.signal } : undefined)
      .then(function (r) { return r.json(); })
      .then(function (d) {
        inflight = null;
        setStatus('');
        renderResults(d.results || [], d.degraded, d.normalized_suffix);
      })
      .catch(function (err) {
        if (err && err.name === 'AbortError') return;   // 主动取消，不提示
        inflight = null;
        setStatus('检索失败，请检查网络', 'error');
      });
  }

  function scheduleSearch() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(doSearch, DEBOUNCE_MS);
  }

  if (input) {
    input.addEventListener('input', function (e) {
      // 中文输入法组合期间不触发检索，等上屏后再搜
      if (e.isComposing || input.value === '') { clearResults(); setStatus(''); }
      scheduleSearch();
    });
    input.addEventListener('compositionend', scheduleSearch);

    input.addEventListener('keydown', function (e) {
      // 输入法组合中按 Enter 是在选字，不应触发选中
      if (e.isComposing) return;

      var n = currentResults.length;
      if (e.key === 'ArrowDown' && n) {
        e.preventDefault();
        setActive((activeIndex + 1) % n);
      } else if (e.key === 'ArrowUp' && n) {
        e.preventDefault();
        setActive((activeIndex - 1 + n) % n);
      } else if (e.key === 'Enter') {
        e.preventDefault();
        /* 2026-10-23：回车 = 立即选中。
           优先当前高亮项；没高亮过就取**第一条**（用户要求「输入内容直接回车
           能默认第一个选项」）。旧写法只在结果恰好 1 条时自动选，多条时回车
           只是"再搜一次"，得按两次才生效。只有一条结果都没有时才退回检索。 */
        var pick = (activeIndex >= 0 && currentResults[activeIndex])
                   ? currentResults[activeIndex]
                   : currentResults[0];
        if (pick) {
          submitLocation({ city: pick.name,
                           latitude: pick.latitude,
                           longitude: pick.longitude });
        } else {
          doSearch();
        }
      }
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener('click', function () { closePanel(true); });
  }

  /* ---------------- 快捷城市 ---------------- */
  Array.prototype.forEach.call(panel.querySelectorAll('[data-city]'), function (btn) {
    btn.addEventListener('click', function () {
      submitLocation({ city: btn.getAttribute('data-city') });
    });
  });

  /* ---------------- 浏览器定位 ---------------- */
  function geoFail(msg, hint) {
    if (geoHint) { geoHint.textContent = hint || ''; geoHint.hidden = !hint; }
    setStatus(msg, 'error');
  }

  if (geoBtn) {
    geoBtn.addEventListener('click', function () {
      if (!navigator.geolocation) {
        geoFail('当前浏览器不支持定位', '请改用上方城市选择。');
        return;
      }
      // 非安全上下文（非 HTTPS 且非 localhost）下浏览器会直接禁用定位
      if (window.isSecureContext === false) {
        geoFail('当前地址不是 HTTPS，浏览器已禁用定位',
          '浏览器只允许在 HTTPS 或 localhost 下获取位置。请改用城市选择。');
        return;
      }

      setStatus('正在获取位置…', 'busy');
      if (geoHint) geoHint.hidden = true;

      navigator.geolocation.getCurrentPosition(
        function (pos) {
          var c = pos.coords;
          // 不传 city：由服务端就近匹配得出地名，
          // 查询仍使用浏览器返回的真实坐标，比城市中心更准
          submitLocation({
            latitude: c.latitude,
            longitude: c.longitude,
            source: 'geolocation'
          });
        },
        function (err) {
          var msg = '获取位置失败', hint = '请改用上方城市选择。';
          if (err && err.code === 1) {
            msg = '定位权限被拒绝';
            hint = '可在浏览器地址栏的权限图标中重新允许，或直接使用城市选择。';
          } else if (err && err.code === 2) {
            msg = '无法确定位置';
            hint = '设备定位可能已关闭，或网络无法定位。请改用城市选择。';
          } else if (err && err.code === 3) {
            msg = '定位超时';
            hint = '环境信号较弱，请重试或改用城市选择。';
          }
          geoFail(msg, hint);
        },
        { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 }
      );
    });
  }

  /* ---------------- 恢复默认位置 ---------------- */
  if (resetBtn) {
    resetBtn.addEventListener('click', function () {
      setStatus('正在恢复…', 'busy');
      /* CSRF：服务端已全局 CSRFProtect(app) 且 /location/reset 只收 POST，
         这里带 X-CSRFToken 即可；不依赖 Content-Type。 */
      fetch('/location/reset', {
        method: 'POST',
        headers: { 'X-CSRFToken': csrfToken() }
      })
        .then(function (r) { return r.json(); })
        .then(function () {
          setStatus('已恢复默认位置', 'ok');
          /* 2026-10-23 修：与 set 路径走同一条无刷新管线（__akSwapTo），
             旧写法 260ms 后整页跳转会白屏一下。拿不到钩子才退回真跳转，
             并且必须 location.replace(目标 url)——赋 pathname 是安全的同页导航。 */
          var url = window.location.pathname + window.location.search;
          if (window.__akSwapTo) {
            window.__akSwapTo(url, 'fwd', null, function () {});
          } else {
            setTimeout(function () { window.location.replace(url); }, 260);
          }
        })
        .catch(function () { setStatus('操作失败，请重试', 'error'); });
    });
  }
})();
