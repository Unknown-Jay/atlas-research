// Atlas v0.30.9 — server-installed transform manifests and reviewed execution.
// This interface never accepts executable code, arbitrary endpoints, or API keys.
const hubOverlay=document.createElement('div');
hubOverlay.id='atlasTransformHub';
hubOverlay.className='atlas-transform-hub-backdrop';
hubOverlay.hidden=true;
hubOverlay.innerHTML=`<section class="atlas-transform-hub-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasHubHeading">
 <header class="atlas-transform-hub-head"><div><span class="atlas-transform-hub-eyebrow">ATLAS / INTELLIGENCE ENGINE</span><h2 id="atlasHubHeading">Transform Hub</h2></div><button type="button" id="atlasHubClose" aria-label="Close Transform Hub">×</button></header>
 <p class="fineprint">Run a reviewed, server-installed transform on a saved investigation entity. Credentials stay on the server. Findings require explicit analyst review before graph import.</p>
 <label class="formlabel" for="atlasHubNode">Saved source entity</label>
 <select class="input" id="atlasHubNode"></select>
 <label class="formlabel" for="atlasHubFilter">Find a transform</label>
 <input class="input" id="atlasHubFilter" placeholder="Filter provider or capability…" maxlength="100" autocomplete="off" />
 <div id="atlasHubAvailable" class="atlas-transform-hub-list" aria-live="polite"></div>
 <div class="atlas-transform-hub-choice" id="atlasHubChoice" hidden>
  <div id="atlasHubDetails" class="fineprint"></div>
  <label id="atlasHubPaidRow" class="atlas-transform-hub-paid" hidden><input type="checkbox" id="atlasHubPaid" /> I explicitly authorize a credit-using lookup. The Atlas owner must also enable billable lookups.</label>
 </div>
 <p id="atlasHubStatus" class="atlas-transform-hub-status" role="status" aria-live="polite"></p>
 <footer class="formactions"><button type="button" class="button quiet" id="atlasHubCancel">Close</button><button type="button" class="button primary" id="atlasHubRun" disabled>Review public findings</button></footer>
</section>`;
document.body.append(hubOverlay);
const hubNode=$('atlasHubNode'),hubFilter=$('atlasHubFilter'),hubList=$('atlasHubAvailable');
const hubStatus=$('atlasHubStatus'),hubRun=$('atlasHubRun'),hubChoice=$('atlasHubChoice');
const hubPaid=$('atlasHubPaid'),hubPaidRow=$('atlasHubPaidRow');
let hubManifests=[],hubSelectedId=null,hubBusy=false,hubEpoch=0;
function hubMessage(message){hubStatus.textContent=message||''}
function hubClose(){hubOverlay.hidden=true;hubEpoch++;hubBusy=false;hubRun.disabled=true}
$('atlasHubClose').onclick=hubClose;$('atlasHubCancel').onclick=hubClose;
hubOverlay.addEventListener('pointerdown',ev=>{if(ev.target===hubOverlay)hubClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!hubOverlay.hidden){hubClose();ev.stopImmediatePropagation()}},true);
function hubSelectedNode(){return project.nodes.find(n=>n.id===hubNode.value)}
function hubRender(){
 const node=hubSelectedNode(),filter=hubFilter.value.trim().toLowerCase();
 hubList.replaceChildren();hubSelectedId=null;hubChoice.hidden=true;hubRun.disabled=true;
 if(!node){hubMessage('Choose a saved entity first.');return}
 const options=hubManifests.filter(m=>m.inputTypes.includes(node.type)&&
   (m.name+' '+m.provider+' '+m.description).toLowerCase().includes(filter));
 if(!options.length){hubList.append(make('p','fineprint','No installed transform supports this entity and filter.'));return}
 for(const spec of options){
  const button=make('button','atlas-transform-hub-item');button.type='button';
  button.disabled=!spec.available;
  const description=make('span','atlas-transform-hub-item-body');
  description.append(make('strong','',spec.name),make('small','',spec.description));
  const chip=make('span','atlas-transform-hub-cost',spec.available?spec.cost:(spec.unavailableReason||'Unavailable'));
  button.append(description,chip);
  button.onclick=()=>{
   hubSelectedId=spec.id;
   for(const sibling of hubList.querySelectorAll('button'))sibling.classList.toggle('chosen',sibling===button);
   hubChoice.hidden=false;hubPaid.checked=false;
   hubPaidRow.hidden=!['billable','optional-paid'].includes(spec.cost);
   $('atlasHubDetails').textContent=`${spec.provider} · inputs: ${spec.inputTypes.join(', ')} · outputs: ${spec.outputTypes.join(', ')}. ${spec.cost==='billable'?'Credits may be consumed.':spec.cost==='optional-paid'?'Basic lookup is not billed; optional intelligence may use credits.':'Lookup uses an approved public provider.'}`;
   hubRun.disabled=hubBusy || spec.cost==='billable';hubMessage('Review this transform and its possible provider costs before running.');
  };
  hubList.append(button);
 }
}
hubPaid.onchange=()=>{const m=hubManifests.find(x=>x.id===hubSelectedId);hubRun.disabled=hubBusy||!m||(m.cost==='billable'&&!hubPaid.checked)};
hubNode.onchange=()=>{hubMessage('');hubRender()};hubFilter.oninput=hubRender;
async function hubOpen(entityId=null){
 if(!activeProjectId||!serverReady){toast('Open a saved investigation first');return}
 const epoch=++hubEpoch, pid=activeProjectId;
 hubOverlay.hidden=false;hubFilter.value='';hubPaid.checked=false;hubMessage('Loading server-installed transform manifests…');
 hubNode.replaceChildren();hubList.replaceChildren();hubChoice.hidden=true;hubRun.disabled=true;
 for(const node of project.nodes){const option=new Option(`${node.label} · ${node.type}`,node.id);hubNode.add(option)}
 if(entityId&&project.nodes.some(n=>n.id===entityId))hubNode.value=entityId;
 else if(selected?.kind==='node')hubNode.value=selected.id;
 try{
  const response=await api('/api/transforms/hub');
  if(epoch!==hubEpoch||hubOverlay.hidden||pid!==activeProjectId)return;
  hubManifests=response.transforms||[];hubMessage(`${hubManifests.length} reviewed transforms installed. Disabled or unconfigured adapters cannot be run.`);hubRender();
 }catch(err){if(epoch===hubEpoch)hubMessage('Unable to load transform catalog: '+err.message)}
}
hubRun.onclick=async()=>{
 const manifest=hubManifests.find(m=>m.id===hubSelectedId),node=hubSelectedNode();
 if(hubBusy||!manifest||!node||!manifest.available||!activeProjectId)return;
 if(manifest.cost==='billable'&&!hubPaid.checked){hubMessage('Confirm the credit-using lookup first.');return}
 const pid=activeProjectId,entityId=node.id,epoch=++hubEpoch;
 hubBusy=true;hubRun.disabled=true;hubMessage('Contacting approved provider; no graph changes will be made…');
 try{
  await settleWrites();
  if(pid!==activeProjectId||!hubOverlay.isConnected||hubOverlay.hidden)return;
  const result=await api(`/api/projects/${encodeURIComponent(pid)}/transforms/hub/execute`,{
   method:'POST',body:JSON.stringify({transformId:manifest.id,nodeId:entityId,projectVersion:serverVersion,
     allowPaid:!!hubPaid.checked&&['billable','optional-paid'].includes(manifest.cost)})});
  if(epoch!==hubEpoch||pid!==activeProjectId||hubOverlay.hidden)return;
  hubClose();
  transformState={provider:result.provider,nodeId:entityId,rows:[],kind:'transform-hub'};
  showTransform('Transform Hub · '+manifest.name,
   `Read-only result captured ${result.checkedAt}. Review source citations and individual findings before importing anything.`);
  showTransformRows(result.findings||[],result.notice||'Provider results are candidate leads, not attribution.');
 }catch(err){if(epoch===hubEpoch)hubMessage('Lookup was not completed: '+err.message)}
 finally{if(epoch===hubEpoch){hubBusy=false;hubPaid.onchange()}}
};
const hubResearchMenu=opsMenuRefs.find(v=>v.button.textContent==='Research');
if(hubResearchMenu){const entry=make('button','atlas-menu-item','Transform Hub · installed adapters');entry.type='button';entry.setAttribute('role','menuitem');entry.onclick=()=>{opsCloseMenus();void hubOpen()};hubResearchMenu.popup.append(entry)}
const hubPreviousRenderDetails=renderDetails;
renderDetails=function(){
 hubPreviousRenderDetails();
 const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!node)return;
 const row=make('div','actionrow'),button=make('button','button quiet','Transform Hub · '+node.type);
 button.type='button';button.onclick=()=>void hubOpen(node.id);row.append(button);$('details').append(row);
};
