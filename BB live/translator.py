"""
BlackBone Live - Real-time translator (server side).

mic -> phrase detection -> [worker: Whisper -> translation -> XTTS voice] -> (optional RVC model) -> output device

Hooked into server.py with:   import translator; translator.register(app, dict(...))
"""
import base64
import collections
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd
from fastapi import APIRouter, Body, File, Form, UploadFile
from scipy.signal import butter, resample_poly, sosfilt

PORT = 7861
LANGS = {"en": "English", "it": "Italiano", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português",
         "ru": "Русский", "zh": "中文", "ja": "日本語", "ko": "한국어", "ar": "العربية", "tr": "Türkçe", "pl": "Polski",
         "nl": "Nederlands", "cs": "Čeština", "hu": "Magyar", "hi": "हिन्दी"}


WORKER_VER = "2026-11-song8"   # must match tr_worker.py


def register(app, ctx):
    Engine, SR, ROOT, logger = ctx["Engine"], ctx["SR"], ctx["ROOT"], ctx["logger"]
    MODELS, load_audio = ctx["MODELS"], ctx["load_audio"]
    VOICES = ROOT / "voices"; VOICES.mkdir(exist_ok=True)
    VPY = ROOT / "venv_tr" / "Scripts" / "python.exe"
    LOGF = ROOT / "tr_worker.log"
    r = APIRouter(prefix="/api/tr")

    class T:
        proc = None
        running = False
        stop = threading.Event()
        eng = None
        hist = []
        lvl = 0.0
        phase = "idle"       # idle | listening | speaking | translating | playing
        boot = ""            # text while the engine process is starting
        boot_err = ""
        err = ""
        busy = False
        playing = False
        cfg = {}

    # ---------------------------------------------------------------- worker
    def call(path, body=None, timeout=120):
        url = f"http://127.0.0.1:{PORT}{path}"
        if body is None:
            req = urllib.request.Request(url)
        else:
            req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as f:
            return json.loads(f.read())

    def call_stream(path, body, timeout=300):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def worker_alive():
        try:
            return call("/status", timeout=2)
        except Exception:
            return None

    def installed():
        sp = ROOT / "venv_tr" / "Lib" / "site-packages"
        return VPY.exists() and (sp / "TTS").is_dir() and (sp / "faster_whisper").is_dir()

    def log_tail(n=6):
        try:
            with open(LOGF, "rb") as f:
                f.seek(0, 2); f.seek(max(0, f.tell() - 6000))
                raw = f.read().decode("utf-8", "replace")
        except Exception:
            return []
        raw = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw)
        lines = [x.strip()[:170] for x in re.split(r"[\r\n]+", raw) if x.strip()]
        return lines[-n:]

    def worker_start(size, mt="600M"):
        if not installed():
            raise RuntimeError("The translator is not installed yet: press Install.")
        st0 = worker_alive()
        if st0 is not None and (st0.get("state") == "error" or st0.get("ver") != WORKER_VER):
            # a failed load can leave libraries half-imported, and an old worker keeps the old code: start a fresh process
            logger.info("Restarting the translator engine (%s)", "failed load" if st0.get("state") == "error" else "older version")
            try: call("/shutdown", {}, timeout=3)
            except Exception: pass
            for _ in range(40):
                if worker_alive() is None: break
                time.sleep(0.25)
            else:
                try:
                    if T.proc is not None: T.proc.kill()
                except Exception: pass
                time.sleep(1)
        if worker_alive() is None:
            T.boot = "Starting the engine process (10-30 seconds)…"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            T.proc = subprocess.Popen([str(VPY), str(ROOT / "tr_worker.py"), str(PORT)], cwd=str(ROOT),
                                      stdout=open(LOGF, "wb"), stderr=subprocess.STDOUT, creationflags=flags)
            for _ in range(240):
                if worker_alive() is not None:
                    break
                if T.proc.poll() is not None:
                    raise RuntimeError("The engine stopped right away. Last lines: " + " | ".join(log_tail(3)))
                time.sleep(0.5)
            else:
                raise RuntimeError("The engine did not answer (see tr_worker.log)")
        st = worker_alive()
        if st and st["state"] in ("idle", "error"):
            call("/load", {"size": size, "mt": mt})

    def boot_thread(size, mt="600M"):
        T.boot_err = ""
        try:
            worker_start(size, mt)
        except Exception as e:
            T.boot_err = str(e)
        finally:
            T.boot = ""

    # ---------------------------------------------------------------- RVC pass
    def rvc_prepare(model, index, key, index_rate, block=0.5, extra=None):
        eng = Engine()
        params = dict(eng.p)
        params.update(key=int(key), index_rate=float(index_rate), block=float(block), bypass=False, nr=False, mus=False)
        if extra is not None: params["extra"] = float(extra)
        eng.start({"model": model, "index": index or "", "params": params, "offline": True})
        if eng.err:
            raise RuntimeError(eng.err)
        return eng

    HP = butter(2, 70, "hp", fs=SR, output="sos")

    def finish(w, gain=1.0):
        """Even loudness (about -20 dBFS), soft limiter, short fades: no clicks, no phrases louder than others."""
        w = sosfilt(HP, np.asarray(w, "float32")).astype("float32")
        rms = float(np.sqrt(np.mean(w * w)) + 1e-9)
        w = w * min(0.1 / rms, 8.0) * float(gain)
        a = np.abs(w); k = 0.8
        w = np.where(a < k, w, np.sign(w) * (k + (1 - k) * np.tanh((a - k) / (1 - k)))).astype("float32")
        f = int(0.015 * SR)
        if len(w) > 2 * f:
            w[:f] *= np.linspace(0, 1, f, dtype="float32"); w[-f:] *= np.linspace(1, 0, f, dtype="float32")
        return np.concatenate([w, np.zeros(int(0.08 * SR), "float32")])

    def rvc_convert(eng, wav24):
        lead = int(0.25 * SR)                                      # lead-in so the first sound is not cut
        x = np.concatenate([np.zeros(lead, "float32"), resample_poly(wav24, 2, 1).astype("float32")])   # 24 -> 48 kHz
        n, N = eng.bf, len(x)
        D = eng.pipeline_delay()
        blocks = -(-(N + D) // n)
        src = np.zeros((blocks * n, 2), "float32"); src[:N] = x[:, None]
        for name in ("inp", "inp16", "sola"):                      # forget the previous phrase
            try: getattr(eng, name).zero_()
            except Exception: pass
        out = []
        for b in range(blocks):
            eng.process(src[b * n:(b + 1) * n])
            out.append(np.asarray(eng.last_voice, "float32").reshape(-1).copy())
        return np.concatenate(out)[D + lead:D + N]

    # ---------------------------------------------------------------- pipeline
    def pipeline(cfg):
        in_dev, out_dev = cfg["in_dev"], cfg["out_dev"]
        jobs = queue.Queue(maxsize=3)
        play = queue.Queue(maxsize=8)
        blk = SR // 50                                             # 20 ms
        qin = queue.Queue(maxsize=400)
        out_ch = 2 if sd.query_devices(out_dev)["max_output_channels"] >= 2 else 1

        def cb(ind, fr, t, st):
            try: qin.put_nowait(ind[:, 0].copy())
            except queue.Full: pass

        def capture():
            pre = collections.deque(maxlen=15)
            seg, speaking, hot, quiet = [], False, 0, 0
            nf = 0.005
            pause = int(float(cfg.get("pause", 0.7)) * 50)
            while not T.stop.is_set():
                try: x = qin.get(timeout=0.2)
                except queue.Empty: continue
                if T.playing and cfg.get("half_duplex"):
                    seg, speaking, hot, quiet = [], False, 0, 0; pre.clear(); continue
                rms = float(np.sqrt(np.mean(x * x)) + 1e-9)
                T.lvl = min(1.0, rms * 6)
                thr = max(0.01, nf * 3.0)
                if not speaking:
                    nf = 0.97 * nf + 0.03 * rms if rms < thr else nf
                    pre.append(x)
                    hot = hot + 1 if rms > thr else 0
                    if hot >= 3:
                        speaking, quiet = True, 0
                        seg = list(pre); pre.clear(); T.phase = "speaking"
                else:
                    seg.append(x)
                    quiet = quiet + 1 if rms < thr * 0.7 else 0
                    if quiet >= pause or len(seg) > 50 * 14:
                        a = np.concatenate(seg)
                        speaking, hot, seg = False, 0, []
                        T.phase = "listening"
                        if len(a) / SR - quiet * 0.02 >= 0.4:
                            try: jobs.put_nowait(a)
                            except queue.Full:
                                try: jobs.get_nowait()
                                except queue.Empty: pass
                                jobs.put_nowait(a)

        def work():
            eng = None
            if cfg.get("model"):
                try:
                    T.phase = "loading voice"
                    eng = rvc_prepare(cfg["model"], cfg.get("index"), cfg.get("key", 0), cfg.get("index_rate", 0.3))
                except Exception as e:
                    T.err = f"RVC model: {e}"; logger.error(T.err); T.stop.set(); return
            while not T.stop.is_set():
                try: a = jobs.get(timeout=0.2)
                except queue.Empty: continue
                T.busy = True; T.phase = "translating"
                try:
                    a16 = resample_poly(a, 1, 3)
                    a16 = np.clip(a16, -1, 1)
                    body = {"audio": base64.b64encode((a16 * 32767).astype("<i2").tobytes()).decode(),
                            "src": cfg["src"], "dst": cfg["dst"], "voice": cfg["voice"], "speed": cfg.get("speed", 1.0),
                            "expressive": cfg.get("expressive", True), "adaptive": cfg.get("adaptive", True)}
                    t_job = time.perf_counter(); ms = None
                    for ev in call_stream("/process", body):
                        if ev.get("ok") is False:
                            T.err = ev.get("err", "error"); break
                        k = ev.get("kind")
                        if k == "empty":
                            break
                        if k == "meta":
                            ms = dict(ev["ms"]); ms.update(tts=0, rvc=0, first=0)
                            T.hist.append({"t": time.strftime("%H:%M:%S"), "lang": ev["lang"], "src": ev["text"],
                                           "dst": ev["translated"], "ms": ms})
                            T.hist[:] = T.hist[-40:]; T.err = ""
                        elif k == "audio" and ms is not None:
                            w = np.frombuffer(base64.b64decode(ev["audio"]), "<i2").astype("float32") / 32768
                            t0 = time.perf_counter()
                            if eng is not None:
                                w = rvc_convert(eng, w)
                            else:
                                w = resample_poly(w, 2, 1).astype("float32")
                            w = finish(w, cfg.get("gain", 1.0))
                            ms["tts"] += ev.get("ms_tts", 0)
                            ms["rvc"] += int((time.perf_counter() - t0) * 1000) if eng is not None else 0
                            if not ms["first"]: ms["first"] = int((time.perf_counter() - t_job) * 1000)
                            T.phase = "playing" if T.playing else "translating"
                            play.put(np.clip(w, -1, 1))
                except Exception as e:
                    T.err = f"{type(e).__name__}: {e}"; logger.error("Translator: %s", T.err)
                finally:
                    T.busy = False
                    if not T.playing: T.phase = "listening"

        def player():
            try:
                o = sd.OutputStream(device=out_dev, samplerate=SR, channels=out_ch, dtype="float32")
                o.start()
            except Exception as e:
                T.err = f"Output device: {e}"; T.stop.set(); return
            while not T.stop.is_set():
                try: w = play.get(timeout=0.2)
                except queue.Empty:
                    if T.playing and not T.busy:
                        T.playing = False; T.phase = "listening"
                    continue
                T.playing = True; T.phase = "playing"
                try:
                    for i in range(0, len(w), SR // 10):
                        if T.stop.is_set(): break
                        c = w[i:i + SR // 10]
                        o.write(np.repeat(c[:, None], out_ch, 1) if out_ch > 1 else c[:, None])
                finally:
                    if play.empty() and not T.busy:
                        T.playing = False; T.phase = "listening"
            try: o.abort(); o.close()
            except Exception: pass

        try:
            ins = sd.InputStream(device=in_dev, samplerate=SR, blocksize=blk, channels=1, dtype="float32", callback=cb)
            ins.start()
        except Exception as e:
            T.err = f"Microphone: {e}"; T.running = False; return
        ths = [threading.Thread(target=f, daemon=True) for f in (capture, work, player)]
        for t in ths: t.start()
        T.phase = "listening"
        T.stop.wait()
        try: ins.abort(); ins.close()
        except Exception: pass
        for t in ths: t.join(timeout=3)
        T.running = False; T.phase = "idle"; T.lvl = 0.0

    # ---------------------------------------------------------------- routes
    @r.get("/status")
    def status():
        w = worker_alive()
        return {"installed": installed(), "worker": w, "boot": T.boot, "boot_err": T.boot_err, "log": log_tail(),
                "running": T.running, "phase": T.phase, "lvl": T.lvl,
                "err": T.err, "hist": T.hist[-20:], "langs": LANGS}

    SETF = ROOT / "tr_engine.json"

    def settings(**upd):
        try: cur = json.loads(SETF.read_text(encoding="utf-8"))
        except Exception: cur = {}
        if upd:
            cur.update(upd)
            try: SETF.write_text(json.dumps(cur), encoding="utf-8")
            except Exception: pass
        return cur

    def safe_mt(mt):
        """The big translator takes minutes the first time (it makes a fast copy): never start it by itself before that."""
        if mt == "1.3B" and not (ROOT / "tr_cache" / "mt_fp16" / "nllb-200-distilled-1.3B" / "ok").exists():
            return "600M"
        return mt

    @r.get("/autostart")
    def autostart_get():
        c = settings(); return {"on": bool(c.get("auto")), "size": c.get("size", "medium"), "mt": safe_mt(c.get("mt", "600M"))}

    @r.post("/autostart")
    def autostart_set(d: dict = Body(...)):
        settings(auto=bool(d.get("on"))); return {"ok": True}

    @r.post("/worker/start")
    def w_start(d: dict = Body(default={})):
        if not installed():
            return {"ok": False, "err": "The translator is not installed yet: press Install."}
        settings(size=d.get("size", "small"), mt=d.get("mt", "600M"))
        if T.boot:
            return {"ok": True}
        T.boot = "Starting the engine process (10-30 seconds)…"; T.boot_err = ""
        threading.Thread(target=boot_thread, args=(d.get("size", "small"), d.get("mt", "600M")), daemon=True).start()
        return {"ok": True}

    @r.post("/install")
    def install():
        """Opens the installer in a visible console window (downloads several GB)."""
        try:
            subprocess.Popen('start "BlackBone Translator setup" cmd /c setup_translator.bat', shell=True, cwd=str(ROOT))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "err": str(e)}

    @r.post("/worker/stop")
    def w_stop():
        T.stop.set()
        if T.proc:
            try: T.proc.terminate()
            except Exception: pass
            T.proc = None
        else:
            try: call("/shutdown", {}, timeout=2)
            except Exception: pass
        return {"ok": True}

    def resolve_voice(d):
        v = d.get("voice") or "builtin:f"
        if v.startswith("builtin:"): return v
        p = VOICES / Path(v).name
        if not p.exists(): raise RuntimeError("Voice sample not found")
        return str(p)

    @r.post("/start")
    def start(d: dict = Body(...)):
        if T.running: return {"ok": False, "err": "Already running"}
        st = worker_alive()
        if not st or st["state"] != "ready": return {"ok": False, "err": "The translator engine is not ready yet"}
        try:
            cfg = dict(d); cfg["voice"] = resolve_voice(d)
            res = call("/prepare", {"src": cfg["src"], "dst": cfg["dst"]}, timeout=600)
            if not res.get("ok"): return res
        except Exception as e:
            return {"ok": False, "err": str(e)}
        T.err = ""; T.hist = []; T.stop = threading.Event(); T.running = True; T.cfg = cfg
        threading.Thread(target=pipeline, args=(cfg,), daemon=True).start()
        return {"ok": True}

    @r.post("/stop")
    def stop():
        T.stop.set(); return {"ok": True}

    @r.post("/say")
    def say(d: dict = Body(...)):
        """Type-to-speak test: hear the chosen voice without talking."""
        try:
            v = resolve_voice(d)
            res = call("/tts", {"text": d["text"], "src": d.get("src", "en"), "dst": d["dst"], "voice": v}, timeout=120)
            if not res.get("ok"): return res
            w = resample_poly(np.frombuffer(base64.b64decode(res["audio"]), "<i2").astype("float32") / 32768, 2, 1)
            if d.get("model"):
                eng = rvc_prepare(d["model"], d.get("index"), d.get("key", 0), 0.3)
                w = rvc_convert(eng, np.frombuffer(base64.b64decode(res["audio"]), "<i2").astype("float32") / 32768)
            w = finish(w)
            dev = d.get("out_dev"); ch = 2 if sd.query_devices(dev)["max_output_channels"] >= 2 else 1
            sd.play(np.repeat(w[:, None], ch, 1).astype("float32"), SR, device=dev)
            return {"ok": True, "translated": res["translated"]}
        except Exception as e:
            return {"ok": False, "err": f"{type(e).__name__}: {e}"}

    # ---- voice samples (your own voice)
    def save_sample(name, x48):
        """Cleans the sample (high-pass, trims silences, even level) and returns (file name, advice or '')."""
        mono = x48.mean(1) if x48.ndim > 1 else x48
        mono = sosfilt(HP, mono.astype("float32")).astype("float32")
        fr = SR // 50; n = len(mono) // fr
        e = np.sqrt((mono[:n * fr].reshape(n, fr) ** 2).mean(1)) if n else np.zeros(1)
        noise = float(np.percentile(e, 10)) if n else 0.0
        voiced = np.where(e > max(0.01, noise * 3))[0]
        if len(voiced):
            mono = mono[max(0, (voiced[0] - 10) * fr):(voiced[-1] + 15) * fr]
        clip = float((np.abs(x48) > 0.98).mean())
        mono = resample_poly(mono, 1, 2)[: 24000 * 30]            # 24 kHz, max 30 s
        rms = float(np.sqrt(np.mean(mono * mono)) + 1e-9)
        mono = mono * min(0.1 / rms, 10.0)
        mono = np.clip(mono, -0.98, 0.98)
        secs = len(mono) / 24000
        warn = ""
        if secs < 8: warn = "Sample too short: at least 10 seconds of speech sound much more like you."
        elif noise > 0.02: warn = "Saved, but there is background noise: a quieter room gives a more natural voice."
        elif clip > 0.002: warn = "Saved, but your voice is distorted (too loud): move away from the microphone a little."
        p = VOICES / (Path(name).stem.replace(" ", "_")[:40] + ".wav")
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
            w.writeframes((np.clip(mono, -1, 1) * 32767).astype("<i2").tobytes())
        return p.name, warn

    @r.get("/samples")
    def samples():
        return {"samples": [{"name": p.name, "secs": round(p.stat().st_size / 48000, 1)} for p in sorted(VOICES.glob("*.wav"))]}

    @r.post("/sample/upload")
    async def sample_upload(file: UploadFile = File(...), name: str = Form("my_voice")):
        tmp = VOICES / ("_up_" + Path(file.filename or "x.wav").name)
        tmp.write_bytes(await file.read())
        try:
            nm, warn = save_sample(name, load_audio(tmp))
            return {"ok": True, "name": nm, "warn": warn}
        except Exception as e:
            return {"ok": False, "err": f"{type(e).__name__}: {e}"}
        finally:
            tmp.unlink(missing_ok=True)

    @r.post("/sample/record")
    def sample_record(d: dict = Body(...)):
        try:
            secs = max(5, min(30, int(d.get("secs", 20))))
            x = sd.rec(int(secs * SR), samplerate=SR, channels=1, dtype="float32", device=d.get("in_dev"))
            sd.wait()
            if float(np.abs(x).max()) < 0.01: return {"ok": False, "err": "Nothing recorded: check the microphone"}
            nm, warn = save_sample(d.get("name") or "my_voice", x)
            return {"ok": True, "name": nm, "warn": warn}
        except Exception as e:
            return {"ok": False, "err": f"{type(e).__name__}: {e}"}

    @r.post("/sample/delete")
    def sample_delete(d: dict = Body(...)):
        (VOICES / Path(d["name"]).name).unlink(missing_ok=True); return {"ok": True}

    app.include_router(r)

    def _auto_start():                                         # the engine is ready by the time you open the Translate tab
        time.sleep(8)
        c = settings()
        if c.get("auto") and installed() and not T.boot and worker_alive() is None:
            T.boot = "Starting the engine process (10-30 seconds)…"; T.boot_err = ""
            boot_thread(c.get("size", "medium"), safe_mt(c.get("mt", "600M")))
    threading.Thread(target=_auto_start, daemon=True).start()

    # ---- song translation (re-sings a whole song in another language): song_translate.py
    try:
        import song_translate as _st
        _st.register(app, ctx, dict(call=call, worker_alive=worker_alive, T=T, LANGS=LANGS,
                                    resolve_voice=resolve_voice, rvc_prepare=rvc_prepare))
    except Exception as _e:
        logger.error(f"Song translation not loaded: {type(_e).__name__}: {_e}")

    # The page is served with the Translate tab injected, so it shows up even if index.html was not patched.
    try:
        from fastapi.responses import HTMLResponse
        import install_translator as _it
        app.router.routes[:] = [x for x in app.router.routes if getattr(x, "path", None) != "/"]

        @app.get("/", response_class=HTMLResponse)
        def index_with_translate():
            html = (ROOT / "index.html").read_text(encoding="utf-8")
            try: html = _it.inject_html(html)
            except KeyError as e: logger.error(f"Translate tab not injected, marker missing: {e}")
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    except Exception as e:
        logger.error(f"Page injection unavailable ({type(e).__name__}: {e}); using the stock index.html")
    logger.info("Translator module loaded.")
