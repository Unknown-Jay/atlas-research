"""Atlas v0.10 — Luminous Intelligence. Real, dependency-free UI implementation.

Runs after v0.9 from make_frontend.py. All metrics remain driven by saved
project data; all navigation and graph tools are operational.
"""
from pathlib import Path
path = Path(__file__).resolve().parent / 'app/static/index.html'
html = path.read_text()
assert 'Phase 5.4: refined professional intelligence workstation' in html
assert html.count('workbench · v0.9 · database edition') == 1
html = html.replace('workbench · v0.9 · database edition','workbench · v0.10 · database edition')
html = html.replace('atlas-research-v0.9','atlas-research-v0.10')
css = r'''
/* ATLAS RESEARCH // v0.10 LUMINOUS INTELLIGENCE
   Intentional glow hierarchy: critical selections > primary actions > panel edges.
   All charts and source indicators are calculated from the current project. */
:root{--atlas-cyan:#12dff1;--atlas-cyan-light:#92fcff;--atlas-violet:#ca76e8;--atlas-magenta:#f18be9;--atlas-navy:#060f1c;--atlas-border:#254f6b;--atlas-text:#eaf7ff}
html,body{background:#040b16;color:var(--atlas-text);font-family:Inter,ui-sans-serif,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
.app{height:100vh;min-height:745px;grid-template-rows:65px minmax(0,1fr) 203px;background:linear-gradient(180deg,#050d1a,#07101d 75%,#050c18)}
.top{height:65px;gap:18px;padding:0 20px;background:linear-gradient(90deg,#070f1d 0%,#080d20 60%,#100e20 100%);border-bottom:1px solid #205471;box-shadow:0 1px 0 #2d80a353,0 8px 40px #0008;z-index:5}
.top:before{height:2px;background:linear-gradient(90deg,#ed56cf 0%,transparent 16%,#18e3f3 38%,transparent 61%,#cb54d5 100%);opacity:.85;box-shadow:0 0 12px #bd4bef88}
.brand{min-width:272px;gap:12px}
.brandicon{position:relative;width:38px;height:44px;font-size:34px;line-height:44px;font-weight:300;letter-spacing:-3px;color:#f2efff;text-shadow:0 0 22px #cc6fe98c}
.brandicon span{color:#14d6ed!important;text-shadow:0 0 12px #12e9f4}
.brandstrong{font-weight:760;font-size:16px;letter-spacing:.19em;color:#f4f7fe;white-space:nowrap}
.brandsub{font-family:var(--mono);font-size:8px;letter-spacing:.16em;color:#9aaac7;text-transform:uppercase;margin-top:3px}
.atlas-primary-nav{height:100%;gap:5px}
.atlas-primary-nav button{font-size:12px;letter-spacing:.01em;font-weight:600;padding:0 13px;color:#c4d6e8;border-bottom:0;transition:background .16s,color .16s,box-shadow .16s}
.atlas-primary-nav button.active{color:#f4ffff;border:1px solid #1addf2;border-radius:6px;height:39px;align-self:center;background:linear-gradient(180deg,#063343,#0a2439);box-shadow:0 0 0 1px #1ee5fb19,inset 0 0 15px #08d6f529,0 0 13px #09e3f15d}
.atlas-primary-nav button.active:before{display:none}
.atlas-primary-nav button:hover:not(.active){border-radius:5px;background:#11273b}
.topbar{gap:7px}
.topbar .button{background:#0a1a2b;border-color:#2b4962;padding:8px 10px;font-size:11px}
.topbar .button:hover{border-color:#38b9d7;color:white}
.atlas-command-trigger{background:#10182c!important;border:1px solid #4a5278!important;min-width:150px;text-align:left;color:#b5cbe4!important}
.atlas-command-trigger:hover{box-shadow:0 0 13px #9e5cd635}
.atlas-command-trigger kbd{margin-left:auto;background:#192339;border-color:#576687;color:#d8d9f4}
.workspace{grid-template-columns:285px minmax(0,1fr) 340px;gap:9px;padding:9px 10px 0;min-height:0;background:#060e1b}
.sidebar,.inspector{background:linear-gradient(165deg,#0c1a2b,#071320 76%);border:1px solid #24536d;border-radius:10px;min-width:0;overflow:auto;padding:15px 15px 20px;scrollbar-width:thin;scrollbar-color:#26596d transparent}
.sidebar{border-right:1px solid #24536d;box-shadow:inset 0 1px #2e65802e,0 10px 24px #0006,0 0 19px #0f8eb211}
.sidebar{display:flex;flex-direction:column;overflow:hidden}
.atlas-sidebar-scroll{flex:1 1 auto;overflow-y:auto;min-height:0;padding-right:3px;scrollbar-width:thin;scrollbar-color:#2a617b transparent}
.sidebar>.atlas-mini-wrapper{flex:0 0 auto;margin:9px 0 0!important}
@media(max-width:850px){.sidebar{max-height:580px!important}}
@media(max-width:600px){.sidebar{max-height:none!important}.atlas-sidebar-scroll{max-height:480px}}
.inspector{border-left:1px solid #24536d;box-shadow:inset 0 1px #659ec42e,0 10px 24px #0006,0 0 20px #a92dcc12}
.sectionhead,.atlas-mini-heading{font-family:var(--mono);font-size:10px;letter-spacing:.15em;color:#72dce9;margin-bottom:10px}
.sidebar .sectionhead:first-child{font-size:10px;color:#abbcd1;margin-bottom:7px}
.sidebar .project{border:0;background:transparent;border-radius:0;box-shadow:none;margin:0 0 8px;padding:0 0 9px;border-bottom:1px solid #27536d}
.projecttitle{font-size:17px;font-weight:680;letter-spacing:-.03em}
.projectmeta{font-size:10px;margin-top:5px}
.projectmeta .chip{padding:3px 6px;color:#b6f7dd;border-color:#287b66;background:#103b3c}
.serverpanel{padding:8px 0!important;background:transparent;border:0;border-bottom:1px solid #1f4055;border-radius:0;margin-bottom:12px}
.serverpanel .sectionhead{display:none}
.serverpanel .input{height:34px;min-height:34px;background:#081727;border-color:#2a526c}
.serverpanel .fineprint{font-size:10px;margin-top:6px!important}
.serverpanel .fineprint:last-child{display:none!important}
.atlas-side-action{padding:7px 9px!important}
.atlas-side-nav{margin-bottom:7px!important}
.atlas-kbd-hint{display:none}
.atlas-mini-wrapper{padding:7px!important;margin-top:7px!important}
.atlas-mini-wrapper .atlas-minimap{height:112px!important}
.typecount{padding:3px!important}
.atlas-side-nav{display:grid;gap:3px;margin:2px 0 14px}
.atlas-side-action{display:flex;align-items:center;width:100%;padding:9px 10px;gap:11px;border:1px solid transparent;border-radius:5px;background:none;color:#bfd1e3;text-align:left;cursor:pointer;font:600 12px/1.15 system-ui}
.atlas-side-action svg{flex:none;opacity:.95}
.atlas-side-action span:nth-child(2){flex:1}
.atlas-side-action small{font:600 11px var(--mono);color:#b7d4e4}
.atlas-side-action.active,.atlas-side-action:hover{color:#dffbff;background:linear-gradient(90deg,#0a56665c,#0c284260);border-color:#159eb5;box-shadow:inset 2px 0 #35eaff,0 0 12px #1adcea14}
.atlas-side-action.active svg{color:#1df3f6;filter:drop-shadow(0 0 5px #00d9f2a6)}
.sidebar .sectionhead:has(+ #search){margin-top:14px}
#search{min-height:36px}
.atlas-filter .input{min-height:33px}
.atlas-kbd-hint{color:#7393b1;font-size:9px}
.entitylist{max-height:150px;overflow-y:auto;margin-bottom:9px}
.entitybutton{padding:7px 8px}
#typeCounts{display:grid;gap:0}
.typecount{padding:4px 3px;border-bottom:1px solid #233e506b}
.typecount .dot{box-shadow:0 0 8px currentColor}
.atlas-health{display:none}
.atlas-mini-wrapper{margin:13px 0 10px;background:linear-gradient(145deg,#081e30,#091425);border:1px solid #27637d;border-radius:7px;padding:9px;box-shadow:inset 0 0 12px #087ca512}
.atlas-mini-wrapper .atlas-minimap{height:130px;background:#061627;border:1px solid #23627a}
.canvaswrap{position:relative;background:radial-gradient(ellipse at 48% 46%,#0a2231 0%,#071a2b 58%,#061425 100%);border:1px solid #245873;border-radius:10px;box-shadow:inset 0 0 30px #0007,0 0 19px #00b9de14;overflow:hidden;isolation:isolate}
.canvaswrap:after{content:'';position:absolute;inset:0;background-image:linear-gradient(#1789bb10 1px,transparent 1px),linear-gradient(90deg,#1789bb10 1px,transparent 1px);background-size:30px 30px;pointer-events:none;opacity:.8;z-index:0}
.atlas-world-map{position:absolute;inset:48px 6px 34px;pointer-events:none;z-index:0;opacity:.4;mix-blend-mode:screen;filter:drop-shadow(0 0 8px #008fca16)}
.atlas-world-map svg{width:100%;height:100%;display:block}
#graph{position:relative;z-index:1}
.atlas-stage-head{height:49px;padding:0 11px;background:linear-gradient(180deg,#0a1a2cf2,#0a1b2cdd);border-bottom:1px solid #2a5670;z-index:3}
.atlas-stage-name{font-size:12px;max-width:26vw}
.atlas-stage-sub{display:none}
.atlas-stage-right{gap:6px}
.atlas-stage-right .button{padding:6px 8px;min-height:30px;font-size:10px;background:#0f263b;border-color:#2b5a76}
.atlas-stage-right .button:hover{border-color:#2bd8e9;box-shadow:0 0 12px #22a7d82b}
.atlas-stage-layout{background:#091b2d;width:145px!important;min-height:31px}
.atlas-hud{position:absolute;top:auto;left:13px;bottom:12px;right:12px;z-index:3;flex-direction:row;align-items:center;justify-content:space-between;gap:8px;background:#081b2de8;border:1px solid #28536b;border-radius:6px;min-height:32px;padding:4px 10px;backdrop-filter:blur(6px)}
.hud-legend{display:flex;justify-content:flex-start;gap:14px;order:0;font-size:10px;color:#b7c9db}
.hud-status{order:1;background:none;border:0;padding:2px;font-size:9px;color:#74bcd1;max-width:32%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hud-dash{background:#24e1ed;box-shadow:0 0 7px #00dbe8}
.hud-dash.probable{background:#c277ea;box-shadow:0 0 7px #bd5be7}
.hud-dash.unverified{background:repeating-linear-gradient(90deg,#dba4e0 0px,#dba4e0 4px,transparent 4px,transparent 7px);box-shadow:none}
.canvasfoot{display:none}
.zoomtools{z-index:3;bottom:54px;right:12px}
.zoomtools button{border-color:#29627f;background:#0b2136;color:#c6eaff}
.zoomtools button:hover{border-color:#48edfa;color:#f5ffff;box-shadow:0 0 9px #10ddf53b}
.atlas-inspector-hero{display:flex;align-items:center;gap:11px;min-height:57px;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid #23465c}
.atlas-hero-icon{width:43px;height:43px;display:grid;place-items:center;flex:none;border-radius:50%;font:700 18px var(--mono);background:radial-gradient(circle,#10445d,#071b2e);border:1px solid #2addf2;color:#a8faff;box-shadow:0 0 13px #05cfea52,inset 0 0 10px #068aad3c}
.atlas-hero-label{font-size:17px;font-weight:690;line-height:1.2;overflow-wrap:anywhere;letter-spacing:-.02em}
.atlas-hero-type{font:10px var(--mono);text-transform:uppercase;letter-spacing:.15em;color:#a3c4d6;margin-top:5px}
.inspector>.sectionhead:first-child{display:none}
.atlas-inspect-tabs{margin:0 0 12px;border-bottom:1px solid #24516a}
.atlas-inspect-tabs button{padding:10px 3px;font-size:11px}
.atlas-inspect-tabs button.active{border-bottom-color:#26e8f0;color:white;text-shadow:0 0 7px #06ccefbb;background:linear-gradient(180deg,transparent,#0a607c34)}
.atlas-details-panel .detailtop{display:none}
.atlas-details-panel .fieldlabel{font-size:10px;letter-spacing:.04em;color:#a5c1d6;text-transform:none;margin-bottom:3px}
.atlas-details-panel .detailvalue{border-bottom:1px solid #254052;padding-bottom:9px;margin-bottom:9px;color:#eef7ff;font-size:12px;line-height:1.45}
.atlas-details-panel>.sectionhead{margin-top:13px}
.atlas-details-panel .relation{padding:8px 0}
.atlas-evidence-card,.atlas-related-card{border:1px solid #245d76;border-radius:7px;background:linear-gradient(145deg,#0a2535,#0a1a2b);padding:11px 12px;margin:12px 0;box-shadow:inset 0 0 9px #27d1ea09}
.atlas-research-tools{border:1px solid #28516b;border-radius:7px;background:#081a2b;margin:10px 0;padding:9px 12px}
.atlas-research-tools[hidden]{display:none}
.atlas-research-tools>summary{cursor:pointer;color:#9bc6dc;font-size:11px;font-weight:600}
.atlas-research-tools[open]>summary{color:#64eff3;margin-bottom:12px}
.atlas-research-tools .actionrow{flex-wrap:wrap}
.atlas-research-tools .button{font-size:11px}
.atlas-details-panel .detailvalue{max-height:60px;overflow-y:auto}
.atlas-evidence-title,.atlas-actions-title{font:700 10px var(--mono);letter-spacing:.14em;text-transform:uppercase;color:#65e7ee;margin-bottom:10px}
.atlas-evidence-row{display:flex;align-items:center;gap:14px}
.atlas-evidence-ring{--coverage:0%;width:67px;height:67px;border-radius:50%;background:conic-gradient(#18dce8 var(--coverage),#17374c var(--coverage));position:relative;flex:none;display:grid;place-items:center;box-shadow:0 0 14px #1ed5e522}
.atlas-evidence-ring:before{content:'';position:absolute;inset:9px;background:#091c2c;border-radius:50%}
.atlas-evidence-ring strong{font:700 16px var(--mono);position:relative;z-index:1;color:#e6fbff}
.atlas-evidence-copy{font-size:11px;line-height:1.55;color:#d4e4f1}
.atlas-evidence-copy small{display:block;font-size:10px;color:#83a6ba;margin-top:5px}
.atlas-related-card{margin:10px 0}
.atlas-action-button{display:flex;gap:9px;align-items:center;width:100%;min-height:32px;background:transparent;border:0;border-top:1px solid #28526b;color:#cfdeee;font-size:11px;text-align:left;cursor:pointer;padding:7px 3px}
.atlas-action-button:hover{color:#e8feff;background:#12344b}
.atlas-action-button svg{color:#37d9e9}
.atlas-action-button span{flex:1}
.atlas-action-button .atlas-action-arrow{color:#85adc5}
.atlas-bottom{background:#050e19;border-top:0;gap:9px;padding:9px 10px 12px;grid-template-columns:1fr 1.15fr 1.15fr 1.35fr}
.atlas-tile{background:linear-gradient(145deg,#0d2233,#0a1829);border-color:#28566d;border-radius:9px;box-shadow:inset 0 1px #62a0b61c,0 0 12px #00adcd0b}
.atlas-tile:last-child{border-color:#634678;box-shadow:0 0 12px #b748be13}
.atlas-tile-head{padding:10px 13px;color:#c0eaf5;font-size:10px;border-color:#25546f}
.atlas-tile-body{padding:11px 13px;font-size:11px}
.atlas-kv{line-height:1.7}
.atlas-kv b{color:#f1fbff}
.atlas-donut{width:98px;height:98px;filter:drop-shadow(0 0 9px #15badb34)}
.atlas-donut:after{inset:18px;background:#0b2033}
.atlas-type-grid{grid-template-columns:104px 1fr;gap:10px}
.atlas-confidence-bar div{box-shadow:0 0 10px #17cbdf35}
.atlas-confidence-row:nth-child(2) .atlas-confidence-bar div{box-shadow:0 0 10px #a65edc55}
.atlas-history-marker{background:#16e4f4;border-color:#a3faff;box-shadow:0 0 10px #00e4f7}
.atlas-modal-heading{color:#d7f6ff}
.modal{border:1px solid #316d85;box-shadow:0 30px 90px #000c,0 0 36px #28daeb18}
.button:focus-visible,.atlas-side-action:focus-visible,.atlas-action-button:focus-visible,.atlas-primary-nav button:focus-visible{outline:2px solid #6af8ff;outline-offset:2px}
@media(max-width:1500px){.workspace{grid-template-columns:245px minmax(0,1fr) 290px}.brand{min-width:215px}.atlas-primary-nav button{padding:0 9px}.top{padding:0 12px;gap:8px}.atlas-bottom{grid-template-columns:1fr 1.05fr 1.08fr 1.15fr}.atlas-stage-name{max-width:180px}}
@media(max-width:1150px){.app{height:100vh;grid-template-rows:auto minmax(450px,1fr) 200px}.top{min-height:65px;height:auto}.workspace{grid-template-columns:210px minmax(0,1fr) 250px}.atlas-stage-right .button{display:none}.atlas-hud{bottom:10px}}
@media(max-width:850px){.app{height:auto;min-height:100vh;display:flex;flex-direction:column}.top{height:auto}.workspace{display:grid;grid-template-columns:minmax(0,1fr) 270px;grid-template-rows:minmax(440px,55vh) auto}.canvaswrap{grid-column:1/-1;grid-row:1;min-height:440px}.sidebar{grid-column:1;grid-row:2;max-height:550px}.inspector{grid-column:2;grid-row:2;max-height:550px;border:1px solid #24536d}.atlas-bottom{grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:minmax(175px,auto)}.atlas-world-map{inset:50px 0 30px}}
@media(max-width:600px){.top{padding:10px 12px;gap:6px}.brand{min-width:0}.atlas-primary-nav{width:100%;height:44px;flex:none;overflow-x:auto}.topbar{display:flex;flex-wrap:wrap;gap:5px}.atlas-command-trigger{min-width:115px}.workspace{display:flex;flex-direction:column;padding:7px}.canvaswrap{height:485px;min-height:485px;max-height:485px;order:1}.sidebar{order:2;max-height:none;overflow:visible}.inspector{order:3;max-height:none;overflow:visible}.atlas-stage-head{height:49px;padding:0 8px}.atlas-stage-name{max-width:35vw;font-size:10px}.atlas-stage-layout{max-width:140px!important}.atlas-hud{left:7px;right:7px;padding:5px;bottom:7px}.hud-legend{gap:6px;font-size:8px}.hud-status{display:none}.zoomtools{bottom:52px;right:7px}.atlas-mini-wrapper .atlas-minimap{height:140px}.atlas-bottom{display:grid;grid-template-columns:1fr;grid-auto-rows:minmax(160px,auto)}.atlas-world-map{opacity:.25}.sidebar>.atlas-mini-wrapper{display:none}}
@media(prefers-reduced-motion:reduce){.atlas-hero-icon,.atlas-primary-nav button{animation:none!important;transition:none!important}}
'''
assert html.count('</style>')==1
html=html.replace('</style>', css+'\n</style>')
path.write_text(html)
html = path.read_text()
script = r'''
// ── v0.10 Luminous Intelligence: high-fidelity workbench ───────────────
const atlasLuminousWorld=document.createElement('div');atlasLuminousWorld.className='atlas-world-map';atlasLuminousWorld.setAttribute('aria-hidden','true');
atlasLuminousWorld.innerHTML=`<svg viewBox="0 0 1200 640" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet"><defs><pattern id="world-dots" width="8" height="8" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.45" fill="#1683ad"/></pattern></defs>
<path d="M80 110 L138 70 195 58 235 87 259 131 216 162 205 207 174 224 164 273 126 286 99 249 83 198 63 162 Z M200 253 L233 266 243 315 224 373 205 398 191 471 166 496 148 451 157 407 137 365 148 309 Z M300 83 L354 66 382 99 365 133 341 136 318 126 Z M470 116 L518 74 610 60 668 81 716 62 791 73 840 96 920 85 986 116 1048 115 1092 171 1068 209 1005 220 960 258 893 247 853 208 812 222 774 198 715 215 672 188 620 205 588 182 536 187 496 168 Z M553 221 L619 227 656 273 632 323 611 395 573 453 546 444 513 362 526 299 Z M944 375 L1008 352 1068 379 1092 427 1062 474 999 479 953 444 Z M1103 511 L1128 506 1137 525 1107 534 Z" fill="url(#world-dots)" opacity=".86"/><circle cx="622" cy="326" r="215" fill="none" stroke="#1388b6" opacity=".2" stroke-width="1"/><circle cx="622" cy="326" r="300" fill="none" stroke="#1388b6" opacity=".1" stroke-width="1"/></svg>`;
$('canvaswrap').insertBefore(atlasLuminousWorld,$('graph'));
// Top-level navigation uses real, already-supported features.
atlasNav.replaceChildren();
const atlasNavActions=[
 ['⌘','Graph',()=>{fit();$('graph').focus()}],
 ['▱','Evidence',()=>evidenceButton.click()],
 ['✧','AI Assistant',()=>aiButton.click()],
 ['⟡','Transforms',()=>{if(selected?.kind==='node'){$('details').scrollIntoView({block:'nearest'});toast('Select a passive transform from the entity inspector.')}else{toast('Select an entity to run a research transform.')}}],
 ['⇩','Exports',()=>$('exportJson').click()]
];
for(const [glyph,label,fn] of atlasNavActions){const b=document.createElement('button');b.type='button';b.textContent=glyph+'  '+label;if(label==='Graph'){b.className='active';b.setAttribute('aria-current','page')}b.onclick=fn;atlasNav.append(b)}
// Preserve the existing export and review buttons but keep the top bar visually quiet.
evidenceButton.classList.add('atlas-utility-only');aiButton.classList.add('atlas-utility-only');
const atlasBrandCaption=document.querySelector('.brandsub');atlasBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.10';
atlasCmdButton.innerHTML='⌕  Command palette… <kbd>⌘ K</kbd>';

const atlasSideNav=document.createElement('section');atlasSideNav.className='atlas-side-nav';atlasSideNav.setAttribute('aria-label','Investigation sections');
const atlasNavCounts={};
function atlasIcon(name,size=17){const NS='http://www.w3.org/2000/svg';const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width',size);svg.setAttribute('height',size);svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.6');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
 const paths={entity:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',relationship:'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="8" r="2"/><circle cx="8" cy="19" r="2"/><path d="M7 6l10 2M18 10L9 17M6 7l2 10"/>',evidence:'<path d="M12 2l8 4v6c0 5-4 8-8 10C8 20 4 17 4 12V6z"/><path d="m9 12 2 2 4-4"/>',source:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',arrow:'<path d="m9 6 6 6-6 6"/>'};svg.innerHTML=paths[name]||paths.source;return svg}
for(const [key,label,iconName,callback] of [
 ['entities','Entities','entity',()=>{$('search').focus();$('search').select()}],
 ['relationships','Relationships','relationship',()=>{if(selected?.kind==='node')atlasSwitchTab('connections');else fit();toast('Select a node to inspect its relationships.')}],
 ['evidence','Evidence','evidence',()=>evidenceButton.click()],
 ['sources','Sources','source',()=>{if(selected)atlasSwitchTab('evidence');else evidenceButton.click()}]
]){const b=document.createElement('button');b.className='atlas-side-action'+(key==='entities'?' active':'');b.type='button';b.append(atlasIcon(iconName),document.createElement('span'),document.createElement('small'));b.children[1].textContent=label;b.children[2].textContent='—';b.onclick=()=>{for(const item of atlasSideNav.children)item.classList.remove('active');b.classList.add('active');callback()};atlasSideNav.append(b);atlasNavCounts[key]=b.children[2]}
document.querySelector('.sidebar .project').insertAdjacentElement('afterend',atlasSideNav);
const atlasCounts=$('typeCounts');const atlasTypesHeading=atlasCounts.previousElementSibling;const atlasTypeAnchor=$('entityList');
if(atlasTypesHeading?.classList.contains('sectionhead'))atlasTypeAnchor.insertAdjacentElement('beforebegin',atlasTypesHeading);
atlasTypeAnchor.insertAdjacentElement('beforebegin',atlasCounts);
atlasCounts.insertAdjacentElement('afterend',atlasOverview);
// Give the minimap a persistent footer while investigative controls scroll independently.
const atlasSidebar=document.querySelector('.sidebar');const atlasSidebarScroll=document.createElement('div');atlasSidebarScroll.className='atlas-sidebar-scroll';
for(const child of [...atlasSidebar.children])if(child!==atlasOverview)atlasSidebarScroll.append(child);atlasSidebar.replaceChildren(atlasSidebarScroll,atlasOverview);
const atlasGraphTypeLabel=document.createElement('span');atlasGraphTypeLabel.className='atlas-toolbar-label';atlasGraphTypeLabel.textContent='◇ Network';atlasStageLeft.insertAdjacentElement('afterbegin',atlasGraphTypeLabel);
const atlasDisplayMode=atlasStageRight.querySelector('#atlasLayout');for(const opt of atlasDisplayMode.options){if(opt.value==='manual')opt.textContent='Layout: Manual';else opt.textContent='Layout: '+opt.textContent.replace(' layout','')}
// Update the network stage controls; the underlying actions remain the original app handlers.
const atlasStageZoomOut=document.createElement('button');atlasStageZoomOut.type='button';atlasStageZoomOut.className='button';atlasStageZoomOut.textContent='−';atlasStageZoomOut.title='Zoom out';atlasStageZoomOut.onclick=()=>zoom(.84);
const atlasStageZoomIn=document.createElement('button');atlasStageZoomIn.type='button';atlasStageZoomIn.className='button';atlasStageZoomIn.textContent='+';atlasStageZoomIn.title='Zoom in';atlasStageZoomIn.onclick=()=>zoom(1.2);
atlasStageRight.prepend(atlasStageZoomOut,atlasStageZoomIn);

const atlasHero=document.createElement('section');atlasHero.className='atlas-inspector-hero';
atlasHero.innerHTML='<div id="atlasHeroIcon" class="atlas-hero-icon">◇</div><div><div id="atlasHeroName" class="atlas-hero-label">Select an entity</div><div id="atlasHeroType" class="atlas-hero-type">Investigate the network</div></div>';
atlasInspectorTabs.insertAdjacentElement('beforebegin',atlasHero);
const atlasRightCoverage=document.createElement('section');atlasRightCoverage.className='atlas-evidence-card';
atlasRightCoverage.innerHTML='<div class="atlas-evidence-title">Evidence coverage <span title="Sourced means a citation or URL is recorded; it does not verify a claim.">ⓘ</span></div><div class="atlas-evidence-row"><div class="atlas-evidence-ring" id="atlasRightRing"><strong id="atlasRightPercent">—</strong></div><div class="atlas-evidence-copy" id="atlasRightCoverageLabel">Select a node to see its supported relationships.<small>Coverage counts citations and URLs, not truth.</small></div></div>';
const atlasRelatedActions=document.createElement('section');atlasRelatedActions.className='atlas-related-card';atlasRelatedActions.innerHTML='<div class="atlas-actions-title">Related actions</div>';
const atlasResearchTools=document.createElement('details');atlasResearchTools.id='atlasResearchTools';atlasResearchTools.className='atlas-research-tools';atlasResearchTools.innerHTML='<summary>Research transforms &amp; advanced actions</summary><div class="atlas-research-tools-inner"></div>';
for(const [label,glyph,func] of [
 ['View supporting evidence','evidence',()=>{if(selected)atlasSwitchTab('evidence');else evidenceButton.click()}],
 ['Run AI research analysis','source',()=>aiButton.click()],
 ['Find related entities','relationship',()=>{if(selected)atlasSwitchTab('connections');else toast('Select an entity first.')}],
 ['Run passive research transforms','source',()=>{if(selected?.kind==='node'){atlasResearchTools.open=true;atlasResearchTools.scrollIntoView({block:'nearest'});}else toast('Select an entity to run research transforms.')}],
 ['Add relationship','relationship',()=>$('addEdge').click()],
 ['Edit selected entity','entity',()=>{if(selected?.kind==='node')openModal('entity',selected.id);else toast('Select an entity to edit.')}]
]){const b=document.createElement('button');b.type='button';b.className='atlas-action-button';b.append(atlasIcon(glyph,15),document.createElement('span'));b.lastChild.textContent=label;b.append(atlasIcon('arrow',14));b.onclick=func;atlasRelatedActions.append(b)}
atlasLinksPanel.insertAdjacentElement('afterend',atlasRightCoverage);atlasRightCoverage.insertAdjacentElement('afterend',atlasRelatedActions);atlasRelatedActions.insertAdjacentElement('afterend',atlasResearchTools);
function atlasLuminousRenderSidebar(){
 const edges=project.edges||[],nodes=project.nodes||[],sourced=edges.filter(e=>String(e.citation||'').trim()||String(e.url||'').trim());
 atlasNavCounts.entities.textContent=String(nodes.length);atlasNavCounts.relationships.textContent=String(edges.length);atlasNavCounts.evidence.textContent=String(sourced.length);
 const citations=new Set([...edges,...nodes].map(e=>String(e.url||e.citation||'').trim()).filter(Boolean));atlasNavCounts.sources.textContent=String(citations.size);
 const list=[...atlasCounts.children];list.sort((a,b)=>Number(b.lastChild?.textContent||0)-Number(a.lastChild?.textContent||0));
 for(const row of list){const value=Number(row.lastChild?.textContent||0);row.hidden=value===0;const label=row.firstChild?.textContent?.trim();if(!label)continue;
  row.title='Filter to '+label;row.setAttribute('role','button');row.setAttribute('tabindex','0');row.style.cursor='pointer';
  row.onclick=()=>{atlasTypeSelect.value=label;atlasTypeSelect.dispatchEvent(new Event('change',{bubbles:true}))};row.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();row.click()}};
  atlasCounts.append(row)
 }
}
function atlasLuminousUpdateInspector(){
 const atlasRoot=$('details'), atlasChildren=[...atlasRoot.children], atlasActionsStart=atlasChildren.findIndex(v=>v.classList?.contains('actionrow'));
 const toolsInner=atlasResearchTools.querySelector('.atlas-research-tools-inner');toolsInner.replaceChildren();
 if(atlasActionsStart>=0)for(const el of atlasChildren.slice(atlasActionsStart))toolsInner.append(el);
 atlasResearchTools.hidden=atlasActionsStart<0;
 const n=selected?.kind==='node'?project.nodes.find(x=>x.id===selected.id):null;
 const e=selected?.kind==='edge'?project.edges.find(x=>x.id===selected.id):null;
 $('atlasHeroName').textContent=n?.label||e?.label||'Select an entity';
 $('atlasHeroType').textContent=n?.type|| (e?'Relationship · '+(e.confidence||'Unverified'):'Investigate the network');
 $('atlasHeroIcon').textContent=n?SYMBOL[n.type]:e?'↗':'◇';
 const subset=n?project.edges.filter(x=>x.source===n.id||x.target===n.id):e?[e]:project.edges;
 const sourced=subset.filter(x=>String(x.citation||'').trim()||String(x.url||'').trim()).length;
 const rate=subset.length?Math.round(sourced*100/subset.length):0;
 $('atlasRightPercent').textContent=subset.length?rate+'%':'—';
 $('atlasRightRing').style.setProperty('--coverage',rate+'%');
 $('atlasRightCoverageLabel').replaceChildren();
 const head=document.createTextNode(subset.length?`${sourced} of ${subset.length} relationships have supporting sources`:'No relationships to evaluate');
 const small=document.createElement('small');small.textContent='Coverage measures documentation, not correctness.';$('atlasRightCoverageLabel').append(head,small);
}
const atlasLuminousOldRender=renderUI;
renderUI=function(){atlasLuminousOldRender();atlasLuminousRenderSidebar();atlasLuminousUpdateInspector()};

function atlasDrawIcon(type,x,y){
 const person=()=>{ctx.beginPath();ctx.arc(0,-5,5.5,0,Math.PI*2);ctx.stroke();ctx.beginPath();ctx.moveTo(-11,10);ctx.quadraticCurveTo(-10,0,0,1);ctx.quadraticCurveTo(10,0,11,10);ctx.stroke()};
 const building=()=>{ctx.strokeRect(-8,-10,16,21);ctx.beginPath();ctx.moveTo(-12,11);ctx.lineTo(12,11);for(let a=-4;a<=4;a+=8){ctx.moveTo(a,-6);ctx.lineTo(a,-3);ctx.moveTo(a,1);ctx.lineTo(a,4)}ctx.moveTo(0,11);ctx.lineTo(0,7);ctx.stroke()};
 const globe=()=>{ctx.beginPath();ctx.arc(0,0,11,0,Math.PI*2);ctx.moveTo(-11,0);ctx.lineTo(11,0);ctx.moveTo(0,-11);ctx.bezierCurveTo(-8,-5,-8,5,0,11);ctx.bezierCurveTo(8,5,8,-5,0,-11);ctx.stroke()};
 const mail=()=>{ctx.strokeRect(-12,-8,24,16);ctx.beginPath();ctx.moveTo(-12,-8);ctx.lineTo(0,1);ctx.lineTo(12,-8);ctx.stroke()};
 const server=()=>{ctx.strokeRect(-10,-10,20,7);ctx.strokeRect(-10,2,20,7);for(const p of [-6,-2]){ctx.beginPath();ctx.arc(6,p,1,0,Math.PI*2);ctx.fill()}};
 const doc=()=>{ctx.beginPath();ctx.moveTo(-8,-11);ctx.lineTo(5,-11);ctx.lineTo(9,-7);ctx.lineTo(9,11);ctx.lineTo(-8,11);ctx.closePath();ctx.stroke();ctx.beginPath();ctx.moveTo(-3,-3);ctx.lineTo(5,-3);ctx.moveTo(-3,2);ctx.lineTo(5,2);ctx.stroke()};
 const pin=()=>{ctx.beginPath();ctx.moveTo(0,12);ctx.bezierCurveTo(-14,-4,-9,-11,0,-11);ctx.bezierCurveTo(9,-11,14,-4,0,12);ctx.stroke();ctx.beginPath();ctx.arc(0,-3,3,0,Math.PI*2);ctx.stroke()};
 ctx.save();ctx.translate(x,y);ctx.scale(1.18,1.18);ctx.lineWidth=1.7;ctx.lineCap='round';ctx.lineJoin='round';
 (type==='Person'?person:['Organization'].includes(type)?building:['Domain','Website'].includes(type)?globe:type==='Email'?mail:type==='IP Address'?server:['Place'].includes(type)?pin:doc)();ctx.restore()
}
const atlasPriorDraw=draw;
draw=function(){
 if(!ctx)return;ctx.clearRect(0,0,stage.w,stage.h);
 ctx.save();ctx.translate(view.x,view.y);ctx.scale(view.scale,view.scale);
 const nodeMap=new Map(project.nodes.map(n=>[n.id,n]));
 // Draw connections underneath nodes, using analyst-selected confidence levels.
 for(const edge of project.edges){const a=nodeMap.get(edge.source),b=nodeMap.get(edge.target);if(!a||!b)continue;
  const chosen=selected?.kind==='edge'&&selected.id===edge.id;
  const isUnverified=edge.confidence==='Unverified';const col=edge.confidence==='Documented'?'#2be5ee':edge.confidence==='Probable'?'#cb79ec':'#a7afd6';
  const dx=b.x-a.x,dy=b.y-a.y,dist=Math.hypot(dx,dy)||1,ux=dx/dist,uy=dy/dist;
  const sx=a.x+ux*34,sy=a.y-11+uy*25,ex=b.x-ux*34,ey=b.y-11-uy*25;
  ctx.save();ctx.lineWidth=chosen?2.7:1.55;ctx.strokeStyle=chosen?'#f0ffff':col;ctx.shadowBlur=chosen?19:11;ctx.shadowColor=col;ctx.globalAlpha=chosen?1:.85;ctx.setLineDash(isUnverified?[6,6]:[]);ctx.beginPath();ctx.moveTo(sx,sy);ctx.lineTo(ex,ey);ctx.stroke();ctx.setLineDash([]);ctx.restore();
  const mx=(a.x+b.x)/2,my=(a.y+b.y)/2-10;ctx.font='500 10px system-ui';const name=edge.label.length>22?edge.label.slice(0,21)+'…':edge.label;const tw=ctx.measureText(name).width+18;
  ctx.save();ctx.shadowColor=chosen?col:'#020812';ctx.shadowBlur=chosen?11:5;roundRect(mx-tw/2,my-12,tw,24,6);ctx.fillStyle=chosen?'#163e51eb':'#07192bea';ctx.fill();ctx.shadowBlur=0;ctx.strokeStyle=chosen?'#92faff':col+'9b';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle=chosen?'#f6ffff':'#d5e6f5';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(name,mx,my);ctx.restore();
 }
 for(const n of project.nodes){const selectedNode=selected?.kind==='node'&&selected.id===n.id;const color=n.type==='Person'?'#e68aef':TYPES[n.type]||'#31d5eb';const radius=selectedNode?36:28;
  ctx.save();ctx.shadowColor=color;ctx.shadowBlur=selectedNode?47:22;ctx.fillStyle='#081b2ddf';ctx.beginPath();ctx.arc(n.x,n.y-12,radius,0,Math.PI*2);ctx.fill();ctx.lineWidth=selectedNode?2.7:1.65;ctx.strokeStyle=selectedNode?'#fcdeff':color;ctx.stroke();
  ctx.shadowBlur=0;ctx.beginPath();ctx.arc(n.x,n.y-12,radius-5,0,Math.PI*2);ctx.fillStyle=selectedNode?'#521e57b5':'#0c314552';ctx.fill();ctx.globalAlpha=selectedNode?1:.98;ctx.strokeStyle=selectedNode?'#ffd0f9':color;ctx.fillStyle=color;atlasDrawIcon(n.type,n.x,n.y-12);
  ctx.globalAlpha=1;let label=n.label;ctx.font=(selectedNode?'700 ':'600 ')+'14px system-ui';while(ctx.measureText(label).width>166&&label.length>1)label=label.slice(0,-1);if(label!==n.label)label+='…';const nameWidth=Math.max(87,Math.min(194,ctx.measureText(label).width+22));
  roundRect(n.x-nameWidth/2,n.y+18,nameWidth,29,6);ctx.fillStyle=selectedNode?'#1b1a36f3':'#071c2df0';ctx.shadowColor=selectedNode?color:'#000';ctx.shadowBlur=selectedNode?15:5;ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=1;ctx.strokeStyle=selectedNode?color:'#3c6685';ctx.stroke();ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#f0faff';ctx.fillText(label,n.x,n.y+33);
  const badge=n.type.toUpperCase();ctx.font='700 10px ui-monospace,monospace';const bw=ctx.measureText(badge).width+18;roundRect(n.x-bw/2,n.y+50,bw,16,3);ctx.fillStyle='#061729';ctx.fill();ctx.strokeStyle=selectedNode?color:'#366883';ctx.lineWidth=.8;ctx.stroke();ctx.fillStyle=selectedNode?'#d8faff':'#a7c9df';ctx.fillText(badge,n.x,n.y+58);ctx.restore();
 }
 ctx.restore();
 const label=selected?.kind==='node'?nodeMap.get(selected.id)?.label:selected?.kind==='edge'?project.edges.find(e=>e.id===selected.id)?.label:null;
 $('atlasHudStatus').textContent=`${label||'NETWORK'} · ${Math.round(view.scale*100)}% ZOOM`;atlasRenderMinimap();
};
nodeAt=function(p){const w=world(p);return [...project.nodes].reverse().find(n=>Math.abs(w.x-n.x)<=98&&w.y>=n.y-54&&w.y<=n.y+74)};
'''
assert 'void initializeBackend();' in html
html=html.replace('void initializeBackend();',script+'\nvoid initializeBackend();')
path.write_text(html)
print('Applied luminous UI patch:',len(html),'bytes')
# These are invoked by top navigation and inspector actions; hide duplicate header buttons.
html=path.read_text().replace('</style>', '.atlas-utility-only{display:none!important}\n</style>')
path.write_text(html)
