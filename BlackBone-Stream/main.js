const { app, BrowserWindow, WebContentsView, ipcMain, session, net, Menu, screen } = require('electron');
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');

// Layout constants (must match styles.css): top nav 64px + toolbar 48px
const TOP = 56 + 44; // nav + toolbar
let railOffset = 296; // left offset of nav/bar/view, right of the fixed BlackBone rail (renderer-synced)

// Small built-in list of common ad / tracking hosts (sub-resources only)
const AD_HOSTS = [
  'doubleclick.net', 'googlesyndication.com', 'googleadservices.com', 'adservice.google.com',
  'google-analytics.com', 'googletagmanager.com', 'adnxs.com', 'taboola.com', 'outbrain.com',
  'popads.net', 'popcash.net', 'propellerads.com', 'exoclick.com', 'juicyads.com',
  'adsterra.com', 'adcash.com', 'clickadu.com', 'hilltopads.net', 'trafficjunky.net',
  'mgid.com', 'revcontent.com', 'onclickads.net', 'ad-maven.com', 'yllix.com'
];

let win = null;
const views = new Map();      // siteId -> WebContentsView
const guestFs = new Set();    // siteIds whose page requested HTML fullscreen
let fsBarVisible = false;     // BlackBone bar overlay shown over fullscreen video
let fsBarPinned = false;      // bar-search focused in shell: keep the bar revealed
let fsBarTimer = null;
let fsBarLastTop = 0;
const counts = new Map();     // siteId -> blocked count
let activeId = null;
let attached = null;

let data = {
  settings: { accepted: false, blockAds: true, blockDownloads: true, showStatus: true, confirmClose: true, restoreTabs: false, zoomFactor: 1.0, pins: {}, showStats: true, showFeatures: true, compactHome: false, blackboneUI: true },
  sites: [],
  watched: []
};

const dataFile = () => path.join(app.getPath('userData'), 'blackbone-stream.json');

function load() {
  try {
    const d = JSON.parse(fs.readFileSync(dataFile(), 'utf8'));
    data.settings = {
      accepted: false, blockAds: true, blockDownloads: true,
      showStatus: true, confirmClose: true, restoreTabs: false, zoomFactor: 1.0,
      pins: {}, showStats: true, showFeatures: true, compactHome: false, blackboneUI: true,
      ...data.settings, ...(d.settings || {})
    };
    if (!data.settings.pins || typeof data.settings.pins !== 'object') data.settings.pins = {};
    data.sites = Array.isArray(d.sites) ? d.sites : [];
    data.watched = Array.isArray(d.watched) ? d.watched.slice(0, 100) : [];
  } catch { /* first run */ }
}

function save() {
  try {
    fs.mkdirSync(path.dirname(dataFile()), { recursive: true });
    fs.writeFileSync(dataFile(), JSON.stringify(data, null, 2));
  } catch { /* ignore */ }
}

const send = (ch, payload) => {
  if (win && !win.isDestroyed()) win.webContents.send(ch, payload);
};

/* ---------- URL helpers ---------- */

const SITE_CATEGORIES = ['Anime', 'Film & TV', 'Streaming', 'Musica', 'Sport', 'Altri'];
const cleanCategory = (c) => (SITE_CATEGORIES.includes(c) ? c : 'Altri');

/* Integration paths: relative paths or http(s) URLs only (same-host enforced at navigation time). */
function cleanPath(p) {
  const s = String(p || '').trim().slice(0, 300);
  if (!s) return '';
  if (s.startsWith('/')) return s;
  try {
    const u = new URL(s);
    return (u.protocol === 'http:' || u.protocol === 'https:') ? s : '';
  } catch { return ''; }
}
const cleanSearchPath = (p) => cleanPath(p);
function cleanSections(list) {
  if (!Array.isArray(list)) return [];
  const out = [];
  for (const it of list.slice(0, 8)) {
    const label = String((it && it.label) || '').trim().slice(0, 24);
    const path = cleanPath(it && it.path);
    if (label && path) out.push({ label, path });
  }
  return out;
}

function normalizeUrl(input) {
  let s = String(input || '').trim();
  if (!s) throw new Error('Enter a web address.');
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = 'https://' + s;
  let u;
  try { u = new URL(s); } catch { throw new Error('That address does not look valid.'); }
  if (!['http:', 'https:'].includes(u.protocol)) throw new Error('Only http and https addresses are allowed.');
  if (!u.hostname.includes('.') && u.hostname !== 'localhost') throw new Error('That address does not look valid.');
  return u.toString();
}

const baseHost = (url) => new URL(url).hostname.toLowerCase().replace(/^www\./, '');

function sameSite(siteUrl, target) {
  try {
    const t = new URL(target);
    if (!['http:', 'https:'].includes(t.protocol)) return false;
    const h = t.hostname.toLowerCase().replace(/^www\./, '');
    const b = baseHost(siteUrl);
    return h === b || h.endsWith('.' + b);
  } catch { return false; }
}

