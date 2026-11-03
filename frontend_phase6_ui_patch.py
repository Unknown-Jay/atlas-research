"""Phase 5.3: Atlas visual system + accessible investigation productivity tools.

Deliberately injected after the AI and evidence patches by make_frontend.py.
Does not change schemas, authentication, persistence, or research providers.
"""
from pathlib import Path

path = Path(__file__).parent / "app/static/index.html"
html = path.read_text()
assert 'v0.7' in html
html = html.replace('v0.7', 'v0.8')
assert html.count('void initializeBackend();') == 1

# Patch the sidebar's existing entity search rather than trying to hide nodes via CSS.
needle = "let matched=project.nodes.filter(n=>[n.label,n.type,n.description,n.citation].some(v=>String(v||'').toLowerCase().includes(q)));"
assert html.count(needle) == 1
html = html.replace(needle,
    "let matched=project.nodes.filter(n=>(atlasTypeFilterValue==='All'||n.type===atlasTypeFilterValue)&&[n.label,n.type,n.description,n.citation].some(v=>String(v||'').toLowerCase().includes(q)));"
)
# Selecting an entity from the navigator should take you to it in the graph.
needle = "btn.onclick=()=>select('node',n.id);list.append(btn)"
assert html.count(needle) == 1
html = html.replace(needle, "btn.onclick=()=>{select('node',n.id);atlasFocusNode(n)};list.append(btn)")
# Encode evidence confidence into the graph itself, not just the inspector.
needle = "ctx.strokeStyle=selectedEdge?'#a9f8e9':e.confidence==='Unverified'?'#62718490':'#678a9bb0';ctx.lineWidth=selectedEdge?2.5:1.6;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();"
assert html.count(needle) == 1
html = html.replace(needle,
    "ctx.strokeStyle=selectedEdge?'#affff2':e.confidence==='Unverified'?'#f5aa63ab':e.confidence==='Probable'?'#e8cc85b8':'#38bfc9b0';ctx.lineWidth=selectedEdge?2.6:1.7;ctx.setLineDash(e.confidence==='Unverified'?[6,5]:[]);ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.setLineDash([]);"
)
needle = "ctx.fillStyle=selectedEdge?'#27574f':'#142234'"
assert html.count(needle)==1
html=html.replace(needle, "ctx.fillStyle=selectedEdge?'#144348':'#0e1928'")
needle = "ctx.strokeStyle=selectedEdge?'#64b4a7':'#34485e'"
assert html.count(needle)==1
html=html.replace(needle, "ctx.strokeStyle=selectedEdge?'#6af1e0':'#354860'")
needle = "ctx.fillStyle=selectedEdge?'#dcfff6':'#abc1d3'"
assert html.count(needle)==1
html=html.replace(needle, "ctx.fillStyle=selectedEdge?'#e5fffc':'#bbcede'")
needle = "ctx.shadowColor=sel?'#52c6b050':'#00000038';ctx.shadowBlur=sel?22:12"
assert html.count(needle)==1
html=html.replace(needle,"ctx.shadowColor=sel?'#2eecdb78':'#00000070';ctx.shadowBlur=sel?28:14")
needle = "ctx.fillStyle=sel?'#243f4b':'#182839'"
assert html.count(needle)==1
html=html.replace(needle,"ctx.fillStyle=sel?'#153a45':'#101e30'")
needle = "ctx.strokeStyle=sel?'#91f0de':'#3a5269'"
assert html.count(needle)==1
html=html.replace(needle,"ctx.strokeStyle=sel?'#5cf6df':'#36516a'")

