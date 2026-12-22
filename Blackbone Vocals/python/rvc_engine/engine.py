"""Motore RVC di Blackbone Vocals: estrazione voce (contentvec), tono (rmvpe/harvest/dio), conversione.

Pensato per essere tenuto in memoria: set_source() calcola UNA volta feature e tono della voce,
poi render() cambia tono/indice/protezione rigenerando solo la parte finale (molto piu' veloce).
"""
import os
import time
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WEIGHTS = os.environ.get("BB_RVC_WEIGHTS") or os.path.join(HERE, "weights")

URLS = {
    "rmvpe.pt": ["https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt"],
    "contentvec/config.json": ["https://huggingface.co/lengyue233/content-vec-best/resolve/main/config.json"],
    "contentvec/pytorch_model.bin": [
        "https://huggingface.co/lengyue233/content-vec-best/resolve/main/pytorch_model.bin"],
}
MIN_BYTES = {"rmvpe.pt": 100_000_000, "contentvec/config.json": 200,
             "contentvec/pytorch_model.bin": 150_000_000}

F0_MIN, F0_MAX = 50.0, 1100.0
F0_MEL_MIN = 1127 * np.log(1 + F0_MIN / 700)
F0_MEL_MAX = 1127 * np.log(1 + F0_MAX / 700)


def weights_status():
    st = {}
    for rel in URLS:
        p = os.path.join(WEIGHTS, *rel.split("/"))
        st[rel] = os.path.isfile(p) and os.path.getsize(p) >= MIN_BYTES[rel]
    return st


