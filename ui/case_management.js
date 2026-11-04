// Atlas v0.17 Case Management. All writes use authenticated API and explicit review.
// No arbitrary shell commands; no dynamic user content inserted as HTML.
const caseOverlay=document.createElement('div');caseOverlay.className='atlas-case-overlay';caseOverlay.hidden=true;
caseOverlay.innerHTML=`<section class="atlas-case-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasCaseTitle"><div class="atlas-case-head"><div><strong id="atlasCaseTitle">CASE MANAGEMENT</strong><small id="atlasCaseSubtitle">Snapshots · Collections · Sources · Reports</small></div><button class="atlas-case-btn" type="button" id="atlasCaseClose" aria-label="Close case manager">✕ Close</button></div><div class="atlas-case-tabs" role="tablist" id="atlasCaseTabs"></div><div class="atlas-case-body" id="atlasCaseBody"></div><div class="atlas-case-footer"><span>ATLAS / CASE MANAGEMENT</span><span id="atlasCaseStatus" role="status">Ready</span></div></section>`;
document.body.append(caseOverlay);
const caseBody=document.getElementById('atlasCaseBody'),caseStatus=document.getElementById('atlasCaseStatus');
const caseTabs=[['overview','Investigation'],['snapshots','Snapshots'],['collections','Collections'],['sources','Sources'],['report','Report']];
let caseActiveTab='overview';
function caseE(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el}
function caseButton(label,cb,kind=''){const b=caseE('button','atlas-case-btn '+kind,label);b.type='button';b.onclick=cb;return b}
function caseRow(title,subtitle,buttons=[]){const row=caseE('div','atlas-case-row'),left=caseE('div');left.append(caseE('strong','',title),caseE('small','',subtitle));const actions=caseE('div','atlas-case-actions');for(const b of buttons)actions.append(b);row.append(left,actions);return row}
function caseField(label,placeholder='',multiline=false){const wrap=caseE('div','atlas-case-field'),caption=caseE('label','',label),input=document.createElement(multiline?'textarea':'input');if(!multiline)input.type='text';input.placeholder=placeholder;wrap.append(caption,input);return {wrap,input}}
function caseHint(text){return caseE('p','atlas-case-note',text)}
function caseMessage(text){caseStatus.textContent=text}
function casePath(suffix=''){return `/api/projects/${encodeURIComponent(activeProjectId)}${suffix}`}
function caseClose(){caseOverlay.hidden=true}
document.getElementById('atlasCaseClose').onclick=caseClose;
caseOverlay.addEventListener('pointerdown',ev=>{if(ev.target===caseOverlay)caseClose()});
function caseOpen(tab='overview'){if(!activeProjectId){toast('Open a project first');return}caseActiveTab=tab;caseOverlay.hidden=false;void caseRender()}
async function caseRender(){
 const tabs=document.getElementById('atlasCaseTabs');tabs.replaceChildren();
 for(const [id,title] of caseTabs){const b=caseButton(title,()=>{caseActiveTab=id;void caseRender()});b.className=id===caseActiveTab?'active':'';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(id===caseActiveTab));tabs.append(b)}
 caseBody.replaceChildren();caseMessage('Ready');
 try{
  if(caseActiveTab==='overview')return caseOverview();
  if(caseActiveTab==='snapshots')return await caseSnapshots();
  if(caseActiveTab==='collections')return await caseCollections();
  if(caseActiveTab==='sources')return await caseSources();
  if(caseActiveTab==='report')return await caseReport();
 }catch(err){caseBody.append(caseHint('Unable to load case information: '+err.message));caseMessage('Error')}
}
function caseOverview(){
 caseBody.append(caseE('h3','',project.title),caseHint(`Project ${activeProjectId} · Revision ${serverVersion} · ${project.nodes.length} entities · ${project.edges.length} relationships.`));
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Investigation management'),caseHint('Changes are saved to PostgreSQL. Use snapshots for recovery and export JSON for portable backups.'));
 const actions=caseE('div','atlas-case-actions');actions.append(caseButton('Save case snapshot',()=>caseOpen('snapshots'),'primary'),caseButton('Printable report',()=>caseOpen('report')),caseButton('Export JSON backup',()=>$('exportJson').click()));area.append(actions);caseBody.append(area);
 const danger=caseE('div','atlas-case-section');danger.append(caseE('h3','','Danger zone'),caseHint('Deleting a project permanently removes its graph, saved collections, snapshots, source records, and workflow history. Export a backup first.'));
 danger.append(caseButton('Delete investigation…',()=>void caseDeleteProjectDialog(),'danger'));caseBody.append(danger);
}
async function caseDeleteProjectDialog(){
 try{await settleWrites()}catch(err){caseMessage('Save or export unsaved changes first: '+err.message);return}
 caseBody.replaceChildren();caseBody.append(caseE('h3','','Delete investigation'),caseE('div','atlas-case-warning','This action permanently deletes this investigation and its saved records. It cannot be undone in Atlas.'));
 caseBody.append(caseHint('Type the exact project name to confirm: '+project.title));
 const {wrap,input}=caseField('Confirmation name','Exact investigation name');caseBody.append(wrap);
 const actions=caseE('div','atlas-case-actions');
 actions.append(caseButton('Export JSON first',()=>$('exportJson').click()));
 const confirm=caseButton('Permanently delete',async()=>{
  if(input.value!==project.title){caseMessage('The confirmation name does not match');return}
  if(!window.confirm('Final confirmation: permanently delete '+project.title+' and all its records?'))return;
  confirm.disabled=true;
  try{await api(casePath(),{method:'DELETE',body:JSON.stringify({title:project.title,projectVersion:serverVersion})});
   serverReady=false;activeProjectId=null;serverVersion=null;desiredSnapshot=null;
   let list=await api('/api/projects');let next=list[0];
   if(!next)next=await api('/api/projects',{method:'POST',body:JSON.stringify({title:'Untitled research'})});
   caseClose();await activateServerProject(next.id);toast('Investigation deleted');
  }catch(err){caseMessage('Deletion failed: '+err.message);confirm.disabled=false}
 },'danger');actions.append(confirm,caseButton('Cancel',()=>void caseRender()));caseBody.append(actions);input.focus();
}
async function caseSnapshots(){
 const section=caseE('div','atlas-case-section');section.append(caseE('h3','','Save a recoverable case snapshot'),caseHint('A snapshot captures the current graph and its source metadata at one database revision.'));
 const name=caseField('Snapshot name','Before research enrichment');const note=caseField('Notes (optional)','Purpose and context for this snapshot',true);section.append(name.wrap,note.wrap);
 section.append(caseButton('Create snapshot',async()=>{try{await settleWrites();const title=name.input.value.trim();if(!title)return caseMessage('Enter a snapshot name');await api(casePath('/snapshots'),{method:'POST',body:JSON.stringify({name:title,note:note.input.value,projectVersion:serverVersion})});await caseRender();caseMessage('Snapshot saved')}catch(err){caseMessage('Unable to save: '+err.message)}},'primary'));
 caseBody.append(section,caseE('h3','','Saved snapshots'));
 const rows=await api(casePath('/snapshots'));
 if(!rows.length)caseBody.append(caseHint('No snapshots recorded yet.'));
 for(const s of rows){caseBody.append(caseRow(s.name,`${s.note||'No notes'} · ${s.entities} entities · revision ${s.graphVersion} · ${s.createdAt}`, [caseButton('Restore…',async()=>{
  if(!window.confirm(`Restore "${s.name}"? Atlas will save a recovery snapshot of your current graph first.`))return;
  try{await settleWrites();await api(casePath('/snapshots/'+encodeURIComponent(s.id)+'/restore'),{method:'POST',body:JSON.stringify({projectVersion:serverVersion})});await activateServerProject(activeProjectId);await caseRender();caseMessage('Snapshot restored; previous graph backed up')}catch(err){caseMessage('Restore failed: '+err.message)}
 })]))}
}
async function caseCollections(){
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Create a named graph collection'),caseHint(`Currently selected: ${opsSelected.size} nodes. Collections remember the IDs of selected entities; they do not duplicate the research graph.`));
 const name=caseField('Collection name','Infrastructure cluster');area.append(name.wrap);
 area.append(caseButton('Save selected nodes as collection',async()=>{try{await settleWrites();if(!opsSelected.size)return caseMessage('Select some graph nodes first');const title=name.input.value.trim();if(!title)return caseMessage('Enter a collection name');await api(casePath('/collections'),{method:'POST',body:JSON.stringify({name:title,entityIds:[...opsSelected],projectVersion:serverVersion})});await caseRender();caseMessage('Collection saved')}catch(err){caseMessage(err.message)}},'primary'));
 caseBody.append(area,caseE('h3','','Saved collections'));
 const rows=await api(casePath('/collections'));if(!rows.length)caseBody.append(caseHint('No collections saved yet.'));
 for(const c of rows)caseBody.append(caseRow(c.name,`${c.entityIds.length} entities · ${c.createdAt}`,[caseButton('Select on graph',()=>{opsSetSelection(c.entityIds);caseClose();toast(`${c.entityIds.length} nodes selected`)}),caseButton('Delete',async()=>{if(!confirm('Delete only the saved collection "'+c.name+'"? The underlying nodes stay in the graph.'))return;try{await api(casePath('/collections/'+encodeURIComponent(c.id)),{method:'DELETE'});await caseRender()}catch(err){caseMessage(err.message)}},'danger')]));
}
async function caseSources(){
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Register research source'),caseHint('Record a source independent of an individual graph edge. Link it to selected entities if needed.'));
 const title=caseField('Source title','Document title / archive reference');const url=caseField('Public source URL (optional)','https://...');const citation=caseField('Citation / bibliographic reference','Publisher, title, date, page');const notes=caseField('Research notes','What does this source actually establish?',true);area.append(title.wrap,url.wrap,citation.wrap,notes.wrap);
 area.append(caseButton('Register source',async()=>{try{if(!title.input.value.trim())return caseMessage('Enter a source title');await api(casePath('/sources'),{method:'POST',body:JSON.stringify({title:title.input.value.trim(),url:url.input.value.trim(),citation:citation.input.value.trim(),notes:notes.input.value,entityIds:[...opsSelected]})});await caseRender();caseMessage('Source registered')}catch(err){caseMessage('Cannot register source: '+err.message)}},'primary'));
 caseBody.append(area,caseE('h3','','Case source register'));
 const rows=await api(casePath('/sources'));if(!rows.length)caseBody.append(caseHint('No manually registered sources. Graph edge citations are still available in reports.'));
 for(const s of rows){const buttons=[];if(s.url){const open=caseButton('Open source',()=>window.open(s.url,'_blank','noopener,noreferrer'));buttons.push(open)}caseBody.append(caseRow(s.title,`${s.citation||s.url||'No citation'} · ${s.entityIds.length} linked entities · ${s.notes||'No notes'}`,buttons))}
}
async function caseReport(){
 caseBody.append(caseHint('This report is generated from the current saved database revision. It includes entity descriptions, relationship evidence, and registered source records, with explicit evidence limitations.'));
 const report=await api(casePath('/report'));const m=report.summary;
 caseBody.append(caseE('div','atlas-case-summary',`${m.entities} entities · ${m.relationships} relationships · ${m.sourceCoveragePercent}% source coverage · ${m.registeredSources} registered sources`));
 const buttons=caseE('div','atlas-case-actions');
 buttons.append(caseButton('Download printable HTML report',()=>{
  const blob=new Blob([report.html],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='atlas-case-report-'+new Date().toISOString().slice(0,10)+'.html';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
 },'primary'));
 buttons.append(caseButton('Preview report',()=>{const blob=new Blob([report.html],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob);window.open(url,'_blank','noopener,noreferrer');setTimeout(()=>URL.revokeObjectURL(url),120000)}));
 buttons.append(caseButton('Export project JSON',()=>$('exportJson').click()));caseBody.append(buttons);
 caseBody.append(caseHint('The HTML report can be printed or saved to PDF from your browser. A source citation does not by itself establish that a claim is true.'));
}
async function caseDeleteSelected(){
 const ids=[...opsSelected];if(!ids.length){toast('Select nodes first using Shift-click or Select area');return}
 const incident=project.edges.filter(e=>ids.includes(e.source)||ids.includes(e.target)).length;
 if(!window.confirm(`Delete ${ids.length} selected entities and ${incident} associated relationships? Atlas will create a recovery snapshot first.`))return;
 try{await settleWrites();const result=await api(casePath('/nodes/bulk-delete'),{method:'POST',body:JSON.stringify({ids,projectVersion:serverVersion})});
  await activateServerProject(activeProjectId);toast(`Deleted ${result.deletedNodes} nodes and ${result.deletedRelationships} links. Recovery snapshot saved.`);
 }catch(err){toast('Bulk deletion failed: '+err.message+' · Reload if the project has changed')}
}
// Native menu and console integration: adds actions to existing menus.
function caseInsertMenu(menuName,label,handler){const ref=opsMenuRefs.find(x=>x.button.textContent===menuName);if(!ref)return;const el=caseButton(label,()=>{opsCloseMenus();handler()});el.className='atlas-menu-item';el.setAttribute('role','menuitem');ref.popup.append(el)}
caseInsertMenu('Investigation','Manage case…',()=>caseOpen('overview'));
caseInsertMenu('Investigation','Delete investigation…',()=>{caseOpen('overview');void caseDeleteProjectDialog()});
caseInsertMenu('Edit','Delete selected entities…',()=>void caseDeleteSelected());
caseInsertMenu('Tools','Case management…',()=>caseOpen('overview'));
opsMenu('Cases', [['Manage case',()=>caseOpen('overview'),''],['Snapshots',()=>caseOpen('snapshots'),''],['Collections',()=>caseOpen('collections'),''],['Source register',()=>caseOpen('sources'),''],['Generate report',()=>caseOpen('report'),'']]);
opsControls.append(caseButton('Delete selected',()=>void caseDeleteSelected(),'danger'));
const caseOldExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());const first=(args[0]||'').toLowerCase();if(first!=='case'&&!(first==='graph'&&args[1]==='delete'))return caseOldExecute(raw);
 opsPrint('atlas > '+raw,'prompt');const sub=(args[1]||'').toLowerCase();
 if(first==='graph'&&sub==='delete'){await caseDeleteSelected();return opsPrint('Deletion requires interactive confirmation and saves a recovery snapshot.','muted')}
 const tabs={open:'overview',snapshots:'snapshots',collections:'collections',sources:'sources',report:'report'};
 if(sub in tabs){caseOpen(tabs[sub]);return opsPrint('Case management opened: '+sub)}
 if(sub==='delete'){caseOpen('overview');await caseDeleteProjectDialog();return opsPrint('Project deletion requires exact-title confirmation.','muted')}
 return opsPrint('Usage: case open | snapshots | collections | sources | report | delete | graph delete selected','error');
};
opsCompletions.push('case open','case snapshots','case collections','case sources','case report','case delete','graph delete selected');
