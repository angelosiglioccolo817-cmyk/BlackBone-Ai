const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('bbapi', {
  openFile: (options) => ipcRenderer.invoke('dialog:open-file', options),
  openFolder: () => ipcRenderer.invoke('dialog:open-folder'),
  openFiles: (options) => ipcRenderer.invoke('dialog:open-files', options),
  saveFile: (options) => ipcRenderer.invoke('dialog:save-file', options),
  readFile: (filePath) => ipcRenderer.invoke('fs:read-file', filePath),
  writeFile: (filePath, data) => ipcRenderer.invoke('fs:write-file', filePath, data),
  writeText: (filePath, text) => ipcRenderer.invoke('fs:write-text', filePath, text),
  readText: (filePath) => ipcRenderer.invoke('fs:read-text', filePath),
  storeGet: (key) => ipcRenderer.invoke('store:get', key),
  storeSet: (key, value) => ipcRenderer.invoke('store:set', key, value),
  storeDelete: (key) => ipcRenderer.invoke('store:delete', key),
  getPath: (name) => ipcRenderer.invoke('app:get-path', name),
  worldRender: (options) => ipcRenderer.invoke('world:render', options),
  modelsList: () => ipcRenderer.invoke('models:list'),
  modelsInstallRvc: (item) => ipcRenderer.invoke('models:install-rvc', item),
  modelsInstallAll: () => ipcRenderer.invoke('models:install-all'),
  modelsWebSearch: (q) => ipcRenderer.invoke('models:websearch', q),
  modelsDownload: (item) => ipcRenderer.invoke('models:download', item),
  modelsOpen: () => ipcRenderer.invoke('models:open'),

  demucsSeparate: (options) => ipcRenderer.invoke('demucs:separate', options),
  demucsCheck: () => ipcRenderer.invoke('demucs:check'),
  onDemucsProgress: (callback) => {
    const h = (_e, msg) => callback(msg);
    ipcRenderer.on('demucs:progress', h);
    return () => ipcRenderer.removeListener('demucs:progress', h);
  },

  whisperTranscribe: (options) => ipcRenderer.invoke('whisper:transcribe', options),
  alignRun: (options) => ipcRenderer.invoke('align:run', options),
  pitchImport: (options) => ipcRenderer.invoke('pitch:import', options),
  whisperCheck: () => ipcRenderer.invoke('whisper:check'),
  whisperPrefetch: (options) => ipcRenderer.invoke('whisper:prefetch', options),
  onWhisperProgress: (callback) => {
    const h = (_e, msg) => callback(msg);
    ipcRenderer.on('whisper:progress', h);
    return () => ipcRenderer.removeListener('whisper:progress', h);
  },

  neuralSing: (options) => ipcRenderer.invoke('neural:sing', options),
  neuralStatus: () => ipcRenderer.invoke('neural:status'),
  onNeuralProgress: (callback) => {
    const h = (_e, msg) => callback(msg);
    ipcRenderer.on('neural:progress', h);
    return () => ipcRenderer.removeListener('neural:progress', h);
  },

  dsStatus: () => ipcRenderer.invoke('ds:status'),
  dsCmd: (a) => ipcRenderer.invoke('ds:cmd', a),
  onDsProgress: (cb) => { const h = (_e, m) => cb(m); ipcRenderer.on('ds:progress', h); return () => ipcRenderer.removeListener('ds:progress', h); },
  rvcState: () => ipcRenderer.invoke('rvc:state'),
  rvcImport: (o) => ipcRenderer.invoke('rvc:import', o),
  rvcDelete: (n) => ipcRenderer.invoke('rvc:delete', n),
  rvcCall: (m) => ipcRenderer.invoke('rvc:call', m),
  onRvcProgress: (cb) => { const h = (_e, m) => cb(m); ipcRenderer.on('rvc:progress', h); return () => ipcRenderer.removeListener('rvc:progress', h); },
  modelImportLocal: () => ipcRenderer.invoke('model:import-local'),
  modelDownload: (options) => ipcRenderer.invoke('model:download', options),
  modelListLocal: () => ipcRenderer.invoke('model:list-local'),
  onModelProgress: (cb) => { const h=(_e,m)=>cb(m); ipcRenderer.on('model:progress', h); return ()=>ipcRenderer.removeListener('model:progress', h); },

  openExternal: (url) => ipcRenderer.invoke('shell:open-external', url),

  onMenuAction: (callback) => {
    const h = (_e, action) => callback(action);
    ipcRenderer.on('menu-action', h);
    return () => ipcRenderer.removeListener('menu-action', h);
  }
});
