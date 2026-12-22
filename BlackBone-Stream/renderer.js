'use strict';

const api = window.bb;

const state = {
  sites: [],
  settings: {},
  activeId: null,
  openIds: [],
  nav: {},
  guard: null,
  counts: {},
  zoom: 1,
  siteFilter: '',
  onlyPinned: false,
  eggSeq: [],
  watched: [],
  page: 'home',
  selId: null,
  cat: 'Tutte'
};

function toast(msg, ms = 2200) {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const el = h('div', { class: 'toast', text: msg });
  root.append(el);
  setTimeout(() => {
    el.classList.add('out');
    setTimeout(() => el.remove(), 280);
  }, ms);
}

function isPinned(id) {
  return !!(state.settings.pins && state.settings.pins[id]);
}

async function togglePin(id) {
  const pins = { ...(state.settings.pins || {}) };
  if (pins[id]) delete pins[id];
  else pins[id] = true;
  state.settings = await api.setSettings({ pins });
  toast(pins[id] ? 'Integrazione fissata nei preferiti' : 'Pin rimosso');
  render();
}

/* ---------- Tiny DOM helpers ---------- */

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

// Static, trusted SVG icon markup only (never user data)
const ICONS = {
  home: '<path d="M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  back: '<path d="M15 18l-6-6 6-6"/>',
  forward: '<path d="M9 18l6-6-6-6"/>',
  reload: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  stop: '<path d="M6 6l12 12M18 6L6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  unlock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.4 8-8 9-4.6-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  redirect: '<path d="M4 12h12"/><path d="M12 6l6 6-6 6"/><path d="M20 4v16"/>',
  box: '<path d="M21 8l-9-5-9 5 9 5z"/><path d="M3 8v8l9 5 9-5V8"/><path d="M12 13v8"/>',
  popup: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M8 14l3 3 5-5" />',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  zoomIn: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6"/>',
  zoomOut: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6"/>',
  grid: '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  play: '<path d="M7 4l13 8-13 8z"/>',
  pin: '<path d="M12 17v5M9 3h6l1 7 3 3H5l3-3z"/>',
  sliders: '<path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/>',
  fullscreen: '<path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"/>'
};

