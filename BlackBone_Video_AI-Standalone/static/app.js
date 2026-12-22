const $ = (s) => {
  const el = document.querySelector(s);
  if (!el) {
    return new Proxy({}, {
      get: (t, k) => {
        if (k === 'addEventListener' || k === 'removeEventListener') return () => {};
        if (k === 'value' || k === 'textContent' || k === 'innerHTML') return '';
        if (k === 'classList') return { add: () => {}, remove: () => {}, toggle: () => {}, contains: () => false };
        return () => {};
      },
      set: () => true
    });
  }
  return el;
},
  $$ = (s) => [...document.querySelectorAll(s)];
let selectedMode = 'text-to-video',
  selectedQuality = 'Bilanciato',
  selectedFps = 24,
  selectedModel = '',
  selectedModelId = '',
  selectedEngine = 'wan2gp',
  detectedModels = [],
  modelDownloads = [],
  modelInventoryScannedAt = '';
let jobs = [],
  toastTimer,
  queueFilter = 'all';
let pendingUpdate = null;
const CURRENT_VERSION = '4.00';
let previousJobStatuses = new Map(),
  jobsInitialized = false,
  selectedAccent = '#8b5cf6';
let selectedQueueJobId = '';
let sourceVideoInfo = null;
let selectedQueueSourceId = '';
let completedQueueVideos = [];
let sourceImageUrl = null;
let referenceImageUrl = null;
let sourceVideoUrl = null;
let hardwareSpecs = null;
let hardwareSpecsRequest = null;
let completionAudioContext;
let modelDownloadPoll = null;
let standaloneSetupPoll = null;
let discordPresenceStatusPoll = null;
let modelFilter = 'all';
let accentSaveQueue = Promise.resolve();
const QUALITY_PRESETS = { Veloce: 15, Bilanciato: 30, 'Massima qualità': 50 };
const RESOLUTION_LABELS = {
  '832x480': '480p · 16:9 (consigliato)',
  '480x832': '480p · 9:16',
  '832x624': '480p · 4:3',
  '624x832': '480p · 3:4',
  '960x544': '540p · 16:9',
  '544x960': '540p · 9:16',
  '1280x720': '720p · 16:9',
  '720x1280': '720p · 9:16',
  '1024x1024': '720p · 1:1',
  '1920x1088': '1080p · 16:9',
  '1088x1920': '1080p · 9:16'
};
let RESOLUTIONS = Object.keys(RESOLUTION_LABELS).map((value) => ({
  value,
  label: `${value.replace('x', ' × ')} · ${RESOLUTION_LABELS[value]}`
}));
const appearanceDefaults = {
  theme: 'dark',
  contrast: false,
  textSize: 'normal',
  language: 'it',
  animations: true,
  background: 'reactive',
  glass: true,
  modelArt: true,
  glassEverywhere: false,
  gradientIntensity: 100,
  gradientAngle: 120,
  reactiveBrightness: 100
};
const soundFrequencies = {
  click: 520,
  switch: 620,
  navigation: 740,
  upload: 580,
  model: 680,
  jobStarted: 460,
  jobCompleted: 820,
  error: 260
};
function applyAccent(color, persist = true) {
  if (!/^#[0-9a-f]{6}$/i.test(color)) return;
  selectedAccent = color;
  document.documentElement.style.setProperty('--accent', color);
  $$('.accent-swatch').forEach((b) =>
    b.classList.toggle('selected', b.dataset.accent.toLowerCase() === color.toLowerCase())
  );
  if ($('#customAccent')) $('#customAccent').value = color;
  if ($('#accentValue')) $('#accentValue').textContent = color;
  if (persist) saveThemeAccent(color);
}
function saveThemeAccent(color) {
  accentSaveQueue = accentSaveQueue
    .then(async () => {
      const response = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme_accent: color }),
        keepalive: true
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Impossibile salvare il colore del tema.');
    })
    .catch((error) => {
      console.error('Impossibile salvare il colore del tema:', error);
      toast(error.message);
    });
  return accentSaveQueue;
}
function setPreference(key, value) {
  localStorage.setItem(key, String(value));
}
function unlockCompletionSound() {
  if (!('AudioContext' in window || 'webkitAudioContext' in window)) return;
  try {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    completionAudioContext = completionAudioContext || new AudioContextClass();
    if (completionAudioContext.state === 'suspended')
      completionAudioContext
        .resume()
        .catch((error) => console.warn('Impossibile attivare il suono di completamento:', error));
  } catch (error) {
    console.warn('Impossibile attivare il suono di completamento:', error);
  }
}
function applyAppearanceSettings() {
  const root = document.documentElement,
    body = document.body;
  Object.entries(appearanceDefaults).forEach(([key, fallback]) => {
    const stored = localStorage.getItem(`blackbone-appearance-${key}`),
      value = stored === null ? fallback : stored,
      enabled = String(value) === 'true',
      control = document.querySelector(`[data-appearance-setting="${key}"]`);
    if (control) {
      if (control.type === 'checkbox') control.checked = enabled;
      else control.value = value;
    }
    if (key === 'theme') body.dataset.theme = value;
    else if (key === 'contrast') body.dataset.contrast = enabled ? 'high' : 'normal';
    else if (key === 'textSize') body.dataset.textSize = value;
    else if (key === 'language') document.documentElement.lang = value;
    else if (key === 'animations') { body.dataset.animations = enabled ? 'on' : 'off'; body.classList.toggle('nomotion', !enabled); }
    else if (key === 'background') body.dataset.background = value;
    else if (key === 'glass') body.dataset.glass = enabled ? 'on' : 'off';
    else if (key === 'modelArt') body.dataset.modelArt = enabled ? 'on' : 'off';
    else if (key === 'glassEverywhere') body.dataset.glassEverywhere = enabled ? 'on' : 'off';
    else if (key === 'gradientIntensity') {
      $('#gradientIntensity').value = value;
      $('#gradientIntensityValue').value = `${value}%`;
      $('#gradientIntensityValue').textContent = `${value}%`;
      root.style.setProperty('--gradient-alpha', `${Math.round(Number(value) * 0.2)}%`);
    } else if (key === 'gradientAngle') {
      $('#gradientAngle').value = value;
      $('#gradientAngleValue').value = `${value}°`;
      $('#gradientAngleValue').textContent = `${value}°`;
      root.style.setProperty('--gradient-angle', `${value}deg`);
    } else if (key === 'reactiveBrightness') {
      $('#reactiveBrightness').value = value;
      $('#reactiveBrightnessValue').value = `${value}%`;
      $('#reactiveBrightnessValue').textContent = `${value}%`;
      root.style.setProperty('--reactive-brightness', Number(value) / 100);
    }
  });
  $$('[data-gradient-setting]').forEach((control) => {
    const name = control.dataset.gradientSetting,
      key = `gradient-${name}`,
      stored = localStorage.getItem(`blackbone-appearance-${key}`),
      defaultEnabled = ['cards', 'buttons', 'sidebar'].includes(name),
      enabled = stored === null ? defaultEnabled : stored === 'true',
      datasetKey = `gradient${name[0].toUpperCase()}${name.slice(1)}`;
    control.checked = enabled;
    control.closest('.look-chip')?.classList.toggle('on', enabled);
    body.dataset[datasetKey] = enabled ? 'on' : 'off';
  });
  $$('[data-glass-setting]').forEach((control) => {
    const name = control.dataset.glassSetting,
      key = `glass-${name}`,
      stored = localStorage.getItem(`blackbone-appearance-${key}`),
      defaultEnabled = ['cards', 'dock', 'sidebar'].includes(name),
      enabled = stored === null ? defaultEnabled : stored === 'true',
      datasetKey = `glass${name[0].toUpperCase()}${name.slice(1)}`;
    control.checked = enabled;
    control.closest('.look-chip')?.classList.toggle('on', enabled);
    body.dataset[datasetKey] = enabled ? 'on' : 'off';
  });
  const glassEverywhere = body.dataset.glassEverywhere === 'on';
  $('#glassEverywhere').checked = glassEverywhere;
  if (glassEverywhere) {
    $$('[data-glass-setting]').forEach((control) => {
      control.checked = true;
      control.closest('.look-chip')?.classList.add('on');
      const name = control.dataset.glassSetting;
      body.dataset[`glass${name[0].toUpperCase()}${name.slice(1)}`] = 'on';
    });
  }
  const volume = localStorage.getItem('blackbone-sound-volume') || '40';
  $('#soundVolume').value = volume;
  $('#soundVolumeValue').value = `${volume}%`;
  $('#soundVolumeValue').textContent = `${volume}%`;
  $$('[data-sound-setting]').forEach((control) => {
    control.checked =
      localStorage.getItem(`blackbone-sound-${control.dataset.soundSetting}`) !== 'false';
  });
}
function updateAppearanceSetting(control) {
  const key = control.dataset.appearanceSetting,
    value = control.type === 'checkbox' ? String(control.checked) : control.value;
  setPreference(`blackbone-appearance-${key}`, value);
  applyAppearanceSettings();
}
applyAppearanceSettings();
$$('[data-appearance-setting]').forEach((control) =>
  control.addEventListener('change', () => {
    updateAppearanceSetting(control);
    if ($('#soundEnabled').checked) playInterfaceSound('switch');
  })
);
$$('[data-gradient-setting]').forEach((control) =>
  control.addEventListener('change', () => {
    setPreference(
      `blackbone-appearance-gradient-${control.dataset.gradientSetting}`,
      control.checked
    );
    control.closest('.look-chip')?.classList.toggle('on', control.checked);
    applyAppearanceSettings();
    if ($('#soundEnabled').checked) playInterfaceSound('switch');
  })
);
$$('[data-glass-setting]').forEach((control) =>
  control.addEventListener('change', () => {
    // Se si personalizza una zona partendo da "Vetro ovunque", conserva le altre zone attive.
    if ($('#glassEverywhere').checked) {
      $$('[data-glass-setting]').forEach((item) =>
        setPreference(`blackbone-appearance-glass-${item.dataset.glassSetting}`, item.checked)
      );
    } else {
      setPreference(`blackbone-appearance-glass-${control.dataset.glassSetting}`, control.checked);
    }
    control.closest('.look-chip')?.classList.toggle('on', control.checked);
    setPreference('blackbone-appearance-glassEverywhere', false);
    $('#glassEverywhere').checked = false;
    applyAppearanceSettings();
    if ($('#soundEnabled').checked) playInterfaceSound('switch');
  })
);
[
  ['gradientIntensity', 'gradientIntensity'],
  ['gradientAngle', 'gradientAngle'],
  ['reactiveBrightness', 'reactiveBrightness']
].forEach(([id, key]) =>
  $(`#${id}`).addEventListener('input', (event) => {
    setPreference(`blackbone-appearance-${key}`, event.currentTarget.value);
    applyAppearanceSettings();
  })
);
$('#glassEverywhere').addEventListener('change', (event) => {
  const enabled = event.currentTarget.checked,
    defaults = ['dock', 'sidebar', 'cards'];
  $$('[data-glass-setting]').forEach((control) => {
    const active = enabled || defaults.includes(control.dataset.glassSetting);
    control.checked = active;
    setPreference(`blackbone-appearance-glass-${control.dataset.glassSetting}`, active);
  });
  setPreference('blackbone-appearance-glassEverywhere', enabled);
  applyAppearanceSettings();
  if ($('#soundEnabled').checked) playInterfaceSound('switch');
});
$('#soundVolume').addEventListener('input', (event) => {
  const volume = event.currentTarget.value;
  setPreference('blackbone-sound-volume', volume);
  $('#soundVolumeValue').value = `${volume}%`;
  $('#soundVolumeValue').textContent = `${volume}%`;
});
$$('[data-sound-setting]').forEach((control) =>
  control.addEventListener('change', () => {
    setPreference(`blackbone-sound-${control.dataset.soundSetting}`, control.checked);
    if ($('#soundEnabled').checked) playInterfaceSound('switch');
  })
);
function playInterfaceSound(type, force = false) {
  if (!force) {
    if (!$('#soundEnabled')?.checked) return;
    if (localStorage.getItem(`blackbone-sound-${type}`) === 'false') return;
  }
  const volume = Number($('#soundVolume')?.value ?? 40) / 100;
  if (volume <= 0 || !('AudioContext' in window || 'webkitAudioContext' in window)) return;
  unlockCompletionSound();
  if (!completionAudioContext) return;
  const play = () => {
    try {
      const oscillator = completionAudioContext.createOscillator(),
        gain = completionAudioContext.createGain(),
        start = completionAudioContext.currentTime,
        frequency = soundFrequencies[type] || soundFrequencies.click,
        duration = type === 'jobCompleted' ? 0.38 : 0.12;
      oscillator.type = type === 'error' ? 'triangle' : 'sine';
      oscillator.frequency.setValueAtTime(frequency, start);
      oscillator.frequency.exponentialRampToValueAtTime(frequency * 1.18, start + 0.075);
      gain.gain.setValueAtTime(Math.max(0.001, 0.12 * volume), start);
      gain.gain.exponentialRampToValueAtTime(0.001, start + duration);
      oscillator.connect(gain);
      gain.connect(completionAudioContext.destination);
      oscillator.start(start);
      oscillator.stop(start + duration);
    } catch (error) {
      console.warn('Impossibile riprodurre il suono dell’interfaccia:', error);
    }
  };
  if (completionAudioContext.state === 'running') play();
  else
    completionAudioContext
      .resume()
      .then(play)
      .catch((error) => {
        console.warn('Impossibile attivare il suono dell’interfaccia:', error);
      });
}
document.addEventListener('click', (event) => {
  const testButton = event.target.closest('[data-sound-test]');
  if (testButton) {
    playInterfaceSound(testButton.dataset.soundTest, true);
    return;
  }
  if (
    event.target.closest('[data-appearance-setting], [data-gradient-setting], [data-glass-setting]')
  )
    return;
  if (event.target.closest('[role=tab], [data-jump]')) playInterfaceSound('navigation');
  else if (event.target.closest('[data-select-model]')) playInterfaceSound('model');
  else if (event.target.closest('button:not(#generateBtn)')) playInterfaceSound('click');
});
$('#sourceFile').addEventListener('change', () => playInterfaceSound('upload'));
$('#resetAppearance').addEventListener('click', () => {
  Object.keys(appearanceDefaults).forEach((key) =>
    localStorage.removeItem(`blackbone-appearance-${key}`)
  );
  $$('[data-gradient-setting]').forEach((control) =>
    localStorage.removeItem(`blackbone-appearance-gradient-${control.dataset.gradientSetting}`)
  );
  $$('[data-glass-setting]').forEach((control) =>
    localStorage.removeItem(`blackbone-appearance-glass-${control.dataset.glassSetting}`)
  );
  $('#glassEverywhere').checked = false;
  applyAppearanceSettings();
  applyAccent('#8b5cf6');
  toast('Aspetto ripristinato.');
});
applyAccent(selectedAccent, false);
const storedDefaultSeed = localStorage.getItem('blackbone-default-seed');
$('#defaultSeed').value = storedDefaultSeed === null ? '-1' : storedDefaultSeed;
$('#seed').value = $('#defaultSeed').value;
$('#soundEnabled').checked = localStorage.getItem('blackbone-sound') !== 'false';
$('#notificationsEnabled').checked =
  localStorage.getItem('blackbone-notifications') === 'true' &&
  'Notification' in window &&
  Notification.permission === 'granted';
