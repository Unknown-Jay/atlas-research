// Atlas v0.15 Graph Intelligence: structural graph research, never auto-imported.
const intelBackdrop=document.createElement('div');
intelBackdrop.className='atlas-intel-backdrop';intelBackdrop.hidden=true;
intelBackdrop.innerHTML=`<section class="atlas-intel-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasIntelTitle">
 <header class="atlas-intel-top"><div><div class="atlas-intel-eyebrow">ATLAS / GRAPH INTELLIGENCE</div><h2 id="atlasIntelTitle">Network analysis</h2><p>Explore graph structure and trace each observation to its evidence.</p></div><button type="button" class="atlas-intel-close" id="atlasIntelClose" aria-label="Close graph intelligence">×</button></header>
 <nav class="atlas-intel-tabs" id="atlasIntelTabs" aria-label="Analysis views"></nav>
 <div class="atlas-intel-content" id="atlasIntelContent"></div>
 <footer class="atlas-intel-foot"><span id="atlasIntelStatus">Read-only · no graph modifications</span><span>Structural overlap ≠ attribution</span></footer>
</section>`;
document.body.append(intelBackdrop);
const intelContent=$('atlasIntelContent'),intelTabs=$('atlasIntelTabs');
let intelOverview=null,intelProject=null,intelTab='overview',intelLastFocus=null;
const intelViews=[['overview','Overview'],['paths','Shortest path'],['shared','Shared neighbors'],['clusters','Clusters'],['candidates','Research leads']];
function intelEl(tag,cls='',content=''){
 const e=document.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=String(content);return e;
}
function intelButton(label,handler,cls=''){
 const b=intelEl('button','atlas-intel-button '+cls,label);b.type='button';b.onclick=handler;return b;
}
function intelRow(title,sub=''){
 const r=intelEl('div','atlas-intel-row'),body=intelEl('div');body.append(intelEl('strong','',title));
 if(sub)body.append(intelEl('p','',sub));r.append(body);return {row:r,body};
}
function intelNote(text){intelContent.append(intelEl('p','atlas-intel-note',text))}
function intelSection(title){intelContent.append(intelEl('h3','atlas-intel-section',title))}
function intelEmpty(text){intelContent.append(intelEl('div','atlas-intel-empty',text))}
function intelClose(){intelBackdrop.hidden=true}
$('atlasIntelClose').onclick=intelClose;
intelBackdrop.addEventListener('pointerdown',ev=>{if(ev.target===intelBackdrop)intelClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!intelBackdrop.hidden){intelClose();ev.stopImmediatePropagation()}},true);
function intelHighlight(ids){
 opsSetSelection(ids);
 if(ids.length===1){const n=project.nodes.find(x=>x.id===ids[0]);if(n)atlasFocusNode(n)}
 intelClose();toast(`${ids.length} graph entities highlighted. Clear selection when finished.`);
}
function intelSelectionOptions(select,selectedId){
 select.replaceChildren();
 for(const node of [...project.nodes].sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id))){
  const op=document.createElement('option');op.value=node.id;op.textContent=`${node.label} · ${node.type}`;select.append(op);
 }
 if(selectedId&&project.nodes.some(n=>n.id===selectedId))select.value=selectedId;
}
function intelControlSelect(label,id,defaultId){
 const div=intelEl('div','atlas-intel-field'),lb=intelEl('label','',label),sel=document.createElement('select');sel.id=id;lb.htmlFor=id;
 intelSelectionOptions(sel,defaultId);div.append(lb,sel);return {div,sel};
}
function intelMetric(count,label){const box=intelEl('div','atlas-intel-metric');box.append(intelEl('strong','',count),intelEl('span','',label));return box}
function intelEvidenceDetails(via){
 const d=intelEl('details','atlas-intel-evidence'),s=intelEl('summary','','Inspect supporting graph records'),ul=intelEl('ul');d.append(s);
 for(const item of via){
  const li=intelEl('li');li.append(intelEl('strong','',`${item.entity.label}: `));
  const pairs=item.edges||item.evidence||[];
  for(const edge of pairs){
   const part=intelEl('div','',`${edge.id} · ${edge.label} · ${edge.confidence} · ${edge.provider||'analyst'} · ${edge.observedAt||'undated'}`);
   li.append(part);
   if(edge.citation)li.append(intelEl('div','','Citation: '+edge.citation));
   if(edge.url){
    try{const u=new URL(edge.url);if(u.protocol==='https:'||u.protocol==='http:'){
     const a=intelEl('a','',edge.url);a.href=edge.url;a.target='_blank';a.rel='noopener noreferrer';li.append(a);
    }}catch{}
   }
  }ul.append(li);
 }
 d.append(ul);return d;
}
function intelRenderOverview(){
 if(!intelOverview)return intelEmpty('No graph data has been loaded.');
 const s=intelOverview.summary,g=intelEl('div','atlas-intel-grid');
 for(const [num,label] of [[s.entities,'Entities'],[s.relationships,'Relationships'],[s.connectedComponents,'Connected components'],[s.structuralClusters,'Structural clusters']])g.append(intelMetric(num,label));
 intelContent.append(g);
 intelNote('These findings describe network topology. A highly connected entity or shared IP is not evidence of common identity, ownership or wrongdoing.');
 intelSection('Most connected entities');const list=intelEl('div','atlas-intel-list');
 for(const top of intelOverview.topConnected.slice(0,10)){
  const {row}=intelRow(`${top.entity.label} · ${top.entity.type}`,`${top.distinctNeighbors} distinct neighbor(s)`);
  row.append(intelButton('Locate',()=>intelHighlight([top.entity.id])));list.append(row);
 }
 if(!list.childElementCount)intelEmpty('Add entities and documented relationships to begin analysis.');else intelContent.append(list);
 if(intelOverview.truncated)intelNote('Analysis was bounded to avoid misleading high-volume pair generation. Some results were omitted.');
}
function intelRenderClusters(){
 intelNote('Connected components are fully disconnected subnetworks. Structural clusters use deterministic label propagation; they are visualization groups, not verified communities or identities.');
 for(const [kind,title] of [['components','Connected components'],['clusters','Structural clusters']]){
  intelSection(title);const list=intelEl('div','atlas-intel-list');
  for(const comp of (intelOverview?.[kind]||[]).slice(0,20)){
   const names=comp.preview.map(x=>x.label).join(' · ');const {row}=intelRow(`${comp.id} · ${comp.size} entities`,names);
   row.append(intelButton('Highlight',()=>intelHighlight(comp.nodeIds)));list.append(row);
  }if(list.childElementCount)intelContent.append(list);else intelEmpty('No groups to display.');
 }
}
function intelRenderCandidates(){
 intelNote('Candidate findings are research prompts based on shared graph neighbors. They are not proposed ownership or identity assertions, and Atlas will not insert new relationships automatically.');
 const list=intelEl('div','atlas-intel-list');
 for(const candidate of intelOverview?.candidates||[]){
  const {row,body}=intelRow(`${candidate.left.label} ↔ ${candidate.right.label}`,
    `${candidate.sharedCount} shared neighbor(s) · ${candidate.fullySourcedPaths} source-backed path(s) · ${candidate.documentedPaths} documented path(s)`);
  body.append(intelEvidenceDetails(candidate.via));
  row.append(intelButton('Highlight',()=>intelHighlight([candidate.left.id,candidate.right.id,...candidate.via.map(x=>x.entity.id)])));
  list.append(row);
 }
 if(!list.childElementCount)intelEmpty('No additional two-hop overlaps found in this investigation.');else intelContent.append(list);
}
async function intelRunPath(){
 const one=$('intelPathFrom'),two=$('intelPathTo'),only=$('intelDocumented'),out=$('intelPathResults');out.replaceChildren();
 if(!one?.value||!two?.value)return;
 out.append(intelEl('p','', 'Calculating shortest path…'));
 try{
  const result=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/graph-intelligence/path`,{
   method:'POST',body:JSON.stringify({sourceId:one.value,targetId:two.value,documentedOnly:only.checked,maxHops:12})});
  out.replaceChildren();
  if(!result.found){out.append(intelEl('div','atlas-intel-empty',result.notice));return}
  const {row,body}=intelRow(`${result.hops} hop(s): ${result.nodes.map(n=>n.label).join(' → ')}`,
    'Path direction is analytical only; supporting edge directions and sources remain unchanged.');
  body.append(intelEvidenceDetails(result.steps.map((e,i)=>({entity:result.nodes[i+1],edges:[e]}))));
  row.append(intelButton('Highlight path',()=>intelHighlight(result.nodes.map(n=>n.id)),'atlas-intel-primary'));out.append(row);
 }catch(err){out.replaceChildren(intelEl('div','atlas-intel-empty',err.message||'Path request failed'))}
}
function intelRenderPath(){
 intelNote('Shortest paths use graph connections as undirected links for exploration. “Source-backed documented only” requires both a Documented label and a citation or source URL.');
 const controls=intelEl('div','atlas-intel-controls');
 const sel=selected?.kind==='node'?selected.id:null;
 const a=intelControlSelect('From entity','intelPathFrom',sel||project.nodes[0]?.id);
 const b=intelControlSelect('To entity','intelPathTo',project.nodes.find(n=>n.id!==a.sel.value)?.id);
 const toggle=intelEl('label','atlas-intel-toggle'),cb=document.createElement('input');cb.type='checkbox';cb.id='intelDocumented';toggle.append(cb,document.createTextNode('Source-backed documented only'));
 controls.append(a.div,b.div,toggle,intelButton('Find path',()=>void intelRunPath(),'atlas-intel-primary'));intelContent.append(controls);
 const out=intelEl('div','atlas-intel-list');out.id='intelPathResults';intelContent.append(out);
 if(project.nodes.length>=2)void intelRunPath();else intelEmpty('Add at least two entities to find a path.');
}
async function intelRunShared(){
 const sel=$('intelSharedEntity'),cb=$('intelSharedDocumented'),list=$('intelSharedResults');list.replaceChildren();
 if(!sel.value)return;
 list.append(intelEl('p','','Looking for shared neighbors…'));
 try{
  const r=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/graph-intelligence/shared?entity_id=${encodeURIComponent(sel.value)}&documented_only=${cb.checked}`);
  list.replaceChildren();
  for(const candidate of r.matches){
   const {row,body}=intelRow(`${candidate.entity.label} · ${candidate.entity.type}`,
    `${candidate.sharedCount} mutual neighbor(s) · ${candidate.fullySourcedPaths} source-backed path(s)${candidate.directlyConnected?' · already connected':''}`);
   body.append(intelEvidenceDetails(candidate.sharedNeighbors.map(x=>({...x,edges:x.evidence}))));
   row.append(intelButton('Highlight',()=>intelHighlight([sel.value,candidate.entity.id,...candidate.sharedNeighbors.map(x=>x.entity.id)])));
   list.append(row);
  }
  if(!r.matches.length)list.append(intelEl('div','atlas-intel-empty','No shared-neighbor matches.'));
 }catch(err){list.replaceChildren(intelEl('div','atlas-intel-empty',err.message||'Analysis failed'))}
}
function intelRenderShared(){
 intelNote('Compare one entity against other entities by the neighbors they share, with individual supporting graph records.');
 const controls=intelEl('div','atlas-intel-controls');
 const s=intelControlSelect('Focus entity','intelSharedEntity',selected?.kind==='node'?selected.id:project.nodes[0]?.id);
 const cb=document.createElement('input');cb.type='checkbox';cb.id='intelSharedDocumented';
 const label=intelEl('label','atlas-intel-toggle');label.append(cb,document.createTextNode('Source-backed documented only'));
 controls.append(s.div,label,intelButton('Find overlaps',()=>void intelRunShared(),'atlas-intel-primary'));intelContent.append(controls);
 const results=intelEl('div','atlas-intel-list');results.id='intelSharedResults';intelContent.append(results);
 if(project.nodes.length)void intelRunShared();else intelEmpty('Add entities to begin.');
}
function intelRender(){
 intelTabs.replaceChildren();intelContent.replaceChildren();
 for(const [id,title] of intelViews){const b=intelEl('button','atlas-intel-tab'+(intelTab===id?' active':''),title);
  b.type='button';b.setAttribute('aria-current',String(intelTab===id));b.onclick=()=>{intelTab=id;intelRender()};intelTabs.append(b)}
 if(!intelOverview){intelEmpty('Choose a saved investigation to analyze.');return}
 if(intelTab==='overview')intelRenderOverview();
 if(intelTab==='paths')intelRenderPath();
 if(intelTab==='shared')intelRenderShared();
 if(intelTab==='clusters')intelRenderClusters();
 if(intelTab==='candidates')intelRenderCandidates();
 $('atlasIntelStatus').textContent=`${project.title} · database revision ${intelOverview.version} · read-only analysis`;
}
async function intelOpen(tab='overview'){
 if(!activeProjectId){toast('Open a database project first');return}
 intelTab=intelViews.some(v=>v[0]===tab)?tab:'overview';intelBackdrop.hidden=false;
 intelContent.replaceChildren(intelEl('p','','Loading saved network analysis…'));
 try{
  await settleWrites();
  const id=activeProjectId;
  intelOverview=await api(`/api/projects/${encodeURIComponent(id)}/graph-intelligence`);
  if(activeProjectId!==id){intelClose();return}
  intelProject=id;intelRender();
 }catch(err){intelContent.replaceChildren(intelEl('div','atlas-intel-empty','Unable to analyze the saved project: '+(err.message||err)))}
}
const intelGraphMenu=opsMenuRefs.find(x=>x.button.textContent==='Graph');
if(intelGraphMenu){
 const btn=document.createElement('button');btn.className='atlas-menu-item';btn.type='button';btn.setAttribute('role','menuitem');
 btn.append(intelEl('span','','Graph intelligence'),intelEl('small','','Paths / overlaps / clusters'));
 btn.onclick=()=>{opsCloseMenus();void intelOpen()};intelGraphMenu.popup.append(btn);
}
const intelLaunch=intelButton('Network analysis',()=>void intelOpen(),'atlas-intel-trigger');
intelLaunch.title='Analyze network relationships and review structural overlap without creating links';
$('canvaswrap').append(intelLaunch);
const intelPriorOpsExecute=opsExecute;
opsCompletions.push('intel overview','intel path','intel shared','intel clusters','intel candidates','graph analyze');
opsExecute=async function(raw){
 const args=opsTokens(String(raw||'').trim());const cmd=(args[0]||'').toLowerCase();
 if(cmd!=='intel'&&!(cmd==='graph'&&(args[1]||'').toLowerCase()==='analyze')){
  await intelPriorOpsExecute(raw);
  if(cmd==='help')opsPrint('GRAPH INTELLIGENCE\n  intel overview            Network metrics and top nodes\n  intel path               Shortest-path finder\n  intel shared             Shared-neighbor analysis\n  intel clusters           Components and structural clusters\n  intel candidates         Evidence-backed research leads\n  graph analyze            Open graph intelligence');
  return;
 }
 const mode=cmd==='graph'?'overview':(args[1]||'overview').toLowerCase();
 const tab={overview:'overview',path:'paths',shared:'shared',clusters:'clusters',candidates:'candidates'}[mode];
 if(!tab){opsPrint('Usage: intel overview|path|shared|clusters|candidates','error');return}
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');await intelOpen(tab);
 opsPrint('Graph intelligence opened. Findings are read-only and require verification.','success');
};
// New visual controls reuse Blacksite styling; use a dedicated launcher rather than changing saved graph data.
if(typeof opsBrandCaption!=='undefined' && opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.15';
