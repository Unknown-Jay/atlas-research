"""Atlas v0.9: refined dark intelligence-workstation UI.

This intentionally operates on generated HTML, after all previous frontend patches,
so `python make_frontend.py` remains reproducible. No framework/CDN dependencies.
"""
from pathlib import Path

path = Path(__file__).resolve().parent / 'app/static/index.html'
html = path.read_text()
assert 'Phase 5.3: navigation tools and evidence dashboard' in html
html = html.replace('workbench · v0.8 · database edition', 'workbench · v0.9 · database edition')
html = html.replace('atlas-research-v0.8', 'atlas-research-v0.9')

css = r'''
/* ── Atlas v0.9 / ATELIER dark system ───────────────────────────────────
   Professional intelligence workstation; restrained cyan/violet accents.
   No fabricated chart numbers. Contrast over ornament.                  */
:root{
 --bg:#080f1b!important;--panel:#0c1625!important;--stroke:#263e54!important;
 --ink:#ebf4ff!important;--muted:#9bb0c5!important;
 --mono:ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
 --cyan:#52d8e5;--violet:#bc8be6;--soft:#93a9bf;
}
html,body{background:#07101b;color:#e8f2fd}
.app{height:100vh;min-height:770px;display:grid;grid-template-rows:67px minmax(0,1fr) 166px;overflow:hidden}
.top{position:relative;background:#091321;border-bottom:1px solid #29405a;box-shadow:none;gap:24px;padding:0 20px}
.top:before{height:1px;background:linear-gradient(90deg,transparent,#3ccfd5 19%,#7180a9 51%,#a879c3 78%,transparent);opacity:.75}
.brand{min-width:252px;gap:13px}
.brandicon{width:37px;height:37px;border:0;background:transparent;box-shadow:none;font-size:29px;font-weight:300;letter-spacing:-6px;color:#dceaff;line-height:1}
.brandicon:before{display:none}
.brandstrong{font-weight:720;font-size:16px;letter-spacing:.13em;text-transform:uppercase}
.brandsub{font:9px/1.6 var(--mono);letter-spacing:.055em;text-transform:uppercase;color:#8ba6bd}
.topbar{gap:7px;justify-content:flex-end;min-width:0}
.topbar .button{font-size:11px;padding:8px 9px;font-weight:570;background:#101e30;border-color:#30485f}
.topbar .button.primary{border-color:#358695;background:#103747;box-shadow:none;color:#aff6f6}
.topbar #addEntity,.topbar #addEdge,.topbar #fit{display:none}
.atlas-primary-nav{display:flex;align-items:stretch;gap:3px;height:100%;min-width:0}
.atlas-primary-nav button{position:relative;color:#a7bcd0;background:transparent;border:0;border-bottom:2px solid transparent;padding:0 12px;font:600 12px system-ui,sans-serif;cursor:pointer;white-space:nowrap}
.atlas-primary-nav button:hover{color:#e2effb;background:#112638}
.atlas-primary-nav button.active{color:#e2fcff;border-bottom-color:#43d7e0;background:#103142}
.atlas-primary-nav button.active:before{position:absolute;content:'';height:1px;background:#66e1e3;left:16px;right:16px;bottom:0}
.workspace{grid-template-columns:256px minmax(0,1fr) 306px;min-height:0}
.sidebar,.inspector{background:#0c1625;overflow:auto;scrollbar-color:#39536c transparent}
.sidebar{padding:16px 15px 26px;border-right:1px solid #293f54}
.inspector{padding:16px 17px 22px;border-left:1px solid #293f54}
.sectionhead,.atlas-mini-heading{font:700 10px/1.5 var(--mono);color:#92cbd8;letter-spacing:.14em;text-transform:uppercase;margin:0 0 9px}
.sectionhead:before{content:''}
.project{background:#111e30;border:1px solid #30485f;border-left:2px solid #4daec6;border-radius:6px;box-shadow:none;margin-bottom:12px;padding:13px}
.projecttitle{font-size:14px;color:#f0f7ff;line-height:1.3}
.projectmeta{margin-top:7px}
.chip{font:600 9px var(--mono);letter-spacing:.035em;background:#173144;color:#95d7de;border:1px solid #2d596b}
.serverpanel{background:#0e1a2a;border-color:#263f54;border-radius:6px;padding:11px!important;margin-bottom:14px}
.serverpanel .fineprint:last-child{display:none}
.serverpanel .fineprint{font-size:10px}
.input{border-color:#304b63;background:#0a1524;color:#eaf4fc;border-radius:5px;font-size:12px;min-height:37px;box-shadow:none}
.input:focus{outline:1px solid #58b9cf;outline-offset:0;box-shadow:0 0 0 3px #52d8e514}
.entitylist{margin-top:8px;max-height:min(25vh,220px);gap:1px}
.entitybutton{padding:7px 9px;font-size:12px;min-height:35px;border-radius:4px}
.entitybutton:hover,.entitybutton.active{border-color:#2f5970;background:#13283d}
.entitybutton.active{box-shadow:inset 2px 0 #52d8e5}
.dot{box-shadow:none}
.atlas-filter{margin-top:8px}
.atlas-filter .input{min-height:33px}
.atlas-kbd-hint{font-size:9px;color:#829ab2}
.stats{display:none}
.atlas-health{border:1px solid #2a455a;background:#0e2130;border-radius:6px;padding:11px;margin:14px 0}
.atlas-health-head{font-size:10px}
.atlas-health strong{font-size:13px;color:#91e9e7}
.atlas-meter{height:5px}
.atlas-meter-fill{background:linear-gradient(90deg,#43b5cb,#82a0d1)}
.atlas-health-note{font-size:10px;line-height:1.55}
.atlas-mini-wrapper{margin:13px 0 18px}
.atlas-mini-wrapper .atlas-minimap{position:relative;right:auto;bottom:auto;width:100%;height:130px;border-radius:5px;border-color:#305169;background:#091626;box-shadow:none}
.atlas-mini-wrapper .atlas-minimap:before{display:none}
.atlas-mini-wrapper .atlas-minimap canvas{width:100%;height:100%}
.typecount{font-size:11px;padding:5px 4px}
.banner{font-size:10px;background:#102330;border-radius:5px;border-color:#2f4b5f}
.hr{margin:12px 0;background:#293f54}
.canvaswrap{background:radial-gradient(ellipse at 48% 49%,#101e34,#0a1626 66%,#081320);min-width:0}
.canvaswrap:after{display:none}
.atlas-stage-head{position:absolute;top:0;left:0;right:0;height:58px;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:0 16px;border-bottom:1px solid #2c445d;background:#0c1929e8;backdrop-filter:blur(8px)}
.atlas-stage-name{font-size:13px;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:26vw}
.atlas-stage-name strong{font-weight:680;color:#edf5ff}
.atlas-stage-sub{font:9px var(--mono);letter-spacing:.07em;color:#85a7ba;margin-top:3px}
.atlas-stage-right{display:flex;align-items:center;gap:7px;flex-wrap:nowrap}
.atlas-stage-right .button{font-size:11px;min-height:32px;padding:6px 9px;border-radius:5px;background:#142439;border:1px solid #3a536c}
.atlas-stage-layout{width:146px!important;min-height:33px;font-size:11px!important;padding:6px 5px;background:#0d1c2e}
.canvashead{display:none}
.atlas-hud{right:17px;top:68px;gap:6px}
.hud-eyebrow{display:none}
.hud-status{border:0;background:#0e2130c9;color:#9bc1d7;padding:6px 8px;font-size:9px}
.hud-legend{gap:12px;color:#a8bdd0}
.hud-dash{background:#54cadd}.hud-dash.probable{background:#bc8be6}.hud-dash.unverified{background:repeating-linear-gradient(90deg,#b6a5c8 0px,#b6a5c8 4px,transparent 4px,transparent 7px)}
.canvasfoot{left:16px;bottom:12px;border:0;background:#0a1929cf;padding:6px 8px;color:#7992ab;font:10px var(--mono)}
.zoomtools{right:18px;bottom:13px}
.zoomtools button{height:31px;min-width:31px;background:#12253a;border-color:#304e66;color:#b9d9e9;border-radius:5px;font-size:15px}
.zoomtools button:hover{border-color:#5ccbd3;background:#1d334a}
.detailtop{padding:13px 0;border-bottom:1px solid #304b61;margin-bottom:11px}
.largeicon{width:40px;height:40px;background:#162e43;border-radius:50%;border:1px solid #3a7589;font-size:14px}
.detailname{font-size:16px;font-weight:650}
.fieldlabel{font:700 10px var(--mono);color:#82bfd0;letter-spacing:.09em;margin-bottom:4px}
.detailvalue{font-size:12px;margin-bottom:13px;line-height:1.5}
.actionrow{margin:13px 0}
.actionrow .button{border-radius:5px;font-size:11px;padding:8px 9px}
.atlas-inspect-tabs{display:flex;gap:0;border-bottom:1px solid #2b455e;margin:6px 0 11px}
.atlas-inspect-tabs button{flex:1;padding:9px 2px;background:transparent;border:0;border-bottom:2px solid transparent;color:#91a9bd;font:600 11px system-ui;cursor:pointer}
.atlas-inspect-tabs button:hover{color:#e6f5fc}
.atlas-inspect-tabs button.active{color:#8fedef;border-bottom-color:#46cbd5}
.atlas-altpanel{display:none;min-height:130px;font-size:12px;color:#d3e5f0}
.atlas-altpanel.active{display:block}
.atlas-details-panel.hidden{display:none}
.atlas-altpanel .atlas-proof{padding:10px 0;border-bottom:1px solid #253d52;overflow-wrap:anywhere}
.atlas-altpanel .atlas-proof strong{font-size:11px;color:#8ddbe1}
.atlas-altpanel .atlas-proof small{display:block;margin:5px 0;color:#8a9fb3}
.atlas-altpanel .relation{padding:9px 0;font-size:12px}
.atlas-altpanel .fineprint{margin-top:10px}
.atlas-bottom{display:grid;grid-template-columns:1fr 1.13fr 1.13fr 1.3fr;min-height:0;gap:9px;padding:9px 11px 11px;background:#07101d;border-top:1px solid #274056}
.atlas-tile{min-width:0;min-height:0;border:1px solid #2b4259;border-radius:6px;background:linear-gradient(180deg,#111e2d,#0c1827);overflow:hidden;display:flex;flex-direction:column}
.atlas-tile-head{padding:9px 12px 8px;border-bottom:1px solid #284058;color:#a8dce6;font:700 10px var(--mono);letter-spacing:.115em;text-transform:uppercase}
.atlas-tile-body{padding:10px 12px;min-height:0;overflow:auto;scrollbar-color:#38556b transparent;font-size:11px}
.atlas-kv{display:flex;justify-content:space-between;gap:12px;line-height:1.55;color:#bdd0e1}
.atlas-kv b{font:600 12px var(--mono);color:#ecf4ff}
.atlas-type-grid{display:grid;grid-template-columns:84px 1fr;gap:10px;align-items:center}
.atlas-donut{width:77px;height:77px;border-radius:50%;position:relative;display:grid;place-items:center}
.atlas-donut:after{content:'';position:absolute;inset:15px;background:#111e2d;border-radius:50%}
.atlas-donut-label{position:relative;z-index:1;font:700 17px var(--mono);color:#ecf8ff}
.atlas-donut-label small{display:block;text-align:center;font:9px var(--mono);color:#91a9c1;margin-top:2px}
.atlas-legend{display:grid;gap:4px;min-width:0}
.atlas-legend-row{display:grid;grid-template-columns:8px minmax(0,1fr) auto;gap:6px;align-items:center;font-size:10px;color:#becedf}
.atlas-legend-row span:nth-child(2){white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.atlas-confidence-row{display:grid;grid-template-columns:76px minmax(30px,1fr) 34px;gap:7px;align-items:center;margin:9px 0;font-size:10px;color:#bfcede}
.atlas-confidence-bar{background:#1a2f43;height:7px;overflow:hidden;border-radius:1px}
.atlas-confidence-bar div{height:100%;background:#53c8d7}
.atlas-confidence-row:nth-child(2) .atlas-confidence-bar div{background:#ab8dd5}
.atlas-confidence-row:nth-child(3) .atlas-confidence-bar div{background:#657e9f}
.atlas-confidence-row strong{text-align:right;font:600 10px var(--mono)}
.atlas-history-row{display:flex;align-items:flex-start;gap:8px;padding:5px 0;border-bottom:1px solid #203449;font-size:10px;line-height:1.4;color:#ccd8e8}
.atlas-history-row:last-child{border-bottom:0}
.atlas-history-marker{width:7px;height:7px;margin-top:3px;border:1px solid #5ad2db;background:#1f4d5b;border-radius:50%;flex:none}
.atlas-history-date{display:block;color:#87a1b8;font:10px var(--mono);margin-top:1px}
.atlas-empty{font-size:11px;color:#829fb5;line-height:1.55}
.modal{border-radius:8px;border-color:#36546a;box-shadow:0 25px 70px #000b}
.atlas-command{border-radius:8px}
.status{border-radius:5px}
@media(max-width:1450px){.workspace{grid-template-columns:236px minmax(0,1fr) 274px}.top{gap:10px;padding:0 11px}.brand{min-width:204px}.atlas-primary-nav button{padding:0 9px;font-size:11px}.topbar .button{padding:7px}.atlas-bottom{grid-template-columns:1fr 1.05fr 1.08fr 1.15fr}}
@media(max-width:1100px){.app{grid-template-rows:auto minmax(440px,1fr) 168px}.top{min-height:60px;flex-wrap:wrap;padding:10px}.atlas-primary-nav{height:39px;order:3;flex:1}.topbar{flex:1}.workspace{grid-template-columns:208px minmax(0,1fr) 230px}.sidebar,.inspector{padding:12px}.atlas-stage-layout{width:120px!important}.atlas-stage-right .button{padding:5px}}
@media(max-width:850px){.app{height:auto;min-height:100vh;display:flex;flex-direction:column;overflow:visible}.top{flex:0 0 auto}.workspace{display:grid;grid-template-columns:minmax(0,1fr) 250px;grid-template-rows:minmax(420px,55vh) auto}.canvaswrap{grid-column:1/-1;grid-row:1;min-height:440px}.sidebar{grid-column:1;grid-row:2;max-height:460px}.inspector{grid-column:2;grid-row:2;max-height:460px;border-top:0;border-left:1px solid #293f54}.atlas-bottom{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:minmax(145px,auto)}.atlas-stage-name{max-width:35vw}}
@media(max-width:600px){.top{display:flex;flex-wrap:wrap;gap:7px}.brand{width:100%;min-width:0}.topbar{order:4;width:100%;flex:0 0 auto;justify-content:flex-start;flex-wrap:wrap}.atlas-primary-nav{order:3;width:100%;overflow:auto;flex:none}.atlas-primary-nav button{padding:0 11px}.workspace{display:flex;flex-direction:column}.canvaswrap{min-height:460px;height:460px;order:1;max-height:none}.sidebar{order:2;max-height:none;height:auto}.inspector{order:3;max-height:none;height:auto;border-left:0;border-top:1px solid #293f54}.atlas-stage-head{height:57px;padding:0 10px}.atlas-stage-name{font-size:11px;max-width:39vw}.atlas-stage-sub{font-size:8px}.atlas-stage-right{gap:5px}.atlas-stage-right .button{display:none}.atlas-stage-layout{max-width:133px!important}.atlas-hud{top:66px;right:9px}.hud-legend{display:none}.atlas-bottom{grid-template-columns:1fr;grid-auto-rows:minmax(135px,auto)}.atlas-tile-body{overflow:visible}.atlas-mini-wrapper .atlas-minimap{height:150px}}
@media(prefers-reduced-motion:reduce){.atlas-primary-nav button,.atlas-inspect-tabs button{transition:none}}
'''
assert html.count('</style>')==1
html=html.replace('</style>',css+'\n</style>')

