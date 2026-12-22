const { app, BrowserWindow, Menu, ipcMain, dialog, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const Store = require('electron-store');
const { spawn } = require('child_process');
const os = require('os');

const store = new Store({ name: 'blackbone-music' });

let mainWindow = null;
const isDev = process.argv.includes('--dev');

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1100,
    minHeight: 700,
    backgroundColor: '#07080d',
    title: 'Blackbone Vocals',
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      webSecurity: true
    },
    show: false
  });

  mainWindow.loadFile(path.join(__dirname, 'index.html'));

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    if (isDev) mainWindow.webContents.openDevTools({ mode: 'detach' });
  });

  mainWindow.on('closed', () => { mainWindow = null; });

  buildMenu();
}

function buildMenu() {
  const isMac = process.platform === 'darwin';
  const template = [
    ...(isMac ? [{
      label: app.name,
      submenu: [
        { role: 'about' },
        { type: 'separator' },
        { role: 'services' },
        { type: 'separator' },
        { role: 'hide' },
        { role: 'hideOthers' },
        { role: 'unhide' },
        { type: 'separator' },
        { role: 'quit' }
      ]
    }] : []),
    {
      label: 'File',
      submenu: [
        {
          label: 'Nuovo progetto',
          accelerator: 'CmdOrCtrl+N',
          click: () => mainWindow?.webContents.send('menu-action', 'new-project')
        },
        {
          label: 'Apri progetto…',
          accelerator: 'CmdOrCtrl+O',
          click: () => mainWindow?.webContents.send('menu-action', 'open-project')
        },
        {
          label: 'Salva progetto',
          accelerator: 'CmdOrCtrl+S',
          click: () => mainWindow?.webContents.send('menu-action', 'save-project')
        },
        {
          label: 'Salva progetto come…',
          accelerator: 'CmdOrCtrl+Shift+S',
          click: () => mainWindow?.webContents.send('menu-action', 'save-project-as')
        },
        { type: 'separator' },
        {
          label: 'Importa audio…',
          accelerator: 'CmdOrCtrl+I',
          click: () => mainWindow?.webContents.send('menu-action', 'import-audio')
        },
        {
          label: 'Importa MIDI…',
          click: () => mainWindow?.webContents.send('menu-action', 'import-midi')
        },
        { type: 'separator' },
        {
          label: 'Esporta audio WAV…',
          accelerator: 'CmdOrCtrl+E',
          click: () => mainWindow?.webContents.send('menu-action', 'export-wav')
        },
        {
          label: 'Esporta MIDI…',
          click: () => mainWindow?.webContents.send('menu-action', 'export-midi')
        },
        { type: 'separator' },
        isMac ? { role: 'close' } : { role: 'quit' }
      ]
    },
    {
      label: 'Modifica',
      submenu: [
        {
          label: 'Annulla',
          accelerator: 'CmdOrCtrl+Z',
          click: () => mainWindow?.webContents.send('menu-action', 'undo')
        },
        {
          label: 'Ripeti',
          accelerator: 'CmdOrCtrl+Shift+Z',
          click: () => mainWindow?.webContents.send('menu-action', 'redo')
        },
        { type: 'separator' },
        {
          label: 'Taglia',
          accelerator: 'CmdOrCtrl+X',
          click: () => mainWindow?.webContents.send('menu-action', 'cut')
        },
        {
          label: 'Copia',
          accelerator: 'CmdOrCtrl+C',
          click: () => mainWindow?.webContents.send('menu-action', 'copy')
        },
        {
          label: 'Incolla',
          accelerator: 'CmdOrCtrl+V',
          click: () => mainWindow?.webContents.send('menu-action', 'paste')
        },
        {
          label: 'Elimina',
          accelerator: 'Delete',
          click: () => mainWindow?.webContents.send('menu-action', 'delete')
        },
        { type: 'separator' },
        {
          label: 'Seleziona tutto',
          accelerator: 'CmdOrCtrl+A',
          click: () => mainWindow?.webContents.send('menu-action', 'select-all')
        },
        {
          label: 'Quantizza',
          accelerator: 'CmdOrCtrl+Q',
          click: () => mainWindow?.webContents.send('menu-action', 'quantize')
        }
      ]
    },
    {
      label: 'Trasporto',
      submenu: [
        {
          label: 'Play / Pausa',
          accelerator: 'Space',
          click: () => mainWindow?.webContents.send('menu-action', 'toggle-play')
        },
        {
          label: 'Stop',
          accelerator: 'CmdOrCtrl+.',
          click: () => mainWindow?.webContents.send('menu-action', 'stop')
        },
        {
          label: 'Vai all’inizio',
          accelerator: 'Home',
          click: () => mainWindow?.webContents.send('menu-action', 'goto-start')
        }
      ]
    },
    {
      label: 'Vista',
      submenu: [
        {
          label: 'Editor vocale',
          accelerator: 'CmdOrCtrl+1',
          click: () => mainWindow?.webContents.send('menu-action', 'view-editor')
        },
        {
          label: 'Voicebank',
          accelerator: 'CmdOrCtrl+2',
          click: () => mainWindow?.webContents.send('menu-action', 'view-voicebank')
        },
        {
          label: 'Mixer',
          accelerator: 'CmdOrCtrl+3',
          click: () => mainWindow?.webContents.send('menu-action', 'view-mixer')
        },
        { type: 'separator' },
        {
          label: 'Zoom avanti',
          accelerator: 'CmdOrCtrl+=',
          click: () => mainWindow?.webContents.send('menu-action', 'zoom-in')
        },
        {
          label: 'Zoom indietro',
          accelerator: 'CmdOrCtrl+-',
          click: () => mainWindow?.webContents.send('menu-action', 'zoom-out')
        },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        { role: 'toggleDevTools' }
      ]
    },
    {
      label: 'Strumenti',
      submenu: [
        {
          label: 'Rileva melodia da audio…',
          click: () => mainWindow?.webContents.send('menu-action', 'detect-melody')
        },
        {
          label: 'Separa voce / base…',
          click: () => mainWindow?.webContents.send('menu-action', 'separate-voice')
        },
        {
          label: 'Allinea testo (forced alignment)…',
          click: () => mainWindow?.webContents.send('menu-action', 'align-lyrics')
        },
        { type: 'separator' },
        {
          label: 'Registrazione guidata sillabe…',
          click: () => mainWindow?.webContents.send('menu-action', 'guided-recording')
        }
      ]
    },
    {
      label: 'Aiuto',
      submenu: [
        {
          label: 'Guida rapida',
          click: () => mainWindow?.webContents.send('menu-action', 'help')
        },
        {
          label: 'Sito Blackbone',
          click: () => shell.openExternal('https://blackbone.great-site.net/?lang=en')
        },
        { type: 'separator' },
        {
          label: 'Informazioni su Blackbone Vocals',
          click: () => {
            dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'Blackbone Vocals',
              message: 'Blackbone Vocals 1.0',
              detail: 'Sintetizzatore vocale in stile VOCALOID.\nMotore formanti + campioni + strumenti AI.\n© Blackbone'
            });
          }
        }
      ]
    }
  ];

  const menu = Menu.buildFromTemplate(template);
  Menu.setApplicationMenu(menu);
}