$$('.accent-swatch').forEach((b) =>
  b.addEventListener('click', () => applyAccent(b.dataset.accent))
);
$('#customAccent').addEventListener('input', (event) => applyAccent(event.currentTarget.value));
$('#defaultSeed').addEventListener('change', () => {
  setPreference('blackbone-default-seed', $('#defaultSeed').value);
  $('#seed').value = $('#defaultSeed').value;
});
$('#soundEnabled').addEventListener('change', () => {
  setPreference('blackbone-sound', $('#soundEnabled').checked);
  if ($('#soundEnabled').checked) unlockCompletionSound();
});
$('#notificationsEnabled').addEventListener('change', async () => {
  const checkbox = $('#notificationsEnabled');
  if (checkbox.checked) {
    if (!('Notification' in window)) {
      checkbox.checked = false;
      toast('Le notifiche desktop non sono supportate da questo browser.');
      return;
    }
    try {
      const permission = await Notification.requestPermission();
      if (permission !== 'granted') {
        checkbox.checked = false;
        setPreference('blackbone-notifications', false);
        toast('Permesso per le notifiche non concesso.');
        return;
      }
    } catch (error) {
      checkbox.checked = false;
      setPreference('blackbone-notifications', false);
      toast(`Impossibile attivare le notifiche: ${error.message}`);
      return;
    }
  }
  setPreference('blackbone-notifications', checkbox.checked);
});
function notifyJobComplete(job) {
  playInterfaceSound('jobCompleted');
  if (
    $('#notificationsEnabled').checked &&
    'Notification' in window &&
    Notification.permission === 'granted'
  ) {
    const notification = new Notification('BlackBone Video AI', {
      body: `${job.title || 'Il video generato'} è pronto.`
    });
    notification.onclick = () => {
      window.focus();
      showView('queue');
      notification.close();
    };
  }
}
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 3300);
}
function confirmDeleteVideo(title) {
  const dialog = $('#deleteConfirmDialog');
  $('#deleteConfirmMessage').textContent =
    `Vuoi eliminare definitivamente "${title}"? Il file non potrà essere recuperato.`;
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'delete'), {
      once: true
    });
    dialog.showModal();
  });
}
$('#deleteConfirmDialog').addEventListener('click', (event) => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});
function showView(view) {
  if (window.bbGoTab) window.bbGoTab(view);
  if (view === 'queue' || view === 'create') loadJobs();
}
document.addEventListener('click', (e) => {
  const jump = e.target.closest('[data-jump]');
  if (jump) showView(jump.dataset.jump);
});
$('#prompt').addEventListener(
  'input',
  () => ($('#promptCount').textContent = $('#prompt').value.length + ' caratteri')
);
$('#clearPrompt').addEventListener('click', () => {
  $('#prompt').value = '';
  $('#negative').value = '';
  $('#promptCount').textContent = '0 caratteri';
});
function selectedCreateModel() {
  return (
    detectedModels.find((model) => model.id === selectedModelId && model.installed === true) || null
  );
}
function isLtx2Model(model) {
  if (!model || typeof model !== 'object') return false;
  const identity = [
    model.id,
    model.model_type,
    model.name,
    model.family,
    model.family_label,
    model.architecture,
    model.base_model_type,
    model.pipeline
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
  return identity.includes('ltx2') || identity.includes('itx2');
}
function syncVideoStgControl() {
  const model = detectedModels.find((item) => item.id === selectedModelId) || null;
  const unsupported = selectedEngine !== 'wan2gp' || !model || isLtx2Model(model);
  const input = $('#videoStgScale');
  const hint = $('#videoStgScaleHint');
  if (input) {
    input.disabled = unsupported;
    input.setAttribute('aria-describedby', 'videoStgScaleHint');
  }
  if (hint) {
    hint.hidden = !unsupported;
    hint.textContent = selectedEngine !== 'wan2gp'
      ? 'Questo parametro è disponibile soltanto con WanGP.'
      : !model
        ? 'Seleziona un modello WanGP per verificare i parametri disponibili.'
        : 'Il modello selezionato non espone Video STG Scale nell’API WanGP: verrà usato il valore predefinito del modello.';
  }
}
function modelSupportsMode(model, mode) {
  if (mode === 'text-to-video') return model?.capabilities?.text_to_video !== false;
  if (mode === 'character-swap') {
    const caps = model?.capabilities || {};
    if (typeof caps.reference_images === 'boolean' || typeof caps.control_video === 'boolean')
      return caps.reference_images === true && caps.control_video === true;
    return (
      Array.isArray(model?.inputs) &&
      model.inputs.includes('image') &&
      model.inputs.includes('video')
    );
  }
  const capability = {
    'image-to-video': 'image_to_video',
    'video-to-video': 'video_to_video',
    'video-continuation': 'video_continuation'
  }[mode];
  if (typeof model?.capabilities?.[capability] === 'boolean') return model.capabilities[capability];
  return (
    Array.isArray(model?.inputs) &&
    model.inputs.includes(mode === 'image-to-video' ? 'image' : 'video')
  );
}
function clearSourceFile() {
  const input = $('#sourceFile');
  input.value = '';
  $('#fileName').textContent = 'Nessun file selezionato';
  if (sourceImageUrl) URL.revokeObjectURL(sourceImageUrl);
  sourceImageUrl = null;
  $('#sourceImagePreview').hidden = true;
  $('#sourceImagePreviewImg').removeAttribute('src');
  $('#sourceImagePreviewName').textContent = '';
  if (sourceVideoUrl) URL.revokeObjectURL(sourceVideoUrl);
  sourceVideoUrl = null;
  const videoContainer = $('#sourceVideoPreview');
  const videoElement = $('#sourceVideoPreviewImg');
  if (videoContainer) videoContainer.hidden = true;
  if (videoElement) {
    videoElement.pause();
    videoElement.removeAttribute('src');
    videoElement.load();
  }
  const videoName = $('#sourceVideoPreviewName');
  if (videoName) videoName.textContent = '';
  const removeButton = $('#removeSourceImage');
  if (removeButton) removeButton.hidden = true;
  sourceVideoInfo = null;
  updateTechnicalDetails();
}
function updateUploadForMode() {
  const upload = $('#uploadZone'),
    input = $('#sourceFile'),
    isImage = selectedMode === 'image-to-video',
    isSwap = selectedMode === 'character-swap',
    isVideo = selectedMode === 'video-to-video' || selectedMode === 'video-continuation' || isSwap;
  upload.style.display = selectedMode === 'text-to-video' ? 'none' : 'flex';
  input.accept = isImage ? '.png,.jpg,.jpeg,.webp,.bmp' : '.mp4,.webm,.mov,.mkv';
  $('#uploadTitle').textContent = isImage
    ? 'Carica l’immagine da animare'
    : isSwap
      ? 'Carica il video con la persona da sostituire'
      : selectedMode === 'video-continuation'
        ? 'Carica il video da continuare'
        : 'Carica il video da trasformare';
  $('#uploadDescription').innerHTML =
    `oppure <label for="sourceFile" class="file-link">sfoglia i file</label> · ${isImage ? 'PNG, JPG, WEBP, BMP' : 'MP4, WEBM, MOV, MKV'}`;
  const file = input.files[0];
  if (selectedMode === 'text-to-video' || (file && !fileMatchesMode(file, selectedMode)))
    clearSourceFile();
  $('#referenceUploadZone').style.display = isSwap ? 'flex' : 'none';
  $('#characterSwapHint').hidden = !isSwap;
  const promptFields = $('#promptFields');
  if (promptFields) promptFields.hidden = isSwap;
  if (!isSwap && $('#referenceFile').files.length) clearReferenceFile();
  $('#sourceOptions').hidden = !isVideo || isSwap;
  $('#continuationOptions').hidden = selectedMode !== 'video-continuation';
  $('#characterOptions').hidden = !isVideo || isSwap;
  $('#queueSourceField').hidden = selectedMode !== 'video-continuation';
  if (selectedMode === 'video-continuation') renderQueueSources();
  updateDurationLimit();
  updateDurationSemantics();
  updateTechnicalDetails();
}
function renderQueueSources() {
  const list = $('#queueSourceList');
  if (!list) return;
  const videos = completedQueueVideos.filter(
    (item) => item.id && item.output && (item.output_format || 'mp4') === 'mp4'
  );
  if (!videos.length) {
    list.innerHTML = '<p class="helper">Nessun video completato disponibile in coda.</p>';
    $('#queueSourceName').textContent = 'Nessuna selezione';
    return;
  }
  list.innerHTML = videos
    .map(
      (item) =>
        `<button class="queue-source-chip${item.id === selectedQueueSourceId ? ' active' : ''}" type="button" data-queue-source="${escapeHtml(item.id)}" title="${escapeHtml(item.title || '')}">${escapeHtml(item.title || item.id)}</button>`
    )
    .join('');
  list.querySelectorAll('[data-queue-source]').forEach((button) =>
    button.addEventListener('click', () => {
      selectedQueueSourceId = button.dataset.queueSource;
      clearSourceFile();
      const chosen = videos.find((item) => item.id === selectedQueueSourceId);
      if (chosen) {
        $('#queueSourceName').textContent = chosen.title || chosen.id;
        sourceVideoInfo = chosen.output_details
          ? {
              duration: Number(chosen.output_details.duration || 0),
              width: chosen.output_details.width,
              height: chosen.output_details.height
            }
          : null;
      }
      renderQueueSources();
      updateDurationSemantics();
      updateTechnicalDetails();
    })
  );
}
function fileMatchesMode(file, mode) {
  const extension = file.name.split('.').pop()?.toLowerCase();
  if (mode === 'image-to-video') return ['png', 'jpg', 'jpeg', 'webp', 'bmp'].includes(extension);
  if (mode === 'video-to-video' || mode === 'video-continuation' || mode === 'character-swap')
    return ['mp4', 'webm', 'mov', 'mkv'].includes(extension);
  return true;
}
function isVideoSourceMode(mode) {
  return mode === 'video-to-video' || mode === 'video-continuation' || mode === 'character-swap';
}
function updateDurationSemantics() {
  const label = $('#durationLabel'),
    hint = $('#durationModelLimit');
  if (!label || !hint) return;
  if (selectedMode === 'video-continuation') {
    label.textContent = 'Secondi da aggiungere';
    hint.textContent = sourceVideoInfo
      ? `Il video finale unisce gli ultimi ${$('#keepFrames').value} frame del sorgente (${sourceVideoInfo.duration.toFixed(2)} s) ai secondi generati qui.`
      : 'Carica un video per calcolare la durata finale. I secondi scelti qui vengono generati in aggiunta al sorgente.';
  } else if (selectedMode === 'video-to-video') {
    label.textContent = 'Durata finale';
    hint.textContent = sourceVideoInfo
      ? `Durata totale del risultato (${sourceVideoInfo.duration.toFixed(2)} s di sorgente + rigenerazione). I frame del video caricato vengono riutilizzati, quindi la parte generata è quella che manca.`
      : 'Durata totale del video risultante. I frame del video caricato vengono riutilizzati, quindi la parte generata è quella che manca.';
  } else if (selectedMode === 'character-swap') {
    label.textContent = 'Durata del video risultante';
    hint.textContent = sourceVideoInfo
      ? `Durata bloccata a quella del video sorgente (${sourceVideoInfo.duration.toFixed(2)} s): il modello segue tutto il movimento della clip caricata.`
      : 'Carica il video sorgente: la durata si bloccherà automaticamente a quella della clip.';
  } else {
    label.textContent = 'Durata';
  }
  updateSwapDurationLock();
}
function updateSwapDurationLock() {
  const slider = $('#duration');
  if (!slider) return;
  const locked =
    selectedMode === 'character-swap' && sourceVideoInfo && Number(sourceVideoInfo.duration) > 0;
  slider.disabled = locked;
  if (!locked) {
    $('#durationVal').textContent = slider.value + ' secondi';
    return;
  }
  const min = Number(slider.min || 1),
    max = Number(slider.max || slider.value || min);
  const target = Math.min(Math.max(Math.round(Number(sourceVideoInfo.duration)), min), max);
  slider.value = String(target);
  $('#durationVal').textContent = slider.value + ' secondi (da video)';
}
function updateGenerationCapabilities() {
  const model = selectedCreateModel();
  const cards = $$('.mode-card');
  cards.forEach((button) => {
    const supported = modelSupportsMode(model, button.dataset.mode);
    button.hidden = !supported;
    button.style.display = supported ? '' : 'none';
    button.disabled = !supported;
  });
  if (!modelSupportsMode(model, selectedMode))
    selectedMode =
      cards.find((button) => modelSupportsMode(model, button.dataset.mode))?.dataset.mode ||
      'text-to-video';
  cards.forEach((button) =>
    button.classList.toggle('selected', button.dataset.mode === selectedMode)
  );
  const audioSupported = selectedEngine === 'wan2gp' && model?.capabilities?.audio_output === true;
  $('#audioOptions').hidden = !audioSupported;
  syncAudioControls();
  $('#wanAdvancedOptions').hidden = selectedEngine !== 'wan2gp';
  syncVideoStgControl();
  updateUploadForMode();
  updateDurationLimit();
  updateTechnicalDetails();
}
function syncAudioControls() {
  const enabled = !$('#audioOptions').hidden && $('#audioEnabled').checked;
  ['audioGuidance', 'audioPrompt', 'generateSpeech'].forEach((id) => {
    $(`#${id}`).disabled = !enabled;
  });
}
function updateDurationLimit() {
  const model = selectedCreateModel(),
    maxFrames = Number(model?.frames_maximum),
    minFrames = Number(model?.frames_minimum),
    fps = selectedFps;
  const maxSeconds =
    Number.isFinite(maxFrames) && maxFrames > 1
      ? Math.max(1, Math.floor((maxFrames - 1) / fps))
      : 15;
  const minSeconds = Math.min(
    maxSeconds,
    Number.isFinite(minFrames) && minFrames > 1 ? Math.max(1, Math.ceil((minFrames - 1) / fps)) : 2
  );
  const slider = $('#duration');
  slider.min = String(minSeconds);
  slider.max = String(maxSeconds);
  if (Number(slider.value) > maxSeconds) slider.value = String(maxSeconds);
  if (Number(slider.value) < minSeconds) slider.value = String(minSeconds);
  $('#durationVal').textContent = slider.value + ' secondi';
  $('#durationMinLabel').textContent = minSeconds + 's';
  $('#durationMaxLabel').textContent = maxSeconds + 's';
  if (isVideoSourceMode(selectedMode)) {
    updateDurationSemantics();
    return;
  }
  $('#durationModelLimit').textContent =
    model && maxFrames > 1
      ? `Massimo ${maxSeconds} secondi per ${model.name} a ${fps} FPS (${maxFrames} frame).`
      : model
        ? 'Limite non disponibile nel catalogo: aggiorna il rilevamento dei modelli.'
        : 'Seleziona un modello per vedere la durata massima supportata.';
}
function syncOutputPathDisplay(value) {
  if (!value) return;
  const path = String(value);
  const input = $('#outputDir');
  if (input && document.activeElement !== input) {
    input.value = path;
    input.title = path;
  } else if (input) {
    input.title = path;
  }
  const summary = $('#settingsOutputPath');
  if (summary) {
    summary.textContent = path;
    summary.title = path;
  }
}
function installedModels() {
  return detectedModels.filter((model) => model.installed === true);
}
function renderDefaultModelOptions(preferredName) {
  const select = $('#defaultModel');
  if (!select) return;
  const installed = installedModels();
  const currentValue =
    preferredName !== undefined ? preferredName : select.value || selectedModel || '';
  const wanted = installed.some((model) => model.name === currentValue)
    ? currentValue
    : installed.some((model) => model.name === selectedModel)
      ? selectedModel
      : '';
  select.innerHTML = '';
  if (!installed.length) {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'Nessun modello installato';
    option.disabled = true;
    option.selected = true;
    select.append(option);
    select.disabled = true;
    select.value = '';
    renderGenerationModelOptions('');
    return;
  }
  select.disabled = false;
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Nessun modello predefinito selezionato';
  placeholder.selected = !wanted;
  select.append(placeholder);
  installed.forEach((model) => {
    const option = document.createElement('option');
    option.value = model.name;
    option.textContent = model.name;
    option.selected = model.name === wanted;
    select.append(option);
  });
  select.value = wanted;
  renderGenerationModelOptions(wanted);
}
function renderGenerationModelOptions(preferredName) {
  const box = $('#generationModelChoices');
  if (!box) return;
  const installed = installedModels();
  const preferred = preferredName !== undefined ? preferredName : selectedModel;
  let wanted = installed.find((model) => model.name === preferred) || null;
  if (!wanted && selectedModelId) {
    wanted = installed.find((model) => model.id === selectedModelId) || null;
  }
  if (!wanted && selectedModel) {
    wanted = installed.find((model) => model.name === selectedModel) || null;
  }

  if (!installed.length) {
    box.innerHTML = '<div class="generation-model-empty">Nessun modello installato verificato. Vai nella scheda Modelli e rileva i modelli disponibili.</div>';
    return;
  }

  box.innerHTML = installed.map((model) => {
    const isSelected = !!wanted && model.id === wanted.id;
    return `<button type="button" class="generation-model-card${isSelected ? ' selected' : ''}" data-generation-model-id="${escapeHtml(model.id)}" data-generation-model-name="${escapeHtml(model.name)}" aria-pressed="${isSelected}">
      <span class="gm-topline"><span class="gm-tag">Installato</span><span class="gm-check" aria-hidden="true">✓</span></span>
      <span class="gm-name">${escapeHtml(model.name)}</span>
      <span class="gm-id-wrap"><span class="gm-id-label">ID modello</span><span class="gm-id">${escapeHtml(model.id)}</span></span>
    </button>`;
  }).join('');

  box.querySelectorAll('[data-generation-model-id]').forEach((button) => {
    button.addEventListener('click', () => {
      const chosenId = button.dataset.generationModelId;
      const chosenName = button.dataset.generationModelName;
      const chosen = installedModels().find((model) => model.id === chosenId);
      if (!chosen) return;
      selectCreateModel(chosen.id, chosen.name);
      saveConfigAuto({ wan_model_type: chosen.id, default_model: chosen.name });
      toast('Modello selezionato: ' + chosen.name);
    });
  });
}
function selectCreateModel(id, name) {
  selectedModelId = id;
  selectedModel = name;
  $('#wanModelType').value = id;
  renderDefaultModelOptions(name);
  updateGenerationCapabilities();
  renderCreateModels();
  updateTechnicalDetails();
}
$$('.mode-card').forEach((button) =>
  button.addEventListener('click', () => {
    if (button.disabled) return;
    selectedMode = button.dataset.mode;
    $$('.mode-card').forEach((card) => card.classList.toggle('selected', card === button));
    updateUploadForMode();
    updateTechnicalDetails();
  })
);
function populateResolutions() {
  const select = $('#resolution');
  if (!select) return;
  const current = select.value;
  select.innerHTML = RESOLUTIONS.map(
    (item) => `<option value="${item.value}">${item.label}</option>`
  ).join('');
  select.value = RESOLUTIONS.some((item) => item.value === current) ? current : '832x480';
}
function applyAllowedResolutions(values) {
  if (!Array.isArray(values) || !values.length) return;
  const allowed = values.filter((value) => typeof value === 'string' && /^\d+x\d+$/.test(value));
  if (!allowed.length) return;
  RESOLUTIONS = allowed.map((value) => ({
    value,
    label: `${value.replace('x', ' × ')} · ${RESOLUTION_LABELS[value] || 'WanGP'}`
  }));
  populateResolutions();
  updateTechnicalDetails();
}
populateResolutions();
renderDefaultModelOptions('');
updateGenerationCapabilities();
$('#sourceFile').addEventListener('change', (event) => {
  const file = event.currentTarget.files[0];
  if (file && !fileMatchesMode(file, selectedMode)) {
    clearSourceFile();
    toast(
      selectedMode === 'image-to-video'
        ? 'Per Immagine → Video scegli un file PNG, JPG, WEBP o BMP.'
        : 'Per le modalità video scegli un file MP4, WEBM, MOV o MKV.'
    );
    return;
  }
  $('#fileName').textContent = file?.name || 'Nessun file selezionato';
  $('#removeSourceImage').hidden = !file;
  updateSourceImagePreview(file);
  updateSourceVideoPreview(file);
  if (file) {
    selectedQueueSourceId = '';
    renderQueueSources();
  }
  readSourceVideoInfo(file);
});
$('#removeSourceImage').addEventListener('click', clearSourceFile);
function updateSourceImagePreview(file) {
  if (sourceImageUrl) URL.revokeObjectURL(sourceImageUrl);
  sourceImageUrl = null;
  const preview = $('#sourceImagePreview');
  const image = $('#sourceImagePreviewImg');
  if (!file || selectedMode !== 'image-to-video' || !fileMatchesMode(file, 'image-to-video')) {
    preview.hidden = true;
    image.removeAttribute('src');
    $('#sourceImagePreviewName').textContent = '';
    return;
  }
  sourceImageUrl = URL.createObjectURL(file);
  image.src = sourceImageUrl;
  $('#sourceImagePreviewName').textContent = file.name;
  preview.hidden = false;
}
function updateSourceVideoPreview(file) {
  if (sourceVideoUrl) URL.revokeObjectURL(sourceVideoUrl);
  sourceVideoUrl = null;
  const container = $('#sourceVideoPreview');
  const video = $('#sourceVideoPreviewImg');
  const name = $('#sourceVideoPreviewName');
  const isVideo = Boolean(
    file &&
    (file.type.startsWith('video/') ||
      ['mp4', 'webm', 'mov', 'mkv'].includes(file.name.split('.').pop()?.toLowerCase()))
  );
  if (!container || !video || !isVideo) {
    if (container) container.hidden = true;
    if (video) {
      video.pause();
      video.removeAttribute('src');
      video.load();
    }
    if (name) name.textContent = '';
    return;
  }
  sourceVideoUrl = URL.createObjectURL(file);
  video.src = sourceVideoUrl;
  video.load();
  if (name) name.textContent = file.name;
  container.hidden = false;
}
function clearReferenceFile() {
  const input = $('#referenceFile');
  if (input) input.value = '';
  const name = $('#referenceFileName');
  if (name) name.textContent = 'Nessuna foto selezionata';
  if (referenceImageUrl) URL.revokeObjectURL(referenceImageUrl);
  referenceImageUrl = null;
  const preview = $('#referenceImagePreview');
  if (preview) preview.hidden = true;
  const image = $('#referenceImagePreviewImg');
  if (image) image.removeAttribute('src');
  const previewName = $('#referenceImagePreviewName');
  if (previewName) previewName.textContent = '';
  const removeButton = $('#removeReferenceImage');
  if (removeButton) removeButton.hidden = true;
  updateTechnicalDetails();
}
function updateReferenceImagePreview(file) {
  if (referenceImageUrl) URL.revokeObjectURL(referenceImageUrl);
  referenceImageUrl = null;
  const preview = $('#referenceImagePreview');
  const image = $('#referenceImagePreviewImg');
  const removeButton = $('#removeReferenceImage');
  if (!file || !fileMatchesMode(file, 'image-to-video')) {
    preview.hidden = true;
    image.removeAttribute('src');
    $('#referenceImagePreviewName').textContent = '';
    if (removeButton) removeButton.hidden = true;
    return;
  }
  referenceImageUrl = URL.createObjectURL(file);
  image.src = referenceImageUrl;
  $('#referenceImagePreviewName').textContent = file.name;
  preview.hidden = false;
  if (removeButton) removeButton.hidden = false;
}
$('#referenceFile').addEventListener('change', (event) => {
  const file = event.currentTarget.files[0];
  if (file && !fileMatchesMode(file, 'image-to-video')) {
    clearReferenceFile();
    toast('Per la foto della persona scegli un file PNG, JPG, WEBP o BMP.');
    return;
  }
  $('#referenceFileName').textContent = file?.name || 'Nessuna foto selezionata';
  updateReferenceImagePreview(file);
  updateTechnicalDetails();
});
$('#removeReferenceImage').addEventListener('click', clearReferenceFile);
$('#referenceUploadZone').addEventListener('dragover', (e) => {
  e.preventDefault();
  $('#referenceUploadZone').style.borderColor = 'var(--accent)';
});
$('#referenceUploadZone').addEventListener('drop', (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (!file) return;
  if (!fileMatchesMode(file, 'image-to-video')) {
    toast('Per la foto della persona scegli un file PNG, JPG, WEBP o BMP.');
    return;
  }
  $('#referenceFile').files = e.dataTransfer.files;
  $('#referenceFileName').textContent = file.name;
  updateReferenceImagePreview(file);
  updateTechnicalDetails();
});
function readSourceVideoInfo(file) {
  sourceVideoInfo = null;
  if (!file || !isVideoSourceMode(selectedMode) || !file.type.startsWith('video/')) {
    updateDurationSemantics();
    updateTechnicalDetails();
    return;
  }
  const url = URL.createObjectURL(file);
  const probe = document.createElement('video');
  probe.preload = 'metadata';
  probe.onloadedmetadata = () => {
    sourceVideoInfo = {
      duration: probe.duration || 0,
      width: probe.videoWidth,
      height: probe.videoHeight
    };
    URL.revokeObjectURL(url);
    updateDurationSemantics();
    updateTechnicalDetails();
  };
  probe.onerror = () => {
    URL.revokeObjectURL(url);
    sourceVideoInfo = null;
    updateDurationSemantics();
  };
  probe.src = url;
}
$('#uploadZone').addEventListener('dragover', (e) => {
  e.preventDefault();
  $('#uploadZone').style.borderColor = 'var(--accent)';
});
$('#uploadZone').addEventListener('drop', (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (!file) return;
  if (!fileMatchesMode(file, selectedMode)) {
    toast(
      selectedMode === 'image-to-video'
        ? 'Per Immagine → Video scegli un file PNG, JPG, WEBP o BMP.'
        : 'Per le modalità video scegli un file MP4, WEBM, MOV o MKV.'
    );
    return;
  }
  $('#sourceFile').files = e.dataTransfer.files;
  $('#fileName').textContent = file.name;
  $('#removeSourceImage').hidden = false;
  updateSourceImagePreview(file);
  updateSourceVideoPreview(file);
  readSourceVideoInfo(file);
});
function applyQualityPreset(name) {
  const presetSteps = QUALITY_PRESETS[name];
  if (!presetSteps) return;
  selectedQuality = name;
  const slider = $('#steps');
  slider.value = String(Math.min(Number(slider.max), Math.max(Number(slider.min), presetSteps)));
  $('#stepsVal').textContent = slider.value;
  $$('#quality button').forEach((x) => x.classList.toggle('on', x.dataset.value === name));
  updateTechnicalDetails();
}
function syncQualityPreset() {
  const value = Number($('#steps').value);
  const match = Object.entries(QUALITY_PRESETS).find(
    ([, presetSteps]) => Math.abs(presetSteps - value) <= 5
  );
  selectedQuality = match ? match[0] : 'Personalizzato';
  $$('#quality button').forEach((x) =>
    x.classList.toggle('on', x.dataset.value === selectedQuality)
  );
  updateTechnicalDetails();
}
$$('#quality button').forEach((b) =>
  b.addEventListener('click', () => {
    applyQualityPreset(b.dataset.value);
  })
);
$$('#fps button').forEach((b) =>
  b.addEventListener('click', () => {
    selectedFps = Number(b.dataset.value);
    $$('#fps button').forEach((x) => x.classList.toggle('on', x === b));
    updateDurationLimit();
    updateTechnicalDetails();
  })
);
$('#duration').addEventListener('input', () => {
  $('#durationVal').textContent = $('#duration').value + ' secondi';
  updateTechnicalDetails();
});
$('#resolution').addEventListener('change', updateTechnicalDetails);
$('#steps').addEventListener('input', () => {
  $('#stepsVal').textContent = $('#steps').value;
  syncQualityPreset();
});
$('#guidance').addEventListener('input', () => {
  $('#guidanceVal').textContent = Number($('#guidance').value).toFixed(1);
  updateTechnicalDetails();
});
[
  ['audioGuidance', 'audioGuidanceVal', 1],
  ['videoStgScale', 'videoStgScaleVal', 1],
  ['modalityGuidance', 'modalityGuidanceVal', 1],
  ['guidanceRescale', 'guidanceRescaleVal', 2],
  ['encodeQuality', 'encodeQualityVal', 0],
  ['bitrate', 'bitrateVal', 0]
].forEach(([inputId, valueId, decimals]) => {
  $(`#${inputId}`).addEventListener('input', () => {
    $(`#${valueId}`).textContent = Number($(`#${inputId}`).value).toFixed(decimals);
    updateTechnicalDetails();
  });
});
$('#audioEnabled').addEventListener('change', () => {
  syncAudioControls();
  updateTechnicalDetails();
});
['generateSpeech', 'audioPrompt', 'sampler', 'upscale', 'interpolation', 'codec'].forEach((id) =>
  $(`#${id}`).addEventListener('change', updateTechnicalDetails)
);
$('#audioPrompt').addEventListener('input', updateTechnicalDetails);
$('#applyPostprocessing').addEventListener('change', () => {
  $('#postprocessingOptions').hidden = !$('#applyPostprocessing').checked;
  updateTechnicalDetails();
});
$('#randomSeed').addEventListener('click', () => {
  $('#seed').value = Math.floor(Math.random() * 2147483647);
  updateTechnicalDetails();
});
$('#seed').addEventListener('input', updateTechnicalDetails);
$('#sourceStrength').addEventListener('input', () => {
  $('#sourceStrengthVal').textContent = Number($('#sourceStrength').value).toFixed(2);
  updateTechnicalDetails();
});
$('#keepFrames').addEventListener('input', () => {
  $('#keepFramesVal').textContent = $('#keepFrames').value;
  updateDurationSemantics();
  updateTechnicalDetails();
});
function params() {
  const resolution = $('#resolution').value;
  const [width, height] = resolution.split('x').map(Number);
  const audioActive = !$('#audioOptions').hidden && $('#audioEnabled').checked;
  const payload = {
    prompt: $('#prompt').value,
    negative_prompt: $('#negative').value,
    mode: selectedMode,
    model: selectedModel,
    model_type: selectedModelId,
    quality: selectedQuality,
    resolution,
    width,
    height,
    fps: selectedFps,
    duration: Number($('#duration').value),
    steps: Number($('#steps').value),
    guidance: Number($('#guidance').value),
    audio_enabled: !$('#audioOptions').hidden && $('#audioEnabled').checked,
    audio_guidance_scale: audioActive ? Number($('#audioGuidance').value) : 0,
    audio_prompt: audioActive ? $('#audioPrompt').value : '',
    generate_speech: audioActive && $('#generateSpeech').checked,
    modality_guidance_scale: Number($('#modalityGuidance').value),
    guidance_rescale: Number($('#guidanceRescale').value),
    sampler: $('#sampler').value,
    apply_postprocessing: $('#applyPostprocessing').checked,
    upscale: $('#upscale').value,
    interpolation: $('#interpolation').value,
    codec: $('#codec').value,
    encode_quality: Number($('#encodeQuality').value),
    bitrate_mbps: Number($('#bitrate').value),
    seed: Number($('#seed').value),
    input_video_strength: Number($('#sourceStrength').value),
    keep_source_frames: Number($('#keepFrames').value),
    keep_character: $('#keepCharacter').checked ? '1' : '0',
    source_job_id: selectedQueueSourceId || ''
  };
  // Video STG Scale is a model-specific WanGP setting. Never send it to
  // LTX-2 or Standalone: those APIs/model definitions do not expose it.
  const activeModel = detectedModels.find((item) => item.id === selectedModelId) || null;
  if (selectedEngine === 'wan2gp' && activeModel && !isLtx2Model(activeModel)) {
    payload.video_stg_scale = Number($('#videoStgScale').value);
  }
  return payload;
}
function updateTechnicalDetails() {
  const box = document.getElementById('technicalDetails');
  if (!box) return;
  const model = selectedCreateModel();
  const duration = Number($('#duration').value);
  const fps = selectedFps;
  const seed = Number($('#seed').value);
  const rows = [
    ['Modello', model ? model.id : 'non selezionato'],
    ['Risoluzione', $('#resolution').value],
    ['Frame generati', `${Math.round(duration * fps) + 1} (${duration}s × ${fps} FPS)`]
  ];
  if (isVideoSourceMode(selectedMode)) {
    const strength = Number($('#sourceStrength').value);
    if (selectedMode !== 'character-swap') rows.push(['Forza sul sorgente', strength.toFixed(2)]);
    const origin = selectedQueueSourceId ? 'video dalla coda' : 'file caricato';
    const sourceLabel =
      sourceVideoInfo && sourceVideoInfo.duration
        ? `${origin} · ${sourceVideoInfo.duration.toFixed(2)}s · ${sourceVideoInfo.width}×${sourceVideoInfo.height}`
        : origin;
    rows.push(['Sorgente', sourceLabel]);
    if (selectedMode === 'character-swap') {
      const referenceFile = $('#referenceFile').files[0];
      rows.push(['Foto persona', referenceFile ? referenceFile.name : 'non caricata']);
      rows.push(['Durata risultante', `${duration.toFixed(2)}s (segue il video sorgente)`]);
    }
    if (selectedMode !== 'character-swap' && $('#keepCharacter').checked) {
      rows.push(['Personaggio', 'voce dal sorgente · aspetto fedele']);
    }
    if (selectedMode === 'video-continuation') {
      const keep = Number($('#keepFrames').value);
      const keepSeconds = keep / fps;
      rows.push(['Frame di raccordo', `${keep} (${keepSeconds.toFixed(2)}s)`]);
      rows.push(['Durata finale stimata', `${(keepSeconds + duration).toFixed(2)}s`]);
    } else if (selectedMode !== 'character-swap') {
      rows.push([
        'Durata finale stimata',
        sourceVideoInfo && sourceVideoInfo.duration
          ? `${duration.toFixed(2)}s (di cui ${Math.max(0, duration - sourceVideoInfo.duration).toFixed(2)}s rigenerati)`
          : `${duration.toFixed(2)}s`
      ]);
    }
  }
  rows.push(['Inference steps', $('#steps').value]);
  rows.push(['Guidance scale', Number($('#guidance').value).toFixed(1)]);
  if (!$('#audioOptions').hidden && $('#audioEnabled').checked) {
    rows.push(['Audio generation', 'attiva']);
    if ($('#audioPrompt').value.trim()) rows.push(['Audio prompt', $('#audioPrompt').value.trim()]);
    rows.push(['Parlato', $('#generateSpeech').checked ? 'attivo' : 'disattivato']);
  }
  if ($('#applyPostprocessing').checked) {
    rows.push([
      'Post-processing',
      `${$('#codec').value.toUpperCase()} · CRF ${$('#encodeQuality').value} · ${$('#bitrate').value} Mbps`
    ]);
    if ($('#upscale').value !== 'none') rows.push(['Upscaling', $('#upscale').value]);
    if ($('#interpolation').value !== 'none')
      rows.push(['Interpolazione', $('#interpolation').value]);
  }
  rows.push(['Seed', seed < 0 ? 'casuale' : String(seed)]);
  box.innerHTML = rows
    .map(
      ([label, value]) =>
        `<div class="system-detail"><span>${escapeHtml(label)}</span><b>${escapeHtml(value)}</b></div>`
    )
    .join('');
}
$('#generateBtn').addEventListener('click', async () => {
  if ($('#soundEnabled').checked) unlockCompletionSound();
  const p = params(),
    model = selectedCreateModel();
  if (!p.model_type) {
    toast('Prima rileva i modelli e selezionane uno installato.');
    showView('models');
    return;
  }
  if (!modelSupportsMode(model, p.mode)) {
    toast('Il modello selezionato non supporta questa modalità.');
    return;
  }
  if (!p.prompt.trim() && p.mode !== 'character-swap') {
    toast('Scrivi un prompt prima di generare.');
    $('#prompt').focus();
    return;
  }
  if (p.mode !== 'text-to-video' && !$('#sourceFile').files.length && !p.source_job_id) {
    toast('Seleziona un file sorgente o un video già generato per questa modalità.');
    return;
  }
  if (p.mode === 'character-swap' && !$('#sourceFile').files.length) {
    toast(
      'Per Sostituisci personaggio carica il video in cui è presente la persona da sostituire.'
    );
    return;
  }
  if (p.mode === 'character-swap' && !$('#referenceFile').files.length) {
    toast('Carica anche la foto della persona da inserire nel video.');
    $('#referenceFile').focus();
    return;
  }
  const referenceFile = $('#referenceFile').files[0];
  if (
    p.mode === 'character-swap' &&
    referenceFile &&
    !fileMatchesMode(referenceFile, 'image-to-video')
  ) {
    toast('Per la foto della persona scegli un file PNG, JPG, WEBP o BMP.');
    return;
  }
  const sourceFile = $('#sourceFile').files[0];
  if (sourceFile && !fileMatchesMode(sourceFile, p.mode)) {
    toast('Il file selezionato non è compatibile con la modalità di generazione.');
    return;
  }
  const btn = $('#generateBtn');
  btn.disabled = true;
  btn.innerHTML = '<span>◌</span> Invio richiesta…';
  try {
    const body = new FormData();
    Object.entries(p).forEach(([key, value]) => body.append(key, String(value)));
    if (sourceFile && p.mode !== 'text-to-video') body.append('source_file', sourceFile);
    if (p.mode === 'character-swap' && referenceFile) body.append('reference_file', referenceFile);
    const response = await fetch('/api/generate', { method: 'POST', body }),
      data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Errore richiesta');
    playInterfaceSound('jobStarted');
    toast('Lavoro aggiunto alla coda');
    showView('queue');
    await loadJobs();
  } catch (error) {
    playInterfaceSound('error');
    toast(error.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '<span>✦</span> Genera video <span class="button-arrow">↗</span>';
  }
});
function stateLabel(j) {
  return (
    {
      queued: 'In coda',
      running: 'In corso',
      paused: 'In pausa',
      stopping: 'Arresto…',
      stopped: 'Interrotto',
      completed: 'Completato',
      error: 'Errore'
    }[j.status] || j.status
  );
}
function isCompleted(job) {
  return job.status === 'completed';
}
function isActive(job) {
  return ['queued', 'running', 'paused', 'stopping'].includes(job.status);
}
function jobProgress(job) {
  return Math.max(0, Math.min(100, Number(job.progress) || 0));
}
function renderJobPromptDetails(params) {
  const entries = [
    ['Prompt', params?.prompt],
    ['Prompt negativo', params?.negative_prompt],
    ['Audio prompt', params?.audio_prompt]
  ].filter(([, value]) => typeof value === 'string' && value.trim());
  if (!entries.length) return '';
  return `<div class="job-prompt-details">${entries
    .map(
      ([label, value]) =>
        `<div class="job-prompt-entry"><span class="job-prompt-entry-label">${label}</span><p class="job-prompt-entry-text">${escapeHtml(value)}</p></div>`
    )
    .join('')}</div>`;
}
function currentGenerationJob(list = jobs) {
  return (
    list.find((job) => job.status === 'running') ||
    list.find((job) => job.status === 'paused') ||
    list.find((job) => job.status === 'stopping') ||
    null
  );
}
function updateCurrentGenerationCard(hero, current) {
  const progress = jobProgress(current);
  const circumference = 301.59;
  const dashOffset = circumference * (1 - progress / 100);
  const isPaused = current.status === 'paused';
  const isFinalizing =
    progress >= 95 ||
    /final|mux|salvat|export|encode|post.?process|upscal|interpol/i.test(
      String(current.progress_phase || '')
    );
  const stages = [
    { label: 'Preparazione', state: 'done', number: '✓' },
    {
      label: 'Generazione video',
      state: isFinalizing ? 'done' : 'current',
      number: isFinalizing ? '✓' : '02'
    },
    {
      label: 'Finalizzazione',
      state: isFinalizing ? 'current' : 'pending',
      number: '03'
    }
  ];
  const progressDetail =
    current.progress_source === 'steps' &&
    current.progress_step != null &&
    current.progress_total
      ? `Passaggio ${current.progress_step}/${current.progress_total}${current.progress_phase ? ' · ' + current.progress_phase : ''}`
      : current.progress_phase
        ? `Fase: ${current.progress_phase}`
        : 'Avanzamento della generazione';
  const statusText = isPaused
    ? 'IN PAUSA'
    : current.status === 'stopping'
      ? 'ARRESTO IN CORSO'
      : 'GENERAZIONE IN CORSO';

  // Aggiorna solo i nodi che cambiano durante il polling: niente innerHTML
  // sull'intera scheda, così l'animazione d'ingresso non riparte a ogni progresso.
  const ring = hero.querySelector('.current-gen-ring');
  const ringValue = hero.querySelector('.current-gen-ring-value');
  if (ring) ring.setAttribute('aria-valuenow', String(progress));
  if (ringValue) {
    ringValue.style.strokeDasharray = String(circumference);
    ringValue.style.strokeDashoffset = String(dashOffset);
  }
  const percent = hero.querySelector('.current-gen-ring-center strong');
  if (percent) percent.textContent = `${progress}%`;
  const filmProgress = hero.querySelector('.current-gen-film-progress');
  if (filmProgress) filmProgress.style.width = `${progress}%`;
  const filmPlayhead = hero.querySelector('.current-gen-film-playhead');
  if (filmPlayhead) filmPlayhead.style.left = `${progress}%`;
  const filmStrip = hero.querySelector('.current-gen-filmstrip');
  if (filmStrip) filmStrip.setAttribute('aria-valuenow', String(progress));

  const title = hero.querySelector('.current-gen-content h2');
  if (title) title.textContent = current.title || 'Video in generazione';
  const prompt = hero.querySelector('.current-gen-prompt');
  if (prompt)
    prompt.textContent =
      current.params?.prompt?.trim() || current.prompt?.trim() || 'Prompt non disponibile.';

  const kicker = hero.querySelector('.current-gen-status-text');
  if (kicker) kicker.textContent = statusText;
  const status = hero.querySelector('.current-gen-status');
  if (status)
    status.textContent = isPaused
      ? 'In pausa'
      : current.status === 'stopping'
        ? 'Arresto…'
        : 'In corso';
  const dot = hero.querySelector('.current-gen-live-dot');
  if (dot) dot.classList.toggle('paused', isPaused);
  const caption = hero.querySelector('.current-gen-ring-caption');
  if (caption) caption.textContent = isPaused ? 'Render in pausa' : 'Render attivo';

  hero.querySelectorAll('.current-gen-phase').forEach((phase, index) => {
    const stage = stages[index];
    if (!stage) return;
    phase.className = `current-gen-phase ${stage.state}`;
    phase.setAttribute('aria-label', `Fase ${index + 1}: ${stage.label}`);
    const number = phase.querySelector('.current-gen-phase-number');
    if (number) number.textContent = stage.number;
  });
  hero.querySelectorAll('.current-gen-connector').forEach((connector, index) => {
    connector.classList.toggle('connected', stages[index + 1]?.state !== 'pending');
  });

  const info = hero.querySelector('.current-gen-progress-info b');
  if (info)
    info.textContent =
      current.message || (isPaused ? 'Generazione sospesa.' : 'Il motore sta elaborando il video.');
  const detail = hero.querySelector('.current-gen-progress-info span');
  if (detail)
    detail.textContent = `${progressDetail}${current.eta ? ' · ETA ' + current.eta : ''}${current.speed ? ' · ' + current.speed : ''}`;
}
function bindCurrentGenerationActions(hero) {
  hero.querySelectorAll('[data-current-action]').forEach((button) => {
    button.addEventListener('click', async () => {
      const action = button.dataset.currentAction;
      const jobId = button.dataset.currentJob;
      button.disabled = true;
      try {
        const response = await fetch(
          `/api/jobs/${encodeURIComponent(jobId)}/${action}`,
          { method: 'POST' }
        );
        const data = await response.json();
        if (!response.ok || !data.ok)
          throw new Error(data.message || 'Comando non riuscito');
        await loadJobs();
      } catch (error) {
        toast(error.message);
      } finally {
        button.disabled = false;
      }
    });
  });
}
function renderCurrentGeneration() {
  const hero = $('#queueHero');
  if (!hero) return '';

  // La scheda superiore rappresenta solo il lavoro realmente in esecuzione
  // (o momentaneamente in pausa), non i video già completati.
  const current = currentGenerationJob();
  if (!current) {
    hero.innerHTML = '';
    hero.hidden = true;
    hero.removeAttribute('data-render-signature');
    return '';
  }

  hero.hidden = false;
  const structureSignature = JSON.stringify([current.id, current.status]);
  const existingCard = hero.querySelector('.current-generation-card');
  if (existingCard && hero.dataset.renderSignature === structureSignature) {
    updateCurrentGenerationCard(hero, current);
    return current.id;
  }

  const progress = jobProgress(current);
  const circumference = 301.59;
  const dashOffset = circumference * (1 - progress / 100);
  const prompt =
    current.params?.prompt?.trim() ||
    current.prompt?.trim() ||
    'Prompt non disponibile.';
  const isPaused = current.status === 'paused';
  const isFinalizing =
    progress >= 95 ||
    /final|mux|salvat|export|encode|post.?process|upscal|interpol/i.test(
      String(current.progress_phase || '')
    );
  const stages = [
    { label: 'Preparazione', state: 'done', number: '✓' },
    {
      label: 'Generazione video',
      state: isFinalizing ? 'done' : 'current',
      number: isFinalizing ? '✓' : '02'
    },
    {
      label: 'Finalizzazione',
      state: isFinalizing ? 'current' : 'pending',
      number: '03'
    }
  ];
  const statusText = isPaused
    ? 'IN PAUSA'
    : current.status === 'stopping'
      ? 'ARRESTO IN CORSO'
      : 'GENERAZIONE IN CORSO';
  const stagesHtml = stages
    .map(
      (stage, index) =>
        `${index ? `<span class="current-gen-connector${stage.state !== 'pending' ? ' connected' : ''}" aria-hidden="true"></span>` : ''}<div class="current-gen-phase ${stage.state}" aria-label="Fase ${index + 1}: ${stage.label}"><span class="current-gen-phase-number">${stage.number}</span><b>${stage.label}</b></div>`
    )
    .join('');

  hero.innerHTML = `
    <article class="current-generation-card" data-current-job-id="${escapeHtml(current.id)}">
      <div class="current-gen-ring-wrap">
        <div class="current-gen-ring" role="progressbar" aria-label="Avanzamento generazione video" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100">
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <defs><linearGradient id="currentGenRingGradient" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="var(--a1)"/><stop offset="55%" stop-color="var(--a2)"/><stop offset="100%" stop-color="var(--a3)"/></linearGradient></defs>
            <circle class="current-gen-ring-track" cx="60" cy="60" r="48"></circle>
            <circle class="current-gen-ring-value" cx="60" cy="60" r="48" style="stroke-dasharray:${circumference};stroke-dashoffset:${dashOffset}"></circle>
          </svg>
          <div class="current-gen-ring-center"><strong>${progress}%</strong><span>COMPLETATO</span></div>
        </div>
        <span class="current-gen-ring-caption">${isPaused ? 'Render in pausa' : 'Render attivo'}</span>
      </div>
      <div class="current-gen-content">
        <div class="current-gen-heading">
          <div class="current-gen-kicker"><span class="current-gen-live-dot${isPaused ? ' paused' : ''}"></span><span class="current-gen-status-text">${statusText}</span></div>
          <span class="current-gen-status">${isPaused ? 'In pausa' : current.status === 'stopping' ? 'Arresto…' : 'In corso'}</span>
        </div>
        <h2>${escapeHtml(current.title || 'Video in generazione')}</h2>
        <p class="current-gen-prompt">${escapeHtml(prompt)}</p>
        <div class="current-gen-film-area">
          <div class="current-gen-film-heading"><span>SEQUENZA VIDEO</span><span>FOTOGRAMMI IN ELABORAZIONE</span></div>
          <div class="current-gen-filmstrip" role="progressbar" aria-label="Avanzamento sequenza fotogrammi" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}">
            <div class="current-gen-film-frames" aria-hidden="true">
              <div class="current-gen-film-frame scene-1"><span>F 001</span><i></i></div>
              <div class="current-gen-film-frame scene-2"><span>F 024</span><i></i></div>
              <div class="current-gen-film-frame scene-3"><span>F 048</span><i></i></div>
              <div class="current-gen-film-frame scene-4"><span>F 072</span><i></i></div>
              <div class="current-gen-film-frame scene-5"><span>F 096</span><i></i></div>
              <div class="current-gen-film-frame scene-6"><span>F 120</span><i></i></div>
            </div>
            <div class="current-gen-film-track" aria-hidden="true"><i class="current-gen-film-progress" style="width:${progress}%"></i><b class="current-gen-film-playhead" style="left:${progress}%"></b></div>
          </div>
        </div>
        <div class="current-gen-phases" aria-label="Fasi della generazione">${stagesHtml}</div>
        <div class="current-gen-footer">
          <div class="current-gen-progress-info"><b></b><span></span></div>
          <div class="current-gen-actions">
            ${current.status !== 'stopping' ? `<button class="btn sm" type="button" data-current-action="${isPaused ? 'resume' : 'pause'}" data-current-job="${escapeHtml(current.id)}">${isPaused ? '▶ Riprendi' : 'Ⅱ Pausa'}</button>` : ''}
            <button class="btn sm danger" type="button" data-current-action="stop" data-current-job="${escapeHtml(current.id)}">Annulla</button>
          </div>
        </div>
      </div>
    </article>`;
  hero.dataset.renderSignature = structureSignature;
  updateCurrentGenerationCard(hero, current);
  bindCurrentGenerationActions(hero);
  return current.id;
}
function updateQueueSummary() {
  const activeCount = jobs.filter(isActive).length,
    completedCount = jobs.filter(isCompleted).length,
    errorCount = jobs.filter((j) => j.status === 'error').length;
  document.body.classList.toggle('is-rendering', activeCount > 0);
  $('#queueCount').textContent = activeCount;
  $('#filterAllCount').textContent = jobs.length;
  $('#filterActiveCount').textContent = activeCount;
  $('#filterCompletedCount').textContent = completedCount;
  $('#filterErrorCount').textContent = errorCount;
  $('#jobsSummary').textContent =
    `${jobs.length} ${jobs.length === 1 ? 'lavoro video' : 'lavori video'}`;
  $('#pauseAllJobs').disabled = !jobs.some((j) => j.status === 'running' || j.status === 'paused');
  $('#pauseAllJobs').innerHTML = jobs.some((j) => j.status === 'running')
    ? 'Ⅱ <span>Metti in pausa</span>'
    : '▶ <span>Riprendi generazioni</span>';
  $('#clearJobs').disabled = !completedCount;
}
function renderJobs() {
  updateQueueSummary();
  const currentGenerationJobId = renderCurrentGeneration();
  const query = ($('#queueSearch')?.value || '').trim().toLocaleLowerCase();
  const filtered = jobs.filter((j) => {
    if (j.id === currentGenerationJobId) return false;
    const matchesFilter =
      queueFilter === 'all' ||
      (queueFilter === 'active' && isActive(j)) ||
      (queueFilter === 'completed' && isCompleted(j)) ||
      (queueFilter === 'errors' && j.status === 'error');
    const haystack =
      `${j.title || ''} ${j.params?.prompt || ''} ${j.params?.negative_prompt || ''} ${j.params?.audio_prompt || ''} ${j.params?.model || ''}`.toLocaleLowerCase();
    return matchesFilter && (!query || haystack.includes(query));
  });
  $$('.queue-filter').forEach((button) =>
    button.classList.toggle('active', button.dataset.filter === queueFilter)
  );
  const grid = $('#jobsGrid');
  if (!filtered.length) {
    const hasJobs = jobs.length > 0;
    const emptyDescription = currentGenerationJobId
      ? 'La generazione in corso è mostrata nel riquadro qui sopra. I video completati compariranno in questo elenco.'
      : hasJobs
        ? 'Prova a cambiare filtro o termine di ricerca.'
        : 'Avvia una generazione video per seguire qui i risultati.';
    grid.innerHTML = `<div class="empty-state"><div class="empty-icon">▧</div><h3>${currentGenerationJobId ? 'Nessun altro video da mostrare' : hasJobs ? 'Nessun risultato' : 'Nessun video in coda'}</h3><p>${emptyDescription}</p>${hasJobs ? '' : '<button class="secondary-button" data-jump="create">Crea il primo video ↗</button>'}</div>`;
    return;
  }

  // Salva stato player (tempo, play/pausa, volume) prima del ri-render
  const playerStates = new Map();
  grid.querySelectorAll('.job-card[data-job-id] video').forEach((video) => {
    const card = video.closest('.job-card[data-job-id]');
    if (!card) return;
    playerStates.set(card.dataset.jobId, {
      currentTime: video.currentTime || 0,
      paused: video.paused,
      muted: video.muted,
      volume: video.volume
    });
  });

  const activeElement = document.activeElement;
  const focusedJobId = activeElement?.closest?.('.job-card[data-job-id]')?.dataset?.jobId || '';

  grid.innerHTML = filtered
    .map((j) => {
      const progress = jobProgress(j);
      const timelineState =
        j.status === 'running'
          ? 'timeline-running'
          : j.status === 'paused'
            ? 'timeline-paused'
            : isCompleted(j)
              ? 'timeline-complete'
              : '';
      const outputFormat = (
        j.output_format || (j.output ? j.output.split('.').pop() || 'mp4' : 'mp4')
      ).toUpperCase();
      const actions = `${j.output ? `<a href="${escapeHtml(j.output)}" target="_blank" rel="noopener">▶ Apri video</a><a href="${escapeHtml(j.output)}" download>↓ Scarica ${escapeHtml(outputFormat)}</a>` : ''}`;
      const realDetails = j.output_details || {};
      const realSize =
        realDetails.width && realDetails.height
          ? `${realDetails.width} × ${realDetails.height}`
          : '';
      const details = j.saved_file
        ? `File locale · ${escapeHtml(j.created_at || '')}`
        : `${escapeHtml(j.params?.model || 'Modello AI')} · ${j.params?.width || '—'} × ${j.params?.height || '—'}${realSize && realSize !== `${j.params?.width} × ${j.params?.height}` ? ` → ${realSize}` : ''} · ${escapeHtml(j.created_at || '')}`;
      const duration = j.saved_file
        ? 'FILE VIDEO'
        : `${realDetails.duration ? realDetails.duration : Number(j.params?.duration || 0)}s · ${realDetails.fps || j.params?.fps || 24} FPS`;
      const deleteButton =
        isCompleted(j) && j.output
          ? `<button class="delete-video" type="button" data-delete-job="${escapeHtml(j.id)}" aria-label="Elimina definitivamente ${escapeHtml(j.title)}" title="Elimina definitivamente">×</button>`
          : '';
      const mediaBox =
        isCompleted(j) && j.output
          ? `<div class="job-player-box"><video controls preload="metadata" src="${escapeHtml(j.output)}" aria-label="Anteprima ${escapeHtml(j.title)}"></video></div>`
          : `<div class="video-timeline ${timelineState}" role="progressbar" aria-label="Avanzamento generazione video${j.status === 'running' ? ' stimato' : ''}" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100" style="--job-progress:${progress}%"><span class="timeline-film">▶</span><div class="timeline-frames"><span class="timeline-frame"></span><span class="timeline-frame"></span><span class="timeline-frame"></span><span class="timeline-frame"></span><span class="timeline-scan"></span></div><span class="timeline-duration">${duration}</span></div>`;
      const metaTags = [
        j.params?.model || (j.saved_file ? 'File locale' : 'Modello AI'),
        j.params?.width && j.params?.height ? `${j.params.width}×${j.params.height}` : '',
        realDetails.fps || j.params?.fps ? `${realDetails.fps || j.params?.fps} FPS` : '',
        realDetails.duration || j.params?.duration ? `${realDetails.duration || j.params.duration}s` : '',
        outputFormat
      ].filter(Boolean);
      const tagsHtml = `<div class="job-tags">${metaTags.map((t) => `<span>${escapeHtml(t)}</span>`).join('')}</div>`;
      return `<article class="job-card${selectedQueueJobId === j.id ? ' selected' : ''}" data-job-id="${escapeHtml(j.id)}" tabindex="0" aria-label="Mostra anteprima: ${escapeHtml(j.title)}"><div class="job-top"><div><h3>${escapeHtml(j.title)}</h3><p>${details}</p></div><span class="job-state ${j.status}">${stateLabel(j)}</span>${deleteButton}</div>${mediaBox}<div class="progress-meta"><span>${escapeHtml(j.message || '')}</span>${!isCompleted(j) ? `<b>${progress}%</b>` : ''}</div><div class="progress-footnote">${j.status === 'running' ? 'Avanzamento stimato finché il motore non espone un progresso reale' : ''}${j.speed ? ' · ' + escapeHtml(j.speed) : ''}${j.eta ? ' · ETA ' + escapeHtml(j.eta) : ''}</div>${renderJobPromptDetails(j.params)}${actions ? `<div class="job-actions">${actions}</div>` : ''}${tagsHtml}</article>`;
    })
    .join('');

  // Ripristina posizione, volume e stato play/pausa
  grid.querySelectorAll('.job-card[data-job-id] video').forEach((video) => {
    const card = video.closest('.job-card[data-job-id]');
    const state = card && playerStates.get(card.dataset.jobId);
    if (!state) return;
    video.muted = state.muted;
    video.volume = state.volume;
    const restore = () => {
      if (state.currentTime > 0 && Number.isFinite(state.currentTime)) {
        try {
          video.currentTime = Math.min(state.currentTime, video.duration || state.currentTime);
        } catch {}
      }
      if (!state.paused) {
        video.play().catch(() => {});
      }
    };
    if (video.readyState >= 1) restore();
    else video.addEventListener('loadedmetadata', restore, { once: true });
  });

  if (focusedJobId && !grid.contains(document.activeElement)) {
    const targetCard = grid.querySelector(`.job-card[data-job-id="${CSS.escape(focusedJobId)}"]`);
    if (targetCard && targetCard.matches(':focus-visible')) targetCard.focus({ preventScroll: true });
  }

  grid.querySelectorAll('.job-card').forEach((card) => {
    const selectCard = () => {
      selectedQueueJobId = card.dataset.jobId;
      renderCurrentGeneration();
      grid
        .querySelectorAll('.job-card')
        .forEach((item) => item.classList.toggle('selected', item === card));
    };
    card.addEventListener('click', (event) => {
      if (event.target.closest('a,button,video')) return;
      selectCard();
    });
    card.addEventListener('keydown', (event) => {
      if ((event.key === 'Enter' || event.key === ' ') && event.target === card) {
        event.preventDefault();
        selectCard();
      }
    });
  });
  $$('[data-control]').forEach((button) =>
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const response = await fetch(
          `/api/jobs/${button.dataset.control}/${button.dataset.action}`,
          { method: 'POST' }
        );
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.message || 'Comando non riuscito');
        await loadJobs();
      } catch (error) {
        toast(error.message);
      } finally {
        button.disabled = false;
      }
    })
  );
  $$('[data-delete-job]').forEach((button) =>
    button.addEventListener('click', async (event) => {
      event.stopPropagation();
      const job = jobs.find((item) => item.id === button.dataset.deleteJob);
      if (!job || !(await confirmDeleteVideo(job.title))) return;
      button.disabled = true;
      try {
        const response = await fetch(`/api/jobs/${encodeURIComponent(job.id)}`, {
          method: 'DELETE'
        });
        const data = await response.json();
        if (!response.ok || !data.ok)
          throw new Error(data.message || 'Impossibile eliminare il video.');
        if (selectedQueueJobId === job.id) selectedQueueJobId = '';
        await loadJobs();
        toast('Video eliminato definitivamente.');
      } catch (error) {
        toast(error.message);
        button.disabled = false;
      }
    })
  );
}
function escapeHtml(s) {
  return String(s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  );
}
let lastQueueRenderSignature = '';

