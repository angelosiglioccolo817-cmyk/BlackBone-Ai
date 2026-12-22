/* Blackbone - voci aggiuntive + render neurale con errori veri.
   Caricato da index.html (script aggiunto da python/patch_ui.py). Non tocca il resto dell'app. */
(function () {
  'use strict';
  try {
    if (typeof banks === 'undefined' || typeof S === 'undefined') return;

    /* ---------- voci ----------
       Sono PRESET di timbro (formanti, brillantezza, fiato) ispirati a personaggi noti.
       NON sono le voicebank originali Vocaloid: quelle sono proprietarie (Crypton/Yamaha),
       cifrate e funzionano solo nel loro motore. nf = spostamento formanti per il render neurale. */
    const VOICES = [
      { id: 'miku',   name: 'Miku (stile)',   shift: 1.00, nf: 1.20, type: 'Chiara', p: { gender: 52, bright: 88, open: 56, breath: 6 },  sub: 'Acuta, sottile, brillante · preset ispirato' },
      { id: 'rin',    name: 'Rin (stile)',    shift: 1.04, nf: 1.14, type: 'Chiara', p: { gender: 60, bright: 82, open: 62, breath: 8 },  sub: 'Giovane, squillante · preset ispirato' },
      { id: 'len',    name: 'Len (stile)',    shift: 1.06, nf: 1.08, type: 'Power',  p: { gender: 40, bright: 76, open: 58, breath: 6 },  sub: 'Ragazzo, chiara · preset ispirato' },
      { id: 'luka',   name: 'Luka (stile)',   shift: 0.97, nf: 1.02, type: 'Soft',   p: { gender: 42, bright: 48, open: 50, breath: 26 }, sub: 'Matura, morbida · preset ispirato' },
      { id: 'gumi',   name: 'Gumi (stile)',   shift: 1.02, nf: 1.08, type: 'Power',  p: { gender: 46, bright: 70, open: 54, breath: 10 }, sub: 'Media, naturale · preset ispirato' },
      { id: 'meiko',  name: 'Meiko (stile)',  shift: 0.93, nf: 0.96, type: 'Power',  p: { gender: 30, bright: 56, open: 52, breath: 12 }, sub: 'Contralto, calda · preset ispirato' },
      { id: 'kaito',  name: 'Kaito (stile)',  shift: 0.88, nf: 0.88, type: 'Power',  p: { gender: 20, bright: 62, open: 50, breath: 8 },  sub: 'Tenore maschile · preset ispirato' },
      { id: 'basso',  name: 'Basso',          shift: 0.74, nf: 0.80, type: 'Power',  p: { gender: 8,  bright: 40, open: 46, breath: 8 },  sub: 'Voce molto grave' },
      { id: 'bimba',  name: 'Voce bimba',     shift: 1.18, nf: 1.30, type: 'Chiara', p: { gender: 80, bright: 78, open: 64, breath: 10 }, sub: 'Molto acuta e leggera' },
      { id: 'sussurro', name: 'Sussurro',     shift: 1.00, nf: 1.00, type: 'Whisper', p: { gender: 35, bright: 55, open: 50, breath: 40 }, sub: 'Solo fiato' }
    ];

    VOICES.forEach(v => {
      if (!banks.find(b => b.id === v.id)) {
        banks.push({ id: v.id, name: v.name, engine: 'formant', shift: v.shift, nf: v.nf, preset: { type: v.type, p: v.p }, sub: v.sub });
      }
    });

    // Aria / Marco: fattore formanti per il neurale
    banks.forEach(b => { if (b.id === 'aria' && b.nf == null) b.nf = 1.0; if (b.id === 'marco' && b.nf == null) b.nf = 0.88; });

    // Applica il preset quando scegli la voce
    if (typeof useBank === 'function') {
      const _useBank = useBank;
      useBank = function (id) {
        const b = banks.find(x => x.id === id);
        if (b && b.preset) {
          S.type = b.preset.type;
          Object.keys(b.preset.p).forEach(k => { S.params[k] = b.preset.p[k]; });
        }
        _useBank(id);
      };
    }
    if (typeof renderBankSel === 'function') renderBankSel();
    if (typeof renderBanks === 'function') renderBanks();

    /* ---------- render neurale ---------- */
    const $q = s => document.querySelector(s);
    const say = m => { try { toast(m); } catch (e) { console.log(m); } };

    function showNeuralError(text, logPath) {
      const m = $q('#modal'), box = $q('#mbox');
      const esc2 = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      if (!m || !box) { alert('Render neurale fallito:\n' + text); return; }
      box.innerHTML = '<h2>Render neurale non riuscito</h2>' +
        '<div class="hint">Questo è l\'errore <b>vero</b> del motore (non un messaggio generico):</div>' +
        '<pre id="nerr" style="white-space:pre-wrap;font-size:11px;max-height:42vh;overflow:auto;background:var(--panel2);padding:12px;border-radius:12px;margin-top:8px">' + esc2(text) + '</pre>' +
        (logPath ? '<div class="hint">Log completo: <code>' + esc2(logPath) + '</code></div>' : '') +
        '<div class="hint">Mentre il neurale non va, la voce in tempo reale (formanti) continua a funzionare normalmente.</div>' +
        '<div class="mrow"><button class="small" id="nCopy" type="button">Copia errore</button><button class="small pri" id="nOk" type="button">OK</button></div>';
      m.hidden = false;
      $q('#nOk').onclick = () => { m.hidden = true; };
      $q('#nCopy').onclick = () => {
        try { navigator.clipboard.writeText(text + (logPath ? '\nLOG: ' + logPath : '')); say('Errore copiato.'); } catch (e) { say('Copia non riuscita.'); }
      };
    }
    window.showNeuralDiag = showNeuralError;
    try { showNeuralDiag = function (res) { showNeuralError((res && (res.error || res.message || (res.reasons || []).join('\n'))) || 'errore sconosciuto', res && res.log); }; } catch (e) {}

    function buildNeuralScore(bank) {
      const readNumber = (id, fallback) => {
        const el = $q('#' + id);
        const value = el ? Number(el.value) : NaN;
        return Number.isFinite(value) ? value : fallback;
      };
      const vibratoControl = $q('#vibAuto');
      const vibratoEnabled = !vibratoControl || vibratoControl.checked;
      return {
        bpm: S.bpm,
        transpose: readNumber('transpose', 0),
        port: readNumber('port', 90),
        steps: readNumber('steps', 64),
        octave: !$q('#neuralOct') || $q('#neuralOct').checked ? 'auto' : 'off',
        vibrato: vibratoEnabled,
        shift: typeof laneAt === 'function' ? laneAt('Tone shift', 0) : 0,
        lang: $q('#g2pLang') ? $q('#g2pLang').value : 'en',
        g2pLang: $q('#g2pLang') ? $q('#g2pLang').value : 'en',
        expr: $q('#neuralExpr') ? $q('#neuralExpr').value : 'light',
        harmony: S.harmony || 0,
        voice: {
          id: bank ? bank.id : 'aria',
          ds: bank && bank.engine === 'ds' && bank.ds ? bank.ds.name : '',
          formant: bank && bank.nf ? bank.nf : 1.0
        },
        notes: S.notes.slice().sort((a, b) => a.start - b.start).map(n => ({
          start: n.start,
          len: n.len,
          midi: n.midi,
          lyric: n.sungLyric || n.lyric || 'la',
          fullWord: n.fullWord || n.lyric || 'la',
          vel: n.vel127 != null ? Math.max(0, Math.min(1, Number(n.vel127) / 127)) : (n.dyn != null ? Math.max(0, Math.min(1, Number(n.dyn))) : 1),
          ph: Array.isArray(n.ph) && n.ph.length ? n.ph : null,
          f0: Array.isArray(n.f0) ? n.f0 : null,
          vd: vibratoEnabled ? (n.vd != null ? n.vd : laneAt('Vibrato', n.start)) : 0,
          vr: n.vr != null ? n.vr : 5.6,
          vdl: n.vdl != null ? n.vdl : 0.28,
          vt: n.vt || 'sin',
          bend: n.bend != null ? n.bend : 0,
          port: n.port != null ? n.port : null,
          gate: n.gate != null ? n.gate : 1,
          style: n.style || null,
          bre: n.bre != null ? n.bre : null,
          bri: n.bri != null ? n.bri : null,
          cv: n.cv != null ? n.cv : null,
          gen: n.gen != null ? n.gen : null,
          dyn: Array.isArray(n.dynCurve) ? n.dynCurve : null,
          dynCurve: Array.isArray(n.dynCurve) ? n.dynCurve : null,
          breCurve: Array.isArray(n.breCurve) ? n.breCurve : null,
          briCurve: Array.isArray(n.briCurve) ? n.briCurve : null,
          cle: n.cle != null ? n.cle : null,
          ope: n.ope != null ? n.ope : null
        }))
      };
    }

    async function renderNeuralV2() {
      if (typeof api === 'undefined' || !api || !api.neuralSing) { say('Render neurale disponibile nell\'app desktop.'); return; }
      if (!S.notes.length) { say('Aggiungi delle note prima del render.'); return; }
      const _laN = S.notes.filter(n => !n.lyric || n.lyric === 'la').length;
      if (_laN > S.notes.length * 0.5 && (lastImportPath || (S.song && S.song.buf))) {
        say('Testo incompleto: rilevo il testo dall’audio…');
        try { await detectLyricsNow(); } catch (e) { console.warn('detectLyricsNow', e); }
      }
      const bank = (typeof curBank === 'function') ? curBank() : null;
      const score = buildNeuralScore(bank);
      const btn = $q('#neuralRender');
      if (btn) btn.disabled = true;
      const _t0 = Date.now(); let _lastMsg = 'Render neurale avviato…';
      const _spin = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']; let _si = 0;
      const _renderTick = setInterval(() => { const t = $q('#toast'); if (!t) return; const secs = Math.round((Date.now() - _t0) / 1000); t.textContent = _spin[_si++ % _spin.length] + ' ' + _lastMsg + ' (' + secs + 's)'; t.hidden = false; }, 200);
      say(_lastMsg);
      const unsub = api.onNeuralProgress ? api.onNeuralProgress(msg => {
        if (msg && msg.message && msg.status !== 'env' && msg.message.length < 200) _lastMsg = msg.message;
      }) : () => {};
      try {
        const res = await api.neuralSing({ score, allowFallback: false });
        unsub();
        if (!res || !res.ok) { showNeuralError((res && res.error) || 'errore sconosciuto', res && res.log); return; }
        const fileRes = await api.readFile(res.wav);
        if (!fileRes.ok) { say('WAV non leggibile'); return; }
        const ab = await new Blob([fileRes.data], { type: 'audio/wav' }).arrayBuffer();
        S.neuralBuffer = await ensureCtx().decodeAudioData(ab.slice(0));
        // guardia: se il buffer è muto, segnala invece di suonare rumore
        try { const _d = S.neuralBuffer.getChannelData(0); let _pk = 0; for (let i = 0; i < _d.length; i += 50) { const v = Math.abs(_d[i]); if (v > _pk) _pk = v; } if (_pk < 1e-4) { showNeuralError('Il render è muto (nessun campione). Controlla il modello e il testo delle note.', res.log); return; } } catch (e) {}
        if (typeof applyFxToBuffer === 'function') { try { S.neuralBuffer = await applyFxToBuffer(S.neuralBuffer); } catch (e) {} }
        S.engineMode = 'neural';
        // dopo un render neurale muta la base: Play suona solo la voce
        try { S.guideMute = true; const _gm = document.getElementById('guideMute'); if (_gm) _gm.checked = true; } catch (e) {}
        const eng = $q('#engine'); if (eng) eng.textContent = 'DiffSinger AI';
        say('Render DiffSinger AI pronto. Premi Play.');
      } catch (e) {
        unsub();
        showNeuralError(String((e && e.message) || e), null);
      } finally {
        clearInterval(_renderTick);
        if (btn) btn.disabled = false;
      }
    }

    // sostituisce la funzione e ricollega il bottone (il vecchio listener teneva il riferimento originale)
    try { renderNeural = renderNeuralV2; } catch (e) { window.renderNeural = renderNeuralV2; }
    const nr = $q('#neuralRender');
    if (nr && nr.parentNode) {
      const fresh = nr.cloneNode(true);
      nr.parentNode.replaceChild(fresh, nr);
      fresh.addEventListener('click', renderNeuralV2);
    }
  } catch (err) {
    console.error('voices_addon', err);
  }
})();