async function fetchIcon(iconUrl) {
  try {
    const r = await net.fetch(iconUrl, { signal: AbortSignal.timeout(6000) });
    if (!r.ok) return null;
    const type = (r.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
    if (type && !/image|icon|octet-stream/.test(type)) return null;
    const buf = Buffer.from(await r.arrayBuffer());
    if (!buf.length || buf.length > 400000) return null;
    const mime = type.startsWith('image/') ? type : 'image/x-icon';
    return `data:${mime};base64,${buf.toString('base64')}`;
  } catch { return null; }
}

const defaultIcon = (url) => fetchIcon(new URL(url).origin + '/favicon.ico');

/* ---------- Site views ---------- */

function bump(id) {
  counts.set(id, (counts.get(id) || 0) + 1);
  return counts.get(id);
}

function guardEvent(id, kind, url) {
  send('guard:event', { id, kind, url, count: bump(id) });
}

function sendNav(id) {
  const v = views.get(id);
  if (!v || v.webContents.isDestroyed()) return;
  const wc = v.webContents;
  send('nav:state', {
    id,
    url: wc.getURL(),
    title: wc.getTitle(),
    canBack: wc.navigationHistory.canGoBack(),
    canFwd: wc.navigationHistory.canGoForward(),
    loading: wc.isLoading()
  });
}

const watchedTimers = new Map();
const watchedLast = new Map(); // siteId -> {url, title, since}
function isNoiseUrl(url) {
  try {
    const u = new URL(url);
    const path = (u.pathname || '').toLowerCase();
    const host = u.hostname.toLowerCase();
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return true;
    if (path === '/' || path === '') return true; // bare home often not "watched content"
    const noise = [
      'login', 'signin', 'sign-in', 'signup', 'sign-up', 'register', 'auth', 'oauth',
      'account', 'accounts', 'session', 'cookie', 'consent', 'privacy', 'terms',
      'captcha', 'challenge', 'verify', 'password', 'forgot', 'checkout', 'billing'
    ];
    if (noise.some((n) => path.includes(n) || host.startsWith(n + '.'))) return true;
    return false;
  } catch { return true; }
}
function recordWatched(siteId, url, title) {
  try {
    if (!url || url === 'about:blank') return;
    if (isNoiseUrl(url)) return;
    const site = data.sites.find((s) => s.id === siteId);
    if (!site) return;
    let host = '';
    try { host = new URL(url).hostname.replace(/^www\./, ''); } catch { return; }
    const cleanTitle = String(title || '').trim();
    if (!cleanTitle || cleanTitle.toLowerCase() === host || cleanTitle.length < 3) return;

    const prev = watchedLast.get(siteId);
    const now = Date.now();
    if (!prev || prev.url !== url) {
      watchedLast.set(siteId, { url, title: cleanTitle, since: now });
      clearTimeout(watchedTimers.get(siteId));
      // only save if user stays ~8s on the same page
      watchedTimers.set(siteId, setTimeout(() => {
        const cur = watchedLast.get(siteId);
        if (!cur || cur.url !== url) return;
        const entry = {
          id: crypto.randomUUID(),
          siteId,
          siteName: site.name,
          siteIcon: site.icon || null,
          url: String(url).slice(0, 2000),
          title: String(cur.title || cleanTitle).slice(0, 200),
          host,
          at: Date.now()
        };
        const top = data.watched[0];
        if (top && top.siteId === siteId && top.url === entry.url) {
          top.title = entry.title;
          top.at = entry.at;
        } else {
          data.watched.unshift(entry);
          data.watched = data.watched.slice(0, 80);
        }
        save();
        send('watched:changed', data.watched);
      }, 8000));
      return;
    }
    // same url: update title if richer
    if (cleanTitle.length > (prev.title || '').length) {
      prev.title = cleanTitle;
      watchedLast.set(siteId, prev);
    }
  } catch { /* ignore */ }
}


/* ---------- BlackBone UI injected into the page (replaces the site's own chrome) ---------- */

const bbCssKeys = new Map(); // siteId -> inserted CSS key for the current page

const BB_UI_CSS = `
html.bb-ui-on body > header,
html.bb-ui-on body > nav,
html.bb-ui-on [role="banner"],
html.bb-ui-on #header,
html.bb-ui-on .site-header,
html.bb-ui-on .main-header,
html.bb-ui-on #site-header,
html.bb-ui-on .top-header,
html.bb-ui-on [class*="navbar" i],
html.bb-ui-on [class*="topbar" i],
html.bb-ui-on [class*="top-bar" i],
html.bb-ui-on [id*="navbar" i],
html.bb-ui-on [id*="topbar" i]:not(#bb-topbar),
html.bb-ui-on body > div:first-of-type > header { display: none !important; }
html.bb-ui-on #bb-ui, html.bb-ui-on #bb-topbar { display: flex !important; }
html.bb-ui-off #bb-ui, html.bb-ui-off #bb-topbar { display: none !important; }
#bb-ui { position: fixed; box-sizing: border-box; left: 12px; top: 12px; bottom: 12px; width: 254px; z-index: 2147483647; background: linear-gradient(180deg, rgba(22,22,28,.97), rgba(13,13,17,.97)); border: 1px solid rgba(255,255,255,.15); border-radius: 20px; box-shadow: 0 24px 60px rgba(0,0,0,.55); color: #f2f3f8; font-family: "Segoe UI", system-ui, sans-serif; padding: 18px 16px; display: flex; flex-direction: column; gap: 12px; overflow: hidden; }
#bb-ui .bb-brand { display: flex; align-items: center; gap: 10px; padding-bottom: 12px; border-bottom: 1px solid rgba(255,255,255,.12); }
#bb-ui .bb-tile { width: 38px; height: 38px; border-radius: 12px; display: grid; place-items: center; font-weight: 800; font-size: 17px; color: #fff; border: 1px solid rgba(255,255,255,.18); flex: none; }
#bb-ui .bb-brand b { display: block; letter-spacing: .24em; font-size: 13px; }
#bb-ui .bb-brand small { display: block; letter-spacing: .34em; font-size: 8.5px; color: #8b8b98; margin-top: 2px; }
#bb-ui .bb-search { display: flex; gap: 8px; }
#bb-ui .bb-search input { flex: 1; min-width: 0; height: 38px; border-radius: 11px; border: 1px solid rgba(255,255,255,.16); background: rgba(255,255,255,.06); color: #fff; padding: 0 12px; outline: none; font: inherit; font-size: 13.5px; }
#bb-ui .bb-search button { height: 38px; padding: 0 14px; border-radius: 11px; border: 0; background: #fff; color: #111; font-weight: 700; cursor: pointer; flex: none; }
#bb-ui .bb-label { font-size: 9px; letter-spacing: .24em; color: #8b8b98; font-weight: 800; margin-top: 2px; }
#bb-ui .bb-links { display: flex; flex-direction: column; gap: 6px; overflow-y: auto; }
#bb-ui .bb-links a, #bb-ui .bb-links button { padding: 10px 12px; border-radius: 12px; background: rgba(255,255,255,.05); border: 1px solid rgba(255,255,255,.08); color: #e8eaf2; text-decoration: none; font-weight: 600; font-size: 13.5px; font-family: inherit; text-align: left; cursor: pointer; width: 100%; box-sizing: border-box; }
#bb-ui .bb-links a:hover, #bb-ui .bb-links button:hover { background: rgba(255,255,255,.12); border-color: rgba(255,255,255,.2); }
#bb-topbar { position: fixed; box-sizing: border-box; left: 278px; right: 12px; top: 12px; height: 52px; z-index: 2147483646; background: linear-gradient(180deg, rgba(22,22,28,.97), rgba(13,13,17,.97)); border: 1px solid rgba(255,255,255,.15); border-radius: 16px; box-shadow: 0 18px 44px rgba(0,0,0,.5); color: #f2f3f8; font-family: "Segoe UI", system-ui, sans-serif; display: flex; align-items: center; gap: 10px; padding: 0 12px; }
#bb-topbar .bb-tb-title { display: flex; flex-direction: column; min-width: 0; flex: none; }
#bb-topbar .bb-tb-title b { font-size: 13.5px; letter-spacing: .04em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 180px; }
#bb-topbar .bb-tb-title small { font-size: 10px; letter-spacing: .18em; color: #8b8b98; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 180px; }
#bb-topbar .bb-search { display: flex; gap: 8px; flex: 1; min-width: 0; }
#bb-topbar .bb-search input { flex: 1; min-width: 0; height: 36px; border-radius: 10px; border: 1px solid rgba(255,255,255,.16); background: rgba(255,255,255,.06); color: #fff; padding: 0 12px; outline: none; font: inherit; font-size: 13.5px; }
#bb-topbar .bb-search button { height: 36px; padding: 0 14px; border-radius: 10px; border: 0; background: #fff; color: #111; font-weight: 700; cursor: pointer; flex: none; }
#bb-topbar .bb-tbtn { height: 36px; min-width: 36px; padding: 0 10px; border-radius: 10px; background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.16); color: #e8eaf2; cursor: pointer; font: inherit; font-size: 13px; font-weight: 600; flex: none; }
#bb-topbar .bb-tbtn:hover { background: rgba(255,255,255,.14); }
#bb-topbar .bb-tsep { width: 1px; height: 26px; background: rgba(255,255,255,.14); flex: none; }
@media (max-width: 760px) { #bb-topbar { left: 12px; } }
html.bb-ui-on { --bb-acc: hsl(48 80% 62%); }
html.bb-ui-on body { background: radial-gradient(1200px 600px at 80% -10%, rgba(255,255,255,.06), transparent), #0b0d14 !important; color: #e8eaf2; }
html.bb-ui-on [data-bb-section] { font-weight: 800 !important; text-transform: uppercase; letter-spacing: .1em; font-size: 1.3em !important; color: #ffffff !important; background: linear-gradient(90deg, color-mix(in srgb, var(--bb-acc, #fff) 26%, transparent), transparent 72%) !important; border-left: 6px solid var(--bb-acc, #fff) !important; border-radius: 12px !important; padding: 12px 16px !important; margin-top: 34px !important; margin-bottom: 16px !important; }
html.bb-ui-on h1[data-bb-section] { font-size: 2.1em !important; text-transform: none; letter-spacing: .01em; }
html.bb-ui-on main p, html.bb-ui-on article p, html.bb-ui-on [role="main"] p { color: #c9cdd8; }
html.bb-ui-on [data-bb-grid] > a, html.bb-ui-on [data-bb-grid] a[data-bb-card] { display: block !important; background: #151823 !important; border: 1px solid rgba(255,255,255,.16) !important; border-radius: 16px !important; padding: 10px !important; overflow: hidden; transition: transform .15s ease, border-color .15s ease, box-shadow .15s ease; color: #e8eaf2 !important; text-decoration: none !important; }
html.bb-ui-on [data-bb-grid] a[data-bb-card]:hover { transform: translateY(-3px); border-color: var(--bb-acc, #fff) !important; box-shadow: 0 14px 34px rgba(0,0,0,.45); }
html.bb-ui-on [data-bb-grid] a[data-bb-card] img { border-radius: 12px 12px 0 0 !important; }
html.bb-ui-on [data-bb-episodes] a { display: flex !important; align-items: center; gap: 10px; padding: 11px 14px !important; margin: 6px 0 !important; background: rgba(255,255,255,.05) !important; border: 1px solid rgba(255,255,255,.14) !important; border-left: 4px solid var(--bb-acc, #fff) !important; border-radius: 12px !important; color: #f2f3f8 !important; text-decoration: none !important; font-weight: 600; }
html.bb-ui-on [data-bb-episodes] a:hover { border-color: var(--bb-acc, #fff) !important; background: rgba(255,255,255,.1) !important; }
html.bb-ui-on [data-bb-episodes] button { display: inline-flex !important; align-items: center; justify-content: center; min-width: 44px; padding: 10px 12px !important; margin: 4px !important; background: rgba(255,255,255,.05) !important; border: 1px solid rgba(255,255,255,.14) !important; border-left: 4px solid var(--bb-acc, #fff) !important; border-radius: 12px !important; color: #f2f3f8 !important; font-weight: 700; cursor: pointer; font-family: inherit; }
html.bb-ui-on [data-bb-episodes] button:hover { border-color: var(--bb-acc, #fff) !important; background: rgba(255,255,255,.1) !important; }
html.bb-ui-on img[data-bb-poster] { border-radius: 18px !important; border: 1px solid rgba(255,255,255,.18) !important; box-shadow: 0 18px 44px rgba(0,0,0,.5) !important; }
html.bb-ui-on #app, html.bb-ui-on #__nuxt, html.bb-ui-on #root, html.bb-ui-on main, html.bb-ui-on article, html.bb-ui-on [role="main"] { background-color: transparent !important; }
html.bb-ui-on [data-bb-grid] a[data-bb-card] h1, html.bb-ui-on [data-bb-grid] a[data-bb-card] h2, html.bb-ui-on [data-bb-grid] a[data-bb-card] h3, html.bb-ui-on [data-bb-grid] a[data-bb-card] h4, html.bb-ui-on [data-bb-grid] a[data-bb-card] span, html.bb-ui-on [data-bb-grid] a[data-bb-card] div { color: #f2f3f8 !important; font-weight: 700; }
html.bb-ui-on [data-bb-grid] a[data-bb-card] img { width: 100% !important; height: auto !important; }
html.bb-ui-on [data-bb-act] { background: var(--bb-acc, #fff) !important; color: #111 !important; border: 0 !important; border-radius: 12px !important; padding: 10px 18px !important; font-weight: 700 !important; text-decoration: none !important; display: inline-flex !important; align-items: center; gap: 8px; cursor: pointer; }
html.bb-ui-on main a:not([data-bb-card]):not([data-bb-act]), html.bb-ui-on [role="main"] a:not([data-bb-card]):not([data-bb-act]) { color: color-mix(in srgb, var(--bb-acc, #fff) 55%, white); }
`;

function bbHue(name) {
  let h = 0;
  const s = String(name || '?');
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h % 360;
}

function resolveForSite(site, p) {
  try {
    const u = new URL(p, site.url);
    return new URL(site.url).hostname === u.hostname ? u.href : null;
  } catch { return null; }
}

function bbOverlayConfig(site) {
  let searchTemplate = null;
  if (site.searchPath) {
    try {
      const u = new URL(site.searchPath, site.url);
      if (new URL(site.url).hostname === u.hostname) searchTemplate = u.href;
    } catch { /* ignore */ }
  }
  const sections = [];
  for (const sec of cleanSections(site.sections)) {
    const href = resolveForSite(site, sec.path);
    if (href) sections.push({ label: sec.label, href });
  }
  return {
    name: site.name,
    letter: (site.name || 'B').trim().charAt(0).toUpperCase(),
    hue: bbHue(site.name),
    homeUrl: site.url,
    host: (() => { try { return new URL(site.url).hostname; } catch { return ''; } })(),
    searchTemplate,
    sections
  };
}

/* Runs inside the guest page. Self-contained: serialized with toString(). */
function bbOverlayMain(cfg) {
  try {
    var doc = document;
    function isOff() { return doc.documentElement.classList.contains('bb-ui-off'); }
    function restoreChrome() {
      var hidden = doc.querySelectorAll('[data-bb-hidden="1"]');
      hidden.forEach(function (el) {
        var prev = el.getAttribute('data-bb-prev-display');
        if (prev) el.style.setProperty('display', prev);
        else el.style.removeProperty('display');
        el.removeAttribute('data-bb-hidden');
        el.removeAttribute('data-bb-prev-display');
      });
      doc.querySelectorAll('[data-bb-act], [data-bb-episodes] button').forEach(function (el) {
        el.style.removeProperty('background-color');
        el.style.removeProperty('border-color');
        el.style.removeProperty('border-radius');
        el.style.removeProperty('color');
        el.style.removeProperty('z-index');
        el.style.removeProperty('pointer-events');
      });
      doc.querySelectorAll('[data-bb-pe]').forEach(function (el) {
        var prevPe = el.getAttribute('data-bb-pe');
        if (prevPe) el.style.setProperty('pointer-events', prevPe);
        else el.style.removeProperty('pointer-events');
        el.removeAttribute('data-bb-pe');
      });
      if (doc.body) {
        doc.body.style.removeProperty('padding-left');
        doc.body.style.removeProperty('padding-top');
      }
      doc.querySelectorAll('[data-bb-mainpt]').forEach(function (el) {
        var prev = el.getAttribute('data-bb-mainpt');
        if (prev) el.style.setProperty('padding-top', prev);
        else el.style.removeProperty('padding-top');
        el.removeAttribute('data-bb-mainpt');
      });
      doc.documentElement.style.removeProperty('--bb-acc');
    }
    function hideOne(el) {
      el.setAttribute('data-bb-prev-display', el.style.display || '');
      el.setAttribute('data-bb-hidden', '1');
      el.style.setProperty('display', 'none', 'important');
    }
    function isProtected(el) {
      if (!el || !el.tagName) return false;
      var t = el.tagName.toLowerCase();
      if (t === 'iframe' || t === 'embed' || t === 'object' || t === 'video') return true;
      try {
        if (el.querySelector && el.querySelector('iframe, video, embed, object')) return true;
      } catch (e) { /* ignore */ }
      var fs = doc.fullscreenElement;
      if (fs) {
        if (el === fs) return true;
        if (fs.contains && fs.contains(el)) return true;
        if (el.contains && el.contains(fs)) return true;
      }
      if (el.closest && el.closest('iframe, video')) return true;
      return false;
    }
    function restoreProtectedPe() {
      doc.querySelectorAll('[data-bb-pe]').forEach(function (el) {
        if (!isProtected(el)) return;
        var prevPe = el.getAttribute('data-bb-pe');
        if (prevPe) el.style.setProperty('pointer-events', prevPe);
        else el.style.removeProperty('pointer-events');
        el.removeAttribute('data-bb-pe');
      });
    }
    function hideSiteChrome() {
      if (!doc.body) return;
      restoreProtectedPe();
      if (doc.fullscreenElement) return;
      var vw = doc.documentElement.clientWidth || 0;
      var vh = doc.documentElement.clientHeight || 0;
      var content = doc.querySelector('main, article, [role="main"]');
      var sels = 'header, nav, footer, aside, [role="banner"], [role="navigation"], [role="contentinfo"], [class*="header" i], [class*="navbar" i], [class*="topbar" i], [class*="top-bar" i], [class*="sidebar" i], [class*="site-footer" i], [class*="cookie" i], [class*="banner" i], [id*="header" i], [id*="navbar" i], [id*="topbar" i], [id*="sidebar" i], [id*="cookie" i], [id*="banner" i]';
      var cand;
      try { cand = doc.querySelectorAll(sels); } catch (e) { cand = doc.querySelectorAll('header, nav, footer, aside, [role="banner"]'); }
      cand.forEach(function (el) {
        if (el.id === 'bb-ui' || el.id === 'bb-topbar') return;
        if (el.closest && (el.closest('#bb-ui') || el.closest('#bb-topbar'))) return;
        if (el.querySelector && (el.querySelector('#bb-ui') || el.querySelector('#bb-topbar'))) return;
        if (el.hasAttribute('data-bb-hidden')) return;
        if (isProtected(el)) return;
        var r;
        try { r = el.getBoundingClientRect(); } catch (e) { return; }
        if (!r || r.width === 0 || r.height === 0) return;
        var cs;
        try { cs = getComputedStyle(el); } catch (e) { return; }
        if (cs.display === 'none') return;
        var tag = (el.tagName || '').toLowerCase();
        var role = el.getAttribute ? (el.getAttribute('role') || '') : '';
        var chromeTag = tag === 'header' || tag === 'nav' || tag === 'footer' || tag === 'aside' || role === 'banner' || role === 'navigation' || role === 'contentinfo';
        var isFixed = cs.position === 'fixed' || cs.position === 'sticky';
        var inContent = !!(el.closest && el.closest('main, article, [role="main"]'));
        if (inContent) {
          if (isFixed && chromeTag && r.top < 160 && r.bottom > 0) hideOne(el);
          return;
        }
        if (content && el.contains && el.contains(content)) return;
        if (chromeTag) {
          if (r.height > vh * 0.95 && r.width > vw * 0.6) return;
          hideOne(el);
          return;
        }
        var tallNarrow = vh && r.height > vh * 0.6 && vw && r.width <= vw * 0.45;
        var shortWide = vh && r.height <= vh * 0.6;
        if (tallNarrow || shortWide) hideOne(el);
      });
      var fixed = doc.querySelectorAll('div, section, span');
      fixed.forEach(function (el) {
        if (el.id === 'bb-ui' || el.id === 'bb-topbar') return;
        if (el.closest && (el.closest('#bb-ui') || el.closest('#bb-topbar'))) return;
        if (el.querySelector && (el.querySelector('#bb-ui') || el.querySelector('#bb-topbar'))) return;
        if (el.hasAttribute('data-bb-hidden')) return;
        if (el.closest && el.closest('main, article, [role="main"]')) return;
        if (content && el.contains && el.contains(content)) return;
        var cs;
        try { cs = getComputedStyle(el); } catch (e) { return; }
        if (cs.position !== 'fixed' && cs.position !== 'sticky') return;
        var r;
        try { r = el.getBoundingClientRect(); } catch (e) { return; }
        if (!r || r.width === 0 || r.height === 0) return;
        if (vh && r.height > vh * 0.5) return;
        if (vw && r.width > vw * 0.9 && r.height > vh * 0.35) return;
        if (isProtected(el)) return;
        hideOne(el);
      });
    }
    function contentRoot() {
      return doc.querySelector('main, article, [role="main"]') || doc.body;
    }
    function sectionHeadings() {
      var root = contentRoot();
      if (!root) return [];
      var hs = root.querySelectorAll('h1, h2, h3');
      var out = [];
      var seen = {};
      hs.forEach(function (h) {
        if (h.closest && (h.closest('#bb-ui') || h.closest('#bb-topbar') || h.closest('a'))) return;
        var t = (h.textContent || '').trim().replace(/\s+/g, ' ');
        if (t.length < 3 || t.length > 48) return;
        var k = t.toLowerCase();
        if (seen[k]) return;
        seen[k] = 1;
        h.setAttribute('data-bb-section', '1');
        out.push({ el: h, text: t });
      });
      return out.slice(0, 8);
    }
    function markPoster() {
      var root = contentRoot();
      if (!root) return;
      var best = null;
      var bestArea = 0;
      var bestAny = null;
      var bestAnyArea = 0;
      root.querySelectorAll('img').forEach(function (im) {
        if (im.closest && (im.closest('#bb-ui') || im.closest('#bb-topbar'))) return;
        var r;
        try { r = im.getBoundingClientRect(); } catch (e) { return; }
        var area = r.width * r.height;
        if (area > bestAnyArea && r.width >= 180 && r.height >= 120) { bestAnyArea = area; bestAny = im; }
        var portrait = r.width >= 120 && r.height >= 160 && r.height > 0 && r.width / r.height > 0.45 && r.width / r.height < 0.95;
        if (portrait && area > bestArea) { bestArea = area; best = im; }
      });
      var pick = best || bestAny;
      if (pick) pick.setAttribute('data-bb-poster', '1');
    }
    function markGrids() {
      var root = contentRoot();
      if (!root) return;
      var groups = new Map();
      root.querySelectorAll('a img').forEach(function (img) {
        var a = img.closest('a');
        if (!a || (a.closest && a.closest('#bb-ui'))) return;
        a.setAttribute('data-bb-card', '1');
        [a.parentElement, a.parentElement && a.parentElement.parentElement].forEach(function (c) {
          if (!c || c === root || c === doc.body || c === doc.documentElement) return;
          if (!groups.has(c)) groups.set(c, new Set());
          groups.get(c).add(a);
        });
      });
      groups.forEach(function (set, c) {
        if (set.size >= 4 && set.size <= 80) c.setAttribute('data-bb-grid', '1');
      });
    }
    function markEpisodes() {
      var root = contentRoot();
      if (!root) return;
      root.querySelectorAll('h1, h2, h3, h4').forEach(function (h) {
        if (!/episod/i.test(h.textContent || '')) return;
        var sib = h.nextElementSibling;
        if (sib && sib.querySelectorAll('a').length >= 3) sib.setAttribute('data-bb-episodes', '1');
        var box = h.parentElement;
        for (var i = 0; i < 4 && box && box !== root && box !== doc.body; i++) {
          if (box.querySelectorAll('a').length >= 3) { box.setAttribute('data-bb-episodes', '1'); break; }
          box = box.parentElement;
        }
      });
      var byParent = new Map();
      root.querySelectorAll('a').forEach(function (a) {
        var t = (a.getAttribute('href') || '') + ' ' + (a.textContent || '');
        if (!/episod|episode|ep[.\s-]?\d+/i.test(t) || !a.parentElement) return;
        if (!byParent.has(a.parentElement)) byParent.set(a.parentElement, new Set());
        byParent.get(a.parentElement).add(a);
      });
      byParent.forEach(function (set, p) {
        if (set.size >= 3 && p !== root && p !== doc.body) p.setAttribute('data-bb-episodes', '1');
      });
      var byBtnParent = new Map();
      root.querySelectorAll('button').forEach(function (b) {
        var t = (b.textContent || '').trim();
        if (!/^\d{1,4}$/.test(t)) return;
        [b.parentElement, b.parentElement && b.parentElement.parentElement].forEach(function (p) {
          if (!p || p === root || p === doc.body) return;
          if (!byBtnParent.has(p)) byBtnParent.set(p, new Set());
          byBtnParent.get(p).add(b);
        });
      });
      byBtnParent.forEach(function (set, p) {
        if (set.size >= 3) {
          p.setAttribute('data-bb-episodes', '1');
          set.forEach(function (b) { accentEl(b); });
        }
      });
    }
    function accentEl(el) {
      try {
        el.style.setProperty('background-color', 'var(--bb-acc)', 'important');
        el.style.setProperty('border-color', 'var(--bb-acc)', 'important');
        el.style.setProperty('border-radius', '12px', 'important');
        el.style.setProperty('color', '#fff', 'important');
        el.style.setProperty('z-index', '10', 'important');
        el.style.setProperty('pointer-events', 'auto', 'important');
      } catch (e) { /* ignore */ }
    }
    function unblockActs() {
      doc.querySelectorAll('[data-bb-act]').forEach(function (el) {
        var r;
        try { r = el.getBoundingClientRect(); } catch (e) { return; }
        if (!r.width || !r.height) return;
        var cx = r.left + r.width / 2;
        var cy = r.top + r.height / 2;
        if (cx < 0 || cy < 0 || cx > window.innerWidth || cy > window.innerHeight) return;
        var stack;
        try { stack = doc.elementsFromPoint(cx, cy); } catch (e) { return; }
        for (var i = 0; i < stack.length; i++) {
          var top = stack[i];
          if (top === el) break;
          if (el.contains && el.contains(top)) continue;
          if (isProtected(top)) continue;
          top.setAttribute('data-bb-pe', top.style.pointerEvents || '');
          top.style.setProperty('pointer-events', 'none', 'important');
        }
      });
    }
    function markActions() {
      var root = contentRoot();
      if (!root) return;
      root.querySelectorAll('a, button').forEach(function (el) {
        if (el.closest && (el.closest('#bb-ui') || el.closest('#bb-topbar'))) return;
        var t = (el.textContent || '').trim();
        var cls = '';
        try { cls = String(el.className && el.className.baseVal === undefined ? el.className : ''); } catch (e) { /* ignore */ }
        if ((t.length >= 3 && t.length <= 40 && /^(guarda|watch|play|trailer|streaming|vedi|aggiungi|successivo|precedente|espandi|leggi tutto)/i.test(t)) || /\b(btn|button|cta)\b/i.test(cls)) {
          el.setAttribute('data-bb-act', '1');
          accentEl(el);
        }
      });
    }
    function fixMainPadding() {
      var root = contentRoot();
      if (!root || root === doc.body || root === doc.documentElement) return;
      if (root.hasAttribute('data-bb-mainpt')) return;
      var pt = 0;
      try { pt = parseFloat(getComputedStyle(root).paddingTop) || 0; } catch (e) { /* ignore */ }
      if (pt >= 40) {
        root.setAttribute('data-bb-mainpt', root.style.paddingTop || '');
        root.style.setProperty('padding-top', '0px', 'important');
      }
    }
    function themeContent() {
      try {
        restoreProtectedPe();
        if (doc.fullscreenElement) return;
        sectionHeadings();
        fixMainPadding();
        markPoster();
        markGrids();
        markEpisodes();
        markActions();
        unblockActs();
      } catch (e) { /* ignore */ }
    }
    function ensureRoot(root) {
      if (!root) root = doc.getElementById('bb-ui');
      if (root && doc.body && !doc.body.contains(root)) doc.body.appendChild(root);
      var bar = doc.getElementById('bb-topbar');
      if (bar && doc.body && !doc.body.contains(bar)) doc.body.appendChild(bar);
      return root;
    }
    function applyOn(root) {
      doc.documentElement.classList.add('bb-ui-on');
      doc.documentElement.classList.remove('bb-ui-off');
      doc.documentElement.style.setProperty('--bb-acc', 'hsl(' + cfg.hue + ' 80% 60%)');
      hideSiteChrome();
      themeContent();
    }
    function applyOff() {
      doc.documentElement.classList.add('bb-ui-off');
      doc.documentElement.classList.remove('bb-ui-on');
      restoreChrome();
    }
    function installObserver(root) {
      if (window.__bbUiObserver) { try { window.__bbUiObserver.disconnect(); } catch (e) { /* ignore */ } }
      if (!window.MutationObserver || !doc.body) return;
      var t = null;
      var obs = new window.MutationObserver(function () {
        if (t) clearTimeout(t);
        t = setTimeout(function () {
          if (isOff()) return;
          hideSiteChrome();
          themeContent();
        }, 250);
      });
      try { obs.observe(doc.body, { childList: true, subtree: true }); window.__bbUiObserver = obs; } catch (e) { /* ignore */ }
    }
    window.__bbUiSetOff = applyOff;
    window.__bbUiSetOn = applyOn;
    window.__bbUiHideChrome = hideSiteChrome;
    window.__bbUiRestoreChrome = restoreChrome;
    ['bb-ui', 'bb-topbar'].forEach(function (id) { var old = doc.getElementById(id); if (old) old.remove(); });
    if (doc.body) { doc.body.style.removeProperty('padding-left'); doc.body.style.removeProperty('padding-top'); }
    applyOn(null);
    installObserver(null);
    if (!window.__bbFsHook) {
      window.__bbFsHook = 1;
      doc.addEventListener('fullscreenchange', function () {
        if (!doc.fullscreenElement && !isOff()) {
          setTimeout(function () { hideSiteChrome(); themeContent(); }, 120);
        }
      });
    }
  } catch (e) { /* ignore */ }
}

function bbLog(siteId, msg) {
  try {
    fs.appendFileSync(path.join(app.getPath('userData'), 'bb-ui.log'), new Date().toISOString() + ' [' + siteId + '] ' + msg + '\n');
  } catch { /* ignore */ }
}

async function injectBlackBoneUI(site, _retry) {
  if (!site || data.settings.blackboneUI === false) return;
  const v = views.get(site.id);
  if (!v || v.webContents.isDestroyed()) return;
  const wc = v.webContents;
  try {
    const oldKey = bbCssKeys.get(site.id);
    if (oldKey) { try { await wc.removeInsertedCSS(oldKey); } catch { /* ignore */ } }
    const key = await wc.insertCSS(BB_UI_CSS);
    if (key) bbCssKeys.set(site.id, key);
  } catch (e) { bbLog(site.id, 'insertCSS failed: ' + (e && e.message)); }
  try {
    await wc.executeJavaScript('(' + bbOverlayMain.toString() + ')(' + JSON.stringify(bbOverlayConfig(site)) + ')', true);
  } catch (e) { bbLog(site.id, 'executeJavaScript failed: ' + (e && e.message)); }
  let present = false;
  try {
    present = await wc.executeJavaScript("document.documentElement.classList.contains('bb-ui-on')", true);
  } catch { /* ignore */ }
  bbLog(site.id, 'inject present=' + present + ' retry=' + !!_retry + ' url=' + wc.getURL());
  if (!present && !_retry) {
    setTimeout(() => injectBlackBoneUI(site, true), 400);
  }
}

function removeBlackBoneUI(site) {
  if (!site) return;
  const v = views.get(site.id);
  if (!v || v.webContents.isDestroyed()) return;
  const wc = v.webContents;
  const key = bbCssKeys.get(site.id);
  if (key) { wc.removeInsertedCSS(key).catch(() => {}); bbCssKeys.delete(site.id); }
  wc.executeJavaScript("(()=>{try{if(window.__bbUiObserver){window.__bbUiObserver.disconnect();window.__bbUiObserver=null;}}catch(e){}try{if(window.__bbUiRestoreChrome)window.__bbUiRestoreChrome();}catch(e){}const h=document.documentElement;h.classList.remove('bb-ui-on','bb-ui-off');['bb-ui','bb-topbar'].forEach((id)=>{const el=document.getElementById(id);if(el)el.remove();});if(document.body){document.body.style.removeProperty('padding-left');document.body.style.removeProperty('padding-top');}})()", true).catch(() => {});
}

function createView(site) {
  const ses = session.fromPartition('persist:site-' + site.id);

  // Deny every permission request (camera, mic, notifications, location...)
  // except fullscreen, which only puts this app window into fullscreen.
  const fsGrant = (p) => p === 'fullscreen' || p === 'automatic-fullscreen';
  ses.setPermissionRequestHandler((_wc, perm, cb) => {
    if (fsGrant(perm)) bbLog(site.id, 'perm-req ' + perm);
    cb(fsGrant(perm));
  });
  ses.setPermissionCheckHandler((_wc, perm) => {
    if (fsGrant(perm)) bbLog(site.id, 'perm-check ' + perm);
    return fsGrant(perm);
  });

  ses.webRequest.onBeforeRequest((details, cb) => {
    if (data.settings.blockAds && details.resourceType !== 'mainFrame') {
      try {
        const h = new URL(details.url).hostname.toLowerCase();
        if (AD_HOSTS.some((a) => h === a || h.endsWith('.' + a))) {
          bump(site.id);
          return cb({ cancel: true });
        }
      } catch { /* ignore */ }
    }
    cb({});
  });

  ses.on('will-download', (e, item) => {
    if (data.settings.blockDownloads) {
      e.preventDefault();
      guardEvent(site.id, 'download', item.getURL());
    }
  });

  const view = new WebContentsView({
    webPreferences: {
      session: ses,
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true
    }
  });
  view.setBackgroundColor('#ffffff');
  const wc = view.webContents;

  wc.setWindowOpenHandler(({ url }) => {
    guardEvent(site.id, 'popup', url);
    return { action: 'deny' };
  });

  wc.on('enter-full-screen', () => {
    bbLog(site.id, 'wc enter-full-screen');
    guestFs.add(site.id);
    if (win && !win.isDestroyed()) {
      win.setFullScreen(true);
      layout();
    }
  });
  wc.on('leave-full-screen', () => {
    bbLog(site.id, 'wc leave-full-screen');
    if (!guestFs.has(site.id)) return;
    guestFs.delete(site.id);
    if (win && !win.isDestroyed() && win.isFullScreen()) win.setFullScreen(false);
    setTimeout(layout, 60);
    setTimeout(layout, 350);
  });

  const guard = (e, maybeUrl) => {
    const url = typeof maybeUrl === 'string' ? maybeUrl : e.url;
    const current = data.sites.find((s) => s.id === site.id) || site;
    if (!sameSite(current.url, url)) {
      e.preventDefault();
      guardEvent(site.id, 'redirect', url);
    }
  };
  wc.on('will-navigate', guard);
  wc.on('will-redirect', guard);

  for (const ev of ['did-start-loading', 'did-stop-loading', 'did-navigate', 'did-navigate-in-page', 'page-title-updated']) {
    wc.on(ev, () => {
      sendNav(site.id);
      if (ev === 'did-navigate' || ev === 'did-navigate-in-page' || ev === 'page-title-updated') {
        try {
          if (!wc.isLoading() || ev === 'page-title-updated') {
            recordWatched(site.id, wc.getURL(), wc.getTitle());
          }
        } catch { /* ignore */ }
      }
    });
  }

  for (const ev of ['dom-ready', 'did-finish-load', 'did-stop-loading']) {
    wc.on(ev, () => injectBlackBoneUI(data.sites.find((s) => s.id === site.id) || site));
  }
  wc.on('did-navigate-in-page', () => {
    const cur = () => data.sites.find((s) => s.id === site.id) || site;
    setTimeout(() => injectBlackBoneUI(cur()), 60);
    setTimeout(() => injectBlackBoneUI(cur()), 700);
  });

  // Keep the site icon fresh (stored locally, fetched from the site itself)
  wc.on('page-favicon-updated', async (_e, favicons) => {
    const s = data.sites.find((x) => x.id === site.id);
    if (!s || s.customIcon || !favicons || !favicons.length) return;
    const icon = await fetchIcon(favicons[0]);
    if (icon && icon !== s.icon) {
      s.icon = icon;
      save();
      send('sites:changed', data.sites);
    }
  });

  views.set(site.id, view);
  wc.loadURL(site.url).catch(() => {});
  return view;
}

function layout() {
  if (!win || win.isDestroyed() || !attached) return;
  const v = views.get(attached);
  if (!v) return;
  const [w, h] = win.getContentSize();
  // Full-bleed in fullscreen; the BlackBone bar overlays on top-edge hover.
  if (win.isFullScreen() && !fsBarVisible) {
    v.setBounds({ x: 0, y: 0, width: Math.max(0, w), height: Math.max(0, h) });
    return;
  }
  v.setBounds({ x: railOffset, y: TOP, width: Math.max(0, w - railOffset), height: Math.max(0, h - TOP) });
}

function fsBarPoll() {
  if (!win || win.isDestroyed() || !win.isFullScreen()) return;
  let ly;
  try {
    const p = screen.getCursorScreenPoint();
    ly = p.y - win.getBounds().y;
  } catch { return; }
  const now = Date.now();
  if (ly <= 4) {
    fsBarLastTop = now;
    if (!fsBarVisible) { fsBarVisible = true; layout(); }
  } else if (fsBarVisible && !fsBarPinned && ly > TOP + 60 && now - fsBarLastTop > 1500) {
    fsBarVisible = false;
    layout();
  }
}
function fsBarStart() {
  if (fsBarTimer) return;
  fsBarTimer = setInterval(fsBarPoll, 150);
}
function fsBarStop() {
  if (fsBarTimer) { clearInterval(fsBarTimer); fsBarTimer = null; }
  fsBarVisible = false;
  fsBarPinned = false;
}

function detach() {
  if (attached) {
    const v = views.get(attached);
    try { if (v) win.contentView.removeChildView(v); } catch { /* ignore */ }
    attached = null;
  }
}

function attach(id) {
  detach();
  const v = views.get(id);
  if (!v) return;
  win.contentView.addChildView(v);
  attached = id;
  layout();
}

function destroyView(id) {
  guestFs.delete(id);
  const v = views.get(id);
  if (!v) return;
  if (attached === id) detach();
  try { v.webContents.close(); } catch { /* ignore */ }
  views.delete(id);
}

/* ---------- Window ---------- */

function createWindow() {
  win = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 960,
    minHeight: 620,
    backgroundColor: '#05070d',
    title: 'BlackBone Stream',
    icon: path.join(__dirname, 'build', 'icon.png'),
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false
    }
  });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.on('resize', layout);
  win.on('maximize', layout);
  win.on('unmaximize', layout);
  win.on('enter-full-screen', () => { layout(); fsBarStart(); });
  win.on('leave-full-screen', () => { fsBarStop(); layout(); setTimeout(layout, 350); });
  win.loadFile('index.html');
}