function makeQueueRenderSignature(list) {
  const current = currentGenerationJob(list);
  const currentId = current?.id || '';
  // Il lavoro mostrato nel riquadro superiore è escluso dalla firma della griglia:
  // i suoi aggiornamenti di progresso non devono ricreare i video completati.
  return JSON.stringify({
    currentId,
    queue: list.filter((job) => job.id !== currentId)
  });
}

async function loadJobs() {
  try {
    const r = await fetch('/api/jobs');
    const nextJobs = await r.json();
    const nextQueueRenderSignature = makeQueueRenderSignature(nextJobs);

    jobs = nextJobs;
    jobs.forEach((j) => {
      if (
        !j.saved_file &&
        j.status === 'error' &&
        jobsInitialized &&
        previousJobStatuses.get(j.id) !== 'error'
      )
        playInterfaceSound('error');
      if (
        !j.saved_file &&
        j.status === 'completed' &&
        jobsInitialized &&
        previousJobStatuses.get(j.id) !== 'completed'
      )
        notifyJobComplete(j);
    });
    previousJobStatuses = new Map(jobs.map((j) => [j.id, j.status]));
    jobsInitialized = true;
    completedQueueVideos = jobs.filter((j) => j.output && isCompleted(j));

    const hasPlayingVideo = Array.from(document.querySelectorAll('#jobsGrid video')).some(
      (v) => !v.paused && !v.ended
    );

    if (nextQueueRenderSignature !== lastQueueRenderSignature && !hasPlayingVideo) {
      lastQueueRenderSignature = nextQueueRenderSignature;
      renderJobs();
      renderQueueSources();
    } else if (!lastQueueRenderSignature) {
      lastQueueRenderSignature = nextQueueRenderSignature;
      renderJobs();
      renderQueueSources();
    } else {
      // Mantiene aggiornato soltanto il riquadro attivo; i player e le card
      // dei video già completati restano gli stessi nodi DOM.
      updateQueueSummary();
      renderCurrentGeneration();
    }
  } catch (e) {
    console.warn(e);
  }
}
$$('.queue-filter').forEach((button) =>
  button.addEventListener('click', () => {
    queueFilter = button.dataset.filter;
    renderJobs();
  })
);
$('#queueSearch')?.addEventListener('input', renderJobs);
$('#refreshJobs').addEventListener('click', loadJobs);
$('#clearJobs').addEventListener('click', async () => {
  if (!jobs.some(isCompleted)) return;
  $('#clearJobs').disabled = true;
  try {
    const response = await fetch('/api/jobs/clear-completed', { method: 'POST' });
    const data = await response.json();
    if (!response.ok || !data.ok)
      throw new Error(data.message || 'Impossibile svuotare i video completati');
    await loadJobs();
    toast(
      `${data.removed} video completati rimossi dalla coda. I file salvati restano disponibili.`
    );
  } catch (error) {
    toast(error.message);
  } finally {
    renderJobs();
  }
});
$('#pauseAllJobs').addEventListener('click', async () => {
  const action = jobs.some((j) => j.status === 'running') ? 'pause' : 'resume';
  const eligible = jobs.filter((j) => j.status === (action === 'pause' ? 'running' : 'paused'));
  if (!eligible.length) return;
  $('#pauseAllJobs').disabled = true;
  const results = await Promise.allSettled(
    eligible.map(async (job) => {
      const response = await fetch(`/api/jobs/${job.id}/${action}`, { method: 'POST' });
      const data = await response.json();
      if (!response.ok || !data.ok)
        throw new Error(data.message || `Comando non riuscito per ${job.title}`);
      return data;
    })
  );
  const failed = results.filter((result) => result.status === 'rejected');
  await loadJobs();
  if (failed.length) toast(failed.map((result) => result.reason.message).join(' · '));
});
async function loadConfig() {
  try {
    const response = await fetch('/api/config'),
      config = await response.json();
    $('#engine').value = config.engine || 'wan2gp';
    if (selectedEngine !== (config.engine || 'wan2gp')) {
      selectedEngine = config.engine || 'wan2gp';
      try {
        if (selectedEngine === 'standalone') refreshStandaloneStatus();
      } catch (e) {}
    }
    $('#wanUrl').value = config.wan2gp_url || '';
    $('#wanRoot').value = config.wan_root || '';
    $('#wanModelType').value = config.wan_model_type || '';
    if (config.wan_model_type) selectedModelId = config.wan_model_type;
    if (config.default_model) selectedModel = config.default_model;
    else selectedModel = '';
    renderDefaultModelOptions(config.default_model || '');
    try {
      if (typeof selectCreateModel === 'function' && selectedModelId)
        selectCreateModel(selectedModelId, selectedModel);
    } catch (e) {}
    try {
      const active = document.activeElement;
      const editingPrompt = active && (active.id === 'prompt' || active.id === 'negative');
      if (!editingPrompt) {
        if (config.prompt !== undefined) $('#prompt').value = config.prompt || '';
        if (config.negative_prompt !== undefined)
          $('#negative').value = config.negative_prompt || '';
      }
    } catch (e) {}
    try {
      updateGenerationCapabilities();
      updateTechnicalDetails();
    } catch (e) {}
    $('#maxConcurrent').value = String(config.max_concurrent || 1);
    syncOutputPathDisplay(config.output_dir);
    $('#discordApplicationId').value = config.discord_application_id || '';
    applyAllowedResolutions(config.allowed_resolutions);
    applyAccent(config.theme_accent || selectedAccent, false);
    try {
      const uiThemeSegment = $('#uiTheme');
      if (uiThemeSegment) {
        const theme = config.ui_theme === 'classic' ? 'classic' : 'orb';
        document.documentElement.dataset.ui = theme;
        for (const btn of uiThemeSegment.querySelectorAll('button')) {
          const selected = btn.dataset.value === theme;
          btn.classList.toggle('active', selected);
          btn.classList.toggle('on', selected);
        }
      }
    } catch (e) {}
    updateEngineStatus(config.engine);
    updateSystemStatus(config);
    refreshDiscordPresenceStatus();
    if (selectedEngine === 'standalone') refreshStandaloneStatus();
    if (localStorage.getItem('blackbone-default-seed') === null) {
      $('#defaultSeed').value = '-1';
      $('#seed').value = '-1';
    }
    if (selectedEngine === 'standalone') {
      $('#settingsPythonStatus').textContent = 'Runtime Standalone';
      refreshStandaloneStatus();
      return;
    }
    const check = async (root) =>
      fetch('/api/wan2gp/check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ wan_root: root })
      });
    if (config.wan_root) {
      const verified = await check(config.wan_root),
        result = await verified.json();
      if (verified.ok && result.ok) {
        $('#wanRoot').value = result.wan_root;
        $('#wanCheckMessage').textContent = 'WanGP e il Python di sistema sono verificati.';
        setWanStatus('Verificato');
        $('#settingsPythonStatus').textContent = 'WanGP · verificato';
        return;
      }
      // Nessuna scansione automatica delle unità: la ricerca è pesante e va avviata a mano.
      $('#wanCheckMessage').textContent =
        result.message || 'Percorso WanGP salvato non verificato: usa “Rileva WanGP”.';
      setWanStatus('Non verificato');
      $('#settingsPythonStatus').textContent = 'Da verificare';
      return;
    }
    setWanStatus('Non configurato');
    $('#settingsPythonStatus').textContent = 'Non configurato';
    $('#wanCheckMessage').textContent =
      'Indica la cartella WanGP e premi “Verifica installazione”, oppure “Rileva WanGP”.';
  } catch (error) {
    console.warn('Impossibile caricare la configurazione:', error);
  }
}
async function refreshDiscordPresenceStatus() {
  const statusElement = $('#discordPresenceStatus');
  if (!statusElement) return;
  try {
    const response = await fetch('/api/discord/status');
    const data = await response.json();
    if (!response.ok || !data.ok)
      throw new Error(data.message || 'Impossibile verificare Discord Rich Presence.');
    statusElement.textContent = data.message;
    statusElement.dataset.status = data.status;
    const shouldPoll =
      Boolean($('#discordApplicationId').value.trim()) && data.status !== 'connected';
    if (shouldPoll && !discordPresenceStatusPoll)
      discordPresenceStatusPoll = setInterval(refreshDiscordPresenceStatus, 5000);
    if (!shouldPoll && discordPresenceStatusPoll) {
      clearInterval(discordPresenceStatusPoll);
      discordPresenceStatusPoll = null;
    }
  } catch (error) {
    statusElement.textContent = error.message;
    statusElement.dataset.status = 'error';
    console.warn('Stato Discord Rich Presence non disponibile:', error);
  }
}
function updateEngineStatus(engine) {
  const names = {
    wan2gp: 'WanGP · adapter Python API',
    standalone: 'Standalone · Diffusers'
  };
  const label = names[engine] || names.wan2gp;
  const isWanGP = engine !== 'standalone';
  selectedEngine = isWanGP ? 'wan2gp' : 'standalone';
  document.querySelectorAll('[data-wan-only]').forEach((element) => {
    element.hidden = !isWanGP;
  });
  document.querySelectorAll('[data-standalone-only]').forEach((element) => {
    element.hidden = isWanGP;
  });
  $('#detectModels').textContent = isWanGP
    ? '✓ Verifica e rileva modelli'
    : '⌕ Cerca modelli online';
  $('#engineStatus').textContent = label;
  $('#backendHint').textContent = isWanGP
    ? 'Rileva l’installazione per verificare Python e API.'
    : 'Runtime locale Diffusers.';
  if (!isWanGP) {
    $('#wanCheckMessage').textContent = 'Runtime Standalone · stato gestito dal controllo dedicato.';
  } else if ($('#wanCheckMessage').textContent.startsWith('Runtime Standalone')) {
    $('#wanCheckMessage').textContent = 'Stato non verificato · usa il rilevamento automatico';
  }
  $('#settingsEngineStatus').textContent = label;
}
function updateSystemStatus(config, pythonVerified = false) {
  const configured = Boolean(config.wan_root && (pythonVerified || config.wan_python));
  $('#settingsWanStatus').textContent = configured
    ? pythonVerified
      ? 'Verificato'
      : 'Percorsi configurati · da verificare'
    : config.wan_root
      ? 'WanGP rilevato · ambiente da verificare'
      : 'Non configurato';
  $('#settingsPythonStatus').textContent = pythonVerified
    ? 'Python di sistema · verificato'
    : config.wan_python
      ? 'Presente · da verificare'
      : 'Non verificato';
  $('#settingsModelCount').textContent = detectedModels.length
    ? `${detectedModels.filter((m) => m.installed === true).length} verificati / ${detectedModels.length}`
    : 'Non rilevati';
  if (config.output_dir) syncOutputPathDisplay(config.output_dir);
  $('#systemWarning').querySelector('p').textContent =
    config.engine === 'wan2gp' && !configured
      ? 'WanGP selezionato, ma l’installazione non è ancora stata verificata.'
      : config.engine === 'standalone'
        ? 'Standalone usa il runtime locale PyTorch e Diffusers.'
        : 'Lo stato del motore viene verificato in base alla configurazione locale.';
}
function setWanStatus(text) {
  $('#settingsWanStatus').textContent = text;
}
async function refreshStandaloneStatus() {
  try {
    const response = await fetch('/api/standalone/status');
    const data = await response.json();
    if (!response.ok || !data.ok)
      throw new Error(data.message || 'Impossibile verificare il runtime Standalone.');
    const message = $('#standaloneRuntimeMessage'),
      button = $('#setupStandalone');
    if (data.runtime_ready) {
      message.textContent = `Runtime pronto${data.runtime_python ? ` · ${data.runtime_python}` : ''}. I modelli si scaricano separatamente dalla scheda Modelli.`;
      button.textContent = 'Runtime Standalone pronto';
      button.disabled = true;
    } else {
      message.textContent =
        data.message ||
        'Configura una volta l’ambiente locale PyTorch e Diffusers. I pesi dei modelli non vengono scaricati durante questa operazione.';
      button.textContent =
        data.status === 'running'
          ? `Installazione in corso · ${data.progress || 0}%`
          : 'Configura runtime Standalone';
      button.disabled = data.status === 'running';
    }
    if (data.status === 'running' && !standaloneSetupPoll)
      standaloneSetupPoll = setInterval(refreshStandaloneStatus, 1500);
    if (data.status !== 'running' && standaloneSetupPoll) {
      clearInterval(standaloneSetupPoll);
      standaloneSetupPoll = null;
    }
  } catch (error) {
    $('#standaloneRuntimeMessage').textContent = error.message;
    console.warn('Verifica runtime Standalone non riuscita:', error);
  }
}
$('#setupStandalone')?.addEventListener('click', async () => {
  const button = $('#setupStandalone');
  button.disabled = true;
  button.textContent = 'Avvio installazione…';
  try {
    const response = await fetch('/api/standalone/setup', { method: 'POST' });
    const data = await response.json();
    if (!response.ok || !data.ok)
      throw new Error(data.message || 'Impossibile configurare il runtime Standalone.');
    await refreshStandaloneStatus();
    if (!standaloneSetupPoll) standaloneSetupPoll = setInterval(refreshStandaloneStatus, 1500);
    toast('Configurazione runtime avviata. Il download dei modelli resta manuale.');
  } catch (error) {
    $('#standaloneRuntimeMessage').textContent = error.message;
    button.disabled = false;
    button.textContent = 'Riprova configurazione runtime';
    toast(error.message);
  }
});
$('#engine').addEventListener('change', () => {
  updateEngineStatus($('#engine').value);
  detectedModels = [];
  selectedModelId = '';
  selectedModel = '';
  renderDefaultModelOptions('');
  updateGenerationCapabilities();
  loadCachedModels().then((hasCache) => { if (!hasCache) detectModels(); });
  refreshModelDownloads();
  if ($('#engine').value === 'standalone') refreshStandaloneStatus();
  updateSystemStatus({
    engine: $('#engine').value,
    wan_root: $('#wanRoot').value,
    wan_python: '',
    output_dir: $('#outputDir').value
  });
});
$('#refreshSystem').addEventListener('click', () => $('#checkWan').click());
$('#saveSettings').addEventListener('click', async () => {
  const payload = {
    engine: $('#engine').value,
    wan2gp_url: $('#wanUrl').value,
    wan_root: $('#wanRoot').value.trim(),
    wan_model_type: $('#wanModelType').value.trim(),
    default_model: $('#defaultModel').value,
    max_concurrent: Number($('#maxConcurrent').value),
    output_dir: $('#outputDir').value,
    theme_accent: selectedAccent,
    ui_theme: $('#uiTheme')?.querySelector('button.on, button.active')?.dataset.value || 'orb',
    discord_application_id: $('#discordApplicationId').value.trim()
  };
  try {
    const response = await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const config = await response.json();
    if (!response.ok) throw new Error(config.error || 'Salvataggio non riuscito');
    $('#maxConcurrent').value = String(config.max_concurrent || 1);
    updateEngineStatus(config.engine);
    updateSystemStatus(config);
    refreshDiscordPresenceStatus();
    $('#saveMessage').textContent = 'Configurazione salvata ✓';
    toast('Impostazioni salvate');
  } catch (error) {
    toast(error.message);
  }
});