script=r'''
// ── Phase 5.4: refined professional intelligence workstation ───────────
// Primary navigation always executes an existing supported action.
const atlasNav=document.createElement('nav');atlasNav.className='atlas-primary-nav';atlasNav.setAttribute('aria-label','Primary');
const atlasNavigation=[
 {label:'Graph',fn:()=>{$('graph').focus();fit()},active:true},
 {label:'Evidence',fn:()=>evidenceButton.click()},
 {label:'Assistant',fn:()=>aiButton.click()},
 {label:'Actions',fn:()=>atlasOpenCommands()}
];
for(const item of atlasNavigation){const button=document.createElement('button');button.type='button';button.textContent=item.label;if(item.active){button.classList.add('active');button.setAttribute('aria-current','page')}button.onclick=item.fn;atlasNav.append(button)}
document.querySelector('.top').insertBefore(atlasNav,document.querySelector('.topbar'));
const atlasStage=document.createElement('div');atlasStage.className='atlas-stage-head';
const atlasStageLeft=document.createElement('div');atlasStageLeft.className='atlas-stage-left';
atlasStageLeft.innerHTML='<div class="atlas-stage-name">Graph: <strong id="atlasStageProject">Investigation</strong></div><div class="atlas-stage-sub">ENTITY RELATIONSHIP NETWORK · INTERACTIVE CANVAS</div>';
const atlasStageRight=document.createElement('div');atlasStageRight.className='atlas-stage-right';
const atlasLayout=document.createElement('select');atlasLayout.className='input atlas-stage-layout';atlasLayout.id='atlasLayout';atlasLayout.setAttribute('aria-label','Arrange graph nodes');
for(const [value,label] of [['manual','Manual layout'],['radial','Radial layout'],['grid','Grid layout'],['hierarchy','Hierarchy layout']]){const o=document.createElement('option');o.value=value;o.textContent=label;atlasLayout.append(o)}
atlasStageRight.append(atlasLayout);
for(const id of ['addEntity','addEdge','fit']){const el=$(id);el.style.display='inline-flex';atlasStageRight.append(el)}
atlasStage.append(atlasStageLeft,atlasStageRight);$('canvaswrap').append(atlasStage);
const atlasOverview=document.createElement('section');atlasOverview.className='atlas-mini-wrapper';atlasOverview.innerHTML='<div class="atlas-mini-heading">Graph overview</div>';
atlasOverview.append(atlasMini);atlasHealth.insertAdjacentElement('afterend',atlasOverview);

// Details / Evidence / Connections: no duplicated or speculative facts.
const atlasInspector=document.querySelector('.inspector');
const atlasInspectorTabs=document.createElement('div');atlasInspectorTabs.className='atlas-inspect-tabs';atlasInspectorTabs.setAttribute('role','tablist');atlasInspectorTabs.setAttribute('aria-label','Entity inspector views');
let atlasActiveTab='overview';
const atlasDetails=$('details');atlasDetails.classList.add('atlas-details-panel');
const atlasEvidencePanel=document.createElement('section');atlasEvidencePanel.className='atlas-altpanel';atlasEvidencePanel.id='atlasInspectorEvidence';
const atlasLinksPanel=document.createElement('section');atlasLinksPanel.className='atlas-altpanel';atlasLinksPanel.id='atlasInspectorConnections';
for(const [key,label] of [['overview','Details'],['evidence','Evidence'],['connections','Connections']]){
 const tab=document.createElement('button');tab.type='button';tab.textContent=label;tab.dataset.tab=key;tab.setAttribute('role','tab');tab.onclick=()=>atlasSwitchTab(key);atlasInspectorTabs.append(tab);
}
atlasDetails.insertAdjacentElement('beforebegin',atlasInspectorTabs);atlasDetails.insertAdjacentElement('afterend',atlasEvidencePanel);atlasEvidencePanel.insertAdjacentElement('afterend',atlasLinksPanel);
function atlasSwitchTab(tab){atlasActiveTab=tab;for(const t of atlasInspectorTabs.children){const active=t.dataset.tab===tab;t.classList.toggle('active',active);t.setAttribute('aria-selected',active?'true':'false')}
 atlasDetails.classList.toggle('hidden',tab!=='overview');atlasEvidencePanel.classList.toggle('active',tab==='evidence');atlasLinksPanel.classList.toggle('active',tab==='connections');
}
function atlasProof(parent,label,citation,url,confidence){const row=document.createElement('div');row.className='atlas-proof';const title=document.createElement('strong');title.textContent=label;row.append(title);
 const small=document.createElement('small');small.textContent=confidence?`Confidence: ${confidence}`:'Recorded source';row.append(small);
 const detail=document.createElement('div');detail.textContent=citation||'No citation recorded';row.append(detail);
 if(validHttpUrl(url)){const link=document.createElement('a');link.textContent='Open source ↗';link.target='_blank';link.rel='noopener noreferrer';link.href=url;row.append(link)}parent.append(row)}
function atlasRenderInspector(){atlasEvidencePanel.replaceChildren();atlasLinksPanel.replaceChildren();
 const n=selected?.kind==='node'?project.nodes.find(v=>v.id===selected.id):null;
 const e=selected?.kind==='edge'?project.edges.find(v=>v.id===selected.id):null;
 if(n){atlasProof(atlasEvidencePanel,n.label,n.citation,n.url);
  const related=project.edges.filter(x=>x.source===n.id||x.target===n.id);
  for(const link of related){const other=project.nodes.find(x=>x.id===(link.source===n.id?link.target:link.source));if(!other)continue;
   atlasProof(atlasEvidencePanel,`${link.label} · ${other.label}`,link.citation,link.url,link.confidence);
   const b=document.createElement('button');b.className='relation';b.textContent=`${link.label} · ${other.label}`;b.onclick=()=>select('edge',link.id);atlasLinksPanel.append(b)}
 }else if(e){atlasProof(atlasEvidencePanel,e.label,e.citation,e.url,e.confidence);
  for(const key of ['source','target']){const node=project.nodes.find(n=>n.id===e[key]);if(!node)continue;const b=document.createElement('button');b.className='relation';b.textContent=`${key==='source'?'From':'To'} · ${node.label}`;b.onclick=()=>select('node',node.id);atlasLinksPanel.append(b)}
 }else{atlasEvidencePanel.append(make('p','atlas-empty','Select an entity or relationship to inspect its evidence.'));atlasLinksPanel.append(make('p','atlas-empty','Connections will appear after you select a graph item.'))}
 if(n&&(!n.citation&&!n.url)&&!project.edges.some(x=>x.source===n.id||x.target===n.id)){atlasEvidencePanel.append(make('p','atlas-empty','No source evidence has been recorded for this entity.'))}
 if(atlasLinksPanel.childElementCount===0)atlasLinksPanel.append(make('p','atlas-empty','No relationships yet.'));
 atlasSwitchTab(atlasActiveTab);
}

// Bottom analytics: sourced exclusively from the current project graph/history.
const atlasBottom=document.createElement('section');atlasBottom.className='atlas-bottom';atlasBottom.setAttribute('aria-label','Investigation analytics');
function atlasTile(title){const tile=document.createElement('div');tile.className='atlas-tile';tile.innerHTML=`<div class="atlas-tile-head">${title}</div><div class="atlas-tile-body"></div>`;atlasBottom.append(tile);return tile.lastElementChild}
const atlasOverviewBody=atlasTile('Investigation overview');const atlasTypesBody=atlasTile('Entity breakdown');const atlasConfidenceBody=atlasTile('Relationship confidence');const atlasHistoryBody=atlasTile('Research activity');
document.querySelector('.app').append(atlasBottom);
function atlasKv(root,label,value){const line=document.createElement('div');line.className='atlas-kv';const s=document.createElement('span');s.textContent=label;const b=document.createElement('b');b.textContent=String(value);line.append(s,b);root.append(line)}
const atlasTypeColors=['#4bd3df','#7897d0','#aa83d4','#dc96c9','#5f768e','#5db8a9'];
function atlasRenderBottom(){
 atlasOverviewBody.replaceChildren();atlasTypesBody.replaceChildren();atlasConfidenceBody.replaceChildren();atlasHistoryBody.replaceChildren();
 const nodes=project.nodes||[],edges=project.edges||[],sourced=edges.filter(e=>String(e.citation||'').trim()||String(e.url||'').trim()).length;
 atlasKv(atlasOverviewBody,'Entities',nodes.length);atlasKv(atlasOverviewBody,'Relationships',edges.length);atlasKv(atlasOverviewBody,'Sourced relationships',sourced);atlasKv(atlasOverviewBody,'Coverage',edges.length?`${Math.round(sourced*100/edges.length)}%`:'—');
 const groups=Object.entries(TYPES).map(([type])=>[type,nodes.filter(n=>n.type===type).length]).filter(([,num])=>num>0).sort((a,b)=>b[1]-a[1]);
 const top=groups.slice(0,4),rest=groups.slice(4).reduce((sum,v)=>sum+v[1],0);if(rest)top.push(['Other',rest]);
 const typeGrid=document.createElement('div');typeGrid.className='atlas-type-grid';const donut=document.createElement('div');donut.className='atlas-donut';const total=nodes.length;
 const donutLabel=document.createElement('div');donutLabel.className='atlas-donut-label';donutLabel.textContent=String(total);const unit=document.createElement('small');unit.textContent='entities';donutLabel.append(unit);donut.append(donutLabel);
 let cursor=0;const segments=[];for(const [i,entry] of top.entries()){const share=total?entry[1]*100/total:0;segments.push(`${atlasTypeColors[i]} ${cursor}% ${cursor+share}%`);cursor+=share}
 donut.style.background=segments.length?`conic-gradient(${segments.join(', ')})`:'#28394e';typeGrid.append(donut);
 const legend=document.createElement('div');legend.className='atlas-legend';for(const [i,[name,count]] of top.entries()){const row=document.createElement('div');row.className='atlas-legend-row';const swatch=document.createElement('span');swatch.style.width='8px';swatch.style.height='8px';swatch.style.background=atlasTypeColors[i];const t=document.createElement('span');t.textContent=name;const num=document.createElement('span');num.textContent=`${count}`;row.append(swatch,t,num);legend.append(row)}
 if(!top.length)legend.append(make('span','atlas-empty','No entities yet'));typeGrid.append(legend);atlasTypesBody.append(typeGrid);
 const conf={Documented:0,Probable:0,Unverified:0};for(const edge of edges){if(Object.hasOwn(conf,edge.confidence))conf[edge.confidence]++}
 for(const [kind,count] of Object.entries(conf)){const row=document.createElement('div');row.className='atlas-confidence-row';const name=document.createElement('span');name.textContent=kind;const track=document.createElement('div');track.className='atlas-confidence-bar';const bar=document.createElement('div');bar.style.width=edges.length?`${count*100/edges.length}%`:'0%';track.append(bar);const num=document.createElement('strong');num.textContent=edges.length?`${Math.round(count*100/edges.length)}%`:'—';row.append(name,track,num);atlasConfidenceBody.append(row)}
 const history=(project.history||[]).slice(-3).reverse();
 if(!history.length)atlasHistoryBody.append(make('div','atlas-empty','No recorded transform imports. Run a research transform to populate this activity log.'));
 for(const entry of history){const row=document.createElement('div');row.className='atlas-history-row';const marker=document.createElement('span');marker.className='atlas-history-marker';const info=document.createElement('div');const title=document.createElement('div');title.textContent=`${entry.provider||'Research transform'} · ${entry.count||0} imported`;const subtitle=document.createElement('span');subtitle.className='atlas-history-date';const parsed=new Date(entry.at||'');subtitle.textContent=`${entry.subject||'Unknown subject'}${Number.isNaN(parsed.getTime())?'':' · '+parsed.toLocaleDateString()}`;info.append(title,subtitle);row.append(marker,info);atlasHistoryBody.append(row)}
}

function atlasArrange(which){const nodes=project.nodes;if(!nodes.length)return;const n=nodes.length;
 if(which==='grid'){const cols=Math.ceil(Math.sqrt(n*1.5));nodes.forEach((node,i)=>{node.x=(i%cols-(cols-1)/2)*205;node.y=(Math.floor(i/cols)-(Math.ceil(n/cols)-1)/2)*114})}
 if(which==='radial'){const degree=new Map(nodes.map(n=>[n.id,0]));for(const edge of project.edges){degree.set(edge.source,(degree.get(edge.source)||0)+1);degree.set(edge.target,(degree.get(edge.target)||0)+1)}const sorted=[...nodes].sort((a,b)=>(degree.get(b.id)||0)-(degree.get(a.id)||0));sorted[0].x=0;sorted[0].y=0;const ringCount=Math.max(1,sorted.length-1);sorted.slice(1).forEach((node,i)=>{const angle=2*Math.PI*i/ringCount-Math.PI/2;const radius=Math.max(210,Math.min(950,ringCount*35));node.x=Math.cos(angle)*radius;node.y=Math.sin(angle)*radius})}
 if(which==='hierarchy'){const degree=new Map(nodes.map(n=>[n.id,0]));const adj=new Map(nodes.map(n=>[n.id,[]]));for(const edge of project.edges){if(adj.has(edge.source)&&adj.has(edge.target)){adj.get(edge.source).push(edge.target);adj.get(edge.target).push(edge.source);degree.set(edge.source,(degree.get(edge.source)||0)+1);degree.set(edge.target,(degree.get(edge.target)||0)+1)}}const root=[...nodes].sort((a,b)=>(degree.get(b.id)||0)-(degree.get(a.id)||0))[0];const levels=new Map([[root.id,0]]);const queue=[root.id];while(queue.length){const id=queue.shift();for(const other of adj.get(id)){if(!levels.has(other)){levels.set(other,levels.get(id)+1);queue.push(other)}}}const max=Math.max(...levels.values());for(const node of nodes)if(!levels.has(node.id))levels.set(node.id,max+1);const rows=new Map();for(const node of nodes){const level=levels.get(node.id);if(!rows.has(level))rows.set(level,[]);rows.get(level).push(node)}for(const [level,row] of rows){row.forEach((node,i)=>{node.x=(i-(row.length-1)/2)*190;node.y=(level-(rows.size-1)/2)*160})}}
 refresh();fit();toast(`${which[0].toUpperCase()+which.slice(1)} layout applied and saved`);
}
atlasLayout.onchange=()=>{const which=atlasLayout.value;atlasLayout.value='manual';if(which==='manual')return;if(!confirm(`Arrange the current graph using the ${which} layout? This will save new node positions.`))return;atlasArrange(which)};
// Keep analytics and inspector synchronized with all graph mutations and project switches.
const atlasPremiumRenderUI=renderUI;
renderUI=function(){atlasPremiumRenderUI();$('atlasStageProject').textContent=project?.title||'Untitled research';atlasRenderBottom();atlasRenderInspector()};
// Soft circular icon treatment: retained canvas hit targets and labels.
'''
assert 'void initializeBackend();' in html
html=html.replace('void initializeBackend();',script+'\nvoid initializeBackend();')