/* ---------- IPC ---------- */

const ok = (extra = {}) => ({ ok: true, ...extra });
const fail = (msg) => ({ ok: false, error: msg });
const validIcon = (s) => typeof s === 'string' && /^data:image\/(png|jpeg|jpg|webp|gif|svg\+xml|x-icon|vnd\.microsoft\.icon);base64,/.test(s) && s.length < 600000;

ipcMain.handle('app:init', () => ({ sites: data.sites, settings: data.settings, watched: data.watched || [] }));

ipcMain.handle('watched:clear', () => {
  data.watched = [];
  save();
  send('watched:changed', data.watched);
  return ok({ watched: data.watched });
});
ipcMain.handle('watched:remove', (_e, id) => {
  data.watched = (data.watched || []).filter((w) => w.id !== id);
  save();
  send('watched:changed', data.watched);
  return ok({ watched: data.watched });
});

ipcMain.handle('settings:set', (_e, patch) => {
  const boolKeys = ['accepted', 'blockAds', 'blockDownloads', 'showStatus', 'confirmClose', 'restoreTabs', 'showStats', 'showFeatures', 'compactHome', 'blackboneUI'];
  const numKeys = ['zoomFactor'];
  for (const k of boolKeys) if (typeof patch?.[k] === 'boolean') data.settings[k] = patch[k];
  for (const k of numKeys) if (typeof patch?.[k] === 'number' && Number.isFinite(patch[k])) data.settings[k] = Math.min(2, Math.max(0.5, patch[k]));
  if (patch && patch.pins && typeof patch.pins === 'object') data.settings.pins = patch.pins;
  save();
  if (typeof patch?.blackboneUI === 'boolean') {
    for (const s of data.sites) {
      if (data.settings.blackboneUI) injectBlackBoneUI(s);
      else removeBlackBoneUI(s);
    }
  }
  return data.settings;
});

