"""
Run once from the BlackBone Live folder:   python install_translator.py
Adds the "Translate" tab to index.html and loads translator.py from server.py.
Backups: server.py.bak_tr and index.html.bak_tr. Safe to run twice.
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
SRV, HTML = ROOT / "server.py", ROOT / "index.html"

SERVER_HOOK = '''# --- translator (real-time translation) ---
try:
    import translator as _tr
    _tr.register(app, dict(Engine=Engine, SR=SR, ROOT=ROOT, MODELS=MODELS, logger=logger, load_audio=load_audio, SONGS=SONGS, AppTap=AppTap))
except Exception as _e:
    logger.error(f"Translator module not loaded: {type(_e).__name__}: {_e}")
# --- /translator ---
'''

NAV = ('<a data-t="translate"><svg viewBox="0 0 24 24"><path d="M4 5h9M8 3v2M5 9c1.5 3 4 5 7 6M11 9c-1 3-3 5-6 6M13 21l4-9 4 9M14.5 18h5"/></svg>Translate</a>')

SECTION = '''<section class="tab" id="t-translate"><div class="grid">
<div class="card wide"><h2>Engine <span class="badge" id="trB">…</span></h2><div class="h2s">Listens, translates and speaks for you. Runs entirely on your PC.</div>
<div class="two"><div><label>Recognition quality</label><select id="trSize"><option value="small">Small (fast, weakest)</option><option value="medium">Medium</option><option value="turbo" selected>Turbo (recommended: almost as good as Large, 6x faster)</option><option value="large-v3">Large v3 (best, but slow: use only with 12 GB+ VRAM)</option></select></div><div><label>Translation quality</label><select id="trMt"><option value="600M" selected>Standard (fast start)</option><option value="1.3B">High (better translations; the first start takes several minutes and needs ~9 GB of free RAM)</option></select></div></div>
<div class="tools" style="margin-top:14px"><button class="go" style="min-width:0;font-size:14px;padding:12px 22px" id="trEng">Start engine</button><button class="sm" id="trInst" style="display:none">Install the translator</button><button class="sm" id="trEngOff">Stop engine</button></div>
<div class="sw" id="trAuto" style="margin-top:12px"><div><b>Start the engine when the app opens</b><small>Ready to translate at once. It keeps the models in GPU memory while the app is open.</small></div><div class="tg"></div></div>
<div id="trSteps" style="margin-top:14px;display:none"></div>
<div class="hint" id="trMsg" style="margin-top:10px"></div>
<pre id="trLog" style="display:none;margin-top:10px;max-height:130px;overflow:auto;white-space:pre-wrap;font-size:11.5px;color:var(--mut);background:#09070d;border:1px solid var(--line);border-radius:12px;padding:10px"></pre>
<div class="warn" id="trErr"></div></div>

<div class="card"><h2>Languages</h2><div class="h2s">What you speak and what the others hear.</div>
<div class="two"><div><label>I speak</label><select id="trSrc"></select></div><div><label>They hear</label><select id="trDst"></select></div></div>
<label>Voice speed <span id="trSpV" class="fp">1.00</span></label><input type="range" id="trSp" min="0.8" max="1.3" step="0.05" value="1">
<div class="hint">With "Auto-detect" you can switch language mid-conversation.</div></div>

<div class="card wide"><h2>Voice</h2><div class="h2s">Speak translated with your own voice or with one of your RVC models.</div>
<div class="seg" id="trMode"><button data-v="clone" class="a">My voice (clone)</button><button data-v="model">A model voice (RVC)</button></div>
<div id="trCl"><label>Voice sample</label><select id="trSample"></select>
<div class="tools" style="margin-top:10px"><button class="sm" id="trRec">Record 20 s</button><button class="sm" id="trUp">Upload a file</button><button class="sm" id="trDel">Delete</button><input type="file" id="trFile" accept="audio/*" style="display:none"></div>
<div class="hint">Read something aloud in a quiet room, calmly and expressively, 15–25 seconds. The cleaner the sample, the more realistic the result.</div>
<div class="sw on" id="trExp" style="margin-top:12px"><div><b>Follow my emotion</b><small>The voice also listens to how you just said the phrase (energy, tone)</small></div><div class="tg"></div></div></div>
<div id="trMd" style="display:none"><div class="two"><div><label>Model</label><select id="trModel"></select></div><div><label>Spoken by (base voice)</label><select id="trBase"><option value="builtin:f">Female voice</option><option value="builtin:m">Male voice</option><option value="sample">My sample</option></select></div></div>
<label>Pitch <span id="trKeyV" class="fp">0</span></label><input type="range" id="trKey" min="-12" max="12" step="1" value="0">
<div class="hint">Choose the base voice with the same gender as the model: it sounds much more natural.</div></div>
<div class="sw on" id="trAd" style="margin-top:12px"><div><b>Keep up with my pace</b><small>If the translation is longer, it is spoken a little faster</small></div><div class="tg"></div></div></div>

<div class="card"><h2>Devices</h2><div class="h2s">For Discord, Zoom or OBS choose CABLE Input as the output.</div>
<label>Microphone</label><select id="trIn"></select><label>Output</label><select id="trOut"></select>
<label>Wait after I stop talking <span id="trPaV" class="fp">0.7 s</span></label><input type="range" id="trPa" min="0.4" max="1.5" step="0.1" value="0.7">
<div class="sw" id="trHd"><div><b>Don't listen while it speaks</b><small>Turn on if you use speakers and it hears itself</small></div><div class="tg"></div></div></div>

<div class="card wide"><h2>Translate live <span class="badge" id="trPh">Stopped</span></h2><div class="h2s">Talk normally: after each phrase you hear the translation, sentence by sentence.</div>
<div class="tools"><button class="go" id="trGo">Start translating</button></div>
<div class="mm in" style="margin-top:14px"><i id="trLv"></i></div>
<div id="trHist" style="margin-top:14px"></div>
<label>Try without talking</label><div class="tools"><input id="trTxt" placeholder="Type a sentence in your language…" style="flex:1"><button class="sm" id="trSay">Speak it</button></div></div>
</div></section>
'''

JS = r'''
/* ---- translator ---- */
T.translate=['<b>Translate</b> live','Speak your language, they hear theirs in a realistic voice'];
const TR={mode:'clone',hd:false,exp:true,ad:true,inited:false,timer:0};
async function trLoad(){
 const s=await jf('/api/tr/status');
 if(!TR.inited){TR.inited=true;
  const L=Object.entries(s.langs);
  $('trSrc').innerHTML='<option value="auto">Auto-detect</option>'+L.map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
  $('trDst').innerHTML=L.map(([k,v])=>`<option value="${k}">${v}</option>`).join('');$('trDst').value='en';
  const inf=await jf('/api/info');
  $('trIn').innerHTML=inf.devices.filter(d=>d.i>0).map(d=>`<option value="${d.id}">${esc(d.name)} (${esc(d.api)})</option>`).join('');
  $('trOut').innerHTML=inf.devices.filter(d=>d.o>0).map(d=>`<option value="${d.id}">${esc(d.name)} (${esc(d.api)})</option>`).join('');
  if(inf.default[0]>=0)$('trIn').value=inf.default[0];if(inf.default[1]>=0)$('trOut').value=inf.default[1];
  TR.models=inf.models;$('trModel').innerHTML=inf.models.map(m=>`<option value="${esc(m.id)}">${esc(m.name)}</option>`).join('')||'<option value="">No models</option>';
  $('trMode').onclick=e=>{const b=e.target.closest('[data-v]');if(!b)return;TR.mode=b.dataset.v;$$('#trMode button').forEach(x=>x.classList.toggle('a',x===b));$('trCl').style.display=TR.mode=='clone'?'':'none';$('trMd').style.display=TR.mode=='model'?'':'none'};
  $('trSp').oninput=()=>$('trSpV').textContent=(+$('trSp').value).toFixed(2);
  $('trKey').oninput=()=>$('trKeyV').textContent=$('trKey').value;
  $('trPa').oninput=()=>$('trPaV').textContent=$('trPa').value+' s';
  $('trHd').onclick=()=>{TR.hd=!TR.hd;$('trHd').classList.toggle('on',TR.hd)};
  $('trEng').onclick=async()=>{$('trEng').disabled=true;$('trMsg').textContent='Starting… (the first time it downloads several GB: watch the progress below)';
   const r=await jf('/api/tr/worker/start',{size:$('trSize').value,mt:$('trMt').value});if(!r.ok)toast(r.err,true);trPaint(await jf('/api/tr/status'))};
  $('trInst').onclick=async()=>{const r=await jf('/api/tr/install',{});toast(r.ok?'A black window opened: let it finish, then come back here':r.err,!r.ok)};
  $('trExp').onclick=()=>{TR.exp=!TR.exp;$('trExp').classList.toggle('on',TR.exp)};
  $('trAd').onclick=()=>{TR.ad=!TR.ad;$('trAd').classList.toggle('on',TR.ad)};
  $('trEngOff').onclick=()=>jf('/api/tr/worker/stop',{});
  $('trAuto').onclick=async()=>{const on=!$('trAuto').classList.contains('on');$('trAuto').classList.toggle('on',on);await jf('/api/tr/autostart',{on})};
  jf('/api/tr/autostart').then(a=>{$('trAuto').classList.toggle('on',!!a.on);if(a.size)$('trSize').value=a.size;if(a.mt)$('trMt').value=a.mt}).catch(()=>{});
  $('trRec').onclick=async()=>{toast('Recording 15 s: read something aloud now…');$('trRec').disabled=true;
   const r=await jf('/api/tr/sample/record',{secs:15,name:'my_voice',in_dev:+$('trIn').value});$('trRec').disabled=false;
   toast(r.ok?'Voice sample saved':r.err,!r.ok);trSamples(r.name)};
  $('trUp').onclick=()=>$('trFile').click();
  $('trFile').onchange=async()=>{const f=$('trFile').files[0];if(!f)return;const fd=new FormData();fd.append('file',f);fd.append('name',f.name);
   const r=await fetch('/api/tr/sample/upload',{method:'POST',body:fd}).then(x=>x.json());toast(r.ok?'Voice sample saved':r.err,!r.ok);trSamples(r.name);$('trFile').value=''};
  $('trDel').onclick=async()=>{if($('trSample').value){await jf('/api/tr/sample/delete',{name:$('trSample').value});trSamples()}};
  $('trGo').onclick=trToggle;
  $('trSay').onclick=async()=>{const r=await jf('/api/tr/say',Object.assign(trCfg(),{text:$('trTxt').value}));toast(r.ok?r.translated:r.err,!r.ok)};
  trSamples();
 }
 trPaint(s);clearInterval(TR.timer);TR.timer=setInterval(async()=>{if(!$('t-translate').classList.contains('on')){clearInterval(TR.timer);return}trPaint(await jf('/api/tr/status'))},700);
}
async function trSamples(sel){const r=await jf('/api/tr/samples');$('trSample').innerHTML=r.samples.map(s=>`<option value="${esc(s.name)}">${esc(s.name)} (${s.secs}s)</option>`).join('')||'<option value="">No sample yet: record one</option>';if(sel)$('trSample').value=sel}
function trCfg(){
 const c={src:$('trSrc').value,dst:$('trDst').value,speed:+$('trSp').value,in_dev:+$('trIn').value,out_dev:+$('trOut').value,pause:+$('trPa').value,half_duplex:TR.hd,expressive:TR.exp,adaptive:TR.ad};
 if(TR.mode=='clone'){c.voice=$('trSample').value}
 else{const m=(TR.models||[]).find(x=>x.id==$('trModel').value)||{};c.model=m.id;c.index=m.best||'';c.key=+$('trKey').value;
  c.voice=$('trBase').value=='sample'?$('trSample').value:$('trBase').value}
 return c}
async function trToggle(){
 if($('trGo').dataset.on=='1'){await jf('/api/tr/stop',{});return}
 const c=trCfg();if(!c.voice){toast('Record or upload a voice sample first',true);return}
 const r=await jf('/api/tr/start',c);if(!r.ok)toast(r.err,true)}
function trPaint(s){
 const w=s.worker;let st;
 if(!s.installed)st='missing';else if(s.boot)st='starting';else if(w)st=w.state;else st=s.boot_err?'error':'off';
 $('trB').textContent={ready:'Ready',loading:'Loading…',starting:'Starting…',idle:'Idle',error:'Error',off:'Stopped',missing:'Not installed'}[st]||st;
 const busy=st=='starting'||st=='loading';
 $('trEng').disabled=busy||st=='ready'||st=='missing';$('trEng').textContent=st=='ready'?'Engine ready':(busy?'Starting…':'Start engine');
 $('trInst').style.display=st=='missing'?'':'none';
 let msg='';
 if(st=='missing')msg='The translator is not installed yet. Press "Install the translator": a black window opens and downloads what is needed (several GB, 10–20 minutes). When it says DONE, come back here.';
 else if(st=='starting')msg=s.boot;
 else if(w)msg=w.msg+(w.state=='ready'?' · recognition on '+w.asr_dev.toUpperCase():'');
 else msg='Press "Start engine".';
 if(w&&w.state=='loading'&&w.dl_mb)msg+=' — downloaded so far: '+(w.dl_mb>=1024?(w.dl_mb/1024).toFixed(2)+' GB':w.dl_mb+' MB');
 $('trMsg').textContent=msg;
 const names=[['asr','Speech recognition'],['mt','Translator'],['tts','Voice engine'],['warm','Warm-up']],ic={wait:'○',run:'◔',done:'✓',skip:'✓',fail:'✗'};
 $('trSteps').style.display=(w&&st!='off')?'block':'none';
 if(w)$('trSteps').innerHTML=names.map(([k,n])=>{const v=w.steps[k]||'wait';return `<div style="display:flex;gap:10px;padding:3px 0;color:${v=='done'||v=='skip'?'var(--or)':v=='run'?'#fff':'var(--mut)'}"><span style="width:16px">${ic[v]}</span><span>${n}${v=='run'?' …':''}</span></div>`}).join('');
 const lg=(st=='starting'||st=='loading'||st=='error')&&s.log&&s.log.length;
 $('trLog').style.display=lg?'block':'none';if(lg){$('trLog').textContent=s.log.join('\n');$('trLog').scrollTop=1e6}
 const er=s.err||s.boot_err||(st=='error'&&w?w.msg:'');$('trErr').textContent=er;$('trErr').style.display=er?'block':'none';
 const on=s.running;$('trGo').dataset.on=on?'1':'0';$('trGo').textContent=on?'Stop translating':'Start translating';$('trGo').disabled=st!='ready'&&!on;
 $('trPh').textContent={idle:'Stopped',listening:'Listening…',speaking:'You are speaking…',translating:'Translating…',playing:'Speaking…'}[s.phase]||s.phase;
 $('trLv').style.width=Math.round(s.lvl*100)+'%';
 $('trHist').innerHTML=s.hist.slice().reverse().map(h=>`<div class="songrow" style="padding:10px 14px"><small style="color:var(--mut)">${h.t} · ${esc(h.lang)} · first audio after ${((h.ms.first||0)/1000).toFixed(1)} s</small><div>${esc(h.src)}</div><div style="color:var(--or)"><b>${esc(h.dst)}</b></div></div>`).join('')}
'''


SONG_CARD = '''<div class="card wide"><h2>Translate a song <span class="badge" id="tsB">Stopped</span></h2>
<div class="h2s">The song is sung again in the language you choose, on the same melody and rhythm, over the original music. It uses the languages, the voice and the output chosen above.</div>
<div class="seg" id="tsMode"><button data-v="file" class="a">A song from my library</button><button data-v="app">What is playing now (Spotify, YouTube…)</button></div>
<div id="tsF"><label>Song</label><select id="tsSong"></select><div class="hint">Add songs in the Songs tab. It starts after a few seconds and stays ahead of the music.</div></div>
<div id="tsA" style="display:none"><label>App</label><select id="tsApp"></select>
<label>Buffer before it starts <span id="tsDlV" class="fp">15 s</span></label><input type="range" id="tsDl" min="10" max="60" step="5" value="15">
<div class="hint">Playing starts once this many seconds are translated. If the PC cannot keep up, the sound WAITS (it never lets the original voice through). A song from the library is much better on a slower PC.</div></div>
<div class="two"><div><label>Voice level <span id="tsVgV" class="fp">1.00</span></label><input type="range" id="tsVg" min="0.5" max="1.5" step="0.05" value="1"></div>
<div><label>Music level <span id="tsMgV" class="fp">1.00</span></label><input type="range" id="tsMg" min="0" max="1.2" step="0.05" value="1"></div></div>
<label style="margin-top:12px">Singing method</label><select id="tsEng"><option value="auto">Clear words (recommended)</option><option value="world">WORLD (needs pyworld, softer consonants)</option><option value="legacy">Old PSOLA (only for comparison)</option></select>
<div class="sw on" id="tsAd" style="margin-top:12px"><div><b>Keep ad-libs and backing vocals</b><small>Parts of the voice without words (oh, ah, humming) stay as in the original</small></div><div class="tg"></div></div>
<div class="sw on" id="tsMu"><div><b>Mute the original app</b><small>Only for "What is playing now": you hear the translated version only</small></div><div class="tg"></div></div>
<div class="tools" style="margin-top:14px"><button class="go" style="min-width:0;font-size:14px;padding:12px 22px" id="tsGo">Translate this song</button><button class="sm" id="tsPause" style="display:none">Pause</button><button class="sm" id="tsRef">Refresh lists</button></div>
<div style="margin-top:14px;height:8px;background:#15121d;border-radius:8px;position:relative;overflow:hidden"><div id="tsBar2" style="position:absolute;inset:0 auto 0 0;width:0;background:#3b3350"></div><div id="tsBar" style="position:absolute;inset:0 auto 0 0;width:0;background:var(--or)"></div></div>
<div class="hint" id="tsMsg" style="margin-top:10px"></div><div class="warn" id="tsErr"></div>
<div id="tsLines" style="margin-top:12px"></div></div>
'''

SONG_JS = r'''
/* ---- song translation ---- */
const TS={mode:'file',ad:true,mut:true,inited:false};
function tsInit(){
 if(TS.inited||!$('tsGo'))return;TS.inited=true;
 $('tsMode').onclick=e=>{const b=e.target.closest('[data-v]');if(!b)return;TS.mode=b.dataset.v;$$('#tsMode button').forEach(x=>x.classList.toggle('a',x===b));$('tsF').style.display=TS.mode=='file'?'':'none';$('tsA').style.display=TS.mode=='app'?'':'none';if(TS.mode=='app')tsApps()};
 $('tsDl').oninput=()=>$('tsDlV').textContent=$('tsDl').value+' s';
 $('tsVg').oninput=()=>$('tsVgV').textContent=(+$('tsVg').value).toFixed(2);
 $('tsMg').oninput=()=>$('tsMgV').textContent=(+$('tsMg').value).toFixed(2);
 $('tsAd').onclick=()=>{TS.ad=!TS.ad;$('tsAd').classList.toggle('on',TS.ad)};
 $('tsMu').onclick=()=>{TS.mut=!TS.mut;$('tsMu').classList.toggle('on',TS.mut)};
 $('tsRef').onclick=()=>{tsSongs();tsApps()};
 $('tsPause').onclick=()=>jf('/api/trs/pause',{});
 $('tsGo').onclick=tsToggle;tsSongs();jf('/api/trs/warm',{}).catch(()=>{});
}
async function tsSongs(){const r=await jf('/api/song/list').catch(()=>({items:[]}));
 $('tsSong').innerHTML=(r.items||[]).map(s=>`<option value="${esc(s.name)}">${esc(s.name)} (${Math.floor(s.secs/60)}:${String(s.secs%60).padStart(2,'0')})</option>`).join('')||'<option value="">No songs yet: add one in the Songs tab</option>'}
async function tsApps(){const r=await jf('/api/app/players').catch(()=>({players:[]}));
 $('tsApp').innerHTML=(r.players||[]).map(p=>`<option value="${p.pid}">${esc(p.name)}</option>`).join('')||'<option value="">No app is playing: start a song first</option>'}
function tsCfg(){const c=trCfg();c.mode=TS.mode;c.song=$('tsSong').value;c.delay=+$('tsDl').value;c.vgain=+$('tsVg').value;c.mgain=+$('tsMg').value;c.adlib=TS.ad?0.45:0;c.mute=TS.mut;c.sing_engine=$('tsEng').value;
 if(TS.mode=='app'&&$('tsApp').value)c.app_pid=+$('tsApp').value;return c}
async function tsToggle(){
 if($('tsGo').dataset.on=='1'){await jf('/api/trs/stop',{});return}
 const c=tsCfg();
 if(!c.voice){toast('Record or upload a voice sample first (Voice card above)',true);return}
 if(c.mode=='file'&&!c.song){toast('Choose a song',true);return}
 $('tsGo').disabled=true;const r=await jf('/api/trs/start',c);$('tsGo').disabled=false;if(!r.ok)toast(r.err,true)}
function tsPaint(s){
 if(!s||!$('tsGo'))return;
 const on=!!s.running&&s.state!='error'&&s.state!='ended';
 $('tsGo').dataset.on=on?'1':'0';$('tsGo').textContent=on?'Stop':'Translate this song';
 $('tsPause').style.display=on&&s.mode=='file'?'':'none';$('tsPause').textContent=s.paused?'Resume':'Pause';
 const L={idle:'Stopped',loading:'Starting…',separating:'Separating…',lyrics:'Listening…',buffering:'Buffering…',playing:'Singing',ended:'Finished',error:'Error'};
 $('tsB').textContent=L[s.state]||s.state;
 let m=s.msg||'';
 if(s.state=='playing'&&s.mode=='app')m='Live · translated '+s.buffer.toFixed(0)+' s ahead of what you hear'+(s.lang?' · song language: '+s.lang.toUpperCase():'');
 else if(s.state=='playing')m=(s.lang?'Song language: '+s.lang.toUpperCase()+' · ':'')+'ready '+s.commit.toFixed(0)+' s of '+s.total.toFixed(0)+' s';
 if(s.fast)m+=' · ⚡ fast mode (optional quality checks paused)';if(s.rtf&&s.rtf<0.8&&s.mode==='app')m+=' · ⚠ the PC translates at '+s.rtf.toFixed(1)+'× real time: too slow for live, use a song from the library';
 if(s.timing)m+=' · '+s.timing;if(s.stats&&s.stats.note)m+=' · '+s.stats.note;
 $('tsMsg').textContent=m;
 const er=s.err||'';$('tsErr').textContent=er;$('tsErr').style.display=er?'block':'none';
 const tot=s.total||0;$('tsBar').style.width=(tot?Math.min(100,s.play/tot*100):0)+'%';$('tsBar2').style.width=(tot?Math.min(100,s.commit/tot*100):0)+'%';
 const ls=s.lines||[];if(!ls.length){$('tsLines').innerHTML='';return}
 const i0=s.cur>=0?Math.max(0,s.cur-1):Math.max(0,ls.length-5);
 $('tsLines').innerHTML=ls.slice(i0,i0+6).map((h,k)=>`<div class="songrow" style="padding:10px 14px;${i0+k==s.cur?'outline:1px solid var(--or)':''}"><small style="color:var(--mut)">${h.s.toFixed(1)} s</small><div>${esc(h.src)}</div><div style="color:var(--or)"><b>${esc(h.dst)}</b></div></div>`).join('')}
'''

SECTION = SECTION[:SECTION.rindex("</div></section>")] + SONG_CARD + "</div></section>\n"
JS = JS.replace("  trSamples();\n }\n trPaint(s);", "  trSamples();tsInit();\n }\n trPaint(s);", 1)
JS = JS.replace("trPaint(await jf('/api/tr/status'))},700)", "trPaint(await jf('/api/tr/status'));tsPaint(await jf('/api/trs/status').catch(()=>null))},700)", 1)
JS += SONG_JS
assert "tsInit();" in JS and "tsPaint(await" in JS


def patch_server():
    t = SRV.read_bytes().decode("utf-8")
    a, b = "# --- translator (real-time translation) ---", "# --- /translator ---"
    nl = "\r\n" if "\r\n" in t else "\n"
    hook = SERVER_HOOK.replace("\n", nl)
    if a in t and b in t:                               # already there: refresh it (older versions lacked SONGS / AppTap)
        i, j = t.index(a), t.index(b) + len(b)
        cur = t[i:j + len(nl)] if t[j:j + len(nl)] == nl else t[i:j]
        if cur.strip() == hook.strip():
            print("server.py: already up to date"); return
        shutil.copy2(SRV, SRV.with_suffix(".py.bak_tr"))
        SRV.write_text(t[:i] + hook.rstrip("\r\n") + t[j:], encoding="utf-8", newline="")
        print("server.py: translator hook updated"); return
    marker = "PORT = 8765"
    if marker not in t:
        sys.exit("server.py: could not find 'PORT = 8765' (file changed?)")
    shutil.copy2(SRV, SRV.with_suffix(".py.bak_tr"))
    SRV.write_text(t.replace(marker, hook + nl + marker, 1), encoding="utf-8", newline="")
    print("server.py: patched")


def _strip(t):
    t = re.sub(r'<a data-t="translate">.*?</a>', '', t, flags=re.S)
    t = re.sub(r'<section class="tab" id="t-translate">.*?</section>\s*', '', t, flags=re.S)
    i = t.find('/* ---- translator ---- */')
    if i >= 0:
        t = t[:i] + t[t.index('</script></body></html>'):]
    return t


def inject_html(t):
    """Returns the page with the current Translate tab (any older copy of it is replaced)."""
    t = _strip(t)
    a, b, c = '<a data-t="live"', '<section class="tab" id="t-discord">', "if(t=='discord')dcLoad()}"
    hooked = re.search(r"t=='translate'[^;}]*trLoad", t) is not None
    need = [a, b, "</script></body></html>"] + ([] if hooked else [c])
    for m in need:
        if m not in t:
            raise KeyError(m)
    i = t.index('</a>', t.index(a)) + 4
    t = t[:i] + NAV + t[i:]
    t = t.replace(b, SECTION + "\n" + b, 1)
    if not hooked:
        t = t.replace(c, "if(t=='discord')dcLoad();if(t=='translate')trLoad()}", 1)
    return t.replace("</script></body></html>", JS + "</script></body></html>", 1)


def patch_html():
    t = HTML.read_text(encoding="utf-8")
    bak = HTML.with_suffix(".html.bak_tr")
    if not bak.exists():
        shutil.copy2(HTML, bak)
    try:
        HTML.write_text(inject_html(t), encoding="utf-8")
    except KeyError as e:
        sys.exit(f"index.html: marker not found: {e}")
    print("index.html: Translate tab installed/updated")


if __name__ == "__main__":
    patch_server(); patch_html()
    print("Done. Now run setup_translator.bat (once) and restart BlackBone Live.")
