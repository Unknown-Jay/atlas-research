// Atlas v0.11 Operations: graph multi-selection and restricted Atlas commands.
// No arbitrary shell execution or arbitrary HTTP requests.
const opsSelected = new Set();
let opsMarquee = false, opsGesture = null;
const opsUndo = [], opsRedo = [];
const opsMaxUndo = 30;
function opsPruneSelection(){
 const present=new Set(project.nodes.map(n=>n.id));
 for(const id of [...opsSelected])if(!present.has(id))opsSelected.delete(id);
}
function opsSyncSelection(){
 opsPruneSelection();
 opsCount.textContent=`${opsSelected.size} selected`;
 opsMarqueeButton.classList.toggle('active',opsMarquee);
 opsMarqueeButton.setAttribute('aria-pressed',String(opsMarquee));
 draw();
}
function opsSetSelection(ids, additive=false){
 if(!additive)opsSelected.clear();
 for(const id of ids)if(project.nodes.some(n=>n.id===id))opsSelected.add(id);
 if(opsSelected.size===1){const id=[...opsSelected][0];select('node',id)}
 opsSyncSelection();
}
function opsClearSelection(){opsSelected.clear();opsSyncSelection()}
function opsSelectNeighbors(){
 if(selected?.kind!=='node'){toast('Select a node first');return}
 const ids=new Set([selected.id]);
 for(const edge of project.edges){if(edge.source===selected.id)ids.add(edge.target);if(edge.target===selected.id)ids.add(edge.source)}
 opsSetSelection([...ids]);
 toast(`${ids.size} connected entities selected`);
}
function opsSaveMove(before){
 if(!before||!before.size)return;
 const after=new Map([...before.keys()].map(id=>{const n=project.nodes.find(v=>v.id===id);return [id,n?{x:n.x,y:n.y}:null]}));
 if(![...before].some(([id,pos])=>{const n=after.get(id);return n&&(n.x!==pos.x||n.y!==pos.y)}))return;
 opsUndo.push({before,after});if(opsUndo.length>opsMaxUndo)opsUndo.shift();opsRedo.length=0;
 save();renderUI();draw();
}
function opsUndoMove(redo=false){
 const from=redo?opsRedo:opsUndo,to=redo?opsUndo:opsRedo;
 if(!from.length){toast('No group movement to '+(redo?'redo':'undo'));return}
 const step=from.pop(),coords=redo?step.after:step.before;
 for(const [id,p] of coords){const node=project.nodes.find(n=>n.id===id);if(node&&p){node.x=p.x;node.y=p.y}}
 to.push(step);save();renderUI();draw();toast(redo?'Group movement redone':'Group movement undone');
}
const opsControls=document.createElement('div');opsControls.className='atlas-group-controls';opsControls.setAttribute('aria-label','Graph group controls');
function opsControl(text,tip,cb){const b=document.createElement('button');b.type='button';b.textContent=text;b.title=tip;b.onclick=cb;opsControls.append(b);return b}
const opsMarqueeButton=opsControl('▧ Select area','Click, then drag a rectangle on the graph (G)',()=>{opsMarquee=!opsMarquee;opsSyncSelection()});
opsControl('Select all','Select all nodes',()=>opsSetSelection(project.nodes.map(n=>n.id)));
opsControl('Neighbors','Select the current entity and its neighbors',opsSelectNeighbors);
opsControl('Clear','Clear selected nodes',opsClearSelection);
const opsCount=document.createElement('span');opsCount.className='atlas-group-count';opsCount.textContent='0 selected';opsControls.append(opsCount);
$('canvaswrap').append(opsControls);
const opsOldDraw=draw;
draw=function(){opsOldDraw();if(!ctx)return;
 if(opsSelected.size){ctx.save();ctx.translate(view.x,view.y);ctx.scale(view.scale,view.scale);
  for(const node of project.nodes)if(opsSelected.has(node.id)){
   ctx.strokeStyle='#70f1fc';ctx.lineWidth=1.6/view.scale;ctx.setLineDash([5/view.scale,4/view.scale]);
   ctx.beginPath();ctx.arc(node.x,node.y-12,42,0,2*Math.PI);ctx.stroke();
  }
  ctx.restore();}
 if(opsGesture?.kind==='marquee'){
  const a=opsGesture.start,b=opsGesture.last;
  ctx.save();ctx.strokeStyle='#5de9f5';ctx.fillStyle='#37dff017';ctx.lineWidth=1.5;ctx.setLineDash([6,4]);
  const left=Math.min(a.x,b.x),top=Math.min(a.y,b.y),w=Math.abs(a.x-b.x),h=Math.abs(a.y-b.y);
  ctx.fillRect(left,top,w,h);ctx.strokeRect(left,top,w,h);ctx.restore();}
};
// Capture selection gestures ahead of the original single-node drag handler.
canvas.addEventListener('pointerdown',ev=>{
 if(ev.button!==0)return;
 const p=point(ev),node=nodeAt(p);
 if(ev.shiftKey&&node){
  ev.preventDefault();ev.stopImmediatePropagation();
  if(opsSelected.has(node.id))opsSelected.delete(node.id);else opsSelected.add(node.id);
  opsSyncSelection();return;
 }
 if(opsMarquee||ev.shiftKey){
  ev.preventDefault();ev.stopImmediatePropagation();canvas.setPointerCapture(ev.pointerId);
  if(node&&opsSelected.has(node.id)&&opsSelected.size>1){
   opsGesture={kind:'group',start:p,last:p,before:new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]))};
  }else if(node){opsSetSelection([node.id]);opsGesture=null}
  else{opsGesture={kind:'marquee',start:p,last:p,additive:ev.shiftKey};if(!ev.shiftKey)opsSelected.clear();opsSyncSelection()}
  return;
 }
 if(node&&opsSelected.size>1&&opsSelected.has(node.id)){
  ev.preventDefault();ev.stopImmediatePropagation();canvas.setPointerCapture(ev.pointerId);
  opsGesture={kind:'group',start:p,last:p,before:new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]))};
  return;
 }
 // Clicking outside a multi-selection returns the graph to ordinary editing.
 if(opsSelected.size){opsSelected.clear();opsSyncSelection()}
},true);
canvas.addEventListener('pointermove',ev=>{
 if(!opsGesture)return;ev.preventDefault();ev.stopImmediatePropagation();
 const p=point(ev),dx=(p.x-opsGesture.last.x)/view.scale,dy=(p.y-opsGesture.last.y)/view.scale;
 if(opsGesture.kind==='group')for(const n of project.nodes)if(opsSelected.has(n.id)){
  n.x=Math.max(-49999,Math.min(49999,n.x+dx));n.y=Math.max(-49999,Math.min(49999,n.y+dy));
 }
 opsGesture.last=p;draw();
},true);
function opsEndGesture(ev){
 if(!opsGesture)return;
 ev.preventDefault();ev.stopImmediatePropagation();
 const g=opsGesture;opsGesture=null;
 if(g.kind==='group')opsSaveMove(g.before);
 if(g.kind==='marquee'){
  const loX=Math.min(g.start.x,g.last.x),hiX=Math.max(g.start.x,g.last.x);
  const loY=Math.min(g.start.y,g.last.y),hiY=Math.max(g.start.y,g.last.y);
  const ids=project.nodes.filter(n=>{const x=n.x*view.scale+view.x,y=(n.y-12)*view.scale+view.y;return x>=loX&&x<=hiX&&y>=loY&&y<=hiY}).map(n=>n.id);
  opsSetSelection(ids,true);toast(`${opsSelected.size} nodes selected. Drag a selected node to move the group.`);
 }
 draw();
}
canvas.addEventListener('pointerup',opsEndGesture,true);
canvas.addEventListener('pointercancel',opsEndGesture,true);
const opsOriginalActivate=activateServerProject;
activateServerProject=async function(id){opsSelected.clear();opsUndo.length=0;opsRedo.length=0;await opsOriginalActivate(id);opsSyncSelection()};

