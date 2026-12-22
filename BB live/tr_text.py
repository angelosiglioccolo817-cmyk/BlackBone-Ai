"""
BlackBone Live - tr_text.py: small text helpers for the translator worker (no heavy imports, unit-tested).
  tts_text(text, lang)   cleans a translated line so the voice engine does not skip or misread words
  wer(ref, hyp, lang)    word error rate between what should be said and what Whisper heard (0 = perfect)
  GpuGate                one GPU job at a time ACROSS the two programs (main app: Demucs + RVC; engine: Whisper, translation, voice)
"""
import contextlib
import difflib
import os
import re
import threading
import time
import unicodedata

CHAR_LANGS = {"zh", "ja", "ko"}


def tts_text(t, lang="en"):
    t = re.sub(r"[♪♫♬♩*_#\[\]{}<>|\\/~^=@]", " ", t or "")
    t = re.sub(r"\.{2,}|…", ", ", t)
    t = re.sub(r"\s*[—–]\s*|\s-\s", ", ", t)
    t = re.sub(r"[\"“”„«»]", "", t)
    t = re.sub(r"\s+([,.!?;:])", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;:-")
    t = re.sub(r"(,\s*){2,}", ", ", t)
    if t and t[-1] not in ".!?。！？":
        t += "。" if lang in ("zh", "ja") else "."
    return t


def units(t, lang="en"):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    if lang in CHAR_LANGS:
        return [c for c in t if c.isalnum()]
    return re.findall(r"[^\W_]+", t)


def _same(a, b):
    return a == b or (len(a) >= 5 and len(b) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)


def wer(ref, hyp, lang="en"):
    r, h = units(ref, lang), units(hyp, lang)
    if not r:
        return 0.0
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            tmp = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (0 if _same(rw, hw) else 1))
            prev = tmp
    return min(1.0, d[len(h)] / len(r))


def has_repeat(text, n=2):
    """True when a run of n words appears twice ('no no', 'la la la', 'I love you, I love you'): lyrics repeat on purpose."""
    w = units(text)
    seen = set()
    for i in range(len(w) - n + 1):
        g = tuple(w[i:i + n])
        if g in seen:
            return True
        seen.add(g)
    return False


def split_fit(words, targets, durs, count_syl, rate_max=6.5):
    """Cuts a translated SENTENCE into len(targets) consecutive parts, one per sung line, so that each part has about the
    syllables of its line (cuts after a comma / full stop are preferred). Returns (parts, cost) or None."""
    k, n = len(targets), len(words)
    if k < 1 or n < k:
        return None
    pre = [0]
    for w in words:
        pre.append(pre[-1] + count_syl(w))

    def seg_cost(i, a, b):
        s = pre[b] - pre[a]; tg = max(1, targets[i]); r = s / tg; c = 0.0
        if r > 1.15: c += (r - 1.15) * 2.5                  # too many syllables for these notes
        if r < 0.6: c += (0.6 - r)                          # too few: the vowels would be dragged
        if s > durs[i] * rate_max: c += 1.5 + (s - durs[i] * rate_max) * 0.3
        return c

    INF = 1e9
    dp = [[INF] * (n + 1) for _ in range(k + 1)]; bp = [[0] * (n + 1) for _ in range(k + 1)]
    dp[0][0] = 0.0
    for i in range(1, k + 1):
        for b in range(i, n - (k - i) + 1):
            for a in range(i - 1, b):
                if dp[i - 1][a] >= INF: continue
                c = dp[i - 1][a] + seg_cost(i - 1, a, b)
                if i > 1 and not re.search(r"[,.;:!?…—-]$", words[a - 1]): c += 0.35
                if c < dp[i][b]: dp[i][b], bp[i][b] = c, a
    if dp[k][n] >= INF:
        return None
    cuts, b = [n], n
    for i in range(k, 0, -1):
        b = bp[i][b]; cuts.append(b)
    cuts = cuts[::-1]
    return [words[cuts[i]:cuts[i + 1]] for i in range(k)], dp[k][n]


class GpuGate:
    """Two programs that share one GPU slow each other down (the driver time-slices them, and when the memory is nearly full
    it is worse). This makes them take turns: hold('name') waits until nobody else is using the GPU through the gate.
    A lock file is used, so it works between processes; the operating system frees it if a program dies.
    It never blocks for good: after `timeout` seconds it lets the job through anyway."""

    def __init__(self, path, enabled=lambda: True, timeout=90.0):
        self.path, self.enabled, self.timeout = str(path), enabled, float(timeout)
        self._tl = threading.Lock(); self.stats = {}                    # name -> [uses, seconds waited, seconds held]

    def _try(self, f):
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _release(self, f):
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass

    @contextlib.contextmanager
    def hold(self, name="gpu"):
        try:
            on = bool(self.enabled())
        except Exception:
            on = False
        if not on:
            yield; return
        t0 = time.perf_counter(); f = None; got = False
        self._tl.acquire()
        try:
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                f = open(self.path, "a+b")
                if f.tell() == 0 and os.path.getsize(self.path) == 0:
                    f.write(b"0"); f.flush()
                while not (got := self._try(f)) and time.perf_counter() - t0 < self.timeout:
                    time.sleep(0.005)
            except Exception:
                got = False                                              # no lock file possible: just go on
            t1 = time.perf_counter()
            try:
                yield
            finally:
                if f is not None:
                    if got: self._release(f)
                    try: f.close()
                    except Exception: pass
                s = self.stats.setdefault(name, [0, 0.0, 0.0]); s[0] += 1; s[1] += t1 - t0; s[2] += time.perf_counter() - t1
        finally:
            self._tl.release()

    def summary(self):
        return ", ".join(f"{k} waited {v[1]:.1f} s over {v[0]} jobs" for k, v in sorted(self.stats.items()))
