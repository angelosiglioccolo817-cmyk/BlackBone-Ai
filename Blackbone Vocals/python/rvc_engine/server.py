"""Server RVC di Blackbone Vocals: legge comandi JSON (uno per riga) da stdin, risponde su stdout."""
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_out = sys.stdout


def send(obj):
    _out.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _out.flush()


def main():
    eng = None
    send({"event": "ready", "pid": os.getpid()})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        mid, cmd = msg.get("id"), msg.get("cmd")

        def prog(m, mid=mid):
            send({"id": mid, "event": "progress", "message": m})

        try:
            if cmd == "shutdown":
                send({"id": mid, "ok": True})
                return
            if cmd == "status":
                info = {"ok": True}
                try:
                    import torch
                    info.update(torch=torch.__version__, cuda=bool(torch.cuda.is_available()))
                except Exception as e:  # noqa: BLE001
                    info.update(ok=False, error="torch non disponibile: %s" % e)
                for mod in ("transformers", "faiss", "pyworld", "soundfile", "librosa"):
                    try:
                        __import__(mod)
                        info[mod] = True
                    except Exception:  # noqa: BLE001
                        info[mod] = False
                import engine as E
                info["weights"] = E.weights_status()
                info["weights_dir"] = E.WEIGHTS
                send(dict(info, id=mid))
                continue
            import engine as E
            if cmd == "download":
                st = E.download_weights(prog)
                send({"id": mid, "ok": True, "weights": st})
                continue
            if cmd == "selftest":
                send({"id": mid, "ok": bool(E.selftest(prog))})
                continue
            if eng is None:
                eng = E.RvcEngine(log=prog)
            if cmd == "load_model":
                send(dict(eng.load_model(msg["pth"], msg.get("index", "")), id=mid, ok=True))
            elif cmd == "set_source":
                send(dict(eng.set_source(msg["path"], msg.get("f0_method", "rmvpe")), id=mid, ok=True))
            elif cmd == "render":
                send(dict(eng.render(msg["out"], msg.get("pitch", 0), msg.get("index_rate", 0.5),
                                     msg.get("protect", 0.33), msg.get("start"), msg.get("end")),
                          id=mid, ok=True))
            else:
                send({"id": mid, "ok": False, "error": "comando sconosciuto: %s" % cmd})
        except Exception as e:  # noqa: BLE001
            send({"id": mid, "ok": False, "error": str(e)[:600],
                  "trace": traceback.format_exc()[-1500:]})


if __name__ == "__main__":
    main()