// Native menu bar, made from real actions rather than decorative menu labels.
const opsMenubar=document.createElement('nav');opsMenubar.className='atlas-menu-bar';opsMenubar.setAttribute('aria-label','Application menu');
document.querySelector('.top').insertAdjacentElement('afterend',opsMenubar);
const opsMenuRefs=[];
function opsCloseMenus(){for(const {button,popup} of opsMenuRefs){popup.hidden=true;button.setAttribute('aria-expanded','false')}}
function opsMenu(name,items){
 const wrap=document.createElement('div');wrap.className='atlas-menu-wrapper';
 const button=document.createElement('button');button.type='button';button.className='atlas-menu-button';button.textContent=name;button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');
 const popup=document.createElement('div');popup.className='atlas-menu-popup';popup.hidden=true;popup.setAttribute('role','menu');
 for(const item of items){if(item===null){const sep=document.createElement('div');sep.className='atlas-menu-separator';popup.append(sep);continue}
  const el=document.createElement('button');el.type='button';el.className='atlas-menu-item';el.setAttribute('role','menuitem');
  const text=document.createElement('span');text.textContent=item[0];const hint=document.createElement('small');hint.textContent=item[2]||'';el.append(text,hint);
  el.onclick=()=>{opsCloseMenus();item[1]()};popup.append(el);
 }
 button.onclick=()=>{const opening=popup.hidden;opsCloseMenus();popup.hidden=!opening;button.setAttribute('aria-expanded',String(opening));if(opening)popup.querySelector('button')?.focus()};
 wrap.append(button,popup);opsMenubar.append(wrap);opsMenuRefs.push({button,popup});
}
document.addEventListener('pointerdown',ev=>{if(!opsMenubar.contains(ev.target))opsCloseMenus()},true);
function opsRunSelectedTransform(provider){
 const n=selected?.kind==='node'?project.nodes.find(x=>x.id===selected.id):null;
 if(!n){toast('Select a graph entity first');return}
 if(provider==='wikidata'&&['Person','Organization','Place','Event'].includes(n.type))void runWikidata(n);
 else if(provider==='rdap'&&n.type==='Domain')void runRegistration(n,'rdap');
 else if(provider==='ct'&&n.type==='Domain')void runRegistration(n,'ct');
 else if(provider==='dns'&&n.type==='Domain')void resolveDns(n,document.createElement('button'));
 else toast(`${provider.toUpperCase()} is not available for ${n.type}`);
}
const opsShortcuts=document.createElement('div');opsShortcuts.className='atlas-shortcut-modal';opsShortcuts.hidden=true;
opsShortcuts.innerHTML='<div class="atlas-shortcut-card" role="dialog" aria-modal="true" aria-labelledby="opsHelpTitle"><h2 id="opsHelpTitle">Atlas · Keyboard shortcuts</h2><p><strong>Ctrl/⌘ + `</strong> — Toggle command console<br><strong>Ctrl/⌘ + K</strong> — Command palette<br><strong>G</strong> — Toggle rectangle selection<br><strong>Shift + Click</strong> — Add or remove a graph node<br><strong>Shift + Drag</strong> — Select a rectangular region<br><strong>Drag selected node</strong> — Move the selected group<br><strong>Escape</strong> — Close menus or console<br><strong>↑ / ↓</strong> — Command history (console input)</p><button type="button" class="button primary">Close</button></div>';
document.body.append(opsShortcuts);
opsShortcuts.querySelector('button').onclick=()=>opsShortcuts.hidden=true;
opsShortcuts.addEventListener('pointerdown',ev=>{if(ev.target===opsShortcuts)opsShortcuts.hidden=true});
function opsRearrange(kind){const o=[...atlasLayout.options].find(x=>x.value===kind);if(o){atlasLayout.value=kind;atlasLayout.dispatchEvent(new Event('change'))}}
function opsMenuInit(){
 opsMenu('Investigation',[
  ['New investigation',()=>void newServerProject(false),''],
  ['Switch investigation',()=>{projectPicker.focus();projectPicker.click()},''],
  ['Save changes',()=>void settleWrites().then(()=>toast('Saved')).catch(e=>toast(e.message)),''],null,
  ['Import JSON',()=>$('importButton').click(),''],['Export JSON',()=>$('exportJson').click(),'']
 ]);
 opsMenu('Edit',[
  ['Add entity',()=>$('addEntity').click(),''],['Add relationship',()=>$('addEdge').click(),''],null,
  ['Select all nodes',()=>opsSetSelection(project.nodes.map(n=>n.id)),''],['Select neighbors',opsSelectNeighbors,''],['Clear selection',opsClearSelection,''],null,
  ['Undo group move',()=>opsUndoMove(false),''],['Redo group move',()=>opsUndoMove(true),'']
 ]);
 opsMenu('Graph',[
  ['Rectangle selection',()=>{opsMarquee=!opsMarquee;opsSyncSelection()},'G'],['Fit entire graph',fit,'F'],null,
  ['Radial layout',()=>opsRearrange('radial'),''],['Grid layout',()=>opsRearrange('grid'),''],['Hierarchy layout',()=>opsRearrange('hierarchy'),'']
 ]);
 opsMenu('Research',[
  ['Evidence review',()=>evidenceButton.click(),''],['AI assistant',()=>aiButton.click(),''],null,
  ['DNS for selected domain',()=>opsRunSelectedTransform('dns'),''],['RDAP for selected domain',()=>opsRunSelectedTransform('rdap'),''],['Certificate transparency',()=>opsRunSelectedTransform('ct'),''],['Wikidata research',()=>opsRunSelectedTransform('wikidata'),'']
 ]);
 opsMenu('Tools',[
  ['Command center · Dock',()=>opsOpenConsole('dock'),'⌘`'],['Command center · Floating',()=>opsOpenConsole('float'),''],['Command center · Expanded',()=>opsOpenConsole('max'),''],
  ['Command palette',atlasOpenCommands,'⌘K'],null,['API documentation',()=>window.open('/docs','_blank','noopener,noreferrer'),'']
 ]);
 opsMenu('View',[
  ['Toggle minimap',()=>{atlasOverview.hidden=!atlasOverview.hidden;toast(atlasOverview.hidden?'Minimap hidden':'Minimap shown')},''],
  ['Toggle analytics',()=>{document.body.classList.toggle('atlas-stats-hidden');resize();draw()},''],
  ['Close command center',opsCloseConsole,'Esc']
 ]);
 opsMenu('Help',[['Keyboard shortcuts',()=>{opsShortcuts.hidden=false},''],['Console help',()=>{opsOpenConsole('float');void opsExecute('help')},''],['About Atlas',()=>toast('Atlas Research · Operations Console · v0.11'),'']]);
 const status=document.createElement('span');status.className='atlas-menu-caption';status.textContent='ATLAS / OPERATIONS  ·  LOCAL';opsMenubar.append(status);
}