ipcMain.handle('sites:add', async (_e, { name, url, icon, category, searchPath, sections }) => {
  try {
    name = String(name || '').trim().slice(0, 40);
    if (!name) return fail('Give the site a name.');
    const clean = normalizeUrl(url);
    const site = { id: crypto.randomUUID(), name, url: clean, icon: null, customIcon: false, category: cleanCategory(category), searchPath: cleanSearchPath(searchPath), sections: cleanSections(sections) };
    if (validIcon(icon)) { site.icon = icon; site.customIcon = true; }
    else site.icon = await defaultIcon(clean);
    data.sites.push(site);
    save();
    return ok({ sites: data.sites, site });
  } catch (err) { return fail(err.message); }
});

ipcMain.handle('sites:update', async (_e, { id, name, url, icon, resetIcon, category, searchPath, sections }) => {
  try {
    const s = data.sites.find((x) => x.id === id);
    if (!s) return fail('Site not found.');
    if (category !== undefined) s.category = cleanCategory(category);
    if (searchPath !== undefined) s.searchPath = cleanSearchPath(searchPath);
    if (sections !== undefined) s.sections = cleanSections(sections);
    if (name !== undefined) {
      name = String(name).trim().slice(0, 40);
      if (!name) return fail('Give the site a name.');
      s.name = name;
    }
    if (url !== undefined) {
      const clean = normalizeUrl(url);
      if (clean !== s.url) {
        s.url = clean;
        const wasActive = activeId === id;
        destroyView(id);
        if (wasActive) { createView(s); attach(id); }
      }
    }
    if (validIcon(icon)) { s.icon = icon; s.customIcon = true; }
    else if (resetIcon) { s.customIcon = false; s.icon = await defaultIcon(s.url); }
    save();
    return ok({ sites: data.sites });
  } catch (err) { return fail(err.message); }
});