// ---------- IPC: file system ----------
ipcMain.handle('dialog:open-file', async (_e, options) => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openFile'],
    filters: options?.filters || [{ name: 'Tutti i file', extensions: ['*'] }]
  });
  if (result.canceled || !result.filePaths.length) return null;
  return result.filePaths[0];
});

ipcMain.handle('dialog:open-folder', async () => {
  const result = await dialog.showOpenDialog(mainWindow, { properties: ['openDirectory'] });
  if (result.canceled || !result.filePaths.length) return null;
  return result.filePaths[0];
});

ipcMain.handle('dialog:open-files', async (_e, options) => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openFile', 'multiSelections'],
    filters: options?.filters || [{ name: 'Audio', extensions: ['wav', 'mp3', 'm4a', 'ogg', 'flac', 'aac'] }]
  });
  if (result.canceled) return [];
  return result.filePaths;
});

ipcMain.handle('dialog:save-file', async (_e, options) => {
  const result = await dialog.showSaveDialog(mainWindow, {
    defaultPath: options?.defaultPath,
    filters: options?.filters || [{ name: 'Tutti i file', extensions: ['*'] }]
  });
  if (result.canceled || !result.filePath) return null;
  return result.filePath;
});

ipcMain.handle('fs:read-file', async (_e, filePath) => {
  try {
    const buf = fs.readFileSync(filePath);
    return { ok: true, data: buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), name: path.basename(filePath) };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('fs:write-file', async (_e, filePath, data) => {
  try {
    const buf = Buffer.from(data);
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, buf);
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('fs:write-text', async (_e, filePath, text) => {
  try {
    fs.writeFileSync(filePath, text, 'utf8');
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('fs:read-text', async (_e, filePath) => {
  try {
    const text = fs.readFileSync(filePath, 'utf8');
    return { ok: true, text };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

// Project storage
ipcMain.handle('store:get', (_e, key) => store.get(key));
ipcMain.handle('store:set', (_e, key, value) => { store.set(key, value); return true; });
ipcMain.handle('store:delete', (_e, key) => { store.delete(key); return true; });

// App paths
ipcMain.handle('app:get-path', (_e, name) => {
  try { return app.getPath(name); } catch { return null; }
});



// ---------- Demucs source separation ----------
function findPython() {
  // 1) Explicit env (set by start.bat to project .venv)
  if (process.env.BB_PYTHON && fs.existsSync(process.env.BB_PYTHON)) {
    return process.env.BB_PYTHON;
  }
  // 2) Project local venv
  const venvWin = path.join(__dirname, '..', '.venv', 'Scripts', 'python.exe');
  const venvUnix = path.join(__dirname, '..', '.venv', 'bin', 'python');
  if (process.platform === 'win32' && fs.existsSync(venvWin)) return venvWin;
  if (fs.existsSync(venvUnix)) return venvUnix;
  // 3) Fallback PATH
  if (process.platform === 'win32') return 'python';
  return 'python3';
}

function getSeparateScript() {
  // In packaged app: resources/python/separate.py
  // In dev: ../python/separate.py relative to src/
  const devPath = path.join(__dirname, '..', 'python', 'separate.py');
  const prodPath = path.join(process.resourcesPath || '', 'python', 'separate.py');
  if (fs.existsSync(devPath)) return devPath;
  if (fs.existsSync(prodPath)) return prodPath;
  return devPath;
}

ipcMain.handle('demucs:separate', async (_e, options) => {
  const inputPath = options?.inputPath;
  if (!inputPath || !fs.existsSync(inputPath)) {
    return { ok: false, error: 'File di input non trovato.' };
  }

  const outDir = options?.outputDir
    || path.join(app.getPath('temp'), 'blackbone-demucs', String(Date.now()));
  fs.mkdirSync(outDir, { recursive: true });

  const script = getSeparateScript();
  if (!fs.existsSync(script)) {
    return {
      ok: false,
      error: 'Script separate.py non trovato. Controlla la cartella python/ del progetto.',
    };
  }

  const model = options?.model || 'htdemucs';
  // Prefer explicit option, then .bb_device file written by start.bat, else auto
  let device = options?.device || 'auto';
  try {
    const prefPath = path.join(__dirname, '..', '.bb_device');
    if ((!options?.device || options.device === 'auto') && fs.existsSync(prefPath)) {
      const pref = fs.readFileSync(prefPath, 'utf8').trim();
      if (pref === 'cuda' || pref === 'directml' || pref === 'cpu') device = pref;
    }
  } catch (_) {}
  const shifts = options?.shifts != null ? String(options.shifts) : '1';
  const python = findPython();

  return new Promise((resolve) => {
    const args = [script, inputPath, outDir, '--model', model, '--device', device, '--shifts', shifts];
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });

    let lastStatus = null;
    let finalResult = null;
    let stderrBuf = '';

    child.stdout.on('data', (chunk) => {
      const lines = chunk.toString('utf8').split('\n').filter(Boolean);
      for (const line of lines) {
        try {
          const msg = JSON.parse(line);
          lastStatus = msg;
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('demucs:progress', msg);
          }
          if (msg.status === 'done') finalResult = msg;
          if (msg.status === 'error') finalResult = msg;
        } catch {
          // ignore non-JSON lines
        }
      }
    });

    child.stderr.on('data', (chunk) => {
      stderrBuf += chunk.toString('utf8');
    });

    child.on('error', (err) => {
      resolve({
        ok: false,
        error: `Impossibile avviare Python (${python}): ${err.message}. Installa Python 3 e demucs.`,
      });
    });

    child.on('close', (code) => {
      if (finalResult && finalResult.status === 'done') {
        // Fallback: try multiple possible field names for instrumental
        const instrumental = finalResult.instrumental 
          || (finalResult.stems && finalResult.stems.instrumental)
          || (finalResult.stems && finalResult.stems.no_vocals);
        resolve({
          ok: true,
          vocals: finalResult.vocals,
          instrumental: instrumental,
          stems: finalResult.stems || {},
          outputDir: outDir,
          meta: finalResult.meta,
        });
      } else {
        const msg = (finalResult && finalResult.message)
          || stderrBuf.slice(0, 500)
          || `Processo terminato con codice ${code}`;
        resolve({ ok: false, error: msg, outputDir: outDir });
      }
    });
  });
});

ipcMain.handle('demucs:check', async () => {
  const script = getSeparateScript();
  const python = findPython();
  return new Promise((resolve) => {
    const child = spawn(python, ['-c', 'import demucs, torch; print("ok")'], {
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (c) => { out += c.toString(); });
    child.stderr.on('data', (c) => { err += c.toString(); });
    child.on('error', (e) => {
      resolve({ ok: false, python, script, error: e.message });
    });
    child.on('close', (code) => {
      resolve({
        ok: code === 0 && out.includes('ok'),
        python,
        script: fs.existsSync(script) ? script : null,
        error: code === 0 ? null : (err || out || `exit ${code}`),
      });
    });
  });
});



// ---------- Forced alignment (MMS_FA) ----------
function getAlignScript() {
  const devPath = path.join(__dirname, '..', 'python', 'align.py');
  const prodPath = path.join(process.resourcesPath || '', 'python', 'align.py');
  if (fs.existsSync(devPath)) return devPath;
  if (fs.existsSync(prodPath)) return prodPath;
  return devPath;
}

function getPitchImportScript() {
  const devPath = path.join(__dirname, '..', 'python', 'pitch_import.py');
  const prodPath = path.join(process.resourcesPath || '', 'python', 'pitch_import.py');
  if (fs.existsSync(devPath)) return devPath;
  if (fs.existsSync(prodPath)) return prodPath;
  return devPath;
}

ipcMain.handle('pitch:import', async (_e, options) => {
  const audioPath = options?.audioPath;
  const score = options?.score;
  if (!audioPath || !fs.existsSync(audioPath)) {
    return { ok: false, error: 'Audio non trovato per il pitch.' };
  }
  if (!score || !Array.isArray(score.notes) || !score.notes.length) {
    return { ok: false, error: 'Nessuna nota nello score.' };
  }
  const script = getPitchImportScript();
  if (!fs.existsSync(script)) {
    return { ok: false, error: 'Script pitch_import.py non trovato.' };
  }
  const python = findPython();
  const inPath = path.join(app.getPath('temp'), 'blackbone-pitch-in-' + Date.now() + '.json');
  const outPath = path.join(app.getPath('temp'), 'blackbone-pitch-out-' + Date.now() + '.json');
  fs.writeFileSync(inPath, JSON.stringify(score), 'utf8');
  return new Promise((resolve) => {
    const args = [script, '--in', inPath, '--audio', audioPath, '--out', outPath];
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (c) => { out += c.toString('utf8'); });
    child.stderr.on('data', (c) => { err += c.toString('utf8'); });
    child.on('error', (e) => resolve({ ok: false, error: `Python: ${e.message}` }));
    child.on('close', (code) => {
      let parsed = null;
      try { parsed = JSON.parse(out.trim().split('\n').pop()); } catch (_) {}
      if (code === 0 && parsed && parsed.ok) {
        let notes = null;
        try { notes = JSON.parse(fs.readFileSync(outPath, 'utf8')).notes || null; } catch (_) {}
        resolve({ ok: true, notes });
      } else {
        resolve({ ok: false, error: (parsed && parsed.error) || err.slice(0, 400) || `exit ${code}` });
      }
    });
  });
});

ipcMain.handle('align:run', async (_e, options) => {
  const audioPath = options?.audioPath;
  const text = String(options?.text || '').trim();
  const scorePath = options?.scorePath;
  if (!audioPath || !fs.existsSync(audioPath)) {
    return { ok: false, error: 'Audio non trovato per l’allineamento.' };
  }
  if (!text && !(scorePath && fs.existsSync(scorePath))) {
    return { ok: false, error: 'Testo mancante per l’allineamento.' };
  }
  const script = getAlignScript();
  if (!fs.existsSync(script)) {
    return { ok: false, error: 'Script align.py non trovato.' };
  }
  const python = findPython();
  const outPath = path.join(app.getPath('temp'), 'blackbone-align-' + Date.now() + '.json');
  return new Promise((resolve) => {
    const args = [script, '--audio', audioPath, '--out', outPath];
    if (scorePath && fs.existsSync(scorePath)) args.push('--score', scorePath);
    else args.push('--text', text);
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (c) => { out += c.toString('utf8'); });
    child.stderr.on('data', (c) => { err += c.toString('utf8'); });
    child.on('error', (e) => resolve({ ok: false, error: `Python: ${e.message}` }));
    child.on('close', (code) => {
      let parsed = null;
      try { parsed = JSON.parse(out.trim().split('\n').pop()); } catch (_) {}
      if (code === 0 && parsed && parsed.ok) {
        resolve({ ok: true, path: outPath, words: parsed.words || 0 });
      } else {
        resolve({ ok: false, error: (parsed && parsed.error) || err.slice(0, 400) || `exit ${code}` });
      }
    });
  });
});

// ---------- Whisper transcription ----------
function getTranscribeScript() {
  const devPath = path.join(__dirname, '..', 'python', 'transcribe.py');
  const prodPath = path.join(process.resourcesPath || '', 'python', 'transcribe.py');
  if (fs.existsSync(devPath)) return devPath;
  if (fs.existsSync(prodPath)) return prodPath;
  return devPath;
}

ipcMain.handle('whisper:transcribe', async (_e, options) => {
  const inputPath = options?.inputPath;
  if (!inputPath || !fs.existsSync(inputPath)) {
    return { ok: false, error: 'File di input non trovato.' };
  }
  const script = getTranscribeScript();
  if (!fs.existsSync(script)) {
    return { ok: false, error: 'Script transcribe.py non trovato.' };
  }
  const model = options?.model || 'medium';
  const language = options?.language || 'it';
  let device = options?.device || 'auto';
  try {
    const prefPath = path.join(__dirname, '..', '.bb_device');
    if (device === 'auto' && fs.existsSync(prefPath)) {
      const pref = fs.readFileSync(prefPath, 'utf8').trim();
      if (pref === 'cuda') device = 'cuda';
      else if (pref === 'cpu' || pref === 'directml') device = 'cpu'; // whisper: cuda or cpu
    }
  } catch (_) {}
  try { if (typeof whisperPrefetching !== 'undefined' && whisperPrefetching.has(model)) await whisperPrefetching.get(model); } catch (_) {}
  const python = findPython();
  const outPath = path.join(app.getPath('temp'), 'blackbone-whisper-' + Date.now() + '.json');

  return new Promise((resolve) => {
    const args = [script, inputPath, '--model', model, '--language', language, '--device', device, '--out', outPath];
    if (options?.prompt && String(options.prompt).trim()) {
      try {
        const pf = path.join(app.getPath('temp'), 'blackbone-prompt-' + Date.now() + '.txt');
        fs.writeFileSync(pf, String(options.prompt).slice(0, 900), 'utf8');
        args.push('--prompt-file', pf);
      } catch (_) {}
    }
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let finalResult = null;
    let stderrBuf = '';
    child.stdout.on('data', (chunk) => {
      const lines = chunk.toString('utf8').split('\n').filter(Boolean);
      for (const line of lines) {
        try {
          const msg = JSON.parse(line);
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('whisper:progress', msg);
          }
          if (msg.status === 'done' || msg.status === 'error') finalResult = msg;
        } catch (_) {}
      }
    });
    child.stderr.on('data', (c) => { stderrBuf += c.toString('utf8'); });
    child.on('error', (err) => {
      resolve({ ok: false, error: `Python: ${err.message}` });
    });
    child.on('close', (code) => {
      if (finalResult && finalResult.status === 'done') {
        resolve({
          ok: true,
          text: finalResult.text || '',
          language: finalResult.language,
          model: finalResult.model,
          segments: finalResult.segments || [],
          words: finalResult.words || [],
        });
      } else {
        resolve({
          ok: false,
          error: (finalResult && finalResult.message) || stderrBuf.slice(0, 500) || `exit ${code}`,
        });
      }
    });
  });
});

const whisperPrefetching = new Map(); // modello -> promise: mai due download dello stesso modello insieme
ipcMain.handle('whisper:prefetch', (_e, options) => {
  const mk = ['base', 'small', 'medium', 'large'].includes(options?.model) ? options.model : 'small';
  if (!whisperPrefetching.has(mk)) {
    const pr = runPrefetch(options).finally(() => whisperPrefetching.delete(mk));
    whisperPrefetching.set(mk, pr);
  }
  return whisperPrefetching.get(mk);
});
async function runPrefetch(options) {
  const script = getTranscribeScript();
  if (!fs.existsSync(script)) return { ok: false, error: 'Script transcribe.py non trovato.' };
  const model = ['base', 'small', 'medium', 'large'].includes(options?.model) ? options.model : 'small';
  const python = findPython();
  return new Promise((resolve) => {
    const child = spawn(python, [script, '--prefetch', '--model', model], { cwd: path.dirname(script), env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' } });
    let last = null, err = '';
    child.stdout.on('data', (chunk) => {
      chunk.toString('utf8').split('\n').filter(Boolean).forEach((line) => {
        try {
          const msg = JSON.parse(line);
          if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('whisper:progress', msg);
          if (msg.status === 'done' || msg.status === 'error') last = msg;
        } catch (_) {}
      });
    });
    child.stderr.on('data', (c) => { err += c.toString('utf8'); });
    child.on('error', (e) => resolve({ ok: false, error: `Python: ${e.message}` }));
    child.on('close', (code) => resolve(last && last.status === 'done' ? { ok: true, model } : { ok: false, error: (last && last.message) || err.slice(-300) || `exit ${code}` }));
  });
}

ipcMain.handle('whisper:check', async () => {
  const python = findPython();
  return new Promise((resolve) => {
    const child = spawn(python, ['-c', 'import whisper, torch; print("ok")'], {
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let out = '', err = '';
    child.stdout.on('data', (c) => { out += c.toString(); });
    child.stderr.on('data', (c) => { err += c.toString(); });
    child.on('error', (e) => resolve({ ok: false, error: e.message }));
    child.on('close', (code) => {
      resolve({ ok: code === 0 && out.includes('ok'), error: code === 0 ? null : (err || out || `exit ${code}`) });
    });
  });
});



// ---------- DiffSinger / neural singing ----------

function resolveCkptPath() {
  if (process.env.BB_DIFFSINGER_CKPT && fs.existsSync(process.env.BB_DIFFSINGER_CKPT)) {
    return process.env.BB_DIFFSINGER_CKPT;
  }
  const root = path.join(__dirname, '..');
  const bb = path.join(root, '.bb_ckpt');
  try {
    if (fs.existsSync(bb)) {
      const p = fs.readFileSync(bb, 'utf8').trim();
      if (p && fs.existsSync(p)) return p;
    }
  } catch (_) {}
  const info = path.join(root, 'python', 'checkpoints', 'checkpoint_info.json');
  try {
    if (fs.existsSync(info)) {
      const j = JSON.parse(fs.readFileSync(info, 'utf8'));
      if (j.path && fs.existsSync(j.path)) return j.path;
    }
  } catch (_) {}
  const dir = path.join(root, 'python', 'checkpoints');
  try {
    if (fs.existsSync(dir)) {
      const walk = (d) => {
        for (const name of fs.readdirSync(d)) {
          const full = path.join(d, name);
          const st = fs.statSync(full);
          if (st.isDirectory()) {
            const hit = walk(full);
            if (hit) return hit;
          } else if (/\.(ckpt|pt|pth)$/i.test(name) && !/optimizer/i.test(name)) {
            return full;
          }
        }
        return null;
      };
      return walk(dir);
    }
  } catch (_) {}
  return null;
}

function getNeuralScript() {
  const devPath = path.join(__dirname, '..', 'python', 'neural_sing.py');
  const prodPath = path.join(process.resourcesPath || '', 'python', 'neural_sing.py');
  if (fs.existsSync(devPath)) return devPath;
  if (fs.existsSync(prodPath)) return prodPath;
  return devPath;
}

ipcMain.handle('neural:sing', async (_e, options) => {
  const score = options?.score;
  if (!score || !Array.isArray(score.notes) || !score.notes.length) {
    return { ok: false, error: 'Nessuna nota da sintetizzare.' };
  }
  const script = getNeuralScript();
  if (!fs.existsSync(script)) {
    return { ok: false, error: 'neural_sing.py non trovato.' };
  }
  const outDir = path.join(app.getPath('temp'), 'blackbone-neural');
  fs.mkdirSync(outDir, { recursive: true });
  const outWav = path.join(outDir, 'render_' + Date.now() + '.wav');
  const scorePath = path.join(outDir, 'score_' + Date.now() + '.json');
  const payload = { ...score, out: outWav };
  fs.writeFileSync(scorePath, JSON.stringify(payload), 'utf8');

  const python = findPython();
  const allowFallback = options?.allowFallback !== false;

  return new Promise((resolve) => {
    const args = [script, '--score', scorePath, '--out', outWav];
    if (allowFallback) args.push('--allow-fallback');
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8', BB_NEURAL_FALLBACK: allowFallback ? '1' : '0', BB_DIFFSINGER_CKPT: resolveCkptPath() || process.env.BB_DIFFSINGER_CKPT || '' },
    });
    let finalResult = null;
    let stderrBuf = '';
    child.stdout.on('data', (chunk) => {
      const lines = chunk.toString('utf8').split('\n').filter(Boolean);
      for (const line of lines) {
        try {
          const msg = JSON.parse(line);
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('neural:progress', msg);
          }
          if (msg.status === 'done' || msg.status === 'error') finalResult = msg;
        } catch (_) {}
      }
    });
    child.stderr.on('data', (c) => { stderrBuf += c.toString('utf8'); });
    child.on('error', (err) => resolve({ ok: false, error: err.message }));
    child.on('close', (code) => {
      if (finalResult && finalResult.status === 'done' && finalResult.wav) {
        resolve({ ok: true, wav: finalResult.wav, engine: finalResult.engine || 'unknown', reasons: finalResult.reasons || [], message: finalResult.message, log: finalResult.log });
      } else {
        resolve({
          ok: false,
          error: (finalResult && finalResult.message) || stderrBuf.slice(0, 600) || `exit ${code}`,
        });
      }
    });
  });
});

ipcMain.handle('neural:status', async () => {
  const script = getNeuralScript();
  const python = findPython();
  return new Promise((resolve) => {
    if (!fs.existsSync(script)) {
      resolve({ ok: false, error: 'neural_sing.py missing', script: null });
      return;
    }
    const child = spawn(python, [script, '--status-only'], {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let final = null;
    let stderr = '';
    child.stdout.on('data', (chunk) => {
      chunk.toString('utf8').split('\n').filter(Boolean).forEach(line => {
        try {
          const msg = JSON.parse(line);
          if (msg.status === 'env' || msg.status === 'done') final = msg;
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.send('neural:progress', msg);
          }
        } catch (_) {}
      });
    });
    child.stderr.on('data', c => { stderr += c.toString(); });
    child.on('error', e => resolve({ ok: false, error: e.message }));
    child.on('close', () => {
      resolve({
        ok: true,
        env: (final && final.env) || null,
        message: final && final.message,
        log: final && final.env && final.env.log_path,
        stderr: stderr.slice(0, 500),
        script,
        python,
      });
    });
  });
});

ipcMain.handle('shell:open-external', async (_e, url) => {
  try {
    if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) {
      return { ok: false, error: 'URL non valido' };
    }
    await shell.openExternal(url);
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});


// ---------- Model / checkpoint download ----------
ipcMain.handle('model:download', async (_e, options) => {
  const kind = options?.kind || 'checkpoint';
  const python = findPython();
  const script = path.join(__dirname, '..', 'python', 'fetch_checkpoint.py');
  if (!fs.existsSync(script)) {
    return { ok: false, error: 'fetch_checkpoint.py mancante' };
  }
  return new Promise((resolve) => {
    const args = [script];
    if (options?.repo) args.push('--repo', options.repo);
    if (options?.package) args.push('--package', options.package);
    else args.push('--package', 'opencpop');
    const child = spawn(python, args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let out = '', err = '';
    child.stdout.on('data', c => {
      out += c.toString();
      const lines = c.toString().split('\n').filter(Boolean);
      lines.forEach(line => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('model:progress', { message: line });
        }
      });
    });
    child.stderr.on('data', c => { err += c.toString(); });
    child.on('error', e => resolve({ ok: false, error: e.message }));
    child.on('close', code => {
      const infoPath = path.join(__dirname, '..', 'python', 'checkpoints', 'checkpoint_info.json');
      let info = null;
      try {
        if (fs.existsSync(infoPath)) info = JSON.parse(fs.readFileSync(infoPath, 'utf8'));
      } catch (_) {}
      if (code === 0 && info && info.path) {
        process.env.BB_DIFFSINGER_CKPT = info.path;
        resolve({ ok: true, info, log: out.slice(-500) });
      } else {
        resolve({ ok: false, error: err.slice(0, 400) || out.slice(-400) || `exit ${code}`, log: out.slice(-800) });
      }
    });
  });
});

ipcMain.handle('model:list-local', async () => {
  const dir = path.join(__dirname, '..', 'python', 'checkpoints');
  const out = [];
  try {
    if (fs.existsSync(dir)) {
      for (const f of fs.readdirSync(dir)) {
        const full = path.join(dir, f);
        const st = fs.statSync(full);
        if (st.isFile()) out.push({ name: f, path: full, size: st.size });
      }
    }
  } catch (_) {}
  const infoPath = path.join(dir, 'checkpoint_info.json');
  let info = null;
  try { if (fs.existsSync(infoPath)) info = JSON.parse(fs.readFileSync(infoPath, 'utf8')); } catch (_) {}
  return { files: out, info, ckptEnv: process.env.BB_DIFFSINGER_CKPT || null };
});


ipcMain.handle('model:import-local', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Seleziona checkpoint DiffSinger',
    filters: [
      { name: 'Checkpoint', extensions: ['ckpt', 'pt', 'pth', 'safetensors'] },
      { name: 'All', extensions: ['*'] }
    ],
    properties: ['openFile']
  });
  if (res.canceled || !res.filePaths.length) return { ok: false, cancelled: true };
  const src = res.filePaths[0];
  const dir = path.join(__dirname, '..', 'python', 'checkpoints');
  fs.mkdirSync(dir, { recursive: true });
  const base = path.basename(src);
  const dest = path.join(dir, base);
  try {
    fs.copyFileSync(src, dest);
  } catch (e) {
    // if copy fails (e.g. different drives issues), use original path
    process.env.BB_DIFFSINGER_CKPT = src;
    const info = { repo: 'local', file: base, path: src, note: 'local import (path originale)' };
    fs.writeFileSync(path.join(dir, 'checkpoint_info.json'), JSON.stringify(info, null, 2));
    return { ok: true, info, copied: false };
  }
  process.env.BB_DIFFSINGER_CKPT = dest;
  const info = { repo: 'local', file: base, path: dest, note: 'local import' };
  fs.writeFileSync(path.join(dir, 'checkpoint_info.json'), JSON.stringify(info, null, 2));
  // also write .bb_ckpt for start.bat
  try { fs.writeFileSync(path.join(__dirname, '..', '.bb_ckpt'), dest); } catch (_) {}
  return { ok: true, info, copied: true };
});

/* ===================== RVC: motore interno (python/rvc_engine), niente Applio ===================== */
const rvcRoot = () => {
  const d = path.join(app.getPath('userData'), 'rvc');
  fs.mkdirSync(path.join(d, 'models'), { recursive: true });
  fs.mkdirSync(path.join(d, 'weights'), { recursive: true });
  return d;
};
const safeName = (s) => String(s || '').trim().replace(/[^\w\-. ]+/g, '_').replace(/\s+/g, '_').slice(0, 60);
let rvcProc = null, rvcBuf = '', rvcSeq = 0, rvcReady = null;
const rvcPending = new Map();

function listRvcModels() {
  const base = path.join(rvcRoot(), 'models');
  const out = [];
  try {
    for (const name of fs.readdirSync(base)) {
      const d = path.join(base, name);
      if (!fs.statSync(d).isDirectory()) continue;
      const files = fs.readdirSync(d);
      const pth = files.find(f => /\.pth$/i.test(f));
      const idx = files.find(f => /\.index$/i.test(f));
      if (pth) out.push({ name, pth: path.join(d, pth), index: idx ? path.join(d, idx) : '' });
    }
  } catch (_) {}
  return out;
}
function rvcEmit(msg) {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('rvc:progress', msg);
}
function rvcFailAll(err) {
  for (const [, p] of rvcPending) p.resolve({ ok: false, error: err });
  rvcPending.clear();
}

function rvcStart() {
  if (rvcProc) return rvcReady;
  const script = path.join(__dirname, '..', 'python', 'rvc_engine', 'server.py');
  if (!fs.existsSync(script)) return Promise.resolve(false);
  const child = spawn(findPython(), [script], {
    cwd: path.dirname(script),
    env: Object.assign({}, process.env, {
      PYTHONUNBUFFERED: '1',
      PYTHONIOENCODING: 'utf-8',
      BB_RVC_WEIGHTS: path.join(rvcRoot(), 'weights')
    })
  });
  rvcProc = child;
  rvcBuf = '';
  rvcReady = new Promise((resolve) => {
    let done = false;
    const fin = (v) => { if (!done) { done = true; resolve(v); } };
    child.stdout.on('data', (chunk) => {
      rvcBuf += chunk.toString('utf8');
      let i;
      while ((i = rvcBuf.indexOf('\n')) >= 0) {
        const line = rvcBuf.slice(0, i).trim();
        rvcBuf = rvcBuf.slice(i + 1);
        if (!line) continue;
        let m;
        try { m = JSON.parse(line); } catch (_) { continue; }
        if (m.event === 'ready') { fin(true); continue; }
        if (m.event === 'progress') { rvcEmit({ line: m.message }); continue; }
        const p = rvcPending.get(m.id);
        if (p) { rvcPending.delete(m.id); p.resolve(m); }
      }
    });
    child.stderr.on('data', (c) => {
      const t = c.toString('utf8').trim();
      if (t) rvcEmit({ line: t.slice(-300) });
    });
    child.on('error', (e) => { rvcProc = null; rvcFailAll(e.message); fin(false); });
    child.on('close', () => {
      rvcProc = null;
      rvcFailAll('Il motore RVC si e\u2019 fermato. Riprova.');
      fin(false);
    });
  });
  return rvcReady;
}

function autoInstallRvc() {
  const out = [];
  try {
    const dstRoot = rvcRoot();
    const seen = new Set();
    const roots = [
      path.join(os.homedir(), 'Downloads'),
      path.join(os.homedir(), 'Downloads', 'BlackboneModels', 'rvc')
    ];
    const skipDir = /(^|[\\/])(\.venv|node_modules|site-packages|\.git|__pycache__|dist|build)([\\/]|$)/i;
    const visit = (d, depth) => {
      if (!fs.existsSync(d) || depth > 6 || skipDir.test(d)) return;
      let entries;
      try { entries = fs.readdirSync(d, { withFileTypes: true }); } catch (_) { return; }
      for (const ent of entries) {
        const full = path.join(d, ent.name);
        let st; try { st = fs.statSync(full); } catch (_) { continue; }
        if (st.isDirectory()) { if (!skipDir.test(full)) visit(full, depth + 1); continue; }
        if (!/\.pth$/i.test(ent.name)) continue;
        if (st.size < 1048576) continue;
        try {
          const fd = fs.openSync(full, 'r');
          const head = Buffer.alloc(2);
          fs.readSync(fd, head, 0, 2, 0);
          fs.closeSync(fd);
          if (head[0] !== 0x50 || head[1] !== 0x4b) continue;
        } catch (_) { continue; }
        let name = ent.name.replace(/\.pth$/i, '');
        if (/^model$/i.test(name)) {
          let parent = path.basename(d);
          if (/^(rvc|models|downloads)$/i.test(parent)) parent = 'voce';
          name = parent;
        }
        const key = name.toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        const dst = path.join(dstRoot, name);
        try {
          if (!fs.existsSync(path.join(dst, 'model.pth'))) {
            fs.mkdirSync(dst, { recursive: true });
            fs.copyFileSync(full, path.join(dst, 'model.pth'));
            const idx = full.replace(/\.pth$/i, '.index');
            if (fs.existsSync(idx)) fs.copyFileSync(idx, path.join(dst, 'model.index'));
            out.push(name);
          }
        } catch (_) {}
      }
    };
    for (const d of roots) visit(d, 0);
  } catch (_) {}
  return out;
}

ipcMain.handle('rvc:state', async () => {
  try { autoInstallRvc(); return { ok: true, models: listRvcModels(), root: rvcRoot() }; }
  catch (e) { return { ok: false, error: e.message }; }
});
ipcMain.handle('rvc:import', async (_e, o) => {
  try {
    if (!o || !o.pth || !fs.existsSync(o.pth)) return { ok: false, error: 'File .pth non trovato.' };
    const fd = fs.openSync(o.pth, 'r');
    const head = Buffer.alloc(4);
    fs.readSync(fd, head, 0, 4, 0);
    fs.closeSync(fd);
    if (head[0] !== 0x50 || head[1] !== 0x4b) {
      return { ok: false, error: 'Questo file non e un modello RVC .pth. I file VOCALOID (.ddb/.ddi/.vvd) sono un formato chiuso e cifrato: non si possono importare.' };
    }
    const name = safeName(o.name || path.basename(o.pth, path.extname(o.pth))) || 'voce';
    const d = path.join(rvcRoot(), 'models', name);
    fs.mkdirSync(d, { recursive: true });
    for (const f of fs.readdirSync(d)) if (/\.(pth|index)$/i.test(f)) fs.unlinkSync(path.join(d, f));
    fs.copyFileSync(o.pth, path.join(d, path.basename(o.pth)));
    if (o.index && fs.existsSync(o.index)) fs.copyFileSync(o.index, path.join(d, path.basename(o.index)));
    return { ok: true, name, models: listRvcModels() };
  } catch (e) { return { ok: false, error: e.message }; }
});
ipcMain.handle('rvc:delete', async (_e, name) => {
  try {
    fs.rmSync(path.join(rvcRoot(), 'models', safeName(name)), { recursive: true, force: true });
    return { ok: true, models: listRvcModels() };
  } catch (e) { return { ok: false, error: e.message }; }
});
ipcMain.handle('rvc:call', async (_e, msg) => {
  const ok = await rvcStart();
  if (!ok || !rvcProc) {
    return { ok: false, error: 'Non riesco ad avviare il motore RVC (python/rvc_engine/server.py).' };
  }
  const id = ++rvcSeq;
  return new Promise((resolve) => {
    rvcPending.set(id, { resolve });
    try { rvcProc.stdin.write(JSON.stringify(Object.assign({}, msg, { id })) + '\n'); }
    catch (e) { rvcPending.delete(id); resolve({ ok: false, error: e.message }); }
  });
});
app.on('before-quit', () => { try { if (rvcProc) rvcProc.kill(); } catch (_) {} });
/* ===================== DiffSinger: allenamento voci (python/ds_train.py) ===================== */
let dsProc = null, dsSeq = 0;
const dsPending = new Map();

function dsEmit(msg) {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('ds:progress', msg);
}

function dsRun(args) {
  const script = path.join(__dirname, '..', 'python', 'ds_train.py');
  if (!fs.existsSync(script)) return Promise.resolve({ ok: false, error: 'python/ds_train.py non trovato.' });
  const id = ++dsSeq;
  return new Promise((resolve) => {
    const child = spawn(findPython(), [script].concat(args), {
      cwd: path.dirname(script),
      env: Object.assign({}, process.env, { PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' })
    });
    dsProc = child;
    let buf = '', last = null;
    child.stdout.on('data', (chunk) => {
      buf += chunk.toString('utf8');
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (!line) continue;
        let m;
        try { m = JSON.parse(line); } catch (_) { continue; }
        if (m.status === 'progress') { dsEmit({ id, line: m.message, progress: m.progress }); continue; }
        last = m;
      }
    });
    child.stderr.on('data', (c) => {
      const t = c.toString('utf8').trim();
      if (t) dsEmit({ id, line: t.slice(-300) });
    });
    child.on('error', (e) => { dsProc = null; resolve({ ok: false, error: e.message }); });
    child.on('close', () => {
      dsProc = null;
      if (last) resolve(last);
      else resolve({ ok: false, error: 'Il processo di allenamento non ha risposto.' });
    });
  });
}

ipcMain.handle('ds:status', async () => dsRun(['status']));

const MODELS_DIR = path.join(os.homedir(), 'Downloads', 'BlackboneModels');

function scanModels() {
  const out = { dir: MODELS_DIR, rvc: [], banks: [], exists: fs.existsSync(MODELS_DIR) };
  const addRvc = (name, pth, index) => {
    if (!out.rvc.some(x => x.name === name)) out.rvc.push({ name, pth, index: index || '' });
  };
  const scanDir = (dir, deep) => {
    if (!fs.existsSync(dir)) return;
    for (const f of fs.readdirSync(dir)) {
      const full = path.join(dir, f);
      let st; try { st = fs.statSync(full); } catch (_) { continue; }
      if (st.isFile() && /\.pth$/i.test(f)) {
        const idx = full.replace(/\.pth$/i, '.index');
        addRvc(f.replace(/\.pth$/i, ''), full, fs.existsSync(idx) ? idx : '');
      } else if (st.isDirectory()) {
        const pth = path.join(full, 'model.pth');
        if (fs.existsSync(pth)) {
          const idx = path.join(full, 'model.index');
          addRvc(f, pth, fs.existsSync(idx) ? idx : '');
        } else if (deep) scanDir(full, false);
      }
    }
  };
  try {
    scanDir(path.join(MODELS_DIR, 'rvc'), true);
    scanDir(path.join(os.homedir(), 'Downloads'), false);   // auto-scan: l'utente non sposta nulla
    const bDir = path.join(MODELS_DIR, 'voicebanks');
    if (fs.existsSync(bDir)) {
      for (const f of fs.readdirSync(bDir)) {
        const full = path.join(bDir, f);
        let st; try { st = fs.statSync(full); } catch (_) { continue; }
        if (st.isDirectory()) out.banks.push({ name: f, path: full, kind: 'dir' });
        else if (/\.(zip|svpk|bbvox)$/i.test(f)) out.banks.push({ name: f, path: full, kind: 'zip' });
      }
    }
    // voicebank perse anche in Downloads (zip/svpk/bbvox)
    const dl = path.join(os.homedir(), 'Downloads');
    if (fs.existsSync(dl)) {
      for (const f of fs.readdirSync(dl)) {
        if (/\.(zip|svpk|bbvox)$/i.test(f)) out.banks.push({ name: f, path: path.join(dl, f), kind: 'zip' });
      }
    }
    // DiffSinger inglese (personaggi OpenUtau ONNX in diffsinger_en/)
    const enDir = path.join(MODELS_DIR, 'diffsinger_en');
    const findChar = (d, depth) => {
      if (!fs.existsSync(d) || depth > 3) return null;
      if (fs.existsSync(path.join(d, 'dsmain', 'acoustic.onnx'))) return d;
      let entries; try { entries = fs.readdirSync(d, { withFileTypes: true }); } catch (_) { return null; }
      for (const e of entries) {
        if (!e.isDirectory()) continue;
        const r = findChar(path.join(d, e.name), depth + 1);
        if (r) return r;
      }
      return null;
    };
    if (fs.existsSync(enDir)) {
      for (const f of fs.readdirSync(enDir)) {
        const full = path.join(enDir, f);
        let st; try { st = fs.statSync(full); } catch (_) { continue; }
        if (!st.isDirectory()) continue;
        const root = findChar(full, 0);
        if (root) out.banks.push({ name: f, path: root, kind: 'dsen' });
      }
    }
  } catch (e) { out.error = e.message; }
  return out;
}

function httpGet(url, redirects = 5) {
  return new Promise((resolve, reject) => {
    const https = require('https');
    const http = require('http');
    const lib = url.startsWith('http://') ? http : https;
    const req = lib.get(url, { headers: { 'User-Agent': 'BlackboneMusic/1.0' } }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
        res.resume();
        resolve(httpGet(res.headers.location, redirects - 1));
        return;
      }
      if (res.statusCode !== 200) { res.resume(); reject(new Error('HTTP ' + res.statusCode)); return; }
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve(Buffer.concat(chunks)));
    });
    req.on('error', reject);
    req.setTimeout(20000, () => { req.destroy(new Error('timeout')); });
  });
}

ipcMain.handle('models:websearch', async (_e, query) => {
  const q = String(query || '').trim();
  if (!q) return { ok: true, results: [] };
  const out = [];
  try {
    const buf = await httpGet('https://huggingface.co/api/models?search=' + encodeURIComponent(q) + '&limit=24&full=false');
    const list = JSON.parse(buf.toString('utf8'));
    const arr = (Array.isArray(list) ? list : []).slice(0, 12);
    const details = await Promise.all(arr.map(async (m) => {
      const id = m.id || m.modelId;
      try {
        const b = await httpGet('https://huggingface.co/api/models/' + id);
        const j = JSON.parse(b.toString('utf8'));
        const pth = (j.siblings || []).map(s => s.rfilename).filter(f => /\.pth$/i.test(f));
        const pick = pth.find(f => !/^(G_|D_|opt)/i.test(f)) || pth[0];
        if (!pick) return null;
        return { name: id, file: pick, url: 'https://huggingface.co/' + id + '/resolve/main/' + pick, page: 'https://huggingface.co/' + id, downloads: m.downloads || 0, source: 'HuggingFace' };
      } catch (_) { return null; }
    }));
    details.filter(Boolean).forEach(d => out.push(d));
  } catch (e) { out.push({ name: 'HuggingFace non raggiungibile', url: '', error: e.message, source: 'error' }); }
  try {
    const buf = await httpGet('https://api.github.com/search/repositories?q=' + encodeURIComponent(q + ' rvc voicebank') + '&per_page=8');
    const j = JSON.parse(buf.toString('utf8'));
    (j.items || []).forEach((r) => {
      out.push({ name: r.full_name, url: r.html_url, downloads: r.stargazers_count || 0, source: 'GitHub' });
    });
  } catch (_) {}
  return { ok: true, results: out };
});

ipcMain.handle('models:download', async (_e, item) => {
  try {
    if (!item || !item.url) return { ok: false, error: 'URL mancante' };
    let url = item.url;
    let name = (item.name || 'modello').replace(/[\/\\]/g, '_');
    // pagina HuggingFace -> trova il file .pth reale
    if (/huggingface\.co\/[^/]+\/[^/]+$/.test(url)) {
      const id = url.replace('https://huggingface.co/', '');
      const buf = await httpGet('https://huggingface.co/api/models/' + id);
      const j = JSON.parse(buf.toString('utf8'));
      const sib = (j.siblings || []).map(s => s.rfilename).filter(f => /\.pth$/i.test(f));
      const pick = sib.find(f => !/^(G_|D_|opt)/i.test(f)) || sib[0];
      if (!pick) return { ok: false, error: 'nessun file .pth in ' + id };
      url = 'https://huggingface.co/' + id + '/resolve/main/' + pick;
      name = pick.replace(/\.pth$/i, '');
    }
    const dir = path.join(os.homedir(), 'Downloads', 'BlackboneModels', 'rvc', name);
    fs.mkdirSync(dir, { recursive: true });
    const buf = await httpGet(url);
    if (buf.length < 200000) return { ok: false, error: 'file troppo piccolo (' + buf.length + ' byte), forse non è un .pth' };
    fs.writeFileSync(path.join(dir, 'model.pth'), buf);
    // installa subito nella cartella dell'app
    const dst = path.join(app.getPath('userData'), 'rvc', 'models', name);
    fs.mkdirSync(dst, { recursive: true });
    fs.copyFileSync(path.join(dir, 'model.pth'), path.join(dst, 'model.pth'));
    return { ok: true, dir: dst, bytes: buf.length, name };
  } catch (e) { return { ok: false, error: e.message }; }
});

ipcMain.handle('models:list', async () => scanModels());

ipcMain.handle('models:install-all', async () => {
  const r = scanModels();
  let n = 0, err = '';
  for (const m of r.rvc) {
    try {
      const dst = path.join(app.getPath('userData'), 'rvc', 'models', m.name);
      fs.mkdirSync(dst, { recursive: true });
      fs.copyFileSync(m.pth, path.join(dst, 'model.pth'));
      if (m.index && fs.existsSync(m.index)) fs.copyFileSync(m.index, path.join(dst, 'model.index'));
      n++;
    } catch (e) { err = e.message; }
  }
  return { ok: n > 0 || !err, installed: n, error: err };
});

ipcMain.handle('models:install-rvc', async (_e, item) => {
  try {
    if (!item || !item.pth || !fs.existsSync(item.pth)) return { ok: false, error: 'file .pth non trovato' };
    const dstDir = path.join(app.getPath('userData'), 'rvc', 'models', item.name || 'modello');
    fs.mkdirSync(dstDir, { recursive: true });
    fs.copyFileSync(item.pth, path.join(dstDir, 'model.pth'));
    if (item.index && fs.existsSync(item.index)) fs.copyFileSync(item.index, path.join(dstDir, 'model.index'));
    return { ok: true, dir: dstDir, name: item.name };
  } catch (e) { return { ok: false, error: e.message }; }
});

ipcMain.handle('models:open', async () => {
  try { fs.mkdirSync(MODELS_DIR, { recursive: true }); return shell.openPath(MODELS_DIR); }
  catch (e) { return e.message; }
});

ipcMain.handle('world:render', async (_e, opts) => {
  const script = path.join(__dirname, '..', 'python', 'world_render.py');
  if (!fs.existsSync(script)) return { ok: false, error: 'world_render.py mancante' };
  const out = (opts && opts.out) || path.join(os.tmpdir(), 'bb-world-' + Date.now() + '.wav');
  const dir = opts && opts.dir;
  const scorePath = opts && opts.score;
  if (!dir || !scorePath) return { ok: false, error: 'dir/score mancanti' };
  return new Promise((resolve) => {
    const args = [script, '--bank', dir, '--score', scorePath, '--out', out];
    if (opts.bin) args.push('--bin', opts.bin);
    if (opts.man) args.push('--man', opts.man);
    const child = spawn(findPython(), args, {
      cwd: path.dirname(script),
      env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
    });
    let outBuf = '', errBuf = '';
    child.stdout.on('data', c => { outBuf += c.toString(); });
    child.stderr.on('data', c => { errBuf += c.toString(); });
    child.on('error', e => resolve({ ok: false, error: e.message }));
    child.on('close', code => {
      const lines = outBuf.trim().split('\n').filter(Boolean);
      try {
        const msg = JSON.parse(lines[lines.length - 1]);
        if (msg.status === 'done') resolve({ ok: true, wav: out, seconds: msg.seconds, notes: msg.notes, missing: msg.missing || [], engine: 'world' });
        else resolve({ ok: false, error: msg.message || ('exit ' + code) });
      } catch (_) {
        resolve({ ok: false, error: errBuf.slice(0, 500) || ('exit ' + code) });
      }
    });
  });
});
ipcMain.handle('ds:cmd', async (_e, args) => dsRun(Array.isArray(args) ? args : []));
app.on('before-quit', () => { try { if (dsProc) dsProc.kill(); } catch (_) {} });
app.whenReady().then(createWindow);

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
