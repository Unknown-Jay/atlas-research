// Atlas v0.31.2 — bounded searches and project-scoped saved graph filter views.
// Read-only previews. No graph data is copied or written by search operations.
const atlasViewsOverlay=document.createElement('div');
atlasViewsOverlay.id='atlasGraphViews';atlasViewsOverlay.className='atlas-views-backdrop';atlasViewsOverlay.hidden=true;
atlasViewsOverlay.innerHTML=`<section class="atlas-views-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasViewsTitle">
 <header class="atlas-views-header"><div><small>ATLAS / GRAPH DISCOVERY</small><h2 id="atlasViewsTitle">Advanced Search &amp; Saved Views</h2></div><button type="button" id="atlasViewsClose" aria-label="Close Advanced Search">×</button></header>
 <p class="fineprint">Search saved entities and relationships without modifying the investigation. Saved views are reusable filter definitions, not evidence snapshots. Results reflect the current graph revision.</p>
 <div class="atlas-views-controls">
 <label>Entity text (label, citation, ID, notes)<input class="input" id="atlasViewsEntityText" maxlength="130" placeholder="e.g. example.org"></label>
 <label>Relationship text (label, citation, provider)<input class="input" id="atlasViewsRelationshipText" maxlength="130" placeholder="e.g. ownership"></label>
 <label>Entity types <small>(⌘/Ctrl-click to select multiple)</small><select class="input" multiple size="5" id="atlasViewsTypes"></select></label>
 <label>Relationship evidence<select class="input" id="atlasViewsEvidence"><option value="all">All relationships</option><option value="source-backed">Source-backed only</option><option value="documented">Documented + source-backed</option></select></label>
 <label>Maximum entities<input class="input" type="number" id="atlasViewsMaxNodes" min="1" max="200" value="100"></label>
 <label>Maximum relationships<input class="input" type="number" id="atlasViewsMaxEdges" min="1" max="300" value="150"></label>
 </div>
 <div class="atlas-views-actions"><button id="atlasViewsSearch" class="button primary" type="button">Search graph</button><button id="atlasViewsReset" class="button quiet" type="button">Reset filters</button></div>
 <div class="atlas-views-saved"><label>Saved view<select class="input" id="atlasViewsSaved"><option value="">New / unsaved search</option></select></label>
 <label>View name<input class="input" id="atlasViewsName" maxlength="100" placeholder="e.g. Documented domain connections"></label></div>
 <div class="atlas-views-actions"><button id="atlasViewsSave" type="button" class="button primary">Save new view</button><button id="atlasViewsUpdate" type="button" class="button quiet">Update selected</button><button id="atlasViewsDelete" type="button" class="button quiet">Delete selected</button></div>
 <p id="atlasViewsStatus" role="status" aria-live="polite"></p>
 <div id="atlasViewsResults" class="atlas-views-results"></div>
 </section>`;