css=r'''
/* =============== ATLAS / NEON OPERATIONS — v0.8 =============== */
:root{
 --bg:#080e18;--panel:#0d1826;--panel2:#122236;--stroke:#263c50;
 --muted:#91a8ba;--ink:#e9f4fa;--accent:#4ee0d5;--accent2:#187f8a;
 --shadow:0 24px 70px rgba(0,0,0,.55);--warn:#e9b778;
 --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
html,body{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;letter-spacing:.01em}
body{background:var(--bg)}
.app{min-height:670px;grid-template-rows:76px minmax(0,1fr)}
.top{background:linear-gradient(115deg,#0c1928,#101c2c 60%,#0a1825);padding:0 20px;gap:18px;border-bottom:1px solid #2b5264;box-shadow:0 8px 30px #0004}
.top:before{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,#00d7cd,#2f769f 36%,transparent 77%);pointer-events:none}
.brand{min-width:244px;gap:12px}
.brandicon{width:45px;height:45px;border-radius:9px;background:linear-gradient(135deg,#093340,#0d1f33);border:1px solid #49c5c1;box-shadow:0 0 26px #18cbc72b;color:#e2fffb;position:relative}
.brandicon:after{content:'';position:absolute;left:-4px;bottom:5px;width:2px;height:18px;background:#48d6cf}
.brandstrong{font-size:17px;letter-spacing:.045em;font-weight:820}
.brandsub{font-family:var(--mono);font-size:10px;letter-spacing:.055em;color:#8eaec3}
.topbar{gap:7px}
.button{padding:9px 12px;border-radius:7px;background:#14273a;border:1px solid #355064;font-weight:600;box-shadow:inset 0 1px #ffffff08;transition:background .15s,border-color .15s,transform .15s}
.button:hover{background:#1c3548;border-color:#53a6b2}
.button:active{transform:translateY(1px)}
.button.primary{background:linear-gradient(135deg,#126d74,#145a67);color:#e9fffb;border-color:#38c5c2;box-shadow:0 0 20px #25e2d319}
.button.primary:hover{background:linear-gradient(135deg,#17868a,#116f75)}
.button.quiet{background:#101d2c;border-color:#32495f}
.button.danger{border-color:#8d4d54;color:#ffc4b5}
.sidebar,.inspector{background:linear-gradient(180deg,#101b2a,#0d1725 65%);scrollbar-color:#3c596c transparent}
.sidebar{border-right:1px solid #2b4355;padding:20px 16px 26px}
.inspector{border-left:1px solid #2b4355;padding:20px 18px 26px}
.workspace{grid-template-columns:280px minmax(0,1fr) 310px}
.sectionhead{color:#81e4dd;font:700 10px/1.5 var(--mono);letter-spacing:1.5px;margin:4px 0 11px}
.sectionhead:before{content:'// ';color:#456d79}
.project{background:linear-gradient(125deg,#142e3a,#122236);border:1px solid #356174;border-radius:9px;box-shadow:inset 3px 0 #37bab5; margin-bottom:18px}
.projecttitle{font-size:14px;overflow-wrap:anywhere}
.chip{font:700 10px var(--mono);color:#a7f7e6;background:#144644;border-radius:4px}
.serverpanel{margin:0 -2px 17px;padding:12px!important;background:#0b1928;border:1px solid #263d54;border-radius:8px}
.serverpanel .sectionhead{margin-top:0}
.input{background:#0a1422;border-color:#324f64;border-radius:7px;color:#e7f8fc;min-height:40px}
.input:hover{border-color:#49738a}.input:focus{border-color:#50dfd6;box-shadow:0 0 0 3px #15bcb820}
.input::placeholder{color:#7891a6}
.entitylist{max-height:min(330px,32vh);overflow:auto;padding:2px;scrollbar-color:#385c73 transparent}
.entitybutton{border-radius:6px;min-height:39px;padding:9px 10px;color:#c9dfed}
.entitybutton:hover,.entitybutton.active{background:#183645;border-color:#3e7a86}
.entitybutton.active{box-shadow:inset 2px 0 #56e3d2}
.dot{box-shadow:0 0 9px currentColor}
.stats{gap:34px;margin-top:18px}
.statvalue{font:750 24px/1.2 var(--mono);color:#e0fffa}
.statlabel{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.08em}
.typecount{font-size:12px}
.hr{background:#284056}
.canvaswrap{background:radial-gradient(ellipse at 48% 40%,#11263a 0%,#091524 55%,#07101b 100%)}
.canvaswrap:after{content:'';position:absolute;inset:0;pointer-events:none;opacity:.12;background:repeating-linear-gradient(0deg,transparent 0px,transparent 4px,#b4f6f7 5px,transparent 6px);mix-blend-mode:soft-light}
.canvashead{top:22px;left:24px;border-left:2px solid #50e5d8;padding-left:14px}
.canvashead h1{font-size:17px;font-weight:760;letter-spacing:.025em}
.canvashead p{font-family:var(--mono);color:#9ab5c9;font-size:10px}
.canvasfoot{bottom:18px;left:22px;background:#0d1b2de6;border-color:#355061;border-radius:6px;color:#8ea8bc;font:11px/1.5 var(--mono)}
.zoomtools{bottom:21px;right:22px;z-index:1}
.zoomtools button{border-radius:6px;background:#122738;border-color:#426578}
.detailtop{border-bottom:1px solid #2c4c60}
.largeicon{background:#173b46;border-radius:8px;border:1px solid #356679}
.detailname{font-size:18px;letter-spacing:.005em}
.fieldlabel{font-family:var(--mono);color:#7ecfca;letter-spacing:.1em}
.detailvalue{line-height:1.65}
.relation:hover{color:#70e9de}
.modal{background:linear-gradient(145deg,#101f31,#0c1727);border-color:#3b6175;border-radius:11px;box-shadow:0 30px 90px #000b}
.modaltitle{font-size:19px;letter-spacing:.02em}
.evidence-item,.evidence-tile,.ai-answer{background:#101e2e;border-color:#314e63}
.evidence-tile strong{color:#98f7e8}
.ai-output,.transformbody{scrollbar-color:#466a7a transparent}
.status{background:#143f48;border:1px solid #40bcb3;color:#e0fffa}
/* Investigation HUD: keep typography quiet and sources visible. */
.atlas-hud{position:absolute;top:22px;right:20px;z-index:1;pointer-events:none;display:flex;flex-direction:column;align-items:flex-end;gap:8px}
.hud-eyebrow{font:700 10px var(--mono);letter-spacing:1.5px;color:#6ed6d4}
.hud-status{background:#0b1c2bd9;border:1px solid #2b5562;border-radius:6px;padding:8px 10px;font:11px var(--mono);color:#c4deea;backdrop-filter:blur(8px)}
.hud-legend{display:flex;gap:11px;align-items:center;flex-wrap:wrap;justify-content:flex-end;font:10px var(--mono);color:#9bb4c5}
.hud-key{display:inline-flex;align-items:center;gap:5px}
.hud-dash{width:18px;height:2px;display:inline-block;background:#38bfc9}
.hud-dash.probable{background:#e8cc85}.hud-dash.unverified{background:repeating-linear-gradient(90deg,#f5aa63 0px,#f5aa63 4px,transparent 4px,transparent 7px)}
.atlas-minimap{position:absolute;right:22px;bottom:77px;width:185px;height:122px;border:1px solid #34586a;border-radius:7px;background:#071524e8;box-shadow:0 6px 24px #0008;z-index:1;overflow:hidden}
.atlas-minimap:before{content:'OVERVIEW';position:absolute;top:7px;left:9px;color:#91c6d0;font:700 9px var(--mono);letter-spacing:.12em;pointer-events:none}
.atlas-minimap canvas{width:100%;height:100%;cursor:crosshair}
.atlas-kbd-hint{font:10px var(--mono);color:#7997ab;padding:8px 0 0;line-height:1.6}
.atlas-filter{display:block;margin-top:9px}
.atlas-filter label{display:block;font:10px/1.4 var(--mono);color:#84b4c1;margin-bottom:5px;letter-spacing:.05em}
.atlas-filter .input{min-height:35px;padding:6px 9px}
.atlas-health{padding:13px;border:1px solid #285569;border-radius:8px;background:#0d2432;margin:15px 0}
.atlas-health-head{display:flex;justify-content:space-between;align-items:center;gap:10px;font:11px var(--mono);color:#b8e6df}
.atlas-health strong{color:#8cf0dc;font-size:14px}
.atlas-meter{height:6px;border-radius:10px;background:#253647;overflow:hidden;margin:9px 0 7px}
.atlas-meter-fill{height:100%;background:linear-gradient(90deg,#257e9b,#58e2d2);transition:width .15s}
.atlas-health-note{font:10px/1.5 var(--mono);color:#8aa8b8}
.atlas-command{width:min(570px,95vw);padding:18px}
.atlas-command .modalhead{margin-bottom:12px}
.atlas-command-list{margin-top:10px;display:grid;gap:4px;max-height:48vh;overflow:auto}
.atlas-command-item{width:100%;display:flex;align-items:center;justify-content:space-between;gap:12px;text-align:left;border:1px solid transparent;background:#142638;border-radius:6px;color:#d3e9f1;padding:11px}
.atlas-command-item:hover,.atlas-command-item:focus-visible{background:#173848;border-color:#33858b}
.atlas-command-item small{color:#8fb6c4;font:10px var(--mono)}
.atlas-command-trigger{font:11px var(--mono);padding:8px 9px!important}
.atlas-command-trigger kbd{color:#9cf6e3;background:#0e3541;border:1px solid #347a85;border-radius:4px;padding:2px 4px;font:10px var(--mono)}
.atlas-a11y{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
@media(max-width:1380px){.workspace{grid-template-columns:255px minmax(0,1fr) 285px}.brand{min-width:185px}.top{gap:12px}.topbar{gap:6px}.button{padding:8px 9px}}
@media(max-width:1150px){.top{padding:8px 14px;align-items:flex-start;flex-wrap:wrap}.app{grid-template-rows:auto minmax(0,1fr)}.brand{padding-top:6px}.topbar{min-width:65%}.workspace{grid-template-columns:225px minmax(0,1fr) 250px}.atlas-minimap{width:150px;height:95px}}
@media(max-width:850px){.workspace{grid-template-columns:210px minmax(0,1fr)}.inspector{grid-column:1/-1;border-left:0;border-top:1px solid var(--stroke);max-height:300px}.atlas-hud{top:15px;right:12px}.hud-legend{display:none}}
@media(max-width:650px){.app{height:auto;min-height:100vh}.workspace{display:flex;flex-direction:column}.sidebar{order:2;max-height:none}.canvaswrap{order:1;min-height:480px;height:480px}.inspector{order:3;max-height:none}.topbar{min-width:100%;justify-content:flex-start}.brand{min-width:100%}.atlas-minimap{display:none}.canvashead{top:13px;left:13px}.atlas-hud{right:13px;top:75px}.canvasfoot{left:10px;bottom:14px;right:10px;font-size:9px}.zoomtools{right:13px;bottom:67px}}
@media(max-width:650px){
 html,body{width:100%;min-width:0;overflow-x:hidden}
 .app{display:flex;flex-direction:column;width:100%;max-width:100vw;min-width:0}
 .top{width:100%;min-width:0;max-width:100%;flex:0 0 auto;padding:11px 12px;display:flex;flex-wrap:wrap;gap:9px}
 .topbar{width:100%;min-width:0;max-width:100%;flex:0 0 100%;gap:6px;justify-content:flex-start}
 .topbar .grow{display:none}
 .brand{width:100%;min-width:0}
 .workspace{width:100%;min-width:0;max-width:100%;flex:1 1 auto;display:flex;flex-direction:column}
 .sidebar,.inspector,.canvaswrap{width:100%;min-width:0;flex-shrink:0}
 .sidebar{overflow:visible;max-height:none;height:auto}
 .entitylist{max-height:270px;display:grid}
 .canvaswrap{height:470px;min-height:470px;max-height:470px}
 .button{padding:7px 9px;font-size:12px}
}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{transition-duration:.01ms!important;animation-duration:.01ms!important}}
'''
assert html.count('</style>') == 1
html = html.replace('</style>', css + '\n</style>')

