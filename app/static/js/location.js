/**
 * 位置设置交互
 * ------------------------------------------------------------
 * 两条设置途径：
 *   ① 城市选择 —— 检索接口 /location/search，选中后 POST /location/set
 *   ② 浏览器定位 —— navigator.geolocation，成功后把坐标 POST 到 /location/set
 *
 * 定位失败的兜底很关键：答辩现场可能拒绝授权、电脑关闭定位、
 * 或以非 HTTPS 的局域网地址访问（浏览器会直接禁用定位 API）。
 * 这些都必须在界面上说清楚，并把用户引导到城市选择，
 * 而不是让按钮点了没反应。
 *
 * 无框架依赖，纯原生实现，避免为一个下拉面板引入构建工具。
 */
(function () {
  'use strict';

  var panel = document.getElementById('locPanel');
  var toggle = document.getElementById('locToggle');
  if (!panel || !toggle) return;

  var input = document.getElementById('locInput');
  var searchBtn = document.getElementById('locSearchBtn');
  var results = document.getElementById('locResults');
  var geoBtn = document.getElementById('locGeoBtn');
  var geoHint = document.getElementById('locGeoHint');
  var statusEl = document.getElementById('locStatus');

  /* ---------------- 面板开合 ---------------- */
  function openPanel() {
    panel.hidden = false;
    toggle.setAttribute('aria-expanded', 'true');
    if (input) setTimeout(function () { input.focus(); }, 30);
    if (document.activeElement === input) return;
  }

  function closePanel() {
    panel.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
  }

  toggle.addEventListener('click', function (e) {
    e.stopPropagation();
    if (panel.hidden) openPanel(); else closePanel();
  });

  // 点击面板外部或按 Esc 关闭
  document.addEventListener('click', function (e) {
    if (panel.hidden) return;
    if (panel.contains(e.target) || toggle.contains(e.target)) return;
    closePanel();
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !panel.hidden) closePanel();
  });

  /* ---------------- 状态提示 ---------------- */
  function setStatus(text, kind) {
    if (!statusEl) return;
    statusEl.textContent = text || '';
    statusEl.className = 'loc-status' + (kind ? ' is-' + kind : '');
    statusEl.hidden = !text;
  }

  /* ---------------- 提交位置 ---------------- */
  function submitLocation(payload) {
    setStatus('正在切换…', 'busy');
    return fetch('/location/set', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.data.ok) {
          setStatus(res.data.error || '切换失败，请重试', 'error');
          return;
        }
        setStatus('已切换到 ' + (res.data.label || res.data.location.name), 'ok');
        // 重新载入以让服务端用新位置重建推荐（含昨日对比与明日预报）
        setTimeout(function () { window.location.href = window.location.pathname; }, 260);
      })
      .catch(function () {
        setStatus('网络异常，切换失败', 'error');
      });
  }

  /* ---------------- 城市检索 ---------------- */
  function renderResults(list, degraded) {
    if (!results) return;
    results.innerHTML = '';

    if (!list.length) {
      var empty = document.createElement('div');
      empty.className = 'loc-empty';
      empty.textContent = '没有找到匹配的城市';
      results.appendChild(empty);
      return;
    }

    if (degraded) {
      var warn = document.createElement('div');
      warn.className = 'loc-degraded';
      warn.textContent = '在线检索不可用，以下为内置城市表结果';
      results.appendChild(warn);
    }

    list.forEach(function (p) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'loc-item';
      b.innerHTML = '<span class="loc-item-name"></span><span class="loc-item-admin"></span>';
      b.querySelector('.loc-item-name').textContent = p.name;
      b.querySelector('.loc-item-admin').textContent = p.admin || '';
      b.addEventListener('click', function () {
        submitLocation({
          city: p.name,
          latitude: p.latitude,
          longitude: p.longitude
        });
      });
      results.appendChild(b);
    });
  }

  function doSearch() {
    var q = (input && input.value || '').trim();
    if (!q) { if (results) results.innerHTML = ''; return; }

    setStatus('检索中…', 'busy');
    fetch('/location/search?q=' + encodeURIComponent(q))
      .then(function (r) { return r.json(); })
      .then(function (d) {
        setStatus('');
        renderResults(d.results || [], d.degraded);
      })
      .catch(function () {
        setStatus('检索失败，请检查网络', 'error');
      });
  }

  if (searchBtn) searchBtn.addEventListener('click', doSearch);
  if (input) {
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); doSearch(); }
    });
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
        geoFail('当前浏览器不支持定位', '请改用下方城市选择。');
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
          // 不传 city：由服务端用就近匹配得出地名，
          // 查询仍使用浏览器返回的真实坐标，比城市中心更准
          submitLocation({
            latitude: c.latitude,
            longitude: c.longitude,
            source: 'geolocation'
          });
        },
        function (err) {
          var msg = '获取位置失败';
          var hint = '请改用下方城市选择。';
          if (err && err.code === 1) {
            msg = '定位权限被拒绝';
            hint = '你拒绝了位置授权。可在浏览器地址栏的权限图标中重新允许，或直接使用城市选择。';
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
  var resetBtn = document.getElementById('locResetBtn');
  if (resetBtn) {
    resetBtn.addEventListener('click', function () {
      setStatus('正在恢复…', 'busy');
      fetch('/location/reset', { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function () {
          setStatus('已恢复默认位置', 'ok');
          setTimeout(function () { window.location.href = window.location.pathname; }, 260);
        })
        .catch(function () { setStatus('操作失败，请重试', 'error'); });
    });
  }
})();
