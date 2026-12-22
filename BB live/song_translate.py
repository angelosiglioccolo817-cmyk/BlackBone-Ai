"""
BlackBone Live - Song translator (server side).

A song is re-sung in another language, on the original melody and rhythm, with the voice you choose
(your clone, a built-in voice, or any of your RVC models), over the ORIGINAL instrumental.

  song (library file  OR  an app that is playing, e.g. Spotify)
    -> Demucs splits voice / instrumental (window by window)
    -> Whisper hears the lyrics of the isolated voice (word times)
    -> NLLB translates each line; the version that fits the notes (syllables) is chosen
    -> XTTS speaks it, singing.py gives it the pitch, the rhythm and the dynamics of the original singer
    -> (optional) RVC turns it into your model's voice
    -> mixer: new voice + original instrumental, played while the next lines are still being prepared

  File: it starts after a few seconds and keeps ahead of the music (it pauses to "buffer" only if the PC is too slow).
  App : the sound of the app is delayed by a fixed time (default 30 s) so every line is ready in time.
        Until a line is ready, the original voice is heard at low volume: you never get silence.

Hooked into the Translate tab by translator.py (song_translate.register).
"""
import base64
import difflib
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

import singing

SR = 48000


# ============================================================ pure helpers (no GPU, no network: unit-tested)
def norm_text(t):
    return re.sub(r"[^\w]+", " ", (t or "").lower()).strip()


def plan_phrases(words, base_s=0.0, gap=0.5, max_len=7.0, min_len=0.6):
    """Groups the words of a recognised vocal into sung lines. Times are shifted by base_s (seconds)."""
    out, cur = [], []

    def close():
        if cur:
            out.append(dict(s=cur[0]["s"] + base_s, e=cur[-1]["e"] + base_s, text=" ".join(w["w"] for w in cur).strip()))
            cur.clear()

    for w in words:
        if cur:
            g = w["s"] - cur[-1]["e"]
            if g >= gap or (w["e"] - cur[0]["s"]) > max_len or (g >= 0.25 and re.search(r"[.!?;:]$", cur[-1]["w"])):
                close()
        cur.append(w)
    close()
    merged = []
    for p in out:                                   # lines that are too short join the next one when they are close
        if merged and (merged[-1]["e"] - merged[-1]["s"]) < min_len and p["s"] - merged[-1]["e"] < 1.0:
            merged[-1]["e"] = p["e"]; merged[-1]["text"] += " " + p["text"]
        else:
            merged.append(p)
    return merged


_VOC = re.compile(r"^(?:o+h*|a+h+|u+h*|e+h+|m+|h+m+|w+o+a*h*|w+h+o+a*h*|y+e+a*h*|y+e+h*|n+a+h*|l+a+|d+a+|h+e+y+|h+a+h*|h+o+|o+o+h*)$")


def is_vocalise(text):
    """'oh oh', 'la la la', 'yeah': nothing to translate, the original voice keeps them."""
    w = norm_text(text).split()
    return bool(w) and all(_VOC.match(x) for x in w)


def group_phrases(phrases, max_lines=4, max_words=45, max_gap=1.5):
    """Consecutive sung lines that belong to the same sentence are translated TOGETHER (a line alone often has no meaning)."""
    groups, cur = [], []
    for p in phrases:
        if cur:
            prev = cur[-1]
            words = sum(len(q["text"].split()) for q in cur) + len(p["text"].split())
            if re.search(r"[.!?…。！？]$", prev["text"].strip()) or p["s"] - prev["e"] > max_gap or len(cur) >= max_lines or words > max_words:
                groups.append(cur); cur = []
        cur.append(p)
    if cur: groups.append(cur)
    return groups


CACHE_VER = "s7"        # raise it when the quality logic changes: old cached results are then ignored


class PersistCache:
    """Results kept on disk (tr_cache/song_cache): playing the SAME song again (or the same line in another song) skips the
    GPU work that was already done: separation, lyrics, translation, spoken lines. Never fatal: any problem = no cache.
    Delete the folder tr_cache/song_cache to start from scratch."""

    def __init__(self, root, song_key=None):
        self.root = Path(root); self.key = song_key
        self.dir = self.root / (song_key or "_none"); self.lines = self.root / "lines"
        self.hits = dict(sep=0, lyr=0, tts=0)

    def _p(self, d, name, ext):
        return d / f"{CACHE_VER}_{name}.{ext}"

    def _put(self, path, writer):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
            with open(tmp, "wb") as f: writer(f)
            os.replace(tmp, path)
        except Exception:
            pass

    def get_arr(self, d, name):
        try:
            with np.load(self._p(d, name, "npz")) as z: return {k: z[k] for k in z.files}
        except Exception:
            return None

    def put_arr(self, d, name, **arrs):
        self._put(self._p(d, name, "npz"), lambda f: np.savez(f, **arrs))

    def get_json(self, d, name):
        try:
            return json.loads(self._p(d, name, "json").read_text(encoding="utf-8"))
        except Exception:
            return None

    def put_json(self, d, name, obj):
        self._put(self._p(d, name, "json"), lambda f: f.write(json.dumps(obj, ensure_ascii=False).encode("utf-8")))

    def prune(self, limit_gb=2.0, keep_gb=1.5):
        try:
            fs = [(f.stat().st_mtime, f.stat().st_size, f) for f in self.root.rglob("*") if f.is_file()]
            tot = sum(x[1] for x in fs)
            if tot <= limit_gb * 1e9: return
            for _, sz, f in sorted(fs, key=lambda x: x[0]):
                try: f.unlink(); tot -= sz
                except Exception: pass
                if tot <= keep_gb * 1e9: break
        except Exception:
            pass