ipcMain.handle('sites:remove', async (_e, id) => {
  const wasActive = activeId === id;
  destroyView(id);
  if (wasActive) activeId = null;
  try {
    const ses = session.fromPartition('persist:site-' + id);
    await ses.clearStorageData();
    await ses.clearCache();
  } catch { /* ignore */ }
  data.sites = data.sites.filter((s) => s.id !== id);
  counts.delete(id);
  save();
  return ok({ sites: data.sites });
});

ipcMain.handle('sites:clearData', async (_e, id) => {
  try {
    const ses = session.fromPartition('persist:site-' + id);
    await ses.clearStorageData();
    await ses.clearCache();
    return ok();
  } catch (err) { return fail(err.message); }
});

ipcMain.handle('view:open', (_e, id) => {
  const s = data.sites.find((x) => x.id === id);
  if (!s) return fail('Site not found.');
  activeId = id;
  if (!views.has(id)) createView(s);
  attach(id);
  sendNav(id);
  return ok({ count: counts.get(id) || 0 });
});
ipcMain.handle('view:home', () => { detach(); activeId = null; return ok(); });
ipcMain.handle('view:hide', () => { detach(); return ok(); });
ipcMain.handle('view:show', () => { if (activeId) attach(activeId); return ok(); });
ipcMain.handle('view:close', (_e, id) => {
  const target = id || activeId;
  if (!target) return ok();
  destroyView(target);
  if (activeId === target) activeId = null;
  return ok({ closed: target });
});

