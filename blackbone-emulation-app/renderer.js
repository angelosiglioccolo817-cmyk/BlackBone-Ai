
/* ---- Illustrazioni delle console (SVG originali, stilizzate) ---- */
const D="#171c30",K="#0b0e1a",L="#e9ecf7",ST='stroke="#ffffff30" stroke-width="1.5"';
const rc=(x,y,w,h,r,f,x2="")=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${f}" ${x2}/>`;
const ci=(x,y,r,f,x2="")=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${f}" ${x2}/>`;
const scr=(x,y,w,h,c)=>rc(x,y,w,h,4,K)+rc(x+4,y+4,w-8,h-8,3,c,'fill-opacity=".45"');
const dpad=(x,y)=>rc(x-12,y-4,24,8,3,L)+rc(x-4,y-12,8,24,3,L);
const ART={
box:c=>rc(14,62,172,54,9,D,ST)+rc(14,62,172,14,9,c)+[88,96,104].map(y=>rc(30,y,70,3,1.5,"#ffffff25")).join("")+ci(152,95,8,c)+rc(120,90,20,10,3,K),
cart:c=>rc(52,8,96,124,9,D,ST)+rc(66,8,68,18,0,K)+rc(66,38,68,58,5,c)+rc(76,104,48,4,2,"#ffffff30")+rc(76,114,48,4,2,"#ffffff30"),
disc:c=>rc(34,24,132,92,13,D,ST)+rc(34,24,132,10,6,c)+ci(100,74,32,K)+ci(100,74,32,"none",`stroke="${c}" stroke-width="3"`)+ci(100,74,8,c),
tower:(c,b=D)=>rc(64,6,72,128,11,b,ST)+rc(64,6,72,20,11,c)+[44,54,64].map(y=>rc(78,y,44,4,2,"#00000030")).join("")+ci(100,112,7,c),
slab:c=>`<path d="M26 104 L58 38 H192 L160 104 Z" fill="${D}" ${ST}/><path d="M58 38 H192 L186 50 H52 Z" fill="${c}"/>`+[66,76,86].map((y,i)=>rc(70+i*-8,y,70,3,1.5,"#ffffff25")).join("")+ci(150,80,6,c),
cube:c=>rc(50,34,100,86,20,D,ST)+rc(80,16,40,24,9,c)+ci(100,80,24,K)+ci(100,80,10,c)+rc(50,34,100,86,20,"none",`stroke="${c}" stroke-width="3"`),
swirl:c=>rc(44,28,112,90,15,L)+ci(100,73,28,"none",`stroke="${c}" stroke-width="6"`)+ci(100,73,8,c)+rc(44,104,112,6,3,"#00000020"),
pad:c=>`<path d="M50 48 Q28 50 20 92 Q14 124 40 120 Q58 116 70 98 H130 Q142 116 160 120 Q186 124 180 92 Q172 50 150 48 Z" fill="${D}" ${ST}/>`+dpad(56,72)+ci(138,62,6,c)+ci(152,74,6,L)+ci(124,74,6,L)+ci(100,84,9,K)+ci(100,84,4,c),
hand_v:c=>rc(62,6,76,128,13,D,ST)+scr(72,16,56,50,c)+dpad(86,92)+ci(120,86,6,c)+ci(108,98,6,L)+rc(82,116,16,4,2,"#ffffff40")+rc(104,116,16,4,2,"#ffffff40"),
hand_h:c=>rc(12,36,176,72,28,D,ST)+scr(64,44,72,56,c)+dpad(38,72)+ci(160,62,6,c)+ci(170,76,6,L)+ci(150,76,6,L)+ci(160,90,6,"#ffffff40"),
clam:c=>rc(46,4,108,60,9,D,ST)+scr(56,10,88,48,c)+rc(38,64,124,8,4,c)+rc(46,72,108,62,9,D,ST)+scr(72,80,56,46,c)+dpad(58,100)+ci(142,94,5,c)+ci(134,104,5,L)+ci(150,104,5,L),
tablet:c=>rc(22,24,26,84,11,"#1fb4ff")+rc(152,24,26,84,11,"#ff4455")+rc(44,28,112,76,9,K,ST)+rc(50,34,100,64,4,c,'fill-opacity=".4"')+ci(35,48,7,K)+ci(165,78,7,K),
wiiu:c=>rc(12,30,176,80,26,D,ST)+scr(52,38,96,64,c)+ci(30,66,10,K)+ci(170,66,10,K)+ci(30,66,4,c)+ci(170,66,4,c)+ci(100,106,3,L),
cab:c=>`<path d="M48 134 L58 20 Q60 6 76 6 H124 Q140 6 142 20 L152 134 Z" fill="${D}" ${ST}/>`+rc(66,10,68,14,3,c)+scr(62,30,76,52,c)+rc(54,90,92,16,4,"#232a4a")+ci(78,98,5,c)+ci(104,98,4,L)+ci(116,98,4,L)+ci(128,98,4,c),
kb:c=>rc(8,62,184,56,9,D,ST)+rc(8,62,184,8,5,c)+[0,1,2].map(r=>Array.from({length:14},(_,i)=>rc(18+i*12.2,76+r*12,9.5,8,2,(r+i)%7===0?c:"#ffffff30")).join("")).join("")+rc(50,106,100,6,3,"#ffffff30"),
};
const KIND={};
const put=(k,ids)=>ids.split(" ").forEach(i=>KIND[i]=k);
put("box","nes fds snes n64 sg1000 sms md pico scd 32x a5200 a7800 neocd pce pcecd sgx pcfx odyssey2 intv coleco vectrex channelf vb");
put("cart","neogeo a2600");put("disc","ps1 saturn 3do cdi cd32 xbox");put("tower","ps2");put("slab","ps3 ps4 x360");
put("cube","gc");put("swirl","dc");put("pad","jaguar");put("hand_v","gb gbc gw pmini");
put("hand_h","gba psp vita lynx gg ngp ngpc ws wsc gamecom supervision ngage");put("clam","nds dsi 3ds");
put("tablet","switch");put("wiiu","wiiu");put("cab","mame fbneo naomi");
put("kb","c64 vic20 amiga zx zx81 cpc msx dos x68k bbc apple2 ti99 atarist");
function art(s){const k=s.id==="wii"?"wii":(KIND[s.id]||"box");const body=k==="wii"?ART.tower(s.color,L):ART[k](s.color);return `<svg viewBox="0 0 200 140" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${s.name}">${body}</svg>`}
function paint(el,s){el.innerHTML=art(s);const i=new Image();i.alt=s.name;i.onload=()=>{el.innerHTML="";el.append(i)};i.src="bb://app/img/"+s.id+"?v="+imgv}
const $=id=>document.getElementById(id);
const h=(t,p={},...k)=>{const e=document.createElement(t);for(const[a,v]of Object.entries(p)){if(a==="class")e.className=v;else if(a.startsWith("on"))e[a]=v;else if(a==="style")e.style.cssText=v;else e.setAttribute(a,v)}k.flat().forEach(c=>e.append(c));return e};
const sys=id=>SYSTEMS.find(s=>s.id===id);
const ab=s=>s.name.split(/[\s\/]+/).filter(w=>/[A-Za-z0-9]/.test(w[0])).map(w=>w[0]).join("").slice(0,3).toUpperCase();
let cfg={folders:[],exe:{},bios:{}},games=[],brand="Tutte",q="",sel="switch",tt,imgv=0,playing=false;
const count=id=>games.filter(g=>g.sys===id).length;
const hue=s=>{let n=0;for(const c of s)n=(n*31+c.charCodeAt(0))%360;return n};
const toast=m=>{const t=$("toast");t.textContent=m;t.classList.add("on");clearTimeout(tt);tt=setTimeout(()=>t.classList.remove("on"),3600)};
const vis=()=>SYSTEMS.filter(s=>(brand==="Tutte"||s.brand===brand)&&(!q||(s.name+" "+s.brand).toLowerCase().includes(q)));
function filters(){const f=$("fil");f.innerHTML="";["Tutte",...new Set(SYSTEMS.map(s=>s.brand))].forEach(b=>f.append(h("button",{"aria-pressed":b===brand,onclick:()=>{brand=b;const v=vis();if(v.length&&!v.find(s=>s.id===sel))sel=v[0].id;filters();rail();stage()}},b)))}
function rail(){const r=$("rail");r.innerHTML="";vis().forEach(s=>r.append(h("button",{class:"tile","data-id":s.id,style:"--c:"+s.color,"aria-current":s.id===sel,onclick:()=>pick(s.id)},(()=>{const b=h("b");paint(b,s);return b})(),h("span",{},s.name),h("i",{},(count(s.id)?count(s.id)+" giochi":s.year)))));focus()}
function focus(){document.querySelectorAll(".tile").forEach(t=>{const on=t.dataset.id===sel;t.setAttribute("aria-current",on);if(on)t.scrollIntoView({inline:"center",block:"nearest",behavior:"smooth"})})}
function pick(id){if(id===sel)return;sel=id;focus();stage()}
function stage(){const s=sys(sel);if(!s)return;document.documentElement.style.setProperty("--acc",s.color);
 paint($("ab"),s);$("nm").textContent=s.name;$("bl").innerHTML="";$("bl").append(h("b",{},s.brand),h("span",{},String(s.year)));
 const c=$("chips");c.innerHTML="";const n=count(s.id),over=cfg.exe[s.id];
 c.append(over?h("span",{class:"chip ok"},"Emulatore personalizzato"):s.mode==="web"?h("span",{class:"chip ok"},"Dentro BlackBone"):s.mode==="native"?h("span",{class:"chip ok"},"Integrato · si installa da solo"):h("span",{class:"chip no"},"Non ancora disponibile"),h("span",{class:"chip"},n?n+" giochi trovati":"Nessun gioco ancora"));
 ["nm","bl","chips","ab"].forEach(i=>{const e=$(i);e.classList.remove("in");void e.offsetWidth;e.classList.add("in")})}