let configSaveQueue = Promise.resolve();
function saveConfigAuto(partial) {
  configSaveQueue = configSaveQueue.then(async () => {
    try {
      const response = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(partial),
        keepalive: true
      });
      const config = await response.json();
      if (!response.ok) throw new Error(config.error || 'Salvataggio automatico non riuscito');
      updateEngineStatus(config.engine);
      updateSystemStatus(config);
      if (Object.hasOwn(partial, 'discord_application_id')) refreshDiscordPresenceStatus();
      $('#saveMessage').textContent = 'Configurazione salvata automaticamente ✓';
    } catch (error) {
      console.error('Salvataggio automatico fallito:', error);
    }
  });
}

const configFields = [
  '#engine',
  '#wanUrl',
  '#wanRoot',
  '#wanModelType',
  '#defaultModel',
  '#maxConcurrent',
  '#outputDir',
  '#discordApplicationId'
];
for (const selector of configFields) {
  const el = $(selector);
  if (el) {
    el.addEventListener('input', () => {
      if (selector === '#discordApplicationId') return;
      const payload = {};
      if (selector === '#maxConcurrent') payload.max_concurrent = Number(el.value);
      else if (selector === '#engine') payload.engine = el.value;
      else if (selector === '#wanUrl') payload.wan2gp_url = el.value;
      else if (selector === '#wanRoot') payload.wan_root = el.value.trim();
      else if (selector === '#wanModelType') payload.wan_model_type = el.value.trim();
      else if (selector === '#defaultModel') payload.default_model = el.value;
      else if (selector === '#outputDir') payload.output_dir = el.value;
      if (Object.keys(payload).length) saveConfigAuto(payload);
    });
    el.addEventListener('change', () => {
      const payload = {};
      if (selector === '#maxConcurrent') payload.max_concurrent = Number(el.value);
      else if (selector === '#engine') payload.engine = el.value;
      else if (selector === '#wanUrl') payload.wan2gp_url = el.value;
      else if (selector === '#wanRoot') payload.wan_root = el.value.trim();
      else if (selector === '#wanModelType') payload.wan_model_type = el.value.trim();
      else if (selector === '#defaultModel') {
        payload.default_model = el.value;
        selectedModel = el.value;
        const chosen = installedModels().find((model) => model.name === el.value);
        renderGenerationModelOptions(el.value);
        if (chosen) {
          selectedModelId = chosen.id;
          payload.wan_model_type = chosen.id;
          $('#wanModelType').value = chosen.id;
          updateGenerationCapabilities();
          renderCreateModels();
          updateTechnicalDetails();
        }
      } else if (selector === '#outputDir') payload.output_dir = el.value;
      else if (selector === '#discordApplicationId')
        payload.discord_application_id = el.value.trim();
      if (Object.keys(payload).length) saveConfigAuto(payload);
    });
  }
}

