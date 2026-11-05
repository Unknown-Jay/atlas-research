"""Preserve the Phase 2 UI and add Phase 3 database/API bindings."""
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "legacy" / "atlas_research_osint_v0_3.html"
OUTPUT = Path(__file__).resolve().parent / "app" / "static" / "index.html"
html = SOURCE.read_text()
html = html.replace('OSINT investigation workbench · v0.3', 'OSINT investigation workbench · v0.4 · database edition')
html = html.replace('Stored locally</span>', 'Stored in database</span>')
html = html.replace('Evidence-first OSINT · Saved locally.', 'Evidence-first OSINT · Database-backed locally.')
html = html.replace("project.isDemo?'FICTIONAL EXAMPLE':'LOCAL PROJECT'", "project.isDemo?'FICTIONAL EXAMPLE':'DATABASE PROJECT'")
html = html.replace("const STORAGE='atlas-research-v0.3'", "const STORAGE='atlas-research-v0.4'")
# Frontend keeps a local emergency copy, but every change also syncs to the database.
old = "function save(){try{localStorage.setItem(STORAGE,JSON.stringify(project))}catch{toast('Local storage unavailable: export your project as JSON.')}}"
new = "function save(){try{localStorage.setItem(STORAGE,JSON.stringify(project))}catch{}; scheduleServerSave()}"
assert old in html
html = html.replace(old, new)
# Preserve v0.3 files as import sources, but never automatically upload their local data.
html = html.replace('let project;try{let saved=localStorage.getItem(STORAGE)||localStorage.getItem(LEGACY_STORAGE)||localStorage.getItem(OLDER_STORAGE);', 'let project;try{let saved=localStorage.getItem(STORAGE)||localStorage.getItem(LEGACY_STORAGE)||localStorage.getItem(OLDER_STORAGE);')

