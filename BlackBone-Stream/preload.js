const { contextBridge, ipcRenderer } = require('electron');

const on = (ch, cb) => ipcRenderer.on(ch, (_e, payload) => cb(payload));

contextBridge.exposeInMainWorld('bb', {
  init: () => ipcRenderer.invoke('app:init'),
  setSettings: (patch) => ipcRenderer.invoke('settings:set', patch),

  addSite: (site) => ipcRenderer.invoke('sites:add', site),
  updateSite: (site) => ipcRenderer.invoke('sites:update', site),
  removeSite: (id) => ipcRenderer.invoke('sites:remove', id),
  clearSiteData: (id) => ipcRenderer.invoke('sites:clearData', id),

  openSite: (id) => ipcRenderer.invoke('view:open', id),
  goHome: () => ipcRenderer.invoke('view:home'),
  hideView: () => ipcRenderer.invoke('view:hide'),
  showView: () => ipcRenderer.invoke('view:show'),
  closeView: (id) => ipcRenderer.invoke('view:close', id),

  back: () => ipcRenderer.invoke('nav:back'),
  forward: () => ipcRenderer.invoke('nav:forward'),
  reload: () => ipcRenderer.invoke('nav:reload'),
  openUrl: (id, url) => ipcRenderer.invoke('nav:open-url', { id, url }),
  zoom: (factor) => ipcRenderer.invoke('nav:zoom', factor),
  zoomGet: () => ipcRenderer.invoke('nav:zoom-get'),
  setRailWidth: (w) => ipcRenderer.invoke('layout:rail', w),
  toggleFullscreen: () => ipcRenderer.invoke('fullscreen:toggle'),
  setFsBarPin: (b) => ipcRenderer.send('fsbar:pin', !!b),
  toggleOverlay: () => ipcRenderer.invoke('overlay:toggle'),
  searchSite: (q) => ipcRenderer.invoke('search:site', q),

  clearWatched: () => ipcRenderer.invoke('watched:clear'),
  removeWatched: (id) => ipcRenderer.invoke('watched:remove', id),

  onNav: (cb) => on('nav:state', cb),
  onGuard: (cb) => on('guard:event', cb),
  onSites: (cb) => on('sites:changed', cb),
  onWatched: (cb) => on('watched:changed', cb)
});