const withWc = (fn) => () => {
  const v = views.get(activeId);
  if (v && !v.webContents.isDestroyed()) fn(v.webContents);
  return ok();
};
ipcMain.handle('nav:back', withWc((wc) => wc.navigationHistory.canGoBack() && wc.navigationHistory.goBack()));
ipcMain.handle('nav:forward', withWc((wc) => wc.navigationHistory.canGoForward() && wc.navigationHistory.goForward()));
ipcMain.handle('nav:open-url', (_e, { id, url }) => {
  const s = data.sites.find((x) => x.id === id);
  if (!s) return fail('Site not found.');
  activeId = id;
  if (!views.has(id)) createView(s);
  const v = views.get(id);
  if (!v || v.webContents.isDestroyed()) return fail('View missing.');
  attach(id);
  try {
    const u = String(url || s.url);
    // only allow same-site
    if (!sameSite(s.url, u)) return fail('Address is outside this site.');
    v.webContents.loadURL(u).catch(() => {});
  } catch (err) { return fail(err.message); }
  sendNav(id);
  return ok({ count: counts.get(id) || 0 });
});
ipcMain.handle('nav:reload', withWc((wc) => (wc.isLoading() ? wc.stop() : wc.reload())));
ipcMain.handle('overlay:toggle', async () => {
  const s = data.sites.find((x) => x.id === activeId);
  if (!s) return fail('No integration open.');
  const v = views.get(s.id);
  if (!v || v.webContents.isDestroyed()) return fail('View missing.');
  const wc = v.webContents;
  let on = false;
  try {
    on = await wc.executeJavaScript("document.documentElement.classList.contains('bb-ui-on')", true);
  } catch { /* ignore */ }
  if (on) {
    wc.executeJavaScript("(()=>{if(window.__bbUiSetOff){window.__bbUiSetOff();}else{const h=document.documentElement;h.classList.add('bb-ui-off');h.classList.remove('bb-ui-on');}})()", true).catch(() => {});
  } else {
    await injectBlackBoneUI(s);
  }
  return ok({ on: !on });
});
ipcMain.handle('layout:rail', (_e, w) => {
  const next = Math.min(400, Math.max(0, Number(w) || 0));
  if (next) railOffset = next;
  layout();
  return ok({ railOffset });
});
ipcMain.handle('nav:zoom', (_e, factor) => {
  const v = views.get(activeId);
  if (!v || v.webContents.isDestroyed()) return ok();
  const f = Math.min(2, Math.max(0.5, Number(factor) || 1));
  v.webContents.setZoomFactor(f);
  data.settings.zoomFactor = f;
  save();
  return ok({ zoomFactor: f });
});
ipcMain.handle('nav:zoom-get', () => {
  const v = views.get(activeId);
  if (!v || v.webContents.isDestroyed()) return ok({ zoomFactor: data.settings.zoomFactor || 1 });
  return ok({ zoomFactor: v.webContents.getZoomFactor() });
});
ipcMain.on('fsbar:pin', (_e, b) => { fsBarPinned = !!b; });
ipcMain.handle('fullscreen:toggle', () => {
  if (!win || win.isDestroyed()) return fail('Window missing.');
  const next = !win.isFullScreen();
  if (!next && activeId) guestFs.delete(activeId);
  win.setFullScreen(next);
  setTimeout(layout, 60);
  setTimeout(layout, 350);
  return ok({ full: next });
});