script = r'''
// ============ Phase 5.3: navigation tools and evidence dashboard ============
let atlasTypeFilterValue='All';
const atlasTypeWrap=document.createElement('div');atlasTypeWrap.className='atlas-filter';
const atlasTypeLabel=document.createElement('label');atlasTypeLabel.setAttribute('for','atlasTypeFilter');atlasTypeLabel.textContent='FILTER ENTITY TYPE';
const atlasTypeSelect=document.createElement('select');atlasTypeSelect.id='atlasTypeFilter';atlasTypeSelect.className='input';
for(const type of ['All',...Object.keys(TYPES)]){const option=document.createElement('option');option.value=type;option.textContent=type==='All'?'All entity types':type;atlasTypeSelect.append(option)}
atlasTypeWrap.append(atlasTypeLabel,atlasTypeSelect);$('search').insertAdjacentElement('afterend',atlasTypeWrap);
atlasTypeSelect.onchange=()=>{atlasTypeFilterValue=atlasTypeSelect.value;renderUI()};
const atlasSearchHint=document.createElement('div');atlasSearchHint.className='atlas-kbd-hint';atlasSearchHint.textContent='/ Search entities  ·  ⌘/Ctrl K Actions  ·  F Fit graph';
atlasTypeWrap.insertAdjacentElement('afterend',atlasSearchHint);
const atlasHealth=document.createElement('section');atlasHealth.className='atlas-health';
atlasHealth.setAttribute('aria-label','Evidence coverage');
atlasHealth.innerHTML='<div class="atlas-health-head"><span>EVIDENCE COVERAGE</span><strong id="atlasCoverage">—</strong></div><div class="atlas-meter"><div class="atlas-meter-fill" id="atlasCoverageBar"></div></div><div class="atlas-health-note" id="atlasCoverageNote">Only cited relationships count as sourced.</div>';
document.querySelector('.stats').insertAdjacentElement('afterend',atlasHealth);
const atlasHud=document.createElement('div');atlasHud.className='atlas-hud';
atlasHud.innerHTML='<div class="hud-eyebrow">ATLAS // GRAPH ENGINE</div><div class="hud-status" id="atlasHudStatus">NETWORK · 100% ZOOM</div><div class="hud-legend" aria-label="Evidence confidence legend"><span class="hud-key"><i class="hud-dash"></i> Documented</span><span class="hud-key"><i class="hud-dash probable"></i> Probable</span><span class="hud-key"><i class="hud-dash unverified"></i> Unverified</span></div>';
$('canvaswrap').append(atlasHud);
const atlasMini=document.createElement('div');atlasMini.className='atlas-minimap';atlasMini.title='Click to navigate the network';
const atlasMiniCanvas=document.createElement('canvas');atlasMiniCanvas.setAttribute('aria-label','Graph overview minimap');
atlasMini.append(atlasMiniCanvas);$('canvaswrap').append(atlasMini);
const atlasMiniContext=atlasMiniCanvas.getContext('2d');
let atlasMiniMap=null;
function atlasRenderMinimap(){
 const bounds=atlasMiniCanvas.getBoundingClientRect();const w=Math.max(1,Math.round(bounds.width)),h=Math.max(1,Math.round(bounds.height));
 if(atlasMiniCanvas.width!==w||atlasMiniCanvas.height!==h){atlasMiniCanvas.width=w;atlasMiniCanvas.height=h}
 const c=atlasMiniContext;c.clearRect(0,0,w,h);c.fillStyle='#071522';c.fillRect(0,0,w,h);
 if(!project?.nodes?.length){atlasMiniMap=null;return}
 const minX=Math.min(...project.nodes.map(n=>n.x)),maxX=Math.max(...project.nodes.map(n=>n.x));
 const minY=Math.min(...project.nodes.map(n=>n.y)),maxY=Math.max(...project.nodes.map(n=>n.y));
 const pad=24,scale=Math.min((w-18)/Math.max(120,maxX-minX+2*pad),(h-36)/Math.max(120,maxY-minY+2*pad));
 const ox=(w-(maxX-minX)*scale)/2-minX*scale,oy=(h-(maxY-minY)*scale)/2-minY*scale+8;
 atlasMiniMap={scale,ox,oy};
 c.lineWidth=1;
 for(const edge of project.edges){const a=project.nodes.find(n=>n.id===edge.source),b=project.nodes.find(n=>n.id===edge.target);if(!a||!b)continue;c.strokeStyle=edge.confidence==='Unverified'?'#a16d50':'#375e70';c.beginPath();c.moveTo(a.x*scale+ox,a.y*scale+oy);c.lineTo(b.x*scale+ox,b.y*scale+oy);c.stroke()}
 for(const node of project.nodes){c.beginPath();c.arc(node.x*scale+ox,node.y*scale+oy,selected?.kind==='node'&&selected.id===node.id?3.8:2.3,0,Math.PI*2);c.fillStyle=selected?.kind==='node'&&selected.id===node.id?'#effffb':TYPES[node.type]||'#62c4d1';c.fill()}
 const x=(-view.x/view.scale)*scale+ox,y=(-view.y/view.scale)*scale+oy;
 c.strokeStyle='#55dbd2';c.lineWidth=1;c.strokeRect(x,y,stage.w/view.scale*scale,stage.h/view.scale*scale);
}
atlasMiniCanvas.addEventListener('click',ev=>{if(!atlasMiniMap)return;const r=atlasMiniCanvas.getBoundingClientRect();const x=(ev.clientX-r.left-atlasMiniMap.ox)/atlasMiniMap.scale,y=(ev.clientY-r.top-atlasMiniMap.oy)/atlasMiniMap.scale;view.x=stage.w/2-x*view.scale;view.y=stage.h/2-y*view.scale;draw()});
function atlasFocusNode(node){if(!node)return;view.x=stage.w/2-node.x*view.scale;view.y=stage.h/2-node.y*view.scale;draw()}
function atlasRefreshCoverage(){
 const edges=project?.edges||[],sourced=edges.filter(e=>Boolean(String(e.url||'').trim()||String(e.citation||'').trim())).length;
 const rate=edges.length?Math.round(100*sourced/edges.length):0;
 $('atlasCoverage').textContent=edges.length?`${rate}%`:'—';$('atlasCoverageBar').style.width=(edges.length?rate:0)+'%';
 $('atlasCoverageNote').textContent=edges.length?`${sourced} / ${edges.length} relationships have a citation or source URL. This measures documentation, not truth.`:'Add connections to see source coverage.';
}
const atlasOriginalRenderUI=renderUI;
renderUI=function(){atlasOriginalRenderUI();atlasRefreshCoverage()};
const atlasOriginalDraw=draw;
draw=function(){atlasOriginalDraw();const label=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id)?.label:selected?.kind==='edge'?project.edges.find(e=>e.id===selected.id)?.label:null;const text=label?label.length>26?label.slice(0,25)+'…':label:'NETWORK';$('atlasHudStatus').textContent=`${text}  ·  ${Math.round(view.scale*100)}% ZOOM`;atlasRenderMinimap()};
const atlasCmdButton=document.createElement('button');atlasCmdButton.type='button';atlasCmdButton.className='button quiet atlas-command-trigger';atlasCmdButton.innerHTML='⌕ Actions <kbd>⌘ K</kbd>';atlasCmdButton.title='Open command palette (Ctrl/⌘ + K)';
$('fit').insertAdjacentElement('afterend',atlasCmdButton);
const atlasCmdOverlay=document.createElement('div');atlasCmdOverlay.className='modalback';
atlasCmdOverlay.innerHTML='<section class="modal atlas-command" role="dialog" aria-modal="true" aria-labelledby="atlasCommandTitle"><div class="modalhead"><h2 class="modaltitle" id="atlasCommandTitle">⌕ Command center</h2><button class="close" type="button" id="atlasCmdClose" aria-label="Close command center">×</button></div><input id="atlasCommandSearch" class="input" placeholder="Search an action…" aria-label="Search application actions"><div id="atlasCommandList" class="atlas-command-list"></div><div class="atlas-kbd-hint">Enter to run the first result · Esc to close</div></section>';
document.body.append(atlasCmdOverlay);
const atlasCmdSearch=$('atlasCommandSearch'),atlasCmdList=$('atlasCommandList');let atlasRestoreFocus=null;
const atlasCommands=[
 {name:'Find an entity',help:'Search and navigate the graph',action:()=>{$('search').focus();$('search').select()}},
 {name:'Add entity',help:'Create a node',action:()=>$('addEntity').click()},
 {name:'Add relationship',help:'Connect two entities',action:()=>$('addEdge').click()},
 {name:'Fit graph',help:'Show the whole network',action:()=>fit()},
 {name:'Evidence review',help:'Audit source coverage',action:()=>evidenceButton.click()},
 {name:'AI research assistant',help:'Explain evidence in the saved graph',action:()=>aiButton.click()},
 {name:'Export JSON',help:'Download an investigation backup',action:()=>$('exportJson').click()},
 {name:'Import JSON',help:'Import an investigation file',action:()=>$('importButton').click()}
];
function atlasRenderCommands(){const q=atlasCmdSearch.value.toLowerCase().trim();atlasCmdList.replaceChildren();const commands=atlasCommands.filter(c=>(c.name+' '+c.help).toLowerCase().includes(q));if(!commands.length){const empty=document.createElement('p');empty.className='fineprint';empty.textContent='No matching actions';atlasCmdList.append(empty)}for(const command of commands){const button=document.createElement('button');button.type='button';button.className='atlas-command-item';const title=document.createElement('span');title.textContent=command.name;const desc=document.createElement('small');desc.textContent=command.help;button.append(title,desc);button.onclick=()=>{atlasCloseCommands();command.action()};atlasCmdList.append(button)}}
function atlasOpenCommands(){atlasRestoreFocus=document.activeElement;atlasCmdSearch.value='';atlasRenderCommands();atlasCmdOverlay.classList.add('open');atlasCmdSearch.focus()}
function atlasCloseCommands(){atlasCmdOverlay.classList.remove('open');if(atlasRestoreFocus?.isConnected)atlasRestoreFocus.focus();else atlasCmdButton.focus()}
atlasCmdButton.addEventListener('click',atlasOpenCommands);$('atlasCmdClose').onclick=atlasCloseCommands;
atlasCmdOverlay.addEventListener('click',ev=>{if(ev.target===atlasCmdOverlay)atlasCloseCommands()});
atlasCmdSearch.oninput=atlasRenderCommands;
atlasCmdSearch.addEventListener('keydown',ev=>{if(ev.key==='Enter'){const first=atlasCmdList.querySelector('button');if(first){ev.preventDefault();first.click()}}});
document.addEventListener('keydown',ev=>{
 const target=ev.target,typing=target?.matches?.('input, textarea, select, [contenteditable]');
 if((ev.metaKey||ev.ctrlKey)&&ev.key.toLowerCase()==='k'){ev.preventDefault();if(atlasCmdOverlay.classList.contains('open'))atlasCloseCommands();else atlasOpenCommands();return}
 if(ev.key==='Escape'&&atlasCmdOverlay.classList.contains('open')){ev.preventDefault();atlasCloseCommands();return}
 if(typing||ev.altKey||ev.ctrlKey||ev.metaKey||ev.shiftKey)return;
 if(ev.key==='/'){ev.preventDefault();$('search').focus();return}
 if(ev.key.toLowerCase()==='f'&&!document.querySelector('.modalback.open')){fit()}
});
'''
html = html.replace('void initializeBackend();', script + '\nvoid initializeBackend();')
path.write_text(html)
print('Phase 5.3 UI applied to',path)
