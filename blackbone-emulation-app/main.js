const { app, BrowserWindow, ipcMain, dialog, protocol, net, shell } = require("electron");
const { pathToFileURL } = require("url");
protocol.registerSchemesAsPrivileged([{ scheme: "bb", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true, bypassCSP: true } }]);
const path = require("path"), fs = require("fs"), { spawn } = require("child_process");
const S = require("./systems.js");
const WIN = process.platform === "win32";
const UA = "BlackBoneEmulation/1.0";
const ud = (...p) => path.join(app.getPath("userData"), ...p);
const cfgFile = () => ud("config.json");
const load = () => { try { return Object.assign({ folders: [], exe: {}, bios: {} }, JSON.parse(fs.readFileSync(cfgFile()))); } catch { return { folders: [], exe: {}, bios: {} }; } };
const save = c => { fs.mkdirSync(path.dirname(cfgFile()), { recursive: true }); fs.writeFileSync(cfgFile(), JSON.stringify(c, null, 2)); };
const norm = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const sys = id => S.find(x => x.id === id);
let win, cur = null, token = 0;
const allowed = new Set();
const say = (ch, ...a) => { try { win.webContents.send(ch, ...a); } catch {} };

/* ---------- libreria ROM ---------- */
function walk(dir, out = []) {
  let list = []; try { list = fs.readdirSync(dir, { withFileTypes: true }); } catch { return out; }
  for (const e of list) { const p = path.join(dir, e.name); e.isDirectory() ? walk(p, out) : out.push(p); }
  return out;
}
function detect(file) {
  const ext = path.extname(file).slice(1).toLowerCase();
  const parts = path.dirname(file).split(path.sep).map(norm).filter(Boolean);
  const byFolder = list => list.find(s => parts.some(p => p === norm(s.id) || p === norm(s.name) || (norm(s.name).length > 4 && p.includes(norm(s.name)))));
  const byExt = S.filter(s => s.ext.includes(ext));
  if (byExt.length === 1) return byExt[0];
  if (byExt.length > 1) return byFolder(byExt) || null;
  return ["zip", "7z", "bin", "rom"].includes(ext) ? byFolder(S) || null : null;
}
function scan() {
  const games = [];
  for (const f of load().folders) for (const p of walk(f)) {
    const s = detect(p); if (!s) continue;
    games.push({ path: p, sys: s.id, name: path.basename(p, path.extname(p)).replace(/\s*[\(\[].*?[\)\]]/g, "").trim() });
  }
  return games.sort((a, b) => a.name.localeCompare(b.name));
}