$('#uiTheme')?.addEventListener('click', (e) => {
  if (!e.target.matches('button[data-value]')) return;
  const theme = e.target.dataset.value;
  document.documentElement.dataset.ui = theme;
  for (const btn of $('#uiTheme').querySelectorAll('button')) {
    const selected = btn.dataset.value === theme;
    btn.classList.toggle('active', selected);
    btn.classList.toggle('on', selected);
  }
  saveConfigAuto({ ui_theme: theme });
});

$('#checkWan').addEventListener('click', async () => {
  const message = $('#wanCheckMessage');
  message.textContent = 'Verifica WanGP con il Python di sistema…';
  try {
    const response = await fetch('/api/wan2gp/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wan_root: $('#wanRoot').value.trim() })
    });
    const result = await response.json();
    message.textContent = result.message || 'Verifica completata.';
    setWanStatus(result.ok ? 'Verificato' : 'Verifica non riuscita');
    $('#settingsPythonStatus').textContent = result.ok
      ? 'Python di sistema · verificato'
      : 'Python di sistema · PyTorch non verificato';
    if (result.ok && result.wan_root) {
      $('#wanRoot').value = result.wan_root;
      $('#engine').value = 'wan2gp';
      updateEngineStatus('wan2gp');
    }
    $('#systemWarning').querySelector('p').textContent = result.message || '';
    toast(result.message || 'Verifica completata');
  } catch (error) {
    message.textContent = error.message;
    setWanStatus('Errore di verifica');
    $('#settingsPythonStatus').textContent = 'Verifica non riuscita';
  }
});