// Terminal-like command center: every command is allowlisted and mapped to Atlas actions.
const opsConsole=document.createElement('section');opsConsole.className='atlas-console mode-dock';opsConsole.hidden=true;opsConsole.setAttribute('aria-label','Atlas command center');
opsConsole.innerHTML=`<div class="atlas-console-titlebar" id="opsConsoleDrag"><span class="atlas-console-led"></span><span class="atlas-console-title">ATLAS // COMMAND CENTER</span><span class="spacer"></span><button type="button" class="atlas-console-icon" data-mode="dock" title="Dock command center">Dock</button><button type="button" class="atlas-console-icon" data-mode="float" title="Floating window">Float</button><button type="button" class="atlas-console-icon" data-mode="max" title="Expand window">Expand</button><button type="button" class="atlas-console-icon" data-mode="close" title="Close window">✕</button></div><div class="atlas-console-tabs" id="opsTabs" role="tablist"></div><div class="atlas-console-output" id="opsOutput" role="log" aria-live="polite"></div><form class="atlas-console-input-row" id="opsForm"><label for="opsInput">atlas &gt;</label><input id="opsInput" class="atlas-console-input" type="text" autocapitalize="off" autocomplete="off" spellcheck="false" placeholder="Type help to list commands" aria-label="Atlas command" maxlength="300"/><button type="submit" class="atlas-console-icon">Run ↵</button></form><div class="atlas-console-footer"><span>ATLAS COMMANDS ONLY · NO OS SHELL</span><span>↑↓ history · Tab complete</span></div>`;
document.body.append(opsConsole);
const opsOutput=$('opsOutput'),opsInput=$('opsInput'),opsTabs=$('opsTabs');
const opsSessions=[];let opsCurrentSession=0;let opsSessionId=0;
function opsNewSession(){const s={id:++opsSessionId,title:`Terminal ${opsSessionId}`,lines:[{text:'Atlas command console. Type help for available commands.',kind:'muted'}],history:[],index:0};opsSessions.push(s);opsCurrentSession=s.id;opsRenderTabs();opsRenderOutput();return s}
function opsSession(){return opsSessions.find(s=>s.id===opsCurrentSession)||opsSessions[0]}
function opsRenderTabs(){opsTabs.replaceChildren();for(const s of opsSessions){const b=document.createElement('button');b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(s.id===opsCurrentSession));b.className='atlas-console-tab'+(s.id===opsCurrentSession?' active':'');b.textContent=s.title;b.onclick=()=>{opsCurrentSession=s.id;opsRenderTabs();opsRenderOutput();opsInput.focus()};opsTabs.append(b)}const plus=document.createElement('button');plus.type='button';plus.className='atlas-console-tab atlas-console-new-tab';plus.textContent='＋';plus.title='New command tab';plus.onclick=()=>{opsNewSession();opsInput.focus()};opsTabs.append(plus)}
function opsRenderOutput(){opsOutput.replaceChildren();for(const item of opsSession().lines){const div=document.createElement('div');div.className='atlas-console-line '+(item.kind||'');div.textContent=item.text;opsOutput.append(div)}opsOutput.scrollTop=opsOutput.scrollHeight}
function opsPrint(message,kind=''){const session=opsSession();session.lines.push({text:String(message),kind});if(session.lines.length>450)session.lines.splice(0,session.lines.length-450);opsRenderOutput()}
function opsConsoleMode(mode){opsConsole.classList.remove('mode-dock','mode-float','mode-max');opsConsole.style.removeProperty('left');opsConsole.style.removeProperty('top');opsConsole.style.removeProperty('right');opsConsole.classList.add('mode-'+mode);for(const b of opsConsole.querySelectorAll('[data-mode]'))b.classList.toggle('active',b.dataset.mode===mode)}
function opsOpenConsole(mode='dock'){opsConsoleMode(mode);opsConsole.hidden=false;opsInput.focus()}
function opsCloseConsole(){opsConsole.hidden=true}
for(const button of opsConsole.querySelectorAll('[data-mode]'))button.onclick=()=>button.dataset.mode==='close'?opsCloseConsole():opsConsoleMode(button.dataset.mode);
let opsWindowDrag=null;
$('opsConsoleDrag').addEventListener('pointerdown',ev=>{
 if(!opsConsole.classList.contains('mode-float')||ev.target.closest('button'))return;
 opsWindowDrag={x:ev.clientX,y:ev.clientY,left:opsConsole.getBoundingClientRect().left,top:opsConsole.getBoundingClientRect().top};
 $('opsConsoleDrag').setPointerCapture(ev.pointerId);
});
$('opsConsoleDrag').addEventListener('pointermove',ev=>{
 if(!opsWindowDrag)return;
 opsConsole.style.left=Math.max(6,Math.min(window.innerWidth-opsConsole.offsetWidth-6,opsWindowDrag.left+ev.clientX-opsWindowDrag.x))+'px';
 opsConsole.style.top=Math.max(6,Math.min(window.innerHeight-opsConsole.offsetHeight-6,opsWindowDrag.top+ev.clientY-opsWindowDrag.y))+'px';
});
$('opsConsoleDrag').addEventListener('pointerup',()=>opsWindowDrag=null);
$('opsConsoleDrag').addEventListener('pointercancel',()=>opsWindowDrag=null);
function opsTokens(input){const result=[],pattern=/"(?:\\.|[^"\\])*"|'[^']*'|\S+/g;for(const t of input.match(pattern)||[]){if(t.startsWith('"')&&t.endsWith('"'))result.push(t.slice(1,-1).replace(/\\"/g,'"'));else if(t.startsWith("'")&&t.endsWith("'"))result.push(t.slice(1,-1));else result.push(t)}return result}
const opsCompletions=['help','status','clear','project list','project open','project new','project save','entity list','entity focus','graph select all','graph select type','graph select neighbors','graph select clear','graph select area','graph move','graph fit','graph layout radial','graph layout grid','graph layout hierarchy','graph undo','graph redo','evidence review','ai open','transform dns','transform rdap','transform ct','transform wikidata','export json','console dock','console float','console max','console hide'];
async function opsExecute(raw){
 const text=String(raw||'').trim();if(!text)return;
 opsPrint('atlas > '+text,'prompt');const args=opsTokens(text);const a=(args[0]||'').toLowerCase(),b=(args[1]||'').toLowerCase();const rest=args.slice(2).join(' ');
 try{
 if(a==='help'||a==='?')return opsPrint('COMMANDS\n  status                       Project and graph status\n  project list | open <id/name> | new | save\n  entity list [search] | focus <id/name>\n  graph select all | type <type> | neighbors | clear | area\n  graph move <dx> <dy>         Shift selected nodes in graph units\n  graph undo | redo | fit | layout <radial|grid|hierarchy>\n  evidence review               Open source audit\n  ai open                       Open the AI assistant\n  transform <dns|rdap|ct|wikidata>   On selected entity\n  export json                   Download project JSON\n  console dock | float | max | hide\n  clear                         Clear this console tab\n\nCommands are Atlas operations, not Bash/Zsh.');
 if(a==='clear'){opsSession().lines=[];opsRenderOutput();return}
 if(a==='status')return opsPrint(`${project.title}\nProject: ${activeProjectId||'loading'} · revision ${serverVersion||'—'}\nNodes: ${project.nodes.length} · Links: ${project.edges.length} · Selected: ${opsSelected.size}\nBackend: ${serverReady?'connected':'not ready'}`,'success');
 if(a==='project'){
  if(b==='list'){const list=await api('/api/projects');return opsPrint(list.map(x=>`${x.id}  ${x.title}  (v${x.version})`).join('\n')||'No projects')}
  if(b==='open'){if(!rest)return opsPrint('Usage: project open <id or full title>','error');const list=await api('/api/projects');const matches=list.filter(p=>p.id===rest||p.title.toLowerCase()===rest.toLowerCase());if(matches.length!==1)return opsPrint(matches.length?'Multiple projects match':'Project not found','error');await settleWrites();await activateServerProject(matches[0].id);return opsPrint(`Opened ${matches[0].title}`,'success')}
  if(b==='new'){await newServerProject(false);return opsPrint('New investigation request completed')}
  if(b==='save'){await settleWrites();return opsPrint('All pending changes saved','success')}
 }
 if(a==='entity'){
  if(b==='list'){const q=args.slice(2).join(' ').toLowerCase();const found=project.nodes.filter(n=>(n.label+' '+n.type).toLowerCase().includes(q));return opsPrint(found.slice(0,35).map(n=>`${n.id}  [${n.type}]  ${n.label}`).join('\n')+(found.length>35?`\n… ${found.length-35} more`:'' )||'No matches')}
  if(b==='focus'){if(!rest)return opsPrint('Usage: entity focus <id/name>','error');const match=project.nodes.filter(n=>n.id===rest||n.label.toLowerCase()===rest.toLowerCase());if(match.length!==1)return opsPrint(match.length?'Ambiguous entity name':'Entity not found','error');select('node',match[0].id);atlasFocusNode(match[0]);return opsPrint(`Focused: ${match[0].label}`,'success')}
 }
 if(a==='graph'){
  if(b==='fit'){fit();return opsPrint('Graph fitted')}
  if(b==='select'){
   const choice=(args[2]||'').toLowerCase();
   if(choice==='all')opsSetSelection(project.nodes.map(n=>n.id));
   else if(choice==='clear')opsClearSelection();
   else if(choice==='neighbors')opsSelectNeighbors();
   else if(choice==='area'){opsMarquee=true;opsSyncSelection();return opsPrint('Area selection enabled. Drag across the graph.')}
   else if(choice==='type'){const type=args.slice(3).join(' ');const matches=project.nodes.filter(n=>n.type.toLowerCase()===type.toLowerCase());if(!type)return opsPrint('Usage: graph select type <type>','error');opsSetSelection(matches.map(n=>n.id))}
   else return opsPrint('Usage: graph select all|type <type>|neighbors|clear|area','error');
   return opsPrint(`${opsSelected.size} nodes selected`,'success')
  }
  if(b==='move'){
   const dx=Number(args[2]),dy=Number(args[3]);if(args.length!==4||!Number.isFinite(dx)||!Number.isFinite(dy)||Math.abs(dx)>500||Math.abs(dy)>500)return opsPrint('Usage: graph move <dx> <dy> (maximum ±500)','error');
   if(!opsSelected.size)return opsPrint('Select nodes first, for example: graph select type Domain','error');
   const before=new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]));
   for(const n of project.nodes)if(opsSelected.has(n.id)){n.x=Math.max(-49999,Math.min(49999,n.x+dx));n.y=Math.max(-49999,Math.min(49999,n.y+dy))}
   opsSaveMove(before);return opsPrint(`Moved ${opsSelected.size} nodes by (${dx}, ${dy})`,'success')
  }
  if(b==='undo'){opsUndoMove();return opsPrint('Undid last group move')}
  if(b==='redo'){opsUndoMove(true);return opsPrint('Redid last group move')}
  if(b==='layout'&&['radial','grid','hierarchy'].includes(args[2])){opsRearrange(args[2]);return opsPrint('Layout requested')}
 }
 if(a==='evidence'&&b==='review'){evidenceButton.click();return opsPrint('Evidence review opened')}
 if(a==='ai'&&b==='open'){aiButton.click();return opsPrint('AI assistant opened')}
 if(a==='transform'&&['dns','rdap','ct','wikidata'].includes(b)){opsRunSelectedTransform(b);return opsPrint(`Requested ${b} transform on selected entity`)}
 if(a==='export'&&b==='json'){$('exportJson').click();return opsPrint('Project JSON exported')}
 if(a==='console'&&['dock','float','max','hide'].includes(b)){b==='hide'?opsCloseConsole():opsConsoleMode(b);return opsPrint('Console: '+b)}
 return opsPrint('Unknown or unsupported command. Type help for available Atlas commands.','error');
 }catch(error){opsPrint(error?.message||'Command failed','error')}
}
$('opsForm').addEventListener('submit',ev=>{ev.preventDefault();const value=opsInput.value.trim();if(!value)return;const s=opsSession();s.history.push(value);s.index=s.history.length;opsInput.value='';void opsExecute(value)});
opsInput.addEventListener('keydown',ev=>{
 const s=opsSession();if(ev.key==='ArrowUp'){ev.preventDefault();s.index=Math.max(0,s.index-1);opsInput.value=s.history[s.index]||''}
 else if(ev.key==='ArrowDown'){ev.preventDefault();s.index=Math.min(s.history.length,s.index+1);opsInput.value=s.history[s.index]||''}
 else if(ev.key==='Tab'){const input=opsInput.value.toLowerCase();const found=opsCompletions.filter(v=>v.startsWith(input));if(found.length===1){ev.preventDefault();opsInput.value=found[0]}}
});
document.addEventListener('keydown',ev=>{
 if((ev.ctrlKey||ev.metaKey)&&ev.key==='`'){ev.preventDefault();ev.stopImmediatePropagation();opsConsole.hidden?opsOpenConsole('dock'):opsCloseConsole();return}
 if(ev.key==='Escape'){
  if(!opsShortcuts.hidden){ev.preventDefault();ev.stopImmediatePropagation();opsShortcuts.hidden=true;return}
  if(!opsConsole.hidden){ev.preventDefault();ev.stopImmediatePropagation();opsCloseConsole();return}
  if(opsMenuRefs.some(x=>!x.popup.hidden)){ev.preventDefault();ev.stopImmediatePropagation();opsCloseMenus();return}
  if(opsSelected.size){ev.preventDefault();ev.stopImmediatePropagation();opsClearSelection();return}
 }
 const target=ev.target;if(target?.matches?.('input, textarea, select, [contenteditable]')||ev.ctrlKey||ev.metaKey||ev.altKey)return;
 if(ev.key.toLowerCase()==='g'&&!ev.shiftKey){ev.preventDefault();opsMarquee=!opsMarquee;opsSyncSelection()}
},true);
opsNewSession();opsMenuInit();
// Keep the application chrome synchronized with this generated release.
const opsBrandCaption=document.querySelector('.brandsub');
if(opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.11';