document.body.append(atlasViewsOverlay);
const gv=id=>document.getElementById(id);
for(const type of Object.keys(TYPES))gv('atlasViewsTypes').add(new Option(type,type));
let gvEpoch=0,gvBusy=false,gvDefinitions=[];
const gvBase=()=>`/api/projects/${encodeURIComponent(activeProjectId)}/graph-views`;
const gvStatus=v=>gv('atlasViewsStatus').textContent=v;
function gvFilters(){return {
 entityText:gv('atlasViewsEntityText').value.trim(),relationshipText:gv('atlasViewsRelationshipText').value.trim(),
 entityTypes:[...gv('atlasViewsTypes').selectedOptions].map(o=>o.value),evidence:gv('atlasViewsEvidence').value,
 maxNodes:Number(gv('atlasViewsMaxNodes').value),maxEdges:Number(gv('atlasViewsMaxEdges').value),
}}
function gvFill(filters){
 gv('atlasViewsEntityText').value=filters.entityText||'';
 gv('atlasViewsRelationshipText').value=filters.relationshipText||'';
 for(const o of gv('atlasViewsTypes').options)o.selected=(filters.entityTypes||[]).includes(o.value);
 gv('atlasViewsEvidence').value=filters.evidence||'all';
 gv('atlasViewsMaxNodes').value=filters.maxNodes||100;
 gv('atlasViewsMaxEdges').value=filters.maxEdges||150;
}
function gvRecord(){return gvDefinitions.find(x=>x.id===gv('atlasViewsSaved').value)}
function gvClose(){atlasViewsOverlay.hidden=true;gvEpoch++}
gv('atlasViewsClose').onclick=gvClose;
atlasViewsOverlay.addEventListener('pointerdown',e=>{if(e.target===atlasViewsOverlay)gvClose()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!atlasViewsOverlay.hidden){gvClose();e.stopImmediatePropagation()}},true);
function gvRefreshChoices(selectedId=''){
 const sel=gv('atlasViewsSaved');sel.replaceChildren(new Option('New / unsaved search',''));
 for(const row of gvDefinitions)sel.add(new Option(`${row.name} · v${row.version}`,row.id));
 sel.value=selectedId;
}
async function gvLoadSaved(){
 const epoch=gvEpoch,pid=activeProjectId,prior=gv('atlasViewsSaved').value;
 const rows=await api(gvBase());if(epoch!==gvEpoch||pid!==activeProjectId)return;
 gvDefinitions=rows;gvRefreshChoices(rows.some(x=>x.id===prior)?prior:'');
}
function gvPreview(result){
 const target=gv('atlasViewsResults');target.replaceChildren();
 const intro=make('div','atlas-views-summary',`${result.nodeCount} entities · ${result.edgeCount} relationships · graph revision ${result.projectVersion}${result.truncated?' · RESULTS TRUNCATED':''}`);
 target.append(intro);
 if(result.truncated)target.append(make('p','fineprint','Results reached a safety limit. Tighten filters to see other matches; do not treat the visible set as exhaustive.'));
 if(!result.nodes.length){target.append(make('p','fineprint','No matching graph records.'));return}
 // SVG is an independent, read-only visualization. Labels use textContent, never HTML.
 const NS='http://www.w3.org/2000/svg',svg=document.createElementNS(NS,'svg');
 svg.setAttribute('viewBox','0 0 680 320');svg.setAttribute('role','img');svg.setAttribute('aria-label','Filtered relationship graph');
 svg.classList.add('atlas-views-svg');
 const ns=(name,attributes)=>{const el=document.createElementNS(NS,name);for(const [k,v] of Object.entries(attributes))el.setAttribute(k,String(v));return el};
 const values=result.nodes;let coords=values.map(n=>({x:Number(n.x)||0,y:Number(n.y)||0}));
 const unique=new Set(coords.map(p=>p.x+','+p.y));
 if(unique.size<Math.min(2,coords.length))coords=coords.map((_,i)=>({x:Math.cos(i*2*Math.PI/coords.length)*250,y:Math.sin(i*2*Math.PI/coords.length)*110}));
 const xs=coords.map(p=>p.x),ys=coords.map(p=>p.y);const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
 const width=Math.max(1,maxX-minX),height=Math.max(1,maxY-minY);
 const positions=new Map(values.map((n,i)=>[n.id,{x:40+(coords[i].x-minX)/width*600,y:35+(coords[i].y-minY)/height*250}]));
 for(const edge of result.edges){const a=positions.get(edge.source),b=positions.get(edge.target);if(!a||!b)continue;
  const line=ns('line',{x1:a.x,y1:a.y,x2:b.x,y2:b.y,stroke:edge.confidence==='Documented'?'#73d2b4':'#738fa6','stroke-width':edge.confidence==='Documented'?2.6:1.6});
  const title=ns('title',{});title.textContent=`${edge.label} · ${edge.confidence} · ${edge.citation||'No citation'}`;line.append(title);svg.append(line);
 }
 for(const node of values){const p=positions.get(node.id);const group=ns('g',{tabindex:'0',role:'button','aria-label':`Inspect ${node.label}`});group.classList.add('atlas-views-node');
  const circle=ns('circle',{cx:p.x,cy:p.y,r:9,fill:TYPES[node.type]||'#7dabc0'});
  const label=ns('text',{x:p.x+11,y:p.y+3,'font-size':10,fill:'#e0edf5'});label.textContent=node.label.slice(0,22);
  const title=ns('title',{});title.textContent=node.label+' · '+node.type;
  group.append(circle,label,title);
  const inspect=()=>{const live=project.nodes.find(n=>n.id===node.id);if(!live){gvStatus('This entity is no longer present in your local graph. Reload the investigation.');return}select('node',node.id);atlasFocusNode(live);gvStatus('Selected '+node.label+' in the main graph (view remains read-only).')};
  group.addEventListener('click',inspect);group.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();inspect()}});svg.append(group);
 }
 target.append(svg);
 const list=make('div','atlas-views-list');
 for(const edge of result.edges.slice(0,60)){
  const a=values.find(n=>n.id===edge.source),b=values.find(n=>n.id===edge.target);
  const card=make('div','atlas-views-edge',`${a?.label||edge.source} → ${b?.label||edge.target} · ${edge.label}`);
  card.append(make('small','',`${edge.confidence} · ${edge.citation||edge.url||'No recorded source'}`));list.append(card);
 }
 target.append(make('h3','','Relationships'),list);
}
async function gvSearch(saved=false){
 if(gvBusy||!activeProjectId)return;const epoch=gvEpoch,pid=activeProjectId;gvBusy=true;gv('atlasViewsSearch').disabled=true;
 try{
  await settleWrites();if(epoch!==gvEpoch||pid!==activeProjectId)return;
  gvStatus('Searching saved graph records…');
  const record=gvRecord();
  const result=saved&&record?
    await api(`${gvBase()}/${encodeURIComponent(record.id)}/results?projectVersion=${serverVersion}`):
    await api(`/api/projects/${encodeURIComponent(pid)}/graph-search/query`,{method:'POST',body:JSON.stringify({...gvFilters(),projectVersion:serverVersion})});
  if(epoch!==gvEpoch||pid!==activeProjectId)return;
  gvPreview(result);gvStatus(`${result.nodeCount} entities, ${result.edgeCount} relationships. ${result.truncated?'Search truncated; refine filters.':'No graph changes.'}`);
 }catch(err){if(epoch===gvEpoch)gvStatus('Search failed: '+err.message)}
 finally{gvBusy=false;gv('atlasViewsSearch').disabled=false}
}
async function gvSave(mode){
 if(gvBusy||!activeProjectId)return;const epoch=gvEpoch,pid=activeProjectId,record=gvRecord();
 if(mode!=='create'&&!record){gvStatus('Choose a saved view first.');return}
 if(mode==='delete'&&!confirm('Delete this saved filter definition? The graph will not change.'))return;
 gvBusy=true;
 try{
  const path=gvBase(),definition={name:gv('atlasViewsName').value.trim(),filters:gvFilters()};
  let response;
  if(mode==='create')response=await api(path,{method:'POST',body:JSON.stringify(definition)});
  if(mode==='update')response=await api(path+'/'+encodeURIComponent(record.id),{method:'PUT',body:JSON.stringify({...definition,expectedVersion:record.version})});
  if(mode==='delete')response=await api(path+'/'+encodeURIComponent(record.id)+'?expectedVersion='+record.version,{method:'DELETE'});
  if(epoch!==gvEpoch||pid!==activeProjectId)return;
  await gvLoadSaved();
  if(mode!=='delete'&&response){gvRefreshChoices(response.id);gv('atlasViewsName').value=response.name}
  if(mode==='delete')gv('atlasViewsName').value='';
  gvStatus(mode==='delete'?'Saved filter deleted; graph unchanged.':`Saved view ${response.name} v${response.version}. Graph unchanged.`);
 }catch(err){if(epoch===gvEpoch)gvStatus('Saved-view action failed: '+err.message)}
 finally{gvBusy=false}
}
async function gvOpen(){
 if(!activeProjectId){toast('Connect to an investigation first');return}
 gvEpoch++;gvDefinitions=[];gv('atlasViewsName').value='';gvFill({});gv('atlasViewsResults').replaceChildren();
 atlasViewsOverlay.hidden=false;gvStatus('Loading saved search definitions…');
 try{await gvLoadSaved();gvStatus('Choose filters and search.')}catch(err){gvStatus('Could not load saved views: '+err.message)}
}
gv('atlasViewsSearch').onclick=()=>void gvSearch();
gv('atlasViewsReset').onclick=()=>{gvFill({});gv('atlasViewsSaved').value='';gv('atlasViewsName').value='';gv('atlasViewsResults').replaceChildren();gvStatus('Filters reset.');};
gv('atlasViewsSaved').onchange=()=>{const record=gvRecord();if(!record){gvStatus('Create a new search or save a view.');return}
 gvFill(record.filters);gv('atlasViewsName').value=record.name;void gvSearch(true);
};
gv('atlasViewsSave').onclick=()=>void gvSave('create');
gv('atlasViewsUpdate').onclick=()=>void gvSave('update');
gv('atlasViewsDelete').onclick=()=>void gvSave('delete');
const gvMenu=opsMenuRefs.find(item=>item.button.textContent==='Graph');
if(gvMenu){const button=make('button','atlas-menu-item','Advanced Search · Saved Views');button.type='button';button.setAttribute('role','menuitem');button.onclick=()=>{opsCloseMenus();void gvOpen()};gvMenu.popup.append(button)}
