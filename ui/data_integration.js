// v0.18 — reviewed dataset ingestion, bounded file sizes, no executable plugins.
const integrationOverlay=document.createElement('div');integrationOverlay.className='atlas-integration-overlay';integrationOverlay.id='atlasIntegrationOverlay';integrationOverlay.hidden=true;
integrationOverlay.innerHTML=`<section class="atlas-integration-dialog" role="dialog" aria-modal="true" aria-label="Dataset integration">
<header><div><h2>Data integration</h2><p>Import local CSV or GraphML files. Review before modifying the graph.</p></div><button type="button" id="integrationClose" aria-label="Close">×</button></header>
<nav class="atlas-integration-tabs"><button type="button" data-tab="import" class="active">Import dataset</button><button type="button" data-tab="providers">Connectors & providers</button></nav>
<div class="atlas-integration-body" id="integrationBody"></div><footer id="integrationStatus" role="status">No data has been imported.</footer></section>`;
document.body.append(integrationOverlay);
const integrationBody=integrationOverlay.querySelector('#integrationBody');
const integrationStatus=integrationOverlay.querySelector('#integrationStatus');
const integrationClose=()=>integrationOverlay.hidden=true;
integrationOverlay.querySelector('#integrationClose').onclick=integrationClose;
integrationOverlay.addEventListener('pointerdown',e=>{if(e.target===integrationOverlay)integrationClose()});
let integrationFiles={nodesCsv:'',edgesCsv:'',graphml:''},integrationPreview=null,integrationFormat='csv';
let integrationMapping={},integrationTab='import';
function integrationEl(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el}
function integrationNote(t,kind=''){integrationStatus.textContent=t;integrationStatus.dataset.kind=kind}
function integrationButton(label,fn,cls=''){const btn=integrationEl('button','atlas-integration-btn '+cls,label);btn.type='button';btn.onclick=fn;return btn}
function integrationField(label,accept,callback){const wrap=integrationEl('label','atlas-integration-file');wrap.append(integrationEl('span','',label));const input=document.createElement('input');input.type='file';input.accept=accept;input.onchange=async()=>{const file=input.files?.[0];if(!file)return;if(file.size>500000){integrationNote('Maximum file size is 500 KB.','error');return}callback(await file.text());integrationPreview=null;integrationNote('File loaded: '+file.name)};wrap.append(input);return wrap}
function integrationCurrentPayload(){return {format:integrationFormat,...integrationFiles,mapping:integrationMapping}}
function integrationRenderMapping(){
 const container=document.getElementById('integrationMapping');if(!container)return;container.replaceChildren();
 if(integrationFormat!=='csv')return;
 const header=(integrationFiles.nodesCsv.split(/\r?\n/)[0]||'').replace(/^\uFEFF/,'');const values=header.split(',').map(x=>x.replace(/^"|"$/g,'').trim()).filter(Boolean).slice(0,80);
 if(!values.length)return;
 container.append(integrationEl('h3','','Column mapping (nodes CSV)'));
 for(const key of ['id','label','type','citation','url','externalId']){
  const label=integrationEl('label','atlas-integration-map');label.append(integrationEl('span','',key));const sel=document.createElement('select');
  const opts=['',...values];for(const val of opts){const op=document.createElement('option');op.value=val;op.textContent=val||'Auto / not provided';sel.append(op)}
  sel.value=integrationMapping[key]||((values.find(v=>v.toLowerCase()===key.toLowerCase()))||'');
  sel.onchange=()=>{if(sel.value)integrationMapping[key]=sel.value;else delete integrationMapping[key];integrationPreview=null};label.append(sel);container.append(label);
 }
 container.append(integrationEl('p','atlas-integration-hint','For relationship CSV, use source, target, label, confidence, citation and url columns. IDs should reference node IDs, not display names.'));
}
function integrationRenderForm(){integrationBody.replaceChildren();integrationNote('Changes are not saved until you approve the findings.');
 const toolbar=integrationEl('div','atlas-integration-toolbar');const mode=integrationEl('label','');mode.append(integrationEl('span','','Format '));const format=document.createElement('select');for(const f of ['csv','graphml']){const o=new Option(f==='csv'?'CSV (entities + relationships)':'GraphML network',f);format.append(o)}format.value=integrationFormat;format.onchange=()=>{integrationFormat=format.value;integrationPreview=null;integrationRenderForm()};mode.append(format);toolbar.append(mode);integrationBody.append(toolbar);
 const files=integrationEl('div','atlas-integration-files');
 if(integrationFormat==='csv'){
  files.append(integrationField('Entities CSV', '.csv,text/csv',text=>{integrationFiles.nodesCsv=text;integrationRenderMapping()}));
  files.append(integrationField('Relationships CSV (optional)', '.csv,text/csv',text=>{integrationFiles.edgesCsv=text}));
 }else files.append(integrationField('GraphML network (.graphml)', '.graphml,.xml,text/xml',text=>{integrationFiles.graphml=text}));
 integrationBody.append(files);
 const map=integrationEl('div','atlas-integration-mapping');map.id='integrationMapping';integrationBody.append(map);integrationRenderMapping();
 const actions=integrationEl('div','atlas-integration-actions');actions.append(integrationButton('Preview import',()=>void integrationLoadPreview(),'primary'));
 actions.append(integrationButton('Download CSV templates',()=>integrationDownloadTemplates()));integrationBody.append(actions);
 integrationBody.append(integrationEl('div','atlas-integration-preview','Choose files to review a bounded, source-aware import.'));
}
function integrationDownloadTemplates(){
 const files={'atlas-nodes.csv':'id,type,label,citation,url,description\norg1,Organization,Example Organization,,https://example.org,Research example\ndom1,Domain,example.org,,https://example.org,\n',
 'atlas-edges.csv':'id,source,target,label,confidence,citation,url\nlink1,org1,dom1,operates,Unverified,,\n'};
 for(const [name,body] of Object.entries(files)){const url=URL.createObjectURL(new Blob([body],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
}
async function integrationLoadPreview(){if(!activeProjectId){integrationNote('Open an investigation first.','error');return}
 integrationNote('Validating import…');try{await settleWrites();const r=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/imports/preview`,{method:'POST',body:JSON.stringify(integrationCurrentPayload())});integrationPreview=r;integrationRenderPreview(r)}catch(err){integrationNote('Preview failed: '+err.message,'error')}
}
function integrationRenderPreview(r){const root=integrationBody.querySelector('.atlas-integration-preview');root.replaceChildren();
 root.append(integrationEl('h3','',`Review · ${r.summary.newNodes} new entities · ${r.summary.newEdges} new relationships`));
 root.append(integrationEl('p','atlas-integration-hint',`Existing entities and exact duplicate relationships are reused or skipped. ${r.issues.length} validation notice(s). Select the findings you want to import.`));
 if(r.issues.length){const details=integrationEl('details','');details.append(integrationEl('summary','',`Review ${r.issues.length} validation notices`));for(const issue of r.issues.slice(0,80))details.append(integrationEl('p','atlas-integration-issue',issue));root.append(details)}
 const list=integrationEl('div','atlas-integration-review');const names=new Map(r.nodes.map(n=>[n.id,n.label]));
 function group(title,items,kind){const section=integrationEl('section','');section.append(integrationEl('h4','',`${title} (${items.length})`));const bulk=integrationButton('Select all new',()=>{for(const ch of section.querySelectorAll('input[type=checkbox]:not(:disabled)'))ch.checked=true});section.append(bulk);
  for(const item of items){const label=integrationEl('label','atlas-integration-choice');const cb=document.createElement('input');cb.type='checkbox';cb.dataset.kind=kind;cb.value=item.sourceKey;cb.checked=item.status==='new';cb.disabled=item.status==='existing';label.append(cb);label.append(integrationEl('span','',kind==='node'?`${item.label} · ${item.type}`:`${item.label} · ${names.get(item.source)||item.source} → ${names.get(item.target)||item.target}`));label.append(integrationEl('small','',item.status));section.append(label)}
  list.append(section)}
 group('Entities',r.nodes,'node');group('Relationships',r.edges,'edge');root.append(list);
 const actions=integrationEl('div','atlas-integration-actions');actions.append(integrationButton('Import selected into investigation',()=>void integrationCommit(),'primary'));actions.append(integrationButton('Cancel',integrationClose));root.append(actions);integrationNote('Preview ready. No database changes have been made.')
}
async function integrationCommit(){if(!integrationPreview)return;const r=integrationPreview;
 const checked=kind=>[...integrationBody.querySelectorAll(`input[data-kind="${kind}"]:checked`)].map(x=>x.value);
 const nodeKeys=checked('node'),edgeKeys=checked('edge');if(!nodeKeys.length&&!edgeKeys.length){integrationNote('Select at least one new finding.','error');return}
 if(!window.confirm(`Import ${nodeKeys.length} selected entities and ${edgeKeys.length} selected relationships? Only approved findings will be written.`))return;
 integrationNote('Importing approved findings…');try{
  const result=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/imports/commit`,{method:'POST',body:JSON.stringify({...integrationCurrentPayload(),fingerprint:r.fingerprint,projectVersion:r.projectVersion,nodeKeys,edgeKeys})});
  await activateServerProject(activeProjectId);integrationPreview=null;integrationClose();toast(`Imported ${result.addedNodes} entities and ${result.addedEdges} relationships.`);
  if(result.addedNodes>1&&window.confirm('Arrange the network with Web layout now? This will reposition graph nodes; Undo can restore their previous positions.'))atlasArrange('web')
 }catch(err){integrationNote('Import blocked: '+err.message+' · Preview again if the project changed.','error')}
}
async function integrationRenderProviders(){integrationBody.replaceChildren(integrationEl('p','atlas-integration-hint','Provider configuration is server-side; API secrets are never stored in the browser. File connectors are enabled by default.'));
 try{const response=await api('/api/connectors');const list=integrationEl('div','atlas-integration-provider-list');for(const p of response.connectors){const row=integrationEl('div','atlas-integration-provider');row.append(integrationEl('strong','',p.name),integrationEl('span','',p.description),integrationEl('small','',p.enabled?'Available':'Disabled by server configuration'));list.append(row)}integrationBody.append(list)}catch(err){integrationNote('Cannot load connector registry: '+err.message,'error')}
}
function integrationOpen(tab='import'){integrationTab=tab;integrationOverlay.hidden=false;for(const b of integrationOverlay.querySelectorAll('[data-tab]'))b.classList.toggle('active',b.dataset.tab===tab);if(tab==='providers')void integrationRenderProviders();else integrationRenderForm()}
for(const b of integrationOverlay.querySelectorAll('[data-tab]'))b.onclick=()=>integrationOpen(b.dataset.tab);
opsMenu('Data', [['Import CSV / GraphML…',()=>integrationOpen('import'),''],['Connectors & providers…',()=>integrationOpen('providers'),'']]);
const invRef=opsMenuRefs.find(x=>x.button.textContent==='Investigation');if(invRef){const b=integrationButton('Import research dataset…',()=>{opsCloseMenus();integrationOpen('import')});b.className='atlas-menu-item';invRef.popup.append(b)}
const integrationPrevExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());if(args[0]?.toLowerCase()==='data'){opsPrint('atlas > '+raw,'prompt');if(args[1]==='import'){integrationOpen('import');return opsPrint('Opened dataset import panel.');}if(args[1]==='providers'){integrationOpen('providers');return opsPrint('Opened connector registry.')}return opsPrint('Usage: data import | data providers','error')}return integrationPrevExecute(raw)};
opsCompletions.push('data import','data providers');
// The v0.15 graph intelligence layer sets an older caption during initialization.
// Always set the current release label last in the reproducible frontend pipeline.
if(typeof opsBrandCaption!=='undefined'&&opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.18';