def song_key(path):
    try:
        st = Path(path).stat()
        return hashlib.sha1(f"{Path(path).name}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]
    except Exception:
        return None


class Track:
    """A growing audio line addressed by ABSOLUTE sample position; old audio can be dropped. Thread-safe."""

    def __init__(self, ch=1):
        self.ch = ch; self.base = 0; self.lock = threading.Lock()
        self.a = np.zeros((0, ch) if ch > 1 else (0,), np.float32)

    def _need(self, end):
        if end - self.base > len(self.a):
            n = max(end - self.base, len(self.a) + 30 * SR)
            b = np.zeros((n, self.ch) if self.ch > 1 else (n,), np.float32); b[:len(self.a)] = self.a; self.a = b

    def write(self, pos, x, add=False):
        x = np.asarray(x, np.float32)
        with self.lock:
            if pos < self.base:
                x = x[self.base - pos:]; pos = self.base
            if not len(x): return
            self._need(pos + len(x)); i = pos - self.base
            if add: self.a[i:i + len(x)] += x
            else: self.a[i:i + len(x)] = x

    def maxwrite(self, pos, x):
        x = np.asarray(x, np.float32)
        with self.lock:
            if pos < self.base:
                x = x[self.base - pos:]; pos = self.base
            if not len(x): return
            self._need(pos + len(x)); i = pos - self.base
            self.a[i:i + len(x)] = np.maximum(self.a[i:i + len(x)], x)

    def read(self, pos, n):
        out = np.zeros((n, self.ch) if self.ch > 1 else (n,), np.float32)
        with self.lock:
            i0 = pos - self.base; lo = max(0, i0); hi = min(len(self.a), i0 + n)
            if hi > lo: out[lo - i0:hi - i0] = self.a[lo:hi]
        return out

    def trim(self, before):
        with self.lock:
            k = before - self.base
            if k > 4 * SR:
                self.a = self.a[k:].copy(); self.base = before


def refine_bounds(seg, s, e, lo, hi):
    """Whisper times of sung words end early (the held vowel is cut): extend the end while the voice still sounds.
    seg = vocal audio from absolute sample 'lo' to 'hi'. Returns new absolute (s, e)."""
    fr = int(0.01 * SR)
    if len(seg) < 4 * fr: return s, e
    rms = np.sqrt(np.convolve(seg.astype(np.float64) ** 2, np.ones(fr) / fr, "same") + 1e-12)
    core = rms[max(0, s - lo): max(1, e - lo)]
    if not len(core): return s, e
    thr = max(0.1 * float(np.percentile(core, 80)), 1e-3)
    ee = e
    while ee + fr < hi and ee - e < int(0.9 * SR) and rms[min(len(rms) - 1, ee - lo)] > thr: ee += fr
    ss = s
    while ss - fr > lo and s - ss < int(0.2 * SR) and rms[max(0, ss - lo - fr)] > thr: ss -= fr
    return ss, ee


def match_level(x, ref, gain=1.0):
    """Sets the loudness of the new voice to that of the original singer (where each one is actually singing)."""
    def act(v):
        a = np.abs(v); m = a > 0.1 * (a.max() + 1e-9)
        return float(np.sqrt(np.mean(v[m] ** 2))) if m.any() else 0.0
    rx, rr = act(x), act(ref)
    if rx < 1e-6 or rr < 1e-6: return x
    return x * min(rr / rx * gain, 6.0)


# ============================================================ the song session
class Session:
    """Everything about ONE song being translated. Backends are injected, so the whole logic can be tested without models:
         sep(x_stereo48, lo)        -> (voice_stereo, instrumental_stereo)
         worker.lyrics(a16, src, prompt) -> dict(lang, prob, words) ; worker.adapt(...) ; worker.speak(...)
         rvc(x48)                   -> x48 (optional)"""

    def __init__(self, cfg, src, sep, worker, rvc=None, logger=None, voice_center=None, gate=None):
        self.gate = gate; self.cfg = cfg; self.src = src; self.sep = sep; self.worker = worker; self.rvc = rvc; self.log = logger
        self.live = cfg.get("mode") == "app"
        self.win = int((16.0 if self.live else 30.0) * SR)
        self.delay = int(float(cfg.get("delay", 30)) * SR)
        self.adlib = float(cfg.get("adlib", 0.45)); self.fallback = 0.30
        self.vgain = float(cfg.get("vgain", 1.0)); self.mgain = float(cfg.get("mgain", 1.0))
        self.voice_center = voice_center
        self.stop = threading.Event(); self.evt = threading.Event()
        self.inst, self.voc, self.sung, self.cover = Track(2), Track(1), Track(1), Track(1)
        self.sep_done = 0; self.commit = 0; self.sep_fin = False; self.proc_done = False
        self.total = src.total                      # None while capturing live
        cd = cfg.get("_cache_dir"); self.pc = PersistCache(cd, cfg.get("_song_key")) if cd else None
        self._pwer = {}; self._tr_saved = (0, 0)
        self._fast = False; self.base_tries = int(cfg.get("tts_tries", 2 if self.live else 3)); self.cache_grp = {}; self.chk_hist = deque(maxlen=8); self.stage = {}; self.rate_hist = deque(maxlen=60); self.eff_delay = self.delay; self.play = 0; self.state = "loading"; self.msg = ""; self.err = ""; self.paused = False
        self.buffering = True; self.started = False; self.ended = False
        self.src_lang = None if cfg.get("src", "auto") == "auto" else cfg["src"]
        self.dst = cfg["dst"]
        self.lines = []; self.lock = threading.Lock(); self.t_start = time.time()
        self.cache_tr = {}; self.cache_tts = {}; self.threads = []; self.octave = None
        self.stats = dict(lines=0, tr_ms=0, tts_ms=0, rvc_ms=0, sing_ms=0, chk_ms=0, lyr_ms=0, lyr_s=0.0, sep_ms=0, sep_s=0.0)

    # ---------------------------------------------------------------- run
    def start(self):
        if self.pc is not None:
            threading.Thread(target=self.pc.prune, daemon=True).start()
            if self.pc.key and not self.live:                       # translations of this song from an earlier run
                d = self.pc.get_json(self.pc.dir, "trans_" + self.dst) or {}
                self.cache_tr.update(d.get("a", {})); self.cache_grp.update(d.get("g", {}))
        for f in (self._sep_loop, self._synth_loop):
            t = threading.Thread(target=self._guard, args=(f,), daemon=True); t.start(); self.threads.append(t)

    def close(self):
        self.stop.set(); self.evt.set()
        for t in self.threads: t.join(timeout=5)

    def _guard(self, f):
        try: f()
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"; self.state = "error"
            if self.log: self.log.exception("Song translation failed")
            self.stop.set()

    def _win(self, pos):
        """Window length: the first ones are short, so the first lines are ready (and playing starts) sooner."""
        if self.live: return self.win
        return min(self.win, int((12 if pos < 12 * SR else 20 if pos < 32 * SR else 30) * SR))

    def _stg(self, kind, text=""):
        self.stage[kind] = (text, time.time())

    def _stages(self):
        out = []
        for k, (t, t0) in self.stage.items():
            if t: out.append(f"{t} ({time.time() - t0:.0f} s)")
        return " · ".join(out)

    def _wait(self, cond, step=0.1):
        while not self.stop.is_set():
            if cond(): return True
            self.evt.wait(step); self.evt.clear()
        return False

    # ---------------------------------------------------------------- stage 1: separation
    def _sep_loop(self):
        a = 0
        while not self.stop.is_set():
            CTX = SR if self.fast() else 2 * SR
            W = self._win(a)
            if self.live:
                self._stg("sep", f"Capturing the app's sound ({self.src.avail() / SR:.0f} of {(a + W) / SR:.0f} s needed)")
                if not self._wait(lambda: self.src.avail() >= a + W): return
                end = a + W
            else:
                end = min(a + W, self.total)
            if self.pc is not None and self.pc.key and not self.live:       # this window of this song was separated before
                hit = self.pc.get_arr(self.pc.dir, f"sep_{a}_{end}")
                if hit is not None and len(hit["v"]) == end - a:
                    self.voc.write(a, hit["v"].astype(np.float32)); self.inst.write(a, hit["i"].astype(np.float32))
                    self.pc.hits["sep"] += 1; self.sep_done = end; self.evt.set(); a = end
                    if a >= self.total: break
                    continue
            lo, hi = max(0, a - CTX), min(self.src.avail(), end + CTX)
            self.state = "separating" if not self.started else self.state
            self.msg = "Separating voice and music…"
            self._stg("sep", f"Demucs is separating {a / SR:.0f}-{end / SR:.0f} s"); ts = time.time()
            v, i = self.sep(self.src.get(lo, hi), lo)
            self.stats["sep_ms"] += int((time.time() - ts) * 1000); self.stats["sep_s"] += (end - a) / SR
            if self.log: self.log.info(f"Song: separated {(end - a) / SR:.0f} s of audio in {time.time() - ts:.1f} s")
            self._stg("sep", "")
            c = slice(a - lo, end - lo)
            vv = np.asarray(v)[c].mean(1) if np.ndim(v) > 1 else np.asarray(v)[c]; ii = np.asarray(i)[c]
            self.voc.write(a, vv); self.inst.write(a, ii)
            if self.pc is not None and self.pc.key and not self.live:
                self.pc.put_arr(self.pc.dir, f"sep_{a}_{end}", v=vv.astype(np.float16), i=ii.astype(np.float16))
            self.sep_done = end; self.evt.set(); a = end
            if not self.live and a >= self.total: break
        self.sep_fin = True; self.evt.set()

    # ---------------------------------------------------------------- stage 2: lyrics -> translation -> singing
    def _synth_loop(self):
        from concurrent.futures import ThreadPoolExecutor
        resume = 0; hist = deque(maxlen=4); pool = ThreadPoolExecutor(1)       # pool: translation + voice of line k+1 while line k is being sung
        try:
            while not self.stop.is_set():
                if self.live and self.started and resume < self.play - 2 * SR:  # too far behind: skip what has already been played
                    resume = self.play - SR; self.commit = max(self.commit, resume)
                target = resume + self._win(resume)
                if self.total is not None: target = min(target, self.total)
                self._stg("syn", "Waiting for the separated voice")
                self._wait(lambda: self.sep_done >= target or self.sep_fin)
                if self.stop.is_set(): return
                end = min(self.sep_done, target)
                if end <= resume:
                    if self.sep_fin: break
                    continue
                vx = self.voc.read(resume, end - resume)
                self.state = "lyrics" if not self.started else self.state; self.msg = "Listening to the lyrics…"
                a16 = np.clip(resample_poly(vx, 1, 3), -1, 1)
                self._stg("syn", f"Whisper is listening to {resume / SR:.0f}-{end / SR:.0f} s"); ts = time.time()
                fr_ = int(0.02 * SR); nf_ = len(vx) // fr_
                en_ = np.sqrt((vx[:nf_ * fr_].reshape(nf_, fr_).astype(np.float64) ** 2).mean(1)) if nf_ > 10 else np.ones(1)
                lkey = f"lyr_{resume}_{end}_{self.cfg.get('src', 'auto')}"
                got = self.pc.get_json(self.pc.dir, lkey) if (self.pc is not None and self.pc.key and not self.live) else None
                if got is not None:                                                        # heard before: no Whisper at all
                    r = dict(ok=True, words=[], prob=0.0); self.pc.hits["lyr"] += 1
                elif float(en_.max()) < 0.003 or float((en_ > 0.003).mean()) < 0.03:     # instrumental part: nothing to listen to
                    r = dict(ok=True, words=[], prob=0.0)
                else:
                    r = self.worker.lyrics(a16, self.src_lang or "auto", " ".join(hist), fast=False)
                self.stats["lyr_ms"] += int((time.time() - ts) * 1000); self.stats["lyr_s"] += (end - resume) / SR
                if self.log: self.log.info(f"Song: lyrics of {(end - resume) / SR:.0f} s heard in {time.time() - ts:.1f} s -> {len(r.get('words', []))} words")
                if not r.get("ok", True): raise RuntimeError(r.get("err", "lyrics failed"))
                if self.src_lang is None and r.get("words") and r.get("prob", 0) >= 0.5:
                    self.src_lang = r["lang"]
                if got is not None:
                    phrases = [dict(q) for q in got.get("phrases", [])]
                    if self.src_lang is None and got.get("lang"): self.src_lang = got["lang"]
                else:
                    phrases = plan_phrases(r.get("words", []), resume / SR)
                    phrases += self._fill_gaps(vx, phrases, resume, hist)      # sung parts the first pass did not understand
                    if self.pc is not None and self.pc.key and not self.live and not self.fast():
                        self.pc.put_json(self.pc.dir, lkey, dict(lang=self.src_lang, phrases=[dict(s=q["s"], e=q["e"], text=q["text"]) for q in phrases]))
                phrases = [q for q in phrases if not is_vocalise(q["text"])]
                phrases.sort(key=lambda q: q["s"])
                last_window = (self.total is not None and end >= self.total) or (self.sep_fin and end >= self.sep_done)
                new_resume = end
                if phrases and not last_window and (end - phrases[-1]["e"] * SR) < 1.0 * SR:
                    cand = int(phrases[-1]["s"] * SR) - int(0.2 * SR)          # the last line may continue in the next window
                    if cand > resume + SR: new_resume = cand; phrases = phrases[:-1]
                if self.src_lang and self.src_lang == self.dst:
                    phrases = []                                               # same language: nothing to translate
                for g in group_phrases(phrases):
                    grp = dict(ph=g, done=False)
                    for q in g: q["grp"] = grp
                futs = [(ph, pool.submit(self._prep, ph, resume, end)) for ph in phrases]
                for ph, f in futs:
                    if self.stop.is_set(): return
                    pr = f.result()
                    if pr: self._place(pr)
                    hist.append(ph["text"])
                self._stg("syn", "")
                self.commit = new_resume; resume = new_resume; self.evt.set(); self.rate_hist.append((time.time(), self.commit)); self._save_trans()
                if self.total is not None and resume >= self.total: break
                self.trim()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self.proc_done = True; self.evt.set()

    def _fill_gaps(self, vx, phrases, base, hist):
        """Stretches where the singer clearly sings but no words were found: listen to them again, alone and with softer filters."""
        fr = int(0.02 * SR); n = len(vx) // fr
        if n < 10 or self.fast(): return []
        e = np.sqrt((vx[:n * fr].reshape(n, fr).astype(np.float64) ** 2).mean(1))
        act = e > max(0.2 * float(np.percentile(e, 90)), 0.004)
        out = []
        for a, b in singing.voiced_runs(act, 1, 15):
            if (b - a) * 0.02 < 2.0 or len(out) >= (1 if self.live else 2): continue           # one extra listening per window at most (each one costs a full Whisper pass)
            s, en = base / SR + a * 0.02, base / SR + b * 0.02
            cov = sum(max(0.0, min(en, p["e"]) - max(s, p["s"])) for p in phrases)
            if cov > 0.3 * (en - s): continue
            lo = max(0, a * fr - int(0.3 * SR)); hi = min(len(vx), b * fr + int(0.3 * SR))
            r = self.worker.lyrics(np.clip(resample_poly(vx[lo:hi], 1, 3), -1, 1), self.src_lang or "auto", " ".join(hist), True)
            if r.get("ok", True): out += plan_phrases(r.get("words", []), (base + lo) / SR)
        return out

    def _translate_group(self, grp):
        """Translates a multi-line sentence as a whole and spreads it over its lines (runs in the single 'prep' thread)."""
        g = grp["ph"]; grp["done"] = True
        ad = getattr(self.worker, "adapt_group", None)
        if len(g) < 2 or ad is None: return
        lang = self.src_lang or "en"
        key = norm_text(" ".join(q["text"] for q in g))
        got = self.cache_grp.get(key)
        if got is None:
            for k, v in list(self.cache_grp.items())[-30:]:
                if len(v) == len(g) and difflib.SequenceMatcher(None, key, k).ratio() >= 0.9: got = v; break
        if got is None:
            lines = [dict(text=q["text"], dur=q["e"] - q["s"], n_syl=singing.count_syllables(q["text"], lang)) for q in g]
            r = ad(lines, lang, self.dst, 5)
            if not r.get("ok"): return                                 # falls back to line by line
            got = r["lines"]; self.cache_grp[key] = got
        for q, t in zip(g, got):
            if t.strip(): q["tr"] = t

    def _prep(self, ph, win_lo, win_hi):
        """Translation + spoken voice of one line (runs one line ahead of the singing)."""
        if self.stop.is_set(): return None
        if self.live and self.started and ph["e"] * SR < self.play + int(0.5 * SR):
            self._note(f"Line already played, skipped: '{ph['text']}' (the PC is slower than the delay: raise Delay)"); return None
        cfg = self.cfg; t0 = time.perf_counter()
        self._stg("syn", f"Translating '{ph['text'][:40]}'")
        grp = ph.get("grp")
        if grp is not None and not grp["done"]: self._translate_group(grp)
        s0 = max(0, int(ph["s"] * SR)); e0 = int(ph["e"] * SR)
        lo, hi = max(win_lo, s0 - SR), min(win_hi, e0 + SR)
        seg = self.voc.read(lo, hi - lo)
        s, e = refine_bounds(seg, s0, e0, lo, hi)
        s = max(s - int(0.04 * SR), 0)
        dur = (e - s) / SR
        text = ph["text"]; lang = self.src_lang or "en"
        key = norm_text(text)
        tr = ph.get("tr") or self.cache_tr.get(key)
        if tr is None:                                                  # repeated lines (chorus) keep the SAME translation
            for k, v in list(self.cache_tr.items())[-60:]:
                if difflib.SequenceMatcher(None, key, k).ratio() >= 0.9: tr = v; break
        t1 = time.perf_counter()
        if tr is None:
            a = self.worker.adapt(text, lang, self.dst, dur, singing.count_syllables(text, lang), 4)
            if not a.get("ok"): raise RuntimeError(a.get("err", "translation failed"))
            tr = a["text"]
        self.cache_tr[key] = tr
        t2 = time.perf_counter()
        speed = float(cfg.get("speed", 1.0))
        est = singing.count_syllables(tr, self.dst) * 0.20              # natural length of the line. Vowels get stretched to the notes, so the speech
        speed = min(1.15, speed * max(1.0, est / (dur * 1.3)))          # XTTS slurs words when it speaks fast: the singing stage shortens the VOWELS instead
                                                                        # (down to 40 %), consonants stay at natural speed, like a real singer
        ck = (norm_text(tr), round(speed, 2))
        wav = self.cache_tts.get(ck); fresh = False
        if wav is None:
            got = self._tts_load(tr, speed)
            if got is not None:
                wav, self._pwer[ck] = got; self.cache_tts[ck] = wav; self.pc.hits["tts"] += 1
        if wav is None:
            fresh = True
            self._stg("syn", f"Voice engine is speaking '{tr[:40]}'")
            if hasattr(self.worker, "tries"): self.worker.tries = 1 if self.fast() else min(4, self.base_tries + (1 if self.rich() else 0))
            wav = self.worker.speak(tr, self.dst, speed)
            dn = len(wav) / 24000
            if dn > 2.0 * dur and dn > 1.0 and speed < 1.1 and not self.fast():                 # very rare: a second pass costs a full XTTS run
                wav = self.worker.speak(tr, self.dst, min(1.15, speed * dn / (dur * 1.3)))
            self.cache_tts[ck] = wav
        t3 = time.perf_counter()
        last = getattr(self.worker, "last", {}) or {}
        wer0 = float(last.get("wer", 0.0)) if fresh else self._pwer.get(ck, 0.0)
        if fresh: self._tts_save(tr, speed, wav, wer0)
        if wer0 > 0.45: self._note(f"The voice engine could not say '{tr[:50]}' clearly (heard: '{str(last.get('heard', ''))[:50]}')")
        return dict(s=s, e=e, text=text, tr=tr, wav=wav, t0=t0, t1=t1, t2=t2, t3=t3, wer=wer0)

    def _tts_key(self, tr, speed):
        v = str(getattr(self.worker, "voice", "") or "")
        try:
            if v and not v.startswith("builtin:") and os.path.exists(v): v += f"|{os.path.getmtime(v)}"
        except Exception: pass
        return hashlib.sha1(f"{self.dst}|{v}|{norm_text(tr)}|{speed:.2f}".encode()).hexdigest()[:24]

    def _tts_load(self, tr, speed):
        if self.pc is None: return None
        z = self.pc.get_arr(self.pc.lines, "tts_" + self._tts_key(tr, speed))
        if z is None: return None
        wer, chk = float(z["wer"]), bool(z["chk"])
        if (chk and wer <= 0.3) or (not chk and self.fast()):      # a line made without the listening check is redone when the PC has time
            return z["w"].astype(np.float32), wer
        return None

    def _tts_save(self, tr, speed, wav, wer):
        if self.pc is None or len(wav) < 2400 or wer > 0.45: return
        chk = int(getattr(self.worker, "tries", 1)) > 1
        self.pc.put_arr(self.pc.lines, "tts_" + self._tts_key(tr, speed), w=np.asarray(wav, np.float16), wer=np.float32(wer), chk=np.bool_(chk))

    def _save_trans(self):
        if self.pc is None or not self.pc.key or self.live or self._fast: return
        n = (len(self.cache_tr), len(self.cache_grp))
        if n == self._tr_saved: return
        self._tr_saved = n
        self.pc.put_json(self.pc.dir, "trans_" + self.dst, dict(a=dict(list(self.cache_tr.items())[-400:]), g=dict(list(self.cache_grp.items())[-200:])))

    def rich(self):
        """The PC is much faster than the song: the spare speed is spent on quality (one more try per spoken line,
        every sung line is listened to)."""
        if self._fast or self.live: return False
        r = self.rtf()
        return r is not None and r >= 1.6 and self.stats["lines"] >= 4

    def _place(self, pr):
        cfg = self.cfg; s, e, tr, wav, text = pr["s"], pr["e"], pr["tr"], pr["wav"], pr["text"]
        ref = self.voc.read(s, e - s)
        self._stg("syn", "Singing the line")
        out, info = self._sing_best(pr, ref)
        if self.octave is None and info.get("voiced_ref", 0) > 40: self.octave = info["octave"]      # one register for the whole song
        rms = lambda v: float(np.sqrt(np.mean(np.square(v)))) if len(v) else 0.0
        pre = out; t3 = time.perf_counter()
        if self.rvc is not None:
            out = np.asarray(self.rvc(out), np.float32)[:len(out)]
            if len(out) < len(ref): out = np.pad(out, (0, len(ref) - len(out)))
            if rms(out) < 0.05 * rms(pre):                              # the RVC model gave back (almost) silence
                self._note(f"RVC returned silence for '{tr}': using the base voice for this line"); out = pre
        t4 = time.perf_counter()
        if self.log:
            self.log.info(f"Song line {s / SR:.1f}-{e / SR:.1f}s: speech {len(wav) / 24000:.2f}s rms {rms(wav):.4f} | sung rms {rms(pre):.4f} "
                          f"| final rms {rms(out):.4f} | original voice rms {rms(ref):.4f} | {info}")
        if rms(out) < 1e-4:                                             # nothing audible: keep the original voice for this line
            self._note(f"No sung audio for '{tr}' (speech rms {rms(wav):.4f}): original voice kept")
            with self.lock:
                self.lines.append(dict(s=round(s / SR, 2), e=round(e / SR, 2), src=text, dst=tr + "  [no audio]", ms=0))
            return
        self._dump(pr, ref, pre, out)
        out = match_level(out, ref, 1.0)
        f = min(int(0.02 * SR), len(out) // 4)
        self.sung.write(s, out, add=True)
        cov = np.ones(len(out), np.float32)
        if f: cov[:f] = np.linspace(0, 1, f); cov[-f:] = np.linspace(1, 0, f)
        self.cover.maxwrite(s, cov)
        st = self.stats; st["lines"] += 1
        if self.log and st["lines"] % 4 == 0: self.log.info(self._summary())
        st["tr_ms"] += int((pr["t2"] - pr["t1"]) * 1000); st["tts_ms"] += int((pr["t3"] - pr["t2"]) * 1000); st["rvc_ms"] += int((t4 - t3) * 1000)
        with self.lock:
            self.lines.append(dict(s=round(s / SR, 2), e=round(e / SR, 2), src=text, dst=tr, ms=int((time.perf_counter() - pr["t0"]) * 1000)))
            self.lines[:] = self.lines[-120:]

    def _timing(self):
        st = self.stats; n = st["lines"]
        if n < 2: return ""
        f = lambda k: st[k] / n / 1000
        return (f"per line: translate {f('tr_ms'):.1f} s, voice {f('tts_ms'):.1f} s, sing {f('sing_ms'):.1f} s, check {f('chk_ms'):.1f} s, RVC {f('rvc_ms'):.1f} s"
                f" · per song second: lyrics {st['lyr_ms'] / max(1, st['lyr_s']) / 1000:.2f} s, separation {st['sep_ms'] / max(1, st['sep_s']) / 1000:.2f} s")

    def _summary(self):
        st = self.stats; n = max(1, st["lines"]); r = self.rtf()
        return (f"Song speed after {st['lines']} lines | per line: translate {st['tr_ms'] // n} ms, voice {st['tts_ms'] // n} ms, "
                f"sing {st['sing_ms'] // n} ms, check {st['chk_ms'] // n} ms, rvc {st['rvc_ms'] // n} ms | per second of song: "
                f"lyrics {st['lyr_ms'] / max(1, st['lyr_s']):.0f} ms, separation {st['sep_ms'] / max(1, st['sep_s']):.0f} ms"
                + (f" | overall {r:.2f}x real time" if r else "")
                + (f" | GPU turns: {self.gate.summary()}" if self.gate is not None and self.gate.stats else "")
                + (f" | reused from disk: separation {self.pc.hits['sep']}, lyrics {self.pc.hits['lyr']}, voice {self.pc.hits['tts']}" if self.pc is not None and any(self.pc.hits.values()) else ""))

    def _sing_best(self, pr, ref):
        """Gives the spoken line its melody. Then Whisper listens to the result: if the words got lost (much worse than the
        plain speech) the line is sung again with other settings and the clearest version is kept."""
        cfg = self.cfg; wav, tr = pr["wav"], pr["tr"]
        kw = dict(transpose=float(cfg.get("transpose", 0)), voice_center=self.voice_center, follow=float(cfg.get("follow", 0.5)),
                  octave=self.octave, n_syl=singing.count_syllables(tr, self.dst))
        ts_ = time.perf_counter()
        out, info = singing.sing_phrase(wav, 24000, ref, SR, engine=cfg.get("sing_engine", "auto"), align=cfg.get("sing_align", "syl"), **kw)
        pr["t_sing"] = ts_
        t0 = time.perf_counter(); st = self.stats; st["sing_ms"] += int((t0 - pr["t_sing"]) * 1000) if "t_sing" in pr else 0
        chk = getattr(self.worker, "check", None)
        every = 1 if (len(self.chk_hist) < 6 or any(self.chk_hist) or self.rich()) else 4       # all clear lately: listen to one line in four only
        if chk is None or not cfg.get("verify_sung", not self.live) or st["lines"] % every or self.fast(): return out, info
        w0 = chk(out, tr, self.dst)
        st["chk_ms"] += int((time.perf_counter() - t0) * 1000)
        if w0 is None: return out, info
        self.chk_hist.append(w0 > max(0.3, pr.get("wer", 0.0) + 0.25))
        info["wer_sung"] = round(w0, 2); info["wer_said"] = round(pr.get("wer", 0.0), 2)
        if w0 > max(0.3, pr.get("wer", 0.0) + 0.25):
            best = (w0, out, info)
            for eng, al in (("auto", "runs"), ("legacy", "syl")):
                o2, i2 = singing.sing_phrase(wav, 24000, ref, SR, engine=eng, align=al, **kw)
                w2 = chk(o2, tr, self.dst)
                if w2 is not None and w2 < best[0] - 0.05:
                    i2["wer_sung"] = round(w2, 2); i2["wer_said"] = info["wer_said"]; best = (w2, o2, i2)
                if w2 is not None and w2 <= 0.2: break
            out, info = best[1], best[2]; info["retried"] = True
        return out, info

    def _dump(self, pr, ref, pre, out):
        """The first lines of the song are saved as wav files (tr_cache/song_debug) to hear which step spoils the words."""
        d = self.cfg.get("_debug_dir")
        if not d or self.stats["lines"] >= 8: return
        try:
            import wave
            from pathlib import Path
            Path(d).mkdir(parents=True, exist_ok=True); n = self.stats["lines"] + 1
            for tag, x, sr in (("1_spoken_by_voice_engine", pr["wav"], 24000), ("2_original_singer", ref, SR), ("3_sung_before_rvc", pre, SR), ("4_final", out, SR)):
                with wave.open(str(Path(d) / f"line{n:02d}_{tag}.wav"), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
                    w.writeframes((np.clip(np.asarray(x, np.float32), -1, 1) * 32767).astype("<i2").tobytes())
        except Exception as e:
            if self.log: self.log.warning(f"Could not save the debug audio: {e}")

    def _note(self, m):
        self.stats["note"] = m
        if self.log: self.log.warning(m)

    def trim(self):
        keep = self.play - 3 * SR
        if keep > 0:
            for t in (self.inst, self.voc, self.sung, self.cover): t.trim(keep)
            if hasattr(self.src, "raw"): self.src.raw.trim(keep)

    # ---------------------------------------------------------------- playback (called by the sound card)
    def rtf(self):
        """How fast the PC translates: seconds of song finished per second of work (>= 1 means real time)."""
        h = [x for x in self.rate_hist if x[0] >= time.time() - 90]
        if len(h) < 2 or h[-1][0] - h[0][0] < 6: return None
        return (h[-1][1] - h[0][1]) / SR / (h[-1][0] - h[0][0])

    def fast(self):
        """True when the PC cannot keep up with the song: the optional quality checks are dropped until it can again.
        Hysteresis: it switches on below 0.85x (live) / 0.9x (file) and off again only with a clear margin, so it does not flap."""
        r = self.rtf()
        if r is None or self.stats["lines"] < 2: return self._fast
        lo, hi = (0.85, 0.97) if self.live else (0.9, 1.3)
        if not self._fast and r < lo:
            self._fast = True; self._note("Fast mode: the PC is slower than the song, so the optional quality checks are paused to keep up")
        elif self._fast and r >= hi:
            self._fast = False; self._note("The PC keeps up again: quality checks back on")
        return self._fast

    def _start_need(self):
        """Seconds (in samples) that must be ready before playing starts, so that it never has to stop afterwards."""
        if self.live: return self.delay
        total = self.total / SR; rate = self.rtf()
        need = 10.0
        if rate is not None and rate < 1.0:                           # slower than the music: wait just enough to finish in time
            need = max(need, total - rate * (total - 8.0))
        return int(min(need, total) * SR)

    def render(self, n):
        """n samples of stereo audio to play now. It only plays lines that are already translated: if the PC cannot keep up
        it waits ('buffering') instead of letting the original voice through."""
        z = np.zeros((n, 2), np.float32)
        if self.stop.is_set() or self.paused: return z
        p = self.play; fin = self.proc_done; ahead = self.commit - p
        if self.buffering:
            need = self._start_need() if not self.started else min(6 * SR, self._start_need())
            if ahead >= need or (fin and ahead > 0):
                self.buffering = False; self.started = True
            else:
                r = self.rtf(); sp = f" · speed {r:.1f}×" if r else ""
                self.state = "buffering"
                self.msg = (f"Preparing the translation… {self.commit / SR:.0f} s ready, playing starts at {(p + need) / SR:.0f} s{sp}"
                            f" · now: {self._stages() or 'starting'}")
                return z
        elif ahead < n + int(0.25 * SR) and not fin:
            self.buffering = True; self.state = "buffering"; return z
        if self.total is not None and p >= self.total:
            self.ended = True; self.state = "ended"; return z
        self.state = "playing"; self.msg = ""
        idx = p + np.arange(n)
        inst = self.inst.read(p, n)
        if self.live and p + n > self.sep_done:                       # (cannot normally happen: lines are ready before they play)
            raw = self.src.raw.read(p, n); m = (idx >= self.sep_done)[:, None]
            inst = np.where(m, raw, inst)
        sung = self.sung.read(p, n); cov = self.cover.read(p, n); voc = self.voc.read(p, n)
        og = np.where(idx < self.commit, self.adlib, 0.0) * (1.0 - cov)
        v = sung * self.vgain + voc * og
        out = inst * self.mgain + v[:, None]
        self.play = p + n
        return np.clip(out, -1.0, 1.0).astype(np.float32)

    def status(self):
        with self.lock: lines = list(self.lines[-60:])
        p = self.play / SR
        cur = next((i for i, l in enumerate(lines) if l["s"] <= p <= l["e"] + 0.3), -1)
        tot = (self.total / SR) if self.total else 0
        return dict(state=self.state, msg=self.msg, err=self.err, mode=self.cfg.get("mode"), play=round(p, 1), total=round(tot, 1),
                    commit=round(self.commit / SR, 1), sep=round(self.sep_done / SR, 1), buffer=round((self.commit - self.play) / SR, 1),
                    lang=self.src_lang, delay=round(((self.src.avail() - self.play) / SR) if self.live else 0), rtf=(round(self.rtf(), 2) if self.rtf() else None), lines=lines, cur=cur, fast=bool(self._fast), timing=self._timing(), stats=self.stats, paused=self.paused)


class FileSource:
    def __init__(self, audio): self.audio = audio; self.total = len(audio)
    def avail(self): return self.total
    def get(self, lo, hi): return self.audio[lo:hi]


class LiveSource:
    """What an app is playing, captured by AppTap and stored (only recent audio is kept)."""
    total = None

    def __init__(self): self.raw = Track(2); self.n = 0
    def push(self, blk): self.raw.write(self.n, blk); self.n += len(blk)
    def avail(self): return self.n
    def get(self, lo, hi): return self.raw.read(lo, hi - lo)


# ============================================================ real backends + HTTP routes
def register(app, ctx, tr):
    """ctx: the server (Engine, SR, ROOT, MODELS, logger, load_audio, SONGS, AppTap).  tr: helpers from translator.py."""
    import queue
    from fastapi import APIRouter, Body

    logger, load_audio, ROOT = ctx["logger"], ctx["load_audio"], ctx["ROOT"]
    SONGS = ctx.get("SONGS", ROOT / "songs")
    call, worker_alive, T = tr["call"], tr["worker_alive"], tr["T"]
    r = APIRouter(prefix="/api/trs")
    G = {"s": None, "stream": None, "tap": None, "sep": ctx.get("separator"), "eng": None, "stopev": None}

    class Worker:
        def __init__(self, voice, tries=3): self.voice = voice; self.tries = tries; self.last = {}

        def lyrics(self, a16, src, prompt, relaxed=False, fast=False):
            body = dict(audio=base64.b64encode((a16 * 32767).astype("<i2").tobytes()).decode(), src=src, prompt=prompt[-300:], relaxed=relaxed, fast=fast)
            return call("/song/lyrics", body, timeout=600)

        def adapt_group(self, lines, src, dst, n=5):
            return call("/song/adapt_group", dict(lines=lines, src=src, dst=dst, n=n), timeout=180)

        def adapt(self, text, src, dst, dur, n_syl, n=4):
            return call("/song/adapt", dict(text=text, src=src, dst=dst, dur=dur, n_syl=n_syl, n=n), timeout=120)

        def speak(self, text, dst, speed):
            x = call("/song/speak", dict(text=text, dst=dst, voice=self.voice, speed=speed, tries=self.tries), timeout=600)
            if not x.get("ok"): raise RuntimeError(x.get("err", "voice failed"))
            self.last = dict(wer=x.get("wer", 0.0), heard=x.get("heard", ""), tries=x.get("tries", 1))
            return np.frombuffer(base64.b64decode(x["audio"]), "<i2").astype("float32") / 32768.0

        def check(self, x48, text, lang):
            """How well does a sung line (48 kHz) get understood? Whisper listens to it. None if it cannot be checked."""
            a16 = np.clip(resample_poly(np.asarray(x48, np.float32), 1, 3), -1, 1)
            r = call("/song/check", dict(audio=base64.b64encode((a16 * 32767).astype("<i2").tobytes()).decode(), text=text, lang=lang), timeout=120)
            return r.get("wer") if r.get("ok") else None

    class Demucs:
        """Voice / instrumental split with Demucs (the same model family the app already uses)."""
        def __init__(self):
            import torch
            from demucs.pretrained import get_model
            self.torch = torch; self.dev = "cuda" if torch.cuda.is_available() else "cpu"
            self.half = self.dev == "cuda"                     # half precision: about twice as fast; falls back by itself if this GPU/driver refuses
            logger.info("Song translator: loading Demucs…")
            self.m = get_model("htdemucs").to(self.dev).eval(); self.vi = self.m.sources.index("vocals")
            try: self(np.zeros((SR * 2, 2), "float32"))        # warm-up: the first real window is not slow
            except Exception as e: logger.warning(f"Demucs warm-up failed: {e}")

        def __call__(self, x, lo=0):
            if gate is None: return self._run(x, lo)
            with gate.hold("demucs"): return self._run(x, lo)

        def _run(self, x, lo=0):
            torch = self.torch
            import torchaudio.functional as AF
            from demucs.apply import apply_model
            xt = torch.from_numpy(np.ascontiguousarray(x.T)).to(self.dev)
            x44 = AF.resample(xt, SR, 44100)
            ref = x44.mean(0); mu, sd = ref.mean(), ref.std() + 1e-6
            inp = ((x44 - mu) / sd)[None]
            st = None
            with torch.inference_mode():
                if self.half:
                    try:
                        with torch.autocast("cuda", dtype=torch.float16):
                            st = apply_model(self.m, inp, device=self.dev, split=True, overlap=0.1, progress=False)[0].float()
                        if not torch.isfinite(st).all(): raise FloatingPointError("half precision gave invalid numbers")
                    except Exception as e:
                        logger.warning(f"Demucs half precision not usable ({type(e).__name__}: {e}): using full precision"); self.half = False; st = None
                if st is None:
                    st = apply_model(self.m, inp, device=self.dev, split=True, overlap=0.1, progress=False)[0]
            v = st[self.vi] * sd + mu
            i = x44 - v
            back = lambda t: AF.resample(t, 44100, SR)[:, :len(x)].cpu().numpy().T.astype("float32")
            return back(v), back(i)

    sep_lock = threading.Lock()
    try:                                                              # one GPU job at a time with the translator engine (same lock file)
        from tr_text import GpuGate
        def _gate_on():
            try:
                import torch
                return torch.cuda.is_available() and not (ROOT / "tr_cache" / "no_gpu_gate").exists()    # create that file to switch it off
            except Exception: return False
        gate = GpuGate(ROOT / "tr_cache" / "gpu.lock", _gate_on)
    except Exception:
        gate = None

    def ensure_sep():
        with sep_lock:
            if G["sep"] is None: G["sep"] = Demucs()
        return G["sep"]

    def rvc_runner(eng):
        def _run(x48):
            lead = int(0.25 * SR); x = np.concatenate([np.zeros(lead, "float32"), x48.astype("float32")])
            n, N = eng.bf, len(x); D = eng.pipeline_delay(); blocks = -(-(N + D) // n)
            src = np.zeros((blocks * n, 2), "float32"); src[:N] = x[:, None]
            for nm in ("inp", "inp16", "sola"):
                try: getattr(eng, nm).zero_()
                except Exception: pass
            out = []
            for b in range(blocks):
                eng.process(src[b * n:(b + 1) * n]); out.append(np.asarray(eng.last_voice, "float32").reshape(-1).copy())
            return np.concatenate(out)[D + lead:D + N]

        def run(x48):
            if gate is None: return _run(x48)
            with gate.hold("rvc"): return _run(x48)
        return run

    def teardown():
        s, G["s"] = G["s"], None
        if s: s.close()
        st, G["stream"] = G["stream"], None
        if st:
            try: st.abort(); st.close()
            except Exception: pass
        if G["stopev"]: G["stopev"].set()
        tp, G["tap"] = G["tap"], None
        if tp:
            try: tp.close()
            except Exception: pass
        G["eng"] = None
        try:
            import torch; torch.cuda.empty_cache()
        except Exception: pass

    def launch(cfg):
        import sounddevice as sd
        if T.running: raise RuntimeError("Stop the live translator first (the Translate card above).")
        st = worker_alive()
        if not st or st.get("state") != "ready": raise RuntimeError("Start the translator engine first.")
        if cfg["dst"] not in tr["LANGS"]: raise RuntimeError("Choose the language of the new voice.")
        voice = tr["resolve_voice"](cfg)
        rvc, center, box = None, None, {}
        audio_box = {}
        if cfg["mode"] != "app":                                       # decoding the file takes seconds: do it meanwhile
            sp_ = SONGS / Path(cfg["song"]).name
            if not sp_.exists(): raise RuntimeError("Song not found")
            def dec():
                try: audio_box["a"] = load_audio(sp_)
                except Exception as e: audio_box["err"] = e
            threading.Thread(target=dec, daemon=True).start()
        th = None
        if cfg.get("model"):                                           # the RVC model loads while Demucs is being readied
            def prep_rvc():
                args = (cfg["model"], cfg.get("index"), cfg.get("key", 0), cfg.get("index_rate", 0.3))
                try: box["eng"] = tr["rvc_prepare"](*args, block=4.0, extra=1.5)         # a whole line in ONE pass (0.5 s blocks re-read 3 s each: about 5x the work)
                except Exception as e:
                    logger.warning(f"RVC with long blocks failed ({type(e).__name__}: {e}): using the standard blocks")
                    try: box["eng"] = tr["rvc_prepare"](*args)
                    except Exception as e2: box["err"] = e2
            th = threading.Thread(target=prep_rvc, daemon=True); th.start()
        threading.Thread(target=lambda: call("/song/prepare", dict(voice=voice), timeout=120), daemon=True).start()   # voice cloning latents
        ensure_sep()
        if th:
            th.join()
            if "err" in box: raise box["err"]
            G["eng"] = box["eng"]; rvc = rvc_runner(G["eng"])
        if cfg["mode"] == "app":
            AppTap = ctx.get("AppTap")
            if AppTap is None: raise RuntimeError("Run install_translator.py again: this server cannot listen to apps yet.")
            src = LiveSource(); bf = SR // 10; q = queue.Queue(maxsize=200); ev = threading.Event(); G["stopev"] = ev
            tap = AppTap(bf, q, ev, mute=bool(cfg.get("mute", True)), pid=cfg.get("app_pid"), hint=str(cfg.get("app_hint") or "")); tap.start(); G["tap"] = tap

            def cap():
                while not ev.is_set():
                    try: src.push(q.get(timeout=0.3))
                    except queue.Empty: pass
            threading.Thread(target=cap, daemon=True).start()
        else:
            while "a" not in audio_box and "err" not in audio_box: time.sleep(0.05)
            if "err" in audio_box: raise audio_box["err"]
            src = FileSource(audio_box["a"])
        dbg = ROOT / "tr_cache" / "song_debug"
        try:
            import shutil; shutil.rmtree(dbg, ignore_errors=True)
        except Exception: pass
        cfg["_debug_dir"] = str(dbg)
        cfg["_cache_dir"] = str(ROOT / "tr_cache" / "song_cache")
        cfg["_song_key"] = song_key(SONGS / Path(cfg["song"]).name) if cfg["mode"] != "app" else None
        s = Session(cfg, src, G["sep"], Worker(voice, int(cfg.get("tts_tries", 2 if cfg["mode"] == "app" else 3))), rvc, logger, center, gate=gate); G["s"] = s
        dev = cfg.get("out_dev"); s.start()

        def cb(out, frames, t, status):
            out[:] = s.render(frames)
        G["stream"] = sd.OutputStream(device=dev, samplerate=SR, channels=2, dtype="float32", blocksize=1024, callback=cb, latency="high")
        G["stream"].start()

    @r.post("/start")
    def start(d: dict = Body(...)):
        try:
            teardown(); launch(dict(d)); return {"ok": True}
        except Exception as e:
            logger.exception("Song translation could not start"); teardown()
            return {"ok": False, "err": f"{type(e).__name__}: {e}"}

    @r.post("/warm")
    def warm():
        """Called when the Translate tab opens: Demucs is loaded and warmed up in the background, so starting a song is quick."""
        def go():
            try: ensure_sep()
            except Exception as e: logger.warning(f"Demucs could not be preloaded: {e}")
        if G["sep"] is None: threading.Thread(target=go, daemon=True).start()
        return {"ok": True}

    @r.post("/stop")
    def stop(): teardown(); return {"ok": True}

    @r.post("/pause")
    def pause():
        s = G["s"]
        if s: s.paused = not s.paused
        return {"ok": True, "paused": bool(s and s.paused)}

    @r.get("/status")
    def status():
        s = G["s"]
        if s is None: return {"running": False, "state": "idle"}
        d = s.status(); d["running"] = not s.stop.is_set() or d["state"] == "error"; return d

    app.include_router(r)
    logger.info("Song translation loaded.")