patch = r'''
// ============ Phase 3: durable server projects and provider adapters ============
const panel=document.createElement('section');panel.className='serverpanel';
panel.innerHTML='<div class="sectionhead">Database project</div><select id="serverProjects" class="input" aria-label="Choose a saved project"><option>Connecting…</option></select><div id="syncState" class="fineprint" style="margin-top:7px" role="status">Connecting to local API…</div><div class="fineprint" style="margin-top:5px">Projects are stored in the Atlas database on this computer or your Docker host. Export JSON for portable backups.</div>';
$('projectTitle').closest('.project').insertAdjacentElement('afterend',panel);
const projectPicker=$('serverProjects'), syncLabel=$('syncState');
let activeProjectId=null,serverVersion=null,serverReady=false,serverConflict=false;
let desiredSnapshot=null,writeRunning=false,writePromise=Promise.resolve(),saveTimer=null;
const LOCAL_ACTIVE_KEY='atlas-research-v0.4-project-id';
function syncStatus(message,color){syncLabel.textContent=message;syncLabel.style.color=color||''}
async function api(path,opts={}){
 const response=await fetch(path,{...opts,headers:{Accept:'application/json',...(opts.body?{'Content-Type':'application/json'}:{}),...(opts.headers||{})}});
 const payload=await response.json().catch(()=>({}));
 if(!response.ok){let msg=typeof payload.detail==='string'?payload.detail:`HTTP ${response.status}`;const err=new Error(msg);err.status=response.status;throw err}
 return payload;
}
function scheduleServerSave(){
 if(!serverReady||serverConflict||!activeProjectId)return;
 desiredSnapshot=JSON.parse(JSON.stringify(project));
 clearTimeout(saveTimer);saveTimer=setTimeout(()=>void flushServerSave(),500);
 syncStatus('Unsaved changes…');
}
async function flushServerSave(){
 clearTimeout(saveTimer);
 if(writeRunning||!desiredSnapshot||!activeProjectId||serverConflict)return writePromise;
 const snapshot=desiredSnapshot, target=activeProjectId, version=serverVersion;desiredSnapshot=null;
 writeRunning=true;
 writePromise=(async()=>{
  try{
   const result=await api(`/api/projects/${encodeURIComponent(target)}`,{method:'PUT',body:JSON.stringify({...snapshot,version})});
   if(target===activeProjectId){serverVersion=result.version;syncStatus('Saved to database · v'+serverVersion,'#87d9bc')}
  }catch(err){
   if(err.status===409){serverConflict=true;syncStatus('Version conflict — export JSON; reload before editing','#ffb47a')}
   else{syncStatus('Database save failed — export a JSON backup','#ffb47a')}
   if(!desiredSnapshot)desiredSnapshot=snapshot;
  }finally{
   writeRunning=false;
   if(desiredSnapshot&&!serverConflict){
    // Prevent infinite retries on a disconnected backend; try again on the next edit.
    if(target===activeProjectId&&syncLabel.textContent.startsWith('Saved'))void flushServerSave();
   }
  }
 })();
 return writePromise;
}
async function settleWrites(){
 clearTimeout(saveTimer);
 if(desiredSnapshot&&!writeRunning)await flushServerSave();
 if(writeRunning)await writePromise;
 if(desiredSnapshot&&!serverConflict)await flushServerSave();
 if(serverConflict||desiredSnapshot)throw Error('Unsaved changes remain. Export JSON before switching projects.');
}
async function projectOptions(){
 const projects=await api('/api/projects');
 projectPicker.replaceChildren();
 for(const p of projects){const o=document.createElement('option');o.value=p.id;o.textContent=p.title;projectPicker.append(o)}
 projectPicker.value=activeProjectId;
}
async function activateServerProject(id){
 serverReady=false;syncStatus('Loading project…');
 const record=await api(`/api/projects/${encodeURIComponent(id)}`);
 project=decodeProject(record);selected=null;activeProjectId=record.id;serverVersion=record.version;
 serverConflict=false;desiredSnapshot=null;
 try{localStorage.setItem(LOCAL_ACTIVE_KEY,id)}catch{};
 $('search').value='';renderUI();resize();fit();serverReady=true;
 syncStatus('Saved to database · v'+serverVersion,'#87d9bc');
 await projectOptions();
}
async function newServerProject(makeDemo=false){
 try{
  await settleWrites();
  const record=await api('/api/projects',{method:'POST',body:JSON.stringify({title:makeDemo?'OSINT Network · Demo':'Untitled research',isDemo:makeDemo})});
  await activateServerProject(record.id);
  if(makeDemo){project=demo();refresh();}
  toast('New saved project created');
 }catch(err){toast('Unable to create project: '+err.message)}
}
projectPicker.addEventListener('change',async()=>{
 const target=projectPicker.value;
 if(!target||target===activeProjectId)return;
 try{await settleWrites();await activateServerProject(target)}
 catch(err){projectPicker.value=activeProjectId;toast('Project switch blocked: '+err.message)}
});
$('newBlank').onclick=()=>{if(confirm('Create a new empty database project? Your current project will be preserved.'))void newServerProject(false)};
$('sample').onclick=()=>{if(confirm('Create a new database project with fictional demo data?'))void newServerProject(true)};
// Existing JSON Import/Export buttons continue to work and can migrate Phase 2 exports.
// The editor imports into the active project, never destroys another saved project.
async function initializeBackend(){
 try{
  const list=await api('/api/projects');
  let wanted=null;try{wanted=localStorage.getItem(LOCAL_ACTIVE_KEY)}catch{};
  const record=list.find(p=>p.id===wanted)||list[0]||await api('/api/projects',{method:'POST',body:JSON.stringify({title:'Untitled research'})});
  await activateServerProject(record.id);
 }catch(err){serverReady=false;syncStatus('Backend unavailable: launch the Python server','#ffb47a');toast('Cannot connect to the local database API')}
}
// Reuse Phase 2's graph review interfaces with server-side, normalized transforms.
runWikidata=async function(node){
 transformState={provider:'Wikidata',nodeId:node.id,rows:[],phase:'search'};
 showTransform('Wikidata research','Select a matching identity, then review every relationship.');
 $('transformBody').append(make('p','subtle','Searching Wikidata via Atlas API…'));
 try{
  const data=await api('/api/transforms/wikidata/search',{method:'POST',body:JSON.stringify({query:node.label})});
  if(transformState?.nodeId!==node.id)return;
  showWikidataCandidates(data.matches||[],node);
 }catch(err){if(transformState?.nodeId===node.id){$('transformBody').replaceChildren(make('p','transformnote','Wikidata unavailable: '+err.message))}}
};
loadWikidataEntity=async function(node,qid,label){
 if(!/^Q\d+$/.test(qid))return;
 transformState={provider:'Wikidata',nodeId:node.id,qid,rows:[]};
 $('transformBody').replaceChildren(make('p','subtle',`Loading ${label} (${qid})…`));
 try{
  const data=await api('/api/transforms/wikidata/'+encodeURIComponent(qid));
  if(transformState?.qid!==qid)return;
  showTransformRows(data.findings||[],data.notice);
 }catch(err){if(transformState?.qid===qid){$('transformBody').replaceChildren(make('p','transformnote','Wikidata unavailable: '+err.message))}}
};
runRegistration=async function(node,kind){
 const domain=cleanDomain(node.label);if(!domain){toast('Invalid domain');return}
 const provider=kind==='rdap'?'RDAP':'crt.sh CT';
 const source=kind==='rdap'?`https://lookup.icann.org/en/lookup`:`https://crt.sh/?q=${encodeURIComponent('%.'+domain)}`;
 transformState={provider,nodeId:node.id,kind,domain,url:source,rows:[]};
 showTransform(kind==='rdap'?'Domain registration (RDAP)':'Certificate Transparency','Server-side public records. Review findings before importing.');
 const a=make('a','linkline','Open provider website ↗');a.href=source;a.target='_blank';a.rel='noopener noreferrer';$('transformSummary').append(' ',a);
 $('transformBody').append(make('p','subtle','Fetching public records through Atlas…'));
 try{
  const data=await api('/api/transforms/'+kind,{method:'POST',body:JSON.stringify({domain})});
  if(transformState?.domain!==domain||transformState?.kind!==kind)return;
  showTransformRows(data.findings||[],data.notice);$('transformFallback').hidden=true;
 }catch(err){if(transformState?.domain!==domain||transformState?.kind!==kind)return;
  $('transformBody').replaceChildren(make('p','transformnote','Provider unavailable: '+err.message+'. You can try again later.'));
  // The Phase 2 manual JSON import still works if a provider blocks access.
  $('transformFallback').hidden=false;
 }
};
fetchDNS=async function(name,type){
 const data=await api(`/api/transforms/dns?name=${encodeURIComponent(name)}&record=${encodeURIComponent(type)}`);
 return {url:`https://dns.google/resolve?name=${encodeURIComponent(name)}&type=${encodeURIComponent(type)}`,records:Array.isArray(data.Answer)?data.Answer:[]};
};
// UI begins with a backend project. A local Phase 2 JSON export can be imported with ↑ Import.
void initializeBackend();
'''

