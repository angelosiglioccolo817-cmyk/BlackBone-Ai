"""WanGP Python API adapter for BlackBone Video AI.

Uses WanGP's documented shared.api entry point when present. Runs as a standalone
subprocess so the BlackBone UI can stream progress events and cancel the job.
"""
import argparse, json, os, re, shutil, sys, time, traceback, subprocess
from pathlib import Path

VIDEO_SUFFIXES = ('.mp4', '.webm', '.mov', '.mkv')
DEFAULT_TIMEOUT_SECONDS = 3600


def _ensure_no_flash_attn(root):
    """Se flash-attn/xformers causano crash DLL, li disinstalla così torch funziona lo stesso."""
    env = {}
    for k, v in os.environ.items():
        env[k] = v
    py_dir = str(Path(sys.executable).resolve().parent)
    env["PATH"] = py_dir + os.pathsep + env.get("PATH", "")
    try:
        import importlib.util
        for pkg in ("flash-attn", "xformers"):
            if importlib.util.find_spec(pkg.replace("-", "_")) is not None:
                subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", pkg], capture_output=True, text=True, timeout=120, env=env)
    except Exception:
        pass


class BlackBoneProgressCallback:
    def on_progress(self, update):
        print(json.dumps({
            'blackbone_event': 'progress',
            'progress': getattr(update, 'progress', 0),
            'phase': getattr(update, 'raw_phase', None) or getattr(update, 'phase', ''),
            'status': getattr(update, 'status', ''),
            'current_step': getattr(update, 'current_step', None),
            'total_steps': getattr(update, 'total_steps', None),
        }, ensure_ascii=False), flush=True)


def _media_settings_keys(settings, keywords):
    return [key for key in settings if any(token in key.lower() for token in keywords)]


def _set_model_setting(settings, candidates, value):
    key_by_lower = {key.lower(): key for key in settings}
    key = next((key_by_lower[name.lower()] for name in candidates if name.lower() in key_by_lower), None)
    if key is None:
        return False
    settings[key] = value
    return True


def _swap_process_value(model_def, current_video_prompt_type=''):
    """Valore video_prompt_type per sostituire la persona del video con quella della foto.

    Lo sceglie dalle "Type of Process" dichiarate dal modello (es. Wan Animate:
    "Replace Person in Control Video by Person in Ref Image", SCAIL-2:
    "Replace One Person"). L'eventuale '#' finale è un marcatore WanGP per le
    opzioni extra e va rimosso. Se non esiste un processo "Replace" esplicito e
    il default del modello non attiva nessuna guida video (nessuna 'V': es. i
    modelli LTX partono da "No Video Process"), sceglie il processo di guida
    più vicino: "Transfer Human Motion With Pose Alignment" (la posa del video
    viene allineata alla foto), poi "Transfer Human Motion", poi un processo con
    video di controllo (V+U, quindi qualsiasi V). Vuoto = tieni il default del
    modello (Animate 2, Viggle-Animate, MoCha lo hanno già corretto).
    """
    choices = (model_def.get('guide_custom_choices') or {}).get('choices') or []
    normalized = []
    for choice in choices:
        if isinstance(choice, (list, tuple)) and len(choice) >= 2:
            normalized.append((str(choice[0]), str(choice[1]).replace('#', '').strip()))
    for label, value in normalized:
        if label == 'Replace Person in Control Video by Person in Ref Image' and value:
            return value
    for label, value in normalized:
        if label.startswith('Replace') and 'See Through' not in label and value:
            return value
    for label, value in normalized:
        if label.startswith('Replace') and value:
            return value
    if 'V' in str(current_video_prompt_type or ''):
        return ''
    for label, value in normalized:
        if label == 'Transfer Human Motion With Pose Alignment' and value:
            return value
    for label, value in normalized:
        if label == 'Transfer Human Motion' and value:
            return value
    for label, value in normalized:
        if value and 'V' in value and 'U' in value:
            return value
    for label, value in normalized:
        if value and 'V' in value:
            return value
    return ''


