"""Read-only WanGP model discovery helper. Does not download or load model weights."""
import json, sys, traceback
from pathlib import Path

def main():
    root=Path(sys.argv[1]).expanduser().resolve()
    if not root.is_dir(): raise RuntimeError(f'Cartella WanGP non trovata: {root}')
    sys.path.insert(0,str(root))
    from shared.api import init, _model_frames_maximum
    from pathlib import Path as P
    session=init(root=root, console_output=False)
    models=[]
    try:
        raw=session.list_model_metadata(main_output='video', include_availability=True)
    except Exception:
        raw=session.list_model_defs(main_output='video')
    for item in raw or []:
        if not isinstance(item,dict): continue
        meta=item.get('metadata') if isinstance(item.get('metadata'),dict) else item
        mt=item.get('model_type') or meta.get('model_type')
        if not mt: continue
        name=item.get('name') or meta.get('name') or mt
        # Availability fields vary across WanGP versions; inspect structured fields only.
        blob={**item, **meta}
        installed=None
        for key in ('available','is_available','installed','files_available','locally_available'):
            if isinstance(blob.get(key),bool): installed=blob[key]; break
        av=blob.get('availability')
        if installed is None and isinstance(av,bool): installed=av
        if installed is None and isinstance(av,dict):
            for key in ('available','is_available','installed','complete'):
                if isinstance(av.get(key),bool): installed=av[key]; break
        # Older API builds may expose availability separately from metadata.
        if installed is None and hasattr(session, 'get_model_availability'):
            try:
                check = session.get_model_availability(str(mt))
                def find_bool(obj):
                    if isinstance(obj, dict):
                        for k in ('available','is_available','installed','complete','files_available','locally_available'):
                            if isinstance(obj.get(k), bool): return obj[k]
                        for value in obj.values():
                            found=find_bool(value)
                            if found is not None: return found
                    elif isinstance(obj, list):
                        for value in obj:
                            found=find_bool(value)
                            if found is not None: return found
                    return None
                installed=find_bool(check)
            except Exception: pass
        inputs=meta.get('inputs', item.get('inputs', []))
        if not isinstance(inputs, list): inputs=[]
        capabilities=meta.get('capabilities', item.get('capabilities', {}))
        if not isinstance(capabilities, dict): capabilities={}
        media_inputs=meta.get('media_inputs', item.get('media_inputs', {}))
        if not isinstance(media_inputs, dict): media_inputs={}
        frames_maximum=None
        frames_minimum=None
        fps=None
        if installed is True:
            model_def=session.get_model_def(str(mt))
            if model_def:
                frames_maximum=_model_frames_maximum(session._ensure_runtime().module, str(mt), model_def)
                frames_minimum=model_def.get('frames_minimum')
                fps=model_def.get('fps')
        # A definition in WanGP's active model registry is selectable there; missing
        # local weights can be downloaded by WanGP when supported by that definition.
        is_finetune=bool(meta.get('finetune', item.get('finetune', False)))
        models.append({'id':str(mt),'name':str(name),'family':str(meta.get('family_label') or meta.get('family') or ''),'inputs':inputs,'capabilities':capabilities,'media_inputs':media_inputs,'frames_maximum':frames_maximum,'frames_minimum':frames_minimum,'fps':fps,'installed':installed,'catalogued':True,'finetune':is_finetune,'availability':av if isinstance(av,(str,int,float,bool)) else None})
    print(json.dumps({'ok':True,'models':models},ensure_ascii=False))
if __name__=='__main__':
    try: main()
    except Exception as e: print(json.dumps({'ok':False,'error':str(e),'trace':traceback.format_exc()[-1800:]},ensure_ascii=False)); sys.exit(2)