function cover(g){const s=sys(g.sys),a=hue(g.name);
 return h("button",{class:"game",onclick:()=>play(g),title:g.name},h("div",{class:"cov cut",style:`background:linear-gradient(155deg,hsl(${a} 62% 42%),hsl(${(a+60)%360} 65% 14%))`},h("em",{},g.name),h("u",{},s.name),h("div",{class:"pl"},"▶")))}
function library(){const s=sys(sel),all=games.filter(g=>g.sys===sel),gq=$("gq").value.trim().toLowerCase(),list=all.filter(g=>!gq||g.name.toLowerCase().includes(gq));
 $("lt").innerHTML="";$("lt").append(h("small",{},s.brand+" · "+all.length+" giochi"),s.name);
 const b=$("lb");b.innerHTML="";
 if(!list.length)b.append(h("div",{class:"empty"},h("h3",{},all.length?"Nessun risultato":"Nessun gioco per "+s.name),h("p",{},all.length?"Prova un altro nome.":`Aggiungi la cartella con le tue ROM. Il riconoscimento è più preciso se i file di ${s.name} stanno in una cartella con quel nome. In alternativa usa “Gioca una ROM”.`),h("button",{class:"btn p",onclick:addFolder},"Aggiungi cartella ROM")));
 else b.append(h("div",{class:"grid"},list.map(cover)))}