$('#autoDetectWan')?.addEventListener('click', async () => {
  const button = $('#autoDetectWan'),
    msg = $('#wanCheckMessage');
  button.disabled = true;
  msg.textContent = 'Ricerca WanGP e verifica del Python di sistema…';
  try {
    const response = await fetch('/api/wan2gp/autodetect', { method: 'POST' });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      if (data.wan_root) $('#wanRoot').value = data.wan_root;
      updateSystemStatus({
        engine: $('#engine').value,
        wan_root: $('#wanRoot').value,
        wan_python: '',
        output_dir: $('#outputDir').value
      });
      setWanStatus('Non verificato');
      msg.textContent = [data.message, ...(Array.isArray(data.details) ? data.details : [])]
        .filter(Boolean)
        .join(' · ');
      toast(data.message || 'Rilevamento automatico fallito');
      return;
    }
    $('#wanRoot').value = data.wan_root;
    $('#engine').value = 'wan2gp';
    updateEngineStatus('wan2gp');
    updateSystemStatus({
      engine: 'wan2gp',
      wan_root: data.wan_root,
      wan_python: data.wan_python,
      output_dir: $('#outputDir').value
    });
    setWanStatus('Verificato');
    msg.textContent = data.message;
    $('#saveMessage').textContent = 'Percorso WanGP salvato automaticamente ✓';
    toast('WanGP verificata con il Python di sistema');
  } catch (error) {
    msg.textContent = error.message;
    setWanStatus('Verifica non riuscita');
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

$('#resetSettings').addEventListener('click', () => {
  if (confirm('Ripristinare le impostazioni predefinite?')) {
    $('#engine').value = 'wan2gp';
    $('#wanUrl').value = 'http://127.0.0.1:7860';
    $('#wanRoot').value = '';
    $('#wanModelType').value = '';
    detectedModels = [];
    selectedModelId = '';
    selectedModel = '';
    renderDefaultModelOptions('');
    $('#maxConcurrent').value = '1';
    $('#outputDir').value = '';
    $('#discordApplicationId').value = '';
    applyAccent('#8b5cf6');
    $('#defaultSeed').value = '-1';
    $('#seed').value = '-1';
    $('#soundEnabled').checked = true;
    $('#notificationsEnabled').checked = false;
    setPreference('blackbone-default-seed', '-1');
    setPreference('blackbone-sound', true);
    setPreference('blackbone-notifications', false);
    updateEngineStatus('wan2gp');
    updateSystemStatus({ engine: 'wan2gp', wan_root: '', wan_python: '' });
    loadCachedModels();
    $('#saveSettings').click();
  }
});
const initialConfigLoad = loadConfig();
const initialJobsLoad = loadJobs();
Promise.allSettled([initialConfigLoad, initialJobsLoad]).then(() => {
  // Segnale usato dall'intro: i dati base e la prima lista coda sono pronti.
  window.__bbAppReady = true;
  window.dispatchEvent(new Event('bb-app-ready'));
});
initialConfigLoad.then(async () => {
  const hasCache = await loadCachedModels();
  await refreshModelDownloads();
  if (!hasCache) await detectModels();
  if (selectedEngine === 'standalone') refreshStandaloneStatus();
});
checkForUpdates();
const appVersionPill = $('#appVersionPill');
if (appVersionPill) appVersionPill.textContent = 'v' + CURRENT_VERSION;
setInterval(loadJobs, 2500);

async function checkForUpdates() {
  const pill = $('#updatePill');
  const setState = (color, text, withDot = true) => {
    if (pill) {
      pill.style.display = 'inline-flex';
      pill.textContent = '';
      if (withDot) {
        const newDot = document.createElement('span');
        newDot.className = 'status-dot update-dot';
        newDot.style.background = color;
        newDot.style.boxShadow = color === '#7a7a7a' ? '0 0 8px #7a7a7a55' : `0 0 12px ${color}aa`;
        pill.appendChild(newDot);
      }
      pill.appendChild(document.createTextNode(text));
    }
  };
  setState('#7a7a7a', 'Controllo Aggiornamenti…');
  try {
    const response = await fetch('/api/updates/check', { cache: 'no-store' });
    const result = await response.json();
    if (!response.ok || !result.ok) {
      throw new Error(result.error || `Risposta del server: ${response.status}`);
    }
    if (result.current) {
      const versionPill = $('#appVersionPill');
      if (versionPill) versionPill.textContent = 'v' + result.current;
    }
    if (!result.update) {
      setState('#7a7a7a', 'Nessun aggiornamento');
      return;
    }
    if (!result.url || !result.latest) {
      throw new Error('La risposta del server non contiene i dati dell’installer.');
    }
    pendingUpdate = { version: result.latest, url: result.url };
    setState(selectedAccent || '#b45cff', 'Aggiornamento disponibile');
    const dlg = $('#updateDialog');
    if (dlg) {
      const ver = $('#updateDialogVersion');
      if (ver) ver.textContent = result.latest;
      dlg.showModal();
    }
  } catch (e) {
    console.warn('Controllo aggiornamenti non riuscito:', e);
    setState('#d97706', 'Verifica aggiornamenti non riuscita');
  }
}

const updateDialog = $('#updateDialog');
if (updateDialog) {
  updateDialog.addEventListener('close', () => {
    if (updateDialog.returnValue === 'update' && pendingUpdate) {
      const btn = updateDialog.querySelector('button[value="update"]');
      if (btn) btn.disabled = true;
      fetch('/api/updates/update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: pendingUpdate.url })
      })
        .then(async (response) => {
          const result = await response.json();
          if (!response.ok || !result.ok) {
            throw new Error(result.error || `Risposta del server: ${response.status}`);
          }
          const pill = $('#updatePill');
          if (pill) pill.textContent = 'Installer scaricato · chiusura app…';
          const launchResponse = await fetch('/api/updates/launch', { method: 'POST' });
          const launchResult = await launchResponse.json();
          if (!launchResponse.ok || !launchResult.ok) {
            throw new Error(launchResult.error || `Risposta del server: ${launchResponse.status}`);
          }
          if (pill) pill.textContent = 'Apertura installer…';
        })
        .catch((error) => {
          console.error('Avvio aggiornamento non riuscito:', error);
          const pill = $('#updatePill');
          if (pill) pill.textContent = 'Download aggiornamento non riuscito';
          if (btn) btn.disabled = false;
        });
    }
    pendingUpdate = null;
  });
}

async function refreshGpuTelemetry() {
  const pill = $('#gpuTelemetry'),
    settings = $('#settingsGpuTelemetry');
  if (!jobs.some((j) => j.status === 'running')) {
    if (pill) pill.innerHTML = '<span class="status-dot"></span> GPU · inattiva';
    if (settings) settings.textContent = 'Monitoraggio attivo durante la generazione';
    return;
  }
  try {
    const r = await fetch('/api/gpu/telemetry', { cache: 'no-store' });
    const d = await r.json();
    if (!d.ok) throw new Error(d.message || 'n/d');
    const used = (d.memory_used_mb / 1024).toFixed(1),
      total = (d.memory_total_mb / 1024).toFixed(1);
    const text = `GPU ${d.temperature_c}°C · ${d.utilization_pct}% · VRAM ${used}/${total} GB`;
    if (pill) pill.textContent = text;
    if (settings) settings.textContent = text;
  } catch (e) {
    if (pill) pill.textContent = 'GPU · nvidia-smi non disponibile';
    if (settings) settings.textContent = 'Telemetria non disponibile: serve nvidia-smi';
  }
}
setInterval(refreshGpuTelemetry, 5000);

// Model hub: real read-only discovery through WanGP's local Python API.
function estimatedModelRequirements(model) {
  const identity = `${model.id || ''} ${model.name || ''}`;
  const normalizedIdentity = identity.replace(/(\d+)_(\d+)B\b/gi, '$1.$2B');
  const sizes = [...normalizedIdentity.matchAll(/(\d+(?:\.\d+)?)\s*B\b/gi)].map((match) =>
    Number(match[1])
  );
  const parameters = sizes.length ? Math.max(...sizes) : /ltx-video/i.test(identity) ? 2 : null;
  if (parameters === null) return null;
  const recommendedVramGb = /cogvideox/i.test(identity)
    ? parameters <= 2
      ? 12
      : parameters <= 5
        ? 24
        : parameters <= 8
          ? 32
          : 48
    : /wan/i.test(identity)
      ? parameters <= 1.5
        ? 8
        : parameters <= 5
          ? 16
          : parameters <= 8
            ? 24
            : parameters <= 16
              ? 32
              : 48
      : /ltx/i.test(identity)
        ? parameters <= 2
          ? 10
          : parameters <= 5
            ? 16
            : parameters <= 8
              ? 24
              : 32
        : parameters <= 2
          ? 8
          : parameters <= 5
            ? 16
            : parameters <= 8
              ? 24
              : parameters <= 16
                ? 32
                : 48;
  const minimumVramGb = Math.max(
    /wan|cogvideox/i.test(identity) ? 8 : 6,
    Math.ceil((parameters * 0.35) / 2) * 2
  );
  const minimumRamGb = Math.max(32, Math.ceil((parameters * 2.7) / 16) * 16);
  const recommendedRamGb = Math.max(minimumRamGb, Math.ceil((parameters * 4) / 16) * 16);
  return {
    parameters,
    minimumVramGb,
    minimumRamGb,
    recommendedVramGb,
    recommendedRamGb
  };
}
function estimatedModelDownloadSize(model) {
  const exactBytes = Number(model.download_size_bytes);
  if (Number.isFinite(exactBytes) && exactBytes > 0 && model.download_size_is_estimate === false) {
    return { bytes: exactBytes, isEstimate: false };
  }
  const requirements = estimatedModelRequirements(model);
  const identity = `${model.id || ''} ${model.name || ''}`;
  const parameters =
    requirements?.parameters ??
    (/ltx/i.test(identity) ? 13 : /wan/i.test(identity) ? 14 : /cogvideox/i.test(identity) ? 5 : 8);
  return {
    bytes: (parameters * 2.15 + 1.2) * 1_000_000_000,
    isEstimate: true
  };
}
function annotateModelRecommendations(list) {
  const totalVram = Number(hardwareSpecs?.vram_total_gb);
  const totalRam = Number(hardwareSpecs?.ram_total_gb);
  const knownModels = list
    .map((model) => ({ model, estimate: estimatedModelRequirements(model) }))
    .filter((entry) => entry.estimate);
  const recommended =
    hardwareSpecs?.detected && Number.isFinite(totalRam)
      ? knownModels.filter(
          ({ estimate }) =>
            totalVram >= estimate.recommendedVramGb && totalRam >= estimate.recommendedRamGb
        )
      : [];
  const compatible =
    hardwareSpecs?.detected && Number.isFinite(totalRam)
      ? knownModels.filter(
          ({ estimate }) => totalVram >= estimate.minimumVramGb && totalRam >= estimate.minimumRamGb
        )
      : [];
  const borderline =
    hardwareSpecs?.detected && Number.isFinite(totalRam)
      ? knownModels
          .filter(
            ({ estimate }) =>
              totalVram >= estimate.minimumVramGb || totalRam >= estimate.minimumRamGb
          )
          .filter(
            ({ model }) =>
              !recommended.some((entry) => entry.model === model) &&
              !compatible.some((entry) => entry.model === model)
          )
      : [];
  const sortByModelCapacity = (left, right) =>
    right.estimate.parameters - left.estimate.parameters ||
    Number(right.model.downloads || 0) - Number(left.model.downloads || 0);
  recommended.sort(sortByModelCapacity);
  compatible.sort(sortByModelCapacity);
  borderline.sort(sortByModelCapacity);
  const bestModel = recommended[0]?.model || compatible[0]?.model || borderline[0]?.model;
  for (const { model, estimate } of knownModels) {
    model.hardwareEstimate = estimate;
    model.hardwareRecommended =
      hardwareSpecs?.detected &&
      Number.isFinite(totalRam) &&
      totalVram >= estimate.recommendedVramGb &&
      totalRam >= estimate.recommendedRamGb;
    model.hardwareCompatible =
      hardwareSpecs?.detected &&
      Number.isFinite(totalRam) &&
      totalVram >= estimate.minimumVramGb &&
      totalRam >= estimate.minimumRamGb;
    model.hardwareBorderline =
      hardwareSpecs?.detected &&
      Number.isFinite(totalRam) &&
      !model.hardwareRecommended &&
      !model.hardwareCompatible &&
      (totalVram >= estimate.minimumVramGb || totalRam >= estimate.minimumRamGb);
    model.hardwareBest = model === bestModel;
  }
  for (const model of list) {
    if (!model.hardwareEstimate) {
      model.hardwareCompatible = null;
      model.hardwareRecommended = false;
      model.hardwareBorderline = false;
      model.hardwareBest = false;
    }
  }
  return {
    bestModel,
    bestRecommended: recommended[0]?.model,
    bestCompatible: compatible[0]?.model,
    bestBorderline: borderline[0]?.model
  };
}
async function loadHardwareSpecs() {
  if (hardwareSpecs || hardwareSpecsRequest) return hardwareSpecsRequest;
  hardwareSpecsRequest = (async () => {
    try {
      const response = await fetch('/api/hardware/specs', { cache: 'no-store' });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        throw new Error(result.message || `Risposta del server: ${response.status}`);
      }
      hardwareSpecs = result;
    } catch (error) {
      console.warn('Rilevamento specifiche GPU non riuscito:', error);
      hardwareSpecs = { detected: false, failed: true };
    } finally {
      hardwareSpecsRequest = null;
    }
    if (detectedModels.length) {
      renderModelInventory(detectedModels, modelInventoryScannedAt, true);
    }
  })();
  return hardwareSpecsRequest;
}
function renderHardwareRecommendation(recommendations) {
  const box = $('#hardwareRecommendation');
  if (!box) return;
  if (!hardwareSpecs) {
    box.textContent = 'Rilevamento GPU e RAM per stimare i requisiti dei modelli…';
    return;
  }
  if (!hardwareSpecs.detected) {
    const ramNote = Number.isFinite(Number(hardwareSpecs.ram_total_gb))
      ? ` RAM di sistema rilevata: ${hardwareSpecs.ram_total_gb} GB.`
      : '';
    box.textContent = hardwareSpecs.failed
      ? `Non è stato possibile rilevare le specifiche GPU. I modelli restano visibili, ma la compatibilità non è stimabile automaticamente.${ramNote}`
      : `GPU NVIDIA non rilevata. I modelli restano visibili, ma la compatibilità GPU non è stimabile automaticamente.${ramNote}`;
    return;
  }
  const vram = Number(hardwareSpecs.vram_total_gb);
  const ram = Number(hardwareSpecs.ram_total_gb);
  const { bestModel, bestRecommended, bestCompatible, bestBorderline } = recommendations;
  if (!Number.isFinite(ram)) {
    box.innerHTML = `<b>${escapeHtml(hardwareSpecs.gpu_name)} · ${vram} GB VRAM.</b> Non è stato possibile rilevare la RAM di sistema, quindi la compatibilità dei modelli non è stimabile completamente.`;
    return;
  }
  if (!bestModel) {
    box.innerHTML = bestBorderline
      ? `<b>${escapeHtml(hardwareSpecs.gpu_name)} · ${vram} GB VRAM · ${ram} GB RAM.</b> Nessun modello rientra nella stima minima. Più vicino: <b>${escapeHtml(bestBorderline.name)}</b> (minimo stimato ${bestBorderline.hardwareEstimate.minimumVramGb} GB VRAM + ${bestBorderline.hardwareEstimate.minimumRamGb} GB RAM); potrebbe funzionare con offload e impostazioni ridotte.`
      : `<b>${escapeHtml(hardwareSpecs.gpu_name)} · ${vram} GB VRAM · ${ram} GB RAM.</b> Nessun modello con requisiti stimabili risulta compatibile. Le soglie sono indicative e offload, quantizzazione e risoluzione possono cambiare il risultato.`;
    return;
  }
  const estimate = bestModel.hardwareEstimate;
  const availability = bestModel.installed === true ? 'già installato' : 'da scaricare';
  const recommendation = bestRecommended
    ? 'Raccomandazione migliore tra i modelli rilevati'
    : bestCompatible
      ? 'Modello più grande stimato utilizzabile con offload'
      : 'Modello più vicino ai requisiti minimi stimati';
  const nextTierNote =
    recommendations.bestBorderline && recommendations.bestBorderline !== bestModel
      ? ` Modello al limite: ${escapeHtml(recommendations.bestBorderline.name)}.`
      : '';
  box.innerHTML = `<b>${escapeHtml(hardwareSpecs.gpu_name)} · ${vram} GB VRAM · ${ram} GB RAM.</b> ${recommendation}: <b>${escapeHtml(bestModel.name)}</b> (${estimate.parameters}B; ${availability}). Per questo modello: minimo stimato ${estimate.minimumVramGb} GB VRAM + ${estimate.minimumRamGb} GB RAM; consigliati ${estimate.recommendedVramGb} GB VRAM + ${estimate.recommendedRamGb} GB RAM.${nextTierNote}<br>Valori orientativi: il CPU offload può ridurre la VRAM necessaria, usando più RAM e rallentando la generazione; non sono garanzie di avvio o prestazioni.`;
}
function extractModelArray(payload) {
  if (Array.isArray(payload)) return payload;
  if (!payload || typeof payload !== 'object') return [];
  const candidates = [
    payload.models,
    payload.items,
    payload.results,
    payload.catalog?.models,
    payload.catalog?.items,
    payload.available_models,
    payload.installed_models,
    payload.checkpoints,
    payload.catalog,
    payload.data?.models,
    payload.data?.items,
    payload.data?.results,
    payload.data?.catalog?.models,
    payload.data?.catalog?.items,
    payload.data?.available_models,
    payload.data?.installed_models,
    payload.data
  ];
  for (const candidate of candidates) {
    if (Array.isArray(candidate)) return candidate;
    if (candidate && typeof candidate === 'object') {
      const entries = Object.entries(candidate);
      if (entries.length && entries.every(([, value]) => value && typeof value === 'object')) {
        return entries.map(([key, value]) => ({ ...value, id: value.id || value.model_id || value.modelId || key }));
      }
    }
  }
  return [];
}
function modelFallbackName(value) {
  const raw = String(value || '').trim();
  if (!raw) return 'Modello senza nome';
  const leaf = raw.split(/[\\/:]/).filter(Boolean).pop() || raw;
  return leaf.replace(/[-_]+/g, ' ').replace(/\s+/g, ' ').trim() || raw;
}
function normalizeModelRecord(raw) {
  if (typeof raw === 'string') raw = { id: raw, name: raw };
  if (!raw || typeof raw !== 'object') return null;
  const id = raw.id ?? raw.model_id ?? raw.modelId ?? raw.repo_id ?? raw.repository ?? raw.slug ?? raw.model_type ?? raw.model ?? raw.path ?? raw.name;
  if (id === undefined || id === null || String(id).trim() === '') return null;
  const idText = String(id).trim();
  const nameCandidates = [raw.display_name, raw.displayName, raw.model_name, raw.modelName, raw.friendly_name, raw.checkpoint_name, raw.title, raw.label, raw.name];
  const explicitName = nameCandidates.find((value) => value !== undefined && value !== null && String(value).trim());
  const nameText = explicitName ? String(explicitName).trim() : '';
  const name = nameText && nameText !== idText ? nameText : modelFallbackName(idText);
  let installedValue = raw.installed ?? raw.is_installed ?? raw.isInstalled ?? raw.local_installed ?? raw.available_locally ?? raw.is_downloaded ?? raw.downloaded ?? raw.status ?? raw.state;
  if (typeof installedValue === 'string') {
    const state = installedValue.trim().toLowerCase();
    if (['true', '1', 'yes', 'installed', 'ready', 'downloaded', 'complete', 'completed'].includes(state)) installedValue = true;
    else if (['false', '0', 'no', 'missing', 'not installed', 'not_installed', 'absent'].includes(state)) installedValue = false;
    else installedValue = null;
  } else if (typeof installedValue === 'number') {
    installedValue = installedValue > 0;
  } else if (typeof installedValue !== 'boolean') {
    installedValue = (raw.local_path || raw.install_path || raw.path) ? true : null;
  }
  const inputs = Array.isArray(raw.inputs) ? raw.inputs : (typeof raw.inputs === 'string' && raw.inputs ? [raw.inputs] : []);
  return {
    ...raw,
    id: idText,
    name: String(name),
    displayName: String(name),
    installed: installedValue,
    catalogued: raw.catalogued !== false && raw.catalogued !== 'false',
    inputs
  };
}
function normalizeModelList(payload) {
  return extractModelArray(payload).map(normalizeModelRecord).filter(Boolean);
}
function normalizeModelDownloads(payload) {
  const list = Array.isArray(payload)
    ? payload
    : Array.isArray(payload?.downloads)
      ? payload.downloads
      : Array.isArray(payload?.items)
        ? payload.items
        : Array.isArray(payload?.data?.downloads)
          ? payload.data.downloads
          : Array.isArray(payload?.data)
            ? payload.data
            : [];
  return list.filter((item) => item && typeof item === 'object').map((item) => ({
    ...item,
    id: String(item.id ?? item.download_id ?? item.task_id ?? item.model_id ?? ''),
    model_type: String(item.model_type ?? item.model_id ?? item.model ?? item.repo_id ?? ''),
    status: String(item.status ?? item.state ?? 'queued').toLowerCase(),
    progress: Number(item.progress ?? item.percent ?? item.percentage ?? 0)
  }));
}
function modelDownloadFor(modelId) {
  return modelDownloads.find((item) =>
    [item.model_type, item.model_id, item.model, item.repo_id].some((value) => String(value || '') === String(modelId)) &&
    ['queued', 'pending', 'running', 'downloading'].includes(String(item.status).toLowerCase())
  );
}
function modelCard(m) {
  const download = modelDownloadFor(m.id);
  const failedDownload = modelDownloads.find((item) =>
    [item.model_type, item.model_id, item.model, item.repo_id].some((value) => String(value || '') === String(m.id)) &&
    ['error', 'failed'].includes(String(item.status).toLowerCase())
  );
  const size = estimatedModelDownloadSize(m);
  const sizeText = `${size.isEstimate ? 'Stima download' : 'Download'} · ${size.isEstimate ? '~' : ''}${(Number(size.bytes || 0) / 1_000_000_000).toFixed(1)} GB`;
  const statusTag = m.installed === true
    ? '<span class="gm-tag">Installato</span>'
    : download
      ? '<span class="gm-tag">Installazione</span>'
      : '<span class="gm-tag">Disponibile</span>';
  let action = '';
  if (m.installed === true) {
    action = `<button type="button" class="btn primary sm" data-use-model="${escapeHtml(m.id)}" data-model-name="${escapeHtml(m.name)}">Usa in Genera video</button>`;
  } else if (download) {
    const progress = Math.max(0, Math.min(100, Number(download.progress) || 0));
    const progressText = Math.round(progress);
    action = `<div class="model-install-progress"><div class="model-install-progress-head"><span>${escapeHtml(download.message || (download.status === 'queued' ? 'In attesa…' : 'Installazione in corso…'))}</span><b>${progressText}%</b></div><div class="model-install-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progressText}"><span style="width:${progress}%"></span></div><button type="button" class="btn sm danger" style="margin-top:9px" data-cancel-download="${escapeHtml(download.id)}">Annulla installazione</button></div>`;
  } else if (m.catalogued !== false) {
    action = `${failedDownload ? `<p class="model-install-error">${escapeHtml(failedDownload.message || 'Installazione non riuscita. Puoi riprovare.')}</p>` : ''}<button type="button" class="btn grad sm" data-download-model="${escapeHtml(m.id)}">${failedDownload ? 'Riprova installazione' : 'Installa modello'}</button>`;
  } else {
    action = '<button type="button" class="btn sm" disabled>Installazione non disponibile</button>';
  }
  const family = m.family || m.pipeline || 'Video';
  const inputs = (Array.isArray(m.inputs) ? m.inputs : []).slice(0, 3);
  const meta = [family, ...inputs].filter(Boolean).map((value) => `<span>${escapeHtml(value)}</span>`).join('');
  const fitDetail = m.hardwareEstimate
    ? `${m.hardwareEstimate.parameters}B · min ${m.hardwareEstimate.minimumVramGb} GB VRAM / ${m.hardwareEstimate.minimumRamGb} GB RAM`
    : 'Requisiti hardware non stimati';
  return `<article class="generation-model-card catalog-model-card">
    <div class="gm-topline">${statusTag}</div>
    <div class="catalog-model-main"><div class="gm-name">${escapeHtml(m.name)}</div>
      <div class="gm-id-wrap"><span class="gm-id-label">ID modello</span><span class="gm-id">${escapeHtml(m.id)}</span></div>
      <div class="catalog-model-meta">${meta}</div>
      <div class="catalog-model-fit">${escapeHtml(fitDetail)}</div>
    </div>
    <div class="catalog-model-foot"><div class="catalog-model-size">${escapeHtml(sizeText)}</div>${action}</div>
  </article>`;
}
function renderCreateModels() {
  const box = $('#createModelChoices');
  if (!box) return;
  const usable = installedModels();
  const count = $('#installedModelCount');
  if (count) count.textContent = `${usable.length} ${usable.length === 1 ? 'modello' : 'modelli'}`;
  if (!usable.length) {
    box.innerHTML = '<div class="generation-model-empty installed-model-empty"><b>Nessun modello installato rilevato</b><br>Premi “Rileva modelli” nella sezione Modelli per aggiornare il catalogo.</div>';
    return;
  }
  box.innerHTML = usable.map((model) => {
    const isSelected = model.id === selectedModelId;
    const displayName = String(model.displayName || model.name || modelFallbackName(model.id)).trim() || modelFallbackName(model.id);
    return `<button type="button" class="generation-model-card${isSelected ? ' selected' : ''}" data-create-model="${escapeHtml(model.id)}" data-model-name="${escapeHtml(displayName)}" aria-label="Seleziona ${escapeHtml(displayName)}" title="${escapeHtml(displayName)}" aria-pressed="${isSelected}">
      <span class="gm-topline"><span class="gm-tag">Installato</span><span class="gm-check" aria-hidden="true">✓</span></span>
      <span class="gm-name">${escapeHtml(displayName)}</span>
      <span class="gm-id-wrap"><span class="gm-id-label">ID modello</span><span class="gm-id">${escapeHtml(model.id)}</span></span>
    </button>`;
  }).join('');
  box.querySelectorAll('[data-create-model]').forEach((button) => {
    button.addEventListener('click', () => {
      selectCreateModel(button.dataset.createModel, button.dataset.modelName);
      saveConfigAuto({ wan_model_type: selectedModelId, default_model: selectedModel });
      toast('Modello selezionato: ' + selectedModel);
      showView('create');
    });
  });
}
function renderModelInventory(models, scannedAt, cached = false) {
  const box = $('#installedModels');
  const msg = $('#modelDetectMessage');
  const list = normalizeModelList(models);
  if (!hardwareSpecs && !hardwareSpecsRequest) loadHardwareSpecs();
  detectedModels = list;
  renderDefaultModelOptions();
  modelInventoryScannedAt = scannedAt || '';
  const recommendations = annotateModelRecommendations(list);
  renderHardwareRecommendation(recommendations);
  const installedCount = list.filter((model) => model.installed === true).length;
  const missingCount = list.filter((model) => model.installed !== true).length;
  $('#settingsModelCount').textContent = list.length
    ? `${installedCount} installati / ${list.length} modelli`
    : 'Nessun modello trovato';
  const query = ($('#modelSearch')?.value || '').trim().toLocaleLowerCase();
  const hardwareFiltersAvailable = Boolean(hardwareSpecs?.detected && Number.isFinite(Number(hardwareSpecs.ram_total_gb)));
  const filtered = list.filter((model) => {
    const matchesFilter =
      modelFilter === 'all' ||
      (modelFilter === 'installed' && model.installed === true) ||
      (modelFilter === 'not-installed' && model.installed !== true) ||
      (modelFilter === 'recommended' && model.hardwareRecommended === true) ||
      (modelFilter === 'compatible' && model.hardwareCompatible === true && model.hardwareRecommended !== true) ||
      (modelFilter === 'borderline' && model.hardwareBorderline === true);
    const haystack = `${model.name || ''} ${model.id || ''} ${model.family || ''} ${(model.inputs || []).join(' ')}`.toLocaleLowerCase();
    return matchesFilter && (!query || haystack.includes(query));
  });
  if (hardwareSpecs?.detected) {
    const priority = (model) => model.hardwareRecommended ? 0 : model.hardwareCompatible ? 1 : model.hardwareBorderline ? 2 : model.hardwareEstimate ? 3 : 4;
    filtered.sort((left, right) => {
      const difference = priority(left) - priority(right);
      if (difference) return difference;
      if (priority(left) <= 2) return Number(right.hardwareEstimate?.parameters || 0) - Number(left.hardwareEstimate?.parameters || 0) || Number(right.downloads || 0) - Number(left.downloads || 0);
      return 0;
    });
  }
  const setCount = (id, value) => { const element = $('#' + id); if (element) element.textContent = String(value); };
  setCount('modelFilterAllCount', list.length);
  setCount('modelFilterInstalledCount', installedCount);
  setCount('modelFilterNotInstalledCount', missingCount);
  setCount('modelFilterRecommendedCount', list.filter((model) => model.hardwareRecommended === true).length);
  setCount('modelFilterCompatibleCount', list.filter((model) => model.hardwareCompatible === true && model.hardwareRecommended !== true).length);
  setCount('modelFilterBorderlineCount', list.filter((model) => model.hardwareBorderline === true).length);
  $$('.model-filter').forEach((button) => {
    const hardwareFilter = ['recommended', 'compatible', 'borderline'].includes(button.dataset.modelFilter);
    button.disabled = hardwareFilter && !hardwareFiltersAvailable;
    button.classList.toggle('active', button.dataset.modelFilter === modelFilter);
  });
  if (box) {
    box.innerHTML = !list.length
      ? '<div class="generation-model-empty" style="grid-column:1/-1"><b>Nessun modello nel catalogo</b><br>Premi “Rileva modelli” per cercare i modelli disponibili nel motore selezionato.</div>'
      : filtered.length
        ? filtered.map(modelCard).join('')
        : `<div class="generation-model-empty" style="grid-column:1/-1"><b>${query ? 'Nessun modello corrispondente' : 'Nessun modello in questo filtro'}</b><br>${query ? 'Prova un altro nome o ID.' : 'Prova un altro filtro.'}</div>`;
  }
  const summary = `${list.length} modelli nel catalogo · ${installedCount} installati · ${missingCount} da installare.`;
  if (msg) msg.textContent = cached
    ? `Catalogo ${selectedEngine === 'standalone' ? 'Standalone' : 'WanGP'} salvato${scannedAt ? ' · aggiornato il ' + new Date(scannedAt).toLocaleString('it-IT') : ''}: ${summary}`
    : `Catalogo ${selectedEngine === 'standalone' ? 'Hugging Face / Diffusers' : 'WanGP'}: ${summary}`;
  renderCreateModels();
  updateGenerationCapabilities();
  if (!box) return;
  box.querySelectorAll('[data-use-model]').forEach((button) => button.addEventListener('click', () => {
    selectCreateModel(button.dataset.useModel, button.dataset.modelName);
    saveConfigAuto({ wan_model_type: selectedModelId, default_model: selectedModel });
    toast('Modello selezionato: ' + selectedModel);
    showView('create');
  }));
  box.querySelectorAll('[data-download-model]').forEach((button) => button.addEventListener('click', () => startModelDownload(button.dataset.downloadModel, button)));
  box.querySelectorAll('[data-cancel-download]').forEach((button) => button.addEventListener('click', () => cancelModelDownload(button.dataset.cancelDownload, button)));
}
function modelCatalogPath() {
  return selectedEngine === 'standalone' ? '/api/standalone/models' : '/api/wan2gp/models';
}
function modelCachePath() {
  return `${modelCatalogPath()}/cache`;
}
function modelDownloadsPath() {
  return selectedEngine === 'standalone'
    ? '/api/standalone/model-downloads'
    : '/api/wan2gp/model-downloads';
}
async function loadCachedModels() {
  try {
    const response = await fetch(modelCachePath(), { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok || data?.ok === false || data?.success === false)
      throw new Error(data?.message || 'Impossibile caricare il catalogo modelli salvato.');
    const models = normalizeModelList(data);
    const available = data?.available !== false && models.length > 0;
    if (available) renderModelInventory(models, data.scanned_at || data.updated_at || '', true);
    return available;
  } catch (error) {
    const message = $('#modelDetectMessage');
    if (message) message.textContent = `Catalogo salvato non disponibile: ${error.message}`;
    console.warn('Impossibile caricare il catalogo modelli salvato:', error);
    return false;
  }
}
async function refreshModelDownloads() {
  try {
    const response = await fetch(modelDownloadsPath(), { cache: 'no-store' });
    const payload = await response.json();
    if (!response.ok || payload?.ok === false || payload?.success === false)
      throw new Error(payload?.message || 'Impossibile leggere lo stato dei download.');
    const data = normalizeModelDownloads(payload);
    const previous = new Map(modelDownloads.map((item) => [item.id, item.status]));
    modelDownloads = data;
    const justCompleted = data.some((item) =>
      ['completed', 'complete', 'done'].includes(item.status) &&
      !['completed', 'complete', 'done'].includes(previous.get(item.id))
    );
    if (detectedModels.length) renderModelInventory(detectedModels, modelInventoryScannedAt, true);
    if (justCompleted) await loadCachedModels();
    const hasActive = data.some((item) => ['queued', 'pending', 'running', 'downloading'].includes(item.status));
    if (hasActive && !modelDownloadPoll) modelDownloadPoll = setInterval(refreshModelDownloads, 1000);
    if (!hasActive && modelDownloadPoll) {
      clearInterval(modelDownloadPoll);
      modelDownloadPoll = null;
    }
  } catch (error) {
    console.warn('Impossibile aggiornare i download dei modelli:', error);
  }
}
async function startModelDownload(modelType, button) {
  if (button) button.disabled = true;
  try {
    const response = selectedEngine === 'standalone'
      ? await fetch('/api/standalone/models/download', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ model_id: modelType })
        })
      : await fetch(`/api/wan2gp/models/${encodeURIComponent(modelType)}/download`, { method: 'POST' });
    const payload = await response.json();
    if (!response.ok || payload?.ok === false || payload?.success === false)
      throw new Error(payload?.message || 'Impossibile avviare il download.');
    const rawDownload = payload.download || payload.data?.download || payload;
    const [download] = normalizeModelDownloads([rawDownload]);
    if (!download || !download.id) throw new Error('Il server non ha restituito un ID di installazione valido.');
    const existingIndex = modelDownloads.findIndex((item) => item.id === download.id);
    if (existingIndex >= 0) modelDownloads[existingIndex] = { ...modelDownloads[existingIndex], ...download };
    else modelDownloads.unshift(download);
    renderModelInventory(detectedModels, modelInventoryScannedAt, true);
    toast(selectedEngine === 'standalone'
      ? 'Installazione avviata. I file verranno salvati nella cartella modelli locale.'
      : 'Installazione avviata. I file saranno salvati nella cartella checkpoints di WanGP.');
    if (!modelDownloadPoll) modelDownloadPoll = setInterval(refreshModelDownloads, 1000);
    await refreshModelDownloads();
  } catch (error) {
    toast(error.message);
    if (button) button.disabled = false;
  }
}
async function cancelModelDownload(downloadId, button) {
  button.disabled = true;
  try {
    const response = await fetch(
      `${selectedEngine === 'standalone' ? '/api/standalone/model-downloads' : '/api/wan2gp/model-downloads'}/${encodeURIComponent(downloadId)}/cancel`,
      { method: 'POST' }
    );
    const data = await response.json();
    if (!response.ok || !data.ok)
      throw new Error(data.message || 'Impossibile annullare il download.');
    toast(
      selectedEngine === 'standalone'
        ? 'Download annullato. I file parziali non sono considerati installati; puoi riprendere il download.'
        : 'Richiesta di annullamento inviata.'
    );
    await refreshModelDownloads();
    if (selectedEngine === 'standalone') await loadCachedModels();
  } catch (error) {
    toast(error.message);
    button.disabled = false;
  }
}
async function detectModels() {
  const box = $('#installedModels');
  const msg = $('#modelDetectMessage');
  const btn = $('#detectModels');
  if (!box || !msg || !btn) return false;
  btn.disabled = true;
  box.innerHTML = '<div class="generation-model-empty" style="grid-column:1/-1">Ricerca dei modelli disponibili…</div>';
  msg.textContent = selectedEngine === 'standalone'
    ? 'Ricerca dei modelli video compatibili con Diffusers…'
    : 'Verifica WanGP e rilevamento dei modelli installati…';
  try {
    let response;
    let result;
    if (selectedEngine === 'standalone') {
      const search = ($('#modelSearch')?.value || '').trim();
      const url = search
        ? `/api/standalone/models?search=${encodeURIComponent(search)}`
        : '/api/standalone/models';
      response = await fetch(url, { cache: 'no-store' });
      result = await response.json();
      if (!response.ok || result?.ok === false || result?.success === false)
        throw new Error(result?.message || 'Ricerca modelli online non riuscita.');
      const models = normalizeModelList(result);
      renderModelInventory(models, result.scanned_at || result.updated_at || '');
      if (!models.length) msg.textContent = 'Ricerca completata, ma il catalogo non ha restituito modelli. Controlla che il runtime Standalone sia configurato e riprova.';
      return models.length > 0;
    }

    setWanStatus('Verifica in corso');
    $('#settingsPythonStatus').textContent = 'Verifica in corso';
    let root = ($('#wanRoot').value || '').trim();
    if (!root) {
      response = await fetch('/api/wan2gp/autodetect', { method: 'POST' });
      result = await response.json();
      if (!response.ok || result?.ok === false || result?.success === false)
        throw new Error(result?.message || 'Rilevamento automatico di WanGP fallito.');
      root = result.wan_root || result.root || result.path || '';
      if (!root) throw new Error('WanGP è stato individuato senza un percorso valido. Controlla le impostazioni del motore.');
      $('#wanRoot').value = root;
    }
    response = await fetch('/api/wan2gp/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wan_root: root })
    });
    result = await response.json();
    if (!response.ok || result?.ok === false || result?.success === false)
      throw new Error(result?.message || 'Verifica installazione WanGP fallita.');
    const verifiedRoot = result.wan_root || result.root || root;
    $('#wanRoot').value = verifiedRoot;
    $('#engine').value = 'wan2gp';
    updateEngineStatus('wan2gp');
    setWanStatus('Verificato');
    $('#settingsPythonStatus').textContent = 'WanGP · verificato';
    updateSystemStatus({ engine: 'wan2gp', wan_root: verifiedRoot, wan_python: '', output_dir: $('#outputDir').value }, true);
    msg.textContent = 'Installazione verificata. Lettura catalogo WanGP…';
    response = await fetch('/api/wan2gp/models', { cache: 'no-store' });
    result = await response.json();
    if (!response.ok || result?.ok === false || result?.success === false)
      throw new Error(result?.message || 'Rilevamento modelli WanGP fallito.');
    const models = normalizeModelList(result);
    renderModelInventory(models, result.scanned_at || result.updated_at || '');
    if (!models.length) msg.textContent = 'WanGP è stato verificato, ma non ha restituito modelli. Verifica la cartella WanGP e la configurazione dei checkpoint.';
    return models.length > 0;
  } catch (error) {
    if (selectedEngine === 'wan2gp') {
      setWanStatus('Non verificato');
      $('#settingsPythonStatus').textContent = 'Non verificato';
    }
    msg.textContent = error.message;
    box.innerHTML = `<div class="generation-model-empty" style="grid-column:1/-1"><b>Rilevamento non riuscito</b><br>${escapeHtml(error.message)}<br>Controlla il motore selezionato e riprova.</div>`;
    console.warn('Rilevamento modelli non riuscito:', error);
    return false;
  } finally {
    btn.disabled = false;
  }
}
$('#detectModels')?.addEventListener('click', detectModels);
$$('.model-filter').forEach((button) =>
  button.addEventListener('click', () => {
    modelFilter = button.dataset.modelFilter;
    renderModelInventory(detectedModels, modelInventoryScannedAt, true);
  })
);
$('#modelSearch').addEventListener('input', () =>
  renderModelInventory(detectedModels, modelInventoryScannedAt, true)
);
const modelNotice = $('#modelNotice');
if (localStorage.getItem('blackbone-model-notice-dismissed') === 'true') modelNotice.hidden = true;
$('#closeModelNotice').addEventListener('click', () => {
  modelNotice.hidden = true;
  localStorage.setItem('blackbone-model-notice-dismissed', 'true');
});
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey && e.key === 'Enter') {
    $('#generateBtn').click();
    return;
  }
  if (e.altKey && ['1', '2', '3', '4'].includes(e.key)) {
    e.preventDefault();
    showView(['create', 'queue', 'models', 'settings'][Number(e.key) - 1]);
  }
});