def download_weights(progress=lambda m: None):
    os.makedirs(WEIGHTS, exist_ok=True)
    for rel, urls in URLS.items():
        dst = os.path.join(WEIGHTS, *rel.split("/"))
        if os.path.isfile(dst) and os.path.getsize(dst) >= MIN_BYTES[rel]:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        last = None
        for url in urls:
            try:
                progress("Scarico %s ..." % rel)
                req = urllib.request.Request(url, headers={"User-Agent": "BlackboneVocals/1.0"})
                with urllib.request.urlopen(req, timeout=60) as r, open(dst + ".part", "wb") as f:
                    total = int(r.headers.get("Content-Length") or 0)
                    done, tick = 0, time.time()
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                        done += len(b)
                        if total and time.time() - tick > 1.0:
                            tick = time.time()
                            progress("Scarico %s: %d%%" % (rel, 100 * done // total))
                os.replace(dst + ".part", dst)
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = "%s -> %s" % (url, e)
        if last:
            raise RuntimeError("Download fallito: %s. Puoi scaricarlo a mano e metterlo in: %s" % (last, dst))
    return weights_status()


def load_audio(path, sr=16000):
    import scipy.signal as sig
    try:
        import soundfile as sf
        x, fs = sf.read(path, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
    except Exception:  # noqa: BLE001
        import librosa
        x, fs = librosa.load(path, sr=None, mono=True)
        x = x.astype(np.float32)
    if fs != sr:
        g = np.gcd(int(fs), int(sr))
        x = sig.resample_poly(x, sr // g, fs // g).astype(np.float32)
    return x


class RvcEngine:
    def __init__(self, log=lambda m: None):
        import torch
        self.log = log
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model = None
        self.version = "v2"
        self.sr = 40000
        self.index = None
        self.big_npy = None
        self.hubert = None
        self.rmvpe = None
        self.src = None  # cache sorgente

    # ---------- modello ----------
    def load_model(self, pth, index=""):
        import torch
        from synth import build_from_checkpoint
        try:
            ckpt = torch.load(pth, map_location="cpu", weights_only=False)
        except TypeError:
            ckpt = torch.load(pth, map_location="cpu")
        model, version, sr = build_from_checkpoint(ckpt)
        self.model = model.to(self.device).float()
        self.version, self.sr = version, sr
        self.index = self.big_npy = None
        note = ""
        if index and os.path.isfile(index):
            try:
                import faiss
                self.index = faiss.read_index(index)
                self.big_npy = self.index.reconstruct_n(0, self.index.ntotal)
            except ImportError:
                note = "faiss non installato: indice ignorato (la voce funziona, ma meno fedele)."
            except Exception as e:  # noqa: BLE001
                note = "indice non leggibile (%s): ignorato." % e
        return {"version": version, "sr": sr, "device": str(self.device),
                "index": self.index is not None, "note": note}

    # ---------- estrattori ----------
    def _hubert(self):
        if self.hubert is not None:
            return self.hubert
        import torch
        try:
            from transformers import HubertModel
        except ImportError as e:  # noqa: BLE001
            raise RuntimeError("Manca il pacchetto 'transformers' (pip install transformers).") from e

        class HubertModelWithFinalProj(HubertModel):
            def __init__(self, config):
                super().__init__(config)
                self.final_proj = torch.nn.Linear(config.hidden_size, config.classifier_proj_size)

        d = os.path.join(WEIGHTS, "contentvec")
        if not os.path.isfile(os.path.join(d, "pytorch_model.bin")):
            raise RuntimeError("Modelli di supporto non scaricati: usa 'Scarica modelli di supporto' nel pannello Voci RVC.")
        self.hubert = HubertModelWithFinalProj.from_pretrained(d).to(self.device).eval()
        return self.hubert

    def _rmvpe(self):
        if self.rmvpe is not None:
            return self.rmvpe
        import torch
        from rmvpe import E2E0, MelSpectrogram
        p = os.path.join(WEIGHTS, "rmvpe.pt")
        if not os.path.isfile(p):
            raise RuntimeError("rmvpe.pt non scaricato: usa 'Scarica modelli di supporto'.")
        m = E2E0(4, 1, (2, 2)).eval()
        sd = torch.load(p, map_location="cpu", weights_only=False)
        if isinstance(sd, dict) and "model" in sd:
            sd = sd["model"]
        res = m.load_state_dict(sd, strict=False)
        if len(res.missing_keys) > 4:
            raise RuntimeError("rmvpe.pt non compatibile (%d pesi mancanti): uso harvest." % len(res.missing_keys))
        mel = MelSpectrogram(128, 16000, 1024, 160, None, 30, 8000)
        self.rmvpe = (m.to(self.device), mel.to(self.device))
        return self.rmvpe

    def _f0(self, audio16, method):
        import scipy.signal as sig
        if method == "rmvpe":
            try:
                import torch
                import torch.nn.functional as F
                from rmvpe import to_local_average_f0
                m, mel_ex = self._rmvpe()
                a = torch.from_numpy(audio16).float().unsqueeze(0).to(self.device)
                n_frames = a.shape[1] // 160 + 1
                with torch.no_grad():
                    mel = mel_ex(a, center=True)
                    n = mel.shape[-1]
                    mel = F.pad(mel, (0, 32 * ((n - 1) // 32 + 1) - n), mode="reflect")
                    hidden = m(mel)[:, :n]
                    f0 = to_local_average_f0(hidden[:, :n_frames], thred=0.03)
                return np.asarray(f0, dtype=np.float32)
            except Exception as e:  # noqa: BLE001
                self.log("RMVPE non disponibile (%s): uso harvest." % e)
                method = "harvest"
        import pyworld
        x = audio16.astype(np.double)
        if method == "dio":
            f0, t = pyworld.dio(x, 16000, f0_floor=F0_MIN, f0_ceil=F0_MAX, frame_period=10)
            f0 = pyworld.stonemask(x, f0, t, 16000)
        else:
            f0, t = pyworld.harvest(x, 16000, f0_floor=F0_MIN, f0_ceil=F0_MAX, frame_period=10)
            f0 = sig.medfilt(f0, 3)
        return f0.astype(np.float32)

    def _features(self, audio16):
        import torch
        hub = self._hubert()
        core, ctx = 320 * 1000, 320 * 50  # 20 s di nucleo, 1 s di contesto (multipli di 320 campioni)
        outs = []
        pos, n = 0, len(audio16)
        with torch.no_grad():
            while pos < n:
                a0, a1 = max(0, pos - ctx), min(n, pos + core + ctx)
                seg = torch.from_numpy(audio16[a0:a1]).float().unsqueeze(0).to(self.device)
                if self.version == "v1":
                    h = hub(seg, output_hidden_states=True).hidden_states[9]
                    h = hub.final_proj(h)
                else:
                    h = hub(seg).last_hidden_state
                h = h[0].float().cpu()
                skip = (pos - a0) // 320
                last = pos + core >= n
                take = (h.shape[0] - skip) if last else min(core // 320, h.shape[0] - skip)
                outs.append(h[skip:skip + take])
                pos += core
        return torch.cat(outs, 0).numpy()  # [Tf, C] a 50 fps

    # ---------- sorgente (cache) ----------
    def set_source(self, path, f0_method="rmvpe"):
        import scipy.signal as sig
        if self.model is None:
            raise RuntimeError("Carica prima un modello.")
        audio = load_audio(path, 16000)
        bh, ah = sig.butter(5, 48, btype="high", fs=16000)
        audio = sig.filtfilt(bh, ah, audio).astype(np.float32)
        t0 = time.time()
        feats = self._features(audio)
        self.log("Feature voce: %.1fs" % (time.time() - t0))
        f0 = self._f0(audio, f0_method)
        self.src = {"path": path, "method": f0_method, "feats": feats, "f0": f0,
                    "dur": len(audio) / 16000.0}
        return {"duration": self.src["dur"], "frames": int(len(f0)),
                "voiced": float((f0 > 0).mean())}

    # ---------- conversione ----------
    def render(self, out_path, pitch=0.0, index_rate=0.5, protect=0.33, start=None, end=None):
        import torch
        import torch.nn.functional as F
        import soundfile as sf
        if self.model is None or self.src is None:
            raise RuntimeError("Carica un modello e una sorgente prima di convertire.")
        feats = self.src["feats"]
        if self.index is not None and index_rate > 0:
            key = id(self.big_npy)
            if self.src.get("retr_key") != key:  # la ricerca non dipende dal tono: si fa una volta
                sc, ix = self.index.search(feats.astype(np.float32), 8)
                w = np.square(1.0 / np.maximum(sc, 1e-9))
                w /= w.sum(axis=1, keepdims=True)
                self.src["retr"] = (self.big_npy[ix] * w[:, :, None]).sum(axis=1).astype(np.float32)
                self.src["retr_key"] = key
            feats = (index_rate * self.src["retr"] + (1 - index_rate) * feats).astype(np.float32)

        def up2(arr):  # 50 fps -> 100 fps
            t = torch.from_numpy(np.ascontiguousarray(arr)).unsqueeze(0)
            return F.interpolate(t.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)[0].numpy()

        f, f_orig = up2(feats), up2(self.src["feats"])
        f0 = self.src["f0"] * (2.0 ** (float(pitch) / 12.0))
        p_len = min(len(f), len(f0))
        f, f_orig, f0 = f[:p_len], f_orig[:p_len], f0[:p_len]
        mel = 1127 * np.log1p(f0 / 700)
        mel = np.where(mel > 0, (mel - F0_MEL_MIN) * 254 / (F0_MEL_MAX - F0_MEL_MIN) + 1, mel)
        coarse = np.rint(np.clip(mel, 1, 255)).astype(np.int64)
        f_in = f
        if protect < 0.5:  # consonanti/non-voce: tieni le feature originali (senza indice)
            pf = np.where(f0 > 0, 1.0, protect).astype(np.float32)[:, None]
            f_in = f * pf + f_orig * (1 - pf)
        a = 0 if start is None else max(0, int(start * 100))
        b = p_len if end is None else min(p_len, int(end * 100))
        if b <= a:
            raise RuntimeError("Intervallo vuoto.")
        seg_len, ctx, upp = 1000, 50, self.model.upp
        torch.manual_seed(1234)
        pieces = []
        i = a
        while i < b:
            j = min(b, i + seg_len)
            lo, hi = max(0, i - ctx), min(p_len, j + ctx)
            ph = torch.from_numpy(f_in[lo:hi]).unsqueeze(0).to(self.device)
            pc = torch.from_numpy(coarse[lo:hi]).unsqueeze(0).to(self.device)
            pf0 = torch.from_numpy(f0[lo:hi]).unsqueeze(0).to(self.device)
            ln = torch.tensor([hi - lo], device=self.device)
            sid = torch.zeros(1, dtype=torch.long, device=self.device)
            y = self.model.infer(ph, ln, pc, pf0, sid)[0, 0].float().cpu().numpy()
            pieces.append(y[(i - lo) * upp:(i - lo + (j - i)) * upp])
            i = j
        audio = np.concatenate(pieces)
        peak = float(np.abs(audio).max())
        if peak > 0.99:
            audio = audio / peak * 0.99
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        sf.write(out_path, audio, self.sr, subtype="PCM_16")
        return {"wav": out_path, "sr": self.sr, "seconds": len(audio) / self.sr}


def selftest(log=print):
    """Costruisce un modello casuale e verifica che l'intera catena giri (nessun peso reale)."""
    import torch
    from synth import SynthesizerTrnMsNSFsid, build_from_checkpoint, fold_weight_norm
    cfg = [1025, 32, 192, 192, 768, 2, 6, 3, 0.0, "1", [3, 7, 11], [[1, 3, 5]] * 3,
           [10, 10, 2, 2], 512, [16, 16, 4, 4], 109, 256, 40000]
    m = SynthesizerTrnMsNSFsid(cfg, "v2").eval()
    T = 120
    ph = torch.randn(1, T, 768)
    pitch = torch.randint(1, 255, (1, T))
    f0 = torch.rand(1, T) * 300 + 100
    torch.manual_seed(0)
    y = m.infer(ph, torch.tensor([T]), pitch, f0, torch.zeros(1, dtype=torch.long))
    ok = tuple(y.shape) == (1, 1, T * 400) and bool(torch.isfinite(y).all())
    log("selftest generatore: forma=%s finito=%s -> %s"
        % (tuple(y.shape), bool(torch.isfinite(y).all()), "OK" if ok else "ERRORE"))

    # checkpoint sintetico in formato RVC (weight_g/weight_v) per provare il caricamento
    sd = {}
    for k, v in m.state_dict().items():
        if k.endswith(".weight") and v.dim() > 1:
            dims = tuple(range(1, v.dim()))
            sd[k[:-len("weight")] + "weight_g"] = torch.sqrt((v.float() ** 2).sum(dim=dims, keepdim=True))
            sd[k[:-len("weight")] + "weight_v"] = v
        else:
            sd[k] = v
    ck = {"config": cfg, "weight": sd, "f0": 1, "version": "v2"}
    m2, ver, sr = build_from_checkpoint(ck)
    torch.manual_seed(0)
    y2 = m2.infer(ph, torch.tensor([T]), pitch, f0, torch.zeros(1, dtype=torch.long))
    same = tuple(y2.shape) == tuple(y.shape) and bool(torch.allclose(y, y2, atol=1e-5))
    log("selftest caricamento .pth: versione=%s sr=%d -> %s" % (ver, sr, "OK" if same else "ERRORE"))
    return bool(ok and same)