function openLib(){library();$("lib").classList.add("on");$("gq").value=""}
function closeLib(){$("lib").classList.remove("on")}
const hostRect=()=>{const e=$("host").getBoundingClientRect(),d=devicePixelRatio;return{x:Math.round(e.left*d),y:Math.round(e.top*d),w:Math.round(e.width*d),h:Math.round(e.height*d)}};
function closePlay(){if(!playing)return;playing=false;$("play").classList.remove("on");$("frm").style.display="none";$("frm").src="about:blank";$("ld").textContent="";bb.stop()}
async function start(s,rom){if(playing)return;playing=true;closeLib();$("modal").classList.remove("on");$("pt").textContent=s.name;$("ld").textContent="Avvio…";$("frm").style.display="none";$("play").classList.add("on");
 const x=await bb.play(s.id,rom,hostRect());
 if(!playing||x.cancelled)return;
 if(!x.ok){closePlay();toast(x.error);return}
 $("ld").textContent="";
 if(x.mode==="web"){$("frm").style.display="block";$("frm").src="player.html?"+x.q}}
const play=g=>start(sys(g.sys),g.path);
async function reload(){cfg=Object.assign(cfg,await bb.getCfg());cfg.exe=cfg.exe||{};cfg.bios=cfg.bios||{};games=await bb.games();rail();stage()}
async function addFolder(){await bb.addFolder();await reload();if($("lib").classList.contains("on"))library();toast(games.length+" giochi trovati")}
function pathRow(ph,get,set,kind){const i=h("input",{class:"search",value:get()||"",placeholder:ph,oninput:()=>set(i.value)});return h("div",{class:"f"},i,h("button",{class:"btn",onclick:async()=>{const p=await bb.pick(kind);if(p){i.value=p;set(p)}}},"Sfoglia"))}
function settings(){const b=$("box"),s=sys(sel);b.innerHTML="";
 b.append(h("h2",{},"Impostazioni"),h("h3",{},"Emulatori e immagini"),
  h("p",{class:"hint"},"Le console pesanti usano emulatori scaricati da fonti ufficiali e mostrati dentro la finestra di BlackBone. Si installano da soli al primo avvio di un gioco, oppure tutti adesso."),
  h("div",{class:"f"},h("button",{class:"btn p",onclick:async()=>{toast("Installazione emulatori in corso…");const e=await bb.installAll();toast(e.length?"Alcuni non installati: "+e.join(" | "):"Tutti gli emulatori sono pronti")}},"Installa tutti gli emulatori"),h("button",{class:"btn",onclick:()=>{bb.syncImages();toast("Scarico le immagini delle console…")}},"Scarica immagini console")),
  h("h3",{},"Console selezionata: "+s.name));
 if(s.mode==="web")b.append(h("h3",{},"BIOS (opzionale, migliora la compatibilità)"),pathRow("File BIOS",()=>cfg.bios[s.id],v=>cfg.bios[s.id]=v,"file"));
 if(s.mode==="native"&&!s.heavy)b.append(h("h3",{},"BIOS (copiato nella cartella system di RetroArch)"),pathRow("File BIOS",()=>cfg.bios[s.id],v=>cfg.bios[s.id]=v,"file"));
 b.append(h("h3",{},"Usa un emulatore tuo (opzionale)"),pathRow("Eseguibile di "+s.emu,()=>cfg.exe[s.id],v=>cfg.exe[s.id]=v,"file"),
  h("h3",{},"Cartelle ROM"),...cfg.folders.map(f=>h("div",{class:"fo"},h("span",{},f),h("button",{class:"btn",onclick:async()=>{await bb.removeFolder(f);await reload();settings()}},"Rimuovi"))),
  h("button",{class:"btn",onclick:async()=>{await addFolder();settings()}},"Aggiungi cartella"),
  h("div",{class:"f",style:"margin-top:24px;justify-content:flex-end"},h("button",{class:"btn p",onclick:async()=>{await bb.setCfg(cfg);$("modal").classList.remove("on");reload()}},"Salva")));
 $("modal").classList.add("on")}