anchor = "new ResizeObserver(resize).observe($('canvaswrap'));renderUI();setTimeout(()=>{resize();fit()},20);"
assert anchor in html
html = html.replace(anchor, patch + "\n" + anchor)
html = html.replace('</style>', '.serverpanel{padding:14px 15px;border-bottom:1px solid rgba(255,255,255,.08)}.serverpanel select{width:100%}.serverpanel .fineprint{font-size:11px}\n</style>')
OUTPUT.write_text(html)
print(f"Generated: {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
# Regenerate the single-operator login UI together with the original Phase 2 graph.
import runpy
runpy.run_path(str(Path(__file__).parent / 'frontend_phase4_patch.py'))
runpy.run_path(str(Path(__file__).parent / 'frontend_phase5_patch.py'))
runpy.run_path(str(Path(__file__).parent / 'frontend_phase5_ai_patch.py'))
runpy.run_path(str(Path(__file__).parent / 'frontend_phase6_ui_patch.py'))
runpy.run_path(str(Path(__file__).parent / 'frontend_phase7_premium_patch.py'))
# Atlas v0.10 Luminous Intelligence — generated frontend, not a manual edit.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase8_luminous_patch.py'))
runpy.run_path(str(Path(__file__).parent / 'frontend_phase9_operations_patch.py'))
# Blacksite visual skin: always last so the generated HTML remains reproducible.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase10_blacksite_patch.py'))
# Contact Intelligence v0.13 extends the graph and the reviewable transforms.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase11_contact_patch.py'))

# Exact public GitHub/GitLab social profiles (v0.14).
runpy.run_path(str(Path(__file__).parent / 'frontend_phase12_social_patch.py'))

# Read-only graph correlation & network analysis (v0.15).
runpy.run_path(str(Path(__file__).parent / 'frontend_phase13_graph_intelligence_patch.py'))

# Bounded, review-gated background research workflows (v0.16).
runpy.run_path(str(Path(__file__).parent / 'frontend_phase14_workflow_patch.py'))

# v0.17: saved case snapshots, collections, evidence records, reports and safe deletion.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase15_case_patch.py'))

# v0.18: local dataset import + reviewed graph changes + network smart layouts.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase16_integration_patch.py'))

# v0.19: explicitly dated observations, local map and historical snapshot comparisons.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase17_spacetime_patch.py'))

# v0.20: monitor exact public records, read-only change detection and notifications.
runpy.run_path(str(Path(__file__).parent / 'frontend_phase18_monitoring_patch.py'))