let _lastConfigMtime = null;
let _lastUserInteraction = Date.now();
document.addEventListener('click', () => {
  _lastUserInteraction = Date.now();
});
document.addEventListener('input', () => {
  _lastUserInteraction = Date.now();
});
async function pollConfigVersion() {
  try {
    const active = document.activeElement;
    const editing = active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName);
    if (editing) return;
    if (Date.now() - _lastUserInteraction < 4000) return;
    const r = await fetch('/api/config/version');
    const d = await r.json();
    if (_lastConfigMtime !== null && d.mtime !== _lastConfigMtime) loadConfig();
    _lastConfigMtime = d.mtime;
  } catch (e) {}
}
setInterval(pollConfigVersion, 2000);
pollConfigVersion();

let _lastAgentState = null;
async function pollAgentState() {
  try {
    const active = document.activeElement;
    const editing = active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName);
    if (editing) return;
    if (Date.now() - _lastUserInteraction < 2000) return;
    const r = await fetch('/agent/state');
    if (!r.ok) return;
    const s = await r.json();
    const key = JSON.stringify(s);
    if (key === JSON.stringify(_lastAgentState)) return;
    const previousState = _lastAgentState;
    _lastAgentState = s;
    if (
      s.prompt !== undefined &&
      (!previousState || s.prompt !== previousState.prompt) &&
      document.activeElement?.id !== 'prompt'
    ) {
      $('#prompt').value = s.prompt || '';
    }
    if (
      s.negative_prompt !== undefined &&
      (!previousState || s.negative_prompt !== previousState.negative_prompt) &&
      document.activeElement?.id !== 'negative'
    ) {
      $('#negative').value = s.negative_prompt || '';
    }
    // mode
    if (s.mode && s.mode !== selectedMode) {
      selectedMode = s.mode;
      $$('.mode-card').forEach((c) =>
        c.classList.toggle('selected', c.dataset.mode === selectedMode)
      );
      try {
        updateUploadForMode();
      } catch (e) {}
    }
    // resolution
    if (s.resolution && $('#resolution').querySelector(`option[value="${s.resolution}"]`)) {
      $('#resolution').value = s.resolution;
      try {
        updateGenerationCapabilities();
      } catch (e) {}
    }
    // fps
    if (s.fps) {
      const btn = [...$$('#fps button')].find((b) => Number(b.dataset.value) === Number(s.fps));
      if (btn) {
        selectedFps = Number(s.fps);
        $$('#fps button').forEach((x) => x.classList.toggle('on', x === btn));
        try {
          updateDurationLimit();
        } catch (e) {}
      }
    }
    // duration
    if (s.duration !== undefined && s.duration !== null) {
      const sl = $('#duration');
      if (sl) {
        sl.value = s.duration;
        $('#durationVal').textContent = Number(s.duration).toFixed(1) + ' secondi';
      }
    }
    // steps
    if (s.steps !== undefined && s.steps !== null) {
      const sl = $('#steps');
      if (sl) {
        sl.value = s.steps;
        $('#stepsVal').textContent = s.steps;
      }
    }
    // guidance
    if (s.guidance !== undefined && s.guidance !== null) {
      const sl = $('#guidance');
      if (sl) {
        sl.value = s.guidance;
        $('#guidanceVal').textContent = Number(s.guidance).toFixed(1);
      }
    }
    // seed
    if (s.seed !== undefined && s.seed !== null) {
      $('#seed').value = s.seed;
    }
    // engine
    if (s.engine && s.engine !== selectedEngine) {
      selectedEngine = s.engine;
      $('#engine').value = s.engine;
      try {
        updateEngineStatus(s.engine);
      } catch (e) {}
    }
    // model
    if (s.wan_model_type && s.wan_model_type !== selectedModelId) {
      const model = detectedModels.find((m) => m.id === s.wan_model_type && m.installed === true);
      if (model) {
        selectCreateModel(model.id, model.name);
      } else {
        selectedModelId = s.wan_model_type;
        selectedModel = s.default_model || s.wan_model_type;
        $('#wanModelType').value = selectedModelId;
        renderDefaultModelOptions(selectedModel);
        try {
          updateGenerationCapabilities();
          updateTechnicalDetails();
        } catch (e) {}
      }
    }
    // quality
    if (s.quality && s.quality !== selectedQuality) {
      const preset = Object.entries(QUALITY_PRESETS).find(([name]) => name === s.quality);
      if (preset) {
        applyQualityPreset(preset[0]);
      } else {
        selectedQuality = s.quality;
        $$('#quality button').forEach((x) =>
          x.classList.toggle('on', x.dataset.value === selectedQuality)
        );
      }
    }
    try {
      updateTechnicalDetails();
    } catch (e) {}
  } catch (e) {}
}
$('#addBtn').addEventListener('click', () => {
  $('#generateBtn').click();
});
$('#resetParams').addEventListener('click', () => {
  $('#prompt').value = '';
  $('#negative').value = '';
  $('#promptCount').textContent = '0 caratteri';
  updateTechnicalDetails();
  if ($('#soundEnabled').checked) playInterfaceSound('switch');
});
setInterval(pollAgentState, 2000);