function icon(name) {
  const s = h('span', { class: 'ico' });
  s.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</svg>`;
  return s.firstChild;
}

function iconBtn(name, title, onclick, extra = '') {
  const b = h('button', { class: 'icon-btn ' + extra, title, onclick });
  b.append(icon(name));
  return b;
}

function brandMark() {
  return h('img', { src: 'icon.png', alt: 'BlackBone Stream', class: 'brand-icon' });
}

/* ---------- Site icon tile ---------- */

function hueFor(str) {
  let n = 0;
  for (const c of str) n = (n * 31 + c.charCodeAt(0)) % 360;
  return n;
}

function siteIcon(site, size) {
  const box = h('div', { class: 's-icon' });
  if (size) { box.style.width = size + 'px'; box.style.height = size + 'px'; box.style.fontSize = Math.round(size * 0.46) + 'px'; }
  if (site.icon) {
    const img = h('img', { src: site.icon, alt: '' });
    img.addEventListener('error', () => { box.replaceChildren(); applyLetter(box, site); });
    box.append(img);
  } else {
    applyLetter(box, site);
  }
  return box;
}

function applyLetter(box, site) {
  const hue = hueFor(site.name || '?');
  box.classList.add('letter');
  box.style.background = `linear-gradient(135deg, hsl(${hue} 70% 48%), hsl(${(hue + 40) % 360} 70% 34%))`;
  box.textContent = (site.name || '?').trim().charAt(0).toUpperCase();
}

const hostOf = (url) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; } };
const activeSite = () => state.sites.find((s) => s.id === state.activeId);

/* ---------- Categories / selection (Emulation-style library) ---------- */

const CATEGORIES = ['Anime', 'Film & TV', 'Streaming', 'Musica', 'Sport', 'Altri'];
const catOf = (s) => (s && CATEGORIES.includes(s.category) ? s.category : 'Altri');
const accentFor = (s) => `hsl(${hueFor(s.name || '?')} 80% 62%)`;

function selSite() {
  if (!state.sites.length) return null;
  let s = state.sites.find((x) => x.id === state.selId);
  if (!s) {
    s = state.sites.find((x) => isPinned(x.id)) || state.sites[0];
    state.selId = s.id;
  }
  return s;
}

function railSites() {
  let list = state.sites.slice();
  if (state.cat === 'Preferiti') list = list.filter((s) => isPinned(s.id));
  else if (state.cat === 'Aperte') list = list.filter((s) => state.openIds.includes(s.id));
  else if (state.cat && state.cat !== 'Tutte') list = list.filter((s) => catOf(s) === state.cat);
  list.sort((a, b) => (isPinned(b.id) ? 1 : 0) - (isPinned(a.id) ? 1 : 0));
  return list;
}

function catsPresent() {
  const cats = ['Tutte', 'Preferiti'];
  if (state.openIds.length) cats.push('Aperte');
  for (const c of CATEGORIES) if (state.sites.some((s) => catOf(s) === c)) cats.push(c);
  return cats;
}

const sectionsOf = (s) => (s && Array.isArray(s.sections) ? s.sections.filter((x) => x && x.label && x.path) : []);

/* Resolve an integration search template / section path against the integration address.
   Returns an absolute same-host URL, or null when it would leave the integration. */
function resolveIntegrationUrl(site, template, query) {
  if (!site || !template) return null;
  const tpl = String(template).replaceAll('{query}', encodeURIComponent(query || ''));
  try {
    const u = tpl.startsWith('http://') || tpl.startsWith('https://') ? new URL(tpl) : new URL(tpl, site.url);
    const base = new URL(site.url);
    if (u.hostname !== base.hostname) return null;
    return u.href;
  } catch { return null; }
}

async function openIntegration(id) {
  state.selId = id;
  if (state.activeId) {
    await goHome();
  }
  state.page = 'integration';
  renderHome();
}

function openIntegrationUrl(site, template, query) {
  const url = resolveIntegrationUrl(site, template, query);
  if (!url) {
    toast('Percorso non valido: ricerca e sezioni devono restare sullo stesso indirizzo dell’integrazione.');
    return;
  }
  openWatchedEntry({ siteId: site.id, url, siteName: site.name, siteIcon: site.icon, title: site.name, host: hostOf(url) });
}

function openIntegrationSearch(site, query) {
  const q = String(query || '').trim();
  if (!q) { toast('Scrivi cosa cercare.'); return; }
  if (site.searchPath) {
    openIntegrationUrl(site, site.searchPath, q);
    return;
  }
  api.searchSite(q).then((res) => {
    if (!res || !res.ok) toast((res && res.message) || 'Ricerca non disponibile: aggiungila in Modifica integrazione.');
  });
}

async function openWatchedEntry(w) {
  if (!w || !w.siteId) return;
  state.activeId = w.siteId;
  state.selId = w.siteId;
  state.guard = null;
  if (!state.openIds.includes(w.siteId)) state.openIds = [...state.openIds, w.siteId];
  const res = await api.openUrl(w.siteId, w.url);
  if (res.ok) {
    state.counts[w.siteId] = Math.max(state.counts[w.siteId] || 0, res.count || 0);
    const z = state.settings.zoomFactor || 1;
    state.zoom = z;
    await api.zoom(z);
    render();
  } else openSite(w.siteId);
}

/* ---------- Rendering ---------- */

function render() {
  document.body.classList.toggle('has-bar', !!state.activeId);
  renderNav();
  renderBar();
  renderHome();
}

function renderNav() {
  const nav = document.getElementById('nav');
  nav.replaceChildren();

  const mark = brandMark();
  mark.classList.add('brand-mark');
  const brand = h('button', { class: 'brand', title: 'Home', onclick: goHome },
    mark,
    h('span', { class: 'brand-text' }, h('b', { text: 'BLACKBONE' }), h('span', { text: 'STREAM' }))
  );

  const tabs = h('div', { class: 'tabs' });
  const homeTab = h('button', { class: 'tab tab-home' + (state.activeId ? '' : ' active'), onclick: goHome }, icon('home'), h('span', { class: 't-name', text: 'Home' }));
  homeTab.querySelector('svg').style.cssText = 'width:16px;height:16px';
  tabs.append(homeTab);

  const openSites = state.sites.filter((s) => state.openIds.includes(s.id));
  for (const s of openSites) {
    const loading = !!(state.nav[s.id] && state.nav[s.id].loading);
    const tab = h('button', {
      class: 'tab' + (s.id === state.activeId ? ' active' : '') + (loading ? ' loading' : ''),
      title: s.name + ' — ' + hostOf(s.url),
      onclick: () => openSite(s.id)
    },
      siteIcon(s, 22),
      h('span', { class: 't-name', text: s.name })
    );
    const x = h('span', {
      class: 'tab-close',
      title: 'Close tab',
      onclick: (e) => { e.stopPropagation(); closeTab(s.id); }
    });
    x.append(icon('close'));
    tab.append(x);
    tabs.append(tab);
  }

  const rightKids = [];
  if (state.settings.showStatus !== false) {
    rightKids.push(h('div', { class: 'status-pill' }, h('span', { class: 'dot' }), h('span', { text: 'PROTECTION ACTIVE' })));
  }
  rightKids.push(
    iconBtn('plus', 'Add an integration', () => openSiteModal(), 'add-btn'),
    iconBtn('gear', 'Settings', openSettings)
  );
  const right = h('div', { class: 'nav-right' }, ...rightKids);

  nav.append(brand, tabs, right);
}

function renderBar() {
  const bar = document.getElementById('bar');
  const site = activeSite();
  // Preserve search text/focus: renderBar recreates the input on every guest nav event.
  const prevSearch = bar.querySelector('.bar-search');
  const prevSearchVal = prevSearch ? prevSearch.value : '';
  const prevSearchFocused = !!prevSearch && document.activeElement === prevSearch;
  const prevSel = prevSearchFocused ? [prevSearch.selectionStart, prevSearch.selectionEnd] : null;
  bar.classList.toggle('hidden', !site);
  bar.replaceChildren();
  if (!site) return;

  const nv = state.nav[site.id] || {};
  const reloadBtn = iconBtn(nv.loading ? 'stop' : 'reload', nv.loading ? 'Stop' : 'Reload', () => api.reload());
  const tools = h('div', { class: 'nav-tools' },
    iconBtn('back', 'Back', () => api.back()),
    iconBtn('forward', 'Forward', () => api.forward()),
    reloadBtn,
    iconBtn('box', 'Mostra/nascondi la UI BlackBone nella pagina', () => { if (api.toggleOverlay) api.toggleOverlay(); }),
    iconBtn('home', 'Home', goHome),
    iconBtn('fullscreen', 'Schermo intero (F11)', () => { if (api.toggleFullscreen) api.toggleFullscreen(); })
  );
  tools.children[0].disabled = !nv.canBack;
  tools.children[1].disabled = !nv.canFwd;
  bar.append(tools);

  bar.append(h('button', {
    class: 'bar-int-badge', title: 'Pagina BlackBone di questa integrazione',
    onclick: () => openIntegration(site.id)
  }, siteIcon(site, 22), h('span', { text: site.name })));

  const g = state.guard && state.guard.id === site.id ? state.guard : null;
  if (g) {
    bar.append(guardChip(site, g));
  } else {
    const url = nv.url || site.url;
    const secure = url.startsWith('https:');
    const addr = h('div', { class: 'addr' + (secure ? '' : ' insecure'), title: url },
      icon(secure ? 'lock' : 'unlock'),
      h('span', { text: hostOf(url) + (nv.title ? '  ·  ' + nv.title : '') })
    );
    bar.append(addr);
    const copyBtn = h('button', {
      class: 'btn copy-url',
      title: 'Copy address',
      text: 'Copy',
      onclick: async () => {
        try {
          await navigator.clipboard.writeText(url);
          copyBtn.textContent = 'Copied';
          setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1200);
        } catch { /* ignore */ }
      }
    });
    bar.append(copyBtn);
  }

  const barSearch = h('input', {
    type: 'search', class: 'bar-search',
    placeholder: 'Cerca in ' + site.name + '…', 'aria-label': 'Cerca in ' + site.name
  });
  if (prevSearchVal) barSearch.value = prevSearchVal;
  barSearch.addEventListener('keydown', (e) => { if (e.key === 'Enter') openIntegrationSearch(site, barSearch.value); });
  barSearch.addEventListener('focus', () => { if (api.setFsBarPin) api.setFsBarPin(true); });
  barSearch.addEventListener('blur', () => { if (api.setFsBarPin) api.setFsBarPin(false); });
  bar.append(barSearch);
  if (prevSearchFocused) {
    barSearch.focus();
    try { if (prevSel) barSearch.setSelectionRange(prevSel[0], prevSel[1]); } catch { /* ignore */ }
  }
  for (const sec of sectionsOf(site).slice(0, 4)) {
    bar.append(h('button', {
      class: 'bar-sec-chip', text: sec.label,
      onclick: () => openIntegrationUrl(site, sec.path)
    }));
  }

  const n = state.counts[site.id] || 0;
  const zoomLabel = Math.round((state.zoom || 1) * 100) + '%';
  bar.append(
    h('div', { class: 'zoom-group', title: 'Page zoom' },
      iconBtn('zoomOut', 'Zoom out', async () => {
        const z = Math.max(0.5, Math.round(((state.zoom || 1) - 0.1) * 10) / 10);
        const r = await api.zoom(z);
        if (r.ok) { state.zoom = r.zoomFactor; state.settings.zoomFactor = r.zoomFactor; renderBar(); }
      }),
      h('span', { class: 'zoom-val', text: zoomLabel }),
      iconBtn('zoomIn', 'Zoom in', async () => {
        const z = Math.min(2, Math.round(((state.zoom || 1) + 0.1) * 10) / 10);
        const r = await api.zoom(z);
        if (r.ok) { state.zoom = r.zoomFactor; state.settings.zoomFactor = r.zoomFactor; renderBar(); }
      })
    ),
    h('div', { class: 'shield', title: 'Redirects, popups, downloads and trackers blocked in this session' }, icon('shield'), h('span', { text: n + ' blocked' })),
    iconBtn('edit', 'Modifica integrazione', () => openSiteModal(site))
  );
}

function guardChip(site, g) {
  const host = hostOf(g.url);
  const labels = { redirect: 'Blocked redirect to', popup: 'Blocked popup from', download: 'Blocked download from' };
  const chip = h('div', { class: 'guard' },
    h('span', { class: 'g-text' }, (labels[g.kind] || 'Blocked') + ' ', h('b', { text: host }), g.kind === 'redirect' ? '  —  l’integrazione potrebbe essersi spostata a un nuovo indirizzo.' : ''),
  );
  if (g.kind === 'redirect') {
    let armed = false;
    const btn = h('button', { class: 'btn-sm primary', text: 'Aggiorna indirizzo integrazione', onclick: async () => {
      if (!armed) { armed = true; btn.textContent = 'Confirm: switch to ' + host; btn.classList.replace('primary', 'danger'); return; }
      const res = await api.updateSite({ id: site.id, url: g.url });
      if (res.ok) { state.sites = res.sites; state.guard = null; render(); }
    } });
    chip.append(btn);
  }
  chip.append(h('button', { class: 'btn-sm', text: 'Dismiss', onclick: () => { state.guard = null; renderBar(); } }));
  return chip;
}

let lastRailIndex = null;

function railOffsetForWidth() {
  return innerWidth <= 900 ? 104 : innerWidth <= 1100 ? 260 : 296;
}

function notifyRailWidth() {
  if (api.setRailWidth) api.setRailWidth(railOffsetForWidth());
}

function positionTabInd() {
  const nav = document.querySelector('.rail-nav');
  if (!nav) return;
  const btns = [...nav.querySelectorAll('.rail-btn')];
  const btn = nav.querySelector('.rail-btn.on');
  const ind = nav.querySelector('.tab-ind');
  if (!btn || !ind) return;
  const idx = btns.indexOf(btn);
  ind.style.height = btn.offsetHeight + 'px';
  if (lastRailIndex === null || lastRailIndex === idx || !btns[lastRailIndex]) {
    ind.classList.add('no-anim');
    ind.style.transform = `translateY(${btn.offsetTop}px)`;
    void ind.offsetHeight;
    ind.classList.remove('no-anim');
  } else {
    const prev = btns[lastRailIndex];
    ind.classList.add('no-anim');
    ind.style.height = prev.offsetHeight + 'px';
    ind.style.transform = `translateY(${prev.offsetTop}px)`;
    void ind.offsetHeight;
    ind.classList.remove('no-anim');
    ind.style.height = btn.offsetHeight + 'px';
    ind.style.transform = `translateY(${btn.offsetTop}px)`;
  }
  lastRailIndex = idx;
}

function renderHome() {
  const home = document.getElementById('home');
  home.classList.toggle('hidden', !!state.activeId);
  home.replaceChildren();
  if (state.activeId) return;

  const sel = selSite();
  const acc = sel ? accentFor(sel) : 'hsl(222 85% 62%)';
  home.style.setProperty('--acc', acc);
  document.documentElement.style.setProperty('--acc', acc);
  const blockedTotal = Object.values(state.counts).reduce((a, b) => a + (b || 0), 0);

  /* ---------- Sidebar rail (BlackBone AI tabs + BlackBone Image) ---------- */
  const railBtn = (page, ic, label, badge) => {
    const isOn = state.page === page || (page === 'library' && state.page === 'integration');
    const b = h('button', {
      class: 'rail-btn' + (isOn ? ' on' : ''),
      'aria-current': isOn ? 'page' : null,
      onclick: async () => {
        if (state.activeId) { await goHome(); state.page = page; renderHome(); }
        else { state.page = page; renderHome(); }
      }
    }, icon(ic), h('span', { class: 'nav-label', text: label }));
    if (badge) b.append(h('span', { class: 'rail-badge', text: String(badge) }));
    return b;
  };

  const railNav = h('nav', { class: 'rail-nav', 'aria-label': 'Sezioni' });
  railNav.append(h('div', { class: 'tab-ind', 'aria-hidden': 'true' }));
  railNav.append(
    railBtn('home', 'home', 'Panoramica', null),
    railBtn('library', 'grid', 'Libreria', state.sites.length || null),
    railBtn('recent', 'clock', 'Recenti', state.watched.length || null)
  );

  const newBtn = h('button', { class: 'newbtn', onclick: () => openSiteModal() },
    h('span', { class: 'newbtn-plus', text: '+' }),
    h('span', { class: 'nav-label', text: 'Nuova integrazione' })
  );

  const sideRecents = h('div', { class: 'side-recents' });
  if (!state.watched.length) {
    sideRecents.append(h('div', { class: 'hempty', text: 'Le pagine che apri nelle integrazioni compaiono qui.' }));
  } else {
    for (const w of state.watched.slice(0, 5)) {
      const row = h('button', { class: 'side-recent', title: w.title || w.host || '', onclick: () => openWatchedEntry(w) },
        siteIcon({ name: w.siteName || '?', icon: w.siteIcon || null }, 30),
        h('div', { class: 'side-recent-meta' },
          h('b', { text: w.title || w.host || 'Pagina' }),
          h('span', { text: w.siteName || w.host || '' })
        )
      );
      sideRecents.append(row);
    }
  }

  const statBlock = (label, value, sub, pct) => h('div', { class: 'sstat' },
    h('small', { text: label }),
    h('b', { text: String(value) }),
    h('span', { text: sub }),
    h('div', { class: 'sbar' }, (() => { const i = h('i'); i.style.width = Math.min(100, Math.max(0, pct)) + '%'; return i; })())
  );

  const sidebarKids = [
    h('div', { class: 'rail-brand', title: 'BlackBone Stream — Home', onclick: async () => { if (state.activeId) { await goHome(); } else { state.page = 'home'; renderHome(); } } },
      h('img', { src: 'icon.png', alt: '', class: 'rail-logo' }),
      h('div', { class: 'rail-txt' }, h('b', { text: 'BLACKBONE' }), h('small', { text: 'STREAM' }))
    ),
    h('div', { class: 'rail-sep', 'aria-hidden': 'true' }),
    railNav,
    newBtn,
    h('div', { class: 'hlabel nav-label', text: 'RECENTI' }),
    sideRecents
  ];
  if (state.settings.showStats !== false) {
    sidebarKids.push(h('div', { class: 'sstats' },
      statBlock('INTEGRAZIONI', state.sites.length, 'nella tua libreria', state.sites.length * 100 / 12),
      statBlock('SCHEDE APERTE', state.openIds.length, 'in questo momento', state.openIds.length * 100 / 6),
      statBlock('BLOCCHI', blockedTotal, 'sessione attuale', blockedTotal * 100 / 50)
    ));
  }
  const sidebar = h('aside', { class: 'rail' }, ...sidebarKids);
  document.querySelectorAll('body > aside.rail').forEach((el) => el.remove());
  document.body.append(sidebar);
  notifyRailWidth();

  /* ---------- Main column header ---------- */
  const topSearch = h('input', {
    type: 'search', class: 'top-search', placeholder: 'Cerca un’integrazione…',
    value: state.siteFilter || '', 'aria-label': 'Cerca un’integrazione'
  });
  topSearch.addEventListener('input', () => {
    state.siteFilter = topSearch.value;
    state.page = 'library';
    renderHome();
    const el = document.querySelector('.top-search');
    if (el) { el.focus(); el.selectionStart = el.selectionEnd = el.value.length; }
  });
  const mainHeadKids = [];
  if (state.settings.showStatus !== false) {
    mainHeadKids.push(h('span', { class: 'eng' }, h('span', { class: 'dot' }), h('span', { text: 'PROTEZIONE ATTIVA' })));
  }
  mainHeadKids.push(h('span', { class: 'spacer' }), topSearch, iconBtn('gear', 'Impostazioni', openSettings));
  const mainHead = h('header', { class: 'main-head' }, ...mainHeadKids);

  /* ---------- Stage (BlackBone Emulation hero) ---------- */
  const stagePanel = () => {
    const art = h('div', { class: 'ab-tile' });
    art.style.setProperty('--c', acc);
    if (sel) {
      const ic = siteIcon(sel, 168);
      ic.classList.add('ab-icon');
      art.append(ic, h('span', { class: 'ab-name', text: sel.name }));
    } else {
      art.append(h('img', { src: 'icon.png', alt: '', class: 'ab-brandimg' }), h('span', { class: 'ab-name', text: 'BlackBone Stream' }));
    }
    const ab = h('div', { class: 'ab', 'aria-hidden': 'true' }, art);

    const chips = h('div', { class: 'chips' },
      h('span', { class: 'chip ok' }, h('span', { class: 'dot' }), 'Finestra protetta'),
      h('span', { class: 'chip', text: state.sites.length + (state.sites.length === 1 ? ' integrazione in libreria' : ' integrazioni in libreria') })
    );
    if (sel) chips.append(h('span', { class: 'chip', text: isPinned(sel.id) ? 'Nei preferiti' : catOf(sel) }));

    const actsKids = [];
    if (sel) {
      actsKids.push(
        h('button', { class: 'btn-cut primary', onclick: () => openSite(sel.id) }, icon('play'), h('span', { text: 'Apri integrazione' })),
        h('button', { class: 'btn-cut', text: 'Libreria', onclick: () => { state.page = 'library'; renderHome(); } }),
        h('button', { class: 'btn-cut', text: 'Modifica', onclick: () => openSiteModal(sel) })
      );
    } else {
      actsKids.push(
        h('button', { class: 'btn-cut primary', text: 'Aggiungi la prima integrazione', onclick: () => openSiteModal() }),
        h('button', { class: 'btn-cut', text: 'Impostazioni', onclick: openSettings })
      );
    }

    return h('section', { class: 'stage-panel' },
      ab,
      h('div', { class: 'brandline' },
        h('b', { text: sel ? catOf(sel) : 'La tua libreria' }),
        h('span', { text: sel ? hostOf(sel.url) : 'tutte le tue integrazioni in un posto solo' })
      ),
      h('h1', { class: 'stage-title', text: sel ? sel.name : 'BLACKBONE STREAM' }),
      chips,
      h('div', { class: 'acts' }, ...actsKids)
    );
  };

  /* ---------- Dock rail (Emulation bottom dock) ---------- */
  const dockPanel = () => {
    const fil = h('div', { class: 'fil' });
    for (const c of catsPresent()) {
      fil.append(h('button', {
        'aria-pressed': String(state.cat === c),
        onclick: () => {
          state.cat = c;
          const list = railSites();
          if (list.length && !list.some((s) => s.id === state.selId)) state.selId = list[0].id;
          renderHome();
        }
      }, c));
    }

    const rail = h('div', { class: 'rail-tiles', 'aria-label': 'Le tue integrazioni' });
    const list = railSites();
    for (const s of list) {
      const tile = h('button', {
        class: 'tile', 'aria-current': String(!!sel && s.id === sel.id),
        title: `${s.name} — ${hostOf(s.url)} · doppio clic per aprire`
      });
      tile.style.setProperty('--c', accentFor(s));
      const b = h('b', {});
      b.append(siteIcon(s, 62));
      tile.append(b, h('span', { text: s.name }), h('i', { text: hostOf(s.url) }));
      tile.addEventListener('click', () => {
        if (state.selId !== s.id) { state.selId = s.id; renderHome(); }
      });
      tile.addEventListener('dblclick', () => openSite(s.id));
      rail.append(tile);
    }
    const addTile = h('button', { class: 'tile add-tile', onclick: () => openSiteModal() });
    const plus = h('div', { class: 'plus' }); plus.append(icon('plus'));
    addTile.append(h('b', {}, plus), h('span', { text: 'Aggiungi integrazione' }), h('i', { text: 'un indirizzo tuo' }));
    rail.append(addTile);
    rail.addEventListener('wheel', (e) => {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { rail.scrollLeft += e.deltaY; e.preventDefault(); }
    }, { passive: false });

    const dockKids = [fil, rail];
    if (!state.sites.length) {
      dockKids.splice(1, 0, h('div', { class: 'rail-empty' }, h('b', { text: 'Nessuna integrazione ancora' }), 'Aggiungi gli indirizzi delle integrazioni che vuoi tenere qui: ognuna diventa una tessera della libreria BlackBone.'));
    } else if (!list.length) {
      dockKids.splice(1, 0, h('div', { class: 'rail-empty', text: 'Niente in questo filtro.' }));
    }
    return h('section', { class: 'dock' }, ...dockKids);
  };

  /* ---------- Library (Emulation covers) ---------- */
  const libraryPanel = () => {
    const q = (state.siteFilter || '').toLowerCase();
    let list = state.sites.slice();
    if (state.onlyPinned) list = list.filter((s) => isPinned(s.id));
    if (q) list = list.filter((s) => (s.name + ' ' + s.url + ' ' + catOf(s)).toLowerCase().includes(q));
    list.sort((a, b) => (isPinned(b.id) ? 1 : 0) - (isPinned(a.id) ? 1 : 0));

    const grid = h('div', { class: 'cov-grid' });
    for (const s of list) {
      const pinned = isPinned(s.id);
      const card = h('div', { class: 'cov-card' + (pinned ? ' pinned' : ''), role: 'button', tabindex: '0' });
      card.style.setProperty('--c', accentFor(s));
      const edit = h('button', { class: 'c-edit', title: 'Modifica', onclick: (e) => { e.stopPropagation(); state.selId = s.id; openSiteModal(s); } });
      edit.append(icon('edit'));
      const playBadge = h('span', { class: 'cov-play' }); playBadge.append(icon('play'));
      card.append(
        pinned ? h('span', { class: 'pin-badge', text: '★ PREFERITO' }) : null,
        edit,
        h('div', { class: 'cov-top' }, siteIcon(s, 66)),
        h('div', { class: 'cov-name', text: s.name }),
        h('div', { class: 'cov-host', text: hostOf(s.url) + ' · ' + catOf(s) }),
        playBadge
      );
      card.addEventListener('click', () => openSite(s.id));
      card.addEventListener('keydown', (e) => { if (e.key === 'Enter') openSite(s.id); });
      card.addEventListener('contextmenu', (e) => { e.preventDefault(); togglePin(s.id); });
      grid.append(card);
    }
    const addCard = h('button', { class: 'cov-card add-cover', onclick: () => openSiteModal() });
    const plus = h('div', { class: 'plus' }); plus.append(icon('plus'));
    addCard.append(plus, h('div', { class: 'cov-name', text: 'Aggiungi integrazione' }), h('div', { class: 'cov-host', text: 'un indirizzo tuo' }));
    grid.append(addCard);

    const search = h('input', { type: 'search', class: 'sites-search', placeholder: 'Cerca nella libreria…', value: state.siteFilter || '' });
    search.addEventListener('input', () => {
      state.siteFilter = search.value;
      renderHome();
      const el = document.querySelector('.sites-search');
      if (el) { el.focus(); el.selectionStart = el.selectionEnd = el.value.length; }
    });
    const pinBtn = h('button', {
      class: 'chip-btn' + (state.onlyPinned ? ' on' : ''),
      text: state.onlyPinned ? '★ Solo preferiti' : 'Tutte le integrazioni',
      onclick: () => { state.onlyPinned = !state.onlyPinned; renderHome(); }
    });

    const panelKids = [
      h('div', { class: 'panel-head' },
        h('h2', {}, h('span', { class: 'panel-kicker', text: 'LIBRERIA' }), h('span', { text: 'Le tue integrazioni' })),
        h('span', { class: 'count', text: list.length + (list.length === 1 ? ' integrazione' : ' integrazioni') })
      ),
      h('div', { class: 'sites-toolbar' }, search, pinBtn)
    ];
    if (!state.sites.length) {
      panelKids.push(h('div', { class: 'empty' }, h('b', { text: 'La libreria è vuota' }), 'Aggiungi gli indirizzi delle integrazioni che vuoi tenere qui. Tasto destro su una tessera per fissarla nei preferiti.'));
    } else if (!list.length) {
      panelKids.push(h('div', { class: 'empty' }, h('b', { text: 'Nessun risultato' }), 'Prova un altro nome o togli il filtro preferiti.'));
    }
    panelKids.push(grid);
    return h('section', { class: 'panel library-panel' }, ...panelKids);
  };

  const feature = (ic, title, text) => h('div', { class: 'feature' },
    h('div', { class: 'f-ic' }, icon(ic)),
    h('div', {}, h('b', { text: title }), h('span', { text: text }))
  );

  /* ---------- Integration page: native BlackBone UI instead of the site landing ---------- */
  const integrationPanel = () => {
    const s = sel;
    if (!s) {
      return h('section', { class: 'panel' },
        h('div', { class: 'empty' }, h('b', { text: 'Nessuna integrazione selezionata' }), 'Aggiungi un’integrazione dalla libreria.'),
        h('button', { class: 'btn-cut primary', text: 'Aggiungi integrazione', onclick: () => openSiteModal() })
      );
    }
    const page = h('section', { class: 'integration-page' });
    page.style.setProperty('--c', accentFor(s));

    const recents = (state.watched || []).filter((w) => w.siteId === s.id).slice(0, 8);
    const sections = sectionsOf(s);

    const art = h('div', { class: 'int-art' }, siteIcon(s, 92));
    const hero = h('div', { class: 'int-hero' },
      art,
      h('div', { class: 'int-head' },
        h('div', { class: 'brandline' }, h('b', { text: catOf(s) }), h('span', { text: hostOf(s.url) })),
        h('h1', { class: 'int-title', text: s.name }),
        h('div', { class: 'chips' },
          h('span', { class: 'chip ok' }, h('span', { class: 'dot' }), 'UI BlackBone'),
          h('span', { class: 'chip', text: isPinned(s.id) ? 'Nei preferiti' : 'Finestra protetta' }),
          h('span', { class: 'chip', text: recents.length + (recents.length === 1 ? ' pagina recente' : ' pagine recenti') })
        ),
        h('p', { class: 'int-sub', text: 'Questa è la pagina BlackBone dell’integrazione: cerca o apri una sezione qui dentro. Il contenuto si carica nella finestra protetta, senza la pagina iniziale del sito.' })
      )
    );

    const searchIn = h('input', {
      type: 'search', class: 'int-search-in',
      placeholder: 'Cerca in ' + s.name + '…', 'aria-label': 'Cerca in ' + s.name
    });
    searchIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') openIntegrationSearch(s, searchIn.value); });
    const searchBtn = h('button', { class: 'btn-cut primary', text: 'Cerca', onclick: () => openIntegrationSearch(s, searchIn.value) });
    const searchRow = h('div', { class: 'int-search' }, searchIn, searchBtn);
    const searchKids = [h('div', { class: 'panel-head' }, h('h2', {}, h('span', { class: 'panel-kicker', text: 'RICERCA' }), h('span', { text: 'Cerca dentro l’integrazione' })))];
    searchKids.push(searchRow);
    const searchPanel = h('section', { class: 'panel int-panel' }, ...searchKids);

    const secGrid = h('div', { class: 'int-sections' });
    for (const sec of sections) {
      const card = h('button', { class: 'int-section-card', onclick: () => openIntegrationUrl(s, sec.path) },
        h('b', { text: sec.label }),
        h('span', { text: hostOf(s.url) + sec.path })
      );
      card.style.setProperty('--c', accentFor(s));
      secGrid.append(card);
    }
    if (!sections.length) {
      secGrid.append(h('button', {
        class: 'int-section-card add', onclick: () => openSiteModal(s)
      },
        h('b', { text: '+ Aggiungi sezioni' }),
        h('span', { text: 'In Modifica integrazione: una per riga, es. Anime | /anime' })
      ));
    }
    const sectionsPanel = h('section', { class: 'panel int-panel' },
      h('div', { class: 'panel-head' }, h('h2', {}, h('span', { class: 'panel-kicker', text: 'SEZIONI' }), h('span', { text: 'Esplora' }))),
      secGrid
    );

    const recentKids = [h('div', { class: 'panel-head' }, h('h2', {}, h('span', { class: 'panel-kicker', text: 'RECENTI' }), h('span', { text: 'Visti in questa integrazione' })))];
    if (!recents.length) {
      recentKids.push(h('div', { class: 'empty' }, h('b', { text: 'Niente qui ancora' }), 'Apri una sezione o fai una ricerca: le pagine che guardi compaiono qui.'));
    } else {
      const list = h('div', { class: 'int-recents' });
      for (const w of recents) {
        list.append(h('button', {
          class: 'int-recent-row', title: w.url || '', onclick: () => openWatchedEntry(w)
        },
          siteIcon({ name: w.siteName || s.name, icon: w.siteIcon || null }, 34),
          h('div', { class: 'int-recent-meta' },
            h('b', { text: w.title || w.host || 'Pagina' }),
            h('span', { text: hostOf(w.url || s.url) + ' · ' + formatWatchedTime(w.at) })
          )
        ));
      }
      recentKids.push(list);
    }
    const recentPanel = h('section', { class: 'panel int-panel' }, ...recentKids);

    const acts = h('div', { class: 'acts int-actions' },
      h('button', { class: 'btn-cut primary', onclick: () => openSite(s.id) }, icon('play'), h('span', { text: 'Entra nella finestra protetta' })),
      h('button', { class: 'btn-cut', text: 'Modifica integrazione', onclick: () => openSiteModal(s) }),
      h('button', { class: 'btn-cut', text: 'Libreria', onclick: () => { state.page = 'library'; renderHome(); } })
    );

    page.append(
      h('button', { class: 'btn-sm int-back', text: '← Panoramica', onclick: () => { state.page = 'home'; renderHome(); } }),
      hero, searchPanel, sectionsPanel, recentPanel, acts
    );
    return page;
  };

  /* ---------- Assemble main column per page ---------- */
  const mainCol = h('div', { class: 'main-col' }, mainHead);
  const pageBody = h('div', { class: 'page-body' });
  if (state.page === 'library') {
    pageBody.append(libraryPanel(), disclaimerBlock());
  } else if (state.page === 'recent') {
    pageBody.append(watchedPanel());
  } else if (state.page === 'integration') {
    pageBody.append(integrationPanel(), disclaimerBlock());
  } else {
    pageBody.append(stagePanel(), dockPanel());
    if (state.settings.showFeatures !== false) {
      pageBody.append(h('div', { class: 'features' },
        feature('redirect', 'Niente reindirizzamenti', 'Un’integrazione non può mandarti su un altro dominio: fuori dal suo indirizzo, tutto viene fermato e mostrato.'),
        feature('box', 'Sessioni isolate', 'Ogni integrazione ha cookie e spazio propri: le integrazioni non si vedono tra loro.'),
        feature('popup', 'Popup e download bloccati', 'Nuove finestre, download automatici e richieste di permessi vengono rifiutati.')
      ));
    }
    pageBody.append(disclaimerBlock());
  }
  mainCol.append(pageBody);

  const wrap = h('div', { class: 'shell' + (state.settings.compactHome ? ' compact' : '') }, mainCol);
  home.append(wrap);

  requestAnimationFrame(() => {
    positionTabInd();
    const cur = home.querySelector('.tile[aria-current="true"]');
    if (cur && state.page === 'home') { try { cur.scrollIntoView({ inline: 'center', block: 'nearest' }); } catch { /* ignore */ } }
  });
}

function formatWatchedTime(ts) {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '';
  const now = Date.now();
  const diff = now - ts;
  if (diff < 60000) return 'Just now';
  if (diff < 3600000) return Math.floor(diff / 60000) + ' min ago';
  if (diff < 86400000) return Math.floor(diff / 3600000) + ' h ago';
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) + ' ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

function watchedPanel() {
  const items = state.watched || [];
  const list = h('div', { class: 'watched-list' });
  if (!items.length) {
    return h('section', { class: 'panel watched-panel' },
      h('div', { class: 'panel-head' },
        h('h2', {}, h('span', { class: 'panel-kicker', text: 'RECENTI' }), h('span', { text: 'Visti di recente' })),
        h('span', { class: 'count', text: '0' })
      ),
      h('div', { class: 'empty' }, h('b', { text: 'Niente qui ancora' }), 'Le pagine che resti a guardare per qualche secondo nei tuoi siti compaiono qui, pronte da riaprire con un clic.')
    );
  }
  for (const w of items.slice(0, 24)) {
    const row = h('button', {
      class: 'watched-row',
      title: w.url,
      onclick: () => openWatchedEntry(w)
    },
      (() => {
        const box = h('div', { class: 'watched-icon' });
        if (w.siteIcon) {
          const img = h('img', { src: w.siteIcon, alt: '' });
          img.addEventListener('error', () => { box.textContent = (w.siteName || '?')[0]; box.classList.add('letter'); });
          box.append(img);
        } else {
          box.classList.add('letter');
          box.textContent = (w.siteName || '?')[0];
        }
        return box;
      })(),
      h('div', { class: 'watched-meta' },
        h('b', { text: w.title || w.host || 'Page' }),
        h('span', { text: (w.siteName || '') + (w.host ? ' · ' + w.host : '') })
      ),
      h('span', { class: 'watched-time', text: formatWatchedTime(w.at) }),
      h('span', {
        class: 'watched-x',
        title: 'Remove',
        onclick: async (e) => {
          e.stopPropagation();
          const res = await api.removeWatched(w.id);
          if (res.ok) { state.watched = res.watched; renderHome(); }
        }
      }, '×')
    );
    list.append(row);
  }
  const clear = h('button', {
    class: 'btn-sm',
    text: 'Svuota tutto',
    onclick: async () => {
      if (!confirm('Svuotare la cronologia dei recenti?')) return;
      const res = await api.clearWatched();
      if (res.ok) { state.watched = res.watched; toast('Recenti svuotati'); renderHome(); }
    }
  });
  return h('section', { class: 'panel watched-panel' },
    h('div', { class: 'panel-head' },
      h('h2', {}, h('span', { class: 'panel-kicker', text: 'RECENTI' }), h('span', { text: 'Visti di recente' })),
      h('div', { class: 'panel-head-right' },
        h('span', { class: 'count', text: items.length + (items.length === 1 ? ' pagina' : ' pagine') }),
        clear
      )
    ),
    list
  );
}

function disclaimerBlock() {
  return h('div', { class: 'disclaimer' },
    h('b', { text: 'Avviso. ' }),
    'BlackBone Stream è un raccoglitore per i siti che aggiungi tu: non ospita, non fornisce, non indicizza e non approva alcun contenuto e non incoraggia la pirateria. Uso solo informativo. Sei tu il responsabile dei siti che aggiungi e del rispetto delle leggi sul diritto d’autore del tuo Paese. Usi questa app interamente a tuo rischio.'
  );
}

/* ---------- Actions ---------- */

async function openSite(id) {
  state.activeId = id;
  state.selId = id;
  state.page = 'integration';
  state.guard = null;
  if (!state.openIds.includes(id)) state.openIds = [...state.openIds, id];
  const res = await api.openSite(id);
  if (res.ok) state.counts[id] = Math.max(state.counts[id] || 0, res.count || 0);
  // apply zoom
  const z = state.settings.zoomFactor || 1;
  state.zoom = z;
  await api.zoom(z);
  render();
}

async function closeTab(id) {
  const doClose = async () => {
    state.openIds = state.openIds.filter((x) => x !== id);
    await api.closeView(id);
    if (state.activeId === id) {
      state.activeId = null;
      state.guard = null;
      await api.goHome();
    }
    render();
  };
  if (state.settings.confirmClose) {
    const s = state.sites.find((x) => x.id === id);
    const name = s ? s.name : 'this tab';
    if (!confirm('Chiudere "' + name + '"? L’integrazione resta nella libreria.')) return;
  }
  await doClose();
}

async function goHome() {
  state.activeId = null;
  state.page = 'home';
  state.guard = null;
  await api.goHome();
  render();
}

/* ---------- Modals ---------- */

let modalOpen = false;

function showModal(content, { dismissable = true } = {}) {
  closeModal(true);
  modalOpen = true;
  api.hideView();
  const overlay = h('div', { class: 'overlay', onmousedown: (e) => { if (dismissable && e.target === overlay) closeModal(); } }, content);
  overlay.id = 'overlay';
  document.getElementById('modal-root').append(overlay);
}

function closeModal(silent) {
  const o = document.getElementById('overlay');
  if (o) o.remove();
  if (modalOpen && !silent) api.showView();
  modalOpen = false;
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && document.getElementById('overlay') && !document.getElementById('overlay').dataset.locked) {
    closeModal();
    return;
  }
  if (e.key === 'F11') {
    e.preventDefault();
    if (api.toggleFullscreen) api.toggleFullscreen();
    return;
  }
  const mod = e.ctrlKey || e.metaKey;
  if (!mod && !state.activeId && !modalOpen) {
    const tag = (e.target && e.target.tagName) || '';
    if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
      if (e.key === '/') {
        e.preventDefault();
        const s = document.querySelector('.top-search') || document.querySelector('.sites-search');
        if (s) s.focus();
        return;
      }
      const list = railSites();
      const idx = list.findIndex((s) => s.id === state.selId);
      if (e.key === 'ArrowRight' && idx >= 0 && idx < list.length - 1) {
        e.preventDefault();
        state.selId = list[idx + 1].id;
        state.page = 'home';
        renderHome();
        return;
      }
      if (e.key === 'ArrowLeft' && idx > 0) {
        e.preventDefault();
        state.selId = list[idx - 1].id;
        state.page = 'home';
        renderHome();
        return;
      }
      if (e.key === 'Enter' && tag !== 'BUTTON' && selSite()) {
        e.preventDefault();
        openSite(state.selId);
        return;
      }
    }
  }
  if (!mod) return;
  if (e.key === 't' || e.key === 'T') { e.preventDefault(); openSiteModal(); }
  if (e.key === ',' ) { e.preventDefault(); openSettings(); }
  if (e.key === 'r' || e.key === 'R') { e.preventDefault(); if (state.activeId) api.reload(); }
  if (e.key === 'w' || e.key === 'W') { e.preventDefault(); if (state.activeId) closeTab(state.activeId); }
  if (e.key === 'h' || e.key === 'H') { e.preventDefault(); goHome(); }
  if (e.key === '=' || e.key === '+') {
    e.preventDefault();
    if (!state.activeId) return;
    const z = Math.min(2, Math.round(((state.zoom || 1) + 0.1) * 10) / 10);
    api.zoom(z).then((r) => { if (r.ok) { state.zoom = r.zoomFactor; renderBar(); } });
  }
  if (e.key === '-') {
    e.preventDefault();
    if (!state.activeId) return;
    const z = Math.max(0.5, Math.round(((state.zoom || 1) - 0.1) * 10) / 10);
    api.zoom(z).then((r) => { if (r.ok) { state.zoom = r.zoomFactor; renderBar(); } });
  }
  // Konami code easter egg
  const konami = ['ArrowUp','ArrowUp','ArrowDown','ArrowDown','ArrowLeft','ArrowRight','ArrowLeft','ArrowRight','b','a'];
  state.eggSeq = (state.eggSeq || []).concat(e.key).slice(-10);
  if (konami.every((k, i) => state.eggSeq[i] === k)) {
    state.eggSeq = [];
    document.body.classList.add('egg-flash');
    setTimeout(() => document.body.classList.remove('egg-flash'), 900);
    toast('Bone mode unlocked. Nice.');
  }
});

function resizeImageFile(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onerror = () => reject(new Error('Could not read that image.'));
    fr.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error('That file is not a valid image.'));
      img.onload = () => {
        const size = 128;
        const c = document.createElement('canvas');
        c.width = c.height = size;
        const ctx = c.getContext('2d');
        const s = Math.max(size / img.width, size / img.height);
        const w = img.width * s, hh = img.height * s;
        ctx.drawImage(img, (size - w) / 2, (size - hh) / 2, w, hh);
        resolve(c.toDataURL('image/png'));
      };
      img.src = fr.result;
    };
    fr.readAsDataURL(file);
  });
}

function openSiteModal(site) {
  const editing = !!site;
  let customIcon = null;
  let resetIcon = false;

  const nameIn = h('input', { type: 'text', placeholder: 'es. La mia integrazione', maxlength: '40', value: site ? site.name : '' });
  const urlIn = h('input', { type: 'text', placeholder: 'example.com', value: site ? site.url : '', spellcheck: 'false' });
  const searchIn = h('input', { type: 'text', placeholder: '/search?q={query} (facoltativo)', value: site ? (site.searchPath || '') : '', spellcheck: 'false' });
  const secsIn = h('textarea', {
    rows: '3', spellcheck: 'false',
    placeholder: 'Anime | /anime\nFilm | /film',
    value: site ? sectionsOf(site).map((x) => x.label + ' | ' + x.path).join('\n') : ''
  });
  const parseSections = () => secsIn.value.split('\n').map((line) => {
    const parts = line.split('|');
    return { label: (parts[0] || '').trim(), path: parts.slice(1).join('|').trim() };
  }).filter((x) => x.label && x.path);
  const catSel = h('select', { class: 'site-cat', 'aria-label': 'Category' });
  for (const c of CATEGORIES) {
    const o = h('option', { value: c, text: c });
    if (c === (site ? catOf(site) : 'Altri')) o.selected = true;
    catSel.append(o);
  }
  const err = h('div', { class: 'err' });
  const preview = h('div');
  const drawPreview = () => {
    const tile = siteIcon({ name: nameIn.value || (site && site.name) || '?', icon: customIcon || (resetIcon ? null : site && site.icon) }, 56);
    preview.replaceChildren(tile);
  };
  drawPreview();
  nameIn.addEventListener('input', drawPreview);

  const fileIn = h('input', { type: 'file', accept: 'image/*', class: 'hidden' });
  fileIn.addEventListener('change', async () => {
    const f = fileIn.files && fileIn.files[0];
    if (!f) return;
    try { customIcon = await resizeImageFile(f); resetIcon = false; err.textContent = ''; drawPreview(); }
    catch (e) { err.textContent = e.message; }
  });

  const chooseBtn = h('button', { class: 'btn-sm', text: 'Scegli immagine', onclick: () => fileIn.click() });
  const autoBtn = h('button', { class: 'btn-sm', text: 'Usa icona del sito', onclick: () => { customIcon = null; resetIcon = true; drawPreview(); } });

  const save = h('button', { class: 'btn primary', text: editing ? 'Salva modifiche' : 'Aggiungi integrazione' });
  save.addEventListener('click', async () => {
    err.textContent = '';
    save.disabled = true;
    save.textContent = 'Salvataggio…';
    const payload = editing
      ? { id: site.id, name: nameIn.value, url: urlIn.value, icon: customIcon, resetIcon, category: catSel.value, searchPath: searchIn.value, sections: parseSections() }
      : { name: nameIn.value, url: urlIn.value, icon: customIcon, category: catSel.value, searchPath: searchIn.value, sections: parseSections() };
    const res = editing ? await api.updateSite(payload) : await api.addSite(payload);
    if (!res.ok) { err.textContent = res.error; save.disabled = false; save.textContent = editing ? 'Salva modifiche' : 'Aggiungi integrazione'; return; }
    state.sites = res.sites;
    if (res.site) state.selId = res.site.id;
    closeModal();
    render();
  });

  const actions = h('div', { class: 'actions' });
  if (editing) {
    const del = h('button', { class: 'btn danger', text: 'Rimuovi integrazione' });
    let armed = false;
    del.addEventListener('click', async () => {
      if (!armed) { armed = true; del.textContent = 'Clicca ancora per confermare'; del.classList.add('armed'); return; }
      const res = await api.removeSite(site.id);
      if (res.ok) {
        state.sites = res.sites;
        state.openIds = state.openIds.filter((x) => x !== site.id);
        if (state.selId === site.id) state.selId = null;
        if (state.activeId === site.id) state.activeId = null;
        closeModal();
        render();
      }
    });
    const clr = h('button', { class: 'btn', text: 'Pulisci dati integrazione' });
    clr.addEventListener('click', async () => { clr.disabled = true; await api.clearSiteData(site.id); clr.textContent = 'Dati puliti'; });
    actions.append(del, clr, h('span', { class: 'spacer' }));
  }
  actions.append(h('button', { class: 'btn', text: 'Annulla', onclick: () => closeModal() }), save);

  const m = h('div', { class: 'modal' },
    h('h3', { text: editing ? 'Modifica integrazione' : 'Aggiungi integrazione' }),
    h('p', { class: 'sub', text: editing ? 'Cambia nome, indirizzo, immagine, percorso di ricerca e sezioni della UI BlackBone. Se l’integrazione si è spostata, aggiorna qui il nuovo indirizzo.' : 'Aggiungi un’integrazione alla libreria BlackBone: icona presa dal sito in automatico, oppure tua. Percorso di ricerca e sezioni fanno funzionare la ricerca e le scorciatoie dentro la UI BlackBone.' }),
    h('div', { class: 'field' }, h('label', { text: 'Nome' }), nameIn),
    h('div', { class: 'field' }, h('label', { text: 'Indirizzo web' }), urlIn),
    h('div', { class: 'field' }, h('label', { text: 'Categoria — filtro libreria' }), catSel),
    h('div', { class: 'field' }, h('label', { text: 'Percorso di ricerca (con {query})' }), searchIn),
    h('div', { class: 'field' }, h('label', { text: 'Sezioni — una per riga: Etichetta | /percorso' }), secsIn),
    h('div', { class: 'field' }, h('label', { text: 'Immagine' }), h('div', { class: 'icon-row' }, preview, h('div', { class: 'btns' }, chooseBtn, editing ? autoBtn : null), fileIn)),
    err,
    actions
  );
  showModal(m);
  setTimeout(() => (editing ? nameIn : nameIn).focus(), 30);
}

function openSettings() {
  const toggle = (key, title, text) => {
    const on = !!state.settings[key];
    const sw = h('button', { class: 'switch' + (on ? ' on' : ''), role: 'switch', 'aria-checked': String(on) });
    sw.addEventListener('click', async () => {
      state.settings = await api.setSettings({ [key]: !state.settings[key] });
      sw.classList.toggle('on', !!state.settings[key]);
      sw.setAttribute('aria-checked', String(!!state.settings[key]));
      if (key === 'showStatus' || key === 'compactHome' || key === 'showStats' || key === 'showFeatures') render();
    });
    return h('div', { class: 'toggle-row' }, h('div', {}, h('b', { text: title }), h('span', { text: text })), sw);
  };
  const locked = (title, text) => h('div', { class: 'toggle-row' }, h('div', {}, h('b', { text: title }), h('span', { text: text })), h('span', { class: 'locked', text: 'ALWAYS ON' }));

  const zoomNow = Math.round((state.settings.zoomFactor || 1) * 100);
  const zoomRow = h('div', { class: 'toggle-row' },
    h('div', {}, h('b', { text: 'Default page zoom' }), h('span', { text: 'Applied when you open a site.' })),
    h('div', { class: 'zoom-settings' },
      h('button', { class: 'btn-sm', text: '−', onclick: async () => {
        const z = Math.max(0.5, Math.round(((state.settings.zoomFactor || 1) - 0.1) * 10) / 10);
        state.settings = await api.setSettings({ zoomFactor: z });
        state.zoom = z;
        zoomVal.textContent = Math.round(z * 100) + '%';
      }}),
      h('span', { class: 'zoom-val', text: zoomNow + '%' }),
      h('button', { class: 'btn-sm', text: '+', onclick: async () => {
        const z = Math.min(2, Math.round(((state.settings.zoomFactor || 1) + 0.1) * 10) / 10);
        state.settings = await api.setSettings({ zoomFactor: z });
        state.zoom = z;
        zoomVal.textContent = Math.round(z * 100) + '%';
      }})
    )
  );
  const zoomVal = zoomRow.querySelector('.zoom-val');

  showModal(h('div', { class: 'modal modal-wide' },
    h('h3', { text: 'Settings' }),
    h('p', { class: 'sub', text: 'Protection, interface, history and behaviour.' }),

    h('div', { class: 'settings-section', text: 'Protection' }),
    locked('Block cross-domain redirects', 'A site can never send you to a different domain.'),
    locked('Block popups and new windows', 'Sites cannot open extra windows or tabs.'),
    locked('Deny permission requests', 'Camera, mic, location and notifications are refused.'),
    toggle('blockAds', 'Block ads and trackers', 'Stops common ad and tracking hosts.'),
    toggle('blockDownloads', 'Block automatic downloads', 'Cancels drive-by file downloads.'),

    h('div', { class: 'settings-section', text: 'Interface' }),
    toggle('showStatus', 'Show “Protection active” badge', 'Status pill in the top bar.'),
    toggle('blackboneUI', 'UI BlackBone nelle pagine', 'Rail BlackBone sopra il sito (ricerca/sezioni) al posto di header e navigazione del sito.'),
    toggle('showStats', 'Show stats cards on Home', 'Sites, open tabs and blocked counts.'),
    toggle('showFeatures', 'Show protection feature cards', 'The three info cards under the hero.'),
    toggle('compactHome', 'Compact Home layout', 'Less vertical space; denser panels.'),
    toggle('confirmClose', 'Confirm before closing a tab', 'Ask before closing a site tab.'),
    zoomRow,

    h('div', { class: 'settings-section', text: 'Watched' }),
    h('div', { class: 'toggle-row' }, h('div', {},
      h('b', { text: 'Recording rule' }),
      h('span', { text: 'A page is saved only after ~8 seconds on the same URL. Login and account pages are skipped.' })
    )),
    h('div', { class: 'toggle-row' },
      h('div', {}, h('b', { text: 'Clear watched history' }), h('span', { text: 'Remove every saved page.' })),
      h('button', { class: 'btn-sm danger', text: 'Clear', onclick: async () => {
        if (!confirm('Clear watched history?')) return;
        const res = await api.clearWatched();
        if (res.ok) { state.watched = res.watched; toast('Watched cleared'); }
      }})
    ),

    h('div', { class: 'settings-section', text: 'Data' }),
    h('div', { class: 'toggle-row' },
      h('div', {}, h('b', { text: 'Clear all site sessions' }), h('span', { text: 'Cookies and storage for every site (one by one from Edit is safer).' })),
      h('button', { class: 'btn-sm', text: 'Info', onclick: () => toast('Open a site → Edit → Clear site data') })
    ),

    h('div', { class: 'settings-section', text: 'Shortcuts' }),
    h('div', { class: 'toggle-row' }, h('div', {},
      h('b', { text: 'Keyboard' }),
      h('span', { text: '←/→ cambia integrazione in evidenza · Invio aprila · / cerca · Ctrl/Cmd + T aggiungi · W chiudi scheda · H home · R ricarica · , impostazioni · +/− zoom' })
    )),

    h('div', { class: 'settings-section', text: 'About' }),
    h('div', { class: 'toggle-row' }, h('div', {},
      h('b', { text: 'BlackBone Stream' }),
      h('span', { text: 'Protected browsing hub. English UI. Informational use only — you are responsible for the sites you add.' })
    )),

    h('div', { class: 'notice' }, h('b', { text: 'Disclaimer. ' }), 'BlackBone Stream does not host or endorse content and does not encourage piracy. Use at your own risk.'),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', text: 'Done', onclick: () => { closeModal(); render(); } }))
  ));
}

function openWelcome() {
  const m = h('div', { class: 'modal' },
    h('h3', { text: 'Welcome to BlackBone Stream' }),
    h('p', { class: 'sub', text: 'A protected window for the websites you choose.' }),
    h('div', { class: 'notice', style: 'margin-top:0' },
      h('b', { text: 'Please read. ' }),
      'This app is for informational purposes only. It does not host, provide or endorse any content and does not encourage piracy. You decide which sites to add and you are solely responsible for them and for complying with the copyright laws where you live. Use of this app is entirely at your own risk.'
    ),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', text: 'I understand and accept', onclick: async () => {
      state.settings = await api.setSettings({ accepted: true });
      closeModal();
    } }))
  );
  showModal(m, { dismissable: false });
  document.getElementById('overlay').dataset.locked = '1';
}

/* ---------- Boot ---------- */

api.onNav((s) => { state.nav[s.id] = s; if (s.id === state.activeId) renderBar(); });
api.onGuard((g) => {
  state.counts[g.id] = g.count;
  if (g.id === state.activeId) { state.guard = g; renderBar(); }
});
api.onSites((list) => { state.sites = list; render(); });
api.onWatched((list) => { state.watched = list || []; if (!state.activeId) renderHome(); });
addEventListener('resize', () => { notifyRailWidth(); positionTabInd(); });

function hideSplash() {
  const el = document.getElementById('splash');
  if (!el || el.classList.contains('fade-out')) return;
  el.classList.add('fade-out');
  setTimeout(() => el.remove(), 600);
}

(async function init() {
  const d = await api.init();
  state.sites = d.sites;
  state.settings = d.settings;
  state.watched = d.watched || [];
  render();
  // Keep splash visible long enough for the bar animation to play
  const minSplash = 1800;
  const started = performance.now();
  const finish = () => {
    const left = Math.max(0, minSplash - (performance.now() - started));
    setTimeout(() => {
      hideSplash();
      if (!state.settings.accepted) openWelcome();
    }, left);
  };
  finish();
})();
