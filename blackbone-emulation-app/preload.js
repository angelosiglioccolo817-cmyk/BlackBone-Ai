const { contextBridge, ipcRenderer } = require("electron");
const inv = (c, ...a) => ipcRenderer.invoke(c, ...a);
contextBridge.exposeInMainWorld("bb", {
  getCfg: () => inv("cfg:get"), setCfg: c => inv("cfg:set", c),
  games: () => inv("lib:games"), addFolder: () => inv("lib:add"), removeFolder: f => inv("lib:remove", f), pick: k => inv("pick", k),
  play: (id, rom, rect) => inv("play", id, rom, rect), stop: () => inv("stop"), rect: r => inv("rect", r),
  installAll: () => inv("emu:all"), syncImages: () => inv("img:sync"), web: q => inv("web", q),
  on: (ch, cb) => { if (["prog", "ended", "imgdone"].includes(ch)) ipcRenderer.on(ch, (_, ...a) => cb(...a)); }
});