def build_generation_settings(session, model_type, params, media_path=None, reference_path=None):
    from shared.api import _model_frames_maximum

    model_def = session.get_model_def(model_type)
    if not model_def:
        raise RuntimeError(f'WanGP non riconosce il modello selezionato: {model_type}.')
    capabilities = model_def.get('metadata', {}).get('capabilities', {})
    mode = params.get('mode', 'text-to-video')
    mode_capability = {
        'text-to-video': 'text_to_video',
        'image-to-video': 'image_to_video',
        'video-to-video': 'video_to_video',
        'video-continuation': 'video_continuation',
        'character-swap': 'reference_images',
    }.get(mode)
    if not mode_capability:
        raise RuntimeError(f'Modalità non supportata: {mode}.')
    if capabilities and capabilities.get(mode_capability) is not True:
        raise RuntimeError(f'Il modello {model_type} non supporta la modalità {mode}.')
    try:
        settings = dict(session.get_default_settings(model_type))
    except Exception as exc:
        raise RuntimeError(f'WanGP non riconosce model_type="{model_type}". Apri WanGP e usa Esporta impostazioni per verificare il nome tecnico del modello. Dettaglio: {exc}')

    settings['model_type'] = model_type
    settings['prompt'] = params.get('prompt', '')
    if 'negative_prompt' in settings:
        settings['negative_prompt'] = params.get('negative_prompt', '')
    resolution = str(params.get('resolution') or '').strip()
    if not re.fullmatch(r'\d+x\d+', resolution):
        resolution = f"{int(params.get('width', 832))}x{int(params.get('height', 480))}"
    settings['resolution'] = resolution
    fps = int(params.get('fps', 24))
    duration = float(params.get('duration', 5))
    maximum_frames = _model_frames_maximum(session._ensure_runtime().module, model_type, model_def)
    maximum_seconds = max(1, int((maximum_frames - 1) // fps))
    if duration > maximum_seconds:
        raise RuntimeError(f'La durata richiesta supera il massimo per questo modello: {maximum_seconds} secondi a {fps} FPS.')
    settings['force_fps'] = fps
    settings['duration_seconds'] = duration
    # WanGP converte la durata nel numero di frame allineato ai passaggi del modello.
    # Con un video sorgente il frame count è già calcolato dal server: la durata
    # richiesta si riferisce alla parte finale del video, non al totale.
    planned_frames = int(params.get('video_length_frames') or 0)
    if planned_frames > 0:
        try:
            from shared.utils.frame_scheduler import normalize_output_frame_count
            planned_frames = normalize_output_frame_count(
                planned_frames,
                model_def.get('frames_minimum', 5),
                model_def.get('frames_steps', 4),
                model_def.get('frames_offset', 1),
            )
        except Exception:
            pass
        settings['video_length'] = planned_frames
    else:
        settings['video_length'] = f'{duration:g}s'
    if 'num_inference_steps' in settings:
        settings['num_inference_steps'] = int(params.get('steps', settings['num_inference_steps']))
    if 'guidance_scale' in settings:
        settings['guidance_scale'] = float(params.get('guidance', settings['guidance_scale']))
    advanced_settings = (
        (('video_stg_scale', 'stg_scale'), float(params.get('video_stg_scale', 0)), 0.0, 'Video STG scale'),
        (('modality_guidance_scale', 'modality_scale'), float(params.get('modality_guidance_scale', 1)), 1.0, 'Modality guidance scale'),
        (('guidance_rescale', 'guidance_rescale_scale'), float(params.get('guidance_rescale', 0)), 0.0, 'Guidance rescale'),
    )
    for candidates, value, neutral, label in advanced_settings:
        if not _set_model_setting(settings, candidates, value) and value != neutral:
            raise RuntimeError(f'Il modello {model_type} non espone {label} nell’API WanGP.')
    sampler = str(params.get('sampler') or '').strip()
    if sampler and not _set_model_setting(settings, ('sampler', 'scheduler', 'scheduler_type'), sampler):
        raise RuntimeError(f'Il modello {model_type} non espone una scelta sampler nell’API WanGP.')
    if int(params.get('seed', -1)) >= 0 and 'seed' in settings:
        settings['seed'] = int(params['seed'])

    audio_enabled = bool(params.get('audio_enabled'))
    audio_prompt = str(params.get('audio_prompt') or '').strip()
    audio_guidance = float(params.get('audio_guidance_scale', 0))
    generate_speech = bool(params.get('generate_speech'))
    audio_capable = capabilities.get('audio_output') is True
    audio_requested = audio_enabled or bool(audio_prompt) or audio_guidance > 0 or generate_speech
    if audio_requested and not audio_capable:
        raise RuntimeError(f'Il modello {model_type} non dichiara il supporto alla generazione audio.')
    if audio_capable:
        has_audio_toggle = _set_model_setting(
            settings, ('audio_enabled', 'generate_audio', 'enable_audio', 'audio_output_enabled'),
            audio_enabled,
        )
        if not has_audio_toggle and not audio_enabled:
            raise RuntimeError(
                f'Il modello {model_type} genera l’audio nativamente e non permette di disattivarlo tramite l’API WanGP.'
            )
        if audio_prompt and not _set_model_setting(
            settings, ('audio_prompt', 'audio_prompt_text', 'prompt_audio'), audio_prompt
        ):
            settings['prompt'] = f"{settings.get('prompt', '').strip()} Audio: {audio_prompt}".strip()
        if audio_guidance > 0 and not _set_model_setting(
            settings, ('audio_guidance_scale', 'audio_guidance'), audio_guidance
        ):
            raise RuntimeError(f'Il modello {model_type} non espone Audio guidance scale nell’API WanGP.')
        has_speech_toggle = _set_model_setting(
            settings, ('generate_speech', 'speech_generation', 'enable_speech'), True
        )
        if generate_speech and not has_speech_toggle:
            prompt = str(settings.get('prompt') or '').strip()
            settings['prompt'] = (
                f"{prompt} Spoken dialogue: Generate audible speech or dialogue that fits "
                "the scene, following any dialogue specified in the prompt or audio direction."
            ).strip()

    allowed_image_flags = str(model_def.get('image_prompt_types_allowed', '') or '')
    if mode == 'image-to-video':
        if not media_path or not Path(media_path).is_file():
            raise RuntimeError('Per Image-to-Video seleziona un’immagine sorgente valida.')
        if 'S' not in allowed_image_flags:
            raise RuntimeError(
                f'Il modello {model_type} non accetta un’immagine iniziale (image_prompt_types_allowed="{allowed_image_flags}").'
            )
        candidates = ['image_start', 'start_image', 'image_prompt', 'image', 'input_image', 'image_input']
        image_key = next((key for key in candidates if key in settings), None)
        if image_key is None:
            image_keys = _media_settings_keys(settings, ('image', 'input'))
            raise RuntimeError('Non riesco a identificare il campo immagine nei parametri del modello. Campi correlati trovati: ' + (', '.join(image_keys) if image_keys else 'nessuno') + '. Questa versione richiede un mapping specifico; nessuna generazione è stata avviata.')
        settings[image_key] = str(Path(media_path).resolve())
        settings['image_prompt_type'] = 'S'
    elif mode in {'video-to-video', 'video-continuation'}:
        if not media_path or not Path(media_path).is_file():
            raise RuntimeError('Per Video-to-Video seleziona un video sorgente valido.')
        candidates = ['video_source', 'start_video', 'input_video', 'video_prompt']
        video_key = next((key for key in candidates if key in settings), None)
        if video_key is None:
            video_keys = _media_settings_keys(settings, ('video',))
            raise RuntimeError('Non riesco a identificare il campo video sorgente nei parametri del modello. Campi correlati trovati: ' + (', '.join(video_keys) if video_keys else 'nessuno') + '. Questa versione richiede un mapping specifico; nessuna generazione è stata avviata.')
        settings[video_key] = str(Path(media_path).resolve())
        settings['image_prompt_type'] = 'V'
        if 'input_video_strength' in settings:
            settings['input_video_strength'] = float(params.get('input_video_strength', 0.5))
        if 'keep_frames_video_source' in settings:
            kept = int(params.get('keep_frames_video_source') or 0)
            settings['keep_frames_video_source'] = str(kept) if kept > 0 else ''
    elif mode == 'character-swap':
        if capabilities.get('reference_images') is not True or capabilities.get('control_video') is not True:
            raise RuntimeError(
                f'Il modello {model_type} non supporta la sostituzione personaggio: servono supporto a '
                'immagini di riferimento e video di controllo (es. Wan Animate, Viggle-Animate, SCAIL-2, MoCha).'
            )
        if not media_path or not Path(media_path).is_file():
            raise RuntimeError('Per la sostituzione personaggio seleziona il video in cui è presente la persona da sostituire.')
        if not reference_path or not Path(reference_path).is_file():
            raise RuntimeError('Per la sostituzione personaggio carica la foto della persona da inserire nel video.')
        guide_key = 'video_guide' if 'video_guide' in settings else ('video_source' if 'video_source' in settings else None)
        if guide_key is None:
            video_keys = _media_settings_keys(settings, ('video',))
            raise RuntimeError('Non riesco a identificare il campo video di controllo nei parametri del modello. Campi correlati trovati: ' + (', '.join(video_keys) if video_keys else 'nessuno') + '. Nessuna generazione è stata avviata.')
        settings[guide_key] = str(Path(media_path).resolve())
        if 'image_refs' not in settings:
            image_keys = _media_settings_keys(settings, ('image', 'ref'))
            raise RuntimeError('Il modello non espone il campo immagini di riferimento (image_refs). Campi correlati trovati: ' + (', '.join(image_keys) if image_keys else 'nessuno') + '. Nessuna generazione è stata avviata.')
        settings['image_refs'] = [str(Path(reference_path).resolve())]
        if not str(params.get('prompt') or '').strip():
            # Nello swap il prompt non descrive la scena (viene dal video): se è
            # vuoto ne inseriamo uno neutro, così WanGP riceve comunque un prompt
            # valido per i modelli che lo richiedono (es. SCAIL-2 in replacement).
            _set_model_setting(settings, ('prompt', 'text_prompt'), 'The person from the reference image takes the place of the person in the control video, performing the same actions in the same scene and setting.')
        process_value = _swap_process_value(model_def, str(settings.get('video_prompt_type') or ''))
        if process_value and 'video_prompt_type' in settings:
            settings['video_prompt_type'] = process_value
        if process_value and 'O' in process_value and 'V' in process_value and 'image_start' in settings:
            # Pose alignment (es. LTX OVG): la posa del video viene allineata
            # all'immagine iniziale, che qui è la foto della persona da inserire.
            allowed_image_types = str(model_def.get('image_prompt_types_allowed') or '')
            if not allowed_image_types or 'S' in allowed_image_types:
                settings['image_start'] = str(Path(reference_path).resolve())
                current_image_type = str(settings.get('image_prompt_type') or '')
                if 'S' not in current_image_type:
                    settings['image_prompt_type'] = current_image_type + 'S'
    # Voce del personaggio: la traccia audio del sorgente diventa la colonna sonora
    # della generazione (modalità "A" di WanGP: video basato su soundtrack + prompt).
    audio_guide = str(params.get('audio_guide') or '').strip()
    if audio_guide and Path(audio_guide).is_file() and 'audio_guide' in settings:
        settings['audio_guide'] = str(Path(audio_guide).resolve())
        settings['audio_prompt_type'] = 'A'
    settings['prompt'] = re.sub(r'[\r\n]+', ' ', str(settings.get('prompt') or '')).strip()
    return settings


def _resolve_generated_file(generated, output_dir, job_id):
    """Move the generated video to <output_dir>/<job_id>.<ext> keeping the real codec container."""
    videos = [Path(p) for p in generated if Path(p).is_file()]
    if not videos:
        raise RuntimeError('WanGP ha segnalato il completamento ma non ha restituito file generati.')
    source = next((p for p in videos if p.suffix.lower() in VIDEO_SUFFIXES), videos[0])
    suffix = source.suffix.lower() if source.suffix.lower() in VIDEO_SUFFIXES else '.mp4'
    target = Path(output_dir) / f'{job_id}{suffix}'
    if source.resolve() != target.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.parent.resolve() == target.parent.resolve():
            shutil.move(str(source), str(target))
        else:
            shutil.copy2(source, target)
    return target


def main():
    started_at = time.time()
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True, help='WanGP installation root')
    parser.add_argument('--job', required=True, help='JSON request file')
    parser.add_argument('--output-dir', required=True, help='Destination directory for the generated video')
    parser.add_argument('--job-id', required=True, help='Identifier used for the output file name')
    parser.add_argument('--timeout', type=int, default=DEFAULT_TIMEOUT_SECONDS, help='Maximum generation time in seconds')
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    job_path = Path(args.job).resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if not root.is_dir():
        raise RuntimeError(f'Cartella WanGP non trovata: {root}')
    if not (root / 'wgp.py').exists() and not (root / 'gradio_server.py').exists():
        raise RuntimeError('La cartella scelta non sembra una installazione WanGP: non trovo wgp.py o gradio_server.py.')
    if not (root / 'shared' / 'api.py').exists():
        raise RuntimeError('Questa installazione non contiene shared/api.py. L’API Python documentata non è disponibile in questa versione. WanGP v13.10 potrebbe richiedere un adapter specifico per la sua UI Gradio; non verrà simulata una generazione. Controlla la cartella WanGP e la versione prima di proseguire.')

    sys.path.insert(0, str(root))
    try:
        _ensure_no_flash_attn(root)
    except Exception:
        pass
    from shared.api import init
    request = json.loads(job_path.read_text(encoding='utf-8'))
    params = request['params']
    cfg = request['config']
    model_type = params.get('model_type') or cfg.get('wan_model_type', '')
    model_type = str(model_type).strip()
    output_dir.mkdir(parents=True, exist_ok=True)

    session = init(root=root, output_dir=output_dir, console_output=True, callbacks=BlackBoneProgressCallback())
    media_path = request.get('input_media', request.get('input_image'))
    settings = build_generation_settings(session, model_type, params, media_path, request.get('reference_media'))

    job = session.submit_task(settings)
    try:
        result = job.result(timeout=max(60, int(args.timeout)))
    except TimeoutError:
        raise RuntimeError(
            f'WanGP non ha completato la generazione entro {int(args.timeout)} secondi. '
            'Il lavoro è stato interrotto per non lasciare la GPU occupata.'
        )
    if not result.success:
        errors = [getattr(err, 'message', str(err)) for err in (result.errors or [])]
        raise RuntimeError('WanGP non ha completato la generazione: ' + ('; '.join(errors) or 'errore senza dettagli'))
    target = _resolve_generated_file(result.generated_files or [], output_dir, args.job_id)
    print(json.dumps({
        'ok': True,
        'output': str(target),
        'filename': target.name,
        'extension': target.suffix.lower().lstrip('.'),
        'elapsed': round(time.time() - started_at, 1),
    }, ensure_ascii=False), flush=True)
    sys.exit(0)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': str(exc), 'trace': traceback.format_exc()[-4000:]}, ensure_ascii=False))
        sys.exit(2)