/* ---------- download / estrazione ---------- */
async function dl(url, dest, prog) {
  const r = await net.fetch(url, { headers: { "user-agent": UA } });
  if (!r.ok) throw new Error("HTTP " + r.status + " su " + url);
  const total = +r.headers.get("content-length") || 0; let n = 0;
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  const out = fs.createWriteStream(dest), rd = r.body.getReader();
  for (;;) {
    const { done, value } = await rd.read(); if (done) break;
    if (!out.write(value)) await new Promise(k => out.once("drain", k));
    n += value.length; if (prog && total) prog(Math.round(n / total * 100));
  }
  await new Promise(k => out.end(k));
}
const x7 = () => require("7zip-bin").path7za.replace("app.asar" + path.sep, "app.asar.unpacked" + path.sep);
const extract = (file, dir) => new Promise((ok, ko) => {
  fs.mkdirSync(dir, { recursive: true });
  const p = spawn(x7(), ["x", "-y", "-o" + dir, file], { windowsHide: true });
  p.on("error", ko); p.on("exit", c => c === 0 ? ok() : ko(new Error("estrazione fallita: " + path.basename(file))));
});
const findFile = (dir, re) => walk(dir).find(f => re.test(path.basename(f)));
async function gh(repo, re) {
  const r = await net.fetch(`https://api.github.com/repos/${repo}/releases?per_page=8`, { headers: { "user-agent": UA, accept: "application/vnd.github+json" } });
  if (!r.ok) throw new Error("GitHub non raggiungibile (" + r.status + ")");
  for (const rel of await r.json()) { const a = (rel.assets || []).find(a => re.test(a.name)); if (a) return a.browser_download_url; }
  throw new Error("Nessun pacchetto Windows trovato in " + repo);
}
async function dolphinUrl() {
  const t = await (await net.fetch("https://dolphin-emu.org/download/", { headers: { "user-agent": UA } })).text();
  const m = t.match(/https:\/\/dl\.dolphin-emu\.org\/releases\/[^"']+x64\.7z/) || t.match(/https:\/\/dl\.dolphin-emu\.org\/[^"']+x64\.7z/);
  if (!m) throw new Error("Link di Dolphin non trovato"); return m[0];
}

/* ---------- emulatori nativi (scaricati da fonti ufficiali) ---------- */
const EMU = {
  dolphin: { name: "Dolphin", url: dolphinUrl, exe: /^Dolphin\.exe$/i, args: r => ["-b", "-e", r], portable: "portable.txt" },
  pcsx2: { name: "PCSX2", url: () => gh("PCSX2/pcsx2", /windows.*x64.*Qt.*\.7z$/i), exe: /^pcsx2.*\.exe$/i, args: r => ["-batch", "--", r], portable: "portable.ini" },
  rpcs3: { name: "RPCS3", url: () => gh("RPCS3/rpcs3-binaries-win", /win64.*\.7z$/i), exe: /^rpcs3\.exe$/i, args: r => ["--no-gui", r] },
  cemu: { name: "Cemu", url: () => gh("cemu-project/Cemu", /windows.*x64.*\.zip$/i), exe: /^Cemu\.exe$/i, args: r => ["-g", r] },
  eden: { name: "Eden", url: () => gh("eden-emu/eden", /windows.*(amd64|x64).*\.(zip|7z)$/i), exe: /^eden\.exe$/i, args: r => ["-g", r] },
  azahar: { name: "Azahar", url: () => gh("azahar-emu/azahar", /windows.*\.(zip|7z)$/i), exe: /^azahar(-qt)?\.exe$/i, args: r => [r] },
  shadps4: { name: "shadPS4", url: () => gh("shadps4-emu/shadPS4", /win64.*\.zip$/i), exe: /^shadPS4\.exe$/i, args: r => ["-g", r] },
  vita3k: { name: "Vita3K", url: () => gh("Vita3K/Vita3K", /windows.*\.zip$/i), exe: /^Vita3K\.exe$/i, args: r => [r] },
  xemu: { name: "xemu", url: () => gh("xemu-project/xemu", /win.*release\.zip$/i), exe: /^xemu\.exe$/i, args: r => ["-dvd_path", r] },
  xenia: { name: "Xenia", url: () => gh("xenia-canary/xenia-canary-releases", /windows.*\.zip$/i), exe: /^xenia.*\.exe$/i, args: r => [r] },
  retroarch: { name: "RetroArch", url: async () => "https://buildbot.libretro.com/nightly/windows/x86_64/RetroArch.7z", exe: /^retroarch\.exe$/i, args: r => [r] }
};
async function install(id) {
  const E = EMU[id], dir = ud("emulators", id);
  let exe = fs.existsSync(dir) && findFile(dir, E.exe);
  if (exe) return exe;
  say("prog", `Scarico ${E.name}…`);
  const url = await E.url(), tmp = path.join(dir, "_dl" + path.extname(url));
  await dl(url, tmp, p => say("prog", `Scarico ${E.name}… ${p}%`));
  say("prog", `Installo ${E.name}…`);
  await extract(tmp, dir); fs.rmSync(tmp, { force: true });
  exe = findFile(dir, E.exe);
  if (!exe) throw new Error(`${E.name}: eseguibile non trovato dopo l'estrazione`);
  if (E.portable) fs.writeFileSync(path.join(path.dirname(exe), E.portable), "");
  return exe;
}
async function ensureCore(core, ra) {
  const dir = path.join(path.dirname(ra), "cores"), dll = path.join(dir, core + "_libretro.dll");
  if (fs.existsSync(dll)) return dll;
  say("prog", `Scarico il core ${core}…`);
  const z = path.join(dir, core + ".zip");
  await dl(`https://buildbot.libretro.com/nightly/windows/x86_64/latest/${core}_libretro.dll.zip`, z);
  await extract(z, dir); fs.rmSync(z, { force: true });
  if (!fs.existsSync(dll)) throw new Error("Core non disponibile: " + core);
  return dll;
}

/* ---------- avvio ---------- */
function stop() {
  token++;
  if (!cur) return;
  const c = cur; cur = null;
  try { if (WIN) spawn("taskkill", ["/PID", String(c.pid), "/T", "/F"], { windowsHide: true }); else process.kill(c.pid); } catch {}
}
function webQuery(s, rom) {
  const c = load(), u = f => { allowed.add(path.resolve(f)); return "bb://app/rom?p=" + encodeURIComponent(f); };
  const q = new URLSearchParams({ core: s.web, rom: u(rom), name: path.basename(rom, path.extname(rom)) });
  if (c.bios[s.id]) q.set("bios", u(c.bios[s.id]));
  return q.toString();
}
async function launchNative(s, rom, rect) {
  if (!WIN) return { ok: false, error: "Le console pesanti dentro la UI funzionano solo su Windows." };
  const my = ++token, c = load(), over = c.exe[s.id];
  let exe, args, cwd;
  try {
    if (over) { exe = over; args = [rom]; }
    else if (s.heavy) { exe = await install(s.heavy); args = EMU[s.heavy].args(rom); }
    else {
      const ra = await install("retroarch"), dll = await ensureCore(s.core, ra);
      if (c.bios[s.id]) { const sd = path.join(path.dirname(ra), "system"); fs.mkdirSync(sd, { recursive: true }); fs.copyFileSync(c.bios[s.id], path.join(sd, path.basename(c.bios[s.id]))); }
      exe = ra; args = ["-L", dll, rom];
    }
  } catch (e) { return { ok: false, error: e.message }; }
  if (my !== token) return { ok: true, cancelled: true };
  cwd = path.dirname(exe);
  say("prog", `Avvio ${s.name}…`);
  const child = spawn(exe, args, { cwd, stdio: "ignore", windowsHide: false });
  child.on("error", () => {});
  cur = { pid: child.pid, h: null, child };
  child.on("exit", () => { if (cur && cur.child === child) { cur = null; say("ended"); } });
  const embed = require("./embed.js"), parent = win.getNativeWindowHandle().readBigUInt64LE(0);
  for (let i = 0; i < 300; i++) {
    await new Promise(k => setTimeout(k, 300));
    if (my !== token || !cur) return { ok: true, cancelled: true };
    const h = embed.find(child.pid);
    if (h) { cur.h = h; embed.attach(h, parent, rect); say("prog", ""); return { ok: true, mode: "native" }; }
  }
  stop(); return { ok: false, error: `${s.name}: nessuna finestra comparsa entro 90 secondi.` };
}
async function play(id, rom, rect) {
  const s = sys(id); stop();
  if (s.mode === "web" && !load().exe[id]) return { ok: true, mode: "web", q: webQuery(s, rom) };
  if (s.mode === "none" && !load().exe[id]) return { ok: false, error: `${s.name} non ha ancora una soluzione integrata.` };
  return launchNative(s, rom, rect);
}

/* ---------- immagini vere delle console (Wikipedia) ---------- */
async function syncImages() {
  const dir = ud("img"); fs.mkdirSync(dir, { recursive: true });
  const todo = S.filter(s => !fs.readdirSync(dir).some(f => f.startsWith(s.id + ".")));
  let n = 0;
  const one = async s => {
    try {
      const r = await net.fetch("https://en.wikipedia.org/api/rest_v1/page/summary/" + encodeURIComponent(s.wiki.replace(/ /g, "_")), { headers: { "user-agent": UA } });
      if (!r.ok) return;
      const j = await r.json(), src = j.thumbnail && j.thumbnail.source; if (!src) return;
      const big = src.replace(/\/\d+px-/, "/800px-");
      const ext = (big.split("?")[0].match(/\.(png|jpe?g|webp|gif|svg)/i) || [".png"])[0].toLowerCase();
      let ri = await net.fetch(big, { headers: { "user-agent": UA } }); if (!ri.ok) ri = await net.fetch(src, { headers: { "user-agent": UA } });
      if (ri.ok) fs.writeFileSync(path.join(dir, s.id + ext), Buffer.from(await ri.arrayBuffer()));
    } catch {} finally { say("prog", `Immagini console ${++n}/${todo.length}`); }
  };
  for (let i = 0; i < todo.length; i += 4) await Promise.all(todo.slice(i, i + 4).map(one));
  say("prog", ""); say("imgdone");
}
async function installAll() {
  const errs = [];
  for (const id of Object.keys(EMU)) { try { await install(id); } catch (e) { errs.push(EMU[id].name + ": " + e.message); } }
  say("prog", ""); return errs;
}

/* ---------- IPC ---------- */
ipcMain.handle("cfg:get", load);
ipcMain.handle("cfg:set", (_, c) => { save(c); return c; });
ipcMain.handle("lib:games", scan);
ipcMain.handle("lib:add", async () => {
  const r = await dialog.showOpenDialog(win, { properties: ["openDirectory"] });
  if (r.canceled) return load();
  const c = load(); if (!c.folders.includes(r.filePaths[0])) c.folders.push(r.filePaths[0]); save(c); return c;
});
ipcMain.handle("lib:remove", (_, f) => { const c = load(); c.folders = c.folders.filter(x => x !== f); save(c); return c; });
ipcMain.handle("pick", async (_, kind) => { const r = await dialog.showOpenDialog(win, { properties: [kind === "dir" ? "openDirectory" : "openFile"] }); return r.canceled ? null : r.filePaths[0]; });
ipcMain.handle("play", (_, id, rom, rect) => play(id, rom, rect));
ipcMain.handle("stop", () => { stop(); });
ipcMain.handle("rect", (_, r) => { if (cur && cur.h) try { require("./embed.js").move(cur.h, r); } catch {} });
ipcMain.handle("emu:all", installAll);
ipcMain.handle("img:sync", syncImages);
ipcMain.handle("web", (_, q) => shell.openExternal("https://duckduckgo.com/?q=" + encodeURIComponent(q)));

/* ---------- protocollo bb:// (UI, ROM, immagini, cache di EmulatorJS) ---------- */
const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml" };
const STATIC = new Set(["/index.html", "/renderer.js", "/systems.js", "/player.html"]);
const hdr = (ext, type) => { const h = new Headers({ "access-control-allow-origin": "*", "cross-origin-opener-policy": "same-origin", "cross-origin-embedder-policy": "credentialless", "cross-origin-resource-policy": "cross-origin" }); if (type || MIME[ext]) h.set("content-type", type || MIME[ext]); return h; };
const serve = async (file, type) => { const r = await net.fetch(pathToFileURL(file).toString()); return new Response(r.body, { status: r.status, headers: hdr(path.extname(file).toLowerCase(), type) }); };
app.whenReady().then(() => {
  protocol.handle("bb", async req => {
    try {
      const u = new URL(req.url), p = decodeURIComponent(u.pathname);
      if (p === "/") return serve(path.join(__dirname, "index.html"));
      if (STATIC.has(p)) return serve(path.join(__dirname, p));
      if (p === "/rom") { const f = path.resolve(u.searchParams.get("p") || ""); return allowed.has(f) ? serve(f, "application/octet-stream") : new Response("", { status: 403 }); }
      if (p.startsWith("/img/")) {
        const id = p.slice(5).replace(/[^a-z0-9]/gi, "");
        const f = (fs.existsSync(ud("img")) && fs.readdirSync(ud("img")).find(x => x.startsWith(id + "."))), loc = path.join(__dirname, "images", id + ".png");
        if (fs.existsSync(loc)) return serve(loc);
        return f ? serve(ud("img", f)) : new Response("", { status: 404 });
      }
      if (p.startsWith("/ejs/")) { // cache locale di EmulatorJS: dopo il primo uso funziona offline
        const rel = path.normalize(p.slice(5)).replace(/^(\.\.[\/\\])+/, ""), f = ud("ejs", rel);
        if (!fs.existsSync(f)) {
          const r = await net.fetch("https://cdn.emulatorjs.org/stable/data/" + rel.split(path.sep).join("/"), { headers: { "user-agent": UA } });
          if (!r.ok) return new Response("", { status: r.status });
          fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, Buffer.from(await r.arrayBuffer()));
        }
        const ext = path.extname(f).toLowerCase();
        return serve(f, MIME[ext] || "application/octet-stream");
      }
    } catch {}
    return new Response("", { status: 404 });
  });
  win = new BrowserWindow({ width: 1360, height: 860, minWidth: 980, minHeight: 620, backgroundColor: "#080a14", icon: path.join(__dirname, "build", "icon.png"),
    titleBarStyle: "hidden", titleBarOverlay: { color: "#080a14", symbolColor: "#9aa3c7", height: 44 },
    webPreferences: { preload: path.join(__dirname, "preload.js") } });
  win.setMenuBarVisibility(false); win.loadURL("bb://app/");
  win.webContents.once("did-finish-load", () => setTimeout(syncImages, 800));
});
app.on("before-quit", stop);
app.on("window-all-closed", () => app.quit());