/* Runs inside the guest page: fills the site's own search box. */
function bbDriveSearch(q) {
  var els = Array.prototype.slice.call(document.querySelectorAll('input'));
  function score(e) {
    var s = ((e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || '') + ' ' + (e.name || '') + ' ' + (e.id || '') + ' ' + (e.type || '')).toLowerCase();
    if (/cerca|search|find|query/.test(s)) return 3;
    if (e.type === 'search') return 2;
    if (e.type === 'text' && e.form) return 1;
    return 0;
  }
  var pick = null;
  var best = 0;
  els.forEach(function (e) { var sc = score(e); if (sc > best) { best = sc; pick = e; } });
  if (!pick) return 'none';
  try { pick.scrollIntoView({ block: 'center' }); } catch (e) { /* ignore */ }
  pick.focus();
  try {
    var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(pick, q);
  } catch (e) { pick.value = q; }
  pick.dispatchEvent(new Event('input', { bubbles: true }));
  pick.dispatchEvent(new Event('change', { bubbles: true }));
  setTimeout(function () {
    try {
      if (pick.form && pick.form.requestSubmit) pick.form.requestSubmit();
      else {
        pick.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
        pick.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
      }
    } catch (e) { /* ignore */ }
  }, 400);
  return 'input';
}

/* Runs inside the guest page: finds a same-host catalog/archive link. */
function bbFindCatalogLink() {
  var links = Array.prototype.slice.call(document.querySelectorAll('a[href]'));
  for (var i = 0; i < links.length; i++) {
    var a = links[i];
    if (/archivio|archive|catalogo|browse|sfoglia|biblioteca|library/i.test(a.textContent || '')) {
      try {
        var u = new URL(a.getAttribute('href'), location.href);
        if (u.hostname === new URL(location.href).hostname) return u.href;
      } catch (e) { /* ignore */ }
    }
  }
  return null;
}

