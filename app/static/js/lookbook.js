'use strict';

// Handle failures both before this deferred script runs and after a switch.
function fallback(img) {
  if (!img.dataset?.fallback) return;
  img.src = img.dataset.fallback;
  delete img.dataset.fallback;
}
document.addEventListener('error', event => fallback(event.target), true);
document.querySelectorAll('img[data-fallback]').forEach(img => {
  if (img.complete && !img.naturalWidth) fallback(img);
});

const root = document.documentElement;
const themeButton = document.getElementById('themeToggle');
function setTheme(dark) {
  if (dark) root.dataset.theme = 'dark';
  else delete root.dataset.theme;
  themeButton.setAttribute('aria-pressed', String(dark));
  themeButton.title = dark ? '切换到浅色' : '切换到深色';
  themeButton.setAttribute('aria-label', themeButton.title);
  document.querySelector('meta[name=theme-color]').content = dark ? '#192426' : '#fbf8f0';
}
setTheme(root.dataset.theme === 'dark');
themeButton.addEventListener('click', () => {
  setTheme(root.dataset.theme !== 'dark');
  try { localStorage.theme = root.dataset.theme || 'light'; } catch (_) {}
});

const activity = document.querySelector('.activity');
if (activity) {
  document.addEventListener('click', e => {
    if (!activity.contains(e.target)) activity.open = false;
  });
  activity.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      activity.open = false;
      activity.querySelector('summary').focus();
    }
  });
}

// Preserve all unchanged DOM nodes, even if another layer disappears.
const stage = document.querySelector('.flatlay');
if (stage) {
  const radios = [...document.querySelectorAll('[name=chose_index]')];
  const looks = [...document.querySelectorAll('.look')];
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  function choose(index) {
    const selected = looks[index];
    const previous = new Map([...stage.children].map(img => [img.dataset.garment, img]));
    for (const img of selected.querySelector('template').content.children) {
      const key = img.dataset.garment;
      const old = previous.get(key);
      previous.delete(key);
      if (old && old.dataset.id === img.dataset.id && (old.dataset.fallback || old.getAttribute('src')) ===
          (img.dataset.fallback || img.getAttribute('src'))) continue;
      const next = img.cloneNode();
      if (old) old.replaceWith(next);
      else stage.append(next);
      if (!reduced.matches && next.animate) {
        next.animate([{opacity: 0, translate: '0 6px'}, {opacity: 1, translate: '0 0'}],
                     {duration: 180, easing: 'ease-out'});
      }
    }
    previous.forEach(img => img.remove());
    looks.forEach(look => { look.hidden = look !== selected; });
    document.getElementById('issue').textContent = String(index + 1).padStart(2, '0');
    document.querySelector('.outfit-name').textContent = selected.dataset.title;
  }
  radios.forEach((radio, i) => radio.addEventListener('change', () => choose(i)));
  const restore = () => choose(Math.max(0, radios.findIndex(radio => radio.checked)));
  restore();
  window.addEventListener('pageshow', restore);
}

const category = document.getElementById('categorySelect');
if (category) {
  category.form.addEventListener('submit', () => {
    try { sessionStorage.lookbookLayer = category.selectedOptions[0].dataset.layer; } catch (_) {}
  });
}

const tabs = [...document.querySelectorAll('.layer-tab')];
function selectLayer(index) {
  tabs.forEach((tab, i) => {
    tab.tabIndex = index === i ? 0 : -1;
    tab.setAttribute('aria-selected', String(i === index));
    document.getElementById(tab.getAttribute('aria-controls')).hidden = i !== index;
  });
  try { sessionStorage.lookbookLayer = tabs[index].dataset.layer; } catch (_) {}
}
if (tabs.length) {
  let saved;
  try { saved = sessionStorage.lookbookLayer; } catch (_) {}
  // Keep the original category on the form. Only the tab groups are merged.
  if (document.querySelector('.ink-wardrobe-proof')) {
    if (['bottom', 'footwear'].includes(saved)) saved = 'lower';
    if (['inner', 'mid', 'outer'].includes(saved)) saved = 'hanging';
  }
  selectLayer(Math.max(0, tabs.findIndex(tab => tab.dataset.layer === saved)));
  document.getElementById('layerSwitch').classList.add('ready');
  tabs.forEach((tab, i) => {
    tab.addEventListener('click', () => selectLayer(i));
    tab.addEventListener('keydown', e => {
      const keys = {ArrowLeft: (i + tabs.length - 1) % tabs.length,
                    ArrowRight: (i + 1) % tabs.length, Home: 0, End: tabs.length - 1};
      if (!Object.hasOwn(keys, e.key)) return;
      e.preventDefault();
      selectLayer(keys[e.key]);
      tabs[keys[e.key]].focus();
    });
  });
}