$("modal").onclick=e=>{if(e.target.id==="modal")$("modal").classList.remove("on")};
$("open").onclick=openLib;$("back").onclick=closeLib;$("set").onclick=settings;$("cfgc").onclick=settings;$("addf").onclick=addFolder;$("gq").oninput=library;
$("one").onclick=async()=>{const p=await bb.pick("file");if(p)start(sys(sel),p)};
$("pstop").onclick=closePlay;
bb.on("prog",m=>{$("prog").textContent=m;if(playing&&m)$("ld").textContent=m});bb.on("ended",()=>{if(playing){closePlay();toast("Emulatore chiuso")}});bb.on("imgdone",()=>{imgv++;rail();stage()});
addEventListener("resize",()=>{if(playing)bb.rect(hostRect())});
$("q").oninput=()=>{q=$("q").value.trim().toLowerCase();const v=vis();if(v.length&&!v.find(s=>s.id===sel))sel=v[0].id;rail();stage()};
$("rail").addEventListener("wheel",e=>{if(Math.abs(e.deltaY)>Math.abs(e.deltaX)){$("rail").scrollLeft+=e.deltaY;e.preventDefault()}},{passive:false});
addEventListener("keydown",e=>{
 if(playing){if(e.key==="Escape")closePlay();return}
 if($("modal").classList.contains("on")){if(e.key==="Escape")$("modal").classList.remove("on");return}
 if(e.target.tagName==="INPUT"){if(e.key==="Escape")e.target.blur();return}
 const lib=$("lib").classList.contains("on");
 if(e.key==="Escape"&&lib)closeLib();
 if(lib)return;
 const v=vis(),i=v.findIndex(s=>s.id===sel);
 if(e.key==="ArrowRight"&&i<v.length-1)pick(v[i+1].id);
 if(e.key==="ArrowLeft"&&i>0)pick(v[i-1].id);
 if(e.key==="Enter"&&e.target.tagName!=="BUTTON")openLib();
 if(e.key==="/"){e.preventDefault();$("q").focus()}});
filters();rail();stage();reload();