# Softly shift type coding to cyan-violet-neutral without changing data semantics.
html=html.replace("const TYPES={Domain:'#60d0ad',Website:'#81bbff','IP Address':'#f0b568',Organization:'#8b9fe8',Person:'#73d4ca',Email:'#dc9ac9',Username:'#e4bf76',Place:'#b3c8a6',Document:'#f19b91',Event:'#c3a2ea',Dataset:'#80c9ed'};", "const TYPES={Domain:'#ad85d6',Website:'#86b4dd','IP Address':'#a499cf',Organization:'#4bc7d5',Person:'#c18edb',Email:'#6ec4d0',Username:'#af9bd7',Place:'#86afbc',Document:'#a5b5d4',Event:'#c38dad',Dataset:'#7daacd'};")
# Update edge confidence colors to match the semantics in the new legend.
html=html.replace("e.confidence==='Unverified'?'#f5aa63ab':e.confidence==='Probable'?'#e8cc85b8':'#38bfc9b0'", "e.confidence==='Unverified'?'#9da4c8a6':e.confidence==='Probable'?'#bd8ee4b8':'#4dc5d6bb'")
# Remove bright, large rectangular node cards in favor of crisp circular entity symbols and labels.
original="""for(let n of project.nodes){let sel=selected?.kind==='node'&&selected.id===n.id,color=TYPES[n.type],w=148,h=57;ctx.shadowColor=sel?'#2eecdb78':'#00000070';ctx.shadowBlur=sel?28:14;roundRect(n.x-w/2,n.y-h/2,w,h,12);ctx.fillStyle=sel?'#153a45':'#101e30';ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=sel?2.2:1;ctx.strokeStyle=sel?'#5cf6df':'#36516a';ctx.stroke();roundRect(n.x-w/2+9,n.y-15,29,30,9);ctx.fillStyle=color+'2c';ctx.fill();ctx.fillStyle=color;ctx.font='bold 13px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(SYMBOL[n.type],n.x-w/2+23.5,n.y+.2);ctx.fillStyle='#eaf4fb';ctx.font='600 12px system-ui';ctx.textAlign='left';let txt=n.label;while(ctx.measureText(txt).width>91&&txt.length>1)txt=txt.slice(0,-1);if(txt!==n.label)txt+='…';ctx.fillText(txt,n.x-w/2+45,n.y-6);ctx.fillStyle='#90a5bb';ctx.font='10px system-ui';ctx.fillText(n.type,n.x-w/2+45,n.y+11)}"""
replacement="""for(let n of project.nodes){let sel=selected?.kind==='node'&&selected.id===n.id,color=TYPES[n.type]||'#7fc6d7';
ctx.shadowColor=sel?color+'92':'#00000066';ctx.shadowBlur=sel?20:7;ctx.beginPath();ctx.arc(n.x,n.y-12,19,0,Math.PI*2);ctx.fillStyle='#102237';ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=sel?2.5:1.6;ctx.strokeStyle=sel?'#c0f3f7':color;ctx.stroke();
ctx.fillStyle=color;ctx.font='700 16px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(SYMBOL[n.type],n.x,n.y-12);
ctx.font='600 11px system-ui';let name=n.label;while(ctx.measureText(name).width>128&&name.length>1)name=name.slice(0,-1);if(name!==n.label)name+='…';const nameWidth=Math.min(148,ctx.measureText(name).width+24);
roundRect(n.x-nameWidth/2,n.y+12,nameWidth,23,5);ctx.fillStyle=sel?'#17364a':'#101d2d';ctx.fill();ctx.lineWidth=1;ctx.strokeStyle=sel?color:'#304d65';ctx.stroke();ctx.fillStyle='#e5f0fc';ctx.fillText(name,n.x,n.y+24);
ctx.fillStyle='#93b0c8';ctx.font='9px system-ui';ctx.fillText(n.type.toUpperCase(),n.x,n.y+46)}"""
assert original in html, 'Original graph renderer not found'
html=html.replace(original,replacement)
path.write_text(html)
print(f'Atlas premium frontend generated: {path} ({len(html):,} chars)')