ipcMain.handle('search:site', async (_e, query) => {
  const q = String(query || '').trim();
  if (!q) return fail('Scrivi cosa cercare.');
  const site = data.sites.find((x) => x.id === activeId);
  const v = activeId ? views.get(activeId) : null;
  if (!site || !v || v.webContents.isDestroyed()) return fail('Apri prima un’integrazione.');
  const wc = v.webContents;
  const drive = '(' + bbDriveSearch.toString() + ')(' + JSON.stringify(q) + ')';
  try {
    let r = await wc.executeJavaScript(drive, true);
    if (r === 'input') return ok({ via: 'input' });
    const href = await wc.executeJavaScript('(' + bbFindCatalogLink.toString() + ')()', true);
    if (href) {
      await wc.loadURL(href).catch(() => {});
      for (let attempt = 0; attempt < 3; attempt++) {
        await new Promise((res) => setTimeout(res, attempt === 0 ? 2000 : 1200));
        r = await wc.executeJavaScript(drive, true).catch(() => null);
        if (r === 'input') return ok({ via: 'catalog' });
      }
    }
  } catch { /* fall through */ }
  return fail('Nessun campo di ricerca trovato in questo sito: aggiungi il percorso di ricerca in Modifica integrazione.');
});

/* ---------- App lifecycle ---------- */

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  load();
  createWindow();
});

app.on('window-all-closed', () => app.quit());
